"""D106-0 — ce que `ticker_ohlcv` sert comme « clôture » d'une paire de change.

    python -m scripts.measure_devises_bougies --fetch   # lit Yahoo, fige le JSON
    python -m scripts.measure_devises_bougies           # relit le gel, rend le verdict

D105-0 (`docs/phase0/devises-cloture.md`) a tranché la barre QUOTIDIENNE : sur
les 10 paires, sa « clôture » est proche de l'ouverture du jour. La ligne D106
suppose la même chose des barres hebdomadaires et mensuelles : rien ne le
mesurait. Lu avant d'écrire ces critères, et dit : au MCP, vers 21:55 UTC le
2026-12-05, `ticker_ohlcv("EURUSD=X")` en `1week` et `1month` (la semaine du
09/11 y clôt à 1,10254 quand la barre quotidienne du 13/11 sert 1,10502, et le
mois de novembre clôt à la « clôture » quotidienne du 30/11). Les seuils sont
ceux de D105-0 (K1, K2), non ajustés.

Lectures par paire de `YAHOO_FOREX`, un `yf.Ticker` : un an en `1d`, `1wk`,
`1mo`, et un an de barres d'une heure.

CRITÈRES, fixés AVANT `--fetch` (commit poussé avant la lecture) :

- R (référence) : dernière barre d'une heure commencée avant 17:00 à New York,
  du lundi au vendredi (`markets_enrichment.fx_daily_closes`), au DERNIER jour
  du seau où elle existe.
- Seaux retenus : semaine ISO ou mois civil terminés avant le jour de la
  lecture, avec au moins une lecture R.
- Par paire et par intervalle (`1wk`, `1mo`), écart absolu |clôture du seau - R| :
  « proche » si médiane <= 0,05 % ET 90e centile <= 0,20 % ; « loin » si
  médiane > 0,05 % ; sinon « entre ».
- Verdict d'un intervalle : « loin » sur les 10 paires -> sa clôture n'est pas
  une clôture de fin de période, le payload le dit ; « proche » sur les 10 ->
  c'est une clôture de fin de période, le payload le dit ; tout autre cas ->
  `null` avec sa raison, aucune affirmation.
- Descriptif : le même écart pour la « clôture » et l'ouverture de la barre
  quotidienne du même dernier jour.
- S1 (reconnaître une paire sans requête de plus) : sur les 10 paires et six
  témoins hors change, `instrumentType == "CURRENCY"` si et seulement si le
  symbole finit par `=X`. S1 tombe sur un seul symbole : le suffixe n'est pas
  retenu.

Sortie 3, rien d'écrit, si un symbole ne se lit pas au premier passage ET à la
reprise.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import date, datetime, timezone

from app.services.markets_enrichment import fx_daily_closes
from scripts.measure_devises_cloture import _gap, _num, _stats, pairs

OUT = "docs/phase0/devises-bougies.json"
MEDIAN_PCT = 0.05
P90_PCT = 0.20
CONTROLS = ("GC=F", "BTC-USD", "^GSPC", "DX-Y.NYB", "AIXA.DE", "RIO")


def _bars(df) -> list:
    return [
        [ts.date().isoformat(), _num(o), _num(c)]
        for ts, o, c in zip(df.index, df["Open"], df["Close"])
    ]


def read_pair(session, symbol: str) -> dict:
    import yfinance as yf

    ticker = yf.Ticker(symbol, session=session)
    frames = {i: ticker.history(period="1y", interval=i) for i in ("1d", "1wk", "1mo", "1h")}
    if any(df is None or df.empty for df in frames.values()):
        raise RuntimeError("historique vide")
    hourly = [
        (ts.to_pydatetime(), _num(c))
        for ts, c in zip(frames["1h"].index, frames["1h"]["Close"])
        if _num(c) is not None
    ]
    return {
        "instrument_type": (ticker.history_metadata or {}).get("instrumentType"),
        "1d": _bars(frames["1d"]),
        "1wk": _bars(frames["1wk"]),
        "1mo": _bars(frames["1mo"]),
        "r": dict(fx_daily_closes(hourly)),
    }


def read_control(session, symbol: str) -> dict:
    import yfinance as yf

    ticker = yf.Ticker(symbol, session=session)
    df = ticker.history(period="5d")
    if df is None or df.empty:
        raise RuntimeError("historique vide")
    return {"instrument_type": (ticker.history_metadata or {}).get("instrumentType")}


def fetch() -> int:
    from curl_cffi import requests as curl_requests

    session = curl_requests.Session(impersonate="chrome124")
    now = datetime.now(timezone.utc)
    out: dict = {"measured_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "pairs": {}, "controls": {}}
    jobs = [("pairs", s, read_pair) for s in pairs().values()]
    jobs += [("controls", s, read_control) for s in CONTROLS]
    failed: list[str] = []
    for group, symbol, reader in jobs:
        for attempt in range(2):
            try:
                out[group][symbol] = reader(session, symbol)
                break
            except Exception as e:  # noqa: BLE001 — nommée, puis sortie 3
                sys.stdout.write(f"{symbol} essai {attempt + 1} : {type(e).__name__}\n")
                time.sleep(5)
        else:
            failed.append(symbol)
    if failed:
        sys.stdout.write(f"illisibles : {failed} -- rien d'ecrit\n")
        return 3
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, separators=(",", ":"))
        fh.write("\n")
    sys.stdout.write(f"gel ecrit dans {OUT}\n")
    return 0


def _bucket(day: str, interval: str) -> tuple:
    d = date.fromisoformat(day)
    return tuple(d.isocalendar())[:2] if interval == "1wk" else (d.year, d.month)


def compare(rec: dict, interval: str, today: str) -> dict:
    """Écarts à R de la clôture du seau, et de la barre quotidienne du même jour."""
    last_day: dict[tuple, str] = {}
    for day in sorted(rec["r"]):
        last_day[_bucket(day, interval)] = day
    daily = {d: (o, c) for d, o, c in rec["1d"]}
    gaps: dict[str, list] = {"period_close": [], "daily_close": [], "daily_open": []}
    for day, _, close in rec[interval]:
        key = _bucket(day, interval)
        if key == _bucket(today, interval) or key not in last_day:
            continue
        end = last_day[key]
        ref = rec["r"][end]
        opened, closed = daily.get(end, (None, None))
        for name, value in (("period_close", close), ("daily_close", closed), ("daily_open", opened)):
            gap = _gap(value, ref)
            if gap is not None:
                gaps[name].append(gap)
    return {name: _stats(values) for name, values in gaps.items()}


def classify(stats: dict) -> str:
    if stats["median"] is None:
        return "entre"
    if stats["median"] > MEDIAN_PCT:
        return "loin"
    return "proche" if stats["p90"] <= P90_PCT else "entre"


def report() -> int:
    with open(OUT, encoding="utf-8") as fh:
        gel = json.load(fh)
    today = gel["measured_at"][:10]
    sys.stdout.write(f"gel du {gel['measured_at']}\n")
    for interval in ("1wk", "1mo"):
        classes = []
        for symbol, rec in gel["pairs"].items():
            res = compare(rec, interval, today)
            c = classify(res["period_close"])
            classes.append(c)
            parts = " ; ".join(
                f"{k} n={v['n']} med {v['median']} p90 {v['p90']} max {v['max']}" for k, v in res.items()
            )
            sys.stdout.write(f"{interval} {symbol:9} {c:6} | {parts}\n")
        verdict = classes[0] if len(set(classes)) == 1 and classes[0] != "entre" else "non etabli"
        counts = {c: classes.count(c) for c in sorted(set(classes))}
        sys.stdout.write(f"VERDICT {interval} : {verdict} {counts}\n")
    wrong = [
        s
        for group in ("pairs", "controls")
        for s, rec in gel[group].items()
        if (rec["instrument_type"] == "CURRENCY") != s.endswith("=X")
    ]
    for s, rec in gel["controls"].items():
        sys.stdout.write(f"temoin {s} : {rec['instrument_type']}\n")
    sys.stdout.write(f"S1 : {'passe' if not wrong else 'tombe ' + str(wrong)}\n")
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args()
    sys.exit(fetch() if args.fetch else report())
