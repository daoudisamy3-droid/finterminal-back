"""R89-2c — la règle de l'aller-retour à deux sources : ce que la sonde calcule, hors réseau."""

from datetime import date

from scripts import measure_aller_retour_deux_sources as probe


def _rows(values, start=1):
    return [(date(2008, 12, start + k), v) for k, v in enumerate(values)]


def test_a_round_trip_is_a_jump_the_next_session_erases_by_80_percent():
    # +10 % puis retour complet : aller-retour ; +10 % puis la moitié seulement : non.
    assert probe.round_trips(_rows([100, 110, 100.5]), 3.0) == [["2008-12-02", 10.0, -8.636]]
    assert probe.round_trips(_rows([100, 110, 105]), 3.0) == []
    # Sous le seuil : rien, même effacé.
    assert probe.round_trips(_rows([100, 102.9, 100]), 3.0) == []


def test_the_last_session_cannot_be_a_round_trip_without_a_next_one():
    assert probe.round_trips(_rows([100, 100, 110]), 3.0) == []


def test_moves_around_takes_the_session_before_on_and_after_the_date():
    rows = _rows([100, 101, 103, 102, 104])
    assert probe.moves_around(rows, date(2008, 12, 3)) == [
        ["2008-12-02", 1.0], ["2008-12-03", 1.98], ["2008-12-04", -0.971]]


def test_moves_around_a_date_the_second_source_lacks_takes_the_two_neighbours():
    rows = [(date(2008, 12, 1), 100.0), (date(2008, 12, 2), 101.0), (date(2008, 12, 4), 99.0)]
    assert probe.moves_around(rows, date(2008, 12, 3)) == [["2008-12-02", 1.0], ["2008-12-04", -1.98]]


def test_confirmation_needs_the_same_sign_and_half_the_jump():
    assert probe.confirms(-5.48, [["a", 0.3], ["b", -2.74]])
    assert not probe.confirms(-5.48, [["a", -2.73]])
    assert not probe.confirms(-5.48, [["a", 5.48]])


def test_the_arbiter_judges_only_with_a_value_within_three_days():
    rows = [(date(2008, 12, 1), 1.0), (date(2008, 12, 20), 1.0)]
    assert probe.reachable(rows, date(2008, 12, 4))
    assert not probe.reachable(rows, date(2008, 12, 10))
    assert probe.reachable(rows, date(2008, 12, 17))


def test_tally_counts_the_misleading_error_apart():
    confirmed_defect = {"move_pct": 4.0, "second": [["d", 3.0]], "arbiter": [["d", 0.1]]}
    isolated_market = {"move_pct": 4.0, "second": [["d", 0.1]], "arbiter": [["d", 3.0]]}
    unjudged = {"move_pct": 4.0, "second": [], "arbiter": None}
    t = probe.tally([confirmed_defect, isolated_market, unjudged])
    assert t == {"judged": 2, "agree": 0, "market": 1, "defect": 1, "unjudged": 1,
                 "confirmed_but_defect": 1, "isolated_but_market": 1}


def test_replaying_the_frozen_reading_decides_without_network(capsys):
    # Gel du 2026-12-29 : E3 manque de trois cas BCE sur le real, la règle n'est pas adoptée.
    assert probe.main() == 0
    out = capsys.readouterr().out
    assert "'judged': 78, 'agree': 73" in out
    assert "'confirmed_but_defect': 3" in out
    assert "regle adoptee : False" in out
