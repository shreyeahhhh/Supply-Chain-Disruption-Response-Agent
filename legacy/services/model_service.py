"""Runtime model configuration, artifact checks, and cached model loading."""

from __future__ import annotations

import json
import logging
import os
from functools import lru_cache
from numbers import Integral
from pathlib import Path
from typing import Any

import joblib

from config.constants import (
    DATA_PATH,
    DEFAULT_CLASSIFIER_FEATURES,
    DEFAULT_COST_FEATURE_KEY,
    DEFAULT_COST_MODEL_FEATURES,
    DEFAULT_COST_MODEL_FILENAME,
    DEFAULT_DISRUPTION_PROB_THRESHOLD,
    DEFAULT_ENHANCED_COST_MODEL_FEATURES,
    DEFAULT_PRODUCT_CRITICALITY_MAP,
    DEFAULT_ROUTE_RISK_MAP,
    KB_DIR,
    LEAKAGE_PRONE_FEATURES,
    LEGACY_COST_FEATURE_KEY,
    LEGACY_COST_MODEL_FILENAME,
    MODELS_DIR,
)

logger = logging.getLogger("supply_chain_genai_agent")


def load_feature_config(models_dir: Path = MODELS_DIR) -> dict[str, Any]:
    """Load feature_config.json produced by the training notebook."""
    path = models_dir / "feature_config.json"
    if not path.exists():
        logger.warning(
            "feature_config.json not found at %s. Using built-in fallback feature lists.",
            path,
        )
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


FEATURE_CONFIG = load_feature_config()
ARTIFACT_BUNDLE_VERSION = str(FEATURE_CONFIG.get("version", "missing"))
ARTIFACT_CONTRACT_CURRENT = ARTIFACT_BUNDLE_VERSION == "v3_artifact_contract"
if FEATURE_CONFIG and not ARTIFACT_CONTRACT_CURRENT:
    logger.warning(
        "Loaded legacy artifact bundle %s. Runtime compatibility checks remain "
        "enabled, but retrain with the current notebook before treating the "
        "bundle as v3-validated.",
        ARTIFACT_BUNDLE_VERSION,
    )

DISRUPTION_PROB_THRESHOLD: float = float(
    FEATURE_CONFIG.get("disruption_probability_threshold", DEFAULT_DISRUPTION_PROB_THRESHOLD)
)
CLASSIFIER_TRIGGER_REQUESTED = (
    os.getenv("SUPPLY_CHAIN_CLASSIFIER_CAN_TRIGGER_RESOLUTION", "0").strip().lower()
    in {"1", "true", "yes", "y"}
)
CLASSIFIER_THRESHOLD_CONSTRAINTS_MET = (
    FEATURE_CONFIG.get("threshold_constraints_met") is True
)
CLASSIFIER_USES_LEAKAGE_SAFE_FEATURES = (
    FEATURE_CONFIG.get("use_leakage_safe_classifier") is True
)
CLASSIFIER_CAN_TRIGGER_RESOLUTION = (
    CLASSIFIER_TRIGGER_REQUESTED
    and CLASSIFIER_THRESHOLD_CONSTRAINTS_MET
    and CLASSIFIER_USES_LEAKAGE_SAFE_FEATURES
)
if CLASSIFIER_TRIGGER_REQUESTED and not CLASSIFIER_CAN_TRIGGER_RESOLUTION:
    logger.warning(
        "Classifier hard triggering was requested but remains disabled because "
        "the artifact does not record both a passed precision/recall threshold "
        "gate and leakage-safe classifier features."
    )
ROUTE_RISK_MAP: dict[str, float] = dict(
    FEATURE_CONFIG.get("route_risk_map", DEFAULT_ROUTE_RISK_MAP)
)
PRODUCT_CRITICALITY_MAP: dict[str, float] = dict(
    FEATURE_CONFIG.get("product_criticality_map", DEFAULT_PRODUCT_CRITICALITY_MAP)
)
ROUTE_COST_REFERENCE_STATS: dict[str, dict[str, float]] = dict(
    FEATURE_CONFIG.get("route_cost_reference_stats", {})
)
CLASSIFIER_FEATURES: list[str] = list(
    FEATURE_CONFIG.get("classifier_features_active", DEFAULT_CLASSIFIER_FEATURES)
)

_leaky_active_features = sorted(set(CLASSIFIER_FEATURES) & LEAKAGE_PRONE_FEATURES)
if _leaky_active_features:
    logger.warning(
        "Active classifier features include likely post-event/leakage fields: %s. "
        "Retrain with USE_LEAKAGE_SAFE_CLASSIFIER=True for real-time inference.",
        _leaky_active_features,
    )

COST_MODEL_FILENAME = str(
    FEATURE_CONFIG.get("active_cost_model_filename", DEFAULT_COST_MODEL_FILENAME)
)
COST_FEATURE_KEY = str(
    FEATURE_CONFIG.get("active_cost_feature_key", DEFAULT_COST_FEATURE_KEY)
)
COST_MODEL_FEATURES: list[str] = list(
    FEATURE_CONFIG.get(COST_FEATURE_KEY, DEFAULT_COST_MODEL_FEATURES)
)
if COST_FEATURE_KEY == DEFAULT_COST_FEATURE_KEY and not FEATURE_CONFIG.get(COST_FEATURE_KEY):
    COST_MODEL_FEATURES = list(DEFAULT_ENHANCED_COST_MODEL_FEATURES)

