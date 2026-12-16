"""Phase 0 de D213 - le salaire median que la circulaire publie a cote du ratio.

Protocole et criteres : `docs/phase0/mediane-publiee.md`, ecrits avant la lecture
du panel neuf.

    python -m scripts.measure_mediane_publiee dev
    python -m scripts.measure_mediane_publiee neuf

Aucune lecture reseau : les gels de D171, D173, D176, D180 et les textes de
D212-2 (`mesures/avis-conseil`, relus par
`python -m scripts.measure_avis_conseil_numero --fetch <panel>`). Sortie 3 si l'un
d'eux manque.
"""

from __future__ import annotations

import argparse
import json
import sys

from app.services import governance
from scripts import measure_avis_conseil_numero as d212
from scripts import measure_remuneration_dirigeant as d171

PHASE0 = d212.PHASE0
PANELS = {
    "dev": (["dev"], ["remuneration-dirigeant", "mediane-salarie"]),
    "neuf": (["neuf", "neuf2", "neuf3"],
             ["ratio-mal-lu", "ratio-mal-lu-r2", "ratio-tronque"]),
}


def _rows(name: str) -> dict[str, dict]:
    """Par depot : le lu d'edgartools, les totaux balises (gels seulement), le passage."""
    from edgar.proxy.html_extractor import _find_pay_ratio_section, extract_ceo_pay_ratio

    texts, gels = PANELS[name]
    rows: dict[str, dict] = {}
    for part in texts:
        targets = json.loads((d212.TEXTS / f"{part}.json").read_text(encoding="utf-8"))
        for who, accession in targets.items():
            text = (d212.TEXTS / f"{accession}.txt").read_text(encoding="utf-8")
            read = extract_ceo_pay_ratio(text)
            if read:
                plain = text.replace("\xa0", " ")
                section = _find_pay_ratio_section(plain)
                start = plain.index(section)
                rows[accession] = {
                    "who": who, "ratio": read.ratio, "ceo": read.ceo_compensation,
                    "median": read.median_employee_compensation, "totals": [],
                    "section": section, "long": plain[start:start + governance.MEDIAN_SECTION_CHARS]}
    for part in gels:
        raw = json.loads((PHASE0 / f"{part}-brut.json").read_text(encoding="utf-8"))
        for symbol, row in raw["symbols"].items():
            if not row.get("ratio"):
                continue
            last = max((y["end"] for y in row["served"]), default=None)
            totals = list(d171.rule(row["facts"], d171.TOTAL, last)[2].values()) if last else []
            rows[row["accession"]] = {"who": symbol, **row["ratio"], "totals": totals,
                                      "section": row.get("ratio_excerpt", ""),
                                      "long": row.get("ratio_excerpt", "")}
    return rows


def _cause(text: str) -> str:
    near = {m.group(1) for m in governance._WRITTEN_DOLLARS.finditer(text)
            if "median" in text.lower()[max(0, m.start() - 300): m.end() + 100]}
    return "no_amount_near_median" if not near else "no_single_amount_matches_ratio"


def analyse(rows: dict[str, dict]) -> dict:
    count = {"depots": len(rows), "ratios_servis": 0, "absentes_avant": 0, "retrouvees": 0,
             "servies_avant": 0, "confirmees": 0, "remplacees": 0}
    found, left, replaced = [], [], []
    for accession, row in rows.items():
        served = governance.build_pay_ratio(
            row["ratio"], row["ceo"], row["median"], None, row["totals"],
            ratio_section=row["section"], median_section=row["long"])
        if not served["ratio"]:
            continue
        count["ratios_servis"] += 1
        median, reason = served["median_employee_compensation"], served["median_unavailable_reason"]
        # Sans passage long, `written_median` relit le court : on rejoue donc les
        # gardes d'avant avec un passage sans montant.
        before = governance.build_pay_ratio(
            row["ratio"], row["ceo"], row["median"], None, row["totals"],
            ratio_section=row["section"], median_section="-")["median_employee_compensation"]
        line = {"titre": row["who"], "depot": accession, "ratio": served["ratio"],
                "lue": row["median"], "avant": before, "servie": median}
        text = " ".join(row["long"].split())
        spot = text.find(f"{int(median):,}") if median else 0
        passage = text[max(0, spot - 260): spot + 40]
        if before is None:
            count["absentes_avant"] += 1
            if median is None:
                left.append({**line, "raison": reason, "cause": _cause(text)})
            else:
                count["retrouvees"] += 1
                found.append({**line, "passage": passage})
            continue
        count["servies_avant"] += 1
        alone = governance.written_median(served["ratio"], row["totals"], row["long"])
        count["confirmees"] += alone is not None and abs(alone - before) < 1
        if median != before:
            count["remplacees"] += 1
            replaced.append({**line, "passage": passage})
    return {"count": count, "remplacees": replaced, "retrouvees": found, "laissees": left}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("panel", choices=PANELS)
    name = parser.parse_args().panel
    try:
        rows = _rows(name)
    except FileNotFoundError as exc:
        sys.stderr.write(f"absent : {exc.filename}\n")
        return 3
    result = analyse(rows)
    (PHASE0 / f"mediane-publiee-{name}.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps(result["count"]) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
