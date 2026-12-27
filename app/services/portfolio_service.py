"""Valorisation live des positions + agrégation en EUR.

S'appuie sur portfolio_engine (calcul natif) puis enrichit chaque position
ouverte avec le prix actuel et la conversion EUR. L'effet devise est isolé
et décomposé, jamais mélangé à la performance d'actif.

Réutilise les services ticker existants en lecture seule (yfinance pour les
prix live, robuste au rate limit FMP). Ne modifie aucun endpoint ticker.
"""

from __future__ import annotations

import asyncio
import logging
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Any, Mapping

import exchange_calendars as xcals
import pandas as pd
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import CACHE_TTL
from app.db.models import Transaction, Universe
from app.exceptions import NotAFundError, TickerNotFoundError
from app.models.universe import SECTOR_TAXONOMY, clean_sector
from app.services import benchmark_composition as BC
from app.services import currency_compare
from app.services.dividend_reconciliation import (
    DETACHMENT_STATUS_VALUES,
    DIVIDENDS_STATUS_VALUES,
    PAYMENT_WINDOW_DAYS,
    STATUS_NONE_DETACHED,
    STATUS_UNKNOWN,
    parse_dividends,
    reconcile_ticker,
)
from app.services.ecb import EcbClient
from app.services.fx import FX_SOURCE_YFINANCE, FXService
from app.config_portfolio import PORTFOLIO_BENCHMARK
from app.services.portfolio_cash import compute_cash
from app.services.portfolio_benchmark import (
    BENCHMARK_SHAPE_VERSION,
    LAST_PRICE_FROM_QUOTE,
    LAST_PRICE_FROM_SESSION_QUOTE,
    compare as compare_to_benchmark,
)
from app.services.portfolio_history import (
    CALENDAR_RULE,
    FX_RULE,
    HISTORY_SHAPE_VERSION,
    MAX_CARRY_FORWARD_DAYS,
    PRICE_SERIES,
    REASON_NO_PRICE_SERIES,
    STALE_PRICE_POLICY,
    build_history,
    parse_closes,
    period_covering,
)
from app.services.portfolio_engine import (
    SECURITY_TYPES,
    SplitMap,
    _as_date,
    compute_all_lines_result,
    compute_fee_summary,
    compute_positions,
    parse_splits,
    portfolio_cash_flows,
    split_scale_known,
    typed_portfolio_cash_flows,
)
from app.services.active_contribution import (
    REASON_NO_BENCHMARK as REASON_CONTRIBUTION_NO_BENCHMARK,
    build_active_contribution,
    contribution_unavailable,
)
from app.services.performance_bridge import bridge_unavailable, build_bridge
from app.services.portfolio_performance import build_performance, settled_session
from app.services.risk import last_closed_session_date, load_quote_metadata, missed_sessions
from app.services.xirr import (
    REASON_NO_CASH_FLOW,
    REASON_NO_VALUATION,
    build_payload as build_xirr_payload,
)
from app.services.ticker_mapping import resolve_quote_ticker
from app.services.yfinance_service import YFinanceService

logger = logging.getLogger(__name__)

# Forme du payload `/summary`. Le payload n'est pas caché tel quel — seuls les
# prix le sont, ligne par ligne — mais il porte sa version comme `/risk` porte
# la sienne : deux endpoints qui valorisent le même portefeuille doivent se
# lire côte à côte. « v2 » ouvre le compte ; la forme sans `pricing` ni
# `price_priced_at` qui la précède est le v1 implicite.
# v3 : `split_adjusted` par ligne (ouvertes et clôturées).
#
# Bump DOCUMENTAIRE, et il faut le dire pour que personne ne croie qu'il
# protège quelque chose : cette version n'entre dans AUCUNE clé de cache et le
# payload est reconstruit à chaque appel. Elle existe pour que deux payloads de
# formes différentes ne portent pas le même numéro.
#
# `PORTFOLIO_SHAPE_VERSION` (`/risk`), lui, n'est PAS bumpé par ce chantier
# alors que ses quantités changent — et ce n'est pas un oubli. Sa clé embarque
# `positions_fingerprint`, qui hache `(ticker, devise, quantity_held)` : une
# quantité remise dans la base post-split produit mécaniquement une clé neuve,
# donc un recalcul, sur les seules lignes concernées. L'invalidation est portée
# par la clé, pas par la version.
# v4 : `total_pnl_eur`, `total_pnl_pct_eur` et `weight` par ligne ouverte,
# `totals.unpriced_lines`. Ce que le front recalculait avec des `?? 0`, plus le
# poids qu'il aurait dû aller chercher dans `/risk` — c'est-à-dire dans une
# autre valorisation.
# v5 : frais par ligne et en total, exposition par devise, concentration. Trois
# agrégats additifs sur des colonnes déjà stockées — aucun appel réseau de plus.
# v6 : bloc `xirr` dans `totals`. Rendement pondéré par la durée d'exposition,
# à côté de `total_pnl_pct` qui ne l'est pas — les deux restent, et chacun dit
# ce qu'il mesure.
# v7 : `dividends_native` peut valoir `null`, accompagné de `dividends_status`
# et de `dividends_reconciliation`. C'est un changement de CONTRAT sur un champ
# existant, pas seulement un ajout : un consommateur qui faisait
# `dividends_native > 0` doit désormais tester la présence.
# v8 : `cash_eur` (toujours `null` à ce stade), `cash_unavailable_reason` et
# `cash_diagnostics`. Le champ existe pour que le front cesse de croire qu'il
# n'y a rien à dire, et le diagnostic pour que l'écart soit chiffré.
# v9 : `xirr_amounts_reconstructed` RETIRÉ — il valait toujours le nombre
# d'ordres, la reconstruction étant systématique par politique. Et
# `xirr_valuation_date` change de RÈGLE sans changer de type : c'est désormais
# la date des prix servis, plus celle du calendrier. Changement de contrat, pas
# simple ajout — d'où le bump. Voir §8 de `bloc_c_corrections.md`.
# v10 : `cash_eur` passe de TOUJOURS `null` à une valeur servie, et c'est le
# changement de contrat le plus net depuis le v7 — symétrique de lui, même :
# un consommateur qui testait `cash_eur === null` pour afficher « non
# représentable » doit désormais tester `cash_unavailable_reason`. Disparaissent
# avec lui `cash_diagnostics.unrepresentable_movements` et la raison
# `unrepresentable_movements` ; apparaissent `withdrawals_eur`,
# `withdrawals_count` et `spot_usd_to_eur`. Et rappel, puisque le bump invite à
# le croire : cette version n'entre dans AUCUNE clé de cache, le payload est
# reconstruit à chaque appel, le bump est DOCUMENTAIRE. Ce qui protège le front
# ici n'est pas un numéro, c'est que le champ `cash_unavailable_reason` ait
# toujours existé à côté du solde.
# v11 : bloc `sector_exposure` dans `totals`, à côté de `currency_exposure` et
# de `concentration`. Ajout PUR — aucun champ existant ne change de type ni de
# règle — mais la forme du payload change, et deux formes différentes ne
# portent pas le même numéro. Bump documentaire, comme les précédents : ce
# numéro n'entre dans aucune clé de cache.
# v12 : `concentration.by_isin`, la même concentration comptée par titre et non
# par ligne. Ajout pur : `hhi`, `lines` et `effective_lines` ne changent ni de
# type ni de règle. Bump documentaire, comme les précédents.
# v13 : `cash_diagnostics` porte les deux jambes de change (D65-2a) —
# `fx_conversions_out_eur`/`_in_eur` et leurs `_count`. Ajout pur : les poches,
# `cash_eur` et `computed_eur` gardent leur règle et leur valeur tant qu'aucune
# ligne n'est requalifiée, et la gardent APRÈS (mesuré au millième sur la paire
# du 3 mars, `docs/phase0/type-change.md` §3). Bump documentaire.
# v14 : `dividends_status` gagne `pending_detachment` (D84), où `dividends_native`
# et le total de la ligne valent `null` au lieu de 0.0. Changement de contrat,
# bump documentaire comme les précédents.
# v15 : bloc `totals.all_lines`, le résultat lignes vendues comprises (D131), et
# `fees_pct_of_total_pnl` change de DÉNOMINATEUR : il divisait les frais de toutes
# les lignes par le résultat des seules ouvertes. Changement de contrat.
# v16 : `realized_pnl_eur` change de RÈGLE (D132) : chaque opération à son propre
# change, plus celui de la lecture. Les lignes ouvertes gagnent `realized_pnl_*`
# (vente partielle, ligne soldée puis rachetée) et le total les compte.
# v17 : `valuation_unavailable_reason` par ligne ouverte (D137). Plan de divisions
# non lu : la valeur et le résultat des ventes sortent `null`, `split_adjusted`
# aussi. Ils étaient servis à l'échelle de l'ordre, faux du rapport de la division.
# v18 : `totals.total_pnl_eur` et `total_pnl_pct` sortent `null` quand une ligne
# ouverte n'est pas valorisée (D141), avec `total_pnl_unavailable_reason`. Ils
# servaient le résultat des seules lignes valorisées divisé par le coût de toutes.
# v19 : quatrième raison de `valuation_unavailable_reason`, `split_scale_unknown`
# (D140) : autour d'une division, rien ne prouve que le cours soit à l'échelle de la
# quantité. La ligne sortait fausse du rapport de la division.
# v20 : `dividends_eur` change de RÈGLE (D266). Il convertissait les dividendes
# de la ligne au taux d'achat MOYEN PONDÉRÉ — le taux d'une autre opération, à
# une autre date. Chacun est désormais pris au change de SON jour de paiement,
# comme le faisaient déjà les flux du XIRR, `all_lines` et le pont de
# performance. Mesuré sur le portefeuille réel : -1,58 % sur RIO, +1,71 % sur
# EOG. Changement de contrat, bump documentaire.
SUMMARY_SHAPE_VERSION = "v21"

REASON_SPLIT_PLAN = "split_plan_unavailable"
REASON_SPLIT_SCALE = "split_scale_unknown"
REASON_PRICE = "price_unavailable"
REASON_FX = "fx_unavailable"
#: D271 — la devise de la POSITION (celle de ses ordres) ne correspond pas à
#: celle de la COTATION, d'où vient le prix. `qty × price` serait alors un
#: montant dans la devise de la place, servi sous l'étiquette de l'ordre.
#:
#: Latent sur le portefeuille d'aujourd'hui, vérifié le 2026-12-25 : les six
#: lignes de titres portent une seule devise chacune, cohérente avec leur
#: cotation (RIO et EOG en USD sur NYSE, AIXA en EUR sur XETRA). Il devient
#: atteignable dès qu'une ligne cotée ailleurs est achetée dans une devise que
#: le courtier convertit — et `TRANSACTION_CURRENCIES` n'accepte justement que
#: EUR et USD, donc TOUTE cotation hors de ces deux-là produirait l'écart.
REASON_CURRENCY = "quote_currency_differs_from_position_currency"
#: D271 — deux devises d'ordre sur la même ligne : les totaux NATIFS du moteur
#: sortent `null`, donc il n'y a pas de coût de base dans une unité connue à
#: comparer à la valeur de marché. Les totaux en EUROS restent justes.
REASON_CURRENCY_MIXED = "order_currencies_mixed"

# Ordre délibéré : `regularMarketPrice` d'abord, car c'est LUI que date
# `regularMarketTime`. `currentPrice` (module financialData) porte la même
# valeur sans horodatage propre — le préférer nous ferait servir un prix qu'on
# ne saurait pas dater, et un prix non datable est exactement ce qui a produit
# le bug de fraîcheur.
_LIVE_PRICE_KEYS = ("regularMarketPrice", "currentPrice")

# Repli : la clôture de la veille. Servie faute de mieux, jamais datée par
# `regularMarketTime` — qui horodate la séance en cours, pas la précédente.
# `price_source` la nomme dans le payload : mieux vaut un `priced_at: null`
# explicite qu'un horodatage qui désigne le mauvais jour.
_FALLBACK_PRICE_KEYS = ("regularMarketPreviousClose", "previousClose")

_PRICE_KEYS = _LIVE_PRICE_KEYS + _FALLBACK_PRICE_KEYS


# Ce que `/summary` valorise, écrit dans le payload plutôt que dans le dépôt.
# `/portfolio/risk` porte le bloc symétrique (`params.weights_priced_at:
# "as_of_close"`) : un lecteur qui voit deux prix pour une même ligne trouve
# dans les deux payloads de quoi savoir lequel est lequel, sans ouvrir le code.
_PRICING: dict[str, Any] = {
    "mode": "live",
    "source": "yfinance",
    "cache_ttl_seconds": CACHE_TTL["quote"],
    "priced_at_field": "price_priced_at",
    "note": (
        "Prix de marché à l'instant de l'appel (60 s de cache), horodaté ligne "
        "par ligne par `price_priced_at`. /portfolio/risk valorise les mêmes "
        "lignes à la clôture `as_of` : pendant une séance les deux endpoints "
        "servent deux prix différents pour la même ligne, et c'est attendu — "
        "l'un mesure maintenant, l'autre une séance close et reproductible."
    ),
}


