"""One-off: add policy_type and policy_short_label to all 56 fact_check JSONs.

Controlled vocabulary for policy_type (combinations joined with "+"):
  N  None (no relevant policy)
  E  Excise duty change (cut or hike; sign in magnitude)
  V  VAT change
  M  Margin / price cap (administrative ceiling on retail margins or prices)
  T  Targeted transfer (lump-sum or means-tested; NOT at-pump)
  F  Administrative price freeze (state-administered retail prices)
  P  Private (non-government) cap
  B  Biofuel blending mandate change

policy_short_label is a 1-line human-readable nickname for the measure
(intended for map tooltips), or "None" / "Donor-clean" where no measure.

Run:  python provenance/classify_registry.py
"""

from __future__ import annotations

import json
from pathlib import Path

# direction: "cut" (price reduction → negative magnitude),
#            "hike" (price increase → positive magnitude),
#            "none" (no at-pump effect; magnitudes informational only).
# Sign normalization is applied only to retail-affecting cells; for T/N/P
# cells we leave any existing magnitude untouched (some carry informational
# values like BG_2022's 12.78 c/L means-tested discount).
CLASSIFICATIONS: dict[str, tuple[str, str, str]] = {
    "AT_2022": ("T",   "Pendlerpauschale increase (commuter transfer)",         "none"),
    "AT_2026": ("E+M", "Spritpreisbremse (excise cut + margin cap)",            "cut"),
    "BE_2022": ("E",   "Special excise cut + cliquet inverse claw-back",        "cut"),
    "BE_2026": ("N",   "Declined: no Hormuz response",                          "none"),
    "BG_2022": ("T",   "BGN 0.25/L means-tested vehicle-owner discount",        "none"),
    "BG_2026": ("T",   "Means-tested cash transfer (RMS 229/2026)",             "none"),
    "CY_2022": ("E",   "Excise cut (3 March 2022 Council of Ministers)",        "cut"),
    "CY_2026": ("E",   "Excise cut (Christodoulides 26 March 2026)",            "cut"),
    "CZ_2022": ("E",   "Act No. 131/2022 Sb. excise cut",                       "cut"),
    "CZ_2026": ("E",   "Diesel-only excise cut to EU minimum",                  "cut"),
    "DE_2022": ("E",   "Tankrabatt (Energiesteuersenkungsgesetz)",              "cut"),
    "DE_2026": ("E",   "Tankrabatt 2026 (Energiesteuer cut)",                   "cut"),
    "DK_2022": ("T",   "Varmecheck (heating-cost transfer)",                    "none"),
    "DK_2026": ("N",   "No measure (declined)",                                 "none"),
    "EE_2022": ("E",   "Diesel excise hike (1 May 2022; routine end of COVID relief)", "hike"),
    "EE_2026": ("N",   "Cancelled pre-legislated diesel hike; rates unchanged", "none"),
    "ES_2022": ("E",   "Bonificacion extraordinaria (at-pump per-litre subsidy)", "cut"),
    "ES_2026": ("E+V", "RDL 7/2026: VAT 21→10% + excise to EU minima",          "cut"),
    "FI_2022": ("B",   "Biofuel distribution obligation cut (19.5→12.0%)",      "cut"),
    "FI_2026": ("E",   "CO₂ excise component cut (EUR 62→51/t)",                "cut"),
    "FR_2022": ("E",   "Remise carburant (at-pump per-litre subsidy)",          "cut"),
    "FR_2026": ("P",   "TotalEnergies private price cap (no government measure)", "none"),
    "GR_2022": ("T",   "Power Pass / fuel pass (means-tested transfer)",        "none"),
    "GR_2026": ("E",   "Diesel pump subsidy (0.16 EUR/L pre-VAT)",              "cut"),
    "HR_2022": ("M",   "Maximum-retail-price Uredba (administrative cap)",      "cut"),
    "HR_2026": ("M",   "Tightened bi-weekly retail price cap",                  "cut"),
    "HU_2022": ("M",   "HUF 480/L retail price ceiling (Decree 624/2021)",      "cut"),
    "HU_2026": ("E",   "Decree 51/2026 (excise + sectoral measures)",           "cut"),
    "IE_2022": ("E",   "Mineral Oil Tax reduction (Donohoe, 9 March 2022)",     "cut"),
    "IE_2026": ("E",   "Mineral Oil Tax two-stage cut (24 Mar / 14 Apr 2026)",  "cut"),
    "IT_2022": ("E",   "DL 21/2022 'Decreto Energia/Ucraina' excise cut",       "cut"),
    "IT_2026": ("E",   "DL 33/2026 art. 2 excise cut (Hormuz response)",        "cut"),
    "LT_2022": ("N",   "No retail-affecting measure",                           "none"),
    "LT_2026": ("E",   "Excise fixed-component cut (16 April 2026)",            "cut"),
    "LU_2022": ("E",   "Solidaritéitspak at-pump price cut",                    "cut"),
    "LU_2026": ("N",   "Declined: no Hormuz response",                          "none"),
    "LV_2022": ("B",   "Biofuel blending requirement suspension",               "cut"),
    "LV_2026": ("E",   "Diesel-only excise cut (Apr–Jun 2026)",                 "cut"),
    "MT_2022": ("F",   "Administered retail price (Enemed Ltd state monopoly)", "cut"),
    "MT_2026": ("F",   "Administered retail price (Enemed Ltd state monopoly)", "cut"),
    "NL_2022": ("E",   "Excise cut 21% (1 April 2022)",                         "cut"),
    "NL_2026": ("N",   "Declined: no new excise/VAT cut",                       "none"),
    "PL_2022": ("E+V", "Tarcza Antyinflacyjna (excise + VAT cuts)",             "cut"),
    "PL_2026": ("E+V", "Ceny Paliwa Niżej (excise + VAT cuts)",                 "cut"),
    "PT_2022": ("E",   "ISP excise cut (Portaria-based)",                       "cut"),
    "PT_2026": ("E",   "ISP weekly-adjustment mechanism reactivation",          "cut"),
    "RO_2022": ("E",   "OUG 106/2022 state-co-funded at-pump reduction",        "cut"),
    "RO_2026": ("E",   "OUG 24/2026 diesel-only at-pump reduction",             "cut"),
    "SE_2022": ("E",   "Energiskatt temporary cut",                             "cut"),
    "SE_2026": ("E",   "Energiskatt temporary cut (Prop. 2025/26:236)",         "cut"),
    "SI_2022": ("M",   "Maximum-retail-price Uredba (cap)",                     "cut"),
    "SI_2026": ("E",   "Excise duty cut on petrol (NMB-95)",                    "cut"),
    "SK_2022": ("N",   "No retail-affecting measure",                           "none"),
    "SK_2026": ("N",   "Emergency package; no excise/VAT cut",                  "none"),
    "UK_2022": ("E",   "5p Fuel Duty cut (Spring Statement 2022)",              "cut"),
    "UK_2026": ("E",   "5p Fuel Duty cut extended through 31 Aug 2026",         "cut"),
}

