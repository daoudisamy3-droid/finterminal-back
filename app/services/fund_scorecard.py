"""Notation du portefeuille fictif — par poste, et sans rien inventer.

Logique pure : aucune base, aucun réseau. Le module reçoit des lignes déjà
lues (`fund_proposal`, `fund_position`, `fund_valuation`) et une série de
rendements de référence, et rend un payload. Rien n'est stocké : **une note se
recalcule**, exactement comme les positions, le PRU et le P&L du portefeuille
réel, qui ne sont jamais écrits en base.

## Pourquoi ni `alphalens-reloaded` ni `empyrical-reloaded`

Le plan du lot nommait ces deux bibliothèques. Mesuré le 2026-10-25 sous les
épingles du dépôt (`docs/phase0/portefeuille-fictif-note.md` §1) :

- `alphalens-reloaded==0.5.0` résout, et tire **24 paquets** — matplotlib,
  seaborn, IPython, jedi, prompt_toolkit, psutil — dans l'image qui sert les
  requêtes. Et ce qu'il calcule suppose une **coupe transversale par date** :
  ses IC par quantile demandent des dizaines de titres notés le même jour,
  quand un comité en propose quelques-uns par semaine. Refusé pour les deux
  raisons, et la seconde suffirait.
- `empyrical-reloaded==0.7.0` **fonctionne** sous nos épingles — vérifié, pas
  supposé : `alpha_beta`, `sharpe_ratio`, `sortino_ratio`, `max_drawdown` et
  `annual_volatility` rendent des valeurs avec pandas 3.0.5 et numpy 2.5.2. Ce
  n'est donc pas un refus de compatibilité. C'est que **chacune de ces
  grandeurs existe déjà** dans `app/services/risk_metrics.py`, avec les seuils
  d'observations mesurés du dépôt, sa convention de taux sans risque (€STR) et
  ses conventions d'annualisation. L'ajouter donnerait deux alphas qui ne
  tomberaient pas d'accord, pour +3 paquets dont une archive source (`peewee`)
  et zéro capacité nouvelle.

Ce module réutilise donc `risk_metrics.ols`, `metric`, `drawdown_block` et les
quatre seuils `MIN_SESSIONS_*`. Le portefeuille fictif se juge avec la même
règle que le portefeuille réel — c'est aussi la seule façon de les comparer.

## Les quatre grandeurs servies, et pourquoi elles ne se mélangent pas

| grandeur | sur quoi | quand elle devient lisible |
|---|---|---|
| taux de réussite | propositions **soldées** | 25 soldes |
| coefficient d'information | rendement **à l'horizon revendiqué** | 17 horizons écoulés |
| alpha / bêta contre la référence | **séances** du livre | 756 / 378 séances |
| drawdown, TWR | séances du livre | 2 séances |

« Soldé » et « horizon écoulé » sont deux fenêtres différentes, et un poste
peut être bon sur l'une et mauvais sur l'autre : le taux de réussite juge ce
qu'il a fait, l'IC juge s'il a su CLASSER ses idées. Les fusionner sous un
« score » unique rendrait un chiffre dont personne ne saurait dire ce qu'il
suppose — le refus est celui du bloc `portfolio` contre le bloc `garch`.

## Le piège central : la valeur du livre MONTE quand on y met une ligne

C'est le défaut que `/portfolio/history` documente déjà — +316,1 % mesurés
dont l'essentiel est de l'argent apporté. Un rendement lu naïvement sur la
somme des lignes fictives mesurerait l'activité du comité, pas sa valeur
ajoutée. Les rendements sont donc **chaînés sur l'ensemble commun** de deux
séances consécutives : une ligne qui entre pèse dans le dénominateur à son
coût, une ligne qui sort ne pèse dans aucun des deux termes de la séance
suivante. Le drawdown porte sur l'INDICE chaîné, jamais sur la somme des
valeurs.
"""

from __future__ import annotations

import math
from datetime import date, timedelta
from typing import Any, Iterable, Mapping, Sequence

from app.services.fund_journal import (
    BOOK_CURRENCIES,
    STATUS_CLOSED,
    STATUS_OPEN,
    STATUS_PENDING_ENTRY,
    position_status,
)
from app.services.fund_limits import LIMITS
from app.services.risk_metrics import (
    MIN_SESSIONS_MEAN,
    MIN_SESSIONS_REGRESSION,
    PRICE_SERIES_PRICE_ONLY,
    REASON_DEGENERATE,
    REASON_INSUFFICIENT_HISTORY,
    drawdown_block,
    metric,
    ols,
)

