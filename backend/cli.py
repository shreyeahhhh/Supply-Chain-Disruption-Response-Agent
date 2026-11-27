"""Administrator CLI (local).

    python cli.py seed-db [--data-dir DIR] [--dry-run]   # import master data CSVs (all-or-nothing)
    python cli.py ingest                                # validate, register and index the approved knowledge pack

Run ``seed-db`` first: ingestion requires the approving Domain Expert to exist in the users table.
``seed-db`` exits non-zero with a row-level report and leaves the database unchanged when any
record is invalid (plan A17). Test-only fixture packs can never be ingested from this CLI.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from config.settings import get_settings
from persistence.database import Database
from persistence.repositories import Repositories
from services.embedding_service import SentenceTransformerEmbedder
from services.case_data_service import KnowledgeReferences, MasterDataImportError, import_master_data
from services.errors import KnowledgeError
from services.ingestion_service import IngestionService, KnowledgeSource

PACK_MANIFEST = Path(__file__).resolve().parent / "knowledge_pack" / "manifest.json"
DATA_DIR = Path(__file__).resolve().parent / "data"


def cmd_seed_db(args: argparse.Namespace) -> int:
    settings = get_settings()
    references = KnowledgeReferences.from_manifests([PACK_MANIFEST])
    db = Database.open(settings.app_db_path)
    try:
        report = import_master_data(Repositories.create(db), args.data_dir, references, dry_run=args.dry_run)
    except MasterDataImportError as exc:
        print(f"seed-db failed: {exc}", file=sys.stderr)
        for issue in exc.issues:
            print(f"  - {issue}", file=sys.stderr)
        return 1
    finally:
        db.close()
    if report.dry_run:
        print("validation passed (dry run, nothing written): "
              + ", ".join(f"{k}={v}" for k, v in report.rows_read.items()))
        return 0
    for group, counts in report.counts.items():
        print(f"{group:<18}: inserted {counts['inserted']}, already present {counts['already_present']}")
    return 0


def cmd_ingest(_: argparse.Namespace) -> int:
    settings = get_settings()
    db = Database.open(settings.app_db_path)
    try:
        report = IngestionService(Repositories.create(db), SentenceTransformerEmbedder(), settings,
                                  [KnowledgeSource(PACK_MANIFEST)], drafts_dir=settings.knowledge_drafts_dir).build()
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
    seed = sub.add_parser("seed-db", help="import master data CSVs (all-or-nothing)")
    seed.add_argument("--data-dir", type=Path, default=DATA_DIR)
    seed.add_argument("--dry-run", action="store_true", help="validate only; write nothing")
    seed.set_defaults(func=cmd_seed_db)
    sub.add_parser("ingest", help="index the approved knowledge pack").set_defaults(func=cmd_ingest)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
