"""Structural checks for the modular application layout."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.middleware.cors import CORSMiddleware

import cli
from config.constants import MODELS_DIR, ROOT
from main import app
from routers.workflow_routes import _translate_error
from services import workflow_service


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/health"),
        ("GET", "/ready"),
        ("POST", "/resolve"),
        ("POST", "/approve/{thread_id}"),
        ("POST", "/feedback"),
    ],
)
def test_public_route_is_registered_once(method: str, path: str):
    matches = [
        route
        for route in app.routes
        if route.path == path and method in (route.methods or set())
    ]
    assert len(matches) == 1


def test_cors_credentials_never_use_wildcard_origins():
    middleware = next(
        item for item in app.user_middleware if item.cls is CORSMiddleware
    )
    assert middleware.kwargs["allow_credentials"] is True
    assert "*" not in middleware.kwargs["allow_origins"]


@pytest.mark.parametrize(
    ("error", "expected_status"),
    [
        (workflow_service.WorkflowInputError("invalid"), 422),
        (workflow_service.PendingApprovalNotFoundError("missing"), 404),
        (workflow_service.WorkflowConflictError("conflict"), 409),
        (workflow_service.WorkflowUnavailableError("unavailable"), 503),
        (workflow_service.WorkflowExecutionError("failed"), 500),
    ],
)
def test_service_errors_are_translated(error, expected_status):
    assert _translate_error(error).status_code == expected_status


def test_cli_exposes_all_commands():
    parser = cli.build_arg_parser()
    for command in ("check", "index", "resolve", "feedback"):
        assert parser.parse_args([command, *(
            [
                "--order-id",
                "x",
                "--recommended-action",
                "Re-routing",
                "--actual-action",
                "Re-routing",
                "--actual-delay-days",
                "1",
                "--actual-cost-usd",
                "1",
            ]
            if command == "feedback"
            else []
        )]).command == command


def test_legacy_entry_points_were_removed():
    for filename in (
        "api.py",
        "constants.py",
        "supply_chain_genai_agent_groq_hf.py",
    ):
        assert not (Path(ROOT) / filename).exists()


def test_artifact_models_do_not_collide_with_source_models_package():
    assert Path(MODELS_DIR).resolve() != (Path(ROOT) / "models").resolve()


def test_cli_resolve_does_not_eagerly_load_downstream_artifacts(monkeypatch):
    import cli

    args = SimpleNamespace(command="resolve")
    monkeypatch.setattr(cli, "build_arg_parser", lambda: SimpleNamespace(parse_args=lambda: args))
    monkeypatch.setattr(
        cli.model_service,
        "load_cost_predictor",
        lambda: pytest.fail("cost model must be loaded only by the cost node"),
    )
    monkeypatch.setattr(
        cli.retrieval_service,
        "load_vector_store",
        lambda: pytest.fail("vector store must be loaded only by a retrieval node"),
    )
    monkeypatch.setattr(cli, "run_resolve_mode", lambda parsed: None)

    cli.main()


def test_demo_orders_alias_and_output_directory():
    import run_demo

    source = Path(run_demo.__file__).read_text(encoding="utf-8")
    assert '"--orders"' in source
    assert '"--output-dir"' in source
