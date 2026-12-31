"""Logique de routing entre sources de données.

Détermine si un ticker est US ou international, et fournit la liste
ordonnée des sources à essayer pour chaque famille de données.
"""

from __future__ import annotations

from app.utils.symbol_guard import pour_journal
import logging
import re
import time
from dataclasses import dataclass
from typing import Any, Awaitable, Callable

from app.exceptions import (
    CIKWithoutXBRLFactsError,
    DataIncompleteError,
    HistoryTruncatedError,
    RateLimitError,
    SourceUnavailableError,
    TickerNotFoundError,
)

logger = logging.getLogger(__name__)

_US_TICKER_RE = re.compile(r"^[A-Z]{1,5}$")

# D19-1 — la porte SEC des actions de classe à tiret (`BRK-B`, `HEI-A`).
#
# Mesuré le 2026-11-17 (`docs/phase0/classes-tiret.md`) : la table
# `company_tickers` de la SEC porte 30 symboles de cette forme, Yahoo les sert
# 30 sur 30, et la règle `^[A-Z]{1,5}$` les tenait 30 sur 30 hors de toute
# donnée SEC — sept émetteurs entiers (Berkshire, Brown-Forman, Moog…) n'ont
# aucun autre symbole. Ni la lettre `P` ni le nom servi ne séparent une classe
# ordinaire d'une préférentielle (3 des 6 `-P` reconnues, `UHAL-B` prise à
# tort) : aucune lettre n'est exclue. La FORME ne fait qu'éviter une lecture de
# la table sur `AIXA.DE` ; c'est la présence du symbole EXACT dans la table qui
# ouvre. Les 505 formes à deux lettres ou plus (`BAC-PL`) n'ont pas été lues
# au MCP et restent dehors.
#
# La porte ne vaut que pour les familles qui ne lisent QUE le CIK.
# `is_us_ticker`, et donc `get_data_sources`, ne bougent pas : un nombre
# d'actions ou un BPA des companyfacts n'a pas de dimension de classe, et C4
# n'est pas mesuré côté SEC (`BRK-A`/`BRK-B` = 1 500 sur Yahoo).
_SEC_CLASS_TICKER_RE = re.compile(r"^[A-Z]{1,5}-[A-Z]$")

SEC_CIK_ONLY_FAMILIES = frozenset(
    {
        "filings",
        "filing_alerts",
        "ownership_filings",
        "governance",
        "comment_letters",
        "earnings_documents",
    }
)

