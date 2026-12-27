"""Scores de qualité : récupération des entrées et cache (`/ticker/{s}/quality`).

La logique des scores est pure et vit dans `quality_scores`. Ce module ne fait
que rassembler ses trois entrées, toutes déjà servies ailleurs :

1. **`EDGARService.get_fundamentals_long`** — même gate de couverture (un
   émetteur hors `us-gaap`/`ifrs-full` lève `OutOfCoverageError`), même devise
   de présentation, même cache parsé. Aucune série n'est recalculée ici.
2. **`EDGARService.get_submissions`** — le code SIC, pour savoir si le Z
   d'origine (estimé sur des industriels) s'applique. Document déjà caché
   24 h pour `/filings`. Une panne rend `sic: null`, jamais une erreur, et
   `issuer.status: "unavailable"` qui la distingue d'un émetteur sans SIC.
3. **yfinance** — la clôture à la fin d'exercice et le plan de splits, pour la
   capitalisation du Z d'origine et le critère d'émission d'actions du
   Piotroski. Demandés SEULEMENT pour un émetteur domestique (10-K) : un 20-F
   cote en ADR, et prix × actions n'y a pas de sens. Une panne rend
   `market_data.status: "unavailable"` et ces deux entrées à null — le reste
   des scores est servi.

Le prix est la série `auto_adjust=False` : ajustée des splits, PAS des
dividendes. Un prix de capitalisation est un prix coté, pas un rendement total
(même arbitrage que `/portfolio/history`).
"""

from __future__ import annotations

import logging
from datetime import date
from typing import Any

from app.cache import Cache
from app.config import CACHE_TTL
from app.exceptions import HistoryTruncatedError, OutOfCoverageError, TickerNotFoundError
from app.services import quality_scores, relative_valuation, split_series

logger = logging.getLogger(__name__)

# Version de FORME du payload `/quality`, dans la clé de cache. Toute
# évolution de forme OU de contenu servi (formule, borne, garde) la bumpe :
# sans ça, un ticker déjà chaud servirait l'ancien calcul pendant tout le TTL.
# v2 : `cik_source` entre dans le payload — le CIK servi peut ne plus être
# celui de `company_tickers.json` (cf. `app/services/cik_resolution.py`), et un
# score qui ne nomme pas son entité est inutilisable. La forme change pour tous
# les émetteurs, le contenu pour les trois tickers substitués.
# v3 : le bloc `solvency` entre dans chaque exercice (R3-1).
# v4 : les fondamentaux lus passent en v10 (D72) : l'Altman Z 2012 de `MPWR`
# prenait une capitalisation de 794 794 $, et le critère Piotroski « pas
# d'émission » sortait −99,9 % puis +107 239 %. La clé de 24 h l'aurait gardé.
# v5 : les fondamentaux lus passent en v11 (D73) : le bilan 2025 de `MPWR`
# était celui du 31/03/2025, et sa capitalisation prise au cours de ce jour.
# v6 : une réponse sans prix ne vit plus 24 h et nomme l'amputation (D136).
# v7 : `issuer` porte `status` et `reason`, et une panne de la SEC sur le SIC
# ne vit plus 24 h (D138).
# v8 : le jour d'une division, un prix pris dans une série déjà divisée qui ne
# porte pas encore sa division est refusé (D144) ; `split_check` entre.
# v9 : les fondamentaux lus passent en v14 (D160) : l'Altman Z de Boeing prenait
# ses actions émises, 219,8 Md$ de capitalisation fin 2025 pour 170,5.
# v10 : un 10-K sans nombre de clôture ne reçoit plus la raison des 20-F (D169).
# v11 : les fondamentaux lus passent en v16 (D224) : Domino's était servi à −0,1
# fois l'EBITDA de dette nette pour 4,5 déposé.
# v12 : les fondamentaux lus passent en v17 (D226) : Snap-on n'avait aucun
# critère de Piotroski, son exercice 2025 étant rangé en 2026.
# v13 : les fondamentaux lus passent en v18 (D224-2) : la dette de Wolfspeed était
# comptée deux fois.
# v14 (R107) : trois blocs de plus par exercice -- zmijewski, springate,
# grover. La forme du payload change, donc tout emetteur deja chaud aurait
# servi un payload SANS les trois pendant les 24 h du TTL.
QUALITY_CACHE_VERSION = "v14"

