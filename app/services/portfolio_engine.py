"""Moteur de calcul des positions de portefeuille.

Module volontairement SANS dépendance externe (stdlib uniquement) : il prend
la liste brute des transactions et calcule positions ouvertes, clôturées,
P&L et dividendes. C'est le cœur testable du module Portfolio.

Méthode : PMP (Prix Moyen Pondéré), frais inclus dans le coût.
- ACHAT  : qty += q ; cost_basis += q*prix + frais ; PRU = cost_basis / qty
- VENTE  : PRU des restantes inchangé ; realized += (q*prix - frais) - PRU*q
- DIVIDENDE : accumulé séparément, n'affecte ni qty ni PRU.

Les transactions sont la seule source de vérité : rien n'est stocké en dur.

## Splits — deux bases de nombre d'actions qui ne doivent pas se rencontrer

`transactions.quantity` est la quantité du JOUR DE L'ORDRE. Les séries de prix
de yfinance sont **rétro-ajustées sur la base d'aujourd'hui, sur TOUTE leur
longueur**. Multiplier l'une par l'autre donne une valorisation divisée par le
ratio du split dès qu'un split est intervenu entre les deux dates.

Mesuré (`docs/phase0/phase0_portefeuille.md` §3.2) — CRWD, split 4:1 le
2026-07-02 :

| | |
|---|---|
| prix de transaction saisi le 2026-03-03 | 386,61 |
| clôture servie **aujourd'hui** pour ce même 2026-03-03 | 97,8550 |
| rapport | 3,951 — le ratio du split |

Sur la ligne réelle : **12,28 $ servis au lieu de 49,11 $.** Aucune position
ouverte n'a subi de split depuis son achat, donc le défaut ne mordait pas — il
attendait. La courbe d'historique, elle, était déjà **29,5 % trop basse** sur
ses deux premiers points.

**La règle de correction n'est pas celle qu'on écrit d'instinct.** On multiplie
la quantité par le produit de **TOUS** les splits postérieurs à la date de la
transaction, **quelle que soit la date évaluée** — la série étant rétro-ajustée
sur toute sa longueur, le facteur ne dépend pas du point où on la lit. La
version naïve `if date_tx < date_split <= date_évaluée` corrige **0 point** sur
un portefeuille où 2 le sont réellement ; elle a été écrite, mesurée fausse, et
c'est pour ça qu'elle est nommée ici.

**Le coût, lui, ne s'ajuste PAS.** Ce qui a été payé est un fait : `q_brute ×
prix_brut + frais`, dans la base d'origine. Seul le nombre d'actions détenues
change de base. Le PRU se divise donc mécaniquement par le facteur — ce qui est
exactement ce qu'un split fait au prix de revient unitaire — et le P&L réalisé
est **inchangé**, ce qu'un test verrouille : un split ne crée ni ne détruit de
richesse.
"""

from __future__ import annotations

import logging
from collections import defaultdict
from datetime import date, datetime
from typing import Any

logger = logging.getLogger(__name__)

_EPS = 1e-9

# Type du plan de splits : ticker -> [(date d'effet, ratio), ...].
SplitMap = dict[str, list[tuple[date, float]]]


def parse_splits(raw: dict[str, Any] | None) -> list[tuple[date, float]]:
    """`{"2026-07-02 00:00:00-04:00": 4.0}` -> `[(date(2026,7,2), 4.0)]`.

    Forme rendue par `YFinanceService.get_splits`, qui stringifie l'index d'une
    Series pandas — donc horodaté dans le fuseau de la place. Seul le JOUR
    compte : un split prend effet à l'ouverture, et comparer un instant à une
    date de transaction ferait dépendre le résultat du fuseau de cotation.

    Ratios ininterprétables ou ≤ 0 écartés en silence plutôt que remontés en
    erreur : un plan de splits partiel vaut mieux qu'une valorisation refusée,
    et le seul effet d'une entrée écartée est de ne pas corriger — soit le
    comportement d'avant ce module.
    """
    if not raw:
        return []
    out: list[tuple[date, float]] = []
    for key, value in raw.items():
        try:
            ratio = float(value)
            if ratio <= 0:
                continue
            out.append((datetime.fromisoformat(str(key)).date(), ratio))
        except (TypeError, ValueError):
            logger.debug("Split ininterprétable, ignoré : %r -> %r", key, value)
    return sorted(out)


