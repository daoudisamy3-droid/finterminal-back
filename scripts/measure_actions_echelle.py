"""D72-0 : nombre d'actions depose hors d'echelle.

    python -m scripts.measure_actions_echelle --fetch   # fige le panel (reseau)
    python -m scripts.measure_actions_echelle           # relit le gel

Meme chemin que `/fundamentals/long` : `EDGARService` pour une cotation US
(`SEC_EDGAR_USER_AGENT` dans l'environnement, jamais imprime), le normalizer
Yahoo pour les autres. Cache desactive.
"""
import asyncio
import json
import os
import sys
from datetime import date
from pathlib import Path

from scripts.measure_year_ago_revenue import FIRST_PEERS, HELD_AND_WATCHED

OUT = Path(__file__).resolve().parent.parent / "docs" / "phase0" / "actions-echelle.json"
PANEL = HELD_AND_WATCHED + FIRST_PEERS
SHARES = ("shares_outstanding_diluted", "shares_outstanding_end")
KEPT = SHARES + ("net_income", "eps_diluted")

# Ecrit AVANT la lecture. Un point d'actions est « hors d'echelle » quand son
# rapport au temoin du MEME exercice sort de [1/100 ; 100]. Temoin : resultat
# net / BPA dilue ; sans lui, l'autre concept d'actions (nomme a part). Le
# facteur 100 laisse passer les divisions de titres non retraitees ; les
# rapports au-dela de 3 sont comptes a part, sans etre juges.
FACTOR = 100.0
WIDE = 3.0
# Controles : les deux points lus au MCP le 2026-11-28.
CONTROLS = (("MPWR", "shares_outstanding_diluted", 2010), ("KEX", "shares_outstanding_diluted", 2019))


async def _fetch_rows():
    from app.cache import Cache
    from app.services.edgar import EDGARService
    from app.services.yfinance_service import YFinanceService
    from app.utils.ticker_classifier import is_us_ticker

    edgar = EDGARService(os.environ["SEC_EDGAR_USER_AGENT"], Cache())
    yahoo = YFinanceService(Cache())
    rows = {}
    for symbol in PANEL:
        us = is_us_ticker(symbol)
        service = edgar if us else yahoo
        for attempt in (1, 2, 3):
            try:
                payload = await service.get_fundamentals_long(symbol)
            except Exception as error:  # nommee dans le gel, jamais avalee
                rows[symbol] = {"source": "edgar" if us else "yahoo", "error": type(error).__name__}
                await asyncio.sleep(5 * attempt)
                continue
            rows[symbol] = {
                "source": "edgar" if us else "yahoo",
                "series": {
                    name: [
                        {k: p.get(k) for k in ("year", "value", "end", "form", "filed", "tag_used") if k in p}
                        for p in ((payload.get("concepts") or {}).get(name) or {}).get("series") or []
                    ]
                    for name in KEPT
                },
            }
            break
        print(symbol, rows[symbol].get("error", "lu"), flush=True)
    return rows


def fetch():
    rows = asyncio.run(_fetch_rows())
    for symbol, concept, year in CONTROLS:
        points = (rows.get(symbol, {}).get("series") or {}).get(concept) or []
        if not any(p["year"] == year for p in points):
            print(f"controle muet ({symbol} {year}) : rien d'ecrit")
            sys.exit(3)
    OUT.write_text(
        json.dumps({"fetched": date.today().isoformat(), "rows": rows}, indent=1, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def judge(series):
    """Chaque point d'actions contre son temoin : (concept, an, valeur, temoin, rapport)."""
    by_year = {name: {p["year"]: p["value"] for p in series.get(name) or []} for name in KEPT}
    out = []
    for concept, other in (SHARES, SHARES[::-1]):
        for year, value in sorted(by_year[concept].items()):
            income, eps = by_year["net_income"].get(year), by_year["eps_diluted"].get(year)
            if income and eps:
                witness, kind = abs(income / eps), "resultat_net/bpa"
            else:
                witness, kind = by_year[other].get(year), "autre_concept"
            ratio = abs(value / witness) if witness else None
            if ratio is None:
                verdict = "sans_temoin"
            elif value == 0 or ratio < 1 / FACTOR or ratio > FACTOR:
                verdict = "hors_echelle"
            elif ratio < 1 / WIDE or ratio > WIDE:
                verdict = "ecart_large"
            else:
                verdict = "dans_l_echelle"
            out.append({
                "concept": concept, "year": year, "value": value, "witness": witness,
                "witness_kind": kind if witness else None, "ratio": ratio, "verdict": verdict,
            })
    return out


def main():
    if "--fetch" in sys.argv:
        fetch()
    frozen = json.loads(OUT.read_text(encoding="utf-8"))
    counts = {}
    print(f"gel du {frozen['fetched']}, hors d'echelle au-dela d'un facteur {FACTOR:.0f}")
    for symbol, row in frozen["rows"].items():
        if "error" in row:
            print(f"{symbol:8} {row['source']:5} en erreur : {row['error']}")
            continue
        judged = judge(row["series"])
        for point in judged:
            counts[point["verdict"]] = counts.get(point["verdict"], 0) + 1
        years = {c: len(row["series"].get(c) or []) for c in SHARES}
        print(f"{symbol:8} {row['source']:5} diluees={years[SHARES[0]]} fin={years[SHARES[1]]}")
        for point in judged:
            if point["verdict"] != "dans_l_echelle":
                ratio = "-" if point["ratio"] is None else f"{point['ratio']:.6g}"
                print(
                    f"    {point['verdict']:12} {point['concept']:27} {point['year']} "
                    f"valeur={point['value']:.0f} temoin={point['witness']} ({point['witness_kind']}) rapport={ratio}"
                )
    print(counts)


if __name__ == "__main__":
    main()
