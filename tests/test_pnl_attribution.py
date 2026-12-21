"""R115 / S3-1 — la décomposition du P&L referme, et elle ATTRAPE.

Deux moitiés, et la seconde est la seule qui prouve quelque chose : une
décomposition qui referme quoi qu'on lui donne ne contrôle rien. Les erreurs
plantées sont donc des tests à part entière, pas un ornement.

Les nombres de ce fichier viennent de `docs/phase0/pnl-decomposition.md` (gel
`pnl-decomposition-brut.json`) : de vraies clôtures, de vrais taux de change,
de vraies séances. La quantité est le seul terme fictif, et elle se simplifie
dans le résidu — c'est ce qui autorise à parler de mesure.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from app.services.pnl_attribution import (
    MISSING_FX,
    MISSING_PRICE,
    MISSING_QUANTITY,
    NO_PREVIOUS_SESSION,
    RESIDUAL_TOLERANCE_EUR,
    attribute_one,
    attribute_series,
    summarise,
)

GEL = Path(__file__).resolve().parents[1] / "docs" / "phase0" / "pnl-decomposition-brut.json"


def _attribue(p0, p1, r0, r1, q=100.0):
    return attribute_one(
        session_date=date(2026, 12, 18),
        quantity=q,
        close_native=p1,
        fx_rate_to_eur=r1,
        previous_session_date=date(2026, 12, 17),
        previous_close_native=p0,
        previous_fx_rate_to_eur=r0,
    )


# ---------------------------------------------------------------------------
# C1 — l'identité referme
# ---------------------------------------------------------------------------


def test_the_two_effects_close_the_change_exactly():
    a = _attribue(p0=100.0, p1=102.0, r0=0.92, r1=0.93)
    assert a.change_eur == pytest.approx(
        a.price_effect_eur + a.fx_effect_eur, abs=RESIDUAL_TOLERANCE_EUR
    )
    assert abs(a.residual_eur) <= RESIDUAL_TOLERANCE_EUR
    assert a.closes is True


def test_the_price_effect_uses_the_OLD_fx_and_the_fx_effect_the_NEW_price():
    """L'asymétrie de S3, épinglée par ses deux nombres plutôt que par un mot."""
    a = _attribue(p0=100.0, p1=102.0, r0=0.92, r1=0.93)
    # 100 × (102 − 100) × 0,92 — l'ANCIEN change.
    assert a.price_effect_eur == pytest.approx(184.0)
    # 100 × 102 × (0,93 − 0,92) — le NOUVEAU prix.
    assert a.fx_effect_eur == pytest.approx(102.0)
    # Le terme croisé est DANS l'effet de change, et il est servi à part.
    assert a.cross_term_eur == pytest.approx(2.0)


def test_a_euro_line_has_a_fx_effect_of_exactly_zero():
    """R(t) = R(t−1) = 1 : toute la variation est de prix. Le contrôle qui
    prouve que l'effet de change ne capte que le change."""
    a = _attribue(p0=100.0, p1=102.0, r0=1.0, r1=1.0)
    assert a.fx_effect_eur == 0.0
    assert a.price_effect_eur == pytest.approx(a.change_eur)


# ---------------------------------------------------------------------------
# C2 — les erreurs plantées sortent en résidu non nul
# ---------------------------------------------------------------------------


def test_INVERTING_the_fx_convention_breaks_the_identity():
    """Le piège de la spécification, planté exprès.

    S3 divise par X ; le dépôt stocke R = 1/X. Appliquer la formule à la lettre
    donne un effet de change de signe opposé — et la variation totale resterait
    « à peu près » refermée, ce qui est pire qu'un échec franc.
    """
    q, p0, p1, r0, r1 = 100.0, 100.0, 102.0, 0.92, 0.93
    juste = _attribue(p0=p0, p1=p1, r0=r0, r1=r1, q=q)
    # La formule de S3 prise à la lettre sur la colonne stockée.
    fx_faux = q * p1 * (1 / r1 - 1 / r0)
    prix_faux = q * (p1 - p0) / r0
    residu_faux = juste.change_eur - prix_faux - fx_faux

    assert fx_faux < 0 < juste.fx_effect_eur, "le SIGNE s'inverse"
    assert abs(residu_faux) > RESIDUAL_TOLERANCE_EUR, "et l'identité ne referme plus"


