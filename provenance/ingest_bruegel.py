"""Ingest Bruegel's `National policies to shield consumers from rising energy
prices' xlsx (Sgaravatti, Tagliapietra, Zachmann; latest 31 July 2023) and
extract fuel-tax measures relevant for donor-pool screening.

We only care about measures that depress retail petrol or diesel prices in
the EU member-state donor pool used in our DiD. Excluded: heating-oil-only
cuts, LPG-only cuts, fuel-allowance social transfers (don't affect retail
prices), agricultural diesel rebates (don't affect general retail).
"""

from __future__ import annotations

import re
from pathlib import Path

import pandas as pd

from src_data.paths import DERIVED, RAW

BRUEGEL_XLSX = RAW / "bruegel" / "methodology_31jul2023.xlsx"

# ISO-2 codes for sheet names. Bruegel uses full country names.
ISO_BY_NAME = {
    "Austria": "AT", "Belgium": "BE", "Bulgaria": "BG", "Croatia": "HR",
    "Cyprus": "CY", "Czechia": "CZ", "Denmark": "DK", "Estonia": "EE",
    "Finland": "FI", "France": "FR", "Germany": "DE", "Greece": "GR",
    "Hungary": "HU", "Ireland": "IE", "Italy": "IT", "Latvia": "LV",
    "Lithuania": "LT", "Luxembourg": "LU", "Malta": "MT",
    "Netherlands": "NL", "Norway": "NO", "Poland": "PL", "Portugal": "PT",
    "Romania": "RO", "Slovakia": "SK", "Slovenia": "SI", "Spain": "ES",
    "Sweden": "SE", "UK": "UK",
}

# Measures relevant for retail PETROL or DIESEL price screening.
# Strict: must explicitly mention motor fuel (petrol, diesel, gasoline,
# carburant, motor fuel) or a known motor-fuel-specific tax instrument
# (TICPE FR, ISP PT, MOL HU, Tankrabatt DE).
INCLUDE_PATTERNS = re.compile(
    r"(\bpetrol\b|\bdiesel\b|gasolin|benzine|carburant\b|motor\s+fuel|"
    r"TICPE|tankrabatt|AUTOvoucher|fuel\s+(?:duty|tax|discount|excise|price\s+(?:cap|discount))|"
    r"\bISP\s+\(|MOL\s+per\s+litre)",
    re.IGNORECASE,
)
# Things that LOOK fuel-related but don't move retail petrol/diesel prices.
EXCLUDE_PATTERNS = re.compile(
    r"(allowance|fuel\s+bonus.*employee|tax\s+credit.*purchase|"
    r"agricultural|fishing|fishery|forestry|aquaculture|haulage|"
    r"primary\s+sector|coloured.*diesel|colored.*diesel|"
    r"heating\s+(?:oil|gas|fuel|purposes)|"
    r"electricity\s+(?:excise|price\s+cap|tax)|TICFE|TCCFE|"
    r"gas\s+(?:excise|price\s+cap|sector|bills?)|natural\s+gas|"
    r"propane[- ]?butane|LPG|liquidity\s+support|guarantee\s+scheme|"
    r"input\s+costs|non-road\s+diesel|GNR)",
    re.IGNORECASE,
)


def parse_bruegel_fuel_measures(path: Path = BRUEGEL_XLSX) -> pd.DataFrame:
    """Return long DataFrame of fuel-tax measures by (country, measure)."""
    xl = pd.ExcelFile(path)
    sheets = [s for s in xl.sheet_names if s in ISO_BY_NAME]
    rows = []
    for sheet in sheets:
        # Header is on row 2 (zero-indexed); row 0 is country name, row 1 blank.
        df = pd.read_excel(xl, sheet_name=sheet, header=2)
        df.columns = [str(c).strip() for c in df.columns]
        if "Measure" not in df.columns:
            continue
        df = df.dropna(subset=["Measure"])
        for _, row in df.iterrows():
            m = str(row["Measure"]).replace("\n", " ").strip()
            if not INCLUDE_PATTERNS.search(m):
                continue
            if EXCLUDE_PATTERNS.search(m):
                continue
            rows.append({
                "country": ISO_BY_NAME[sheet],
                "country_name": sheet,
                "measure": m,
                "start_date": _parse_date(row.get("Date of roll out (start date)")),
                "end_date": _parse_date(row.get("Date of roll out (end date)")),
                "announced": _parse_date(row.get("Date of announcement")),
                "budget_mEUR": row.get("Allocated budget (mm €)"),
                "source1": row.get("Source 1"),
                "source2": row.get("Source 2"),
            })
    return pd.DataFrame(rows)


