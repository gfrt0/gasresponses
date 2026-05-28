"""Ingest ThinkEuropa's *2026-04 How are European governments responding
to the rising energy costs* explainer (https://thinkeuropa.dk/en/explainer/...).

The page is server-rendered Drupal with the entire dataset embedded as a
JavaScript array `measuresData`, plus a `sources` dictionary that resolves
citation keys like `{reuters_AT_180326}` to URLs. We download the HTML,
extract both objects, and emit fuel-tax measures relevant to retail
petrol/diesel pricing.

Used to (re)generate `data/raw/temporary_cuts_2026.csv` reproducibly rather
than maintaining it by hand.
"""

from __future__ import annotations

import re
from pathlib import Path

import json5
import pandas as pd
import requests

from src_data.paths import RAW

THINKEUROPA_URL = (
    "https://thinkeuropa.dk/en/explainer/"
    "2026-04-how-are-european-governments-responding-to-the-rising-energy-costs"
)
SNAPSHOT_DIR = RAW / "thinkeuropa"


def download_snapshot(out_path: Path | None = None) -> Path:
    """Save a fresh HTML snapshot. Returns the snapshot path."""
    SNAPSHOT_DIR.mkdir(parents=True, exist_ok=True)
    today = pd.Timestamp.today().strftime("%Y%m%d")
    out_path = out_path or SNAPSHOT_DIR / f"snapshot_{today}.html"
    r = requests.get(THINKEUROPA_URL, timeout=30)
    r.raise_for_status()
    out_path.write_text(r.text, encoding="utf-8")
    return out_path


def _slice_js_object(html: str, start_marker: str) -> str:
    """Return the substring `{ ... }` (or `[ ... ]`) following `start_marker`,
    matching brackets. Raises ValueError on failure."""
    idx = html.find(start_marker)
    if idx < 0:
        raise ValueError(f"marker not found: {start_marker!r}")
    # Find first opening bracket after the marker.
    j = idx + len(start_marker)
    while j < len(html) and html[j] not in "{[":
        j += 1
    if j == len(html):
        raise ValueError(f"no opening bracket after {start_marker!r}")
    open_ch = html[j]
    close_ch = "}" if open_ch == "{" else "]"
    depth = 0
    in_str: str | None = None
    in_line_comment = False
    in_block_comment = False
    k = j
    while k < len(html):
        ch = html[k]
        if in_line_comment:
            if ch == "\n":
                in_line_comment = False
        elif in_block_comment:
            if ch == "*" and html[k + 1 : k + 2] == "/":
                in_block_comment = False
                k += 1
        elif in_str:
            if ch == "\\":
                k += 1  # skip escape
            elif ch == in_str:
                in_str = None
        else:
            if ch == "/" and html[k + 1 : k + 2] == "/":
                in_line_comment = True
                k += 1
            elif ch == "/" and html[k + 1 : k + 2] == "*":
                in_block_comment = True
                k += 1
            elif ch in ('"', "'", "`"):
                in_str = ch
            elif ch == open_ch:
                depth += 1
            elif ch == close_ch:
                depth -= 1
                if depth == 0:
                    return html[j : k + 1]
        k += 1
    raise ValueError(f"bracket never closed for {start_marker!r}")


def parse_sources(html: str) -> dict[str, dict]:
    """Return {source_key: {short, title, date, url, ...}}."""
    raw = _slice_js_object(html, "const sources")
    return json5.loads(raw)


def parse_measures(html: str) -> list[dict]:
    """Return list of country measure-dicts as in the page's `measuresData`."""
    raw = _slice_js_object(html, "const measuresData")
    return json5.loads(raw)


# Regex to expand `{key}` citation tokens in description text.
_CITE_RE = re.compile(r"\{([A-Za-z_0-9]+)\}")


def expand_citations(text: str, sources: dict[str, dict]) -> str:
    """Replace `{src_key}` with `[short, date]` for readability."""
    def repl(m: re.Match) -> str:
        key = m.group(1)
        s = sources.get(key)
        if not s:
            return f"[{key}]"
        return f"[{s.get('short', key)} {s.get('date', '')}]"
    return _CITE_RE.sub(repl, text).strip()


