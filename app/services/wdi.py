"""Banque mondiale, API Indicators v2 (WDI) — logique pure, aucune E/S.

Lot **P24 · Atlas des pays**, ligne de file R131. Mesure :
`docs/parallele/vague1/mesure-banque-mondiale.md` (2026-12-28, PR 1446). Le client HTTP vit
dans `app/services/worldbank.py`, à côté de la Pink Sheet ; l'ingestion dans
`scripts/refresh_worldbank.py` ; la lecture dans `app/routes/macro.py`.

Périmètre : **quinze indicateurs, tous pays** — les trois de R131, les réserves
hors or et les mois d'importations (R149-2b), les terres arables, les rentes
des ressources et l'eau (R149-5a), annuels depuis 1960 ; et la
dette détaillée des administrations (R149-4b), TRIMESTRIELLE, lue dans deux
autres sources de la même API (`source=20` QPSD depuis 1995, `source=22` QEDS
depuis 1998), chacune avec sa propre citation (`SOURCES`). Les réserves hors or n'ont **aucun agrégat** à la source (monde,
UE, revenu élevé : `null` sur 2015-2025, mesuré) : servis `null` avec leur
raison, jamais sommés ici.
La dette publique `GC.DOD.TOTL.GD.ZS` est ÉCARTÉE, et c'est mesuré : 109 pays
sur 217 ont au moins une valeur, **13 seulement pour 2025**, ni la France, ni
le Japon, ni l'Arabie saoudite. C'est en outre la dette de l'administration
CENTRALE, pas des administrations publiques. Elle relève du FMI (lot P25).

Deux pièges mesurés, codés ici :

1. **Un code d'indicateur faux répond HTTP 200** en `application/json`, avec
   `[{"message":[{"id":"120","key":"Invalid value",...}]}]`. Le 200 ne prouve
   rien : seule une liste de DEUX éléments dont le second est une liste porte
   des données (`parse_indicator`).
2. **Cinq agrégats ont un `countryiso3code` VIDE** (« High income », « Low
   income », « Lower middle income », « Upper middle income », « Not
   classified »). Le rattachement se fait donc par `country.id` (le code ISO2
   de la Banque mondiale) contre `iso2Code` de `/v2/country`, et la nature pays
   / agrégat se lit sur `region.value == "Aggregates"` — jamais sur un code
   vide, qui ne couvre que 5 des 79 agrégats.

Licence : **CC BY 4.0**, vérifiée série par série dans les métadonnées
(`License_Type: CC BY-4.0`). La citation est servie avec chaque réponse.
"""

from __future__ import annotations

from datetime import date
from typing import Any

#: Le nom de la source, porté par chaque ligne stockée et chaque valeur servie.
SOURCE = "world_bank_wdi"

#: La seule fréquence de ces cinq séries (`Periodicity: Annual`, métadonnées).
FREQUENCY = "annual"

#: Base de l'API, sans clé ni compte.
API_BASE = "https://api.worldbank.org/v2"

#: Une page de 20 000 lignes couvre tout l'historique d'un indicateur en UN
#: appel (17 556 lignes mesurées : 266 entités × 66 années, 1960 → 2025).
PER_PAGE = 20000

#: Ce qu'on affiche, à la lettre, et la page qui le fonde.
CITATION = "Source : Banque mondiale, World Development Indicators (WDI), CC BY 4.0"
LICENSE = "CC BY 4.0"
LICENSE_URL = "https://datacatalog.worldbank.org/public-licenses#cc-by"

