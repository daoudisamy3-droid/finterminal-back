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
import math
from collections import defaultdict
from datetime import date, datetime
from typing import Any

logger = logging.getLogger(__name__)

_EPS = 1e-9

# Un ordre dont le brut est nul (ou absent) n'a pas de ratio de frais : la
# division n'a pas de sens, et servir `0` ou `inf` inventerait une mesure. Le
# seuil borne le bruit flottant, pas le montant — un ordre de 0,03 $ est réel,
# et son ratio de 3 829,50 % l'est aussi.
_MIN_GROSS_FOR_RATIO = 1e-9

# Les types qui portent un TITRE, et eux seuls. Tout le reste — `DEPOSIT`,
# `WITHDRAWAL`, `FX_CONVERSION_OUT`/`_IN` (D65-2a) — est un mouvement de
# trésorerie : il n'a pas de ticker qui cote, pas de position, pas de split et
# pas de calendrier de dividendes.
#
# **C'est une liste BLANCHE, et c'est tout son sens.** Trois filtres du dépôt
# s'écrivaient `!= "DEPOSIT"` (`compute_positions` et deux dans
# `portfolio_service`). C'était juste tant qu'il n'existait qu'un seul type
# non-titre, et faux à la minute où un cinquième type est apparu : un retrait
# fabriquait une position fantôme et partait demander ses splits à yfinance
# sous le ticker `CASH`. Une liste noire est un filtre qui devient faux tout
# seul ; une liste blanche exige qu'on vienne l'ouvrir.
SECURITY_TYPES: frozenset[str] = frozenset({"BUY", "SELL", "DIVIDEND"})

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


# Sous ce rapport, une division se confond avec un écart de séance (`5606.KL`,
# 42 pour 41) : le saut du cours ne la prouve pas.
_MIN_JUDGED_SPLIT = 1.1


def split_scale_known(
    events: list[dict[str, Any]],
    applied: list[tuple[date, float]] | None,
    *,
    since: date,
    traded_at: float | None,
    price: float,
    previous: float | None,
) -> bool:
    """Le cours est-il à l'échelle de la quantité ? `False` : rien ne le prouve.

    `events` vient de `get_split_events`, `applied` est le plan qui a servi à la
    quantité. Mesuré le 2026-12-08 (`docs/phase0/division-echelle.md`) : Yahoo ne
    change pas le cours à l'instant de la division mais au premier échange, des
    heures avant (`0SZ.SG`) ou pas du tout de la journée (`0SZ.F`).

    - Division appliquée : il faut un échange postérieur à son instant. Sans lui,
      `0SZ.F` (cours ancien) et `0SZ.SG` (cours regroupé) ont la même cotation.
    - Division à venir : le cours est l'ancien, sauf si retirer le rapport le
      rapproche de la veille.
    """
    days = {day for day, _ in applied or []}
    for event in events:
        day = datetime.fromisoformat(event["day"]).date()
        if day <= since:
            continue
        if day in days:
            if traded_at is not None and traded_at < event["at"]:
                return False
        elif previous:
            step = abs(math.log(event["ratio"]))
            move = abs(math.log(price / previous))
            if step >= math.log(_MIN_JUDGED_SPLIT) and abs(move - step) < move:
                return False
    return True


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


def _lire_devise(tx: dict[str, Any]) -> str | None:
    """La devise d'un ordre, ou `None`. JAMAIS la chaîne vide, JAMAIS `.upper()`.

    Pas de `.upper()` ici, et c'est délibéré : `GBp` et `GBP` ne diffèrent que
    par une minuscule, et c'est tout ce qui sépare un penny d'une livre. Une
    normalisation de casse à la lecture effacerait la seule chose qui permette
    de reconnaître une sous-unité (`currency_compare`, D273).
    """
    brute = tx.get("currency")
    if brute is None:
        return None
    texte = str(brute).strip()
    return texte or None


