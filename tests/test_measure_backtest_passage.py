"""Lot 6b-2 — le délai de publication de NFCI que rejoue le passage unique.

Le calendrier de la Chicago Fed (`docs/sources/chicagofed-nfci-calendrier-
2026-11-15.md`) publie l'observation du vendredi F le mercredi F + 5, le jeudi
F + 6 après un férié. Le délai retenu est le pire cas : à un vendredi de
décision D, l'ajustement ne doit voir que l'observation de D − 7.
"""

from datetime import date, timedelta

from app.services.backtest_family import fridays, stress_signal_as_of
from scripts.measure_backtest_passage import NFCI_PUBLICATION_LAG_DAYS


def _last_seen(decisions: list[date]) -> dict[date, str]:
    rows = [(d.isoformat(), 0.0) for d in fridays(date(2020, 1, 3), date(2020, 12, 25))]
    seen: dict[date, str] = {}
    calls = iter(decisions)

    def fit(sub):
        seen[next(calls)] = sub[-1][0]
        return {"regime": "calm"}

    stress_signal_as_of(rows, decisions, NFCI_PUBLICATION_LAG_DAYS, fit=fit)
    return seen


def test_le_delai_cite_est_le_pire_cas_jeudi():
    assert NFCI_PUBLICATION_LAG_DAYS == 6


def test_un_vendredi_de_decision_voit_la_semaine_precedente_et_pas_la_sienne():
    decisions = fridays(date(2020, 3, 6), date(2020, 6, 26))
    seen = _last_seen(decisions)
    for d in decisions:
        assert seen[d] == (d - timedelta(days=7)).isoformat()


def test_une_publication_du_jeudi_est_vue_le_vendredi():
    # Observation du vendredi 2020-11-06, publiée au pire le jeudi 12 : vue le 13.
    seen = _last_seen([date(2020, 11, 13)])
    assert seen[date(2020, 11, 13)] == "2020-11-06"
