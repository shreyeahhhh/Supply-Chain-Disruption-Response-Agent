"""Separate, resettable walkthrough dataset for presenting NEXUS (the official five cases are never touched).

The walkthrough runs on its own backend instance with its own storage directory (default
``backend/storage_walkthrough``, gitignored), so the official presentation database in ``backend/storage`` is
never read or written. See ``docs/walkthrough_environment.md`` for the full procedure.

Usage (from backend/, with SUPPLY_CHAIN_STORAGE_DIR pointing at the walkthrough storage):
    python scripts/walkthrough_data.py reset --yes      # stop the walkthrough backend first
    python cli.py seed-db && python cli.py ingest       # master data + knowledge index for this storage
    uvicorn main:app --port 8002                        # walkthrough backend
    python scripts/walkthrough_data.py prepare          # WALK-101..104 through the HTTP API
    python scripts/walkthrough_data.py status           # verify the prepared states

Every state is created through the real workflow and permitted API calls: case submission (POST /cases), the
manager's approval (POST /runs/{id}/decision), a recorded Domain Expert consultation and a further-review close
(POST /runs/{id}/manual-review...). Nothing is inserted into the database directly, no graph node is skipped,
and the script never forces a route: when the live workflow lands somewhere unexpected it reports that and
leaves the case as it is. No secret is read or printed; the backend holds the Groq key.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(BACKEND / "scripts"))

from config.settings import load_settings  # noqa: E402
from presentation_data import _post_case, runtime_files  # noqa: E402

SIGNALS = BACKEND / "data" / "walkthrough"
WALKTHROUGH_DIRNAME = "storage_walkthrough"
MANAGER, EXPERT = "U-MGR-01", "U-EXP-01"

# What each prepared case is for, the state it should reach, and the permitted follow-up action.
PLAN = [
    {"case": "WALK-101", "file": "WALK-101_approved.json", "expect": "completed",
     "purpose": "approved plan with a final report and a recorded approval"},
    {"case": "WALK-102", "file": "WALK-102_further_review.json", "expect": "manual_review", "reason": "insufficient_feasible_scenarios",
     "purpose": "open further review (failed spend checks) with a recorded Domain Expert consultation"},
    {"case": "WALK-103", "file": "WALK-103_closed_review.json", "expect": "closed", "reason": "insufficient_feasible_scenarios",
     "purpose": "further review closed by the manager (failed delivery-date checks), recorded with a reason"},
    {"case": "WALK-104", "file": "WALK-104_awaiting_approval.json", "expect": "awaiting_approval",
     "purpose": "left awaiting a manager decision, ready for the live approval"},
]


def _request(base: str, method: str, path: str, user: str, body: dict | None = None) -> tuple[int, dict | list]:
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(f"{base}{path}", data=data, method=method,
                                 headers={"X-User-Id": user, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=900) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def _storage() -> Path:
    return load_settings().storage_dir.resolve()


def _is_walkthrough_storage(path: Path) -> bool:
    return path.name == WALKTHROUGH_DIRNAME


def _runs(base: str) -> list[dict]:
    status, runs = _request(base, "GET", "/runs?limit=200", MANAGER)
    if status != 200 or not isinstance(runs, list):
        raise SystemExit(f"cannot list runs at {base} (HTTP {status})")
    return runs


def _guard_backend(base: str) -> list[dict]:
    """Refuse to touch a backend that holds the official cases (it is not the walkthrough instance)."""
    try:
        urllib.request.urlopen(f"{base}/health", timeout=5)
    except Exception:
        raise SystemExit(f"the walkthrough backend is not reachable at {base}; start it first") from None
    runs = _runs(base)
    official = sorted({r["case_id"] for r in runs if (r.get("case_id") or "").startswith("DEMO-")})
    if official:
        raise SystemExit(f"{base} holds official cases ({', '.join(official)}); this is not the walkthrough backend. Nothing was changed.")
    return runs


def cmd_reset(args) -> int:
    storage = _storage()
    if not _is_walkthrough_storage(storage):
        print(f"refusing to reset {storage}: the walkthrough storage directory must be named '{WALKTHROUGH_DIRNAME}'. "
              "Set SUPPLY_CHAIN_STORAGE_DIR to it first. The official dataset is reset with presentation_data.py.", file=sys.stderr)
        return 1
    targets = runtime_files(storage)
    if not targets:
        print(f"nothing to reset in {storage}")
        return 0
    print(f"walkthrough storage: {storage}")
    for t in targets:
        print(f"  will remove: {t.name}{'/' if t.is_dir() else ''}")
    if not args.yes:
        print("re-run with --yes to delete these walkthrough runtime files (stop the walkthrough backend first)")
        return 1
    for t in targets:
        try:
            shutil.rmtree(t) if t.is_dir() else t.unlink()
        except PermissionError:
            print(f"cannot remove {t.name}: it is in use. Stop the walkthrough backend and try again.", file=sys.stderr)
            return 2
    print("reset complete. Next: python cli.py seed-db && python cli.py ingest, then start the walkthrough backend.")
    return 0


def _detail(base: str, run_id: str) -> dict:
    status, d = _request(base, "GET", f"/runs/{run_id}", MANAGER)
    if status != 200 or not isinstance(d, dict):
        raise SystemExit(f"cannot read run {run_id} (HTTP {status})")
    return d


RATE_LIMIT_WAIT_S = 75


def _settle_rate_limit(base: str, d: dict, tries: int = 2) -> tuple[dict, list[str]]:
    """If the model provider's rate limit stopped drafting, ask for new plans through the permitted
    further-review action (as a manager would), after letting the token window refill. Never changes a route
    that the deterministic validation decided."""
    notes: list[str] = []
    while tries > 0 and d["status"] == "manual_review":
        pa = d.get("pending_action") or {}
        if pa.get("reason_code") != "rate_limited" or "regenerate" not in (pa.get("allowed_actions") or []):
            break
        tries -= 1
        print(f"  {d.get('case_id')}: drafting hit the rate limit; waiting {RATE_LIMIT_WAIT_S}s, then 'Draft new plans'", flush=True)
        time.sleep(RATE_LIMIT_WAIT_S)
        status, _ = _request(base, "POST", f"/runs/{d['run_id']}/manual-review", MANAGER, {
            "action": "regenerate",
            "rationale": "Walkthrough preparation: the previous drafting attempt hit the model provider's rate limit; drafting again."})
        notes.append(f"redrafted after rate limit (HTTP {status})")
        d = _detail(base, d["run_id"])
    return d, notes


def _closed_review_reason(base: str, run_id: str) -> str | None:
    _, h = _request(base, "GET", f"/runs/{run_id}/history", MANAGER)
    cases = (h or {}).get("review_cases", []) if isinstance(h, dict) else []
    return cases[-1].get("reason_code") if cases else None


def _follow_up(base: str, case: str, d: dict) -> str:
    """The permitted action that brings a case to its prepared state; never forces a route."""
    d, notes = _settle_rate_limit(base, d)
    result = _action(base, case, d)
    return "; ".join([*notes, result])


def _action(base: str, case: str, d: dict) -> str:
    pa = d.get("pending_action") or {}
    if case == "WALK-101":
        if d["status"] != "awaiting_approval":
            return f"not approved: the workflow stopped at '{d['status']}' instead of awaiting approval"
        ranking = sorted((d.get("comparison") or {}).get("ranking") or [], key=lambda r: r["rank"])
        eligible = pa.get("feasible_scenario_ids") or d.get("feasible_scenario_ids") or []
        choice = next((r["scenario_id"] for r in ranking if r["scenario_id"] in eligible), eligible[0] if eligible else None)
        if not choice:
            return "not approved: no eligible plan"
        status, _ = _request(base, "POST", f"/runs/{d['run_id']}/decision", MANAGER, {
            "decision": "approve", "scenario_id": choice,
            "rationale": "Walkthrough preparation: eligible plan, arrives before the required date and within the approved spend limit."})
        return f"approved {choice} (HTTP {status})"
    if case == "WALK-102":
        if d["status"] != "manual_review" or pa.get("reason_code") != "insufficient_feasible_scenarios":
            return f"no consultation: the case is '{d['status']}', not in further review"
        status, _ = _request(base, "POST", f"/runs/{d['run_id']}/manual-review/consultations", MANAGER, {
            "consulted_user_id": EXPERT,
            "notes": "Walkthrough preparation: the supplier policy allows no exception to the approved spend limit; a higher limit needs a new approval."})
        return f"consultation with {EXPERT} recorded (HTTP {status})"
    if case == "WALK-103":
        if d["status"] != "manual_review" or pa.get("reason_code") != "insufficient_feasible_scenarios" or "close" not in (pa.get("allowed_actions") or []):
            return f"not closed: the case is '{d['status']}' and close is not currently allowed"
        status, _ = _request(base, "POST", f"/runs/{d['run_id']}/manual-review", MANAGER, {
            "action": "close", "rationale": "Walkthrough preparation: no approved supply arrives by the required date; closed and handled outside the case."})
        return f"closed (HTTP {status})"
    return "left as submitted"


def cmd_prepare(args) -> int:
    runs = _guard_backend(args.base_url)
    existing = {r["case_id"] for r in runs if r.get("case_id")}
    todo = [p for p in PLAN if p["case"] not in existing]
    if len(todo) < len(PLAN):
        print(f"already present (skipped): {', '.join(sorted(existing & {p['case'] for p in PLAN}))}. Reset for a clean dataset.")
    for i, p in enumerate(todo):
        if i:
            print(f"  pacing {args.pace_seconds:.0f}s for the Groq token window...", flush=True)
            time.sleep(args.pace_seconds)
        started = time.time()
        status, body = _post_case(args.base_url, args.user, SIGNALS / p["file"])
        if status != 201:
            print(json.dumps({"case": p["case"], "http": status, "error": body.get("error_code"), "message": body.get("message")}), flush=True)
            continue
        d = _detail(args.base_url, body["run_id"])
        action = _follow_up(args.base_url, p["case"], d)
        after = _detail(args.base_url, body["run_id"])["status"]
        print(json.dumps({"case": p["case"], "submitted": body.get("status"), "action": action, "now": after,
                          "expected": p["expect"], "ok": after == p["expect"], "seconds": round(time.time() - started, 1)}), flush=True)
    return cmd_status(args)


def cmd_status(args) -> int:
    runs = _guard_backend(args.base_url)
    by_case = {r["case_id"]: r for r in runs if r.get("case_id")}
    ok_all = True
    print(f"walkthrough backend: {args.base_url}")
    for p in PLAN:
        r = by_case.get(p["case"])
        if not r:
            print(f"  {p['case']}: MISSING ({p['purpose']})")
            ok_all = False
            continue
        d = _detail(args.base_url, r["run_id"])
        _, h = _request(args.base_url, "GET", f"/runs/{r['run_id']}/history", MANAGER)
        h = h if isinstance(h, dict) else {}
        infeasible = sum(1 for s in d.get("scenarios", []) if s.get("validation_status") == "infeasible")
        feasible = len(d.get("feasible_scenario_ids") or [])
        evidence = len((d.get("evidence") or {}).get("items") or [])
        line = (f"{d['status']:<18} plans {len(d.get('scenarios', []))} (eligible {feasible}, failing checks {infeasible}) | "
                f"evidence passages {evidence} | decisions {len(h.get('decisions', []))} | consultations {len(h.get('consultations', []))} | "
                f"report {'yes' if d.get('report_available') else 'no'}")
        reason = None
        if "reason" in p:
            reason = ((d.get("pending_action") or {}).get("reason_code") if d["status"] == "manual_review"
                      else _closed_review_reason(args.base_url, r["run_id"]))
            line += f" | review reason {reason}"
        good = d["status"] == p["expect"] and ("reason" not in p or reason == p["reason"]) and             (p["expect"] == "closed" or len(d.get("scenarios", [])) >= 2)
        ok_all &= good
        print(f"  {p['case']}: {line}  [{'OK' if good else 'expected ' + p['expect'] + (' / ' + p['reason'] if 'reason' in p else '')}]")
    print("all prepared states as expected" if ok_all else "some states differ; see above (live model output varies; reset and prepare again if needed)")
    return 0 if ok_all else 3


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    reset = sub.add_parser("reset", help="delete the walkthrough runtime databases and vector index")
    reset.add_argument("--yes", action="store_true", help="confirm deletion")
    reset.set_defaults(func=cmd_reset)
    for name, func, text in (("prepare", cmd_prepare, "create WALK-101..104 through the running walkthrough backend"),
                             ("status", cmd_status, "verify the prepared walkthrough states")):
        p = sub.add_parser(name, help=text)
        p.add_argument("--base-url", default=os.environ.get("NEXUS_WALKTHROUGH_URL", "http://localhost:8002"))
        p.add_argument("--user", default="U-BIZ-01", help="submitting user (business user)")
        p.add_argument("--pace-seconds", type=float, default=90.0, help="wait between submissions for the Groq token window")
        p.set_defaults(func=func)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
