"""Endpoint REST `/api/v1/screener/global` — la présélection HORS US.

Décision : `docs/global-screener.md`. Mesure : `docs/phase0/global-screener.md`.

**CE N'EST PAS `/api/v1/screener`, ET C'EST VOLONTAIRE.** L'autre route est
servie à 100 % depuis Postgres, range une ligne par PAYS DU SIÈGE et filtre sur
les neuf ratios que NOUS calculons. Celle-ci interroge Yahoo au runtime, range
une ligne par RÉGION DE COTATION et filtre sur des champs Yahoo. Mesuré : notre
base met 4 474 lignes sous « Germany » quand Yahoo en met 72 587 sous
`region=de`, parce qu'il y range Francfort, Stuttgart, Munich et Xetra,
cross-cotations américaines comprises. Fondre les deux listes serait la fusion
muette que `metrics_source` existe pour empêcher.

Trois invariants de cette route, tous issus d'une mesure :

1. **Le périmètre est OBLIGATOIRE.** Sans région ni place, Yahoo rend 234 066
   lignes — son univers actions entier. La route refuse en 422 avant d'appeler.
2. **Aucun nom de champ ne vient de l'appelant.** Un nom inconnu de Yahoo
   n'est pas une erreur chez lui : c'est un filtre PERDU, et la réponse
   s'élargit au périmètre entier en 200. La table des critères est fermée.
3. **Aucun 500.** Une panne de cette API interne sort en 200 avec
   `unavailable_reason` nommée, ou en 503 quand la source est injoignable —
   jamais en 500 (back #130).
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from app.services.shariah_activities import fiche_exclusion
from app.services.sort_comparability import sort_comparability
from app.services.watchlist import SERIES_CONCURRENCY

from app.models.global_screener import (
    GlobalScreenerOptions,
    GlobalScreenerResponse,
)
from app.services.yahoo_global_screener import (
    CRITERIA,
    EXCHANGES_DECLARED_BUT_EMPTY,
    INDUSTRIES_DECLARED_BUT_EMPTY,
    PAGE_SIZE_MAX,
    REFUSED_CRITERIA,
    REGIONS_DECLARED_BUT_EMPTY,
    YahooGlobalScreener,
    live_exchanges,
    live_industries,
    live_regions,
    live_sectors,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/screener/global", tags=["screener"])

#: Les champs de tri acceptés. Yahoo VALIDE le champ de tri et refuse un nom
#: inconnu en `400 — sort field is not a field` : c'est le seul endroit de
#: cette API où un nom faux se voit. La liste reste fermée quand même, et
#: aucun de ses membres n'est un score — un screener présélectionne, il ne
#: classe pas par « qualité ».
SORT_FIELDS: dict[str, str] = {
    "symbol": "ticker",
    "market_cap": "intradaymarketcap",
    "price": "intradayprice",
    "volume": "dayvolume",
    "net_debt_to_ebitda": "netdebtebitda.lasttwelvemonths",
    "roe": "returnonequity.lasttwelvemonths",
    "pe": "peratio.lasttwelvemonths",
    "dividend_yield": "forward_dividend_yield",
}

#: Les noms de paramètres de requête ACCEPTÉS. Dérivé de `CRITERIA` plutôt que
#: recopié : deux listes du même fait divergeraient au premier ajout, et c'est
#: celle-ci qui décide ce qui part chez Yahoo.
#: D270 : les alias `_pct` des deux bornes dette / fonds propres. Ils ne sont
#: PAS des critères — ils se résolvent sur le critère homonyme avant tout appel
#: — donc ils n'entrent pas dans `CRITERIA`, qui décide ce qui part chez Yahoo.
#: Mais ils doivent être ACCEPTÉS, sinon la garde ci-dessous les refuse comme
#: des noms inconnus : mesuré, c'est exactement ce qu'elle a fait au premier
#: essai, et elle avait raison de le faire.
PCT_ALIASES: frozenset[str] = frozenset({
    "lt_debt_to_equity_pct_max",
    "total_debt_to_equity_pct_max",
})

ACCEPTED_QUERY_NAMES: frozenset[str] = frozenset({
    "region", "exchange", "sector", "industry",
    "limit", "offset", "sort", "order", "exclude_activities",
    *CRITERIA,
    *PCT_ALIASES,
})

#: Lot 3-3c : la page la plus longue que la vérification sur la fiche accepte.
#: Mesuré le 2026-12-28 (`docs/phase0/filtre-sectoriel-mondial.json`) : 125
#: lectures `.info` à froid en 7,31 s à huit en parallèle, 95e centile d'une
#: lecture 0,74 s. Cent lignes tiennent donc sous dix secondes à froid, loin du
#: délai de 20 s du front ; 250 en demanderaient une quinzaine.
ACTIVITY_CHECK_LIMIT_MAX = 100

SOURCE_UNAVAILABLE_DETAIL = (
    "Le screener mondial de Yahoo Finance est injoignable. C'est une API "
    "interne sans contrat : aucune valeur n'est servie à sa place."
)


def _service(request: Request) -> YahooGlobalScreener:
    """Le service, posé sur `app.state` au démarrage comme ses voisins."""
    service = getattr(request.app.state, "yahoo_global_screener", None)
    if service is None:  # pragma: no cover - câblage de `main`
        raise HTTPException(status_code=503, detail=SOURCE_UNAVAILABLE_DETAIL)
    return service


async def read_fiches(yfsvc: Any, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """La fiche yfinance de chaque ligne de la page, huit à la fois.

    `get_info` (cache 7 jours, TTL `profile`) : l'industrie d'une société ne
    bouge pas d'une semaine à l'autre. Une fiche qui ne répond pas est
    NOMMÉE (`unreadable_reason`) et la ligne reste servie : on ne retire pas
    une ligne faute d'information.
    """
    semaphore = asyncio.Semaphore(SERIES_CONCURRENCY)

    async def one(item: dict[str, Any]) -> dict[str, Any]:
        symbol = item["symbol"]
        entry = {"symbol": symbol, "name": item.get("name"),
                 "industry_key": None, "unreadable_reason": None}
        if yfsvc is None:
            entry["unreadable_reason"] = "yfinance_service_absent"
            return entry
        async with semaphore:
            try:
                info = await yfsvc.get_info(symbol)
            except Exception as e:  # noqa: BLE001 — nommée dans le bloc, jamais muette
                logger.warning("screener mondial : fiche %s illisible (%s)", symbol, type(e).__name__)
                entry["unreadable_reason"] = f"fiche_illisible:{type(e).__name__}"
                return entry
        if not info:
            entry["unreadable_reason"] = "fiche_vide"
        else:
            entry["industry_key"] = info.get("industryKey")
        return entry

    return list(await asyncio.gather(*(one(item) for item in items)))


def collect_bounds(values: dict[str, float | None]) -> dict[str, float]:
    """Les bornes réellement posées, dans l'ordre stable de `CRITERIA`."""
    return {
        name: float(values[name])
        for name in CRITERIA
        if values.get(name) is not None
    }


