"""Phase 0 — R89-2b : le taux de référence BCE peut-il servir la vue d'une devise ?

Protocole : `docs/phase0/detail-devise-bce.md`, écrit et poussé avant toute
lecture (B0 à B9, commit `7fe69426`).

    python -m scripts.measure_detail_devise_bce --fetch   # relit la BCE et Yahoo
    python -m scripts.measure_detail_devise_bce           # rejoue le gel

Le gel `docs/phase0/detail-devise-bce-gel.json` porte, par paire, la dernière
valeur de chaque mois (B9) et tout ce qui ne se rejoue pas sans les séries
quotidiennes entières : trous (B1), fenêtres des chocs (B2), sauts (B3),
écarts à Yahoo (B4, B5), suites figées (B6), lectures et tailles (B8).

Les règles de saut, d'aller-retour, de suite figée et de taille sont celles de
R89-2, importées telles quelles (`scripts.measure_detail_devise`) : comparer
deux sources avec deux règles ne dirait rien.

Codes : 0 mesure faite, 3 gel absent ou source muette (rien d'écrit).
"""

from __future__ import annotations

import csv
import io
import json
import statistics
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import numpy as np

from scripts.measure_detail_devise import (
    DRAWS,
    JUMP_PCT,
    PAIRS,
    SEED,
    SIZE_LIMIT,
    both_directions,
    jumps,
    payload_sizes,
    stale_runs,
)
from scripts.measure_detail_secteur import month_ends, monthly_returns, seasonal_spread

ROOT = Path(__file__).resolve().parents[1]
FROZEN = ROOT / "docs" / "phase0" / "detail-devise-bce-gel.json"
YAHOO_FROZEN = ROOT / "docs" / "phase0" / "detail-devise-gel.json"
ECB_URL = "https://data-api.ecb.europa.eu/service/data/EXR/D.{currency}.EUR.SP00.A"
CURRENCIES = ("USD", "JPY", "GBP", "CHF", "CAD", "AUD", "NZD")
FIRST_EXPECTED = date(1999, 1, 4)
GAP_SHARE = 0.005
WINDOW = 5
SINCE = date(2011, 1, 1)
MEDIAN_LIMIT_PCT = 0.3
LARGE_GAP_PCT = 3.0
READ_LIMIT_S = 5.0
FLOOR = (date(2011, 9, 6), date(2015, 1, 15))
EVENTS = {
    "2011-09-06": ("EUR/CHF", "USD/CHF"),
    "2015-01-15": ("EUR/CHF", "USD/CHF"),
    "2016-06-24": ("EUR/GBP", "GBP/USD"),
}


def easter(year: int) -> date:
    """Dimanche de Pâques (calcul grégorien anonyme)."""
    a, b, c = year % 19, year // 100, year % 100
    d, e = b // 4, b % 4
    g = (8 * b + 13) // 25
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 19 * l) // 433
    month = (h + l - 7 * m + 90) // 25
    return date(year, month, (h + l - 7 * m + 33 * month + 19) % 32)


def target_closed(day: date) -> bool:
    """Fermeture TARGET listée par le protocole (B1)."""
    sunday = easter(day.year)
    return (day.month, day.day) in {(1, 1), (5, 1), (12, 25), (12, 26)} or day in {
        sunday - timedelta(days=2), sunday + timedelta(days=1)
    }


def read_ecb(currency: str) -> tuple[list[tuple[date, float]], int, float]:
    """Série complète : (date, valeur) positives, nombre de valeurs vides, secondes."""
    import httpx

    started = time.perf_counter()
    response = httpx.get(ECB_URL.format(currency=currency), params={"format": "csvdata"}, timeout=60)
    seconds = time.perf_counter() - started
    response.raise_for_status()
    rows, empty = [], 0
    for record in csv.DictReader(io.StringIO(response.text)):
        raw = (record.get("OBS_VALUE") or "").strip()
        try:
            value = float(raw)
        except ValueError:
            empty += 1
            continue
        if value != value or value <= 0:
            empty += 1
            continue
        rows.append((date.fromisoformat(record["TIME_PERIOD"]), value))
    if not rows:
        raise ValueError(f"{currency} : série vide")
    return sorted(rows), empty, seconds


