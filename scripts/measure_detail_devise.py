"""Phase 0 — R89-2 : ce que la vue détaillée d'une devise peut servir.

Protocole : `docs/phase0/detail-devise.md`, écrit et poussé avant toute lecture
(C0 à C6, commit `ef27c752`).

    python -m scripts.measure_detail_devise --fetch   # relit Yahoo
    python -m scripts.measure_detail_devise           # rejoue le gel

Le gel `docs/phase0/detail-devise-gel.json` porte, par paire, la dernière
clôture de chaque mois, les rendements des bougies `1mo` de Yahoo, et ce qui ne
se rejoue pas sans la série quotidienne entière (trop lourde à commiter) : C0,
les week-ends de C2, les séries figées, sauts et allers-retours de C3, les
baisses dans les deux sens de C4, les tailles de C6.

C6 applique le moteur commun TEL QUEL (`app.services.market_detail.compute`,
découpage de R89-1b compris) : c'est la taille de ce gabarit qu'on veut
connaître avant de le porter, plus le second bloc de baisses si C4 l'exige.

Codes : 0 mesure faite, 3 gel absent ou source muette (rien d'écrit).
"""

from __future__ import annotations

import json
import sys
import time
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np

from scripts.measure_detail_secteur import month_ends, monthly_returns, seasonal_spread

ROOT = Path(__file__).resolve().parents[1]
FROZEN = ROOT / "docs" / "phase0" / "detail-devise-gel.json"
#: `YAHOO_FOREX`, les dix, aucune écartée d'avance (protocole).
PAIRS = {
    "EUR/USD": "EURUSD=X", "GBP/USD": "GBPUSD=X", "USD/JPY": "USDJPY=X",
    "USD/CHF": "USDCHF=X", "USD/CAD": "USDCAD=X", "AUD/USD": "AUDUSD=X",
    "NZD/USD": "NZDUSD=X", "EUR/GBP": "EURGBP=X", "EUR/JPY": "EURJPY=X",
    "EUR/CHF": "EURCHF=X",
}
DRAWS = 2_000
SEED = 89
STALE_RUN = 5
JUMP_PCT = 5.0
ROUND_TRIP_SHARE = 0.80
DIRECTION_GAP_PTS = 5.0
WEEKEND_SHARE = 0.01
SIZE_LIMIT = 102_400
NOTE = "mesure Phase 0 R89-2, aucune conclusion servie"


def stale_runs(rows: list[tuple[date, float]]) -> list[list[Any]]:
    """[début, fin, longueur] de chaque suite d'au moins STALE_RUN clôtures égales."""
    runs, start = [], 0
    for i in range(1, len(rows) + 1):
        if i == len(rows) or rows[i][1] != rows[start][1]:
            if i - start >= STALE_RUN:
                runs.append([rows[start][0].isoformat(), rows[i - 1][0].isoformat(), i - start])
            start = i
    return runs


def jumps(rows: list[tuple[date, float]]) -> list[list[Any]]:
    """[séance, variation en %, aller-retour ?] au-delà de JUMP_PCT.

    Aller-retour : la séance suivante efface au moins ROUND_TRIP_SHARE du saut,
    en sens contraire — la signature d'un point aberrant (protocole C3).
    """
    out = []
    for k in range(1, len(rows)):
        move = rows[k][1] / rows[k - 1][1] - 1
        if abs(move) * 100 <= JUMP_PCT:
            continue
        back = None
        if k + 1 < len(rows):
            back = rows[k + 1][1] / rows[k][1] - 1
        # Part du saut effacée : en niveau, retour vers la clôture d'avant.
        erased = (
            (rows[k][1] - rows[k + 1][1]) / (rows[k][1] - rows[k - 1][1])
            if back is not None else None
        )
        out.append([
            rows[k][0].isoformat(),
            round(move * 100, 2),
            round(back * 100, 2) if back is not None else None,
            erased is not None and erased >= ROUND_TRIP_SHARE,
        ])
    return out


def both_directions(rows: list[tuple[date, float]]) -> dict[str, Any]:
    """Baisse maximale du cours et de son inverse (C4)."""
    from app.services.risk_metrics import drawdown_block

    out = {}
    for key, levels in (
        ("quoted", {d: c for d, c in rows}),
        ("inverse", {d: 1 / c for d, c in rows}),
    ):
        block = drawdown_block(levels)
        out[key] = {
            "max_drawdown_pct": round(block["max_drawdown_pct"], 4),
            "peak_date": block["peak_date"],
            "trough_date": block["trough_date"],
            "current_drawdown_pct": round(block["current_drawdown_pct"], 4),
        }
    out["gap_pts"] = round(abs(out["quoted"]["max_drawdown_pct"] - out["inverse"]["max_drawdown_pct"]), 4)
    return out


