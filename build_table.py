"""Build the cross-country fuel-policy registry from the curated fact-check
JSONs in ./fact_checks/.

Outputs (into ./output/):
  - registry.csv              : flat, machine-readable registry, one row per
                                country-episode.
  - app_registry_summary.tex  : compact LaTeX summary table.
  - app_registry_2022.tex,
    app_registry_2026.tex     : per-episode landscape longtables.
And updates README.md in place: the markdown registry table is written between
the <!--TABLE--> / <!--/TABLE--> markers.

Stdlib only. Run:
    python build_table.py
"""

from __future__ import annotations

import csv
import json
import re
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent
FACT_CHECKS = ROOT / "fact_checks"
OUT = ROOT / "output"
README = ROOT / "README.md"


def _short_url_label(url: str) -> str:
    """Return a short human-readable label for a URL: the bare host without
    a leading 'www.'. The full URL is preserved as the link target."""
    try:
        host = urlparse(url).hostname or url
    except Exception:
        host = url
    return host[4:] if host.startswith("www.") else host


def _is_no_measure(d: dict) -> bool:
    status = (d.get("in_force_or_announced") or "").lower()
    scope = (d.get("fuel_scope") or "").lower()
    if status in {"none", "none_in_window", "not_in_force_during_window", "none_at_pump"}:
        return True
    if scope in {"none", "none_at_pump"}:
        return True
    return False


def _fuel_has_measure(d: dict, fuel: str) -> bool:
    """fuel is 'petrol' or 'diesel'."""
    if _is_no_measure(d):
        return False
    scope = (d.get("fuel_scope") or "").lower()
    if scope == "diesel_only" and fuel == "petrol":
        return False
    if scope == "petrol_only" and fuel == "diesel":
        return False
    return True


def _magnitude_for_fuel(d: dict, fuel: str) -> float | None:
    if fuel == "petrol" and "verified_magnitude_eur_per_l_petrol" in d:
        v = d["verified_magnitude_eur_per_l_petrol"]
    elif fuel == "diesel" and "verified_magnitude_eur_per_l_diesel" in d:
        v = d["verified_magnitude_eur_per_l_diesel"]
    else:
        v = d.get("verified_magnitude_eur_per_l")
    if v is None:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


_TEX_ESCAPE_MAP = str.maketrans({
    "&": r"\&",
    "%": r"\%",
    "$": r"\$",
    "#": r"\#",
    "_": r"\_",
    "{": r"\{",
    "}": r"\}",
    "~": r"\textasciitilde{}",
    "^": r"\textasciicircum{}",
})

# Non-ASCII characters whose pdflatex handling is not guaranteed under the
# current preamble (no inputenc, no textcomp, no eurosym). Substituted before
# the LaTeX-special escape pass.
_UNICODE_REPLACEMENTS = {
    "≈": r"\ensuremath{\approx}",  # ≈
    "€": "EUR",                    # €
    "—": "---",                    # — em dash
    "–": "--",                     # – en dash
}


def _tex_escape(text: str) -> str:
    """Escape LaTeX specials in free-form text from the registry JSONs."""
    # Backslash must be handled first so we don't double-escape our own
    # escapes; the registry should not contain backslashes in prose, but be
    # defensive.
    out = text.replace("\\", r"\textbackslash{}")
    for src, dst in _UNICODE_REPLACEMENTS.items():
        out = out.replace(src, dst)
    return out.translate(_TEX_ESCAPE_MAP)


def _measure_text(d: dict, fuel: str) -> str:
    if not _fuel_has_measure(d, fuel):
        return "None."
    pe = (d.get("policy_explanation") or "").strip()
    if pe:
        pe = _tex_escape(pe)
        return pe if pe.endswith((".", "!", "?")) else pe + "."
    mag = _magnitude_for_fuel(d, fuel)
    status = (d.get("in_force_or_announced") or "").lower()
    parts = []
    if mag is None:
        parts.append("measure in force; at-pump magnitude unquantified")
    elif mag == 0.0:
        parts.append("legislated measure with no at-pump price effect")
    else:
        sign = "cut" if mag < 0 else "increase"
        parts.append(f"{abs(mag):.3f}~EUR/L {sign}")
    if status == "announced":
        parts.append("(announced, not in force during window)")
    return ", ".join(parts) + "."


