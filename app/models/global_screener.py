"""Modèles du screener MONDIAL (`/api/v1/screener/global`).

Décision : `docs/global-screener.md`. Mesure : `docs/phase0/global-screener.md`.
Aucun nombre d'ici n'est servi sans être dans le second.

Pourquoi ces modèles vivent à part de `app/models/universe.py` : la réponse de
cette route ne porte AUCUN des neuf ratios que nous calculons, aucune date de
snapshot, et son référentiel de ligne est la COTATION chez Yahoo, pas
l'émetteur de notre table `universe`. Deux formes voisines sous un seul nom
finiraient par être lues l'une pour l'autre.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

#: Code de provenance porté par CHAQUE ligne, au même titre que le
#: `metrics_source` de `/api/v1/screener`. Il ne dit pas « Yahoo » en général :
#: il dit que la ligne vient de la réponse de l'endpoint de SCREENER, dont la
#: forme de cotation est fixe et dont aucune valeur de critère ne sort.
METRICS_SOURCE = "yahoo_screener_quote"

#: Référentiel de la ligne. Notre `universe` range par PAYS DU SIÈGE ; Yahoo
#: range par RÉGION DE COTATION. Les deux comptes ne se comparent pas, et ce
#: champ est là pour qu'on ne l'oublie pas en lisant deux payloads côte à côte.
REFERENTIAL = "yahoo_listing_level"

# --- Raisons d'indisponibilité, NOMMÉES et DISJOINTES ----------------------
#
# Un champ qu'on ne sait pas remplir reste `null` et sa raison est nommée.
# Jamais `0.0`, jamais une valeur plausible.

#: La valeur d'un critère n'est JAMAIS rendue par l'endpoint : une liste
#: `fields` dans le corps POST est ignorée (mesuré, §6).
REASON_CRITERION_VALUE_NOT_SERVED = "valeur_de_critere_non_rendue_par_yahoo"
#: Yahoo ne porte pas ce champ de cotation pour cette ligne.
REASON_QUOTE_FIELD_ABSENT = "champ_absent_de_la_cotation_yahoo"
#: L'unité de la capitalisation n'a pas été mesurée pour cette devise.
REASON_CAP_UNIT_NOT_MEASURED = "unite_de_capitalisation_non_mesuree_pour_cette_devise"

# --- Raisons d'un ZÉRO, nommées et DISJOINTES ------------------------------
#
# Les quatre familles de zéro mesurées au §7 : un zéro sous une borne
# financière n'est pas un verdict, et c'est la règle que back #132 a fermée.

ZERO_REGION_DEAD = "region_sans_ligne_chez_yahoo"
ZERO_EXCHANGE_DEAD = "place_sans_ligne_chez_yahoo"
ZERO_INDUSTRY_DEAD = "industrie_sans_ligne_chez_yahoo"
ZERO_NO_ROW_CARRIES_CRITERION = "aucune_ligne_du_perimetre_ne_porte_le_critere"
ZERO_BOUNDS_TOO_NARROW = "bornes_trop_etroites"
ZERO_PAGE_BEYOND_TOTAL = "page_au_dela_du_total"
ZERO_SCOPE_EMPTY = "perimetre_sans_ligne_chez_yahoo"

ZERO_REASONS: tuple[str, ...] = (
    ZERO_REGION_DEAD,
    ZERO_EXCHANGE_DEAD,
    ZERO_INDUSTRY_DEAD,
    ZERO_SCOPE_EMPTY,
    ZERO_NO_ROW_CARRIES_CRITERION,
    ZERO_BOUNDS_TOO_NARROW,
    ZERO_PAGE_BEYOND_TOTAL,
)

#: Règle d'unité de la capitalisation, servie par ligne. Deux valeurs, et il en
#: faut deux : la cotation peut être en SOUS-UNITÉ quand la capitalisation ne
#: l'est pas.
CAP_UNIT_MAJOR_MEASURED = "unite_majeure_mesuree"
CAP_UNIT_QUOTE_CURRENCY = "devise_de_cotation"

#: La note servie sur chaque réponse. Elle dit les trois choses qu'un appelant
#: ne peut pas deviner du payload : d'où viennent les lignes, ce que la source
#: ne rend pas, et pourquoi aucun montant n'est bornable.
GLOBAL_SCREENER_NOTE = (
    "Présélection servie depuis l'endpoint de screener de Yahoo Finance, qui "
    "est une API INTERNE sans contrat ni version. Trois limites mesurées le "
    "2026-10-04 et écrites dans docs/phase0/global-screener.md. (1) Les "
    "critères sont FILTRABLES et jamais SERVABLES : une liste de champs "
    "demandée dans le corps de la requête est ignorée, la réponse porte 82 "
    "clés de cotation de forme fixe et aucune n'est le critère filtré. (2) "
    "Aucune borne MONÉTAIRE n'est acceptée : les montants sont dans la devise "
    "de l'émetteur, un même nombre valant une unité de dollar, de yen ou de "
    "réal selon la ligne. (3) Le périmètre est OBLIGATOIRE : une requête sans "
    "région ni place rend 234 066 lignes chez Yahoo, soit son univers actions "
    "entier. Le prix est dans price_unit, qui peut être une sous-unité, et la "
    "capitalisation dans market_cap_unit, qui est l'unité majeure de la même "
    "devise ; les deux ne sont pas interchangeables. Cette route ne classe "
    "rien et ne recommande rien."
)


class GlobalScreenerFilter(BaseModel):
    """Un filtre RÉELLEMENT envoyé à Yahoo, avec son unité et son champ."""

    criterion: str
    yahoo_field: str
    operator: str
    value: float
    unit: str


class GlobalScreenerCoverage(BaseModel):
    """Combien de lignes du PÉRIMÈTRE portent le critère, et combien non.

    La leçon de back #132 : dire qu'une absence arrive sans dire à quel point
    laisse lire « le critère est rare » là où il faut lire « la question n'a
    pas pu être posée ». Mesuré sur 8306.T (Mitsubishi UFJ) : 13 des 21
    critères sondés rendent null, dont les quatre de levier.
    """

    criterion: str
    yahoo_field: str
    rows_with_criterion: int | None = None
    rows_without_criterion: int | None = None


class GlobalScreenerRefusal(BaseModel):
    """Une borne REFUSÉE, avec le nom de sa raison.

    Servie par `/options`, jamais dans une liste de résultats : une borne
    refusée fait répondre 422 à la route de présélection, elle ne la traverse
    pas. Un refus qu'on ne lit nulle part se lit comme une fonction manquante,
    d'où sa présence dans les options.
    """

    criterion: str
    unavailable_reason: str


class GlobalScreenerCriterion(BaseModel):
    """Une borne ACCEPTÉE, avec son champ amont, son opérateur et son UNITÉ.

    L'unité est le champ qui compte pour un appelant : `total_debt_to_equity_max`
    attend un POURCENTAGE là où `net_debt_to_ebitda_max` attend un RAPPORT, et
    rien dans les deux noms ne le dit.
    """

    criterion: str
    yahoo_field: str
    operator: str
    unit: str
    label: str


class GlobalScreenerItem(BaseModel):
    """Une ligne de COTATION chez Yahoo, et rien de plus.

    `metrics_source` nomme la provenance au niveau de la LIGNE, comme
    `/api/v1/screener` le fait depuis back #136 : une place de cotation n'est
    pas une source comptable, et deux référentiels ne se fondent pas en
    silence. Le front n'en consommait aucun au 2026-10-03 ; il est servi
    quand même, parce qu'une liste sans provenance se mélange à la première
    occasion.
    """

    symbol: str
    name: str | None = None
    exchange: str | None = None
    exchange_name: str | None = None
    # Le `market` de Yahoo (`fr_market`, `jp_market`) et PAS le code de
    # région demandé : ce sont deux vocabulaires, et le code demandé est
    # déjà servi dans `scope`. Les confondre ferait croire qu'une ligne
    # porte sa région alors qu'elle porte son marché.
    market: str | None = None
    quote_type: str | None = None

    price: float | None = None
    price_currency: str | None = None
    price_unit: str | None = None

    market_cap: float | None = None
    market_cap_unit: str | None = None
    market_cap_unit_rule: str | None = None

    reporting_currency: str | None = None

    pe_trailing: float | None = None
    forward_pe: float | None = None
    price_to_book: float | None = None
    eps_trailing_12m: float | None = None
    book_value_per_share: float | None = None
    dividend_yield_pct: float | None = None
    volume: float | None = None
    average_volume_3m: float | None = None
    fifty_two_week_low: float | None = None
    fifty_two_week_high: float | None = None

    unavailable_reasons: dict[str, str] = Field(default_factory=dict)
    metrics_source: str = METRICS_SOURCE


class GlobalScreenerResponse(BaseModel):
    """Réponse de `/api/v1/screener/global`."""

    items: list[GlobalScreenerItem]
    total: int | None = None
    limit: int
    offset: int
    page_size_max: int

    scope: dict[str, Any]
    scope_total: int | None = None

    filters_applied: list[GlobalScreenerFilter]
    criteria_coverage: list[GlobalScreenerCoverage]
    # Pas de `criteria_refused` ICI : une borne refusée ne traverse jamais la
    # route, elle la fait répondre 422 avec sa raison nommée. Un champ qui
    # serait toujours vide se lirait comme une garantie et n'en serait pas une.
    # La liste complète des refus est servie par `/options`.

    # D270 : le tri a lieu CHEZ YAHOO, sur des montants qui sont chacun dans la
    # devise de leur ligne. Mesuré le 2026-12-25 sur `exchange=LSE`,
    # `sort=price` : QUATRE unités dans la colonne triée (USD, CHF, JPY, GBp),
    # déclarées par le payload lui-même. Et l'ordre est FAUX, pas seulement
    # l'étiquette — la capitalisation de Konami (4 340 513 767 424 JPY) vaut
    # 3,39 fois EN NOMBRE celle de Berkshire (1 280 678 690 816 USD), donc un
    # tri décroissant met Konami devant. Rien n'est retrié : chaque valeur est
    # juste dans sa devise, le tri est celui de la source, et retrier
    # demanderait un taux de change par ligne. On NOMME.
    sort_comparability: dict[str, Any] | None = None

    # Lot 3-3c : présent seulement avec `exclude_activities`. Ce que la
    # vérification sur la fiche a retiré de LA PAGE, ligne par ligne, et ce
    # qu'elle a gardé sans savoir — `shariah_activities.fiche_exclusion`.
    activity_exclusion: dict[str, Any] | None = None

    zero_reason: str | None = None
    unavailable_reason: str | None = None

    source: str = "yahoo_screener"
    source_kind: str = "unofficial_yahoo_internal_api"
    referential: str = REFERENTIAL
    # D133 : `fifty_two_week_high` / `low` sont des extrêmes de SÉANCE, 43 cas
    # sur 44 sur 22 titres (`docs/phase0/base-52-semaines.md`).
    high_low_52w_basis: str = "intraday"
    criterion_values_served: bool = False
    criterion_values_reason: str = REASON_CRITERION_VALUE_NOT_SERVED
    note: str = GLOBAL_SCREENER_NOTE


class GlobalScreenerOptions(BaseModel):
    """Les valeurs qui RÉPONDENT, et celles que la bibliothèque déclare à tort.

    Servir les deux listes côte à côte est le seul moyen de distinguer « cette
    place n'existe pas » de « cette place rend zéro en silence ».
    """

    regions: list[str]
    exchanges: list[str]
    sectors: list[str]
    industries: list[str]

    regions_declared_but_empty: list[str]
    exchanges_declared_but_empty: list[str]
    industries_declared_but_empty: list[str]

    criteria: list[GlobalScreenerCriterion]
    criteria_refused: list[GlobalScreenerRefusal]

    page_size_max: int
    source: str = "yahoo_screener"
    note: str = GLOBAL_SCREENER_NOTE