# --- L'ORDRE DES CHAÎNES EST UNE MESURE, PAS UNE HABITUDE -------------------
#
# Mesure du 2026-09-18, en production, sur **sept symboles jamais consultés par
# l'application** (PG, ADBE, JNJ, XOM, CVX, WMT, LLY) : à cache froid par
# construction, donc la source annoncée est bien celle qui a RÉPONDU.
#
# | famille             | FMP a servi |
# |---------------------|-------------|
# | `profile`           | **0 / 7**   |
# | `quote`             | **0 / 7**   |
# | `ratios`            | **0 / 7**   |
# | `fundamentals`      | **0 / 7**   |
# | `ohlcv` (1day)      | **0 / 7**   |
# | `dividends_splits`  | **0 / 7**   |
# | `price_target`      | **0 / 7**   |
# | `earnings_surprises`| **0 / 7**   |
# | `analyst_estimates` | **2 / 7**   (ADBE, XOM)
#
# Les deux succès sur `analyst-estimates` sont ce qui rend la mesure lisible :
# **FMP est vivant**, la clé est valide et le quota n'est pas épuisé. Ce n'est
# donc pas une panne, c'est un plan qui n'ouvre qu'une liste fixe de couples
# (endpoint, symbole) — exactement le constat de `AUDIT_DATA.md` §1.0.
#
# Un balayage de sept titres sur huit familles a consommé **54 appels du budget
# de 250/jour pour zéro ligne servie**, et les reconsommait à chaque requête.
# C'est le chiffre qui a décidé DEUX choses, et il faut les lire ensemble :
#
# 1. **le cache négatif** (`FMPService._remember_refusal`) ramène le coût d'un
#    couple refusé de « un appel par requête » à « un appel toutes les 6 h » ;
# 2. **la position dans la chaîne**. Et c'est ici que le raisonnement compte :
#    une source DERNIÈRE n'est appelée que si tout ce qui précède a échoué,
#    donc son coût tombe à **zéro** tant que la tête répond. Reculer FMP est
#    donc strictement préférable à le SUPPRIMER : ça ne coûte rien pendant que
#    yfinance sert, et ça garde le chemin de retour ouvert le jour où le plan
#    change. On ne retire pas une source ; on cesse de la payer d'avance.
#
# **LA CONTRAINTE QUI DÉCIDE OÙ LE RECUL EST POSSIBLE, et elle n'est pas dans
# la mesure de couverture.** `try_sources` ne passe à la source suivante que
# sur une EXCEPTION ; un résultat vide est un succès. Reculer FMP derrière une
# tête qui rend `{}` ou `[]` au lieu de lever ne le recule donc pas : ça le
# SUPPRIME, définitivement et en silence, puisque la tête « réussit » toujours.
#
# Le recul n'est appliqué qu'aux familles dont la nouvelle tête SIGNALE
# l'absence en levant :
#
# | famille            | tête yfinance          | absence signalée ? | reculé |
# |--------------------|------------------------|--------------------|--------|
# | `quote`            | `get_quote_snapshot`   | `None` -> chaîne   | oui    |
# | `ohlcv`            | `get_history`          | `TickerNotFound`   | oui    |
# | `ratios`           | `get_quote_snapshot`   | `TickerNotFound`   | oui    |
# | `fundamentals`     | `.financials` -> `{}`  | **non**            | non    |
# | `dividends_splits` | `.dividends` -> `{}`   | **non**            | non    |
# | `price_target`     | normalizer -> `[]`     | **non**            | D158   |
#
# (`price_target` a reculé depuis pour un autre motif, le compte d'analystes :
# cf. son entrée ci-dessous.) Les deux autres gardent FMP en tête bien qu'il soit
# mesuré à 0/7 : c'est
# le **cache négatif** qui y paie l'addition, en ramenant le coût d'un couple
# refusé à un appel toutes les 6 h. Les faire reculer aurait demandé de changer
# la sémantique de trois fetchers de `app/routes/ticker.py` — un contrat servi
# (« 200 avec une liste vide quand personne ne couvre le titre ») contre une
# économie que le cache négatif fait déjà. On ne change pas un contrat pour
# gagner ce qu'on a déjà gagné ailleurs.
#
# `profile` est le quatrième cas où FMP reste en tête, pour une raison qui lui
# est propre : c'est la seule famille où le payload FMP est **normalisé**
# (36 clés) quand le repli sert `.info` **brut** (~170 clés,
# `AUDIT_DATA.md` §1.1). Et la mesure du 2026-09-14 (« seul `/stable/profile`
# répond partout ») contredit frontalement celle du 18 : deux mesures
# contradictoires ne justifient pas de fermer la porte, elles justifient de ne
# plus payer pour la garder ouverte.
_US_ROUTING: dict[str, list[str]] = {
    # FMP EN TÊTE — cf. le bloc ci-dessus, seule exception assumée.
    "profile": ["fmp", "yfinance"],
    # FMP 0/7 à froid — et quand il répond, il répond MAL : mesuré le
    # 2026-09-18, `/ohlcv?period=1y` sur AAPL sort de FMP à **206 Ko** contre
    # **48 Ko** par yfinance, parce que la voie FMP ignore `period` et rend
    # l'historique entier (`AUDIT_DATA.md` §4.2). 4,3× le payload pour la même
    # question : la tête de chaîne ne peut pas être celle-là.
    "ohlcv": ["yfinance", "fmp", "twelvedata"],
    # FMP 0/7 à froid, et 0 % sur les trois états financiers depuis le
    # 2026-09-14 (`phase0_fmp_eog_rio.md` §5, AAPL compris). **Non reculé** :
    # `_yf_composite` rend `{"income": {}, ...}` sans lever quand yfinance est
    # muet, donc reculer FMP le supprimerait. Le cache négatif paie à sa place.
    "fundamentals": ["fmp", "yfinance"],
    "fundamentals_long": ["edgar", "fmp"],
    # Scores de qualité : EDGAR seul. Le repli FMP de `fundamentals_long` sert
    # un compte de résultat à une autre forme, que les scores ne lisent pas.
    "quality": ["edgar"],
    # Trimestres 10-Q (R2-2) : les mêmes companyfacts, les seuls 10-Q. EDGAR
    # seul : le témoin se lit À CÔTÉ des trimestres Yahoo de `fundamentals`,
    # jamais à leur place, donc pas de repli qui servirait Yahoo sous son nom.
    "fundamentals_quarters_10q": ["edgar"],
    # Fondamentaux tels que connus à une date (R121-1) : EDGAR seul, la date
    # de dépôt de chaque fait n'existe que dans les companyfacts.
    "fundamentals_as_of": ["edgar"],
    # FMP 0/7 à froid, et `/stable/ratios` « ne répond plus pour aucun titre,
    # AAPL compris » depuis le 2026-09-14. Reculé, pas retiré.
    "ratios": ["yfinance", "fmp"],
    # `analyst_estimates` : FMP, puis yfinance — et ce yfinance-là n'est PAS
    # celui qui a été retiré. L'ancien repli servait `.recommendations`, un
    # COMPTAGE D'AVIS, sous une famille qui promet des PRÉVISIONS DE CHIFFRES ;
    # le comptage vit désormais dans `recommendations`. Le repli actuel sert
    # `earnings_estimate` + `revenue_estimate` : la MÊME donnée que FMP
    # (fourchettes d'EPS et de CA par exercice), traduite vers la forme FMP
    # par `normalize.yfinance_estimates_to_fmp`. Mesuré le 2026-09-16 : FMP
    # refuse les quatre lignes du portefeuille, yfinance les sert toutes.
    #
    # **FMP RESTE EN TÊTE ICI, et c'est la seule famille que la mesure du
    # 2026-09-18 défend vraiment** : 2 succès sur 7 symboles froids (ADBE,
    # XOM), contre 0/7 partout ailleurs. Quand FMP répond, il sert **10
    # exercices** là où le repli yfinance en sert **2**, EBITDA et résultat net
    # compris. Une source deux fois sur sept mais cinq fois plus profonde vaut
    # sa place en tête — et le cache négatif paie les cinq refus au prix d'un
    # appel toutes les 6 h.
    "analyst_estimates": ["fmp", "yfinance"],
    # `recommendations` : yfinance PRIMAIRE, et l'ordre vient d'une mesure.
    # yfinance couvre AAPL, EOG et RIO avec ses 4 périodes natives ; FMP
    # `grades-consensus` ne couvre qu'AAPL (EOG et RIO rendent []) et n'a
    # qu'une seule période. La source la plus riche et la mieux couverte passe
    # devant — c'est l'inverse de l'ordre habituel, et c'est mesuré.
    "recommendations": ["yfinance", "fmp"],
    "insiders": ["edgar", "fmp", "yfinance"],
    # FMP 0/7 à froid. **Non reculé** : `_yf_ds` rend
    # `{"dividends": {}, "splits": {}}` sans lever sur un titre qui n'en verse
    # pas, donc la tête yfinance « réussirait » toujours. Le cache négatif paie
    # à sa place — et il referme au passage une moitié du piège nommé dans
    # `AUDIT_DATA.md` §4.2 : « pas de split » reste indiscernable d'« appel
    # échoué » DANS LA RÉPONSE, mais les deux ne coûtent plus qu'un appel par
    # heure au lieu d'un par requête (TTL `fmp_empty`, le plus court des trois,
    # précisément parce qu'un split s'annonce du jour au lendemain).
    "dividends_splits": ["fmp", "yfinance"],
    "earnings_calendar": ["fmp", "yfinance"],
    "filings": ["edgar"],
    # Alertes de dépôt : EDGAR seul, et il n'y a pas de repli possible. Elles
    # se lisent dans l'index `submissions` de la SEC ; aucune autre source ne
    # publie la colonne `items` d'un 8-K.
    "filing_alerts": ["edgar"],
    # Lettres de commentaires (R39-1) : les lignes `UPLOAD`/`CORRESP` du même
    # index `submissions`. EDGAR seul, aucune autre source ne les publie.
    "comment_letters": ["edgar"],
    # Documents de résultats (13-2b) : le même index, puis le 8-K et le
    # rapport lus par edgartools. EDGAR seul : aucune autre source ne sert le
    # texte d'un dépôt.
    "earnings_documents": ["edgar"],
    "ownership_filings": ["edgar"],
    "governance": ["edgar"],
    # yfinance EN TÊTE (D158, `docs/phase0/objectif-comptes.md`) : FMP ne publie
    # pas le nombre d'analystes derrière l'objectif ; yfinance le publie avec les
    # montants, sur les 12 titres que FMP servait, moyennes à 9,4 % au plus.
    # Un vide de yfinance ne lève pas : la route redemande alors FMP elle-même.
    "price_target": ["yfinance", "fmp"],
    # Agrégat glissant (TTM) : yfinance SEUL, et dans les DEUX univers.
    #
    # Ce n'est pas un oubli de la SEC : les companyfacts XBRL ne contiennent
    # aucun agrégat glissant. Le TTM n'existe que parce que Yahoo le calcule, et
    # la case s'appelait « TTM hors US » par habitude, pas par mesure — le
    # contrôle américain répond 7 sur 7 et sa fenêtre est prouvée. Refuser un
    # ticker US ici serait une restriction inventée.
    #
    # `fmp` est absent faute de mesure : aucune des campagnes de Phase 0 n'a
    # relevé un endpoint TTM chez lui, et un repli non mesuré est un repli qui
    # mentira le jour où il répondra. `docs/ttm-non-us.md` tient l'arbitrage.
    "fundamentals_ttm": ["yfinance"],
}

