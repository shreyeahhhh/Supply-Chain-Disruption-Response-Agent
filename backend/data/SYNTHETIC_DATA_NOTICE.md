# Synthetic data notice

Everything under `backend/data/`, `backend/knowledge_pack/` and `backend/tests/fixtures/knowledge/`
is **fully synthetic**, created for the Supply Chain Disruption Response Agent prototype (BRD v1.3 §7:
"Only synthetic or explicitly approved training data may be used").

- Company, supplier, product, route and document names are fictional and carry the suffix
  "(synthetic)". Any resemblance to real organisations is unintended.
- Users are role placeholders (`U-MGR-01` …); no personal data is included.
- Prices, quantities, lead times and dates are invented and chosen to produce known test outcomes.
- No credentials or API keys are stored in these files.
- Master data is consistent with the approved knowledge pack; `tests/dataset/` verifies this.
