"""Screener MONDIAL — l'autre chemin, et il n'interroge PAS notre base.

Décision : `docs/global-screener.md`. Mesure : `docs/phase0/global-screener.md`,
produite par `scripts/measure_global_screener.py`. Tout nombre servi par ce
module est dans le second.

CE QUE CETTE SOURCE EST, ET CE QU'ELLE N'EST PAS
------------------------------------------------
`yf.screen` poste sur `query2.finance.yahoo.com/v1/finance/screener`, une API
INTERNE de Yahoo : aucun contrat, aucune version, aucune documentation
publique. Même doctrine que `app/services/yahoo_discovery.py` — ce service ne
lève jamais, il NOMME ce qui a manqué.

LES SIX FAITS MESURÉS QUI DICTENT TOUT LE CODE D'EN DESSOUS
-----------------------------------------------------------
1. **Un nom de critère inconnu de Yahoo n'est pas une erreur : c'est un filtre
   PERDU.** Mesuré : un `GT` sur `zzz_pas_un_champ` rend le périmètre entier
   (885 lignes sur `exchange=PAR`, soit son total exact), statut 200, sans un
   mot. C'est pour ça qu'aucun nom de champ ne vient jamais de l'appelant :
   `CRITERIA` est une table FERMÉE, et un test confronte chacun de ses champs
   à la table de la bibliothèque.
2. **Le piège de la bibliothèque, mesuré.**
   `yfinance.const.EQUITY_SCREENER_FIELDS` porte une seule chaîne là où il en
   faut deux, faute d'une virgule :
   `netepsbasic.lasttwelvemonthsnetepsdiluted.lasttwelvemonths`. Yahoo la
   refuse comme champ de tri (400) et l'IGNORE comme filtre. Les deux vrais
   champs, eux, répondent : 515 lignes chacun sur `region=fr`. Ils ne sont pas
   servis pour autant — un bénéfice par action est un MONTANT, cf. 4.
3. **Aucune valeur de critère n'est jamais rendue.** Une liste `fields` dans le
   corps POST est ignorée ; la réponse porte 82 clés de cotation de forme fixe.
   Les 85 critères sont donc filtrables et non servables.
4. **Les montants sont dans la devise de l'ÉMETTEUR.** `7203.T` rend
   33 826 197 733 376 avec `currency: JPY`. Aucune borne monétaire n'est donc
   acceptée : un seuil unique ne comparerait rien.
5. **Le prix et la capitalisation n'ont pas la même unité.** Identité
   `capitalisation / (prix × actions)` mesurée à 0,0100 sur les lignes cotées
   en sous-unité et à 1,0000 ailleurs : le prix est dans `currency` (qui peut
   être `GBp`, `ZAc`, `ILA`), la capitalisation dans l'unité MAJEURE de cette
   même devise. `financialCurrency` n'est l'unité de rien ici.
6. **Un zéro ne porte aucune marque.** Région inconnue, place inconnue,
   industrie mal orthographiée dans la table de la bibliothèque et bornes trop
   étroites rendent tous `total: 0` en 200. D'où `zero_reason`.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from typing import Any, Callable

from app.cache import Cache
from app.config import CACHE_TTL
from app.models.global_screener import (
    CAP_UNIT_MAJOR_MEASURED,
    CAP_UNIT_QUOTE_CURRENCY,
    METRICS_SOURCE,
    REASON_CAP_UNIT_NOT_MEASURED,
    REASON_QUOTE_FIELD_ABSENT,
    ZERO_BOUNDS_TOO_NARROW,
    ZERO_EXCHANGE_DEAD,
    ZERO_INDUSTRY_DEAD,
    ZERO_NO_ROW_CARRIES_CRITERION,
    ZERO_PAGE_BEYOND_TOTAL,
    ZERO_REGION_DEAD,
    ZERO_SCOPE_EMPTY,
)
from app.services.total_return import MINOR_UNIT_PARENT, is_minor_unit_currency

logger = logging.getLogger(__name__)

CACHE_VERSION = "v1"

#: Plafond de page de Yahoo. Mesuré : 250 passe, 251 rend
#: `400 — size is too large`. La route borne AVANT d'appeler.
PAGE_SIZE_MAX = 250

#: Unité d'un critère servie dans `filters_applied`. Deux valeurs seulement,
#: et aucune n'est une devise : seules les grandeurs SANS DIMENSION passent.
UNIT_PERCENT = "pourcentage"
UNIT_RATIO = "rapport"


@dataclass(frozen=True)
class Criterion:
    """Un critère ACCEPTÉ : son champ Yahoo, son opérateur, son unité."""

    yahoo_field: str
    operator: str
    unit: str
    label: str


#: La table FERMÉE des bornes acceptées. Toutes sans dimension, toutes avec
#: leur unité MESURÉE sur 2222.SR face à `.info` du même titre (§5.3).
#:
#: `total_debt_to_equity_max` et `lt_debt_to_equity_max` sont en POURCENTAGE
#: là où le `max_lt_debt_to_equity` de `/api/v1/screener` est un RAPPORT. Deux
#: noms différents, et l'unité servie dans chaque réponse : c'est le seul moyen
#: qu'un appelant ne passe pas 0,5 là où il faut 50.
CRITERIA: dict[str, Criterion] = {
    # Levier — la raison d'être de cette route.
    "net_debt_to_ebitda_min": Criterion(
        "netdebtebitda.lasttwelvemonths", "gt", UNIT_RATIO, "dette nette / EBITDA"),
    "net_debt_to_ebitda_max": Criterion(
        "netdebtebitda.lasttwelvemonths", "lt", UNIT_RATIO, "dette nette / EBITDA"),
    "total_debt_to_ebitda_max": Criterion(
        "totaldebtebitda.lasttwelvemonths", "lt", UNIT_RATIO, "dette totale / EBITDA"),
    "total_debt_to_equity_max": Criterion(
        "totaldebtequity.lasttwelvemonths", "lt", UNIT_PERCENT,
        "dette totale / fonds propres"),
    "lt_debt_to_equity_max": Criterion(
        "ltdebtequity.lasttwelvemonths", "lt", UNIT_PERCENT,
        "dette long terme / fonds propres"),
    "ebit_interest_coverage_min": Criterion(
        "ebitinterestexpense.lasttwelvemonths", "gt", UNIT_RATIO,
        "EBIT / charges d'intérêts"),
    "ebitda_interest_coverage_min": Criterion(
        "ebitdainterestexpense.lasttwelvemonths", "gt", UNIT_RATIO,
        "EBITDA / charges d'intérêts"),
    # Rentabilité.
    "roe_min": Criterion(
        "returnonequity.lasttwelvemonths", "gt", UNIT_PERCENT,
        "rentabilité des capitaux propres"),
    "roe_max": Criterion(
        "returnonequity.lasttwelvemonths", "lt", UNIT_PERCENT,
        "rentabilité des capitaux propres"),
    "roa_min": Criterion(
        "returnonassets.lasttwelvemonths", "gt", UNIT_PERCENT,
        "rentabilité de l'actif"),
    "roic_min": Criterion(
        "returnontotalcapital.lasttwelvemonths", "gt", UNIT_PERCENT,
        "rentabilité du capital total"),
    "gross_margin_min": Criterion(
        "grossprofitmargin.lasttwelvemonths", "gt", UNIT_PERCENT, "marge brute"),
    "net_margin_min": Criterion(
        "netincomemargin.lasttwelvemonths", "gt", UNIT_PERCENT, "marge nette"),
    "ebitda_margin_min": Criterion(
        "ebitdamargin.lasttwelvemonths", "gt", UNIT_PERCENT, "marge d'EBITDA"),
    # Liquidité.
    "current_ratio_min": Criterion(
        "currentratio.lasttwelvemonths", "gt", UNIT_RATIO, "liquidité générale"),
    "current_ratio_max": Criterion(
        "currentratio.lasttwelvemonths", "lt", UNIT_RATIO, "liquidité générale"),
    "quick_ratio_min": Criterion(
        "quickratio.lasttwelvemonths", "gt", UNIT_RATIO, "liquidité réduite"),
    # Valorisation — bornes seulement, jamais servies comme mesures.
    "pe_min": Criterion(
        "peratio.lasttwelvemonths", "gt", UNIT_RATIO, "cours / bénéfice"),
    "pe_max": Criterion(
        "peratio.lasttwelvemonths", "lt", UNIT_RATIO, "cours / bénéfice"),
    "price_to_book_max": Criterion(
        "pricebookratio.quarterly", "lt", UNIT_RATIO, "cours / actif net"),
    "ev_to_ebitda_max": Criterion(
        "lastclosetevebitda.lasttwelvemonths", "lt", UNIT_RATIO,
        "valeur d'entreprise / EBITDA"),
    "ev_to_sales_max": Criterion(
        "lastclosetevtotalrevenue.lasttwelvemonths", "lt", UNIT_RATIO,
        "valeur d'entreprise / chiffre d'affaires"),
    "dividend_yield_min": Criterion(
        "forward_dividend_yield", "gt", UNIT_PERCENT, "rendement du dividende"),
    "dividend_yield_max": Criterion(
        "forward_dividend_yield", "lt", UNIT_PERCENT, "rendement du dividende"),
    # Croissance. `revenue_growth_1y_min` borne la croissance sur DOUZE MOIS
    # GLISSANTS. Ce n'est pas `.info["revenueGrowth"]`, qui est trimestriel en
    # glissement annuel : mesuré 5,40540 contre 0,282 sur 2222.SR. Deux
    # grandeurs, pas deux unités.
    "revenue_growth_1y_min": Criterion(
        "totalrevenues1yrgrowth.lasttwelvemonths", "gt", UNIT_PERCENT,
        "croissance du chiffre d'affaires sur douze mois glissants"),
    "eps_growth_1y_min": Criterion(
        "dilutedeps1yrgrowth.lasttwelvemonths", "gt", UNIT_PERCENT,
        "croissance du bénéfice par action dilué sur douze mois glissants"),
    "ebitda_growth_1y_min": Criterion(
        "ebitda1yrgrowth.lasttwelvemonths", "gt", UNIT_PERCENT,
        "croissance de l'EBITDA sur douze mois glissants"),
}

#: Les critères REFUSÉS, par leur nom d'appelant, avec la raison. Servis en
#: clair par `/options` : un refus qu'on ne lit nulle part se lit comme une
#: absence de la fonction.
REFUSED_CRITERIA: dict[str, str] = {
    "eps_basic_min": "borne_monetaire_non_comparable_entre_places",
    "eps_diluted_min": "borne_monetaire_non_comparable_entre_places",
    "market_cap_min": "borne_monetaire_non_comparable_entre_places",
    "market_cap_max": "borne_monetaire_non_comparable_entre_places",
    "total_debt_max": "borne_monetaire_non_comparable_entre_places",
    "ebitda_min": "borne_monetaire_non_comparable_entre_places",
    "revenue_min": "borne_monetaire_non_comparable_entre_places",
    "free_cash_flow_min": "borne_monetaire_non_comparable_entre_places",
    "consecutive_years_of_dividend_growth_min": "critere_en_erreur_chez_yahoo",
    "short_interest_max": "couverture_americaine_seulement",
    "short_percentage_of_float_max": "couverture_americaine_seulement",
    "days_to_cover_short_max": "couverture_americaine_seulement",
    "esg_score_min": "score_de_jugement_tiers",
    "environmental_score_min": "score_de_jugement_tiers",
    "social_score_min": "score_de_jugement_tiers",
    "governance_score_min": "score_de_jugement_tiers",
    "highest_controversy_max": "score_de_jugement_tiers",
    "peer_group": "notion_de_fonds_hors_perimetre_actions",
    "predefined_screen": "ecran_predefini_hors_perimetre",
}

#: Les champs Yahoo dont ce module refuse de faire une borne, avec la raison.
#: Séparé de `REFUSED_CRITERIA` à dessein : celui-ci se confronte à la table de
#: la bibliothèque dans un test, l'autre est un vocabulaire d'appelant.
REFUSED_YAHOO_FIELDS: dict[str, str] = {
    "netepsbasic.lasttwelvemonthsnetepsdiluted.lasttwelvemonths":
        "champ_concatene_dans_la_bibliotheque",
    "netepsbasic.lasttwelvemonths": "borne_monetaire_non_comparable_entre_places",
    "netepsdiluted.lasttwelvemonths": "borne_monetaire_non_comparable_entre_places",
    "consecutive_years_of_dividend_growth_count": "critere_en_erreur_chez_yahoo",
    "short_interest.value": "couverture_americaine_seulement",
    "short_percentage_of_float.value": "couverture_americaine_seulement",
    "short_percentage_of_shares_outstanding.value": "couverture_americaine_seulement",
    "short_interest_percentage_change.value": "couverture_americaine_seulement",
    "days_to_cover_short.value": "couverture_americaine_seulement",
    "esg_score": "score_de_jugement_tiers",
    "environmental_score": "score_de_jugement_tiers",
    "social_score": "score_de_jugement_tiers",
    "governance_score": "score_de_jugement_tiers",
    "highest_controversy": "score_de_jugement_tiers",
}

# --- Les valeurs catégorielles DÉCLARÉES par la bibliothèque et MORTES -----
#
# Chacune rend `total: 0` en 200, sans un mot. Elles sont refusées par NOM,
# avec leur raison, plutôt que relayées pour rendre un zéro muet.

REGIONS_DECLARED_BUT_EMPTY: frozenset[str] = frozenset(
    {"co", "lk", "pe", "ph", "pk", "ru", "sr", "sw", "vn"}
)

EXCHANGES_DECLARED_BUT_EMPTY: frozenset[str] = frozenset(
    {"BER", "CXI", "FKA", "OEM", "PHP", "PHS", "SAP", "YHD"}
)

#: Les 56 libellés d'industrie que la table de la bibliothèque a dépouillés de
#: leur ponctuation — `Oil Gas Integrated` au lieu d'`Oil & Gas Integrated`,
#: `Reit Diversified` au lieu de `REIT - Diversified`. Tous rendent 0 en 200.
INDUSTRIES_DECLARED_BUT_EMPTY: frozenset[str] = frozenset({
    "Aerospace Defense", "Airports Air Services", "Banks Diversified",
    "Banks Regional", "Beverages - Brewers", "Beverages - Non-Alcoholic",
    "Beverages - Wineries & Distilleries", "Building Products Equipment",
    "Business Equipment Supplies", "Diagnostics Research",
    "Drug Manufacturers General", "Drug Manufacturers Specialty Generic",
    "Electrical Equipment Parts", "Electronics Computer Distribution",
    "Engineering Construction", "Farm Heavy Construction Machinery",
    "Financial Data Stock Exchanges", "Insurance Diversified", "Insurance Life",
    "Insurance Property Casualty", "Insurance Reinsurance", "Insurance Specialty",
    "Integrated Freight Logistics", "Medical Instruments Supplies",
    "Oil Gas Drilling", "Oil Gas E P", "Oil Gas Equipment Services",
    "Oil Gas Integrated", "Oil Gas Midstream", "Oil Gas Refining Marketing",
    "Pollution Treatment Controls", "Real Estate Development",
    "Real Estate Diversified", "Reit Diversified", "Reit Healthcare Facilities",
    "Reit Hotel Motel", "Reit Industrial", "Reit Mortgage", "Reit Office",
    "Reit Residential", "Reit Retail", "Reit Specialty",
    "Rental Leasing Services", "Scientific Technical Instruments",
    "Security Protection Services", "Semiconductor Equipment Materials",
    "Software Application", "Software Infrastructure",
    "Staffing Employment Services", "Tools Accessories", "Utilities Diversified",
    "Utilities Independent Power Producers", "Utilities Regulated Electric",
    "Utilities Regulated Gas", "Utilities Regulated Water", "Utilities Renewable",
})


def _declared(field: str) -> list[str]:
    """Les valeurs que la bibliothèque DÉCLARE pour un champ catégoriel.

    `EQUITY_SCREENER_EQ_MAP["exchange"]` est un DICTIONNAIRE pays → places, et
    non une liste de places : `exchange=fr` rend 0 parce que `fr` est une clé.
    C'est la lecture qui coûte le plus cher si on la rate.
    """
    from yfinance.screener.query import EQUITY_SCREENER_EQ_MAP

    raw = EQUITY_SCREENER_EQ_MAP[field]
    if isinstance(raw, dict):
        return sorted(set().union(*raw.values()))
    return sorted(raw)


def live_regions() -> list[str]:
    return [v for v in _declared("region") if v not in REGIONS_DECLARED_BUT_EMPTY]


def live_exchanges() -> list[str]:
    return [v for v in _declared("exchange") if v not in EXCHANGES_DECLARED_BUT_EMPTY]


def live_sectors() -> list[str]:
    return _declared("sector")


def live_industries() -> list[str]:
    return [v for v in _declared("industry")
            if v not in INDUSTRIES_DECLARED_BUT_EMPTY]


# --- Construction de la requête -------------------------------------------


def scope_clauses(
    region: str | None,
    exchange: str | None,
    sector: str | None,
    industry: str | None,
) -> list[dict[str, Any]]:
    """Les clauses de PÉRIMÈTRE, dans un ordre stable."""
    out: list[dict[str, Any]] = []
    for field, value in (("region", region), ("exchange", exchange),
                         ("sector", sector), ("industry", industry)):
        if value is not None:
            out.append({"operator": "EQ", "operands": [field, value]})
    return out


def bound_clauses(bounds: dict[str, float]) -> list[dict[str, Any]]:
    """Les clauses de BORNE, dans l'ordre de `CRITERIA` — stable, donc cachable."""
    out: list[dict[str, Any]] = []
    for name, criterion in CRITERIA.items():
        value = bounds.get(name)
        if value is None:
            continue
        out.append({
            "operator": criterion.operator.upper(),
            "operands": [criterion.yahoo_field, float(value)],
        })
    return out


