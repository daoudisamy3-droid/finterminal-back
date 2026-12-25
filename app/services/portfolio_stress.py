"""Stress tests historiques — 2008, 2020, 2022, sur l'exposition d'AUJOURD'HUI.

Décision : `docs/portfolio-historical-stress.md`.
Mesures : `docs/phase0/portfolio-historical-stress.md`.
Sonde rejouable : `python -m scripts.measure_historical_stress`.

CE QUE CE MODULE MESURE, ET CE QU'IL NE MESURE PAS
---------------------------------------------------

Il applique les poids de la clôture `as_of` — ceux d'aujourd'hui — à des
rendements de 2008, 2020 et 2022, c'est-à-dire à une histoire où ce
portefeuille **n'existait pas**. C'est licite, et c'est licite à UNE
condition : que la mesure soit nommée pour ce qu'elle est partout où elle est
servie. Elle répond à « ce que l'exposition d'aujourd'hui aurait subi pendant
CET épisode », et à rien d'autre. C'est une **exposition hypothétique**,
contrefactuelle par construction.

Elle n'est donc **jamais** un rendement réellement obtenu. Le mot que tout
lecteur pressé emploierait à sa place — celui qui commence par « perf » — est
**interdit sur cette route**, et un test le compte dans tout ce qui est servi :
la seule occurrence tolérée est le chemin d'API ci-dessous. L'histoire réelle
du portefeuille est déjà mesurée ailleurs, par le `twr` de
`/api/v1/portfolio/performance`. **Deux mesures, deux questions, jamais
réconciliées** : c'est l'idiome déjà en place ici (`twr` contre
`value_change` ; `/portfolio/risk` qui valorise à la clôture contre
`/portfolio/summary` qui valorise au prix de marché, chacun disant lequel il
est).

LA COUVERTURE EST LA MOITIÉ DE LA RÉPONSE
------------------------------------------

Un « impact du portefeuille en 2008 » qui ne dirait pas quelle PART est
couverte serait un faux : la profondeur d'historique par ligne est mesurée, et
2008 ne couvre pas tout le portefeuille. Chaque épisode sert donc sa
couverture **en poids ET en lignes**, sur le modèle de
`/portfolio/benchmark/composition`, et chaque ligne non couverte porte **sa
raison nommée** — jamais un `0.0` muet.

**Les poids ne sont JAMAIS renormalisés à 100 % sur les lignes couvertes.**
Ce serait cacher le trou. Les poids servis par ligne somment à
`weight_covered`, pas à 1 — et un test l'épingle. La grandeur ramenée à la
part couverte existe, mais comme **seconde** grandeur explicitement étiquetée,
jamais à la place de la première.

DEUX GRANDEURS ÉTIQUETÉES, JAMAIS L'UNE SANS L'AUTRE
-----------------------------------------------------

1. `impact_pct` — `Σ w_i · r_i` sur les lignes COUVERTES, poids réels. Elle
   est **incomplète** dès qu'une ligne manque : la part non couverte n'apporte
   aucun rendement à cette somme, et ce n'est pas un zéro mesuré. Son rendement
   est inconnu, donc le sens de l'écart aussi (D41). Le payload le dit
   (`is_understated_by_construction`, nom conservé).
2. `impact_on_covered_part_pct` — la même, divisée par `weight_covered`.
   Étiquetée « sur la part couverte seulement ».

Même forme que les deux bases de l'écart ROIC − WACC : l'asymétrie est
ÉTIQUETÉE, pas corrigée.

LES DATES D'ÉPISODE SONT MESURÉES, PAS ÉCRITES EN DUR
-----------------------------------------------------

Seule la **fenêtre calendaire de recherche** est une constante. Le pic et le
creux sont dérivés des clôtures quotidiennes d'une série de référence NOMMÉE,
`^GSPC`, déjà présente dans la pile servie (`config_portfolio`,
`YFinanceService.YAHOO_INDICES`). Les dates mesurées, le nom de la série et le
drawdown de référence sont dans le payload.

Mesuré le 2026-10-10 : `^GSPC` sert **24 811 séances depuis 1927-12-30**, donc
très au-delà du besoin. Et le choix de la série ne déplace **aucune** des six
dates : `^SP500TR` (rendement total, 9 766 séances depuis 1988-01-04) rend
exactement les mêmes pic et creux sur les trois épisodes, seule l'amplitude
du drawdown change. `^GSPC` est retenu parce qu'il est déjà servi et qu'il
porte 61 ans de plus ; le drawdown de référence est donc un drawdown de PRIX
et le payload le nomme (`reference.price_series`).

LA DEVISE PÈSE, ET ELLE EST CONVERTIE
--------------------------------------

Mécanisme déjà câblé par `/portfolio/risk`, réutilisé tel quel : fixing ECB,
série `EXR.D.USD.EUR.SP00.A`, conversion sur les **PRIX** avant le rendement,
jour sans taux → **refus nommé**, jamais d'interpolation ni de report de la
veille (`etape0_fx.md`). Deux blocs symétriques, `portfolio` (USD) et
`portfolio_eur` (devise de compte), comme `/portfolio/risk` les sert déjà.

Profondeur de la série ECB, mesurée le 2026-10-10 : elle commence le
**1999-01-04** (1,1789). Elle couvre donc les trois épisodes. Un épisode
antérieur à 1999 sortirait en refus nommé, pas en chiffre non converti.

LE RENDEMENT TOTAL, PAS LE PRIX
--------------------------------

Les rendements de ligne sont des rendements TOTAUX, reconstruits depuis
`Close` et `Dividends` par `app/services/total_return.py` — jamais lus dans
`Adj Close`, qui est faux d'un facteur 100 sur les lignes cotées en
sous-unité. C'est la règle du dépôt pour un rendement réalisé, et l'écart
n'est pas cosmétique : mesuré, il vaut jusqu'à **9,46 points** sur RIO en 2022
et 7,73 sur EOG.
"""

