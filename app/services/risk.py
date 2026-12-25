"""Module Risque v2 — mesure seulement (chantier 8).

Deux blocs, deux niveaux de confiance, jamais mélangés :

- `portfolio` : covariance empirique numpy sur les séances **intersectées**,
  toutes converties en USD. Pas de modèle, pas d'hypothèse de loi — un
  écart-type et une matrice de corrélation, calculés sur des rendements
  observés.
- `garch` : GARCH(1,1) univarié par ticker, via `arch`. Un modèle, donc des
  gardes, donc un `null` franc dès qu'une garde tombe.

Ce module ne propose **aucune allocation** : il mesure, il ne conseille pas.

Trois règles héritées de la Phase 0 (`phase0_risque_v2.md`), toutes mesurées :

1. **La barre du jour est exclue.** yfinance sert une bougie partielle qui
   grossit à chaque requête ; deux appels à cinq minutes d'écart rendraient
   des paramètres différents pour une raison qui n'a rien de statistique.
   `as_of` est la dernière séance close, et il est dans le payload.
2. **`convergence_flag == 0` ne prouve rien.** Mesuré : l'optimiseur annonce
   le succès en rendant `α = 7,7e-10` et `β = 1,0`, soit une variance
   inconditionnelle négative. Les gardes portent sur les paramètres.
3. **`null` n'est jamais `0`.** Un fit sur série constante rend `var = 0.0` :
   ce zéro est un échec de fit, pas une volatilité nulle.

Et une règle propre à l'étape 0 (`etape0_fx.md`) : la conversion USD se fait
sur les **prix**, avant le rendement, au taux de référence ECB du jour même.
Jour sans taux → rendement `null` → séance exclue. Jamais d'interpolation.

CONTRIBUTION DE CHAQUE LIGNE AU RISQUE — décomposition d'Euler, bloc
EMPIRIQUE seul (`docs/portfolio-risk-contribution.md`, mesures
`docs/phase0/portfolio-risk-contribution.md`). `MCTR_i = (Σ_j w_j·cov_ij)/σ_p`,
`contribution_i = w_i·MCTR_i`, `part_i = contribution_i/σ_p`. Le bloc `garch`
n'y entre jamais : il est univarié, aucune covariance n'y existe, donc rien
n'y est décomposé. Deux axes étiquetés, jamais additionnés entre eux —
`by_ticker` par ligne et `by_quote_ticker` par sous-jacent. Quatre mesures
fondent la forme servie, et chacune contredit une intuition :

1. **Les σ_i de la décomposition sont ceux de la DIAGONALE du bloc, pas ceux
   des lignes.** `volatility_daily_pct_by_ticker` est `sqrt(diag(cov))` sur
   les séances INTERSECTÉES ; `positions[].volatility_annualized_pct` est
   mesurée sur l'historique propre à chaque ligne. Mesuré en production le
   2026-10-10 : l'écart va de −12,07 à +11,05 points annualisés selon la
   ligne, et prendre les secondes fait manquer la recomposition de **1,439 %**
   — treize ordres de grandeur au-dessus de l'écart de flottant.
2. **L'écart de recomposition est un CHAMP, pas une promesse.** Mesuré sur six
   blocs réels : au pire 2,50e-16 en relatif, soit un dernier bit — et
   `Σ part_i` vaut exactement 1,0 sur trois blocs et 0,9999999999999999 sur
   les trois autres. L'exactitude n'est pas une propriété, c'est une chance de
   flottant, donc elle se sert au lieu de s'affirmer.
3. **La matrice peut être SINGULIÈRE, et la décomposition reste définie** :
   elle n'inverse rien. Deux lignes du portefeuille réel partagent un symbole
   de cotation (`AIXA` et `AIXA.DE` → `AIXA.DE`), donc la matrice est de rang
   5 sur 6. `np.linalg.inv` n'est PAS un détecteur fiable de ce défaut : sur
   les trois lignes des fixtures il lève `Singular matrix`, sur les six lignes
   de production il ne lève pas et rend un inverse dont `inv @ cov − I`
   dépasse **1,18**. `conditioning` sert le rang, mesuré à chaque appel.
4. **Ce doublon ne FAUSSE pas le risque, il le MASQUE.** Fusionner deux
   colonnes identiques laisse la volatilité du bloc inchangée au bit près
   (linéarité d'une somme pondérée) : il n'y a aucun double comptage à
   corriger. Mais les deux lignes apparaissent à ~12 % de poids chacune et
   portent ensemble la PREMIÈRE contribution du portefeuille — un lecteur qui
   trie par poids ne la voit pas. D'où le second axe `by_quote_ticker`, qui
   ne corrige rien et rend visible.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import math
from datetime import date, datetime, time, timedelta, timezone
from statistics import NormalDist
from typing import Any, Mapping, Sequence
from zoneinfo import ZoneInfo

import exchange_calendars as xcals
import numpy as np
import pandas as pd

from app.cache import Cache
from app.config import CACHE_TTL
from app.exceptions import (
    HistoryTruncatedError,
    OutOfCoverageError,
    SourceUnavailableError,
    TickerNotFoundError,
)
from app.services import option_chain
from app.services.risk_metrics import LOOKBACK_PERIOD as METRICS_LOOKBACK_PERIOD
from app.services.risk_metrics import (
    REASON_BENCHMARK_UNAVAILABLE,
    VAR_LEVELS,
    VAR_METHOD,
    build_risk_metrics_cache_key,
    historical_var,
    normalize_currency,
    parse_dividends,
    select_benchmark,
    ticker_risk_metrics_payload,
)
from app.services.ticker_mapping import resolve_quote_ticker
from app.services.var_backtest import var_backtest
from app.services.total_return import adjustment_rule, adjustment_rule_block

logger = logging.getLogger(__name__)

# --- Constantes de forme et de modèle ----------------------------------------

# Une version de forme PAR payload, jamais une pour deux. Deux payloads qui
# partagent une constante s'invalident l'un l'autre sans raison, et surtout un
# changement de forme sur l'un prétendrait que l'autre a changé aussi.
# v2 : diagonale de corrélation posée à 1.0 exactement. La forme ne change pas
# — c'est une valeur dans une matrice déjà servie — mais le bump est requis par
# la raison même qui fonde la règle : sans lui, l'entrée `as_of=2026-08-19`
# déjà écrite continuerait de servir 0,9999999999999999 jusqu'à la séance
# suivante, et le correctif ne serait pas vérifiable au déploiement. La version
# de clé invalide un payload périmé, que ce soit sa forme ou son contenu.
# v3 : ajout de `fx_source` et `fx_as_of`. Le bump n'est PAS optionnel — cette
# constante entre dans la clé de cache (`build_portfolio_risk_cache_key`) et le
# payload est caché 7 jours. Sans lui, tout portefeuille déjà chaud servirait
# l'ancienne forme, sans les deux champs, jusqu'à expiration : exactement le
# défaut des PR #18/#19, documenté dans CLAUDE.md.
#
# `/portfolio/summary` reçoit les deux mêmes champs SANS bump, et ce n'est pas
# une incohérence : son payload n'est pas caché (`SUMMARY_SHAPE_VERSION`
# n'entre dans aucune clé), il est reconstruit à chaque appel.
#
# v4 : `fx_as_of` change de VALEUR, pas de forme — et se bumpe quand même.
# C'est la règle du dépôt (`CLAUDE.md`, section Cache) : les PR #22/#23 ont
# bumpé `ownership` v1→v2→v3 pour des révisions de contenu à schéma constant,
# parce que ce qui est SERVI changeait.
#
# Ici le bump a en plus une conséquence immédiate et vérifiable. La clé porte
# `cutoff`, qui tourne à chaque séance : sans bump, l'entrée déjà chaude de la
# séance en cours continuerait de servir l'ancien `fx_as_of` — celui qui
# dépasse `as_of` — jusqu'à la rotation du lendemain. Le correctif serait
# invisible le jour même de son déploiement, y compris à la vérification qui
# le contrôle.
# **v5** : deux vues de volatilité par ligne (`native` / `eur`) et un second
# bloc de covariance en euros. Le bump est OBLIGATOIRE et pas documentaire —
# cette constante entre dans `build_cache_key` et le payload est caché 7 jours.
# **v6** : séries ajustées des lignes cotées en sous-unité (GBp, GBX, ZAc, ILA)
# RECONSTRUITES (`get_history`, cf. `total_return`) et bloc
# `params.dividend_adjustment`. Contenu et forme changent : bump obligatoire.
# **v7** : décomposition d'Euler (`portfolio.risk_contribution` et son jumeau
# dans `portfolio_eur`) et `lines_sharing_a_quote_ticker` au premier niveau.
# La forme change et le payload est caché 7 jours : sans bump, tout
# portefeuille déjà chaud servirait un payload SANS le nouveau bloc jusqu'à
# expiration, et le front le lirait comme une absence de mesure. C'est
# exactement le défaut des PR #18/#19.
# **v9** : `value_at_risk` dans `portfolio` et `portfolio_eur` (lot 5b). Même
# raison que v7 : la forme change, et le payload est caché 7 jours.
# **v11** : `value_at_risk.backtest` (lot 17-1). Même raison que v9.
# **v12** : `session_check` (D90). Même raison, et une de plus : l'entrée v11
# chaude du 04/12 portait cinq lignes au 03/12 sans le dire.
PORTFOLIO_SHAPE_VERSION = "v12"
# **v10 / v3** (D36-1) : garde de demi-vie sur le GARCH. La forme ne change pas,
# mais un ajustement collé à sa borne part en `degenerate_fit` : sans bump,
# l'entrée chaude continuerait de servir ses 160 412 %.
# v1 → v2 : même correctif que le portefeuille — une ligne en pence avait une
# volatilité bâtie sur un `Adj Close` faux d'un facteur 100 sur ses coupons —
# plus `params.dividend_adjustment`. Une version par payload, chacune bumpée
# pour sa propre raison (cf. commentaire ci-dessus).
# **v4** : `session_check` (D90-3). La forme change, et le payload est caché 7 j.
TICKER_VOLATILITY_SHAPE_VERSION = "v4"

# Source de change de CE module. `/portfolio/summary` sert
# `FX_SOURCE_YFINANCE` sous le même nom de champ — deux endpoints, deux
# sources, un seul vocabulaire.
FX_SOURCE_ECB = "ECB"

# Devise de COMPTE — celle dans laquelle Daoudi vit son portefeuille, et donc
# celle dans laquelle une volatilité lui est réellement « vécue ». À ne pas
# confondre avec `base_currency` (USD), qui est la devise de MESURE du bloc
# historique : les lignes y sont converties pour être combinables en une
# covariance, pas parce que le dollar signifie quelque chose pour le porteur.
ACCOUNT_CURRENCY = "EUR"

LOOKBACK_PERIOD = "5y"
ANNUALIZATION_FACTOR = 252
ARCH_SCALE = 100  # convention de la lib : rendements en points de pourcentage

# Mesuré §4.5 de la Phase 0 : à 500 observations, α+β vaut 0,744 contre 0,991
# sur la série complète — la persistance n'est pas estimée, elle est bruitée.
MIN_SESSIONS_GARCH = 1000

# Mesuré §3 de l'étape 0 : l'intersection réelle vaut 1 234 séances, soit 4,9×
# ce seuil. 250 séances ≈ un an : en dessous, une matrice de covariance ne
# porte plus d'information de régime.
MIN_SESSIONS_PORTFOLIO = 250

# Garde de dégénérescence sur α : en dessous, « aucun effet ARCH » — le modèle
# ne réagit plus aux chocs. Mesuré à 7,674e-10 sur un fit annoncé convergé.
_ALPHA_FLOOR = 1e-6

# --- Décomposition d'Euler : étiquettes et tolérance -------------------------

RISK_CONTRIBUTION_METHOD = "euler"

# D'OÙ SORTENT LES CONTRIBUTIONS, dit dans le payload. Le bloc `garch` est
# UNIVARIÉ : il n'y a aucune covariance GARCH dans ce module, donc aucune
# décomposition n'y est définie, et les deux blocs ne se mélangent jamais
# (docstring du module). Mesuré en production le 2026-10-10, le bloc `garch`
# d'une ligne de 455 séances est entièrement `null` (`insufficient_history`) :
# une ligne absente du modèle ne peut pas porter une part d'un total qui, lui,
# l'inclurait.
RISK_CONTRIBUTION_MEASURED_ON = "empirical_covariance"

# Deux refus, DISJOINTS, et tous deux atteignables (un test les parcourt).
# `absent_from_covariance` : la ligne n'a aucun rendement exploitable, elle
# n'est pas dans la matrice — sa cause est dans le `degraded_reason` de sa
# propre ligne de `positions`. `not_measurable` : elle y est, mais sa
# contribution n'est pas un nombre fini. Les confondre enverrait chercher la
# panne au mauvais endroit, comme le `reason` de FINRA.
REASON_ABSENT_FROM_COVARIANCE = "absent_from_covariance"
REASON_NOT_MEASURABLE = "not_measurable"
# Un GROUPE de lignes dont une seule manque n'est pas mesurable : la somme
# serait servie sous le nom du sous-jacent alors qu'elle n'en couvre qu'une
# partie. Distinct des deux refus ci-dessus — ici la ligne est peut-être
# parfaitement mesurée, c'est sa VOISINE qui manque.
REASON_INCOMPLETE_GROUP = "incomplete_group"
# Le rang d'une matrice se lit par SVD, et la SVD peut ne pas converger
# (mesuré : `LinAlgError: SVD did not converge` sur une matrice portant un
# `nan`). Le conditionnement sort alors `null` avec cette raison plutôt que de
# faire tomber tout le bloc.
REASON_CONDITIONING_UNAVAILABLE = "conditioning_unavailable"

# TOLÉRANCE MESURÉE, PAS CHOISIE. `Σ_i w_i·MCTR_i` vaut `(wᵀΣw)/σ_p`, donc
# `σ_p` exactement — en arithmétique réelle. En flottant, l'ordre de sommation
# diffère de celui de `w @ cov @ w` et l'écart est celui du dernier bit.
# Mesuré sur six blocs réels (deux en production le 2026-10-10, quatre sur les
# fixtures du dépôt) : |écart relatif| ≤ 2,50e-16, et l'écart absolu sur la
# volatilité quotidienne ≤ 4,5e-16 point de pourcentage.
#
# 1e-12 est donc ~4 000 fois le pire écart mesuré — assez large pour ne jamais
# rougir sur un changement de version de numpy ou de BLAS — et reste treize
# ordres de grandeur SOUS la seule erreur de méthode que ce contrôle doit
# attraper : mélanger la fenêtre du bloc et celle des lignes déplace la
# recomposition de 1,439 % (production) et de −0,6948 % (fixtures).
RECOMPOSITION_TOLERANCE_RELATIVE = 1e-12

# Ce que le payload dit de lui-même. Les CINQ grandeurs servies ici sont
# mesurées dans `docs/phase0/portfolio-risk-contribution.md`, et un test les
# en extrait par regex pour refuser qu'une seule apparaisse sans s'y
# retrouver littéralement.
RISK_CONTRIBUTION_NOTE = (
    "Décomposition d'Euler de la volatilité de CE bloc empirique, et de lui "
    "seul : MCTR_i = (Σ_j w_j·cov_ij)/σ_p, contribution_i = w_i·MCTR_i, "
    "part_i = contribution_i/σ_p. Le bloc `garch` est univarié — il n'existe "
    "aucune covariance GARCH dans ce payload — donc rien n'y est décomposé et "
    "les deux blocs ne se mélangent jamais. "
    "Les σ_i utilisés sont ceux de la diagonale de ce bloc, mesurés sur ses "
    "séances INTERSECTÉES, jamais ceux de "
    "`positions[].volatility_annualized_pct`, qui portent l'historique propre "
    "à chaque ligne : les deux fenêtres s'écartent jusqu'à 12,07 points "
    "annualisés, et les mélanger fait manquer la recomposition de 1,439 %. "
    "C'est pourquoi `recomposition` sert l'écart entre Σ w_i·MCTR_i et la "
    "volatilité de ce bloc comme un CHAMP et non comme une promesse. "
    "La décomposition n'inverse aucune matrice : elle reste définie à rang "
    "incomplet, et `conditioning` donne ce rang à chaque appel. "
    "DEUX AXES SERVIS, ÉTIQUETÉS, JAMAIS ADDITIONNÉS ENTRE EUX : `by_ticker` "
    "découpe le risque par LIGNE, sur les mêmes clés que `weights` ; "
    "`by_quote_ticker` le découpe par SYMBOLE DE COTATION, donc par "
    "sous-jacent, en additionnant les lignes qui partagent le même symbole "
    "(`lines_sharing_a_quote_ticker`, au premier niveau du payload). Les deux "
    "somment chacun à 100 % du même risque. Le second existe parce que le "
    "premier peut MASQUER une concentration sans la fausser : deux lignes qui "
    "partagent un sous-jacent peuvent porter ensemble une part du risque plus "
    "grande que leur rang par POIDS ne le laisse voir, et un lecteur qui trie "
    "par poids ne la voit pas. Les chiffres de ce constat ne sont PAS écrits "
    "ici : ils se lisent dans `by_quote_ticker` du bloc qu'on consulte, parce "
    "que les poids bougent à chaque séance ET que le RANG du groupe dépend de "
    "la base — mesuré, un groupe premier en base peut être troisième en devise "
    "de compte sur le MÊME payload. La fusion "
    "ne déplace aucun chiffre : par linéarité d'une somme pondérée, fusionner "
    "deux colonnes identiques laisse la volatilité du bloc inchangée au bit "
    "près et la part du groupe à un dernier bit près. Le second axe ne corrige "
    "rien, il rend visible. "
    "Une contribution de 0,0 est une MESURE ; une absence porte sa raison "
    "dans son propre `degraded_reason`. "
    "Mesures : docs/phase0/portfolio-risk-contribution.md."
)

_DEFAULT_TIMEZONE = "America/New_York"

# Heure locale à partir de laquelle la séance du jour est considérée close, par
# fuseau de place. Les deux entrées sont MESURÉES, pas supposées : le dernier
# print régulier servi par yfinance vaut 16:00:03 sur EOG (NYSE) et 17:37:31
# sur AIXA.DE (XETRA — clôture à 17:30 plus l'enchère de clôture). D'où 18:00
# côté Berlin : une marge sur l'enchère, jamais une barre encore mouvante.
#
# Une place absente de cette table n'est PAS approximée par 16:00 local : à
# 16:30 à Paris la séance tourne encore, et servir sa barre du jour ferait
# entrer une bougie partielle. Elle attend donc que le jour de bourse ait
# tourné — plus tard, jamais faux.
_MARKET_CLOSE_LOCAL: dict[str, time] = {
    "America/New_York": time(16, 0),
    "Europe/Berlin": time(18, 0),
}

# D90 : le calendrier PUBLIÉ de la place, par le même fuseau que la table
# ci-dessus et pour les deux mêmes places. La source donne un fuseau, pas une
# place : New York peut être XNYS ou XNAS, et c'est sans effet ici — mesuré,
# 5 281 séances chacun de 2006-12-05 à 2027-12-03, écart 0
# (`docs/phase0/risque-cloture.md` §M3).
_SESSION_CALENDAR: dict[str, str] = {
    "America/New_York": "XNYS",
    "Europe/Berlin": "XETR",
}


# --- Horloge : quelle est la dernière séance close ? -------------------------


def market_close_local(timezone_name: str | None = None) -> time | None:
    """L'heure de clôture TABULÉE d'une place, ou `None` si elle ne l'est pas.

    Accesseur public de `_MARKET_CLOSE_LOCAL`, ajouté pour que le journal du
    portefeuille fictif (`app/services/fund_journal.py`) décide de sa séance
    d'entrée sur CETTE table et n'en écrive pas une seconde. Les heures y sont
    mesurées (dernier print régulier sur EOG et AIXA.DE) : une copie
    divergerait sans qu'aucun test ne casse.

    `None` est une réponse, pas un défaut : l'appelant doit alors choisir son
    propre repli, et les deux appelants ne le choisissent pas du même côté.
    `last_closed_session_date` recule d'un jour (« quelle barre est sûrement
    close ? ») ; `entry_session` saute le jour local en entier (« quelle
    clôture est sûrement à venir ? »). Reculer d'un jour là-bas servirait une
    bougie partielle ; reculer d'un jour ici rendrait éligible une séance déjà
    close, c'est-à-dire la connaissance du futur.
    """
    return _MARKET_CLOSE_LOCAL.get(timezone_name or _DEFAULT_TIMEZONE)


def last_closed_session_date(
    now: datetime | None = None, timezone_name: str | None = None
) -> date:
    """Dernière date pouvant porter une séance close, horloge de la place.

    Sans `timezone_name`, l'horloge est celle de New York : c'est le cas du
    payload portefeuille, qui porte une seule `as_of` pour des lignes de deux
    places. Une seule date pour toute la réponse vaut mieux qu'une par ligne, et
    la clôture US est la plus tardive des deux — le coût est une séance XETRA
    servie avec un jour de retard entre 17:30 et 22:00 CET, retard lisible dans
    `as_of`, jamais un chiffre qui bouge sans le dire.

    Avec `timezone_name`, l'horloge est celle du marché du ticker : hors
    contexte portefeuille, rien n'oblige une ligne allemande à attendre la
    clôture de New York.
    """
    name = timezone_name or _DEFAULT_TIMEZONE
    try:
        tz = ZoneInfo(name)
    except (KeyError, ValueError):
        logger.warning("risk : fuseau de place inconnu (%s), repli sur New York", name)
        name, tz = _DEFAULT_TIMEZONE, ZoneInfo(_DEFAULT_TIMEZONE)

    now_local = (now or datetime.now(tz=tz)).astimezone(tz)
    close = _MARKET_CLOSE_LOCAL.get(name)
    if close is None:
        # Place non tabulée : on n'invente pas son heure de clôture.
        return now_local.date() - timedelta(days=1)
    if now_local.time() >= close:
        return now_local.date()
    return now_local.date() - timedelta(days=1)


async def load_quote_metadata(yfinance: Any, symbol: str) -> dict[str, Any]:
    """Devise et fuseau de la place. Jamais bloquant : `{}` si la source tombe.

    Ce sont deux métadonnées **stables** — une action ne change ni de devise
    ni de fuseau — d'où la lecture depuis `get_info`, caché 7 jours. Ce qui
    doit être frais, c'est l'heure courante, pas la place.
    """
    try:
        info = await yfinance.get_info(symbol)
    except Exception as e:  # noqa: BLE001
        logger.warning("risk : métadonnées %s indisponibles (%s)", symbol, e)
        return {}
    return info if isinstance(info, dict) else {}


def positions_fingerprint(positions: Sequence[Mapping[str, Any]]) -> str:
    """Empreinte stable de la composition du portefeuille (ticker/devise/qté).

    Sert la clé de cache. Ne dépend PAS des prix : le payload est fonction de
    (`as_of`, composition), et de rien d'autre.
    """
    material = sorted(
        (
            str(p.get("ticker", "")).upper(),
            str(p.get("currency") or "").upper(),
            round(float(p.get("quantity_held") or 0.0), 8),
            # Un titre qui n'a jamais divisé a la même quantité, plan lu ou non :
            # sans ceci, la réponse dégradée serait servie le plan revenu (D137).
            *(["split_plan_unavailable"] if p.get("split_plan_unavailable") else []),
        )
        for p in positions
    )
    raw = json.dumps(material, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def missed_sessions(
    last_close: date, session: date, timezone_name: str | None
) -> bool | None:
    """La place a-t-elle coté après `last_close`, au plus tard à `session` ?

    Lu au calendrier PUBLIÉ de la place, jamais à l'horloge : un férié de
    Francfort où New York cote n'est pas un trou (neuf jours en 2025-2026,
    Phase 0 §M3). `None` quand la question n'a pas de réponse ici — place non
    tabulée, ou jour hors des bornes du calendrier, que « non » affirmerait.
    """
    mic = _SESSION_CALENDAR.get(timezone_name or "")
    if mic is None:
        return None
    start, end = pd.Timestamp(last_close + timedelta(days=1)), pd.Timestamp(session)
    if start > end:
        return False
    calendar = xcals.get_calendar(mic)
    if start < calendar.first_session or end > calendar.last_session:
        return None
    return len(calendar.sessions_in_range(start, end)) > 0


def session_check_block(
    session: date,
    lines: Sequence[tuple[str, str, date | None, str | None]],
    *,
    full_ttl_key: str = "risk",
    line_sessions: Mapping[str, date] | None = None,
) -> dict[str, Any]:
    """Les lignes arrêtées avant la séance de la clé alors que leur place a coté.

    `lines` : (ticker, symbole de cotation, dernière clôture lue, fuseau).

    D90, mesuré le 2026-12-05 : Yahoo servait la séance du 04/12 sans clôture
    sur cinq lignes du portefeuille plus de cinq heures après la cloche, et le
    payload, rangé sous la clé du 04, aurait gardé la veille jusqu'à la
    rotation de la clé (24 h au plus, §M2). Un payload qui a une ligne en
    retard vit donc `risk_open` et la nomme ; une ligne qu'on ne peut pas
    juger est nommée à part et ne raccourcit rien — elle n'est pas un retard
    constaté. Aucune clôture n'est reportée ni inventée : la ligne garde sa
    propre dernière séance (`positions[].last_session`).

    `line_sessions` : la séance à laquelle juger une ligne dont la place n'a
    pas la même horloge que la clé (l'indice d'un titre).
    """
    behind: list[dict[str, Any]] = []
    unchecked: list[dict[str, Any]] = []
    for ticker, quote, last_close, timezone_name in lines:
        reason = None
        if last_close is None:
            reason = "no_series"
        elif timezone_name is None:
            reason = "timezone_unavailable"
        elif timezone_name not in _SESSION_CALENDAR:
            reason = "exchange_not_tabulated"
        else:
            judged = (line_sessions or {}).get(ticker, session)
            missed = missed_sessions(last_close, judged, timezone_name)
            if missed is None:
                reason = "outside_calendar_bounds"
            elif missed:
                behind.append({
                    "ticker": ticker,
                    "quote_ticker": quote,
                    "last_close": last_close.isoformat(),
                    "exchange_calendar": _SESSION_CALENDAR[timezone_name],
                })
        if reason is not None:
            unchecked.append({"ticker": ticker, "quote_ticker": quote, "reason": reason})
    return {
        "session": session.isoformat(),
        "rule": "published_exchange_calendar",
        "lines_behind": behind,
        "lines_not_checked": unchecked,
        # `null` et non `true` quand une ligne n'a pas pu être jugée.
        "complete": False if behind else (None if unchecked else True),
        "cache_ttl_seconds": CACHE_TTL["risk_open" if behind else full_ttl_key],
    }


def _last_fixing_on_or_before(
    rates: Mapping[str, float] | None, as_of: date
) -> str | None:
    """Dernier fixing ECB de date <= `as_of`. `None` s'il n'y en a aucun.

    Les clés sont des dates ISO, donc l'ordre lexicographique est l'ordre
    chronologique — la comparaison de chaînes est exacte ici, pas approchée.

    Ne prend PAS le fixing le plus proche dans les deux sens : un fixing
    postérieur à la séance de référence n'a pas pu servir à la convertir.
    """
    if not rates:
        return None
    limit = as_of.isoformat()
    candidates = [day for day in rates if day <= limit]
    return max(candidates) if candidates else None


def build_cache_key(positions: Sequence[Mapping[str, Any]], cutoff: date) -> str:
    """Clé de cache : famille `risk`, version de forme, `as_of`, composition.

    L'invalidation est portée par la CLÉ, pas par le TTL. Une nouvelle séance
    close change `cutoff`, une transaction change l'empreinte : dans les deux
    cas la clé est neuve et le payload est recalculé. La version de forme suit
    la règle maison — changer la forme du payload sans la bumper servirait
    l'ancienne forme à tout portefeuille déjà chaud.
    """
    return Cache.build_key(
        "portfolio",
        "risk",
        PORTFOLIO_SHAPE_VERSION,
        cutoff.isoformat(),
        positions_fingerprint(positions),
    )


def build_ticker_cones_cache_key(symbol: str, cutoff: date) -> str:
    """Clé de cache des cônes : famille `risk`, ticker, `as_of`.

    La version de forme vit dans `volatility_cones.CONE_SHAPE_VERSION`, à côté
    du payload qu'elle protège — elle est lue ici par import LOCAL pour la même
    raison de cycle que `compute_ticker_volatility_cones`.

    **Pas de nouvelle entrée dans `CACHE_TTL`, et c'est argumenté.** Le payload
    est fonction de (`as_of`, historique complet) : la clé porte `as_of`, donc
    une séance close produit une clé neuve et l'invalidation est portée par la
    CLÉ, pas par le TTL — exactement comme `/portfolio/risk`. Ouvrir une entrée
    `volatility_cones` laisserait croire que cette famille change à une autre
    cadence que les deux autres familles de risque, ce qui serait faux : les
    trois lisent les mêmes clôtures quotidiennes.
    """
    from app.services.volatility_cones import CONE_SHAPE_VERSION

    return Cache.build_key(
        "ticker",
        "volatility_cones",
        CONE_SHAPE_VERSION,
        symbol.upper(),
        cutoff.isoformat(),
    )


def build_ticker_volatility_cache_key(symbol: str, cutoff: date) -> str:
    """Clé de cache de la volatilité d'un ticker : famille `risk`, ticker, `as_of`.

    Même famille de TTL que le payload portefeuille, version de forme distincte :
    les deux payloads n'ont pas la même forme, donc pas la même version.
    """
    return Cache.build_key(
        "ticker",
        "volatility",
        TICKER_VOLATILITY_SHAPE_VERSION,
        symbol.upper(),
        cutoff.isoformat(),
    )


def build_implied_volatility_cache_key(symbol: str, expiration: str | None) -> str:
    """Clé de cache de la volatilité implicite.

    **L'échéance demandée entre dans la clé**, et pas seulement le symbole :
    elle choisit le skew servi, donc elle change le payload. Deux appels sur
    deux échéances ne peuvent pas partager une entrée — c'est la règle
    d'`auto_adjust` dans le namespace des séries de prix.

    **Aucune date de séance dans la clé, et c'est le TTL qui invalide ici** —
    l'inverse de `/portfolio/risk`. Une chaîne d'options bouge EN SÉANCE : son
    IV est extraite de prix de contrats, et le cours de référence est celui de
    l'instant. Une clé datée du jour laisserait servir à la clôture l'IV
    calculée à l'ouverture. Même arbitrage que le TTL `valuation` de 15
    minutes, à ceci près qu'ici la date de séance n'apporte rien du tout.
    """
    return Cache.build_key(
        "ticker",
        "implied_volatility",
        option_chain.SHAPE_VERSION,
        symbol.upper(),
        expiration or "NEAREST",
    )


# --- Séries : parsing, conversion, rendements --------------------------------


def parse_closes(rows: Sequence[Mapping[str, Any]], until: date) -> dict[date, float]:
    """Clôtures quotidiennes `{date: close}`, bornées à `until` inclus.

    Une clôture absente, `NaN` ou négative est une séance **absente**, pas une
    séance à zéro. Le cas est réel : mesuré sur AIXA.DE pendant l'étape 0, la
    même séance était servie avec un close puis avec `NaN` à quelques minutes
    d'écart.
    """
    out: dict[date, float] = {}
    for row in rows:
        raw_date = row.get("Date", row.get("date"))
        raw_close = row.get("Close", row.get("close"))
        if raw_date is None or raw_close is None:
            continue
        try:
            day = datetime.fromisoformat(str(raw_date)[:19]).date()
            close = float(raw_close)
        except (TypeError, ValueError):
            continue
        if not math.isfinite(close) or close <= 0:
            continue
        if day <= until:
            out[day] = close
    return out


def convert_to_usd(
    closes: Mapping[date, float],
    currency: str,
    eurusd_rates: Mapping[str, float] | None,
) -> tuple[dict[date, float], list[date]]:
    """Convertit des clôtures en USD. Rend (séries USD, séances sans taux).

    La conversion porte sur le **prix**, jamais sur un rendement déjà calculé.
    Le taux ECB est en USD par EUR : `close_usd = close_eur × taux`.
    """
    if (currency or "USD").upper() == "USD":
        return dict(closes), []
    if not eurusd_rates:
        return {}, sorted(closes)

    converted: dict[date, float] = {}
    missing: list[date] = []
    for day, close in closes.items():
        rate = eurusd_rates.get(day.isoformat())
        if rate is None or not math.isfinite(rate) or rate <= 0:
            missing.append(day)
            continue
        converted[day] = close * rate
    return converted, sorted(missing)


def convert_to_eur(
    closes: Mapping[date, float],
    currency: str,
    eurusd_rates: Mapping[str, float] | None,
) -> tuple[dict[date, float], list[date]]:
    """Convertit des clôtures en EUR. Rend (séries EUR, séances sans taux).

    Miroir exact de `convert_to_usd`, division au lieu de multiplication : le
    taux ECB est en USD par EUR, donc `close_eur = close_usd / taux`. Comme
    elle, la conversion porte sur le **prix** et jamais sur un rendement déjà
    calculé — c'est la règle qui rend les deux vues comparables.

    ## Une séance sans fixing est ÉCARTÉE, jamais reportée

    `/portfolio/history` reporte le dernier taux connu (`fx_rule:
    backward_lookup`) parce qu'il trace une courbe de VALEUR : un porteur réel
    détient sa ligne un jour férié TARGET, et elle vaut quelque chose. Ici on
    mesure une **dispersion**. Reporter le taux de la veille y fabriquerait un
    rendement de change **exactement nul** une séance où le marché a bougé,
    puis un rendement double le lendemain — ce n'est pas combler un trou, c'est
    inventer une observation, et une observation inventée tire un écart-type
    vers le bas.

    Ce que ça coûte, mesuré sur les 4 lignes réelles (`pr20_phase0.md` §4.2) :
    **12 séances par ligne USD sur 1 254, soit 0,96 %**, et ce sont exactement
    les jours ouvrés du NYSE où TARGET est fermé — lundi de Pâques, 1er mai,
    26 décembre. Le coût existait déjà en sens inverse : c'était la ligne XETRA
    qui le payait à zéro et les lignes USD à rien. **Il change de côté, pas de
    nature.**
    """
    if (currency or "USD").upper() == "EUR":
        return dict(closes), []
    if not eurusd_rates:
        return {}, sorted(closes)

    converted: dict[date, float] = {}
    missing: list[date] = []
    for day, close in closes.items():
        rate = eurusd_rates.get(day.isoformat())
        if rate is None or not math.isfinite(rate) or rate <= 0:
            missing.append(day)
            continue
        converted[day] = close / rate
    return converted, sorted(missing)


def annualized_volatility_pct(returns: Mapping[date, float]) -> float | None:
    """Écart-type empirique annualisé, en %. `None` sous deux observations.

    Même convention que `covariance_block` — `ddof=1`, `√252` — parce que les
    deux chiffres doivent pouvoir se lire côte à côte. Un écart-type de
    population (`ddof=0`) donnerait une valeur voisine et systématiquement plus
    basse, donc indiscernable d'un effet de change.
    """
    values = [returns[d] for d in sorted(returns)]
    n = len(values)
    if n < 2:
        return None
    mean = sum(values) / n
    variance = sum((v - mean) ** 2 for v in values) / (n - 1)
    if not math.isfinite(variance) or variance < 0:
        return None
    return math.sqrt(variance) * math.sqrt(ANNUALIZATION_FACTOR) * 100


def simple_returns(closes: Mapping[date, float]) -> dict[date, float]:
    """Rendements simples quotidiens sur séances consécutives de la série.

    « Consécutives » au sens de la série servie : si une séance manque (trou de
    cotation, ou taux de change absent), le rendement du lendemain enjambe le
    trou. C'est le comportement voulu — un trou est une interruption, pas une
    valeur à deviner, et l'alternative (interpoler) fabriquerait un rendement
    qui n'a jamais existé.
    """
    days = sorted(closes)
    out: dict[date, float] = {}
    for previous, current in zip(days, days[1:]):
        base = closes[previous]
        if base > 0:
            out[current] = closes[current] / base - 1.0
    return out


def intersect_sessions(
    returns_by_ticker: Mapping[str, Mapping[date, float]],
    tickers: Sequence[str],
) -> list[date]:
    """Séances communes à tous les tickers, triées."""
    if not tickers:
        return []
    common: set[date] | None = None
    for ticker in tickers:
        days = set(returns_by_ticker.get(ticker, {}))
        common = days if common is None else common & days
    return sorted(common or [])


def pairwise_session_counts(
    returns_by_ticker: Mapping[str, Mapping[date, float]],
    tickers: Sequence[str],
) -> dict[str, int]:
    """Nombre de séances intersectées **par paire**, exposé dans la réponse.

    Une intersection globale de 1 234 séances peut cacher une paire à 300 : le
    détail par paire est ce qui rend une corrélation lisible.
    """
    # D253 (F51) : un ensemble PAR LIGNE, construit une fois. La version d'avant
    # en construisait DEUX par paire, donc n-1 fois le même ensemble pour une
    # ligne donnée — le coût suivait le carré du nombre de lignes multiplié par
    # la longueur des séries, quand seul le carré est inévitable (il y a bien
    # n(n-1)/2 paires à compter). Les intersections elles-mêmes sont inchangées,
    # donc les comptes servis aussi.
    seances_par_ticker = {t: set(returns_by_ticker.get(t, {})) for t in tickers}
    counts: dict[str, int] = {}
    for i, left in enumerate(tickers):
        gauche = seances_par_ticker[left]
        for right in tickers[i + 1 :]:
            counts[f"{left}|{right}"] = len(gauche & seances_par_ticker[right])
    return counts


# --- Bloc 1 : covariance empirique -------------------------------------------


def weighted_matrix(
    returns_by_ticker: Mapping[str, Mapping[date, float]],
    weights_by_ticker: Mapping[str, float],
    tickers: Sequence[str],
) -> dict[str, Any]:
    """Séances intersectées, poids et matrice des rendements d'un bloc.

    La seule construction de la série du portefeuille : `covariance_block` en
    tire Σ, la projection des versements (R50-2) `weights @ matrix`. Les deux
    ne peuvent donc pas lire deux fenêtres différentes. `reason` nomme la
    garde qui refuse, `None` sinon.
    """
    usable = [t for t in tickers if returns_by_ticker.get(t)]
    out: dict[str, Any] = {
        "reason": None, "usable": usable, "sessions": [], "weights": None, "matrix": None,
    }
    if len(usable) < 2:
        out["reason"] = "insufficient_positions"
        return out

    sessions = intersect_sessions(returns_by_ticker, usable)
    out["sessions"] = sessions
    if len(sessions) < MIN_SESSIONS_PORTFOLIO:
        out["reason"] = "insufficient_intersection"
        return out

    weights = np.array([weights_by_ticker.get(t, 0.0) for t in usable], dtype=float)
    if not np.isfinite(weights).all() or weights.sum() <= 0:
        out["reason"] = "no_market_value"
        return out

    out["weights"] = weights
    out["matrix"] = np.array(
        [[returns_by_ticker[t][d] for d in sessions] for t in usable], dtype=float
    )
    return out


def covariance_block(
    returns_by_ticker: Mapping[str, Mapping[date, float]],
    weights_by_ticker: Mapping[str, float],
    tickers: Sequence[str],
    quote_by_ticker: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Volatilité de portefeuille, corrélations et contributions d'Euler.

    `vol_annualisée = sqrt(252 × wᵀΣw)`, Σ = covariance empirique (ddof=1) des
    rendements simples USD. Aucun modèle : ce bloc ne suppose ni loi, ni
    stationnarité, ni persistance. C'est ce qui le sépare du bloc GARCH.

    `quote_by_ticker` ne sert QU'au second axe des contributions (par
    sous-jacent) : il ne touche ni la matrice, ni les poids, ni la volatilité.
    Absent, chaque ligne est son propre groupe.
    """
    usable = [t for t in tickers if returns_by_ticker.get(t)]
    pairwise = pairwise_session_counts(returns_by_ticker, usable)

    weighted = weighted_matrix(returns_by_ticker, weights_by_ticker, tickers)
    if weighted["reason"] is not None:
        block = _empty_portfolio_block(
            weighted["reason"], pairwise, tickers, quote_by_ticker
        )
        if weighted["reason"] == "insufficient_intersection":
            block["n_sessions"] = len(weighted["sessions"])
        return block
    sessions, weights, matrix = (
        weighted["sessions"], weighted["weights"], weighted["matrix"]
    )
    covariance = np.cov(matrix, ddof=1)
    variance = float(weights @ covariance @ weights)
    if not math.isfinite(variance) or variance <= 0:
        return _empty_portfolio_block(
            "degenerate_covariance", pairwise, tickers, quote_by_ticker
        )

    stdev = np.sqrt(np.diag(covariance))
    with np.errstate(invalid="ignore", divide="ignore"):
        correlation = covariance / np.outer(stdev, stdev)
    correlation = np.where(np.isfinite(correlation), correlation, np.nan)
    # ρ_ii vaut 1 par définition, mais σ_i² / (σ_i × σ_i) ressort de la division
    # flottante à 0,9999999999999998 ou 1,0000000000000002 selon la série.
    # Mesuré en prod sur les 4 lignes : trois sous 1, une au-dessus. Un ρ > 1
    # n'est pas cosmétique — il fait sortir sqrt(1 − ρ²) en NaN chez le
    # consommateur. On pose la valeur exacte plutôt que d'arrondir la matrice :
    # les termes hors diagonale sont des mesures, ils restent tels quels.
    #
    # Garde : une ligne de variance nulle donne 0/0 = NaN sur toute sa rangée.
    # Sa corrélation à elle-même n'est pas 1, elle est indéfinie — elle reste
    # `null`. Écrire 1.0 lui inventerait une mesure qui n'existe pas.
    measurable = np.isfinite(stdev) & (stdev > 0)
    correlation[measurable, measurable] = 1.0

    daily = math.sqrt(variance)
    return {
        "volatility": {
            "daily_pct": daily * 100,
            "annualized_pct": daily * math.sqrt(ANNUALIZATION_FACTOR) * 100,
        },
        "value_at_risk": _value_at_risk_block(weights @ matrix, daily, sessions),
        # Calculé depuis `covariance` et `weights`, PAS depuis les champs
        # servis juste en dessous. L'aller-retour `ρ_ij × σ_i × σ_j` retombe
        # bien sur Σ (écart max mesuré 2,2e-19), mais il est INDÉFINI dès
        # qu'une ligne a une variance nulle : la diagonale de `correlation`
        # reste `null` dans ce cas, par doctrine, et le produit sort en `nan`.
        # Mesuré : reconstruire Σ depuis le payload d'un bloc portant une
        # ligne plate fait lever `LinAlgError: SVD did not converge`. Un
        # consommateur ne peut donc pas refaire cette décomposition dans tous
        # les cas — c'est la seconde raison de la servir.
        "risk_contribution": _risk_contribution_block(
            covariance, weights, usable, tickers, daily, quote_by_ticker
        ),
        "n_sessions": len(sessions),
        "first_session": sessions[0].isoformat(),
        "last_session": sessions[-1].isoformat(),
        "tickers": list(usable),
        "weights": {t: float(w) for t, w in zip(usable, weights)},
        # Σ est reconstructible à la main : Σ_ij = ρ_ij × σ_i × σ_j, avec les
        # σ_i quotidiens ci-dessous. wᵀΣw se recalcule donc de bout en bout.
        "volatility_daily_pct_by_ticker": {
            t: float(s) * 100 for t, s in zip(usable, stdev)
        },
        "correlation": [
            [None if math.isnan(v) else float(v) for v in row] for row in correlation
        ],
        "pairwise_sessions": pairwise,
        "degraded_reason": None,
    }