MAGNITUDE_KEYS = (
    "verified_magnitude_eur_per_l",
    "verified_magnitude_eur_per_l_petrol",
    "verified_magnitude_eur_per_l_diesel",
)


def _normalize_sign(value: float | None, direction: str) -> float | None:
    """Enforce sign convention: cuts negative, hikes positive. Leave value
    untouched when direction is 'none' (T/N/P cells) or when value is
    None/0.0."""
    if value is None or direction == "none" or value == 0:
        return value
    target = -1.0 if direction == "cut" else 1.0
    return target * abs(value)


def main() -> None:
    root = Path("data/derived/fact_checks")
    files = sorted(root.glob("*.json"))
    assert len(files) == 56, f"expected 56 cells, found {len(files)}"

    missing = [f.stem for f in files if f.stem not in CLASSIFICATIONS]
    assert not missing, f"unclassified cells: {missing}"

    type_counts: dict[str, int] = {}
    flips: list[tuple[str, str, float, float]] = []
    for f in files:
        d = json.loads(f.read_text())
        ptype, label, direction = CLASSIFICATIONS[f.stem]
        d["policy_type"] = ptype
        d["policy_short_label"] = label
        for k in MAGNITUDE_KEYS:
            before = d.get(k)
            after = _normalize_sign(before, direction)
            if before is not None and after is not None and before != after:
                flips.append((f.stem, k, before, after))
            d[k] = after
        f.write_text(json.dumps(d, indent=2, ensure_ascii=False) + "\n")
        type_counts[ptype] = type_counts.get(ptype, 0) + 1

    print(f"Updated {len(files)} JSON files.\n")
    print("Type counts:")
    for t, n in sorted(type_counts.items(), key=lambda x: -x[1]):
        print(f"  {t:6}  {n}")
    print(f"\nSign flips applied: {len(flips)}")
    for stem, k, before, after in flips:
        suffix = k.replace("verified_magnitude_eur_per_l", "").lstrip("_") or "agg"
        print(f"  {stem:8}  {suffix:7}  {before:+.4f}  ->  {after:+.4f}")


if __name__ == "__main__":
    main()
