"""Courbe de valeur du portefeuille, reconstruite depuis les transactions.

Rien n'est stocké : la valeur d'un jour est `quantité détenue ce jour × clôture
du jour ÷ change du jour`, sommée sur les lignes. Comme partout dans ce module,
`transactions` est la seule source de vérité.

## Trois pièges, tous mesurés, et qui vont dans des sens opposés

**1. Les splits — la courbe naïve est 29,5 % TROP BASSE sur ses deux premiers
points.** `transactions.quantity` est la quantité du jour de l'ordre ; les
séries yfinance sont rétro-ajustées sur la base d'aujourd'hui, sur toute leur
longueur. CRWD a splitté 4:1 le 2026-07-02, quatre mois après la vente de la
ligne, et les points de mars s'en trouvent divisés par 3,951 :

```
2026-03-03  naïf 55,06 EUR   corrigé 71,29 EUR   +29,5 %
2026-03-04  naïf 58,20 EUR   corrigé 75,23 EUR   +29,3 %
```

**2. Le rétro-ajustement des DIVIDENDES — la courbe est TROP BASSE presque
partout.** `Ticker.history()` rend par défaut `Close = Adj Close`, une série
rebasée pour qu'un réinvestissement des coupons donne une performance continue.
C'est ce qu'il faut pour un rendement, jamais pour une valeur. Mesuré sur le
portefeuille réel :

```
points déplacés   : 117 / 123
écart maximal     : 2026-03-05   brut 108,87 EUR -> ajusté 103,68 EUR (-4,77 %)
dernier point     : identique (le facteur d'ajustement vaut 1 à la fin)
```

Contrôle qui tranche : RIO cotait **93,37** le 2026-03-05, la série ajustée dit
**88,88**, et le prix de transaction réellement saisi ce jour-là vaut **93,44**.
Une courbe bâtie sur la série ajustée passe donc SOUS ce qui a été payé.

D'où `auto_adjust=False` : `Close` reste ajusté des splits — ce qu'on veut,
puisque les quantités le sont aussi — et cesse de l'être des dividendes.

**Commentaire croisé — lire avec le bloc jumeau de `portfolio_benchmark.py`.**
Ce module et le benchmark demandent des séries OPPOSÉES au même fournisseur, et
ce n'est pas une incohérence à « harmoniser » :

| module | `auto_adjust` | série | question |
|---|---|---|---|
| `portfolio_history` (ici) | **`False`** | `close_split_adjusted_only` | ce que la ligne **VALAIT** ce jour-là |
| `portfolio_benchmark` | `True` (défaut) | `close_total_return` | ce que l'argent a **RAPPORTÉ** |

Ici, la série brute est imposée par le FAIT : une valeur de portefeuille est ce
qu'on aurait encaissé en vendant ce jour-là, et la série ajustée passe sous les
prix réellement payés. Là-bas, le rendement total est imposé par la SYMÉTRIE :
le XIRR du portefeuille compte déjà ses dividendes comme des entrées, et
ignorer ceux du benchmark le pénaliserait de 1,50 point, mesuré.

Un test verrouille que les deux constantes `PRICE_SERIES` diffèrent — les
égaliser « pour la cohérence » casserait l'un des deux.

**3. Le calendrier — UNION ou INTERSECTION (décision D4).** Retenu : **UNION**,
avec report de la dernière clôture connue. Mesuré : 123 séances contre 117,
soit **4,9 % de points perdus** par l'intersection, sur des jours fériés XETRA
et NYSE non alignés (2026-04-06, 05-01, 05-25, 06-19, 07-03) plus la séance
européenne du jour, que yfinance rend encore à `NaN` en fin d'après-midi.

`/portfolio/risk` intersecte, et il a raison **pour une covariance** : un
rendement n'existe pas sans ses deux bornes. Une valeur de portefeuille n'a pas
cette contrainte — un portefeuille vaut quelque chose tous les jours où au
moins une place cote. Les deux règles sont justes, chacune pour sa question, et
c'est pourquoi celle-ci est **nommée dans le payload** (`calendar_rule`,
`stale_price_policy`) au lieu d'être déduite.

Le report est **borné et signalé** : chaque point liste les lignes dont la
clôture vient d'un jour antérieur (`stale_lines`), et aucun report ne franchit
`MAX_CARRY_FORWARD_DAYS`. Au-delà, la ligne n'est pas valorisée et le point est
marqué incomplet — reporter une clôture de trois semaines produirait une courbe
lisse et fausse, ce qui est exactement le genre de faux vert que ce dépôt
proscrit.

## Le change : recherche vers l'arrière, et son ancienneté est SERVIE

Chaque point est converti par le dernier taux connu **à sa date ou avant**,
jamais par un taux postérieur — `fx_rule: "backward_lookup"`. C'est
l'invariant de la PR #40 : un payload ne peut pas dater sa conversion après sa
propre séance de référence.

La règle était appliquée depuis le premier jour ; ce qui manquait était de
pouvoir la **vérifier depuis la réponse**. `fx_max_staleness_days` donne le
plus grand écart, en jours calendaires, entre la date d'un point et celle du
taux qui l'a converti. Le taux daté du jour J est celui de sa FIN de journée
(`FXService.get_eurusd_daily_series`). Mesuré sur le portefeuille réel : **0** — la série
`EURUSD=X` couvre chacune des 123 séances de la fenêtre, y compris les jours
fériés d'une place où l'autre cote encore. Aucun point n'est donc converti par
un taux plus vieux que lui.

**`0` est un fait mesuré, pas une absence de mesure**, et il se distingue de
`null` : `0` dit « un taux a servi, et il était du jour même », `null` dit
« aucun taux n'a servi ». Le jour où la série de change aura un trou — un
1er janvier, une panne de la source — le chiffre montera et la réponse le
dira, sans qu'aucune courbe ne devienne visiblement absurde entre-temps.

`null` et non `0` sur un portefeuille intégralement en euros : aucun taux n'a
servi, et `0` affirmerait « le change était frais » sur des points où il n'y a
jamais eu de change.

## Ce que la courbe n'est PAS

Ce n'est pas une performance : elle monte quand on verse et descend quand on
retire. Le rendement se lit dans `xirr` (`/summary`) et le benchmark compare
flux pour flux. Le payload le dit dans `note` plutôt que de laisser un lecteur
prendre une pente pour un rendement.
"""