def _value_at_risk_block(
    portfolio_returns: np.ndarray, daily: float, sessions: Sequence[date]
) -> dict[str, Any]:
    """VaR et CVaR 1 séance des POIDS ACTUELS appliqués à l'historique commun.

    Ce n'est pas la VaR de `portfolio_performance`, qui lit la courbe du
    portefeuille tel qu'il a été tenu : mesuré le 2026-11-09, 168 séances
    là-bas contre 456 rendements communs ici (Phase 0 `equipe-fonds.md` §3).

    Le seuil de chaque niveau est celui du dépôt (`historical_var`) : sous
    504 observations le 99 % sort `null` avec sa cause, la paramétrique
    comprise — elle n'est pas plus fiable en queue parce qu'elle a une
    formule. Mesuré sur le portefeuille réel : 456 obs., donc 95 % seulement,
    la contrainte portée par TTAN, la ligne la plus lourde.

    La paramétrique réutilise `daily`, le σ déjà servi par
    `volatility.daily_pct` : une seconde estimation divergerait sans crier.
    Pas de Monte Carlo : tirée d'une normale sur la même Σ, elle ne dit rien
    que la paramétrique ne dise déjà, et y ajoute un bruit de tirage
    (Phase 0 : 2,7636 % contre 2,8596 % en paramétrique, sur 10⁵ tirages).

    `backtest` (lot 17-1) rejoue la VaR 95 % sur CETTE série, jamais une
    seconde construction : Phase 0 `var-backtest.md`, 15 exceptions en USD
    et 16 en EUR sur 291 jours testés pour 14,55 attendues.
    """
    series = [float(r) for r in portfolio_returns]
    by_level: dict[str, dict[str, Any]] = {}
    for level in VAR_LEVELS:
        row = historical_var(series, level)
        row["parametric_var_pct"] = (
            NormalDist().inv_cdf(level) * daily * 100
            if row["unavailable_reason"] is None
            else None
        )
        by_level[f"{round(level * 100)}"] = row
    return {
        "horizon": "H+1",
        "weights": "current",
        "method": VAR_METHOD,
        "parametric": "normal_zero_mean",
        "levels_served": [k for k, v in by_level.items() if v["unavailable_reason"] is None],
        "by_level": by_level,
        "backtest": var_backtest(series, sessions),
    }


