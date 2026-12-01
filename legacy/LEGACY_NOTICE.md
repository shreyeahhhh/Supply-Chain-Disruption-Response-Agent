# Legacy baseline (not part of NEXUS)

This folder holds the **original repository this project started from**, with its contents unchanged:

- **Source:** https://github.com/Parthkh28/supply-chain-genai-agent, commit `8936869`.
- **Author:** that repository's original author. All credit for these files belongs to them.
- **Baseline commit in this repository:** `8a61e68`, "Baseline: original supply-chain-genai-agent repository (unmodified)". Git history is preserved; the files were moved here with `git mv`, so `git log --follow legacy/<path>` shows their full history.
- **Integrity record:** kept in Git history: `git show feceb8c:docs/baseline_repository_state.md`.

**These files are not used by NEXUS.** The NEXUS application, built against BRD v1.3, lives in `backend/` and `frontend/` at the repository root.

Legacy capabilities include an XGBoost disruption classifier, a cost regressor, Kaggle replay mode and the original README. These are **not features of NEXUS**, and NEXUS makes no claim to them.

`legacy/README.md` is the original project's README, kept as it was. It was the repository's root README until NEXUS replaced it. Paths and commands in it refer to the original layout, with these files at the repository root.