#: Les indicateurs retenus. `unit` est NOTRE libellé : le champ `unit`
#: de l'API est vide partout (mesuré), l'unité vient des métadonnées
#: (`Unitofmeasure` : `%`, `%`, `Unit`, `current US$`, `months`). `original_producer` est le champ
#: `Source` des métadonnées, résumé : la Banque mondiale redistribue.
INDICATORS: dict[str, dict[str, str]] = {
    "NY.GDP.MKTP.KD.ZG": {
        "key": "gdp_growth",
        "label": "Croissance du PIB en volume (variation annuelle)",
        "label_source": "GDP growth (annual %)",
        "unit": "percent",
        "original_producer": (
            "Statistiques nationales officielles, comptes nationaux de l'OCDE, "
            "estimations de la Banque mondiale"
        ),
    },
    "FP.CPI.TOTL.ZG": {
        "key": "inflation",
        "label": "Inflation, prix à la consommation (variation annuelle)",
        "label_source": "Inflation, consumer prices (annual %)",
        "unit": "percent",
        "original_producer": "FMI, International Financial Statistics",
    },
    "SP.POP.TOTL": {
        "key": "population",
        "label": "Population totale",
        "label_source": "Population, total",
        "unit": "persons",
        "original_producer": "Nations unies, World Population Prospects",
    },
    # R149-2b : les deux séries de réserves que le FMI IL de R149-2 ne sert
    # pas. Mesure : `docs/phase0/etats-reserves-bm.md` (CC BY-4.0 lue dans les
    # métadonnées de chacune, 39 pays sur 40 en 2023 ou après, l'Iran absent).
    # Elles ne se tracent pas avec les réserves du FMI : autre producteur,
    # autre convention (S23, une convention par graphique).
    "FI.RES.XGLD.CD": {
        "key": "reserves_ex_gold",
        "label": "Réserves de change hors or (dollars courants)",
        "label_source": "Total reserves minus gold (current US$)",
        "unit": "usd",
        "original_producer": "FMI, International Financial Statistics",
    },
    "FI.RES.TOTL.MO": {
        "key": "reserves_import_months",
        "label": "Réserves totales, or compris, en mois d'importations",
        "label_source": "Total reserves in months of imports",
        "unit": "months",
        "original_producer": "FMI, International Financial Statistics",
    },
    # R149-4b : la dette détaillée des administrations publiques. Mesure :
    # `docs/phase0/etats-dette-detaillee-bm.md`. Deux AUTRES sources de la
    # même API (`source=20` QPSD, `source=22` QEDS), TRIMESTRIELLES. Licence
    # CC BY 4.0 lue sur la fiche de chaque jeu au catalogue : la route des
    # métadonnées de série y répond « 160 Data not found ». Le QPSD s'écarte
    # du WEO de 7,37 pt en médiane (R149) : jamais sur le même graphique.
    "DP.DOD.DECT.CR.GG.Z1": {
        "key": "gov_debt_gross_qpsd",
        "label": "Dette brute des administrations publiques, valeur nominale (% du PIB)",
        "label_source": "Gross PSD, General Gov., All maturities, All instruments, Nominal Value, % of GDP",
        "unit": "percent_of_gdp",
        "source_id": "20",
        "frequency": "quarterly",
        "original_producer": "Banque mondiale et FMI, Quarterly Public Sector Debt (QPSD)",
    },
    "DP.DOD.DECX.CR.GG.Z1": {
        "key": "gov_debt_nonresident_qpsd",
        "label": "Dette des administrations détenue par des non-résidents (% du PIB)",
        "label_source": "Gross PSD, General Gov., All maturities, All instruments, External creditors, Nominal Value, % of GDP",
        "unit": "percent_of_gdp",
        "source_id": "20",
        "frequency": "quarterly",
        "original_producer": "Banque mondiale et FMI, Quarterly Public Sector Debt (QPSD)",
    },
    "DP.DOD.DECF.CR.GG.Z1": {
        "key": "gov_debt_foreign_currency_qpsd",
        "label": "Dette des administrations en devises étrangères (% du PIB)",
        "label_source": "Gross PSD, General Gov., All maturities, All instruments, Foreign currency, Nominal Value, % of GDP",
        "unit": "percent_of_gdp",
        "source_id": "20",
        "frequency": "quarterly",
        "original_producer": "Banque mondiale et FMI, Quarterly Public Sector Debt (QPSD)",
    },
    "DP.DOD.DSTC.CR.GG.Z1": {
        "key": "gov_debt_short_term_qpsd",
        "label": "Dette des administrations à court terme (% du PIB)",
        "label_source": "Gross PSD, General Gov., Short-term, All instruments, Nominal Value, % of GDP",
        "unit": "percent_of_gdp",
        "source_id": "20",
        "frequency": "quarterly",
        "original_producer": "Banque mondiale et FMI, Quarterly Public Sector Debt (QPSD)",
    },
    "DT.DOD.DECT.CD.GG.AR.US": {
        "key": "gov_external_debt_usd_qeds",
        "label": "Dette extérieure des administrations publiques (dollars courants)",
        "label_source": "Gross Ext. Debt Pos., General Government, All maturities, All instruments, USD",
        "unit": "usd",
        "source_id": "22",
        "frequency": "quarterly",
        "original_producer": "Banque mondiale et FMI, Quarterly External Debt Statistics (QEDS, SDDS)",
    },
    # R149-5a : terres, rentes et eau, annuelles, source 2. Mesure :
    # `docs/phase0/etats-ressources-bm.md` (CC BY-4.0 lue sur chacune, 40 pays
    # sur 40). Les rentes s'arrêtent en 2021 et l'eau en 2022 pour TOUS les
    # pays : servies avec `latest_lag_years` et `frozen_at_source`, jamais
    # comme récentes.
    "AG.LND.ARBL.ZS": {
        "key": "arable_land",
        "label": "Terres arables (% de la surface des terres)",
        "label_source": "Arable land (% of land area)",
        "unit": "percent_of_land_area",
        "original_producer": "FAO (Organisation des Nations unies pour l'alimentation et l'agriculture)",
    },
    "NY.GDP.TOTL.RT.ZS": {
        "key": "resource_rents",
        "label": "Rentes des ressources naturelles (% du PIB)",
        "label_source": "Total natural resources rents (% of GDP)",
        "unit": "percent_of_gdp",
        "original_producer": "Banque mondiale, The Changing Wealth of Nations",
    },
    "NY.GDP.PETR.RT.ZS": {
        "key": "oil_rents",
        "label": "Rentes pétrolières (% du PIB)",
        "label_source": "Oil rents (% of GDP)",
        "unit": "percent_of_gdp",
        "original_producer": "Banque mondiale, The Changing Wealth of Nations",
    },
    "ER.H2O.INTR.PC": {
        "key": "freshwater_per_capita",
        "label": "Eau douce renouvelable intérieure par habitant (m³)",
        "label_source": "Renewable internal freshwater resources per capita (cubic meters)",
        "unit": "cubic_meters_per_person",
        "original_producer": "FAO, AQUASTAT",
    },
    # Peut dépasser 100 % (prélèvements au-delà de la ressource renouvelable :
    # Émirats 1 867 % en 2005, Arabie saoudite 974 % en 2022, mesuré), et
    # n'a AUCUN agrégat à la source (monde, UE : `null`).
    "ER.H2O.FWST.ZS": {
        "key": "water_stress",
        "label": "Stress hydrique : prélèvements d'eau douce en % de la ressource disponible",
        "label_source": "Level of water stress: freshwater withdrawal as a proportion of available freshwater resources",
        "unit": "percent",
        "original_producer": "FAO, AQUASTAT",
    },
}