from __future__ import annotations

from bisect import bisect_right

import asyncio
import logging
from datetime import date, datetime, timezone
from typing import Any, Mapping, NamedTuple, Sequence

from app.cache import Cache
from app.config import CACHE_TTL
from app.exceptions import OutOfCoverageError, SourceUnavailableError, TickerNotFoundError
from app.services.risk import (
    FX_SOURCE_ECB,
    convert_to_eur,
    convert_to_usd,
    last_closed_session_date,
    load_quote_metadata,
    parse_closes,
    positions_fingerprint,
    session_check_block,
)
from app.services.ticker_mapping import resolve_quote_ticker
from app.services.total_return import (
    TOTAL_RETURN_RULE,
    parse_dividends,
    total_return_levels,
)

logger = logging.getLogger(__name__)

# --- Forme, vocabulaire, et le nom de la mesure -------------------------------

#: v1 : première forme. Elle entre dans la clé de cache, donc tout changement
#: de forme OU de contenu servi la bumpe — règle du dépôt, et ici le payload
#: est caché 7 jours comme celui de `/portfolio/risk`.
#: **v3** : `session_check` (D90-2) ; l'entrée v2 chaude du 04/12 portait
#: AIXA au 03/12 sans le dire.
STRESS_SHAPE_VERSION = "v3"

#: Le document de MESURE, servi dans le payload et cité par chaque texte qui
#: porte un chiffre. Un chiffre servi sans sa mesure commitée est exactement ce
#: que ce dépôt interdit.
MEASUREMENT_DOC = "docs/phase0/portfolio-historical-stress.md"
DECISION_DOC = "docs/portfolio-historical-stress.md"

#: Ce que la mesure EST, servi dans chaque payload. Pas un commentaire : un
#: champ. Un lecteur de l'API n'a pas à ouvrir le dépôt pour l'apprendre.
MEASURE_KIND = "hypothetical_exposure"

MEASURE_LABEL = (
    "exposition hypothétique : les poids de la clôture `as_of` appliqués aux "
    "rendements de l'épisode, sur une histoire où ce portefeuille n'existait "
    "pas. Contrefactuelle par construction. Ce n'est PAS un rendement "
    "réellement obtenu, et l'histoire réelle du portefeuille est mesurée "
    "ailleurs, par le `twr` de `/portfolio/performance` — deux mesures, deux "
    "questions, jamais réconciliées."
)

#: Les deux étiquettes des deux grandeurs. Elles sont servies telles quelles :
#: c'est l'étiquette qui rend les deux nombres non interchangeables.
LABEL_WHOLE_PORTFOLIO = "sur le portefeuille entier, part non couverte comprise"
LABEL_COVERED_ONLY = "sur la part couverte seulement"

#: Base de chaque grandeur, nommée comme `bases` l'est pour l'écart ROIC−WACC.
BASIS_WHOLE = "somme_des_rendements_ponderes_sur_les_seules_lignes_couvertes"
BASIS_COVERED = "impact_pct_divise_par_weight_covered"

#: D41 (mesuré le 2026-11-27) : « SOUS-ESTIMÉE » était servi sur une HAUSSE de
#: +38,36 %. Le rendement d'une ligne non couverte est inconnu, donc le sens de
#: l'écart aussi : la phrase ne dit que le poids qui manque.
UNDERSTATEMENT_NOTE = (
    "somme INCOMPLÈTE : {uncovered} % du poids n'a pas de rendement sur cet "
    "épisode et n'y ajoute rien. Ce rendement est inconnu, donc le sens de "
    "l'écart aussi. Les poids ne sont jamais ramenés à 100 %."
)

#: La NOTE servie dans chaque payload, et le seul endroit du module où des
#: chiffres mesurés sont écrits en clair. Trois règles s'y appliquent :
#:
#: 1. **aucun chiffre qui dépende de la COMPOSITION du portefeuille.** La
#:    couverture bouge à chaque transaction : l'écrire ici la rendrait fausse
#:    sans que personne ne la relise. Elle vit dans le payload, mesurée à
#:    chaque appel, et nulle part ailleurs.
#: 2. tout pourcentage écrit ici doit se retrouver LITTÉRALEMENT dans
#:    `docs/phase0/portfolio-historical-stress.md` — un test le balaie par
#:    regex sur les textes réellement servis (OpenAPI réelle et
#:    `list_tools()`), sans aucune liste de nombres à tenir à jour.
#: 3. les trois drawdowns de référence sont RECOUPÉS contre ceux que le
#:    payload calcule sur les fixtures : une note qui dériverait de la mesure
#:    casse le test, au lieu de vieillir en silence.
HISTORICAL_STRESS_NOTE = (
    "Exposition hypothétique, jamais un rendement obtenu. Épisodes datés sur "
    "les clôtures quotidiennes de `^GSPC` (24 811 séances depuis 1927-12-30) : "
    "pic 2007-10-09 → creux 2009-03-09, drawdown de référence −56,775 % ; "
    "pic 2020-02-19 → creux 2020-03-23, −33,925 % ; pic 2022-01-03 → creux "
    "2022-10-12, −25,425 %. Le choix de la série ne déplace aucune de ces six "
    "dates : `^SP500TR` rend les mêmes 3 fois sur 3, avec des drawdowns de "
    "−55,250 %, −33,790 % et −24,492 % — c'est l'amplitude qui change, pas la "
    "datation. Rendements de ligne en rendement TOTAL reconstruit depuis "
    "`Close` et `Dividends` : l'écart au prix seul vaut jusqu'à 9,46 points "
    "(RIO, 2022). Change au fixing ECB `EXR.D.USD.EUR.SP00.A`, dont la série "
    "commence le 1999-01-04 (1,1789) : un épisode antérieur sortirait en refus "
    "nommé, jamais en chiffre non converti. Mesures : "
    "`docs/phase0/portfolio-historical-stress.md`."
)