# Hors US, FMP n'a jamais rien servi et n'apparaît nulle part. TwelveData y
# entre sur les deux familles de prix — et **seulement là** : c'est la première
# redondance réelle sur les prix d'une cotation non US, où yfinance était
# jusqu'ici source unique ET sans recours.
#
# Limite connue, nommée plutôt que masquée : TwelveData n'emploie pas les
# suffixes Yahoo. `AIXA.DE` s'y écrit `AIXA` avec `exchange=XETR`, et la clé
# `demo` refuse ce couple (401, mesuré le 2026-09-18) — donc le repli est câblé
# mais sa COUVERTURE hors US n'est pas mesurée. Il rendra `None` sur une
# cotation dont TwelveData ne reconnaît pas le symbole, ce qui est le
# comportement d'avant, pas une régression. Un mapping suffixe -> `exchange`
# est un chantier séparé, et il demande une mesure avant d'être écrit.
_INTL_ROUTING: dict[str, list[str]] = {
    "profile": ["yfinance"],
    "ohlcv": ["yfinance", "twelvedata"],
    "fundamentals": ["yfinance"],
    # SORTIES DE LA GATE US LE 2026-09-18, SUR MESURE.
    #
    # Ces deux familles étaient vides parce que leur seule source était la SEC.
    # Mesuré sur 31 cotations locales (Europe, Royaume-Uni, Japon, Canada,
    # Asie, Afrique du Sud, Brésil) : yfinance sert les TROIS états annuels sur
    # 31/31, la devise de publication sur 31/31, et 4 à 5 exercices — assez
    # pour les 37 concepts de `/fundamentals/long` et pour huit des neuf
    # familles de scores de `/quality`.
    #
    # Ce qui ne sort PAS de la gate avec elles, et la raison n'est pas la même
    # partout : `filings`, `filings/search`, `filing_alerts`, `ownership_filings`
    # et `governance` LISENT la SEC (index `submissions`, `efts`, DEF 14A) —
    # aucune source de repli n'existe ; `holders` lit les jeux 13F, qui ne
    # listent que des positions déclarées aux États-Unis ; `insiders` lit les
    # Form 4, dont les émetteurs privés étrangers sont EXEMPTÉS (mesuré : 7 des
    # 15 lignes américaines du panel rendent 200 avec une liste vide).
    # `docs/non-us-coverage.md` tient le tableau, famille par famille.
    "fundamentals_long": ["yfinance"],
    "quality": ["yfinance"],
    "fundamentals_quarters_10q": [],
    "fundamentals_as_of": [],
    "ratios": ["yfinance"],
    # yfinance seul hors US. Ce commentaire disait « yfinance n'en publie tout
    # simplement pas » : c'était vrai de l'accesseur alors branché
    # (`.recommendations`), faux de la source. Mesuré le 2026-09-16 : AIXA.DE
    # sert `0y`/`+1y` à 15 analystes sur l'EPS, RIO.L à 19. FMP ne publie rien
    # hors US, d'où son absence ici.
    "analyst_estimates": ["yfinance"],
    "recommendations": ["yfinance"],
    "insiders": [],
    "dividends_splits": ["yfinance"],
    "earnings_calendar": ["yfinance"],
    "filings": [],
    "filing_alerts": [],
    "comment_letters": [],
    "earnings_documents": [],
    "ownership_filings": [],
    "governance": [],
    "price_target": ["yfinance"],
    # Agrégat glissant (TTM) : yfinance SEUL, et dans les DEUX univers.
    #
    # Ce n'est pas un oubli de la SEC : les companyfacts XBRL ne contiennent
    # aucun agrégat glissant. Le TTM n'existe que parce que Yahoo le calcule, et
    # la case s'appelait « TTM hors US » par habitude, pas par mesure — le
    # contrôle américain répond 7 sur 7 et sa fenêtre est prouvée. Refuser un
    # ticker US ici serait une restriction inventée.
    #
    # `fmp` est absent faute de mesure : aucune des campagnes de Phase 0 n'a
    # relevé un endpoint TTM chez lui, et un repli non mesuré est un repli qui
    # mentira le jour où il répondra. `docs/ttm-non-us.md` tient l'arbitrage.
    "fundamentals_ttm": ["yfinance"],
}


