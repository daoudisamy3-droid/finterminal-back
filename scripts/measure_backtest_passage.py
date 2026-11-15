"""Lot 6b-2 — le passage unique du backtest : la famille rejouée sur 28 ans.

La famille, l'univers et les règles sont fixés dans
`docs/phase0/backtest-famille.md` (commit `dcd7258`, AVANT toute lecture de
rendement) ; le moteur est `app/services/backtest_family.py` (lot 6b-1). Ce
script ne décide rien : il lit les séries, rejoue, et écrit le résultat.

Deux sous-mesures, la première longue et figée, la seconde rejouable vite :

1. `signal`  — rejoue `cron-regime` à chaque vendredi de la fenêtre :
               `stress_signal_as_of` réajuste `stress_regime` sur le seul `NFCI`
               publié à cette date. ~1 450 ajustements de ~1,5 s, en processus
               parallèles. Figé dans `docs/phase0/backtest-passage-signal.json`.
2. `passage` — lit les neuf clôtures quotidiennes (`YFinanceService`, le routeur
               du dépôt, série ajustée des dividendes) et `DGS3MO`, relit le
               signal figé, rejoue `run_family`, écrit
               `docs/phase0/backtest-passage.json`.

**Le délai de publication de `NFCI` se cite** (`docs/sources/chicagofed-nfci-
calendrier-2026-11-15.md`) : mis à jour « at 8:30 a.m. ET on Wednesday », pour
la période « through the previous Friday », et le JEUDI quand un férié tombe le
mercredi ou avant dans la semaine. Une observation datée du vendredi F est donc
publiée au plus tard à F + 6 jours : `NFCI_PUBLICATION_LAG_DAYS = 6`, le pire
cas cité. Au vendredi de décision D, la dernière observation lue est celle de
D − 7, et jamais celle de D.

**FRED sans clé.** Le poste n'a pas `FRED_API_KEY` (et un réveil ne lit pas
`.env`) : `NFCI` et `DGS3MO` sont lus sur `fredgraph.csv`, l'export public de
la même base. Recoupé le 2026-11-15 sur `NFCI` : les 2 000 points servis par le
MCP `macro_us_series` (client FRED du dépôt, 1988-07-15 → 2026-11-06) sont
identiques au CSV, écart maximal 0.

Usage : `python -m scripts.measure_backtest_passage [signal|passage]` (sans
argument, les deux dans l'ordre).
"""

from __future__ import annotations

import asyncio
import csv
import hashlib
import io
import json
import math
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.services.backtest_family import (  # noqa: E402
    fridays,
    run_family,
    stress_signal_as_of,
)

SIGNAL_FILE = ROOT / "docs" / "phase0" / "backtest-passage-signal.json"
RESULT_FILE = ROOT / "docs" / "phase0" / "backtest-passage.json"
UNIVERSE_FILE = ROOT / "docs" / "phase0" / "backtest-famille-univers.json"

#: L'univers fixé en Phase 0 §2, relu dans le fichier figé et vérifié égal.
SYMBOLS = ("XLB", "XLE", "XLF", "XLI", "XLK", "XLP", "XLU", "XLV", "XLY")
FRED_CSV = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={}"
STRESS_SERIES = "NFCI"
CASH_SERIES = "DGS3MO"

#: Mercredi 8:30 ET pour la semaine close le vendredi, jeudi si un férié tombe
#: le mercredi ou avant : F + 6 au pire (source citée en tête de module).
NFCI_PUBLICATION_LAG_DAYS = 6

#: Ajustements par tâche envoyée au pool : assez gros pour amortir le pickle
#: de la série, assez petit pour équilibrer les cœurs.
CHUNK = 24


def _out(text: str) -> None:
    # ASCII seul sur la sortie standard : la console du poste est en cp1252.
    sys.stdout.write(text.encode("ascii", "replace").decode() + "\n")
    sys.stdout.flush()


def fetch_fred_csv(series_id: str) -> tuple[list[tuple[str, float]], str]:
    """Observations `(AAAA-MM-JJ, valeur)` et l'empreinte SHA-256 du CSV.

    `curl_cffi` et non `urllib` : FRED laisse pendre une poignée de main
    Python nue (mesuré : délai dépassé à 60 s, quand `curl` répond en 1 s).
    Une valeur « . » est une absence publiée : elle est sautée, jamais
    remplacée.
    """
    from curl_cffi import requests as cr

    resp = cr.get(FRED_CSV.format(series_id), impersonate="chrome124", timeout=60)
    resp.raise_for_status()
    raw = resp.content
    rows = list(csv.reader(io.StringIO(raw.decode("utf-8"))))
    if not rows or rows[0][-1] != series_id:
        raise RuntimeError(f"{series_id} : en-tête inattendu {rows[:1]}")
    out = [(r[0], float(r[1])) for r in rows[1:] if r[1] not in ("", ".")]
    if not out:
        raise RuntimeError(f"{series_id} : aucune observation")
    return out, hashlib.sha256(raw).hexdigest()


async def _fetch_closes() -> dict[str, list[dict[str, Any]]]:
    from app.cache import Cache
    from app.services.yfinance_service import YFinanceService

    svc = YFinanceService(cache=Cache())
    try:
        return {s: await svc.get_history(s, "max", "1d") for s in SYMBOLS}
    finally:
        await svc.close()


