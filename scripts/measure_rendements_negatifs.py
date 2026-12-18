"""Phase 0 de D218 - rendements negatifs servis comme la valeur de 100 $ investis.

Protocole et criteres : `docs/phase0/rendements-negatifs.md`.

    python -m scripts.measure_rendements_negatifs --fetch   # lit la SEC, fige le brut
    python -m scripts.measure_rendements_negatifs           # relit le gel avec la regle servie

Panel : toute societe des cadres `ecd` de la SEC dont un rendement est negatif,
celles dont un rendement est sous 20 (un pourcentage jamais negatif s'y
trouverait), plus 60 temoins repartis regulierement. Sortie 3 sans rien ecrire si
`EDGAR_IDENTITY` manque ou si plus d'un document sur vingt est en erreur.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from lxml import html

from app.services import governance
from scripts.measure_echelle_balises import _frames, _get

FROZEN = Path(__file__).resolve().parents[1] / "docs" / "phase0" / "rendements-negatifs-brut.json"
CONTROLS = 60
LOW = 20
TSR = governance._TSR_COLUMNS


def _values(firm: dict) -> list[float]:
    return [y[c] for y in firm["years"].values() for c in TSR if y.get(c) is not None]


def _read(cik: str, firm: dict) -> dict:
    """Les cases imprimees des deux colonnes, et l'intitule de leur tableau."""
    folder = f"https://www.sec.gov/Archives/edgar/data/{cik}/{firm['accn'].replace('-', '')}"
    items = json.loads(_get(f"{folder}/index.json"))["directory"]["item"]
    pages = [i for i in items if i["name"].endswith(".htm") and "index" not in i["name"]]
    main = max(pages, key=lambda i: int(i["size"] or 0))
    tree = html.fromstring(_get(f"{folder}/{main['name']}"))
    cells, heading = [], ""
    for node in tree.iter():
        if not isinstance(node.tag, str) or not node.tag.lower().endswith("nonfraction"):
            continue
        column = governance._SCALED_CONCEPTS.get(node.get("name") or "")
        if column not in TSR:
            continue
        row = next(node.iterancestors("tr"), None)
        text = " ".join(row.text_content().split()) if row is not None else ""
        cells.append([column, " ".join(node.text_content().split()), node.get("sign") or "",
                      int(node.get("scale") or 0), (node.tail or "").strip()[:10], text[:400]])
        table = next(node.iterancestors("table"), None)
        if not heading and table is not None:
            heading = re.sub(r"\s+", " ", table.text_content())[:900]
    return {"cells": cells, "heading": heading}


def fetch() -> dict | None:
    firms = _frames()
    ordered = sorted(firms, key=int)
    negative = [c for c in ordered if min(_values(firms[c]), default=0) < 0]
    low = [c for c in ordered if c not in negative and min(_values(firms[c]), default=LOW) < LOW]
    others = [c for c in ordered if c not in {*negative, *low} and _values(firms[c])]
    chosen = {c: "control" for c in (others[int(i * len(others) / CONTROLS)] for i in range(CONTROLS))}
    chosen |= {c: "low" for c in low} | {c: "negative" for c in negative}

    def one(cik: str) -> dict:
        firm = {**firms[cik], "group": chosen[cik],
                "years": {e: {c: y[c] for c in TSR if c in y} for e, y in firms[cik]["years"].items()}}
        try:
            return {**firm, **_read(cik, firms[cik])}
        except Exception as exc:  # noqa: BLE001 - la cause est figee, pas avalee
            return {**firm, "_error": f"{type(exc).__name__}: {exc}"[:200]}

    with ThreadPoolExecutor(6) as pool:
        rows = dict(zip(chosen, pool.map(one, chosen)))
    if sum("_error" in r for r in rows.values()) > len(rows) / 20:
        return None
    return {"read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "population": len(firms), "with_return": sum(bool(_values(f)) for f in firms.values()),
            "firms": rows}


def analyse(raw: dict) -> dict:
    """La regle servie, sur les exercices des cadres et les echelles du gel."""
    withheld, names, left = dict.fromkeys(("negative", "low", "control"), 0), {}, 0
    read = dict(withheld)
    for firm in raw["firms"].values():
        scales: dict[str, dict[float, int]] = {}
        for column, text, _, scale, *_ in firm.get("cells", []):
            digits = re.sub(r"[^\d.]", "", text)
            if re.fullmatch(r"\d+(?:\.\d+)?", digits):
                known = scales.setdefault(column, {})
                value = round(float(digits) * 10**scale, 2)
                known[value] = min(scale, known.get(value, scale))
        years = [{"fiscal_year_end": end, "peos": None,
                  **dict.fromkeys(governance._SCALED_CONCEPTS.values()), **values}
                 for end, values in sorted(firm["years"].items())]
        after = governance.withhold_misscaled(years, scales, [], False)
        hit = {y["fiscal_year_end"][:4]: y["scale_errors"] for y in after if y["scale_errors"]}
        left += sum((y[c] or 0) < 0 for y in after for c in TSR)
        read[firm["group"]] += 1
        if hit:
            withheld[firm["group"]] += 1
            names[firm["name"]] = [firm["group"], sorted(hit), sum(len(c) for c in hit.values())]
    return {"read": read, "withheld": withheld, "negative_left": left, "names": names}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args(argv)
    if args.fetch:
        raw = fetch() if os.environ.get("EDGAR_IDENTITY") else None
        if raw is None:
            sys.stdout.write("identite absente ou trop d'erreurs : rien d'ecrit\n")
            return 3
        FROZEN.write_text(json.dumps(raw, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    if not FROZEN.exists():
        sys.stdout.write("aucun gel\n")
        return 3
    raw = json.loads(FROZEN.read_text(encoding="utf-8"))
    result = analyse(raw)
    names = result.pop("names")
    sys.stdout.write(f"{raw['population']} societes, {raw['with_return']} avec un rendement ; {result}\n")
    for name, what in names.items():
        sys.stdout.write(f"   {ascii(name)} {what}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
