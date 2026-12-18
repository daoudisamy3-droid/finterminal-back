"""D217 : un montant balisé à la mauvaise échelle n'est jamais servi.

Montants relevés dans les circulaires (`docs/phase0/echelle-des-balises.md`).
"""

from __future__ import annotations

import importlib

import pytest
from lxml import html

from app.services import governance

PAY = ("peo_total_comp", "peo_actually_paid_comp", "neo_avg_total_comp", "neo_avg_actually_paid_comp")


def year(**amounts):
    empty = dict.fromkeys(governance._SCALED_CONCEPTS.values())
    return {"fiscal_year_end": "2025-12-31", "peos": None, "peo_unavailable_reason": None, **empty, **amounts}


def sct(*totals):
    return [{"name": "x", "total": t} for t in totals]


def tree(*facts):
    body = "".join(
        f'<ix:nonFraction name="ecd:{n}" contextRef="c" {"" if s is None else f"scale={chr(34)}{s}{chr(34)}"}>{t}</ix:nonFraction>'
        for n, s, t in facts)
    return html.fromstring(f"<html><body><p>{body}</p></body></html>")


def one(y, scales=None, rows=(), by_thousand=False):
    return governance.withhold_misscaled([y], scales or {}, list(rows), by_thousand)[0]


def test_nuscale_the_paid_amount_contradicts_its_own_row():
    scales = governance.tagged_scales(tree(
        ("PeoTotalCompAmt", None, "4,084,073"), ("PeoActuallyPaidCompAmt", 6, "33,105"),
        ("TotalShareholderRtnAmt", 6, "325.71"), ("PeerGroupTotalShareholderRtnAmt", 6, "145.46")))
    got = one(year(peo_total_comp=4084073.0, peo_actually_paid_comp=33105000000.0,
                   total_shareholder_return=325710000.0, peer_group_tsr=145460000.0,
                   company_selected_measure_value=1292300000.0), scales, sct(4084073))
    assert got["peo_actually_paid_comp"] is None
    assert got["total_shareholder_return"] is None and got["peer_group_tsr"] is None
    assert got["peo_total_comp"] == 4084073.0
    assert got["company_selected_measure_value"] == 1292300000.0  # unité libre, jamais jugée
    assert got["scale_errors"] == ["total_shareholder_return", "peer_group_tsr", "peo_actually_paid_comp"]


def test_lemaitre_a_year_out_of_the_pay_table_is_withheld_too():
    peo = {"2025-12-31": {"peos": None, "peo_total_comp": 3780990000.0}}
    rows = sct(3780990, 335891)
    assert governance.pay_tagged_by_thousand(peo, rows)
    got = one(year(peo_total_comp=1982030000.0, peo_actually_paid_comp=5341607000.0,
                   neo_avg_total_comp=905073000.0, neo_avg_actually_paid_comp=1704467000.0),
              rows=rows, by_thousand=True)
    assert [got[c] for c in PAY] == [None] * 4
    assert got["scale_errors"] == list(PAY)


def test_several_officers_are_withheld_together():
    people = [{"executive_member": "a", "peo_total_comp": 1671311000.0, "peo_actually_paid_comp": 1.0}]
    got = one(year(peos=people, neo_avg_total_comp=898712000.0, neo_avg_actually_paid_comp=895764000.0),
              rows=sct(1671311), by_thousand=True)
    assert got["peos"] is None
    assert got["scale_errors"] == ["neo_avg_total_comp", "neo_avg_actually_paid_comp", "peos"]


def test_the_published_sum_of_the_officers_is_withheld_with_them():
    people = [{"executive_member": m, "peo_total_comp": 307417000.0, "peo_actually_paid_comp": None} for m in "ab"]
    both = {"peo_total_comp": 614834000.0, "peo_actually_paid_comp": 614834000.0}
    got = one(year(peos=people, peos_combined=both), rows=sct(307417), by_thousand=True)
    assert got["peos"] is None and got["peos_combined"] is None
    assert got["scale_errors"] == ["peos", "peos_combined"]


@pytest.mark.parametrize("total,paid,table,scale", [
    (8623000.0, 11094359597.0, 8623000, 0),  # PLTR 2025
    (33115.0, 253610579.0, 40001, 0),  # AXON 2021
    (158359000000.0, 10370000000.0, 158359009867, 6),  # TSLA 2025, en millions
])
def test_a_huge_but_coherent_pay_stays(total, paid, table, scale):
    y = year(peo_total_comp=total, peo_actually_paid_comp=paid, total_shareholder_return=754.78)
    scales = {"peo_total_comp": {total: scale}, "peo_actually_paid_comp": {paid: scale}}
    rows = sct(table)
    assert not governance.pay_tagged_by_thousand({"2025": {"peos": None, "peo_total_comp": total}}, rows)
    assert one(y, scales, rows) == {**y, "scale_errors": []}


def test_a_symbolic_salary_proves_nothing():
    # SMCI paie 1 $ : 1 x 1000 est à 999 d'une balise de 1 $.
    assert not governance.pay_tagged_by_thousand({"2023": {"peos": None, "peo_total_comp": 1.0}}, sct(1))