__all__ = [
    "MIN_CLOSED_FOR_HIT_RATE",
    "MIN_PROPOSALS_FOR_IC",
    "REASON_NO_CONVICTION_SPREAD",
    "SCORING_LIBRARY",
    "TOTAL_RETURN_RULE",
    "TRADING_SESSIONS_PER_YEAR",
    "average_ranks",
    "book_levels",
    "build_scorecard",
    "chain_linked_returns",
    "chain_linked_returns_net",
    "exposed_on",
    "hit_rate_block",
    "horizon_return",
    "information_coefficient",
    "realized_return",
]


# --- Les deux seuils que ce module doit poser lui-même -------------------------
#
# Les deux autres (378 et 756 séances) sont ceux de la Phase 0 de
# `risk-performance`, importés tels quels : le livre fictif n'a pas droit à une
# exigence plus douce que le portefeuille réel.

#: Taux de réussite : **25 soldes**, et le chiffre vient d'un critère, pas d'un
#: arrondi. L'erreur-type d'une proportion vaut au pire `0,5/√n` (en `p = 0,5`,
#: le cas le plus défavorable) ; la borner à **10 points** donne
#: `0,5/√n ≤ 0,10`, soit `n ≥ 25`. En dessous, « 2 sur 3 » et « 1 sur 3 » ne se
#: distinguent pas.
MIN_CLOSED_FOR_HIT_RATE = 25

#: Coefficient d'information : **17 horizons écoulés**. Même critère que le
#: bêta du dépôt — écart-type ≤ 0,25. Celui d'un coefficient de rang vaut
#: approximativement `1/√(n−1)`, donc `1/√(n−1) ≤ 0,25` donne `n ≥ 17`.
MIN_PROPOSALS_FOR_IC = 17

#: Un IC sans dispersion de conviction n'est PAS un manque d'historique : un
#: poste qui met la même note partout n'a rien classé, et attendre n'y changera
#: rien. Raison distincte, pour que la différence se lise.
REASON_NO_CONVICTION_SPREAD = "no_conviction_spread"

#: Annualisation des blocs de régression. 252, comme partout dans le dépôt.
TRADING_SESSIONS_PER_YEAR = 252

#: La règle de rendement, SERVIE dans le payload. Le livre fictif ne crédite
#: aucun dividende — personne ne les encaisse — donc la référence est lue en
#: prix elle aussi. C'est la règle de `/ticker/{s}/risk-metrics` : régression
#: sur le prix des DEUX côtés, sans quoi la comparaison est faussée du
#: rendement du dividende. La contrepartie est nommée dans `caveats` : un ETF
#: de capitalisation réinvestit ses coupons dans son propre cours, donc la
#: référence garde un avantage que ce lot ne corrige pas.
TOTAL_RETURN_RULE = "price_only_both_sides"

#: Nommée dans le payload parce que l'absence de bibliothèque de notation est
#: une décision, pas un oubli (cf. la docstring du module).
SCORING_LIBRARY = "finterminal.risk_metrics"

#: `#1317` : le frais de la trésorerie du livre, lu et non recopié — deux taux
#: divergeraient le jour où l'un changerait. Il pèse sur les rendements
#: réalisés ; le coefficient d'information n'en dépend pas (un même facteur
#: `(1 − f)/(1 + f)` sur toutes les lignes ne change aucun rang).
FEE_RATE = LIMITS["assumed_fee_rate"]

#: Les grandeurs servies nettes de frais. Le livre l'est depuis D241-2 : la
#: première cohorte paie son achat au premier rendement chaîné, sa séance
#: d'entrée étant toujours valorisée au coût (mesuré,
#: `docs/phase0/d241-2-premiere-cohorte.md`).
NET_OF_FEES = (
    "hit_rate",
    "hit_rate_vs_benchmark",
    "mean_realized_return_pct",
    "book.twr_pct",
    "book.drawdown",
    "book.regression",
)


# --- Le rendement d'une proposition --------------------------------------------


def _eur_price(price: float | None, fx_rate_to_eur: float | None) -> float | None:
    if price is None or fx_rate_to_eur is None:
        return None
    if price <= 0 or fx_rate_to_eur <= 0:
        return None
    return price * fx_rate_to_eur


