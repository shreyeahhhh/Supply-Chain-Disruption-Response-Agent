# Baseline repository state (T0)

Recorded on 2026-11-22 before any modification.

## Origin and backup
- **Source:** https://github.com/Parthkh28/supply-chain-genai-agent @ `8936869` ("refactor: restructure repo layout with services, routers, and scripts"). The local copy `D:\p1\League\supply-chain-genai-agent-main` was verified byte-identical to a fresh clone of that commit, apart from CRLF line endings.
- **Untouched backup:** `D:\p1\League\_backup\supply-chain-genai-agent-main-original\` and `D:\p1\League\_backup\supply-chain-genai-agent-main-original.zip`.
  - 61 files; per-file SHA-256 of the backup equals the original (0 mismatches).
  - ZIP CRC test passed.
  - Hashes are in `D:\p1\League\_backup\SHA256SUMS.txt`.
- **Git baseline:** commit `7cc84db` on branch `main` contains exactly these 61 files (`core.autocrlf=false`; all 61 blob hashes verified against the backup). Work continues on branch `brd-v1.3-backend`.
- **Ignored files:** no files matched the original `.gitignore` at baseline time (`git status --ignored` was empty), so nothing was excluded from the baseline.

## Legacy file location (updated 2026-11-25)
- **Where they are now:** the 60 baseline files that were at the repository root are in **`legacy/`**, moved with `git mv`. Contents are unchanged and history is preserved (`git log --follow legacy/<path>`).
- **Not moved:** the root `.gitignore`. Its legacy-specific rules now point to `legacy/…`.
- **Baseline commit:** `7cc84db` is untouched. Checking it out restores the original layout exactly.
- **Root README:** the original root `README.md` is now `legacy/README.md`. The root README describes NEXUS (`backend/`, `frontend/`).
- **Attribution notice:** `legacy/LEGACY_NOTICE.md`.

## Environment
- OS: Windows 11 Home 10.0.26200; Python 3.12.10 (system interpreter).
- Legacy virtual environment, kept outside the repository: `D:\p1\League\_envs\legacy`, installed from the legacy `requirements.txt` (exit 0; `pip check`: no broken requirements).

## Legacy `requirements.txt` (as committed)
```text
# Core data science
pandas==2.3.2
numpy==2.3.2
joblib==1.5.3

# ML — scikit-learn is pinned to the exact version used during model training
# so that pickled calibrated classifiers deserialise without InconsistentVersionWarning.
# Retrain and update this pin whenever you upgrade scikit-learn.
scikit-learn==1.8.0
xgboost==3.2.0
pydantic>=2.0,<3

# RAG + agent stack
langchain>=0.3,<0.4
langchain-community>=0.3,<0.4
langgraph>=0.2,<0.4
faiss-cpu>=1.8,<2
rank_bm25>=0.2,<1

# LLM + embeddings
langchain-groq>=0.2,<0.4         # Groq provider (LLM_PROVIDER=groq)
langchain-openai>=0.2,<0.4   # optional: set LLM_PROVIDER=openai (reads OPENAI_API_KEY)
langchain-huggingface>=0.1,<0.2
sentence-transformers>=3.0,<4

# API layer
fastapi>=0.115,<1
uvicorn[standard]>=0.32,<1

# Environment — load .env files in local dev without manual export
python-dotenv>=1.0,<2