#: Série de référence. Nommée, et le payload dit laquelle a tranché.
REFERENCE_SERIES = "^GSPC"
REFERENCE_SERIES_NAME = "S&P 500"
#: Un indice de prix ne sert aucun dividende (mesuré : 0 détachement non nul
#: sur les 24 811 séances de `^GSPC`). Son drawdown est donc un drawdown de
#: PRIX, et il se nomme — là où les rendements de ligne sont des rendements
#: TOTAUX. Les deux ne se comparent pas terme à terme, et c'est dit.
REFERENCE_PRICE_SERIES = "close_price_only"
LINE_PRICE_SERIES = "close_total_return"

#: Devise de MESURE du premier bloc, et devise de COMPTE du second — exactement
#: la paire de `/portfolio/risk`.
BASE_CURRENCY = "USD"
ACCOUNT_CURRENCY = "EUR"

# --- Raisons nommées ---------------------------------------------------------
#
# Chacune nomme une absence d'une NATURE différente. Les confondre enverrait
# chercher la panne au mauvais endroit — la leçon du `reason` de FINRA.

#: La ligne ne cotait pas encore au pic de l'épisode. Fait de profondeur.
REASON_NO_HISTORY = "no_price_history_before_{day}"
#: La ligne cote, mais sa place n'a aucune séance à cette date ni avant, dans
#: la fenêtre chargée. Fait de calendrier.
REASON_NO_SESSION = "no_session_on_or_before_{day}"
#: Le fixing ECB manque à cette séance. Jamais interpolé, jamais reporté.
REASON_NO_FX = "no_fx_fixing_on_{day}"
#: La source de prix n'a pas répondu pour cette ligne.
REASON_SOURCE_UNAVAILABLE = "source_unavailable"
#: Aucune séance de référence dans la fenêtre de recherche : pas d'épisode.
REASON_NO_EPISODE = "no_reference_session_in_search_window"
#: Un terme manquant sur une ligne couverte annule l'agrégat de CE bloc. Un
#: agrégat partiel se lirait comme un agrégat complet.
REASON_INCOMPLETE = "incomplete_covered_returns"
#: AUCUNE ligne couverte : l'épisode existe, le portefeuille n'y était pas.
#: Distincte de `REASON_NO_EPISODE`, qui dit que l'épisode n'a pas pu être
#: daté — deux absences de nature opposée, et les confondre ferait chercher
#: une panne de source là où il n'y a qu'un portefeuille trop jeune. Le cas
#: n'est pas atteint par le portefeuille d'aujourd'hui ; il le serait par un
#: portefeuille entièrement constitué de lignes récentes.
REASON_NO_COVERED_LINE = "no_covered_line_in_this_episode"


def reason_no_history(day: date) -> str:
    return REASON_NO_HISTORY.format(day=day.isoformat())


def reason_no_session(day: date) -> str:
    return REASON_NO_SESSION.format(day=day.isoformat())


def reason_no_fx(day: date) -> str:
    return REASON_NO_FX.format(day=day.isoformat())


# --- Les épisodes : la fenêtre est la SEULE constante ------------------------


class Episode(NamedTuple):
    """Un épisode = une clé, un libellé, et une fenêtre calendaire de RECHERCHE.

    Aucune date de pic ni de creux ici : elles sont mesurées sur la série de
    référence. Une date d'épisode écrite en dur serait un chiffre servi sans
    mesure, ce que ce dépôt interdit partout.

    Les bornes de fenêtre sont larges à dessein : elles encadrent l'épisode
    sans le définir. Elles sont la seule chose que ce module affirme.
    """

    key: str
    label: str
    start: date
    end: date


EPISODES: tuple[Episode, ...] = (
    Episode(
        "crisis_2008",
        "Crise financière de 2008",
        date(2007, 7, 1),
        date(2009, 6, 30),
    ),
    Episode(
        "covid_2020",
        "Choc de mars 2020",
        date(2020, 1, 1),
        date(2020, 6, 30),
    ),
    Episode(
        "tightening_2022",
        "Resserrement monétaire de 2022",
        date(2022, 1, 1),
        date(2022, 12, 31),
    ),
)

#: La fenêtre de chargement du change, par épisode : la fenêtre de recherche
#: elle-même. Mesuré le 2026-10-10 : une requête ECB sur 1990→2026 d'un seul
#: coup rend `ReadTimeout`, là où les fenêtres bornées répondent (767 taux sur
#: 2007→2009). La forme suit la mesure — un appel par épisode.
FX_WINDOW_PAD_DAYS = 31


# --- Dérivation d'un épisode depuis la série de référence --------------------


