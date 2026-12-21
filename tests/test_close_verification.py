"""S10-1 (R116) : le contrôle attrape-t-il ce pour quoi il existe ?

Le test qui portait le nom de S10 recalculait l'arithmétique du fonds, donc le
CALCUL. Ceux-ci plantent des erreurs de SOURCE et vérifient qu'elles sortent.

Mesures : `docs/phase0/ipv-cloture.md`.
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

import pytest

from app.services.close_verification import (
    AGREE,
    DISAGREE,
    REASON_NO_REFERENCE,
    REASON_SECOND_SILENT,
    TOLERANCE_BPS,
    UNAVAILABLE,
    check_one,
    check_series,
    ecart_bps,
    frozen_reference_sessions,
    summarise,
)

GEL = Path(__file__).resolve().parents[1] / "docs" / "phase0" / "ipv-cloture-brut.json"
J = date(2026, 12, 18)


def _serie(valeurs: list[float], depart: date = date(2026, 12, 1)) -> dict[date, float]:
    return {depart + timedelta(days=i): v for i, v in enumerate(valeurs)}


# ---------------------------------------------------------------------------
# C3 — les trois erreurs plantées
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("facteur,bps", [(10, 90_000.0), (100, 990_000.0), (0.1, -9_000.0)])
def test_a_scale_error_is_caught_and_its_size_is_served(facteur, bps):
    """Le piège de la sous-unité, déjà rencontré sur `Adj Close` : un facteur
    100 est un chiffre PLAUSIBLE, dans le bon ordre de grandeur pour une autre
    place. Seule la confrontation le révèle."""
    c = check_one("RIO", J, 76.69, 76.69 * facteur)
    assert c.verdict == DISAGREE
    assert c.ecart_bps == pytest.approx(bps, rel=1e-9)
    # Le nombre est servi, pas seulement le verdict.
    assert c.reference_close == 76.69 and c.second_close == pytest.approx(76.69 * facteur)


def test_a_frozen_reference_is_caught_even_when_each_session_agrees():
    """La panne réaliste : le fournisseur republie la clôture de la veille.

    Chaque séance prise SEULE peut concorder — ici la première concorde au
    centime — donc un contrôle séance par séance ne voit rien. Il faut deux
    séances consécutives.
    """
    reference = _serie([100.0, 100.0, 100.0])
    second = _serie([100.0, 101.5, 103.0])
    checks = check_series("TMDX", reference, second)
    assert checks[0].verdict == AGREE
    gelees = frozen_reference_sessions(checks)
    assert gelees == [date(2026, 12, 2), date(2026, 12, 3)]
    assert summarise(checks)["frozen_reference_sessions"] == ["2026-12-02", "2026-12-03"]


def test_a_reference_that_moves_with_the_second_is_NOT_frozen():
    """Le contraire du test précédent, sans lequel il ne prouverait rien."""
    checks = check_series("TMDX", _serie([100.0, 101.5, 103.0]), _serie([100.0, 101.5, 103.0]))
    assert frozen_reference_sessions(checks) == []


def test_two_identical_frozen_series_are_not_flagged():
    """Si les DEUX sont figées, ce module ne peut rien dire — et il ne dit
    rien. Un gel partagé demanderait un troisième avis, que le dépôt n'a pas :
    la limite est réelle et elle est nommée plutôt que masquée par un verdict."""
    checks = check_series("TMDX", _serie([100.0, 100.0, 100.0]), _serie([100.0, 100.0, 100.0]))
    assert frozen_reference_sessions(checks) == []
    assert all(c.verdict == AGREE for c in checks)


# ---------------------------------------------------------------------------
# `null` n'est pas `0`
# ---------------------------------------------------------------------------


def test_a_silent_second_source_is_NOT_an_agreement():
    c = check_one("AIXA.DE", J, 31.93, None)
    assert c.verdict == UNAVAILABLE
    assert c.unavailable_reason == REASON_SECOND_SILENT
    assert c.ecart_bps is None, "un ecart de zero dirait que les deux concordent"


def test_a_missing_reference_is_its_own_reason():
    c = check_one("RIO", J, None, 76.69)
    assert c.verdict == UNAVAILABLE
    assert c.unavailable_reason == REASON_NO_REFERENCE


def test_a_zero_reference_cannot_be_a_denominator():
    assert ecart_bps(0.0, 12.0) is None
    assert check_one("X", J, 0.0, 12.0).verdict == UNAVAILABLE


def test_summarise_serves_null_and_not_zero_when_nothing_was_compared():
    resume = summarise(check_series("AIXA.DE", _serie([31.9, 32.0]), {}))
    assert resume["compared"] == 0
    assert resume["max_abs_bps"] is None, "un maximum de zero dirait que tout concorde"
    assert resume["unavailable_reasons"] == [REASON_SECOND_SILENT]


def test_the_union_is_served_so_an_unverified_session_stays_visible():
    """L'intersection aurait fait disparaître la séance que seul le fonds
    porte — c'est-à-dire exactement celle qu'aucun second avis ne couvre."""
    checks = check_series("RIO", _serie([76.0, 77.0]), {date(2026, 12, 1): 76.0})
    assert [c.session_date for c in checks] == [date(2026, 12, 1), date(2026, 12, 2)]
    assert checks[1].verdict == UNAVAILABLE


# ---------------------------------------------------------------------------
# Le seuil
# ---------------------------------------------------------------------------


def test_the_tolerance_is_a_thousand_times_the_measured_noise():
    """Mesuré : maximum 0,001 bp sur 300 clôtures. Le seuil garde mille fois
    cette marge, et reste très loin sous toute erreur qui vaut d'être criée."""
    assert TOLERANCE_BPS == 1.0
    assert TOLERANCE_BPS >= 0.001 * 1000


@pytest.mark.parametrize("bps,attendu", [(0.0, AGREE), (0.9, AGREE), (1.0, AGREE), (1.2, DISAGREE)])
def test_the_threshold_qualifies_the_number_without_hiding_it(bps, attendu):
    second = 100.0 * (1 + bps / 10_000)
    c = check_one("X", J, 100.0, second)
    assert c.verdict == attendu
    assert c.ecart_bps == pytest.approx(bps, abs=1e-9), "le nombre brut est servi quel que soit le verdict"


# ---------------------------------------------------------------------------
# Le gel réel
# ---------------------------------------------------------------------------


@pytest.mark.skipif(not GEL.exists(), reason="gel de mesure absent")
def test_the_frozen_panel_replays_to_agreement_everywhere_it_was_served():
    """Rejoue la mesure du 2026-12-21 à travers ce module.

    C'est le contrôle qui a attrapé un défaut sur `D236-5` : un code qui n'est
    jamais confronté à sa propre mesure peut diverger d'elle sans qu'aucun test
    ne casse.
    """
    rows = json.loads(GEL.read_text(encoding="utf-8"))["rows"]
    servis = [s for s, r in rows.items() if r.get("served_by_second")]
    assert len(servis) == 10, "dix des onze symboles du panel"
    assert [s for s, r in rows.items() if not r.get("served_by_second")] == ["AIXA.DE"]
    for symbol, row in rows.items():
        for jour, (reference, second) in (row.get("sample") or {}).items():
            c = check_one(symbol, date.fromisoformat(jour), reference, second)
            assert c.verdict == AGREE, f"{symbol} {jour} : {c.ecart_bps} bp"
