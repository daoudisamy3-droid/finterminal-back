"""Phase 0 — lot 6, backtest : le moteur `bt` et le test SPA d'`arch`.

La cellule du lot dit une ligne — « moteur bt (MIT) et test SPA d'arch (le
meilleur backtest bat-il vraiment le benchmark ?) » — et la Phase 0 commune
(`docs/phase0/equipe-fonds.md`) n'y a rien mesuré. Quatre questions :

1. `deps`   — ce que `pip install bt` ajoute À NOS ÉPINGLES. Installation À
              BLANC (`--dry-run --report`) dans l'environnement courant, qui
              doit porter `requirements.txt` : seuls les paquets absents ou
              déplacés sont listés. Demande le réseau vers PyPI.
2. `bt`     — `bt` tourne-t-il sous pandas 3 / numpy 2, et rend-il le même
              chiffre qu'un calcul direct ? Sur des prix RÉELS, figés dans
              `docs/phase0/backtest-isdw-1y.json` (ISDW.L, la référence du
              livre fictif, lue sur le MCP le 2026-11-09). Sautée, et le dit,
              quand `bt` n'est pas importable : on ne l'installe pas pour
              mesurer, on pointe `PYTHONPATH` sur un dossier à part.
3. `spa`    — le SPA de Hansen (`arch.bootstrap.SPA`), déjà en production via
              `arch==8.0.0` : sa signature, et un passage sur la même série
              (ISDW.L contre la trésorerie à rendement nul), graine fixe.
4. `inputs` — la matière à backtester : le journal du livre fictif, lu sur
              l'API de PRODUCTION (`/api/v1/fund/proposals`). Demande
              `FINTERMINAL_API_BASE` ; sautée, et le dit, sinon.

Sous-mesures positionnelles : `python -m scripts.measure_backtest spa bt`.
Sans argument, les quatre.

NE PAS LANCER `pytest` DANS UN SHELL QUI PORTE `FINTERMINAL_API_KEY`.
"""

from __future__ import annotations

import importlib.metadata as md
import json
import os
import subprocess
import sys
import tempfile
import time
import warnings
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import pandas as pd
from scripts._acces_api import en_tete_proprietaire

ROOT = Path(__file__).resolve().parents[1]
PRICES = ROOT / "docs" / "phase0" / "backtest-isdw-1y.json"
TIMEOUT = 30.0
SEED = 20261109


def _prices() -> pd.Series:
    raw = json.loads(PRICES.read_text(encoding="utf-8"))
    s = pd.Series({pd.Timestamp(d): c for d, c in raw["rows"]}, name=raw["symbol"])
    return s.sort_index()


def measure_deps() -> dict[str, Any]:
    with tempfile.TemporaryDirectory() as tmp:
        report = Path(tmp) / "report.json"
        proc = subprocess.run(
            [sys.executable, "-m", "pip", "install", "--dry-run", "-q",
             "--report", str(report), "bt"],
            capture_output=True, text=True, timeout=600,
        )
        if proc.returncode != 0:
            return {"error": proc.stderr.strip().splitlines()[-1:]}
        installs = json.loads(report.read_text())["install"]
    rows = []
    for item in installs:
        meta = item["metadata"]
        try:
            current = md.version(meta["name"])
        except md.PackageNotFoundError:
            current = None
        rows.append({
            "name": meta["name"],
            "version": meta["version"],
            "already_installed": current,
            "license": meta.get("license_expression") or (meta.get("license") or "")[:40] or None,
        })
    return {
        "packages_added": sum(r["already_installed"] is None for r in rows),
        "pins_moved": [r for r in rows if r["already_installed"] is not None],
        "packages": rows,
    }


def measure_bt() -> dict[str, Any]:
    try:
        t0 = time.perf_counter()
        import bt  # noqa: PLC0415 — absent de requirements.txt, c'est la question
        import_s = time.perf_counter() - t0
    except ImportError as exc:
        return {"skipped": f"bt non importable ({exc})"}
    prices = _prices().to_frame()
    strategy = bt.Strategy("buy_and_hold", [
        bt.algos.RunOnce(), bt.algos.SelectAll(),
        bt.algos.WeighEqually(), bt.algos.Rebalance(),
    ])
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        result = bt.run(bt.Backtest(strategy, prices, initial_capital=1_000_000))
    served = float(result.stats.loc["total_return", "buy_and_hold"])
    direct = float(prices.iloc[-1, 0] / prices.iloc[0, 0] - 1)
    return {
        "bt": bt.__version__,
        "pandas": pd.__version__,
        "numpy": np.__version__,
        "import_seconds": round(import_s, 2),
        "warnings": sorted({f"{w.category.__name__}: {str(w.message)[:80]}" for w in caught}),
        "sessions": len(prices),
        "total_return_bt": round(served, 6),
        "total_return_direct": round(direct, 6),
        "gap_points": round((served - direct) * 100, 4),
    }


def measure_spa() -> dict[str, Any]:
    import inspect  # noqa: PLC0415

    import arch  # noqa: PLC0415
    from arch.bootstrap import SPA  # noqa: PLC0415

    returns = _prices().pct_change().dropna()
    # Pertes = rendements opposés. La référence est la trésorerie à rendement
    # nul : la question est « tenir ISDW.L a-t-il battu ne rien faire ».
    benchmark = pd.Series(0.0, index=returns.index)
    spa = SPA(benchmark, -returns, reps=1000, seed=SEED)
    spa.compute()
    return {
        "arch": arch.__version__,
        "signature": str(inspect.signature(SPA.__init__)),
        "observations": len(returns),
        "models": 1,
        "mean_daily_return_pct": round(float(returns.mean()) * 100, 4),
        "pvalues": {k: round(float(v), 4) for k, v in spa.pvalues.items()},
    }


def measure_inputs() -> dict[str, Any]:
    base = os.environ.get("FINTERMINAL_API_BASE", "").rstrip("/")
    if not base:
        return {"skipped": "FINTERMINAL_API_BASE absente"}
    headers = {}
    if key := os.environ.get("FINTERMINAL_API_KEY"):
        headers["X-FinTerminal-Key"] = key
    headers.update(en_tete_proprietaire())
    r = httpx.get(f"{base}/api/v1/fund/proposals", params={"limit": 1},
                  headers=headers, timeout=TIMEOUT)
    r.raise_for_status()
    return {"rows_available": r.json()["data"]["window"]["rows_available"]}


MEASURES = {"deps": measure_deps, "bt": measure_bt, "spa": measure_spa, "inputs": measure_inputs}


def main(argv: list[str]) -> None:
    names = argv or list(MEASURES)
    out = {name: MEASURES[name]() for name in names}
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main(sys.argv[1:])
