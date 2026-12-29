"""D299-1 : la sonde des jeux trimestriels, hors réseau."""

import sys

from scripts import measure_d299_jeux_trimestriels as probe


def test_a_missing_dataset_exits_3_and_writes_nothing(tmp_path, monkeypatch):
    out = tmp_path / "gel.json"
    monkeypatch.setattr(
        sys, "argv", ["probe", "--zips", str(tmp_path), "--json", str(out)]
    )
    assert probe.main() == 3
    assert not out.exists()


def test_the_dataset_price_is_matched_to_the_cent_only_on_the_second_reading():
    # Mesuré : le jeu sert 49,22 $ là où le XML du Form 4 porte 49,2195 $.
    frozen = {"date": "2026-08-25", "shares": 2040, "price": 49.2195}
    row = {"TRANS_DATE": "25-AUG-2026", "TRANS_SHARES": "2040.0", "TRANS_PRICEPERSHARE": "49.22"}
    assert not probe.same(frozen, row)
    assert probe.same(frozen, row, probe.CENT_TOL)
    assert not probe.same(frozen, row | {"TRANS_SHARES": "2041.0"}, probe.CENT_TOL)
    assert not probe.same(frozen, row | {"TRANS_PRICEPERSHARE": "49.23"}, probe.CENT_TOL)


def test_quarter_ends():
    assert str(probe.quarter_end("2025q3")) == "2025-09-30"
    assert str(probe.quarter_end("2026q4")) == "2026-12-31"
