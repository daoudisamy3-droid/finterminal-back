"""Lot 22-2b-0 : la sonde ISIN -> ticker, hors réseau, sur son gel."""

import json

import pytest

from scripts import measure_isin_ticker as m


def _row(symbol, exchange, delisted=False):
    return {"symbol": symbol, "isin": "X", "exchange": exchange, "delisted": delisted}


def test_la_regle_r_choisit_la_seule_cotation_principale_de_la_devise():
    rows = [_row("CRWD", "NMS"), _row("45C.F", "FRA"), _row("0A3N.L", "LSE")]
    assert m.rule_r(rows, "USD") == "CRWD"


def test_la_regle_r_ne_choisit_pas_entre_deux_places_principales():
    rows = [_row("AIXA.DE", "GER"), _row("AIXT.VI", "VIE"), _row("AIXA.F", "FRA")]
    assert m.rule_r(rows, "EUR") is None


def test_la_regle_r_ecarte_une_cotation_radiee():
    rows = [_row("NOVA.DE", "GER", delisted=True), _row("NOVA.F", "FRA")]
    assert m.rule_r(rows, "EUR") is None


def test_la_regle_interne_impose_le_ticker_deja_saisi_apres_le_renommage():
    txs = [
        {"id": 7, "ticker": "AIXA", "isin": "DE000A0WMPJ6"},
        {"id": 30, "ticker": "AIXA.DE", "isin": "DE000A0WMPJ6"},
        {"id": 40, "ticker": "CASH", "isin": None},
    ]
    out = m.internal_rule(txs)
    assert out["title_lines_with_isin"] == 2
    assert out["ticker_imposed_by_an_earlier_line"] == 1
    assert out["imposed_differs_from_typed"] == 0


def test_la_regle_interne_nomme_un_ticker_impose_faux():
    txs = [
        {"id": 1, "ticker": "RIO", "isin": "US7672041008"},
        {"id": 2, "ticker": "RIO.L", "isin": "US7672041008"},
    ]
    assert m.internal_rule(txs)["mismatch_ids"] == [2]


def test_le_gel_rend_les_resultats_publies(tmp_path, monkeypatch):
    """Les nombres de `docs/phase0/isin-ticker.md` §3, rejoués sur le gel."""
    monkeypatch.setattr(m, "RESULTS", tmp_path / "out.json")
    assert m.measure() == 0
    out = json.loads((tmp_path / "out.json").read_text(encoding="utf-8"))
    a, b = out["panel_a"], out["panel_b"]
    assert (a["isins"], a["covered"], a["present"], a["right"], a["wrong"]) == (
        8, 8, 7, 6, 0,
    )
    assert (b["covered"], b["right"], b["wrong"]) == (7, 7, 0)
    verdicts = {line["ticker"]: line["verdict"] for line in a["lines"]}
    assert verdicts["RIO"] == "aucun choix"
    assert verdicts["AIXA.DE"] == "aucun choix"
    assert out["internal_rule"]["ticker_imposed_by_an_earlier_line"] == 15
    assert out["criteria"] == {
        "c1_coverage_a": 1.0,
        "c1_passes": True,
        "c2_passes": False,
        "c3_passes": False,
        "c4_passes": True,
    }


def test_sans_gel_rien_n_est_ecrit(tmp_path, monkeypatch):
    monkeypatch.setattr(m, "GEL", tmp_path / "absent.json")
    monkeypatch.setattr(m, "RESULTS", tmp_path / "out.json")
    assert m.measure() == 2
    assert not (tmp_path / "out.json").exists()


@pytest.mark.parametrize("argv", [["--freeze"], ["autre"]])
def test_un_argument_inconnu_sort_en_2(argv):
    assert m.main(argv) == 2