def validate_query_names(
    asked: list[str], accepted: frozenset[str]
) -> None:
    """Un paramètre REFUSÉ ou inconnu fait 422, il n'est jamais ignoré.

    C'est le même défaut que celui que tout ce module combat, et il serait
    ridicule de le reproduire chez nous : FastAPI ignore par défaut un
    paramètre de requête qu'il ne connaît pas. Un appelant qui écrirait
    `market_cap_min=2e9` — la première chose qu'on veut dans un screener
    mondial — recevrait une liste NON filtrée et n'aurait aucun moyen de le
    savoir. Mesure analogue, du côté de Yahoo : un nom de critère inconnu
    élargit la réponse au périmètre entier en statut 200.

    La borne refusée sort donc avec sa raison NOMMÉE, celle-là même que
    `/options` sert.
    """
    for name in asked:
        if name in accepted:
            continue
        reason = REFUSED_CRITERIA.get(name)
        if reason is not None:
            raise HTTPException(
                status_code=422,
                detail=(
                    f"`{name}` est une borne REFUSÉE par cette route : "
                    f"{reason}. Elle n'est pas ignorée en silence — c'est "
                    "précisément le défaut que cette route combat. Le détail "
                    "des refus est servi par "
                    "/api/v1/screener/global/options."
                ),
            )
        raise HTTPException(
            status_code=422,
            detail=(
                f"`{name}` n'est pas un paramètre de cette route. Un "
                "paramètre ignoré en silence rendrait une liste NON filtrée "
                "sans que l'appelant puisse le savoir. Paramètres acceptés : "
                "/api/v1/screener/global/options."
            ),
        )