def realized_return(
    position: Mapping[str, Any],
    fee_rate: float = 0.0,
    exit_mark: Mapping[str, Any] | None = None,
) -> float | None:
    """Rendement en euros d'une ligne SOLDÉE, change compris. `None` si ouverte.

    Le change entre dedans parce que le livre est tenu en euros : une ligne
    américaine qui monte de 10 % pendant que le dollar en perd 10 % n'a rien
    rapporté, et le poste a choisi une ligne étrangère, pas seulement une
    entreprise.

    `fee_rate` : le frais prélevé à CHAQUE jambe sur le montant de son ordre
    (`#1317`) — l'achat coûte `montant × (1 + f)`, la vente rend
    `montant vendu × (1 − f)`. À 0, le rendement brut. La quantité se simplifie
    encore — c'est un rapport de prix — donc ce rendement ne dépend pas de la
    convention de taille du livre.
    """
    # D275 : LE RAPPORT DES DEUX PRIX GELÉS N'EST PAS LE RENDEMENT, dès qu'une
    # division tombe entre les deux. `entry_price` est dans la base du soir où
    # l'entrée a été posée, `exit_price` dans celle du soir de la sortie, et
    # la série est rétro-ajustée entre les deux. Mesuré sur un 4:1 à cours
    # inchangé : **−75,000000 % servis pour un titre qui n'a pas bougé** — et
    # c'est le chiffre de tête de la notation. La dette ne citait que le
    # produit de sortie ; ce second consommateur a été trouvé en la traitant.
    #
    # Les deux nombres JUSTES sont dans la valorisation de la séance de
    # sortie : `cost_eur` (quantité × prix d'entrée × change d'entrée) et
    # `value_eur` (la même quantité REMISE À L'ÉCHELLE × clôture de sortie ×
    # change de sortie, D239). Leur rapport est le rendement en euros, et la
    # quantité s'y simplifie comme elle se simplifiait dans le rapport de prix.
    if exit_mark is not None:
        value = exit_mark.get("value_eur")
        cost = exit_mark.get("cost_eur")
        if value is None or cost is None or float(cost) <= 0:
            return None
        return float(value) * (1.0 - fee_rate) / (float(cost) * (1.0 + fee_rate)) - 1.0

    # Sans la marque, le rapport des prix — JUSTE tant qu'aucune division
    # n'est tombée, et rien dans la ligne ne le dit. Conservé pour les
    # appelants qui n'ont pas les valorisations sous la main, et pour eux
    # seuls : les deux chemins de la notation passent la marque.
    entry = _eur_price(position.get("entry_price"), position.get("entry_fx_rate_to_eur"))
    exit_ = _eur_price(position.get("exit_price"), position.get("exit_fx_rate_to_eur"))
    if entry is None or exit_ is None:
        return None
    return exit_ * (1.0 - fee_rate) / (entry * (1.0 + fee_rate)) - 1.0


def horizon_return(
    position: Mapping[str, Any],
    horizon_days: int,
    valuations: Sequence[Mapping[str, Any]],
) -> float | None:
    """Rendement à la PREMIÈRE séance valorisée au-delà de l'échéance annoncée.

    `None` tant que l'horizon n'est pas écoulé — jamais la dernière valeur
    connue, qui jugerait une promesse à six mois sur cinq jours de cours.

    C'est la mesure comparable entre postes : « jusqu'à la sortie » mélangerait
    un horizon de trente jours et un de cinq ans dans le même coefficient.
    """
    entry_date = position.get("entry_date")
    if entry_date is None:
        return None
    cost = position.get("notional_eur")
    echeance = entry_date + timedelta(days=horizon_days)
    candidates = sorted(
        (
            row
            for row in valuations
            if row.get("position_id") == position.get("id")
            and row.get("session_date") is not None
            and row["session_date"] >= echeance
            and row.get("value_eur") is not None
        ),
        key=lambda row: row["session_date"],
    )
    if not candidates:
        return None
    row = candidates[0]
    base = row.get("cost_eur") if row.get("cost_eur") else cost
    if not base or base <= 0:
        return None
    return row["value_eur"] / base - 1.0


# --- Taux de réussite -----------------------------------------------------------


def hit_rate_block(returns: Sequence[float]) -> dict[str, Any]:
    """Part des propositions soldées en gain, sous le seuil de `MIN_CLOSED_FOR_HIT_RATE`.

    `> 0` et non `>= 0` : une ligne qui n'a rien rapporté n'a pas gagné. Le
    taux servi sous `hit_rate` est calculé sur les rendements NETS des deux
    frais (`#1317`) : un aller-retour à +1 % brut y est un échec.
    """
    n = len(returns)
    wins = sum(1 for r in returns if r > 0)
    value = wins / n if n else None
    return metric(value, n, MIN_CLOSED_FOR_HIT_RATE)


