"""R65 : quel exercice servir quand le dernier echeancier de dette est incomplet.

    python -m scripts.measure_echeancier_dette --fetch   # fige le panel (reseau)
    python -m scripts.measure_echeancier_dette           # relit le gel

Meme chemin que `/fundamentals/long` : le CIK est celui que le service SERT
(`cik_source`, donc XOM -> 34088), jamais celui de la table lu a part.
`SEC_EDGAR_USER_AGENT` dans l'environnement, jamais imprime. Cache desactive.
"""
import asyncio
import json
import os
import sys
from datetime import date
from pathlib import Path

from app.services import xbrl_facts
from scripts.measure_year_ago_revenue import FIRST_PEERS, HELD_AND_WATCHED

OUT = Path(__file__).resolve().parent.parent / "docs" / "phase0" / "echeancier-dette.json"
# Les douze de la Phase 0 (`parallele-echeancier-dette.md`) puis le portefeuille,
# la watchlist et les premiers pairs.
PHASE0 = ["AAPL", "KEX", "RS", "JPM", "ARDX", "EOG", "XOM", "TTAN", "RIO", "CRWD", "TMDX", "MPWR"]
PANEL = list(dict.fromkeys(PHASE0 + HELD_AND_WATCHED + FIRST_PEERS))
PREFIX = "LongTermDebtMaturitiesRepaymentsOfPrincipal"
TRANCHE_SUFFIXES = {s for family in xbrl_facts._MATURITY_FAMILIES.values() for s in family}

# Regle ecrite AVANT la lecture : servir la date la plus recente portant au
# moins une tranche, une famille a la fois, les tranches manquantes a null.
# Elle tombe si la date la plus recente d'un titre ne porte qu'UNE tranche
# alors qu'une date anterieure en porte plus (une tranche isolee cacherait un
# echeancier entier).


async def _fetch_rows():
    from app.cache import Cache
    from app.services.edgar import EDGARService
    from app.utils.ticker_classifier import is_us_ticker

    edgar = EDGARService(os.environ["SEC_EDGAR_USER_AGENT"], Cache())
    rows = {}
    for symbol in PANEL:
        if not is_us_ticker(symbol):
            continue
        for attempt in (1, 2, 3):
            try:
                served = await edgar.get_fundamentals_long(symbol)
                facts = await edgar.get_company_facts_by_cik(served["cik"])
            except Exception as error:  # nommee dans le gel, jamais avalee
                rows[symbol] = {"error": type(error).__name__}
                await asyncio.sleep(5 * attempt)
                continue
            gaap = facts["facts"].get("us-gaap") or {}
            rows[symbol] = {
                "cik": served["cik"],
                "taxonomy": served["taxonomy"],
                "currency": served["currency"],
                "closings": sorted(xbrl_facts.fiscal_year_ends(facts))[-8:],
                "served": served["debt_maturities"],
                "tags": {
                    tag: {
                        unit: [
                            {k: r.get(k) for k in ("end", "val", "form", "filed", "accn")}
                            for r in values
                        ]
                        for unit, values in node["units"].items()
                    }
                    for tag, node in gaap.items()
                    if tag.startswith(PREFIX)
                },
            }
            break
        print(symbol, rows[symbol].get("error", "lu"), flush=True)
    await edgar.close()
    return rows


def fetch():
    rows = asyncio.run(_fetch_rows())
    if not rows.get("AAPL", {}).get("tags"):
        print("controle muet (AAPL sans echeancier) : rien d'ecrit")
        sys.exit(3)
    OUT.write_text(
        json.dumps({"fetched": date.today().isoformat(), "rows": rows}, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )


def exercises(row):
    """{(famille, fin): nombre de tranches deposees dans un rapport annuel}."""
    seen = {}
    for tag, units in row["tags"].items():
        if tag.removeprefix(PREFIX) not in TRANCHE_SUFFIXES:
            continue  # `RemainderOfFiscalYear` est un poste de 10-Q
        family = "roulant" if "Rolling" in tag else "fixe"
        for values in units.values():
            for r in values:
                if xbrl_facts._is_annual_report(r):
                    seen.setdefault((family, r["end"]), set()).add(tag)
    return {key: len(tags) for key, tags in seen.items()}


def main():
    if "--fetch" in sys.argv:
        fetch()
    frozen = json.loads(OUT.read_text(encoding="utf-8"))
    print(f"gel du {frozen['fetched']}")
    for symbol, row in frozen["rows"].items():
        if "error" in row:
            print(f"{symbol:6} en erreur : {row['error']}")
            continue
        found = exercises(row)
        last = sorted(found, key=lambda k: (k[1], found[k]), reverse=True)[:4]
        closing = row["closings"][-1] if row["closings"] else None
        print(f"{symbol:6} {row['taxonomy'] or '-':9} cloture={closing}  " + "  ".join(
            f"{family}:{end}={found[(family, end)]}" for family, end in last
        ))
        served = row["served"]
        values = " ".join(
            "-" if v is None else f"{v / 1e6:g}" for v in served["tranches"].values()
        )
        print(f"       servi : {served['fiscal_period_end']} {served['family']} "
              f"{served['reason'] or ''} [{values}] M")


if __name__ == "__main__":
    main()
