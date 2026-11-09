"""Lot 8b-2 — la séance de la place, sur les témoins de la Phase 0.

Les valeurs attendues sont celles du tableau de `docs/phase0/fiche-ordre.md`
§4, recoupées le 2026-11-09 : Thanksgiving, le lendemain à clôture anticipée,
et le 24 décembre fermé à Francfort mais ouvert à New York.
"""

from __future__ import annotations

from datetime import date

import pytest

from app.services.market_session import SUPPORTED_EXCHANGES, compute_session


def test_thanksgiving_fermee_a_new_york_la_seance_suivante_est_servie():
    out = compute_session("XNYS", date(2026, 11, 26))
    assert out["is_session"] is False
    assert out["session"]["date"] == "2026-11-27"
    assert out["unavailable_reason"] is None


@pytest.mark.parametrize("mic", ["XNYS", "XNAS"])
def test_lendemain_de_thanksgiving_cloture_anticipee_a_18h_utc(mic):
    session = compute_session(mic, date(2026, 11, 27))["session"]
    assert session["close"]["utc"] == "2026-11-27T18:00:00+00:00"
    assert session["close"]["local"] == "2026-11-27T13:00:00-05:00"
    assert session["early_close"] is True


def test_thanksgiving_ouverte_a_francfort():
    out = compute_session("XETR", date(2026, 11, 26))
    assert out["is_session"] is True
    assert out["session"]["close"]["utc"] == "2026-11-26T16:30:00+00:00"
    assert out["session"]["early_close"] is False


def test_vingt_quatre_decembre_fermee_a_francfort_ouverte_a_new_york():
    xetr = compute_session("XETR", date(2026, 12, 24))
    assert xetr["is_session"] is False
    assert xetr["session"]["date"] == "2026-12-28"
    assert compute_session("XNYS", date(2026, 12, 24))["is_session"] is True


@pytest.mark.parametrize("mic, day", [("XETR", date(2026, 12, 30)),
                                      ("XLON", date(2026, 12, 31)),
                                      ("XTSE", date(2026, 12, 24))])
def test_clotures_anticipees_de_la_phase0(mic, day):
    assert compute_session(mic, day)["session"]["early_close"] is True


def test_au_dela_des_bornes_null_nomme_jamais_ferme():
    out = compute_session("XLON", date(2040, 1, 2))
    assert out["session"] is None
    assert out["is_session"] is None
    assert out["unavailable_reason"] == "outside_calendar_bounds"
    assert out["calendar_bounds"]["last_session"] < "2040-01-02"


def test_sans_place_la_seance_est_null_jamais_devinee():
    out = compute_session(None, date(2026, 11, 26))
    assert out["session"] is None and out["unavailable_reason"] == "no_exchange"


def test_une_place_non_recoupee_est_refusee():
    assert "XPAR" not in SUPPORTED_EXCHANGES
    with pytest.raises(ValueError):
        compute_session("XPAR", date(2026, 11, 26))