def test_counting_the_cross_term_TWICE_breaks_the_identity():
    a = _attribue(p0=100.0, p1=102.0, r0=0.92, r1=0.93)
    residu = a.change_eur - (a.price_effect_eur + a.cross_term_eur) - a.fx_effect_eur
    assert abs(residu) > RESIDUAL_TOLERANCE_EUR
    assert residu == pytest.approx(-a.cross_term_eur)


def test_carrying_YESTERDAYS_price_forward_is_visible_in_the_change():
    """Un prix reporté ne casse pas l'identité — il ment sur la VARIATION.

    C'est le cas le plus traître des trois, et il est épinglé tel quel : la
    décomposition refermera toujours sur le prix qu'on lui donne. Ce qu'elle ne
    peut pas faire, c'est deviner que ce prix est celui de la veille. La
    protection vit en amont, dans le refus de reporter.
    """
    reporte = _attribue(p0=100.0, p1=100.0, r0=0.92, r1=0.93)
    assert abs(reporte.residual_eur) <= RESIDUAL_TOLERANCE_EUR
    assert reporte.price_effect_eur == 0.0
    vrai = _attribue(p0=100.0, p1=102.0, r0=0.92, r1=0.93)
    assert vrai.change_eur != reporte.change_eur


# ---------------------------------------------------------------------------
# C3 — les trois cas limites de S3
# ---------------------------------------------------------------------------


def test_a_CLOSED_venue_gives_a_price_effect_of_zero_NOT_null():
    """Place fermée : `P(t) = P(t−1)`. L'effet prix est une mesure à zéro, et
    l'euro cote quand même, donc l'effet de change existe."""
    a = _attribue(p0=180.0, p1=180.0, r0=1.0, r1=1.0)
    assert a.price_effect_eur == 0.0
    assert a.price_effect_eur is not None
    b = _attribue(p0=180.0, p1=180.0, r0=0.92, r1=0.94)
    assert b.price_effect_eur == 0.0
    assert b.fx_effect_eur != 0.0, "le change bouge même quand la place dort"


def test_a_SPLIT_adjusted_both_ways_leaves_the_value_untouched():
    """Division d'actions : quantité et prix ajustés AVANT le calcul.

    Le module ne les ajuste pas — il les reçoit ajustés. Le contrôle est donc
    que la valeur ne bouge pas quand on multiplie l'une et divise l'autre.
    """
    avant = _attribue(p0=1200.0, p1=1200.0, r0=1.0, r1=1.0, q=10.0)
    apres = _attribue(p0=120.0, p1=120.0, r0=1.0, r1=1.0, q=100.0)
    assert avant.value_eur == pytest.approx(apres.value_eur)
    assert apres.price_effect_eur == 0.0


def test_a_line_bought_at_the_close_of_t_contributes_only_from_t_plus_1():
    a = attribute_one(
        session_date=date(2026, 12, 18),
        quantity=100.0,
        close_native=102.0,
        fx_rate_to_eur=0.93,
        previous_session_date=None,
        previous_close_native=None,
        previous_fx_rate_to_eur=None,
    )
    assert a.unavailable_reason == NO_PREVIOUS_SESSION
    # Et surtout : PAS de zéros, qui se seraient additionnés aux totaux.
    assert a.price_effect_eur is None
    assert a.fx_effect_eur is None
    assert a.change_eur is None


