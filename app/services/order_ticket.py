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

from app.services.portfolio_engine import _fx_for

# v3 (lot 8b-3) : l'écart estimé, sous `spread`. v2 était la séance de la place.
ORDER_TICKET_SHAPE_VERSION = 3

# Le seuil de la cellule du lot 8 : « blocage frais > 1 % ».
FEE_LIMIT_RATIO = 0.01

# Un centime d'arrondi de saisie, pas davantage — la tolérance de la Phase 0.
# Ce n'est PAS la 12e garde de la saisie (`_NET_CASH_FLOW_TOLERANCE_*`, 5 % ou
# 2 unités) : celle-là refuse les fautes de signe, celle-ci décide si une ligne
# est assez juste pour qu'on y LISE un frais. Mesuré le 2026-11-09 : écart
# maximal 0,0078 USD sur les 19 ordres réels, aucun écarté.
RECONCILIATION_TOLERANCE = 0.011

# Ce que le coût complet devrait contenir et que la fiche ne sait pas servir.
MISSING_COMPONENTS = ["fx_conversion", "published_fee_schedule"]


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


def compute_order_ticket(
    transactions: Sequence[dict[str, Any]],
    amount_eur: float | None,
    session: dict[str, Any] | None = None,
    spread: dict[str, Any] | None = None,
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
    }

    ratio = (
        observed / amount_eur
        if observed is not None and amount_eur is not None
        else None
    )
    exceeded = True if ratio is not None and ratio > FEE_LIMIT_RATIO else None
    if exceeded:
        verdict_reason = None
    elif ratio is None:
        verdict_reason = "no_amount" if observed is not None else "no_paid_order"
    else:
        verdict_reason = "complete_cost_unknown"
    return {
        "shape_version": ORDER_TICKET_SHAPE_VERSION,
        "limit_ratio": FEE_LIMIT_RATIO,
        "amount_eur": amount_eur,
        "order_fee": fee_block,
        "order_fee_ratio_if_paid": round(ratio, 6) if ratio is not None else None,
        "cost_scope": "order_fee_only",
        "missing_components": MISSING_COMPONENTS,
        # Borne basse : `true` se conclut, `false` ne se conclut jamais.
        "limit_exceeded": exceeded,
        "limit_verdict_reason": verdict_reason,
        "unavailable_reason": "no_paid_order" if observed is None else None,
        "session": session,
        "spread": spread,
    }