def _parse_date(x):
    if pd.isna(x) or x is None or x == "":
        return pd.NaT
    if isinstance(x, pd.Timestamp):
        return x
    try:
        return pd.to_datetime(x, dayfirst=True)
    except (ValueError, TypeError):
        return pd.NaT


def build_temporary_cuts(
    bruegel_path: Path = BRUEGEL_XLSX,
    extra_2026_path: Path | None = None,
) -> pd.DataFrame:
    """Compose a fuel-cut registry from Bruegel (2022) + manual 2026 supplement.

    Italy's own 2022 dates are overridden with the Gazzetta-recorded
    enforcement date of 22 March 2022 (Bruegel rounds to 1 March).
    """
    bruegel = parse_bruegel_fuel_measures(bruegel_path)

    rows: list[dict] = []
    for _, r in bruegel.iterrows():
        # Bruegel doesn't tag fuel type; we apply the cut to both petrol and diesel
        # unless the measure text restricts it. Heuristic: if "petrol" or "gasoline"
        # appears without "diesel", restrict to euro95; vice versa for diesel-only.
        m = r["measure"].lower()
        has_petrol = "petrol" in m or "gasolin" in m or "benzine" in m
        has_diesel = "diesel" in m
        fuels = []
        if has_petrol and not has_diesel:
            fuels = ["euro95"]
        elif has_diesel and not has_petrol:
            fuels = ["diesel"]
        else:
            fuels = ["euro95", "diesel"]
        for f in fuels:
            rows.append({
                "country": r["country"],
                "fuel": f,
                "start_date": r["start_date"],
                "end_date": r["end_date"],
                "announced_change_eur_per_l": float("nan"),
                "description": r["measure"][:160],
                "source": f"Bruegel ({r['source1'] or 'Sgaravatti et al.'})",
                "verified_against": "bruegel",
            })

    # Override Italian 2022 date with primary-source Gazzetta enforcement date.
    # Bruegel rounds Italy's first cut to 2022-03-01; the actual decree DL 21/2022
    # entered force 2022-03-22. We keep all the subsequent decree extensions but
    # set the very first one's start_date to 2022-03-22.
    out = pd.DataFrame(rows)
    italy_2022_first = (out.country == "IT") & (out.start_date == pd.Timestamp("2022-03-01"))
    out.loc[italy_2022_first, "start_date"] = pd.Timestamp("2022-03-22")
    out.loc[italy_2022_first, "source"] = "Gazzetta Ufficiale DL 21/2022 + Bruegel"

    # Append 2026 measures (no academic tracker available yet — hand-curated).
    if extra_2026_path is None:
        extra_2026_path = RAW / "temporary_cuts_2026.csv"
    if extra_2026_path.exists():
        extra = pd.read_csv(extra_2026_path, parse_dates=["start_date", "end_date"])
        out = pd.concat([out, extra], ignore_index=True)

    return out


def write_temporary_cuts(out_path: Path | None = None) -> Path:
    if out_path is None:
        out_path = RAW / "temporary_cuts.csv"
    df = build_temporary_cuts()
    df.to_csv(out_path, index=False)
    return out_path


if __name__ == "__main__":
    out = write_temporary_cuts()
    df = pd.read_csv(out)
    print(f"Wrote {out} ({len(df)} rows, {df['country'].nunique()} countries)")
    print(f"Countries: {sorted(df['country'].unique())}")