def validate_scope(
    region: str | None,
    exchange: str | None,
    sector: str | None,
    industry: str | None,
) -> None:
    """Le périmètre, et ses refus NOMMÉS plutôt qu'un zéro muet.

    Une valeur déclarée par la bibliothèque et morte chez Yahoo est refusée
    ICI, en 422, et le message dit laquelle : la relayer rendrait `total: 0` en
    200, indistinguable d'une borne trop étroite.
    """
    if region is None and exchange is None:
        raise HTTPException(
            status_code=422,
            detail=(
                "Le périmètre est obligatoire : `region` ou `exchange`. Sans "
                "lui, la source rend 234 066 lignes, soit son univers actions "
                "entier — un annuaire, pas une présélection."
            ),
        )
    for name, value, live, dead in (
        ("region", region, live_regions(), REGIONS_DECLARED_BUT_EMPTY),
        ("exchange", exchange, live_exchanges(), EXCHANGES_DECLARED_BUT_EMPTY),
        ("sector", sector, live_sectors(), frozenset()),
        ("industry", industry, live_industries(), INDUSTRIES_DECLARED_BUT_EMPTY),
    ):
        if value is None:
            continue
        if value in dead:
            raise HTTPException(
                status_code=422,
                detail=(
                    f"`{name}={value}` est DÉCLARÉ par la bibliothèque et rend "
                    "zéro ligne chez Yahoo, en 200 et sans un mot. Refusé par "
                    "nom plutôt que servi comme un zéro muet. Valeurs qui "
                    f"répondent : /api/v1/screener/global/options."
                ),
            )
        if value not in live:
            raise HTTPException(
                status_code=422,
                detail=(
                    f"`{name}={value}` est inconnu de cette source. Valeurs "
                    "acceptées : /api/v1/screener/global/options."
                ),
            )


