# gasresponses

[![DOI](https://zenodo.org/badge/1252297311.svg)](https://doi.org/10.5281/zenodo.20428415)

Cross-country registry of **fuel-price policy responses** during the 2022 and
2026 European energy-price episodes.

For each EU country and episode the registry records the type of retail
fuel-price measure (excise/VAT cut, margin or price cap, targeted transfer,
administered price regime, biofuel mandate, or none) and its at-pump magnitude.
It is designed for screening "clean" donor countries — those with no at-pump
intervention during an event window — in pass-through and policy-evaluation work.

## Periods covered

Each episode is anchored on the Italian excise-cut date and observed over a
63-day pre / 45-day post event window:

- **2022 episode** — Russia/Ukraine energy-price spike. Italian cut: DL 21/2022,
  in force from **22 March 2022**. Observation window ≈ **18 January – 6 May 2022**.
- **2026 episode** — Strait of Hormuz oil-price shock. Italian cut: DL 33/2026,
  **19 March – 30 April 2026**. Observation window ≈ **15 January – 3 May 2026**.

A country's measure enters the registry for an episode if it overlaps that
window. Coverage is EU-27 + UK (28 entities).

## Machine-readable registry (`temporary_cuts.csv`)

`temporary_cuts.csv` is the flat, machine-readable cross-country cuts registry
(Bruegel/ThinkEuropa parsed measures with the fact-check overlay merged in). It
is what downstream donor-screening code consumes to decide which countries are
"clean" donors for a given event window. Downstream replication code should
fetch it from here rather than vendoring a copy.

## Reproduce the table

The table is built deterministically from the curated per-country fact-check
JSONs in [`fact_checks/`](fact_checks/) (stdlib only, no dependencies):

```bash
python build_table.py
```

This writes `output/app_registry_summary.tex` (a LaTeX summary table), the
per-episode longtables `output/app_registry_{2022,2026}.tex`, and refreshes the
markdown table below.

## Provenance

The `fact_checks/*.json` are curated: parsed from public trackers, fact-checked
against national legal gazettes and ministry communications, then hand-verified.
The assembly scripts (web scrapers, LLM fact-check merge, classification) are
kept in [`provenance/`](provenance/) for transparency but are **not** part of
the one-shot table build — they require web scraping, an LLM step, and manual
gazette overrides, and are not expected to re-run cleanly. See
[`provenance/README.md`](provenance/README.md).

## The registry

<!--TABLE-->
| Country | 2022 type | 2022 c/L | 2026 type | 2026 c/L |
|---|---|---|---|---|
| `AT` | T | – / – | E+M | 10.0 / 10.0 |
| `BE` | E | 17.5 / 17.5 | – | – / – |
| `BG` | T | – / – | T | – / – |
| `CY` | E | 8.3 / 8.3 | E | 9.9 / 7.1 |
| `CZ` | E | 7.4 / 7.4 | E | 10.0 / 10.0 |
| `DE` | E | 35.2 / 16.7 | E | 17.0 / 17.0 |
| `DK` | T | – / – | – | – / – |
| `EE` | E | – / 14.5 | – | – / – |
| `ES` | E | 20.0 / 20.0 | E+V | 29.0 / 23.0 |
| `FI` | B | 5.0 / 12.0 | E | 2.7 / 2.4 |
| `FR` | E | 20.0 / 20.0 | P | – / – |
| `GR` | T | – / – | E | 20.0 / 20.0 |
| `HR` | M | 30.0 / 36.0 | M | 9.0 / 13.0 |
| `HU` | M | 41.0 / 56.0 | E | 6.2 / 6.6 |
| `IE` | E | 20.0 / 15.0 | E | 27.0 / 32.0 |
| `IT` | E | 30.5 / 30.5 | E | 21.3 / 24.4 |
| `LT` | – | – / – | E | 6.0 / 6.0 |
| `LU` | E | 7.5 / 7.5 | – | – / – |
| `LV` | B | 10.0 / 10.0 | E | – / 8.6 |
| `MT` | F | 46.0 / 64.0 | F | 38.0 / 45.0 |
| `NL` | E | 20.9 / 13.4 | – | – / – |
| `PL` | E+V | 19.8 / 19.6 | E+V | 28.6 / 31.7 |
| `PT` | E | 24.7 / 27.3 | E | 5.6 / 10.3 |
| `RO` | E | 10.1 / 10.1 | E | – / 7.1 |
| `SE` | E | 12.3 / 12.3 | E | 9.5 / 3.7 |
| `SI` | M | 6.0 / 13.0 | E | 5.9 / – |
| `SK` | – | – / – | – | – / – |
| `UK` | E | 7.0 / 7.0 | E | 6.9 / 6.9 |

_Type codes:_  
**E** Excise duty change  
**V** VAT change  
**M** Margin / price cap  
**T** Targeted transfer (not at-pump)  
**F** Administered retail-price regime  
**P** Private (non-government) cap  
**B** Biofuel blending mandate change  
**---** No measure

_At-pump magnitudes are absolute VAT-inclusive c/L changes (cuts and hikes both shown as positive), petrol / diesel; `–` marks an unaffected or unquantified fuel. Per-cell legal references, dates, and mechanisms are in `fact_checks/*.json`. Source: author elaboration on national legal gazettes and ministry communications._
<!--/TABLE-->

## License

Code under MIT (see `LICENSE`). The registry data are author elaboration on
public national legal gazettes and ministry communications, reusable with
attribution.

## Citation

If you use this registry, please cite it:

```bibtex
@misc{forte_gasresponses,
  author       = {Forte, Giuseppe},
  title        = {{gasresponses}: A Cross-Country Registry of European
                  Fuel-Price Policy Responses (2022 and 2026 Episodes)},
  year         = {2026},
  doi          = {10.5281/zenodo.20428415},
  howpublished = {\url{https://doi.org/10.5281/zenodo.20428415}},
  note         = {Author elaboration on national legal gazettes and ministry
                  communications}
}
```
