"""Le barème publié servi par la fiche d'ordre (lot 8c-1).

Ce qui est verrouillé ici est ce qui peut se tromper **sans rien casser** : une
arithmétique de seuil, un palier compté sur la mauvaise fenêtre, et la frontière
entre « taux nul » et « aucune ligne au barème ».
"""

from __future__ import annotations

from app.services import fee_schedule as fs
from app.services.order_ticket import (
    FEE_LIMIT_RATIO,
    ORDER_TICKET_SHAPE_VERSION,
    compute_order_ticket,
)


def _order(oid: int, date: str = "2026-03-03", qty: float = 1.0, price: float = 50.0,
           fees: float = 0.997, currency: str = "EUR") -> dict[str, object]:
    return {
        "id": oid,
        "date": date,
        "transaction_type": "BUY",
        "ticker": "ZZZZ",
        "currency": currency,
        "quantity": qty,
        "unit_price": price,
        "fees": fees,
        "net_cash_flow": -(qty * price) - fees,
        "fx_rate_to_eur": 1.0,
    }


# --- le barème lui-même ------------------------------------------------------


def test_the_rates_are_the_ones_the_deposited_document_carries():
    assert fs.SOURCE["effective_date"] == "2026-05-29"
    assert fs.SOURCE["sha256"] == (
        "4fa748c4f840061791a1b6611713967fabbb08abdfb83b09e7891cf9b4289e4c"
    )
    assert (fs.TURNOVER_THRESHOLD_EUR, fs.COMMISSION_UNDER) == (100_000.0, 0.0)
    assert (fs.COMMISSION_OVER, fs.COMMISSION_OVER_MIN_EUR) == (0.002, 10.0)
    assert (fs.FX_MARKUP, fs.FX_MARKUP_WEEKEND) == (0.005, 0.008)


def test_the_upper_tier_bites_only_on_the_fraction_above_the_threshold():
    """L'exemple que le barème donne lui-même, page 4 note 3.

    95 000 EUR déjà faits dans le mois, un ordre de 7 500 EUR : la commission
    est **10 EUR**, parce que 2 500 × 0,2 % lui est inférieur. Facturer
    7 500 × 0,2 % serait 15 EUR, soit la moitié de trop.
    """
    assert fs.commission_eur(7_500.0, 95_000.0) == 10.0
    # Un ordre entièrement sous le seuil ne paie rien.
    assert fs.commission_eur(7_500.0, 0.0) == 0.0
    # Très au-dessus du seuil, le taux l'emporte sur le minimum.
    assert fs.commission_eur(100_000.0, 200_000.0) == 200.0


def test_the_tier_is_counted_on_a_CALENDAR_MONTH():
    orders = [
        {"date": "2026-03-03", "gross_eur": 60_000.0},
        {"date": "2026-04-03", "gross_eur": 60_000.0},
    ]
    assert fs.monthly_turnover_eur(orders, "2026-03") == 60_000.0
    assert fs.commission_tier(60_000.0) == "under"
    assert fs.commission_tier(120_000.0) == "over"


def test_a_proportional_markup_EATS_the_limit_it_does_not_add_to_the_fee():
    """Le piège d'arithmétique du lot, sur des chiffres ronds."""
    assert fs.break_even_eur(1.0, 0.01, 0.0) == 100.0
    assert fs.break_even_eur(1.0, 0.01, 0.005) == 200.0
    assert fs.break_even_eur(1.0, 0.01, 0.008) == 500.0
    # Une majoration qui atteint la limite ne se rachète par AUCUN montant :
    # `None`, et jamais un nombre immense qui se lirait comme un seuil.
    assert fs.break_even_eur(1.0, 0.01, 0.01) is None
    assert fs.break_even_eur(1.0, 0.01, 0.02) is None


def test_no_line_in_the_schedule_is_not_a_zero_rate():
    """Les deux sortent différemment, et c'est la doctrine `null != 0`."""
    tax, reason = fs.local_tax_eur("XNYS", 1_000.0)
    assert (tax, reason) == (0.0, None)
    tax, reason = fs.local_tax_eur("XETR", 1_000.0)
    assert tax is None and reason == "no_line_for_this_market_in_the_schedule"
    tax, reason = fs.local_tax_eur(None, 1_000.0)
    assert tax is None and reason == "exchange_not_declared"
    tax, reason = fs.local_tax_eur("XPAR", 1_000.0)
    assert tax is None and reason == "exchange_not_in_schedule"
    assert fs.local_tax_eur("XLON", 1_000.0) == (5.0, None)


# --- le bloc servi par la fiche ---------------------------------------------


def test_the_schedule_block_contradicts_the_observed_fee_and_says_so():
    """Le barème prévoit 0 EUR là où le compte paie un euro : il le NOMME."""
    out = compute_order_ticket([_order(1)], 50.0, month="2026-03")
    schedule = out["published_schedule"]
    # v6 (D275) : le plancher du coût complet ne compte plus la commission
    # DEUX FOIS, et `total_excluding_commission_eur` entre dans le barème.
    assert out["shape_version"] == ORDER_TICKET_SHAPE_VERSION == 6
    assert schedule["commission"]["tier"] == "under"
    assert schedule["commission"]["fee_eur"] == 0.0
    assert schedule["commission"]["contradicts_observed_fee"] is True
    # Le frais servi reste l'OBSERVÉ, pas celui du barème.
    assert out["order_fee"]["observed_fee_eur"] == 0.997
    assert out["order_fee"]["basis"] == "observed"