def extract_eur_per_l(description: str) -> float | None:
    """Best-effort parse of the cut size in eur/L from the description.

    Priorities (in order):
      1. Explicit "Tax cut €X/L" or "€X/L cheaper" pattern.
      2. "X cents per liter" / "Xc/L" pattern.
      3. Returns None if the row is a price *cap* ("price cap at €X/L"),
         which is a level not a cut size.
    """
    if re.search(r"price\s+cap|cap\s+price|maximum\s+permitted|EU\s+minimum",
                 description, re.IGNORECASE):
        # Price-cap rows: the €X/L number is a level, not a cut. Skip.
        # (EU-minimum cuts have separately-stated magnitudes elsewhere.)
        if not re.search(r"tax\s+cut|excise\s+(?:cut|duty\s+cut)|reduction\s+by",
                          description, re.IGNORECASE):
            return None
    # "Tax cut €0.05/L" style.
    m = re.search(r"(?:tax\s+cut|cut|reduction|cheaper|discount|rebate)\s+(?:of\s+)?€\s*(\d+(?:\.\d+)?)\s*(?:c|cents?)?/L",
                  description, re.IGNORECASE)
    if m:
        return -abs(float(m.group(1)))
    # "€0.05/L" anywhere.
    m = re.search(r"€\s*(\d+(?:\.\d+)?)\s*(?:c|cents?)?/L", description, re.IGNORECASE)
    if m:
        return -abs(float(m.group(1)))
    # "5 cents per liter".
    m = re.search(r"(\d+(?:\.\d+)?)\s*cents?\s*(?:per|/)\s*L", description, re.IGNORECASE)
    if m:
        return -abs(float(m.group(1)) / 100)
    return None


_MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}


def extract_date_range(description: str, year: int = 2026) -> tuple[pd.Timestamp | None, pd.Timestamp | None]:
    """Extract (start, end) from descriptions like '1 May – 30 June 2026',
    '14 April 2026 - 31 July 2026', 'April-June', 'until April 30'.
    Returns (None, None) if nothing parseable.
    """
    # 1. "DD Month - DD Month [year]" or "DD Mon DD Mon YYYY"
    m = re.search(
        r"(\d{1,2})\s+(\w{3,9}).{0,30}?[-–to]+.{0,5}?(\d{1,2})\s+(\w{3,9})",
        description,
    )
    if m:
        d1, mo1, d2, mo2 = m.groups()
        mo1k, mo2k = mo1[:3].lower(), mo2[:3].lower()
        if mo1k in _MONTHS and mo2k in _MONTHS:
            try:
                return (pd.Timestamp(year=year, month=_MONTHS[mo1k], day=int(d1)),
                        pd.Timestamp(year=year, month=_MONTHS[mo2k], day=int(d2)))
            except ValueError:
                pass
    # 2. "Month - Month" (no day numbers): assume full months
    m = re.search(r"\b(\w{3,9})\s*[-–]\s*(\w{3,9})\s+\d{4}", description)
    if m:
        mo1k, mo2k = m.group(1)[:3].lower(), m.group(2)[:3].lower()
        if mo1k in _MONTHS and mo2k in _MONTHS:
            from calendar import monthrange
            return (pd.Timestamp(year=year, month=_MONTHS[mo1k], day=1),
                    pd.Timestamp(year=year, month=_MONTHS[mo2k],
                                  day=monthrange(year, _MONTHS[mo2k])[1]))
    # 3. "until April 30" / "until end of June"
    m = re.search(r"until\s+(\d{1,2}\s+)?(\w{3,9})\s+(\d{1,2})?", description, re.IGNORECASE)
    if m:
        mo = m.group(2)[:3].lower()
        if mo in _MONTHS:
            day = int(m.group(3) or m.group(1) or 28)
            try:
                return (None, pd.Timestamp(year=year, month=_MONTHS[mo], day=min(day, 28)))
            except ValueError:
                pass
    # 4. "from DD Month YYYY"
    m = re.search(r"from\s+(\d{1,2})\s+(\w{3,9})\s+\d{4}", description, re.IGNORECASE)
    if m:
        mo = m.group(2)[:3].lower()
        if mo in _MONTHS:
            return (pd.Timestamp(year=year, month=_MONTHS[mo], day=int(m.group(1))), None)
    return (None, None)


# Heuristics for identifying fuel-affecting measures.
_FUEL_BOTH = re.compile(r"\b(petrol|gasolin|benzine).+\b(diesel|gasoil)\b", re.IGNORECASE)
_PETROL_ONLY = re.compile(r"\b(petrol|gasolin|benzine)\b", re.IGNORECASE)
_DIESEL_ONLY = re.compile(r"\bdiesel\b", re.IGNORECASE)


_TARGETED_RE = re.compile(
    r"\btargeted\b|\btrucks?\b|\bfishing\b|\bfishery\b|\bfishermen\b|"
    r"\bfishing\s+boats?\b|\bnon[- ]?road\b|\bagricultur(?:e|al)\b|"
    r"\bfarmers?\b|\bforestry\b|\baquaculture\b|\bcommercial\s+vehicles?\b|"
    r"\bhauliers?\b|\bhaulage\b|\bgoods\s+transport\b|\bcollective\s+passenger\s+transport\b|"
    r"\bvulnerable\s+(?:households?|consumers?)\b",
    re.IGNORECASE,
)