def payload_sizes(symbol: str, rows: list[tuple[date, float]]) -> dict[str, Any]:
    """Octets du moteur commun, un sens puis deux sens de baisses, semaine puis mois."""
    from app.services import market_detail

    def build(closes: list[tuple[date, float]]) -> dict[str, Any]:
        bars = [{"date": d.isoformat(), "close": c} for d, c in closes]
        return market_detail.compute(symbol, bars, None, NOTE)

    def size(body: dict[str, Any]) -> int:
        return len(json.dumps({"source": "yfinance", "data": body}, separators=(",", ":")))

    def monthly_underwater(block: dict[str, Any]) -> dict[str, Any]:
        by_month: dict[str, list[Any]] = {}
        for day, value in block["underwater"]["points"]:
            if day[:7] not in by_month or value < by_month[day[:7]][1]:
                by_month[day[:7]] = [day, value]
        return {**block, "underwater": {**block["underwater"], "points": list(by_month.values())}}

    data = build(rows)
    inverse = build([(d, 1 / c) for d, c in rows])["drawdown"]
    one_way = size(data)
    two_ways = size({**data, "drawdown_inverse": inverse})
    two_ways_monthly = size({
        **data,
        "drawdown": monthly_underwater(data["drawdown"]),
        "drawdown_inverse": monthly_underwater(inverse),
    })
    blocks = {
        key: len(json.dumps(value, separators=(",", ":")))
        for key, value in {**data, "drawdown_inverse": inverse}.items()
        if isinstance(value, dict)
    }
    return {
        "one_direction_weekly": one_way,
        "two_directions_weekly": two_ways,
        "two_directions_monthly": two_ways_monthly,
        "blocks": blocks,
    }


#: Chocs datés relus barre par barre (diagnostic hors critères) : la barre du
#: jour de l'événement doit porter le choc dans sa CLÔTURE si c'en est une.
EVENTS = {
    "2011-09-06": "BNS : plancher EUR/CHF à 1,20",
    "2015-01-15": "BNS : fin du plancher",
    "2016-06-24": "Royaume-Uni : résultat du vote sur l'UE",
}
OPEN_SNAPSHOT = 0.0005


def diagnostic(daily: Any) -> dict[str, Any]:
    """Ce que Yahoo appelle « clôture » d'une paire (hors critères, voir le .md).

    - part des séances dont la clôture est à moins de 0,05 % de l'ouverture,
      par année : une clôture qui colle à l'ouverture est un instantané de
      début de journée, pas une clôture ;
    - les barres OHLC des trois chocs datés, et des deux séances suivantes ;
    - les séances d'août 2008, où les huit allers-retours d'EUR/USD et USD/JPY
      pointent (dates inversées jour/mois).
    """
    ok = daily[(daily["Close"] > 0) & (daily["Open"] > 0)]
    near = (ok["Close"] / ok["Open"] - 1).abs() < OPEN_SNAPSHOT
    by_year = {
        str(year): round(float(near[ok.index.year == year].mean()), 3)
        for year in sorted(set(ok.index.year))
    }
    bars = []
    for day in EVENTS:
        start = date.fromisoformat(day)
        window = ok[ok.index.date >= start].head(3)
        bars += [
            [i.date().isoformat(), *(round(float(r[k]), 5) for k in ("Open", "High", "Low", "Close"))]
            for i, r in window.iterrows()
        ]
    return {
        "close_near_open_share": round(float(near.mean()), 3),
        "close_near_open_by_year": by_year,
        "event_bars": bars,
        "sessions_2008_08": [i.date().isoformat() for i in ok.index if i.year == 2008 and i.month == 8],
    }