def build_query(clauses: list[dict[str, Any]]) -> dict[str, Any]:
    """Assemble les clauses en une requête Yahoo.

    **Une seule clause ne s'enveloppe PAS dans un `AND`** : mesuré,
    `EquityQuery('and', [une_seule])` lève `ValueError: Operand must be length
    longer than 1`, et un `AND` à opérandes vides rend
    `400 — Unable to generate query`.
    """
    if not clauses:
        raise ValueError("aucune clause : le périmètre est obligatoire")
    if len(clauses) == 1:
        return clauses[0]
    return {"operator": "AND", "operands": clauses}


def to_equity_query(query: dict[str, Any]) -> Any:
    """Reconstruit un `EquityQuery` depuis le dictionnaire.

    Pourquoi passer par la bibliothèque alors qu'on sait poster le corps
    soi-même : son validateur est un SECOND garde-fou contre le mode de panne
    le plus dangereux de cette source — un nom de champ inconnu, qu'elle
    refuse et que Yahoo accepterait en élargissant la réponse.
    """
    from yfinance import EquityQuery

    operator = query["operator"]
    operands = query["operands"]
    if operator == "AND" or operator == "OR":
        return EquityQuery(operator.lower(), [to_equity_query(o) for o in operands])
    return EquityQuery(operator.lower(), list(operands))


