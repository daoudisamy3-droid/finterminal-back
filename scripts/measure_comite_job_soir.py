"""Phase 0 du lot 11c-2b2 — brancher le passage du comité sur le job du soir.

    python -m scripts.measure_comite_job_soir

**LECTURE SEULE, ET HORS RÉSEAU.** Relit l'instantané `/health` figé dans
`docs/phase0/comite-job-soir.json` (lu par le MCP : l'API n'est pas joignable
depuis un script de session cloud) et la grille `JOBS` du dépôt. Rien n'est
écrit en base. Résultats : `docs/phase0/comite-job-soir.md`.

Trois questions, fixées avant de regarder :

1. **La marge.** Combien de temps sépare la fin du job `fund_valuation` du
   prochain déclenchement de N'IMPORTE QUEL job de la grille, sur un an de
   soirs ? C'est la place dont dispose une étape ajoutée en fin de job.
2. **L'isolement.** Une étape ajoutée APRÈS `scripts.value_fund_book` peut-elle
   empêcher la valorisation ? `run_steps` s'arrête à la première étape en
   échec : on le vérifie sur un exécuteur factice, dans les deux ordres.
3. **La visibilité.** Si l'étape ajoutée échoue, le surveillant
   (`check_schedules._verdict`) le dit-il ? On lui sert le payload figé avec un
   `last_run` en `failed` et on lit sa classification.

Critère d'ouverture, fixé d'avance : marge minimale >= 1 h ET valorisation
exécutée dans l'ordre retenu quoi que rende l'étape ajoutée. La question 3
n'ouvre ni ne ferme rien : elle nomme ce que le branchement ne couvre pas.

Code de sortie : 0 critère tenu, 2 critère non tenu.
"""

from __future__ import annotations

import copy
from dataclasses import replace
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.services.scheduled_refresh import JOBS, next_run_after
from scripts.check_schedules import _verdict
from scripts.scheduled_refresh import run_steps

SNAPSHOT = Path(__file__).resolve().parent.parent / "docs" / "phase0" / "comite-job-soir.json"
VALUE = ("scripts.value_fund_book",)
PASS = ("scripts.resolve_claims",)
_START = datetime(2026, 11, 11, tzinfo=timezone.utc)
_DAYS = 365


def _margin(duration: timedelta) -> tuple[timedelta, datetime, str]:
    """Plus petite marge entre la fin du job du soir et le cron suivant, sur un an."""
    own = JOBS["fund_valuation"]
    others = [j for j in JOBS.values() if j.scheduled and j.name != own.name]
    worst: tuple[timedelta, datetime, str] | None = None
    moment = _START
    end = _START + timedelta(days=_DAYS)
    while (start := next_run_after(own.cron, moment)) and start < end:
        finish = start + duration
        nxt = min(
            ((next_run_after(j.cron, finish), j.name) for j in others),
            key=lambda pair: pair[0],
        )
        # Le prochain passage du job lui-même compte aussi.
        own_next = next_run_after(own.cron, start)
        candidate = min(nxt, (own_next, own.name), key=lambda pair: pair[0])
        gap = candidate[0] - finish
        if worst is None or gap < worst[0]:
            worst = (gap, start, candidate[1])
        moment = start
    assert worst is not None
    return worst


def _order(steps: tuple[tuple[str, ...], ...], pass_code: int) -> list[str]:
    ran: list[str] = []

    def runner(step: tuple[str, ...]) -> int:
        ran.append(step[0])
        return pass_code if step == PASS else 0

    job = replace(JOBS["fund_valuation"], steps=steps)
    run_steps(job, runner)
    return ran


def main() -> int:
    snap = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    last = snap["fund_valuation"]["last_run"]
    duration = datetime.fromisoformat(last["finished_at"]) - datetime.fromisoformat(
        last["started_at"]
    )
    # On compte large : la valorisation mesurée, plus dix minutes pour le passage.
    budget = duration + timedelta(minutes=10)
    gap, when, who = _margin(budget)
    print(f"1. duree mesuree fund_valuation : {duration.total_seconds():.2f} s")
    print(f"   budget retenu (mesure + 10 min) : {budget}")
    print(f"   marge minimale sur {_DAYS} soirs : {gap} (soir du {when:%Y-%m-%d}, avant {who})")

    after = {code: _order((VALUE, PASS), code) for code in (0, 1, 3)}
    before = {code: _order((PASS, VALUE), code) for code in (0, 1, 3)}
    print(f"2. passage APRES la valorisation : {after}")
    print(f"   passage AVANT la valorisation : {before}")
    isolated = all(VALUE[0] in ran for ran in after.values())

    entry = {
        "unavailable_reason": "no_rows",
        "stale": None,
        "rows_expected": {"count": 0, "criterion": "c"},
        "schedule": {
            "mode": "scheduled",
            "expected_run_observed": True,
            "last_expected_run_at": last["started_at"],
            "last_run": copy.deepcopy(last),
        },
    }
    entry["schedule"]["last_run"].update(
        outcome="failed", exit_code=1,
        reason="périmé ; étape 2/2 en échec (code 1) : scripts.resolve_claims",
    )
    alerts, undecided, healthy, _ = _verdict({"fund_valuation": entry})
    print("3. surveillant, last_run en `failed` :")
    print(f"   alertes {alerts} | indecidables {undecided} | sains {healthy}")

    ok = gap >= timedelta(hours=1) and isolated
    print(f"critere : {'TENU' if ok else 'NON TENU'}")
    return 0 if ok else 2


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