def derive_episode(
    closes: Mapping[date, float], episode: Episode
) -> dict[str, Any]:
    """Pic, creux et drawdown de référence, MESURÉS dans la fenêtre.

    Le pic est la clôture maximale de la fenêtre ; le creux la clôture
    minimale **postérieure ou égale** au pic. L'ordre n'est pas un détail : le
    minimum global de la fenêtre pourrait précéder le maximum, et le couple
    rendu ne serait alors pas une baisse.

    `peak_on_window_edge` est servi plutôt que corrigé : quand le pic tombe sur
    la première séance de la fenêtre, rien ne dit qu'une clôture plus haute ne
    l'attendait pas juste avant. Mesuré, c'est le cas de 2022 — le pic du
    2022-01-03 EST le plus haut historique, mais c'est la mesure qui le dit,
    pas la fenêtre.
    """
    window = sorted(d for d in closes if episode.start <= d <= episode.end)
    if not window:
        return {
            "series": REFERENCE_SERIES,
            "name": REFERENCE_SERIES_NAME,
            "price_series": REFERENCE_PRICE_SERIES,
            "sessions_in_window": 0,
            "peak_date": None,
            "peak_close": None,
            "trough_date": None,
            "trough_close": None,
            "drawdown_pct": None,
            "peak_on_window_edge": None,
            "reason": REASON_NO_EPISODE,
        }

    peak_day = max(window, key=lambda d: closes[d])
    after = [d for d in window if d >= peak_day]
    trough_day = min(after, key=lambda d: closes[d])
    peak, trough = closes[peak_day], closes[trough_day]
    return {
        "series": REFERENCE_SERIES,
        "name": REFERENCE_SERIES_NAME,
        "price_series": REFERENCE_PRICE_SERIES,
        "sessions_in_window": len(window),
        "peak_date": peak_day.isoformat(),
        "peak_close": peak,
        "trough_date": trough_day.isoformat(),
        "trough_close": trough,
        "drawdown_pct": (trough / peak - 1.0) * 100.0 if peak > 0 else None,
        "peak_on_window_edge": peak_day == window[0],
        "reason": None,
    }


def dates_triees(levels: Mapping[date, float]) -> list[date]:
    """Les dates d'une série, triées une fois pour toutes (D253)."""
    return sorted(levels)


def close_on_or_before(
    levels: Mapping[date, float],
    day: date,
    keys: Sequence[date] | None = None,
) -> tuple[date, float] | None:
    """Dernière clôture COTÉE de date <= `day`. `None` s'il n'y en a aucune.

    Ce n'est pas une interpolation : la valeur rendue est une clôture
    réellement cotée, et la séance qui la porte est SERVIE
    (`peak_session` / `trough_session`), avec `sessions_aligned` qui dit si
    elle coïncide avec la date de référence. Une place fermée le jour du pic
    du S&P ne fabrique pas un prix — elle en sert un plus ancien, daté.

    **D253, et ce balayage-ci n'est nommé par AUCUN des neuf constats de
    l'audit** : la version d'avant construisait `[d for d in levels if d <= day]`
    puis en prenait le `max`, donc parcourait TOUTE la série à chaque appel.
    `benchmark_eur_levels` l'appelle deux fois PAR SÉANCE du calendrier et
    `risk_free_by_period` une fois par JOUR CALENDAIRE — mesuré, doubler la
    profondeur multipliait leur temps par 3,4 à 4,4.

    `keys` sont les dates déjà triées. Sans elles, la fonction retombe sur un
    tri à l'appel : même réponse, coût revenu. Le paramètre reste optionnel pour
    ne casser aucun appelant, jamais pour qu'il s'en dispense.
    """
    jours = keys if keys is not None else sorted(levels)
    index = bisect_right(jours, day)
    if index == 0:
        return None
    best = jours[index - 1]
    return best, levels[best]


# --- Une ligne, un épisode ---------------------------------------------------