#: Le retard, en années, à partir duquel une série est dite figée à la
#: source : année de publication de la base moins dernière année avec une
#: valeur. Mesuré le 2027-01-01 (`etats-ressources-bm.md`, C4) sur les 40 pays
#: du panel : 1 ou 2 ans pour les cinq séries déjà servies (un seul pays à 3
#: ou plus : l'Iran, réserves arrêtées en 1982) ; 4 ans pour l'eau, 5 pour les
#: rentes, sur les 40 pays.
FROZEN_LAG_YEARS = 3

#: La source de l'API qui porte un indicateur (`2` : WDI), son nom stocké
#: sur chaque ligne, et la citation affichée. Une ligne du QPSD ne se dit pas
#: « WDI » : c'est un autre jeu, avec sa propre fiche au catalogue.
DEFAULT_SOURCE_ID = "2"
SOURCES: dict[str, dict[str, str]] = {
    "2": {"name": SOURCE, "citation": CITATION, "catalog_url": LICENSE_URL},
    "20": {
        "name": "world_bank_qpsd",
        "citation": "Source : Banque mondiale et FMI, Quarterly Public Sector Debt (QPSD), CC BY 4.0",
        "catalog_url": "https://datacatalog.worldbank.org/search/dataset/0037906/quarterly-public-sector-debt",
    },
    "22": {
        "name": "world_bank_qeds",
        "citation": "Source : Banque mondiale et FMI, Quarterly External Debt Statistics SDDS (QEDS), CC BY 4.0",
        "catalog_url": "https://datacatalog.worldbank.org/search/dataset/0037740/quarterly-external-debt-statistics-sdds",
    },
}