def test_the_conversion_leg_needs_TWO_declared_currencies():
    base = [_order(1)]
    sans = compute_order_ticket(base, 50.0, month="2026-03")["published_schedule"]
    assert sans["fx_conversion"]["applies"] is None
    assert sans["fx_conversion"]["fee_eur"] is None
    assert (
        sans["fx_conversion"]["unavailable_reason"]
        == "account_or_order_currency_not_declared"
    )

    meme = compute_order_ticket(
        base, 50.0, month="2026-03", account_currency="EUR", order_currency="EUR"
    )["published_schedule"]
    assert meme["fx_conversion"]["applies"] is False
    assert meme["fx_conversion"]["fee_eur"] is None
    assert meme["fx_conversion"]["unavailable_reason"] == "same_currency_no_conversion"

    change = compute_order_ticket(
        base, 50.0, month="2026-03", account_currency="EUR", order_currency="USD"
    )["published_schedule"]
    assert change["fx_conversion"]["applies"] is True
    assert change["fx_conversion"]["fee_eur"] == 0.25  # 50 x 0,5 %
    assert change["fx_conversion"]["is_lower_bound"] is True
    assert change["fx_conversion"]["bid_ask_published"] is False
    # Nous n'avons pas le calendrier de change : la règle du week-end est
    # servie sans être évaluée, jamais devinée.
    assert change["fx_conversion"]["weekend_rule_evaluated"] is False


def test_the_two_break_even_amounts_are_served_side_by_side():
    out = compute_order_ticket([_order(1)], 50.0, month="2026-03")
    fee = out["order_fee"]
    assert fee["break_even_amount_eur"] == 99.7
    assert fee["break_even_amount_eur_with_conversion"] == 199.4
    assert fee["break_even_amount_eur_with_weekend_conversion"] == 498.5


def test_the_lower_bound_includes_the_schedule_and_the_verdict_stays_asymmetric():
    """`true` se conclut sur la borne basse ; `false` jamais."""
    out = compute_order_ticket(
        [_order(1)],
        150.0,
        month="2026-03",
        exchange="XLON",
        account_currency="EUR",
        order_currency="USD",
    )
    schedule = out["published_schedule"]
    # 0 EUR de commission + 0,75 EUR de change + 0,75 EUR de SDRT.
    assert schedule["total_eur"] == 1.5
    assert out["complete_cost_lower_bound_eur"] == 2.497
    assert out["complete_cost_lower_bound_ratio"] > FEE_LIMIT_RATIO
    assert out["limit_exceeded"] is True

    # Un montant assez gros : la borne basse passe sous la limite, et le verdict
    # reste `null` — il manque toujours le bid/ask de change.
    gros = compute_order_ticket([_order(1)], 5_000.0, month="2026-03")
    assert gros["limit_exceeded"] is None
    assert gros["limit_verdict_reason"] == "complete_cost_is_a_lower_bound"


def test_the_schedule_never_turns_an_absent_amount_into_a_zero_cost():
    out = compute_order_ticket([_order(1)], None, month="2026-03")
    schedule = out["published_schedule"]
    assert schedule["commission"]["fee_eur"] is None
    assert schedule["local_tax"]["unavailable_reason"] == "no_amount"
    assert schedule["total_eur"] is None
    assert out["complete_cost_lower_bound_ratio"] is None
    assert out["limit_exceeded"] is None


def test_the_turnover_is_read_from_the_account_and_the_month_is_an_input():
    """Le mois décide d'un palier : il doit être fixable par un test."""
    orders = [_order(1, date="2026-03-03"), _order(2, date="2026-04-03")]
    mars = compute_order_ticket(orders, 10.0, month="2026-03")["published_schedule"]
    avril = compute_order_ticket(orders, 10.0, month="2026-04")["published_schedule"]
    assert mars["commission"]["turnover_eur"] == 50.0
    assert avril["commission"]["turnover_eur"] == 50.0
    vide = compute_order_ticket(orders, 10.0, month="2026-05")["published_schedule"]
    assert vide["commission"]["turnover_eur"] == 0.0


def test_the_month_defaults_from_a_DATE_object_not_only_a_string():
    """`transactions.date` arrive de la base en `datetime.date`.

    La route passe toujours `month`, donc ce défaut n'aurait cassé qu'un
    appelant futur qui l'omet — et il aurait cassé par `TypeError`, pas par un
    chiffre faux. Trouvé en relisant le code, pas par un test rouge.
    """
    from datetime import date

    tx = _order(1)
    tx["date"] = date(2026, 3, 3)
    out = compute_order_ticket([tx], 50.0)
    assert out["published_schedule"]["commission"]["turnover_month"] == "2026-03"
    assert out["published_schedule"]["commission"]["turnover_eur"] == 50.0