def holes(rows: list[tuple[date, float]], last: date) -> list[str]:
    """Jours ouvrés sans valeur, hors fermetures TARGET, du premier au dernier jour lu."""
    have = {d for d, _ in rows}
    day, out = rows[0][0], []
    while day <= last:
        if day.weekday() < 5 and day not in have and not target_closed(day):
            out.append(day.isoformat())
        day += timedelta(days=1)
    return out


def cross(series: dict[str, dict[date, float]], pair: str) -> tuple[list[tuple[date, float]], int]:
    """Paire X/Y depuis les fixings contre l'euro ; dates où une seule jambe existe."""
    base, quote = pair.split("/")
    leg = lambda c: None if c == "EUR" else series[c]  # noqa: E731
    b, q = leg(base), leg(quote)
    if b is None:
        return sorted(q.items()), 0
    if q is None:
        return sorted((d, 1 / v) for d, v in b.items()), 0
    both = b.keys() & q.keys()
    return sorted((d, q[d] / b[d]) for d in both), len(b.keys() ^ q.keys())


def shock_window(rows: list[tuple[date, float]], day: str) -> dict[str, Any]:
    """B2 : plus grand mouvement d'une séance dans la fenêtre J-5..J+5."""
    dates = [d.isoformat() for d, _ in rows]
    if day not in dates:
        return {"present": False}
    i = dates.index(day)
    moves = [
        (abs(rows[k][1] / rows[k - 1][1] - 1), dates[k], round((rows[k][1] / rows[k - 1][1] - 1) * 100, 3))
        for k in range(max(1, i - WINDOW), min(len(rows), i + WINDOW + 1))
    ]
    top = max(moves)
    on_day = next(m for m in moves if m[1] == day)
    return {"present": True, "largest_on": top[1], "largest_pct": top[2], "on_day_pct": on_day[2]}


def yahoo_compare(rows: list[tuple[date, float]], yahoo: dict[date, float]) -> dict[str, Any]:
    """B4 : écart BCE / Yahoo daté J, puis / séance Yahoo suivante, depuis SINCE."""
    ydates = sorted(yahoo)
    same, nxt, large = [], [], []
    j = 0
    for d, v in rows:
        if d < SINCE:
            continue
        while j < len(ydates) and ydates[j] <= d:
            j += 1
        if d in yahoo:
            gap = (v / yahoo[d] - 1) * 100
            same.append(abs(gap))
            if abs(gap) > LARGE_GAP_PCT:
                large.append([d.isoformat(), "J", round(gap, 3)])
        if j < len(ydates):
            gap = (v / yahoo[ydates[j]] - 1) * 100
            nxt.append(abs(gap))
            if abs(gap) > LARGE_GAP_PCT:
                large.append([d.isoformat(), ydates[j].isoformat(), round(gap, 3)])
    return {
        "compared_same": len(same),
        "compared_next": len(nxt),
        "median_same_pct": round(statistics.median(same), 4) if same else None,
        "median_next_pct": round(statistics.median(nxt), 4) if nxt else None,
        "large": large,
    }


def ecb_move(rows: list[tuple[date, float]], day: str) -> float | None:
    """B5 : mouvement BCE d'une séance à cette date, None si la date n'a pas de fixing."""
    dates = [d.isoformat() for d, _ in rows]
    if day not in dates or dates.index(day) == 0:
        return None
    i = dates.index(day)
    return round((rows[i][1] / rows[i - 1][1] - 1) * 100, 3)


def trip_context(
    rows: list[tuple[date, float]],
    series: dict[str, dict[date, float]],
    pair: str,
    yahoo: dict[date, float],
) -> dict[str, Any]:
    """Diagnostic hors critères : chaque aller-retour BCE, trois séances autour.

    Par date : la paire BCE, ses jambes contre l'euro, et la « clôture » Yahoo
    de la même date. Un aller-retour que Yahoo porte aux mêmes dates est un
    mouvement vu par deux sources ; absent de Yahoo, un point de la BCE.
    """
    dates = [d for d, _ in rows]
    legs = [c for c in pair.split("/") if c != "EUR"]
    out = {}
    for j in jumps(rows):
        if not j[3]:
            continue
        i = dates.index(date.fromisoformat(j[0]))
        out[j[0]] = [
            [d.isoformat(), round(v, 5), *(round(series[c][d], 5) for c in legs),
             round(yahoo[d], 5) if d in yahoo else None]
            for d, v in rows[max(0, i - 3): i + 4]
        ]
    return {"columns": ["date", pair, *(f"{c} pour 1 EUR" for c in legs), "Yahoo"], "trips": out}