async def load_split_map(
    yfinance: YFinanceService,
    tickers: Iterable[str],
    failed: set[str],
) -> SplitMap:
    """Plan de splits par ticker PORTEFEUILLE, pour `compute_positions`.

    Partagé par `/portfolio/summary` et par la route `/portfolio/risk` : les
    deux multiplient des quantités saisies par un prix rétro-ajusté, donc les
    deux ont besoin du même plan. Le dupliquer les ferait diverger le jour où
    l'un des deux corrige un cas.

    **Les splits sont lus sur le symbole de COTATION** (`AIXA` -> `AIXA.DE`) :
    c'est la série de ce symbole qui est rétro-ajustée, donc c'est son
    calendrier de splits qui fait foi. La clé rendue reste le ticker
    portefeuille, celui que porte `transactions`.

    Ne lève jamais : une exception emporterait toute la page. `failed` reçoit les
    tickers dont le plan n'a PAS été lu. Un ticker absent de la carte et de
    `failed` n'a pas divisé ; un ticker de `failed` ne doit pas être valorisé,
    son facteur est inconnu et non 1,0 (D137 : 1 294 $ servis pour 12 942 $).
    """
    ordered = sorted(set(tickers))
    if not ordered:
        return {}

    # `return_exceptions=True` ne couvre PAS tout : il attrape ce que lèvent les
    # coroutines, pas ce que lève leur CONSTRUCTION. `get_splits` est résolu et
    # appelé au dépliage du générateur, donc avant `gather` — un service qui
    # n'expose pas la méthode remonte un `AttributeError` nu, hors de portée.
    # Constaté en écrivant les tests, sur une doublure incomplète. En prod le
    # service est toujours un `YFinanceService`, mais une promesse de « ne lève
    # jamais » qui dépend du type de l'appelant n'est pas une promesse.
    try:
        raw = await asyncio.gather(
            *(yfinance.get_splits(resolve_quote_ticker(t)) for t in ordered),
            return_exceptions=True,
        )
    except Exception as e:  # noqa: BLE001
        logger.warning(
            "Plan de splits inaccessible (%s) — lignes non valorisées",
            e,
        )
        failed.update(ordered)
        return {}

    plan: SplitMap = {}
    for ticker, result in zip(ordered, raw):
        if isinstance(result, BaseException):
            failed.add(ticker)
            logger.warning(
                "Splits indisponibles pour %s : %s — ligne non valorisée",
                ticker,
                result,
            )
            continue
        events = parse_splits(result)
        if events:
            plan[ticker] = events
    return plan


async def load_positions(
    yfinance: YFinanceService, transactions: Sequence[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Lignes ouvertes à l'échelle du cours, pour `/risk`, `/stress` et la projection.

    Une ligne dont le plan n'a pas été lu porte `split_plan_unavailable` : ces
    services la traitent comme une ligne sans série, jamais à un poids faux.
    """
    failed: set[str] = set()
    splits = await load_split_map(
        yfinance,
        (
            tx["ticker"]
            for tx in transactions
            if str(tx.get("transaction_type", "")).upper() in SECURITY_TYPES
        ),
        failed,
    )
    positions = compute_positions(list(transactions), splits=splits)["open_positions"]
    return [
        {**p, "split_plan_unavailable": True} if p["ticker"] in failed else p for p in positions
    ]


def _devise_cotee(info: Mapping[str, Any] | None) -> str | None:
    """La devise de cotation d'un `.info`, ou `None`. JAMAIS la chaîne vide.

    Et JAMAIS `.upper()` : `GBp` et `GBP` ne diffèrent que par une minuscule,
    et c'est tout ce qui sépare un penny d'une livre (D273).
    """
    brute = (info or {}).get("currency")
    if brute is None:
        return None
    texte = str(brute).strip()
    return texte or None


async def load_quote_currencies(
    yfinance: YFinanceService, tickers: Iterable[str]
) -> dict[str, str | None]:
    """D273 — la devise de COTATION par ticker PORTEFEUILLE.

    Le rapprochement des dividendes divise un brut dû, calculé depuis un montant
    par action dans la devise de COTATION, par un reçu saisi dans la devise de
    l'ORDRE. Le quotient n'est sans unité que si les deux coïncident, et rien ne
    le vérifiait : une ligne cotée en pence avec des ordres en livres aurait
    servi un rapport faux d'un facteur exactement 100, donc plausible.

    `get_info` et non un appel neuf : c'est la MÊME lecture que
    `committee_pass`, sous le TTL `profile` de 7 jours. La devise d'une cotation
    ne change pas d'une semaine à l'autre — et quand elle change, c'est que la
    place a changé, donc le reste de la ligne a changé aussi.

    Même contrat que `load_dividend_map` : chaque ticker demandé a une clé,
    `None` si sa source n'a pas répondu. **Jamais la chaîne vide** — comparée à
    une autre chaîne vide, elle serait un accord, et deux sources muettes se
    confirmeraient l'une l'autre.
    """
    ordered = sorted(set(tickers))
    if not ordered:
        return {}

    try:
        raw = await asyncio.gather(
            *(yfinance.get_info(resolve_quote_ticker(t)) for t in ordered),
            return_exceptions=True,
        )
    except Exception as e:  # noqa: BLE001
        logger.warning(
            "Devises de cotation inaccessibles (%s) — rapport reçu/brut non "
            "jugé, statut `unknown`",
            e,
        )
        return {ticker: None for ticker in ordered}

    devises: dict[str, str | None] = {}
    for ticker, result in zip(ordered, raw):
        if isinstance(result, BaseException):
            logger.warning(
                "Devise de cotation indisponible pour %s : %s — rapport non jugé",
                ticker,
                result,
            )
            devises[ticker] = None
            continue
        brute = (result or {}).get("currency")
        texte = str(brute).strip() if brute is not None else ""
        devises[ticker] = texte or None
    return devises


async def load_dividend_map(
    yfinance: YFinanceService, tickers: Iterable[str]
) -> dict[str, list[tuple[Any, float]] | None]:
    """Calendrier des détachements par ticker PORTEFEUILLE.

    **La valeur `None` et la liste vide ne veulent PAS dire la même chose**, et
    `load_split_map` fait la même différence par son ensemble `failed`.
    Ici, `[]` affirme « cet émetteur n'a rien détaché »
    et autorise à servir `dividends_native: 0.0` comme un fait mesuré. Servir
    `[]` pour une source muette ferait dire à l'API une chose qu'elle ne sait
    pas.

    D'où le contrat : chaque ticker demandé a une clé, `None` si sa source n'a
    pas répondu, une liste (éventuellement vide) sinon.

    Ne lève jamais, même raison et même piège que `load_split_map` : le
    `return_exceptions=True` de `gather` n'attrape pas ce que lève la
    CONSTRUCTION des coroutines.
    """
    ordered = sorted(set(tickers))
    if not ordered:
        return {}

    try:
        raw = await asyncio.gather(
            *(yfinance.get_dividends(resolve_quote_ticker(t)) for t in ordered),
            return_exceptions=True,
        )
    except Exception as e:  # noqa: BLE001
        logger.warning(
            "Calendrier de dividendes inaccessible (%s) — rapprochement "
            "impossible, statut `unknown`",
            e,
        )
        return {ticker: None for ticker in ordered}

    plan: dict[str, list[tuple[Any, float]] | None] = {}
    for ticker, result in zip(ordered, raw):
        if isinstance(result, BaseException):
            logger.warning(
                "Dividendes indisponibles pour %s : %s — statut `unknown`",
                ticker,
                result,
            )
            plan[ticker] = None
            continue
        plan[ticker] = parse_dividends(result)
    return plan


def _epoch_to_iso(value: Any) -> str | None:
    """`regularMarketTime` (epoch UTC) -> ISO-8601 UTC. None si inexploitable.

    Un horodatage absent ou illisible se dit `null` : servir un prix daté de
    l'heure du serveur reviendrait à recréer, en plus discret, le défaut qu'on
    corrige — un chiffre dont la date est inventée.
    """
    if value in (None, "", 0):
        return None
    try:
        moment = datetime.fromtimestamp(float(value), tz=timezone.utc)
    except (TypeError, ValueError, OSError, OverflowError):
        return None
    return moment.isoformat().replace("+00:00", "Z")


def benchmark_session(mic: str, day: date) -> tuple[bool | None, datetime | None]:
    """(la place a-t-elle coté `day`, heure UTC de sa clôture publiée).

    Au calendrier PUBLIÉ (exchange_calendars), jamais à l'horloge : un férié
    de Londres où le portefeuille cote n'est pas un retard (D91 : 4 des 5
    points reportés du 05/12 étaient des fériés XLON). `(None, None)` hors des
    bornes du calendrier ou sur une place inconnue — non jugé, pas « non ».
    Les séances écourtées (24 et 31/12 à Londres) ont leur propre heure.
    """
    try:
        calendar = xcals.get_calendar(mic)
    except Exception as e:  # noqa: BLE001 — place inconnue : non jugée, nommée
        logger.warning("Benchmark : calendrier %s indisponible : %s", mic, e)
        return None, None
    stamp = pd.Timestamp(day)
    if stamp < calendar.first_session or stamp > calendar.last_session:
        return None, None
    if not calendar.is_session(stamp):
        return False, None
    return True, calendar.session_close(stamp).to_pydatetime()


def exchange_missed(mic: str, last_close: date, day: date) -> bool | None:
    """La place `mic` a-t-elle coté après `last_close`, au plus tard à `day` ?

    `risk.missed_sessions` pour une place désignée par son MIC et non par le
    fuseau d'une ligne (Londres n'est pas tabulée là-bas). `None` hors des
    bornes du calendrier ou sur une place inconnue — non jugé, pas « non ».
    """
    start, end = pd.Timestamp(last_close + timedelta(days=1)), pd.Timestamp(day)
    if start > end:
        return False
    try:
        calendar = xcals.get_calendar(mic)
    except Exception as e:  # noqa: BLE001 — place inconnue : non jugée, nommée
        logger.warning("Calendrier %s indisponible : %s", mic, e)
        return None
    if start < calendar.first_session or end > calendar.last_session:
        return None
    return len(calendar.sessions_in_range(start, end)) > 0


def benchmark_day_quote(
    quote: Mapping[str, Any], day: date, session_close: datetime | None
) -> dict[str, Any] | None:
    """La cotation officielle de la séance `day`, ou `None`.

    Un prix de marché horodaté (jamais le repli `previousClose`, qui date la
    veille), daté du jour même, un jour où la place cote. `source` dit ce
    qu'elle est : prise après la clôture publiée, elle CLÔT la séance (D91,
    16:35:17 UTC pour une cloche XLON à 16:30) ; avant, c'est un cours de
    séance, pris parce que le portefeuille l'est aussi (D150 : 7,78 € d'écart
    servis contre 13,32 € au même instant).
    La date UTC est celle de Londres à ces heures-là : la séance ne passe
    jamais minuit.
    """
    if session_close is None or not quote.get("price") or not quote.get("priced_at"):
        return None
    if quote.get("price_source") not in _LIVE_PRICE_KEYS:
        return None
    try:
        at = datetime.fromisoformat(str(quote["priced_at"]).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if at.date() != day:
        return None
    return {
        "date": day,
        "price": float(quote["price"]),
        "priced_at": quote["priced_at"],
        "source": LAST_PRICE_FROM_SESSION_QUOTE if at < session_close else LAST_PRICE_FROM_QUOTE,
    }


def _history_source(history: Mapping[str, Any]) -> dict[str, Any]:
    """Ce que la courbe de valeur a déclaré, recopié pour être lisible ici."""
    keys = (
        "price_series",
        "calendar_rule",
        "stale_price_policy",
        "max_carry_forward_days",
        "fx_rule",
        "fx_max_staleness_days",
        "silent_sources",
        "period_requested",
    )
    return {key: history.get(key) for key in keys}


async def _load_estr(ecb: Any, start: date) -> list[tuple[date, float]] | None:
    """€STR quotidien depuis `start`. `None` si la BCE ne répond pas."""
    if ecb is None:
        return None
    try:
        raw = await ecb.get_series_observations("ESTR", last_n=None, start_period=start)
    except Exception as e:  # noqa: BLE001 — le client ne lève pas, la garde reste
        logger.warning("Performance : €STR indisponible : %s", e)
        return None
    parsed = EcbClient._parse_history(raw)
    return parsed or None


def priced_valuation_date(
    lines: list[dict[str, Any]], *, fallback: date
) -> date:
    """Date des PRIX réellement servis, pour dater le XIRR. Jamais le calendrier.

    Fonction pure : elle ne lit que les `price_priced_at` déjà posés dans les
    lignes ouvertes, et rend `fallback` quand aucune n'est datée.

    ## Pourquoi ce n'est pas `date.today()`

    Le XIRR annualise sur `valuation_date − premier flux`. Daté du calendrier,
    le dénominateur grandit à chaque minuit alors que le numérateur — la valeur
    terminale — reste figé sur la dernière séance close. **Le taux d'un
    portefeuille strictement immobile baisse donc tout seul**, et d'autant plus
    vite que le marché reste fermé. Mesuré sur le portefeuille réel, prix
    inchangés (§8) :

    ```
    fenêtre 171 j (prix du 21/08)   xirr 47,7033 %   delta vs benchmark +9,1310 pt
    fenêtre 173 j (calendrier 23/08) xirr 46,8155 %                     +8,9430 pt
    fenêtre 178 j (une semaine)      xirr 44,7315 %                     +8,5038 pt
    ```

    −0,89 point sur un week-end, −2,97 sur une semaine fermée, sans qu'aucun
    prix ne bouge. Servi ainsi, le chiffre de tête de page n'est pas une
    fonction du portefeuille mais de l'heure à laquelle on regarde.

    ## `max` et non `min`

    On prend l'horodatage le PLUS RÉCENT. Deux raisons :

    1. La valeur terminale est une somme de lignes valorisées chacune à son
       instant ; la date qui la décrit est celle de l'information la plus
       fraîche qui y est entrée.
    2. `min` serait tiré en arrière par la ligne la plus en retard, donc
       raccourcirait la fenêtre, donc **gonflerait** le taux annualisé. Entre
       deux approximations, on prend celle qui ne flatte pas.

    L'horodatage est un epoch UTC (`regularMarketTime`). Une clôture US tombe à
    20:00 ou 21:00 UTC selon la saison, XETRA vers 15:30 : aucune ne traverse
    minuit UTC, donc la date UTC est bien celle de la séance.
    """
    stamps: list[date] = []
    for line in lines:
        raw = line.get("price_priced_at")
        if not raw:
            continue
        try:
            stamps.append(datetime.fromisoformat(str(raw).replace("Z", "+00:00")).date())
        except (TypeError, ValueError):
            # Un horodatage illisible ne fabrique pas une date : la ligne
            # n'entre simplement pas dans le maximum.
            continue
    return max(stamps) if stamps else fallback


def compute_currency_exposure(lines: list[dict[str, Any]]) -> dict[str, Any]:
    """Répartition de la valeur de marché EUR par devise de COTATION.

    « Devise » désigne ici celle dans laquelle la ligne cote, pas celle du
    compte : tout est en euros dans le payload, et c'est précisément ce qui
    rend l'exposition invisible sans ce bloc. Mesuré sur le portefeuille réel
    du 2026-08-21 — EUR **17,4 %**, USD **82,6 %** — alors que la page entière
    est libellée en euros.

    Une ligne NON VALORISÉE est exclue, comme elle l'est déjà du poids : sa
    valeur est inconnue, pas nulle. `unpriced_lines` porte le compte, et
    `basis` nomme le dénominateur — les pourcentages somment à 100 % **sur les
    lignes valorisées**, jamais sur le portefeuille supposé complet.
    """
    by_currency: dict[str, float] = defaultdict(float)
    unpriced = 0
    for line in lines:
        value = line.get("current_value_eur")
        if value is None:
            unpriced += 1
            continue
        by_currency[(line.get("currency") or "EUR").upper()] += value

    total = sum(by_currency.values())
    return {
        "basis": "current_value_eur",
        "total_eur": total if by_currency else None,
        "unpriced_lines": unpriced,
        "by_currency": {
            currency: {
                "value_eur": value,
                "pct": (value / total) if total > 0 else None,
            }
            for currency, value in sorted(by_currency.items())
        },
    }


def compute_concentration(lines: list[dict[str, Any]]) -> dict[str, Any]:
    """Herfindahl-Hirschman sur les poids de marché, et sa lecture.

    `hhi` seul ne dit rien à qui ne le pratique pas : 0,2720 est un nombre sans
    échelle. Deux repères l'accompagnent, calculés et non commentés —
    `equal_weight_hhi` (ce que vaudrait un portefeuille équipondéré du même
    nombre de lignes, ici 0,2500) et `effective_lines` = 1/HHI (**3,68** pour
    4 lignes réelles). L'écart entre 4 et 3,68 EST la concentration.

    Les poids viennent de la valeur de marché, donc du même dénominateur que
    `weight` par ligne — pas d'un second total calculé à côté, qui divergerait
    le jour où l'un des deux change de règle.

    `None` partout quand rien n'est valorisé : un HHI sur zéro ligne vaudrait
    `0`, c'est-à-dire « parfaitement diversifié », soit exactement l'inverse de
    ce qu'un portefeuille vide signifie.

    `by_isin` recompte la même chose par TITRE : deux lignes au même ISIN sont
    une seule position. Mesuré le 2026-11-09 sur le portefeuille réel, `AIXA`
    et `AIXA.DE` (`DE000A0WMPJ6`) font passer le HHI de 0,1954 à 0,2140 et les
    positions effectives de 5,12 à 4,67 : le HHI de lignes annonce un
    portefeuille plus diversifié qu'il n'est, de 9,5 % (Phase 0 :
    `docs/phase0/equipe-fonds.md` §3). Le HHI de lignes reste servi à côté,
    inchangé. Une ligne sans ISIN n'est jamais rapprochée d'une autre — par le
    nom ou le ticker, ce serait deviner — et `lines_without_isin` la nomme.
    """
    priced = [line for line in lines if line.get("current_value_eur") is not None]
    values = [line["current_value_eur"] for line in priced]
    total = sum(values)
    if not values or total <= 0:
        return {
            "basis": "current_value_eur",
            "lines": 0,
            "hhi": None,
            "equal_weight_hhi": None,
            "effective_lines": None,
            "max_weight": None,
            "by_isin": {
                "basis": "isin",
                "positions": 0,
                "hhi": None,
                "equal_weight_hhi": None,
                "effective_positions": None,
                "max_weight": None,
                "merged": [],
                "lines_without_isin": [],
            },
        }
    weights = [v / total for v in values]
    hhi = sum(w * w for w in weights)
    return {
        "basis": "current_value_eur",
        "lines": len(values),
        "hhi": hhi,
        "equal_weight_hhi": 1.0 / len(values),
        "effective_lines": (1.0 / hhi) if hhi > 0 else None,
        "max_weight": max(weights),
        "by_isin": _concentration_by_isin(priced, total),
    }


def _concentration_by_isin(
    priced: list[dict[str, Any]], total: float
) -> dict[str, Any]:
    """Le HHI de `compute_concentration`, une position par ISIN.

    Même dénominateur que le HHI de lignes : seuls les numérateurs se
    regroupent, donc les deux HHI se comparent sans conversion.
    """
    # Clé : l'ISIN, ou le ticker pour une ligne qui n'en a pas — préfixé pour
    # qu'aucun ticker ne puisse jamais tomber sur un ISIN réel.
    groups: dict[str, list[dict[str, Any]]] = {}
    for line in priced:
        isin = line.get("isin")
        key = isin if isin else f"ticker:{line['ticker']}"
        groups.setdefault(key, []).append(line)
    weights = {
        key: sum(line["current_value_eur"] for line in members) / total
        for key, members in groups.items()
    }
    hhi = sum(w * w for w in weights.values())
    return {
        "basis": "isin",
        "positions": len(groups),
        "hhi": hhi,
        "equal_weight_hhi": 1.0 / len(groups),
        "effective_positions": (1.0 / hhi) if hhi > 0 else None,
        "max_weight": max(weights.values()),
        "merged": [
            {
                "isin": key,
                "tickers": [line["ticker"] for line in members],
                "weight": weights[key],
            }
            for key, members in groups.items()
            if len(members) > 1
        ],
        "lines_without_isin": [
            line["ticker"] for line in priced if not line.get("isin")
        ],
    }


@dataclass(frozen=True)
class PortfolioReads:
    """Tout ce que `/benchmark` et `/performance` lisent en base, lu D'UN COUP.

    D291. Mesuré hors réseau (`scripts/measure_d291_connexion_pendant_reseau.py`) :
    ces deux routes passaient leur session au service, qui lit `transactions`,
    appelle le réseau, relit `universe` (le bloc sectoriel de `/summary`), puis
    rappelle le réseau — **41 appels sur 41** pour `/benchmark`, **70 sur 70**
    pour `/performance`, partaient avec la connexion tenue. En production,
    D290 a mesuré **20,27 s** de bout en bout à froid sur `/benchmark`.

    Les deux seules lectures de ces piles sont `_load_transactions` et
    `load_sector_map` ; ce relevé les fait AVANT le réseau, la route rend sa
    connexion, et les deux lectures servent ensuite le relevé au lieu de la
    base. Les méthodes du service ne changent pas : elles reçoivent ce relevé
    à la place de la session.
    """

    transactions: tuple[Mapping[str, Any], ...]
    # Le secteur de CHAQUE ticker de `transactions`, clé = ticker du portefeuille.
    sectors: Mapping[str, str | None]


async def read_portfolio(db: AsyncSession) -> PortfolioReads:
    """Les deux lectures, et rien d'autre : aucun appel réseau ici."""
    transactions = await _select_transactions(db)
    sectors = await load_sector_map(db, [tx["ticker"] for tx in transactions])
    return PortfolioReads(tuple(transactions), sectors)