def _mm_dd(date_str: str | None) -> str:
    """Strip a YYYY-MM-DD date down to MM-DD; return empty for missing/open."""
    if not date_str:
        return ""
    if len(date_str) >= 10 and date_str[4] == "-" and date_str[7] == "-":
        return date_str[5:10]
    return date_str


def _period_text(d: dict, fuel: str) -> str:
    if not _fuel_has_measure(d, fuel):
        return "---"
    sd = _mm_dd(d.get("verified_start_date"))
    ed = _mm_dd(d.get("verified_end_date"))
    if not sd and not ed:
        return "---"
    return f"{sd}~--~{ed}"


def _escape_url(u: str) -> str:
    return u.replace("%", r"\%").replace("#", r"\#")


def _source_text(d: dict) -> str:
    url = d.get("primary_source_url") or d.get("secondary_source_url") or ""
    if not url:
        return "---"
    label = _short_url_label(url)
    escaped = _escape_url(url)
    return rf"\href{{{escaped}}}{{{label}}}"


def render_episode(episode: str) -> str:
    files = sorted(FACT_CHECKS.glob(f"*_{episode}.json"))
    lines = []
    lines.append(r"\clearpage")
    lines.append(r"\newgeometry{landscape, margin=1in}")
    lines.append(
        r"\begin{longtable}{@{}c l p{0.45\textwidth} l p{0.25\textwidth}@{}}"
    )
    lines.append(
        rf"\caption{{Per-country cuts registry, {episode} episode.}}"
        rf"\label{{tab:registry-{episode}}} \\"
    )
    lines.append(r"\toprule")
    lines.append(rf"Country & Fuel & Measure & Period ({episode}) & Source \\")
    lines.append(r"\midrule")
    lines.append(r"\endfirsthead")
    lines.append(
        rf"\multicolumn{{5}}{{l}}{{\textit{{Table~\ref{{tab:registry-{episode}}} continued.}}}} \\"
    )
    lines.append(r"\toprule")
    lines.append(rf"Country & Fuel & Measure & Period ({episode}) & Source \\")
    lines.append(r"\midrule")
    lines.append(r"\endhead")
    lines.append(r"\bottomrule")
    lines.append(r"\endlastfoot")
    for f in files:
        d = json.loads(f.read_text(encoding="utf-8"))
        cc = d.get("country", "??")
        src = _source_text(d)
        # Country spans two rows via \multirow; second row leaves the
        # country cell empty so the visual span is preserved.
        m_p = _measure_text(d, "petrol")
        m_d = _measure_text(d, "diesel")
        per_p = _period_text(d, "petrol")
        per_d = _period_text(d, "diesel")
        lines.append(
            rf"\multirow{{2}}{{*}}{{\texttt{{{cc}}}}} & Petrol & {m_p} & {per_p} & {src} \\"
        )
        lines.append(rf" & Diesel & {m_d} & {per_d} & {src} \\")
        lines.append(r"\addlinespace[2pt]")
    lines.append(r"\end{longtable}")
    lines.append(r"\restoregeometry")
    lines.append(r"\clearpage")
    return "\n".join(lines) + "\n"


def _magnitude_cell(d: dict) -> str:
    """At-pump magnitude (centilitres, absolute) as a uniform \texttt{petrol /
    diesel} pair. Missing or zero-effect fuels render as ``---''. Returns
    ``--- / ---'' for policies with no quantified at-pump effect (transfers,
    freezes, unquantified caps, no measure)."""
    mp = d.get("verified_magnitude_eur_per_l_petrol")
    md = d.get("verified_magnitude_eur_per_l_diesel")
    mag = d.get("verified_magnitude_eur_per_l")
    ptype = d.get("policy_type", "N")
    if ptype in ("N", "T", "P"):
        return r"---\,/\,---"

    def _fmt(x: float | None) -> str:
        if x is None:
            return "---"
        v = abs(x) * 100.0
        if v < 0.05:
            return "---"
        return f"{v:.1f}"

    s_p = _fmt(mp)
    s_d = _fmt(md)
    # Fall back to the joint magnitude only if both per-fuel entries are
    # missing -- otherwise an asymmetric measure (petrol- or diesel-only)
    # would lose its explicit ``---'' slot.
    if s_p == "---" and s_d == "---" and mag is not None:
        s_p = s_d = _fmt(mag)
    return rf"{s_p}\,/\,{s_d}"