# --- Coefficient d'information --------------------------------------------------


def average_ranks(values: Sequence[float]) -> list[float]:
    """Rangs à partir de 1, **ex aequo moyennés**.

    Sans la moyenne des ex aequo, l'ordre d'arrivée des propositions
    déciderait du rang, donc du coefficient du poste — un poste qui met 4
    partout verrait son IC dépendre de l'ordre d'insertion en base.
    """
    order = sorted(range(len(values)), key=lambda i: values[i])
    ranks = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        shared = (i + j) / 2 + 1  # rangs 1-indexés, moyenne du bloc
        for k in range(i, j + 1):
            ranks[order[k]] = shared
        i = j + 1
    return ranks


def information_coefficient(
    convictions: Sequence[float], returns: Sequence[float]
) -> dict[str, Any]:
    """Spearman entre conviction et rendement à l'horizon, avec son `t` de Student.

    **Spearman et pas Pearson** : la question est « ce poste sait-il CLASSER
    ses idées ? », pas « ses convictions sont-elles proportionnelles aux
    rendements ? ». Un poste qui classe parfaitement cinq idées dont la
    meilleure fait +90 % obtient 1,0 ici, et 0,7 en Pearson — on lui
    reprocherait une non-linéarité qui ne lui appartient pas.

    L'implémentation est un Pearson SUR LES RANGS, calculé par
    `risk_metrics.ols` : c'est la définition de Spearman, et cela réutilise la
    régression déjà mesurée du dépôt plutôt que d'en écrire une seconde.
    `ols` rend `None` sans dispersion, ce qui est la même garde que « un bêta
    sans dispersion de l'indice n'est pas défini ».

    `t = ρ·√((n−2)/(1−ρ²))` est `null` à ρ = ±1 : un `inf` sérialisé se lirait
    comme une certitude absolue, et la plupart des consommateurs JSON ne
    savent pas le lire.
    """
    n = min(len(convictions), len(returns))
    base = {
        "value": None,
        "unavailable_reason": REASON_INSUFFICIENT_HISTORY,
        "observations": n,
        "observations_required": MIN_PROPOSALS_FOR_IC,
        "t_statistic": None,
        "method": "spearman_rank_correlation",
    }
    if n < MIN_PROPOSALS_FOR_IC:
        return base
    if len(set(convictions[:n])) < 2:
        return {**base, "unavailable_reason": REASON_NO_CONVICTION_SPREAD}

    fit = ols(average_ranks(list(returns[:n])), average_ranks(list(convictions[:n])))
    if fit is None:
        return {**base, "unavailable_reason": REASON_DEGENERATE}

    rho = fit["correlation"]
    t_stat: float | None = None
    if abs(rho) < 1.0 and n > 2:
        t_stat = rho * math.sqrt((n - 2) / (1 - rho * rho))
        if not math.isfinite(t_stat):
            t_stat = None
    return {**base, "value": rho, "unavailable_reason": None, "t_statistic": t_stat}


# --- La valeur du livre, séance par séance ---------------------------------------


def exposed_on(position: Mapping[str, Any], day: date) -> bool:
    """La ligne était-elle exposée pendant la séance `day` ?

    Bornes INCLUSES des deux côtés : une position soldée le 22 était exposée
    pendant la séance du 22, et la retirer dès ce jour-là attribuerait au livre
    une composition qu'il n'a jamais eue.
    """
    entry = position.get("entry_date")
    if entry is None or entry > day:
        return False
    exit_date = position.get("exit_date")
    return exit_date is None or exit_date >= day


def book_levels(
    positions: Sequence[Mapping[str, Any]], valuations: Sequence[Mapping[str, Any]]
) -> tuple[dict[date, float], list[date]]:
    """Somme des valeurs en euros par séance, et les séances ÉCARTÉES.

    Une séance où une seule ligne exposée n'est pas valorisée est écartée
    entièrement : un total partiel se lirait comme une baisse du livre, puis
    comme un rebond le lendemain. Même contrat que le mercredi incomplet de la
    liquidité nette — un point n'existe que si toutes ses composantes
    existent, et **jamais de report de la veille**.

    Le niveau rendu ici est la valeur BRUTE du livre : il monte quand une ligne
    y entre. Il sert l'affichage et l'audit, jamais un rendement — c'est
    `chain_linked_returns` qui répond à cette question.
    """
    by_day: dict[date, dict[int, float | None]] = {}
    for row in valuations:
        day = row.get("session_date")
        if day is None:
            continue
        by_day.setdefault(day, {})[row.get("position_id")] = row.get("value_eur")

    levels: dict[date, float] = {}
    skipped: list[date] = []
    for day in sorted(by_day):
        expected = [p for p in positions if exposed_on(p, day)]
        served = by_day[day]
        values = [served.get(p.get("id")) for p in expected]
        if not expected or any(v is None for v in values):
            skipped.append(day)
            continue
        levels[day] = float(sum(v for v in values if v is not None))
    return levels, skipped