@router.get("", response_model=GlobalScreenerResponse)
async def screen_global(
    region: str | None = Query(
        None,
        description=(
            "Région de COTATION chez Yahoo, en deux lettres minuscules "
            "(`fr`, `jp`, `br`). 50 valeurs répondent ; la bibliothèque en "
            "déclare 59, et les 9 autres rendent zéro en 200 sans un mot — "
            "elles sont refusées par nom. Ce n'est PAS le pays du siège : "
            "`region=de` range Francfort, Stuttgart, Munich et Xetra, "
            "cross-cotations américaines comprises."
        ),
    ),
    exchange: str | None = Query(
        None,
        description=(
            "Code de place Yahoo (`PAR`, `LSE`, `JPX`, `SAO`). 74 valeurs "
            "répondent sur les 82 déclarées. Ce n'est PAS un MIC : aucune "
            "correspondance `mic` ↔ code Yahoo n'est mesurée, donc aucune "
            "n'est faite. `region` ou `exchange` est obligatoire."
        ),
    ),
    sector: str | None = Query(
        None, description="Secteur Yahoo, 11 valeurs, toutes vivantes."
    ),
    industry: str | None = Query(
        None,
        description=(
            "Industrie Yahoo. 89 libellés répondent ; 56 des 145 déclarés par "
            "la bibliothèque ont perdu leur ponctuation dans sa table "
            "(`Oil Gas Integrated` au lieu d'`Oil & Gas Integrated`) et "
            "rendent zéro — refusés par nom."
        ),
    ),
    net_debt_to_ebitda_min: float | None = Query(
        None, description="Dette nette / EBITDA, PLANCHER. Un rapport, sans unité."
    ),
    net_debt_to_ebitda_max: float | None = Query(
        None, description="Dette nette / EBITDA, PLAFOND. Un rapport, sans unité."
    ),
    total_debt_to_ebitda_max: float | None = Query(
        None, description="Dette totale / EBITDA, PLAFOND. Un rapport."
    ),
    total_debt_to_equity_max: float | None = Query(
        None,
        description=(
            "Dette totale / fonds propres, PLAFOND, **en POURCENTAGE** — "
            "mesuré 19,7825 sur 2222.SR, soit la même échelle que le "
            "`debtToEquity` de yfinance. Le `max_lt_debt_to_equity` de "
            "/api/v1/screener est un RAPPORT : les deux routes n'attendent pas "
            "le même nombre pour la même idée. D270 : préférer "
            "`total_debt_to_equity_pct_max`, qui dit son unité."
        ),
    ),
    lt_debt_to_equity_max: float | None = Query(
        None,
        description=(
            "Dette long terme / fonds propres, PLAFOND, **en POURCENTAGE** — 50 "
            "vaut 0,5×. D270 : nom conservé pour ne casser aucun appelant, mais "
            "`max_lt_debt_to_equity` de /api/v1/screener est un RAPPORT, donc les "
            "deux routes attendent des nombres à 100× près pour la même idée. "
            "Préférer `lt_debt_to_equity_pct_max`, qui dit son unité."
        ),
    ),
    lt_debt_to_equity_pct_max: float | None = Query(
        None,
        description=(
            "Dette long terme / fonds propres, PLAFOND, **en POURCENTAGE** — le "
            "même paramètre que `lt_debt_to_equity_max`, nommé. Donner les deux "
            "avec des valeurs différentes sort en 422."
        ),
    ),    total_debt_to_equity_pct_max: float | None = Query(
        None,
        description=(
            "Dette totale / fonds propres, PLAFOND, **en POURCENTAGE** — le même "
            "paramètre que `total_debt_to_equity_max`, nommé. D270 : les DEUX "
            "bornes dette/fonds propres reçoivent un alias, et pas seulement "
            "celle que la dette nommait. Les autres bornes en pourcentage de "
            "cette route (ROE, ROA, ROIC, marges, croissance, rendement) gardent "
            "leur nom : aucune ne COLLISIONNE avec un homonyme de /screener qui "
            "attendrait un rapport, et c'est la collision — pas le fait d'être un "
            "pourcentage — qui rend le nom dangereux. Renommer les neuf serait un "
            "changement d'API sans défaut mesuré derrière."
        ),
    ),
    ebit_interest_coverage_min: float | None = Query(
        None, description="EBIT / charges d'intérêts, PLANCHER. Un rapport."
    ),
    ebitda_interest_coverage_min: float | None = Query(
        None, description="EBITDA / charges d'intérêts, PLANCHER. Un rapport."
    ),
    roe_min: float | None = Query(
        None, description="Rentabilité des capitaux propres, PLANCHER, en pourcentage."
    ),
    roe_max: float | None = Query(
        None,
        description=(
            "Rentabilité des capitaux propres, PLAFOND, en pourcentage — "
            "écarte les artefacts à capitaux propres quasi nuls."
        ),
    ),
    roa_min: float | None = Query(
        None, description="Rentabilité de l'actif, PLANCHER, en pourcentage."
    ),
    roic_min: float | None = Query(
        None, description="Rentabilité du capital total, PLANCHER, en pourcentage."
    ),
    gross_margin_min: float | None = Query(
        None, description="Marge brute, PLANCHER, en pourcentage."
    ),
    net_margin_min: float | None = Query(
        None, description="Marge nette, PLANCHER, en pourcentage."
    ),
    ebitda_margin_min: float | None = Query(
        None, description="Marge d'EBITDA, PLANCHER, en pourcentage."
    ),
    current_ratio_min: float | None = Query(
        None, description="Liquidité générale, PLANCHER. Un rapport."
    ),
    current_ratio_max: float | None = Query(
        None, description="Liquidité générale, PLAFOND. Un rapport."
    ),
    quick_ratio_min: float | None = Query(
        None, description="Liquidité réduite, PLANCHER. Un rapport."
    ),
    pe_min: float | None = Query(
        None, description="Cours / bénéfice, PLANCHER. Un rapport."
    ),
    pe_max: float | None = Query(
        None,
        description=(
            "Cours / bénéfice, PLAFOND. Une BORNE, jamais une mesure servie : "
            "sur `exchange=SAU`, le maximum du critère vaut 1 411,96 quand le "
            "`trailingPE` de yfinance de la ligne de tête vaut 58,75."
        ),
    ),
    price_to_book_max: float | None = Query(
        None, description="Cours / actif net comptable, PLAFOND. Un rapport."
    ),
    ev_to_ebitda_max: float | None = Query(
        None, description="Valeur d'entreprise / EBITDA, PLAFOND. Un rapport."
    ),
    ev_to_sales_max: float | None = Query(
        None,
        description="Valeur d'entreprise / chiffre d'affaires, PLAFOND. Un rapport.",
    ),
    dividend_yield_min: float | None = Query(
        None, description="Rendement du dividende à terme, PLANCHER, en pourcentage."
    ),
    dividend_yield_max: float | None = Query(
        None, description="Rendement du dividende à terme, PLAFOND, en pourcentage."
    ),
    revenue_growth_1y_min: float | None = Query(
        None,
        description=(
            "Croissance du chiffre d'affaires sur DOUZE MOIS GLISSANTS, "
            "PLANCHER, en pourcentage. Ce n'est pas le `revenueGrowth` de "
            "yfinance, qui est trimestriel en glissement annuel : mesuré "
            "5,40540 contre 0,282 sur 2222.SR. Deux grandeurs, pas deux unités."
        ),
    ),
    eps_growth_1y_min: float | None = Query(
        None,
        description=(
            "Croissance du bénéfice par action DILUÉ sur douze mois glissants, "
            "PLANCHER, en pourcentage."
        ),
    ),
    ebitda_growth_1y_min: float | None = Query(
        None,
        description="Croissance de l'EBITDA sur douze mois glissants, en pourcentage.",
    ),
    limit: int = Query(
        50,
        ge=1,
        le=PAGE_SIZE_MAX,
        description=(
            "Taille de page. Plafond 250, mesuré : 251 rend "
            "`400 — size is too large` chez Yahoo, et la route borne avant "
            "d'appeler."
        ),
    ),
    offset: int = Query(
        0,
        ge=0,
        description=(
            "Décalage. Au-delà du total, Yahoo rend 0 ligne avec un `total` "
            "juste et un statut 200 ; la réponse porte alors "
            "`zero_reason: page_au_dela_du_total`."
        ),
    ),
    sort: str = Query(
        "market_cap",
        description=(
            "Champ de tri. Aucun n'est un score : cette route présélectionne, "
            "elle ne classe pas par qualité. **`market_cap` (le défaut) et "
            "`price` trient des MONTANTS, chacun dans la devise de sa ligne** — "
            "lire `sort_comparability` dans la réponse, qui dit combien d'unités "
            "la page mélange. Les autres champs sont des rapports, un compte "
            "d'actions ou une chaîne, donc comparables partout."
        ),
    ),
    order: str = Query("desc", pattern="^(asc|desc)$", description="`asc` ou `desc`."),
    exclude_activities: str | None = Query(
        None,
        pattern="^(msci|sp)$",
        description=(
            "Lot 3-3c. APRÈS la recherche, lit la fiche de chaque ligne de la "
            "page (`industryKey` de yfinance) et retire celles dont l'industrie "
            "est EN ENTIER une activité exclue par `msci` (MSCI Islamic, p. 4-5) "
            "ou `sp` (S&P Shariah, p. 6-7) : banques, assurance, tabac… Le "
            "screener mondial ne sait pas les écarter lui-même (ces industries "
            "y rendent zéro ligne). Chaque ligne retirée est NOMMÉE dans "
            "`activity_exclusion.removed` — une banque islamique est retirée "
            "avec les autres banques, l'exception publiée ne se lisant pas sur "
            "un libellé. Industries mixtes, fiches sans industrie ou illisibles : "
            "gardées et comptées, ce qui n'en fait pas des titres conformes. "
            f"`limit` au plus {ACTIVITY_CHECK_LIMIT_MAX} ; la page servie peut "
            "donc être plus courte que `limit`."
        ),
    ),
    request: Request = None,  # type: ignore[assignment]
    service: YahooGlobalScreener = Depends(_service),
) -> GlobalScreenerResponse:
    """Présélection mondiale, servie depuis le screener de Yahoo Finance.

    Les 85 critères de cette source sont FILTRABLES et jamais SERVABLES : une
    liste de champs demandée dans le corps de la requête est ignorée, et la
    réponse porte 82 clés de cotation de forme fixe dont aucune n'est le
    critère filtré. Les lignes servies ne portent donc que de la cotation, et
    `criterion_values_served` vaut `false` sur chaque réponse.

    Aucune borne MONÉTAIRE n'est acceptée : les montants de cette source sont
    dans la devise de l'émetteur (`7203.T` rend 33 826 197 733 376 en yens), et
    un seuil unique ne comparerait rien. Les bornes refusées sont servies en
    clair par `/api/v1/screener/global/options`.

    Mesure : `docs/phase0/global-screener.md`.
    """
    if request is not None:
        validate_query_names(list(request.query_params), ACCEPTED_QUERY_NAMES)
    validate_scope(region, exchange, sector, industry)
    # D270 : les alias `_pct` disent l'unité ; les noms nus restent pour les
    # appelants existants. Deux valeurs DIFFÉRENTES sortent en 422 plutôt que
    # d'en élire une — un alias qui choisit en silence est pire que pas d'alias.
    for nu, pct, valeur_nue, valeur_pct in (
        ("lt_debt_to_equity_max", "lt_debt_to_equity_pct_max",
         lt_debt_to_equity_max, lt_debt_to_equity_pct_max),
        ("total_debt_to_equity_max", "total_debt_to_equity_pct_max",
         total_debt_to_equity_max, total_debt_to_equity_pct_max),
    ):
        if (
            valeur_nue is not None
            and valeur_pct is not None
            and valeur_nue != valeur_pct
        ):
            raise HTTPException(
                status_code=422,
                detail=(
                    f"{nu} = {valeur_nue:g} et {pct} = {valeur_pct:g} : deux "
                    "valeurs différentes pour la même borne. Les deux sont en "
                    "POURCENTAGE ; n'en donner qu'un seul."
                ),
            )
    if lt_debt_to_equity_pct_max is not None:
        lt_debt_to_equity_max = lt_debt_to_equity_pct_max
    if total_debt_to_equity_pct_max is not None:
        total_debt_to_equity_max = total_debt_to_equity_pct_max

    if exclude_activities is not None and limit > ACTIVITY_CHECK_LIMIT_MAX:
        raise HTTPException(
            status_code=422,
            detail=(
                f"`exclude_activities` lit la fiche de chaque ligne : `limit` au "
                f"plus {ACTIVITY_CHECK_LIMIT_MAX} (mesuré : 125 fiches en 7,3 s "
                f"à froid), {limit} demandé."
            ),
        )
    if sort not in SORT_FIELDS:
        raise HTTPException(
            status_code=422,
            detail=(
                f"`sort={sort}` est inconnu. Valeurs acceptées : "
                f"{', '.join(sorted(SORT_FIELDS))}."
            ),
        )
    # Énuméré à la main plutôt que lu dans `locals()` : un paramètre renommé
    # doit casser ici, pas disparaître en silence du filtre envoyé.
    bounds = collect_bounds({
        "net_debt_to_ebitda_min": net_debt_to_ebitda_min,
        "net_debt_to_ebitda_max": net_debt_to_ebitda_max,
        "total_debt_to_ebitda_max": total_debt_to_ebitda_max,
        "total_debt_to_equity_max": total_debt_to_equity_max,
        "lt_debt_to_equity_max": lt_debt_to_equity_max,
        "ebit_interest_coverage_min": ebit_interest_coverage_min,
        "ebitda_interest_coverage_min": ebitda_interest_coverage_min,
        "roe_min": roe_min,
        "roe_max": roe_max,
        "roa_min": roa_min,
        "roic_min": roic_min,
        "gross_margin_min": gross_margin_min,
        "net_margin_min": net_margin_min,
        "ebitda_margin_min": ebitda_margin_min,
        "current_ratio_min": current_ratio_min,
        "current_ratio_max": current_ratio_max,
        "quick_ratio_min": quick_ratio_min,
        "pe_min": pe_min,
        "pe_max": pe_max,
        "price_to_book_max": price_to_book_max,
        "ev_to_ebitda_max": ev_to_ebitda_max,
        "ev_to_sales_max": ev_to_sales_max,
        "dividend_yield_min": dividend_yield_min,
        "dividend_yield_max": dividend_yield_max,
        "revenue_growth_1y_min": revenue_growth_1y_min,
        "eps_growth_1y_min": eps_growth_1y_min,
        "ebitda_growth_1y_min": ebitda_growth_1y_min,
    })
    out = await service.screen(
        region=region,
        exchange=exchange,
        sector=sector,
        industry=industry,
        bounds=bounds,
        limit=limit,
        offset=offset,
        sort_field=SORT_FIELDS[sort],
        sort_desc=order == "desc",
    )
    scope = {
        "region": region,
        "exchange": exchange,
        "sector": sector,
        "industry": industry,
    }
    if out.get("kind") != "ok":
        # Pas de 500, et pas une liste vide sans raison : la panne se NOMME.
        return GlobalScreenerResponse(
            items=[],
            total=None,
            limit=limit,
            offset=offset,
            page_size_max=PAGE_SIZE_MAX,
            scope=scope,
            scope_total=None,
            filters_applied=[],
            criteria_coverage=[],
            zero_reason=None,
            unavailable_reason=str(out.get("kind") or "unavailable"),
        )
    items = out["items"]
    activity_exclusion = None
    if exclude_activities is not None:
        yfsvc = getattr(request.app.state, "yfinance", None) if request is not None else None
        removed, activity_exclusion = fiche_exclusion(
            exclude_activities, await read_fiches(yfsvc, items)
        )
        items = [item for item in items if item["symbol"] not in removed]
    return GlobalScreenerResponse(
        items=items,
        activity_exclusion=activity_exclusion,
        total=out["total"],
        limit=limit,
        offset=offset,
        page_size_max=PAGE_SIZE_MAX,
        scope=scope,
        scope_total=out["scope_total"],
        filters_applied=out["filters_applied"],
        criteria_coverage=out["criteria_coverage"],
        # D270 : calculé sur les lignes RENDUES, et pas sur le nom du périmètre.
        # Un périmètre peut être mono-devise (`exchange=PAR`) ou en mélanger
        # quatre (`exchange=LSE`, mesuré) : la question ne se tranche pas avant
        # l'appel, parce que le tri a lieu chez la source.
        sort_comparability=sort_comparability(sort, items),
        zero_reason=out["zero_reason"],
    )