def split_factor(splits: list[tuple[date, float]] | None, since: date) -> float:
    """Produit des ratios de split postérieurs à `since`. `1.0` si aucun.

    STRICTEMENT postérieurs : un ordre passé le jour même de l'effet du split
    l'est déjà dans la base neuve — c'est le prix de ce jour, déjà divisé, qui
    a servi à le remplir.
    """
    factor = 1.0
    for effective, ratio in splits or []:
        if effective > since:
            factor *= ratio
    return factor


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


def compute_positions(
    transactions: list[dict[str, Any]], splits: SplitMap | None = None
) -> dict[str, Any]:
    """Calcule les positions ouvertes/clôturées à partir des transactions.

    Retourne {"open_positions": [...], "closed_positions": [...]}.
    Chaque position contient quantity_held, pru, total_invested_native,
    realized_pnl_native, dividends_received_native, currency, weighted_fx_rate,
    split_adjusted, status, et les métadonnées (company, isin).

    `splits` est OPTIONNEL et vaut `None` par défaut — le module reste stdlib
    pur et ne va rien chercher lui-même. Sans plan de splits, le calcul est
    exactement celui d'avant : les quantités restent dans leur base d'origine.
    C'est à l'appelant qui multiplie ces quantités par un prix rétro-ajusté de
    fournir le plan, et `split_adjusted` dit par ligne s'il l'a fait.

    La clé de `splits` est le ticker PORTEFEUILLE (`AIXA`), pas le symbole de
    cotation (`AIXA.DE`) : c'est l'appelant qui résout, comme il le fait déjà
    pour les prix.
    """
    # LES VERSEMENTS SONT ÉCARTÉS AVANT LE GROUPEMENT, et c'est l'ordre qui
    # compte, pas le filtre.
    #
    # Un dépôt n'achète aucun titre, mais `transactions.ticker` est NOT NULL —
    # il en porte donc un conventionnel (`CASH`). Le laisser entrer dans
    # `by_ticker` créerait une clé, donc une position, et la boucle en sortirait
    # une ligne à zéro action, zéro coût, statut CLOSED. Mesuré avant ce
    # correctif sur un type inconnu : « CASH / Versement / +0,00 € » s'affichait
    # dans le bloc des positions clôturées de la page.
    #
    # Filtrer APRÈS coup ne suffirait pas : la position existerait déjà, et il
    # faudrait la reconnaître pour la retirer — c'est-à-dire refaire à
    # l'envers ce que ce `continue` évite.
    by_ticker: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for tx in transactions:
        if str(tx.get("transaction_type", "")).upper() == "DEPOSIT":
            continue
        by_ticker[tx["ticker"]].append(tx)

    open_positions: list[dict[str, Any]] = []
    closed_positions: list[dict[str, Any]] = []

    for ticker, txs in by_ticker.items():
        txs_sorted = sorted(txs, key=lambda x: _as_date(x["date"]))
        ticker_splits = (splits or {}).get(ticker) or []
        split_adjusted = False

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

            # Facteur de split de CETTE transaction : deux lots du même titre
            # de part et d'autre d'un split n'ont pas le même. Le calculer par
            # position au lieu de par transaction serait faux dès le second lot.
            factor = split_factor(ticker_splits, _as_date(tx["date"]))
            if factor != 1.0:
                split_adjusted = True

            if ttype == "BUY":
                q_paid = _num(tx.get("quantity"))
                price = _num(tx.get("unit_price"))
                # Le coût est un FAIT, dans la base d'origine : quantité brute
                # × prix brut. Seul le nombre d'actions détenues change de base.
                buy_cost = q_paid * price + fee
                q = q_paid * factor
                qty += q
                cost_basis += buy_cost
                fx = _fx_for(tx)
                if fx is None:
                    fx_known = False
                else:
                    fx_cost += buy_cost * fx

            elif ttype == "SELL":
                q_paid = _num(tx.get("quantity"))
                price = _num(tx.get("unit_price"))
                q = q_paid * factor
                pru = cost_basis / qty if qty > _EPS else 0.0
                # Idem à la vente : l'encaissement est brut, les actions
                # retirées sont ajustées. Les deux facteurs se compensent quand
                # achat et vente encadrent le même split, d'où un P&L réalisé
                # rigoureusement inchangé — verrouillé par un test.
                proceeds = q_paid * price - fee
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
            # `False` dit « aucun split à appliquer », pas « on n'a pas
            # regardé » — l'appelant sait s'il a fourni un plan, et un tri-état
            # ici ferait porter au payload une information qui appartient à
            # l'appel. Ce que la ligne doit dire, c'est si SES quantités ont
            # changé de base.
            "split_adjusted": split_adjusted,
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
