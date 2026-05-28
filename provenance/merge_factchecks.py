"""Merge LLM fact-check JSON files into the temporary_cuts registry.

Each JSON file in `data/derived/fact_checks/` overrides the registry entry
for one (country, episode) cell. Fact-checks have higher priority than the
primary parsed values from ThinkEuropa/Bruegel and the source-citation
augmentation; the registry preserves the lower-priority columns so the
provenance chain is auditable.

Schema additions (per-row):
  start_date_factchecked, end_date_factchecked  — verified dates
  magnitude_factchecked                          — verified eur/L cut
  affects_general_retail                         — bool, false suppresses screen
  factcheck_confidence                           — high/medium/low
  factcheck_source_url                           — primary citation
  factcheck_method                               — "llm_agent_websearch" etc.
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from src_data.paths import DERIVED, RAW

FACT_CHECKS_DIR = DERIVED / "fact_checks"
CUTS_CSV = RAW / "temporary_cuts.csv"


def _date(v) -> pd.Timestamp:
    if v is None or v == "" or v == "null":
        return pd.NaT
    return pd.to_datetime(v, errors="coerce")


def merge_factchecks(
    cuts_path: Path = CUTS_CSV,
    fact_checks_dir: Path = FACT_CHECKS_DIR,
) -> Path:
    cuts = pd.read_csv(cuts_path)
    cuts["start_date"] = pd.to_datetime(cuts["start_date"], errors="coerce")
    cuts["end_date"] = pd.to_datetime(cuts["end_date"], errors="coerce")
    if "start_date_searched" in cuts.columns:
        cuts["start_date_searched"] = pd.to_datetime(cuts["start_date_searched"], errors="coerce")
    if "end_date_searched" in cuts.columns:
        cuts["end_date_searched"] = pd.to_datetime(cuts["end_date_searched"], errors="coerce")

    # Ensure factcheck columns exist.
    for col in [
        "start_date_factchecked", "end_date_factchecked",
        "magnitude_factchecked", "affects_general_retail",
        "factcheck_confidence", "factcheck_source_url", "factcheck_method",
    ]:
        if col not in cuts.columns:
            cuts[col] = pd.NA
    if "affects_general_retail" not in cuts.columns or cuts["affects_general_retail"].isna().all():
        cuts["affects_general_retail"] = True

    if not fact_checks_dir.exists():
        cuts.to_csv(cuts_path, index=False)
        return cuts_path

    n_applied = 0
    for jpath in sorted(fact_checks_dir.glob("*.json")):
        fc = json.loads(jpath.read_text())
        country = fc.get("country")
        # episode is informational; we match all rows for this (country, fuel).
        scope = fc.get("fuel_scope", "")
        if scope == "petrol_and_diesel":
            fuels = ["euro95", "diesel"]
        elif scope == "petrol_only":
            fuels = ["euro95"]
        elif scope == "diesel_only":
            fuels = ["diesel"]
        else:
            fuels = ["euro95", "diesel"]

        # Determine which rows to update: by country, in the fact-check's episode year.
        verified_start = _date(fc.get("verified_start_date"))
        verified_end = _date(fc.get("verified_end_date"))
        target_year = verified_start.year if pd.notna(verified_start) else None

        # When the fact-check restricts scope to one fuel, explicitly mark
        # the OTHER fuel's existing rows as not affecting general retail.
        if scope in ("diesel_only", "petrol_only"):
            other_fuel = "euro95" if scope == "diesel_only" else "diesel"
            other_mask = (cuts["country"] == country) & (cuts["fuel"] == other_fuel)
            if target_year is not None:
                other_mask = other_mask & (
                    cuts["start_date"].dt.year.eq(target_year)
                    | (cuts["start_date_searched"].dt.year.eq(target_year)
                       if "start_date_searched" in cuts.columns else False)
                )
            cuts.loc[other_mask, "affects_general_retail"] = False
            cuts.loc[other_mask, "factcheck_method"] = fc.get("fact_check_method", "llm_agent_websearch")
            cuts.loc[other_mask, "factcheck_source_url"] = fc.get("primary_source_url")
            cuts.loc[other_mask, "factcheck_confidence"] = fc.get("confidence")

        for fuel in fuels:
            mask = (cuts["country"] == country) & (cuts["fuel"] == fuel)
            if target_year is not None:
                # Match rows whose primary or searched start is in the same year.
                start_year_match = (
                    cuts["start_date"].dt.year.eq(target_year)
                    | cuts["start_date_searched"].dt.year.eq(target_year)
                    if "start_date_searched" in cuts.columns
                    else cuts["start_date"].dt.year.eq(target_year)
                )
                mask = mask & start_year_match
            if not mask.any():
                # No matching row: append a fresh fact-check-only row.
                new_row = {
                    "country": country, "fuel": fuel,
                    "start_date": pd.NaT, "end_date": pd.NaT,
                    "announced_change_eur_per_l": pd.NA,
                    "description": fc.get("notes", ""),
                    "source": "fact-check only (no prior registry row)",
                    "verified_against": "llm_fact_check",
                    "start_date_factchecked": verified_start,
                    "end_date_factchecked": verified_end,
                    "magnitude_factchecked": (
                        fc.get(f"verified_magnitude_eur_per_l_{ 'petrol' if fuel == 'euro95' else fuel }")
                        if fc.get("fuel_scope") == "petrol_and_diesel"
                        and fc.get("verified_magnitude_eur_per_l_petrol") is not None
                        else fc.get("verified_magnitude_eur_per_l")
                    ),
                    "affects_general_retail": fc.get("affects_general_retail", "yes") in ("yes", True),
                    "factcheck_confidence": fc.get("confidence"),
                    "factcheck_source_url": fc.get("primary_source_url"),
                    "factcheck_method": fc.get("fact_check_method", "llm_agent_websearch"),
                }
                cuts = pd.concat([cuts, pd.DataFrame([new_row])], ignore_index=True)
                n_applied += 1
            else:
                # Update existing rows with fact-checked values.
                cuts.loc[mask, "start_date_factchecked"] = verified_start
                cuts.loc[mask, "end_date_factchecked"] = verified_end
                if fc.get("fuel_scope") == "petrol_and_diesel" and fc.get("verified_magnitude_eur_per_l_petrol") is not None:
                    mag = fc.get("verified_magnitude_eur_per_l_petrol") if fuel == "euro95" else fc.get("verified_magnitude_eur_per_l_diesel")
                else:
                    mag = fc.get("verified_magnitude_eur_per_l")
                cuts.loc[mask, "magnitude_factchecked"] = mag
                cuts.loc[mask, "affects_general_retail"] = fc.get("affects_general_retail", "yes") in ("yes", True)
                cuts.loc[mask, "factcheck_confidence"] = fc.get("confidence")
                cuts.loc[mask, "factcheck_source_url"] = fc.get("primary_source_url")
                cuts.loc[mask, "factcheck_method"] = fc.get("fact_check_method", "llm_agent_websearch")
                n_applied += int(mask.sum())

    cuts.to_csv(cuts_path, index=False)
    print(f"Applied {n_applied} fact-check overrides to {cuts_path.name}")
    return cuts_path


if __name__ == "__main__":
    merge_factchecks()
