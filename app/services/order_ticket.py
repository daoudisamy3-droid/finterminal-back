"""Fiche d'ordre — le frais d'ordre OBSERVÉ et son montant d'équilibre (lot 8b-1).

CONSTAT, jamais conseil : la fiche dit ce que le compte réel a payé par ordre,
et à partir de quel montant ce frais passe sous le seuil de la cellule du lot
(« blocage frais > 1 % »). Elle ne dit pas s'il faut passer l'ordre.

TROIS DÉCISIONS QUE LA MESURE A IMPOSÉES (`docs/phase0/fiche-ordre.md`)
----------------------------------------------------------------------

**1. Le frais est OBSERVÉ, pas tarifé.** Sur les 19 ordres du compte réel, les
14 payés ont coûté 0,99 €, 1,00 € ou 1,01 € une fois convertis — un euro fixe.
La grille publiée de XTB est hors réseau de la session (`www.xtb.com` en
`CONNECT 403`) : le frais servi est la médiane de ce qui a été payé, et le dit
(`basis: "observed"`). Chaque ordre est d'abord RAPPROCHÉ, `quantité × prix ±
frais` retombant sur `net_cash_flow` au centime ; un ordre qui ne se recoupe
pas est écarté et nommé, jamais lu.

**2. Les ordres à frais nul ne sont pas expliqués.** Cinq achats en dollars à
montant rond n'ont rien payé, mais trois autres achats en dollars à montant
presque rond ont payé. La règle n'est lisible que dans la grille. Le ratio
servi est donc celui d'un ordre PAYÉ (`order_fee_ratio_if_paid`), et
`free_rule_known: false` le rappelle — supposer la gratuité serait inventer
une règle tarifaire.

**3. Le verdict ne se prononce que dans un sens.** Le coût complet ajoute la
conversion de change, qu'aucune table ne porte (Phase 0 §2 : deux lectures en
creux, −68 % et −45 %, impossibles). Le frais d'ordre seul est donc une borne
BASSE du coût complet : s'il dépasse 1 %, le coût complet aussi, et
`limit_exceeded` vaut `true`. S'il reste sous 1 %, le coût complet n'est pas
connu, et `limit_exceeded` vaut `null` — jamais `false`. Mesuré sur le compte
réel : 14 ordres payés sur 14 au-dessus de 1 %, équilibre à 99,70 €, aucun
ordre au-dessus de 87 €. Sans le montant d'équilibre, le blocage dirait « non »
sans dire à partir de combien ce serait « oui ».
"""

from __future__ import annotations

from statistics import median
from typing import Any, Sequence

from app.services import fee_schedule
from app.services.portfolio_engine import _fx_for

# v4 (lot 8c-1) : le barème publié, sous `published_schedule`, et le montant
# d'équilibre corrigé de la conversion. v3 était l'écart estimé, v2 la séance.
#
# v6 (D275) : `total_excluding_commission_eur` entre dans le barème servi, et le
# plancher du coût complet ne compte plus la commission DEUX FOIS. Le payload
# change de forme, et surtout `fee_limit.exceeded` peut changer de valeur :
# mesuré, un `true` était concluable sous la limite (1,1000 % servi contre
# 0,9000 % réel). Ce payload n'est pas caché — la version date le contrat.
ORDER_TICKET_SHAPE_VERSION = 6

# Le seuil de la cellule du lot 8 : « blocage frais > 1 % ».
FEE_LIMIT_RATIO = 0.01

# Un centime d'arrondi de saisie, pas davantage — la tolérance de la Phase 0.
# Ce n'est PAS la 12e garde de la saisie (`_NET_CASH_FLOW_TOLERANCE_*`, 5 % ou
# 2 unités) : celle-là refuse les fautes de signe, celle-ci décide si une ligne
# est assez juste pour qu'on y LISE un frais. Mesuré le 2026-11-09 : écart
# maximal 0,0078 USD sur les 19 ordres réels, aucun écarté.
RECONCILIATION_TOLERANCE = 0.011