def is_us_ticker(symbol: str) -> bool:
    """True si le symbole est un ticker US classique (1 à 5 lettres majuscules).

    Les tickers contenant un point (ex: AIXA.DE, BRK.B) sont considérés
    non-US dans cette version du MVP.
    """
    if not symbol:
        return False
    return bool(_US_TICKER_RE.match(symbol.upper()))


def is_sec_class_ticker(symbol: str) -> bool:
    """True si le symbole a la forme d'une classe à tiret (`BRK-B`).

    La forme seule n'ouvre rien : elle autorise à CONSULTER la table SEC. Voir
    `_SEC_CLASS_TICKER_RE`.
    """
    if not symbol:
        return False
    return bool(_SEC_CLASS_TICKER_RE.match(symbol.upper()))


def may_have_sec_cik(symbol: str) -> bool:
    """Symbole dont la table SEC mérite d'être consultée par une famille qui
    ne lit que le CIK : ticker US classique ou classe à tiret."""
    return is_us_ticker(symbol) or is_sec_class_ticker(symbol)


def sec_cik_plan(data_family: str) -> list[str]:
    """Plan d'une famille qui ne lit que le CIK, pour une classe à tiret
    présente dans la table : celui d'un ticker US, rien d'autre."""
    if data_family not in SEC_CIK_ONLY_FAMILIES:
        raise ValueError(f"{data_family} ne lit pas que le CIK")
    return list(_US_ROUTING[data_family])