def chain_linked_returns(
    positions: Sequence[Mapping[str, Any]], valuations: Sequence[Mapping[str, Any]]
) -> tuple[list[date], list[float]]:
    """Rendements BRUTS du livre, chaînés sur l'ensemble commun de deux séances.

    `r_t = V_t / (V_{t−1} restreint aux lignes qui continuent + coût des lignes
    qui entrent) − 1`. Une ligne qui entre pèse à son COÛT au dénominateur, une
    ligne sortie la veille ne pèse dans aucun des deux termes.

    C'est la convention mesurée du dépôt — achats au début de séance, ventes à
    la fin — appliquée au livre fictif, et c'est ce qui empêche de lire
    l'activité du comité comme de la performance.
    """
    days, returns, _ = chain_linked_returns_net(positions, valuations, 0.0)
    return days, returns


def chain_linked_returns_net(
    positions: Sequence[Mapping[str, Any]],
    valuations: Sequence[Mapping[str, Any]],
    fee_rate: float,
) -> tuple[list[date], list[float], dict[str, int]]:
    """Les mêmes rendements chaînés, nets d'un frais `fee_rate` à chaque jambe.

    L'achat pèse `coût × (1 + f)` au dénominateur de sa séance d'entrée, la
    vente `valeur × (1 − f)` au numérateur de sa séance de sortie — la règle
    de `realized_return`, si bien qu'un livre d'une seule ligne soldée rend au
    TWR son rendement réalisé net.

    **La première cohorte** (D241-2) n'a pas de séance d'entrée dans la
    chaîne : elle est déjà là à la première séance valorisée. Mesuré sur le job
    (`docs/phase0/d241-2-premiere-cohorte.md`, C1 et C2 à 5 sur 5) : la séance
    d'entrée est toujours valorisée, et à son coût exact. Une ligne dont la
    séance `previous` EST la séance d'entrée paie donc son frais au rendement
    suivant, sur cette valeur — c'est-à-dire sur son coût. À frais nul, la
    branche rend la valeur de la veille, et le brut ne bouge pas d'un octet.

    Une ligne dont la séance d'entrée (ou de sortie) n'est dans AUCUNE paire
    chaînée n'a pas de frais devinable : rien n'est prélevé, et elle est
    COMPTÉE dans le troisième terme rendu, `{"entry": n, "exit": m}`.
    """
    by_position: dict[int, dict[date, float]] = {}
    for row in valuations:
        day, pid, value = (
            row.get("session_date"),
            row.get("position_id"),
            row.get("value_eur"),
        )
        if day is None or pid is None or value is None:
            continue
        by_position.setdefault(pid, {})[day] = float(value)

    # Le COÛT d'une ligne se lit sur sa valorisation, pas sur la position : la
    # table `fund_valuation` porte `cost_eur` à côté de `value_eur` précisément
    # pour que la soustraction se vérifie sans joindre. Repli sur la position si
    # l'appelant en porte un (chemins de test et de simulation).
    costs: dict[Any, float] = {}
    for row in valuations:
        pid, cost = row.get("position_id"), row.get("cost_eur")
        if pid is not None and cost is not None and pid not in costs:
            costs[pid] = float(cost)
    for position in positions:
        pid, cost = position.get("id"), position.get("notional_eur")
        if pid is not None and cost is not None and pid not in costs:
            costs[pid] = float(cost)

    levels, skipped = book_levels(positions, valuations)
    clean = sorted(levels)

    days: list[date] = []
    returns: list[float] = []
    chained: set[Any] = set()
    entry_charged: set[Any] = set()
    exit_charged: set[Any] = set()
    for previous, current in zip(clean, clean[1:]):
        if any(previous < d < current for d in skipped):
            # Un trou entre les deux bornes : le rendement couvrirait une
            # période dont on ne connaît pas la composition.
            continue
        exposed_now = [p for p in positions if exposed_on(p, current)]
        numerator = 0.0
        denominator = 0.0
        entering: set[Any] = set()
        exiting: set[Any] = set()
        for position in exposed_now:
            pid = position.get("id")
            series = by_position.get(pid, {})
            if current not in series:
                break
            if position.get("exit_date") == current:
                numerator += series[current] * (1.0 - fee_rate)
                exiting.add(pid)
            else:
                numerator += series[current]
            if exposed_on(position, previous) and previous in series:
                if pid not in chained and position.get("entry_date") == previous:
                    # Première cohorte : `previous` est sa séance d'entrée,
                    # valorisée au coût (C2) — elle paie son achat ici.
                    denominator += series[previous] * (1.0 + fee_rate)
                    entering.add(pid)
                else:
                    denominator += series[previous]
            else:
                cost = costs.get(pid)
                if cost is None:
                    break
                denominator += float(cost) * (1.0 + fee_rate)
                entering.add(pid)
        else:
            if denominator > 0:
                days.append(current)
                returns.append(numerator / denominator - 1.0)
                chained.update(p.get("id") for p in exposed_now)
                entry_charged |= entering
                exit_charged |= exiting

    exited = {p.get("id") for p in positions if p.get("exit_date") is not None}
    not_charged = {
        "entry": len(chained - entry_charged),
        "exit": len((chained & exited) - exit_charged),
    }
    return days, returns, not_charged