# ---------------------------------------------------------------------------
# Trous : `null` n'est pas `0`
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "kwargs, attendu",
    [
        ({"close_native": None}, MISSING_PRICE),
        ({"previous_close_native": None}, MISSING_PRICE),
        ({"fx_rate_to_eur": None}, MISSING_FX),
        ({"previous_fx_rate_to_eur": None}, MISSING_FX),
        ({"quantity": None}, MISSING_QUANTITY),
    ],
)
def test_a_missing_term_names_its_reason_and_serves_no_zero(kwargs, attendu):
    base = dict(
        session_date=date(2026, 12, 18),
        quantity=100.0,
        close_native=102.0,
        fx_rate_to_eur=0.93,
        previous_session_date=date(2026, 12, 17),
        previous_close_native=100.0,
        previous_fx_rate_to_eur=0.92,
    )
    a = attribute_one(**{**base, **kwargs})
    assert a.unavailable_reason == attendu
    assert a.residual_eur is None
    assert a.price_effect_eur is None


def test_the_quantity_gate_comes_BEFORE_the_price_gate():
    """L'ordre des refus nomme la cause la plus amont, comme `check_one`."""
    a = attribute_one(
        session_date=date(2026, 12, 18),
        quantity=None,
        close_native=None,
        fx_rate_to_eur=None,
        previous_session_date=date(2026, 12, 17),
        previous_close_native=None,
        previous_fx_rate_to_eur=None,
    )
    assert a.unavailable_reason == MISSING_QUANTITY


# ---------------------------------------------------------------------------
# La série, et le résumé
# ---------------------------------------------------------------------------


def test_the_previous_session_is_the_series_one_not_the_calendar_day():
    """Un lundi se compare au VENDREDI, pas à un dimanche qui n'existe pas."""
    serie = attribute_series(
        [
            {"session_date": date(2026, 12, 18), "close_native": 100.0, "fx_rate_to_eur": 0.92},
            {"session_date": date(2026, 12, 21), "close_native": 103.0, "fx_rate_to_eur": 0.92},
        ],
        quantity=100.0,
    )
    assert serie[1].previous_session_date == date(2026, 12, 18)
    assert serie[1].price_effect_eur == pytest.approx(276.0)


def test_the_series_is_read_chronologically_whatever_the_input_order():
    desordre = [
        {"session_date": date(2026, 12, 21), "close_native": 103.0, "fx_rate_to_eur": 0.92},
        {"session_date": date(2026, 12, 18), "close_native": 100.0, "fx_rate_to_eur": 0.92},
    ]
    serie = attribute_series(desordre, quantity=100.0)
    assert [a.session_date for a in serie] == [date(2026, 12, 18), date(2026, 12, 21)]
    assert serie[0].unavailable_reason == NO_PREVIOUS_SESSION


def test_summarise_serves_null_and_not_zero_when_nothing_was_attributed():
    resume = summarise(
        attribute_series(
            [{"session_date": date(2026, 12, 18), "close_native": 100.0, "fx_rate_to_eur": 0.92}],
            quantity=100.0,
        )
    )
    assert resume["attributed"] == 0
    assert resume["max_abs_residual_eur"] is None
    assert resume["all_close"] is None
    assert resume["change_eur"] is None
    assert resume["unavailable"] == [
        {"session_date": "2026-12-18", "reason": NO_PREVIOUS_SESSION}
    ]


def test_the_totals_of_the_two_effects_close_the_total_change():
    serie = attribute_series(
        [
            {"session_date": date(2026, 12, 16), "close_native": 100.0, "fx_rate_to_eur": 0.90},
            {"session_date": date(2026, 12, 17), "close_native": 101.0, "fx_rate_to_eur": 0.92},
            {"session_date": date(2026, 12, 18), "close_native": 99.5, "fx_rate_to_eur": 0.91},
        ],
        quantity=37.0,
    )
    r = summarise(serie)
    assert r["attributed"] == 2
    assert r["change_eur"] == pytest.approx(
        r["price_effect_eur"] + r["fx_effect_eur"], abs=RESIDUAL_TOLERANCE_EUR
    )
    assert r["all_close"] is True
    assert r["max_abs_residual_eur"] <= RESIDUAL_TOLERANCE_EUR


# ---------------------------------------------------------------------------
# Le gel : de VRAIES clôtures, de VRAIS taux
# ---------------------------------------------------------------------------