def get_data_sources(symbol: str) -> dict[str, list[str]]:
    """Retourne le plan de routing par famille de données pour ce ticker."""
    if is_us_ticker(symbol):
        return {k: list(v) for k, v in _US_ROUTING.items()}
    return {k: list(v) for k, v in _INTL_ROUTING.items()}


FetchFunc = Callable[[str], Awaitable[Any]] | None


async def try_sources(
    symbol: str,
    data_family: str,
    fetch_funcs: dict[str, FetchFunc],
    plan: list[str] | None = None,
) -> dict[str, Any]:
    """Essaie les sources dans l'ordre du routing pour cette famille.

    Retourne {"source", "data", "symbol", "family"} dès qu'une source répond.
    Lève TickerNotFoundError si au moins une source l'a remonté et que
    toutes ont échoué. Lève SourceUnavailableError sinon.

    `plan` remplace celui de `get_data_sources` : seule la porte SEC des
    classes à tiret s'en sert (`sec_cik_plan`).
    """
    # D248 : ce qui part au JOURNAL, jamais ce qui part aux sources. Un
    # saut de ligne dans le symbole permettait d'y forger une ligne entière
    # (F60 et ses neuf variantes). La garde ne refuse rien — un journal qui
    # lève sur une entrée hostile perd la trace de ce qu'il devait écrire.
    symbole_journal = pour_journal(symbol)
    if plan is None:
        plan = get_data_sources(symbol).get(data_family, [])
    if not plan:
        raise SourceUnavailableError(
            "none", f"Aucune source disponible pour {data_family} sur ce ticker"
        )

    saw_not_found = False
    # D309 : un refus qui sait POURQUOI (le CIK de la table n'a aucun fait)
    # survit au repli muet des sources suivantes.
    labelled: CIKWithoutXBRLFactsError | None = None
    errors: list[str] = []

    for source in plan:
        func = fetch_funcs.get(source)
        if func is None:
            logger.info("Source %s non câblée pour %s/%s", source, symbole_journal, data_family)
            continue
        try:
            result = await func(symbol)
            return {
                "source": source,
                "data": result,
                "symbol": symbol,
                "family": data_family,
            }
        except HistoryTruncatedError:
            # D134 : pas de repli. L'échelle des autres sources le jour d'une
            # division (cours divisé, passé qui ne l'est pas) n'est pas mesurée.
            raise
        except TickerNotFoundError as e:
            logger.info("%s : ticker %s introuvable", source, symbole_journal)
            saw_not_found = True
            if labelled is None and isinstance(e, CIKWithoutXBRLFactsError):
                labelled = e
            errors.append(f"{source}: ticker introuvable")
            continue
        except RateLimitError as e:
            logger.info("%s : rate limit (%s)", source, e)
            errors.append(f"{source}: rate limit")
            continue
        except SourceUnavailableError as e:
            logger.warning(
                "%s indisponible : %s", source, e.reason, exc_info=True
            )
            errors.append(f"{source}: {e.reason}")
            continue
        except DataIncompleteError:
            logger.info("%s : données incomplètes pour %s", source, symbole_journal)
            errors.append(f"{source}: données incomplètes")
            continue

    if labelled is not None:
        raise labelled
    if saw_not_found:
        raise TickerNotFoundError()
    raise SourceUnavailableError(
        "all", " | ".join(errors) if errors else "Toutes les sources ont échoué"
    )