def render_summary_table() -> str:
    """Compact 28-row summary: one row per country, columns for 2022 and 2026
    policy_type plus at-pump magnitude. Replaces the two landscape longtables
    by relegating full per-cell prose to the JSONs / replication archive."""
    by_country: dict[str, dict[str, dict]] = {}
    for f in sorted(FACT_CHECKS.glob("*.json")):
        cc, ep = f.stem.split("_", 1)
        by_country.setdefault(cc, {})[ep] = json.loads(f.read_text(encoding="utf-8"))

    lines: list[str] = []
    lines.append(r"\begin{table}[H]")
    lines.append(r"\centering")
    lines.append(r"\caption{Per-Country Fuel-Policy Registry: 2022 and 2026 Episodes}")
    lines.append(r"\label{tab:registry-summary}")
    lines.append(r"\begin{tabular}{@{}l ll ll@{}}")
    lines.append(r"\toprule")
    lines.append(
        r" & \multicolumn{2}{c}{2022 episode} & \multicolumn{2}{c}{2026 episode} \\"
    )
    lines.append(r"\cmidrule(lr){2-3} \cmidrule(lr){4-5}")
    lines.append(r"Country & Type & At-pump (c/L) & Type & At-pump (c/L) \\")
    lines.append(r"\midrule")
    for cc in sorted(by_country):
        row22 = by_country[cc].get("2022")
        row26 = by_country[cc].get("2026")
        t22 = row22.get("policy_type", "N") if row22 else "N"
        t26 = row26.get("policy_type", "N") if row26 else "N"
        m22 = _magnitude_cell(row22) if row22 else "---"
        m26 = _magnitude_cell(row26) if row26 else "---"
        t22_d = "---" if t22 == "N" else t22
        t26_d = "---" if t26 == "N" else t26
        lines.append(
            rf"\texttt{{{cc}}} & {t22_d} & {m22} & {t26_d} & {m26} \\"
        )
    lines.append(r"\bottomrule")
    lines.append(r"\end{tabular}")
    lines.append(
        r"\caption*{\textit{Notes}: "
        r"Type codes: \textbf{E} excise duty change; "
        r"\textbf{V} VAT change; "
        r"\textbf{M} margin / price cap; "
        r"\textbf{T} targeted transfer (not at-pump); "
        r"\textbf{F} administered retail-price regime; "
        r"\textbf{P} private (non-government) cap; "
        r"\textbf{B} biofuel blending mandate change; "
        r"\textbf{---} no measure. "
        r"Combinations join with \texttt{+} (e.g.\ \texttt{E+V} = excise and VAT cuts). "
        r"At-pump magnitudes are absolute VAT-inclusive c/L changes (cuts and hikes both shown as positive). "
        r"Magnitudes are shown as \texttt{petrol\,/\,diesel}; \texttt{---} marks an unaffected or unquantified fuel. "
        r"Per-cell legal references, dates, and policy mechanisms are available in the companion data repository "
        r"\textit{gasresponses} (\url{https://github.com/gfrt0/gasresponses}). "
        r"\textit{Source}: author elaboration on national legal gazettes and ministry communications.}"
    )
    lines.append(r"\end{table}")
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------- markdown (README)

_TYPE_LEGEND = [
    ("E", "Excise duty change"),
    ("V", "VAT change"),
    ("M", "Margin / price cap"),
    ("T", "Targeted transfer (not at-pump)"),
    ("F", "Administered retail-price regime"),
    ("P", "Private (non-government) cap"),
    ("B", "Biofuel blending mandate change"),
    ("---", "No measure"),
]


def _md_magnitude_cell(d: dict | None) -> str:
    """Markdown version of _magnitude_cell: 'petrol / diesel' c/L, '–' if none."""
    if d is None:
        return "–"
    return _magnitude_cell(d).replace(r"\,/\,", " / ").replace("---", "–")


