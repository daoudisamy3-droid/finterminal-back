"""D105-0 — la « clôture » quotidienne du change servie par Yahoo, sur les 10 paires.

    python -m scripts.measure_devises_cloture --fetch   # lit Yahoo et la BCE, fige le JSON
    python -m scripts.measure_devises_cloture           # relit le gel, rend le verdict

Les 10 paires de `YAHOO_FOREX` (page Marchés, outil `markets_forex`). D62-0
(`docs/phase0/change-historique.md`) l'a mesuré pour `EURUSD=X` seul : la
« clôture » d'une barre quotidienne est son ouverture (0,199 % d'écart médian à
la clôture de New York), l'ouverture de la barre suivante en est à 0,046 %, et
le portefeuille lit déjà celle-ci (`FXService.get_eurusd_daily_series`). La
page Marchés, elle, lit toujours la « clôture » (`_sync_fetch_market_history`)
pour ses performances 5 jours, 1 mois, depuis janvier, son plus haut et plus
bas d'un an, sa position dans l'intervalle et sa courbe de 30 points.

Lectures, sur le même `yf.Ticker` par paire : historique quotidien d'un an
(ouverture, clôture), barres d'une heure sur un an, cotation officielle
(`history_metadata`). Et les taux de référence BCE de l'année (USD, GBP, JPY,
CHF, CAD, AUD, NZD pour 1 EUR).

CRITÈRES, fixés AVANT la première lecture (commit poussé avant `--fetch`) :

- Jours J : jours de semaine (lundi à vendredi) datés par la barre quotidienne.
- R (référence) : clôture de la dernière barre d'une heure COMMENCÉE avant
  17:00 à New York le jour J (date de New York), la clôture d'usage du change ;
  la même lecture que T' de D103, retenue à 0,007 % de la cotation officielle.
- A (code actuel) : « clôture » de la barre quotidienne J.
- C (règle du portefeuille, D62-1) : ouverture de la barre quotidienne qui suit
  J dans le tableau.
- Q0 (nature, descriptif) : part des barres quotidiennes dont
  |clôture - ouverture| < 0,02 % de l'ouverture, par paire ; contrôle sur les 9
  matières premières et 13 indices du gel de D103
  (`docs/phase0/devises-weekend.json`), sans nouvelle lecture.
- H (témoin de la référence, indépendant de Yahoo) : clôture de la barre d'une
  heure commencée à 13:00 à Francfort (cours vers 14:00), contre le fixing BCE
  du même jour (arrêté à 14:15 : un quart d'heure d'écart, dit). Paires hors
  euro reconstruites depuis deux fixings (GBP/USD = USD/GBP, etc.). H passe
  sur une paire si l'écart absolu MÉDIAN est <= 0,05 %. Une paire où H tombe
  n'a pas de référence validée : elle sort « non tranchée », et si H tombe sur
  plus de deux paires, rien n'est tranché (sortie 4).
- K1 (A n'est pas une clôture) : écart absolu médian |A - R| > 0,05 % sur
  chaque paire où H passe.
- K2 (C retenu) : sur chaque paire où H passe, écart absolu médian
  |C - R| <= 0,05 % ET 90e centile <= 0,20 %. K2 tombe sur une seule paire :
  C n'est retenu pour aucune (une règle pour toutes), et le candidat est R
  lui-même (une requête d'une heure de plus par paire, son coût à mesurer
  avant le code).
- E (effet) : `build_enriched_quote`, la fonction de production, rejouée avec
  la même cotation officielle du gel et la série A, puis la série retenue
  (C : la dernière barre, sans suivante, prend la cotation officielle si elle
  est datée de sa séance, sinon elle manque — comme le portefeuille ; R : telle
  quelle). Écarts sur `perf_5d_pct`, `perf_1mo_pct`, `perf_ytd_pct` (points),
  `high_52w`, `low_52w` (%), `position_in_52w_pct` (points).
- R1 (changer le code) : sur au moins une paire, un des trois `perf_*` bouge
  de 0,10 point ou plus, OU la position dans l'intervalle d'un an de 5 points
  ou plus. Sinon la ligne se clôt sur la mesure, sans code.

Sortie 3, rien d'écrit, si une paire ne se lit pas au premier passage ET à la
reprise, ou si la BCE est muette.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import statistics
import sys
import time
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

OUT = "docs/phase0/devises-cloture.json"
D103_GEL = "docs/phase0/devises-weekend.json"
FLAT_PCT = 0.02
H_MAX_PCT = 0.05
K1_MIN_PCT = 0.05
K2_MEDIAN_PCT = 0.05
K2_P90_PCT = 0.20
R1_PERF_PT = 0.10
R1_POSITION_PT = 5.0
NEW_YORK = ZoneInfo("America/New_York")
FRANKFURT = ZoneInfo("Europe/Berlin")
ECB_CODES = ("USD", "GBP", "JPY", "CHF", "CAD", "AUD", "NZD")

# Paire Yahoo -> fixing BCE reconstruit (devises pour 1 EUR) : (numérateur,
# dénominateur). `None` = l'euro lui-même (1).
FIXING = {
    "EURUSD=X": ("USD", None),
    "GBPUSD=X": ("USD", "GBP"),
    "USDJPY=X": ("JPY", "USD"),
    "USDCHF=X": ("CHF", "USD"),
    "USDCAD=X": ("CAD", "USD"),
    "AUDUSD=X": ("USD", "AUD"),
    "NZDUSD=X": ("USD", "NZD"),
    "EURGBP=X": ("GBP", None),
    "EURJPY=X": ("JPY", None),
    "EURCHF=X": ("CHF", None),
}


def pairs() -> dict[str, str]:
    from app.services.yfinance_service import YFinanceService

    return dict(YFinanceService.YAHOO_FOREX)


def _num(value) -> float | None:
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(f) else f


def _hourly_readings(df) -> dict:
    """Par jour : R (dernière barre commencée avant 17:00 NY) et H (13:00 Francfort)."""
    r: dict[str, list] = {}
    h: dict[str, list] = {}
    for ts, close in zip(df.index, df["Close"]):
        value = _num(close)
        if value is None:
            continue
        start = ts.to_pydatetime()
        ny = start.astimezone(NEW_YORK)
        if ny.hour < 17:
            day = ny.date().isoformat()
            if day not in r or r[day][0] < start.isoformat():
                r[day] = [start.isoformat(), value]
        fra = start.astimezone(FRANKFURT)
        if fra.hour == 13 and fra.minute == 0:
            h[fra.date().isoformat()] = [start.isoformat(), value]
    return {"r": r, "h": h}


def read_pair(session, symbol: str) -> dict:
    import yfinance as yf

    ticker = yf.Ticker(symbol, session=session)
    daily = ticker.history(period="1y")
    if daily is None or daily.empty:
        raise RuntimeError("historique vide")
    meta = ticker.history_metadata or {}
    hourly = yf.Ticker(symbol, session=session).history(period="1y", interval="1h")
    if hourly is None or hourly.empty:
        raise RuntimeError("barres d'une heure vides")
    return {
        "daily": [
            [ts.date().isoformat(), _num(o), _num(c)]
            for ts, o, c in zip(daily.index, daily["Open"], daily["Close"])
        ],
        "hourly_bars": len(hourly),
        "hourly_first": hourly.index[0].isoformat(),
        **_hourly_readings(hourly),
        "metadata": {
            k: meta.get(k)
            for k in (
                "regularMarketPrice",
                "regularMarketTime",
                "previousClose",
                "exchangeTimezoneName",
                "currency",
                "instrumentType",
            )
        },
    }


async def _ecb_rates(start: date, end: date) -> dict[str, dict[str, float]] | None:
    from app.cache import Cache
    from app.services.ecb import EcbClient

    ecb = EcbClient(cache=Cache())
    try:
        out = {}
        for code in ECB_CODES:
            rates = await ecb.get_reference_rates(code, start, end)
            if not rates:
                return None
            out[code] = rates
        return out
    finally:
        await ecb.close()


def fetch() -> int:
    from curl_cffi import requests as curl_requests

    session = curl_requests.Session(impersonate="chrome124")
    now = datetime.now(timezone.utc)
    out: dict = {"measured_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "pairs": {}}
    failed: list[str] = []
    for label, symbol in pairs().items():
        record = None
        for attempt in range(2):
            try:
                record = read_pair(session, symbol)
                break
            except Exception as e:  # noqa: BLE001 — nommée, puis sortie 3
                sys.stdout.write(f"{symbol} essai {attempt + 1} : {type(e).__name__}\n")
                time.sleep(5)
        if record is None:
            failed.append(symbol)
            continue
        out["pairs"][symbol] = {"label": label, **record}
    if failed:
        sys.stdout.write(f"illisibles : {failed} -- rien d'ecrit\n")
        return 3
    ecb = asyncio.run(_ecb_rates(now.date() - timedelta(days=380), now.date()))
    if ecb is None:
        sys.stdout.write("BCE muette -- rien d'ecrit\n")
        return 3
    out["ecb"] = ecb
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, separators=(",", ":"))
        fh.write("\n")
    sys.stdout.write(f"{len(out['pairs'])} paires figees dans {OUT}\n")
    return 0


def _gap(a: float | None, b: float | None) -> float | None:
    if a is None or b is None or not b:
        return None
    return (a - b) / b * 100.0


def _stats(values: list[float]) -> dict:
    if not values:
        return {"n": 0, "median": None, "p90": None, "max": None}
    absolute = sorted(abs(v) for v in values)
    return {
        "n": len(absolute),
        "median": round(statistics.median(absolute), 4),
        "p90": round(absolute[int(0.9 * (len(absolute) - 1))], 4),
        "max": round(absolute[-1], 4),
    }


def _fixing(ecb: dict, symbol: str, day: str) -> float | None:
    num, den = FIXING[symbol]
    top = ecb[num].get(day)
    bottom = 1.0 if den is None else ecb[den].get(day)
    if top is None or bottom is None:
        return None
    return top / bottom


def flat_share(daily: list) -> float | None:
    bars = [b for b in daily if b[1] and b[2] is not None]
    if not bars:
        return None
    flat = sum(1 for _, o, c in bars if abs(c - o) / o * 100.0 < FLAT_PCT)
    return round(flat / len(bars) * 100.0, 1)


def series(rec: dict) -> dict[str, dict[str, float]]:
    """A, C, R par jour de semaine."""
    rows = [b for b in rec["daily"] if b[2] is not None]
    weekdays = [b for b in rows if date.fromisoformat(b[0]).weekday() < 5]
    a = {d: c for d, _, c in weekdays}
    c_series = {}
    for i, (d, _, _) in enumerate(rows):
        if date.fromisoformat(d).weekday() >= 5 or i + 1 >= len(rows):
            continue
        following = rows[i + 1][1]
        if following is not None:
            c_series[d] = following
    r = {d: v for d, (_, v) in rec["r"].items() if date.fromisoformat(d).weekday() < 5}
    return {"A": a, "C": c_series, "R": r}


def _official(meta: dict) -> dict:
    return {
        "price": meta["regularMarketPrice"],
        "previous_close": meta["previousClose"],
        "time": meta["regularMarketTime"],
        "timezone": meta["exchangeTimezoneName"],
        "instrument_type": meta.get("instrumentType"),
    }


def effect(symbol: str, rec: dict, chosen: str) -> dict:
    """E : ce que sert `build_enriched_quote` avec A, puis avec la série retenue."""
    from app.services import markets_enrichment as me

    s = series(rec)
    quote = _official(rec["metadata"])
    weekend_day = me.weekend_quote_day(quote)
    if weekend_day is not None:
        friday = (weekend_day - timedelta(days=weekend_day.weekday() - 4)).isoformat()
        reading = rec["r"].get(friday)
        if reading:
            quote["last_traded"] = {
                "price": reading[1],
                "time": int(datetime.fromisoformat(reading[0]).timestamp()),
            }
    out = {}
    for name in ("A", chosen):
        closes = sorted(s[name].items())
        if name == "C":
            # La dernière barre de semaine n'a pas de suivante : elle prend la
            # cotation officielle de sa séance (build_enriched_quote la pose).
            last_weekday = max(s["A"])
            closes = [(d, v) for d, v in closes if d < last_weekday] + [
                (last_weekday, s["A"][last_weekday])
            ]
        served = me.build_enriched_quote(symbol, closes, rec["metadata"]["currency"], quote)
        out[name] = {
            k: served[k]
            for k in (
                "price", "price_date", "perf_5d_pct", "perf_1mo_pct", "perf_ytd_pct",
                "high_52w", "low_52w", "position_in_52w_pct",
            )
        }
    a, b = out["A"], out[chosen]

    def diff(key: str) -> float | None:
        if a[key] is None or b[key] is None:
            return None
        return round(b[key] - a[key], 4)

    out["delta"] = {
        "perf_5d_pt": diff("perf_5d_pct"),
        "perf_1mo_pt": diff("perf_1mo_pct"),
        "perf_ytd_pt": diff("perf_ytd_pct"),
        "high_52w_pct": round(_gap(b["high_52w"], a["high_52w"]), 4),
        "low_52w_pct": round(_gap(b["low_52w"], a["low_52w"]), 4),
        "position_pt": diff("position_in_52w_pct"),
    }
    return out


def analyse(frozen: dict) -> dict:
    ecb = frozen["ecb"]
    rows = {}
    for symbol, rec in frozen["pairs"].items():
        s = series(rec)
        days = sorted(d for d in s["R"] if d in s["A"])
        h_gaps = [
            _gap(v, _fixing(ecb, symbol, d))
            for d, (_, v) in rec["h"].items()
            if _fixing(ecb, symbol, d) is not None
        ]
        a_fix = [
            _gap(s["A"][d], _fixing(ecb, symbol, d))
            for d in s["A"] if _fixing(ecb, symbol, d) is not None
        ]
        rows[symbol] = {
            "label": rec["label"],
            "flat_share_pct": flat_share(rec["daily"]),
            "hourly_bars": rec["hourly_bars"],
            "hourly_first": rec["hourly_first"],
            "days_with_r": len(days),
            "H": _stats([g for g in h_gaps if g is not None]),
            "A_vs_fixing": _stats([g for g in a_fix if g is not None]),
            "A": _stats([_gap(s["A"][d], s["R"][d]) for d in days]),
            "C": _stats([_gap(s["C"][d], s["R"][d]) for d in days if d in s["C"]]),
        }
    h_ok = [sym for sym, r in rows.items() if r["H"]["median"] is not None and r["H"]["median"] <= H_MAX_PCT]
    h_failed = [sym for sym in rows if sym not in h_ok]
    k1 = all(rows[s]["A"]["median"] > K1_MIN_PCT for s in h_ok)
    k2_failed = [
        s for s in h_ok
        if rows[s]["C"]["median"] is None
        or rows[s]["C"]["median"] > K2_MEDIAN_PCT
        or rows[s]["C"]["p90"] > K2_P90_PCT
    ]
    chosen = "C" if not k2_failed else "R"
    effects = {s: effect(s, frozen["pairs"][s], chosen) for s in h_ok}
    r1 = [
        s for s, e in effects.items()
        if any(
            e["delta"][k] is not None and abs(e["delta"][k]) >= R1_PERF_PT
            for k in ("perf_5d_pt", "perf_1mo_pt", "perf_ytd_pt")
        )
        or (e["delta"]["position_pt"] is not None and abs(e["delta"]["position_pt"]) >= R1_POSITION_PT)
    ]
    control = {}
    with open(D103_GEL, encoding="utf-8") as fh:
        d103 = json.load(fh)
    for symbol, rec in d103["symbols"].items():
        control[symbol] = {
            "kind": rec["kind"],
            "flat_share_pct": flat_share([[b[0], b[1], b[4]] for b in rec["daily"]]),
        }
    return {
        "measured_at": frozen["measured_at"],
        "rows": rows,
        "h_ok": h_ok,
        "h_failed": h_failed,
        "k1": k1,
        "k2_failed": k2_failed,
        "chosen": chosen,
        "effects": effects,
        "r1_pairs": r1,
        "r1": bool(r1),
        "control_d103": control,
    }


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
    for symbol, r in result["rows"].items():
        sys.stdout.write(
            f"{symbol:<9} plat={r['flat_share_pct']}% jours={r['days_with_r']} "
            f"H={r['H']['median']}/{r['H']['n']} A_fix={r['A_vs_fixing']['median']} "
            f"A={r['A']['median']}/{r['A']['p90']}/{r['A']['max']} "
            f"C={r['C']['median']}/{r['C']['p90']}/{r['C']['max']}\n"
        )
    for symbol, e in result["effects"].items():
        sys.stdout.write(f"E {symbol:<9} {json.dumps(e['delta'])}\n")
    kinds: dict[str, list] = {}
    for c in result["control_d103"].values():
        kinds.setdefault(c["kind"], []).append(c["flat_share_pct"])
    sys.stdout.write(f"Q0 controle D103 (part plate par famille) : {json.dumps(kinds)}\n")
    summary = {
        k: result[k] for k in ("measured_at", "h_ok", "h_failed", "k1", "k2_failed", "chosen", "r1_pairs", "r1")
    }
    sys.stdout.write(json.dumps(summary) + "\n")
    if len(result["h_failed"]) > 2:
        return 4
    return 0


if __name__ == "__main__":
    sys.exit(main())
