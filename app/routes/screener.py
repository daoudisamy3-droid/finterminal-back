"""Endpoints REST /api/v1/screener.

Servis 100 % depuis Postgres : zéro appel réseau externe au runtime.

Deux tables, deux natures — ne pas les confondre :

- `universe` (FinanceDatabase) est une couche de **DÉCOUVERTE**. Son GICS est
  approximé par la communauté et son `market_cap` est une CATÉGORIE textuelle,
  pas un montant. Aucune de ces valeurs ne doit alimenter un calcul.
- `financial_metrics` porte des **ratios calculés** depuis le bulk XBRL de la
  SEC, en interne (`scripts/refresh_bulk_facts.py`). Ceux-là sont des mesures.

La jointure est un LEFT JOIN : un émetteur sans métrique reste dans la liste
avec des `null`. Ce n'est qu'un filtre financier ACTIF qui l'écarte.
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy import case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.db.database import get_db
from app.db.models import FinancialMetrics, Universe
from app.models.universe import (
    ALL_SENTINEL,
    DEFAULT_COUNTRY,
    LIST_COLUMNS,
    MARKET_CAP_ORDER,
    SCREENER_DEFAULT_LIMIT,
    SCREENER_MAX_LIMIT,
    SEARCH_MAX_LENGTH,
    SECONDARY_VENUE_MICS,
    SYMBOL_ORDER,
    UNIVERSE_SOURCE,
    WHITELIST_MIC_US,
    MetricBounds,
    ScreenerOptions,
    ScreenerResponse,
    read_snapshot,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/screener", tags=["screener"])


# Colonnes financières remontées en vue liste. `LIST_COLUMNS` reste intacte :
# elle est partagée avec `/peers`, qui n'a pas à porter des ratios.
METRIC_LIST_COLUMNS = (
    FinancialMetrics.fiscal_year,
    FinancialMetrics.fiscal_period_end,
    FinancialMetrics.roe,
    FinancialMetrics.roa,
    FinancialMetrics.net_margin,
    FinancialMetrics.operating_margin,
    FinancialMetrics.lt_debt_to_equity,
    FinancialMetrics.current_ratio,
    FinancialMetrics.revenue_cagr_3y,
    FinancialMetrics.revenue_cagr_5y,
    FinancialMetrics.net_income_cagr_3y,
)

# Métriques triables et exposées dans `/options`.
SORTABLE_METRICS: dict[str, Any] = {
    "roe": FinancialMetrics.roe,
    "roa": FinancialMetrics.roa,
    "net_margin": FinancialMetrics.net_margin,
    "operating_margin": FinancialMetrics.operating_margin,
    "lt_debt_to_equity": FinancialMetrics.lt_debt_to_equity,
    "current_ratio": FinancialMetrics.current_ratio,
    "revenue_cagr_3y": FinancialMetrics.revenue_cagr_3y,
    "revenue_cagr_5y": FinancialMetrics.revenue_cagr_5y,
    "net_income_cagr_3y": FinancialMetrics.net_income_cagr_3y,
}


def _is_all(value: str | None) -> bool:
    """True si le paramètre neutralise explicitement son filtre."""
    return value is not None and value.strip().lower() == ALL_SENTINEL


def build_filters(
    *,
    sector: str | None,
    industry: str | None,
    country: str | None,
    exchange: str | None,
    mic: str | None,
    market_cap: str | None,
    include_delisted: bool,
) -> list[ColumnElement[bool]]:
    """Traduit les paramètres catégoriels en clauses WHERE.

    Deux défauts implicites, tous deux neutralisables par un paramètre explicite :
    `country=United States` et la whitelist de MIC US (`mic=all` ou `mic=OTCM`
    pour élargir). Les lignes délistées sont exclues sauf `include_delisted=true`.
    """
    filters: list[ColumnElement[bool]] = []

    if not include_delisted:
        filters.append(Universe.delisted.is_(False))

    if country and not _is_all(country):
        filters.append(Universe.country == country)

    if mic is None:
        filters.append(Universe.mic.in_(sorted(WHITELIST_MIC_US)))
    elif not _is_all(mic):
        filters.append(Universe.mic == mic.strip().upper())

    if sector and not _is_all(sector):
        filters.append(Universe.sector == sector)
    if industry and not _is_all(industry):
        filters.append(Universe.industry == industry)
    if exchange and not _is_all(exchange):
        filters.append(Universe.exchange == exchange.strip().upper())
    if market_cap and not _is_all(market_cap):
        filters.append(Universe.market_cap == market_cap)

    return filters


def build_metric_filters(bounds: dict[str, float | None]) -> list[ColumnElement[bool]]:
    """Traduit les bornes financières en clauses WHERE.

    **Un filtre financier actif exclut par construction les émetteurs qui n'ont
    pas la métrique.** En SQL, `roe > 15` ne matche jamais `NULL` : trois
    valeurs logiques, et `NULL > 15` vaut `UNKNOWN`, pas `TRUE`. C'est le
    comportement voulu et non un effet de bord — demander « ROE supérieur à
    15 % » ne peut pas légitimement rendre un émetteur dont le ROE est inconnu.
    C'est la doctrine `null ≠ 0` appliquée au filtrage : un ROE absent n'est pas
    un ROE nul, il est simplement hors de portée de la question posée.

    Corollaire à connaître avant de s'étonner d'un total qui chute : la
    couverture mesurée plafonne à 79,3 % (`roa`) et descend à 34,1 %
    (`net_income_cagr_3y`). Le premier filtre financier actif fait donc tomber
    le total bien plus que le second.
    """
    filters: list[ColumnElement[bool]] = []
    for name, value in bounds.items():
        if value is None:
            continue
        column, comparison = _METRIC_BOUNDS[name]
        filters.append(column >= value if comparison == "min" else column <= value)
    return filters


# Bornes exposées : uniquement celles qui portent une question de screening
# réelle. Pas de `min_lt_debt_to_equity` (« au moins tant de dette » n'est pas
# un critère de qualité), pas de `max_net_margin` ni de plafond de croissance.
# Trois plafonds SONT utiles : la dette (soutenabilité), le ROE (un ROE de
# 5 000 % vient de capitaux propres quasi nuls, pas d'une performance), et le
# ratio de liquidité (au-delà d'un certain niveau, c'est du capital qui dort).
_METRIC_BOUNDS: dict[str, tuple[Any, str]] = {
    "min_roe": (FinancialMetrics.roe, "min"),
    "max_roe": (FinancialMetrics.roe, "max"),
    "min_roa": (FinancialMetrics.roa, "min"),
    "min_net_margin": (FinancialMetrics.net_margin, "min"),
    "min_operating_margin": (FinancialMetrics.operating_margin, "min"),
    "max_lt_debt_to_equity": (FinancialMetrics.lt_debt_to_equity, "max"),
    "min_current_ratio": (FinancialMetrics.current_ratio, "min"),
    "max_current_ratio": (FinancialMetrics.current_ratio, "max"),
    "min_revenue_cagr_3y": (FinancialMetrics.revenue_cagr_3y, "min"),
    "min_revenue_cagr_5y": (FinancialMetrics.revenue_cagr_5y, "min"),
    "min_net_income_cagr_3y": (FinancialMetrics.net_income_cagr_3y, "min"),
}


def _escape_like(term: str) -> str:
    """Neutralise `%`, `_` et `\\` — sinon l'utilisateur pilote le motif SQL.

    Un `%` saisi dans la barre de recherche ne doit pas devenir un joker : il
    ferait rendre l'univers entier pour un caractère. Ce n'est pas une faille
    d'injection (SQLAlchemy paramètre la valeur), c'est un joker involontaire.
    """
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def build_search_filter(q: str | None) -> list[ColumnElement[bool]]:
    """Le symbole OU le nom contient le terme. Casse indifférente.

    `ILIKE '%terme%'` et non `= terme` : on cherche « aixtron » autant que
    « AIXA », et un porteur qui tape le début d'un nom doit trouver. C'est un
    parcours séquentiel sur `name`, qui n'est pas indexé — assumé et mesuré,
    cf. la note de latence dans la PR.
    """
    term = (q or "").strip()
    if not term:
        return []
    pattern = f"%{_escape_like(term)}%"
    return [
        or_(
            Universe.symbol.ilike(pattern, escape="\\"),
            Universe.name.ilike(pattern, escape="\\"),
        )
    ]


def build_relevance_order(q: str) -> list[Any]:
    """Classement par pertinence — c'est LUI qui rend la recherche utilisable.

    Le problème n'est pas de trouver, c'est de trouver EN PREMIER. Mesuré :
    « AIXTRON SE » occupe **17 lignes** de l'univers et Vox Royalty 3, dont
    aucune sous le symbole `VOXR` que le portefeuille détient. Sans
    classement, une société rend dix-sept réponses équivalentes.

    Quatre rangs, du plus au moins probable :

    0. le symbole EST le terme — `AIXA` tapé, `AIXA` rendu ;
    1. le symbole COMMENCE par le terme — `AIXA` attrape `AIXA.DE` ;
    2. le nom commence par le terme — « aixtron » attrape « AIXTRON SE » ;
    3. le reste, où le terme n'est qu'au milieu.

    Puis trois départages : les places secondaires allemandes passent après
    (35 466 lignes de doublons d'émetteurs, cf. `SECONDARY_VENUE_MICS`), le
    symbole le plus COURT d'abord — `AIXA.DE` avant `AIXAD.XC`, la cotation
    principale portant presque toujours le code le plus simple — et enfin
    `SYMBOL_ORDER`, sans quoi la pagination rendrait des doublons ou des trous.
    """
    term = q.strip()
    escaped = _escape_like(term)

    rank = case(
        (func.upper(Universe.symbol) == term.upper(), 0),
        (Universe.symbol.ilike(f"{escaped}%", escape="\\"), 1),
        (Universe.name.ilike(f"{escaped}%", escape="\\"), 2),
        else_=3,
    )
    secondary = case(
        (Universe.mic.in_(sorted(SECONDARY_VENUE_MICS)), 1),
        else_=0,
    )
    return [rank.asc(), secondary.asc(), func.length(Universe.symbol).asc(), SYMBOL_ORDER]


def build_order(sort: str | None, order: str) -> list[Any]:
    """Ordre de tri, toujours terminé par `symbol` — le déterminisme est le contrat.

    Sans départage stable, la pagination renverrait des doublons ou des trous
    entre deux pages dès que deux lignes partagent la valeur triée. Les `NULL`
    sortent en dernier dans les DEUX sens : une métrique absente n'est ni la
    plus petite ni la plus grande, elle n'est pas comparable.
    """
    if not sort:
        return [SYMBOL_ORDER]
    column = SORTABLE_METRICS[sort]
    direction = column.desc() if order == "desc" else column.asc()
    return [direction.nullslast(), SYMBOL_ORDER]


@router.get("", response_model=ScreenerResponse)
async def screen(
    q: str | None = Query(
        None,
        max_length=SEARCH_MAX_LENGTH,
        description=(
            "Recherche libre sur le symbole ou le nom, casse indifférente. "
            "Neutralise les deux défauts implicites : sans `q`, le screener "
            "borne à `country=United States` et aux places US ; avec `q`, il "
            "cherche dans tout l'univers, sans quoi `AIXA` ne rendrait rien."
        ),
    ),
    sector: str | None = Query(None, description="Secteur GICS approximé"),
    industry: str | None = Query(None, description="Industrie GICS approximée"),
    country: str | None = Query(
        None,
        description=(
            f"Pays du siège ; `{ALL_SENTINEL}` pour tous. Défaut sans `q` : "
            f"`{DEFAULT_COUNTRY}`. Avec `q`, le défaut tombe."
        ),
    ),
    exchange: str | None = Query(None, description="Code place (NYQ, NMS, FRA…)"),
    mic: str | None = Query(
        None,
        description=(
            "MIC de la place. Absent = places US "
            f"({', '.join(sorted(WHITELIST_MIC_US))}) ; `OTCM` pour l'OTC ; "
            f"`{ALL_SENTINEL}` pour toutes."
        ),
    ),
    market_cap: str | None = Query(
        None, description="Catégorie de capitalisation (« Large Cap »…), pas un montant"
    ),
    include_delisted: bool = Query(False, description="Inclure les sociétés délistées"),
    min_roe: float | None = Query(None, description="Rentabilité des capitaux propres, en %"),
    max_roe: float | None = Query(
        None, description="Plafond de ROE — écarte les artefacts à capitaux propres quasi nuls"
    ),
    min_roa: float | None = Query(None, description="Rentabilité de l'actif, en %"),
    min_net_margin: float | None = Query(None, description="Marge nette, en %"),
    min_operating_margin: float | None = Query(None, description="Marge opérationnelle, en %"),
    max_lt_debt_to_equity: float | None = Query(
        None, description="Plafond de dette long terme rapportée aux capitaux propres"
    ),
    min_current_ratio: float | None = Query(None, description="Plancher de liquidité générale"),
    max_current_ratio: float | None = Query(None, description="Plafond de liquidité générale"),
    min_revenue_cagr_3y: float | None = Query(None, description="Croissance du CA sur 3 ans, en %"),
    min_revenue_cagr_5y: float | None = Query(None, description="Croissance du CA sur 5 ans, en %"),
    min_net_income_cagr_3y: float | None = Query(
        None, description="Croissance du résultat net sur 3 ans, en %"
    ),
    sort: str | None = Query(
        None, description=f"Tri sur une métrique : {', '.join(sorted(SORTABLE_METRICS))}"
    ),
    order: str = Query("desc", pattern="^(asc|desc)$", description="Sens du tri"),
    limit: int = Query(SCREENER_DEFAULT_LIMIT, ge=1, le=SCREENER_MAX_LIMIT),
    offset: int = Query(0, ge=0),
    session: AsyncSession = Depends(get_db),
) -> ScreenerResponse:
    """Screening de l'univers d'actions, filtres catégoriels et financiers.

    Les filtres financiers **s'ajoutent** aux catégoriels sans les modifier :
    une requête sans borne financière rend exactement ce qu'elle rendait avant
    l'arrivée de `financial_metrics`.

    Attention au contrat des `null` : un filtre financier actif écarte les
    émetteurs qui n'ont pas la métrique (cf. `build_metric_filters`). C'est
    voulu — un ROE inconnu n'est pas un ROE de zéro.
    """
    if sort is not None and sort not in SORTABLE_METRICS:
        from fastapi import HTTPException

        raise HTTPException(
            status_code=422,
            detail=(
                f"tri inconnu : {sort}. "
                f"Valeurs acceptées : {', '.join(sorted(SORTABLE_METRICS))}"
            ),
        )

    # LES DEUX DÉFAUTS IMPLICITES TOMBENT DÈS QU'IL Y A UNE RECHERCHE, et
    # c'est la ligne sans laquelle la fonctionnalité paraîtrait cassée.
    #
    # Sans `q`, le screener borne à `country=United States` et aux places US :
    # deux défauts justes pour de la découverte sectorielle. Appliqués à une
    # recherche, ils rendent `q=AIXA` VIDE — AIXTRON est allemande et cote sur
    # XETR. Le premier réflexe serait de conclure que le symbole n'existe pas.
    #
    # Un `country` ou un `mic` explicitement fourni continue de s'appliquer :
    # c'est le DÉFAUT qui tombe, pas la possibilité de filtrer.
    searching = bool((q or "").strip())
    if searching:
        country = country if country is not None else ALL_SENTINEL
        mic = mic if mic is not None else ALL_SENTINEL
    elif country is None:
        country = DEFAULT_COUNTRY

    filters = build_search_filter(q)
    filters += build_filters(
        sector=sector,
        industry=industry,
        country=country,
        exchange=exchange,
        mic=mic,
        market_cap=market_cap,
        include_delisted=include_delisted,
    )
    filters += build_metric_filters(
        {
            "min_roe": min_roe,
            "max_roe": max_roe,
            "min_roa": min_roa,
            "min_net_margin": min_net_margin,
            "min_operating_margin": min_operating_margin,
            "max_lt_debt_to_equity": max_lt_debt_to_equity,
            "min_current_ratio": min_current_ratio,
            "max_current_ratio": max_current_ratio,
            "min_revenue_cagr_3y": min_revenue_cagr_3y,
            "min_revenue_cagr_5y": min_revenue_cagr_5y,
            "min_net_income_cagr_3y": min_net_income_cagr_3y,
        }
    )

    # LEFT JOIN, jamais INNER : sans borne financière active, la présence de la
    # jointure ne doit retirer aucune ligne de l'univers.
    #
    # `select_from(Universe).outerjoin(...)` est explicite à dessein. Laisser
    # SQLAlchemy inférer le FROM depuis les colonnes sélectionnées produit un
    # PRODUIT CARTÉSIEN silencieux entre les deux tables — il ne le signale
    # qu'en `SAWarning`, et le total explose sans qu'aucune requête n'échoue.
    join_clause = (FinancialMetrics.symbol == Universe.symbol)

    total = (
        await session.execute(
            select(func.count())
            .select_from(Universe)
            .outerjoin(FinancialMetrics, join_clause)
            .where(*filters)
        )
    ).scalar_one()

    rows = (
        (
            await session.execute(
                select(*LIST_COLUMNS, *METRIC_LIST_COLUMNS)
                .select_from(Universe)
                .outerjoin(FinancialMetrics, join_clause)
                .where(*filters)
                # Pertinence quand on cherche ET qu'aucun tri n'est demandé.
                # Un `sort=roe` explicite l'emporte : l'appelant a dit ce qu'il
                # voulait, et le lui reprendre au motif qu'il a aussi tapé un
                # terme serait décider à sa place.
                .order_by(
                    *(
                        build_relevance_order(q)
                        if searching and sort is None
                        else build_order(sort, order)
                    )
                )
                .limit(limit)
                .offset(offset)
            )
        )
        .mappings()
        .all()
    )

    snapshot_date, snapshot_source = await read_snapshot(session)
    metrics_snapshot, metrics_source = await read_metrics_snapshot(session)
    return ScreenerResponse(
        items=[dict(row) for row in rows],
        total=total,
        limit=limit,
        offset=offset,
        source=UNIVERSE_SOURCE,
        snapshot_date=snapshot_date,
        snapshot_date_source=snapshot_source,
        metrics_snapshot_date=metrics_snapshot,
        metrics_source_snapshot=metrics_source,
    )


async def read_metrics_snapshot(session: AsyncSession) -> tuple[Any, Any]:
    """Date d'ingestion du bulk et date de publication SEC de l'archive.

    Distinctes du snapshot de l'univers : les deux jeux se rafraîchissent
    indépendamment, en manuel. Les confondre masquerait un bulk périmé derrière
    un univers frais.
    """
    row = (
        await session.execute(
            select(
                FinancialMetrics.snapshot_date, FinancialMetrics.source_snapshot
            ).limit(1)
        )
    ).first()
    return (row[0], row[1]) if row else (None, None)


@router.get("/options", response_model=ScreenerOptions)
async def options(
    include_delisted: bool = Query(False, description="Inclure les sociétés délistées"),
    session: AsyncSession = Depends(get_db),
) -> ScreenerOptions:
    """Valeurs distinctes de chaque filtre, pour alimenter les dropdowns du front.

    Volontairement calculées sur l'univers entier, pas sur le défaut US : le
    front doit pouvoir proposer d'élargir au-delà du périmètre par défaut.

    Le bloc `metrics` rend les bornes RÉELLEMENT observées par ratio, avec le
    nombre d'émetteurs qui les portent : un curseur calibré sur des bornes
    théoriques proposerait des seuils que rien ne peut satisfaire.
    """
    scope = [] if include_delisted else [Universe.delisted.is_(False)]

    async def distinct(column: Any) -> list[str]:
        rows = (
            await session.execute(
                select(column).where(column.is_not(None), *scope).distinct()
            )
        ).scalars()
        return sorted(rows)

    market_caps = await distinct(Universe.market_cap)
    # Ordre métier (Mega -> Nano) plutôt qu'alphabétique : « Large » avant
    # « Micro » n'a aucun sens dans un dropdown de capitalisation.
    ordered_caps = [c for c in MARKET_CAP_ORDER if c in market_caps]
    ordered_caps += [c for c in market_caps if c not in MARKET_CAP_ORDER]

    # Les neuf agrégats en UNE requête, pas neuf. Chaque `select` séparé était
    # un aller-retour complet vers Postgres : mesuré, l'endpoint passe de
    # 1,16 s à ~0,7 s. Le reste du temps vient des six `distinct()` sur
    # `universe`, antérieurs à ce chantier — c'est là qu'il faudra creuser si
    # l'endpoint devient gênant.
    aggregates: list[Any] = []
    for column in SORTABLE_METRICS.values():
        aggregates += [func.min(column), func.max(column), func.count(column)]
    values = (await session.execute(select(*aggregates))).first()

    metric_bounds: dict[str, MetricBounds] = {}
    for index, name in enumerate(SORTABLE_METRICS):
        low, high, count = values[index * 3 : index * 3 + 3]
        metric_bounds[name] = MetricBounds(min=low, max=high, count=count or 0)

    snapshot_date, snapshot_source = await read_snapshot(session)
    metrics_snapshot, _ = await read_metrics_snapshot(session)
    return ScreenerOptions(
        sector=await distinct(Universe.sector),
        industry=await distinct(Universe.industry),
        country=await distinct(Universe.country),
        market_cap=ordered_caps,
        exchange=await distinct(Universe.exchange),
        mic=await distinct(Universe.mic),
        metrics=metric_bounds,
        source=UNIVERSE_SOURCE,
        snapshot_date=snapshot_date,
        snapshot_date_source=snapshot_source,
        metrics_snapshot_date=metrics_snapshot,
    )
