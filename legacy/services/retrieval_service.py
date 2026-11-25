"""FAISS/BM25 playbook indexing and retrieval with graceful degradation."""

from __future__ import annotations

import logging
from functools import lru_cache
from pathlib import Path

from config.constants import KB_DIR
from services.model_service import require_file

logger = logging.getLogger("supply_chain_genai_agent")

try:
    from langchain_core.documents import Document
    from langchain_community.vectorstores import FAISS
    from langchain_huggingface import HuggingFaceEmbeddings

    _RETRIEVAL_AVAILABLE = True
    _RETRIEVAL_IMPORT_ERROR: str | None = None
except ImportError as exc:
    Document = None  # type: ignore[assignment,misc]
    FAISS = None  # type: ignore[assignment,misc]
    HuggingFaceEmbeddings = None  # type: ignore[assignment,misc]
    _RETRIEVAL_AVAILABLE = False
    _RETRIEVAL_IMPORT_ERROR = repr(exc)

try:
    from langchain_community.retrievers import BM25Retriever

    try:
        from langchain.retrievers import EnsembleRetriever
    except ImportError:
        from langchain_classic.retrievers import EnsembleRetriever

    _HYBRID_RETRIEVAL_AVAILABLE = True
    _HYBRID_IMPORT_ERROR: str | None = None
except ImportError as exc:
    BM25Retriever = None  # type: ignore[assignment]
    EnsembleRetriever = None  # type: ignore[assignment]
    _HYBRID_RETRIEVAL_AVAILABLE = False
    _HYBRID_IMPORT_ERROR = repr(exc)


def load_playbook_documents(playbook_path: Path | None = None) -> list[str]:
    path = playbook_path or (KB_DIR / "mitigation_playbook.txt")
    require_file(path, "knowledge-base playbook")
    text = path.read_text(encoding="utf-8")
    documents = [chunk.strip() for chunk in text.split("\n\n---\n\n") if chunk.strip()]
    if not documents:
        raise ValueError(f"No documents found in playbook: {path}")
    return documents


def build_faiss_index(
    playbook_path: Path | None = None,
    index_dir: Path | None = None,
) -> None:
    """Create a FAISS index from the mitigation playbook."""
    if not _RETRIEVAL_AVAILABLE:
        raise RuntimeError(
            "Retrieval dependencies are not installed. Install langchain-community, "
            "langchain-huggingface, sentence-transformers, and faiss-cpu."
        )

    documents = load_playbook_documents(playbook_path)
    destination = index_dir or (KB_DIR / "faiss_index")
    destination.parent.mkdir(parents=True, exist_ok=True)
    langchain_documents = [
        Document(page_content=text, metadata={"source": text.splitlines()[0].strip()})
        for text in documents
    ]
    embeddings = HuggingFaceEmbeddings(
        model_name="sentence-transformers/all-MiniLM-L6-v2"
    )
    vector_store = FAISS.from_documents(langchain_documents, embeddings)
    vector_store.save_local(str(destination))
    logger.info(
        "Saved FAISS index with %d documents to %s",
        len(langchain_documents),
        destination,
    )


@lru_cache(maxsize=1)
def load_vector_store():
    if not _RETRIEVAL_AVAILABLE:
        return None
    index_dir = KB_DIR / "faiss_index"
    if not index_dir.exists():
        logger.warning(
            "FAISS index not found at %s. Falling back to BM25/keyword retrieval.",
            index_dir,
        )
        return None
    embeddings = HuggingFaceEmbeddings(
        model_name="sentence-transformers/all-MiniLM-L6-v2"
    )
    return FAISS.load_local(
        str(index_dir),
        embeddings,
        allow_dangerous_deserialization=True,
    )


@lru_cache(maxsize=1)
def load_hybrid_retriever(k: int = 4):
    """Build dense+sparse retrieval, degrading to either available strategy."""
    if not _RETRIEVAL_AVAILABLE:
        return None

    vector_store = load_vector_store()
    if not _HYBRID_RETRIEVAL_AVAILABLE:
        logger.info(
            "Hybrid retrieval unavailable (%s). Using dense-only FAISS.",
            _HYBRID_IMPORT_ERROR,
        )
        if vector_store is None:
            return None
        return vector_store.as_retriever(search_kwargs={"k": k})

    try:
        document_texts = load_playbook_documents()
    except FileNotFoundError:
        return None
    documents = [
        Document(page_content=text, metadata={"source": text.splitlines()[0].strip()})
        for text in document_texts
    ]
    bm25 = BM25Retriever.from_documents(documents)
    bm25.k = k
    if vector_store is None:
        return bm25
    dense = vector_store.as_retriever(search_kwargs={"k": k})
    return EnsembleRetriever(retrievers=[dense, bm25], weights=[0.6, 0.4])


def retrieve_context(query: str, k: int = 3) -> str:
    """Retrieve playbook context via hybrid, dense, or keyword retrieval."""
    retriever = load_hybrid_retriever(k=max(k, 4)) if _RETRIEVAL_AVAILABLE else None
    if retriever is not None:
        try:
            documents = retriever.invoke(query)
            unique: list[str] = []
            seen: set[str] = set()
            for document in documents:
                if document.page_content not in seen:
                    unique.append(document.page_content)
                    seen.add(document.page_content)
                if len(unique) >= k:
                    break
            if unique:
                return "\n\n".join(unique)
        except Exception as exc:
            logger.warning(
                "Hybrid retrieval failed (%s). Falling back to keyword scoring.",
                exc,
            )

    try:
        documents = load_playbook_documents()
    except FileNotFoundError:
        return "No historical playbook context available."

    query_terms = {
        term.lower() for term in query.replace("/", " ").split() if len(term) > 2
    }
    scored = [
        (sum(1 for term in query_terms if term in document.lower()), document)
        for document in documents
    ]
    scored.sort(key=lambda item: item[0], reverse=True)
    return "\n\n".join(
        document for score, document in scored[:k] if score > 0
    ) or "\n\n".join(document for _, document in scored[:k])


def retrieval_artifact_report() -> dict[str, bool]:
    return {
        "faiss_index": (KB_DIR / "faiss_index").exists(),
        "retrieval_dependencies_installed": _RETRIEVAL_AVAILABLE,
        "hybrid_retrieval_available": _HYBRID_RETRIEVAL_AVAILABLE,
    }