def _chain_index(
    base_day: date | None, days: Sequence[date], returns: Sequence[float]
) -> dict[date, float]:
    """Indice de richesse base 1, le seul niveau sur lequel un drawdown a un sens.

    `base_day` est la séance qui PRÉCÈDE le premier rendement, portée à 1,0.
    Sans elle, l'indice commence après la première variation et un recul initial
    serait invisible : la série démarrerait sur son propre creux, qui deviendrait
    son pic. Mesuré en test — un livre à −10 % dès la première séance rendait un
    drawdown de 0,00 %.
    """
    index: dict[date, float] = {}
    if base_day is not None:
        index[base_day] = 1.0
    level = 1.0
    for day, r in zip(days, returns):
        level *= 1.0 + r
        index[day] = level
    return index


def _twr_pct(returns: Sequence[float]) -> float | None:
    if not returns:
        return None
    total = 1.0
    for r in returns:
        total *= 1.0 + r
    return (total - 1.0) * 100


# --- Le scorecard ----------------------------------------------------------------


def _benchmark_window_return(
    benchmark_returns: Mapping[date, float], start: date | None, end: date | None
) -> float | None:
    """Rendement composé de la référence entre deux dates, bornes incluses à droite.

    `None` dès qu'une borne manque : on ne compare pas une ligne à une
    référence dont on n'a pas la fenêtre. Un zéro à la place dirait « la
    référence n'a pas bougé », ce qui est une affirmation.
    """
    if start is None or end is None or end < start:
        return None
    window = [r for day, r in benchmark_returns.items() if start < day <= end]
    if not window:
        return None
    total = 1.0
    for r in window:
        total *= 1.0 + r
    return total - 1.0


def _regression_for(
    days: Sequence[date],
    returns: Sequence[float],
    benchmark_returns: Mapping[date, float],
) -> dict[str, Any]:
    """Bloc bêta/alpha contre la référence, sur les séances COMMUNES aux deux.

    Les seuils sont ceux du dépôt (378 / 756). `regression_block` porte
    l'annualisation et la forme ; on ne lui ajoute rien.
    """
    from app.services.risk_metrics import regression_block

    paired = [(r, benchmark_returns[d]) for d, r in zip(days, returns) if d in benchmark_returns]
    y = [p[0] for p in paired]
    x = [p[1] for p in paired]
    return regression_block(
        y,
        x,
        periods_per_year=TRADING_SESSIONS_PER_YEAR,
        min_regression=MIN_SESSIONS_REGRESSION,
        min_mean=MIN_SESSIONS_MEAN,
    )