@router.get("/options", response_model=GlobalScreenerOptions)
async def options_global() -> GlobalScreenerOptions:
    """Les valeurs qui RÉPONDENT, et celles que la bibliothèque déclare à tort.

    Servir les deux listes côte à côte est le seul moyen, pour un appelant, de
    distinguer « cette place n'existe pas » de « cette place rend zéro en
    silence ». Les critères REFUSÉS sont servis avec leur raison : un refus
    qu'on ne lit nulle part se lit comme une fonction manquante.

    Aucun appel sortant : tout vient de la table de la bibliothèque et des
    listes MESURÉES de `docs/phase0/global-screener.md`.
    """
    return GlobalScreenerOptions(
        regions=live_regions(),
        exchanges=live_exchanges(),
        sectors=live_sectors(),
        industries=live_industries(),
        regions_declared_but_empty=sorted(REGIONS_DECLARED_BUT_EMPTY),
        exchanges_declared_but_empty=sorted(EXCHANGES_DECLARED_BUT_EMPTY),
        industries_declared_but_empty=sorted(INDUSTRIES_DECLARED_BUT_EMPTY),
        criteria=[
            {
                "criterion": name,
                "yahoo_field": criterion.yahoo_field,
                "operator": criterion.operator,
                "unit": criterion.unit,
                "label": criterion.label,
            }
            for name, criterion in CRITERIA.items()
        ],
        criteria_refused=[
            {"criterion": name, "unavailable_reason": reason}
            for name, reason in sorted(REFUSED_CRITERIA.items())
        ],
        page_size_max=PAGE_SIZE_MAX,
    )


__all__ = ["router", "SORT_FIELDS", "collect_bounds", "validate_scope"]