from __future__ import annotations

from bisect import bisect_right

import logging
from datetime import date, datetime
from typing import Any, Mapping, Sequence

from app.services.portfolio_engine import SplitMap, _as_date, _num, split_factor

logger = logging.getLogger(__name__)

HISTORY_SHAPE_VERSION = "v1"

CALENDAR_RULE = "union"
STALE_PRICE_POLICY = "carry_forward"
PRICE_SERIES = "close_split_adjusted_only"

# Règle de sélection du taux de change, nommée dans le payload.
#
# **Recherche vers l'ARRIÈRE uniquement**, jamais « le plus proche dans les
# deux sens ». C'est l'invariant posé par la PR #40 sur `/portfolio/risk` : un
# payload ne peut pas dater sa conversion APRÈS sa propre séance de référence.
# Un taux postérieur au point n'a pas pu servir à le convertir — le prendre
# ne serait pas « imprécis », ce serait faux.
#
# Le défaut que #40 corrigeait était un champ qui NOMMAIT un taux n'ayant rien
# converti. Ici la règle est appliquée depuis le premier jour ; ce qui manquait
# était de pouvoir le VÉRIFIER depuis la réponse, d'où les deux champs
# ci-dessous plutôt qu'une phrase dans un docstring.
FX_RULE = "backward_lookup"

# Report maximal d'une clôture. Dix jours calendaires couvrent la plus longue
# fermeture réelle d'une place occidentale (Noël/Nouvel An, quatre séances
# encadrées de week-ends) sans jamais lisser une suspension de cotation, qui
# elle dure des semaines et ne doit PAS produire une valeur.
MAX_CARRY_FORWARD_DAYS = 10