# Testing
pytest>=8.0,<9
httpx>=0.27,<1        # required by FastAPI TestClient
```

## Legacy environment resolved versions (`pip freeze`, 105 packages)
Note: the legacy file pins only some packages. Open ranges resolved to current releases, e.g. `fastapi 0.165.0`, `langgraph 0.3.34`, `langchain-core 0.3.86`, `sentence-transformers 3.4.1`.
```text
aiohappyeyeballs==2.7.1
aiohttp==3.14.5
aiosignal==1.4.0
annotated-doc==0.0.7
annotated-types==0.8.0
anyio==4.16.0
attrs==26.1.0
certifi==2026.11.20
charset-normalizer==3.5.2
click==8.5.1
colorama==0.4.6
dataclasses-json==0.6.7
distro==1.9.0
faiss-cpu==1.16.0
fastapi==0.165.0
filelock==4.3.0
frozenlist==1.8.0
fsspec==2026.9.0
groq==0.37.1
h11==0.16.0
httpcore==1.0.9
httpcore2==2.16.2
httptools==0.9.0
httpx==0.28.1
httpx-sse==0.4.3
httpx2==2.16.2
huggingface_hub==0.36.2
idna==3.20
iniconfig==2.3.1
Jinja2==3.1.6
jiter==0.19.0
joblib==1.5.3
jsonpatch==1.48
jsonpointer==3.12
langchain==0.3.30
langchain-community==0.3.31
langchain-core==0.3.86
langchain-groq==0.3.8
langchain-huggingface==0.1.2
langchain-openai==0.3.35
langchain-text-splitters==0.3.11
langgraph==0.3.34
langgraph-checkpoint==2.1.2
langgraph-prebuilt==0.1.8
langgraph-sdk==0.1.74
langsmith==0.16.0
MarkupSafe==3.0.4
marshmallow==3.26.2
mpmath==1.3.0
multidict==7.2.1
mypy_extensions==1.2.0
networkx==3.7
numpy==2.3.2
openai==2.54.0
opentelemetry-api==1.45.2
orjson==3.13.0
ormsgpack==1.13.1
packaging==25.0
pandas==2.3.2
pillow==13.0.0
pluggy==1.7.0
propcache==0.5.4
pydantic==2.14.4
pydantic-settings==2.16.3
pydantic_core==2.50.5
Pygments==2.21.0
pytest==8.4.2
python-dateutil==4.0.0
python-dotenv==1.2.4
pytz==2026.6
PyYAML==6.0.4
rank-bm25==0.2.2
regex==2026.11.19
requests==2.34.2
requests-toolbelt==1.0.0
safetensors==0.8.0
scikit-learn==1.8.0
scipy==1.18.1
sentence-transformers==3.4.1
setuptools==84.2.1
sniffio==1.3.1
SQLAlchemy==2.1.9
starlette==1.10.0
sympy==1.14.0
tenacity==9.2.1
threadpoolctl==3.8.0
tiktoken==0.14.0
tokenizers==0.22.2
torch==2.15.0
tqdm==4.70.1
transformers==4.57.6
truststore==0.10.5
typing-inspect==0.9.0
typing-inspection==0.4.5
typing_extensions==4.16.0
tzdata==2026.6
urllib3==2.8.0
uuid_utils==0.19.0
uvicorn==0.54.0
watchfiles==1.3.0
websockets==17.4
xgboost==3.2.0
xxhash==3.8.2
yarl==1.25.1
zstandard==0.25.0
```

## File inventory (61 files; 4417 lines of Python)
| Path | Bytes | Lines | SHA-256 (prefix) |
|---|---|---|---|
| `.dockerignore` | 150 | 15 | `78b21d7895beb053…` |
| `.env.example` | 1798 | 39 | `df1482a2373c3a47…` |
| `.gitignore` | 513 | 36 | `85c616bf7d0482c3…` |
| `Dockerfile` | 1900 | 52 | `fe4b35b230481e7e…` |
| `README.md` | 28957 | 876 | `b3e51e8098bc2055…` |
| `cli.py` | 6857 | 200 | `7d9fbcbbea4d72b5…` |
| `config/__init__.py` | 56 | 1 | `857e4fa20669a344…` |
| `config/constants.py` | 6219 | 217 | `ac3f3160cc23ab36…` |
| `data/global_supply_chain_disruption_v1.csv` | 1507589 | - | `c660cb96deafd615…` |
| `main.py` | 1433 | 50 | `c3d507291869f350…` |
| `models/__init__.py` | 53 | 1 | `d36de8259b21133c…` |
| `models/api_models.py` | 3029 | 84 | `ba4bc1e7b53d9d18…` |
| `models/llm_schemas.py` | 1054 | 37 | `6838fa23ba1e5c90…` |
| `notebooks/supply_chain_disruption_cost_model_training.ipynb` | 188464 | - | `103140c9d630942a…` |
| `requirements.txt` | 945 | 35 | `12c8353096783f97…` |
| `routers/__init__.py` | 50 | 1 | `a21f94c627b571ae…` |
| `routers/health_routes.py` | 947 | 31 | `d903ac1aaefa8b4a…` |
| `routers/workflow_routes.py` | 2939 | 76 | `854fd41d5c8839cd…` |
| `run_demo.py` | 5264 | 133 | `9b9b208e2f1cf552…` |
| `scripts/run_notebook_offline.py` | 3512 | 109 | `32a1395ad5384419…` |
| `scripts/validate_artifact_bundle.py` | 3947 | 98 | `0d0f700d90902ff9…` |
| `services/__init__.py` | 52 | 1 | `0549393a82da2bcb…` |
| `services/feature_service.py` | 13031 | 357 | `d42e957a672cc35b…` |
| `services/feedback_service.py` | 1757 | 53 | `c7fb54a69753da1a…` |
| `services/llm_service.py` | 3411 | 105 | `88fd5ed1c121da89…` |
| `services/model_service.py` | 8596 | 220 | `db3d0270de2c3ede…` |
| `services/retrieval_service.py` | 6242 | 183 | `618074a3eb85620b…` |
| `services/workflow_service.py` | 36434 | 1028 | `e591d7480305c811…` |
| `supply_chain_agent_training_outputs/artifact_manifest.json` | 3094 | 37 | `2340c9dbe4962eeb…` |
| `supply_chain_agent_training_outputs/knowledge_base/mitigation_playbook.txt` | 9316 | 376 | `11b6725713137f0b…` |
| `supply_chain_agent_training_outputs/models/active_exception_detector.pkl` | 101614 | - | `c7f54a9a65d1c706…` |
| `supply_chain_agent_training_outputs/models/cost_predictor.pkl` | 402325 | - | `dbba45b274fd479a…` |
| `supply_chain_agent_training_outputs/models/cost_predictor_enhanced.pkl` | 1552675 | - | `a716407912512e7c…` |
| `supply_chain_agent_training_outputs/models/disruption_classifier.pkl` | 95808 | - | `33e6d4c11f5d1825…` |
| `supply_chain_agent_training_outputs/models/disruption_classifier_base_xgb.pkl` | 92023 | - | `ad1b738cbf73961a…` |
| `supply_chain_agent_training_outputs/models/disruption_classifier_calibrated.pkl` | 95808 | - | `33e6d4c11f5d1825…` |
| `supply_chain_agent_training_outputs/models/feature_config.json` | 7677 | 286 | `881bede8dea25d95…` |
| `supply_chain_agent_training_outputs/reports/active_exception_feature_importance.csv` | 380 | - | `b7d6be59c99d6ccd…` |
| `supply_chain_agent_training_outputs/reports/active_exception_final_test_predictions.csv` | 124288 | - | `9ed9e85493c449fc…` |
| `supply_chain_agent_training_outputs/reports/agent_compatible_cost_action_mode_diagnostics.csv` | 709 | - | `482708d25f2fbb78…` |
| `supply_chain_agent_training_outputs/reports/agent_compatible_cost_feature_importance.csv` | 339 | - | `0ce1613ff1b7fda4…` |
| `supply_chain_agent_training_outputs/reports/agent_compatible_cost_final_test_predictions.csv` | 154566 | - | `3213765696578de4…` |
| `supply_chain_agent_training_outputs/reports/classifier_candidate_selection_validation_only.csv` | 961 | - | `e4918ceb163061ff…` |
| `supply_chain_agent_training_outputs/reports/classifier_feature_importance.csv` | 782 | - | `fec62d03ae7dab4d…` |
| `supply_chain_agent_training_outputs/reports/classifier_final_test_predictions.csv` | 141454 | - | `b928c91afdb7881d…` |
| `supply_chain_agent_training_outputs/reports/classifier_validation_threshold_sweep.csv` | 5432 | - | `ea56f1d76a870f23…` |
| `supply_chain_agent_training_outputs/reports/data_quality_report.json` | 561 | 15 | `9af71facce0804a7…` |
| `supply_chain_agent_training_outputs/reports/enhanced_cost_action_mode_diagnostics.csv` | 706 | - | `ec0d2013e9808437…` |
| `supply_chain_agent_training_outputs/reports/enhanced_cost_feature_importance.csv` | 872 | - | `e02e83e2ed1902b5…` |
| `supply_chain_agent_training_outputs/reports/enhanced_cost_final_test_predictions.csv` | 155697 | - | `3cc223d7cf1521b2…` |
| `supply_chain_agent_training_outputs/reports/metrics.json` | 13824 | 352 | `d5e4ea75e7d05f61…` |
| `supply_chain_agent_training_outputs/reports/metrics_summary.csv` | 764 | - | `36a3298fbcf9c0fc…` |
| `supply_chain_model_artifacts.zip` | 807911 | - | `0a0690acc14ee5fe…` |
| `tests/__init__.py` | 0 | 0 | `e3b0c44298fc1c14…` |
| `tests/test_api.py` | 7979 | 206 | `db90b5e305c325b4…` |
| `tests/test_architecture.py` | 3525 | 118 | `23558d0a9f39ff09…` |
| `tests/test_constants.py` | 3623 | 100 | `62c0e568ff0b4a72…` |
| `tests/test_feature_engineering.py` | 10361 | 270 | `0b50eb2dc14e84f9…` |
| `tests/test_llm_provider.py` | 5330 | 149 | `9b69f25acd3662c0…` |
| `tests/test_model_service.py` | 1426 | 41 | `aadaf8d986bf296c…` |
| `tests/test_workflow.py` | 21317 | 548 | `885d93102419dbe0…` |