def _book_block(
    positions: Sequence[Mapping[str, Any]],
    valuations: Sequence[Mapping[str, Any]],
    benchmark_returns: Mapping[date, float],
) -> dict[str, Any]:
    # D241-2 : le TWR, le drawdown et la régression sont NETS des deux frais
    # (`#1317`), le TWR brut servi à côté. Les séances sont les mêmes dans les
    # deux chaînes : un frais ne rend jamais une séance incalculable.
    days, returns, not_charged = chain_linked_returns_net(positions, valuations, FEE_RATE)
    _, gross = chain_linked_returns(positions, valuations)
    levels, skipped = book_levels(positions, valuations)
    base_day = max((d for d in levels if not days or d < days[0]), default=None)
    index = _chain_index(base_day, days, returns)
    return {
        "sessions": len(returns),
        "sessions_skipped": [d.isoformat() for d in skipped],
        "first_session": base_day.isoformat() if base_day else None,
        "last_session": days[-1].isoformat() if days else None,
        "twr_pct": _twr_pct(returns),
        "twr_pct_gross": _twr_pct(gross),
        # Les lignes dont la séance d'entrée ou de sortie n'est dans aucune
        # paire chaînée : leur frais n'est PAS prélevé, et non deviné.
        "fees_not_charged": not_charged,
        "value_eur": levels[max(levels)] if levels else None,
        "drawdown": drawdown_block(index),
        "regression": _regression_for(days, returns, benchmark_returns),
    }


def _mean_pct(returns: Sequence[float]) -> dict[str, Any]:
    return metric(
        (sum(returns) / len(returns) * 100) if returns else None,
        len(returns),
        MIN_CLOSED_FOR_HIT_RATE,
    )


def _role_block(
    role: str | None,
    proposals: Sequence[Mapping[str, Any]],
    positions: Sequence[Mapping[str, Any]],
    valuations: Sequence[Mapping[str, Any]],
    benchmark_returns: Mapping[date, float],
) -> dict[str, Any]:
    by_proposal = {p.get("id"): p for p in proposals}
    # La valorisation de la séance de SORTIE porte les deux nombres justes
    # (D275) : la dernière d'une ligne soldée est celle-là, `exposed_on`
    # incluant la séance de sortie des deux côtés.
    derniere_marque: dict[Any, Mapping[str, Any]] = {}
    for ligne in sorted(valuations, key=lambda r: str(r.get("session_date") or "")):
        derniere_marque[ligne.get("position_id")] = ligne
    counts = {STATUS_PENDING_ENTRY: 0, STATUS_OPEN: 0, STATUS_CLOSED: 0}
    realized: list[float] = []
    realized_gross: list[float] = []
    beaten: list[float] = []
    beaten_gross: list[float] = []
    convictions: list[float] = []
    horizon_returns: list[float] = []

    for position in positions:
        counts[position_status(position)] += 1
        proposal = by_proposal.get(position.get("proposal_id")) or {}

        marque = derniere_marque.get(position.get("id"))
        gain = realized_return(position, FEE_RATE, marque)
        gross = realized_return(position, 0.0, marque)
        if gain is not None and gross is not None:
            realized.append(gain)
            realized_gross.append(gross)
            reference = _benchmark_window_return(
                benchmark_returns, position.get("entry_date"), position.get("exit_date")
            )
            if reference is not None:
                # La référence ne paie aucun frais : c'est l'indice qu'on aurait
                # pu détenir, et la question est ce que le choix a rapporté
                # une fois ses frais payés.
                beaten.append(gain - reference)
                beaten_gross.append(gross - reference)

        horizon = proposal.get("horizon_days")
        conviction = proposal.get("conviction")
        if horizon is None or conviction is None:
            continue
        at_horizon = horizon_return(position, int(horizon), valuations)
        if at_horizon is not None:
            convictions.append(float(conviction))
            horizon_returns.append(at_horizon)

    block: dict[str, Any] = {
        "proposals": len(proposals),
        "positions": len(positions),
        "pending_entry": counts[STATUS_PENDING_ENTRY],
        "open": counts[STATUS_OPEN],
        "closed": counts[STATUS_CLOSED],
        # `#1317` : NETS des deux frais sous les clés que l'écran lit déjà, le
        # BRUT à côté sous `*_gross`. Les deux comptes d'observations sont
        # égaux par construction : une ligne a ses deux rendements ou aucun.
        "hit_rate": hit_rate_block(realized),
        "hit_rate_gross": hit_rate_block(realized_gross),
        # Battre la référence est une AUTRE question que gagner de l'argent :
        # en marché porteur, un taux de réussite de 80 % peut rester en
        # dessous de l'indice. Les deux sont servis côte à côte.
        "hit_rate_vs_benchmark": hit_rate_block(beaten),
        "hit_rate_vs_benchmark_gross": hit_rate_block(beaten_gross),
        "mean_realized_return_pct": _mean_pct(realized),
        "mean_realized_return_pct_gross": _mean_pct(realized_gross),
        "information_coefficient": information_coefficient(convictions, horizon_returns),
    }
    if role is None:
        # Le bloc d'ensemble ne porte PAS de livre : le livre du tout est servi
        # une fois, à la racine. Le dupliquer ici créerait deux chemins vers le
        # même chiffre, donc un jour deux chiffres.
        return block
    return {"role": role, "book": _book_block(positions, valuations, benchmark_returns), **block}