# Périodes yfinance, de la plus courte à la plus longue. On prend la première
# qui couvre la fenêtre demandée : `max` sur une ligne de 45 ans pèse 373 Ko
# pour en exploiter six mois.
_PERIODS: tuple[tuple[str, int], ...] = (
    ("1mo", 31),
    ("3mo", 93),
    ("6mo", 186),
    ("1y", 366),
    ("2y", 731),
    ("5y", 1827),
    ("10y", 3653),
)

REASON_NO_TRANSACTION = "no_transaction"
REASON_NO_PRICE_SERIES = "no_price_series"
REASON_NO_FX_SERIES = "no_fx_series"


def period_covering(span_days: int) -> str:
    """Plus courte période yfinance couvrant `span_days`. `"max"` en dernier.

    Une marge de 5 jours est ajoutée : la première transaction peut tomber un
    jour non coté, et il faut alors la clôture précédente pour ouvrir la
    courbe.
    """
    needed = max(span_days, 0) + 5
    for label, days in _PERIODS:
        if needed <= days:
            return label
    return "max"


def parse_closes(rows: Sequence[Mapping[str, Any]]) -> dict[date, float]:
    """Enregistrements `get_history` -> `{date: clôture}`.

    Les `NaN` sont écartés, et c'est indispensable : yfinance en rend un sur la
    séance du jour des places européennes — mesuré le 2026-08-21 sur AIXA.DE et
    ISDW.L. Un `NaN` n'est pas une clôture, et le laisser entrer contaminerait
    toute somme qui le touche, y compris le dernier point de la courbe.
    """
    out: dict[date, float] = {}
    for row in rows or []:
        raw_date = row.get("Date") or row.get("date") or row.get("index")
        raw_close = row.get("Close", row.get("close"))
        if raw_date is None or raw_close is None:
            continue
        try:
            value = float(raw_close)
        except (TypeError, ValueError):
            continue
        if value != value:  # NaN
            continue
        try:
            when = datetime.fromisoformat(str(raw_date)).date()
        except ValueError:
            continue
        out[when] = value
    return out


def quantities_by_day(
    transactions: Sequence[Mapping[str, Any]],
    splits: SplitMap | None = None,
) -> dict[str, list[tuple[date, float]]]:
    """Par ticker, les paliers de quantité `[(date d'effet, quantité), ...]`.

    Quantités dans la base d'AUJOURD'HUI : le facteur de split est appliqué par
    TRANSACTION, jamais par position — deux lots de part et d'autre d'un split
    n'ont pas le même, et c'est le cas normal d'un DCA.

    Les versements sont écartés avant le groupement, comme dans
    `compute_positions` : `CASH` ne cote nulle part.
    """
    by_ticker: dict[str, list[Mapping[str, Any]]] = {}
    for tx in transactions:
        ttype = str(tx.get("transaction_type", "")).upper()
        if ttype not in ("BUY", "SELL"):
            continue
        by_ticker.setdefault(tx["ticker"], []).append(tx)

    steps: dict[str, list[tuple[date, float]]] = {}
    for ticker, rows in by_ticker.items():
        ordered = sorted(rows, key=lambda r: _as_date(r["date"]))
        plan = (splits or {}).get(ticker) or []
        held = 0.0
        points: list[tuple[date, float]] = []
        for tx in ordered:
            when = _as_date(tx["date"])
            quantity = _num(tx.get("quantity")) * split_factor(plan, when)
            held += quantity if str(tx["transaction_type"]).upper() == "BUY" else -quantity
            if points and points[-1][0] == when:
                points[-1] = (when, held)
            else:
                points.append((when, held))
        steps[ticker] = points
    return steps