# --- Mise en forme d'une ligne ---------------------------------------------

#: Les clés de cotation RÉELLEMENT présentes dans la réponse, et le nom sous
#: lequel on les sert. Rien d'autre n'est servi : la réponse porte 82 clés, et
#: en inventer une serait une donnée reconstruite sans le dire.
QUOTE_NUMBERS: tuple[tuple[str, str], ...] = (
    ("price", "regularMarketPrice"),
    ("market_cap", "marketCap"),
    ("pe_trailing", "trailingPE"),
    ("forward_pe", "forwardPE"),
    ("price_to_book", "priceToBook"),
    ("eps_trailing_12m", "epsTrailingTwelveMonths"),
    ("book_value_per_share", "bookValue"),
    ("dividend_yield_pct", "dividendYield"),
    ("volume", "regularMarketVolume"),
    ("average_volume_3m", "averageDailyVolume3Month"),
    ("fifty_two_week_low", "fiftyTwoWeekLow"),
    ("fifty_two_week_high", "fiftyTwoWeekHigh"),
)


#: Sous-unité mesurée PAR CE LOT et absente de la table du dépôt. Le fils
#: koweïtien a un facteur de **MILLE**, pas de cent : l'identité
#: `capitalisation / (prix × actions)` vaut **0,00100** sur les quatre lignes
#: de `KUW` qui portent les trois champs (BOUBYAN.KW, ZAIN.KW, MABANEE.KW,
#: GBK.KW), là où elle vaut 0,0100 sur GBp, ZAc et ILA.
#:
#: **Elle vit ICI et PAS dans `total_return`**, dont le `MINOR_UNIT_FACTOR`
#: vaut 100 et dont toute la reconstruction du rendement total dépend. Y
#: ajouter une devise à facteur mille casserait cette reconstruction en
#: silence. Le facteur n'est d'ailleurs pas utilisé ici : seul le NOM de
#: l'unité majeure est servi, la conversion n'est jamais faite.
EXTRA_MINOR_UNIT_PARENT: dict[str, str] = {"KWF": "KWD"}


