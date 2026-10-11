"""La courbe comparative de la watchlist — base 100 sur un an.

Mesures : `docs/phase0/watchlist.md` §4. Décisions : `docs/watchlist-chart.md`.

## Ce que ce graphe NE PORTE PAS, et pourquoi

**La courbe du portefeuille n'y est pas.** Mesuré en Phase 0 : elle vaut
71,29 € au premier point et 295,01 € au dernier, mais l'essentiel de l'écart
vient des VERSEMENTS — une courbe de valeur monte quand on verse. Rebasée
base 100 à côté de titres, elle afficherait **+314 %** et serait lue comme une
performance de 314 %. Ce serait le faux vert que le dépôt proscrit partout, et
il serait au centre de l'écran.

La comparaison portefeuille existe déjà, ailleurs, et correctement :
`/portfolio/benchmark`, flux pour flux, avec ses `caveats`.

**Une seule référence, le S&P 500.** Une seconde n'ajoute rien qu'une ligne de
plus à démêler.

## Le rebasage, et ce qu'il ne dit pas

Mesuré le même jour : `AIXA.DE` à **37,54 €**, `CRWD` à **206,74 $**, `^GSPC` à
**7 656,98 points**. Tracées en valeur absolue, les deux premières sont des
lignes plates au bas d'un graphe réglé sur 7 657. Le rebasage n'est pas une
finition, c'est la condition d'existence du graphe.

**Il est fait EN DEVISE LOCALE, sans aucune conversion de change**, et le
payload le NOMME (`fx_converted: false`, `rebase_scope`). Convertir ajouterait
la performance de l'EUR/USD à celle du titre — exactement le raisonnement qui a
fait retirer la conversion de `/ticker/{s}/volatility`. Un lecteur ne doit
jamais croire comparer des euros.

## Le calendrier : UNION, comme `portfolio_history`

Mesuré sur 26 séries d'un an : **UNION 258 séances, INTERSECTION 246**, soit
**4,7 % de points perdus** par l'intersection — à comparer aux 4,9 % mesurés
par `portfolio_history` sur son propre portefeuille. Même phénomène (jours
fériés XETRA, NYSE et Euronext non alignés), même réponse.

`/portfolio/risk` intersecte, et il a raison POUR UNE COVARIANCE : un rendement
n'existe pas sans ses deux bornes. Un graphe n'a pas cette contrainte — une
courbe vaut quelque chose tous les jours où sa place cote.

Le report est **borné et nommé série par série** (`carried_forward_points`),
et il ne franchit jamais `MAX_CARRY_FORWARD_DAYS`. Au-delà, le point est
`null` : reporter une clôture de trois semaines produirait une courbe lisse et
fausse.

## Le coût : UN appel, pas dix

Mesuré le 2026-09-13 : les séries des titres sont **exactement celles des six
colonnes gratuites** — même période, même intervalle, même `auto_adjust=False`,
donc **même clé de cache** `yfinance:HISTORY_1Y_1D_RAW:{SYM}`. Relevé sur
10 titres : **10 hits, 0 miss**. Le graphe ne repaie rien.

Demander la série ajustée des dividendes aurait coûté **un second jeu de clés**
— 10 hits deviennent 0 hits et 10 miss, et le cache passe de 10 à 20 entrées
pour la même fenêtre. C'est la raison technique de garder `auto_adjust=False` ;
la raison de fond est qu'un graphe et un tableau qui se regardent doivent
montrer la même série.

Reste **un** appel réseau propre à ce graphe : l'indice. Mesuré à **0,55 s** à
froid, 251 séances. `auto_adjust` ne le change pas — un indice ne verse pas de
dividende — donc le même réglage est sûr des deux côtés.

Conséquence assumée, et nommée dans le payload : les courbes sont des
**rendements de PRIX**, hors dividendes, comme les variations du tableau.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import date, timedelta
from typing import Any, Mapping, Sequence

from app.config_routing import ROUTING_POLICY
from app.routing import try_sources_chain
from app.services.portfolio_history import MAX_CARRY_FORWARD_DAYS
from app.services.watchlist import (
    PRICE_SERIES,
    RETURNS,
    SERIES_INTERVAL,
    SERIES_PERIOD,
    SESSION_BOUNDARY,
    parse_closes,
    session_cutoff,
)

logger = logging.getLogger(__name__)

# v2 : la séance EN COURS est écartée (`session_boundary`), la MÊME borne que
# le tableau. Mesuré avant : une bougie partielle sur UNE série ajoutait une
# date au calendrier UNION, `sessions` passait de 260 à 261, et 6 séries sur 7
# recevaient un point par REPORT. Ces 6 reports étaient NOMMÉS dans
# `carried_forward_dates` ; le seul point non nommé du graphe était celui de la
# série qui portait la bougie. Bump DOCUMENTAIRE comme celui du tableau : ce
# numéro n'entre dans aucune clé de cache.
CHART_SHAPE_VERSION = "v2"

FAMILY = "watchlist_chart"

# L'indice de référence, et lui seul.
#
# `^GSPC` est le ticker Yahoo officiel du S&P 500, déjà déclaré dans
# `YFinanceService.YAHOO_INDICES["SP500"]` — on ne recopie pas une chaîne qui
# existe, on la lit. Mesuré : 0,55 s à froid, 251 séances sur la fenêtre.
#
# **Pas de seconde référence.** Le portefeuille a un benchmark — `ISDW.L`, MSCI
# World Islamic — mais il répond à une autre question, flux pour flux, et
# l'ajouter ici mettrait deux références de natures différentes sur un même
# axe. Une ligne de plus n'ajoute pas une information, elle en dilue une.
BENCHMARK_KEY = "SP500"
BENCHMARK_LABEL = "S&P 500"

# La valeur posée à la séance de base. Nommée plutôt qu'écrite en dur dans le
# calcul : c'est une convention, et le payload la sert.
BASE_VALUE = 100.0

# Décimales servies sur une valeur rebasée. **Trois, et c'est une mesure, pas
# une habitude.**
#
# Un flottant Python sérialisé en entier porte dix-sept chiffres — dont les
# quinze derniers ne veulent rien dire : une clôture yfinance a deux décimales
# de sens, et le rapport de deux clôtures n'en crée pas.
#
# Relevé le 2026-09-13 sur les sept séries de fixtures, 258 séances :
#
#     précision brute       27,5 Ko
#     arrondi à 4 décimales 16,2 Ko   (-41 %)
#     arrondi à 3 décimales 15,0 Ko   (-45 %)
#     arrondi à 2 décimales 13,9 Ko   (-49 %)
#
# Trois décimales coûtent **45 % de moins** et introduisent un écart maximal de
# **0,0005 point de base 100** — cinq dix-millièmes de point de pourcentage sur
# une courbe. Ce n'est pas une troncature de mesure : c'est le refus de servir
# des chiffres que l'entrée n'a jamais portés.
#
# Le payload le NOMME (`value_decimals`), pour qu'un lecteur qui compare deux
# points sache à quelle décimale s'arrêter.
VALUE_DECIMALS = 3

# Plafond de séries tracées, indice NON COMPRIS.
#
# Mesuré en Phase 0 : à 25 séries le payload dense pèse 52,1 Ko et se sert très
# bien — **ce n'est pas le réseau qui cède, c'est la lecture**. Au-delà d'une
# dizaine de courbes, aucune palette ne les distingue et la légende déborde le
# graphe.
#
# La troncature n'est JAMAIS muette : `total` et `count` diffèrent, exactement
# comme sur `WATCHLIST_MAX_SYMBOLS`.
MAX_SERIES = 10

# --- Ce que le payload NOMME plutôt que de le laisser déduire ---------------
REBASE = "base_100"
REBASE_SCOPE = "native_currency"
CALENDAR_RULE = "union"
STALE_PRICE_POLICY = "carry_forward"

REASON_NO_PRICE_SERIES = "no_price_series"
REASON_NO_BASE = "no_usable_base"


def union_calendar(series: Mapping[str, Sequence[tuple[date, float]]]) -> list[date]:
    """Toutes les dates de toutes les séries, triées. Aucune n'est écartée.

    C'est la règle D4, transposée : une courbe vaut quelque chose tous les jours
    où SA place cote, et l'intersection perdrait 4,7 % des points sur des jours
    fériés qui ne tombent pas au même endroit d'un pays à l'autre.
    """
    days: set[date] = set()
    for closes in series.values():
        days.update(day for day, _ in closes)
    return sorted(days)


def carry_forward(
    closes: Sequence[tuple[date, float]],
    calendar: Sequence[date],
    *,
    max_days: int = MAX_CARRY_FORWARD_DAYS,
) -> tuple[list[float | None], list[str]]:
    """Aligne une série sur le calendrier, en reportant la dernière clôture.

    Rend `(valeurs, dates reportées)`. Une valeur vaut `null` quand :

    - la série n'a pas encore commencé à cette date — **et c'est une absence,
      pas un zéro** : une courbe qui démarre plus tard ne vaut pas 0 avant ;
    - le report dépasserait `max_days`. Reporter une clôture de trois semaines
      produirait une courbe lisse et fausse, ce qui est pire qu'un trou :
      un trou se voit, un lissage non.

    Le report est **nommé** : chaque date reportée est rendue, donc le front
    peut les marquer sans les recalculer.
    """
    by_day = dict(closes)
    values: list[float | None] = []
    carried: list[str] = []
    last_day: date | None = None
    last_value: float | None = None

    for day in calendar:
        if day in by_day:
            last_day, last_value = day, by_day[day]
            values.append(last_value)
            continue
        if last_day is None or last_value is None:
            # La série n'a pas commencé. `None`, jamais 0.
            values.append(None)
            continue
        if (day - last_day).days > max_days:
            values.append(None)
            continue
        values.append(last_value)
        carried.append(day.isoformat())

    return values, carried


def base_index(values: Sequence[float | None]) -> int | None:
    """L'indice de la première valeur utilisable — celle qui vaudra 100.

    « Utilisable » veut dire non nulle ET non zéro : rebaser sur zéro
    diviserait par zéro, et rebaser sur `None` n'a pas de sens. Rend `None`
    quand la série n'a aucune base, auquel cas elle est servie entièrement à
    `null` avec sa raison.
    """
    for position, value in enumerate(values):
        if value is not None and value != 0:
            return position
    return None


def rebase(values: Sequence[float | None]) -> tuple[list[float | None], int | None]:
    """Base 100 sur la première valeur utilisable. Rend `(valeurs, position)`.

    **Le 100,0 de la séance de base est une MESURE, pas un remplissage** : il
    dit « le point de départ », et le servir à `null` perdrait le seul repère
    du graphe. Les valeurs avant la base restent `null` — la série n'existait
    pas.
    """
    position = base_index(values)
    if position is None:
        return [None] * len(values), None
    base = values[position]
    out: list[float | None] = []
    for index, value in enumerate(values):
        if index < position or value is None:
            out.append(None)
        else:
            out.append(round(value / base * BASE_VALUE, VALUE_DECIMALS))
    return out, position


def build_series_entry(
    symbol: str,
    kind: str,
    closes: Sequence[tuple[date, float]],
    calendar: Sequence[date],
    reference_base: date | None,
) -> dict[str, Any]:
    """Une série du payload : valeurs rebasées, base, report, et son honnêteté.

    `partial` dit que cette série ne démarre PAS à la séance de référence. Elle
    n'est ni écartée ni tronquée — elle est servie avec sa propre `base_date`,
    et le drapeau prévient qu'une comparaison avec elle commence plus tard.
    Écarter une série courte reviendrait à faire disparaître un favori du
    graphe ; la rebaser sur la séance de référence où elle n'existe pas
    reviendrait à inventer un point.
    """
    if not closes:
        return {
            "symbol": symbol,
            "kind": kind,
            "values": [None] * len(calendar),
            "base_date": None,
            "partial": True,
            "sessions": 0,
            "carried_forward_points": 0,
            "carried_forward_dates": [],
            "unavailable_reason": REASON_NO_PRICE_SERIES,
        }

    aligned, carried = carry_forward(closes, calendar)
    values, position = rebase(aligned)
    base_date = calendar[position] if position is not None else None

    return {
        "symbol": symbol,
        "kind": kind,
        "values": values,
        "base_date": base_date.isoformat() if base_date else None,
        # `partial` compare à la séance de RÉFÉRENCE, celle de l'indice. Une
        # série qui démarre le même jour n'est pas partielle ; une série qui
        # démarre plus tard l'est, et le graphe doit le dire.
        "partial": base_date is not None and reference_base is not None
        and base_date > reference_base,
        "sessions": len(closes),
        "carried_forward_points": len(carried),
        "carried_forward_dates": carried,
        "unavailable_reason": None if position is not None else REASON_NO_BASE,
    }


async def load_index(yfinance: Any, symbol: str) -> tuple[str, Any]:
    """La série de l'indice. Même politique de routing que les titres.

    **Une seule politique pour les deux**, et c'est délibéré : c'est le même
    appel, à la même source, sur la même fenêtre. En déclarer une seconde
    laisserait deux vérités à maintenir, et le jour où l'une changerait sans
    l'autre l'indice et les titres ne seraient plus comparables.
    """
    policy = ROUTING_POLICY["watchlist_series"]

    def build(name: str):
        async def fetch() -> Any:
            if name != "yfinance" or yfinance is None:
                return None
            return await yfinance.get_history(
                symbol,
                period=SERIES_PERIOD,
                interval=SERIES_INTERVAL,
                auto_adjust=False,
            )

        return fetch

    try:
        return await try_sources_chain(
            [(name, build(name)) for name in policy], symbol
        )
    except Exception as e:  # noqa: BLE001
        logger.warning("watchlist chart : indice %s inaccessible (%s)", symbol, e)
        return "none", None


def build_payload(
    series: Sequence[Mapping[str, Any]],
    calendar: Sequence[date],
    *,
    benchmark_symbol: str,
    total: int,
    count: int,
) -> dict[str, Any]:
    """L'enveloppe. Dense : les dates une fois, puis un tableau aligné par série.

    Mesuré en Phase 0 : **52,1 Ko contre 144,2 Ko** pour la forme naïve à
    25 séries, soit 2,8 fois moins. Et c'est aussi la forme qui rend la règle
    UNION vérifiable — un `null` dans un tableau aligné est un trou visible à sa
    date, là où une liste de paires le rendrait indiscernable d'une série plus
    courte.

    **200 avec `series: []` quand la watchlist est vide**, jamais 404 : c'est
    l'état du premier jour.
    """
    return {
        "shape_version": CHART_SHAPE_VERSION,
        "period": SERIES_PERIOD,
        "rebase": REBASE,
        "rebase_scope": REBASE_SCOPE,
        # Nommé comme `/ticker/{s}/volatility` nomme le sien : un lecteur ne
        # doit pas avoir à déduire qu'aucun change n'est intervenu.
        "fx_converted": False,
        "base_value": BASE_VALUE,
        "value_decimals": VALUE_DECIMALS,
        "price_series": PRICE_SERIES,
        "returns": RETURNS,
        # La MÊME borne que `GET /watchlist`, importée et non recopiée : deux
        # bornes différentes feraient deux dernières séances différentes pour
        # une même série, lue sous une même clé de cache.
        "session_boundary": SESSION_BOUNDARY,
        "calendar_rule": CALENDAR_RULE,
        "stale_price_policy": STALE_PRICE_POLICY,
        "max_carry_forward_days": MAX_CARRY_FORWARD_DAYS,
        "max_series": MAX_SERIES,
        "benchmark": {
            "symbol": benchmark_symbol,
            "label": BENCHMARK_LABEL,
            "kind": "index",
        },
        # `total` = les favoris en base, `count` = les titres tracés. Les deux
        # diffèrent quand le plafond a tronqué, et c'est la SEULE façon de le
        # voir. L'indice n'entre dans aucun des deux : il n'est pas un favori.
        "total": total,
        "count": count,
        "from": calendar[0].isoformat() if calendar else None,
        "to": calendar[-1].isoformat() if calendar else None,
        "sessions": len(calendar),
        "dates": [day.isoformat() for day in calendar],
        "series": list(series),
        "note": (
            "Base 100 à la première séance utilisable de chaque courbe, EN "
            "DEVISE LOCALE : aucune conversion de change n'a eu lieu "
            "(`fx_converted: false`). Deux courbes de devises différentes "
            "comparent donc deux rendements locaux, ce qui est la question "
            "posée — les convertir ajouterait la performance du change à celle "
            "du titre. Les clôtures sont ajustées des splits et PAS des "
            "dividendes : ce sont des rendements de PRIX. Calendrier UNION avec "
            "report borné de la dernière clôture connue, reports nommés série "
            "par série. La séance EN COURS est écartée par la même règle "
            "calendaire que le tableau (`session_boundary`) : le dernier point "
            "de chaque courbe est une séance close, au prix d'un retard de 3 h "
            "à 18 h selon la place. Une série qui démarre après la séance de "
            "référence est marquée `partial` — le drapeau qualifie le DÉBUT de "
            "la série, jamais sa fin — et garde sa propre `base_date`. La courbe du "
            "PORTEFEUILLE n'est pas ici : rebasée, elle afficherait une "
            "performance venue des versements — `/portfolio/benchmark` compare "
            "le portefeuille, flux pour flux."
        ),
    }


async def build_chart(
    yfinance: Any,
    symbols: Sequence[str],
    series_loader: Any,
    *,
    total: int,
    benchmark_symbol: str,
    until: date | None = None,
) -> dict[str, Any]:
    """Assemble le payload complet. Ne lève jamais.

    `series_loader` est injecté — c'est `watchlist.load_series`, qui tape la
    MÊME clé de cache que les six colonnes gratuites. Le passer plutôt que
    l'importer en dur rend ce module testable sans réseau, et dit que la
    réutilisation du cache est un choix explicite.
    """
    kept = list(dict.fromkeys(symbols))[:MAX_SERIES]

    # UNE seule lecture d'horloge, partagée par les séries ET par l'indice.
    # Deux bornes distinctes rouvriraient le défaut par le calendrier UNION :
    # une date d'indice au-delà de la borne des titres ferait un point de plus
    # à toutes les courbes, par report.
    bound = session_cutoff() if until is None else until

    loaded, index = await asyncio.gather(
        series_loader(yfinance, kept) if kept else _none_map(),
        load_index(yfinance, benchmark_symbol),
    )

    closes_by_symbol: dict[str, list[tuple[date, float]]] = {
        symbol: parse_closes(loaded.get(symbol, ("none", None))[1] or [], bound)
        for symbol in kept
    }
    index_closes = parse_closes(index[1] or [], bound)

    everything = {**closes_by_symbol}
    if index_closes:
        everything[benchmark_symbol] = index_closes
    calendar = union_calendar(everything)

    # La séance de RÉFÉRENCE est la première de l'indice : il couvre la fenêtre
    # entière et sert de repère commun. Quand il est muet, on retombe sur la
    # première séance du calendrier — le graphe reste lisible sans lui.
    reference_base = index_closes[0][0] if index_closes else (
        calendar[0] if calendar else None
    )

    series = [
        build_series_entry(symbol, "equity", closes_by_symbol[symbol], calendar, reference_base)
        for symbol in kept
    ]
    series.append(
        build_series_entry(
            benchmark_symbol, "index", index_closes, calendar, reference_base
        )
    )

    return build_payload(
        series,
        calendar,
        benchmark_symbol=benchmark_symbol,
        total=total,
        count=len(kept),
    )


async def _none_map() -> dict[str, tuple[str, Any]]:
    return {}
