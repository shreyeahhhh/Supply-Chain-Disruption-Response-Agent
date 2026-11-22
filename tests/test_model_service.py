"""Tests for model artifact and feature-contract validation."""

from types import SimpleNamespace

import pytest

from services import model_service
from services.model_service import _validate_feature_contract


def test_feature_contract_accepts_matching_ordered_names():
    model = SimpleNamespace(n_features_in_=2, feature_names_in_=("a", "b"))

    assert _validate_feature_contract(model, ["a", "b"], "test model") is model


def test_feature_contract_rejects_wrong_width():
    model = SimpleNamespace(n_features_in_=3)

    with pytest.raises(RuntimeError, match="expects 3 features"):
        _validate_feature_contract(model, ["a", "b"], "test model")


def test_feature_contract_rejects_reordered_names():
    model = SimpleNamespace(n_features_in_=2, feature_names_in_=("b", "a"))

    with pytest.raises(RuntimeError, match="names or ordering"):
        _validate_feature_contract(model, ["a", "b"], "test model")


def test_classifier_trigger_fails_closed_without_passed_artifact_gate():
    assert (
        model_service.CLASSIFIER_CAN_TRIGGER_RESOLUTION
        == (
            model_service.CLASSIFIER_TRIGGER_REQUESTED
            and model_service.CLASSIFIER_THRESHOLD_CONSTRAINTS_MET
            and model_service.CLASSIFIER_USES_LEAKAGE_SAFE_FEATURES
        )
    )
    if not model_service.CLASSIFIER_THRESHOLD_CONSTRAINTS_MET:
        assert model_service.CLASSIFIER_CAN_TRIGGER_RESOLUTION is False