def compute_positions(
    transactions: list[dict[str, Any]], splits: SplitMap | None = None
) -> dict[str, Any]:
    """Calcule les positions ouvertes/clôturées à partir des transactions.

    Retourne {"open_positions": [...], "closed_positions": [...]}.
    Chaque position contient quantity_held, pru, total_invested_native,
    realized_pnl_native, realized_pnl_eur, dividends_received_native,
    dividends_received_eur, currency,
    weighted_fx_rate,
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
    #
    # Et le filtre est une liste BLANCHE, pas `!= "DEPOSIT"`. Il l'a été, et
    # c'était juste tant qu'il n'existait qu'un seul type non-titre : l'ajout
    # de `WITHDRAWAL` l'a rendu faux d'un coup — mesuré, un retrait sortait
    # « CASH / +0,00 € » dans les positions clôturées de la page, le défaut
    # exact que ce bloc décrit pour les versements. `and != "WITHDRAWAL"`
    # aurait refermé ce cas-là en reproduisant le défaut au type suivant.
    by_ticker: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for tx in transactions:
        if str(tx.get("transaction_type", "")).upper() not in SECURITY_TYPES:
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
        # Le réalisé en euros a ses propres accumulateurs : les flux de
        # `compute_all_lines_result`, chacun au change de son opération (D132).
        # `None` : un ordre dont il dépend n'a pas de taux.
        realized_eur: float | None = 0.0
        held_cost_eur: float | None = 0.0
        dividends = 0.0
        # D262/D266 : les dividendes AUSSI en euros, chacun au change de SON
        # jour de paiement. Mesuré sur le portefeuille réel le 2026-12-25 : le
        # résumé les convertissait au taux d'achat moyen pondéré de la ligne,
        # soit **-1,58 % sur RIO et +1,71 % sur EOG** — de signe opposé, donc
        # se compensant presque dans le total (-0,004 €) alors que chaque ligne
        # est fausse de 1,6 à 1,7 %. C'est la forme la plus discrète du chiffre
        # faux : un total juste par compensation.
        #
        # Et surtout, la MÊME réponse servait déjà les deux chiffres : les flux
        # du XIRR et `all_lines` prennent `_fx_for(tx)` depuis toujours. Un
        # dividende valait donc 0,567884 € dans une case et 0,558888 € dans une
        # autre, à trois lignes d'écart.
        dividends_eur: float | None = 0.0
        # Les frais, ENFIN COMPTÉS À PART. Ils sont dans `cost_basis` depuis le
        # premier jour — c'est la méthode PMP et elle est juste — mais une fois
        # dedans ils sont indiscernables du prix payé. Mesuré sur les 26
        # transactions réelles : 11,99 € de frais pour 327,94 € achetés bruts,
        # soit 3,66 %, et 43,9 % du résultat. Le premier levier de performance
        # d'un DCA à 150-250 €/mois, invisible partout.
        #
        # Deux accumulateurs et pas un : le brut est le dénominateur du ratio,
        # et le calculer en aval depuis `cost_basis - frais` échouerait sur les
        # lignes vendues, dont le coût des lots sortis a quitté `cost_basis`.
        fees_native = 0.0
        fees_eur = 0.0
        fees_fx_known = True
        gross_native = 0.0  # achats bruts, HORS frais
        gross_eur = 0.0
        gross_fx_known = True
        company: str | None = None
        currency: str | None = None
        #: D271 : toutes les devises d'ordre vues sur la ligne. Plus d'une ⇒
        #: les totaux NATIFS n'ont pas d'unité et sortent `null`.
        devises_vues: set[str] = set()
        isin: str | None = None

        for tx in txs_sorted:
            ttype = str(tx.get("transaction_type", "")).upper()
            company = tx.get("company") or company
            # D271 — LE PREMIER ORDRE NOMME LA LIGNE, PAS LE DERNIER.
            #
            # `currency = tx.get("currency") or currency` laissait gagner le
            # DERNIER ordre lu. Mesuré sur deux achats du même titre, 100 × 10
            # USD puis 50 × 11 EUR : `total_invested_native` sortait à
            # **1 550,0** — la somme BRUTE des deux — sous l'étiquette `EUR`,
            # avec un PRU de **10,33**, moyenne pondérée de dollars et d'euros.
            # Et rien dans le payload ne disait qu'il y avait eu deux devises.
            #
            # Le premier plutôt que le dernier parce qu'une ligne se nomme par
            # son ouverture : le dernier ordre peut être une vente partielle,
            # qui ne redéfinit pas la devise d'une position constituée.
            if currency is None:
                currency = _lire_devise(tx)
            devise_ordre = _lire_devise(tx)
            if devise_ordre is not None:
                devises_vues.add(devise_ordre)
            isin = tx.get("isin") or isin
            fee = _num(tx.get("fees"))
            # Le taux du JOUR DE L'ORDRE, pas le taux moyen pondéré de la
            # position : des frais payés en mars ne se convertissent pas au
            # change de la ligne telle qu'elle est aujourd'hui. C'est le même
            # raisonnement que `fx_cost`, appliqué à un montant qui a sa propre
            # date.
            tx_fx = _fx_for(tx)
            if fee:
                fees_native += fee
                if tx_fx is None:
                    fees_fx_known = False
                else:
                    fees_eur += fee * tx_fx

            # Facteur de split de CETTE transaction : deux lots du même titre
            # de part et d'autre d'un split n'ont pas le même. Le calculer par
            # position au lieu de par transaction serait faux dès le second lot.
            factor = split_factor(ticker_splits, _as_date(tx["date"]))
            if factor != 1.0:
                split_adjusted = True

            order_eur: float | None = None
            if ttype in ("BUY", "SELL") and tx_fx is not None:
                order_eur = typed_portfolio_cash_flows([tx])[0][0][1]

            if ttype == "BUY":
                q_paid = _num(tx.get("quantity"))
                price = _num(tx.get("unit_price"))
                # Le coût est un FAIT, dans la base d'origine : quantité brute
                # × prix brut. Seul le nombre d'actions détenues change de base.
                buy_cost = q_paid * price + fee
                q = q_paid * factor
                qty += q
                cost_basis += buy_cost
                held_cost_eur = (
                    held_cost_eur - order_eur
                    if held_cost_eur is not None and order_eur is not None
                    else None
                )
                gross_native += q_paid * price
                if tx_fx is None:
                    fx_known = False
                    gross_fx_known = False
                else:
                    fx_cost += buy_cost * tx_fx
                    gross_eur += q_paid * price * tx_fx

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
                # Prix moyen, comme en devise ; une ligne soldée sort TOUT son
                # coût, poussière de quantité comprise.
                sold_out = abs(qty - q) < 1e-6
                sold_share = 1.0 if sold_out else (q / qty if qty > _EPS else 0.0)
                if None in (realized_eur, held_cost_eur, order_eur):
                    realized_eur = None
                else:
                    realized_eur += order_eur - held_cost_eur * sold_share
                if sold_out:
                    held_cost_eur = 0.0
                elif held_cost_eur is not None:
                    held_cost_eur -= held_cost_eur * sold_share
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
                # `None` dès qu'UN dividende n'a pas de taux : additionner ce
                # qu'on sait convertir donnerait un total plus petit que la
                # réalité, sans rien pour le dire. Même contrat que
                # `fees_eur` et `weighted_fx_rate`.
                if dividends_eur is not None:
                    taux = _fx_for(tx)
                    dividends_eur = (
                        None if taux is None else dividends_eur + _num(amount) * taux
                    )

            else:
                logger.warning("Type de transaction inconnu ignoré : %r", ttype)

        if qty > _EPS:
            pru = cost_basis / qty
        else:
            pru = 0.0

        # D271 — DEUX DEVISES D'ORDRE : LES TOTAUX NATIFS N'ONT PAS D'UNITÉ.
        #
        # Mesuré : 100 × 10 USD puis 50 × 11 EUR sur le même titre donnaient
        # `total_invested_native: 1550.0` et `pru: 10.33`, la somme brute et la
        # moyenne de deux devises, servies sous l'étiquette de la DERNIÈRE.
        # Les deux sont ENTERABLES — `TRANSACTION_CURRENCIES` accepte EUR et
        # USD — donc ce n'est pas un cas d'école.
        #
        # **Les totaux en EUROS restent justes et restent servis** : chacun a
        # été converti au change de SON jour d'ordre, un par un. Ce sont les
        # totaux NATIFS qui n'ont plus de sens, et eux seuls sortent `null`.
        # Les annuler tous aurait fait disparaître une ligne qui existe.
        devises_melangees = len(devises_vues) > 1
        if devises_melangees:
            logger.warning(
                "Position %s : %d devises d'ordre (%s) — les totaux NATIFS "
                "sortent null, les totaux EUR restent",
                ticker,
                len(devises_vues),
                ", ".join(sorted(devises_vues)),
            )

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
            #: D271 : les devises d'ordre VUES sur la ligne, triées. Une seule
            #: dans le cas normal. Servie toujours, pour que `currency` cesse
            #: d'être une affirmation sans preuve.
            "order_currencies": sorted(devises_vues),
            "currency_mixed": devises_melangees,
            "quantity_held": qty,
            "pru": None if devises_melangees else pru,
            "total_invested_native": None if devises_melangees else cost_basis,
            "realized_pnl_native": None if devises_melangees else realized,
            "realized_pnl_eur": realized_eur,
            "dividends_received_native": (
                None if devises_melangees else dividends
            ),
            # Les mêmes dividendes en euros, chacun au change de son jour de
            # paiement — JAMAIS au taux d'achat de la ligne, qui est le taux
            # d'une autre opération à une autre date.
            "dividends_received_eur": dividends_eur,
            # Frais de TOUS les ordres de la ligne, achats ET ventes : c'est ce
            # que le courtier a prélevé, pas ce qui reste dans le PRU. Les
            # frais d'une vente ont réduit l'encaissement et sont sortis de
            # `cost_basis` avec les lots vendus ; ils ont pourtant été payés.
            "fees_native": None if devises_melangees else fees_native,
            # `None` et pas `0.0` si un seul taux manque : additionner ce qu'on
            # sait convertir donnerait un total plus petit que la réalité, et
            # rien ne le signalerait. Même contrat que `weighted_fx_rate`.
            "fees_eur": fees_eur if fees_fx_known else None,
            "gross_invested_native": (
                None if devises_melangees else gross_native
            ),
            #: D271 : le coût de revient NET en euros, converti ACHAT PAR ACHAT
            #: au change de son propre jour. C'est `fx_cost`, qui existait déjà
            #: et ne servait qu'à calculer `weighted_fx_rate` — il est servi
            #: parce qu'il reste JUSTE quand les devises d'ordre se mélangent,
            #: là où `cost_basis` n'a plus d'unité.
            #:
            #: `/summary` reconstruisait ce nombre par
            #: `total_invested_native × weighted_fx_rate`, c'est-à-dire
            #: `cost_basis × (fx_cost / cost_basis)` : un aller-retour
            #: algébrique par un rapport, qui ne peut pas survivre à un
            #: numérateur sans unité.
            "cost_basis_eur": fx_cost if fx_known else None,
            "gross_invested_eur": gross_eur if gross_fx_known else None,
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


def compute_fee_summary(transactions: list[dict[str, Any]]) -> dict[str, Any]:
    """Agrégat des frais sur TOUTES les transactions, et l'ordre le plus cher.

    Fonction pure, stdlib, sans plan de splits : les frais ne dépendent pas du
    nombre d'actions, seulement de ce que le courtier a prélevé. Un split ne
    change ni le montant payé, ni le brut de l'ordre — les deux facteurs se
    compenseraient de toute façon dans le ratio.

    ## Le ratio se calcule sur les SOMMES, jamais comme moyenne de ratios

    C'est le seul point de conception de cette fonction, et il n'est pas
    cosmétique. Le portefeuille réel porte un ordre — la transaction #22, vente
    de 0,007 action de VOXR pour 0,03 $ de brut et 1,15 $ de commission — dont
    le ratio de frais vaut **3 829,50 %**. Il est RÉEL : c'est un solde
    résiduel liquidé, pas une faute de saisie.

    Mesuré sur les 17 ordres réels :

    | agrégat | valeur | ce qu'il dit |
    |---|---|---|
    | `Σ frais / Σ brut` | **3,66 %** | ce que la friction coûte au portefeuille |
    | moyenne des ratios | **226,3 %** | ce que #22 fait à une moyenne |

    Le second n'est pas « moins précis », il est faux : un ordre de 0,03 $ y
    pèse autant qu'un ordre de 74 $. `fees_pct_of_gross_invested` est donc
    toujours un quotient de sommes, et un test le verrouille en rejouant les
    17 ordres réels.

    ## L'extrême est NOMMÉ, pas noyé

    Le taire serait l'autre erreur : 1,15 $ de commission sur 0,03 $ de produit
    est exactement le genre d'ordre qu'un DCA doit éviter, et c'est le seul
    chiffre de ce bloc qui appelle une décision. Il sort donc dans
    `worst_order`, à côté de l'agrégat qu'il ne déforme pas.

    `ratio` vaut `None` quand le brut est nul — un ordre gratuit sur un brut
    nul n'a pas de ratio, et `0` comme `inf` seraient des affirmations.
    """
    fees_by_currency: dict[str, float] = defaultdict(float)
    fees_eur = 0.0
    fees_fx_known = True
    gross_eur = 0.0
    gross_fx_known = True
    orders = 0
    orders_with_fees = 0
    worst: dict[str, Any] | None = None

    for tx in transactions:
        ttype = str(tx.get("transaction_type", "")).upper()
        fee = _num(tx.get("fees"))
        tx_fx = _fx_for(tx)
        currency = (tx.get("currency") or "EUR").upper()

        if fee:
            fees_by_currency[currency] += fee
            if tx_fx is None:
                fees_fx_known = False
            else:
                fees_eur += fee * tx_fx

        if ttype == "BUY":
            gross = _num(tx.get("quantity")) * _num(tx.get("unit_price"))
            if tx_fx is None:
                gross_fx_known = False
            else:
                gross_eur += gross * tx_fx

        if ttype in ("BUY", "SELL"):
            orders += 1
            if fee:
                orders_with_fees += 1
            gross = _num(tx.get("quantity")) * _num(tx.get("unit_price"))
            ratio = fee / gross if gross > _MIN_GROSS_FOR_RATIO else None
            if ratio is not None and (worst is None or ratio > worst["ratio"]):
                worst = {
                    "transaction_id": tx.get("id"),
                    "date": tx.get("date"),
                    "ticker": tx.get("ticker"),
                    "transaction_type": ttype,
                    "currency": currency,
                    "gross_native": gross,
                    "fees_native": fee,
                    "ratio": ratio,
                }

    return {
        "fees_eur": fees_eur if fees_fx_known else None,
        "fees_by_currency": dict(fees_by_currency),
        "gross_invested_eur": gross_eur if gross_fx_known else None,
        "fees_pct_of_gross_invested": (
            fees_eur / gross_eur
            if fees_fx_known and gross_fx_known and gross_eur > _EPS
            else None
        ),
        "orders": orders,
        "orders_with_fees": orders_with_fees,
        "worst_order": worst,
    }


def portfolio_cash_flows(
    transactions: list[dict[str, Any]],
) -> tuple[list[tuple[date, float]], str | None, int]:
    """Flux EUR du portefeuille, sans leur type. Cf. `typed_portfolio_cash_flows`.

    Forme historique, consommée par le XIRR et le benchmark : ils n'ont besoin
    que de `(date, montant)`. Le calcul vit dans la fonction typée et nulle part
    ailleurs — deux implémentations du même montant divergeraient le jour où
    l'une traiterait un cas de plus.
    """
    typed, reason, without = typed_portfolio_cash_flows(transactions)
    return [(when, amount) for when, amount, _ in typed], reason, without


def typed_portfolio_cash_flows(
    transactions: list[dict[str, Any]],
) -> tuple[list[tuple[date, float, str]], str | None, int]:
    """Flux EUR du portefeuille, du point de vue de l'investisseur, TYPÉS.

    Chaque flux porte son type (`BUY`, `SELL`, `DIVIDEND`). Le type n'importe
    pas au XIRR, qui n'escompte que des montants datés ; il importe au TWR de
    `/portfolio/performance`, qui place un achat en DÉBUT de séance et une
    vente ou un dividende en FIN de séance (`portfolio_performance.py`). Le
    signe ne suffirait pas à trancher : la #22 est une vente à montant négatif.

    Rend `(flux, None, n)` ou `([], raison, 0)`, où `n` compte les ordres dont
    `net_cash_flow` est absent — ceux qu'il a fallu reconstruire faute de
    colonne. **Négatif = sortie de poche**
    (achat), **positif = entrée** (vente, dividende). Fonction pure : aucun
    plan de splits, aucune valorisation.

    ## Les versements sont EXCLUS, et c'est le point de conception

    Un `DEPOSIT` alimente le compte ; il n'achète rien. Le compter comme flux
    sortant ferait porter au rendement des placements l'argent qui **n'a pas
    encore été placé** : un versement de 60 € resté en liquidités le 3 août
    ferait chuter le XIRR sans qu'aucune décision d'investissement ne soit en
    cause. Le rendement mesuré ici est celui des TITRES, pas celui du compte.

    Mesuré sur les 26 transactions réelles : 21 flux retenus, **5 versements
    écartés** pour 180,71 €. Le jour où le solde de liquidités existera, un
    second XIRR « compte complet » pourra vivre à côté — pas à la place.

    ## Le montant EST `net_cash_flow`, et la reconstruction est le repli

    La colonne porte ce que le courtier a réellement débité ou crédité, arrondi
    de règlement compris ; `quantity × unit_price ± fees` porte ce que l'ordre
    aurait dû coûter. Les deux ne coïncident pas toujours : mesuré sur les 26
    transactions réelles, **quatre ordres** écartent le calculé du relevé —
    #21 pour −0,0078 USD, #10 pour −0,0035, #22 pour −0,0000300, #3 pour
    −0,0001. C'est peu, et c'est quand même le relevé qui a raison.

    Ce n'était pas lisible avant `#75` : la colonne était facultative sur
    `BUY`/`SELL`, quatre lignes la portaient à `null`, et lire une colonne
    absente aurait fait **disparaître** quatre flux du calcul — dont l'achat de
    TMDX, la plus grosse ligne du portefeuille. La garde de `#75` l'exige
    désormais à la saisie ; les seules lignes qui pourraient encore en manquer
    sont antérieures à elle.

    D'où l'ordre : **lire la colonne, reconstruire seulement à défaut**, et
    COMPTER les replis dans `n`. Le compteur ne disparaît pas avec le défaut
    qu'il mesurait — c'est lui qui dit si le chiffre servi vient du relevé ou
    d'une formule, et il vaut `0` sur les données d'aujourd'hui.

    Les frais sont **inclus** des deux côtés : ils ont quitté la poche. Un XIRR
    hors frais mesurerait le rendement d'un placement que personne n'a fait.
    """
    flows: list[tuple[date, float, str]] = []
    # Combien de montants n'ont PAS pu être lus dans `net_cash_flow`, donc
    # combien ont été reconstruits. Sur les données d'aujourd'hui il vaut `0`
    # et doit le rester : la garde de `#75` exige la colonne à la saisie. Un
    # compteur non nul dit qu'un ordre antérieur à cette garde alimente encore
    # le calcul par une formule, et donc que le taux servi n'est pas
    # entièrement adossé au relevé.
    without_net_cash_flow = 0
    for tx in transactions:
        ttype = str(tx.get("transaction_type", "")).upper()
        if ttype == "DEPOSIT":
            continue
        if ttype in ("BUY", "SELL") and tx.get("net_cash_flow") is None:
            without_net_cash_flow += 1
        fx = _fx_for(tx)
        if ttype in ("BUY", "SELL", "DIVIDEND") and fx is None:
            # Un flux non convertible ne s'omet PAS : l'omettre rendrait un
            # XIRR calculé sur un portefeuille amputé, plus haut ou plus bas
            # que le vrai selon le signe du flux manquant, et rien ne le
            # dirait. Tout le bloc devient `null`, avec sa raison.
            return [], "fx_unknown", 0
        when = _as_date(tx["date"])
        if ttype in ("BUY", "SELL"):
            declared = tx.get("net_cash_flow")
            if declared is not None:
                # Le montant du relevé, signé par le courtier : négatif à
                # l'achat, positif à la vente — sauf la #22, une vente de
                # solde dont les frais dépassent le brut. Le signe n'est PAS
                # réimposé ici : le contrôle de `#75` l'a déjà validé contre le
                # montant attendu, et le forcer transformerait une saisie
                # aberrante en flux plausible.
                amount = _num(declared)
            else:
                gross = _num(tx.get("quantity")) * _num(tx.get("unit_price"))
                fees = _num(tx.get("fees"))
                amount = -(gross + fees) if ttype == "BUY" else gross - fees
            flows.append((when, amount * fx, ttype))
        elif ttype == "DIVIDEND":
            amount = tx.get("dividend_amount")
            if amount is None:
                amount = tx.get("net_cash_flow")
            flows.append((when, _num(amount) * fx, ttype))
    return flows, None, without_net_cash_flow


def compute_all_lines_result(
    transactions: list[dict[str, Any]],
    *,
    open_tickers: set[str],
    current_value_eur: float | None,
) -> dict[str, Any]:
    """Résultat en euros de TOUT ce qui a été acheté, lignes vendues comprises.

    Ventes + dividendes + valeur d'aujourd'hui - achats : les flux du XIRR, sans
    leurs dates, chacun au change enregistré le jour de son opération.

    Additionner `total_pnl_eur` et `realized_pnl_eur` ne donne PAS ce chiffre :
    il y manque les dividendes des lignes vendues (0,09 € mesurés). Les ventes,
    elles, sont les mêmes flux depuis D132
    (`docs/phase0/performance-toutes-lignes.md`).

    `current_value_eur` : la valeur de TOUTES les lignes ouvertes, `0.0` s'il n'y
    en a plus, `None` dès qu'une seule n'est pas valorisée.
    """
    flows_open = flows_closed = purchases = 0.0
    count = 0
    reason: str | None = None
    for tx in transactions:
        flows, reason, _ = typed_portfolio_cash_flows([tx])
        if reason is not None:
            break
        for _, amount, kind in flows:
            count += 1
            if kind == "BUY":
                purchases -= amount
            if tx["ticker"] in open_tickers:
                flows_open += amount
            else:
                flows_closed += amount

    flows_known = reason is None and count > 0
    if reason is None and count == 0:
        reason = "no_cash_flow"
    elif reason is None and current_value_eur is None:
        reason = "no_valuation"
    open_eur = flows_open + current_value_eur if reason is None else None
    pnl = open_eur + flows_closed if open_eur is not None else None
    return {
        "pnl_eur": pnl,
        "pnl_pct": pnl / purchases if pnl is not None and purchases > _EPS else None,
        "pnl_pct_basis": "purchases_eur",
        "purchases_eur": purchases if flows_known else None,
        "open_lines_eur": open_eur,
        "closed_lines_eur": flows_closed if flows_known else None,
        "unavailable_reason": reason,
    }