PRICE_SOURCE = "yfinance"
PRICE_SERIES = "close_split_adjusted_only"
SPLITS_ONLY_STATUS = "splits_only"


def _domestic_filer(fundamentals: dict[str, Any]) -> bool:
    """Vrai si le dernier point d'actions en circulation vient d'un 10-K."""
    series = (
        ((fundamentals or {}).get("concepts") or {}).get("shares_outstanding_end") or {}
    ).get("series") or []
    if not series:
        return False
    return str(series[0].get("form") or "") in quality_scores.DOMESTIC_ANNUAL_FORMS


def _share_count_reason(fundamentals: dict[str, Any]) -> str:
    """Pourquoi aucun prix n'est demandé : déposant étranger, ou nombre absent (D169).

    Une série VIDE passait pour un 20-F : `TTAN`, `V` (aucun point) et `BA`
    (retiré par D160) sont des déposants 10-K.
    """
    if not relative_valuation.is_domestic_filer(fundamentals):
        return "no_domestic_share_count"
    check = (fundamentals.get("coverage") or {}).get("issued_shares_check") or {}
    if check.get("withheld"):
        return quality_scores.ISSUED_SHARES_FILED
    return "no_period_end_share_count"


def _closes(records: Any) -> list[tuple[str, float]]:
    out: list[tuple[str, float]] = []
    for rec in records or []:
        when = rec.get("Date") or rec.get("Datetime") or rec.get("index")
        close = rec.get("Close")
        if when is None or close is None:
            continue
        try:
            close = float(close)
        except (TypeError, ValueError):
            continue
        if close != close or close <= 0:  # NaN ou prix absurde
            continue
        out.append((str(when)[:10], close))
    return out


def _history_splits(records: Any) -> list[tuple[str, float]]:
    """Le plan de splits porté par la série elle-même (`Stock Splits`).

    Pas `get_splits` (D136) : yfinance y rend un plan vide pendant une panne et
    partiel le jour d'une division (2 amputés sur 5), gardé 24 h. Croisé avec un
    historique revenu entre-temps, il fausserait la capitalisation du rapport de
    la division. Mesuré égal à `get_splits` sur quatre titres entiers. Colonne
    absente : `KeyError`, jamais « aucun split ».
    """
    return _splits({rec["Date"]: rec["Stock Splits"] for rec in records if rec["Stock Splits"]})


def _splits(raw: Any) -> list[tuple[str, float]]:
    out: list[tuple[str, float]] = []
    for when, ratio in (raw or {}).items():
        try:
            out.append((str(when)[:10], float(ratio)))
        except (TypeError, ValueError):
            continue
    return out


def _classified(fundamentals: dict[str, Any]) -> bool:
    concepts = (fundamentals or {}).get("concepts") or {}
    return any(
        ((concepts.get(name) or {}).get("series") or [])
        for name in ("assets_current", "liabilities_current")
    )


async def load_market(symbol: str, fundamentals: dict[str, Any], yfsvc: Any) -> dict[str, Any]:
    """Bloc de marché pour `quality_scores`. Ne lève jamais.

    Deux cas sans aucun appel : un bilan non classé (banque, assureur — ni Z
    ni Piotroski ne leur sont servis, JPM chargeait 46 ans de cours pour rien)
    et un émetteur sans nombre d'actions domestique (`_share_count_reason`).
    """
    if not _classified(fundamentals):
        return {"status": "not_requested", "reason": "unclassified_balance_sheet",
                "source": PRICE_SOURCE}
    if not _domestic_filer(fundamentals):
        return {"status": "not_requested", "reason": _share_count_reason(fundamentals),
                "source": PRICE_SOURCE}
    return await load_prices(symbol, yfsvc)


def market_ttl(market: dict[str, Any], family: str, issuer: dict[str, Any] | None = None) -> int:
    """Durée de cache d'une réponse bâtie sur ce bloc de marché (D136).

    Tout `unavailable` est tenu pour passager, « introuvable » compris : réseau
    coupé, yfinance rend une série vide, que `get_history` lit ainsi. Un code
    SIC que la SEC n'a pas rendu l'est aussi (D138) : gardé 24 h, il privait le
    titre de son Altman Z d'origine la SEC revenue.
    """
    missed = market["status"] == "unavailable" or (issuer or {}).get("status") == "unavailable"
    return CACHE_TTL["input_unavailable" if missed else family]


