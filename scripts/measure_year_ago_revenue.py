"""D71-0 : `yearAgoRevenue` des previsions contre le chiffre d'affaires publie.

    python -m scripts.measure_year_ago_revenue --fetch   # fige le panel (reseau)
    python -m scripts.measure_year_ago_revenue           # relit le gel

Meme source que le service (`yfinance_service` : `revenue_estimate`), comparee
aux comptes annuels du meme `Ticker` (`income_stmt`).
"""
import json
import math
import sys
from datetime import date
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "docs" / "phase0" / "year-ago-revenue.json"

# Portefeuille, watchlist, premier pair de `ticker_peers` de chacun (MCP,
# 2026-11-28). ACIW est le premier pair de TTAN et de NAVN.
HELD_AND_WATCHED = ["RIO", "AIXA.DE", "EOG", "TMDX", "TTAN", "NAVN", "6525.T", "RS", "MPWR", "KEX", "ARDX"]
FIRST_PEERS = ["BGL", "ELG.DE", "OXY", "AXGN", "ACIW", "285A.T", "RGLD", "ADI", "MATX", "COLL"]

# Ecrit AVANT la lecture. Un titre est « en ecart » quand `yearAgoRevenue` de
# l'exercice en cours (`0y`) s'eloigne de plus de 5 % des DEUX derniers
# exercices publies (le second couvre une prevision pas encore basculee), sur
# `Total Revenue` comme sur `Operating Revenue`.
THRESHOLD = 0.05
CONTROL = "6525.T"
REVENUE_ROWS = ("Total Revenue", "Operating Revenue")


def _number(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(number) else number


def _columns(frame, count):
    """Les `count` exercices les plus recents d'un compte de resultat."""
    if frame is None or frame.empty:
        return []
    out = []
    for column in sorted(frame.columns, reverse=True)[:count]:
        values = {row: _number(frame.at[row, column]) for row in REVENUE_ROWS if row in frame.index}
        out.append({"end": str(column)[:10], **values})
    return out


def fetch_one(symbol):
    import yfinance

    ticker = yfinance.Ticker(symbol)
    estimates = ticker.revenue_estimate
    row = {}
    if estimates is not None and not estimates.empty and "0y" in estimates.index:
        row = {key: estimates.at["0y", key] for key in estimates.columns}
    quarters = _columns(ticker.quarterly_income_stmt, 4)
    info = ticker.info or {}
    return {
        "yearAgoRevenue": _number(row.get("yearAgoRevenue")),
        "avg_0y": _number(row.get("avg")),
        "analysts": _number(row.get("numberOfAnalysts")),
        "estimate_currency": row.get("currency"),
        "financial_currency": info.get("financialCurrency"),
        "annual": _columns(ticker.income_stmt, 3),
        "quarters": quarters,
    }


def fetch():
    rows = {}
    for symbol in HELD_AND_WATCHED + FIRST_PEERS:
        try:
            rows[symbol] = fetch_one(symbol)
        except Exception as error:  # nommee dans le gel, jamais avalee
            rows[symbol] = {"error": type(error).__name__}
    control = rows[CONTROL]
    if control.get("yearAgoRevenue") is None or not control.get("annual"):
        print("controle muet : rien d'ecrit")
        sys.exit(3)
    OUT.write_text(
        json.dumps({"fetched": date.today().isoformat(), "rows": rows}, indent=1, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def gap(value, published):
    return None if not published else value / published - 1


def judge(row):
    """(verdict, ecart au dernier exercice, exercice qui concorde)."""
    value = row.get("yearAgoRevenue")
    annual = row.get("annual") or []
    if "error" in row:
        return "lecture_en_erreur", None, None
    if not value:
        return "sans_valeur", None, None
    if not annual:
        return "sans_comptes", None, None
    estimate, financial = row.get("estimate_currency"), row.get("financial_currency")
    if estimate and financial and estimate != financial:
        return "devises_differentes", None, None
    latest = gap(value, annual[0].get("Total Revenue"))
    for column in annual[:2]:
        for name in REVENUE_ROWS:
            relative = gap(value, column.get(name))
            if relative is not None and abs(relative) <= THRESHOLD:
                return "concorde", latest, column["end"]
    return "ecart", latest, None


def main():
    if "--fetch" in sys.argv:
        fetch()
    frozen = json.loads(OUT.read_text(encoding="utf-8"))
    counts = {}
    print(f"gel du {frozen['fetched']}, seuil {THRESHOLD:.0%}")
    for symbol, row in frozen["rows"].items():
        verdict, latest, end = judge(row)
        counts[verdict] = counts.get(verdict, 0) + 1
        quarters = [q.get("Total Revenue") for q in row.get("quarters") or []]
        trailing = sum(quarters) if len(quarters) == 4 and all(q is not None for q in quarters) else None
        print(
            f"{symbol:8} {verdict:20} yearAgo={row.get('yearAgoRevenue')} "
            f"ecart_dernier={'-' if latest is None else f'{latest:+.1%}'} concorde_avec={end or '-'} "
            f"4_trimestres={trailing} comptes={[(c['end'], c.get('Total Revenue')) for c in (row.get('annual') or [])]}"
        )
    print(counts)


if __name__ == "__main__":
    main()
