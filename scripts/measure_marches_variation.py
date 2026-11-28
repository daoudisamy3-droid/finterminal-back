"""D59 — la page Marchés : d'où viennent les variations fausses et les cours de la veille ?

    python -m scripts.measure_marches_variation --fetch   # lit Yahoo, fige le JSON
    python -m scripts.measure_marches_variation           # relit le gel, rend le verdict

Pour les 32 symboles des trois instantanés (`YAHOO_INDICES`, `YAHOO_FOREX`,
`YAHOO_COMMODITIES`), trois lectures du MÊME `yf.Ticker` :

- `history(period="1y")`, celle que `build_enriched_quote` consomme : les
  cinq dernières lignes BRUTES, `NaN` compris (le code les écarte) ;
- `history_metadata`, rendue par la même requête : `regularMarketPrice`,
  `regularMarketTime`, `chartPreviousClose`, `previousClose` ;
- `.info` (ce que sert `ticker_quote`) : `regularMarketPrice`,
  `regularMarketPreviousClose`, `regularMarketTime`, `marketState`.

Critères fixés AVANT la lecture :

- C1 « cours en retard » : la dernière clôture non `NaN` de l'historique diffère
  de `regularMarketPrice` de `.info` de plus de 0,05 %.
- C2 « veille fausse » : l'avant-dernière clôture non `NaN` diffère de
  `regularMarketPreviousClose` de plus de 0,05 %.
- C3 « séance absente » : la date de la dernière ligne (non `NaN`) est
  antérieure à la date de `regularMarketTime` dans le fuseau de la place.
- R1 (règle candidate sans appel de plus) : `price` et `previous_close` lus dans
  `history_metadata` — retenue si elle s'accorde à `.info` à 0,05 % près sur
  chaque symbole lu.

Sortie 3, rien d'écrit, si un symbole ne se lit pas au premier passage ET à la
reprise (le DNS du poste tombe par moments, doctrine).
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

OUT = "docs/phase0/marches-variation.json"
TOLERANCE_PCT = 0.05
TAIL = 5


def symbols() -> dict[str, dict[str, str]]:
    from app.services.yfinance_service import YFinanceService as S

    return {
        "indices": dict(S.YAHOO_INDICES),
        "forex": dict(S.YAHOO_FOREX),
        "commodities": dict(S.YAHOO_COMMODITIES),
    }


def _num(value) -> float | None:
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(f) else f


def read_symbol(session, symbol: str) -> dict:
    import yfinance as yf

    ticker = yf.Ticker(symbol, session=session)
    df = ticker.history(period="1y")
    if df is None or df.empty:
        raise RuntimeError("historique vide")
    tail = [
        {"date": ts.isoformat(), "close": _num(close)}
        for ts, close in zip(df.index[-TAIL:], df["Close"].iloc[-TAIL:])
    ]
    meta = ticker.history_metadata or {}
    info = ticker.info or {}
    return {
        "rows": len(df),
        "tail": tail,
        "metadata": {
            k: meta.get(k)
            for k in (
                "regularMarketPrice",
                "regularMarketTime",
                "chartPreviousClose",
                "previousClose",
                "exchangeTimezoneName",
                "currency",
            )
        },
        "info": {
            k: info.get(k)
            for k in (
                "regularMarketPrice",
                "regularMarketPreviousClose",
                "regularMarketTime",
                "previousClose",
                "marketState",
            )
        },
    }


def fetch() -> int:
    from curl_cffi import requests as curl_requests

    session = curl_requests.Session(impersonate="chrome124")
    out: dict = {
        "measured_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "symbols": {},
    }
    failed: list[str] = []
    for kind, mapping in symbols().items():
        for label, symbol in mapping.items():
            record = None
            for attempt in range(2):
                try:
                    record = read_symbol(session, symbol)
                    break
                except Exception as e:  # noqa: BLE001 — nommée ci-dessous, puis sortie 3
                    sys.stdout.write(f"{symbol} essai {attempt + 1} : {type(e).__name__} {e}\n")
                    time.sleep(5)
            if record is None:
                failed.append(symbol)
                continue
            out["symbols"][symbol] = {"kind": kind, "label": label, **record}
    if failed:
        sys.stdout.write(f"illisibles : {failed} -- rien d'ecrit\n")
        return 3
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    sys.stdout.write(f"{len(out['symbols'])} symboles figes dans {OUT}\n")
    return 0


def _gap_pct(a: float | None, b: float | None) -> float | None:
    if a is None or b is None or not b:
        return None
    return (a - b) / b * 100.0


def _pct(price: float | None, prev: float | None) -> float | None:
    return _gap_pct(price, prev)


def analyse(frozen: dict) -> dict:
    rows = []
    for symbol, rec in frozen["symbols"].items():
        valid = [r for r in rec["tail"] if r["close"] is not None]
        last = valid[-1] if valid else None
        prev = valid[-2] if len(valid) >= 2 else None
        info, meta = rec["info"], rec["metadata"]
        tz = ZoneInfo(meta.get("exchangeTimezoneName") or "UTC")
        rmt = info.get("regularMarketTime") or meta.get("regularMarketTime")
        quote_day = (
            datetime.fromtimestamp(rmt, tz).date().isoformat() if rmt else None
        )
        served_pct = _pct(last and last["close"], prev and prev["close"])
        quote_pct = _pct(info.get("regularMarketPrice"), info.get("regularMarketPreviousClose"))
        c1 = _gap_pct(last and last["close"], info.get("regularMarketPrice"))
        c2 = _gap_pct(prev and prev["close"], info.get("regularMarketPreviousClose"))
        r1_price = _gap_pct(meta.get("regularMarketPrice"), info.get("regularMarketPrice"))
        r1_prev = _gap_pct(meta.get("previousClose"), info.get("regularMarketPreviousClose"))
        rows.append(
            {
                "symbol": symbol,
                "kind": rec["kind"],
                "nan_in_tail": sum(1 for r in rec["tail"] if r["close"] is None),
                "last_row_day": last and last["date"][:10],
                "quote_day": quote_day,
                "served_pct": served_pct,
                "quote_pct": quote_pct,
                "C1_price_late": c1 is not None and abs(c1) > TOLERANCE_PCT,
                "C2_prev_wrong": c2 is not None and abs(c2) > TOLERANCE_PCT,
                "C3_session_missing": bool(
                    last and quote_day and last["date"][:10] < quote_day
                ),
                "R1_price_gap_pct": r1_price,
                "R1_prev_gap_pct": r1_prev,
            }
        )
    count = lambda key: sum(1 for r in rows if r[key])  # noqa: E731
    r1_ok = all(
        r["R1_price_gap_pct"] is not None
        and abs(r["R1_price_gap_pct"]) <= TOLERANCE_PCT
        and r["R1_prev_gap_pct"] is not None
        and abs(r["R1_prev_gap_pct"]) <= TOLERANCE_PCT
        for r in rows
    )
    return {
        "measured_at": frozen["measured_at"],
        "n": len(rows),
        "C1_price_late": count("C1_price_late"),
        "C2_prev_wrong": count("C2_prev_wrong"),
        "C3_session_missing": count("C3_session_missing"),
        "with_nan_in_tail": sum(1 for r in rows if r["nan_in_tail"]),
        "R1_retained": r1_ok,
        "rows": rows,
    }


def _fmt(v: float | None) -> str:
    return "-" if v is None else f"{v:+.2f}"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args()
    if args.fetch:
        code = fetch()
        if code:
            return code
    with open(OUT, encoding="utf-8") as fh:
        result = analyse(json.load(fh))
    for r in result["rows"]:
        flags = "".join(
            f for f, k in (("1", "C1_price_late"), ("2", "C2_prev_wrong"), ("3", "C3_session_missing")) if r[k]
        )
        sys.stdout.write(
            f"{r['symbol']:<10} {r['kind']:<11} derniere={r['last_row_day']} cote={r['quote_day']} "
            f"nan={r['nan_in_tail']} servi={_fmt(r['served_pct'])} cotation={_fmt(r['quote_pct'])} "
            f"R1={_fmt(r['R1_price_gap_pct'])}/{_fmt(r['R1_prev_gap_pct'])} C={flags or '-'}\n"
        )
    sys.stdout.write(
        f"n={result['n']} C1={result['C1_price_late']} C2={result['C2_prev_wrong']} "
        f"C3={result['C3_session_missing']} nan={result['with_nan_in_tail']} R1={result['R1_retained']}\n"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
