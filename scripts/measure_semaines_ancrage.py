"""D128 — semaines ancrées hors du lundi en `max` : quelle fin a la bougie en cours ?

    python -m scripts.measure_semaines_ancrage --fetch   # lit Yahoo, fige
    python -m scripts.measure_semaines_ancrage           # relit le gel

Lu AVANT d'écrire ces critères (D127, 2026-12-07) : en `max`, les semaines de `^GSPC` sont
datées du dimanche, celles de `^DJI` du mercredi. Ces deux séries ne comptent que si
d'autres titres passent aussi, et le compte rendu les donne à part.

Panel : celui du passage 2 de D127-0. Par titre : `1wk` en `max`, prix cotés, les trois
dernières lignes reçues de Yahoo avant la fusion de yfinance, et un an de quotidien coté.

« Hors lundi » : la dernière bougie ne tombe pas un lundi.

Critères fixés AVANT la lecture du panel :

- A1 (étendue, informatif) : nombre de séries hors lundi, et leurs jours.
- A2 (l'ancrage est constant) : dans chaque série hors lundi, au moins 99 % des bougies
  tombent le même jour de la semaine, et la dernière aussi.
- A3 (la bougie couvre sa date et les six jours suivants) : sur les bougies closes de
  l'année lue, hors lundi, hors division, les quatre prix à 0,01 % de ceux des séances de
  [date, date + 6], à 95 %. La même comparaison sur la semaine ISO de la date est
  donnée en regard : elle doit faire moins bien, sinon la mesure ne distingue rien.
- A4 (la règle ne bouge pas le lundi) : sur les séries du lundi, date + 6 = dimanche ISO,
  100 %.

A3 et A4 passent : fin du seau = date + 6, début = date, pour `1wk`. A2 échoue par une
dernière bougie hors de l'ancrage de sa série : la ligne « en direct » n'a pas été fondue
dans sa semaine, et le cas se traite à part. A3 échoue : aucune fin n'est affirmée hors
lundi, `last` sort `null` avec sa raison.

Sortie 3, rien d'écrit, si plus de 5 % des titres ne se lisent pas en deux essais.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import date, datetime, timedelta, timezone

from scripts.measure_bougies_feries import _twice
from scripts.measure_bougies_sans_prix import CLOSE_GAP, _line, _near, _symbols

OUT = "docs/phase0/semaines-ancrage.json"
DAYS = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")


def read_symbol(session, symbol: str) -> dict:
    import yfinance as yf
    from yfinance import utils

    original = utils.fix_Yahoo_returning_live_separate
    seen: list = []

    def spy(quotes, *args, **kwargs):
        seen.append([_line(ts, r) for ts, r in quotes.iloc[-3:].iterrows()])
        return original(quotes, *args, **kwargs)

    ticker = yf.Ticker(symbol, session=session)
    read_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    utils.fix_Yahoo_returning_live_separate = spy
    try:
        weeks = ticker.history(period="max", interval="1wk", auto_adjust=False)
        received = seen[-1] if seen else []
    finally:
        utils.fix_Yahoo_returning_live_separate = original
    daily = ticker.history(period="1y", interval="1d", auto_adjust=False)
    if weeks.empty or daily.empty:
        raise RuntimeError("serie vide")
    return {
        "read_at": read_at,
        "first": weeks.index[0].isoformat(),
        "weekdays": dict(Counter(DAYS[ts.weekday()] for ts in weeks.index)),
        "received": received,
        "1wk": [[*_line(ts, r), float(r["Stock Splits"])] for ts, r in weeks.iloc[-52:].iterrows()],
        "1d": [_line(ts, r) for ts, r in daily.iterrows()],
    }


def fetch() -> int:
    from curl_cffi import requests as curl_requests

    session = curl_requests.Session(impersonate="chrome124")
    symbols = _symbols("2")
    out: dict = {
        "measured_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "unreadable": [], "symbols": {},
    }
    for symbol in symbols:
        record = _twice(symbol, lambda: read_symbol(session, symbol))
        if record is None:
            out["unreadable"].append(symbol)
            continue
        if date.fromisoformat(record["1wk"][-1][0][:10]).weekday() == 0:
            # Série du lundi : seules ses dates servent (A4).
            record["1wk"] = [r[:1] for r in record["1wk"]]
            del record["1d"]
        out["symbols"][symbol] = record
    if len(out["unreadable"]) > 0.05 * len(symbols):
        sys.stdout.write(f"illisibles : {out['unreadable']} -- rien d'ecrit\n")
        return 3
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, separators=(",", ":"))
        fh.write("\n")
    return 0


def _same(row: list, sessions: list[list]) -> bool:
    if not sessions or any(not v for s in sessions for v in s[1:5]):
        return False
    prices = (
        sessions[0][1], max(s[2] for s in sessions), min(s[3] for s in sessions), sessions[-1][4],
    )
    return all(_near(a, b, CLOSE_GAP) for a, b in zip(prices, row[1:5]))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fetch", action="store_true")
    if parser.parse_args().fetch:
        code = fetch()
        if code:
            return code
    with open(OUT, encoding="utf-8") as fh:
        frozen = json.load(fh)
    off, monday = {}, 0
    for symbol, rec in frozen["symbols"].items():
        last = date.fromisoformat(rec["1wk"][-1][0][:10])
        if last.weekday():
            off[symbol] = rec
        else:
            monday += last + timedelta(days=6) == date.fromisocalendar(*last.isocalendar()[:2], 7)
    total = len(frozen["symbols"])
    sys.stdout.write(
        f"{frozen['measured_at']}, {total} series, illisibles {frozen['unreadable']}\n"
        f"A1 hors lundi : {len(off)}\nA4 {monday} / {total - len(off)}\n"
    )
    sums = Counter()
    for symbol, rec in off.items():
        sessions = [(date.fromisoformat(d[0][:10]), d) for d in rec["1d"]]
        last = date.fromisoformat(rec["1wk"][-1][0][:10])
        today = date.fromisoformat(rec["read_at"][:10])
        score = Counter()
        for row in rec["1wk"]:
            start = date.fromisoformat(row[0][:10])
            if start < sessions[0][0] or start + timedelta(days=6) >= today or row[-1]:
                continue
            iso = start - timedelta(days=start.weekday())
            score["bougies"] += 1
            for name, left in (("date", start), ("iso", iso)):
                inside = [d for day, d in sessions if left <= day <= left + timedelta(days=6)]
                score[name] += _same(row, inside)
        sums += score
        top, count = max(rec["weekdays"].items(), key=lambda kv: kv[1])
        constant = count >= 0.99 * sum(rec["weekdays"].values()) and DAYS[last.weekday()] == top
        sys.stdout.write(
            f"  {symbol} debut {rec['first'][:10]} {rec['weekdays']} derniere {last} "
            f"A2={constant} A3 {dict(score)}\n    recues {json.dumps(rec['received'])}\n"
        )
    sys.stdout.write(f"A3 {dict(sums)}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