async def _select_transactions(db: AsyncSession) -> list[dict[str, Any]]:
    result = await db.execute(select(Transaction).order_by(Transaction.date))
    return [tx.to_dict() for tx in result.scalars().all()]


async def load_sector_map(
    db: AsyncSession | PortfolioReads, tickers: Iterable[str]
) -> dict[str, str | None]:
    """`{ticker PORTEFEUILLE: secteur}`. UNE requête, aucun appel réseau.

    **Le secteur se lit sur le symbole de COTATION**, comme les splits et les
    prix : `AIXA` n'existe pas dans `universe`, `AIXA.DE` oui, et c'est
    `resolve_quote_ticker` qui fait le pont — le même mapping que `/summary`
    emprunte déjà partout ailleurs. La clé rendue reste le ticker que porte
    `transactions`, sans quoi l'appelant devrait refaire le mapping, et le
    referait un jour autrement.

    Un émetteur occupe plusieurs lignes d'univers et l'objection « le secteur
    dépend de la place » a été mesurée morte : les **19** lignes d'AIXTRON
    portent toutes `Information Technology`, les 3 de Vox Royalty toutes
    `Materials` (`docs/sector-exposure.md` §2).

    `IN (...)` sur une colonne indexée, jamais une requête par ligne. Une clé
    ABSENTE de `universe` vaut `None` et non rien du tout : « cherché, pas
    trouvé » n'est pas « pas cherché », et c'est ce qui permet à l'appelant de
    compter sa part inconnue.
    """
    wanted = list(dict.fromkeys(tickers))
    if not wanted:
        return {}
    if isinstance(db, PortfolioReads):
        # Un ticker absent du relevé n'a jamais été CHERCHÉ : le rendre `None`
        # le compterait « cherché, pas trouvé », dans la part inconnue. Les
        # lignes ouvertes viennent toutes de `transactions`, donc ça ne se
        # produit pas — et si ça se produisait, ça doit se voir.
        missing = [t for t in wanted if t not in db.sectors]
        if missing:
            raise LookupError(f"secteur jamais lu pour {missing}")
        return {ticker: db.sectors[ticker] for ticker in wanted}
    quote_of ={ticker: resolve_quote_ticker(ticker) for ticker in wanted}
    rows = (
        (
            await db.execute(
                select(Universe.symbol, Universe.sector).where(
                    Universe.symbol.in_(sorted(set(quote_of.values())))
                )
            )
        )
        .mappings()
        .all()
    )
    by_symbol = {row["symbol"]: clean_sector(row["sector"]) for row in rows}
    return {ticker: by_symbol.get(quote) for ticker, quote in quote_of.items()}


def compute_sector_exposure(
    lines: list[dict[str, Any]], sectors: Mapping[str, str | None]
) -> dict[str, Any]:
    """Répartition de la valeur de marché EUR par SECTEUR, part inconnue comprise.

    Même modèle que `compute_currency_exposure` — même `basis`, même traitement
    d'une ligne non valorisée, mêmes parts qui somment à 1 — avec **une
    différence de fond à ne pas manquer** :

    - une ligne NON VALORISÉE sort du dénominateur, parce que sa valeur est
      inconnue. `unpriced_lines` porte le compte ;
    - une ligne valorisée **SANS SECTEUR** a une valeur parfaitement connue.
      Elle RESTE dans le dénominateur et forme sa propre part, `unknown`.

    Les deux fautes symétriques, toutes deux interdites : répartir l'inconnu au
    prorata inventerait une exposition que personne n'a mesurée ; le retirer du
    total gonflerait toutes les autres parts et un camembert à 100 % masquerait
    qu'un titre n'est pas classé. Mesuré le 2026-09-14 : **0 €** d'inconnu
    côté portefeuille (6/6 classées), **12,5 %** côté watchlist. La part vide là
    où on la regarde en premier est pleine là où on l'oublierait.

    `lines` porte le compte par secteur en plus de la valeur — ce que
    `by_currency` n'a pas. C'est ce compte qui explique l'écart avec
    `concentration` : trois lignes sur six dans un seul secteur.

    **Aucun HHI sectoriel n'est servi**, et c'est une décision écrite, pas un
    oubli : il ne pourrait pas être comparable au HHI de lignes. Voir
    `docs/sector-exposure.md` §5.

    Le secteur ne produit AUCUN verdict. Il pondère un camembert ; il n'entre
    ni dans le risque, ni dans un signal, ni dans le screener financier — la
    ligne que le docstring de `Universe` trace déjà.
    """
    by_sector_value: dict[str, float] = defaultdict(float)
    by_sector_lines: dict[str, int] = defaultdict(int)
    unknown_value = 0.0
    unknown_tickers: list[str] = []
    unpriced = 0
    total = 0.0

    for line in lines:
        value = line.get("current_value_eur")
        if value is None:
            unpriced += 1
            continue
        total += value
        sector = clean_sector(sectors.get(line.get("ticker")))
        if sector is None:
            unknown_value += value
            unknown_tickers.append(line.get("ticker"))
            continue
        by_sector_value[sector] += value
        by_sector_lines[sector] += 1

    priced = len(lines) - unpriced
    return {
        "basis": "current_value_eur",
        "taxonomy": SECTOR_TAXONOMY,
        "total_eur": total if priced else None,
        "unpriced_lines": unpriced,
        "by_sector": {
            sector: {
                "value_eur": value,
                "pct": (value / total) if total > 0 else None,
                "lines": by_sector_lines[sector],
            }
            for sector, value in sorted(by_sector_value.items())
        },
        # NOMMÉE À PART, jamais un secteur de plus dans `by_sector` : « inconnu »
        # n'est pas une douzième valeur de la taxonomie, et un front qui
        # l'afficherait comme un secteur ferait croire à une exposition
        # sectorielle qu'on n'a pas mesurée.
        "unknown": {
            "value_eur": unknown_value,
            "pct": (unknown_value / total) if total > 0 else None,
            "lines": len(unknown_tickers),
            "tickers": sorted(unknown_tickers),
        },
        "note": (
            "EXPOSITION pondérée par la VALEUR — à ne pas confondre avec la "
            "COMPOSITION de `/watchlist`, qui compte des titres et ne porte "
            "aucun argent. La part `unknown` reste dans le dénominateur et "
            "n'est JAMAIS répartie sur les autres secteurs. Classification "
            "communautaire, servie telle quelle : elle n'alimente aucun "
            "signal, aucun verdict, aucun calcul de risque."
        ),
    }


