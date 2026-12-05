"""D91, Phase 0 : le portefeuille du vendredi comparé à l'indice du jeudi.

    python -m scripts.measure_benchmark_seance --fetch   # fige séries et cotations Yahoo
    python -m scripts.measure_benchmark_seance           # rejoue sur les gels, hors réseau

Deux gels : `docs/phase0/benchmark-seance-servi.json` (champs recopiés du MCP,
`portfolio_benchmark` v3 et `ticker_quote`) et `docs/phase0/benchmark-seance.json`
(séries quotidiennes de 10 jours et métadonnées de cotation, par `--fetch`).

Critères fixés avant lecture (code de sortie 1 si l'un tombe, 3 si un gel manque) :
C1. Les points reportés du payload servi sont des jours SANS séance à Londres (XLON),
    sauf ceux que la règle de D90 nomme en retard (« la place a coté entre la dernière
    clôture et le jour du point ») : un férié n'est pas un retard.
C2. Sur le gel, la ligne de l'indice datée de la séance de valorisation n'a pas de
    clôture alors que XLON a coté ce jour-là (le défaut de la file est reproduit).
C3. La cotation officielle de l'indice est datée (date locale de Londres) de la séance
    de valorisation, et postérieure à la clôture PUBLIÉE de cette séance.
C4. Sur chaque symbole du gel dont la ligne quotidienne de la date de la cotation a une
    clôture, la cotation officielle lui est égale à 0,05 % près : le prix publié après
    la cloche EST la clôture que la série écrira. Au moins un symbole doit être jugé.
C5. Chaque ligne du portefeuille est valorisée (`/summary`) par une cotation datée de
    la séance de valorisation : le côté portefeuille est déjà au prix de la séance.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import exchange_calendars as xcals
import pandas as pd

SERVED = Path("docs/phase0/benchmark-seance-servi.json")
FREEZE = Path("docs/phase0/benchmark-seance.json")
SYMBOLS = ("ISDW.L", "RIO", "AIXA.DE", "EOG", "TMDX", "TTAN")
TOLERANCE = 0.0005


def fetch() -> None:
    import yfinance as yf

    out = {"fetched_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
           "source": "yfinance Ticker.history(period='10d', interval='1d') + history_metadata",
           "series": {}, "quotes": {}}
    for symbol in SYMBOLS:
        ticker = yf.Ticker(symbol)
        df = ticker.history(period="10d", interval="1d")
        rows = []
        for ts, row in df.iterrows():
            close = row.get("Close")
            rows.append({"date": ts.date().isoformat(),
                         "close": None if close != close else round(float(close), 4)})
        out["series"][symbol] = rows
        meta = ticker.history_metadata or {}
        out["quotes"][symbol] = {
            "price": meta.get("regularMarketPrice"),
            "time": meta.get("regularMarketTime"),
            "previous_close": meta.get("previousClose"),
            "timezone": meta.get("exchangeTimezoneName"),
        }
    FREEZE.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"gel ecrit : {FREEZE} ({len(out['series'])} series)")


def late(last: date, day: date, cal) -> bool:
    lo, hi = pd.Timestamp(last + timedelta(days=1)), pd.Timestamp(day)
    return lo <= hi and len(cal.sessions_in_range(lo, hi)) > 0


def c1(served: dict, cal) -> bool:
    dates = [date.fromisoformat(d) for d in served["benchmark"]["carried_forward_dates"]]
    ok = True
    print("C1  points reportes du payload servi, juges au calendrier XLON")
    for day in dates:
        session = cal.is_session(pd.Timestamp(day))
        prev = cal.date_to_session(pd.Timestamp(day - timedelta(days=1)), direction="previous").date()
        delayed = late(prev, day, cal) and session
        print(f"    {day}  seance XLON={session}  retard={delayed}")
        ok = ok and (not session or delayed)
    holidays = sum(1 for d in dates if not cal.is_session(pd.Timestamp(d)))
    print(f"    feries : {holidays} ; retards : {len(dates) - holidays}")
    return ok


def c2_to_c4(frozen: dict, valuation: date, cal) -> tuple[bool, bool, bool]:
    rows = frozen["series"]["ISDW.L"]
    row = next((r for r in rows if r["date"] == valuation.isoformat()), None)
    ok2 = row is not None and row["close"] is None and cal.is_session(pd.Timestamp(valuation))
    print(f"C2  ligne ISDW.L du {valuation} : {row} ; seance XLON={cal.is_session(pd.Timestamp(valuation))}")

    quote = frozen["quotes"]["ISDW.L"]
    moment = datetime.fromtimestamp(quote["time"], timezone.utc) if quote.get("time") else None
    local = moment.astimezone(ZoneInfo(quote["timezone"])).date() if moment and quote.get("timezone") else None
    close_at = cal.session_close(pd.Timestamp(valuation)).to_pydatetime() if cal.is_session(pd.Timestamp(valuation)) else None
    ok3 = bool(quote.get("price")) and local == valuation and close_at is not None and moment >= close_at
    print(f"C3  cotation ISDW.L {quote.get('price')} a {moment} (date locale {local}) ;"
          f" cloture publiee XLON {close_at}")

    judged, bad = 0, []
    print("C4  cotation officielle contre la cloture quotidienne de sa date")
    for symbol, q in frozen["quotes"].items():
        if not q.get("time") or not q.get("timezone") or not q.get("price"):
            print(f"    {symbol:8} cotation incomplete")
            continue
        day = datetime.fromtimestamp(q["time"], timezone.utc).astimezone(ZoneInfo(q["timezone"])).date()
        line = next((r for r in frozen["series"][symbol] if r["date"] == day.isoformat()), None)
        if line is None or line["close"] is None:
            print(f"    {symbol:8} {day} : pas de cloture quotidienne, non juge")
            continue
        gap = abs(q["price"] / line["close"] - 1)
        judged += 1
        if gap > TOLERANCE:
            bad.append(symbol)
        print(f"    {symbol:8} {day} cotation {q['price']} cloture {line['close']} ecart {gap:.5%}")
    print(f"    juges {judged}, hors tolerance {bad}")
    return ok2, ok3, judged > 0 and not bad


def c5(served: dict, valuation: date) -> bool:
    dates = {t: v[0][:10] for t, v in served["summary_lines_priced_at"].items()}
    print(f"C5  dates des prix du portefeuille : {sorted(set(dates.values()))}")
    return all(d == valuation.isoformat() for d in dates.values())


def m6(served: dict) -> None:
    b, q = served["benchmark"], served["quote_isdw"]
    # Le change de la valeur terminale est relu dans le payload : valeur = parts x cours / taux.
    rate = b["units"] * b["last_price_native"] / b["final_value_eur"]
    value = b["units"] * q["price"] / rate
    print(f"M6  indice au cours de jeudi {b['final_value_eur']:.2f} EUR, ecart {b['delta_value_eur']:.2f} EUR")
    print(f"    indice a la cotation de vendredi {value:.2f} EUR, ecart"
          f" {b['portfolio_final_value_eur'] - value:.2f} EUR (taux relu {rate:.5f})")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fetch", action="store_true")
    if parser.parse_args().fetch:
        fetch()
    if not SERVED.exists() or not FREEZE.exists():
        print("gel absent : lancer --fetch (et recopier le payload servi)")
        return 3
    served = json.loads(SERVED.read_text(encoding="utf-8"))
    frozen = json.loads(FREEZE.read_text(encoding="utf-8"))
    valuation = date.fromisoformat(served["benchmark"]["valuation_date"])
    cal = xcals.get_calendar("XLON")
    print(f"gel {frozen['fetched_at']} ; payload servi lu a {served['read_at']}")
    ok1 = c1(served, cal)
    ok2, ok3, ok4 = c2_to_c4(frozen, valuation, cal)
    ok5 = c5(served, valuation)
    m6(served)
    verdicts = {"C1": ok1, "C2": ok2, "C3": ok3, "C4": ok4, "C5": ok5}
    print(" ; ".join(f"{k} {'tient' if v else 'tombe'}" for k, v in verdicts.items()))
    return 0 if all(verdicts.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
