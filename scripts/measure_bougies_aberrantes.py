"""D121 — bougies hebdomadaires et mensuelles impossibles (plus bas à 0).

    python -m scripts.measure_bougies_aberrantes --fetch   # lit Yahoo, fige le JSON
    python -m scripts.measure_bougies_aberrantes           # relit le gel, rend le verdict

Panel par règle : lignes ouvertes du portefeuille et liste suivie (MCP, 2026-12-06),
plus les indices de `YFinanceService.YAHOO_INDICES`. Pour chacun, les appels de
`get_history` (`auto_adjust=True`) : `1wk` et `1mo` sur un an, `1d` sur deux ans
(pour couvrir le premier seau). Plus les deux dernières lignes que yfinance
reçoit AVANT de fusionner la ligne « en direct » de Yahoo dans la bougie
(`utils.fix_Yahoo_returning_live_separate`).

Connu AVANT d'écrire ces critères : `^KS11` sert `Low` 0 sur la semaine du 30/11
et sur décembre 2026 (MCP) ; yfinance prend le minimum des deux dernières lignes
quand elles tombent dans le même seau. Le reste n'est pas lu.

« Impossible » : un des quatre prix absent, non fini ou <= 0, ou `High` sous
max(Open, Close), ou `Low` au-dessus de min(Open, Close), à 1e-6 près en relatif.
La première bougie de chaque série est écartée (coupée par la fenêtre).

Critères fixés AVANT la lecture :

- C1 (le défaut est là) : au moins une bougie impossible. Sinon sortie 3, rien
  d'écrit.
- C2 (les séances quotidiennes redonnent la bougie) : sur les bougies possibles
  SANS dividende ni division dans le seau, `High` et `Low` à moins de 0,01 % du
  plus haut et du plus bas des séances du seau. Passe à 99 % des bougies.
- C3 (la réparation est saine) : sur chaque bougie impossible, les séances du
  seau sont toutes possibles, et la bougie dont on remplace le seul champ
  `High` ou `Low` fautif par celui des séances devient possible. Passe à 100 %.
- Retenu si C2 et C3 passent : champ fautif recalculé depuis les séances
  quotidiennes, et nommé dans la réponse ; séances illisibles ou impossibles,
  ou seau à dividende ou division -> `null`, nommé aussi. Si C2 ou C3 échoue :
  `null` dans tous les cas. Une bougie possible n'est changée dans aucun cas.

Informatifs : la cause (la ligne en direct porte-t-elle le zéro ?) ; les bougies
possibles qui sortent de leurs séances de plus de 0,01 % ; les séances
quotidiennes impossibles.

Sortie 3, rien d'écrit, si un symbole ne se lit pas en deux essais.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
from datetime import date, datetime, timezone

OUT = "docs/phase0/bougies-aberrantes.json"
HELD = ("RIO", "AIXA.DE", "EOG", "TMDX", "TTAN")
WATCHED = ("NAVN", "6525.T", "RS", "MPWR", "KEX", "ARDX")
PRICES = ("Open", "High", "Low", "Close")
REL = 1e-6
GAP_PCT = 0.01


def _num(value) -> float | None:
    number = float(value)
    return number if math.isfinite(number) else None


def _rows(frame) -> list[list]:
    """[date, O, H, L, C, volume, événement (dividende ou division)]."""
    out = []
    for ts, row in frame.iterrows():
        event = any(
            row.get(k) and row[k] == row[k] for k in ("Dividends", "Stock Splits")
        )
        out.append(
            [ts.date().isoformat(), *(_num(row[p]) for p in PRICES), _num(row["Volume"]), event]
        )
    return out


def read_symbol(session, symbol: str) -> dict:
    import yfinance as yf
    from yfinance import utils

    original = utils.fix_Yahoo_returning_live_separate
    seen: list = []

    def spy(quotes, *args, **kwargs):
        seen.append([
            [ts.isoformat(), *(_num(row[p]) for p in PRICES), _num(row["Volume"])]
            for ts, row in quotes.iloc[-2:].iterrows()
        ])
        return original(quotes, *args, **kwargs)

    record: dict = {"read_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    utils.fix_Yahoo_returning_live_separate = spy
    try:
        for interval, period in (("1wk", "1y"), ("1mo", "1y"), ("1d", "2y")):
            seen.clear()
            frame = yf.Ticker(symbol, session=session).history(
                period=period, interval=interval, auto_adjust=True
            )
            if frame is None or frame.empty:
                raise RuntimeError(f"{interval} vide")
            record[interval] = _rows(frame)
            record[f"{interval}_before_merge"] = seen[-1] if seen else None
    finally:
        utils.fix_Yahoo_returning_live_separate = original
    return record


def fetch() -> int:
    from curl_cffi import requests as curl_requests

    from app.services.yfinance_service import YFinanceService as Svc

    session = curl_requests.Session(impersonate="chrome124")
    out: dict = {
        "measured_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "symbols": {},
    }
    failed: list[str] = []
    for symbol in (*HELD, *WATCHED, *Svc.YAHOO_INDICES.values()):
        for attempt in range(2):
            try:
                out["symbols"][symbol] = read_symbol(session, symbol)
                break
            except Exception as e:  # noqa: BLE001 — nommée, puis sortie 3
                sys.stdout.write(f"{symbol} essai {attempt + 1} : {type(e).__name__}\n")
                time.sleep(5)
        else:
            failed.append(symbol)
    if failed:
        sys.stdout.write(f"illisibles : {failed} -- rien d'ecrit\n")
        return 3
    if not analyse(out)["c1"]:
        sys.stdout.write("aucune bougie impossible -- rien d'ecrit\n")
        return 3
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, separators=(",", ":"))
        fh.write("\n")
    return 0


def faults(row: list) -> list[str]:
    prices = dict(zip(PRICES, row[1:5]))
    bad = [k for k, v in prices.items() if v is None or v <= 0]
    body = [prices[k] for k in ("Open", "Close") if k not in bad]
    if body and "High" not in bad and prices["High"] < max(body) * (1 - REL):
        bad.append("High")
    if body and "Low" not in bad and prices["Low"] > min(body) * (1 + REL):
        bad.append("Low")
    return bad


def analyse(frozen: dict) -> dict:
    from app.services.ohlcv_intervals import bucket_start

    impossible, outside, daily_bad = [], [], []
    healthy = within = events = 0
    for symbol, rec in frozen["symbols"].items():
        daily_bad += [[symbol, r[0], faults(r)] for r in rec["1d"] if faults(r)]
        for interval in ("1wk", "1mo"):
            buckets: dict[str, list] = {}
            for r in rec["1d"]:
                key = bucket_start(date.fromisoformat(r[0]), interval).isoformat()
                buckets.setdefault(key, []).append(r)
            for row in rec[interval][1:]:
                key = bucket_start(date.fromisoformat(row[0]), interval).isoformat()
                days = buckets.get(key, [])
                ok_days = bool(days) and not any(faults(d) for d in days)
                high = max((d[2] for d in days), default=None) if ok_days else None
                low = min((d[3] for d in days), default=None) if ok_days else None
                event = row[6] or any(d[6] for d in days)
                bad = faults(row)
                if bad:
                    fixed = list(row)
                    if "High" in bad:
                        fixed[2] = high
                    if "Low" in bad:
                        fixed[3] = low
                    impossible.append({
                        "symbol": symbol, "interval": interval, "row": row, "fields": bad,
                        "daily_high": high, "daily_low": low, "event": event,
                        "before_merge": rec[f"{interval}_before_merge"],
                        "last": row is rec[interval][-1],
                        "c3": ok_days and not faults(fixed),
                    })
                    continue
                if event:
                    events += 1
                    continue
                healthy += 1
                gap = (
                    max(abs(row[2] / high - 1), abs(row[3] / low - 1)) * 100
                    if ok_days else None
                )
                if gap is not None and gap <= GAP_PCT:
                    within += 1
                else:
                    outside.append([symbol, interval, row[0], gap, row[2], high, row[3], low])
    return {
        "measured_at": frozen["measured_at"],
        "c1": bool(impossible),
        "c2": [within, healthy, bool(healthy) and within / healthy >= 0.99],
        "c3": [
            sum(i["c3"] for i in impossible), len(impossible),
            bool(impossible) and all(i["c3"] for i in impossible),
        ],
        "with_event": events,
        "impossible": impossible,
        "outside": outside,
        "daily_impossible": daily_bad,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fetch", action="store_true")
    if parser.parse_args().fetch:
        code = fetch()
        if code:
            return code
    with open(OUT, encoding="utf-8") as fh:
        result = analyse(json.load(fh))
    for name in ("impossible", "outside", "daily_impossible"):
        rows = result.pop(name)
        sys.stdout.write(f"{name} : {len(rows)}\n")
        for row in rows:
            sys.stdout.write("  " + json.dumps(row) + "\n")
    sys.stdout.write(json.dumps(result) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