def source_id(indicator: str) -> str:
    return INDICATORS[indicator].get("source_id", DEFAULT_SOURCE_ID)


def frequency(indicator: str) -> str:
    return INDICATORS[indicator].get("frequency", FREQUENCY)


def window_param(indicator: str, years: tuple[int, int]) -> str:
    """Le paramètre `date` du complément. Mesuré le 2027-01-01 : les sources
    20 et 22 IGNORENT en silence `date=2017:2027` (tout l'historique revient,
    13 482 lignes au lieu de 4 066, sans erreur) ; `2017Q1:2027Q4` rend
    exactement la fenêtre."""
    if frequency(indicator) == "quarterly":
        return f"{years[0]}Q1:{years[1]}Q4"
    return f"{years[0]}:{years[1]}"


#: La comparaison plafonnée par fréquence. Annuel : 10 entités × 66 années.
#: Trimestriel : 126 trimestres (1995Q1 → 2026Q2) × 10 entités ≈ 290 Ko, au-
#: dessus du plafond MCP (mesuré, C8) ; 6 entités en tiennent ~175 Ko.
MAX_COMPARE_ENTITIES_QUARTERLY = 6


def max_compare_entities(indicator: str) -> int:
    return MAX_COMPARE_ENTITIES_QUARTERLY if frequency(indicator) == "quarterly" else MAX_COMPARE_ENTITIES

#: Ce que la route pays sert sans `indicators` : les trois de R131, PAS les
#: réserves. Lu dans le front le 2027-01-01 : Macro › Pays appelle la route
#: sans paramètre et écrit le CODE brut de tout indicateur qu'il ne connaît
#: pas (`missing_indicators`, producteurs) — « FI.RES.XGLD.CD : pas encore
#: chargé » jusqu'au premier passage du job. Les réserves se demandent
#: nommément, et entreront au défaut avec leur écran.
DEFAULT_INDICATORS: tuple[str, ...] = ("NY.GDP.MKTP.KD.ZG", "FP.CPI.TOTL.ZG", "SP.POP.TOTL")

#: Écarté, et nommé pour qu'on ne le « répare » pas en l'ajoutant.
EXCLUDED_INDICATORS: dict[str, str] = {
    "GC.DOD.TOTL.GD.ZS": (
        "dette de l'administration centrale : 109 pays sur 217, 13 seulement "
        "pour 2025, ni FRA ni JPN ni SAU ; servie par le FMI (WEO et GDD) : "
        "/api/v1/macro/states/fiscal (R149-1)"
    ),
}

#: Plafond de la comparaison : 10 entités × 66 années × ~230 octets par valeur
#: (source, date, unité, fréquence sur CHAQUE valeur) ≈ 150 Ko, sous le plafond
#: de transport MCP de 204 800 octets. Vérifié par un test sur la forme servie.
MAX_COMPARE_ENTITIES = 10

AGGREGATE_REGION = "Aggregates"


def resolve_indicator(raw: str) -> str | None:
    """Le code WDI depuis un code ou une clé courte (`inflation`). `None` si inconnu."""
    value = raw.strip()
    if value.upper() in INDICATORS:
        return value.upper()
    for code, meta in INDICATORS.items():
        if meta["key"] == value.lower():
            return code
    return None