async def load_splits_only(symbol: str, yfsvc: Any) -> dict[str, Any]:
    """Le plan des divisions SEUL, sans base de prix (D277).

    La dilution n'a besoin d'aucun prix : elle rapporte deux nombres
    d'actions datés de leurs dépôts, et le plan sert uniquement à les
    remettre dans la même base. Or `relative_value._load_market`
    court-circuite tout le bloc de marché pour un déposant NON DOMESTIQUE
    — faute de ratio d'ADR, aucun multiple n'est possible — et ce
    court-circuit emportait le plan avec lui. **20 des 50 émetteurs du
    panel de référence** perdaient `shares.change_pct` pour une raison qui
    ne la concerne pas.

    Le statut est `splits_only` et NON `loaded` : tout ce qui lit un prix
    teste `status == "loaded"` et continue donc de refuser, sans qu'aucun
    de ces sites n'ait à changer. C'est la propriété qu'on cherche — un
    statut neuf qui ne peut pas être pris pour une base de prix. Le refus
    des multiples, lui, ne tenait déjà PAS à ce court-circuit : il est posé
    une seconde fois sur la FORME du dépôt dans `market_value_for_year`.

    **La règle de refus D144 n'est PAS appliquée ici, et c'est mesurable,
    pas supposé.** Ses deux règles ne se déclenchent que sur une division
    POSTÉRIEURE à la dernière clôture de la série (règle « plan ») ou au
    dernier jour échangé (règle « cotation ») : dans les deux cas la
    division est plus récente que n'importe quel rapport annuel déjà
    déposé. Le facteur de dilution, lui, se calcule entre DEUX dates de
    dépôt passées. Une division que la série ne porte pas encore ne peut
    donc pas entrer dans l'intervalle. Refuser le plan sur cette règle
    coûterait la dilution de tous les déposants étrangers pour un défaut
    qui ne touche que la capitalisation du jour.

    Un historique tronqué, lui, refuse : un plan amputé est un plan faux,
    et il l'est sur des années passées.
    """
    if yfsvc is None:
        return {"status": "unavailable", "reason": "price_source_not_configured",
                "source": PRICE_SOURCE}
    try:
        history = await yfsvc.get_history(symbol, period="max", auto_adjust=False)
        splits = _history_splits(history)
    except HistoryTruncatedError as e:
        logger.info("%s", e)
        return {"status": "unavailable", "reason": "split_plan_truncated",
                "source": PRICE_SOURCE}
    except Exception as e:  # noqa: BLE001
        logger.info("Plan des divisions indisponible pour %s : %s", symbol, e)
        return {"status": "unavailable", "reason": "price_source_unavailable",
                "source": PRICE_SOURCE}
    return {
        "status": SPLITS_ONLY_STATUS,
        "reason": None,
        "source": PRICE_SOURCE,
        "splits": splits,
    }


async def load_prices(symbol: str, yfsvc: Any) -> dict[str, Any]:
    """Clôtures, devise et plan de splits. Ne lève jamais ; partagé avec `relative_value`."""
    if yfsvc is None:
        return {"status": "unavailable", "reason": "price_source_not_configured",
                "source": PRICE_SOURCE}
    try:
        info = await yfsvc.get_info(symbol)
        history = await yfsvc.get_history(symbol, period="max", auto_adjust=False)
        splits = _history_splits(history)
    except HistoryTruncatedError as e:
        # La source a répondu : ce n'est pas une panne (D134).
        logger.info("%s", e)
        return {"status": "unavailable", "reason": "price_history_truncated",
                "source": PRICE_SOURCE}
    except Exception as e:  # noqa: BLE001
        logger.info("Prix indisponibles pour %s : %s", symbol, e)
        return {"status": "unavailable", "reason": "price_source_unavailable",
                "source": PRICE_SOURCE}
    closes = _closes(history)
    if not closes:
        return {"status": "unavailable", "reason": "no_price_history",
                "source": PRICE_SOURCE}
    quote, events, unreadable = await _split_check_inputs(symbol, yfsvc)
    refused = split_series.refusal(history, quote, events)
    if refused is not None:
        logger.info("Prix refusé pour %s : série divisée avant de porter sa division (%s)",
                    symbol, refused["rule"])
        return {"status": "unavailable", "reason": "split_not_yet_in_price_series",
                "source": PRICE_SOURCE, "split_check": {"status": "refused", **refused}}
    return {
        "status": "loaded",
        "reason": None,
        "source": PRICE_SOURCE,
        "price_series": PRICE_SERIES,
        "quote_currency": (info or {}).get("currency"),
        "history_start": closes[0][0],
        "history_end": closes[-1][0],
        "closes": closes,
        "splits": splits,
        # Pour `relative_valuation.market_cap_check` (D163), jamais servie telle quelle.
        "quote": quote,
        "split_check": (
            {"status": "unverifiable", "reason": unreadable}
            if unreadable else {"status": "consistent"}
        ),
    }


