"""Run the full agent workflow end to end and save the outputs.

Runs one normal order and several delayed orders through the API app (in-process,
real models and LLM), then approves, rejects and overrides the ones that pause for
human review. Writes demo_output/run_output.json (full results) and
demo_output/summary.md (readable summary).

Usage (PowerShell):
    $env:LLM_PROVIDER = "openai"; $env:OPENAI_MODEL = "gpt-6-luna"
    $env:OPENAI_API_KEY = "<your key>"
    python run_demo.py            # stops after 3 orders pause for review (or --orders)
"""

from __future__ import annotations

import argparse
import json
import os
import warnings
from pathlib import Path

import pandas as pd
from fastapi.testclient import TestClient

warnings.filterwarnings("ignore")

from config.constants import DATA_PATH  # noqa: E402
from main import app  # noqa: E402

DEFAULT_OUT_DIR = Path("demo_output")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--max-orders",
        "--orders",
        dest="max_orders",
        type=int,
        default=12,
        help="max delayed orders to try",
    )
    parser.add_argument("--reviews", type=int, default=3, help="stop once this many orders are pending review")
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUT_DIR,
        help="directory for run_output.json and summary.md",
    )
    args = parser.parse_args()
    out_dir = args.output_dir

    df = pd.read_csv(DATA_PATH)
    order = lambda i: json.loads(df.iloc[i].to_json())  # noqa: E731
    client = TestClient(app)  # no `with`: skips lifespan, graph builds lazily

    record: dict = {
        "llm_provider": os.getenv("LLM_PROVIDER", "groq"),
        "llm_model": os.getenv("OPENAI_MODEL") if os.getenv("LLM_PROVIDER") == "openai" else os.getenv("GROQ_MODEL"),
        "normal": None,
        "delayed": [],
        "reviews": [],
    }
    lines = [
        "# Agent run summary",
        "",
        f"LLM: {record['llm_provider']} / {record['llm_model'] or 'default'}",
        "",
    ]

    # Normal order
    print("Running normal order (row 0)...", flush=True)
    body = client.post("/resolve", json={"order": order(0), "order_id": "demo-normal"}).json()
    record["normal"] = body
    lines += ["## Normal order (row 0)", f"- status: {body['status']}, disruption detected: {body['result']['disruption_detected']}", ""]

    # Delayed orders
    lines += ["## Delayed orders", "", "| row | outcome | severity | action | confidence |", "|---|---|---|---|---|"]
    pending: list[str] = []
    for i in df.index[df.Delay_Days > 0][: args.max_orders].tolist():
        if len(pending) >= args.reviews:
            break
        thread = f"demo-{i}"
        print(f"Running delayed order row {i} (LLM calls take ~15-20s)...", flush=True)
        resp = client.post("/resolve", json={"order": order(i), "order_id": thread})
        if resp.status_code != 200:
            lines.append(f"| {i} | HTTP {resp.status_code} | | | |")
            record["delayed"].append({"row": i, "error": resp.text})
            continue
        body = resp.json()
        record["delayed"].append({"row": i, "response": body})
        if body["status"] == "pending_approval":
            pending.append(thread)
            lines.append(f"| {i} | pending review | {body['severity']} | {body['recommended_action']} | {body['confidence']} |")
        else:
            r = body["result"]
            lines.append(
                f"| {i} | auto-resolved | {r['risk_assessment']['severity']} | {r['final_decision']} | {r['confidence']} |"
            )
    lines.append("")

    # Human review: approve (no action), reject, override
    plan = [
        ("approve, no action", {"approved": True}),
        ("reject", {"approved": False}),
        ("approve with override", {"approved": True, "action": "Expedited Air Freight"}),
    ]
    lines += ["## Human review", ""]
    for thread, (label, payload) in zip(pending, plan):
        print(f"Review: {thread} - {label}...", flush=True)
        resp = client.post(f"/approve/{thread}", json={**payload, "reviewer": "demo"})
        body = resp.json()
        record["reviews"].append({"thread": thread, "case": label, "http": resp.status_code, "response": body})
        result = body.get("result", {})
        decision = (result.get("execution_payload") or {}).get("decision", "none (not executed)")
        lines.append(f"- {thread} - {label}: HTTP {resp.status_code}, status={body.get('status')}, decision={decision}")
    if not pending:
        lines.append("- no order paused for review in this batch")
    lines.append("")

    # Error handling
    unknown = client.post("/approve/does-not-exist", json={"approved": True, "reviewer": "demo"})
    lines += ["## Error handling", f"- approve unknown thread: HTTP {unknown.status_code}", ""]

    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "run_output.json").write_text(json.dumps(record, indent=2, default=str), encoding="utf-8")
    (out_dir / "summary.md").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))
    print(f"\nSaved: {out_dir / 'summary.md'} and {out_dir / 'run_output.json'}")


if __name__ == "__main__":
    main()