def _is_error_payload(payload: Any) -> str | None:
    """Le message d'erreur de l'API s'il y en a un (`[{"message":[...]}]`)."""
    if isinstance(payload, list) and payload and isinstance(payload[0], dict):
        messages = payload[0].get("message")
        if isinstance(messages, list) and messages:
            first = messages[0] if isinstance(messages[0], dict) else {}
            return f"{first.get('id', '?')} {first.get('key', '?')}".strip()
    return None


def parse_countries(payload: Any) -> tuple[dict[str, dict[str, Any]] | None, str | None]:
    """`/v2/country` → `{iso2: {code, name, kind, region, income_level}}`.

    La clé est l'ISO2 de la Banque mondiale, parce que c'est le SEUL champ
    toujours rempli côté données (`country.id`). `code` est l'identifiant à
    trois lettres de `/v2/country` (`FRA`, `HIC`), servi et stocké.
    """
    error = _is_error_payload(payload)
    if error is not None:
        return None, f"api_error:{error}"
    if not (isinstance(payload, list) and len(payload) == 2 and isinstance(payload[1], list)):
        return None, "unexpected_shape"
    meta = payload[0] if isinstance(payload[0], dict) else {}
    if int(meta.get("pages") or 1) > 1:
        # Une liste tronquée rangerait des pays parmi les inconnus sans le dire.
        return None, "paginated_response"
    out: dict[str, dict[str, Any]] = {}
    for entity in payload[1]:
        iso2 = (entity.get("iso2Code") or "").strip()
        code = (entity.get("id") or "").strip()
        if not iso2 or not code:
            continue
        region = (entity.get("region") or {}).get("value", "").strip()
        out[iso2] = {
            "code": code,
            "name": (entity.get("name") or "").strip(),
            "kind": "aggregate" if region == AGGREGATE_REGION else "country",
            "region": None if region == AGGREGATE_REGION else (region or None),
            "income_level": (
                None
                if region == AGGREGATE_REGION
                else ((entity.get("incomeLevel") or {}).get("value") or "").strip() or None
            ),
        }
    if not out:
        return None, "no_entities"
    return out, None


_QUARTER_END = {1: (3, 31), 2: (6, 30), 3: (9, 30), 4: (12, 31)}


def period_date(period: str) -> date:
    """La date d'une valeur : le DERNIER jour de l'année (`2025`) ou du
    trimestre (`2025Q2` → 30/06/2025) qu'elle couvre."""
    if len(period) == 6 and period[4] == "Q":
        month, day = _QUARTER_END[int(period[5])]
        return date(int(period[:4]), month, day)
    return date(int(period), 12, 31)


def _valid_period(period: str, freq: str) -> bool:
    if freq == "quarterly":
        return len(period) == 6 and period[:4].isdigit() and period[4] == "Q" and period[5] in "1234"
    return len(period) == 4 and period.isdigit()


