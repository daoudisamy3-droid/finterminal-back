"""La sonde du lot 11c-2b2 : les trois nombres du document, et l'ordre retenu.

Hors réseau : elle relit `docs/phase0/comite-job-soir.json` et la grille.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta

from app.services.scheduled_refresh import JOBS
from scripts import measure_comite_job_soir as m


def test_the_probe_holds_its_criterion_on_the_frozen_snapshot():
    assert m.main() == 0


def test_the_smallest_margin_is_the_one_written_in_the_document():
    snap = json.loads(m.SNAPSHOT.read_text(encoding="utf-8"))
    last = snap["fund_valuation"]["last_run"]
    duration = datetime.fromisoformat(last["finished_at"]) - datetime.fromisoformat(
        last["started_at"]
    )
    gap, when, who = m._margin(duration + timedelta(minutes=10))
    assert (when.date().isoformat(), who) == ("2026-12-31", "universe")
    assert timedelta(hours=1, minutes=19) < gap < timedelta(hours=1, minutes=21)


def test_only_the_retained_order_protects_the_valuation():
    for code in (1, 3):
        assert m._order((m.VALUE, m.PASS), code)[0] == m.VALUE[0]
        assert m.VALUE[0] not in m._order((m.PASS, m.VALUE), code)
    # Et c'est bien cet ordre que la grille porte.
    etapes = JOBS["fund_valuation"].steps
    assert etapes[:2] == (m.VALUE, m.PASS)
    # Sur les DEUX PREMIÈRES et non sur le tuple entier : ce test porte sur
    # l'ORDRE — la valorisation d'abord, pour qu'un échec arrête la suite —
    # et une égalité stricte le ferait rougir à chaque étape ajoutée, pour
    # une raison qui n'est pas la sienne. S10-1 en a ajouté une troisième.
    #
    # Et son rang est une propriété à épingler, pas un détail : le second
    # avis sur les clôtures lit ce que la valorisation vient d'écrire, donc
    # il ne peut PAS la précéder. Placé avant, il contrôlerait une
    # valorisation qui n'existe pas encore et sortirait vert sur rien.
    assert etapes[-1] == ("scripts.check_fund_closes",)
    assert len(etapes) == 3


def test_the_watchdog_now_reads_a_failed_outcome():
    # Dette D9, mesurée ici le 2026-11-11 : le surveillant classait SAIN ce
    # passage en échec. Ce test l'épinglait tel quel avec la consigne « quand il
    # tombe, fermer la dette » ; il est tombé avec la correction, et il porte
    # désormais le verdict attendu sur le même instantané.
    snap = json.loads(m.SNAPSHOT.read_text(encoding="utf-8"))
    last = dict(snap["fund_valuation"]["last_run"], outcome="failed", exit_code=1)
    entry = {
        "unavailable_reason": "no_rows",
        "stale": None,
        "rows_expected": {"count": 0, "criterion": "c"},
        "schedule": {
            "mode": "scheduled",
            "expected_run_observed": True,
            "last_expected_run_at": last["started_at"],
            "last_run": last,
        },
    }
    alerts, _, healthy, _ = m._verdict({"fund_valuation": entry})
    assert healthy == [] and len(alerts) == 1
    assert "PASSAGE EN ÉCHEC" in alerts[0] and "code 1" in alerts[0]