# Ce que le coût complet devrait contenir et que la fiche ne sait TOUJOURS pas
# servir. Le lot 8c-1 en retire `published_fee_schedule` (le barème est déposé
# et transcrit) et `fx_conversion` (son taux est publié), et nomme à leur place
# les trois manques que le barème lui-même laisse ouverts — chacun mesuré dans
# `docs/phase0/cout-complet-ordre.md`.
MISSING_COMPONENTS = [
    # Les 0,5 % de majoration s'ajoutent à un bid/ask que le barème ne publie
    # nulle part : le coût de change reste une borne basse.
    "fx_bid_ask_spread",
    # Le barème prévoit 0 EUR de commission sur ce compte, 14 ordres sur 19 ont
    # payé un euro, et 5 de ces désaccords sont POSTÉRIEURS à sa date. Ticket
    # d'arbitrage #209.
    "order_fee_line_unexplained",
    # Les trois TTF ne mordent qu'au-delà d'un seuil de capitalisation renvoyant
    # à une liste nominative publiée par l'administration, et leur assiette est
    # l'acquisition NETTE du jour, qu'un ordre isolé ne peut pas calculer.
    "net_acquisition_basis_for_financial_transaction_taxes",
]


def _reconcile(tx: dict[str, Any]) -> tuple[dict[str, Any] | None, str | None]:
    """Rend (ordre lu, None) ou (None, raison de l'écart)."""
    quantity, price = tx.get("quantity"), tx.get("unit_price")
    fees, net = tx.get("fees"), tx.get("net_cash_flow")
    if quantity is None or price is None or fees is None:
        return None, "quantité, prix ou frais absent"
    if net is None:
        return None, "net_cash_flow absent : le frais ne se recoupe pas"
    fx = _fx_for(tx)
    if fx is None:
        return None, "fx_rate_to_eur absent : le frais ne se convertit pas"
    gross = quantity * price
    sign = -1 if tx["transaction_type"] == "BUY" else 1
    gap = sign * gross - fees - net
    if abs(gap) > RECONCILIATION_TOLERANCE:
        return None, f"écart de rapprochement {gap:+.4f} {tx.get('currency')}"
    return {
        "id": tx.get("id"),
        "date": tx.get("date"),
        "fee_eur": fees * fx,
        "gross_eur": gross * fx,
    }, None


def _published_schedule(
    orders: Sequence[dict[str, Any]],
    amount_eur: float | None,
    month: str,
    exchange: str | None,
    account_currency: str | None,
    order_currency: str | None,
) -> dict[str, Any]:
    """Le coût qu'annonce le barème publié — à CÔTÉ du frais observé.

    Trois composantes, trois régimes de `null` distincts, et aucun n'est zéro :

    - **la commission** se calcule toujours : le chiffre d'affaires du mois
      calendaire se lit dans `transactions`, et le palier en découle. Sur ce
      compte il rend 0 EUR, ce que le relevé contredit (`#209`) ;
    - **la conversion** exige DEUX devises déclarées. La donnée ne dit pas si un
      ordre a été converti — les versements du compte sont en euros ET en
      dollars — donc la devise du compte est déclarée, comme la place l'est
      depuis le lot 8b-2. Non déclarée ⇒ `null` nommé, jamais zéro ;
    - **la taxe locale** exige une place déclarée dont le barème porte une
      ligne. « Aucune ligne » et « taux nul » sortent différemment.
    """
    turnover = fee_schedule.monthly_turnover_eur(orders, month)
    tier = fee_schedule.commission_tier(turnover)
    commission = (
        fee_schedule.commission_eur(amount_eur, turnover)
        if amount_eur is not None
        else None
    )

    converts: bool | None
    if account_currency is None or order_currency is None:
        converts, fx_reason = None, "account_or_order_currency_not_declared"
    else:
        converts = account_currency != order_currency
        fx_reason = None if converts else "same_currency_no_conversion"
    fx_fee = (
        amount_eur * fee_schedule.FX_MARKUP
        if converts and amount_eur is not None
        else None
    )
    tax, tax_reason = (
        fee_schedule.local_tax_eur(exchange, amount_eur)
        if amount_eur is not None
        else (None, "no_amount")
    )

    known = [c for c in (commission, fx_fee, tax) if c is not None]
    # D275 : le total SANS la commission, et il existe pour une raison précise.
    # Le plancher du coût complet additionnait le frais OBSERVÉ et ce total-ci
    # commission comprise, donc il comptait la commission DEUX FOIS — une fois
    # comme payée, une fois comme barémée. Les deux chiffres estiment le MÊME
    # poste. Servir la décomposition plutôt que la recalculer ailleurs : le
    # plancher se vérifie alors depuis le payload, comme les trois composantes
    # de la liquidité nette.
    hors_commission = [c for c in (fx_fee, tax) if c is not None]
    return {
        "source": fee_schedule.SOURCE,
        "commission": {
            "turnover_month": month,
            "turnover_eur": round(turnover, 2),
            "threshold_eur": fee_schedule.TURNOVER_THRESHOLD_EUR,
            "tier": tier,
            "rate": (
                fee_schedule.COMMISSION_UNDER
                if tier == "under"
                else fee_schedule.COMMISSION_OVER
            ),
            "minimum_eur": (
                0.0 if tier == "under" else fee_schedule.COMMISSION_OVER_MIN_EUR
            ),
            "fee_eur": round(commission, 4) if commission is not None else None,
            # Le barème dit 0 EUR là où le compte a payé un euro : on le nomme
            # dans le payload plutôt que de laisser croire à un accord.
            "contradicts_observed_fee": tier == "under",
        },
        "fx_conversion": {
            "markup": fee_schedule.FX_MARKUP,
            "markup_weekend_and_holidays": fee_schedule.FX_MARKUP_WEEKEND,
            "account_currency": account_currency,
            "order_currency": order_currency,
            "applies": converts,
            "fee_eur": round(fx_fee, 4) if fx_fee is not None else None,
            "unavailable_reason": fx_reason,
            # La majoration s'ajoute à un bid/ask non publié : borne basse.
            "is_lower_bound": True,
            "bid_ask_published": False,
            # Le barème applique le taux majoré hors heures de cotation des
            # devises ; nous n'avons pas le calendrier de change, donc la règle
            # est servie sans être évaluée plutôt que devinée.
            "weekend_rule_evaluated": False,
        },
        "local_tax": {
            "exchange": exchange,
            "rate_on_buy": (
                fee_schedule.LOCAL_TAX_ON_BUY.get(exchange)
                if exchange is not None
                else None
            ),
            "fee_eur": round(tax, 4) if tax is not None else None,
            "unavailable_reason": tax_reason,
            "rates_needing_an_official_list": fee_schedule.TAX_NEEDS_OFFICIAL_LIST,
        },
        "total_eur": round(sum(known), 4) if known else None,
        "total_excluding_commission_eur": (
            round(sum(hors_commission), 4) if hors_commission else None
        ),
    }