def render_summary_markdown() -> str:
    by_country: dict[str, dict[str, dict]] = {}
    for f in sorted(FACT_CHECKS.glob("*.json")):
        cc, ep = f.stem.split("_", 1)
        by_country.setdefault(cc, {})[ep] = json.loads(f.read_text(encoding="utf-8"))

    out = ["| Country | 2022 type | 2022 c/L | 2026 type | 2026 c/L |",
           "|---|---|---|---|---|"]
    for cc in sorted(by_country):
        r22 = by_country[cc].get("2022")
        r26 = by_country[cc].get("2026")
        t22 = (r22 or {}).get("policy_type", "N")
        t26 = (r26 or {}).get("policy_type", "N")
        t22 = "–" if t22 == "N" else t22
        t26 = "–" if t26 == "N" else t26
        out.append(f"| `{cc}` | {t22} | {_md_magnitude_cell(r22)} | "
                   f"{t26} | {_md_magnitude_cell(r26)} |")
    legend = "  \n".join(f"**{c}** {label}" for c, label in _TYPE_LEGEND)
    note = (
        "\n\n_Type codes:_  \n" + legend +
        "\n\n_At-pump magnitudes are absolute VAT-inclusive c/L changes "
        "(cuts and hikes both shown as positive), petrol / diesel; "
        "`–` marks an unaffected or unquantified fuel. Per-cell legal references, "
        "dates, and mechanisms are in `fact_checks/*.json`. "
        "Source: author elaboration on national legal gazettes and ministry "
        "communications._"
    )
    return "\n".join(out) + note + "\n"


# --------------------------------------------------------------- machine-readable CSV

_CSV_COLUMNS = [
    "country",
    "episode",
    "policy_type",
    "policy_label",
    "fuel_scope",
    "in_force_or_announced",
    "start_date",
    "end_date",
    "magnitude_eur_per_l",
    "magnitude_eur_per_l_petrol",
    "magnitude_eur_per_l_diesel",
    "affects_general_retail",
    "confidence",
    "primary_source_url",
    "secondary_source_url",
]


def _norm_bool(v) -> bool:
    if isinstance(v, bool):
        return v
    if isinstance(v, str):
        return v.strip().lower() in {"yes", "y", "true", "1"}
    return False


def _csv_row(d: dict) -> dict:
    def _val(key: str):
        v = d.get(key)
        return "" if v is None else v

    return {
        "country": _val("country"),
        "episode": _val("episode"),
        "policy_type": d.get("policy_type", "N"),
        "policy_label": _val("policy_short_label"),
        "fuel_scope": _val("fuel_scope"),
        "in_force_or_announced": _val("in_force_or_announced"),
        "start_date": _val("verified_start_date"),
        "end_date": _val("verified_end_date"),
        "magnitude_eur_per_l": _val("verified_magnitude_eur_per_l"),
        "magnitude_eur_per_l_petrol": _val("verified_magnitude_eur_per_l_petrol"),
        "magnitude_eur_per_l_diesel": _val("verified_magnitude_eur_per_l_diesel"),
        "affects_general_retail": _norm_bool(d.get("affects_general_retail")),
        "confidence": _val("confidence"),
        "primary_source_url": _val("primary_source_url"),
        "secondary_source_url": _val("secondary_source_url"),
    }


def write_registry_csv() -> None:
    rows = [_csv_row(json.loads(f.read_text(encoding="utf-8")))
            for f in sorted(FACT_CHECKS.glob("*.json"))]
    rows.sort(key=lambda r: (r["country"], r["episode"]))
    out_path = OUT / "registry.csv"
    with out_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=_CSV_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    print(f"Wrote {out_path}")


def _update_readme_table() -> None:
    if not README.exists():
        return
    text = README.read_text(encoding="utf-8")
    block = "<!--TABLE-->\n" + render_summary_markdown() + "<!--/TABLE-->"
    new = re.sub(r"<!--TABLE-->.*?<!--/TABLE-->", block, text, flags=re.DOTALL)
    if new != text:
        README.write_text(new, encoding="utf-8")
        print(f"Updated registry table in {README}")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    write_registry_csv()
    out_summary = OUT / "app_registry_summary.tex"
    out_summary.write_text(render_summary_table(), encoding="utf-8")
    print(f"Wrote {out_summary}")
    for ep in ("2022", "2026"):
        out_path = OUT / f"app_registry_{ep}.tex"
        out_path.write_text(render_episode(ep), encoding="utf-8")
        print(f"Wrote {out_path}")
    _update_readme_table()


if __name__ == "__main__":
    main()