def market_cap_unit(currency: str | None) -> tuple[str | None, str, str | None]:
    """(unité de la capitalisation, nom de la règle, raison si inconnue).

    Mesuré sur 40 lignes de 11 places par l'identité
    `capitalisation / (prix × actions)` : **0,0100** sur les cotations en
    sous-unité à facteur cent, **0,00100** sur le fils koweïtien, **1,0000**
    ailleurs. Autrement dit la capitalisation est dans l'unité MAJEURE de la
    devise de COTATION, le facteur déjà appliqué par Yahoo — et il ne faut
    surtout pas l'appliquer une seconde fois.

    Les sous-unités à facteur cent viennent de `total_return.MINOR_UNIT_PARENT`,
    la table du dépôt, et non d'une copie qui divergerait.

    Hors de ces tables, l'unité servie est la devise de cotation TELLE QUELLE
    et la règle le dit (`devise_de_cotation`) : aucune casse n'est interprétée
    comme une marque de sous-unité, parce que `KWF` est tout en capitales et
    EST une sous-unité — la mesure interdit cette heuristique.
    """
    if currency is None:
        return None, CAP_UNIT_QUOTE_CURRENCY, REASON_CAP_UNIT_NOT_MEASURED
    if is_minor_unit_currency(currency):
        return MINOR_UNIT_PARENT[currency], CAP_UNIT_MAJOR_MEASURED, None
    parent = EXTRA_MINOR_UNIT_PARENT.get(currency)
    if parent is not None:
        return parent, CAP_UNIT_MAJOR_MEASURED, None
    return currency, CAP_UNIT_QUOTE_CURRENCY, None