ChainSource = tuple[str, Callable[[], Awaitable[Any]]]


@dataclass(frozen=True)
class EmptyAnswer:
    """Une source JOINTE qui n'a rien à servir : la chaîne essaie la suivante,
    et ne rend cette réponse que si aucune ne fait mieux.

    D87 : rendre `None` perdait la réponse, et « aucune date annoncée » sortait
    en `source_unavailable` (2 scénarios sur 7, `docs/phase0/calendrier-reponse-vide.md`).
    """

    data: Any


async def try_sources_chain(
    sources: list[ChainSource], symbol: str | None = None
) -> tuple[str, Any]:
    """Essaie une liste ORDONNÉE de sources, retourne (nom, data) au 1er succès.

    Chaque source est un tuple (nom, callable async sans argument). Un succès =
    résultat non None. Si une source lève ou renvoie None, on passe à la suivante.
    Si toutes échouent, retourne ("none", None) — jamais d'exception remontée —
    sauf si une source a rendu `EmptyAnswer` : la première l'emporte alors.
    Chaque tentative est loggée en INFO (source, timing ms, succès/échec).
    """
    # D248 : ce qui part au JOURNAL, jamais ce qui part aux sources. Un
    # saut de ligne dans le symbole permettait d'y forger une ligne entière
    # (F60 et ses neuf variantes). La garde ne refuse rien — un journal qui
    # lève sur une entrée hostile perd la trace de ce qu'il devait écrire.
    symbole_journal = pour_journal(symbol)
    answered_empty: tuple[str, Any] | None = None
    for name, fetch in sources:
        started = time.monotonic()
        try:
            result = await fetch()
        except (TickerNotFoundError, RateLimitError, SourceUnavailableError, DataIncompleteError) as e:
            elapsed = (time.monotonic() - started) * 1000
            logger.info(
                "routing %s/%s échec en %.0fms : %s", name, symbole_journal, elapsed, e
            )
            continue
        except Exception as e:  # noqa: BLE001
            elapsed = (time.monotonic() - started) * 1000
            logger.warning(
                "routing %s/%s erreur inattendue en %.0fms : %s",
                name,
                symbole_journal,
                elapsed,
                e,
            )
            continue

        elapsed = (time.monotonic() - started) * 1000
        if isinstance(result, EmptyAnswer):
            answered_empty = answered_empty or (name, result.data)
        elif result is not None:
            logger.info(
                "routing %s/%s succès en %.0fms", name, symbole_journal, elapsed
            )
            return name, result
        logger.info(
            "routing %s/%s vide en %.0fms, fallback", name, symbole_journal, elapsed
        )

    if answered_empty is not None:
        return answered_empty
    logger.info("routing %s : toutes les sources ont échoué", symbole_journal)
    return "none", None