def fetch() -> dict[str, Any]:
    import yfinance as yf

    pairs: dict[str, Any] = {}
    for pair, symbol in PAIRS.items():
        ticker = yf.Ticker(symbol)
        started = time.perf_counter()
        daily = ticker.history(period="max", interval="1d", auto_adjust=True)
        seconds = time.perf_counter() - started
        raw = ticker.history(period="max", interval="1d", auto_adjust=False)
        monthly = ticker.history(period="max", interval="1mo", auto_adjust=True)
        if daily.empty or raw.empty or monthly.empty:
            raise ValueError(f"{symbol} : réponse vide")
        rows = [(i.date(), float(c)) for i, c in daily["Close"].items() if c == c and c > 0]
        raw_close = {i.date(): float(c) for i, c in raw["Close"].items() if c == c}
        gaps = [abs(c / raw_close[d] - 1) for d, c in rows if d in raw_close and raw_close[d] > 0]
        closes = [(i.date().isoformat()[:7], float(c)) for i, c in monthly["Close"].items() if c == c]
        pairs[pair] = {
            "symbol": symbol,
            "first": rows[0][0].isoformat(),
            "last": rows[-1][0].isoformat(),
            "sessions": len(rows),
            "non_positive_or_nan": int(len(daily) - len(rows)),
            "weekend_sessions": [d.isoformat() for d, _ in rows if d.weekday() >= 5],
            "read_seconds": round(seconds, 2),
            "c0_compared": len(gaps),
            "c0_differ": sum(g > 1e-9 for g in gaps),
            "c0_worst": max(gaps) if gaps else None,
            "stale_runs": stale_runs(rows),
            "jumps": jumps(rows),
            "directions": both_directions(rows),
            "sizes": payload_sizes(symbol, rows),
            "diagnostic": diagnostic(daily),
            "month_ends": month_ends(rows),
            "yahoo_monthly_returns": [
                [b[0], round((b[1] / a[1] - 1) * 100, 6)] for a, b in zip(closes, closes[1:])
            ],
        }
        time.sleep(1.0)
    return {"read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "pairs": pairs}


def report(frozen: dict[str, Any]) -> list[str]:
    lines = [f"lu le {frozen['read_at']}"]
    seasonal, heaviest, round_trips, wide = [], ("", 0), [], []
    for pair, e in frozen["pairs"].items():
        returns = monthly_returns(e["month_ends"])
        yahoo = dict(map(tuple, e["yahoo_monthly_returns"]))
        gaps = sorted(((abs(r - yahoo[m]), m) for m, r in returns if m in yahoo), reverse=True)
        close = sum(1 for g, _ in gaps if g <= 0.01) / len(gaps) if gaps else 0.0
        first, last = returns[0][0], returns[-1][0]
        present = {m for m, _ in returns}
        missing = [
            f"{y:04d}-{m:02d}"
            for k in range(int(first[:4]) * 12 + int(first[5:]) - 1, int(last[:4]) * 12 + int(last[5:]))
            for y, m in [(k // 12, k % 12 + 1)]
            if f"{y:04d}-{m:02d}" not in present
        ]
        values = np.array([r for _, r in returns])
        months = np.array([int(m[5:]) for m, _ in returns])
        rng = np.random.default_rng(SEED)
        spread = seasonal_spread(values, months)
        p = (1 + sum(
            seasonal_spread(rng.permutation(values), months) >= spread for _ in range(DRAWS)
        )) / (DRAWS + 1)
        seasonal.append((pair, p))
        sizes = e["sizes"]
        if sizes["two_directions_weekly"] > heaviest[1]:
            heaviest = (pair, sizes["two_directions_weekly"])
        weekend = len(e["weekend_sessions"])
        trips = [j for j in e["jumps"] if j[3]]
        round_trips += [(pair, j) for j in trips]
        d = e["directions"]
        if d["gap_pts"] > DIRECTION_GAP_PTS:
            wide.append(pair)
        lines.append(
            f"{pair}: {e['first']} -> {e['last']}, {e['sessions']} seances, lecture {e['read_seconds']} s ; "
            f"C0 {e['c0_differ']} ecarts sur {e['c0_compared']} ; "
            f"C1 {close:.2%} a 0,01 pt" + (f", pire {gaps[0][0]:.4f} ({gaps[0][1]})" if gaps else "")
            + f" ; C2 {len(returns)} mois de {first} a {last}, manquants {len(missing)} {missing[:6]}, "
            f"week-end {weekend} ({weekend / e['sessions']:.2%}) {e['weekend_sessions'][:4]} ; "
            f"C3 figees {e['stale_runs']} sauts {e['jumps']} ; "
            f"C4 cours {d['quoted']['max_drawdown_pct']} ({d['quoted']['peak_date']}->{d['quoted']['trough_date']}), "
            f"inverse {d['inverse']['max_drawdown_pct']} ({d['inverse']['peak_date']}->{d['inverse']['trough_date']}), "
            f"ecart {d['gap_pts']} pt ; C5 p={p:.3f} ; "
            f"C6 {sizes['one_direction_weekly']} o (un sens), {sizes['two_directions_weekly']} o (deux sens), "
            f"{sizes['two_directions_monthly']} o (deux sens, baisses au mois)"
        )
    for pair, e in frozen["pairs"].items():
        g = e["diagnostic"]
        lines.append(
            f"diag {pair}: cloture a <0,05 % de l'ouverture sur {g['close_near_open_share']:.1%} des seances, "
            f"par an {g['close_near_open_by_year']} ; aout 2008 {g['sessions_2008_08']} ; "
            f"chocs (date, O, H, B, C) {g['event_bars']}"
        )
    under = [s for s, p in seasonal if p < 0.05]
    lines.append(f"C3: {len(round_trips)} aller(s)-retour(s) : {round_trips}")
    lines.append(f"C4: {len(wide)} paire(s) sur {len(seasonal)} au-dela de {DIRECTION_GAP_PTS} pt : {', '.join(wide) or '-'}")
    lines.append(f"C5: {len(under)} paire(s) sur {len(seasonal)} sous 5 % : {', '.join(under) or '-'}")
    lines.append(f"C6 detail {heaviest[0]} : {frozen['pairs'][heaviest[0]]['sizes']['blocks']}")
    lines.append(
        f"C6: lecture la plus longue {max(e['read_seconds'] for e in frozen['pairs'].values())} s ; "
        f"plus lourd {heaviest[0]} {heaviest[1]} o deux sens (plafond {SIZE_LIMIT})"
    )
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
