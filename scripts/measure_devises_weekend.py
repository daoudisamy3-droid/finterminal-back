"""D103 — une cotation du samedi devient le cours, la variation et le plus bas d'un an.

    python -m scripts.measure_devises_weekend --fetch   # lit Yahoo, fige le JSON
    python -m scripts.measure_devises_weekend           # relit le gel, rend le verdict

Pour les 32 symboles des trois instantanés (`YAHOO_FOREX`, `YAHOO_COMMODITIES`,
`YAHOO_INDICES` ; aucun crypto-actif), sur le même `yf.Ticker` : l'historique
quotidien d'un an (OHLC), `history_metadata` (cotation officielle) et les barres
d'une heure sur cinq jours.

Critères fixés AVANT la lecture. « Week-end » = date locale de la place (celle de
`exchangeTimezoneName`).

- W1 : barres quotidiennes datées d'un samedi, d'un dimanche, par symbole ; et
  cotations officielles datées de l'un ou de l'autre.
- W2 : pour chaque barre de week-end, un point unique (O = H = L = C) ou non, et
  son écart à la dernière barre de semaine qui la précède.
- T (témoin) : clôture de la dernière barre d'une heure datée avant le samedi,
  le dernier échange du vendredi.
- X (croisements) : EUR/GBP, EUR/JPY, EUR/CHF recalculés depuis les paires dont
  la cotation officielle est datée d'un jour de semaine.
- Quand la cotation officielle est datée d'un samedi, deux candidats pour le
  cours de la dernière séance : A = clôture de la dernière barre quotidienne de
  semaine ; B = `previousClose` de la cotation de week-end. Un candidat est
  retenu si son écart à T est <= 0,05 % (tolérance de D59) sur CHAQUE symbole
  concerné ; si les deux passent, A (une barre publiée, avec sa date) ; si aucun
  ne passe, A, et le dépassement est écrit.
- V (veille) : la barre quotidienne qui précède ne sert de veille que si elle
  s'accorde à `previousClose` officiel à 0,05 % près sur CHAQUE symbole témoin
  (cotation officielle datée d'un jour de semaine) ; sinon la variation d'un
  cours retombé sur une barre est `null` avec sa raison.
- E (effet) : champs servis par `build_enriched_quote` avec et sans les barres et
  la cotation du samedi.

Sortie 3, rien d'écrit, si un symbole ne se lit pas au premier passage ET à la
reprise.

AMENDEMENT, écrit APRÈS la première lecture (et non avant, c'est dit) : le
témoin T était contaminé. Les barres d'une heure de 22:00 et 23:00 UTC le
vendredi sont des points posés après la clôture hebdomadaire du change (17:00 à
New York), et A et B échouaient contre lui. A, le repli prévu, s'est avéré être
un cours proche de l'OUVERTURE du vendredi (barre quotidienne du change).
Critères de l'amendement, fixés avant leur calcul sur les dix paires :

- T' : clôture de la dernière barre d'une heure COMMENCÉE avant le vendredi
  17:00 à New York.
- K1 : T' est une lecture du dernier échange s'il s'accorde à 0,05 % à la
  cotation officielle sur chaque paire dont la cotation est datée du vendredi.
- K2 : le `previousClose` d'une cotation de samedi reste la veille de la séance
  du vendredi s'il s'accorde à 0,05 % à la même lecture faite le jeudi, sur
  chaque paire (les cinq témoins du vendredi disent si 0,05 % est tenable).
- Retenu : cotation datée du samedi écartée ; cours = T', daté de sa barre ;
  veille = `previousClose` si K2 passe, sinon `null`. Barres illisibles : A, sans
  variation.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

OUT = "docs/phase0/devises-weekend.json"
TOLERANCE_PCT = 0.05
CROSSES = {
    "EURGBP=X": ("EURUSD=X", "GBPUSD=X", "div"),
    "EURJPY=X": ("EURUSD=X", "USDJPY=X", "mul"),
    "EURCHF=X": ("EURUSD=X", "USDCHF=X", "mul"),
}


def symbols() -> dict[str, dict[str, str]]:
    from app.services.yfinance_service import YFinanceService as S

    return {
        "forex": dict(S.YAHOO_FOREX),
        "commodities": dict(S.YAHOO_COMMODITIES),
        "indices": dict(S.YAHOO_INDICES),
    }


def _num(value) -> float | None:
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(f) else f


def _bars(df) -> list[list]:
    return [
        [ts.isoformat(), _num(o), _num(h), _num(low), _num(c)]
        for ts, o, h, low, c in zip(df.index, df["Open"], df["High"], df["Low"], df["Close"])
    ]


def read_symbol(session, symbol: str) -> dict:
    import yfinance as yf

    ticker = yf.Ticker(symbol, session=session)
    daily = ticker.history(period="1y")
    if daily is None or daily.empty:
        raise RuntimeError("historique vide")
    meta = ticker.history_metadata or {}
    record = {
        "daily": _bars(daily),
        "metadata": {
            k: meta.get(k)
            for k in (
                "regularMarketPrice",
                "regularMarketTime",
                "previousClose",
                "exchangeTimezoneName",
                "currency",
            )
        },
    }
    hourly = yf.Ticker(symbol, session=session).history(period="5d", interval="1h")
    if hourly is None or hourly.empty:
        raise RuntimeError("barres d'une heure vides")
    record["hourly"] = _bars(hourly)
    return record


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
                except Exception as e:  # noqa: BLE001 — nommée, puis sortie 3
                    sys.stdout.write(f"{symbol} essai {attempt + 1} : {type(e).__name__}\n")
                    time.sleep(5)
            if record is None:
                failed.append(symbol)
                continue
            out["symbols"][symbol] = {"kind": kind, "label": label, **record}
    if failed:
        sys.stdout.write(f"illisibles : {failed} -- rien d'ecrit\n")
        return 3
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, separators=(",", ":"))
        fh.write("\n")
    sys.stdout.write(f"{len(out['symbols'])} symboles figes dans {OUT}\n")
    return 0


def _weekday(iso: str) -> int:
    return date.fromisoformat(iso[:10]).weekday()  # 5 samedi, 6 dimanche


def _gap(a: float | None, b: float | None) -> float | None:
    if a is None or b is None or not b:
        return None
    return (a - b) / b * 100.0


def analyse(frozen: dict) -> dict:
    rows = []
    for symbol, rec in frozen["symbols"].items():
        meta = rec["metadata"]
        tz = ZoneInfo(meta["exchangeTimezoneName"])
        bars = [b for b in rec["daily"] if b[4] is not None]
        weekend = []
        previous_weekday = None
        for bar in bars:
            if _weekday(bar[0]) < 5:
                previous_weekday = bar
                continue
            _, o, h, low, c = bar
            weekend.append(
                {
                    "date": bar[0][:10],
                    "weekday": _weekday(bar[0]),
                    "single_point": o == h == low == c,
                    "gap_pct": _gap(c, previous_weekday and previous_weekday[4]),
                }
            )
        quoted = datetime.fromtimestamp(meta["regularMarketTime"], timezone.utc).astimezone(tz)
        quote_day = quoted.date()
        weekdays = [b for b in bars if _weekday(b[0]) < 5]
        row = {
            "symbol": symbol,
            "kind": rec["kind"],
            "weekend_bars": weekend,
            "quote_day": quote_day.isoformat(),
            "quote_weekday": quote_day.weekday(),
            "price": meta["regularMarketPrice"],
            "previous_close": meta["previousClose"],
        }
        if quote_day.weekday() == 5:
            saturday = quote_day.isoformat()
            before = [
                b for b in rec["hourly"]
                if b[4] is not None
                and datetime.fromisoformat(b[0]).astimezone(tz).date().isoformat() < saturday
            ]
            witness = before[-1] if before else None
            a = weekdays[-1]
            row.update(
                witness_at=witness and witness[0],
                witness=witness and witness[4],
                a_date=a[0][:10],
                a=a[4],
                a_gap_pct=_gap(a[4], witness and witness[4]),
                b_gap_pct=_gap(meta["previousClose"], witness and witness[4]),
                quote_gap_pct=_gap(meta["regularMarketPrice"], witness and witness[4]),
            )
        elif quote_day.weekday() < 5:
            before = [b for b in weekdays if b[0][:10] < quote_day.isoformat()]
            row["v_gap_pct"] = _gap(before[-1][4], meta["previousClose"]) if before else None
        rows.append(row)

    by_symbol = {r["symbol"]: r for r in rows}
    crosses = {}
    for cross, (left, right, op) in CROSSES.items():
        legs = [by_symbol[left], by_symbol[right]]
        if any(leg["quote_weekday"] >= 5 for leg in legs):
            continue
        built = (
            legs[0]["price"] / legs[1]["price"] if op == "div"
            else legs[0]["price"] * legs[1]["price"]
        )
        row = by_symbol[cross]
        crosses[cross] = {
            "built": built,
            "quote_day": row["quote_day"],
            "quote_gap_pct": _gap(row["price"], built),
            "a_gap_pct": _gap(row.get("a"), built),
            "b_gap_pct": _gap(row["previous_close"], built) if row["quote_weekday"] == 5 else None,
        }

    saturday = [r for r in rows if r["quote_weekday"] == 5]
    within = lambda key: bool(saturday) and all(  # noqa: E731
        r[key] is not None and abs(r[key]) <= TOLERANCE_PCT for r in saturday
    )
    control = [r for r in rows if r["quote_weekday"] < 5 and r["kind"] == "forex"]
    return {
        "measured_at": frozen["measured_at"],
        "n": len(rows),
        "symbols_with_weekend_bars": sum(1 for r in rows if r["weekend_bars"]),
        "saturday_quotes": [r["symbol"] for r in saturday],
        "sunday_quotes": [r["symbol"] for r in rows if r["quote_weekday"] == 6],
        "a_within": within("a_gap_pct"),
        "b_within": within("b_gap_pct"),
        "v_control": len(control),
        "v_within": sum(
            1 for r in control
            if r.get("v_gap_pct") is not None and abs(r["v_gap_pct"]) <= TOLERANCE_PCT
        ),
        "crosses": crosses,
        "rows": rows,
    }


def effect(frozen: dict) -> list[str]:
    """E : ce que `build_enriched_quote` sert avec et sans le samedi."""
    from app.services.markets_enrichment import build_enriched_quote

    lines = []
    for symbol, rec in frozen["symbols"].items():
        meta = rec["metadata"]
        closes = [(b[0], b[4]) for b in rec["daily"] if b[4] is not None]
        quote = {
            "price": meta["regularMarketPrice"],
            "previous_close": meta["previousClose"],
            "time": meta["regularMarketTime"],
            "timezone": meta["exchangeTimezoneName"],
        }
        served = build_enriched_quote(symbol, closes, meta["currency"], quote)
        clean = build_enriched_quote(
            symbol, [c for c in closes if _weekday(c[0]) != 5], meta["currency"], None
        )
        if served["price_date"] and _weekday(served["price_date"]) == 5:
            lines.append(
                f"{symbol:<9} servi {served['price_date']} {served['price']:.5f} "
                f"pos52={served['position_in_52w_pct']:.1f} 5j={served['perf_5d_pct']:+.2f} "
                f"| sans samedi {clean['price_date']} {clean['price']:.5f} "
                f"pos52={clean['position_in_52w_pct']:.1f} 5j={clean['perf_5d_pct']:+.2f}"
            )
    return lines


def amendment(frozen: dict) -> list[dict]:
    """T', K1 et K2 sur les paires de change."""
    new_york = ZoneInfo("America/New_York")

    def last_before_close(bars: list, day: date) -> list | None:
        close_at = datetime(day.year, day.month, day.day, 17, tzinfo=new_york)
        kept = [
            b for b in bars
            if b[4] is not None
            and datetime.fromisoformat(b[0]) < close_at
            and datetime.fromisoformat(b[0]).astimezone(new_york).date() == day
        ]
        return kept[-1] if kept else None

    friday, thursday = date(2026, 12, 4), date(2026, 12, 3)
    rows = []
    for symbol, rec in frozen["symbols"].items():
        if rec["kind"] != "forex":
            continue
        meta = rec["metadata"]
        tz = ZoneInfo(meta["exchangeTimezoneName"])
        quote_day = datetime.fromtimestamp(meta["regularMarketTime"], tz).date()
        t = last_before_close(rec["hourly"], friday)
        eve = last_before_close(rec["hourly"], thursday)
        rows.append(
            {
                "symbol": symbol,
                "saturday": quote_day.weekday() == 5,
                "t_at": t and t[0],
                "t": t and t[4],
                "quote_gap_pct": _gap(meta["regularMarketPrice"], t and t[4]),
                "k2_gap_pct": _gap(meta["previousClose"], eve and eve[4]),
                "change_pct": _gap(t and t[4], meta["previousClose"]),
            }
        )
    return rows


