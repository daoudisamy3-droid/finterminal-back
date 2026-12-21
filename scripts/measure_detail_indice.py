"""Phase 0 — R89-1 : ce que la vue détaillée d'un indice boursier peut servir.

Protocole : `docs/phase0/detail-indice.md`, écrit avant toute lecture (C0 à C5).

    python -m scripts.measure_detail_indice --fetch   # relit Yahoo
    python -m scripts.measure_detail_indice           # rejoue le gel

Le gel `docs/phase0/detail-indice-gel.json` porte, par indice, la dernière
clôture de chaque mois, les rendements des bougies `1mo` de Yahoo, et ce qui ne
se rejoue pas sans la série quotidienne entière (trop lourde à commiter) : C0,
les séries figées et les sauts de C3, les tailles de C5.

C5 applique le module de R79 TEL QUEL (`app.services.sector_detail.build`) :
c'est la taille de ce gabarit qu'on veut connaître avant de le porter.

Codes : 0 mesure faite, 3 gel absent ou source muette (rien d'écrit).
"""

from __future__ import annotations

import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np

from scripts.measure_detail_secteur import month_ends, monthly_returns, seasonal_spread

ROOT = Path(__file__).resolve().parents[1]
FROZEN = ROOT / "docs" / "phase0" / "detail-indice-gel.json"
#: `YAHOO_INDICES` sans `^VIX` (écarté d'avance, protocole).
INDICES = (
    "^GSPC", "^IXIC", "^DJI", "^RUT", "^FCHI", "^GDAXI", "^FTSE",
    "^STOXX50E", "^N225", "^HSI", "^KS11", "^AXJO",
)
DRAWS = 2_000
SEED = 89
STALE_RUN = 10
JUMP_PCT = 25.0
SIZE_LIMIT = 102_400


def stale_runs(rows: list[tuple[Any, float]]) -> list[list[Any]]:
    """[début, fin, longueur] de chaque suite d'au moins STALE_RUN clôtures égales."""
    runs, start = [], 0
    for i in range(1, len(rows) + 1):
        if i == len(rows) or rows[i][1] != rows[start][1]:
            if i - start >= STALE_RUN:
                runs.append([rows[start][0].isoformat(), rows[i - 1][0].isoformat(), i - start])
            start = i
    return runs


def jumps(rows: list[tuple[Any, float]]) -> list[list[Any]]:
    """[séance, variation en %] au-delà de JUMP_PCT en valeur absolue."""
    return [
        [b[0].isoformat(), round((b[1] / a[1] - 1) * 100, 2)]
        for a, b in zip(rows, rows[1:])
        if abs(b[1] / a[1] - 1) * 100 > JUMP_PCT
    ]


def payload_sizes(symbol: str, rows: list[tuple[Any, float]]) -> dict[str, int]:
    """Octets du bloc servi par le gabarit de R79, semaine puis mois pour les baisses."""
    from app.services import sector_detail

    sector_detail.PANEL = {**sector_detail.PANEL, symbol: symbol}
    bars = [{"date": d.isoformat(), "close": c} for d, c in rows]
    data = sector_detail.build(symbol, bars, None, None)
    weekly = len(json.dumps({"source": "yfinance", "data": data}, separators=(",", ":")))
    points = data["drawdown"]["underwater"]["points"]
    by_month: dict[str, list[Any]] = {}
    for day, value in points:
        if day[:7] not in by_month or value < by_month[day[:7]][1]:
            by_month[day[:7]] = [day, value]
    data["drawdown"]["underwater"]["points"] = list(by_month.values())
    monthly = len(json.dumps({"source": "yfinance", "data": data}, separators=(",", ":")))
    # Décrit, ne tranche rien : où pèse la réponse (baisses déjà au mois).
    blocks = {
        key: len(json.dumps(value, separators=(",", ":")))
        for key, value in data.items()
        if isinstance(value, dict)
    }
    return {"weekly_underwater": weekly, "monthly_underwater": monthly, "blocks": blocks}


