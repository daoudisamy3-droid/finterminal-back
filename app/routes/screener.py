"""Endpoints REST /api/v1/screener.

Servis 100 % depuis Postgres : zéro appel réseau externe au runtime.

QUATRE tables, quatre natures — ne pas les confondre :

- `universe` (FinanceDatabase) est une couche de **DÉCOUVERTE**. Son GICS est
  approximé par la communauté et son `market_cap` est une CATÉGORIE textuelle,
  pas un montant. Aucune de ces valeurs ne doit alimenter un calcul.
- `financial_metrics` porte des **ratios calculés** depuis le bulk XBRL de la
  SEC, en interne (`scripts/refresh_bulk_facts.py`). Ceux-là sont des mesures.
- `cvm_financial_metrics` porte les **mêmes neuf ratios**, calculés par le
  **même code** (`financial_metrics.compute_metrics`) depuis les CSV DFP de la
  CVM brésilienne (`scripts/refresh_cvm_bresil.py`). Périmètre DISJOINT du
  précédent : un émetteur brésilien n'a pas de CIK, donc aucune ligne SEC.
- `discovery_metrics` porte ce qui rend l'univers CHERCHABLE et qui manquait :
  la capitalisation en **montant**, le rendement du dividende, les scores de
  qualité pré-calculés, le classement SIC de la SEC et les achats groupés
  d'initiés (`scripts/refresh_discovery_metrics.py`). Des mesures aussi, mais
  de quatre sources et de quatre fraîcheurs différentes, d'où quatre dates de
  snapshot distinctes dans la réponse. **Elle reste entièrement SEC** : aucune
  capitalisation brésilienne n'est calculée.

Les TROIS jointures sont des LEFT JOIN : un émetteur sans métrique reste dans
la liste avec des `null`. Ce n'est qu'un filtre ACTIF sur ces colonnes qui
l'écarte — `null > 15` vaut `UNKNOWN`, pas `TRUE`. Combien de lignes du
périmètre sont dans ce cas est SERVI, dans
`financial_filters.rows_without_metrics_in_scope` : dire qu'une absence arrive
sans dire à quel point laissait lire « le critère est rare » là où il faut lire
« la question n'a pas pu être posée ».

DEUX SOURCES DE RATIOS NE SE FONDENT PAS EN SILENCE. Un `roe` SEC et un `roe`
CVM ne reposent pas sur les mêmes conventions — la CVM ne publie aucun « total
du passif », son `sga` est scindé en commercial et administratif, et son
`goodwill` manque chez les banques. Chaque ligne servie porte donc
`metrics_source`, qui NOMME la table qui l'a remplie, et la priorité est
**au niveau de la LIGNE, pas de la valeur** : une ligne qui a un enregistrement
SEC sert ses neuf ratios ET ses deux dates d'exercice depuis la SEC, `null`
compris ; une ligne qui n'en a pas les sert depuis la CVM. Jamais un `roe` SEC
à côté d'un `current_ratio` brésilien — ce serait la fusion muette que le dépôt
refuse. Recouvrement mesuré le 2026-09-19 en production : **ZÉRO ligne porte
les deux**, donc la règle n'arbitre rien aujourd'hui ; elle existe pour le jour
où une société brésilienne déposera aussi un 20-F.

DEUX COLONNES DE PLACE, `exchange` et `mic`, et les confondre a déjà coûté deux
fois. Mesuré le 2026-09-19 : 84 valeurs d'`exchange` pour 71 de `mic`, plus 347
lignes qui portent un `exchange` sans MIC. La relation est fonctionnelle dans ce
sens — aucun code `exchange` ne porte deux MIC — mais pas dans l'autre : `XLON`
porte `LSE` (3 391 lignes) ET `IOB` (786). D'où deux nombres qu'on lit souvent
l'un pour l'autre : `exchange = 'LSE'` fait **3 391** lignes, `mic = 'XLON'`
**4 177**. Le screener filtre sur les deux, séparément.
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import and_, case, func, literal, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app import config
from app.cache import Cache
from app.db.database import get_db
from app.db.models import (
    CvmFinancialMetrics,
    DiscoveryMetrics,
    FinancialMetrics,
    Universe,
)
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
    InsiderClusterResponse,
    MetricBounds,
    ScreenerOptions,
    ScreenerResponse,
    read_snapshot,
)
from app.services.market_cap_basis import capitalisation_basis
from app.services.discovery_metrics import SIC_DIVISIONS
from app.services.shariah_activities import (
    FINANCEDATABASE_LABELS,
    REVENUE_TOLERANCE,
    SOURCES as ACTIVITY_SOURCES,
    labels_naming,
)
from app.services.fama_french import (
    FF48_INDUSTRIES,
    FF48_SOURCE,
    ff48_facets,
    ff48_industry,
    ff48_ranges,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/screener", tags=["screener"])


# Les NEUF ratios, dans leurs DEUX tables. Deux dictionnaires nommés plutôt
# qu'une liste de couples : `/options` doit agréger chaque table SÉPARÉMENT,
# faute de quoi un `select` portant des colonnes des deux ferait inférer à
# SQLAlchemy un FROM sur les deux, donc le produit cartésien silencieux que ce
# module documente plus bas.
RATIO_NAMES: tuple[str, ...] = (
    "roe",
    "roa",
    "net_margin",
    "operating_margin",
    "lt_debt_to_equity",
    "current_ratio",
    "revenue_cagr_3y",
    "revenue_cagr_5y",
    "net_income_cagr_3y",
)

RATIO_COLUMNS_SEC: dict[str, Any] = {
    name: getattr(FinancialMetrics, name) for name in RATIO_NAMES
}
RATIO_COLUMNS_CVM: dict[str, Any] = {
    name: getattr(CvmFinancialMetrics, name) for name in RATIO_NAMES
}

# Codes de provenance servis dans `metrics_source`. Des codes machine stables,
# pas des libellés : c'est le consommateur qui traduit.
METRICS_SOURCE_SEC = "sec_xbrl"
METRICS_SOURCE_CVM = "cvm_dfp"


def served(sec_column: Any, cvm_column: Any) -> Any:
    """La colonne SEC si la ligne a un enregistrement SEC, sinon celle de la CVM.

    LA PRIORITÉ EST AU NIVEAU DE LA LIGNE, PAS DE LA VALEUR, et c'est toute la
    décision. Un `coalesce(fm.roe, cvm.roe)` serait plus court et servirait, sur
    une ligne présente des deux côtés, un `roe` brésilien dès que le `roe` SEC
    est `null` — donc un `roe` CVM à côté d'un `current_ratio` SEC, sous une
    seule étiquette de provenance. Les deux référentiels n'ont pas les mêmes
    conventions (pas de total du passif côté CVM, `sga` scindé, `goodwill`
    absent chez les banques) : mélanger leurs ratios dans une même ligne est
    exactement la fusion muette que le dépôt refuse.

    Le discriminant est donc la PRÉSENCE de la ligne SEC, jamais la valeur du
    ratio. Conséquence assumée : une ligne SEC dont le `roe` est `null` sert
    `null`, et non le `roe` brésilien qu'elle pourrait avoir. C'est le prix du
    « une ligne, une source », et `metrics_source` dit toujours laquelle.

    Recouvrement mesuré le 2026-09-19 en production : **0 ligne** porte à la
    fois un enregistrement `financial_metrics` et un `cvm_financial_metrics`
    (0 aussi avec `discovery_metrics`). La règle n'arbitre donc rien
    aujourd'hui ; elle est écrite maintenant parce qu'un ratio faux servi sous
    un nom juste ne se remarque pas.
    """
    return case((FinancialMetrics.symbol.is_not(None), sec_column), else_=cvm_column)


# LA PROVENANCE EST UN CHAMP SERVI, jamais une déduction du suffixe du symbole.
# `null` quand la ligne n'a de métrique dans aucune des deux tables : une
# provenance vide est alors la vérité, pas un oubli — et c'est cohérent avec les
# neuf ratios, nuls sur la même ligne.
METRICS_SOURCE = case(
    (FinancialMetrics.symbol.is_not(None), literal(METRICS_SOURCE_SEC)),
    (CvmFinancialMetrics.symbol.is_not(None), literal(METRICS_SOURCE_CVM)),
    else_=literal(None),
)

# Colonnes financières remontées en vue liste. `LIST_COLUMNS` reste intacte :
# elle est partagée avec `/peers`, qui n'a pas à porter des ratios — et qui ne
# sert donc ni ratio ni `metrics_source`, les deux absents ensemble.
#
# Les deux dates d'exercice suivent la MÊME règle de ligne que les ratios :
# dater un ratio brésilien avec la clôture d'un exercice SEC serait la moitié la
# plus discrète du mélange.
METRIC_LIST_COLUMNS = (
    served(FinancialMetrics.fiscal_year, CvmFinancialMetrics.fiscal_year).label(
        "fiscal_year"
    ),
    served(
        FinancialMetrics.fiscal_period_end, CvmFinancialMetrics.fiscal_period_end
    ).label("fiscal_period_end"),
    *(
        served(RATIO_COLUMNS_SEC[name], RATIO_COLUMNS_CVM[name]).label(name)
        for name in RATIO_NAMES
    ),
    METRICS_SOURCE.label("metrics_source"),
)

# Métriques triables, et la MÊME expression que la vue liste. Trier sur la
# colonne SEC nue remettrait toutes les lignes brésiliennes en `nullslast` :
# `sort=roe` sur un périmètre brésilien aurait rendu un ordre alphabétique en
# annonçant un classement par rentabilité.
SORTABLE_METRICS: dict[str, Any] = {
    name: served(RATIO_COLUMNS_SEC[name], RATIO_COLUMNS_CVM[name])
    for name in RATIO_NAMES
}


# --- Découverte : ce que le screener ne savait pas filtrer -------------------
#
# LA CAPITALISATION DEVIENT UN MONTANT, et c'était le premier obstacle.
# `universe.market_cap` est une CATÉGORIE textuelle — mesuré le 2026-09-18 sur
# la base de production : six libellés (« Nano Cap » 3 044, « Small Cap »
# 2 058, « Mid Cap » 1 288, « Micro Cap » 1 273, « Large Cap » 1 007, « Mega
# Cap » 90) et 797 lignes sans catégorie, sur les 9 557 du périmètre US par
# défaut. « Toutes les sociétés entre 2 et 10 Md$ » n'y est pas exprimable :
# la question tombe entre « Mid Cap » et « Large Cap », deux étiquettes dont
# le dataset ne publie aucune borne.
#
# La catégorie n'est PAS retirée. Elle couvre des lignes que le montant ne
# couvrira jamais — un émetteur sans dépôt XBRL n'a pas de nombre d'actions —
# et la remplacer aurait vidé un filtre déjà servi au front.
#
# `debt_to_market_cap` est une EXPRESSION et non une colonne, parce que ses
# deux termes viennent de deux étapes d'ingestion différentes : la dette du
# bulk trimestriel, la capitalisation du cours quotidien. Une colonne figée
# vieillirait à la vitesse de la plus lente des deux. Le `case` n'est pas une
# précaution de style : sans lui, une capitalisation à zéro fait lever Postgres
# en division par zéro au milieu d'une requête de screening.
DEBT_TO_MARKET_CAP = case(
    (
        DiscoveryMetrics.market_cap > 0,
        DiscoveryMetrics.total_debt / DiscoveryMetrics.market_cap,
    ),
    else_=None,
)

DISCOVERY_SORTABLE: dict[str, Any] = {
    "market_cap_usd": DiscoveryMetrics.market_cap,
    "dividend_yield": DiscoveryMetrics.dividend_yield,
    "debt_to_market_cap": DEBT_TO_MARKET_CAP,
    "piotroski": DiscoveryMetrics.piotroski,
    "altman_z2": DiscoveryMetrics.altman_z2,
    "roic": DiscoveryMetrics.roic,
    "insider_buyers": DiscoveryMetrics.insider_buyers,
}

# Tout ce sur quoi `sort=` est accepté. Deux dictionnaires et non un seul :
# `/options` agrège les bornes de chaque table SÉPARÉMENT, et mélanger les
# colonnes des deux dans un `select` sans FROM explicite produirait le produit
# cartésien silencieux que ce module documente déjà plus bas — 5 763 lignes de
# métriques × 6 985 de découverte, signalées en simple `SAWarning`.
ALL_SORTABLE: dict[str, Any] = {**SORTABLE_METRICS, **DISCOVERY_SORTABLE}

DISCOVERY_LIST_COLUMNS = (
    DiscoveryMetrics.market_cap.label("market_cap_usd"),
    DiscoveryMetrics.market_cap_status,
    DiscoveryMetrics.price,
    # D261 : la DEVISE du cours, sans quoi `price` et `market_cap_usd` se lisent
    # dans la même unité. Mesuré sur EQPA3.SA — cours 4,52 BRL, 2 204 620 569
    # actions, donc 9,96 Md BRL de produit, servi à côté d'une capitalisation de
    # 1,76 Md USD : le rapport des deux est 5,65, le taux BRL/USD. La colonne
    # existait et n'était pas servie.
    DiscoveryMetrics.price_currency,
    DiscoveryMetrics.price_date,
    DiscoveryMetrics.shares_outstanding,
    DiscoveryMetrics.shares_basis,
    DiscoveryMetrics.shares_as_of,
    # D261 : le facteur de splits qui sépare la BASE du nombre d'actions (celle
    # de son dépôt) de celle du cours (rétro-ajustée jusqu'à aujourd'hui).
    # `market_capitalization(close, shares, factor)` l'applique ; sans lui,
    # `price × shares_outstanding` n'est PAS `market_cap_usd`. L'ingestion
    # l'écrivait déjà en base, la route ne le servait pas.
    DiscoveryMetrics.split_factor_since_shares,
    # D261 : le taux qui ferme l'identité. Le commentaire de la colonne dit
    # qu'il est « celui qui se vérifie à la main depuis `price`,
    # `shares_outstanding` et `market_cap` » — il n'était servi nulle part.
    # Vérifié sur EQPA3.SA : 4,52 × 2 204 620 569 × 0,1769 = 1,76 Md $.
    # `null` sur les lignes américaines, qui ne convertissent rien : un `1.0` y
    # affirmerait une conversion qui n'a pas eu lieu.
    DiscoveryMetrics.market_cap_fx_rate,
    DiscoveryMetrics.market_cap_fx_rate_date,
    DiscoveryMetrics.market_cap_fx_source,
    DiscoveryMetrics.dividend_yield,
    DEBT_TO_MARKET_CAP.label("debt_to_market_cap"),
    DiscoveryMetrics.piotroski,
    DiscoveryMetrics.piotroski_criteria_evaluated,
    DiscoveryMetrics.altman_z2,
    DiscoveryMetrics.roic,
    DiscoveryMetrics.sic,
    DiscoveryMetrics.sic_description,
    DiscoveryMetrics.sic_division,
    DiscoveryMetrics.insider_buyers,
    DiscoveryMetrics.insider_window_start,
    DiscoveryMetrics.insider_window_end,
)

# Les colonnes de `/screener/insider-cluster-buys`, au niveau du MODULE et
# non dans la fonction : c'est ce qui rend leur accord avec
# `InsiderClusterItem` vérifiable par un test. La version précédente les
# déclarait dans le corps de la route, et `market_cap_status` y manquait —
# le modèle promettait donc un champ que la requête ne demandait pas.
INSIDER_CLUSTER_COLUMNS = (
    Universe.symbol,
    Universe.name,
    Universe.sector,
    Universe.industry,
    Universe.country,
    Universe.mic,
    DiscoveryMetrics.insider_buyers,
    DiscoveryMetrics.insider_buy_transactions,
    DiscoveryMetrics.insider_buy_value,
    DiscoveryMetrics.insider_window_start,
    DiscoveryMetrics.insider_window_end,
    DiscoveryMetrics.insider_dataset,
    DiscoveryMetrics.market_cap.label("market_cap_usd"),
    # La RAISON de l'absence voyage avec le montant, ici comme dans
    # `/screener`. Le modèle la déclarait sans que la requête la demande :
    # la colonne sortait `null` sur TOUTES les lignes, y compris celles
    # dont la capitalisation est servie. Un champ toujours nul promet une
    # information qu'il ne porte pas, et se lit comme une donnée manquante
    # au lieu d'un oubli de `select`.
    DiscoveryMetrics.market_cap_status,
    DiscoveryMetrics.price,
    DiscoveryMetrics.piotroski,
    FinancialMetrics.roe,
)



def _is_all(value: str | None) -> bool:
    """True si le paramètre neutralise explicitement son filtre."""
    return value is not None and value.strip().lower() == ALL_SENTINEL


def _blank_to_none(value: str | None) -> str | None:
    """Une valeur blanche est une ABSENCE, jamais une valeur à filtrer.

    Même doctrine que `clean_sector` sur `universe.sector` : `null` ≠ `""`, dans
    les deux sens. `""` était déjà traité comme absent partout — une chaîne vide
    est falsy — mais `"   "` ne l'était pas et produisait un filtre sur la chaîne
    vide, donc zéro ligne sans que rien ne le dise.
    """
    if value is None:
        return None
    return value.strip() or None


def build_filters(
    *,
    sector: str | None,
    industry: str | None,
    country: str | None,
    exchange: str | None,
    mic: str | None,
    market_cap: str | None,
    include_delisted: bool,
    sic: int | None = None,
    sic_division: str | None = None,
    ff48: str | None = None,
) -> list[ColumnElement[bool]]:
    """Traduit les paramètres catégoriels en clauses WHERE.

    Deux défauts implicites, tous deux neutralisables par un paramètre explicite :
    `country=United States` et la whitelist de MIC US (`mic=all` ou `mic=OTCM`
    pour élargir). Les lignes délistées sont exclues sauf `include_delisted=true`.

    **UN `exchange` EXPLICITE LÈVE LE DÉFAUT DE PLACE, comme un `mic`
    explicite** — c'est la correction du défaut mesuré ci-dessous. `exchange` et
    `mic` désignent la MÊME chose, une place de cotation : l'univers porte
    **84 codes `exchange` pour 71 MIC**, et la relation est FONCTIONNELLE dans
    ce sens (mesuré sur la base de production le 2026-09-19 : **zéro** code
    `exchange` porte plus d'un MIC ; quatre MIC portent plusieurs codes, dont
    `XLON` = `LSE` + `IOB`). Un code `exchange` est donc une désignation de
    place strictement plus fine qu'un MIC, et un défaut de place n'a aucune
    raison de survivre à une désignation de place plus précise.

    Sans cette levée, `exchange=LSE` rendait **0** : le défaut restait sur la
    liste blanche américaine, disjointe de `XLON` par construction, donc le
    zéro était garanti quoi que porte la base. Et ce n'était pas un cas
    particulier de Londres — **77 des 84 codes `exchange` rendaient 0**,
    c'est-à-dire **92 236 lignes vivantes inatteignables** par `exchange=`
    seul. Les 7 qui marchaient sont exactement les codes des places
    américaines, pour lesquels la clause était redondante.

    Non-régression PROUVÉE et non pas relue : un code `exchange` ne portant
    qu'un seul MIC, la clause de liste blanche est soit entièrement redondante
    (code d'une place US) soit entièrement excluante (toute autre place). La
    lever ne peut donc qu'AJOUTER des lignes aux codes non US, jamais en
    retirer ni en changer un seul aux codes US.

    Ce qui NE change pas, et il faut le dire plutôt que de le découvrir :
    le défaut `country=United States` reste. `exchange=LSE` rend **533** lignes
    (des sociétés de siège américain cotées à Londres), pas 2 697 — exactement
    ce que rend déjà `mic=XLON`. Chaque paramètre explicite lève le défaut de
    SON axe, et le pays du siège est un autre axe que la place. Tout Londres
    s'écrit `exchange=LSE&country=all`.

    `exchange=all` ne lève rien : ce sentinel neutralise le filtre de place,
    il ne DÉSIGNE aucune place.
    """
    filters: list[ColumnElement[bool]] = []

    if not include_delisted:
        filters.append(Universe.delisted.is_(False))

    if country and not _is_all(country):
        filters.append(Universe.country == country)

    # UNE VALEUR BLANCHE N'EST PAS UNE DÉSIGNATION, sur les deux colonnes de
    # place. `exchange=""` était déjà traité comme absent — une chaîne vide est
    # falsy — mais `exchange="   "` passait la garde et produisait
    # `universe.exchange = ''`, c'est-à-dire un filtre sur « la place dont le
    # code est vide » : zéro ligne, sans que rien ne le dise. Le défaut rendait
    # ce zéro invisible parmi les autres ; maintenant que `exchange` lève le
    # défaut de place, il deviendrait un zéro qu'on attribuerait à la levée.
    # Deux valeurs qui veulent dire la même chose doivent se comporter pareil,
    # et la même normalisation vaut pour `mic` — sinon les deux paramètres de la
    # même colonne divergent sur le même caractère.
    exchange = _blank_to_none(exchange)
    mic = _blank_to_none(mic)

    # Un `exchange` explicite est une désignation de PLACE : il lève le défaut
    # de place. Cette condition doit rester IDENTIQUE à celle qui pose la clause
    # `exchange` plus bas — si les deux divergeaient, on pourrait lever le défaut
    # sans filtrer, c'est-à-dire élargir le screener au monde entier sur une
    # valeur que rien ne filtre.
    venue_named = bool(exchange) and not _is_all(exchange)
    if mic is None:
        if not venue_named:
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

    # Le SIC de la SEC vient de `discovery_metrics`, donc d'une table jointe en
    # LEFT : un filtre SIC actif écarte les émetteurs sans code, exactement
    # comme un filtre financier écarte ceux sans ratio. Ce n'est pas la même
    # chose que `sector` — un émetteur peut porter un GICS approximé sans avoir
    # déposé au trimestre où le SIC a été relevé.
    if sic is not None:
        filters.append(DiscoveryMetrics.sic == sic)
    if sic_division and not _is_all(sic_division):
        filters.append(DiscoveryMetrics.sic_division == sic_division.strip().upper())
    # L'industrie Fama-French n'a PAS de colonne : elle se lit sur `sic`, déjà
    # indexée. Phase 0 C5 : pire cas Whlsl (41 plages), 0,0216 s — aucun
    # `ALTER TABLE`. Un code inconnu est refusé en 422 par la route avant ici.
    if ff48 and not _is_all(ff48):
        ranges = ff48_ranges(ff48)
        if ranges is not None:
            filters.append(
                or_(*(DiscoveryMetrics.sic.between(low, high) for low, high in ranges))
            )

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

    LES ONZE BORNES DE RATIO S'ÉCRIVENT EN `OR`, PAS EN `CASE`, ET C'EST LA
    MESURE QUI L'A DÉCIDÉ — pas le confort de lecture. La forme évidente
    compare l'expression SERVIE, donc un `CASE` ; elle a pour elle une seule
    définition pour filtrer, trier et servir, ce que le dépôt exige déjà de
    `DEBT_TO_MARKET_CAP`. Elle est aussi **non indexable**.

    Mesuré le 2026-09-19 en production, travail serveur de la requête d'items
    (`EXPLAIN ANALYZE`, `min_roe=15`) :

    | périmètre | avant | `CASE` | `OR` gardé |
    |---|---:|---:|---:|
    | défaut US | 5,47 ms | 14,60 ms | **10,74 ms** |
    | `country=Japan` | 3,31 ms | 9,26 ms | **5,65 ms** |
    | `country=all&mic=all` | 6,63 ms | 41,40 ms | **36,16 ms** |
    | `country=Brazil` | 1,14 ms | 3,99 ms | **2,72 ms** |
    | `mic=BVMF` | 0,88 ms | 3,64 ms | **2,69 ms** |
    | `q=bank` | 4,48 ms | 49,45 ms | 49,89 ms |

    `OR` est de 13 à 39 % moins cher partout, SAUF sur la recherche libre où les
    deux se valent — là, le parcours séquentiel de `universe.name`, qui n'est pas
    indexé, domine tout le reste. **Aucune des deux formes ne rend son index à la
    requête** : dès qu'une borne peut être satisfaite par l'une OU l'autre table,
    le planificateur cesse de partir de `financial_metrics.roe` et parcourt le
    périmètre. Le levier restant est celui que
    `docs/screener-couverture-et-places.md` §5 nomme déjà — un index trigram sur
    `universe.name`, créé à la main — et il n'est pas tiré ici.

    Le prix de la forme `OR` est d'écrire la règle de priorité une seconde fois,
    là où le `CASE` de `served()` la porte déjà. C'est ce que le test
    d'équivalence sur table de vérité paie : deux écritures de la même règle
    divergeraient sur le cas limite sans qu'aucun autre test ne casse.

    L'ÉQUIVALENCE EST EXACTE, et elle tient au garde `fm.symbol IS NULL` :

    - ligne AVEC enregistrement SEC : la seconde branche est fausse par
      construction, donc seule `fm.roe >= v` peut passer — et c'est bien
      `fm.roe` que la ligne sert ;
    - ligne SANS enregistrement SEC : `fm.roe` est `NULL`, donc la première
      branche vaut `UNKNOWN` et jamais `TRUE` ; seule `cvm.roe >= v` peut
      passer — et c'est bien `cvm.roe` que la ligne sert.

    Sans ce garde (`or_(fm.roe >= v, cvm.roe >= v)`), une ligne présente des
    deux côtés serait rendue parce que le ratio CVM franchit le seuil alors
    qu'elle SERT le ratio SEC : la liste contiendrait un titre dont la valeur
    affichée ne satisfait pas le filtre. C'est invisible aujourd'hui — le
    recouvrement mesuré est de zéro ligne — et ce serait indétectable demain.
    Un test compare les deux formes clause par clause.
    """
    filters: list[ColumnElement[bool]] = []
    for name, value in bounds.items():
        if value is None:
            continue
        ratio = _RATIO_OF_BOUND.get(name)
        _column, comparison = _METRIC_BOUNDS[name]
        if ratio is not None:
            filters.append(ratio_bound(ratio, value, comparison))
            continue
        filters.append(
            _column >= value if comparison == "min" else _column <= value
        )
    return filters


def ratio_bound(ratio: str, value: float, comparison: str) -> ColumnElement[bool]:
    """La borne d'un ratio, dans les DEUX tables, avec la priorité de ligne.

    Voir `build_metric_filters` pour la démonstration d'équivalence avec la
    comparaison sur l'expression servie, et la mesure qui a écarté celle-ci.
    """
    sec, cvm = RATIO_COLUMNS_SEC[ratio], RATIO_COLUMNS_CVM[ratio]
    no_sec_row = FinancialMetrics.symbol.is_(None)
    if comparison == "min":
        return or_(sec >= value, and_(no_sec_row, cvm >= value))
    return or_(sec <= value, and_(no_sec_row, cvm <= value))


# Bornes exposées : uniquement celles qui portent une question de screening
# réelle. Pas de `min_lt_debt_to_equity` (« au moins tant de dette » n'est pas
# un critère de qualité), pas de `max_net_margin` ni de plafond de croissance.
# Trois plafonds SONT utiles : la dette (soutenabilité), le ROE (un ROE de
# 5 000 % vient de capitaux propres quasi nuls, pas d'une performance), et le
# ratio de liquidité (au-delà d'un certain niveau, c'est du capital qui dort).
#
# LES ONZE BORNES DE RATIO PORTENT SUR L'EXPRESSION SERVIE, pas sur la colonne
# SEC : c'est ce qui fait que `country=Brazil&min_roe=15` cesse de rendre zéro.
# Elles sont donc les SEULES bornes de ce dictionnaire à couvrir deux pays ;
# toutes celles du bloc de découverte ci-dessous restent américaines, et la note
# servie le dit.
_METRIC_BOUNDS: dict[str, tuple[Any, str]] = {
    "min_roe": (SORTABLE_METRICS["roe"], "min"),
    "max_roe": (SORTABLE_METRICS["roe"], "max"),
    "min_roa": (SORTABLE_METRICS["roa"], "min"),
    "min_net_margin": (SORTABLE_METRICS["net_margin"], "min"),
    "min_operating_margin": (SORTABLE_METRICS["operating_margin"], "min"),
    "max_lt_debt_to_equity": (SORTABLE_METRICS["lt_debt_to_equity"], "max"),
    "min_current_ratio": (SORTABLE_METRICS["current_ratio"], "min"),
    "max_current_ratio": (SORTABLE_METRICS["current_ratio"], "max"),
    "min_revenue_cagr_3y": (SORTABLE_METRICS["revenue_cagr_3y"], "min"),
    "min_revenue_cagr_5y": (SORTABLE_METRICS["revenue_cagr_5y"], "min"),
    "min_net_income_cagr_3y": (SORTABLE_METRICS["net_income_cagr_3y"], "min"),
    #
    # Ci-dessous, les bornes de DÉCOUVERTE. Elles lisent `discovery_metrics`,
    # qui est ENTIÈREMENT SEC : aucune ligne brésilienne n'en a, donc chacune
    # écarte le Brésil comme elle écartait déjà le Japon. La note servie les
    # nomme une par une plutôt que de laisser l'appelant les découvrir sur un
    # zéro.
    # --- Bornes de découverte -----------------------------------------------
    #
    # `min_market_cap` ET `max_market_cap` : une fourchette, parce que la
    # question du propriétaire du produit est une fourchette (« entre 2 et
    # 10 Md$ »). Un plancher seul aurait laissé « pas trop grosse non plus »
    # inexprimable, et c'est la moitié de la question.
    "min_market_cap": (DiscoveryMetrics.market_cap, "min"),
    "max_market_cap": (DiscoveryMetrics.market_cap, "max"),
    # Le rendement a ses DEUX bornes : un plancher cherche du revenu, un
    # plafond écarte les rendements qui ne tiennent que parce que le cours est
    # tombé. Aucun n'est un jugement — ce sont deux questions différentes.
    "min_dividend_yield": (DiscoveryMetrics.dividend_yield, "min"),
    "max_dividend_yield": (DiscoveryMetrics.dividend_yield, "max"),
    # Dette rapportée à la CAPITALISATION, en complément de `lt_debt_to_equity`
    # qui la rapporte aux capitaux propres. Les deux ne mesurent pas la même
    # chose et aucun ne remplace l'autre : le levier comptable ne dit rien du
    # levier tel que le marché le valorise, et les capitaux propres négatifs
    # (760 émetteurs) rendent le premier `null` là où le second reste lisible.
    "max_debt_to_market_cap": (DEBT_TO_MARKET_CAP, "max"),
    # Scores de qualité, pré-calculés par l'étape `bulk`. Seul un PLANCHER est
    # offert sur le Piotroski et le Z″ : « au plus 3 au Piotroski » n'est pas
    # une question de découverte, c'est une liste de titres à éviter, et le
    # dépôt ne sert pas de verdicts.
    "min_piotroski": (DiscoveryMetrics.piotroski, "min"),
    "min_altman_z2": (DiscoveryMetrics.altman_z2, "min"),
    "min_roic": (DiscoveryMetrics.roic, "min"),
    "max_roic": (DiscoveryMetrics.roic, "max"),
    # Le plancher d'initiés acheteurs. `>= 2` est la valeur qui donne un sens à
    # « groupés » ; mesuré sur le jeu `2026q1`, 469 émetteurs du marché entier
    # le franchissent, 266 à trois initiés, 92 à cinq.
    "min_insider_buyers": (DiscoveryMetrics.insider_buyers, "min"),
    "min_insider_buy_value": (DiscoveryMetrics.insider_buy_value, "min"),
}

# Quelles bornes portent sur un RATIO à deux sources, et lequel. Dérivé du
# registre ci-dessus plutôt que réécrit à la main : une borne de ratio ajoutée
# là et oubliée ici serait servie sur la seule table SEC, donc muette au Brésil,
# sans qu'aucun test de branchement ne s'en aperçoive — la borne pointerait bien
# une colonne réelle.
_RATIO_OF_BOUND: dict[str, str] = {
    bound: name
    for bound, (column, _comparison) in _METRIC_BOUNDS.items()
    for name in RATIO_NAMES
    if column is SORTABLE_METRICS[name]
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
    column = ALL_SORTABLE[sort]
    direction = column.desc() if order == "desc" else column.asc()
    return [direction.nullslast(), SYMBOL_ORDER]


# UNIVERS RÉEL DES BORNES FINANCIÈRES, et il n'est pas celui des filtres
# catégoriels. Mesuré le 2026-09-18 : `country=all&mic=all` rend **102 268**
# lignes et 117 pays, mais la MÊME requête avec `min_roe=15` en rend **1 064,
# dont ZÉRO à suffixe de place** : les seuls MIC représentés sont BATS, XASE,
# XNAS et XNYS. Les 23 pays qui y figurent sont des pays de SIÈGE, pas de
# cotation — `country=Japan&mic=all&min_roe=15` rend 9 lignes, et les neuf
# cotent à New York (DDL, TOYO, ZTS…), aucune à Tokyo.
#
# La cause n'est pas un trou de données : `financial_metrics` et
# `discovery_metrics` sont alimentées par les companyfacts XBRL de la SEC, donc
# une cotation hors US n'y a aucune ligne — et un LEFT JOIN plus une borne
# active l'écarte TOUJOURS.
#
# Un zéro qui ne dit pas pourquoi est le pire des deux mondes : l'appelant
# conclut « aucune société japonaise ne franchit ce seuil », ce qui est faux.
# D'où ce bloc, servi sur chaque réponse.
#
# LE CODE D'UNIVERS A CHANGÉ DE VALEUR LE 2026-09-19, et c'était le choix le
# moins mauvais. Le front affiche ce code sous « univers réellement couvert »
# via une table de libellés ; garder `sec_xbrl_filers_us` l'aurait laissé
# afficher « déposants XBRL à la SEC (émetteurs américains) » sur un screener
# qui couvre aussi le Brésil, c'est-à-dire une affirmation FAUSSE servie à
# l'utilisateur. Le code composite, lui, sort tel quel tant que le front ne l'a
# pas appris : moins lisible, mais jamais faux. C'est la règle de
# `ECB_MAIN_RATE` — on corrige la donnée sous une clé stable plutôt que d'en
# ajouter une juste à côté d'une fausse. `universes` sert la liste, pour qu'un
# consommateur n'ait pas à découper une chaîne.
SEC_METRICS_UNIVERSE = "sec_xbrl_filers_us"
CVM_METRICS_UNIVERSE = "cvm_dfp_filers_br"
FINANCIAL_FILTERS_UNIVERSES = (SEC_METRICS_UNIVERSE, CVM_METRICS_UNIVERSE)
FINANCIAL_FILTERS_UNIVERSE = f"{SEC_METRICS_UNIVERSE}_and_{CVM_METRICS_UNIVERSE}"
# LA PHRASE SUR LA CAPITALISATION EST DÉRIVÉE DE LA DONNÉE, PAS ÉCRITE EN DUR.
#
# La version d'avant affirmait « aucune capitalisation brésilienne n'est
# calculée » en constante de module. Le jour où l'ingestion B3 en écrit une,
# cette phrase devient FAUSSE et **rien dans le code ne le signale** : c'est
# mot pour mot le défaut que la PR #64 vient de corriger côté front, où une
# phrase en dur affirmait un univers devenu faux. Le refaire dans le back le
# lendemain serait indéfendable.
#
# `_financial_filters_note` prend donc l'état RÉEL — `discovery_metrics`
# porte-t-elle au moins une capitalisation sur une ligne qui n'est pas d'une
# place américaine ? — et bâtit la phrase à partir de lui. Le booléen est lu
# dans la même requête que les quatre dates d'instantané : aucun aller-retour
# de plus (cf. `read_metrics_snapshot`).
_NOTE_PREFIX = (
    "DEUX SOURCES DE RATIOS, aux périmètres disjoints, et chaque ligne dit "
    "laquelle la sert dans `metrics_source`. `financial_metrics` vient des "
    "companyfacts XBRL de la SEC (6 989 lignes, émetteurs US) ; "
    "`cvm_financial_metrics` des CSV DFP de la CVM brésilienne (512 lignes, "
    "344 émetteurs, en réaux, profondeur médiane de 17 exercices depuis 2009). "
    "Recouvrement mesuré le 2026-09-19 : ZÉRO ligne porte les deux. Une ligne "
    "sert les ratios d'UNE source, jamais un mélange — un `roe` SEC et un `roe` "
    "CVM ne reposent pas sur les mêmes conventions. "
    "SEULES LES NEUF COLONNES DE RATIO couvrent le Brésil : `roe`, `roa`, "
    "`net_margin`, `operating_margin`, `lt_debt_to_equity`, `current_ratio`, "
    "`revenue_cagr_3y`, `revenue_cagr_5y`, `net_income_cagr_3y`. Mesuré : "
    "`country=Brazil&mic=all&min_roe=15` rendait 10 lignes et en rend 121 ; "
    "`mic=BVMF&min_roe=15` rendait 0 et en rend 112. "
    "CE QU'UN SCREENER BRÉSIL NE PEUT PAS PROMETTRE, et ce n'est pas un oubli : "
)

# La moitié VARIABLE : elle dit ce que la base porte VRAIMENT, à la seconde où
# la réponse est construite.
_NOTE_NO_NON_US_MARKET_CAP = (
    "`min_market_cap` et `max_market_cap` (vérifié sur la donnée à chaque "
    "réponse : `discovery_metrics` ne porte AUCUNE capitalisation hors des "
    "places américaines), `max_debt_to_market_cap` (qui en dépend), "
)
_NOTE_WITH_NON_US_MARKET_CAP = (
    "`min_market_cap`, `max_market_cap` et `max_debt_to_market_cap` "
    "RÉPONDENT désormais hors des États-Unis — vérifié sur la donnée à chaque "
    "réponse : `discovery_metrics` porte au moins une capitalisation sur une "
    "place non américaine. Les lignes sans capitalisation disent pourquoi dans "
    "`market_cap_status`. Restent américaines : "
)
_NOTE_SUFFIX = (
    "`min_dividend_yield`, `max_dividend_yield`, "
    "`min_piotroski`, `min_altman_z2`, `min_roic`, "
    "`max_roic`, `min_insider_buyers` et `min_insider_buy_value` : ces "
    "bornes lisent `discovery_metrics`. Un M-score de Beneish "
    "n'arrivera pas non plus sur le périmètre brésilien — la CVM sépare les "
    "charges commerciales des administratives, donc `sga` n'y est pas publié. "
    "Ailleurs qu'aux États-Unis et au Brésil, une borne financière écarte "
    "toujours la ligne, quel que soit `country` ou `mic` — `country` est le pays "
    "du SIÈGE, pas celui de la place. Les filtres catégoriels, eux, couvrent "
    # LE COMPTE DE LIGNES A ÉTÉ RETIRÉ, pas mis à jour, et c'est l'arbitrage.
    #
    # Ce texte affirmait « 112 688 lignes, 117 pays, 84 codes de place pour
    # 71 MIC ». Mesuré le 2026-10-10 après l'ingestion : **127 143 lignes,
    # 118 pays, 89 codes de place, 77 MIC** — les QUATRE étaient faux, pas
    # seulement le premier. Même classe de défaut que back #158 : un relevé
    # figé dans un texte SERVI, que le verrou « aucun chiffre sans sa mesure »
    # ne peut pas voir — il vérifie qu'un chiffre est MESURÉ, pas qu'il est
    # ENCORE VRAI.
    #
    # Un relevé qui bouge à chaque ingestion n'a rien à faire en dur ici ; le
    # mettre à jour le remettrait à rôtir au prochain run. L'affirmation
    # qualitative, elle, reste vraie sans entretien. Les valeurs vivent dans
    # `/api/v1/screener/options`, qui les COMPTE à chaque réponse.
    # `tests/test_universe_withdrawn.py` interdit leur retour.
    "tout l'univers — tous les pays et toutes les places que `universe` porte, "
    "dont les valeurs exactes se lisent dans `/api/v1/screener/options`. "
    "`rows_without_metrics_in_scope` compte combien de lignes du périmètre "
    "catégoriel n'ont AUCUNE ligne de métrique dans les TROIS tables : ces "
    "lignes sont sorties par absence de donnée, pas pour avoir échoué au "
    "critère. Il ne dit pas tout : une ligne brésilienne porte ses ratios mais "
    "aucun score de découverte, donc `min_piotroski` l'écarte sans que ce "
    "compteur la compte. "
    "Pour un ratio ailleurs, passer par `/api/v1/ticker/{symbole}/"
    "fundamentals/long` ou `/quality`."
)


# LA SONDE, et elle est volontairement la plus PAUVRE qui réponde à la
# question. `EXISTS` s'arrête à la première ligne trouvée, attaque l'index de
# `market_cap` et joint `universe` sur sa clé primaire.
#
# Le périmètre US est celui de `WHITELIST_MIC_US`, le même que le défaut du
# screener : une ligne dont le MIC n'y est pas est hors des places américaines.
# Un `mic` NUL ne compte PAS — une place inconnue n'est pas une preuve, et le
# booléen doit affirmer, pas supposer.
NON_US_MARKET_CAP_EXISTS = (
    select(1)
    .select_from(DiscoveryMetrics)
    .join(Universe, Universe.symbol == DiscoveryMetrics.symbol)
    .where(
        DiscoveryMetrics.market_cap.is_not(None),
        Universe.mic.is_not(None),
        Universe.mic.not_in(sorted(WHITELIST_MIC_US)),
    )
    .exists()
)


def financial_filters_note(non_us_market_cap: bool) -> str:
    """La note servie, BÂTIE sur l'état réel de la base.

    `non_us_market_cap` répond à une question et une seule : `discovery_metrics`
    porte-t-elle au moins une capitalisation sur une ligne qui n'est PAS d'une
    place américaine ? C'est exactement ce que les trois bornes de
    capitalisation peuvent honorer, et c'est ce que la note affirme — ni plus,
    ni par déduction.

    **La note n'est donc jamais une promesse sur l'avenir.** L'ingestion B3
    peut écrire ses 306 capitalisations sans qu'aucune ligne de ce module ne
    change : la phrase bascule d'elle-même, sur la donnée, à la réponse
    suivante.
    """
    variable = (
        _NOTE_WITH_NON_US_MARKET_CAP
        if non_us_market_cap
        else _NOTE_NO_NON_US_MARKET_CAP
    )
    return _NOTE_PREFIX + variable + _NOTE_SUFFIX


# Le champ qui manquait : COMBIEN la borne a écarté faute de donnée.
#
# La note dit que ça arrive. Elle ne dit pas que ça arrive à 99,4 %. Mesuré sur
# la base de production le 2026-09-19, `country=Japan` sans borne :
#
#   5 617 lignes vivantes, dont 31 portent une ligne de métrique
#         et 5 586 n'en portent AUCUNE — soit 99,4 %.
#
# Un appelant qui lit « total: 9 » sur `min_roe=15`, ou « total: 0 » sur
# `min_piotroski=7` (mesuré : 0), ne peut pas distinguer « le critère est rare »
# de « la question n'a pas pu être posée à 5 586 lignes sur 5 617 ». Le premier
# est un fait sur le marché japonais, le second un fait sur notre couverture, et
# ils appellent des conclusions opposées.
#
# CE QUE LE CHAMP COMPTE, EXACTEMENT : les lignes qui satisfont tous les filtres
# CATÉGORIELS (recherche, pays, place, secteur, radiation, SIC…) et qui n'ont de
# ligne NI dans `financial_metrics` NI dans `discovery_metrics`. Donc les lignes
# auxquelles AUCUNE borne financière ne pouvait s'appliquer, quelle que soit la
# borne demandée. Ce n'est pas le nombre de lignes écartées par la borne : une
# ligne qui porte un `roe` de 3 % et échoue à `min_roe=15` n'y est pas, et ne
# doit pas y être — elle a été mesurée, puis écartée sur sa mesure.
#
# Les DEUX tables, et pas seulement `financial_metrics` : les bornes de
# découverte (`min_market_cap`, `min_piotroski`, `min_altman_z2`, `min_roic`,
# `min_insider_*`) lisent `discovery_metrics`. Les deux jeux de symboles sont
# identiques aujourd'hui (6 989 lignes chacun, zéro symbole de découverte absent
# des métriques, mesuré) — la seconde condition est donc gratuite en résultat
# comme en coût, et elle reste JUSTE le jour où les deux ingestions divergeront.
# S'appuyer sur l'égalité mesurée serait s'appuyer sur un invariant
# d'ingestion, pas sur le schéma.
# LES TROIS TABLES depuis le 2026-09-19, et la troisième change le chiffre. Une
# ligne brésilienne appariée porte désormais ses neuf ratios : elle n'est plus
# « sans aucune métrique », donc elle sort de ce comptage. Mesuré en production,
# `country=Brazil` sans borne : le compteur passe de 1 233 à 911 lignes.
#
# CE QUE LE COMPTEUR NE DIT TOUJOURS PAS, et il faut le savoir avant de s'y
# appuyer : il compte les lignes sans AUCUNE métrique, pas les lignes que la
# borne DEMANDÉE n'a pas pu mesurer. Une ligne brésilienne a ses ratios et aucun
# score de découverte : `min_piotroski` l'écarte, et ce compteur ne la compte
# pas. La définition de la PR #132 est gardée telle quelle — la changer en
# « lignes que les bornes demandées n'ont pu mesurer » en ferait un second
# total, qui bougerait avec le seuil, et c'est précisément ce qu'un test
# interdit. La limite est nommée dans la note servie plutôt que corrigée en
# silence.
ABSENT_FROM_ALL_METRIC_TABLES = and_(
    FinancialMetrics.symbol.is_(None),
    CvmFinancialMetrics.symbol.is_(None),
    DiscoveryMetrics.symbol.is_(None),
)

# LEFT JOIN, jamais INNER : sans borne financière active, la présence de la
# jointure ne doit retirer aucune ligne de l'univers.
#
# `select_from(Universe).outerjoin(...)` est explicite à dessein. Laisser
# SQLAlchemy inférer le FROM depuis les colonnes sélectionnées produit un
# PRODUIT CARTÉSIEN silencieux entre les deux tables — il ne le signale qu'en
# `SAWarning`, et le total explose sans qu'aucune requête n'échoue.
#
# La seconde jointure suit la même règle. `discovery_metrics` porte la
# capitalisation, les scores et les initiés ; sans borne active sur ces
# colonnes, sa présence ne doit retirer aucune ligne. Le `select_from` explicite
# reste obligatoire : avec deux tables jointes, une inférence de FROM ne
# produirait plus un produit cartésien mais DEUX.
#
# La TROISIÈME, `cvm_financial_metrics`, n'échappe à aucune des deux règles, et
# le risque monte avec elle : 112 688 × 6 989 × 512 × 6 989 lignes si le FROM
# était inféré, pour un `SAWarning` et un total qui explose sans qu'aucune
# requête n'échoue. C'est arrivé dans ce dépôt ; le `select_from(Universe)` est
# la seule chose qui l'empêche.
METRICS_JOIN = FinancialMetrics.symbol == Universe.symbol
CVM_JOIN = CvmFinancialMetrics.symbol == Universe.symbol
DISCOVERY_JOIN = DiscoveryMetrics.symbol == Universe.symbol


async def count_total_and_scope(
    session: AsyncSession,
    *,
    categorical: list[ColumnElement[bool]],
    metric_filters: list[ColumnElement[bool]],
) -> tuple[int, int | None]:
    """Le total servi, et combien de lignes du périmètre n'ont aucune métrique.

    DEUX COMPTES EN UNE REQUÊTE, et c'est la mesure qui a choisi la forme.

    Le total et le comptage du périmètre ont des sélectivités OPPOSÉES : le
    total part de la borne, donc de l'index de `financial_metrics` (≤ 6 989
    lignes) ; le comptage part de `fm.symbol IS NULL`, donc du parcours du
    périmètre catégoriel dans `universe` (112 671 lignes, 187 Mo). Deux requêtes
    séparées parcourent donc DEUX fois ce périmètre et paient deux allers-
    retours. Mesuré sur la base de production le 2026-09-19, travail serveur
    ajouté au seul total :

    | périmètre | deux requêtes | une requête `FILTER` |
    |---|---:|---:|
    | défaut US + `min_roe=15` | +9,67 ms | **+4,97 ms** |
    | `country=Japan` + `min_roe=15` | +7,76 ms | **+3,39 ms** |
    | `country=all&mic=all` + `min_roe=15` | +41,33 ms | **+38,63 ms** |
    | `q=bank` + `min_roe=15` | +125,62 ms | **+51,24 ms** |

    Une requête, un parcours, un aller-retour : jamais plus cher, et 2,5 fois
    moins cher sur le pire cas — la recherche libre, où `name` n'est pas indexé
    et où le parcours séquentiel est déjà le poste dominant.

    **Le total reste identique.** `count(*) FILTER (WHERE …)` applique les mêmes
    prédicats avec la même logique à trois valeurs, `NULL` compris : vérifié sur
    six périmètres, total et comptage d'accord avec les deux requêtes séparées.

    **Sans borne active, le `count(*)` nu d'avant.** Pas un octet de SQL en plus
    sur la découverte purement catégorielle : aucun risque de régression là où il
    n'y a rien à mesurer, et pas de comptage payé pour une question que personne
    n'a posée.
    """
    if metric_filters:
        counts = (
            await session.execute(
                select(
                    func.count().filter(*metric_filters).label("total"),
                    func.count()
                    .filter(ABSENT_FROM_ALL_METRIC_TABLES)
                    .label("without_metrics"),
                )
                .select_from(Universe)
                .outerjoin(FinancialMetrics, METRICS_JOIN)
                .outerjoin(CvmFinancialMetrics, CVM_JOIN)
                .outerjoin(DiscoveryMetrics, DISCOVERY_JOIN)
                .where(*categorical)
            )
        ).one()
        return counts.total, counts.without_metrics

    total = (
        await session.execute(
            select(func.count())
            .select_from(Universe)
            .outerjoin(FinancialMetrics, METRICS_JOIN)
            .outerjoin(CvmFinancialMetrics, CVM_JOIN)
            .outerjoin(DiscoveryMetrics, DISCOVERY_JOIN)
            .where(*categorical)
        )
    ).scalar_one()
    return total, None


# --- Lot 3-3b : écarter les industries que MSCI ou S&P excluent --------------
#
# UNE méthodologie par appel, jamais les deux mêlées : leurs listes d'activités
# diffèrent (S&P ne cite ni la défense ni les hôtels, `docs/filtre-sectoriel-
# charia.md` 3-2a). Seule la portée `whole` est retirée — le libellé NE désigne
# que l'activité exclue (`Banks`, `Tobacco`). Une portée `part` (`Beverages`,
# `Hospitality & Leisure`) regroupe l'activité avec d'autres : la retirer
# écarterait les sodas avec l'alcool. Elle reste, et elle est COMPTÉE.
#
# Une ligne sans industrie, ou d'un libellé hors du vocabulaire, reste aussi :
# `industry NOT IN (…)` vaut `UNKNOWN` sur `NULL`, d'où le `IS NULL` explicite —
# sans lui, une absence de classement deviendrait une exclusion, la règle MSCI
# (p. 4) que le dépôt refuse (`null ≠ 0`).
ACTIVITY_METHODOLOGIES = ("msci", "sp")
ACTIVITY_VOCABULARY = "financedatabase"


def activity_labels(methodology: str) -> tuple[list[str], list[str]]:
    """Les libellés retirés (`whole`) et ceux gardés mais nommés (`part` seul)."""
    whole = labels_naming(ACTIVITY_VOCABULARY, methodology, "whole")
    part = [
        label for label in labels_naming(ACTIVITY_VOCABULARY, methodology, "part")
        if label not in whole
    ]
    return whole, part


def activity_exclusion_clause(methodology: str) -> ColumnElement[bool]:
    """La clause WHERE qui retire les industries `whole` de `methodology`."""
    whole, _part = activity_labels(methodology)
    return or_(Universe.industry.is_(None), Universe.industry.not_in(whole))


async def activity_exclusion_counts(
    session: AsyncSession,
    methodology: str,
    *,
    scope: list[ColumnElement[bool]],
) -> dict[str, Any]:
    """Le bloc servi : ce que la clause a retiré, et ce qu'elle a gardé sans savoir.

    UNE requête, sur le périmètre SANS la clause (filtres catégoriels et
    bornes) : le compte des retirées ne se lit pas sur une réponse qui les a
    déjà ôtées. Les quatre comptes de « gardées » se lisent sur le même
    parcours, par `FILTER`, comme `count_total_and_scope`.
    """
    whole, part = activity_labels(methodology)
    industry = Universe.industry
    row = (
        await session.execute(
            select(
                func.count().filter(industry.in_(whole)).label("removed"),
                func.count().filter(industry.in_(part)).label("part"),
                func.count().filter(industry.is_(None)).label("no_industry"),
                func.count()
                .filter(
                    industry.is_not(None),
                    industry.not_in(sorted(FINANCEDATABASE_LABELS)),
                )
                .label("unknown"),
            )
            .select_from(Universe)
            .outerjoin(FinancialMetrics, METRICS_JOIN)
            .outerjoin(CvmFinancialMetrics, CVM_JOIN)
            .outerjoin(DiscoveryMetrics, DISCOVERY_JOIN)
            .where(*scope)
        )
    ).one()
    return activity_exclusion_block(
        methodology,
        removed=row.removed,
        kept_part=row.part,
        kept_without_industry=row.no_industry,
        kept_label_not_in_vocabulary=row.unknown,
    )


def activity_exclusion_block(
    methodology: str,
    *,
    removed: int,
    kept_part: int,
    kept_without_industry: int,
    kept_label_not_in_vocabulary: int,
) -> dict[str, Any]:
    """La forme servie, séparée de la requête pour se tester sans base."""
    whole, part = activity_labels(methodology)
    return {
        "methodology": methodology,
        "source": ACTIVITY_SOURCES[methodology],
        "vocabulary": ACTIVITY_VOCABULARY,
        "column": "universe.industry",
        "labels_removed": whole,
        "labels_kept_part": part,
        "rows_removed": removed,
        "rows_kept_part": kept_part,
        "rows_kept_without_industry": kept_without_industry,
        "rows_kept_label_not_in_vocabulary": kept_label_not_in_vocabulary,
        "revenue_tolerance": REVENUE_TOLERANCE,
        "not_served": {
            "overall_status": (
                "an industry label classifies; the 5% revenue tolerance, the "
                "financial ratios and the review history decide, none of which "
                "is read here"
            ),
            "published_exceptions": (
                "Islamic financial institutions (MSCI p. 4, S&P p. 6) and hotels "
                "in predominantly Islamic countries (MSCI p. 5, note 7) are "
                "exempt; an industry label cannot tell them apart, so they are "
                "removed with the rest of their industry"
            ),
            "kept_rows": (
                "a kept row is NOT compliant: its label names no listed activity "
                "as its whole business, or names one among others (`part`), or "
                "is missing"
            ),
        },
    }


def financial_filters_coverage(
    applied: list[str],
    rows_without_metrics: int | None = None,
    non_us_market_cap: bool = False,
) -> dict[str, Any]:
    """Ce que les bornes financières couvrent VRAIMENT, et quand ça mord.

    `note` et `rows_without_metrics_in_scope` n'apparaissent que lorsqu'une
    borne est active : sans borne, la jointure ne retire rien, l'avertissement
    serait du bruit sur chaque réponse de découverte catégorielle, et le
    comptage répondrait à une question que personne n'a posée — tout en coûtant
    son parcours (mesuré : jusqu'à 41 ms serveur sur l'univers entier).

    `null` et pas `0` quand aucune borne n'est active : zéro se lirait
    « aucune ligne sans métrique », c'est-à-dire l'inverse de la vérité sur le
    périmètre par défaut, où 2 032 lignes sur 7 309 n'en ont aucune.
    """
    return {
        "applied": applied,
        "universe": FINANCIAL_FILTERS_UNIVERSE,
        # ADDITIF, et il porte la liste que le code composite ne fait que
        # concaténer : un consommateur qui veut afficher un libellé par source
        # n'a pas à découper une chaîne pour les retrouver.
        "universes": list(FINANCIAL_FILTERS_UNIVERSES),
        "rows_without_metrics_in_scope": rows_without_metrics if applied else None,
        # La note est CALCULÉE, jamais recopiée d'une constante : cf.
        # `financial_filters_note`. Un défaut à `False` est le seul honnête —
        # « on n'a pas regardé » ne doit pas promettre une couverture.
        "note": financial_filters_note(non_us_market_cap) if applied else None,
    }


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
    exchange: str | None = Query(
        None,
        description=(
            # LES DEUX EFFECTIFS SONT RETIRÉS, pas mis à jour : « 84 valeurs
            # pour 71 MIC » valait **89 et 77** au 2026-10-10, et l'ingestion
            # amont a en prime appliqué un renommage de places. Un effectif qui
            # bouge à chaque ingestion n'a rien à faire dans un texte servi ;
            # `/screener/options` les COMPTE à chaque réponse.
            "Code place (NYQ, NMS, FRA, LSE…), plus fine qu'un MIC — plusieurs "
            "codes peuvent partager un MIC, et `/screener/options` donne les "
            "valeurs réellement présentes. Un code "
            "explicite LÈVE le défaut de place au même titre que `mic` : "
            "`exchange=LSE` rendait 0 tant qu'il ne le levait pas. Le défaut "
            f"`country={DEFAULT_COUNTRY}` reste, lui — pour tout Londres, "
            "`exchange=LSE&country=all`."
        ),
    ),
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
    min_market_cap: float | None = Query(
        None,
        ge=0,
        description=(
            "Capitalisation MINIMALE, en dollars — un MONTANT, pas la catégorie "
            "textuelle `market_cap`. « Entre 2 et 10 Md$ » s'écrit "
            "`min_market_cap=2e9&max_market_cap=1e10`."
        ),
    ),
    max_market_cap: float | None = Query(
        None, ge=0, description="Capitalisation MAXIMALE, en dollars"
    ),
    min_dividend_yield: float | None = Query(
        None,
        ge=0,
        description=(
            "Rendement du dividende minimal, en %. Un émetteur qui ne distribue "
            "pas a un rendement `null`, jamais `0` : il est écarté par les deux "
            "bornes, et c'est voulu."
        ),
    ),
    max_dividend_yield: float | None = Query(
        None, ge=0, description="Rendement du dividende maximal, en %"
    ),
    max_debt_to_market_cap: float | None = Query(
        None,
        ge=0,
        description=(
            "Plafond de dette totale rapportée à la capitalisation. Complète "
            "`max_lt_debt_to_equity` sans le remplacer : le levier comptable et "
            "le levier valorisé par le marché ne mesurent pas la même chose."
        ),
    ),
    min_piotroski: float | None = Query(
        None,
        ge=0,
        le=9,
        description=(
            "Plancher de F-score de Piotroski (0 à 9). `piotroski_criteria_evaluated` "
            "accompagne toujours le score : 6 sur 7 n'est pas 6 sur 9."
        ),
    ),
    min_altman_z2: float | None = Query(
        None,
        description=(
            "Plancher d'Altman Z″ (1995). Les seuils publiés sont 1,10 et 2,60 ; "
            "ce sont des RÉFÉRENCES de littérature, pas des verdicts."
        ),
    ),
    min_roic: float | None = Query(None, description="Plancher de ROIC, en %"),
    max_roic: float | None = Query(None, description="Plafond de ROIC, en %"),
    min_insider_buyers: float | None = Query(
        None,
        ge=0,
        description=(
            "Nombre minimal d'initiés DISTINCTS ayant déclaré un achat sur le "
            "marché pendant la fenêtre du jeu trimestriel SEC. Une mesure de "
            "dépôts publics, jamais une recommandation."
        ),
    ),
    min_insider_buy_value: float | None = Query(
        None, ge=0, description="Montant minimal acheté par les initiés, en dollars"
    ),
    sic: int | None = Query(
        None,
        ge=0,
        le=9999,
        description=(
            "Code SIC exact de la SEC (le classement du régulateur, distinct du "
            "GICS approximé de `sector`)."
        ),
    ),
    sic_division: str | None = Query(
        None,
        description=(
            "Division SIC (`A` à `J`) — voir `sic_divisions` dans `/options` "
            "pour celles réellement présentes."
        ),
    ),
    ff48: str | None = Query(
        None,
        description=(
            "Industrie Fama-French à 48 (code court, ex. `Drugs`, `Chips`) — voir "
            "`ff48_industries` dans `/options`. Dérivée du code SIC de la SEC."
        ),
    ),
    exclude_activities: str | None = Query(
        None,
        pattern="^(msci|sp)$",
        description=(
            "Retire les industries que la liste d'activités exclues de `msci` "
            "(MSCI Islamic, p. 4-5) ou de `sp` (S&P Shariah, p. 6-7) désigne EN "
            "ENTIER (banques, assurance, tabac…). Une seule méthodologie, jamais "
            "les deux mêlées. Les industries mixtes (`Beverages`), les lignes "
            "sans industrie et les libellés inconnus RESTENT, et le bloc "
            "`activity_exclusion` les compte : une ligne gardée n'est pas "
            "conforme. La tolérance de 5 % du revenu n'est pas calculée."
        ),
    ),
    sort: str | None = Query(
        None, description=f"Tri sur une métrique : {', '.join(sorted(ALL_SORTABLE))}"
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
    from fastapi import HTTPException

    if sort is not None and sort not in ALL_SORTABLE:
        raise HTTPException(
            status_code=422,
            detail=(
                f"tri inconnu : {sort}. "
                f"Valeurs acceptées : {', '.join(sorted(ALL_SORTABLE))}"
            ),
        )

    # 422 AVANT TOUT TRAVAIL, jamais un résultat vide. Une fourchette inversée
    # (`min_market_cap=1e10&max_market_cap=2e9`) est SQL-valide et rend zéro
    # ligne : l'appelant lirait « aucune société entre 10 et 2 milliards »,
    # c'est-à-dire un fait, là où il a simplement échangé deux bornes. Même
    # famille de piège que les dates FRED inversées, refusées en 422.
    for low_name, low, high_name, high in (
        ("min_market_cap", min_market_cap, "max_market_cap", max_market_cap),
        (
            "min_dividend_yield", min_dividend_yield,
            "max_dividend_yield", max_dividend_yield,
        ),
        ("min_roic", min_roic, "max_roic", max_roic),
        ("min_roe", min_roe, "max_roe", max_roe),
        ("min_current_ratio", min_current_ratio, "max_current_ratio", max_current_ratio),
    ):
        if low is not None and high is not None and low > high:
            raise HTTPException(
                status_code=422,
                detail=(
                    f"fourchette inversée : {low_name}={low} est supérieur à "
                    f"{high_name}={high}. Aucune ligne ne peut la satisfaire."
                ),
            )

    if sic_division is not None and not _is_all(sic_division):
        letters = {letter for _low, _high, letter, _label in SIC_DIVISIONS}
        if sic_division.strip().upper() not in letters:
            raise HTTPException(
                status_code=422,
                detail=(
                    f"division SIC inconnue : {sic_division}. "
                    f"Valeurs acceptées : {', '.join(sorted(letters))}"
                ),
            )

    if ff48 is not None and not _is_all(ff48) and ff48_ranges(ff48) is None:
        # Le fourre-tout « Other » est refusé comme un code inconnu : il n'est
        # jamais servi comme une industrie (Phase 0, forme écrite d'avance).
        codes = [code for _number, code, _label in FF48_INDUSTRIES if ff48_ranges(code)]
        raise HTTPException(
            status_code=422,
            detail=(
                f"industrie Fama-French inconnue : {ff48}. "
                f"Valeurs acceptées : {', '.join(codes)}"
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

    # Les DEUX listes restent séparées jusqu'au bout, et ce n'est pas du
    # rangement : le comptage du périmètre porte sur les catégoriels SEULS.
    # Les fondre puis tenter de les redécouper produirait le chiffre qu'on
    # cherche précisément à ne pas servir — « combien de lignes la borne a
    # écartées », toutes causes confondues.
    categorical = build_search_filter(q)
    categorical += build_filters(
        sector=sector,
        industry=industry,
        country=country,
        exchange=exchange,
        mic=mic,
        market_cap=market_cap,
        include_delisted=include_delisted,
        sic=sic,
        sic_division=sic_division,
        ff48=ff48,
    )
    metric_bounds = {
            "min_market_cap": min_market_cap,
            "max_market_cap": max_market_cap,
            "min_dividend_yield": min_dividend_yield,
            "max_dividend_yield": max_dividend_yield,
            "max_debt_to_market_cap": max_debt_to_market_cap,
            "min_piotroski": min_piotroski,
            "min_altman_z2": min_altman_z2,
            "min_roic": min_roic,
            "max_roic": max_roic,
            "min_insider_buyers": min_insider_buyers,
            "min_insider_buy_value": min_insider_buy_value,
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
    metric_filters = build_metric_filters(metric_bounds)
    applied_financial = sorted(k for k, v in metric_bounds.items() if v is not None)

    # Le compte des retirées se lit AVANT la clause, sur le même périmètre ;
    # la clause rejoint ensuite les catégoriels, donc le total, la page et
    # `rows_without_metrics_in_scope` portent tous sur ce qui reste.
    activity_exclusion = None
    if exclude_activities is not None:
        activity_exclusion = await activity_exclusion_counts(
            session, exclude_activities, scope=categorical + metric_filters
        )
        categorical = categorical + [activity_exclusion_clause(exclude_activities)]
    filters = categorical + metric_filters

    total, rows_without_metrics = await count_total_and_scope(
        session, categorical=categorical, metric_filters=metric_filters
    )

    rows = (
        (
            await session.execute(
                select(*LIST_COLUMNS, *METRIC_LIST_COLUMNS, *DISCOVERY_LIST_COLUMNS)
                .select_from(Universe)
                .outerjoin(FinancialMetrics, METRICS_JOIN)
                .outerjoin(CvmFinancialMetrics, CVM_JOIN)
                .outerjoin(DiscoveryMetrics, DISCOVERY_JOIN)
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
    (
        metrics_snapshot,
        metrics_source,
        cvm_snapshot,
        cvm_source,
        non_us_market_cap,
    ) = await read_metrics_snapshot(session)
    discovery = await read_discovery_snapshots(session)
    return ScreenerResponse(
        items=[_with_ff48(row) for row in rows],
        total=total,
        limit=limit,
        offset=offset,
        source=UNIVERSE_SOURCE,
        snapshot_date=snapshot_date,
        snapshot_date_source=snapshot_source,
        metrics_snapshot_date=metrics_snapshot,
        metrics_source_snapshot=metrics_source,
        cvm_snapshot_date=cvm_snapshot,
        cvm_source_snapshot=cvm_source,
        financial_filters=financial_filters_coverage(
            applied_financial, rows_without_metrics, non_us_market_cap
        ),
        activity_exclusion=activity_exclusion,
        **discovery,
    )


def _with_ff48(row: Any) -> dict[str, Any]:
    """La ligne, plus son industrie FF48 dérivée de `sic` (code court et numéro).

    Le libellé ne voyage PAS par ligne (Phase 0 C7 : 86 o par ligne avec lui,
    47 o sans) : il vit une fois dans `ff48_industries` de `/options`.
    """
    item = dict(row)
    item["ff48_number"], item["ff48"] = ff48_industry(item.get("sic"))
    # D262 : la GRANDEUR de `market_cap_usd`, parce que les deux voies
    # d'ingestion n'écrivent pas la même. Une ligne B3 porte la capitalisation
    # d'UNE classe d'actions, une ligne US celle de l'émetteur — mesuré le
    # 2026-12-25, `PETR3` est servie à 61,0 Md $ quand Petrobras pèse
    # 100,6 Md $, soit 39 % de moins, et 8 racines sur 41 du périmètre B3 sont
    # dans ce cas. Dérivé de `shares_basis`, donc aucune colonne de plus et
    # aucun aller-retour de plus. Il NOMME la grandeur ; le tri et la bande de
    # pairs continuent de lire `market_cap`, et les corriger demande une
    # colonne sur une table peuplée (cf. la file).
    item["market_cap_basis"] = capitalisation_basis(
        item.get("shares_basis"), item.get("market_cap_usd")
    )
    return item


async def read_metrics_snapshot(
    session: AsyncSession,
) -> tuple[Any, Any, Any, Any, bool]:
    """Les QUATRE dates des deux sources de ratios, en UNE requête.

    Distinctes du snapshot de l'univers : les jeux se rafraîchissent
    indépendamment, en manuel. Les confondre masquerait un bulk périmé derrière
    un univers frais.

    DEUX DATES DE PLUS POUR LA CVM, et surtout PAS UN ALLER-RETOUR DE PLUS.
    Ajouter une seconde requête aurait coûté un aller-retour complet sur CHAQUE
    réponse du screener, borne active ou non : mesuré depuis ce poste vers
    Railway EU West, l'aller-retour vaut ~21 ms, soit plus que le travail
    serveur de la troisième jointure sur la plupart des périmètres. C'est la
    leçon de la PR #132 appliquée au même endroit : une requête, un aller-retour.

    **Le cinquième champ n'est pas une date, et il est là pour la même raison
    que les deux précédentes : ne pas payer un aller-retour.** Il répond à
    « `discovery_metrics` porte-t-elle au moins une capitalisation hors des
    places américaines ? », et c'est lui qui fait basculer la note servie. Un
    `EXISTS` s'arrête à la première ligne trouvée et attaque l'index de
    `market_cap` ; le mettre dans une seconde requête aurait coûté ~21 ms sur
    CHAQUE réponse pour un booléen.

    Les fondre dans `metrics_snapshot_date` serait en revanche la faute que ce
    champ a été créé pour éviter, un cran plus bas : le bulk SEC est trimestriel
    et manuel, la CVM semestrielle et planifiée (`0 3 1 6,12 *`). Un bulk frais
    masquerait une CVM vieille de huit mois, ou l'inverse.

    `max()` côté CVM et `limit(1)` côté SEC : l'asymétrie est celle du code
    d'avant, gardée pour ne pas changer une valeur servie en passant. Sur la CVM,
    `max()` est le bon choix dès la première écriture — une ingestion
    interrompue laisserait des dates différentes d'une ligne à l'autre, et « la
    première ligne venue » d'une table sans `ORDER BY` n'est pas un choix.
    """
    row = (
        await session.execute(
            select(
                select(FinancialMetrics.snapshot_date).limit(1).scalar_subquery(),
                select(FinancialMetrics.source_snapshot).limit(1).scalar_subquery(),
                select(func.max(CvmFinancialMetrics.snapshot_date)).scalar_subquery(),
                select(func.max(CvmFinancialMetrics.source_snapshot)).scalar_subquery(),
                NON_US_MARKET_CAP_EXISTS,
            )
        )
    ).first()
    if row is None:
        return (None, None, None, None, False)
    return (row[0], row[1], row[2], row[3], bool(row[4]))


async def read_discovery_snapshots(session: AsyncSession) -> dict[str, Any]:
    """Les QUATRE dates d'ingestion de `discovery_metrics`, jamais fondues en une.

    `max()` et non `limit(1)` : une étape n'écrit que les émetteurs qu'elle
    couvre, donc la première ligne venue porte souvent des `null` sur les
    autres étapes. Prendre la date la plus récente de chaque colonne dit
    quand chaque étape a tourné pour la dernière fois — et une étape jamais
    lancée reste `null`, ce qu'un `limit(1)` malchanceux aurait dit aussi
    d'une étape parfaitement à jour.
    """
    row = (
        await session.execute(
            select(
                func.max(DiscoveryMetrics.market_snapshot_date),
                func.max(DiscoveryMetrics.bulk_snapshot_date),
                func.max(DiscoveryMetrics.classification_snapshot_date),
                func.max(DiscoveryMetrics.insider_snapshot_date),
            )
        )
    ).first()
    if row is None:
        return {}
    return {
        "market_snapshot_date": row[0],
        "quality_snapshot_date": row[1],
        "classification_snapshot_date": row[2],
        "insider_snapshot_date": row[3],
    }


def merge_bounds(
    current: MetricBounds | None,
    low: float | None,
    high: float | None,
    count: int,
    universe_code: str,
) -> MetricBounds:
    """Les bornes d'un ratio, ÉTENDUES à une seconde table sans perdre le détail.

    `/options` promet « les bornes RÉELLEMENT observées par ratio ». Depuis que
    le screener peut rendre un ratio brésilien, s'arrêter aux bornes SEC ferait
    de cette phrase une promesse fausse — et pas d'un cheveu : mesuré le
    2026-09-19, le `roa` minimal est de −27 816 côté SEC et de −2 114 023 côté
    CVM. Un curseur calibré sur la première valeur ne peut pas atteindre des
    lignes que le screener, lui, rend.

    `min` et `max` sont donc l'UNION des deux tables, et `count` leur somme.
    Mais une somme seule effacerait ce que ce chantier passe son temps à rendre
    visible : `count_by_source` garde le compte PAR univers, pour qu'un front
    puisse dire « 5 201 lignes SEC et 447 brésiliennes » au lieu de « 5 648 »
    sans savoir de quoi elles sont faites.

    Les `None` ne participent pas : une table sans aucune valeur sur un ratio
    n'abaisse pas le minimum à zéro.
    """
    if current is None:
        return MetricBounds(
            min=low, max=high, count=count, count_by_source={universe_code: count}
        )
    lows = [v for v in (current.min, low) if v is not None]
    highs = [v for v in (current.max, high) if v is not None]
    return MetricBounds(
        min=min(lows) if lows else None,
        max=max(highs) if highs else None,
        count=current.count + count,
        count_by_source={**(current.count_by_source or {}), universe_code: count},
    )


@router.get("/options", response_model=ScreenerOptions)
async def options(
    request: Request,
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
    # D252 (F37) — LA DATE DE SNAPSHOT EST DANS LA CLÉ, et c'est elle qui
    # garantit la fraîcheur, pas le TTL.
    #
    # Six balayages DISTINCT sur 112 611 lignes plus neuf agrégats, ~0,7 s,
    # sans aucun cache. Mettre la date d'ingestion dans la clé fait qu'un
    # `refresh_universe` invalide l'entrée PAR CONSTRUCTION — c'est la leçon
    # que ce dépôt a déjà tirée sur les séries BCE, où l'ancienne clé ne
    # portait que le nom et aurait servi la MRR sous l'étiquette DFR le jour
    # où la série a changé.
    #
    # La lecture du snapshot remonte donc AVANT le travail coûteux. Elle était
    # faite cent lignes plus bas, après les six balayages : y laisser la clé
    # aurait voulu dire payer ce qu'on cherche à éviter avant de pouvoir
    # décider de ne pas le payer.
    snapshot_date, snapshot_source = await read_snapshot(session)

    cache = getattr(request.app.state, "cache", None)
    cle = Cache.build_key(
        "screener",
        f"options_v1_{include_delisted}",
        str(snapshot_date) if snapshot_date else "sans_snapshot",
    )
    if cache is not None:
        en_cache = await cache.get(cle)
        if en_cache is not None:
            return ScreenerOptions(**en_cache)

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
    #
    # DEUX REQUÊTES POUR LES NEUF RATIOS, une par table, et la séparation est
    # OBLIGATOIRE pour la même raison qu'en dessous : mettre les colonnes des
    # deux tables dans un seul `select` ferait inférer à SQLAlchemy un FROM sur
    # les deux, donc un produit cartésien de 6 989 × 512 lignes qui fausserait
    # chaque `min`, `max` et `count` sous un simple `SAWarning`. Un `min()` sur
    # un produit cartésien reste juste par chance ; le `count()`, jamais.
    metric_bounds: dict[str, MetricBounds] = {}
    for universe_code, columns, table in (
        (SEC_METRICS_UNIVERSE, RATIO_COLUMNS_SEC, FinancialMetrics),
        (CVM_METRICS_UNIVERSE, RATIO_COLUMNS_CVM, CvmFinancialMetrics),
    ):
        aggregates: list[Any] = []
        for column in columns.values():
            aggregates += [func.min(column), func.max(column), func.count(column)]
        values = (
            await session.execute(select(*aggregates).select_from(table))
        ).first()
        for index, name in enumerate(columns):
            low, high, count = values[index * 3 : index * 3 + 3]
            metric_bounds[name] = merge_bounds(
                metric_bounds.get(name), low, high, count or 0, universe_code
            )

    # TROISIÈME requête d'agrégats, et la séparation est obligatoire. Mettre les
    # colonnes de `discovery_metrics` dans un `select` précédent ferait inférer
    # à SQLAlchemy un FROM sur les DEUX tables, donc un produit cartésien de
    # 5 763 × 6 985 lignes — qui ne lève pas, ne rend pas d'erreur, et fausse
    # chaque `min`, `max` et `count` en silence sous un simple `SAWarning`.
    #
    # Ces sept métriques n'ont qu'UNE source, et `count_by_source` le dit au lieu
    # de le laisser deviner : une clé unique se lit comme « ce chiffre ne couvre
    # que la SEC », là où l'absence du champ se lirait comme « on n'a pas
    # regardé ».
    discovery_aggregates: list[Any] = []
    for column in DISCOVERY_SORTABLE.values():
        discovery_aggregates += [func.min(column), func.max(column), func.count(column)]
    discovery_values = (
        await session.execute(select(*discovery_aggregates).select_from(DiscoveryMetrics))
    ).first()
    for index, name in enumerate(DISCOVERY_SORTABLE):
        low, high, count = discovery_values[index * 3 : index * 3 + 3]
        metric_bounds[name] = MetricBounds(
            min=low,
            max=high,
            count=count or 0,
            count_by_source={SEC_METRICS_UNIVERSE: count or 0},
        )

    # Les divisions SIC RÉELLEMENT présentes, avec leur compte. Énumérer les dix
    # du manuel proposerait des filtres que la base ne peut pas satisfaire.
    division_counts = (
        await session.execute(
            select(DiscoveryMetrics.sic_division, func.count())
            .where(DiscoveryMetrics.sic_division.is_not(None))
            .group_by(DiscoveryMetrics.sic_division)
        )
    ).all()
    labels = {letter: label for _low, _high, letter, label in SIC_DIVISIONS}
    sic_divisions = [
        {"letter": letter, "label": labels.get(letter), "count": count}
        for letter, count in sorted(division_counts)
    ]
    # Les industries Fama-French RÉELLEMENT peuplées, dérivées des codes SIC
    # présents (387 codes distincts mesurés en Phase 0) : une requête groupée
    # sur la colonne indexée, le rangement en Python par la table publiée.
    sic_counts = (
        await session.execute(
            select(DiscoveryMetrics.sic, func.count())
            .where(DiscoveryMetrics.sic.is_not(None))
            .group_by(DiscoveryMetrics.sic)
        )
    ).all()
    ff48_industries = ff48_facets(dict(sic_counts))

    (
        metrics_snapshot,
        _source,
        cvm_snapshot,
        _cvm_source,
        _non_us_market_cap,
    ) = await read_metrics_snapshot(session)
    discovery = await read_discovery_snapshots(session)
    resultat = ScreenerOptions(
        sector=await distinct(Universe.sector),
        industry=await distinct(Universe.industry),
        country=await distinct(Universe.country),
        market_cap=ordered_caps,
        exchange=await distinct(Universe.exchange),
        mic=await distinct(Universe.mic),
        metrics=metric_bounds,
        sic_divisions=sic_divisions,
        ff48_industries=ff48_industries,
        ff48_source=FF48_SOURCE,
        source=UNIVERSE_SOURCE,
        snapshot_date=snapshot_date,
        snapshot_date_source=snapshot_source,
        metrics_snapshot_date=metrics_snapshot,
        cvm_snapshot_date=cvm_snapshot,
        **discovery,
    )

    if cache is not None:
        await cache.set(
            cle, resultat.model_dump(mode="json"),
            config.CACHE_TTL["screener_options"],
        )

    return resultat


# --- Achats groupés d'initiés — la famille de DÉCOUVERTE ---------------------
#
# Route ajoutée EN FIN DE FICHIER, à dessein : trois chantiers travaillaient en
# parallèle sur ce dépôt le 2026-09-18, et une route insérée au milieu se
# résout en conflit sur chaque hunk voisin.
#
# POURQUOI UNE ROUTE, ET PAS SEULEMENT UN FILTRE. `min_insider_buyers` existe
# aussi sur `/screener`, et il suffirait si la seule question était de filtrer.
# Elle ne l'est pas : la donnée porte une FENÊTRE et un JEU nommés, et un
# payload de screener générique ne les mettrait nulle part en évidence. Servir
# « plusieurs initiés ont acheté récemment » en laissant l'appelant supposer que
# « récemment » veut dire cette semaine serait faux de cinq mois.


@router.get("/insider-cluster-buys", response_model=InsiderClusterResponse)
async def insider_cluster_buys(
    min_buyers: int = Query(
        2,
        ge=1,
        le=50,
        description=(
            "Nombre minimal d'initiés DISTINCTS ayant déclaré un achat sur le "
            "marché. Mesuré sur le jeu `2026q1` : 469 émetteurs à 2 initiés, "
            "266 à 3, 92 à 5."
        ),
    ),
    min_buy_value: float | None = Query(
        None, ge=0, description="Montant minimal acheté, en dollars"
    ),
    min_market_cap: float | None = Query(
        None, ge=0, description="Capitalisation minimale, en dollars"
    ),
    max_market_cap: float | None = Query(
        None, ge=0, description="Capitalisation maximale, en dollars"
    ),
    sector: str | None = Query(None, description="Secteur GICS approximé"),
    country: str | None = Query(
        None, description=f"Pays du siège ; `{ALL_SENTINEL}` pour tous"
    ),
    include_delisted: bool = Query(False, description="Inclure les sociétés délistées"),
    sort: str = Query(
        "insider_buyers",
        pattern="^(insider_buyers|insider_buy_value|market_cap_usd)$",
        description="Tri : nombre d'initiés, montant acheté ou capitalisation",
    ),
    order: str = Query("desc", pattern="^(asc|desc)$"),
    limit: int = Query(SCREENER_DEFAULT_LIMIT, ge=1, le=SCREENER_MAX_LIMIT),
    offset: int = Query(0, ge=0),
    session: AsyncSession = Depends(get_db),
) -> InsiderClusterResponse:
    """Titres où PLUSIEURS initiés ont déclaré un achat sur la même fenêtre.

    UNE MESURE, JAMAIS UN SIGNAL D'ACHAT. Le payload porte le compte d'initiés
    distincts, le montant déclaré et la fenêtre de dépôt du jeu trimestriel ;
    il n'en tire aucune conclusion, exactement comme `/insiders`,
    `/ownership-filings` et `/quality`.

    La source est le jeu **Insider Transactions Data Sets** de la SEC —
    trimestriel, tout le marché en une requête. C'est ce qui rend la famille
    possible : lire les initiés titre par titre coûte 10,6 s à froid, donc
    « quels titres ? » n'était pas une question qu'on pouvait poser.

    Seul le code de transaction `P` (achat sur le marché) est compté. Mesuré
    sur `2026q1` : 5 935 achats, contre 24 690 attributions (`A`) et 27 019
    retenues fiscales (`F`). Compter les attributions ferait passer chaque
    vesting de RSU pour une conviction.

    **La fenêtre est en tête du payload, et ce n'est pas décoratif.** Le jeu
    le plus récent publié au 2026-09-18 est `2026q1` : « récemment » veut dire
    janvier-mars 2026, pas cette semaine. La SEC publie chaque jeu avec
    plusieurs mois de décalage, comme les jeux 13F.
    """
    join_clause = (DiscoveryMetrics.symbol == Universe.symbol)
    metrics_join = (FinancialMetrics.symbol == Universe.symbol)

    filters: list[ColumnElement[bool]] = [
        DiscoveryMetrics.insider_buyers >= min_buyers
    ]
    if not include_delisted:
        filters.append(Universe.delisted.is_(False))
    if min_buy_value is not None:
        filters.append(DiscoveryMetrics.insider_buy_value >= min_buy_value)
    if min_market_cap is not None:
        filters.append(DiscoveryMetrics.market_cap >= min_market_cap)
    if max_market_cap is not None:
        filters.append(DiscoveryMetrics.market_cap <= max_market_cap)
    if sector and not _is_all(sector):
        filters.append(Universe.sector == sector)
    if country and not _is_all(country):
        filters.append(Universe.country == country)

    # PAS de défaut `country=United States` ici, contrairement à `/screener`.
    # Le périmètre est DÉJÀ borné aux déposants de Form 4 auprès de la SEC,
    # c'est-à-dire aux sociétés cotées aux États-Unis ; y superposer un filtre
    # sur le PAYS DU SIÈGE écarterait une société irlandaise cotée au Nasdaq
    # dont cinq dirigeants viennent d'acheter — exactement le titre que cette
    # famille existe pour rendre trouvable.

    columns = INSIDER_CLUSTER_COLUMNS

    sort_column = {
        "insider_buyers": DiscoveryMetrics.insider_buyers,
        "insider_buy_value": DiscoveryMetrics.insider_buy_value,
        "market_cap_usd": DiscoveryMetrics.market_cap,
    }[sort]
    direction = sort_column.desc() if order == "desc" else sort_column.asc()

    total = (
        await session.execute(
            select(func.count())
            .select_from(Universe)
            .join(DiscoveryMetrics, join_clause)
            .where(*filters)
        )
    ).scalar_one()

    rows = (
        (
            await session.execute(
                select(*columns)
                .select_from(Universe)
                # JOIN INTERNE, et c'est la seule route du screener qui en
                # porte un. Un émetteur sans ligne de découverte n'a aucun
                # achat d'initié mesuré ; le rendre avec `insider_buyers: null`
                # dans une famille qui s'appelle « achats groupés » serait la
                # confusion `null`/`0` faite réponse d'API.
                .join(DiscoveryMetrics, join_clause)
                .outerjoin(FinancialMetrics, metrics_join)
                .where(*filters)
                # Départage par `SYMBOL_ORDER`, comme partout : sans ordre
                # total, la pagination rendrait des doublons ou des trous dès
                # que deux titres ont le même nombre d'acheteurs — et c'est le
                # cas de 469 titres à deux acheteurs sur un seul trimestre.
                .order_by(direction.nullslast(), SYMBOL_ORDER)
                .limit(limit)
                .offset(offset)
            )
        )
        .mappings()
        .all()
    )

    window = (
        await session.execute(
            select(
                func.min(DiscoveryMetrics.insider_window_start),
                func.max(DiscoveryMetrics.insider_window_end),
                func.max(DiscoveryMetrics.insider_dataset),
                func.max(DiscoveryMetrics.insider_snapshot_date),
            )
        )
    ).first()

    return InsiderClusterResponse(
        items=[dict(row) for row in rows],
        total=total,
        limit=limit,
        offset=offset,
        min_buyers=min_buyers,
        dataset=window[2] if window else None,
        window_start=window[0] if window else None,
        window_end=window[1] if window else None,
        snapshot_date=window[3] if window else None,
    )