def fetch() -> dict[str, Any]:
    import yfinance as yf

    yahoo_frozen = json.loads(YAHOO_FROZEN.read_text(encoding="utf-8"))
    series, legs = {}, {}
    for currency in CURRENCIES:
        rows, empty, seconds = read_ecb(currency)
        series[currency] = dict(rows)
        legs[currency] = {"rows": rows, "empty": empty, "seconds": round(seconds, 2)}
        time.sleep(1.0)
    last = max(max(s) for s in series.values())
    out_legs = {
        c: {
            "first": v["rows"][0][0].isoformat(),
            "last": v["rows"][-1][0].isoformat(),
            "fixings": len(v["rows"]),
            "empty_values": v["empty"],
            "read_seconds": v["seconds"],
            "weekdays": sum(
                1 for k in range((last - v["rows"][0][0]).days + 1)
                if (v["rows"][0][0] + timedelta(days=k)).weekday() < 5
                and not target_closed(v["rows"][0][0] + timedelta(days=k))
            ),
            "holes": holes(v["rows"], last),
        }
        for c, v in legs.items()
    }
    pairs: dict[str, Any] = {}
    for pair, symbol in PAIRS.items():
        rows, one_leg = cross(series, pair)
        daily = yf.Ticker(symbol).history(period="max", interval="1d", auto_adjust=True)
        if daily.empty:
            raise ValueError(f"{symbol} : réponse Yahoo vide")
        yahoo = {i.date(): float(c) for i, c in daily["Close"].items() if c == c and c > 0}
        trips = [j[0] for j in yahoo_frozen["pairs"][pair]["jumps"] if j[3]]
        pairs[pair] = {
            "first": rows[0][0].isoformat(),
            "last": rows[-1][0].isoformat(),
            "fixings": len(rows),
            "one_leg_only": one_leg,
            "shocks": {day: shock_window(rows, day) for day, ps in EVENTS.items() if pair in ps},
            "jumps": jumps(rows),
            "stale_runs": stale_runs(rows),
            "yahoo": yahoo_compare(rows, yahoo),
            "yahoo_round_trips": {day: ecb_move(rows, day) for day in trips},
            "trip_context": trip_context(rows, series, pair, yahoo),
            "directions": both_directions(rows),
            "sizes": payload_sizes(symbol, rows),
            "month_ends": month_ends(rows),
        }
        time.sleep(1.0)
    return {
        "read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "legs": out_legs,
        "pairs": pairs,
    }


def in_floor(run: list[Any]) -> bool:
    return FLOOR[0] <= date.fromisoformat(run[0]) and date.fromisoformat(run[1]) <= FLOOR[1]