def _held_on(points: Sequence[tuple[date, float]], when: date) -> float:
    """Quantité détenue au `when`, par dichotomie sur les pas déjà triés.

    D253 (F34, F138) : le balayage linéaire d'avant coûtait un parcours des pas
    PAR JOUR DU CALENDRIER et par ligne. `quantities_by_day` rend déjà ses pas
    en ordre croissant de date — c'est l'invariant que cette dichotomie exige,
    et il est verrouillé par un test plutôt que supposé.

    Le RÉSULTAT est le même au bit près : `points[i][1]` est la quantité
    cumulée à ce pas, pas un incrément. Il n'y a donc aucune addition ici, donc
    aucun ordre de sommation à changer.
    """
    if not points:
        return 0.0
    # `(when, +inf)` se place après tout pas daté du `when` lui-même : on veut
    # le DERNIER pas dont la date est <= when, la veille d'un pas à cette date
    # n'étant pas le bon état.
    index = bisect_right(points, (when, float("inf")))
    if index == 0:
        return 0.0
    return points[index - 1][1]


def dates_triees(series: Mapping[date, float]) -> list[date]:
    """Les dates d'une série, triées une fois pour toutes.

    D253 : à préparer PAR SÉRIE et non par jour. C'est le prix d'entrée de la
    dichotomie de `_carry`, et il se paie une fois.
    """
    return sorted(series)


def _carry(
    series: Mapping[date, float],
    when: date,
    keys: Sequence[date] | None = None,
) -> tuple[float | None, date | None]:
    """Clôture au `when`, ou la dernière connue dans la fenêtre de report.

    D253 (F34, F138) : `keys` sont les dates DÉJÀ TRIÉES de `series`. Sans
    elles, la fonction retombe sur un tri à l'appel — même réponse, mais le
    coût revient. Les appelants de ce module les préparent une fois par série ;
    le paramètre reste optionnel pour qu'un appelant futur ne soit pas cassé,
    jamais pour qu'il s'en dispense.

    Le balayage linéaire d'avant cherchait `max(day for day in series if day <
    when)` en parcourant TOUTE la série, à chaque jour du calendrier et pour
    chaque ligne. La dichotomie rend exactement le même jour : les dates sont
    distinctes (ce sont les clés d'un dict), donc le prédécesseur strict est
    unique et ne dépend d'aucun ordre de sommation.
    """
    if when in series:
        return series[when], when
    jours = keys if keys is not None else sorted(series)
    index = bisect_right(jours, when)
    if index == 0:
        return None, None
    best = jours[index - 1]
    if (when - best).days > MAX_CARRY_FORWARD_DAYS:
        return None, None
    return series[best], best


