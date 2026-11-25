"""Validate the published training directory and its distributable ZIP."""

from __future__ import annotations

import hashlib
import json
import zipfile
from pathlib import Path

import joblib


ROOT = Path(__file__).resolve().parents[1]
BUNDLE_DIR = ROOT / "supply_chain_agent_training_outputs"
ZIP_PATH = ROOT / "supply_chain_model_artifacts.zip"
MANIFEST_PATH = BUNDLE_DIR / "artifact_manifest.json"


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def main() -> None:
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    if manifest["bundle_version"] != "v3_artifact_contract":
        raise RuntimeError(f"Unexpected bundle version: {manifest['bundle_version']}")

    declared = set(manifest["files"])
    actual_all = {
        path.relative_to(BUNDLE_DIR).as_posix()
        for path in BUNDLE_DIR.rglob("*")
        if path.is_file() and path != MANIFEST_PATH
    }
    runtime_generated = {
        "knowledge_base/faiss_index/index.faiss",
        "knowledge_base/faiss_index/index.pkl",
    }
    unexpected_runtime_files = actual_all - declared - runtime_generated
    if unexpected_runtime_files:
        raise RuntimeError(f"Unexpected unmanifested files: {sorted(unexpected_runtime_files)}")
    actual = actual_all - runtime_generated
    if actual != declared:
        raise RuntimeError(
            f"Manifest file-set mismatch; missing={sorted(declared - actual)}, "
            f"extra={sorted(actual - declared)}"
        )
    for relative_path, expected_hash in manifest["files"].items():
        actual_hash = sha256_bytes((BUNDLE_DIR / relative_path).read_bytes())
        if actual_hash != expected_hash:
            raise RuntimeError(f"Hash mismatch: {relative_path}")

    feature_config = json.loads(
        (BUNDLE_DIR / "models" / "feature_config.json").read_text(encoding="utf-8")
    )
    if feature_config["version"] != "v3_artifact_contract":
        raise RuntimeError("feature_config.json is not a v3 artifact contract")

    model_contracts = {
        "disruption_classifier.pkl": "classifier_features_active",
        "cost_predictor.pkl": "cost_model_features_agent_compatible",
        "cost_predictor_enhanced.pkl": "cost_model_features_enhanced",
    }
    for filename, feature_key in model_contracts.items():
        model = joblib.load(BUNDLE_DIR / "models" / filename)
        actual_features = list(model.feature_names_in_)
        expected_features = feature_config[feature_key]
        if actual_features != expected_features:
            raise RuntimeError(f"Ordered feature contract mismatch: {filename}")

    expected_zip_members = {
        f"{BUNDLE_DIR.name}/artifact_manifest.json",
        *(f"{BUNDLE_DIR.name}/{path}" for path in declared),
    }
    with zipfile.ZipFile(ZIP_PATH, "r") as archive:
        if archive.testzip() is not None:
            raise RuntimeError("ZIP CRC validation failed")
        actual_zip_members = {name for name in archive.namelist() if not name.endswith("/")}
        if actual_zip_members != expected_zip_members:
            raise RuntimeError(
                f"ZIP file-set mismatch; missing={sorted(expected_zip_members - actual_zip_members)}, "
                f"extra={sorted(actual_zip_members - expected_zip_members)}"
            )
        for member in actual_zip_members:
            relative_path = member.removeprefix(f"{BUNDLE_DIR.name}/")
            disk_hash = sha256_bytes((BUNDLE_DIR / relative_path).read_bytes())
            if sha256_bytes(archive.read(member)) != disk_hash:
                raise RuntimeError(f"ZIP content differs from published file: {relative_path}")

    print(f"bundle_version={manifest['bundle_version']}")
    print(f"manifest_files={len(declared)}")
    print(f"zip_files={len(expected_zip_members)}")
    print("hashes=ok")
    print("ordered_feature_contracts=ok")
    print("zip_integrity=ok")


if __name__ == "__main__":
    main()
