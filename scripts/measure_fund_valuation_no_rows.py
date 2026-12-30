"""Phase 0 — dette D2 : `fund_valuation` reste `no_rows`, le cron sort en `ok`.

Deux questions, et elles ne se confondent pas :

1. `cause`    — le job tourne et n'écrit rien : défaut du job, ou livre vide ?
                Lu sur l'API de PRODUCTION (`/api/v1/fund/proposals`,
                `/api/v1/fund/book`, `/api/v1/health`), jamais sur un journal.
                Demande `FINTERMINAL_API_BASE` (et la clé si l'accès est
                contrôlé).
2. `watchdog` — que dit `scripts/check_schedules.py` d'un jeu `no_rows` dont le
                cron a bien tourné ? Mesuré HORS RÉSEAU sur les fonctions
                RÉELLES (`_freshness_entry` de `/health`, `_verdict` du
                watchdog), pour chacun des jeux de `FRESHNESS_MAX_AGE_DAYS`.
                Rejouable sans base et sans clé.

Sous-mesures positionnelles : `python -m scripts.measure_fund_valuation_no_rows
watchdog`. Sans argument, les deux ; `cause` est sautée, et le dit, quand
`FINTERMINAL_API_BASE` est absente.

NE PAS LANCER `pytest` DANS UN SHELL QUI PORTE `FINTERMINAL_API_KEY`.
"""

from __future__ import annotations

import json
import os
import sys
from datetime import date, timedelta
from typing import Any

import httpx

from app import config
from app.routes.health import _freshness_entry
from scripts.check_schedules import _verdict
from scripts._acces_api import en_tete_proprietaire

TIMEOUT = 30.0


def _schedule(observed: bool | None) -> dict[str, Any]:
    # La forme servie par `/health` le 2026-11-08 pour `fund_valuation` :
    # un cron planifié, le passage attendu observé, sorti en `ok`.
    return {
        "mode": "scheduled",
        "last_expected_run_at": "2026-11-06T23:30:00+00:00",
        "expected_run_observed": observed,
        "last_run": {"outcome": "ok", "reason": "jeu absent ou table vide"},
    }


def measure_watchdog() -> dict[str, Any]:
    today = date(2026, 11, 8)
    out: dict[str, Any] = {"datasets": {}}
    for name in sorted(config.FRESHNESS_MAX_AGE_DAYS):
        cap = config.FRESHNESS_MAX_AGE_DAYS[name]
        cases = {
            # jamais écrit, cron observé : le cas de D2
            "no_rows": _freshness_entry(name, None, today),
            # écrit une fois, il y a seuil + 1 jours : le cas témoin
            "stale": _freshness_entry(name, today - timedelta(days=cap + 1), today),
        }
        verdicts = {}
        for label, entry in cases.items():
            alerts, undecided, healthy = _verdict({name: {**entry, "schedule": _schedule(True)}})
            verdicts[label] = (
                "alerte" if alerts else "indécidable" if undecided else "sain"
            )
            verdicts[f"{label}_line"] = (alerts or undecided or healthy)[0]
        out["datasets"][name] = verdicts
    rows = out["datasets"].values()
    out["no_rows_counted_healthy"] = sum(v["no_rows"] == "sain" for v in rows)
    out["stale_counted_alert"] = sum(v["stale"] == "alerte" for v in rows)
    out["datasets_total"] = len(out["datasets"])
    return out


def measure_cause() -> dict[str, Any]:
    base = os.environ.get("FINTERMINAL_API_BASE", "").rstrip("/")
    if not base:
        return {"skipped": "FINTERMINAL_API_BASE absente"}
    headers = {"Accept": "application/json"}
    key = os.environ.get("FINTERMINAL_API_KEY", "")
    if key:
        headers["X-FinTerminal-Key"] = key
    headers.update(en_tete_proprietaire())
    with httpx.Client(timeout=TIMEOUT, headers=headers, follow_redirects=True) as client:
        proposals = client.get(base + "/api/v1/fund/proposals", params={"limit": 1})
        book = client.get(base + "/api/v1/fund/book")
        health = client.get(base + "/api/v1/health")
    proposals.raise_for_status()
    book.raise_for_status()
    health.raise_for_status()
    fv = health.json()["freshness"]["fund_valuation"]
    return {
        "proposals_rows_available": proposals.json()["data"]["window"]["rows_available"],
        "book_totals": book.json()["data"]["totals"],
        "fund_valuation_freshness": {k: v for k, v in fv.items() if k != "schedule"},
        "fund_valuation_last_run": fv["schedule"]["last_run"],
        "measured_at": health.json().get("timestamp"),
    }


def main(argv: list[str]) -> int:
    wanted = argv or ["watchdog", "cause"]
    result: dict[str, Any] = {}
    if "watchdog" in wanted:
        result["watchdog"] = measure_watchdog()
    if "cause" in wanted:
        result["cause"] = measure_cause()
    text = json.dumps(result, ensure_ascii=False, indent=2, default=str)
    out = open(sys.stdout.fileno(), "w", encoding="utf-8", closefd=False)
    out.write(text + "\n")
    out.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