def _empty_portfolio_block(
    reason: str,
    pairwise: dict[str, int],
    tickers: Sequence[str],
    quote_by_ticker: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Bloc portefeuille entièrement `null`, cause nommée."""
    return {
        "volatility": {"daily_pct": None, "annualized_pct": None},
        "value_at_risk": None,
        "risk_contribution": _empty_risk_contribution(
            reason, tickers, quote_by_ticker
        ),
        "n_sessions": None,
        "first_session": None,
        "last_session": None,
        "tickers": None,
        "weights": None,
        "volatility_daily_pct_by_ticker": None,
        "correlation": None,
        "pairwise_sessions": pairwise,
        "degraded_reason": reason,
    }


def _null_contribution(reason: str) -> dict[str, Any]:
    """Contribution d'une ligne entièrement `null`, cause nommée.

    Les champs sont PRÉSENTS et `null`, jamais absents : un champ qui apparaît
    et disparaît selon le cas force le consommateur à tester sa présence avant
    sa valeur, et c'est là que naissent les `?? 0`. Le contrat est celui de
    `_position_row`.
    """
    return {
        "weight": None,
        "volatility_daily_pct": None,
        "marginal_daily_pct": None,
        "contribution_daily_pct": None,
        "percent_of_total": None,
        "degraded_reason": reason,
    }


def _group_by_quote(
    tickers: Sequence[str], quote_by_ticker: Mapping[str, str] | None
) -> dict[str, list[str]]:
    """Lignes regroupées par symbole de COTATION, ordre d'apparition préservé.

    Sans mapping, chaque ligne est son propre groupe — ce n'est pas une
    hypothèse sur le monde, c'est la lecture exacte des entrées fournies : on
    ne sait pas que deux tickers se cotent au même endroit, donc on ne le dit
    pas. `_assemble` passe toujours le mapping réel, celui que
    `resolve_quote_ticker` a servi pour charger les séries — jamais une
    heuristique de suffixe.
    """
    groups: dict[str, list[str]] = {}
    for ticker in tickers:
        # AUCUNE normalisation de casse ici : les clés doivent être EXACTEMENT
        # celles de `weights`, `tickers` et `positions[].ticker`. Deux
        # conventions de casse dans un même payload, c'est un `by_ticker` qui
        # ne se joint plus aux poids servis à côté.
        quote = (quote_by_ticker or {}).get(ticker, ticker)
        groups.setdefault(quote, []).append(ticker)
    return groups


def _empty_risk_contribution(
    reason: str,
    tickers: Sequence[str],
    quote_by_ticker: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Décomposition entièrement `null`, LIGNE PAR LIGNE, cause nommée.

    `by_ticker` énumère toutes les lignes plutôt que de rendre `null` en bloc :
    une absence qui porte le nom de la ligne concernée coûte moins cher à
    lire qu'un trou muet, et c'est la même règle que `coverage.missing_concepts`
    ailleurs dans le dépôt.
    """
    return {
        "method": RISK_CONTRIBUTION_METHOD,
        "measured_on": RISK_CONTRIBUTION_MEASURED_ON,
        "note": RISK_CONTRIBUTION_NOTE,
        "by_ticker": {t: _null_contribution(reason) for t in tickers},
        "by_quote_ticker": {
            q: {
                "tickers": sorted(g),
                "lines": len(g),
                "weight": None,
                "marginal_daily_pct": None,
                "contribution_daily_pct": None,
                "percent_of_total": None,
                "degraded_reason": reason,
            }
            for q, g in _group_by_quote(tickers, quote_by_ticker).items()
        },
        "recomposition": {
            "sum_contribution_daily_pct": None,
            "served_volatility_daily_pct": None,
            "gap_daily_pct": None,
            "gap_relative": None,
            "tolerance_relative": RECOMPOSITION_TOLERANCE_RELATIVE,
            "within_tolerance": None,
            "sum_percent_of_total": None,
            "sum_percent_of_total_gap": None,
        },
        "conditioning": {
            "lines": None,
            "rank": None,
            "full_rank": None,
            "smallest_eigenvalue": None,
            "largest_eigenvalue": None,
            "degraded_reason": reason,
        },
        "degraded_reason": reason,
    }


def _conditioning_block(covariance: np.ndarray, lines: int) -> dict[str, Any]:
    """Rang et valeurs propres extrêmes de Σ — ce qui rend le refus d'inverser
    vérifiable depuis la réponse.

    La décomposition d'Euler n'inverse rien, donc elle survit à un rang
    incomplet. Une variante qui inverserait (bêta d'une ligne contre le
    portefeuille, risk parity) ne survivrait pas — et **`np.linalg.inv` n'est
    pas un détecteur fiable** : sur la MÊME dégénérescence, il lève
    `Singular matrix` sur la matrice 3×3 des fixtures en base dollar, et il ne
    lève PAS sur la même 3×3 en base euro (`inv @ cov − I` y atteint 0,06) ni
    sur la 6×6 de production (1,18). Il échouerait donc bruyamment une fois
    sur deux et silencieusement l'autre. Le rang, lui, tombe dans tous les
    cas.
    """
    try:
        eigenvalues = np.linalg.eigvalsh(covariance)
        rank = int(np.linalg.matrix_rank(covariance))
    except np.linalg.LinAlgError as e:  # pragma: no cover — dépend de LAPACK
        logger.warning("risk : conditionnement de la covariance illisible (%s)", e)
        return {
            "lines": lines,
            "rank": None,
            "full_rank": None,
            "smallest_eigenvalue": None,
            "largest_eigenvalue": None,
            "degraded_reason": REASON_CONDITIONING_UNAVAILABLE,
        }
    # La plus petite valeur propre mesurée en production vaut −8,4e-22 : elle
    # est NÉGATIVE. Une covariance empirique de rang incomplet n'est pas
    # semi-définie positive en flottant, et ce signe est servi tel quel — le
    # borner à zéro masquerait précisément la dégénérescence qu'on mesure.
    return {
        "lines": lines,
        "rank": rank,
        "full_rank": rank == lines,
        "smallest_eigenvalue": float(eigenvalues[0]),
        "largest_eigenvalue": float(eigenvalues[-1]),
        "degraded_reason": None,
    }


def _risk_contribution_block(
    covariance: np.ndarray,
    weights: np.ndarray,
    usable: Sequence[str],
    tickers: Sequence[str],
    daily: float,
    quote_by_ticker: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Décomposition d'Euler de `daily` sur les lignes de `usable`.

    `daily` est l'écart-type quotidien que le bloc SERT, pas une seconde
    estimation : `Σ_i w_i·MCTR_i` doit le recomposer, et l'écart est servi.

    Les lignes de `tickers` absentes de `usable` sont NOMMÉES avec leur refus
    plutôt qu'omises — elles n'ont pas disparu du portefeuille, elles ne sont
    simplement pas dans la matrice.
    """
    marginal = (covariance @ weights) / daily
    contribution = weights * marginal
    share = contribution / daily
    sigma = np.sqrt(np.diag(covariance))

    by_ticker: dict[str, dict[str, Any]] = {}
    for index, ticker in enumerate(usable):
        values = (
            marginal[index],
            contribution[index],
            share[index],
            sigma[index],
            weights[index],
        )
        if not all(math.isfinite(float(v)) for v in values):
            by_ticker[ticker] = _null_contribution(REASON_NOT_MEASURABLE)
            continue
        by_ticker[ticker] = {
            "weight": float(weights[index]),
            # RECOPIÉ depuis la diagonale, à côté de la contribution qu'il
            # explique. C'est le même arbitrage que `capex_coherence`, recopié
            # dans le bloc du DCF direct : un avertissement deux blocs plus
            # haut ne serait pas vu, et c'est ici que le lecteur serait tenté
            # d'aller chercher le σ de `positions[]`, qui est sur une AUTRE
            # fenêtre.
            "volatility_daily_pct": float(sigma[index]) * 100,
            "marginal_daily_pct": float(marginal[index]) * 100,
            "contribution_daily_pct": float(contribution[index]) * 100,
            "percent_of_total": float(share[index]) * 100,
            "degraded_reason": None,
        }
    for ticker in tickers:
        by_ticker.setdefault(
            ticker, _null_contribution(REASON_ABSENT_FROM_COVARIANCE)
        )

    # SECOND AXE, sur le même risque : par sous-jacent. Une simple somme des
    # parts par ligne — la décomposition d'Euler est linéaire en les colonnes,
    # donc fusionner deux colonnes identiques ne déplace rien (mesuré,
    # 1,39e-17). Ce n'est pas une correction du premier axe, c'est une seconde
    # lecture du MÊME total : les deux somment à 100 %, et on ne les additionne
    # jamais entre eux — même règle que les trois axes de `/summary`.
    by_quote_ticker: dict[str, dict[str, Any]] = {}
    for quote, group in _group_by_quote(tickers, quote_by_ticker).items():
        rows = [by_ticker[t] for t in group]
        incomplete = next(
            (r["degraded_reason"] for r in rows if r["degraded_reason"] is not None),
            None,
        )
        entry: dict[str, Any] = {"tickers": sorted(group), "lines": len(group)}
        if incomplete is not None:
            entry.update(
                weight=None,
                marginal_daily_pct=None,
                contribution_daily_pct=None,
                percent_of_total=None,
                # Une ligne seule garde SA raison ; un groupe de plusieurs
                # dont une manque porte `incomplete_group`, parce que le
                # défaut n'est plus celui de la ligne qu'on lit.
                degraded_reason=incomplete
                if len(group) == 1
                else REASON_INCOMPLETE_GROUP,
            )
        else:
            weight = sum(r["weight"] for r in rows)
            contributed = sum(r["contribution_daily_pct"] for r in rows)
            entry.update(
                weight=weight,
                # MCTR du groupe = celui de la colonne FUSIONNÉE, par
                # linéarité. `null` si le groupe ne pèse rien : on ne divise
                # pas par zéro pour servir un chiffre.
                marginal_daily_pct=(contributed / weight) if weight else None,
                contribution_daily_pct=contributed,
                percent_of_total=sum(r["percent_of_total"] for r in rows),
                degraded_reason=None,
            )
        by_quote_ticker[quote] = entry

    # TOUT EN POINTS DE POURCENTAGE, et l'écart est la différence LITTÉRALE des
    # deux champs servis à côté. Ce n'est pas cosmétique : calculé en fractions
    # puis multiplié par 100, l'écart sortait à −3,47e-16 là où la différence
    # des deux champs servis vaut −2,22e-16. Un lecteur qui refait la
    # soustraction à la calculette doit retomber sur le chiffre servi, sinon le
    # champ de contrôle a besoin d'être contrôlé à son tour.
    recomposed_pct = float(contribution.sum()) * 100
    served_pct = daily * 100
    gap_pct = recomposed_pct - served_pct
    gap_relative = gap_pct / served_pct
    share_sum_pct = float(share.sum()) * 100
    return {
        "method": RISK_CONTRIBUTION_METHOD,
        "measured_on": RISK_CONTRIBUTION_MEASURED_ON,
        "note": RISK_CONTRIBUTION_NOTE,
        "by_ticker": by_ticker,
        "by_quote_ticker": by_quote_ticker,
        "recomposition": {
            "sum_contribution_daily_pct": recomposed_pct,
            "served_volatility_daily_pct": served_pct,
            # En POINT DE POURCENTAGE quotidien, la même unité que les deux
            # champs du dessus — un écart servi dans une autre unité que les
            # grandeurs qu'il sépare ne se vérifie pas à la calculette.
            "gap_daily_pct": gap_pct,
            "gap_relative": gap_relative,
            "tolerance_relative": RECOMPOSITION_TOLERANCE_RELATIVE,
            "within_tolerance": abs(gap_relative)
            <= RECOMPOSITION_TOLERANCE_RELATIVE,
            "sum_percent_of_total": share_sum_pct,
            "sum_percent_of_total_gap": share_sum_pct - 100.0,
        },
        "conditioning": _conditioning_block(covariance, len(usable)),
        "degraded_reason": None,
    }


# --- Bloc 2 : GARCH(1,1) univarié --------------------------------------------


def passes_parameter_guards(omega: float, alpha: float, beta: float, n: int) -> bool:
    """Gardes sur les paramètres d'un GARCH(1,1) ajusté sur `n` rendements.

    `ω > 0` : sans variance de long terme strictement positive, la récursion
    n'a pas de point d'ancrage. `α > 0` : à zéro, le modèle ne réagit plus aux
    chocs — c'est un GARCH sans effet ARCH, donc plus un GARCH. `α + β <=
    0,5^(1/n)` : la demi-vie d'un choc, `ln 0,5 / ln(α+β)`, ne dépasse pas la
    fenêtre. Au-delà, l'échantillon n'a jamais vu la variance revenir à son
    niveau de long terme `ω/(1-α-β)` : mesuré, `α+β = 0,9999999999` sur AIXA en
    USD servait 160 412 % sous une garde `α+β < 1` (D36-0,
    `docs/phase0/garch-persistance.md`).

    Toutes sont vérifiées APRÈS le fit, sur les paramètres, jamais sur le
    flag de convergence : mesuré, l'optimiseur rend `α = 7,674253987032144e-10`
    et `β = 1.0` en annonçant `convergence_flag = 0`.
    """
    if not all(math.isfinite(v) for v in (omega, alpha, beta)):
        return False
    return omega > 0 and alpha > _ALPHA_FLOOR and (alpha + beta) <= 0.5 ** (1.0 / n)


def fit_garch(returns: Sequence[float]) -> dict[str, Any]:
    """GARCH(1,1) sur des rendements simples, mis à l'échelle ×100 pour `arch`.

    Rend toujours un dict : soit les paramètres et la variance H+1, soit
    `{"degraded_reason": ...}`. Ne lève pas — un ticker qui casse ne doit pas
    emporter les autres.

    L'import d'`arch` est **paresseux** et vit ici, jamais en tête de module :
    mesuré, `from arch import arch_model` coûte 2 148 ms au premier appel,
    contre 895 ms pour pandas. Un import au niveau module, c'est 1,25 s ajoutées
    au démarrage de l'app pour un endpoint que la plupart des requêtes
    n'appellent pas.
    """
    if len(returns) < MIN_SESSIONS_GARCH:
        return {"degraded_reason": "insufficient_history"}

    from arch import arch_model  # import paresseux : cf. docstring

    scaled = np.asarray(returns, dtype=float) * ARCH_SCALE
    if not np.isfinite(scaled).all():
        return {"degraded_reason": "degenerate_fit"}

    try:
        model = arch_model(
            scaled, mean="Constant", vol="GARCH", p=1, q=1, dist="normal"
        )
        result = model.fit(disp="off", show_warning=False)
    except Exception as e:  # noqa: BLE001 — l'optimiseur peut casser de mille façons
        logger.warning("GARCH : fit impossible (%s: %s)", type(e).__name__, e)
        return {"degraded_reason": "fit_failed"}

    try:
        omega = float(result.params["omega"])
        alpha = float(result.params["alpha[1]"])
        beta = float(result.params["beta[1]"])
        mu = float(result.params["mu"])
        convergence = int(result.convergence_flag)
        last_variance = float(result.conditional_volatility[-1]) ** 2
        last_shock = float(result.resid[-1])
        variance_h1 = float(
            result.forecast(horizon=1, reindex=False).variance.iloc[-1, 0]
        )
    except (KeyError, IndexError, TypeError, ValueError) as e:
        logger.warning("GARCH : sortie illisible (%s: %s)", type(e).__name__, e)
        return {"degraded_reason": "fit_failed"}

    # Le flag ne suffit pas à valider, mais il suffit à invalider : mesuré,
    # `cvg = 4` accompagne un `var_h1 = 0.0` sur série constante.
    if convergence != 0:
        return {"degraded_reason": "fit_not_converged"}

    # Gardes POST-fit sur les paramètres eux-mêmes. Une seule qui tombe et tout
    # le bloc du ticker part en null : pas de fallback, pas d'écrêtage.
    persistence = alpha + beta
    if not passes_parameter_guards(omega, alpha, beta, len(scaled)):
        return {"degraded_reason": "degenerate_fit"}

    if not math.isfinite(variance_h1) or variance_h1 <= 0:
        return {"degraded_reason": "degenerate_fit"}

    daily_pct = math.sqrt(variance_h1)  # déjà en % : les rendements sont ×100
    unconditional = omega / (1.0 - persistence)

    return {
        "volatility": {
            "daily_pct": daily_pct,
            "annualized_pct": daily_pct * math.sqrt(ANNUALIZATION_FACTOR),
        },
        "omega": omega,
        "alpha": alpha,
        "beta": beta,
        "persistence": persistence,
        "mu": mu,
        # De quoi refaire le calcul à la main, sans relancer l'optimiseur :
        # var_h1 = ω + α·ε_T² + β·σ_T². Mesuré exact au bit près (Phase 0 §4.2).
        "variance_h1": variance_h1,
        "last_shock_squared": last_shock**2,
        "last_variance": last_variance,
        "unconditional_annualized_pct": math.sqrt(
            unconditional * ANNUALIZATION_FACTOR
        ),
        "convergence_flag": convergence,
        "degraded_reason": None,
    }


def ticker_volatility_payload(
    symbol: str,
    closes: Mapping[date, float],
    currency: str | None,
    timezone_name: str | None,
) -> dict[str, Any]:
    """Payload de volatilité d'un ticker, à partir de clôtures déjà bornées.

    Fonction pure : elle ne fait aucun appel réseau, ce qui la rend testable sur
    les séries figées de `tests/fixtures/risk/`, sans mock.

    Lève `OutOfCoverageError` si l'historique est trop court — voir la route
    pour l'argument du 404.
    """
    returns_by_day = simple_returns(closes)
    series = [returns_by_day[day] for day in sorted(returns_by_day)]

    # Historique trop court : la ressource n'existe pas pour ce ticker, et elle
    # n'existera pas avant des années de cotation. 404, pas un bloc null — sur
    # un endpoint mono-ticker, un corps vide serait un 200 qui ne sert rien. Le
    # bloc null reste la réponse du payload portefeuille, où les AUTRES lignes
    # ont, elles, quelque chose à dire.
    if len(series) < MIN_SESSIONS_GARCH:
        raise OutOfCoverageError(
            symbol.upper(),
            f"{len(series)} séances exploitables, {MIN_SESSIONS_GARCH} requises "
            "pour un GARCH(1,1) dont la persistance soit estimée et non bruitée",
        )

    fitted = fit_garch(series)
    sessions_used = len(series)
    if fitted.get("degraded_reason") is not None:
        garch = _null_garch(fitted["degraded_reason"], sessions_used)
    else:
        garch = {**fitted, "sessions_used": sessions_used}

    return {
        "symbol": symbol.upper(),
        "as_of": max(closes).isoformat(),
        "computed_at": datetime.now(tz=timezone.utc)
        .isoformat(timespec="seconds")
        .replace("+00:00", "Z"),
        "currency": currency,
        "exchange_timezone": timezone_name,
        "shape_version": TICKER_VOLATILITY_SHAPE_VERSION,
        "params": {
            "lookback_period": LOOKBACK_PERIOD,
            "return_type": "simple",
            "scale": ARCH_SCALE,
            "annualization_factor": ANNUALIZATION_FACTOR,
            "min_sessions": MIN_SESSIONS_GARCH,
            "horizon": "H+1",
            # Dit dans le payload, pas seulement dans la doc : le lecteur d'une
            # réponse doit savoir que ce chiffre n'est pas comparable à celui
            # de /portfolio/risk sur une ligne non-USD.
            "fx_converted": False,
            # Règle de la série « dividendes réinvestis » : celle de la source,
            # sauf ligne cotée en sous-unité (`total_return`).
            "dividend_adjustment": {
                "applied": adjustment_rule(currency),
                **adjustment_rule_block(),
            },
        },
        "coverage": {
            "sessions": len(closes),
            "returns_used": sessions_used,
            "first_session": min(closes).isoformat(),
            "last_session": max(closes).isoformat(),
        },
        "garch": garch,
    }


# --- Orchestration -----------------------------------------------------------


class RiskService:
    """Assemble le payload `/risk` : positions → séries USD → deux blocs."""

    def __init__(self, cache: Cache, yfinance: Any, ecb: Any) -> None:
        self.cache = cache
        self.yfinance = yfinance
        self.ecb = ecb

    async def _load_closes(
        self,
        quote_ticker: str,
        until: date,
        *,
        strict: bool = False,
        period: str = LOOKBACK_PERIOD,
    ) -> dict[date, float] | None:
        """Clôtures d'un symbole, bornées à `until`. `None` si la source tombe.

        `period` vaut 5 ans par défaut — la fenêtre du GARCH et du bloc
        portefeuille. Les cônes de volatilité réalisée passent `max` : ils
        situent la volatilité du moment dans son PROPRE historique, donc le
        plus long disponible. Le paramètre existe pour que ce soit **le même
        chemin de chargement**, pas un second : une deuxième construction de
        série divergerait un jour sans crier, et le namespace de cache de
        `get_history` porte déjà `period`, donc deux fenêtres ne peuvent pas
        partager une entrée.

        `strict=True` laisse remonter `TickerNotFoundError` : sur un endpoint
        mono-ticker, un symbole qui n'existe pas est un 404, pas un 503 — un
        503 pousserait le front à retenter ce qui ne marchera jamais. Dans le
        payload portefeuille au contraire, la ligne dégrade et les autres
        vivent, d'où le défaut.
        """
        try:
            rows = await self.yfinance.get_history(
                quote_ticker, period=period, interval="1d"
            )
        except (TickerNotFoundError, HistoryTruncatedError) as e:
            if strict:
                raise
            logger.warning("risk : %s sans historique : %s", quote_ticker, e)
            return None
        except Exception as e:  # noqa: BLE001 — le routing amont ne couvre pas /risk
            logger.warning("risk : historique %s indisponible (%s)", quote_ticker, e)
            return None
        return parse_closes(rows, until)

    async def compute(self, positions: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
        """Calcule le payload complet à partir des positions ouvertes."""
        if not positions:
            raise OutOfCoverageError(
                "portfolio",
                "aucune position ouverte : il n'y a rien à mesurer",
            )

        cutoff = last_closed_session_date()
        cache_key = build_cache_key(positions, cutoff)
        cached = await self.cache.get(cache_key)
        if cached is not None:
            return cached

        quote_tickers, histories, eurusd = await self._load_inputs(positions, cutoff)

        # numpy + arch sont bloquants et purement CPU : même idiome que
        # yfinance et edgartools ailleurs dans le back, la boucle reste libre.
        payload = await asyncio.to_thread(
            self._assemble, positions, quote_tickers, histories, eurusd, cutoff
        )
        # D90 : le fuseau de chaque place, `get_info` caché 7 jours — un appel
        # au plus par symbole de cotation, et seulement hors du cache.
        distinct = list(dict.fromkeys(quote_tickers))
        infos = await asyncio.gather(*(self._load_quote_metadata(q) for q in distinct))
        zone_of = dict(zip(distinct, (i.get("exchangeTimezoneName") for i in infos)))
        lines = [
            (str(p["ticker"]).upper(), q, max(h) if h else None, zone_of[q])
            for p, q, h in zip(positions, quote_tickers, histories)
        ]
        check = await asyncio.to_thread(session_check_block, cutoff, lines)
        payload["session_check"] = check
        await self.cache.set(cache_key, payload, check["cache_ttl_seconds"])
        return payload

    async def compute_eur_series(
        self, positions: Sequence[Mapping[str, Any]]
    ) -> dict[str, Any]:
        """La série quotidienne du bloc `portfolio_eur`, `weights @ matrix`.

        Mêmes lectures que `compute` (mêmes historiques en cache, même change
        ECB), mêmes séances intersectées et mêmes poids par `weighted_matrix` :
        la σ de cette série EST `portfolio_eur.volatility.annualized_pct` (même
        ddof, même √252). Ni GARCH, ni contributions, ni cache propre : la
        projection qui la lit coûte déjà ses tirages.

        `eur_market_value` : la valeur du portefeuille en euros aux clôtures de
        `as_of`, la même valorisation que les poids — le départ de la
        projection. `reason` nomme la garde du bloc qui refuse, et la série est
        alors vide.
        """
        if not positions:
            raise OutOfCoverageError(
                "portfolio",
                "aucune position ouverte : il n'y a rien à mesurer",
            )
        cutoff = last_closed_session_date()
        quote_tickers, histories, eurusd = await self._load_inputs(positions, cutoff)
        series = await asyncio.to_thread(
            self._series, positions, quote_tickers, histories, eurusd
        )
        tickers = [row["ticker"] for row in series["rows"]]
        weighted = weighted_matrix(series["eur_returns"], series["eur_weights"], tickers)
        returns: dict[date, float] = {}
        if weighted["reason"] is None:
            values = weighted["weights"] @ weighted["matrix"]
            returns = dict(zip(weighted["sessions"], (float(v) for v in values)))
        as_of = series["as_of"]
        return {
            "returns": returns,
            "reason": weighted["reason"],
            "as_of": (as_of or cutoff).isoformat(),
            "eur_market_value": series["eur_market_value"],
            "lines": len(tickers),
        }

    async def _load_inputs(
        self, positions: Sequence[Mapping[str, Any]], cutoff: date
    ) -> tuple[list[str], list[dict[date, float] | None], Mapping[str, float] | None]:
        window_start = cutoff - timedelta(days=int(365.25 * 5) + 1)
        # LE CHANGE EST CHARGÉ SANS CONDITION, et ce n'est plus l'optimisation
        # d'avant. Tant que seule la vue USD existait, un portefeuille 100 % US
        # n'avait rien à convertir et l'appel ECB était pur gaspillage. La vue
        # en devise de compte renverse la charge : ce sont désormais les lignes
        # USD qui ont besoin d'un taux, et un portefeuille 100 % US est
        # justement celui qui en a besoin sur CHAQUE ligne. Garder la condition
        # ferait sortir `volatility_annualized_pct.eur` à `null` précisément
        # là où elle est la plus utile.
        eurusd = await self.ecb.get_eurusd_reference_rates(window_start, cutoff)
        if eurusd is None:
            logger.warning(
                "risk : taux ECB indisponibles, vues EUR et lignes non-USD dégradées"
            )

        quote_tickers = [resolve_quote_ticker(p["ticker"]) for p in positions]
        histories = await asyncio.gather(
            *(
                _none() if p.get("split_plan_unavailable") else self._load_closes(q, cutoff)
                for p, q in zip(positions, quote_tickers)
            )
        )
        return quote_tickers, list(histories), eurusd

    async def compute_ticker_volatility(
        self, symbol: str, *, now: datetime | None = None
    ) -> dict[str, Any]:
        """Volatilité GARCH(1,1) d'un ticker isolé, dans SA devise de cotation.

        Hors contexte portefeuille, **aucune conversion de change** : la mesure
        juste est la volatilité intrinsèque du titre. Convertir en USD y
        ajouterait la volatilité de l'EUR/USD, qui appartient au portefeuille
        qui détient la ligne, pas au titre lui-même. C'est toute la différence
        avec `/portfolio/risk`, où les lignes doivent être comparables entre
        elles et donc converties.

        Même service, mêmes gardes, même doctrine `null` : le fit passe par
        `fit_garch`, les gardes par `passes_parameter_guards`. Rien n'est
        dupliqué.
        """
        symbol = symbol.upper()
        info = await self._load_quote_metadata(symbol)
        currency = info.get("currency")
        cutoff = last_closed_session_date(now, info.get("exchangeTimezoneName"))

        cache_key = build_ticker_volatility_cache_key(symbol, cutoff)
        cached = await self.cache.get(cache_key)
        if cached is not None:
            return cached

        closes = await self._load_closes(symbol, cutoff, strict=True)
        if closes is None:
            raise SourceUnavailableError(
                "yfinance", f"historique de prix indisponible pour {symbol}"
            )

        # Le fit est bloquant et purement CPU : même idiome que le portefeuille.
        payload = await asyncio.to_thread(
            ticker_volatility_payload,
            symbol,
            closes,
            currency,
            info.get("exchangeTimezoneName"),
        )
        # D90-3 : même règle que `/portfolio/risk`, sur la seule ligne du titre.
        check = await asyncio.to_thread(
            session_check_block,
            cutoff,
            [(symbol, symbol, max(closes, default=None), info.get("exchangeTimezoneName"))],
        )
        payload["session_check"] = check
        await self.cache.set(cache_key, payload, check["cache_ttl_seconds"])
        return payload

    async def compute_implied_volatility(
        self, symbol: str, expiration: str | None = None
    ) -> dict[str, Any]:
        """Volatilité implicite et chaîne d'options. **Mesure de risque seulement.**

        Décision : `docs/implied-volatility-options.md`. Mesures :
        `docs/phase0/implied-volatility-options.md`. Toute la logique de refus
        est dans `app/services/option_chain.py` ; cette méthode orchestre les
        lectures, le cache et la confrontation.

        **Le symbole est résolu AVANT toute lecture** (`resolve_quote_ticker`),
        et c'est nécessaire : mesuré, `AIXA` — le ticker tel que le portefeuille
        le stocke — est INCONNU de Yahoo (0 clé de cotation), donc sortirait en
        404 sur une ligne réellement détenue. `AIXA.DE`, lui, est connu et ne
        porte pas d'options listées, ce qui est la bonne réponse.

        **Une seule lecture classe le symbole**, parce qu'elle porte à la fois
        la liste d'échéances, la chaîne la plus proche et le bloc de cotation.
        Les lectures suivantes, une par échéance, ne servent qu'à la structure
        par terme — coût mesuré : 0,077 s par lecture (médiane AAPL), soit
        ~1,9 s pour les 21 échéances d'AAPL à froid.

        Lève `TickerNotFoundError` sur un symbole inconnu — jamais un 200 avec
        une chaîne vide, qui se lirait comme « ce titre n'a pas de volatilité
        implicite ».
        """
        requested = symbol.upper()
        resolved = resolve_quote_ticker(requested).upper()

        cache_key = build_implied_volatility_cache_key(resolved, expiration)
        cached = await self.cache.get(cache_key)
        if cached is not None:
            return cached

        first = await self.yfinance.get_option_chain(resolved)
        underlying = first.get("underlying") or {}
        expirations = list(first.get("expirations") or [])

        # LE DISCRIMINATEUR, et il vient de la MÊME lecture. Un bloc de
        # cotation vide signifie que `optionChain.result` était une liste vide,
        # donc que Yahoo ne connaît pas le symbole. `expirations` seul ne le
        # dirait pas : il est vide dans les DEUX cas.
        if not underlying:
            raise TickerNotFoundError()

        now = datetime.now(tz=timezone.utc)
        volatility, volatility_reason = await self._implied_volatility_counterpart(
            resolved
        )

        if not expirations:
            payload = option_chain.empty_payload(
                requested_symbol=requested,
                resolved_symbol=resolved,
                underlying=underlying,
                volatility_payload=volatility,
                volatility_unavailable_reason=volatility_reason,
                now=now,
            )
            await self.cache.set(cache_key, payload, CACHE_TTL["option_chain"])
            return payload

        if expiration is not None and expiration not in expirations:
            raise OutOfCoverageError(
                resolved,
                f"l'échéance {expiration} n'est pas listée pour {resolved} ; "
                f"échéances servies par la source : {', '.join(expirations)}",
            )

        measured = expirations[: option_chain.MAX_EXPIRATIONS_MEASURED]
        chains: dict[str, tuple[list[Any], list[Any]]] = {
            measured[0]: (first.get("calls") or [], first.get("puts") or [])
        }
        for iso in measured[1:]:
            raw = await self.yfinance.get_option_chain(resolved, iso)
            chains[iso] = (raw.get("calls") or [], raw.get("puts") or [])

        skew_expiration = expiration or measured[0]
        if skew_expiration not in chains:
            raw = await self.yfinance.get_option_chain(resolved, skew_expiration)
            chains[skew_expiration] = (raw.get("calls") or [], raw.get("puts") or [])

        payload = option_chain.build_payload(
            requested_symbol=requested,
            resolved_symbol=resolved,
            classification=option_chain.CLASS_SERVED,
            underlying=underlying,
            expirations_available=expirations,
            chains=chains,
            skew_expiration=skew_expiration,
            volatility_payload=volatility,
            volatility_unavailable_reason=volatility_reason,
            now=now,
        )
        await self.cache.set(cache_key, payload, CACHE_TTL["option_chain"])
        return payload

    async def _implied_volatility_counterpart(
        self, symbol: str
    ) -> tuple[dict[str, Any] | None, str | None]:
        """La jambe HISTORIQUE de la confrontation, ou son refus NOMMÉ.

        Elle réutilise `compute_ticker_volatility` — le même moteur, le même
        cache, les mêmes gardes — plutôt que de recalculer un GARCH ici : deux
        implémentations du même modèle divergeraient sur un cas limite sans
        qu'aucun test ne casse, et le dépôt interdit déjà ce genre de recopie
        pour la reconstruction du rendement total.

        Son refus est RELAYÉ, jamais avalé. Mesuré sur le panel : TTAN ne
        totalise **457 séances** contre les 1 000 exigées par
        `min_sessions_garch`, donc la jambe historique sort à `null` avec
        `insufficient_history_for_garch` — et la jambe implicite, elle, vit.
        Un refus d'une moitié ne doit pas effacer l'autre.
        """
        try:
            return await self.compute_ticker_volatility(symbol), None
        except OutOfCoverageError:
            return None, "insufficient_history_for_garch"
        except TickerNotFoundError:
            # Impossible en pratique : la chaîne d'options vient d'établir que
            # le symbole existe. Nommé quand même plutôt que laissé remonter —
            # un 404 sur la jambe secondaire ne doit pas tuer la principale.
            return None, "symbol_unknown_to_price_history"
        except SourceUnavailableError as e:
            logger.warning(
                "implied-volatility : jambe GARCH indisponible sur %s (%s)",
                symbol,
                e.reason,
            )
            return None, "price_history_unavailable"

    async def compute_ticker_volatility_cones(
        self, symbol: str, *, now: datetime | None = None
    ) -> dict[str, Any]:
        """Cônes de volatilité réalisée d'un titre, dans sa devise de cotation.

        **L'horloge est lue UNE FOIS, ici, et passée partout ensuite.** C'est la
        leçon du défaut de production de back #145, où deux appelants lisaient
        deux horloges (`datetime.now(timezone.utc).date()` contre
        `date.today()`) : `as_of`, la clé de cache et `computed_at` doivent
        tous les trois descendre du MÊME instant, sinon un payload peut porter
        une date de séance et un horodatage qui ne s'accordent pas. `now` est
        injectable pour les tests, jamais relu au milieu du calcul.

        Même moteur de séries que `/volatility` et `/risk-metrics`, sur `max`
        au lieu de `5y` ou `10y` : un cône situe la volatilité dans son PROPRE
        historique. Aucune conversion de change, même raison que `/volatility`.

        **Le seuil de 1 000 séances de `/volatility` n'est PAS hérité**, et
        c'est argumenté dans `docs/volatility-cones.md` : il existe pour qu'une
        persistance GARCH soit estimée et non bruitée, or un cône n'estime
        aucun paramètre. Le cône porte son propre seuil, PAR FENÊTRE. Mesuré
        sur TTAN (457 séances, GARCH entièrement `null`) : cinq fenêtres sur
        huit sont servies, trois refusées avec leurs deux comptes. Un historique
        trop court pour TOUTE fenêtre sort en 404 `out_of_coverage`, comme
        `/volatility` — mais pour sa propre raison.
        """
        # Import LOCAL et non en tête de module : `volatility_cones` importe
        # `annualized_volatility_pct` et `simple_returns` d'ici, précisément
        # pour ne pas réécrire la convention d'annualisation. L'importer en
        # tête fermerait le cycle et casserait le boot.
        from app.services import volatility_cones as cones

        symbol = symbol.upper()
        instant = now or datetime.now(tz=timezone.utc)
        info = await self._load_quote_metadata(symbol)
        currency = info.get("currency")
        timezone_name = info.get("exchangeTimezoneName")
        cutoff = last_closed_session_date(instant, timezone_name)

        cache_key = build_ticker_cones_cache_key(symbol, cutoff)
        cached = await self.cache.get(cache_key)
        if cached is not None:
            return cached

        closes = await self._load_closes(
            symbol, cutoff, strict=True, period=cones.LOOKBACK_PERIOD
        )
        if closes is None:
            raise SourceUnavailableError(
                "yfinance", f"historique de prix indisponible pour {symbol}"
            )
        if not closes:
            raise OutOfCoverageError(
                symbol,
                "aucune séance close exploitable : il n'y a pas d'historique "
                "dans lequel situer la volatilité du moment",
            )

        payload = await asyncio.to_thread(
            cones.volatility_cones_payload,
            symbol,
            closes,
            currency,
            timezone_name,
            computed_at=instant,
        )
        if cones.every_window_refused(payload):
            shortest = payload["cones"][0]
            raise OutOfCoverageError(
                symbol,
                f"{len(closes)} séances exploitables : aucune des "
                f"{len(payload['cones'])} fenêtres n'atteint son seuil — la "
                f"plus courte en exige {shortest['observations_required']} "
                f"observations glissantes et n'en a que "
                f"{shortest['observations']}",
            )
        check = await asyncio.to_thread(
            session_check_block,
            cutoff,
            [(symbol, symbol, max(closes), timezone_name)],
        )
        payload["session_check"] = check
        await self.cache.set(cache_key, payload, check["cache_ttl_seconds"])
        return payload

    async def compute_ticker_risk_metrics(
        self,
        symbol: str,
        benchmark_override: str | None = None,
        *,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        """Drawdown, VaR/CVaR, bêta et rendements glissants d'un titre.

        Même moteur de séries que `compute_ticker_volatility` (`get_history`,
        horloge de la place), sur 10 ans au lieu de 5 — cf.
        `risk_metrics.LOOKBACK_PERIOD`. Deux séries en une salve, le titre et
        l'indice, plus les métadonnées de l'indice (devise, fuseau).

        Le choix de l'indice est fait ICI, une fois, et servi tel quel
        (`benchmark.selection`) ; le calcul pur le lit sans le refaire.
        """
        symbol = symbol.upper()
        info = await self._load_quote_metadata(symbol)
        instant = now or datetime.now(tz=timezone.utc)
        cutoff = last_closed_session_date(instant, info.get("exchangeTimezoneName"))
        benchmark = select_benchmark(symbol, info.get("market"), benchmark_override)
        bench_symbol = benchmark["symbol"] if benchmark["unavailable_reason"] is None else None

        cache_key = build_risk_metrics_cache_key(symbol, benchmark["symbol"], cutoff)
        cached = await self.cache.get(cache_key)
        if cached is not None:
            return cached

        # UN SEUL appel par symbole, NON ajusté des dividendes : `Close` donne
        # le prix (ajusté des seuls splits), `Dividends` permet de reconstruire
        # le rendement total. `Adj Close` n'est pas lu — faux d'un facteur 100
        # sur les lignes en pence (cf. `total_return.total_return_levels`).
        async def _rows(sym: str, strict: bool) -> list[dict[str, Any]] | None:
            try:
                return await self.yfinance.get_history(
                    sym, period=METRICS_LOOKBACK_PERIOD, interval="1d", auto_adjust=False
                )
            except (TickerNotFoundError, HistoryTruncatedError) as e:
                if strict:
                    raise
                logger.warning("risk-metrics : %s sans historique : %s", sym, e)
                return None
            except Exception as e:  # noqa: BLE001
                logger.warning("risk-metrics : historique %s indisponible (%s)", sym, e)
                return None

        rows, bench_rows, bench_info = await asyncio.gather(
            _rows(symbol, True),
            _rows(bench_symbol, False) if bench_symbol else _none(),
            self._load_quote_metadata(bench_symbol) if bench_symbol else _empty(),
        )
        if rows is None:
            raise SourceUnavailableError(
                "yfinance", f"historique de prix indisponible pour {symbol}"
            )
        price = parse_closes(rows, cutoff)
        dividends = parse_dividends(rows, cutoff)
        bench_closes = parse_closes(bench_rows, cutoff) if bench_rows else None
        if len(price) < 2:
            raise OutOfCoverageError(
                symbol,
                f"{len(price)} séance(s) exploitable(s) : aucun rendement mesurable",
            )

        if bench_symbol and not bench_closes:
            benchmark["unavailable_reason"] = REASON_BENCHMARK_UNAVAILABLE
        benchmark["price_series"] = "close_split_adjusted_only"
        benchmark["currency"] = bench_info.get("currency")
        benchmark["exchange_timezone"] = bench_info.get("exchangeTimezoneName")
        own_ccy = normalize_currency(info.get("currency"))
        bench_ccy = normalize_currency(bench_info.get("currency"))
        # `null` et non `false` quand l'une des deux devises est inconnue : on
        # ne sait pas, et `false` affirmerait l'accord.
        benchmark["currency_mismatch"] = (
            own_ccy != bench_ccy if own_ccy and bench_ccy else None
        )
        own_tz = info.get("exchangeTimezoneName")
        bench_tz = bench_info.get("exchangeTimezoneName")
        benchmark["close_time_mismatch"] = (
            own_tz != bench_tz if own_tz and bench_tz else None
        )

        payload = await asyncio.to_thread(
            ticker_risk_metrics_payload,
            symbol,
            price_closes=price,
            dividends=dividends,
            meta=info,
            benchmark=benchmark,
            benchmark_closes=bench_closes if benchmark["unavailable_reason"] is None else None,
        )
        # D90-3 : le titre et son indice. L'indice se juge à la dernière séance
        # que SA place a pu clore : à 19:00 à Francfort, New York cote encore.
        lines = [(symbol, symbol, max(price), own_tz)]
        line_sessions: dict[str, date] = {}
        if bench_symbol:
            lines.append(
                (bench_symbol, bench_symbol, max(bench_closes or {}, default=None), bench_tz)
            )
            if bench_symbol != symbol:
                line_sessions[bench_symbol] = min(
                    cutoff, last_closed_session_date(instant, bench_tz)
                )
        check = await asyncio.to_thread(
            session_check_block,
            cutoff,
            lines,
            full_ttl_key="risk_metrics",
            line_sessions=line_sessions,
        )
        payload["session_check"] = check
        # Un indice MUET est une panne passagère, pas un fait de la séance : la
        # clé porte le symbole de l'indice, donc un payload dégradé écrit ici
        # serait resservi jusqu'à la séance suivante alors que l'indice aura
        # répondu entre-temps. Il n'est pas mis en cache.
        if benchmark["unavailable_reason"] == REASON_BENCHMARK_UNAVAILABLE:
            check["cache_ttl_seconds"] = None
        else:
            await self.cache.set(cache_key, payload, check["cache_ttl_seconds"])
        return payload

    async def _load_quote_metadata(self, symbol: str) -> dict[str, Any]:
        """`load_quote_metadata` sur la source de ce service."""
        return await load_quote_metadata(self.yfinance, symbol)

    def _series(
        self,
        positions: Sequence[Mapping[str, Any]],
        quote_tickers: Sequence[str],
        histories: Sequence[dict[date, float] | None],
        eurusd: Mapping[str, float] | None,
    ) -> dict[str, Any]:
        """Lignes, rendements et poids des deux vues, avant tout bloc.

        Séparé de `_assemble` pour que la projection des versements (R50-2)
        lise la MÊME série que le bloc `portfolio_eur`, sans GARCH et sans
        seconde construction qui divergerait un jour sans crier.
        """
        usd_closes: dict[str, dict[date, float]] = {}
        returns: dict[str, dict[date, float]] = {}
        # Seconde série, en devise de COMPTE. Elle vit à côté de la première et
        # ne la remplace pas : `portfolio` et `garch` continuent de lire
        # `returns`, au bit près.
        eur_returns: dict[str, dict[date, float]] = {}
        rows: list[dict[str, Any]] = []
        market_values: dict[str, float] = {}
        eur_market_values: dict[str, float] = {}
        as_of: date | None = None
        alive = 0

        for position, quote, closes in zip(positions, quote_tickers, histories):
            ticker = str(position["ticker"]).upper()
            currency = (position.get("currency") or "USD").upper()
            quantity = float(position.get("quantity_held") or 0.0)

            if closes is None:
                rows.append(
                    _position_row(ticker, quote, currency, quantity, "source_unavailable")
                )
                continue
            alive += 1

            converted, missing = convert_to_usd(closes, currency, eurusd)
            usd_closes[ticker] = converted
            returns[ticker] = simple_returns(converted)

            if not converted:
                rows.append(
                    _position_row(ticker, quote, currency, quantity, "fx_unavailable")
                )
                continue

            # Deux vues de plus, sur le même prix : celle de la COTATION, qui
            # n'était mesurée nulle part, et celle du COMPTE.
            #
            # L'ORDRE COMPTE : calculées APRÈS la garde, jamais avant. Une
            # ligne en euros dont le fixing manque sort en `fx_unavailable`
            # côté dollar mais reste parfaitement convertible côté euro —
            # `convert_to_eur` la rend telle quelle. Alimenter `eur_returns`
            # avant la garde la ferait entrer dans le bloc euro avec un poids
            # de 0 (elle n'a pas de valeur de marché), ce qui ne fausserait
            # pas la variance mais RÉTRÉCIRAIT l'intersection des séances
            # pour toutes les autres lignes. Une ligne écartée d'un bloc doit
            # l'être des deux.
            native_returns = simple_returns(closes)
            in_eur, missing_eur = convert_to_eur(closes, currency, eurusd)
            eur_returns[ticker] = simple_returns(in_eur)

            last_session = max(converted)
            as_of = last_session if as_of is None else max(as_of, last_session)
            close_usd = converted[last_session]
            value = quantity * close_usd
            market_values[ticker] = value
            if in_eur:
                eur_market_values[ticker] = quantity * in_eur[max(in_eur)]

            rows.append(
                {
                    "ticker": ticker,
                    "quote_ticker": quote,
                    "currency": currency,
                    "quantity": quantity,
                    "close_native": closes[last_session],
                    "close_usd": close_usd,
                    "market_value_usd": value,
                    "priced_at": last_session.isoformat(),
                    "sessions": len(converted),
                    "returns_used": len(returns[ticker]),
                    "first_session": min(converted).isoformat(),
                    "last_session": last_session.isoformat(),
                    "fx_sessions_dropped": len(missing),
                    "fx_dates_dropped": [d.isoformat() for d in missing],
                    # DEUX VUES, ET PAS TROIS. La vue USD par ligne a été
                    # écartée à l'arbitrage (`pr20_phase0.md` §7) : elle est
                    # égale à `native` sur toute ligne déjà en dollars — donc
                    # trois lignes sur quatre du portefeuille réel — et sur la
                    # quatrième elle ne répond à la question de personne.
                    #
                    # Ce que la paire rend lisible, mesuré : AIXA était servie
                    # à 53,3386 % alors que la ligne cote en euros et que le
                    # porteur compte en euros. Sa vraie volatilité vécue est
                    # 52,0101 % — les 1,33 point d'écart étaient de l'EUR/USD.
                    #
                    # Pas de champ `fx_contribution` : l'effet du change n'est
                    # PAS additif. Mesuré, la corrélation titre/change est
                    # négative sur les quatre lignes, RIO BAISSE de 0,57 point
                    # en euros, et la quadrature `√(σ² + σ_fx²)` se trompe de
                    # +1,55 point sur cette ligne — davantage que l'effet
                    # qu'elle prétend décomposer. L'écart se lit `eur - native`
                    # et c'est une différence, pas une décomposition.
                    "volatility_annualized_pct": {
                        "native": annualized_volatility_pct(native_returns),
                        "eur": annualized_volatility_pct(eur_returns[ticker]),
                    },
                    "volatility_sessions": {
                        "native": len(native_returns),
                        "eur": len(eur_returns[ticker]),
                    },
                    "fx_sessions_dropped_eur": len(missing_eur),
                    "fx_dates_dropped_eur": [d.isoformat() for d in missing_eur],
                    "degraded_reason": None,
                }
            )

        if alive == 0:
            raise SourceUnavailableError(
                "yfinance", "aucun historique de prix disponible pour le portefeuille"
            )

        total = sum(market_values.values())
        weights = (
            {t: v / total for t, v in market_values.items()} if total > 0 else {}
        )
        for row in rows:
            row["weight"] = weights.get(row["ticker"])

        eur_total = sum(eur_market_values.values())
        eur_weights = (
            {t: v / eur_total for t, v in eur_market_values.items()}
            if eur_total > 0
            else {}
        )
        for row in rows:
            row["weight_eur"] = eur_weights.get(row["ticker"])

        return {
            "rows": rows,
            "returns": returns,
            "weights": weights,
            "eur_returns": eur_returns,
            "eur_weights": eur_weights,
            "eur_market_value": eur_total,
            "as_of": as_of,
        }

    def _assemble(
        self,
        positions: Sequence[Mapping[str, Any]],
        quote_tickers: Sequence[str],
        histories: Sequence[dict[date, float] | None],
        eurusd: Mapping[str, float] | None,
        cutoff: date,
    ) -> dict[str, Any]:
        series = self._series(positions, quote_tickers, histories, eurusd)
        rows = series["rows"]
        returns, weights = series["returns"], series["weights"]
        eur_returns, eur_weights = series["eur_returns"], series["eur_weights"]
        as_of = series["as_of"]

        tickers = [row["ticker"] for row in rows]
        # LE SYMBOLE DE COTATION EST UNE DONNÉE, PAS UNE DÉDUCTION : c'est
        # celui que `resolve_quote_ticker` a servi pour charger la série de
        # chaque ligne, quelques lignes plus haut. Deux tickers qui le
        # partagent lisent le MÊME historique — ce n'est pas une
        # ressemblance de nom, c'est la même série.
        quote_by_ticker = {row["ticker"]: row["quote_ticker"] for row in rows}
        portfolio = covariance_block(returns, weights, tickers, quote_by_ticker)
        # MÊME FONCTION, AUTRE SÉRIE. Le bloc euro n'est pas un changement
        # d'échelle du bloc dollar, et c'est la matrice qui le prouve : mesuré
        # sur les 4 lignes réelles, la corrélation RIO/AIXA passe de +0,2220 à
        # +0,1705 (−0,0515) et AIXA/EOG change de signe, de +0,0039 à −0,0242.
        # La volatilité de tête passe de 33,0582 % à 33,2776 %, soit
        # +0,2195 point.
        #
        # Les POIDS, eux, ne bougent pas — RIO 0,224794, AIXA 0,174010, EOG
        # 0,228613, TMDX 0,372583 dans les deux bases, aux six décimales. Ce
        # n'est pas une coïncidence : un fixing unique divise le numérateur et
        # le dénominateur. Ils sont quand même servis séparément, parce que
        # l'égalité cesse dès que deux lignes ont des dates de clôture
        # différentes — un jour férié d'un seul côté suffit.
        portfolio_eur = covariance_block(
            eur_returns, eur_weights, tickers, quote_by_ticker
        )

        garch: dict[str, Any] = {}
        for row in rows:
            ticker = row["ticker"]
            if row["degraded_reason"] is not None:
                garch[ticker] = _null_garch(row["degraded_reason"], 0)
                continue
            series = [returns[ticker][d] for d in sorted(returns[ticker])]
            fitted = fit_garch(series)
            fitted["sessions_used"] = len(series)
            if fitted.get("degraded_reason") is not None:
                garch[ticker] = _null_garch(fitted["degraded_reason"], len(series))
            else:
                garch[ticker] = fitted

        return {
            "as_of": (as_of or cutoff).isoformat(),
            "computed_at": datetime.now(tz=timezone.utc)
            .isoformat(timespec="seconds")
            .replace("+00:00", "Z"),
            # DEUX DEVISES, DEUX RÔLES, et le payload doit dire lequel est
            # lequel. `base_currency` est la devise de MESURE du bloc
            # historique : les lignes y sont converties pour être combinables
            # en une covariance. `account_currency` est celle du PORTEUR, la
            # seule dans laquelle une volatilité lui est réellement vécue.
            # Servir la première sans nommer la seconde, c'est ce qui a fait
            # afficher 53,34 % sur une ligne en euros à un porteur en euros.
            "base_currency": "USD",
            "account_currency": ACCOUNT_CURRENCY,
            "shape_version": PORTFOLIO_SHAPE_VERSION,
            "params": {
                "lookback_period": LOOKBACK_PERIOD,
                "return_type": "simple",
                "scale": ARCH_SCALE,
                "annualization_factor": ANNUALIZATION_FACTOR,
                "min_sessions_garch": MIN_SESSIONS_GARCH,
                "min_sessions_portfolio": MIN_SESSIONS_PORTFOLIO,
                "horizon": "H+1",
                "weights_priced_at": "as_of_close",
                "dividend_adjustment": adjustment_rule_block(),
            },
            "fx": {
                "source": "ECB",
                "series": "EXR.D.USD.EUR.SP00.A",
                "pair": "EUR/USD",
                "fixing": "concertation 14:15 CET, publication ~16:00 CET",
                "approximation": (
                    "le fixing précède la clôture XETRA (17:30 CET) et la "
                    "clôture US (22:00 CET) : +0,64 point de volatilité "
                    "annualisée sur la ligne EUR contre un spot aligné US "
                    "(mesuré, etape0_fx.md)"
                ),
                "available": eurusd is not None,
            },
            # Provenance du change, mêmes noms et même format qu'en
            # `/portfolio/summary`, pour que les deux payloads se comparent
            # sans traduction. Le champ `fx.source` ci-dessus reste, il décrit
            # le bloc ; `fx_source` est le champ partagé entre les deux
            # endpoints.
            #
            # `fx_as_of` = le dernier fixing ECB **antérieur ou égal à
            # `as_of`**, et non le dernier fixing de la série chargée.
            #
            # La distinction n'est pas théorique, elle était fausse en prod.
            # La série ECB est chargée jusqu'à `cutoff`
            # (`last_closed_session_date()`), tandis que `as_of` est borné par
            # l'intersection des séries de PRIX — les deux se séparent dès
            # qu'une place a pris du retard. Mesuré le 20/08 : série jusqu'au
            # 20/08, `as_of` au 19/08, et le champ annonçait un fixing du
            # 20/08 pour un payload de séance 19/08. Pire, la ligne AIXA était
            # convertie au fixing du **18/08** (1,1576), sa propre date de
            # clôture : le champ nommait un taux qui n'avait servi à rien.
            #
            # Un payload ne peut pas dater sa conversion après sa propre
            # séance de référence. Même famille de règle que `as_of` lui-même,
            # qui refuse la bougie du jour tant qu'elle n'est pas close.
            #
            # Deux `null` distincts, tous deux légitimes : aucun taux chargé
            # (portefeuille 100 % USD, aucune conversion) et aucun fixing
            # antérieur à `as_of` (fenêtre trop courte). Jamais une date par
            # défaut, jamais le fixing suivant.
            "fx_source": FX_SOURCE_ECB,
            "fx_as_of": _last_fixing_on_or_before(eurusd, as_of or cutoff),
            # DEUX LIGNES, UN SOUS-JACENT : le fait est servi au premier
            # niveau parce qu'il ne concerne pas un bloc mais la COMPOSITION.
            # `{}` quand aucune ligne n'en partage — une absence mesurée, pas
            # un champ qui disparaît. Ce qu'il change à la lecture est dans
            # `risk_contribution.by_quote_ticker` : le risque n'est pas
            # faussé par le doublon, il est MASQUÉ par lui.
            "lines_sharing_a_quote_ticker": {
                quote: group
                for quote, group in _group_by_quote(tickers, quote_by_ticker).items()
                if len(group) > 1
            },
            "positions": rows,
            "portfolio": portfolio,
            "portfolio_eur": portfolio_eur,
            # LE GARCH RESTE EN USD, et c'est une DETTE assumée, pas un oubli.
            #
            # Il n'est pas « en devise de cotation » comme on pourrait le
            # croire : il lit `returns`, donc la série convertie en dollars.
            # Aucune garde technique ne s'y oppose — les huit fits mesurés en
            # Phase 0 (4 lignes × 2 bases) convergent et passent
            # `passes_parameter_guards`. Ce qui l'a écarté de cette PR, c'est
            # que le modèle CHANGE : RIO passe de α+β = 0,955 en dollars à
            # 0,979 en euros. Ce n'est plus le même régime de persistance
            # estimé, donc pas deux lectures d'un même modèle qu'on pourrait
            # servir côte à côte sans induire en erreur.
            "garch": garch,
            "garch_measured_in": "USD",
        }


async def _none() -> None:
    return None


async def _empty() -> dict[str, Any]:
    return {}


def _position_row(
    ticker: str, quote: str, currency: str, quantity: float, reason: str
) -> dict[str, Any]:
    """Ligne de position entièrement `null`, cause nommée."""
    return {
        "ticker": ticker,
        "quote_ticker": quote,
        "currency": currency,
        "quantity": quantity,
        "close_native": None,
        "close_usd": None,
        "market_value_usd": None,
        "priced_at": None,
        "sessions": None,
        "returns_used": None,
        "first_session": None,
        "last_session": None,
        "fx_sessions_dropped": None,
        "fx_dates_dropped": None,
        # Présents et `null`, jamais absents : un champ qui apparaît et
        # disparaît selon le cas force le consommateur à tester sa présence
        # avant sa valeur, et c'est là que naissent les `?? 0`.
        "volatility_annualized_pct": {"native": None, "eur": None},
        "volatility_sessions": {"native": None, "eur": None},
        "fx_sessions_dropped_eur": None,
        "fx_dates_dropped_eur": None,
        "weight_eur": None,
        "degraded_reason": reason,
    }


def _null_garch(reason: str, sessions_used: int) -> dict[str, Any]:
    """Bloc GARCH entièrement `null` pour un ticker. Aucun champ partiel."""
    return {
        "volatility": {"daily_pct": None, "annualized_pct": None},
        "omega": None,
        "alpha": None,
        "beta": None,
        "persistence": None,
        "mu": None,
        "variance_h1": None,
        "last_shock_squared": None,
        "last_variance": None,
        "unconditional_annualized_pct": None,
        "convergence_flag": None,
        "sessions_used": sessions_used,
        "degraded_reason": reason,
    }