def build_history(
    transactions: Sequence[Mapping[str, Any]],
    closes: Mapping[str, Mapping[date, float]],
    fx_series: Mapping[date, float],
    *,
    splits: SplitMap | None = None,
    currencies: Mapping[str, str] | None = None,
    until: date,
) -> dict[str, Any]:
    """Courbe complète. Fonction pure : rien n'est allé chercher quoi que ce soit.

    `closes` est indexé par ticker PORTEFEUILLE (l'appelant a déjà résolu
    `AIXA` -> `AIXA.DE`), `fx_series` porte EUR/USD par date.
    """
    orders = [
        tx
        for tx in transactions
        if str(tx.get("transaction_type", "")).upper() in ("BUY", "SELL")
    ]
    if not orders:
        return {"points": [], "unavailable_reason": REASON_NO_TRANSACTION}

    start = min(_as_date(tx["date"]) for tx in orders)
    steps = quantities_by_day(orders, splits)
    currency_of = {
        tx["ticker"]: (tx.get("currency") or "EUR").upper() for tx in orders
    }
    currency_of.update({k: v.upper() for k, v in (currencies or {}).items()})

    calendar = sorted(
        {
            day
            for ticker, series in closes.items()
            for day in series
            if start <= day <= until
        }
    )
    if not calendar:
        return {"points": [], "unavailable_reason": REASON_NO_PRICE_SERIES}
    if not fx_series and any(c != "EUR" for c in currency_of.values()):
        return {"points": [], "unavailable_reason": REASON_NO_FX_SERIES}

    points: list[dict[str, Any]] = []
    # Plus grand écart, en jours CALENDAIRES, entre la date d'un point et celle
    # du taux qui l'a converti. Mesuré et non supposé : c'est ce qui rend
    # l'ancienneté du change lisible depuis la réponse au lieu d'être déduite
    # du calendrier de la BCE ou de celui de yfinance.
    #
    # Compté SEULEMENT sur les points où un taux a réellement servi. Un
    # portefeuille intégralement en euros n'en utilise aucun : son écart
    # maximal est `null`, pas `0` — `0` affirmerait « le change était frais »
    # sur des points où il n'y a jamais eu de change.
    fx_max_staleness: int | None = None
    # D253 : les dates triées, UNE FOIS par série, avant la boucle. Préparées
    # dans la boucle elles auraient coûté un tri par jour du calendrier.
    fx_keys = dates_triees(fx_series)
    close_keys = {ticker: dates_triees(series) for ticker, series in closes.items()}
    for day in calendar:
        rate, rate_date = _carry(fx_series, day, fx_keys)
        total = 0.0
        priced = 0
        held_lines = 0
        stale: list[str] = []
        unpriced: list[str] = []
        fx_used_on_this_point = False
        # ON BOUCLE SUR LES LIGNES DÉTENUES, pas sur les séries disponibles.
        # Boucler sur `closes` ferait disparaître une ligne dont la source est
        # muette : elle ne serait ni valorisée, ni comptée comme non valorisée,
        # et `complete` resterait `true` sur un point amputé. Le faux vert
        # exact que ce dépôt proscrit.
        for ticker in sorted(steps):
            quantity = _held_on(steps.get(ticker, []), day)
            if abs(quantity) <= 1e-9:
                continue
            held_lines += 1
            series = closes.get(ticker)
            if not series:
                unpriced.append(ticker)
                continue
            close, close_day = _carry(series, day, close_keys.get(ticker))
            currency = currency_of.get(ticker, "EUR")
            if close is None or (currency != "EUR" and rate is None):
                unpriced.append(ticker)
                continue
            value = quantity * close
            if currency != "EUR":
                value /= rate
                fx_used_on_this_point = True
            total += value
            priced += 1
            if close_day != day:
                stale.append(ticker)

        if fx_used_on_this_point and rate_date is not None:
            staleness = (day - rate_date).days
            if fx_max_staleness is None or staleness > fx_max_staleness:
                fx_max_staleness = staleness

        points.append(
            {
                "date": day.isoformat(),
                # `null` et non `0` quand rien n'est valorisable : un
                # portefeuille dont aucune ligne n'a de prix ne vaut pas zéro,
                # on ignore ce qu'il vaut. Un `0` ferait plonger la courbe.
                "value_eur": total if priced else None,
                "lines_held": held_lines,
                "lines_priced": priced,
                # Le complément honnête de la règle UNION : ces lignes-là
                # portent une clôture d'un jour antérieur. Sans la liste, une
                # courbe reportée est indiscernable d'une courbe cotée.
                "stale_lines": stale,
                "unpriced_lines": unpriced,
                "complete": priced == held_lines,
            }
        )

    complete = [p for p in points if p["complete"]]
    return {
        "points": points,
        "unavailable_reason": None,
        "fx_rule": FX_RULE,
        "fx_max_staleness_days": fx_max_staleness,
        "from": calendar[0].isoformat(),
        "to": calendar[-1].isoformat(),
        "sessions": len(points),
        "complete_points": len(complete),
        "carried_forward_points": sum(1 for p in points if p["stale_lines"]),
        # Les lignes DÉTENUES sur la fenêtre, et celles dont la série a
        # répondu — les deux ensembles diffèrent dès qu'une source est muette.
        "tickers": sorted(steps),
        "tickers_priced": sorted(closes),
    }