def _fmt(v: float | None) -> str:
    return "-" if v is None else f"{v:+.3f}"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args()
    if args.fetch:
        code = fetch()
        if code:
            return code
    with open(OUT, encoding="utf-8") as fh:
        frozen = json.load(fh)
    result = analyse(frozen)
    for r in result["rows"]:
        weekend = r["weekend_bars"]
        sys.stdout.write(
            f"{r['symbol']:<10} {r['kind']:<11} cote={r['quote_day']} j={r['quote_weekday']} "
            f"barres_we={len(weekend)} "
            f"sam={sum(1 for w in weekend if w['weekday'] == 5)} "
            f"dim={sum(1 for w in weekend if w['weekday'] == 6)} "
            f"points={sum(1 for w in weekend if w['single_point'])} "
            f"dates={[w['date'] for w in weekend][-4:]}"
        )
        if r["quote_weekday"] == 5:
            sys.stdout.write(
                f" T={r['witness']} ({r['witness_at']}) A={r['a']} ({r['a_date']}) {_fmt(r['a_gap_pct'])}"
                f" B={r['previous_close']} {_fmt(r['b_gap_pct'])} cote {_fmt(r['quote_gap_pct'])}"
            )
        else:
            sys.stdout.write(f" V={_fmt(r.get('v_gap_pct'))}")
        sys.stdout.write("\n")
    for cross, c in result["crosses"].items():
        sys.stdout.write(
            f"X {cross} construit={c['built']:.5f} cote({c['quote_day']}) {_fmt(c['quote_gap_pct'])} "
            f"A {_fmt(c['a_gap_pct'])} B {_fmt(c['b_gap_pct'])}\n"
        )
    for line in effect(frozen):
        sys.stdout.write(f"E {line}\n")
    for r in amendment(frozen):
        sys.stdout.write(
            f"T' {r['symbol']:<9} {'sam' if r['saturday'] else 'ven'} T'={r['t']} ({r['t_at']}) "
            f"cote {_fmt(r['quote_gap_pct'])} K2 {_fmt(r['k2_gap_pct'])} variation {_fmt(r['change_pct'])}\n"
        )
    summary = {k: v for k, v in result.items() if k not in ("rows", "crosses")}
    sys.stdout.write(json.dumps(summary) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