def read_closes(today: date) -> tuple[dict[str, dict[date, float]], dict[str, Any]]:
    """Clôtures ajustées par fonds, sans la séance du jour (peut-être en cours)."""
    raw = asyncio.run(_fetch_closes())
    closes: dict[str, dict[date, float]] = {}
    per_fund: dict[str, Any] = {}
    for sym, recs in raw.items():
        series: dict[date, float] = {}
        for r in recs:
            d = date.fromisoformat(str(r["Date"])[:10])
            c = r.get("Close")
            if d < today and isinstance(c, (int, float)) and math.isfinite(c) and c > 0:
                series[d] = float(c)
        closes[sym] = series
        per_fund[sym] = {
            "first_session": min(series).isoformat(),
            "last_session": max(series).isoformat(),
            "sessions": len(series),
            "rows_without_close": len(recs) - len(series),
        }
    return closes, per_fund


def _signal_chunk(args: tuple[list[tuple[str, float]], list[str], int]) -> dict[str, Any]:
    rows, decisions, lag = args
    res = stress_signal_as_of(rows, [date.fromisoformat(d) for d in decisions], lag)
    return {d.isoformat(): v for d, v in res.items()}


def measure_signal() -> dict[str, Any]:
    nfci, nfci_sha = fetch_fred_csv(STRESS_SERIES)
    universe = json.loads(UNIVERSE_FILE.read_text(encoding="utf-8"))
    assert tuple(r["symbol"] for r in universe["rows"]) == SYMBOLS, "univers figé différent"
    first_month = max(r["first_month"] for r in universe["rows"])
    # Tous les vendredis depuis le premier jour du premier mois commun : le
    # moteur ne lira que ceux de sa fenêtre, et un vendredi de trop ne coûte
    # qu'un ajustement.
    first = date.fromisoformat(first_month[:7] + "-01")
    last = datetime.now(timezone.utc).date()
    decisions = [d.isoformat() for d in fridays(first, last)]
    chunks = [decisions[i:i + CHUNK] for i in range(0, len(decisions), CHUNK)]
    t0 = time.perf_counter()
    signals: dict[str, Any] = {}
    with ProcessPoolExecutor() as pool:
        for part in pool.map(_signal_chunk,
                             [(nfci, c, NFCI_PUBLICATION_LAG_DAYS) for c in chunks]):
            signals.update(part)
    elapsed = time.perf_counter() - t0
    out = {
        "measured_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "series": STRESS_SERIES,
        "source": FRED_CSV.format(STRESS_SERIES),
        "source_sha256": nfci_sha,
        "observations": len(nfci),
        "first_observation": nfci[0][0],
        "last_observation": nfci[-1][0],
        "publication_lag_days": NFCI_PUBLICATION_LAG_DAYS,
        "publication_source": "docs/sources/chicagofed-nfci-calendrier-2026-11-15.md",
        "decisions": len(decisions),
        "stressed": sum(1 for v in signals.values() if v is True),
        "calm": sum(1 for v in signals.values() if v is False),
        "null": sum(1 for v in signals.values() if v is None),
        "workers": os.cpu_count(),
        "elapsed_seconds": round(elapsed, 1),
        "signals": {d: signals[d] for d in sorted(signals)},
    }
    SIGNAL_FILE.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n",
                           encoding="utf-8")
    return {k: v for k, v in out.items() if k != "signals"}


def measure_passage() -> dict[str, Any]:
    frozen = json.loads(SIGNAL_FILE.read_text(encoding="utf-8"))
    if frozen["publication_lag_days"] != NFCI_PUBLICATION_LAG_DAYS:
        raise RuntimeError("signal figé sous un autre délai de publication")
    signals = {date.fromisoformat(d): v for d, v in frozen["signals"].items()}
    today = datetime.now(timezone.utc).date()
    closes, per_fund = read_closes(today)
    rate, rate_sha = fetch_fred_csv(CASH_SERIES)
    rate_pct = {date.fromisoformat(d): v for d, v in rate}

    t0 = time.perf_counter()
    res = run_family(closes, rate_pct, signals)
    elapsed = time.perf_counter() - t0

    returns = res.pop("returns")
    dates = res.pop("dates")
    fingerprint = hashlib.sha256(
        json.dumps({m: [round(x, 12) for x in r] for m, r in returns.items()},
                   sort_keys=True).encode()
    ).hexdigest()
    out = {
        "measured_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "inputs": {
            "closes": {"router": "YFinanceService.get_history(symbol, 'max', '1d')",
                       "adjustment": "auto_adjust (dividendes reinvestis)",
                       "funds": per_fund},
            "cash": {"series": CASH_SERIES, "source": FRED_CSV.format(CASH_SERIES),
                     "source_sha256": rate_sha, "observations": len(rate),
                     "first_observation": rate[0][0], "last_observation": rate[-1][0]},
            "signal": {k: v for k, v in frozen.items() if k != "signals"},
        },
        "engine_seconds": round(elapsed, 1),
        "returns_sha256": fingerprint,
        "evaluated_sessions": len(dates),
        **res,
    }
    RESULT_FILE.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n",
                           encoding="utf-8")
    return out


MEASURES = {"signal": measure_signal, "passage": measure_passage}


def main(argv: list[str]) -> None:
    for name in argv or list(MEASURES):
        _out(json.dumps({name: MEASURES[name]()}, ensure_ascii=True, indent=1))


if __name__ == "__main__":
    main(sys.argv[1:])