def shape_item(quote: dict[str, Any]) -> dict[str, Any]:
    """Une ligne de cotation Yahoo → une ligne servie, refus nommés compris."""
    reasons: dict[str, str] = {}
    out: dict[str, Any] = {
        "symbol": str(quote.get("symbol") or ""),
        "name": quote.get("longName") or quote.get("shortName"),
        "exchange": quote.get("exchange"),
        "exchange_name": quote.get("fullExchangeName"),
        "market": quote.get("market"),
        "quote_type": quote.get("quoteType"),
        "metrics_source": METRICS_SOURCE,
    }
    for served, key in QUOTE_NUMBERS:
        value = quote.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            out[served] = None
            reasons[served] = REASON_QUOTE_FIELD_ABSENT
        else:
            out[served] = float(value)

    currency = quote.get("currency")
    out["price_currency"] = currency
    out["price_unit"] = currency
    if currency is None:
        reasons["price_unit"] = REASON_QUOTE_FIELD_ABSENT
    unit, rule, unit_reason = market_cap_unit(currency)
    out["market_cap_unit"] = unit
    out["market_cap_unit_rule"] = rule
    if unit_reason is not None:
        reasons["market_cap_unit"] = unit_reason
    out["reporting_currency"] = quote.get("financialCurrency")
    out["unavailable_reasons"] = reasons
    return out


