"""Fixture de R121-1 : les companyfacts des dix titres de R121-0, réduits.

Rejouable : `python -m scripts.build_fixture_r121_pit` (lit
`mesures/companyfacts.zip`, le bulk SEC du 2026-11-23 qu'a lu R121-0).

On ne garde que ce que les tests de `xbrl_pit` lisent : les balises des
chaînes `revenues`, `net_income` et `assets` (les trois notions mesurées par
R121-0) plus `ProfitLoss` en us-gaap, la balise du gel, et seulement les lignes
de rapports annuels. Rien n'est modifié dans une ligne gardée : la fixture est
un sous-ensemble du bulk, octet pour octet sur chaque valeur.
"""

from __future__ import annotations

import json
import sys
import zipfile
from pathlib import Path

from app.services import xbrl_facts

ZIP = "mesures/companyfacts.zip"
GEL = "docs/phase0/r121-pit-companyfacts.json"
OUT = Path("tests/fixtures/pit/r121_panel.json")
NOTIONS = ("revenues", "net_income", "assets")


def _tags() -> dict[str, set[str]]:
    tags: dict[str, set[str]] = {xbrl_facts.USGAAP: set(), xbrl_facts.IFRS: set()}
    for name in NOTIONS:
        concept = xbrl_facts.CONCEPTS[name]
        tags[xbrl_facts.USGAAP].update(concept.usgaap)
        tags[xbrl_facts.IFRS].update(concept.ifrs)
    # Le gel de R121-0 lit aussi ces balises (« première présente ») : les
    # garder permet de rejouer ses 90 cas balise par balise.
    tags[xbrl_facts.USGAAP].update({"ProfitLoss", "SalesRevenueNet"})
    tags[xbrl_facts.IFRS].update({"ProfitLoss", "Revenue"})
    return tags


def main() -> int:
    gel = json.loads(Path(GEL).read_text(encoding="utf-8"))
    tags = _tags()
    zf = zipfile.ZipFile(ZIP)
    out: dict[str, dict] = {}
    for line in gel["panel"]:
        payload = json.loads(zf.read(f"CIK{line['cik']:010d}.json"))
        facts: dict[str, dict] = {}
        for taxonomy, keep in tags.items():
            nodes = (payload.get("facts") or {}).get(taxonomy) or {}
            for tag in sorted(keep & set(nodes)):
                units = {}
                for unit, rows in (nodes[tag].get("units") or {}).items():
                    annual = [r for r in rows if xbrl_facts._is_annual_report(r)]
                    if annual:
                        units[unit] = annual
                if units:
                    facts.setdefault(taxonomy, {})[tag] = {"units": units}
        out[line["symbol"]] = {
            "cik": payload.get("cik"),
            "entityName": payload.get("entityName"),
            "facts": facts,
        }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, separators=(",", ":"), sort_keys=True), encoding="utf-8")
    sys.stdout.write(f"{OUT} : {OUT.stat().st_size} octets, {len(out)} titres\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
