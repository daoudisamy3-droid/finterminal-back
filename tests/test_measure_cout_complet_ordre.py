"""Garde-fous de la sonde du lot 8c — ce qui casserait en silence.

La sonde ne touche ni réseau ni base : elle lit un instantané versionné. Ce qui
peut donc se tromper sans rien casser, c'est l'ARITHMÉTIQUE des deux grandeurs
que personne ne revérifie à la main — le montant d'équilibre quand une
majoration proportionnelle s'ajoute à un frais fixe, et le palier de commission
choisi depuis le chiffre d'affaires mensuel.
"""

from __future__ import annotations

from scripts import measure_cout_complet_ordre as m


def _order(
    oid: int, date: str, gross_eur: float, fee_eur: float, currency: str = "USD"
) -> dict[str, object]:
    return {
        "id": oid,
        "date": date,
        "type": "BUY",
        "ticker": "ZZZZ",
        "currency": currency,
        "gross": gross_eur,
        "gross_eur": gross_eur,
        "fees_paid_eur": fee_eur,
    }


def test_the_published_rates_are_the_ones_transcribed():
    """Les taux sont ceux du document déposé, page par page."""
    assert m.TURNOVER_THRESHOLD_EUR == 100_000.0
    assert m.COMMISSION_UNDER == 0.0
    assert m.COMMISSION_OVER == 0.002
    assert m.COMMISSION_OVER_MIN_EUR == 10.0
    assert m.FX_MARKUP == 0.005
    assert m.FX_MARKUP_WEEKEND == 0.008
    # Deux places du périmètre n'ont AUCUNE ligne au barème : `None`, et jamais
    # zéro, parce que « pas de ligne » n'est pas « taxe nulle mesurée ».
    assert m.LOCAL_TAX_ON_BUY["XETR"] is None
    assert m.LOCAL_TAX_ON_BUY["XTSE"] is None
    assert m.LOCAL_TAX_ON_BUY["XNYS"] == 0.0


def test_the_tier_follows_the_CALENDAR_MONTH_not_the_life_of_the_account():
    """Le barème compte par mois calendaire, pas sur toute la vie du compte."""
    orders = [
        _order(1, "2026-03-03", 60_000.0, 0.0),
        _order(2, "2026-04-03", 60_000.0, 0.0),
    ]
    tier = m.measure_tier(orders)
    # 120 000 EUR cumulés, mais aucun mois au-dessus de 100 000.
    assert tier["n_months_over_threshold"] == 0
    assert tier["max_monthly_turnover_eur"] == 60_000.0
    assert tier["applicable_commission_rate"] == m.COMMISSION_UNDER

    same_month = [
        _order(1, "2026-03-03", 60_000.0, 0.0),
        _order(2, "2026-03-20", 60_000.0, 0.0),
    ]
    assert m.measure_tier(same_month)["n_months_over_threshold"] == 1


def test_a_proportional_markup_RAISES_the_break_even_it_does_not_leave_it():
    """Le piège d'arithmétique : 1 % − la majoration, jamais 1 % tout court.

    Un frais fixe d'un euro passe sous 1 % à 100 EUR. Dès qu'une majoration
    proportionnelle de 0,5 % s'ajoute, il reste 0,5 % pour absorber le frais
    fixe : le seuil DOUBLE. Écrire `frais / 1 %` servirait un montant
    d'équilibre deux fois trop petit, c'est-à-dire un ordre annoncé sous la
    limite alors qu'il la franchit.
    """
    orders = [_order(1, "2026-03-03", 50.0, 1.0)]
    c = m.measure_conversion(orders)
    assert c["break_even_fee_only_eur"] == 100.0
    assert c["break_even_with_conversion_eur"] == 200.0
    assert c["break_even_with_weekend_conversion_eur"] == 500.0


def test_a_markup_at_or_above_the_limit_has_NO_break_even():
    """Une majoration qui atteint la limite ne se rachète par aucun montant."""
    orders = [_order(1, "2026-03-03", 50.0, 1.0)]
    saved = m.FX_MARKUP_WEEKEND
    try:
        m.FX_MARKUP_WEEKEND = m.FEE_LIMIT
        assert m.measure_conversion(orders)["break_even_with_weekend_conversion_eur"] is None
    finally:
        m.FX_MARKUP_WEEKEND = saved


def test_only_a_NON_EUR_order_carries_a_conversion_leg():
    orders = [
        _order(1, "2026-03-03", 100.0, 1.0, currency="USD"),
        _order(2, "2026-03-04", 100.0, 1.0, currency="EUR"),
    ]
    s = m.measure_conversion(orders)["scenarios"]
    assert s["account_eur_every_non_eur_order_converts"]["n_converted"] == 1
    assert s["account_holds_the_quote_currency_no_conversion"]["n_converted"] == 0


def test_a_disagreement_AFTER_the_grid_date_is_counted_apart():
    """C'est le seul contrôle qui distingue « barème périmé » de « ligne absente »."""
    orders = [
        _order(1, "2026-03-03", 50.0, 1.0),  # avant le barème
        _order(2, "2026-09-09", 50.0, 1.0),  # après
        _order(3, "2026-09-10", 50.0, 0.0),  # d'accord avec le barème
    ]
    g = m.measure_gap(orders)
    assert g["n_disagree"] == 2
    assert g["n_agree_with_grid"] == 1
    assert g["n_disagree_after_grid_date"] == 1
    assert g["disagree_after_grid_ids"] == [2]


def test_the_real_account_snapshot_still_reads():
    """L'instantané versionné reste lisible, et le compte d'ordres est stable."""
    orders = m._orders()
    assert len(orders) == 19
    assert {o["currency"] for o in orders} == {"EUR", "USD"}
    # Aucun mois du compte réel n'atteint le palier supérieur : c'est ce qui
    # rend la commission du barème nulle, et donc le désaccord visible.
    assert m.measure_tier(orders)["n_months_over_threshold"] == 0