def classify_fuel(description: str) -> list[str]:
    """Decide whether a tax-cut description applies to retail petrol, diesel,
    or both. Returns empty list if the measure is targeted to commercial /
    agricultural / non-retail users (and so does not affect general retail
    price formation).
    """
    # If the entire description is about a targeted measure, skip.
    if _TARGETED_RE.search(description):
        # Only skip if there isn't ALSO a general-retail clause. Heuristic:
        # presence of "petrol and diesel" or "fuel discount" without
        # qualification suggests general retail; presence of "trucks",
        # "non-road", etc. without "petrol and diesel" suggests targeted.
        has_general = bool(re.search(
            r"\bpetrol\s+and\s+diesel\b|VAT\s+cut.*fuel|excise.*petrol.*diesel|"
            r"price\s+cap.*petrol|EU\s+minimum.*petrol",
            description, re.IGNORECASE))
        if not has_general:
            return []
    if _FUEL_BOTH.search(description):
        return ["euro95", "diesel"]
    if _DIESEL_ONLY.search(description) and not _PETROL_ONLY.search(description):
        return ["diesel"]
    if _PETROL_ONLY.search(description) and not _DIESEL_ONLY.search(description):
        return ["euro95"]
    if re.search(r"\bfuel\b", description, re.IGNORECASE):
        return ["euro95", "diesel"]
    return []


def _parse_source_date(s: str | None) -> pd.Timestamp | None:
    """Parse '18 Mar 2026' or '4 Apr 2026' style source dates into Timestamps."""
    if not s:
        return None
    try:
        return pd.to_datetime(s, dayfirst=True, errors="coerce")
    except (ValueError, TypeError):
        return None


def _augment_with_source_dates(
    text: str, sources: dict[str, dict],
    start_date: pd.Timestamp | None, end_date: pd.Timestamp | None,
) -> tuple[pd.Timestamp | None, pd.Timestamp | None, str]:
    """Fill missing dates from cited-source publication dates.

    For each `{src_key}` cited in `text`, pull the source's `date` field. The
    earliest cited source date is used as the searched start; the latest as
    the searched end. Returns (searched_start, searched_end, method) where
    method is "thinkeuropa_source_dates" if any value was filled, else "".
    """
    cited_dates: list[pd.Timestamp] = []
    for m in _CITE_RE.finditer(text):
        src = sources.get(m.group(1))
        if not src:
            continue
        d = _parse_source_date(src.get("date"))
        if d is not None and not pd.isna(d):
            cited_dates.append(d)
    if not cited_dates:
        return (None, None, "")
    searched_start = min(cited_dates) if start_date is None else None
    searched_end = max(cited_dates) if end_date is None else None
    method = "thinkeuropa_source_dates" if (searched_start is not None or searched_end is not None) else ""
    return (searched_start, searched_end, method)


