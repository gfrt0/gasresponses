# Provenance

How the curated `fact_checks/*.json` registry entries were assembled. These
scripts are kept for transparency and are **not** part of the table build
(`../build_table.py`); they require web scraping, an LLM fact-check step, and
manual legal-gazette overrides, and are not expected to re-run cleanly. They
also reference the original paper repo's package layout (`src_data`), not this
repository's.

- `ingest_bruegel.py` — parses Bruegel's *National policies to shield consumers
  from rising energy prices* spreadsheet into 2022 retail fuel-tax measures.
- `ingest_thinkeuropa.py` — extracts the 2026 measures embedded in the
  ThinkEuropa explainer page; produces `temporary_cuts_2026.csv` (included here).
- `merge_factchecks.py` — merges the per-country LLM fact-check JSONs over the
  parsed registry, with fact-checks taking priority.
- `classify_registry.py` — one-off pass that added `policy_type` and
  `policy_short_label` to each fact-check JSON.

The verified end product of this chain is the set of JSONs in `../fact_checks/`.
From those, `../build_table.py` deterministically emits the flat
machine-readable registry `../output/registry.csv` (plus the LaTeX tables). The
flat `temporary_cuts.csv` that `merge_factchecks.py` writes into the paper
repo's data tree is *not* a deliverable here and has been superseded by
`../output/registry.csv`.
