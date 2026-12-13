"""Phase 0 — R79 : ce que la vue détaillée d'un secteur peut servir.

Protocole : `docs/phase0/detail-secteur.md`, écrit avant toute lecture (C1 à C5).

    python -m scripts.measure_detail_secteur --fetch   # relit Yahoo
    python -m scripts.measure_detail_secteur           # rejoue le gel

Le gel `docs/phase0/detail-secteur-gel.json` porte, par ETF, la dernière clôture
ajustée de chaque mois et les rendements des bougies `1mo` de Yahoo. Le calcul
est écrit ici sans importer l'application : le test du module s'y compare.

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

ROOT = Path(__file__).resolve().parents[1]
FROZEN = ROOT / "docs" / "phase0" / "detail-secteur-gel.json"
ETFS = ("XLB", "XLC", "XLE", "XLF", "XLI", "XLK", "XLP", "XLRE", "XLU", "XLV", "XLY")
DRAWS = 2_000
SEED = 79


def month_ends(rows: list[tuple[date, float]]) -> list[list[Any]]:
    """[séance, clôture] de la dernière séance de chaque mois ENTIER (C2)."""
    out: list[list[Any]] = []
    for (day, close), (following, _) in zip(rows, rows[1:]):
        if (day.year, day.month) != (following.year, following.month):
            out.append([day.isoformat(), close])
    return out


def monthly_returns(ends: list[list[Any]]) -> list[tuple[str, float]]:
    """(mois, rendement en %) entre fins de mois consécutives."""
    return [(b[0][:7], (b[1] / a[1] - 1) * 100) for a, b in zip(ends, ends[1:])]


def moments(values: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Asymétrie et aplatissement en excès, sur le dernier axe."""
    centred = values - values.mean(axis=-1, keepdims=True)
    m2 = (centred**2).mean(axis=-1)
    return (
        (centred**3).mean(axis=-1) / m2**1.5,
        (centred**4).mean(axis=-1) / m2**2 - 3,
    )


def seasonal_spread(values: np.ndarray, months: np.ndarray) -> float:
    return float(np.var([values[months == m].mean() for m in range(1, 13)]))


def fetch() -> dict[str, Any]:
    import yfinance as yf

    etfs: dict[str, Any] = {}
    for symbol in ETFS:
        started = time.perf_counter()
        daily = yf.Ticker(symbol).history(period="max", interval="1d", auto_adjust=True)
        seconds = time.perf_counter() - started
        monthly = yf.Ticker(symbol).history(period="max", interval="1mo", auto_adjust=True)
        if daily.empty or monthly.empty:
            raise ValueError(f"{symbol} : réponse vide")
        rows = [(i.date(), float(c)) for i, c in daily["Close"].items() if c == c]
        closes = [(i.date().isoformat()[:7], float(c)) for i, c in monthly["Close"].items() if c == c]
        etfs[symbol] = {
            "first": rows[0][0].isoformat(),
            "last": rows[-1][0].isoformat(),
            "sessions": len(rows),
            "read_seconds": round(seconds, 2),
            "month_ends": month_ends(rows),
            "yahoo_monthly_returns": [
                [b[0], round((b[1] / a[1] - 1) * 100, 6)] for a, b in zip(closes, closes[1:])
            ],
        }
        time.sleep(1.0)
    return {"read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "etfs": etfs}


def report(frozen: dict[str, Any]) -> list[str]:
    lines = [f"lu le {frozen['read_at']}"]
    skew_errors, kurtosis_errors, seasonal = [], [], []
    for symbol, e in frozen["etfs"].items():
        returns = monthly_returns(e["month_ends"])
        yahoo = dict(map(tuple, e["yahoo_monthly_returns"]))
        gaps = sorted(
            ((abs(r - yahoo[m]), m) for m, r in returns if m in yahoo), reverse=True
        )
        close = sum(1 for g, _ in gaps if g <= 0.01) / len(gaps)
        first, last = returns[0][0], returns[-1][0]
        expected = (int(last[:4]) - int(first[:4])) * 12 + int(last[5:]) - int(first[5:]) + 1
        values = np.array([r for _, r in returns])
        months = np.array([int(m[5:]) for m, _ in returns])
        rng = np.random.default_rng(SEED)
        skews, kurts = moments(rng.choice(values, size=(DRAWS, len(values))))
        skew, kurt = moments(values)
        spread = seasonal_spread(values, months)
        p = (1 + sum(
            seasonal_spread(rng.permutation(values), months) >= spread for _ in range(DRAWS)
        )) / (DRAWS + 1)
        skew_errors.append(float(skews.std()))
        kurtosis_errors.append(float(kurts.std()))
        seasonal.append((symbol, p))
        lines.append(
            f"{symbol}: {e['first']} -> {e['last']}, lecture {e['read_seconds']} s ; "
            f"{len(returns)} mois de {first} a {last}, manquants {expected - len(returns)} ; "
            f"C1 {close:.2%} a 0,01 pt, pire {gaps[0][0]:.4f} ({gaps[0][1]}) ; "
            f"asymetrie {skew:.2f} +- {skews.std():.2f}, aplatissement {kurt:.2f} +- {kurts.std():.2f} ; "
            f"saisonnalite p={p:.3f}"
        )
    lines.append(f"C3: pire erreur asymetrie {max(skew_errors):.2f} (<= 0,5), "
                 f"aplatissement {max(kurtosis_errors):.2f} (<= 1,0)")
    under = [s for s, p in seasonal if p < 0.05]
    lines.append(f"C4: {len(under)} ETF sur {len(seasonal)} sous 5 % : {', '.join(under) or '-'}")
    lines.append(f"C5: lecture la plus longue {max(e['read_seconds'] for e in frozen['etfs'].values())} s")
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
