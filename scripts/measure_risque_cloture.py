"""D90, Phase 0 : un payload de risque rangé sous une séance que la source n'a pas encore close.

    python -m scripts.measure_risque_cloture --fetch   # fige les séries Yahoo du portefeuille
    python -m scripts.measure_risque_cloture           # rejoue sur le gel, hors réseau

Quatre mesures, toutes rejouables hors réseau sauf le gel :

M1. Les payloads dérivés rangés sous une séance, et leur durée de vie : lus dans
    `CACHE_TTL` (la clé de chacun porte la séance, cf. leur `build_*_cache_key`).
M2. Combien de temps la clé d'une séance vit à l'horloge de `last_closed_session_date` :
    un pas par heure sur 14 jours, la plus longue durée de vie d'une même clé.
M3. Le calendrier : XNYS et XNAS ont-ils les mêmes jours de séance (la source donne
    un fuseau, pas une place) ; les jours où New York cote et Francfort non (un férié
    n'est pas un trou).
M4. Sur le gel : quelles lignes s'arrêtent avant la séance de la clé alors que leur
    place a coté entre-temps, par la règle fixée AVANT lecture :
    « en retard » = il existe une séance publiée d de la place avec
    dernière séance de la ligne < d <= séance de la clé.

Critères fixés avant lecture (code de sortie 1 si l'un tombe) :
C1. XNYS et XNAS ont exactement les mêmes jours de séance sur les bornes communes.
C2. Sur le gel, la règle nomme en retard EXACTEMENT les lignes dont la dernière
    clôture précède la séance de la clé. Écrit d'abord comme la liste fixe « RIO,
    AIXA.DE, EOG, TMDX » (celle du payload servi à 01:47 UTC) : TOMBÉ au premier
    gel, 01:55 UTC, parce que Yahoo y servait aussi TTAN au 04/12 sans clôture,
    huit minutes après qu'elle eut valorisé TTAN au 04/12 (77,08 $). La règle
    n'était pas en cause, la liste si ; `docs/phase0/risque-cloture.md` §M4.
C3. Aucun jour férié de Francfort où New York cote ne rend une ligne XETRA « en
    retard » (rejoué sur les 2 ans du calendrier, ligne à jour la veille).
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import exchange_calendars as xcals
import pandas as pd

from app.config import CACHE_TTL
from app.services.risk import last_closed_session_date

FREEZE = Path("docs/phase0/risque-cloture.json")
QUOTES = {"RIO": "America/New_York", "AIXA.DE": "Europe/Berlin", "EOG": "America/New_York",
          "TMDX": "America/New_York", "TTAN": "America/New_York"}
CALENDAR_OF = {"America/New_York": "XNYS", "Europe/Berlin": "XETR"}

# M1 : payloads dont la clé porte la séance close (lu dans le code, fichier par fichier).
SESSION_KEYED = (
    ("portfolio_risk", "risk", "app/services/risk.py build_cache_key"),
    ("portfolio_stress_historical", "portfolio_stress", "app/services/portfolio_stress.py build_cache_key"),
    ("ticker_volatility", "risk", "app/services/risk.py build_ticker_volatility_cache_key"),
    ("ticker_volatility_cones", "risk", "app/services/risk.py build_ticker_cones_cache_key"),
    ("ticker_risk_metrics", "risk_metrics", "app/services/risk.py build_risk_metrics_cache_key"),
    ("ticker_relative_valuation", "relative_valuation", "app/services/relative_valuation.py"),
    ("ticker_equity_valuation", "valuation", "app/services/valuation.py"),
    ("serie yfinance 1d (reference D54-1)", "ohlcv_daily_open", "app/services/yfinance_service.py"),
)


def behind(last: date, session: date, tz_name: str) -> bool | None:
    """La règle de M4. `None` : place non tabulée ou hors des bornes du calendrier."""
    mic = CALENDAR_OF.get(tz_name)
    if mic is None:
        return None
    cal = xcals.get_calendar(mic)
    lo, hi = pd.Timestamp(last + timedelta(days=1)), pd.Timestamp(session)
    if lo > hi:
        return False
    if lo < cal.first_session or hi > cal.last_session:
        return None
    return len(cal.sessions_in_range(lo, hi)) > 0


def fetch() -> None:
    import yfinance as yf

    out = {"fetched_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
           "source": "yfinance Ticker.history(period='10d', interval='1d')", "series": {}}
    for quote in QUOTES:
        df = yf.Ticker(quote).history(period="10d", interval="1d")
        rows = []
        for ts, row in df.iterrows():
            close = row.get("Close")
            rows.append({"date": ts.date().isoformat(),
                         "close": None if close != close else round(float(close), 4),
                         "volume": None if row.get("Volume") != row.get("Volume") else int(row["Volume"])})
        out["series"][quote] = rows
    FREEZE.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"gel ecrit : {FREEZE} ({len(out['series'])} series)")


def m1() -> None:
    print("M1  payload / cle de TTL / secondes")
    for name, key, where in SESSION_KEYED:
        print(f"    {name:38} {key:20} {CACHE_TTL[key]:>7}  ({where})")


def m2() -> None:
    start = datetime(2026, 11, 23, 0, 0, tzinfo=timezone.utc)
    lives: dict[date, list[datetime]] = {}
    for h in range(14 * 24):
        t = start + timedelta(hours=h)
        lives.setdefault(last_closed_session_date(t), []).append(t)
    longest = max(len(v) for v in lives.values())
    weekend = [k for k in lives if k.weekday() >= 5]
    print(f"M2  cles distinctes sur 14 j : {len(lives)} ; plus longue vie : {longest} h ;"
          f" cles datees d'un samedi ou dimanche : {len(weekend)}")


def m3() -> bool:
    nyse, nasdaq, xetr = (xcals.get_calendar(m) for m in ("XNYS", "XNAS", "XETR"))
    lo = max(nyse.first_session, nasdaq.first_session)
    hi = min(nyse.last_session, nasdaq.last_session)
    a = set(nyse.sessions_in_range(lo, hi))
    b = set(nasdaq.sessions_in_range(lo, hi))
    print(f"M3  XNYS {len(a)} seances, XNAS {len(b)}, ecart {len(a ^ b)} ({lo.date()} -> {hi.date()})")
    lo2 = max(lo, xetr.first_session)
    hi2 = min(hi, xetr.last_session)
    holes = sorted(d for d in a if lo2 <= d <= hi2 and not xetr.is_session(d)
                   and d.year in (2025, 2026))
    print(f"    jours ou New York cote et Francfort non (2025-2026) : {len(holes)}"
          f" -> {[d.date().isoformat() for d in holes]}")
    false_behind = []
    for d in holes:
        prev = xetr.date_to_session(d - pd.Timedelta(days=1), direction="previous")
        if behind(prev.date(), d.date(), "Europe/Berlin"):
            false_behind.append(d.date().isoformat())
    print(f"    C3 : feries de Francfort pris pour un retard : {len(false_behind)}")
    return len(a ^ b) == 0 and not false_behind


def m4() -> bool:
    if not FREEZE.exists():
        print("M4  gel absent : lancer --fetch")
        return False
    frozen = json.loads(FREEZE.read_text(encoding="utf-8"))
    at = datetime.strptime(frozen["fetched_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    session = last_closed_session_date(at)
    print(f"M4  gel {frozen['fetched_at']} ; seance de la cle (horloge New York) : {session}")
    late, expected = [], set()
    for quote, rows in frozen["series"].items():
        closed = [r["date"] for r in rows if r["close"] is not None and r["date"] <= session.isoformat()]
        last = date.fromisoformat(max(closed))
        tail = rows[-1]
        verdict = behind(last, session, QUOTES[quote])
        print(f"    {quote:8} derniere cloture {last}  derniere ligne {tail['date']} close={tail['close']}"
              f" volume={tail['volume']}  en retard={verdict}")
        if verdict:
            late.append(quote)
        if last < session:
            expected.add(quote)
    print(f"    C2 : en retard {sorted(late)} ; attendu {sorted(expected)}")
    return set(late) == expected


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fetch", action="store_true")
    if parser.parse_args().fetch:
        fetch()
    m1()
    m2()
    ok3 = m3()
    ok4 = m4()
    print(f"C1+C3 {'tiennent' if ok3 else 'tombent'} ; C2 {'tient' if ok4 else 'tombe'}")
    return 0 if ok3 and ok4 else 1


if __name__ == "__main__":
    sys.exit(main())