async def _split_check_inputs(symbol: str, yfsvc: Any) -> tuple[Any, Any, str | None]:
    """Cotation et plan des divisions pour `split_series` (D144). Ne lève jamais.

    Une lecture en panne laisse jouer l'autre règle, et la réponse le dit
    (`split_check.status: "unverifiable"`) : refuser tout prix sur une panne de
    la cotation priverait chaque titre de sa capitalisation pour un défaut vu
    le jour d'une division seulement. Le plan garde son cache de 6 h : depuis
    D140, il porte une division dès minuit à la place, 7 h 56 au moins avant
    qu'elle ne vaille, et la règle « cotation » couvre la nuit d'avant.
    """
    quote = events = unreadable = None
    try:
        quote = await yfsvc.get_quote_snapshot(symbol)
    except Exception as e:  # noqa: BLE001
        logger.info("Cotation illisible pour %s, D144 jugé sur le plan seul : %s", symbol, e)
        unreadable = "quote_unreadable"
    try:
        events = await yfsvc.get_split_events(symbol)
    except Exception as e:  # noqa: BLE001
        logger.info("Plan des divisions illisible pour %s, D144 jugé sur la cotation : %s",
                    symbol, e)
        unreadable = unreadable or "split_plan_unreadable"
    return quote, events, unreadable


async def load_issuer(symbol: str, edgar: Any) -> dict[str, Any]:
    """Code SIC depuis `submissions`. Ne lève jamais.

    `status` sépare la panne de l'absence (D138) : un index lu sans SIC et un
    émetteur hors de la table sont durables (`loaded`, `not_found`) ; toute
    autre erreur est une panne de la SEC (`unavailable`), dont la réponse ne vit
    que 600 s. Même partage que les comptes d'un pair dans `relative_value`.
    """
    try:
        submissions = await edgar.get_submissions(symbol)
    except (OutOfCoverageError, TickerNotFoundError) as e:
        logger.info("SIC absent pour %s : %s", symbol, e)
        return {"status": "not_found", "reason": "not_in_sec_submissions",
                "sic": None, "sic_description": None}
    except Exception as e:  # noqa: BLE001
        logger.info("SIC indisponible pour %s : %s", symbol, e)
        return {"status": "unavailable", "reason": "sec_submissions_unavailable",
                "sic": None, "sic_description": None}
    raw = (submissions or {}).get("sic")
    try:
        sic = int(raw) if raw not in (None, "") else None
    except (TypeError, ValueError):
        sic = None
    return {"status": "loaded", "reason": None, "sic": sic,
            "sic_description": (submissions or {}).get("sicDescription") or None}


#: Clé de cache du chemin SANS la SEC. Volontairement DISTINCTE de `quality` :
#: le payload n'est pas le même (pas de SIC, pas de Z d'origine, 4-5 exercices),
#: et deux sources sous une même clé feraient servir l'un pour l'autre selon
#: qui a chauffé l'entrée le premier.
#: v2 : le bloc `solvency` entre dans chaque exercice (R3-1).
#: v3 : `issuer` porte `status` et `reason` (D138), `not_requested` ici.
QUALITY_YF_CACHE_VERSION = "v3"


