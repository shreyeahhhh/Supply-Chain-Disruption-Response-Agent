"""Reset the local presentation database and reload the official five-case dataset.

Usage (from backend/; see docs/presentation_data.md):
    python scripts/presentation_data.py reset --yes          # stop the backend first
    python cli.py seed-db && python cli.py ingest
    uvicorn main:app --port 8000                             # in another terminal
    python scripts/presentation_data.py load-official        # DEMO-001..DEMO-005 through the HTTP API

* ``reset`` deletes ONLY the local runtime files inside the configured storage directory
  (``app.db``, ``checkpoints.db`` with their ``-wal``/``-shm`` files, and the ``index/`` folder). Source data,
  the knowledge pack, the negative fixtures and every test stay untouched. ``--yes`` is required.
* ``load-official`` submits only the cases listed in ``data/cases/expected_outcomes.json`` under
  ``dataset_scope.official_mvp_cases`` (DEMO-001..DEMO-005). The negative fixtures (DEMO-006 stale evidence,
  DEMO-007 invalid signal) are never submitted; they remain for automated tests. Cases go through the real
  workflow (live Groq), paced so that each run starts with a refilled 8,000-tokens-per-minute window.
* No secret is read or printed by this script; the backend holds the Groq key.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from config.settings import load_settings  # noqa: E402

CASES = BACKEND / "data" / "cases"


def runtime_files(storage: Path) -> list[Path]:
    names = []
    for base in ("app.db", "checkpoints.db"):
        names += [storage / base, storage / f"{base}-wal", storage / f"{base}-shm"]
    return [p for p in names if p.exists()] + ([storage / "index"] if (storage / "index").exists() else [])


def cmd_reset(args) -> int:
    storage = load_settings().storage_dir.resolve()
    targets = runtime_files(storage)
    if not targets:
        print(f"nothing to reset in {storage}")
        return 0
    print(f"storage directory: {storage}")
    for t in targets:
        print(f"  will remove: {t.name}{'/' if t.is_dir() else ''}")
    if not args.yes:
        print("re-run with --yes to delete these local runtime files (stop the backend first)")
        return 1
    for t in targets:
        try:
            shutil.rmtree(t) if t.is_dir() else t.unlink()
        except PermissionError:
            print(f"cannot remove {t.name}: it is in use. Stop the backend (uvicorn) and try again.", file=sys.stderr)
            return 2
    print("reset complete. Next: python cli.py seed-db && python cli.py ingest, then start the backend.")
    return 0


def _post_case(base: str, user: str, path: Path) -> tuple[int, dict]:
    boundary = uuid.uuid4().hex
    body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{path.name}\"\r\n"
            "Content-Type: application/json\r\n\r\n").encode() + path.read_bytes() + f"\r\n--{boundary}--\r\n".encode()
    req = urllib.request.Request(f"{base}/cases", data=body, method="POST", headers={
        "X-User-Id": user, "Content-Type": f"multipart/form-data; boundary={boundary}"})
    try:
        with urllib.request.urlopen(req, timeout=900) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def cmd_load(args) -> int:
    expected = json.loads((CASES / "expected_outcomes.json").read_text(encoding="utf-8"))
    official = expected["dataset_scope"]["official_mvp_cases"]
    files = {c["case_id"]: c["signal_file"] for c in expected["cases"]}
    try:
        urllib.request.urlopen(f"{args.base_url}/health", timeout=5)
    except Exception:
        print(f"the backend is not reachable at {args.base_url}; start it first", file=sys.stderr)
        return 1
    for i, case_id in enumerate(official):
        if i:
            print(f"  pacing {args.pace_seconds:.0f}s for the Groq token window…", flush=True)
            time.sleep(args.pace_seconds)
        started = time.time()
        status, body = _post_case(args.base_url, args.user, CASES / files[case_id])
        pending = (body.get("pending_action") or {})
        print(json.dumps({"case": case_id, "http": status, "status": body.get("status"),
                          "pending": pending.get("kind"), "reason": pending.get("reason_code"),
                          "feasible": len(pending.get("feasible_scenario_ids") or []) or None,
                          "seconds": round(time.time() - started, 1)}), flush=True)
    print("official cases loaded; negative fixtures (DEMO-006, DEMO-007) were not submitted")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    reset = sub.add_parser("reset", help="delete local runtime databases and the vector index")
    reset.add_argument("--yes", action="store_true", help="confirm deletion")
    reset.set_defaults(func=cmd_reset)
    load = sub.add_parser("load-official", help="submit DEMO-001..DEMO-005 through the running backend")
    load.add_argument("--base-url", default="http://localhost:8000")
    load.add_argument("--user", default="U-BIZ-01", help="submitting user (business user or manager)")
    load.add_argument("--pace-seconds", type=float, default=90.0,
                      help="wait between submissions so each run starts with a refilled token window")
    load.set_defaults(func=cmd_load)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