# --- Raison d'un zéro ------------------------------------------------------


def dead_scope_reason(
    region: str | None, exchange: str | None, industry: str | None
) -> str | None:
    """Une valeur de périmètre DÉCLARÉE par la bibliothèque et morte chez Yahoo."""
    if region is not None and region in REGIONS_DECLARED_BUT_EMPTY:
        return ZERO_REGION_DEAD
    if exchange is not None and exchange in EXCHANGES_DECLARED_BUT_EMPTY:
        return ZERO_EXCHANGE_DEAD
    if industry is not None and industry in INDUSTRIES_DECLARED_BUT_EMPTY:
        return ZERO_INDUSTRY_DEAD
    return None


def zero_reason(
    total: int | None,
    rows_returned: int,
    offset: int,
    scope_total: int | None,
    coverage: list[dict[str, Any]],
    scope_dead: str | None,
) -> str | None:
    """Le NOM de la raison d'un zéro, ou `None` quand il n'y a pas de zéro.

    Les raisons sont DISJOINTES et leur PRÉCÉDENCE est écrite : un périmètre
    mort prime sur une absence de critère, qui prime sur des bornes trop
    étroites. Confondre les trois enverrait chercher la panne au mauvais
    endroit — la leçon du `reason` de FINRA.
    """
    if scope_dead is not None:
        return scope_dead
    if rows_returned > 0:
        return None
    if total and offset >= total:
        return ZERO_PAGE_BEYOND_TOTAL
    if total:
        # Des lignes existent, la page est vide : ce n'est pas un zéro.
        return None
    if not scope_total:
        return ZERO_SCOPE_EMPTY
    for entry in coverage:
        if entry.get("rows_with_criterion") == 0:
            return ZERO_NO_ROW_CARRIES_CRITERION
    return ZERO_BOUNDS_TOO_NARROW


