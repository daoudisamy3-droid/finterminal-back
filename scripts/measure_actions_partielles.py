"""D203-8 : une partie des actions servie comme le tout (UEIC, RGR).

    python -m scripts.measure_actions_partielles --fetch   # lit la SEC, fige les panels
    python -m scripts.measure_actions_partielles           # analyse le gel et rejoue les grilles gelees

Chaque circulaire est lue avec la chaine d'avant le lot (`BEFORE`) et la courante, par les
fonctions de D203-5 et D203-7. `cible` vient de la recherche plein texte de la SEC : le tirage
ordinaire porte trop peu de tableaux a deux colonnes d'actions.
Protocole : docs/phase0/actions-partielles.md.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.parse
import urllib.request

from scripts import measure_actions_en_prime as bonus
from scripts import measure_exercices_non_lus as unread
from scripts import measure_exercices_omis as omis
from scripts import measure_lignes_glissees as shifted
from scripts.measure_actions_administrateurs import ROOT
from scripts.measure_numero_du_bulletin import SEARCH
from scripts.measure_remuneration_dirigeant import ATTEMPTS

RAWS = (ROOT / "actions-partielles-brut.json", ROOT / "actions-partielles-brut-2.json")
OUT = ROOT / "actions-partielles.json"
BEFORE = "302754de"
# titre : lignes servies, puis un montant publie (exercice, colonne, montant)
CONTROL = {
    "UEIC": (16, 2024, "stock_awards", 185505), "RGR": (15, 2024, "stock_awards", 2062600),
    "LFUS": (17, 2025, "stock_awards", 16820241), "PTRN": (9, 2025, "stock_awards", 43517460),
    "UNF": (15, 2024, "stock_awards", 1249997), "FCNCA": (15, 2024, "non_equity_incentive", 9706250),
}
OPEN = (*CONTROL, "FOXF", "CHCT", "ALLO", "VNOM", "CW", "FELE", "SKYW", "OCFC", "BL", "GEN", "GS", "CNS",
        "CSCO", "CERT", "PWP", "EOG", "CRWD", "TMDX")
QUERIES = ("Performance Stock Awards", "Time-Based Stock Awards", "Performance-Based Stock Awards")
YEARS = (("2026-01-01", "2026-12-16"), ("2025-01-01", "2025-12-31"))
MAX_TARGETS = 60


def _json(url: str) -> dict:
    request = urllib.request.Request(url, headers={"User-Agent": os.environ["EDGAR_IDENTITY"]})
    for attempt in range(ATTEMPTS):  # la recherche plein texte rend des 500 passagers
        try:
            with urllib.request.urlopen(request, timeout=60) as answer:
                return json.load(answer)
        except OSError:
            if attempt == ATTEMPTS - 1:
                raise
            time.sleep(5 * (attempt + 1))
    raise AssertionError("jamais atteint")


def _targets(read: set[str], year: tuple[str, str]) -> list[str]:
    """Les titres dont une circulaire porte une de ces phrases, jamais geles ni relus."""
    tickers: dict[int, str] = {}
    for row in _json("https://www.sec.gov/files/company_tickers.json").values():
        tickers.setdefault(row["cik_str"], row["ticker"])
    found: dict[str, None] = {}
    for query in QUERIES:
        for at in range(0, 300, 100):
            hits = _json(SEARCH + urllib.parse.urlencode({
                "q": f'"{query}"', "forms": "DEF 14A", "dateRange": "custom",
                "startdt": year[0], "enddt": year[1], "from": at}))["hits"]["hits"]
            for hit in hits:
                symbol = tickers.get(int(hit["_source"]["ciks"][0]))
                if symbol and symbol not in read:
                    found[symbol] = None
            time.sleep(0.5)
    return list(found)[:MAX_TARGETS]


def panels() -> dict[str, list[str]]:
    frozen = {s for path in ROOT.glob("*.json")
              for s, tables in omis.base.cases._grids(path).items() if "executives" in tables}
    done = sum(p.exists() for p in RAWS)
    read = {s for p in (*bonus.RAWS, *RAWS) if p.exists()
            for rows in json.loads(p.read_text(encoding="utf-8"))["panels"].values() for s in rows}
    drawn = next(v for k, v in bonus.panels().items() if k != "vu")
    neuf = [s for s in drawn if s not in read | set(OPEN)]
    return {"vu": list(OPEN), f"neuf_{done + 1}": neuf,
            f"cible_{done + 1}": _targets(frozen | read | {*OPEN, *neuf}, YEARS[done])}


def _checked(rows: dict[str, dict]) -> dict:
    """C0 : le compte des lignes, et le montant publie parmi ceux de son exercice.

    Un titre inchange n'a pas ses lignes au gel : UNF, dont les actions ne doivent PAS bouger.
    """
    return {s: [r["executives"]["after"] == count and (s == "UNF" and r["executives"]["same"] or any(
                    row["year"] == year and row[column] == amount
                    for row in r["executives"].get("rows", ()))), r["executives"]["after"]]
            for s, (count, year, column, amount) in CONTROL.items() for r in [rows[s]]}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    if args.fetch:
        target = next((p for p in RAWS if not p.exists()), None)
        if target is None:  # un gel ne se relit pas
            return 0
        if not os.environ.get("EDGAR_IDENTITY"):
            sys.stdout.write("EDGAR_IDENTITY absent : rien ecrit\n")
            return 3
        unread.BEFORE = BEFORE
        raw = unread.fetch(panels())
        if any(sum("_error" in r for r in rows.values()) > len(rows) // 4
               for rows in raw["panels"].values()):
            sys.stdout.write("panel illisible : rien ecrit\n")
            return 3
        target.write_text(json.dumps(raw, ensure_ascii=False, separators=(",", ":")) + "\n",
                          encoding="utf-8")
        return 0
    # `vu` y est relu avec la regle finale
    panels_ = {panel: rows for path in RAWS if path.exists()
               for panel, rows in json.loads(path.read_text(encoding="utf-8"))["panels"].items()}
    result: dict = {panel: omis.base.analyse(rows) | {"C1_changed_amounts": shifted.changed_amounts(rows),
                                                      "unread": unread._counts(rows)}
                    for panel, rows in panels_.items()}
    result["C0_control"] = _checked(panels_["vu"])
    bonus.BEFORE = BEFORE
    result["gel"] = bonus.replay()
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps(result, ensure_ascii=False, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