def build_2026_supplement(
    snapshot_path: Path | None = None,
    out_path: Path | None = None,
    cut_window_start: pd.Timestamp = pd.Timestamp("2026-01-01"),
) -> Path:
    """Parse ThinkEuropa snapshot and emit the 2026 fuel-cut supplement CSV.

    Schema:
      country, fuel, start_date, end_date — primary parsed dates from the
        page's measure description text. NaT if not parseable.
      start_date_searched, end_date_searched — augmented dates filled in
        from cited-source publication dates (or, in future, from explicit
        web search). NaT if not augmented.
      search_method — provenance tag for the augmentation.
      announced_change_eur_per_l, description, source, verified_against —
        as before. The donor-pool screen uses COALESCE(start_date,
        start_date_searched) so original parsed data is preserved while the
        screen still uses the best available evidence.
    """
    if snapshot_path is None:
        snapshots = sorted(SNAPSHOT_DIR.glob("snapshot_*.html"))
        if not snapshots:
            snapshot_path = download_snapshot()
        else:
            snapshot_path = snapshots[-1]
    html = snapshot_path.read_text(encoding="utf-8")
    sources = parse_sources(html)
    measures = parse_measures(html)

    rows: list[dict] = []
    for m in measures:
        country = m["code"]
        oil_tax_cut = (m.get("oil_tax_cut") or "").strip()
        oil_subsidy = (m.get("oil_subsidy") or "").strip()
        if not oil_tax_cut and not oil_subsidy:
            continue
        for kind, txt in (("tax_cut", oil_tax_cut), ("subsidy", oil_subsidy)):
            if not txt:
                continue
            fuels = classify_fuel(txt)
            if not fuels:
                continue
            magnitude = extract_eur_per_l(txt)
            description = expand_citations(txt, sources)
            start_date, end_date = extract_date_range(description)
            # Augment missing dates from cited-source publication dates.
            s_start, s_end, s_method = _augment_with_source_dates(
                txt, sources, start_date, end_date
            )
            for fuel in fuels:
                rows.append({
                    "country": country,
                    "fuel": fuel,
                    "start_date": start_date,
                    "end_date": end_date,
                    "start_date_searched": s_start,
                    "end_date_searched": s_end,
                    "search_method": s_method,
                    "announced_change_eur_per_l": magnitude,
                    "description": description,
                    "source": "ThinkEuropa snapshot " + snapshot_path.name,
                    "verified_against": "thinkeuropa",
                })

    df = pd.DataFrame(rows)

    # The Italian primary-source rows take precedence over ThinkEuropa for IT.
    df = df[df.country != "IT"]
    base_italy = {
        "start_date_searched": pd.NaT, "end_date_searched": pd.NaT,
        "search_method": "",
    }
    italy_rows = pd.DataFrame([
        # DL 33/2026 art. 2 equalises petrol+diesel excise at 472.90 EUR/1000L
        # from a (1-Jan-2026) baseline of 672.90 -> 20 c/L pre-tax cut on both
        # (24.4 c/L at pump under full pass-through). The "25 c/L" figure
        # repeated in headlines and earlier in the project was a rounded
        # at-pump approximation; the legal magnitude is 20 c/L pre-tax.
        {**base_italy, "country": "IT", "fuel": "euro95",
         "start_date": pd.Timestamp("2026-03-19"), "end_date": pd.Timestamp("2026-04-30"),
         "announced_change_eur_per_l": -0.20,
         "description": "DL 33/2026 + April extension: 20c/L excise cut on petrol (24.4c/L at pump)",
         "source": "Gazzetta Ufficiale DL 33/2026", "verified_against": "gazzetta_primary"},
        {**base_italy, "country": "IT", "fuel": "diesel",
         "start_date": pd.Timestamp("2026-03-19"), "end_date": pd.Timestamp("2026-04-30"),
         "announced_change_eur_per_l": -0.20,
         "description": "DL 33/2026 + April extension: 20c/L excise cut on diesel (24.4c/L at pump)",
         "source": "Gazzetta Ufficiale DL 33/2026", "verified_against": "gazzetta_primary"},
        {**base_italy, "country": "IT", "fuel": "LPG",
         "start_date": pd.Timestamp("2026-03-19"), "end_date": pd.Timestamp("2026-04-30"),
         "announced_change_eur_per_l": -0.12,
         "description": "DL 33/2026: 12c/kg excise cut on LPG",
         "source": "Gazzetta Ufficiale DL 33/2026", "verified_against": "gazzetta_primary"},
        # May 2026 mini-extension (Meloni, 30 Apr 2026): petrol cut reduced to
        # 5 c/L excise (~6.1 c/L at pump), diesel held at 20 c/L excise (~24.4
        # at pump). 3-week window from 1 May 2026 (provisional end date 22 May
        # 2026 pending the implementing decree number/date).
        {**base_italy, "country": "IT", "fuel": "euro95",
         "start_date": pd.Timestamp("2026-05-01"), "end_date": pd.Timestamp("2026-05-22"),
         "announced_change_eur_per_l": -0.05,
         "description": "May 2026 extension: petrol cut reduced to 5c/L excise (~6.1c/L at pump)",
         "source": "Press conference / ANSA 29-30 Apr 2026; decree pending",
         "verified_against": "press_and_panel"},
        {**base_italy, "country": "IT", "fuel": "diesel",
         "start_date": pd.Timestamp("2026-05-01"), "end_date": pd.Timestamp("2026-05-22"),
         "announced_change_eur_per_l": -0.20,
         "description": "May 2026 extension: diesel held at 20c/L excise (24.4c/L at pump)",
         "source": "Press conference / ANSA 29-30 Apr 2026; decree pending",
         "verified_against": "press_and_panel"},
    ])
    df = pd.concat([italy_rows, df], ignore_index=True)

    if out_path is None:
        out_path = RAW / "temporary_cuts_2026.csv"
    df.to_csv(out_path, index=False)
    return out_path


if __name__ == "__main__":
    out = build_2026_supplement()
    df = pd.read_csv(out)
    print(f"Wrote {out} ({len(df)} rows)")
    print(f"Countries: {sorted(df['country'].unique())}")
    print()
    print(df[df.country != 'IT'][['country','fuel','announced_change_eur_per_l','description']]
          .head(40).to_string(index=False, max_colwidth=80))