# --- Le service ------------------------------------------------------------

#: La signature d'un posteur : `(requête, taille, décalage, tri, décroissant)`
#: → la réponse brute de Yahoo. Injectable, pour que la suite de tests rejoue
#: des réponses FIGÉES sans jamais fabriquer un payload.
Fetcher = Callable[[dict[str, Any], int, int, str, bool], dict[str, Any]]


class YahooGlobalScreener:
    """Accès réseau. yfinance est synchrone → tout passe par `to_thread`.

    Ce service **ne lève jamais** : il rend un dictionnaire qui NOMME la panne,
    comme `YahooDiscoveryService`. Une API interne sans contrat est précisément
    celle dont une panne ne doit pas remonter en 500 (back #130).
    """

    def __init__(self, cache: Cache, fetcher: Fetcher | None = None) -> None:
        self.cache = cache
        self._fetcher = fetcher
        self._session: Any = None

    def _get_session(self) -> Any:
        if self._session is None:
            # D308 : la session mesurée, sinon elle remplace celle du service
            # dans le singleton de yfinance, budget et drapeau d'abandon compris.
            from app.services.yfinance_service import session_yahoo

            self._session = session_yahoo("chrome")
        return self._session

    async def close(self) -> None:
        session = self._session
        self._session = None
        if session is not None:
            try:
                await asyncio.to_thread(session.close)
            except Exception as e:  # noqa: BLE001
                logger.debug("Fermeture de session yahoo_global_screener : %s", e)

    def _fetch_sync(
        self,
        query: dict[str, Any],
        size: int,
        offset: int,
        sort_field: str,
        sort_desc: bool,
    ) -> dict[str, Any]:
        """Un appel, et il NOMME son issue. `repair` n'a rien à faire ici."""
        import yfinance as yf

        from app.services.yfinance_service import YFinanceService

        try:
            raw = yf.screen(
                to_equity_query(query),
                size=size,
                offset=offset,
                sortField=sort_field,
                sortAsc=not sort_desc,
                session=self._get_session(),
            )
        except ValueError as e:
            # Le validateur de la bibliothèque. C'est le garde-fou contre le
            # filtre perdu, et il ne doit pas se lire comme une panne réseau.
            return {"kind": "rejected_by_library", "detail": str(e)}
        except Exception as e:  # noqa: BLE001
            status = YFinanceService._http_status(e)  # noqa: SLF001
            logger.warning(
                "yf.screen (mondial) indisponible : %s (statut %s)", e, status
            )
            return {"kind": "unavailable", "http_status": status}
        return {
            "kind": "ok",
            "total": (raw or {}).get("total"),
            "quotes": (raw or {}).get("quotes") or [],
        }

    async def _post(
        self,
        query: dict[str, Any],
        size: int = 0,
        offset: int = 0,
        sort_field: str = "ticker",
        sort_desc: bool = True,
    ) -> dict[str, Any]:
        fetcher = self._fetcher
        if fetcher is not None:
            return fetcher(query, size, offset, sort_field, sort_desc)
        return await asyncio.to_thread(
            self._fetch_sync, query, size, offset, sort_field, sort_desc
        )

    async def screen(
        self,
        *,
        region: str | None,
        exchange: str | None,
        sector: str | None,
        industry: str | None,
        bounds: dict[str, float],
        limit: int,
        offset: int,
        sort_field: str,
        sort_desc: bool,
    ) -> dict[str, Any]:
        """La présélection, son périmètre, sa couverture et sa raison de zéro."""
        scope = scope_clauses(region, exchange, sector, industry)
        if not scope:
            raise ValueError("aucun périmètre")
        key = Cache.build_key(
            "yahoo_global_screener",
            CACHE_VERSION,
            "|".join([
                str(region), str(exchange), str(sector), str(industry),
                ",".join("%s=%s" % (k, bounds[k]) for k in sorted(bounds)),
                str(limit), str(offset), sort_field, str(sort_desc),
            ]),
        )
        cached = await self.cache.get(key)
        if cached is not None:
            return cached

        scope_dead = dead_scope_reason(region, exchange, industry)
        bound_list = bound_clauses(bounds)
        page = await self._post(
            build_query([*scope, *bound_list]),
            size=limit,
            offset=offset,
            sort_field=sort_field,
            sort_desc=sort_desc,
        )
        if page.get("kind") != "ok":
            return {
                "kind": page.get("kind"),
                "http_status": page.get("http_status"),
                "detail": page.get("detail"),
            }

        scope_only = await self._post(build_query(scope))
        scope_total = scope_only.get("total") if scope_only.get("kind") == "ok" else None

        coverage: list[dict[str, Any]] = []
        # Un compte par CHAMP, pas par critère : `roe_min` et `roe_max`
        # interrogent le même champ, et poser deux fois la même question
        # coûterait un aller-retour pour rien. La réponse sert quand même une
        # entrée par critère — c'est le critère que l'appelant a posé.
        counted_by_field: dict[str, int | None] = {}
        for name in CRITERIA:
            if name not in bounds:
                continue
            criterion = CRITERIA[name]
            if criterion.yahoo_field not in counted_by_field:
                counted = await self._post(
                    build_query([
                        *scope,
                        {"operator": "GT",
                         "operands": [criterion.yahoo_field, -1e15]},
                    ])
                )
                counted_by_field[criterion.yahoo_field] = (
                    counted.get("total") if counted.get("kind") == "ok" else None
                )
            with_criterion = counted_by_field[criterion.yahoo_field]
            without = (
                scope_total - with_criterion
                if isinstance(scope_total, int) and isinstance(with_criterion, int)
                else None
            )
            coverage.append({
                "criterion": name,
                "yahoo_field": criterion.yahoo_field,
                "rows_with_criterion": with_criterion,
                "rows_without_criterion": without,
            })

        quotes = page.get("quotes") or []
        payload = {
            "kind": "ok",
            "items": [shape_item(q) for q in quotes],
            "total": page.get("total"),
            "scope_total": scope_total,
            "filters_applied": [
                {
                    "criterion": name,
                    "yahoo_field": CRITERIA[name].yahoo_field,
                    "operator": CRITERIA[name].operator,
                    "value": float(bounds[name]),
                    "unit": CRITERIA[name].unit,
                }
                for name in CRITERIA
                if name in bounds
            ],
            "criteria_coverage": coverage,
            "zero_reason": zero_reason(
                page.get("total"), len(quotes), offset, scope_total, coverage,
                scope_dead,
            ),
        }
        await self.cache.set(key, payload, CACHE_TTL["yahoo_global_screener"])
        return payload