def parse_indicator(
    payload: Any, indicator: str, entities: dict[str, dict[str, Any]]
) -> tuple[dict[str, Any] | None, str | None]:
    """Une réponse `/v2/country/.../indicator/<code>` → lignes prêtes à stocker.

    Rend `({"last_updated", "rows", "unknown_entities"}, None)` ou
    `(None, raison)`. Une valeur `null` de la source est GARDÉE, avec
    `unavailable_reason = "null_in_source"` : « la Banque mondiale publie une
    case vide » n'est pas « on n'a pas lu ».
    """
    if indicator not in INDICATORS:
        return None, "indicator_out_of_scope"
    error = _is_error_payload(payload)
    if error is not None:
        return None, f"api_error:{error}"
    if not (isinstance(payload, list) and len(payload) == 2):
        return None, "unexpected_shape"
    meta, data = payload
    if data is None:
        # L'API rend `[meta, null]` quand la fenêtre ne porte aucune ligne.
        return None, "no_rows"
    if not isinstance(meta, dict) or not isinstance(data, list):
        return None, "unexpected_shape"
    if int(meta.get("pages") or 1) > 1:
        return None, "paginated_response"

    last_updated: date | None = None
    raw_updated = meta.get("lastupdated")
    if raw_updated:
        try:
            last_updated = date.fromisoformat(str(raw_updated))
        except ValueError:
            last_updated = None

    spec = INDICATORS[indicator]
    freq = frequency(indicator)
    source_name = SOURCES[source_id(indicator)]["name"]
    # Le QEDS (source 22) met le code à TROIS lettres dans `country.id`
    # (`AFG`), là où la source 2 et le QPSD mettent l'ISO2 (`AL`) : mesuré le
    # 2027-01-01, lues par l'ISO2 seul ses 130 entités sortaient inconnues.
    by_code = {e["code"]: e for e in entities.values()}
    rows: list[dict[str, Any]] = []
    unknown: set[str] = set()
    for item in data:
        if (item.get("indicator") or {}).get("id") != indicator:
            return None, "indicator_mismatch"
        raw_id = ((item.get("country") or {}).get("id") or "").strip()
        entity = entities.get(raw_id) or by_code.get(raw_id)
        if entity is None:
            unknown.add(raw_id or "<vide>")
            continue
        period = str(item.get("date") or "").strip()
        if not _valid_period(period, freq):
            return None, "unexpected_period"
        raw_value = item.get("value")
        value = float(raw_value) if raw_value is not None else None
        rows.append(
            {
                "indicator_code": indicator,
                "entity_code": entity["code"],
                "entity_name": entity["name"],
                "entity_kind": entity["kind"],
                "period": period,
                "value_date": period_date(period),
                "value": value,
                "unavailable_reason": None if value is not None else "null_in_source",
                "unit": spec["unit"],
                "frequency": freq,
                "source": source_name,
                "source_last_updated": last_updated,
            }
        )
    return {
        "last_updated": last_updated,
        "rows": rows,
        "unknown_entities": sorted(unknown),
    }, None


def attribution(indicator: str) -> dict[str, Any]:
    spec = INDICATORS[indicator]
    src = SOURCES[source_id(indicator)]
    return {
        "citation": src["citation"],
        "license": LICENSE,
        "license_url": LICENSE_URL,
        "catalog_url": src["catalog_url"],
        "original_producer": spec["original_producer"],
        "transformation": "aucune : valeurs servies telles que publiées",
    }


def serve_point(row: Any) -> dict[str, Any]:
    """Une valeur servie : source, date, unité, fréquence sur CHAQUE point."""
    point: dict[str, Any] = {
        "period": row.period,
        "date": row.value_date.isoformat(),
        "value": row.value,
        "unit": row.unit,
        "frequency": row.frequency,
        "source": row.source,
        "published_on": (
            row.source_last_updated.isoformat() if row.source_last_updated else None
        ),
        "captured_on": row.captured_on.isoformat(),
    }
    if row.value is None:
        point["unavailable_reason"] = row.unavailable_reason or "null_in_source"
    return point


def serve_series(indicator: str, entity: dict[str, Any], rows: list[Any]) -> dict[str, Any]:
    """Une série (un indicateur, une entité), points triés par période
    croissante (`2025Q1` < `2025Q2` : l'ordre des chaînes est le bon)."""
    spec = INDICATORS[indicator]
    points = [serve_point(r) for r in sorted(rows, key=lambda r: r.period)]
    filled = [p for p in points if p["value"] is not None]
    latest = filled[-1] if filled else None
    lag = (
        int(latest["published_on"][:4]) - int(latest["period"][:4])
        if latest and latest["published_on"]
        else None
    )
    return {
        "indicator": indicator,
        "key": spec["key"],
        "label": spec["label"],
        "entity_code": entity["code"],
        "entity_name": entity["name"],
        "entity_kind": entity["kind"],
        "unit": spec["unit"],
        "frequency": frequency(indicator),
        "source": SOURCES[source_id(indicator)]["name"],
        "observations": len(points),
        "observations_with_value": len(filled),
        "latest": latest,
        "latest_unavailable_reason": None if latest else "no_value_in_window",
        # L'âge de la dernière valeur, en années de retard sur la publication
        # de la base : `null` sans dernière valeur ou sans date de publication.
        "latest_lag_years": lag,
        "frozen_at_source": None if lag is None else lag >= FROZEN_LAG_YEARS,
        "points": points,
    }
