"""Moteur de calcul des positions de portefeuille.

Module volontairement SANS dépendance externe (stdlib uniquement) : il prend
la liste brute des transactions et calcule positions ouvertes, clôturées,
P&L et dividendes. C'est le cœur testable du module Portfolio.

Méthode : PMP (Prix Moyen Pondéré), frais inclus dans le coût.
- ACHAT  : qty += q ; cost_basis += q*prix + frais ; PRU = cost_basis / qty
- VENTE  : PRU des restantes inchangé ; realized += (q*prix - frais) - PRU*q
- DIVIDENDE : accumulé séparément, n'affecte ni qty ni PRU.

Les transactions sont la seule source de vérité : rien n'est stocké en dur.
"""

from __future__ import annotations

import logging
from collections import defaultdict
from datetime import date, datetime
from typing import Any

logger = logging.getLogger(__name__)

_EPS = 1e-9


def _as_date(value: Any) -> date:
    """Normalise une date (objet date/datetime ou string JJ/MM/AAAA ou ISO)."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        s = value.strip()
        for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d"):
            try:
                return datetime.strptime(s, fmt).date()
            except ValueError:
                continue
        try:
            return datetime.fromisoformat(s).date()
        except ValueError:
            pass
    raise ValueError(f"Date invalide : {value!r}")


def _fx_for(tx: dict[str, Any]) -> float | None:
    """Taux de conversion devise native -> EUR pour une transaction.

    EUR -> 1.0 ; sinon on prend fx_rate_to_eur (peut être None si non fourni).
    """
    currency = (tx.get("currency") or "").upper()
    if currency == "EUR":
        return 1.0
    return tx.get("fx_rate_to_eur")


def _num(value: Any, default: float = 0.0) -> float:
    if value is None:
        return default
    return float(value)


def compute_positions(transactions: list[dict[str, Any]]) -> dict[str, Any]:
    """Calcule les positions ouvertes/clôturées à partir des transactions.

    Retourne {"open_positions": [...], "closed_positions": [...]}.
    Chaque position contient quantity_held, pru, total_invested_native,
    realized_pnl_native, dividends_received_native, currency, weighted_fx_rate,
    status, et les métadonnées (company, isin).
    """
    by_ticker: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for tx in transactions:
        by_ticker[tx["ticker"]].append(tx)

    open_positions: list[dict[str, Any]] = []
    closed_positions: list[dict[str, Any]] = []

    for ticker, txs in by_ticker.items():
        txs_sorted = sorted(txs, key=lambda x: _as_date(x["date"]))

        qty = 0.0
        cost_basis = 0.0  # coût total net des actions détenues (devise native, frais inclus)
        fx_cost = 0.0  # somme(coût_achat_i * fx_i) pour la portion détenue
        fx_known = True  # False dès qu'un achat USD n'a pas de fx connu
        realized = 0.0
        dividends = 0.0
        company: str | None = None
        currency: str | None = None
        isin: str | None = None

        for tx in txs_sorted:
            ttype = str(tx.get("transaction_type", "")).upper()
            company = tx.get("company") or company
            currency = tx.get("currency") or currency
            isin = tx.get("isin") or isin
            fee = _num(tx.get("fees"))

            if ttype == "BUY":
                q = _num(tx.get("quantity"))
                price = _num(tx.get("unit_price"))
                buy_cost = q * price + fee
                qty += q
                cost_basis += buy_cost
                fx = _fx_for(tx)
                if fx is None:
                    fx_known = False
                else:
                    fx_cost += buy_cost * fx

            elif ttype == "SELL":
                q = _num(tx.get("quantity"))
                price = _num(tx.get("unit_price"))
                pru = cost_basis / qty if qty > _EPS else 0.0
                proceeds = q * price - fee
                cost_of_sold = pru * q
                realized += proceeds - cost_of_sold
                if qty > _EPS:
                    frac = q / qty
                    fx_cost -= fx_cost * frac
                cost_basis -= cost_of_sold
                qty -= q
                if abs(qty) < 1e-6:
                    qty = 0.0
                    cost_basis = 0.0
                    fx_cost = 0.0

            elif ttype == "DIVIDEND":
                amount = tx.get("dividend_amount")
                if amount is None:
                    amount = tx.get("net_cash_flow")
                dividends += _num(amount)

            else:
                logger.warning("Type de transaction inconnu ignoré : %r", ttype)

        if qty > _EPS:
            pru = cost_basis / qty
        else:
            pru = 0.0

        if currency and currency.upper() == "EUR":
            weighted_fx: float | None = 1.0
        elif cost_basis > _EPS and fx_known and fx_cost > _EPS:
            weighted_fx = fx_cost / cost_basis
        else:
            weighted_fx = None

        position = {
            "ticker": ticker,
            "company": company,
            "isin": isin,
            "currency": currency,
            "quantity_held": qty,
            "pru": pru,
            "total_invested_native": cost_basis,
            "realized_pnl_native": realized,
            "dividends_received_native": dividends,
            "weighted_fx_rate": weighted_fx,
            "status": "OPEN" if qty > _EPS else "CLOSED",
        }

        logger.info(
            "Position %s : qty=%.8f PRU=%.4f investi=%.2f realized=%.2f div=%.2f [%s]",
            ticker,
            qty,
            pru,
            cost_basis,
            realized,
            dividends,
            position["status"],
        )

        if qty > _EPS:
            open_positions.append(position)
        else:
            closed_positions.append(position)

    return {"open_positions": open_positions, "closed_positions": closed_positions}