def line_stress(
    *,
    ticker: str,
    quote_ticker: str,
    currency: str,
    quantity: float,
    weight: float,
    weight_eur: float,
    weight_priced_at: date | None,
    native_levels: Mapping[date, float],
    first_session: date | None,
    sessions: int,
    peak_day: date | None,
    trough_day: date | None,
    eurusd: Mapping[str, float] | None,
) -> dict[str, Any]:
    """Le bloc d'une ligne pour un épisode. Couverte ou non, raison nommée.

    Trois rendements, trois devises, et la paire de change est la MÊME que
    celle de `/portfolio/risk` : conversion sur les PRIX (ici les niveaux de
    rendement total, qui sont des prix multipliés par le facteur de leur
    séance), avant le rendement.
    """
    row: dict[str, Any] = {
        "ticker": ticker,
        "quote_ticker": quote_ticker,
        "currency": currency,
        "quantity": quantity,
        "weight": weight,
        "weight_eur": weight_eur,
        # La séance qui a pricé le POIDS, qui n'est pas celle de l'épisode.
        "weight_priced_at": weight_priced_at.isoformat()
        if weight_priced_at
        else None,
        "first_session": first_session.isoformat() if first_session else None,
        "sessions": sessions,
        "covered": False,
        "reason": None,
        "peak_session": None,
        "trough_session": None,
        "sessions_aligned": None,
        "return_pct": {"native": None, "usd": None, "eur": None},
        "fx": {"peak": None, "trough": None, "reason": None},
    }

    # L'ORDRE DES TROIS REFUS EST UNE DÉCISION, pas une suite de `if`.
    #
    # `first_session` est le fait de PROFONDEUR, et il arrive de l'extérieur.
    # Quand il est connu et postérieur au pic, il GAGNE sur une série de
    # niveaux vide : la ligne ne cotait pas, point, et servir
    # `source_unavailable` enverrait chercher une panne là où il n'y en a
    # aucune. Un appelant qui voit `source_unavailable` retentera ; un appelant
    # qui voit `no_price_history_before_<date>` saura qu'il n'y a rien à
    # retenter, jamais.
    #
    # C'est la même précédence que côté DCF, où l'absence de DONNÉE gagne sur
    # la décision de défaut.
    if first_session is None:
        row["reason"] = REASON_SOURCE_UNAVAILABLE
        return row
    if peak_day is None or trough_day is None:
        row["reason"] = REASON_NO_EPISODE
        return row
    if first_session > peak_day:
        # LE CAS CENTRAL, et il porte sa date : la ligne ne cotait pas encore.
        row["reason"] = reason_no_history(peak_day)
        return row
    if not native_levels:
        row["reason"] = REASON_SOURCE_UNAVAILABLE
        return row

    # D253 : une seule préparation pour les deux bornes de l'épisode.
    jours_natifs = dates_triees(native_levels)
    at_peak = close_on_or_before(native_levels, peak_day, jours_natifs)
    at_trough = close_on_or_before(native_levels, trough_day, jours_natifs)
    if at_peak is None:
        row["reason"] = reason_no_session(peak_day)
        return row
    if at_trough is None:
        row["reason"] = reason_no_session(trough_day)
        return row

    peak_session, peak_level = at_peak
    trough_session, trough_level = at_trough
    row["covered"] = True
    row["peak_session"] = peak_session.isoformat()
    row["trough_session"] = trough_session.isoformat()
    row["sessions_aligned"] = peak_session == peak_day and trough_session == trough_day
    native = (trough_level / peak_level - 1.0) * 100.0
    row["return_pct"]["native"] = native

    code = (currency or BASE_CURRENCY).upper()
    pair = {peak_session: peak_level, trough_session: trough_level}
    in_usd, missing_usd = convert_to_usd(pair, code, eurusd)
    in_eur, missing_eur = convert_to_eur(pair, code, eurusd)
    if len(in_usd) == 2:
        row["return_pct"]["usd"] = (
            in_usd[trough_session] / in_usd[peak_session] - 1.0
        ) * 100.0
    if len(in_eur) == 2:
        row["return_pct"]["eur"] = (
            in_eur[trough_session] / in_eur[peak_session] - 1.0
        ) * 100.0

    rate_peak = (eurusd or {}).get(peak_session.isoformat())
    rate_trough = (eurusd or {}).get(trough_session.isoformat())
    row["fx"] = {
        "peak": rate_peak,
        "trough": rate_trough,
        # La raison nomme la SÉANCE qui manque, pas « le change ».
        "reason": next(
            (reason_no_fx(d) for d in sorted(set(missing_usd) | set(missing_eur))),
            None,
        ),
    }
    return row


# --- Agrégats : deux grandeurs étiquetées, jamais l'une sans l'autre ---------


def _aggregate(
    rows: Sequence[Mapping[str, Any]],
    *,
    currency: str,
    view: str,
    weight_key: str,
) -> dict[str, Any]:
    """Le bloc d'une devise : les DEUX grandeurs, leurs étiquettes, leurs bases.

    Un terme manquant annule l'agrégat (`null` + `REASON_INCOMPLETE`) au lieu
    de le rendre amputé : une somme à laquelle une ligne couverte manque se
    lirait comme une somme complète. C'est la règle de `total_pnl_eur`.
    """
    covered = [r for r in rows if r["covered"]]
    weight_covered = sum(float(r[weight_key]) for r in covered)
    missing = [r["ticker"] for r in covered if r["return_pct"][view] is None]
    uncovered = [float(r[weight_key]) for r in rows if not r["covered"]]

    value: float | None = None
    if covered and not missing:
        value = sum(
            float(r[weight_key]) * float(r["return_pct"][view]) for r in covered
        )
    on_covered = (
        value / weight_covered if value is not None and weight_covered > 0 else None
    )
    reason = (
        REASON_INCOMPLETE
        if missing
        else (None if covered else REASON_NO_COVERED_LINE)
    )
    return {
        "currency": currency,
        "price_series": LINE_PRICE_SERIES,
        "total_return_rule": TOTAL_RETURN_RULE,
        "impact_pct": {
            "value": value,
            "label": LABEL_WHOLE_PORTFOLIO,
            "basis": BASIS_WHOLE,
            "weights_sum": weight_covered,
            "weights_renormalized": False,
            # Le nom date d'avant D41 et le front le lit : il dit « incomplète ».
            "is_understated_by_construction": bool(uncovered),
            "understatement": (
                UNDERSTATEMENT_NOTE.format(
                    uncovered=f"{sum(uncovered) * 100:.1f}".replace(".", ",")
                )
                if uncovered
                else None
            ),
            "reason": reason,
        },
        "impact_on_covered_part_pct": {
            "value": on_covered,
            "label": LABEL_COVERED_ONLY,
            "basis": BASIS_COVERED,
            "covered_weight": weight_covered,
            "is_understated_by_construction": False,
            "reason": reason,
        },
        "lines_without_return": missing,
    }