def report(frozen: dict[str, Any]) -> list[str]:
    lines = [f"lu le {frozen['read_at']}"]
    verdict: dict[str, bool] = {}
    b0 = b1 = True
    for c, leg in frozen["legs"].items():
        share = len(leg["holes"]) / leg["weekdays"]
        b0 &= date.fromisoformat(leg["first"]) <= FIRST_EXPECTED
        b1 &= share <= GAP_SHARE
        lines.append(
            f"{c}: {leg['first']} -> {leg['last']}, {leg['fixings']} fixings, vides {leg['empty_values']}, "
            f"lecture {leg['read_seconds']} s ; B1 trous {len(leg['holes'])} sur {leg['weekdays']} "
            f"jours ouvres ({share:.3%}) {leg['holes'][:12]}"
        )
    verdict["B0"], verdict["B1"] = b0, b1
    b2, b3, b6_outside, heaviest, slowest = [], [], [], ("", 0), 0.0
    nearer_next, medians_ok, seasonal = 0, True, []
    for pair, e in frozen["pairs"].items():
        for day, w in e["shocks"].items():
            b2.append((pair, day, w.get("present") and w["largest_on"] == day, w))
        trips = [j for j in e["jumps"] if j[3]]
        b3 += [(pair, j) for j in trips]
        outside = [r for r in e["stale_runs"] if not in_floor(r)]
        b6_outside += [(pair, r) for r in outside]
        y = e["yahoo"]
        if y["median_next_pct"] is not None and y["median_same_pct"] is not None:
            nearer_next += y["median_next_pct"] < y["median_same_pct"]
            medians_ok &= max(y["median_next_pct"], y["median_same_pct"]) <= MEDIAN_LIMIT_PCT
        if e["sizes"]["two_directions_weekly"] > heaviest[1]:
            heaviest = (pair, e["sizes"]["two_directions_weekly"])
        returns = monthly_returns(e["month_ends"])
        values = np.array([r for _, r in returns])
        months = np.array([int(m[5:]) for m, _ in returns])
        rng = np.random.default_rng(SEED)
        spread = seasonal_spread(values, months)
        p = (1 + sum(seasonal_spread(rng.permutation(values), months) >= spread for _ in range(DRAWS))) / (DRAWS + 1)
        seasonal.append((pair, p))
        d = e["directions"]
        lines.append(
            f"{pair}: {e['first']} -> {e['last']}, {e['fixings']} fixings, une jambe seule {e['one_leg_only']} ; "
            f"B3 sauts {e['jumps']} ; B4 mediane J {y['median_same_pct']} % ({y['compared_same']}), "
            f"suivante {y['median_next_pct']} % ({y['compared_next']}), > {LARGE_GAP_PCT} % : {len(y['large'])} "
            f"{y['large'][:8]} ; B5 {e['yahoo_round_trips']} ; B6 figees {e['stale_runs']} ; "
            f"C4 cours {d['quoted']['max_drawdown_pct']} inverse {d['inverse']['max_drawdown_pct']} "
            f"(ecart {d['gap_pts']}) ; B8 {e['sizes']['two_directions_weekly']} o (deux sens), "
            f"{e['sizes']['two_directions_monthly']} o (au mois) ; B9 p={p:.3f}"
        )
    for c, leg in frozen["legs"].items():
        slowest = max(slowest, leg["read_seconds"])
    for pair, day, ok, w in b2:
        lines.append(f"B2 {day} {pair}: {'jour meme' if ok else 'MANQUE'} {w}")
    verdict["B2"] = all(ok for *_, ok, _ in b2)
    verdict["B3"] = not b3
    b5 = [(p, day, m) for p, e in frozen["pairs"].items() for day, m in e["yahoo_round_trips"].items()]
    lines.append(f"B3: {len(b3)} aller(s)-retour(s) BCE : {b3}")
    for pair, e in frozen["pairs"].items():
        context = e.get("trip_context", {"trips": {}})
        for day, window in context["trips"].items():
            lines.append(f"diag aller-retour {pair} {day} {context['columns']} : {window}")
    lines.append(f"B4: medianes <= {MEDIAN_LIMIT_PCT} % partout : {medians_ok} ; "
                 f"alignement 'seance suivante' plus proche sur {nearer_next} paire(s) sur {len(frozen['pairs'])}")
    lines.append(f"B5: {sum(1 for *_, m in b5 if m is not None and abs(m) > JUMP_PCT)} mouvement(s) BCE > {JUMP_PCT} % "
                 f"sur {len(b5)} allers-retours Yahoo : {b5}")
    lines.append(f"B6: suites figees hors plancher : {b6_outside or '-'}")
    under = [s for s, p in seasonal if p < 0.05]
    lines.append(f"B9: {len(under)} paire(s) sur {len(seasonal)} sous 5 % : {', '.join(under) or '-'}")
    verdict["B8_taille"] = heaviest[1] <= SIZE_LIMIT
    verdict["B8_lecture"] = slowest <= READ_LIMIT_S
    lines.append(f"B8: plus lourd {heaviest[0]} {heaviest[1]} o (plafond {SIZE_LIMIT}) ; lecture la plus longue {slowest} s")
    decision = all(verdict[k] for k in ("B0", "B1", "B2", "B3", "B8_taille"))
    lines.append(f"verdicts {verdict} -> la BCE sert la vue : {decision}")
    return lines


def main() -> int:
    if "--fetch" in sys.argv:
        try:
            frozen = fetch()
        except Exception as error:  # source muette : rien n'est écrit
            sys.stderr.write(f"source muette ({type(error).__name__}: {error})\n".encode(
                "ascii", "replace").decode())
            return 3
        FROZEN.write_text(json.dumps(frozen, separators=(",", ":")) + "\n", encoding="utf-8")
    if not FROZEN.exists():
        sys.stderr.write("gel absent\n")
        return 3
    lines = report(json.loads(FROZEN.read_text(encoding="utf-8")))
    sys.stdout.write("\n".join(lines).encode("ascii", "replace").decode() + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