ALL_EXPECTED_FEATURES = sorted(
    set(CLASSIFIER_FEATURES)
    | set(DEFAULT_CLASSIFIER_FEATURES)
    | set(COST_MODEL_FEATURES)
    | set(DEFAULT_COST_MODEL_FEATURES)
    | set(DEFAULT_ENHANCED_COST_MODEL_FEATURES)
)


def get_cost_model_features() -> list[str]:
    """Return the active cost feature list, including any legacy fallback switch."""
    return COST_MODEL_FEATURES


def require_file(path: Path, purpose: str) -> Path:
    if not path.exists():
        raise FileNotFoundError(
            f"Missing {purpose}: {path}\n"
            "Run supply_chain_disruption_cost_model_training.ipynb first, then place/copy "
            "the output artifacts in the project or set SUPPLY_CHAIN_MODELS_DIR "
            "and SUPPLY_CHAIN_KB_DIR."
        )
    return path


def _validate_feature_contract(model, features: list[str], model_name: str):
    """Fail early when an artifact and feature_config.json disagree."""
    expected_count = getattr(model, "n_features_in_", None)
    if isinstance(expected_count, Integral) and int(expected_count) != len(features):
        raise RuntimeError(
            f"{model_name} expects {int(expected_count)} features, but runtime "
            f"configuration defines {len(features)}. Restore the feature_config.json "
            "created with this model or retrain the artifacts together."
        )
    expected_names = getattr(model, "feature_names_in_", None)
    if expected_names is not None:
        artifact_features = [str(name) for name in expected_names]
        if artifact_features != features:
            raise RuntimeError(
                f"{model_name} feature names or ordering do not match runtime "
                "configuration. Restore the feature_config.json created with this "
                "model or retrain the artifacts together."
            )
    return model


@lru_cache(maxsize=1)
def load_disruption_classifier():
    path = require_file(MODELS_DIR / "disruption_classifier.pkl", "disruption classifier")
    logger.info("Loading disruption classifier from %s", path)
    model = joblib.load(path)
    return _validate_feature_contract(model, CLASSIFIER_FEATURES, "disruption classifier")


@lru_cache(maxsize=1)
def load_cost_predictor():
    global COST_MODEL_FILENAME, COST_FEATURE_KEY, COST_MODEL_FEATURES, ALL_EXPECTED_FEATURES

    primary = MODELS_DIR / COST_MODEL_FILENAME
    if primary.exists():
        logger.info("Loading cost predictor from %s", primary)
        model = joblib.load(primary)
        return _validate_feature_contract(model, COST_MODEL_FEATURES, "cost predictor")

    fallback = MODELS_DIR / LEGACY_COST_MODEL_FILENAME
    if COST_MODEL_FILENAME != LEGACY_COST_MODEL_FILENAME and fallback.exists():
        logger.warning(
            "Cost predictor %s not found. Falling back to %s with the agent-compatible feature set.",
            primary,
            LEGACY_COST_MODEL_FILENAME,
        )
        COST_MODEL_FILENAME = LEGACY_COST_MODEL_FILENAME
        COST_FEATURE_KEY = LEGACY_COST_FEATURE_KEY
        COST_MODEL_FEATURES = list(
            FEATURE_CONFIG.get(COST_FEATURE_KEY, DEFAULT_COST_MODEL_FEATURES)
        )
        ALL_EXPECTED_FEATURES = sorted(
            set(CLASSIFIER_FEATURES)
            | set(DEFAULT_CLASSIFIER_FEATURES)
            | set(COST_MODEL_FEATURES)
            | set(DEFAULT_COST_MODEL_FEATURES)
            | set(DEFAULT_ENHANCED_COST_MODEL_FEATURES)
        )
        model = joblib.load(fallback)
        return _validate_feature_contract(model, COST_MODEL_FEATURES, "cost predictor")

    require_file(primary, "cost predictor")
    return joblib.load(primary)


def model_artifact_report() -> dict[str, bool]:
    """Return model and data artifact availability without loading them."""
    return {
        "models_dir_exists": MODELS_DIR.exists(),
        "disruption_classifier": (MODELS_DIR / "disruption_classifier.pkl").exists(),
        "cost_predictor": (MODELS_DIR / COST_MODEL_FILENAME).exists(),
        "feature_config": (MODELS_DIR / "feature_config.json").exists(),
        "artifact_contract_current": ARTIFACT_CONTRACT_CURRENT,
        "classifier_trigger_requested": CLASSIFIER_TRIGGER_REQUESTED,
        "classifier_threshold_constraints_met": CLASSIFIER_THRESHOLD_CONSTRAINTS_MET,
        "classifier_uses_leakage_safe_features": CLASSIFIER_USES_LEAKAGE_SAFE_FEATURES,
        "classifier_trigger_effective": CLASSIFIER_CAN_TRIGGER_RESOLUTION,
        "kb_dir_exists": KB_DIR.exists(),
        "mitigation_playbook": (KB_DIR / "mitigation_playbook.txt").exists(),
        "data_path": DATA_PATH.exists(),
    }