def fetch() -> dict[str, Any]:
    import yfinance as yf

    indices: dict[str, Any] = {}
    for symbol in INDICES:
        ticker = yf.Ticker(symbol)
        started = time.perf_counter()
        daily = ticker.history(period="max", interval="1d", auto_adjust=True)
        seconds = time.perf_counter() - started
        raw = ticker.history(period="max", interval="1d", auto_adjust=False)
        monthly = ticker.history(period="max", interval="1mo", auto_adjust=True)
        if daily.empty or raw.empty or monthly.empty:
            raise ValueError(f"{symbol} : réponse vide")
        rows = [(i.date(), float(c)) for i, c in daily["Close"].items() if c == c]
        raw_close = {i.date(): float(c) for i, c in raw["Close"].items() if c == c}
        adjusted_gaps = [
            abs(c / raw_close[d] - 1) for d, c in rows if d in raw_close and raw_close[d] > 0
        ]
        closes = [(i.date().isoformat()[:7], float(c)) for i, c in monthly["Close"].items() if c == c]
        indices[symbol] = {
            "first": rows[0][0].isoformat(),
            "last": rows[-1][0].isoformat(),
            "sessions": len(rows),
            "read_seconds": round(seconds, 2),
            "c0_compared": len(adjusted_gaps),
            "c0_differ": sum(g > 1e-9 for g in adjusted_gaps),
            "c0_worst": max(adjusted_gaps) if adjusted_gaps else None,
            "stale_runs": stale_runs(rows),
            "jumps": jumps(rows),
            "sizes": payload_sizes(symbol, rows),
            "month_ends": month_ends(rows),
            "yahoo_monthly_returns": [
                [b[0], round((b[1] / a[1] - 1) * 100, 6)] for a, b in zip(closes, closes[1:])
            ],
        }
        time.sleep(1.0)
    return {"read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "indices": indices}


def report(frozen: dict[str, Any]) -> list[str]:
    lines = [f"lu le {frozen['read_at']}"]
    seasonal, heaviest = [], ("", 0, 0)
    for symbol, e in frozen["indices"].items():
        returns = monthly_returns(e["month_ends"])
        yahoo = dict(map(tuple, e["yahoo_monthly_returns"]))
        gaps = sorted(((abs(r - yahoo[m]), m) for m, r in returns if m in yahoo), reverse=True)
        close = sum(1 for g, _ in gaps if g <= 0.01) / len(gaps) if gaps else 0.0
        first, last = returns[0][0], returns[-1][0]
        expected = (int(last[:4]) - int(first[:4])) * 12 + int(last[5:]) - int(first[5:]) + 1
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
        seasonal.append((symbol, p))
        sizes = e["sizes"]
        if sizes["weekly_underwater"] > heaviest[1]:
            heaviest = (symbol, sizes["weekly_underwater"], sizes["monthly_underwater"])
        lines.append(
            f"{symbol}: {e['first']} -> {e['last']}, {e['sessions']} seances, lecture {e['read_seconds']} s ; "
            f"C0 {e['c0_differ']} ecarts sur {e['c0_compared']} (pire {e['c0_worst']}) ; "
            f"C1 {close:.2%} a 0,01 pt" + (f", pire {gaps[0][0]:.4f} ({gaps[0][1]})" if gaps else "")
            + f" ; C2 {len(returns)} mois de {first} a {last}, manquants {expected - len(returns)} "
            f"{missing[:6]} ; C3 figees {e['stale_runs']} sauts {e['jumps']} ; "
            f"C4 p={p:.3f} ; C5 {sizes['weekly_underwater']} o (semaine), "
            f"{sizes['monthly_underwater']} o (mois)"
        )
    under = [s for s, p in seasonal if p < 0.05]
    lines.append(f"C4: {len(under)} indice(s) sur {len(seasonal)} sous 5 % : {', '.join(under) or '-'}")
    lines.append(f"C5 detail {heaviest[0]} (baisses au mois) : {frozen['indices'][heaviest[0]]['sizes'].get('blocks')}")
    lines.append(
        f"C5: lecture la plus longue {max(e['read_seconds'] for e in frozen['indices'].values())} s ; "
        f"plus lourd {heaviest[0]} {heaviest[1]} o semaine, {heaviest[2]} o mois (plafond {SIZE_LIMIT})"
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