class PortfolioService:
    """Orchestration : transactions DB -> positions -> valorisation EUR."""

    def __init__(self, cache: Any, fx: FXService, yfinance: YFinanceService) -> None:
        self.cache = cache
        self.fx = fx
        self.yfinance = yfinance

    async def _load_transactions(
        self, db: AsyncSession | PortfolioReads
    ) -> list[dict[str, Any]]:
        if isinstance(db, PortfolioReads):
            # Une copie par appel, comme `to_dict` en rendait une : un appelant
            # qui annote ses lignes ne doit pas annoter celles du suivant.
            return [dict(tx) for tx in db.transactions]
        return await _select_transactions(db)

    async def _get_quote(self, ticker: str) -> dict[str, Any]:
        """Prix de marché via yfinance, avec de quoi le dater.

        Lit `get_quote_snapshot` (TTL `quote`, 60 s) et **non** `get_info`
        (TTL `profile`, 7 jours) : les deux servent le même `.info`, mais sous
        cette seconde clé le prix se figeait une semaine. Mesuré le 20/08 :
        les 4 lignes du portefeuille servaient les clôtures du 14/08, AIXA à
        41,27 contre 37,30 en clôture (+10,6 %).

        Ne lève jamais : une source muette rend une ligne non valorisée, pas
        une erreur 500 sur tout le portefeuille.

        Le ticker portfolio est résolu vers son symbole de cotation yfinance
        (ex: AIXA -> AIXA.DE) uniquement pour cet appel de prix.
        """
        quote_ticker = resolve_quote_ticker(ticker)
        empty: dict[str, Any] = {
            "price": None,
            "priced_at": None,
            "price_source": None,
            "market_state": None,
            "traded_at": None,
            "previous_close": None,
            # D271 : la devise de COTATION, lue dans le MÊME `.info` que le
            # prix. Aucun appel de plus, et surtout aucun désaccord possible
            # entre le prix et sa devise — c'est la règle que `total_return`
            # applique déjà à `history_metadata`.
            "quote_currency": None,
        }
        try:
            info = await self.yfinance.get_quote_snapshot(quote_ticker)
        except Exception as e:
            logger.warning("Prix indisponible pour %s : %s", quote_ticker, e)
            return empty

        market_state = info.get("marketState")
        for key in _PRICE_KEYS:
            value = info.get(key)
            if not value:
                continue
            try:
                price = float(value)
            except (TypeError, ValueError):
                continue
            return {
                "price": price,
                "priced_at": (
                    _epoch_to_iso(info.get("regularMarketTime"))
                    if key in _LIVE_PRICE_KEYS
                    else None
                ),
                "price_source": key,
                "market_state": market_state,
                "traded_at": (
                    info.get("regularMarketTime") or None if key in _LIVE_PRICE_KEYS else None
                ),
                "previous_close": info.get("regularMarketPreviousClose"),
                "quote_currency": _devise_cotee(info),
            }
        return {
            **empty,
            "market_state": market_state,
            "quote_currency": _devise_cotee(info),
        }

    async def _split_scale_reason(
        self,
        ticker: str,
        quote: Mapping[str, Any],
        applied: list[tuple[date, float]] | None,
        since: date,
    ) -> str | None:
        """`None` si la quantité est à l'échelle du cours, sinon la raison (D140).

        Le plan vient d'être lu par `load_split_map` : c'est un succès de cache.
        S'il ne se relit pas, la ligne n'est pas valorisée, comme sans plan.
        """
        try:
            events = await self.yfinance.get_split_events(resolve_quote_ticker(ticker))
        except Exception as e:  # noqa: BLE001 — une ligne, pas la page
            logger.warning("Divisions de %s non relues : %s — ligne non valorisée", ticker, e)
            return REASON_SPLIT_PLAN
        known = split_scale_known(
            events,
            applied,
            since=since,
            traded_at=quote["traded_at"],
            price=quote["price"],
            previous=quote["previous_close"],
        )
        return None if known else REASON_SPLIT_SCALE

    async def _load_close_series(
        self, ticker: str, period: str
    ) -> dict[Any, float] | None:
        """Clôtures d'une ligne, NON ajustées des dividendes. `None` si muette.

        Ne lève jamais : une ligne sans série sort non valorisée sur les points
        où elle est détenue, et le payload le dit (`unpriced_lines`). Une
        exception ferait tomber la courbe entière pour une ligne.
        """
        symbol = resolve_quote_ticker(ticker)
        try:
            rows = await self.yfinance.get_history(
                symbol, period=period, interval="1d", auto_adjust=False
            )
        except Exception as e:  # noqa: BLE001
            logger.warning("Historique %s indisponible : %s", symbol, e)
            return None
        return parse_closes(rows)

    async def get_portfolio_history(
        self, db: AsyncSession | PortfolioReads, *, until: date | None = None
    ) -> dict[str, Any]:
        """Courbe de valeur en EUR, une valeur par séance depuis le 1er ordre.

        Le coût est borné par la PREMIÈRE TRANSACTION, pas par la profondeur
        des séries : une ligne cotée depuis 1981 (NVO, 11 420 séances) est
        demandée sur la période qui couvre la fenêtre du portefeuille, jamais
        sur `max`. Mesuré en Phase 0 : 7 appels, 1,10 s à froid.

        `until` n'existe que pour figer le dernier jour dans un test.
        """
        as_of = until or datetime.now(timezone.utc).date()
        transactions = await self._load_transactions(db)
        orders = [
            tx
            for tx in transactions
            if str(tx.get("transaction_type", "")).upper() in ("BUY", "SELL")
        ]
        base: dict[str, Any] = {
            "base_currency": "EUR",
            "shape_version": HISTORY_SHAPE_VERSION,
            "calendar_rule": CALENDAR_RULE,
            "stale_price_policy": STALE_PRICE_POLICY,
            "max_carry_forward_days": MAX_CARRY_FORWARD_DAYS,
            "price_series": PRICE_SERIES,
            "fx_source": FX_SOURCE_YFINANCE,
            # La règle de change et son ancienneté mesurée, à la RACINE et
            # toujours présentes — y compris quand la courbe est vide. Un champ
            # qui apparaît et disparaît selon le cas force le consommateur à
            # tester sa présence avant de tester sa valeur, et c'est là que
            # naissent les `?? 0`.
            #
            # « data age always visible » : `/summary` porte `fx_as_of`,
            # `/risk` porte `fx_as_of` borné par sa séance de référence. Ici la
            # courbe a un taux PAR POINT, donc pas un instant unique à nommer —
            # le pire écart est ce qui en tient lieu.
            "fx_rule": FX_RULE,
            "fx_max_staleness_days": None,
            "note": (
                "Courbe de VALEUR, pas de performance : elle monte quand on "
                "verse et descend quand on retire. Le rendement se lit dans "
                "`totals.xirr` de /portfolio/summary. Les clôtures sont "
                "ajustées des SPLITS et pas des DIVIDENDES — la série ajustée "
                "des dividendes passe sous les prix réellement payés (mesuré : "
                "RIO à 88,88 contre 93,37 le 2026-03-05). Calendrier UNION "
                "avec report de la dernière clôture connue : /portfolio/risk "
                "intersecte au contraire, parce qu'un rendement n'existe pas "
                "sans ses deux bornes."
            ),
        }
        if not orders:
            return {
                **base,
                "points": [],
                "unavailable_reason": "no_transaction",
                "sessions": 0,
            }

        inputs = await self._history_inputs(orders, as_of)
        # D253 (F34, F138) : calcul pur et borné par la PROFONDEUR de la série,
        # que rien ne plafonne encore à la saisie (les bornes de date vont de
        # 1970 à demain). Même idiome que `build_performance` et `build_bridge`
        # juste au-dessous. Mesuré : un calcul de 1,7 s sur la boucle retarde
        # une requête voisine de 1,699 s ; en thread, de 47 ms.
        result = await asyncio.to_thread(
            build_history,
            orders,
            inputs["closes"],
            inputs["fx"],
            splits=inputs["splits"],
            currencies=inputs["currencies"],
            until=as_of,
        )
        if result.get("unavailable_reason") == REASON_NO_PRICE_SERIES:
            logger.warning("Courbe refusée : aucune série de prix (%s)", inputs["tickers"])
        return {
            **base,
            **result,
            "silent_sources": inputs["silent"],
            "period_requested": inputs["period"],
        }

    async def _history_inputs(
        self, orders: Sequence[Mapping[str, Any]], as_of: date
    ) -> dict[str, Any]:
        """Les entrées de la courbe : clôtures, change, splits, devises.

        Partagé par `/portfolio/history` et par le pont de `/performance`, qui
        refait la courbe ligne par ligne : un seul endroit choisit la période,
        les séries et la règle de devise, sinon les deux divergeraient.
        """
        first = min(_as_date(tx["date"]) for tx in orders)
        period = period_covering((as_of - first).days)
        tickers = sorted({tx["ticker"] for tx in orders})

        # Splits, séries de prix et série de change en UNE salve. En série, la
        # collecte coûterait la somme des latences ; ici, la plus longue.
        unread: set[str] = set()
        splits, fx_series, *series = await asyncio.gather(
            load_split_map(self.yfinance, tickers, unread),
            self.fx.get_eurusd_daily_series(period),
            *(self._load_close_series(ticker, period) for ticker in tickers),
        )

        closes: dict[str, dict[Any, float]] = {}
        silent: list[str] = []
        for ticker, rows in zip(tickers, series):
            # Sans le plan, des clôtures divisées multiplieraient une quantité qui
            # ne l'est pas : la ligne est muette, nommée comme telle.
            if not rows or ticker in unread:
                silent.append(ticker)
                continue
            closes[ticker] = rows
        return {
            "tickers": tickers,
            "period": period,
            "splits": splits,
            "closes": closes,
            "silent": silent,
            "currencies": {
                tx["ticker"]: (tx.get("currency") or "EUR").upper() for tx in orders
            },
            "fx": {
                date.fromisoformat(day): rate for day, rate in (fx_series or {}).items()
            },
        }

    async def get_portfolio_benchmark(
        self, db: AsyncSession | PortfolioReads, *, valuation_date: date | None = None
    ) -> dict[str, Any]:
        """Les mêmes flux, aux mêmes dates, placés dans l'ETF de référence.

        La valeur terminale du portefeuille est celle que `/summary` sert —
        même chemin, même prix, même change. La recalculer ici ferait diverger
        deux réponses qui doivent porter le même chiffre.

        **Le cours du benchmark est pris en RENDEMENT TOTAL** (`auto_adjust`
        laissé à son défaut), à l'inverse de `/portfolio/history`. Le XIRR du
        portefeuille compte déjà ses dividendes comme des entrées : comparer à
        un benchmark dont on ignorerait les distributions le désavantagerait
        de 1,50 point, mesuré.
        """
        as_of = valuation_date or datetime.now(timezone.utc).date()
        summary = await self.get_portfolio_summary(db, valuation_date=as_of)
        transactions = await self._load_transactions(db)
        flows, flow_reason, without_ncf = portfolio_cash_flows(transactions)

        symbol = PORTFOLIO_BENCHMARK["symbol"]
        currency = PORTFOLIO_BENCHMARK["currency"]
        if flow_reason is not None or not flows:
            return {
                "shape_version": BENCHMARK_SHAPE_VERSION,
                "benchmark_symbol": symbol,
                "benchmark_currency": currency,
                "unavailable_reason": flow_reason or "no_cash_flow",
                "cash_flows": 0,
                # Présents même ici : un consommateur qui lit `points` ne doit
                # pas avoir à tester la présence du champ avant sa longueur.
                "points": [],
                "sessions": 0,
            }

        # LA DATE DU BENCHMARK EST CELLE DU `/summary`, LUE DANS SON PAYLOAD.
        # Pas recalculée : les deux taux ne sont comparables que datés du même
        # jour, et deux calculs de la même règle finissent par diverger. C'est
        # la date des PRIX (cf. `priced_valuation_date`), donc le delta se fige
        # avec eux au lieu de glisser à chaque minuit (§8).
        priced_day = self._priced_day_from_summary(summary, fallback=as_of)

        first = min(when for when, _ in flows)
        # La FENÊTRE DE FETCH reste calée sur le calendrier : elle doit couvrir
        # au moins jusqu'à la date de valorisation, et `as_of >= priced_day`.
        period = period_covering((as_of - first).days)
        # Le symbole du benchmark peut ne pas exister chez la source, et le
        # défaut amont yfinance rend alors un `AttributeError` et non un 404
        # (mesuré sur `ISDW.AS` et `ISDW.MI`). On attrape donc `Exception`,
        # jamais un statut.
        try:
            rows = await self.yfinance.get_history(symbol, period=period, interval="1d")
        except Exception as e:  # noqa: BLE001
            logger.warning("Benchmark %s indisponible : %s", symbol, e)
            rows = []
        fx_raw = await self.fx.get_eurusd_daily_series(period)

        # D91 : la séance de valorisation au calendrier publié de Londres, et
        # la cotation officielle quand la série ne l'a pas encore écrite, séance
        # en cours comprise (D150). Même lecture que les lignes du portefeuille (`_get_quote`,
        # qui ne lève jamais) : les deux côtés sont alors au prix du même jour.
        mic = PORTFOLIO_BENCHMARK["exchange_calendar"]
        had_session, session_close = benchmark_session(mic, priced_day)
        day_quote = benchmark_day_quote(
            await self._get_quote(symbol), priced_day, session_close
        )

        # LE CALENDRIER VIENT DE `/portfolio/history`, IL N'EST PAS REFAIT ICI.
        #
        # Les deux courbes sont destinées à se superposer sur un même axe. Deux
        # constructions de la « même » règle UNION divergeraient dès que l'une
        # traiterait un cas que l'autre ignore — une source muette, une séance
        # rendue à `NaN` — et le lecteur comparerait alors deux abscisses
        # différentes sans rien voir. En LISANT le calendrier de l'autre
        # endpoint, « mêmes dates » devient une identité et non une
        # coïncidence à re-vérifier à chaque évolution.
        #
        # C'est le même raisonnement que `_priced_day_from_summary` juste en
        # dessous : un seul endroit décide, les autres lisent.
        history = await self.get_portfolio_history(db, until=as_of)
        calendar = [
            date.fromisoformat(point["date"])
            for point in (history.get("points") or [])
            if point.get("date")
        ]

        # D253 : `compare` simule la ligne de l'indice séance par séance ET
        # calcule DEUX XIRR (le portefeuille, l'indice). Deux coûts purs, bornés
        # par des entrées que rien ne plafonne — même raison qu'au-dessus.
        payload = await asyncio.to_thread(
            compare_to_benchmark,
            flows,
            parse_closes(rows),
            {date.fromisoformat(d): r for d, r in (fx_raw or {}).items()},
            # Partielle, elle ne se compare pas à l'indice (D137).
            portfolio_value_eur=(
                None
                if summary["totals"]["unpriced_lines"]
                else summary["totals"]["current_value_eur"]
            ),
            amounts_without_net_cash_flow=without_ncf,
            symbol=symbol,
            currency=currency,
            name=PORTFOLIO_BENCHMARK["name"],
            valuation_date=priced_day,
            calendar=calendar,
            # Les totaux de `/summary`, jamais un second calcul des frais.
            fees_eur=summary["totals"]["fees_eur"],
            gross_invested_eur=summary["totals"]["gross_invested_eur"],
            fees_pct_of_gross=summary["totals"]["fees_pct_of_gross_invested"],
            day_quote=day_quote,
            exchange_had_session=had_session,
            exchange_calendar=mic,
            # Tout vendu, la valeur est `None` aussi et le taux reste bon : la
            # raison vient du compte de lignes ouvertes, pas du total (D142).
            portfolio_unavailable_reason=(
                REASON_NO_VALUATION if summary["totals"]["unpriced_lines"] else None
            ),
        )
        # Même nom de champ que `/summary`, `/risk` et `/history` : la source
        # du change se nomme partout pareil, sinon la comparer d'un endpoint à
        # l'autre demande de savoir laquelle porte quel nom.
        payload["fx_source"] = FX_SOURCE_YFINANCE
        payload["benchmark_rationale"] = PORTFOLIO_BENCHMARK["rationale"]
        return payload

    # --- Le sous-onglet Benchmark : deux panneaux, UNE source --------------
    #
    # Les deux méthodes qui suivent se branchent sur le benchmark DÉJÀ déclaré
    # (`PORTFOLIO_BENCHMARK`), jamais sur un second symbole : ISDW est le
    # benchmark du dépôt, et deux endroits qui déclareraient « le benchmark »
    # finiraient par en déclarer deux.
    #
    # Mesures : `docs/phase0/benchmark-isdw-composition.md`.
    # Décisions : `docs/benchmark-isdw-composition.md`.

    async def _funds_data_or_reason(self, symbol: str) -> tuple[Any, str | None]:
        """`(relevé, None)` ou `(None, raison)`. Ne lève jamais.

        Les quatre causes mesurées se distinguent par le TYPE de l'exception,
        que `YFinanceService.get_funds_data` a déjà classifiée en réutilisant
        `_http_status`. On ne relit aucun message ici : ce serait la troisième
        lecture de la même chaîne, et c'est exactement le défaut que
        `_http_status` existe pour empêcher.
        """
        try:
            return await self.yfinance.get_funds_data(symbol), None
        except NotAFundError:
            # Le symbole répond mais n'est pas un fonds. PAS une panne : un
            # 503 ferait retenter trois fois une réponse figée.
            logger.warning("Benchmark %s : pas un fonds", symbol)
            return None, BC.REASON_NOT_A_FUND
        except TickerNotFoundError:
            logger.warning("Benchmark %s : symbole introuvable", symbol)
            return None, BC.REASON_SYMBOL_NOT_FOUND
        except Exception as e:  # noqa: BLE001
            # RateLimitError, SourceUnavailableError, et toute panne réseau.
            logger.warning("Benchmark %s : composition indisponible : %s", symbol, e)
            return None, BC.REASON_SOURCE_UNAVAILABLE

    async def get_benchmark_composition(self) -> dict[str, Any]:
        """Principales positions, poids sectoriels et frais du benchmark.

        Aucune lecture de base : ce panneau ne décrit que le FONDS, pas le
        portefeuille. C'est pourquoi il ne prend pas de session — et c'est
        aussi ce qui le rend lisible quand la base est absente, la dégradation
        gracieuse du dépôt.
        """
        symbol = PORTFOLIO_BENCHMARK["symbol"]
        as_of = datetime.now(timezone.utc)
        identity = {
            "symbol": symbol,
            "currency": PORTFOLIO_BENCHMARK["currency"],
            "name": PORTFOLIO_BENCHMARK["name"],
            "as_of": as_of,
        }
        raw, reason = await self._funds_data_or_reason(symbol)
        if reason is not None:
            payload = BC.unavailable(reason, **identity)
        else:
            payload = BC.build_composition(raw, **identity)
        payload["benchmark_rationale"] = PORTFOLIO_BENCHMARK["rationale"]
        return payload

    async def get_benchmark_sector_gaps(
        self, db: AsyncSession, *, valuation_date: date | None = None
    ) -> dict[str, Any]:
        """Écarts sectoriels du portefeuille contre le benchmark, sur 11 secteurs.

        **L'exposition sectorielle du portefeuille est LUE dans `/summary`**,
        pas recalculée : `compute_sector_exposure` la produit déjà, avec sa
        part `unknown` et sa base `current_value_eur`. Deux calculs de la même
        règle finissent par diverger, et deux panneaux du même sous-onglet
        afficheraient alors deux poids pour le même secteur.
        """
        as_of = valuation_date or datetime.now(timezone.utc).date()
        summary = await self.get_portfolio_summary(db, valuation_date=as_of)
        exposure = (summary.get("totals") or {}).get("sector_exposure") or {}
        symbol = PORTFOLIO_BENCHMARK["symbol"]
        raw, reason = await self._funds_data_or_reason(symbol)
        weights = (raw or {}).get("sector_weightings") or {}

        payload = BC.build_sector_gaps(
            weights,
            exposure,
            symbol=symbol,
            # La DATE DES PRIX, lue dans `/summary` comme `/benchmark` le fait
            # déjà : l'écart se fige avec les prix au lieu de glisser à chaque
            # minuit.
            valuation_date=self._priced_day_from_summary(
                summary, fallback=as_of
            ).isoformat(),
            as_of=datetime.now(timezone.utc),
        )
        if reason is not None:
            # La raison de la SOURCE prime sur celle du portefeuille : sans
            # poids benchmark il n'y a pas d'écart, et dire
            # `no_benchmark_sector_weightings` quand la cause mesurée est
            # `not_a_fund` cacherait un défaut de configuration derrière un
            # défaut de donnée.
            payload["unavailable_reason"] = reason
        return payload

    async def get_portfolio_performance(
        self,
        db: AsyncSession | PortfolioReads,
        ecb: Any,
        *,
        as_of: date | None = None,
        mirr_finance_rate: float | None = None,
        mirr_reinvestment_rate: float | None = None,
    ) -> dict[str, Any]:
        """TWR, risque et ratios du portefeuille contre ISDW.L, HORS FLUX.

        Lit ce que les autres endpoints décident déjà, sans le refaire :

        - la courbe de VALEUR de `get_portfolio_history`, bornée à la dernière
          séance CLOSE (horloge de New York, comme `/portfolio/risk`) — la
          séance en cours bouge d'un appel à l'autre ;
        - les flux de `typed_portfolio_cash_flows`, le calcul du XIRR ;
        - le benchmark de `PORTFOLIO_BENCHMARK`, en rendement total comme
          `/portfolio/benchmark`, converti par le change de `/history` ;
        - le XIRR de `/summary`, relu et non recalculé
          (`money_weighted`) : l'argent pondéré reste servi par un seul
          endroit.

        `as_of` n'existe que pour figer la séance dans un test.
        """
        cutoff = as_of or last_closed_session_date()
        history = await self.get_portfolio_history(db, until=cutoff)
        transactions = await self._load_transactions(db)
        flows, flow_reason, _ = typed_portfolio_cash_flows(transactions)

        symbol = PORTFOLIO_BENCHMARK["symbol"]
        benchmark_meta = {
            "symbol": symbol,
            "name": PORTFOLIO_BENCHMARK["name"],
            "currency": PORTFOLIO_BENCHMARK["currency"],
        }
        points = history.get("points") or []
        money_weighted = await self._money_weighted_block(db)

        if flow_reason is not None or not points:
            payload = build_performance(
                [],
                [],
                as_of=cutoff,
                benchmark_closes={},
                fx_series={},
                benchmark=benchmark_meta,
                estr=None,
                money_weighted=money_weighted,
                mirr_finance_rate=mirr_finance_rate,
                mirr_reinvestment_rate=mirr_reinvestment_rate,
            )
            payload["unavailable_reason"] = (
                flow_reason
                or history.get("unavailable_reason")
                or payload.get("unavailable_reason")
            )
            payload["history_source"] = _history_source(history)
            payload["fx_source"] = FX_SOURCE_YFINANCE
            payload["bridge"] = bridge_unavailable(payload["unavailable_reason"])
            payload["active_contribution"] = contribution_unavailable(
                payload["unavailable_reason"]
            )
            payload["session_check"] = settled_session(
                [], cutoff, benchmark_closes={},
                line_missed=lambda *_: None, benchmark_missed=lambda *_: None,
            )
            return payload

        first = date.fromisoformat(points[0]["date"])
        period = history.get("period_requested") or period_covering((cutoff - first).days)
        try:
            rows = await self.yfinance.get_history(symbol, period=period, interval="1d")
        except Exception as e:  # noqa: BLE001 — même défaut amont que /benchmark
            logger.warning("Performance : benchmark %s indisponible : %s", symbol, e)
            rows = []
        fx_raw = await self.fx.get_eurusd_daily_series(period)
        estr = await _load_estr(ecb, first - timedelta(days=14))
        benchmark_closes = parse_closes(rows)
        fx_series = {date.fromisoformat(d): r for d, r in (fx_raw or {}).items()}

        # D91-2 : les deux TWR à la MÊME séance. Les deux côtés sont des
        # clôtures ; une séance où une ligne ou l'indice attend la sienne alors
        # que sa place a coté sort de toute la comparaison (TWR, pont,
        # contribution), au lieu de composer l'une contre un report de l'autre.
        zones = await self._stale_tail_zones(points)
        mic = PORTFOLIO_BENCHMARK["exchange_calendar"]
        check = await asyncio.to_thread(
            settled_session,
            points,
            cutoff,
            benchmark_closes=benchmark_closes,
            line_missed=lambda ticker, last, day: missed_sessions(last, day, zones.get(ticker)),
            benchmark_missed=lambda last, day: exchange_missed(mic, last, day),
        )
        if check["settled_session"] is not None:
            cutoff = date.fromisoformat(check["settled_session"])

        payload = await asyncio.to_thread(
            build_performance,
            points,
            flows,
            as_of=cutoff,
            benchmark_closes=benchmark_closes,
            fx_series=fx_series,
            benchmark=benchmark_meta,
            estr=estr,
            money_weighted=money_weighted,
            mirr_finance_rate=mirr_finance_rate,
            mirr_reinvestment_rate=mirr_reinvestment_rate,
        )
        payload["history_source"] = _history_source(history)
        payload["fx_source"] = FX_SOURCE_YFINANCE
        payload["bridge"] = await self._bridge_block(
            payload, points, transactions, ecb, first=first, cutoff=cutoff
        )
        payload["active_contribution"] = await self._active_contribution_block(
            payload, points, transactions, cutoff=cutoff,
            benchmark_closes=benchmark_closes, benchmark_fx=fx_series,
        )
        payload["session_check"] = check
        return payload

    async def _stale_tail_zones(
        self, points: Sequence[Mapping[str, Any]], depth: int = MAX_CARRY_FORWARD_DAYS
    ) -> dict[str, str | None]:
        """Fuseau de la place de chaque ligne reportée en fin de courbe.

        `get_info`, caché 7 jours : un appel au plus par ligne reportée sur les
        `depth` derniers points, et aucun quand la fin de courbe est fraîche.
        """
        tickers = sorted({t for p in points[-depth:] for t in (p.get("stale_lines") or [])})
        infos = await asyncio.gather(
            *(load_quote_metadata(self.yfinance, resolve_quote_ticker(t)) for t in tickers)
        )
        return {t: info.get("exchangeTimezoneName") for t, info in zip(tickers, infos)}

    async def _bridge_block(
        self,
        payload: Mapping[str, Any],
        points: Sequence[Mapping[str, Any]],
        transactions: Sequence[Mapping[str, Any]],
        ecb: Any,
        *,
        first: date,
        cutoff: date,
    ) -> dict[str, Any]:
        """Le pont du TWR servi (lot 18-1), ou sa raison.

        Les entrées sont relues par `_history_inputs`, le chemin même de la
        courbe (séries en cache derrière) ; le pont vérifie qu'il redonne la
        courbe et le TWR servis, et se refuse sinon.
        """
        if payload.get("unavailable_reason") is not None:
            return bridge_unavailable(payload["unavailable_reason"])
        orders = [
            tx
            for tx in transactions
            if str(tx.get("transaction_type", "")).upper() in ("BUY", "SELL")
        ]
        inputs = await self._history_inputs(orders, cutoff)
        ecb_rates = None
        if ecb is not None:
            try:
                raw = await ecb.get_eurusd_reference_rates(first - timedelta(days=14), cutoff)
            except Exception as e:  # noqa: BLE001 — le pont reste servi sans le fixing
                logger.warning("Pont : fixing BCE indisponible : %s", e)
                raw = None
            ecb_rates = {date.fromisoformat(d): r for d, r in (raw or {}).items()} or None
        curve = {
            date.fromisoformat(p["date"]): float(p["value_eur"])
            for p in points
            if date.fromisoformat(p["date"]) <= cutoff
        }
        return await asyncio.to_thread(
            build_bridge,
            transactions,
            inputs["closes"],
            inputs["fx"],
            splits=inputs["splits"],
            currencies=inputs["currencies"],
            curve=curve,
            served_twr_pct=payload["twr"]["cumulative_pct"],
            ecb_rates=ecb_rates,
        )

    async def _active_contribution_block(
        self,
        payload: Mapping[str, Any],
        points: Sequence[Mapping[str, Any]],
        transactions: Sequence[Mapping[str, Any]],
        *,
        cutoff: date,
        benchmark_closes: Mapping[date, float],
        benchmark_fx: Mapping[date, float],
    ) -> dict[str, Any]:
        """La contribution de chaque ligne à l'écart avec l'indice (lot 19-1).

        Les lignes sont valorisées sur `_history_inputs`, comme le pont ;
        l'indice sur les clôtures et le change que `build_performance` vient
        de lire, donc la chaîne même de l'indice servi. Le bloc redonne les
        deux TWR servis et leur écart, ou se refuse.
        """
        if payload.get("unavailable_reason") is not None:
            return contribution_unavailable(payload["unavailable_reason"])
        bench = payload.get("benchmark") or {}
        if bench.get("unavailable_reason") is not None or bench.get("twr_cumulative_pct") is None:
            return contribution_unavailable(REASON_CONTRIBUTION_NO_BENCHMARK)
        orders = [
            tx
            for tx in transactions
            if str(tx.get("transaction_type", "")).upper() in ("BUY", "SELL")
        ]
        inputs = await self._history_inputs(orders, cutoff)
        curve = {
            date.fromisoformat(p["date"]): float(p["value_eur"])
            for p in points
            if date.fromisoformat(p["date"]) <= cutoff
        }
        return await asyncio.to_thread(
            build_active_contribution,
            transactions,
            inputs["closes"],
            inputs["fx"],
            splits=inputs["splits"],
            currencies=inputs["currencies"],
            curve=curve,
            benchmark_closes=benchmark_closes,
            benchmark_fx=benchmark_fx,
            benchmark_currency=bench.get("currency") or "EUR",
            served_twr_pct=payload["twr"]["cumulative_pct"],
            served_benchmark_twr_pct=bench["twr_cumulative_pct"],
        )

    async def _money_weighted_block(self, db: AsyncSession | PortfolioReads) -> dict[str, Any]:
        """Le XIRR tel que `/summary` le sert — relu, jamais recalculé ici.

        **Il sert aussi les DEUX termes dont le MIRR a besoin et que lui seul
        connaît** : `terminal_value_eur` (la valeur terminale que le XIRR a
        réellement escomptée, c'est-à-dire `totals.current_value_eur`) et
        `xirr_valuation_date` (la date des PRIX, décidée par
        `priced_valuation_date`). Le MIRR les LIT ici au lieu de les refaire.

        Ce n'est pas une précaution de style : mesuré le 2026-10-09, la valeur
        terminale de `/summary` vaut **312,8709884526533 €** (prix de marché)
        et le dernier point de la courbe de `/history` **312,87099623420823 €**
        (clôtures). Deux nombres à 7,8e-6 € l'un de l'autre, donc deux nombres
        qu'aucune relecture ne distinguerait — et un MIRR bâti sur le second
        reposerait sur une valeur terminale que le XIRR n'a jamais vue.
        """
        note = (
            "XIRR et MIRR = rendements PONDÉRÉS PAR L'ARGENT, valorisés aux "
            "prix de marché de l'instant ; le MIRR sous une hypothèse de "
            "réinvestissement EXPLICITE, le XIRR sans aucune. Le TWR est "
            "pondéré par le TEMPS et arrêté à la dernière séance close. Les "
            "TROIS ne mesurent pas la même chose, ne se réconcilient pas et "
            "ne se classent pas."
        )
        keys = (
            "xirr",
            "xirr_unavailable_reason",
            "xirr_valuation_date",
            "xirr_window_days",
            "xirr_day_count",
            "xirr_horizon_warning",
            "xirr_first_cash_flow",
        )
        try:
            totals = (await self.get_portfolio_summary(db)).get("totals") or {}
        except Exception as e:  # noqa: BLE001
            logger.warning("Performance : XIRR de /summary indisponible : %s", e)
            return {
                "source": "/portfolio/summary",
                "note": note,
                **{key: None for key in keys},
                "xirr_unavailable_reason": "summary_unavailable",
                "terminal_value_eur": None,
            }
        return {
            "source": "/portfolio/summary",
            "note": note,
            **{key: totals.get(key) for key in keys},
            # La valeur terminale du calcul pondéré par l'argent, servie sous
            # son RÔLE et non sous son nom de total : dans `money_weighted`,
            # `current_value_eur` se lirait comme une duplication du total de
            # `/summary`, alors que c'est le dernier FLUX du XIRR.
            # Une ligne non valorisée : ce flux est inconnu, comme pour le XIRR.
            "terminal_value_eur": (
                None if totals.get("unpriced_lines") else totals.get("current_value_eur")
            ),
        }

    @staticmethod
    def _priced_day_from_summary(summary: dict[str, Any], *, fallback: date) -> date:
        """Relit `xirr_valuation_date` du `/summary` déjà calculé.

        Un seul endroit décide de la date des prix — `priced_valuation_date`,
        appelée par `/summary` — et le benchmark la LIT plutôt que de la
        refaire. Deux implémentations de la même règle divergeraient le jour où
        l'une des deux traite un cas de plus, et rien dans les deux payloads ne
        le signalerait : le delta serait simplement faux.
        """
        raw = (summary.get("totals") or {}).get("xirr_valuation_date")
        if not raw:
            return fallback
        try:
            return date.fromisoformat(str(raw))
        except (TypeError, ValueError):
            return fallback

    @staticmethod
    def _pct(numerator: float | None, denominator: float | None) -> float | None:
        if numerator is None or not denominator:
            return None
        return numerator / denominator

    async def get_portfolio_summary(
        self, db: AsyncSession | PortfolioReads, *, valuation_date: date | None = None
    ) -> dict[str, Any]:
        """Construit le résumé complet du portefeuille en EUR.

        `valuation_date` n'existe que pour **figer le jour dans un test** : le
        XIRR est un taux annualisé dont la fenêtre s'allonge à chaque appel, et
        une assertion sur 171 jours ne tiendrait pas demain. La production ne le
        passe jamais et prend la date UTC du jour.
        """
        as_of_day = valuation_date or datetime.now(timezone.utc).date()
        transactions = await self._load_transactions(db)
        # Les quantites saisies sont dans la base du jour de l'ordre ; les prix
        # servis plus bas sont post-split. Sans ce plan, une ligne splittee
        # sortirait divisee par son ratio (mesure : 12,28 $ au lieu de 49,11 $).
        # Les mouvements de TRÉSORERIE sont écartés de la COLLECTE, pas
        # seulement du calcul. `CASH` est un ticker conventionnel qui ne cote
        # nulle part : demander ses splits — ce que faisait la version
        # précédente — et maintenant son calendrier de dividendes, c'est un
        # aller-retour réseau garanti sans réponse, sur chaque appel de la
        # page.
        #
        # Liste BLANCHE (`SECURITY_TYPES`) et non `!= "DEPOSIT"` : avec la
        # liste noire, un `WITHDRAWAL` envoyait `CASH` chercher ses splits ET
        # son calendrier de dividendes, soit deux appels par page.
        tickers = [
            tx["ticker"]
            for tx in transactions
            if str(tx.get("transaction_type", "")).upper() in SECURITY_TYPES
        ]
        # Les deux calendriers en PARALLÈLE : ils tirent le même `.history`
        # côté yfinance, sous deux clés de cache distinctes, et les enchaîner
        # doublerait la latence à froid pour rien.
        unread: set[str] = set()
        splits, dividend_plan = await asyncio.gather(
            load_split_map(self.yfinance, tickers, unread),
            load_dividend_map(self.yfinance, tickers),
        )
        # Le brut dû est un montant par action à l'échelle d'aujourd'hui.
        dividend_plan.update(dict.fromkeys(unread))
        computed = compute_positions(transactions, splits=splits)
        sold = {
            tx["ticker"]
            for tx in transactions
            if str(tx.get("transaction_type", "")).upper() == "SELL"
        }
        for pos in computed["open_positions"] + computed["closed_positions"]:
            if pos["ticker"] not in unread:
                continue
            pos["split_adjusted"] = None
            # Le coût sorti par une vente dépend du facteur de chaque achat.
            if pos["ticker"] in sold:
                pos["realized_pnl_native"] = pos["realized_pnl_eur"] = None

        # Rapprochement par ticker, sur les transactions de CE ticker. Il
        # décide de `dividends_native` : `0.0` quand le calendrier prouve qu'il
        # n'y avait rien à toucher, `null` quand un détachement est tombé sur
        # une position détenue sans qu'aucune saisie ne lui réponde, et `null`
        # encore quand la source n'a pas répondu. Trois situations, trois
        # réponses — un `0` unique les confondait toutes.
        by_ticker: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for tx in transactions:
            if str(tx.get("transaction_type", "")).upper() not in SECURITY_TYPES:
                continue
            by_ticker[tx["ticker"]].append(tx)
        reconciliations = {
            ticker: reconcile_ticker(
                rows,
                dividend_plan.get(ticker),
                as_of=as_of_day,
                splits=splits.get(ticker),
            )
            for ticker, rows in by_ticker.items()
        }

        # Snapshot plutôt que taux nu : même valeur, plus son horodatage.
        # `/summary` valorise au marché du jour et doit pouvoir dire de quand
        # date ce marché — comme il le fait déjà ligne par ligne pour les prix
        # via `price_priced_at` depuis la PR #32.
        fx_snapshot = await self.fx.get_eurusd_snapshot()
        eurusd = fx_snapshot.get("rate")
        fx_as_of = fx_snapshot.get("as_of")
        usd_to_eur_now = FXService.usd_to_eur_rate(eurusd)
        # D80 : les seuls taux lus. Toute autre devise rend `None`, jamais le
        # taux du dollar — la saisie la refuse déjà (`TRANSACTION_CURRENCIES`).
        spot_to_eur = {"EUR": 1.0, "USD": usd_to_eur_now}

        open_positions: list[dict[str, Any]] = []
        totals = {
            "invested_eur": 0.0,
            "current_value_eur": 0.0,
            "capital_pnl_eur": 0.0,
            "dividends_eur": 0.0,
            "fx_effect_eur": 0.0,
            "total_pnl_eur": 0.0,
        }
        any_value = False

        for pos in computed["open_positions"]:
            ticker = pos["ticker"]
            # D271 : DEUX lectures de la même colonne, et elles ne servent pas
            # à la même chose. `currency` est normalisée parce qu'elle sert de
            # CLÉ dans `spot_to_eur`, qui ne porte que `EUR` et `USD`.
            # `devise_position` est la valeur BRUTE, parce que la comparaison à
            # la cotation se joue sur la CASSE : `GBp` et `GBP` ne diffèrent que
            # par une minuscule (D273). Normaliser avant de comparer effacerait
            # exactement ce qu'on cherche à voir.
            devise_position = pos["currency"]
            currency = (devise_position or "EUR").upper()
            qty = pos["quantity_held"]
            pru = pos["pru"]
            invested_native = pos["total_invested_native"]
            reconciliation = reconciliations.get(ticker, {})
            # LE MOTEUR NE DÉCIDE PLUS DU CHIFFRE SERVI. Il continue de
            # totaliser les transactions `DIVIDEND` (`dividends_received_native`)
            # — c'est un fait de la base, et `/risk` comme les tests s'en
            # servent — mais ce que `/summary` publie est le verdict du
            # rapprochement, seul à pouvoir distinguer un zéro mesuré d'une
            # ignorance.
            dividends_native = reconciliation.get(
                "dividends_native", pos["dividends_received_native"]
            )
            dividends_status = reconciliation.get("status", STATUS_UNKNOWN)

            weighted_buy_fx = 1.0 if currency == "EUR" else pos["weighted_fx_rate"]
            rate_now = spot_to_eur.get(currency)

            quote = await self._get_quote(ticker)
            price = quote["price"]
            split_reason = REASON_SPLIT_PLAN if ticker in unread else None
            if price is not None and split_reason is None:
                first_order = min(_as_date(tx["date"]) for tx in by_ticker[ticker])
                split_reason = await self._split_scale_reason(
                    ticker, quote, splits.get(ticker), first_order
                )
            # D271 — LA DEVISE DU PRIX CONTRE CELLE DE LA POSITION.
            #
            # `qty × price` est un montant dans la devise de la COTATION, servi
            # sous l'étiquette `currency`, celle des ORDRES. Les deux
            # coïncident sur les six lignes d'aujourd'hui, et rien ne le
            # vérifiait. `unknown` ne bloque PAS : la devise de cotation est un
            # confort de contrôle, pas une condition de service — une source
            # muette sur ce champ ne doit pas vider le portefeuille.
            statut_devise = currency_compare.compare(
                quote.get("quote_currency"), devise_position
            )
            devise_reason = (
                REASON_CURRENCY
                if statut_devise
                not in (currency_compare.MATCH, currency_compare.UNKNOWN)
                else None
            )
            valuation_reason = (
                split_reason
                if split_reason is not None
                else REASON_PRICE
                if price is None
                else devise_reason
                if devise_reason is not None
                else REASON_CURRENCY_MIXED
                if invested_native is None
                else REASON_FX
                if rate_now is None
                else None
            )
            if (
                price is not None
                and split_reason is None
                and devise_reason is None
                and invested_native is not None
            ):
                current_value_native: float | None = qty * price
                capital_pnl_native: float | None = current_value_native - invested_native
            else:
                current_value_native = None
                capital_pnl_native = None

            capital_pnl_pct = self._pct(capital_pnl_native, invested_native)
            dividend_yield_on_cost = self._pct(dividends_native, invested_native)
            # Deux termes, deux façons d'être inconnu. Un dividende `null`
            # rend le rendement total `null` lui aussi : ce n'est pas
            # « rendement sans les dividendes », c'est un rendement dont un
            # terme manque. Le front le recalculait avec des `?? 0`, et c'est
            # exactement ce que la doctrine `null ≠ 0` proscrit.
            total_return_native = (
                capital_pnl_native + dividends_native
                if capital_pnl_native is not None and dividends_native is not None
                else None
            )
            total_return_pct = self._pct(total_return_native, invested_native)

            # D271 : l'arithmétique d'origine est GARDÉE TELLE QUELLE sur une
            # ligne à devise unique — au bit près, donc aucun chiffre servi ne
            # bouge. Elle n'est remplacée que là où elle ne peut plus
            # s'appliquer : `invested_native` est `null` sur un mélange de
            # devises d'ordre, et `None × taux` lève. Le moteur sert alors
            # `cost_basis_eur`, converti achat par achat au change de son jour,
            # qui est exactement ce que cette multiplication reconstruisait.
            if invested_native is not None:
                invested_eur = (
                    invested_native * weighted_buy_fx
                    if weighted_buy_fx is not None
                    else None
                )
            else:
                invested_eur = pos.get("cost_basis_eur")

            current_value_eur: float | None = None
            fx_effect_eur: float | None = None
            capital_pnl_eur: float | None = None
            if current_value_native is not None and rate_now is not None:
                current_value_eur = current_value_native * rate_now
                if weighted_buy_fx is not None:
                    capital_pnl_eur = capital_pnl_native * weighted_buy_fx
                    fx_effect_eur = current_value_native * (rate_now - weighted_buy_fx)

            # D266 : les dividendes en euros viennent du MOTEUR, qui
            # convertit chacun au change de SON jour de paiement. Ils étaient
            # convertis ici au taux d'achat moyen pondéré de la ligne — le taux
            # d'une AUTRE opération, à une AUTRE date. Mesuré sur le
            # portefeuille réel le 2026-12-25 : **-1,58 % sur RIO, +1,71 % sur
            # EOG**, de signe opposé, donc un total faux de 0,004 € seulement
            # pour deux lignes fausses de 1,6 à 1,7 % chacune.
            #
            # Et la même réponse servait déjà l'autre chiffre : `all_lines` et
            # les flux du XIRR prennent `_fx_for(tx)` depuis toujours. RIO
            # valait 0,567884 € ici et 0,558888 € là, dans le même payload.
            # `dividends_native` peut être mis à `None` par le
            # rapprochement (détachement non saisi) alors que le moteur, qui ne
            # voit que les transactions, a légitimement compté 0,0 : le chiffre
            # en euros suit alors le natif, sinon la ligne servirait « 0,00 € de
            # dividendes » pour un détachement qu'on sait manquant.
            dividends_eur = (
                None if dividends_native is None else pos.get("dividends_received_eur")
            )

            # Le total EUR de la ligne : les TROIS termes, en euros.
            #
            # Il n'existait pas, et le front le recalculait avec des `?? 0`
            # (`PortfolioPage.jsx:146-150`), ce qui traite un terme MANQUANT
            # comme un terme NUL — la doctrine `null ≠ 0` prise à revers. Ici,
            # un seul terme absent rend le total `null` : on ne sait pas
            # combien vaut la ligne, et le dire est la seule réponse juste.
            #
            # À ne pas confondre avec `total_return_pct`, servi juste au-dessus
            # et qui reste ce qu'il est : un rendement en devise NATIVE, hors
            # effet de change. Mesuré sur le portefeuille réel, l'écart entre
            # les deux atteint 0,59 point sur RIO et -0,57 sur EOG. AIXA, ligne
            # en euros, est à 0,00 — c'est le contrôle qui prouve que l'écart
            # est bien le change et rien d'autre.
            total_pnl_eur = (
                capital_pnl_eur + dividends_eur + fx_effect_eur
                if None not in (capital_pnl_eur, dividends_eur, fx_effect_eur)
                else None
            )
            total_pnl_pct_eur = self._pct(total_pnl_eur, invested_eur)

            open_positions.append(
                {
                    "ticker": ticker,
                    "company": pos["company"],
                    "isin": pos["isin"],
                    "currency": currency,
                    # D271 — `currency` est celle des ORDRES, le prix est dans
                    # celle de la COTATION, et les deux sont servies côte à
                    # côte avec le statut de leur couple. `match` : les deux
                    # coïncident. `unknown` : la source n'a pas servi de devise
                    # de cotation, ce n'est PAS un accord mais ça ne bloque pas
                    # la valorisation. Tout autre statut met
                    # `valuation_unavailable_reason` et laisse les montants
                    # natifs à `null`.
                    "quote_currency": quote.get("quote_currency"),
                    "currency_status": statut_devise,
                    # Les devises d'ordre VUES sur la ligne. Plus d'une ⇒ les
                    # totaux natifs du moteur n'ont pas d'unité et sortent
                    # `null` ; les totaux en EUROS restent justes, chacun
                    # converti au change de son propre jour d'ordre.
                    "order_currencies": pos.get("order_currencies", []),
                    "currency_mixed": bool(pos.get("currency_mixed")),
                    "quantity": qty,
                    "pru_native": pru,
                    "current_price_native": price,
                    # Ce que vaut ce prix, dit par le payload : son horodatage,
                    # le champ dont il sort, et l'état du marché à la lecture.
                    # `/risk` valorise la même ligne à la clôture `as_of` et
                    # porte son propre `priced_at` — les deux chiffres peuvent
                    # différer, et chacun dit désormais lequel il est.
                    "price_priced_at": quote["priced_at"],
                    "price_source": quote["price_source"],
                    "market_state": quote["market_state"],
                    # Pourquoi `current_value_eur` est `null`. Plan de divisions
                    # non lu : quantité et PRU restent ceux des ordres.
                    "valuation_unavailable_reason": valuation_reason,
                    "invested_native": invested_native,
                    "current_value_native": current_value_native,
                    "capital_pnl_native": capital_pnl_native,
                    "capital_pnl_pct": capital_pnl_pct,
                    "dividends_native": dividends_native,
                    # `null` seul est muet : le lecteur ne sait pas s'il doit
                    # saisir un dividende oublié, ou si l'émetteur n'en verse
                    # simplement pas. Le statut nomme lequel des cas
                    # c'est, et le bloc de rapprochement le documente.
                    "dividends_status": dividends_status,
                    "dividends_reconciliation": reconciliation or None,
                    "dividend_yield_on_cost_pct": dividend_yield_on_cost,
                    "total_return_native": total_return_native,
                    "total_return_pct": total_return_pct,
                    "invested_eur": invested_eur,
                    "current_value_eur": current_value_eur,
                    "capital_pnl_eur": capital_pnl_eur,
                    "fx_effect_eur": fx_effect_eur,
                    "dividends_eur": dividends_eur,
                    # Les frais de la ligne, sortis de `cost_basis` où ils
                    # étaient additionnés au prix payé depuis le premier jour.
                    # `fees_pct_of_gross` est un quotient de SOMMES sur la
                    # ligne — jamais une moyenne de ratios d'ordres, cf.
                    # `compute_fee_summary`.
                    "fees_native": pos["fees_native"],
                    "fees_eur": pos["fees_eur"],
                    "gross_invested_native": pos["gross_invested_native"],
                    "gross_invested_eur": pos["gross_invested_eur"],
                    "fees_pct_of_gross": self._pct(
                        pos["fees_eur"], pos["gross_invested_eur"]
                    ),
                    "weighted_buy_fx": weighted_buy_fx,
                    "total_pnl_eur": total_pnl_eur,
                    "total_pnl_pct_eur": total_pnl_pct_eur,
                    # Déjà encaissé sur cette ligne, HORS de `total_pnl_eur`,
                    # qui porte sur ce qui reste. `0.0` : rien n'a été vendu.
                    "realized_pnl_native": pos["realized_pnl_native"],
                    "realized_pnl_eur": pos["realized_pnl_eur"],
                    # Rempli en seconde passe : le dénominateur est le total du
                    # portefeuille, qu'on ne connaît qu'une fois toutes les
                    # lignes valorisées.
                    "weight": None,
                    # Dit si LES QUANTITES de cette ligne ont ete remises dans
                    # la base du prix servi. Un lecteur qui compare `quantity`
                    # a son releve de courtier doit savoir pourquoi les deux
                    # different d'un facteur entier.
                    "split_adjusted": pos["split_adjusted"],
                }
            )

            if invested_eur is not None:
                totals["invested_eur"] += invested_eur
            if dividends_eur is not None:
                totals["dividends_eur"] += dividends_eur
            if current_value_eur is not None:
                any_value = True
                totals["current_value_eur"] += current_value_eur
            if capital_pnl_eur is not None:
                totals["capital_pnl_eur"] += capital_pnl_eur
            if fx_effect_eur is not None:
                totals["fx_effect_eur"] += fx_effect_eur

        closed_positions: list[dict[str, Any]] = []
        for pos in computed["closed_positions"]:
            currency = (pos["currency"] or "EUR").upper()
            # Une ligne fermée a touché des dividendes tant qu'elle était
            # ouverte : VOXR en porte 0,10 $. Le rapprochement s'y applique
            # donc à l'identique, et sa fenêtre de détention borne d'elle-même
            # les détachements à réclamer.
            reconciliation = reconciliations.get(pos["ticker"], {})
            dividends_native = reconciliation.get(
                "dividends_native", pos["dividends_received_native"]
            )
            dividends_status = reconciliation.get("status", STATUS_UNKNOWN)
            closed_positions.append(
                {
                    "ticker": pos["ticker"],
                    "company": pos["company"],
                    "isin": pos["isin"],
                    "currency": currency,
                    "realized_pnl_native": pos["realized_pnl_native"],
                    "realized_pnl_eur": pos["realized_pnl_eur"],
                    "dividends_native": dividends_native,
                    "dividends_status": dividends_status,
                    "dividends_reconciliation": reconciliation or None,
                    # Une ligne clôturée a payé des frais elle aussi — deux
                    # fois, à l'achat et à la vente. Les omettre ici ferait
                    # d'un total de frais un total des seules lignes encore
                    # ouvertes, c'est-à-dire l'inverse de ce qu'il mesure :
                    # 6,00 € sur les 11,99 € réels viennent de lignes fermées.
                    "fees_native": pos["fees_native"],
                    "fees_eur": pos["fees_eur"],
                    "gross_invested_native": pos["gross_invested_native"],
                    "gross_invested_eur": pos["gross_invested_eur"],
                    "split_adjusted": pos["split_adjusted"],
                    "status": "CLOSED",
                }
            )

        # Les lignes OUVERTES seulement. Le résultat depuis l'origine, lignes
        # vendues comprises, est `all_lines` plus bas (D131).
        #
        # Une ligne ouverte non valorisée rend ce total inconnu (D141) : sa
        # plus-value manquait au numérateur, son coût restait au dénominateur
        # et ses dividendes au numérateur. Livre factice, EOG +16 € sur 80 €
        # et AIXA 40 € sans cours : 13,33 % servis, ni les 20 % d'EOG ni le
        # résultat du livre. Même règle qu'`all_lines` et que le XIRR.
        unpriced_open = any(
            pos["current_value_eur"] is None for pos in open_positions
        )
        totals["total_pnl_eur"] = (
            None
            if unpriced_open
            else totals["capital_pnl_eur"]
            + totals["dividends_eur"]
            + totals["fx_effect_eur"]
        )
        totals["total_pnl_pct"] = self._pct(
            totals["total_pnl_eur"], totals["invested_eur"] or None
        )
        totals["total_pnl_unavailable_reason"] = (
            REASON_NO_VALUATION if unpriced_open else None
        )
        if not any_value:
            totals["current_value_eur"] = None
        # Toutes les ventes, y compris celles d'une ligne encore ouverte : sinon le
        # gain d'un allègement n'est ni dans ce total ni dans `total_pnl_eur`. Une
        # vente sans taux : le total des autres serait un total faux.
        realized = [
            pos["realized_pnl_eur"]
            for pos in computed["open_positions"] + computed["closed_positions"]
        ]
        totals["realized_pnl_eur"] = None if None in realized else sum(realized, 0.0)

        # Seconde passe : le poids d'une ligne demande le total, qui demande
        # toutes les lignes. Le dénominateur est `totals.current_value_eur`,
        # déjà servi — pas un total recalculé à part, sinon les deux
        # divergeraient le jour où l'un change de règle.
        #
        # Les poids sont ceux des PRIX LIVE de `/summary`. `/portfolio/risk`
        # sert les siens à la clôture `as_of` : mesuré le 2026-08-21 sur le même
        # portefeuille, l'écart va jusqu'à 0,90 point sur AIXA. Ce ne sont pas
        # deux versions d'un même chiffre, ce sont deux questions — et servir
        # celui de `/risk` dans un tableau valorisé au marché mélangerait les
        # deux valorisations que le dépôt sépare partout ailleurs.
        base = totals["current_value_eur"]
        unpriced = 0
        for line in open_positions:
            if line["current_value_eur"] is None:
                unpriced += 1
                continue
            line["weight"] = self._pct(line["current_value_eur"], base)

        # Le complément honnête du poids. Quand une ligne n'est pas valorisée,
        # elle sort du dénominateur : les poids restants somment toujours à 1,
        # mais sur un SOUS-ENSEMBLE, donc chacun est surévalué. Le compteur est
        # ce qui permet de le savoir — sans lui, une somme à 100 % sur trois
        # lignes de quatre se lit comme un portefeuille complet.
        totals["unpriced_lines"] = unpriced

        # Une ligne non valorisée rend le résultat inconnu ; plus aucune ligne
        # ouverte, et la valeur est bien 0,00 €.
        totals["all_lines"] = {
            **compute_all_lines_result(
                transactions,
                open_tickers={line["ticker"] for line in open_positions},
                current_value_eur=(
                    None if unpriced else (totals["current_value_eur"] or 0.0)
                ),
            ),
            # Seuls les dividendes SAISIS comptent, comme dans le XIRR. Ceux qui
            # sont détachés sans saisie manquent au total : leurs lignes sont
            # nommées, le détail est dans `dividends_reconciliation`.
            "lines_with_unrecorded_dividends": sorted(
                ticker
                for ticker, rec in reconciliations.items()
                if rec["missing_count"] or rec["pending_count"]
            ),
            "note": (
                "Ventes + dividendes saisis + valeur actuelle - achats, frais "
                "compris, chaque mouvement au change enregistré le jour de son "
                "opération. Ce n'est pas `total_pnl_eur` + `realized_pnl_eur` : "
                "il y manque les dividendes des lignes vendues. Le "
                "pourcentage porte sur le cumul des achats, argent réinvesti "
                "après une vente compris."
            ),
        }

        # Frais : l'agrégat se calcule sur les TRANSACTIONS, pas en sommant les
        # lignes. Les deux donnent le même total aujourd'hui, mais une ligne
        # dont le change est inconnu rendrait `fees_eur: None` et disparaîtrait
        # d'une somme de lignes ; sur les transactions, l'inconnu contamine
        # explicitement le total, qui devient `None` au lieu d'être trop petit.
        fees = compute_fee_summary(transactions)
        totals["fees_eur"] = fees["fees_eur"]
        totals["fees_by_currency"] = fees["fees_by_currency"]
        totals["gross_invested_eur"] = fees["gross_invested_eur"]
        totals["fees_pct_of_gross_invested"] = fees["fees_pct_of_gross_invested"]
        totals["orders"] = fees["orders"]
        totals["orders_with_fees"] = fees["orders_with_fees"]
        # L'ordre le plus cher en proportion, NOMMÉ à côté de l'agrégat qu'il ne
        # déforme pas. Le portefeuille réel en porte un à 3 829,50 % — vente
        # d'un résidu de 0,007 action pour 1,15 $ de commission. Réel, pas une
        # faute de saisie, et exactement le genre d'ordre qu'un DCA doit voir.
        totals["fees_worst_order"] = fees["worst_order"]
        # Ce que la friction a mangé du résultat. `None` si le P&L est nul ou
        # négatif : « les frais valent -240 % du P&L » ne se lit pas, et un P&L
        # négatif se compare à son montant, pas à un ratio de signe indécis.
        # Frais et résultat sur le MÊME périmètre, toutes les lignes : divisé
        # par les seules ouvertes, il sortait à 32,8 % au lieu de 37,0 % (D131).
        all_lines_pnl = totals["all_lines"]["pnl_eur"]
        totals["fees_pct_of_total_pnl"] = (
            fees["fees_eur"] / all_lines_pnl
            if fees["fees_eur"] is not None
            and all_lines_pnl is not None
            and all_lines_pnl > 0
            else None
        )

        # XIRR : le rendement pondéré par la DURÉE d'exposition, à côté de
        # `total_pnl_pct` qui traite un euro de mars comme un euro d'août.
        # Mesuré sur le portefeuille réel : 47,70 % contre 17,33 %, un facteur
        # 2,75. Les deux sont justes, ils ne répondent pas à la même question.
        #
        # La valeur finale est `current_value_eur` — le même chiffre que les
        # totaux servent juste au-dessus, jamais un total recalculé à part.
        # Sans valorisation (aucune ligne priceable), il n'y a pas de flux
        # terminal, donc pas de racine : `null` avec sa raison.
        flows, flow_reason, without_ncf = portfolio_cash_flows(transactions)
        # LA DATE DU XIRR EST CELLE DES PRIX, PAS CELLE DU CALENDRIER. Le
        # numérateur — la valeur terminale — est figé sur la dernière séance
        # close ; dater le dénominateur d'aujourd'hui ferait baisser le taux
        # d'un portefeuille immobile à chaque minuit (§8, -0,89 pt sur un
        # week-end). `priced_valuation_date` porte la règle et sa mesure.
        priced_day = priced_valuation_date(open_positions, fallback=as_of_day)
        if flow_reason is not None:
            xirr_block = {
                "xirr": None,
                "xirr_unavailable_reason": flow_reason,
                "xirr_window_days": None,
                "xirr_first_cash_flow": None,
                "xirr_cash_flows": 0,
                "xirr_valuation_date": priced_day.isoformat(),
                "xirr_day_count": None,
                "xirr_annualisation_caveat": None,
            }
        elif unpriced:
            # UNE ligne ouverte non valorisée suffit : le flux terminal est
            # inconnu. Calculer sans elle traiterait une position encore détenue
            # comme si elle ne valait rien — un chiffre plausible et faux. Même
            # règle qu'`all_lines` ; jusqu'à D137, il fallait qu'aucune ne le soit.
            xirr_block = {
                "xirr": None,
                "xirr_unavailable_reason": REASON_NO_VALUATION,
                "xirr_window_days": None,
                "xirr_first_cash_flow": None,
                "xirr_cash_flows": len(flows),
                "xirr_valuation_date": priced_day.isoformat(),
                "xirr_day_count": None,
                "xirr_annualisation_caveat": None,
            }
        else:
            # `current_value_eur` vaut `None` aussi quand il n'y a PLUS aucune
            # ligne ouverte : là, la valeur terminale est bien 0,00 € et le
            # XIRR reste calculable. Les deux cas se distinguent par la
            # présence de positions ouvertes, pas par le total.
            terminal = totals["current_value_eur"]
            if terminal is None:
                terminal = 0.0
            if flows:
                flows = flows + [(priced_day, terminal)]
            # D253 (F47) : LE cas que la mesure a corrigé. `xirr` n'est pas
            # quadratique — 400 passes de bissection sur tous les flux, donc un
            # coût strictement LINÉAIRE — mais il vaut 1,68 s à 15 000 flux, et
            # ces 1,68 s bloquent TOUTES les requêtes en vol, pas seulement
            # celle qui calcule. Mesuré : le retard maximal d'une requête
            # voisine passe de 1,699 s à 47 ms. Le remède est donc le thread,
            # jamais une réécriture de l'algorithme.
            xirr_block = await asyncio.to_thread(
                build_xirr_payload,
                flows,
                valuation_date=priced_day,
                # Un seul compteur : combien de montants ont dû être
                # reconstruits faute de colonne. `0` depuis `#75`, et c'est ce
                # `0` qui dit que le taux vient du relevé. Son jumeau
                # « combien reconstruits » a été retiré au §8, quand il ne
                # pouvait prendre qu'une valeur ; celui-ci porte ce sens-là.
                amounts_without_net_cash_flow=without_ncf,
            )
            if not flows:
                xirr_block["xirr_unavailable_reason"] = REASON_NO_CASH_FLOW
        totals.update(xirr_block)

        # Vue portefeuille du rapprochement. Les montants ne sont PAS
        # convertis : un dividende dû est dû dans sa devise, et le convertir au
        # spot du jour daterait de maintenant un montant détaché il y a deux
        # mois. Le détail par devise est la seule forme honnête d'un total qui
        # mélange USD et EUR.
        missing_by_currency: dict[str, float] = defaultdict(float)
        pending_by_currency: dict[str, float] = defaultdict(float)
        detachments = matched = missing = pending = 0
        lines_missing: list[str] = []
        lines_unknown: list[str] = []
        currency_of = {
            pos["ticker"]: (pos["currency"] or "EUR").upper()
            for pos in computed["open_positions"] + computed["closed_positions"]
        }
        for ticker, rec in sorted(reconciliations.items()):
            if rec["status"] == STATUS_UNKNOWN or rec["detachments"] is None:
                lines_unknown.append(ticker)
                continue
            currency = currency_of.get(ticker, "EUR")
            detachments += rec["detachments_count"]
            matched += rec["matched_count"]
            missing += rec["missing_count"]
            pending += rec["pending_count"]
            if rec["missing_count"]:
                lines_missing.append(ticker)
            for row in rec["detachments"]:
                if row["status"] == "missing":
                    missing_by_currency[currency] += row["gross_due_native"]
                elif row["status"] == "pending":
                    pending_by_currency[currency] += row["gross_due_native"]

        totals["dividends_reconciliation"] = {
            "detachments": detachments,
            "matched": matched,
            "missing": missing,
            "pending": pending,
            "lines_with_missing": lines_missing,
            "lines_unresolved": lines_unknown,
            "missing_gross_by_currency": dict(missing_by_currency),
            "pending_gross_by_currency": dict(pending_by_currency),
            # Le prix de l'honnêteté, écrit dans le payload : un détachement de
            # moins de 60 jours sans saisie est « non échu », pas « manquant ».
            # Un oubli réel reste donc invisible deux mois — l'alternative,
            # crier au bout d'une semaine, produirait une alerte fausse sur
            # chaque dividende en cours de règlement.
            "payment_window_days": PAYMENT_WINDOW_DAYS,
            # Les états ÉNUMÉRÉS, servis avec le payload. Un consommateur qui
            # devrait inférer l'état depuis la valeur (`null` ? `0.0` ?)
            # referait le raisonnement que ce chantier supprime — et le ferait
            # faux, puisque `null` couvre DEUX cas très différents.
            "dividends_status_values": dict(DIVIDENDS_STATUS_VALUES),
            "detachment_status_values": dict(DETACHMENT_STATUS_VALUES),
            "note": (
                "Les montants saisis sont NETS de retenue à la source ; le "
                "rapprochement sert le brut dû et le net saisi côte à côte et "
                "ne conclut jamais qu'un écart est une erreur. Mesuré : AIXA à "
                "73,2 % du brut, soit exactement 1 - 26,375 % (impôt allemand "
                "+ Soli)."
            ),
        }
        # `none_detached` n'est pas listé : c'est le cas nominal d'un émetteur
        # qui ne distribue pas, et une liste de tout ce qui va bien n'apprend
        # rien. Il reste lisible ligne par ligne dans `dividends_status`.
        _ = STATUS_NONE_DETACHED

        # Liquidités : calculées par poche de devise, et désormais SERVIES.
        #
        # Le solde était `null` par construction tant que des mouvements réels
        # n'avaient aucun type pour les porter. Les 46 transactions sont
        # maintenant rapprochées ligne à ligne avec le relevé du courtier, et
        # la garde n'a plus d'objet — cf. le docstring de `portfolio_cash` et
        # `docs/cash-served.md`. Mesuré au 2026-09-13 : poche EUR 130,00,
        # poche USD +0,0114 (un zéro mesuré), `cash_eur` 130,01 €.
        #
        # Le spot est INJECTÉ, et c'est `usd_to_eur_now` — exactement celui que
        # ce payload sert en `fx_rate_eurusd`, daté par `fx_as_of`. Un second
        # appel de change ici servirait deux taux différents dans le même
        # payload, à quelques secondes d'écart et sans que rien ne le dise.
        totals.update(compute_cash(transactions, usd_to_eur=usd_to_eur_now))

        totals["currency_exposure"] = compute_currency_exposure(open_positions)
        totals["concentration"] = compute_concentration(open_positions)

        # Le troisième axe de lecture des mêmes lignes, et le seul qui coûte
        # une requête — UNE, sur une colonne indexée, sans le moindre appel
        # réseau. Les deux autres blocs se calculent sur ce que le payload a
        # déjà en main ; le secteur vit dans `universe`, que `/summary` ne
        # touchait pas jusqu'ici.
        #
        # LES TROIS NE S'ADDITIONNENT PAS ET NE SE RECOUPENT PAS. Une même
        # ligne pèse dans sa devise, dans son poids et dans son secteur : ce
        # sont trois découpages du même euro, pas trois morceaux du
        # portefeuille. Mesuré le 2026-09-14, l'écart qui justifie le
        # troisième : `concentration` annonce 5,70 lignes effectives sur 6 —
        # « pratiquement équipondéré » — quand le sectoriel montre 43,90 % dans
        # un seul secteur contre 23,96 % pour la plus grosse ligne. Le HHI de
        # lignes ne peut pas le dire : il ignore que trois de ses six lignes
        # partagent un secteur. Le doublon `AIXA` / `AIXA.DE`, lui, est compté
        # par `concentration.by_isin` (v12).
        totals["sector_exposure"] = compute_sector_exposure(
            open_positions,
            await load_sector_map(db, [line["ticker"] for line in open_positions]),
        )

        return {
            "base_currency": "EUR",
            "shape_version": SUMMARY_SHAPE_VERSION,
            "fx_rate_eurusd": eurusd,
            # Provenance du change, additive : `fx_rate_eurusd` ne bouge pas.
            # `/portfolio/risk` expose les deux MÊMES champs pour sa source à
            # lui (ECB). Les deux taux diffèrent, c'est voulu, et c'est
            # désormais lisible dans les payloads plutôt que déductible.
            "fx_source": FX_SOURCE_YFINANCE,
            "fx_as_of": fx_as_of,
            # Copie : la constante est partagée par toutes les réponses, elle
            # ne doit pas pouvoir être mutée par un consommateur en aval.
            "pricing": dict(_PRICING),
            "open_positions": open_positions,
            "closed_positions": closed_positions,
            "totals": totals,
        }
