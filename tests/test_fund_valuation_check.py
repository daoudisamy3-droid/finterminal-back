"""Lot 20-1 — le recalcul de `fund_valuation` au centime, hors base.

La règle recalculée est l'arithmétique de `FundBookService._append_valuation` :
`value_eur = quantity × close_native × fx_rate_to_eur`,
`cost_eur = quantity × entry_price × entry_fx_rate_to_eur`,
`pnl_eur = value_eur − cost_eur`, et `null` dès qu'un terme manque.
"""

from __future__ import annotations

from datetime import date

from scripts.fund_valuation_check import check_rows, check_valuation, report


def _row(**over):
    row = {
        "valuation_id": 7,
        "position_id": 3,
        "symbol": "AIXA",
        "session_date": date(2026, 11, 27),
        "close_native": 21.4,
        "fx_rate_to_eur": 1.0,
        "quantity": 46.72897196261682,
        "entry_price": 20.0,
        "entry_fx_rate_to_eur": 1.0,
        "entry_date": date(2026, 11, 20),
        "exit_date": None,
    }
    q = row["quantity"]
    row["value_eur"] = q * 21.4 * 1.0
    row["cost_eur"] = q * 20.0 * 1.0
    row["pnl_eur"] = row["value_eur"] - row["cost_eur"]
    row.update(over)
    return row


def test_une_ligne_ecrite_par_le_job_est_conforme():
    assert check_valuation(_row()) == []


def test_un_ecart_sous_le_demi_centime_passe_au_dela_non():
    ok = _row()
    ok["value_eur"] += 0.004
    ok["pnl_eur"] += 0.004
    assert check_valuation(ok) == []

    bad = _row()
    bad["value_eur"] += 0.006
    findings = check_valuation(bad)
    assert [(f["field"], f["reason"]) for f in findings] == [("value_eur", "differs")]
    assert findings[0]["valuation_id"] == 7


def test_le_pnl_se_recalcule_depuis_les_termes_pas_depuis_les_colonnes_ecrites():
    # value et cost réécrits ensemble, pnl cohérent avec eux : la soustraction
    # stockée tombe juste, le recalcul depuis la position voit les deux.
    row = _row()
    row["value_eur"] += 10.0
    row["cost_eur"] += 10.0
    fields = [f["field"] for f in check_valuation(row)]
    assert fields == ["value_eur", "cost_eur"]


def test_un_terme_absent_exige_null_jamais_une_valeur():
    row = _row(fx_rate_to_eur=None)
    findings = check_valuation(row)
    assert [(f["field"], f["reason"]) for f in findings] == [
        ("value_eur", "unexpected"),
        ("pnl_eur", "unexpected"),
    ]
    row = _row(fx_rate_to_eur=None, value_eur=None, pnl_eur=None)
    assert check_valuation(row) == []


def test_une_valeur_calculable_mais_absente_est_signalee():
    findings = check_valuation(_row(cost_eur=None, pnl_eur=None))
    assert [(f["field"], f["reason"]) for f in findings] == [
        ("cost_eur", "missing"),
        ("pnl_eur", "missing"),
    ]


def test_zero_n_est_pas_null():
    findings = check_valuation(_row(value_eur=0.0))
    assert [(f["field"], f["reason"]) for f in findings] == [("value_eur", "differs")]


def test_une_seance_hors_exposition_est_signalee():
    findings = check_valuation(_row(entry_date=date(2026, 11, 28)))
    assert [(f["field"], f["reason"]) for f in findings] == [("exposure", "not_exposed")]
    # La séance de sortie est encore exposée (bornes incluses, `exposed_on`).
    assert check_valuation(_row(exit_date=date(2026, 11, 27))) == []


def test_report_livre_vide_sort_en_zero(capsys):
    assert report(rows=0, findings=[]) == 0
    assert "0 valorisation" in capsys.readouterr().out


def test_report_un_ecart_sort_en_quatre_et_nomme_la_ligne(capsys):
    bad = _row()
    bad["pnl_eur"] += 1.0
    findings = check_rows([_row(valuation_id=1), bad])
    assert report(rows=2, findings=findings) == 4
    out = capsys.readouterr().out
    assert "id=7" in out and "AIXA" in out and "pnl_eur" in out