def build_scorecard(
    proposals: Sequence[Mapping[str, Any]],
    positions: Sequence[Mapping[str, Any]],
    valuations: Sequence[Mapping[str, Any]],
    benchmark_returns: Mapping[date, float],
    *,
    as_of: date,
    benchmark_symbol: str | None = None,
) -> dict[str, Any]:
    """Le payload de notation : un bloc par poste, plus le total.

    Tout ce qui suppose est DANS le payload (`convention`, `caveats`, les
    seuils de chaque mesure) : un lecteur de l'API n'a pas à ouvrir le dépôt
    pour savoir sur quoi il lit. Même règle que `fx.approximation` du bloc
    risque et qu'`assumptions` de `/portfolio/performance`.
    """
    positions_by_proposal = {p.get("proposal_id"): p for p in positions}
    roles = sorted({str(p.get("role")) for p in proposals if p.get("role")})

    by_role: list[dict[str, Any]] = []
    for role in roles:
        role_proposals = [p for p in proposals if p.get("role") == role]
        role_positions = [
            positions_by_proposal[p["id"]]
            for p in role_proposals
            if p.get("id") in positions_by_proposal
        ]
        role_ids = {p.get("id") for p in role_positions}
        role_valuations = [v for v in valuations if v.get("position_id") in role_ids]
        by_role.append(
            _role_block(role, role_proposals, role_positions, role_valuations, benchmark_returns)
        )

    return {
        "as_of": as_of.isoformat(),
        "overall": _role_block(None, proposals, positions, valuations, benchmark_returns),
        "by_role": by_role,
        "book": _book_block(positions, valuations, benchmark_returns),
        "convention": {
            "price_series": PRICE_SERIES_PRICE_ONLY,
            "total_return_rule": TOTAL_RETURN_RULE,
            "book_currencies": list(BOOK_CURRENCIES),
            "benchmark_symbol": benchmark_symbol,
            # La référence cote en dollars et le livre est en euros (D81).
            "benchmark_returns_currency": "EUR",
            "benchmark_fx_source": "ecb_reference_rate",
            "scoring_library": SCORING_LIBRARY,
            "trading_sessions_per_year": TRADING_SESSIONS_PER_YEAR,
            "min_closed_for_hit_rate": MIN_CLOSED_FOR_HIT_RATE,
            "min_proposals_for_information_coefficient": MIN_PROPOSALS_FOR_IC,
            "min_sessions_for_beta": MIN_SESSIONS_REGRESSION,
            "min_sessions_for_alpha": MIN_SESSIONS_MEAN,
            "fees": {
                "assumed_fee_rate": FEE_RATE,
                "charged_on": "buy_and_sell",
                "fee_basis": "order_amount",
                "net_of_fees": list(NET_OF_FEES),
                "gross_suffix": "_gross",
                "book_returns": "net",
                "decision": "#1317",
            },
        },
        "caveats": [
            "Aucun dividende n'est crédité au livre fictif, et la référence est "
            "lue en prix elle aussi — la comparaison est symétrique, mais un ETF "
            "de capitalisation réinvestit ses coupons dans son propre cours et "
            "garde donc un avantage que ce lot ne corrige pas.",
            "Frais de courtage supposés : 1 % à l'achat et 1 % à la vente, "
            "chacun sur le montant de son ordre. Le taux de réussite, le "
            "rendement moyen réalisé et le rendement du livre séance par séance "
            "(TWR, drawdown, alpha) sont nets de ces frais, le brut est servi à "
            "côté. Une ligne dont la séance d'entrée ou de sortie n'est pas "
            "chaînée ne paie pas ce frais-là, et elle est comptée sous "
            "`fees_not_charged`. Aucun écart achat-vente ni impact de marché "
            "n'est compté.",
            "Le livre ne porte que des lignes en euro et en dollar, parce que le "
            "dépôt n'a qu'un seul chemin de change. Une proposition sur une "
            "autre devise est enregistrée et reste en attente d'entrée.",
            "Les propositions ne sont pas des recommandations d'achat et aucune "
            "n'est exécutée : ce livre existe pour noter un dispositif, pas pour "
            "décider à la place de son utilisateur.",
        ],
    }