def _coverage(
    rows: Sequence[Mapping[str, Any]], *, lines_total: int
) -> dict[str, Any]:
    """Couverture en POIDS et en LIGNES, plus les sous-jacents DISTINCTS.

    Le troisième compteur n'est pas décoratif, il est mesuré : deux lignes du
    portefeuille servi pointent sur la MÊME cotation (`AIXA` et `AIXA.DE`
    résolvent tous deux `AIXA.DE` — corrélation 1 et volatilités identiques au
    dernier chiffre dans `/portfolio/risk`). Compter 4 lignes couvertes en
    2008 sans dire qu'elles portent 3 sous-jacents laisserait croire à une
    diversité que la mesure ne montre pas.
    """
    covered = [r for r in rows if r["covered"]]
    weight_covered = sum(float(r["weight"]) for r in covered)
    weight_covered_eur = sum(float(r["weight_eur"]) for r in covered)

    groups: dict[str, list[str]] = {}
    for row in rows:
        groups.setdefault(row["quote_ticker"], []).append(row["ticker"])
    duplicated = [
        {
            "quote_ticker": quote,
            "tickers": sorted(tickers),
            "weight": sum(
                float(r["weight"]) for r in rows if r["quote_ticker"] == quote
            ),
            "covered": any(
                r["covered"] for r in rows if r["quote_ticker"] == quote
            ),
        }
        for quote, tickers in sorted(groups.items())
        if len(tickers) > 1
    ]
    distinct_covered = len({r["quote_ticker"] for r in covered})
    return {
        "lines_covered": len(covered),
        "lines_total": lines_total,
        "lines_uncovered": [
            {"ticker": r["ticker"], "weight": r["weight"], "reason": r["reason"]}
            for r in rows
            if not r["covered"]
        ],
        "weight_covered": weight_covered,
        "weight_uncovered": 1.0 - weight_covered,
        "weight_covered_eur": weight_covered_eur,
        "weight_uncovered_eur": 1.0 - weight_covered_eur,
        "is_complete_portfolio": len(covered) == lines_total,
        "distinct_underlyings_covered": distinct_covered,
        "distinct_underlyings_total": len({r["quote_ticker"] for r in rows}),
        "duplicated_underlyings": duplicated,
        "weights_renormalized": False,
    }


# --- Assemblage du payload ---------------------------------------------------


class LineInput(NamedTuple):
    """Ce qu'une ligne apporte au calcul, déjà parsé. Rien de réseau ici.

    **`first_session` et `sessions` sont PASSÉS, jamais déduits de `levels`.**
    Ce n'est pas un détail de confort : la profondeur est le FAIT qui décide de
    la couverture, et la déduire d'une série éventuellement tronquée en
    amont — une fenêtre, un plafond de source, un `period` trop court — la
    rendrait fausse **dans le sens flatteur**, en faisant croire qu'une ligne
    ne cotait pas encore alors qu'elle cotait. C'est la classe de défaut des
    séries ICE BofA de FRED (profondeur silencieusement réduite à 3 ans) et du
    mensuel Yahoo tronqué à 1985 : la source répond, les points existent, et
    rien ne signale ce qui manque.

    Un test épingle la séparation : des `levels` réduits à une fenêtre ne
    doivent pas changer d'un bit la couverture, tant que `first_session` reste
    la vraie première séance.
    """

    ticker: str
    quote_ticker: str
    currency: str
    quantity: float
    levels: dict[date, float]
    raw_closes: dict[date, float]
    first_session: date | None
    sessions: int


def line_weights(
    lines: Sequence[LineInput], eurusd: Mapping[str, float] | None
) -> tuple[dict[str, float], dict[str, float], dict[str, date]]:
    """Poids USD et EUR à la clôture `as_of`, MÊME base que `/portfolio/risk`.

    `market_value = quantité × clôture de la dernière séance de la ligne`,
    convertie, puis divisée par le total. La base est la clôture, jamais un
    prix live : c'est ce qui rend la réponse fonction de (`as_of`,
    composition) et rien d'autre, donc cachable et reproductible — et c'est ce
    qui fait que les poids de cette route sont EXACTEMENT ceux de `/risk`, et
    non une seconde version du même chiffre. Un test l'épingle contre les
    poids réellement servis en production.

    La clôture lue est la clôture COTÉE (`raw_closes`), pas le niveau de
    rendement total : c'est ce que la ligne VAUT. `/portfolio/risk` arrive au
    même nombre parce que le facteur de rendement total vaut 1 à la dernière
    séance de la série.

    **LA SÉANCE QUI PRICE CHAQUE LIGNE EST RENDUE, ligne par ligne**, et ce
    n'est pas décoratif : deux lignes de deux places peuvent ne pas être
    pricées à la même séance, et une séance de retard sur une seule ligne
    déplace TOUS les poids. Mesuré le 2026-10-10 entre deux lectures de la
    même séance close du 2026-10-09 sur `AIXA.DE` : 37,73 € puis 36,41 €, soit
    **−3,50 %** sur la ligne, et jusqu'à 0,38 point de poids sur les six
    lignes. Sans `weight_priced_at`, l'écart serait invisible ; avec, il se
    lit. C'est la même règle que le `priced_at` par ligne de `/summary` et que
    `fx_as_of` des deux côtés du change.
    """
    values: dict[str, float] = {}
    values_eur: dict[str, float] = {}
    priced_at: dict[str, date] = {}
    for line in lines:
        if not line.raw_closes:
            continue
        last = max(line.raw_closes)
        priced_at[line.ticker] = last
        pair = {last: line.raw_closes[last]}
        in_usd, _ = convert_to_usd(pair, line.currency, eurusd)
        in_eur, _ = convert_to_eur(pair, line.currency, eurusd)
        if in_usd:
            values[line.ticker] = line.quantity * in_usd[last]
        if in_eur:
            values_eur[line.ticker] = line.quantity * in_eur[last]
    total = sum(values.values())
    total_eur = sum(values_eur.values())
    weights = {
        t: (v / total if total > 0 else 0.0) for t, v in values.items()
    }
    weights_eur = {
        t: (v / total_eur if total_eur > 0 else 0.0) for t, v in values_eur.items()
    }
    return weights, weights_eur, priced_at