def market_block_without_sec(fundamentals: dict[str, Any]) -> dict[str, Any]:
    """Bloc de marché du chemin yfinance — AUCUN appel, et c'est mesuré.

    Le seul consommateur d'un prix dans `/quality` est l'Altman Z d'ORIGINE, et
    il exige en première condition le code SIC de la SEC : c'est la population
    d'estimation de 1968, et un émetteur sans dépôt SEC n'a pas de SIC. Charger
    une série de clôtures serait donc payer un appel pour un score qui sortira
    `null` de toute façon — la même économie que le bilan non classé, qui
    faisait charger 46 ans de cours à JPM pour rien.

    Ce que le bloc porte quand même, et qui vaut le détour : `share_basis`. La
    source retraite les nombres d'actions dans la base de splits du JOUR
    (mesuré sur NVDA), donc le critère « n'a pas émis d'actions » du Piotroski
    est calculable sans plan de splits — là où, sans cette déclaration, il
    sortait refusé au motif d'un *ratio ADR inconnu*, faux pour une cotation
    locale.
    """
    return {
        "status": "not_requested",
        "reason": "altman_z_requires_a_sec_sic_code",
        "source": PRICE_SOURCE,
        "share_basis": quality_scores.CURRENT_SPLIT_SHARE_BASIS,
        "quote_currency": (fundamentals or {}).get("quote_currency"),
        "reporting_currency": (fundamentals or {}).get("reporting_currency"),
        "currency_basis": (fundamentals or {}).get("currency_basis"),
    }


async def get_quality_without_sec(
    symbol: str,
    yfsvc: Any,
    years: int | None = None,
) -> dict[str, Any]:
    """Payload `/quality` d'une cotation sans dépôt SEC, caché 24 h.

    Huit familles de scores sur neuf sont servies (DuPont 3 et 5, ROIC,
    Piotroski, Altman Z″, Beneish, accruals de Sloan sous leurs deux formes) ;
    seul le Z d'ORIGINE sort `null`, faute de code SIC. La profondeur est celle
    de la source — 4 à 5 exercices — et elle est dans `coverage`.

    Le TTL est celui du chemin SEC (24 h) : les états yfinance sont eux-mêmes
    cachés 7 jours, et deux caches qui se superposent MULTIPLIENT leurs retards.
    """
    cache: Cache = yfsvc.cache
    key = Cache.build_key("quality_yf", symbol.upper(), QUALITY_YF_CACHE_VERSION)
    payload = await cache.get(key)
    if payload is None:
        fundamentals = await yfsvc.get_fundamentals_long(symbol)
        payload = quality_scores.compute_quality(
            fundamentals,
            market_block_without_sec(fundamentals),
            {"status": "not_requested", "reason": "no_sec_filings",
             "sic": None, "sic_description": None},
        )
        payload["source_kind"] = fundamentals.get("source_kind")
        payload["reporting_currency"] = fundamentals.get("reporting_currency")
        payload["quote_currency"] = fundamentals.get("quote_currency")
        payload["currency_basis"] = fundamentals.get("currency_basis")
        payload["fundamentals_coverage"] = fundamentals.get("coverage")
        payload["computed_at"] = date.today().isoformat()
        await cache.set(key, payload, CACHE_TTL["quality"])
    if years is not None:
        served = payload["years"][: max(years, 0)]
        payload = {
            **payload,
            "years": served,
            "coverage": {**payload["coverage"], "years_served": len(served)},
        }
    return payload


async def get_quality(
    symbol: str,
    edgar: Any,
    yfsvc: Any,
    years: int | None = None,
) -> dict[str, Any]:
    """Payload `/quality` d'un ticker, caché `quality` (24 h ; 10 min sans prix ni SIC).

    Le payload COMPLET est caché ; `years` ne fait que le couper à la sortie,
    pour ne pas multiplier les clés.
    """
    cache: Cache = edgar.cache
    key = Cache.build_key("quality", symbol.upper(), QUALITY_CACHE_VERSION)
    payload = await cache.get(key)
    if payload is None:
        fundamentals = await edgar.get_fundamentals_long(symbol)
        market = await load_market(symbol.upper(), fundamentals, yfsvc)
        issuer = await load_issuer(symbol, edgar)
        payload = quality_scores.compute_quality(fundamentals, market, issuer)
        payload["computed_at"] = date.today().isoformat()
        await cache.set(key, payload, market_ttl(market, "quality", issuer))
    if years is not None:
        served = payload["years"][: max(years, 0)]
        payload = {
            **payload,
            "years": served,
            "coverage": {**payload["coverage"], "years_served": len(served)},
        }
    return payload
