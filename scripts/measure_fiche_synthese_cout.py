"""R31-1 — coût à froid de la fiche synthèse, relevé avant la fusion.

Protocole (`docs/phase0/fiche-synthese.md` §7, écrit avant le premier passage) :
l'application tourne DANS ce processus (`TestClient`), sans Redis — donc
chaque lecture est froide, par construction — et `GET /tear-sheet` est appelé
une fois par titre du panel de la Phase 0. Critère fixé d'avance, celui du lot
10c-1b : **froid ≤ 10 s par titre**. Sont relevés : la durée, le statut, les
outils muets et le nombre de concepts servis.

Le poste n'a ni clé FMP ni contact SEC : profil, ratios et objectif de cours y
passent par yfinance, `/quality` sort comme la route le décide sans SEC. Ce
n'est donc PAS la production : c'est la composition réelle (transport ASGI
imbriqué compris) sur la chaîne de repli, ce qui borne le coût de
l'enchaînement, pas celui de chaque source de production.

    python -m scripts.measure_fiche_synthese_cout [--json <f>]

Réseau requis (yfinance) ; sort en 3 sans rien écrire si aucun titre ne
répond 200.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "phase0" / "fiche-synthese-cout.json"
PANEL = ("RIO", "AIXA.DE", "EOG", "NVO", "CRWD", "TTAN")
COLD_MAX_SECONDS = 10.0


def measure() -> dict[str, Any]:
    from fastapi.testclient import TestClient

    from app.main import app

    rows: dict[str, Any] = {}
    with TestClient(app) as client:
        for symbol in PANEL:
            t0 = time.perf_counter()
            r = client.get(f"/api/v1/ticker/{symbol}/tear-sheet")
            elapsed = time.perf_counter() - t0
            row: dict[str, Any] = {"status": r.status_code, "seconds": round(elapsed, 2)}
            if r.status_code == 200:
                data = r.json()["data"]
                row["served"] = data["coverage"]["served"]
                row["tools_unavailable"] = data["tools_unavailable"]
                row["sources"] = {t: v["source"] for t, v in data["tools"].items()}
                row["bytes"] = len(r.content)
            rows[symbol] = row
    answered = [v for v in rows.values() if v["status"] == 200]
    worst = max((v["seconds"] for v in answered), default=None)
    return {
        "measured_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "where": "poste local, TestClient, sans Redis ni FMP ni SEC",
        "criterion_cold_max_seconds": COLD_MAX_SECONDS,
        "rows": rows,
        "worst_seconds": worst,
        "passes": worst is not None and worst <= COLD_MAX_SECONDS,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", default=str(OUT))
    args = ap.parse_args(argv)
    result = measure()
    if result["worst_seconds"] is None:
        sys.stderr.write("aucun titre n'a repondu 200 : rien d'ecrit\n")
        return 3
    Path(args.json).write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    sys.stdout.write(f"pire {result['worst_seconds']} s ; critere tenu {result['passes']}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