def stress_payload(
    *,
    lines: Sequence[LineInput],
    reference_closes: Mapping[date, float],
    eurusd_by_episode: Mapping[str, Mapping[str, float] | None],
    eurusd_recent: Mapping[str, float] | None,
    as_of: date,
    computed_at: datetime,
) -> dict[str, Any]:
    """Le payload complet. Pur : aucun appel réseau, aucune horloge relue.

    L'horloge est **injectée** (`as_of`, `computed_at`) et jamais lue deux
    fois — leçon de la bougie partielle : deux lectures à cinq minutes
    d'écart rendraient deux réponses différentes pour une raison qui n'a rien
    de financier.
    """
    weights, weights_eur, priced_at = line_weights(lines, eurusd_recent)

    episodes: list[dict[str, Any]] = []
    for episode in EPISODES:
        reference = derive_episode(reference_closes, episode)
        peak_day = (
            date.fromisoformat(reference["peak_date"])
            if reference["peak_date"]
            else None
        )
        trough_day = (
            date.fromisoformat(reference["trough_date"])
            if reference["trough_date"]
            else None
        )
        rates = eurusd_by_episode.get(episode.key)
        rows = [
            line_stress(
                ticker=line.ticker,
                quote_ticker=line.quote_ticker,
                currency=line.currency,
                quantity=line.quantity,
                weight=weights.get(line.ticker, 0.0),
                weight_eur=weights_eur.get(line.ticker, 0.0),
                weight_priced_at=priced_at.get(line.ticker),
                native_levels=line.levels,
                first_session=line.first_session,
                sessions=line.sessions,
                peak_day=peak_day,
                trough_day=trough_day,
                eurusd=rates,
            )
            for line in lines
        ]
        episodes.append(
            {
                "key": episode.key,
                "label": episode.label,
                "search_window": {
                    "start": episode.start.isoformat(),
                    "end": episode.end.isoformat(),
                    "note": (
                        "la fenêtre est la SEULE constante de l'épisode ; le pic "
                        "et le creux sont mesurés sur la série de référence"
                    ),
                },
                "reference": reference,
                "coverage": _coverage(rows, lines_total=len(lines)),
                "lines": rows,
                "portfolio": _aggregate(
                    rows, currency=BASE_CURRENCY, view="usd", weight_key="weight"
                ),
                "portfolio_eur": _aggregate(
                    rows,
                    currency=ACCOUNT_CURRENCY,
                    view="eur",
                    weight_key="weight_eur",
                ),
            }
        )

    return {
        "as_of": as_of.isoformat(),
        # Même format que `/portfolio/risk` et `/ticker/{s}/volatility` : un
        # seul format d'horodatage dans le dépôt, et il vient de l'horloge
        # INJECTÉE, jamais d'une seconde lecture.
        "computed_at": computed_at.astimezone(timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z"),
        "shape_version": STRESS_SHAPE_VERSION,
        "measure": {
            "kind": MEASURE_KIND,
            "label": MEASURE_LABEL,
            "weights_priced_at": "as_of_close",
            "weights_renormalized": False,
            "real_history_served_by": "/api/v1/portfolio/performance (twr)",
            "reconciliation": "aucune : deux mesures, deux questions",
        },
        "base_currency": BASE_CURRENCY,
        "account_currency": ACCOUNT_CURRENCY,
        "fx": {
            "source": FX_SOURCE_ECB,
            "series": "EXR.D.USD.EUR.SP00.A",
            "pair": "EUR/USD",
            "rule": "conversion sur les PRIX avant le rendement",
            "gap_rule": "aucune interpolation, aucun report : séance refusée",
            "series_starts": "1999-01-04",
            "fixing": "concertation 14:15 CET, publication ~16:00 CET",
        },
        "price_series": {
            "lines": LINE_PRICE_SERIES,
            "lines_rule": TOTAL_RETURN_RULE,
            "reference": REFERENCE_PRICE_SERIES,
            "note": (
                "les rendements de ligne sont des rendements TOTAUX reconstruits "
                "depuis `Close` et `Dividends` ; le drawdown de référence est un "
                "drawdown de PRIX, un indice ne servant aucun détachement. Les "
                "deux ne se comparent pas terme à terme."
            ),
        },
        "weights": {
            "priced_at": "as_of_close",
            "basis": "quantite_x_cloture_cotee_de_la_derniere_seance_de_la_ligne",
            "same_basis_as": "/api/v1/portfolio/risk",
            "renormalized": False,
            "per_line_sessions": {
                row["ticker"]: row["weight_priced_at"]
                for row in episodes[0]["lines"]
            }
            if episodes
            else {},
            "caveat": (
                "deux lignes de deux places ne sont pas forcément pricées à la "
                "même séance, et une séance de retard sur une seule ligne "
                "déplace TOUS les poids. La séance de chaque ligne est servie "
                "pour que l'écart se lise au lieu d'être déduit."
            ),
        },
        "note": HISTORICAL_STRESS_NOTE,
        "measurement_doc": MEASUREMENT_DOC,
        "episodes": episodes,
    }


# --- Orchestration -----------------------------------------------------------


def build_cache_key(
    positions: Sequence[Mapping[str, Any]], as_of: date
) -> str:
    """Clé de cache : famille `portfolio`, forme, `as_of`, composition.

    Même mécanique que `/portfolio/risk` : l'invalidation est portée par la
    CLÉ (une séance close ou une transaction en produit une neuve), le TTL ne
    récupère que la mémoire.
    """
    return Cache.build_key(
        "portfolio",
        "stress",
        STRESS_SHAPE_VERSION,
        as_of.isoformat(),
        positions_fingerprint(positions),
    )


class PortfolioStressService:
    """Assemble `/portfolio/stress/historical` : positions → épisodes mesurés."""

    def __init__(self, cache: Cache, yfinance: Any, ecb: Any) -> None:
        self.cache = cache
        self.yfinance = yfinance
        self.ecb = ecb

    async def _load(self, symbol: str, until: date) -> tuple[
        dict[date, float], dict[date, float]
    ] | None:
        """Niveaux de rendement total et clôtures cotées, bornés à `until`.

        `auto_adjust=False` et une reconstruction maison : on ne lit JAMAIS
        `Adj Close`, faux d'un facteur 100 sur les lignes cotées en
        sous-unité, et une seule relecture le réintroduirait.

        `period="max"` est délibéré et il est MESURÉ : la série complète de RIO
        pèse **2 052 351 octets** en `list[dict]`, soit 10,0 fois le plafond du
        relais MCP (`PAYLOAD_LIMIT_BYTES = 204 800`). Ce plafond borne ce qui
        est TRANSPORTÉ, pas ce que le service lit — c'est précisément ce qui
        permet de dater 2008 sans tronquer, et le payload servi, lui, ne porte
        que deux clôtures par ligne et par épisode.
        """
        try:
            rows = await self.yfinance.get_history(
                symbol, period="max", interval="1d", auto_adjust=False
            )
        except TickerNotFoundError:
            logger.warning("stress : %s introuvable chez la source", symbol)
            return None
        except Exception as e:  # noqa: BLE001 — le routing amont ne couvre pas /portfolio
            logger.warning("stress : historique %s indisponible (%s)", symbol, e)
            return None
        closes = parse_closes(rows, until)
        if not closes:
            return None
        dividends = parse_dividends(rows, until)
        return total_return_levels(closes, dividends), closes

    async def compute(
        self,
        positions: Sequence[Mapping[str, Any]],
        *,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        """Payload complet. `now` est l'horloge INJECTÉE, lue une seule fois."""
        if not positions:
            raise OutOfCoverageError(
                "portfolio",
                "aucune position ouverte : il n'y a aucune exposition à stresser",
            )

        clock = now or datetime.now(tz=timezone.utc)
        as_of = last_closed_session_date(clock)
        cache_key = build_cache_key(positions, as_of)
        cached = await self.cache.get(cache_key)
        if cached is not None:
            return cached

        reference = await self._load(REFERENCE_SERIES, as_of)
        if reference is None:
            raise SourceUnavailableError(
                "yfinance",
                f"série de référence {REFERENCE_SERIES} indisponible : aucun "
                "épisode ne peut être daté, et une date d'épisode écrite en "
                "dur serait un chiffre sans mesure",
            )
        # La série de référence est un INDICE de prix : ses niveaux de
        # rendement total valent ses clôtures (0 détachement servi, mesuré).
        _, reference_closes = reference

        lines: list[LineInput] = []
        alive = 0
        for position in positions:
            ticker = str(position["ticker"]).upper()
            quote = resolve_quote_ticker(ticker)
            # Plan de divisions non lu : pas de poids, donc pas de ligne (D137).
            unread = position.get("split_plan_unavailable")
            loaded = None if unread else await self._load(quote, as_of)
            levels, closes = loaded if loaded else ({}, {})
            if loaded:
                alive += 1
            lines.append(
                LineInput(
                    ticker=ticker,
                    quote_ticker=quote,
                    currency=(position.get("currency") or BASE_CURRENCY).upper(),
                    quantity=float(position.get("quantity_held") or 0.0),
                    levels=levels,
                    raw_closes=closes,
                    # `period="max"` est chargé entier, donc la première séance
                    # lue EST la première séance servie par la source. C'est la
                    # seule raison pour laquelle cette déduction est licite
                    # ICI, et elle reste hors de `stress_payload`.
                    first_session=min(closes) if closes else None,
                    sessions=len(closes),
                )
            )
        if alive == 0:
            raise SourceUnavailableError(
                "yfinance", "aucun historique de prix disponible pour le portefeuille"
            )

        # UN APPEL ECB PAR ÉPISODE, et c'est la mesure qui l'impose : la série
        # complète en un appel rend `ReadTimeout` (mesuré le 2026-10-10), les
        # fenêtres bornées répondent.
        eurusd_by_episode: dict[str, Mapping[str, float] | None] = {}
        for episode in EPISODES:
            rates = await self.ecb.get_eurusd_reference_rates(
                episode.start, episode.end
            )
            if rates is None:
                logger.warning(
                    "stress : taux ECB indisponibles sur %s, blocs convertis "
                    "refusés et nommés",
                    episode.key,
                )
            eurusd_by_episode[episode.key] = rates

        recent_start = date(as_of.year - 1, as_of.month, 1)
        eurusd_recent = await self.ecb.get_eurusd_reference_rates(recent_start, as_of)

        payload = stress_payload(
            lines=lines,
            reference_closes=reference_closes,
            eurusd_by_episode=eurusd_by_episode,
            eurusd_recent=eurusd_recent,
            as_of=as_of,
            computed_at=clock,
        )
        # D90-2 : même règle que `/portfolio/risk`. Les épisodes sont passés,
        # mais les POIDS se lisent sur la dernière clôture de chaque ligne.
        distinct = list(dict.fromkeys(line.quote_ticker for line in lines))
        infos = await asyncio.gather(
            *(load_quote_metadata(self.yfinance, q) for q in distinct)
        )
        zone_of = dict(zip(distinct, (i.get("exchangeTimezoneName") for i in infos)))
        check = await asyncio.to_thread(
            session_check_block,
            as_of,
            [
                (
                    line.ticker,
                    line.quote_ticker,
                    max(line.raw_closes) if line.raw_closes else None,
                    zone_of[line.quote_ticker],
                )
                for line in lines
            ],
            full_ttl_key="portfolio_stress",
        )
        payload["session_check"] = check
        await self.cache.set(cache_key, payload, check["cache_ttl_seconds"])
        return payload
