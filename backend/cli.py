"""Administrator CLI (local).

    python cli.py ingest   # validate, register and index the approved knowledge pack (backend/knowledge_pack)

Ingestion requires the approving Domain Expert to exist in the users table (master data import
is T8; until then load users with the test loader or the repositories). Test-only fixture packs
can never be ingested from this CLI.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from config.settings import get_settings
from persistence.database import Database
from persistence.repositories import Repositories
from services.embedding_service import SentenceTransformerEmbedder
from services.errors import KnowledgeError
from services.ingestion_service import IngestionService, KnowledgeSource

PACK_MANIFEST = Path(__file__).resolve().parent / "knowledge_pack" / "manifest.json"


def cmd_ingest(_: argparse.Namespace) -> int:
    settings = get_settings()
    db = Database.open(settings.app_db_path)
    try:
        report = IngestionService(Repositories.create(db), SentenceTransformerEmbedder(), settings,
                                  [KnowledgeSource(PACK_MANIFEST)]).build()
    except KnowledgeError as exc:
        print(f"ingestion failed: {exc}", file=sys.stderr)
        return 1
    finally:
        db.close()
    print(f"active index build: {report.index_build_id}")
    print(f"documents indexed : {', '.join(report.documents_indexed)}")
    print(f"excluded          : {report.documents_excluded or 'none'}")
    print(f"chunks            : {report.chunk_count} (lengths {min(report.chunk_lengths)}-{max(report.chunk_lengths)})")
    print(f"timings (s)       : {', '.join(f'{k}={v:.2f}' for k, v in report.timings_s.items())}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Supply Chain Disruption Response Agent administration")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("ingest", help="index the approved knowledge pack").set_defaults(func=cmd_ingest)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
