#!/usr/bin/env python3
"""Command-line entry point for artifact checks, indexing, and workflows."""

from __future__ import annotations

import argparse
import json
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd

from config.constants import DATA_PATH, KB_DIR, MODELS_DIR
from services import (
    feedback_service,
    model_service,
    retrieval_service,
    workflow_service,
)


def load_order_from_csv(
    csv_path: Path = DATA_PATH,
    order_idx: int = 0,
) -> dict[str, Any]:
    path = model_service.require_file(csv_path, "demo CSV")
    data = pd.read_csv(path)
    if order_idx < 0 or order_idx >= len(data):
        raise IndexError(
            f"order_idx={order_idx} is outside CSV row range 0..{len(data) - 1}"
        )
    return data.iloc[order_idx].to_dict()


def print_resolution_result(result: dict[str, Any]) -> None:
    print("\n" + "=" * 72)
    print("  SUPPLY CHAIN GENAI AGENT RESULT")
    print("=" * 72)
    print(f"  Order ID            : {result.get('order_id')}")
    print(f"  Disruption Detected : {result.get('disruption_detected')}")
    print(f"  Disruption Prob.    : {result.get('disruption_probability')}")
    print(f"  Risk Band           : {result.get('early_warning_risk_band')}")
    print(f"  Detection Source    : {result.get('detection_source')}")
    print(f"  Exception Signals   : {result.get('exception_signals')}")
    print(f"  Disruption Type     : {result.get('disruption_type')}")
    if result.get("disruption_detected"):
        print(
            "  Severity            : "
            f"{result.get('risk_assessment', {}).get('severity')}"
        )
        print(f"  Recommended Action  : {result.get('recommended_action')}")
        print(f"  Confidence          : {result.get('confidence')}")
        print(f"  Requires HITL       : {result.get('requires_human')}")
        print(f"  Final Decision      : {result.get('final_decision')}")
        print(
            "  Execution Payload   : "
            f"{json.dumps(result.get('execution_payload', {}), indent=2)}"
        )
    print("\nReasoning Trace")
    print("-" * 72)
    for line in result.get("reasoning_trace", []):
        print(f"  {line}")
    print("\nAudit Log")
    print("-" * 72)
    for entry in result.get("audit_log", []):
        print(f"  [{entry['timestamp']}] {entry['agent']}: {entry['message']}")
    print("=" * 72)


def print_artifact_report() -> None:
    print("Artifact check")
    print("-" * 60)
    print(f"MODELS_DIR: {MODELS_DIR}")
    print(f"KB_DIR    : {KB_DIR}")
    print(f"DATA_PATH : {DATA_PATH}")
    for key, value in workflow_service.ensure_required_artifacts().items():
        print(f"{key:32s}: {value}")


def run_index_mode(args: argparse.Namespace) -> None:
    playbook_path = (
        Path(args.playbook) if args.playbook else KB_DIR / "mitigation_playbook.txt"
    )
    index_dir = Path(args.index_dir) if args.index_dir else KB_DIR / "faiss_index"
    retrieval_service.build_faiss_index(
        playbook_path=playbook_path,
        index_dir=index_dir,
    )


def run_resolve_mode(args: argparse.Namespace) -> None:
    order = (
        json.loads(Path(args.order_json).read_text(encoding="utf-8"))
        if args.order_json
        else load_order_from_csv(DATA_PATH, args.order_idx)
    )
    graph = workflow_service.compile_graph()
    order_id = str(
        args.order_id
        or order.get("Order_ID")
        or f"ORDER-{int(datetime.now().timestamp())}"
    )
    result, _, config = workflow_service.invoke_order(
        order,
        order_id=order_id,
        replay_mode=bool(args.replay_mode),
        graph=graph,
    )

    if (
        args.auto_approve
        and result.get("requires_human")
        and not result.get("final_decision")
    ):
        result = graph.invoke(
            workflow_service.Command(
                resume={
                    "approved": True,
                    "action": result.get("recommended_action"),
                }
            ),
            config=config,
        )
    print_resolution_result(result)


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Supply Chain GenAI Agent. No model training is performed here."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser(
        "check",
        help="Check required artifacts and dependency availability.",
    )

    index_parser = subparsers.add_parser(
        "index",
        help="Build a FAISS index from knowledge_base/mitigation_playbook.txt.",
    )
    index_parser.add_argument("--playbook", default=None)
    index_parser.add_argument("--index-dir", default=None)

    resolve_parser = subparsers.add_parser(
        "resolve",
        help="Resolve one order using the GenAI workflow.",
    )
    resolve_parser.add_argument("--order-idx", type=int, default=0)
    resolve_parser.add_argument("--order-json", default=None)
    resolve_parser.add_argument("--order-id", default=None)
    resolve_parser.add_argument(
        "--replay-mode",
        action="store_true",
        help="Treat historical Disruption_Event values as known alert overrides.",
    )
    resolve_parser.add_argument(
        "--auto-approve",
        action="store_true",
        help="Approve a HITL interrupt automatically in CLI/demo mode.",
    )

    feedback_parser = subparsers.add_parser(
        "feedback",
        help="Append an outcome record for future retraining.",
    )
    feedback_parser.add_argument("--order-id", required=True)
    feedback_parser.add_argument("--recommended-action", required=True)
    feedback_parser.add_argument("--actual-action", required=True)
    feedback_parser.add_argument("--actual-delay-days", type=float, required=True)
    feedback_parser.add_argument("--actual-cost-usd", type=float, required=True)
    feedback_parser.add_argument("--predicted-cost-usd", type=float, default=None)
    feedback_parser.add_argument("--notes", default="")
    return parser


def main() -> None:
    args = build_arg_parser().parse_args()
    if args.command == "check":
        print_artifact_report()
    elif args.command == "index":
        run_index_mode(args)
    elif args.command == "resolve":
        run_resolve_mode(args)
    elif args.command == "feedback":
        feedback_service.record_outcome(
            order_id=args.order_id,
            recommended_action=args.recommended_action,
            actual_action=args.actual_action,
            actual_delay_days=args.actual_delay_days,
            actual_cost_usd=args.actual_cost_usd,
            predicted_cost_usd=args.predicted_cost_usd,
            notes=args.notes,
        )
    else:
        raise RuntimeError(f"Unknown command: {args.command}")


if __name__ == "__main__":
    main()