@pytest.mark.skipif(not GEL.exists(), reason="gel absent")
def test_the_identity_closes_on_every_real_session_of_the_panel():
    gel = json.loads(GEL.read_text(encoding="utf-8"))
    total = 0
    for symbole, lignes in gel["panels"].items():
        serie = attribute_series(
            [
                {
                    "session_date": date.fromisoformat(r["session_date"]),
                    "close_native": r["close_native"],
                    "fx_rate_to_eur": r["fx_rate_to_eur"],
                }
                for r in lignes
            ],
            quantity=100.0,
        )
        resume = summarise(serie)
        assert resume["all_close"] is True, f"{symbole} ne referme pas"
        assert resume["max_abs_residual_eur"] <= RESIDUAL_TOLERANCE_EUR, symbole
        total += resume["attributed"]
    assert total >= 100, "le panel doit porter de quoi conclure"


# ---------------------------------------------------------------------------
# Le câblage : l'enveloppe qui sert la décomposition
# ---------------------------------------------------------------------------


def test_an_empty_book_serves_an_empty_list_and_a_null_residual():
    """Livre vide : un FAIT, pas une panne — et surtout pas un résidu à zéro."""
    from datetime import date as _date

    from app.services.fund_book import build_attribution_payload

    p = build_attribution_payload([], [], as_of=_date(2026, 12, 18))
    assert p["lines"] == []
    assert p["totals"]["sessions"] == 0
    assert p["totals"]["max_abs_residual_eur"] is None
    assert p["totals"]["all_close"] is None


def test_the_payload_states_that_the_fx_rate_MULTIPLIES():
    """La convention est SERVIE, parce que c'est elle qui décide du signe.

    Un consommateur qui lirait la formule de S3 dans la spécification et le
    taux dans la base appliquerait une division à un nombre qui multiplie.
    """
    from datetime import date as _date

    from app.services.fund_book import build_attribution_payload

    conv = build_attribution_payload([], [], as_of=_date(2026, 12, 18))["convention"]
    assert "MULTIPLIE" in conv["fx_rate_meaning"]
    assert conv["cross_term_belongs_to"] == "fx_effect"
    assert conv["residual_is_zero_by_construction"] is True


def test_the_payload_decomposes_a_line_from_the_rows_the_base_stores():
    """Le chemin complet, sur les colonnes RÉELLES de `fund_valuation`."""
    from datetime import date as _date

    from app.services.fund_book import build_attribution_payload

    positions = [{"id": 7, "symbol": "EOG", "quantity": 10.0, "quote_symbol": "EOG"}]
    valuations = [
        {
            "position_id": 7,
            "session_date": _date(2026, 12, 17),
            "close_native": 100.0,
            "currency": "USD",
            "fx_rate_to_eur": 0.92,
        },
        {
            "position_id": 7,
            "session_date": _date(2026, 12, 18),
            "close_native": 102.0,
            "currency": "USD",
            "fx_rate_to_eur": 0.93,
        },
    ]
    p = build_attribution_payload(positions, valuations, as_of=_date(2026, 12, 18))
    assert len(p["lines"]) == 1
    ligne = p["lines"][0]
    assert ligne["symbol"] == "EOG"
    assert ligne["currency"] == "USD"
    assert ligne["summary"]["attributed"] == 1
    assert ligne["summary"]["all_close"] is True
    # 10 × (102 − 100) × 0,92 = 18,4 ; 10 × 102 × 0,01 = 10,2.
    assert ligne["sessions"][1]["price_effect_eur"] == pytest.approx(18.4)
    assert ligne["sessions"][1]["fx_effect_eur"] == pytest.approx(10.2)
    assert ligne["sessions"][1]["residual_eur"] == pytest.approx(0.0, abs=1e-9)


def test_a_position_without_any_valuation_is_not_an_empty_line():
    """Elle est ABSENTE, et non présente avec des zéros : une ligne jamais
    valorisée n'a rien apporté qu'on puisse décomposer."""
    from datetime import date as _date

    from app.services.fund_book import build_attribution_payload

    p = build_attribution_payload(
        [{"id": 9, "symbol": "RIO", "quantity": 5.0, "quote_symbol": "RIO"}],
        [],
        as_of=_date(2026, 12, 18),
    )
    assert p["lines"] == []
