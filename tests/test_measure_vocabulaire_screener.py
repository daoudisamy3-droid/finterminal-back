"""Lot 3-3a — la sonde du vocabulaire servi par `/screener` se rejoue sur ses gels."""

from scripts import measure_vocabulaire_screener as m


def test_replays_on_the_freezes_and_finds_no_unknown_label(capsys):
    assert m.main() == 0
    out = capsys.readouterr().out
    assert "apparus : 45 ; disparus : 15 ; union : 114" in out
    assert "avec les 69 seuls 2099, avec le vocabulaire servi 2337, manquees 238" in out
    assert "avec les 69 seuls 2099, avec le vocabulaire servi 2292, manquees 193" in out