def compute_order_ticket(
    transactions: Sequence[dict[str, Any]],
    amount_eur: float | None,
    session: dict[str, Any] | None = None,
    spread: dict[str, Any] | None = None,
    month: str | None = None,
    exchange: str | None = None,
    account_currency: str | None = None,
    order_currency: str | None = None,
) -> dict[str, Any]:
    """Frais d'ordre observé, montant d'équilibre, verdict sur `amount_eur`,
    la séance de la place (`market_session.compute_session`) et l'écart estimé
    (`spread_edge.estimate_spread`), chacun tel que son module le rend.

    **L'écart n'entre PAS dans le verdict**, et c'est délibéré : `limit_ratio`
    est le seuil de la cellule du lot sur le FRAIS D'ORDRE, et l'écart est une
    ESTIMATION avec une bande de ±19 % à 0,50 %. L'additionner au frais ferait
    franchir ou non le seuil selon le bruit de l'estimateur. Il est servi à
    côté, avec sa bande ; `missing_components` continue de nommer ce que le
    coût complet n'a pas.
    """
    orders: list[dict[str, Any]] = []
    excluded: list[dict[str, Any]] = []
    for tx in transactions:
        if tx.get("transaction_type") not in ("BUY", "SELL"):
            continue
        order, reason = _reconcile(tx)
        if order is None:
            excluded.append({"id": tx.get("id"), "reason": reason})
        else:
            orders.append(order)

    paid = [o for o in orders if o["fee_eur"] > 0]
    observed = median(o["fee_eur"] for o in paid) if paid else None
    dates = sorted(o["date"] for o in orders if o["date"])

    fee_block = {
        "basis": "observed",
        "observed_fee_eur": round(observed, 4) if observed is not None else None,
        "observed_fee_eur_values": sorted({round(o["fee_eur"], 2) for o in paid}),
        "orders_reconciled": len(orders),
        "orders_paid": len(paid),
        "orders_free": len(orders) - len(paid),
        "free_rule_known": False,
        "orders_excluded": excluded,
        "paid_orders_over_limit": sum(
            1 for o in paid if o["fee_eur"] > FEE_LIMIT_RATIO * o["gross_eur"]
        ),
        "first_order_date": dates[0] if dates else None,
        "last_order_date": dates[-1] if dates else None,
        "break_even_amount_eur": (
            round(observed / FEE_LIMIT_RATIO, 2) if observed is not None else None
        ),
        # Lot 8c-1 : une majoration PROPORTIONNELLE mange la limite au lieu de
        # s'ajouter au frais. À 0,5 % il ne reste que 0,5 % pour absorber l'euro
        # fixe, donc le seuil DOUBLE ; il quintuple à 0,8 %. Servir le seul
        # équilibre « frais nu » annoncerait un ordre sous la limite alors qu'il
        # la franchit.
        "break_even_amount_eur_with_conversion": (
            round(
                fee_schedule.break_even_eur(
                    observed, FEE_LIMIT_RATIO, fee_schedule.FX_MARKUP
                ),
                2,
            )
            if observed is not None
            else None
        ),
        "break_even_amount_eur_with_weekend_conversion": (
            round(be, 2)
            if observed is not None
            and (
                be := fee_schedule.break_even_eur(
                    observed, FEE_LIMIT_RATIO, fee_schedule.FX_MARKUP_WEEKEND
                )
            )
            is not None
            else None
        ),
    }

    ratio = (
        observed / amount_eur
        if observed is not None and amount_eur is not None
        else None
    )
    schedule = _published_schedule(
        orders,
        amount_eur,
        # `str(...)` et non une coupe directe : `transactions.date` arrive de la
        # base en `datetime.date`, qui ne se tranche pas. La route passe
        # toujours `month`, donc ce défaut n'aurait cassé qu'un appelant futur —
        # et seulement celui qui ne le passe pas.
        month or (str(dates[-1])[:7] if dates else "—"),
        exchange,
        account_currency,
        order_currency,
    )
    # La BORNE BASSE du coût complet : le frais observé, plus ce que le barème
    # chiffre. Elle ne peut que monter — le bid/ask de change et les TTF à liste
    # officielle s'y ajouteraient. Donc `true` se conclut, `false` jamais.
    #
    # D275 : LA COMMISSION ÉTAIT COMPTÉE DEUX FOIS. `schedule["total_eur"]`
    # contient déjà une commission, et `observed` EST la commission payée sur
    # l'ordre : les additionner compte le même poste deux fois. Sous les
    # 100 000 EUR de chiffre d'affaires mensuel le barème chiffre 0 EUR
    # (`COMMISSION_UNDER`), donc la somme était juste PAR ACCIDENT — le défaut
    # est latent sur ce compte et mord quand le portefeuille grossit. Mesuré :
    # 10 EUR de trop sur un ordre de 10 000 EUR à 100 000 EUR de CA, 200 EUR de
    # trop sur 100 000 EUR à 500 000 EUR de CA.
    #
    # Et il INVERSAIT la garantie écrite trois lignes plus haut : un plancher
    # SURESTIMÉ rend `exceeded: true` concluable à tort. Mesuré, le cas existe —
    # 150 000 EUR de CA, un ordre de 50 000 EUR, 200 EUR observés : 1,1000 %
    # servi contre 0,9000 % réel, donc un dépassement affirmé sous la limite.
    #
    # `max` et non une moyenne ni un choix : les deux chiffres sont chacun une
    # borne basse de la MÊME commission — l'un est ce qui a été payé, l'autre ce
    # que le barème réclame — donc leur maximum est la borne basse du poste, et
    # le plancher ne peut toujours que monter.
    commission_floor = max(
        observed or 0.0, schedule["commission"]["fee_eur"] or 0.0
    )
    floor_eur = commission_floor + (
        schedule["total_excluding_commission_eur"] or 0.0
    )
    floor_ratio = (
        floor_eur / amount_eur if amount_eur is not None and observed is not None else None
    )
    exceeded = True if floor_ratio is not None and floor_ratio > FEE_LIMIT_RATIO else None
    if exceeded:
        verdict_reason = None
    elif floor_ratio is None:
        verdict_reason = "no_amount" if observed is not None else "no_paid_order"
    else:
        verdict_reason = "complete_cost_is_a_lower_bound"
    return {
        "shape_version": ORDER_TICKET_SHAPE_VERSION,
        "limit_ratio": FEE_LIMIT_RATIO,
        "amount_eur": amount_eur,
        "order_fee": fee_block,
        "order_fee_ratio_if_paid": round(ratio, 6) if ratio is not None else None,
        "cost_scope": "observed_order_fee_plus_published_schedule",
        "published_schedule": schedule,
        "complete_cost_lower_bound_eur": (
            round(floor_eur, 4) if observed is not None else None
        ),
        "complete_cost_lower_bound_ratio": (
            round(floor_ratio, 6) if floor_ratio is not None else None
        ),
        "missing_components": MISSING_COMPONENTS,
        # Borne basse : `true` se conclut, `false` ne se conclut jamais.
        "limit_exceeded": exceeded,
        "limit_verdict_reason": verdict_reason,
        "unavailable_reason": "no_paid_order" if observed is None else None,
        "session": session,
        "spread": spread,
    }