@pytest.mark.parametrize("value,scale,kept", [
    (3838.92, 0, True),  # Monopar, le plus haut rendement vrai mesuré
    (2368.0, 2, False),  # Organon imprime 23,68
    (135.0, 2, True),  # 1,35 balisé en pourcent rend bien la base 100
    (24414.0, 0, False),  # NRX
    (1500.0, None, True),  # échelle inconnue : pas de preuve
])
def test_shareholder_return_on_a_base_of_100(value, scale, kept):
    scales = {} if scale is None else {"total_shareholder_return": {value: scale}}
    got = one(year(total_shareholder_return=value), scales)
    assert got["total_shareholder_return"] == (value if kept else None)
    assert got["scale_errors"] == ([] if kept else ["total_shareholder_return"])


# D218 : `docs/phase0/rendements-negatifs.md`. Publié, puis valeur réelle de 100 $.
@pytest.mark.parametrize("own,peers", [
    ((-15.59, -57.2, 155.65), (-25.15, -37.15, -35.61)),  # WLDN : 255,8 fin 2025
    ((63.0, 343.0, -77.0), (None, None, None)),  # JSPR : 442,7 fin 2024
    ((-34125.0, 47580000.0, 62189.0), (141.54, 122.05, 43.13)),  # SLQT : le bénéfice net, et SON rendement en « pairs »
    ((10.0, 20.0, 30.0), (5.0, -5.2, 80.0)),  # les pairs seuls négatifs
])
def test_a_negative_return_withholds_both_columns_of_the_filing(own, peers):
    years = [year(peo_total_comp=1.0, total_shareholder_return=o, peer_group_tsr=p) for o, p in zip(own, peers)]
    for got, peer in zip(governance.withhold_misscaled(years, {}, [], False), peers):
        assert got["total_shareholder_return"] is None and got["peer_group_tsr"] is None
        assert got["peo_total_comp"] == 1.0
        # Un rendement jamais publié n'est pas un montant retiré.
        assert got["scale_errors"] == ["total_shareholder_return"] + ["peer_group_tsr"] * (peer is not None)


def test_a_collapsed_share_is_not_a_percentage():
    # GLUCOTRACK : 0,05 $ pour 100 $ investis, vrai ; et 0 est une mesure.
    years = [year(total_shareholder_return=v, peo_actually_paid_comp=-500.0) for v in (18.58, 0.05, 0.0)]
    assert governance.withhold_misscaled(years, {}, [], False) == [{**y, "scale_errors": []} for y in years]


def test_a_percentage_tagged_as_a_fraction():
    # FLNT imprime 36,7 et balise 0,367 : 100 $ n'en valent pas 0,37.
    scales = governance.tagged_scales(tree(("TotalShareholderRtnAmt", -2, "36.7")))
    got = one(year(total_shareholder_return=0.367), scales)
    assert got["total_shareholder_return"] is None
    assert got["scale_errors"] == ["total_shareholder_return"]


def test_the_smallest_scale_of_a_repeated_amount_wins():
    # AVGO : le même montant en millions dans le tableau, en dollars dans la note.
    scales = governance.tagged_scales(tree(
        ("PeoActuallyPaidCompAmt", 6, "2,268"), ("PeoActuallyPaidCompAmt", 0, "2,268,000,000"),
        ("PeoTotalCompAmt", 6, "—"), ("NetIncomeLoss", 6, "12")))
    assert scales == {"peo_actually_paid_comp": {2268000000.0: 0}}


def test_no_tree_no_scale():
    assert governance.tagged_scales(None) == {}


def test_the_frozen_population_keeps_its_verdict():
    probe = importlib.import_module("scripts.measure_echelle_balises")
    import json

    result = probe.analyse(json.loads(probe.FROZEN.read_text(encoding="utf-8")))
    # 32 à D217 ; D218 y ajoute Contango, dont un rendement vaut -1 198.
    assert result["withheld_firms"] == 33
    assert result["controls_withheld"] == []
    assert not {"Palantir Technologies Inc.", "TESLA, INC."} & result["withheld"].keys()
    assert max(v for rows in result["kept_above_1000"].values() for *_, v in rows) == 9387  # CBL, non prouvé


def test_the_frozen_negative_returns():
    probe = importlib.import_module("scripts.measure_rendements_negatifs")
    import json

    result = probe.analyse(json.loads(probe.FROZEN.read_text(encoding="utf-8")))
    assert result["withheld"]["negative"] == result["read"]["negative"] == 29
    # Les autres sortaient déjà à D217 (au-dessus de 1 000, échelle balisée), sauf Fluent.
    assert {n for n, (group, *_) in result["names"].items() if group != "negative"} == {
        "FLUENT, INC.", "AEHR TEST SYSTEMS", "IGC Pharma, Inc.",
        "ASCENT SOLAR TECHNOLOGIES, INC.", "Q32 Bio Inc."}
    assert result["negative_left"] == 0
