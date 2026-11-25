"""LLM provider selection and cached Groq/OpenAI client construction."""

from __future__ import annotations

import logging
import os
from functools import lru_cache
from typing import Any

from config.constants import DEFAULT_GROQ_MODEL

logger = logging.getLogger("supply_chain_genai_agent")

try:
    from langchain_core.caches import InMemoryCache
    from langchain_core.globals import set_llm_cache

    set_llm_cache(InMemoryCache())
    _LANGCHAIN_CORE_AVAILABLE = True
except ImportError:
    _LANGCHAIN_CORE_AVAILABLE = False

try:
    from langchain_groq import ChatGroq
except ImportError:
    ChatGroq = None  # type: ignore[assignment,misc]

try:
    from langchain_openai import ChatOpenAI
except ImportError:
    ChatOpenAI = None  # type: ignore[assignment,misc]


SUPPORTED_LLM_PROVIDERS = ("groq", "openai")


def resolve_llm_provider() -> str:
    """Pick the explicit provider, or infer it from the available API key."""
    explicit = os.getenv("LLM_PROVIDER", "").strip().lower()
    if explicit:
        if explicit not in SUPPORTED_LLM_PROVIDERS:
            raise RuntimeError(
                f"Unsupported LLM_PROVIDER={explicit!r}. "
                f"Use one of: {', '.join(SUPPORTED_LLM_PROVIDERS)}."
            )
        return explicit
    if os.getenv("GROQ_API_KEY"):
        return "groq"
    if os.getenv("OPENAI_API_KEY"):
        return "openai"
    return "groq"


def _build_groq_llm():
    if ChatGroq is None:
        raise RuntimeError("The Groq provider requires `pip install langchain-groq`.")
    api_key = os.getenv("GROQ_API_KEY")
    model = os.getenv("GROQ_MODEL", DEFAULT_GROQ_MODEL)
    primary = ChatGroq(model=model, temperature=0, max_retries=2, api_key=api_key)

    fallback_model = os.getenv("GROQ_FALLBACK_MODEL")
    if fallback_model:
        try:
            fallback = ChatGroq(
                model=fallback_model,
                temperature=0,
                max_retries=2,
                api_key=api_key,
            )
            return primary.with_fallbacks([fallback])
        except Exception as exc:
            logger.warning("Failed to attach LLM fallback %s (%s).", fallback_model, exc)
    return primary


def _build_openai_llm():
    if ChatOpenAI is None:
        raise RuntimeError("The OpenAI provider requires `pip install langchain-openai`.")
    kwargs: dict[str, Any] = {
        "max_retries": 2,
        "timeout": float(os.getenv("OPENAI_TIMEOUT", "90")),
    }
    if os.getenv("OPENAI_TEMPERATURE"):
        kwargs["temperature"] = float(os.environ["OPENAI_TEMPERATURE"])
    primary = ChatOpenAI(model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"), **kwargs)

    fallback_model = os.getenv("OPENAI_FALLBACK_MODEL")
    if fallback_model:
        try:
            fallback = ChatOpenAI(model=fallback_model, **kwargs)
            return primary.with_fallbacks([fallback])
        except Exception as exc:
            logger.warning("Failed to attach LLM fallback %s (%s).", fallback_model, exc)
    return primary


@lru_cache(maxsize=1)
def get_llm():
    """Return the configured chat model with an optional provider fallback."""
    if not _LANGCHAIN_CORE_AVAILABLE:
        raise RuntimeError("LangChain dependencies are not installed.")
    provider = resolve_llm_provider()
    llm = _build_openai_llm() if provider == "openai" else _build_groq_llm()
    logger.info("LLM provider: %s", provider)
    return llm
