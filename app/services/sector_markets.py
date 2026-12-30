"""Secteurs hors États-Unis : ETF Monde (GICS) et Europe (ICB), P30 étape 1.

Décision : `docs/performances-sectorielles.md` (section P30) ; mesures :
`docs/phase0/p30-etf-sectoriels.md` (2026-12-28). Module PUR, comme
`sector_performance` dont il réutilise le calcul (`performance`, `clean_rows`,
`HORIZONS`) : un panneau figé par marché, chaque ETF avec sa fiche, et les
secteurs SANS ETF fiable nommés dans `absent`, jamais remplacés en silence.

Ce que la mesure a tranché :

- **la place est Xetra (XETR)** pour les 29 lignes : la séance close se lit sur
  SON calendrier et à l'heure de Francfort, pas sur XNYS ;
- **Monde = GICS**, dix ETF Xtrackers MSCI World capitalisants. L'immobilier
  est ABSENT : pas d'ETF MSCI World Real Estate dans la gamme ; IWDP.L suit un
  autre indice (FTSE EPRA Nareit Developed Dividend+), distribue et cote en GBp ;
- **Europe = ICB**, iShares STOXX Europe 600 (DE), tous distribuants. Trois
  ETF suivent des indices HISTORIQUES (Oil & Gas, Food & Beverage, Personal &
  Household Goods), conservés par STOXX à la réforme ICB du 21/09/2020 : ils
  sont servis sous leur nom, sans code ICB, et les supersecteurs ICB qu'ils ne
  couvrent pas exactement sont dans `absent`. Le supersecteur Soins
  personnels, pharmacies et épiceries (4520) n'a aucun ETF ;
- **la date de lancement de Yahoo est fausse** sur 4 des 29 lignes (postérieure
  à la première séance cotée) : la date servie est celle de la fiche émetteur
  relevée sur justETF quand elle a été lue, sinon celle de Yahoo, et
  `inception_source` dit laquelle ;
- **la profondeur servie par Yahoo s'arrête au 2008-01-02** en Europe (lancements
  en 2001 et 2002) : `history_start_served` est la première séance que Yahoo
  sert, pas le lancement du fonds.

Aucun classement, aucune couleur, aucun mot de jugement : des nombres datés.
"""

from __future__ import annotations

import json
from collections import Counter
from datetime import UTC, date, datetime, timedelta
from typing import Any

from app.services.sector_performance import (
    BASIS,
    HISTORY_PERIOD,
    HORIZONS,
    clean_rows,
    minus_months,
    performance,
    settled_evening,
)

#: Marchés servis. `us` est la vue d'origine, servie par `sector_performance` ;
#: `fr`, `de`, `uk`, `jp`, `au` et `sa` (étape 2) sont un CALCUL sur les
#: captures de la place de Paris, de Xetra, de Londres, de Tokyo, de l'ASX et
#: de Tadawul.
MARKETS: tuple[str, ...] = ("us", "world", "europe", "fr", "de", "uk", "jp", "au", "sa")

MEASURED_ON = "2026-12-28"

#: ICB 2019 (en vigueur chez STOXX depuis le 21/09/2020) : les vingt
#: supersecteurs, code → libellé affiché. Table TESTÉE : un code manquant ou
#: doublé casse un test, pas l'écran.
ICB_SUPERSECTORS: dict[str, str] = {
    "1010": "Technologie",
    "1510": "Télécommunications",
    "2010": "Santé",
    "3010": "Banques",
    "3020": "Services financiers",
    "3030": "Assurance",
    "3510": "Immobilier",
    "4010": "Automobiles et équipementiers",
    "4020": "Produits et services de consommation",
    "4030": "Médias",
    "4040": "Distribution",
    "4050": "Voyages et loisirs",
    "4510": "Alimentation, boissons et tabac",
    "4520": "Soins personnels, pharmacies et épiceries",
    "5010": "Construction et matériaux",
    "5020": "Biens et services industriels",
    "5510": "Ressources de base",
    "5520": "Chimie",
    "6010": "Énergie",
    "6510": "Services aux collectivités",
}

#: GICS : les onze secteurs, clé → libellé affiché (mêmes libellés que la vue US).
GICS_SECTORS: dict[str, str] = {
    "materials": "Matériaux",
    "communication-services": "Services de communication",
    "energy": "Énergie",
    "financials": "Finance",
    "industrials": "Industrie",
    "information-technology": "Technologies de l'information",
    "consumer-staples": "Consommation de base",
    "real-estate": "Immobilier",
    "utilities": "Services aux collectivités",
    "health-care": "Santé",
    "consumer-discretionary": "Consommation discrétionnaire",
}

_YAHOO_FIRST = "première séance servie par Yahoo (period=max), mesurée le " + MEASURED_ON


def _world(symbol: str, key: str, name: str, index: str, inception: str,
           first: str) -> dict[str, Any]:
    return {
        "symbol": symbol,
        "sector_key": key,
        "label": GICS_SECTORS[key],
        "classification_note": None,
        "etf": {
            "symbol": symbol,
            "name": name,
            "currency": "EUR",
            "index_tracked": index,
            "distribution": "accumulating",
            "inception_date": inception,
            "inception_source": "justetf",
            "history_start_served": first,
            "history_start_basis": _YAHOO_FIRST,
            "venue_mic": "XETR",
        },
    }


def _europe(symbol: str, code: str | None, name: str, index: str,
            inception: str, inception_source: str = "yahoo",
            legacy_label: str | None = None,
            legacy_note: str | None = None) -> dict[str, Any]:
    return {
        "symbol": symbol,
        "sector_key": f"icb-{code}" if code else f"stoxx-legacy-{symbol.lower()}",
        "label": ICB_SUPERSECTORS[code] if code else legacy_label,
        "icb_code": code,
        "classification_note": legacy_note,
        "etf": {
            "symbol": symbol,
            "name": name,
            "currency": "EUR",
            "index_tracked": index,
            "distribution": "distributing",
            "inception_date": inception,
            "inception_source": inception_source,
            "history_start_served": "2008-01-02",
            "history_start_basis": _YAHOO_FIRST,
            "venue_mic": "XETR",
        },
    }


_X = "Xtrackers MSCI World {} UCITS ETF 1C"

WORLD_PANEL: list[dict[str, Any]] = [
    _world("XDWM.DE", "materials", _X.format("Materials"), "MSCI World Materials",
           "2016-03-16", "2016-04-18"),
    _world("XWTS.DE", "communication-services", _X.format("Communication Services"),
           "MSCI World Communication Services 20/35 Custom", "2016-03-16", "2016-04-18"),
    _world("XDW0.DE", "energy", _X.format("Energy"), "MSCI World Energy",
           "2016-03-09", "2016-04-18"),
    _world("XDWF.DE", "financials", _X.format("Financials"), "MSCI World Financials",
           "2016-03-04", "2017-04-19"),
    _world("XDWI.DE", "industrials", _X.format("Industrials"), "MSCI World Industrials",
           "2016-03-14", "2016-04-18"),
    _world("XDWT.DE", "information-technology", _X.format("Information Technology"),
           "MSCI World Information Technology 20/35 Custom", "2016-03-09", "2016-04-18"),
    _world("XDWS.DE", "consumer-staples", _X.format("Consumer Staples"),
           "MSCI World Consumer Staples", "2016-03-09", "2016-04-18"),
    _world("XDWU.DE", "utilities", _X.format("Utilities"), "MSCI World Utilities",
           "2016-03-16", "2016-04-18"),
    _world("XDWH.DE", "health-care", _X.format("Health Care"), "MSCI World Health Care",
           "2016-03-04", "2016-04-18"),
    _world("XDWC.DE", "consumer-discretionary", _X.format("Consumer Discretionary"),
           "MSCI World Consumer Discretionary", "2016-03-14", "2016-04-18"),
]

WORLD_ABSENT: list[dict[str, str]] = [
    {
        "sector_key": "real-estate",
        "label": GICS_SECTORS["real-estate"],
        "reason": (
            "aucun ETF MSCI World Real Estate dans la gamme mesurée ; IWDP.L suit "
            "un autre indice (FTSE EPRA Nareit Developed Dividend+), distribue et "
            "cote en pence (GBp) à Londres : ce ne serait pas le même secteur"
        ),
    },
]

_I = "iShares STOXX Europe 600 {} UCITS ETF (DE)"
_S = "STOXX Europe 600 {}"


def _legacy_note(index: str, code: str) -> str:
    return (
        f"indice historique {index}, conservé par STOXX à la réforme ICB du "
        f"21/09/2020 et recomposé depuis : ce n'est pas le supersecteur ICB "
        f"{ICB_SUPERSECTORS[code]} ({code})"
    )


EUROPE_PANEL: list[dict[str, Any]] = [
    _europe("EXV3.DE", "1010", _I.format("Technology"), _S.format("Technology"), "2001-04-25"),
    _europe("EXV2.DE", "1510", _I.format("Telecommunications"),
            _S.format("Telecommunications"), "2001-04-25"),
    _europe("EXV4.DE", "2010", _I.format("Health Care"), _S.format("Health Care"), "2001-04-25"),
    _europe("EXV1.DE", "3010", _I.format("Banks"), _S.format("Banks"), "2001-04-25",
            inception_source="justetf"),
    _europe("EXH2.DE", "3020", _I.format("Financial Services"),
            _S.format("Financial Services"), "2002-07-08"),
    _europe("EXH5.DE", "3030", _I.format("Insurance"), _S.format("Insurance"), "2002-07-08"),
    _europe("EXI5.DE", "3510", _I.format("Real Estate"), _S.format("Real Estate"), "2006-09-19"),
    _europe("EXV5.DE", "4010", _I.format("Automobiles & Parts"),
            _S.format("Automobiles & Parts"), "2002-07-08"),
    _europe("EXH6.DE", "4030", _I.format("Media"), _S.format("Media"), "2002-07-08"),
    _europe("EXH8.DE", "4040", _I.format("Retail"), _S.format("Retail"), "2002-07-08"),
    _europe("EXV9.DE", "4050", _I.format("Travel & Leisure"),
            _S.format("Travel & Leisure"), "2002-07-08"),
    _europe("EXV8.DE", "5010", _I.format("Construction & Materials"),
            _S.format("Construction & Materials"), "2002-07-08"),
    _europe("EXH4.DE", "5020", _I.format("Industrial Goods & Services"),
            _S.format("Industrial Goods & Services"), "2002-07-08"),
    _europe("EXV6.DE", "5510", _I.format("Basic Resources"),
            _S.format("Basic Resources"), "2002-07-08"),
    _europe("EXV7.DE", "5520", _I.format("Chemicals"), _S.format("Chemicals"), "2002-07-08"),
    _europe("EXH9.DE", "6510", _I.format("Utilities"), _S.format("Utilities"), "2002-07-08"),
    _europe("EXH1.DE", None, _I.format("Oil & Gas"), _S.format("Oil & Gas"), "2002-07-08",
            legacy_label="Pétrole et gaz (indice historique)",
            legacy_note=_legacy_note(_S.format("Oil & Gas"), "6010")),
    _europe("EXH3.DE", None, _I.format("Food & Beverage"), _S.format("Food & Beverage"),
            "2002-07-08", legacy_label="Alimentation et boissons (indice historique)",
            legacy_note=_legacy_note(_S.format("Food & Beverage"), "4510")),
    _europe("EXH7.DE", None, _I.format("Personal & Household Goods"),
            _S.format("Personal & Household Goods"), "2002-07-08",
            legacy_label="Biens personnels et ménagers (indice historique)",
            legacy_note=_legacy_note(_S.format("Personal & Household Goods"), "4020")),
]


def _no_exact_etf(code: str, symbol: str) -> dict[str, str]:
    return {
        "sector_key": f"icb-{code}",
        "label": ICB_SUPERSECTORS[code],
        "reason": (
            f"aucun ETF iShares STOXX Europe 600 sur ce supersecteur ; {symbol} suit "
            f"l'indice historique qui l'a précédé, servi à part sous son propre nom"
        ),
    }


EUROPE_ABSENT: list[dict[str, str]] = [
    _no_exact_etf("4020", "EXH7.DE"),
    _no_exact_etf("4510", "EXH3.DE"),
    {
        "sector_key": "icb-4520",
        "label": ICB_SUPERSECTORS["4520"],
        "reason": (
            "supersecteur créé par la réforme ICB de 2020 ; aucun ETF iShares STOXX "
            "Europe 600 ne le suit"
        ),
    },
    _no_exact_etf("6010", "EXH1.DE"),
]

META: dict[str, dict[str, Any]] = {
    "world": {
        "market_label": "Monde",
        "classification": "GICS",
        "classification_note": (
            "GICS (MSCI et S&P), la classification de la vue US ; indices MSCI World, "
            "pays développés"
        ),
        "calendar_mic": "XETR",
        "timezone": "Europe/Berlin",
        "panel": WORLD_PANEL,
        "absent": WORLD_ABSENT,
    },
    "europe": {
        "market_label": "Europe",
        "classification": "ICB",
        "classification_note": (
            "ICB (FTSE Russell), utilisée par STOXX : ce n'est pas GICS, un "
            "supersecteur ICB ne se compare pas terme à terme à un secteur GICS"
        ),
        "calendar_mic": "XETR",
        "timezone": "Europe/Berlin",
        "panel": EUROPE_PANEL,
        "absent": EUROPE_ABSENT,
    },
}


def panel(market: str) -> list[dict[str, Any]]:
    return META[market]["panel"]


def symbols(market: str) -> list[str]:
    return [r["symbol"] for r in panel(market)]


def row_for(market: str, symbol: str) -> dict[str, Any] | None:
    return next((r for r in panel(market) if r["symbol"] == symbol), None)


def settled(market: str, now: datetime) -> date | None:
    """La séance du jour sur la place du marché, close depuis une heure (D146).

    « Du jour » se lit à l'heure de la place, sauf `settle_tz` (Tokyo, ASX :
    UTC). `settle_before_next_open` (ASX) : `None` dès que la séance suivante a
    ouvert — 23:00 UTC l'été austral, avant minuit UTC.
    """
    m = COUNTRY[market] if market in COUNTRY else META[market]
    day = settled_evening(now, mic=m["calendar_mic"], tz=m.get("settle_tz", m["timezone"]))
    if day is None or not m.get("settle_before_next_open"):
        return day
    import exchange_calendars as xcals
    import pandas as pd

    try:
        cal = xcals.get_calendar(m["calendar_mic"])
        next_open = cal.session_open(cal.next_session(pd.Timestamp(day))).to_pydatetime()
    except Exception:  # noqa: BLE001 — même repli que `settled_evening`
        return None
    return None if next_open <= now else day


def root_fields(market: str) -> dict[str, Any]:
    """Les champs du niveau racine de la réponse (contrat P30 étape 1)."""
    m = META[market]
    return {
        "market": market,
        "market_label": m["market_label"],
        "classification": m["classification"],
        "classification_note": m["classification_note"],
        "calendar_mic": m["calendar_mic"],
        "absent": [dict(a) for a in m["absent"]],
    }


def _sector_fields(market: str, row: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {
        "sector_key": row["sector_key"],
        "sector_label": row["label"],
        "gics_sector": row["label"] if market == "world" else None,
    }
    if market == "europe":
        out["icb_code"] = row["icb_code"]
    out["classification_note"] = row["classification_note"]
    return out


def build(
    market: str,
    series: dict[str, dict[str, Any]],
    close_basis: str | None,
) -> dict[str, Any]:
    """Le bloc `data` de la route pour un marché hors US.

    Même ligne que la vue US (mêmes horizons, même règle de D), les champs du
    poids Yahoo à `null` avec leur raison — ce poids est une part du marché US —
    plus le secteur, sa classification et la fiche `etf`.
    """
    m = META[market]
    out_rows: list[dict[str, Any]] = []
    for prow in m["panel"]:
        sym = prow["symbol"]
        s = series.get(sym) or {"unavailable_reason": "not_requested"}
        row: dict[str, Any] = {
            "symbol": sym,
            **_sector_fields(market, prow),
            "yahoo_sector_key": None,
            "yahoo_sector_name": None,
            "yahoo_market_weight": None,
            "yahoo_market_weight_unavailable_reason": "us_market_weight_only",
        }
        if "rows" not in s:
            row.update({
                "served": False,
                "unavailable_reason": s.get("unavailable_reason"),
                "d": None, "excluded_partial": None, "dropped_rows": 0,
                "horizons": {h: {"value": None, "ref_date": None,
                                 "unavailable_reason": "series_unavailable"}
                             for h in HORIZONS},
            })
        else:
            rows, dropped = clean_rows(s["rows"])
            row.update({"served": True, "unavailable_reason": None,
                        **performance(rows, s.get("partial_last")),
                        "dropped_rows": dropped})
        row["etf"] = dict(prow["etf"])
        out_rows.append(row)

    ds = {r["d"] for r in out_rows if r["d"] is not None}
    mic = m["calendar_mic"]
    return {
        "as_of": next(iter(ds)) if len(ds) == 1 else None,
        "as_of_unavailable_reason": None if len(ds) == 1
        else ("no_series_served" if not ds else "d_differs_between_etfs"),
        "basis": BASIS if close_basis == "source_adj_close" else None,
        "basis_unavailable_reason": None if close_basis == "source_adj_close"
        else f"close_basis_not_adjusted:{close_basis}",
        "unit": "ratio (0,0185 = +1,85 %)",
        "currency_note": (
            "performances en euros, devise de cotation à Xetra : la variation du "
            "change entre la devise des titres et l'euro y est incluse"
        ),
        "history_period": HISTORY_PERIOD,
        "horizons_definition": {
            "day": "séance qui précède D",
            "week": "dernière séance au plus tard à D - 7 jours",
            "month": "dernière séance au plus tard à D - 1 mois calendaire",
            "year": "dernière séance au plus tard à D - 1 an calendaire",
        },
        "d_definition": (
            "dernière séance COMPLÈTE servie ; la bougie nommée en cours par "
            "partial_candles est écartée (excluded_partial), sauf à partir "
            f"d'une heure après la cloche du calendrier {mic} publié"
        ),
        "weight_label": None,
        "pairing": None,
        "served": sum(1 for r in out_rows if r["served"]),
        "of": len(m["panel"]),
        "sectors": out_rows,
    }


#: La saisonnalité de la vue US porte une mesure faite sur les onze SPDR ;
#: elle ne se transporte pas. Ici, rien n'a été testé, et c'est dit.
SEASONALITY_NOTE = (
    "Moyennes passées, mois par mois du calendrier. Sur ce panneau, les écarts "
    "entre mois n'ont pas été testés contre le hasard. Ils ne disent rien du "
    "prochain mois."
)

# --- Étape 2 : un pays, la France (P30, 28/12/2026) -----------------------------
#
# Décision : `docs/performances-sectorielles.md` (section P30 étape 2) ; contrat
# back ↔ front du 28/12. Aucun ETF sectoriel France gratuit : la performance est
# un CALCUL, pondéré par la capitalisation de DÉBUT de période, sur les captures
# quotidiennes de l'écran Yahoo de la place de Paris (table
# `sector_constituent_snapshot`, `scripts/refresh_sector_markets.py`). Aucun
# historique reconstruit : tant qu'il n'y a qu'une capture, la performance est
# ABSENTE avec sa raison, jamais 0.

FR_VENUE = "PAR"
FR_MIC = "XPAR"
FR_TZ = "Europe/Paris"
FR_DOMICILE = "France"
FR_CURRENCY = "EUR"
SCREENER_SOURCE = "yahoo_screener"

#: Les onze secteurs de l'écran Yahoo → clé GICS de `GICS_SECTORS`. Table
#: TESTÉE : six noms Yahoo diffèrent du nom GICS (Basic Materials, Consumer
#: Cyclical, Consumer Defensive, Financial Services, Healthcare, Technology),
#: et un rapprochement de chaînes en raterait la moitié. Recoupée par test avec
#: `benchmark_composition.YAHOO_TO_GICS` (même référentiel, autres clés).
YAHOO_SCREENER_SECTORS: dict[str, str] = {
    "Basic Materials": "materials",
    "Communication Services": "communication-services",
    "Consumer Cyclical": "consumer-discretionary",
    "Consumer Defensive": "consumer-staples",
    "Energy": "energy",
    "Financial Services": "financials",
    "Healthcare": "health-care",
    "Industrials": "industrials",
    "Real Estate": "real-estate",
    "Technology": "information-technology",
    "Utilities": "utilities",
}

#: Exceptions NOMMÉES à la règle du domicile, par ISIN (décision de Daoudi du
#: 28/12/2026). STMicroelectronics : ISIN néerlandais, domicile Pays-Bas dans
#: FinanceDatabase, cotation d'origine Paris — elle compte pour la France.
FR_ATTACHMENT_EXCEPTIONS: dict[str, str] = {
    "NL0000226223": (
        "STMicroelectronics N.V. : ISIN néerlandais, domicile Pays-Bas, "
        "cotation d'origine Paris ; rattachée à la France (décision du 28/12/2026)"
    ),
}

EXCLUDED_UNKNOWN = "unknown_in_universe"
EXCLUDED_FOREIGN = "foreign_domicile"
EXCLUDED_DOMICILE_MISSING = "domicile_missing"
EXCLUDED_DUPLICATE_ISIN = "duplicate_isin"
EXCLUDED_SHARE_CLASS = "share_class_duplicate"
#: Motif de RATTACHEMENT (pas d'exclusion) : domicile absent de `universe`,
#: ISIN du pays de la place (FR à Paris, DE à Xetra, GB à Londres). Mesuré le
#: 28/12 après la ré-ingestion de `universe` : 35 des 58 lignes Xetra et 12 des
#: 20 lignes Paris sans domicile ont l'ISIN du pays. Sans ISIN, ou ISIN d'un
#: autre pays, la ligne reste `domicile_missing`.
ATTACHED_BY_ISIN = "attached_by_isin"
#: Une entité d'une double cotation dont le nombre d'actions PROPRE manque :
#: Yahoo ne lui sert que la capitalisation du groupe, jamais servie comme poids.
EXCLUDED_GROUP_MARKET_CAP = "group_market_cap"
EXCLUSION_REASONS: tuple[str, ...] = (
    EXCLUDED_FOREIGN, EXCLUDED_DOMICILE_MISSING, EXCLUDED_UNKNOWN, EXCLUDED_DUPLICATE_ISIN,
    EXCLUDED_SHARE_CLASS, EXCLUDED_GROUP_MARKET_CAP,
)

# --- La base de la capitalisation (`market_cap_basis`) -------------------------
#
# Mesure du 30/12/2026 (une lecture de l'écran par place, Basic Materials et
# tous les secteurs) : `marketCap / (cours × sharesOutstanding)` vaut 1 à 2 %
# près sur 7 124 des 7 188 lignes retenues des cinq places qui servent cours,
# capitalisation et actions ; 64 sont au-dessus (Australie 5, Londres 15,
# Paris 16, Xetra 20, Tokyo 8), AUCUNE sous 0,9. Au-dessus, trois natures que le ratio
# seul ne sépare PAS :
#
# - **double cotation** (deux sociétés cotées, une entreprise économique) :
#   Rio Tinto Limited (RIO.AX, ×4,38) et Rio Tinto plc (RIO.L, ×1,30 — sous
#   tout seuil de 1,5) reçoivent la capitalisation du GROUPE. Faux pour une
#   place : corrigé, cours × actions de l'entité (`sharesOutstanding`, propre
#   à l'entité : 371,75 M pour Limited, 1,25 Md pour plc, contre 1,63 Md
#   d'`impliedSharesOutstanding` pour le groupe) ;
# - **plusieurs catégories d'un même émetteur** (VOW3, HEN3, Merck KGaA,
#   Porsche, CCI des caisses régionales du Crédit Agricole, Shinkin Central
#   Bank…) : la capitalisation est celle de la SOCIÉTÉ entière, la bonne pour
#   peser l'émetteur (le dédoublonnage `share_class_duplicate` n'en garde
#   qu'une ligne). La « corriger » au nombre d'actions de la ligne sous-pèserait
#   Volkswagen de plus de moitié ;
# - **un nombre d'actions de Yahoo douteux** (SGH.AX, L1G.AX, AFG.AX à ×2,0) :
#   non tranché, gardé et NOMMÉ.
#
# D'où une LISTE nommée par ISIN pour la correction, et une règle générale pour
# le signalement : toute ligne au-dessus de 1,02 est servie avec
# `source_market_cap_above_line_shares` et listée dans le rapport de capture —
# une nouvelle double cotation se voit là. BHP (unifiée en 2022), Unilever,
# Shell, Mondi : ratio 1,000, non touchées. Investec (plc/Ltd) : Yahoo sert
# déjà la seule plc (ratio 1,000), non touchée.
#
# La base est écrite dans `source` (`yahoo_screener;<base>`) : aucune colonne
# neuve (pas d'`ALTER` au démarrage, `docs/no-nominal-ddl.md`). Une ligne
# écrite avant ce contrôle (`yahoo_screener` seul) se lit « non vérifiée ».
DUAL_LISTED_ENTITIES: dict[str, str] = {
    "GB0007188757": "Rio Tinto plc (Londres), double cotation avec Rio Tinto Limited",
    "AU000000RIO1": "Rio Tinto Limited (ASX), double cotation avec Rio Tinto plc",
}
BASIS_SOURCE = "source_market_cap"
BASIS_SOURCE_ABOVE_LINE_SHARES = "source_market_cap_above_line_shares"
BASIS_SOURCE_UNCHECKED = "source_market_cap_unchecked"
BASIS_ENTITY_SHARES = "price_x_entity_shares"
#: Au-delà, `marketCap` dépasse cours × actions de la ligne (mesure ci-dessus).
LINE_SHARES_TOLERANCE = 1.02
MARKET_CAP_BASIS_NOTE = (
    "`market_cap_basis` de chaque société : `source_market_cap` = capitalisation "
    "de Yahoo, égale à 2 % près au cours × actions de la ligne ; "
    "`source_market_cap_above_line_shares` = capitalisation de Yahoo gardée, "
    "au-dessus du cours × actions de la ligne (plusieurs catégories d'actions "
    "d'un même émetteur : la société entière) ; `price_x_entity_shares` = "
    "cours × actions de l'entité cotée elle-même, pour une entité de double "
    "cotation (`dual_listed_entities`) à qui Yahoo sert la capitalisation du "
    "groupe ; `source_market_cap_unchecked` = capitalisation de Yahoo, nombre "
    "d'actions non servi ou capture antérieure au contrôle. Une entité de "
    "double cotation sans son propre nombre d'actions est écartée et comptée "
    "(`group_market_cap`)"
)
#: Les motifs servis pour Londres : ceux de Paris et Xetra, plus deux.
UK_EXCLUSION_REASONS: tuple[str, ...] = EXCLUSION_REASONS + (
    "international_order_book", "currency_not_local",
)

MIN_COMPANIES = 5
TOP_OVER_HALF = 0.5

FR_META: dict[str, Any] = {
    "market_label": "France",
    "classification": "GICS",
    "classification_note": (
        "secteur de l'écran Yahoo ramené au GICS par une table testée (six noms "
        "diffèrent) ; industrie lue dans FinanceDatabase (`universe.industry`, "
        "GICS approché par la communauté) : une industrie peut ne pas relever du "
        "secteur Yahoo de la société"
    ),
    "calendar_mic": FR_MIC,
    "timezone": FR_TZ,
    "venue": FR_VENUE,
    "attachment_rule": (
        "une société par ISIN, cotée à Paris (écran Yahoo, place PAR), comptée "
        "pour la France si son domicile (`universe.country`) est la France ou si "
        "elle figure dans la table d'exceptions nommées ; cotations d'émetteurs "
        "étrangers, domicile inconnu, lignes absentes de `universe` et doublons "
        "d'ISIN : exclus et comptés ; domicile absent mais ISIN FR : comptée "
        "(`attached_by_isin`)"
    ),
}


# --- Étape 2, deuxième pays : l'Allemagne, place Xetra (28/12/2026) ------------
#
# Même règle que la France, mêmes motifs d'exclusion, même calcul. Mesure du
# 28/12 sur l'écran Yahoo de la place `GER` (1 340 cotations) rejouée contre
# ce que `universe` porte en production (FinanceDatabase `GER.csv`, 1 291
# lignes) : 404 cotations d'émetteurs étrangers (Apple, Microsoft, Nvidia…)
# et 588 lignes inconnues de la base, dont 46 seulement sont des sociétés
# allemandes (ISIN DE ou domicile Allemagne dans FinanceDatabase du 27/12),
# 9,1 Md EUR de capitalisation contre 2 666 Md EUR retenus : elles sont
# exclues et comptées, comme à Paris. Décision du 28/12 : les sociétés cotées
# d'abord à Xetra mais domiciliées ailleurs comptent pour l'Allemagne — règle
# générale `primary_listing_attached` (18 lignes) et Qiagen, nommée ;
# Steyr Motors et Shelly refusées par nom (`DE_PRIMARY_LISTING_REFUSALS`).

DE_VENUE = "GER"
DE_MIC = "XETR"
DE_TZ = "Europe/Berlin"
DE_DOMICILE = "Germany"

#: Décision de Daoudi du 28/12/2026 : les sociétés cotées d'abord à Xetra mais
#: domiciliées ailleurs comptent pour l'Allemagne. La règle générale
#: (`primary_listing_attached`) les rattache ; Qiagen y échappe parce qu'elle
#: cote aussi à New York (même ISIN), d'où son exception nommée.
DE_ATTACHMENT_EXCEPTIONS: dict[str, str] = {
    "NL0015002SN0": (
        "Qiagen N.V. : domicile Pays-Bas, cotation d'origine Francfort, cotée aussi "
        "à New York ; rattachée à l'Allemagne (décision du 28/12/2026)"
    ),
}

#: Refus NOMMÉS de la règle de cotation d'origine : la cotation chez soi existe
#: mais `universe` ne la porte pas, donc aucune règle ne peut la voir.
DE_PRIMARY_LISTING_REFUSALS: dict[str, str] = {
    "AT0000A3FW25": (
        "Steyr Motors AG : cotée au marché principal de Vienne, absente de "
        "FinanceDatabase (seule sa ligne Xetra y figure) ; reste étrangère"
    ),
    "BG1100003166": (
        "Shelly Group SE : cotée d'abord à la Bourse de Sofia (2016), à Xetra "
        "depuis 2021 ; la Bourse de Sofia n'a pas de place dans FinanceDatabase ; "
        "reste étrangère"
    ),
}

DE_META: dict[str, Any] = {
    "market_label": "Allemagne",
    "classification": "GICS",
    "classification_note": FR_META["classification_note"],
    "calendar_mic": DE_MIC,
    "timezone": DE_TZ,
    "venue": DE_VENUE,
    "attachment_rule": (
        "une société par ISIN, cotée à Xetra (écran Yahoo, place GER), comptée "
        "pour l'Allemagne si son domicile (`universe.country`) est l'Allemagne, si "
        "elle figure dans la table d'exceptions nommées, ou si l'émetteur n'a "
        "aucune cotation dans son pays de domicile ni dans un pays tiers "
        "(`attached_primary_listing`, cotation d'origine Xetra) ; cotations "
        "d'émetteurs étrangers, domicile inconnu, lignes absentes de `universe` "
        "et doublons d'ISIN : exclus et comptés ; domicile absent mais ISIN DE : "
        "comptée (`attached_by_isin`)"
    ),
}

# --- Étape 2, troisième pays : le Royaume-Uni, place de Londres (28/12/2026) ---
#
# Mesure du 28/12 sur l'écran Yahoo de la place `LSE` (12 appels, 1 415
# cotations), rejouée contre ce que `universe` porte en production
# (FinanceDatabase `LSE.csv`, commits bf0a6c1 puis 363c907 : 2 876 lignes
# vivantes, comme le screener de production). Trois faits propres à Londres :
#
# - **le cours est en PENCE (`GBp`), la capitalisation en LIVRES (`GBP`)** :
#   une performance est un rapport de deux cours de la même ligne, le facteur
#   100 s'annule ; une somme ne porte que des capitalisations, toutes en GBP ;
# - **des lignes cotent dans une autre devise** (106 en USD, 19 en EUR, 3 en
#   JPY, 1 en DKK, 1 en SEK) : une société du pays cotée ainsi est écartée et
#   comptée (`currency_not_local`), jamais convertie en silence ;
# - **Yahoo ne marque aucune ligne IOB** sur cette place (champ `exchange` =
#   `LSE` sur les 1 415, aucun symbole `.IL`) : le motif
#   `international_order_book` existe et vaut 0 ce jour-là ; il se déclenche
#   sur `exchange == "IOB"`, un symbole `.IL` ou une ligne `universe` IOB.
#
# Jersey, Guernesey et l'île de Man sont des pays distincts dans
# FinanceDatabase ; décision de Daoudi du 28/12/2026 : leurs sociétés comptent
# au Royaume-Uni (`CROWN_DEPENDENCIES`, motif de rattachement `crown_dependency`),
# par le domicile, ou par l'ISIN JE/GG/IM quand le domicile est absent. La
# règle de devise s'applique toujours (`currency_not_local`).

UK_VENUE = "LSE"
UK_MIC = "XLON"
UK_TZ = "Europe/London"
UK_DOMICILE = "United Kingdom"
UK_CURRENCY = "GBP"

#: Les dépendances de la Couronne, telles que `universe.country` les écrit
#: (vérifié en production le 28/12 : Jersey 157, Guernsey 128, Isle of Man 62
#: lignes), et leurs préfixes ISIN. Comptées au Royaume-Uni (décision du 28/12).
CROWN_DEPENDENCIES: tuple[str, ...] = ("Jersey", "Guernsey", "Isle of Man")
CROWN_ISIN_PREFIXES: tuple[str, ...] = ("JE", "GG", "IM")
ATTACHED_CROWN = "crown_dependency"

EXCLUDED_IOB = "international_order_book"
EXCLUDED_CURRENCY_NOT_LOCAL = "currency_not_local"

UK_ATTACHMENT_EXCEPTIONS: dict[str, str] = {}

UK_META: dict[str, Any] = {
    "market_label": "Royaume-Uni",
    "classification": "GICS",
    "classification_note": FR_META["classification_note"],
    "calendar_mic": UK_MIC,
    "timezone": UK_TZ,
    "venue": UK_VENUE,
    "attachment_rule": (
        "une société par ISIN, cotée à Londres (écran Yahoo, place LSE), comptée "
        "pour le Royaume-Uni si son domicile (`universe.country`) est le "
        "Royaume-Uni, ou Jersey, Guernesey, l'île de Man (`crown_dependency`, "
        "domicile ou, à défaut, ISIN JE/GG/IM) ; lignes IOB, sociétés du pays cotées dans une autre devise que "
        "la livre, cotations d'émetteurs étrangers, domicile inconnu, lignes "
        "absentes de `universe` et doublons : exclus et comptés ; domicile absent "
        "mais ISIN GB : comptée (`attached_by_isin`)"
    ),
}

#: La convention de change de la performance en euros (Londres seulement).
UK_FX: dict[str, Any] = {
    "currency": "GBP",
    "source": "ecb_reference_rate",
    "series": "EXR.D.GBP.EUR.SP00.A",
    "max_age_days": 5,
    "convention": (
        "performance en livres convertie en euros par le fixing de référence BCE "
        "(livres pour un euro) : le dernier fixing publié au plus tard à la séance "
        "de début, et le dernier au plus tard à la séance de fin, chacun de moins "
        "de cinq jours ; valeur en euros = (1 + valeur en livres) × taux de début "
        "/ taux de fin − 1. Le fixing est arrêté à 14:15 CET, avant la clôture de "
        "Londres (16:30) : l'écart d'heure est assumé"
    ),
}


# --- Étape 2, quatrième pays : le Japon, place de Tokyo (28/12/2026) ------------
#
# Mesure du 28/12 à 21:10 UTC sur l'écran Yahoo de la place `JPX` (21 appels en
# séquence, 3 772 cotations, aucune coupe de capitalisation : la plus grosse
# place, l'industrie à 980 lignes, tient en quatre pages), rejouée contre
# FinanceDatabase `JPX.csv` (commit 7b13b90 du 27/12, celui que l'ingestion de
# `universe` du 28/12 à 20:24 UTC a lu : 4 196 lignes). Trois faits propres à
# Tokyo :
#
# - **le yen n'a pas de sous-unité** : cours et capitalisation en JPY, les 3 772
#   lignes ; une ligne cotée dans une autre devise serait écartée et comptée
#   (`currency_not_local`), aucune ce jour-là ;
# - **la séance se termine à 15:30 heure de Tokyo, 06:30 UTC** (calendrier
#   `XTKS`, le seul nom que la bibliothèque `exchange_calendars` connaisse pour
#   la Bourse de Tokyo ; `XJPX` est le code de l'opérateur, Japan Exchange
#   Group). À 18:15 UTC, minute du job, il est 03:15 le lendemain à Tokyo :
#   la règle « séance du jour à l'heure de la place » ne verrait jamais de
#   séance. Elle se lit donc en UTC (`settle_tz`) : la séance close le même
#   jour UTC, une heure au moins avant, soit de 07:30 à 24:00 UTC — la séance
#   suivante n'ouvre qu'à 00:00 UTC, et le cours capturé est bien la clôture ;
# - **le fixing BCE est arrêté APRÈS la clôture de Tokyo** (14:15 CET contre
#   07:30 CET) : l'écart d'heure est assumé, dans l'autre sens qu'à Londres.

JP_VENUE = "JPX"
JP_MIC = "XTKS"
JP_TZ = "Asia/Tokyo"
JP_DOMICILE = "Japan"
JP_CURRENCY = "JPY"

JP_EXCLUSION_REASONS: tuple[str, ...] = EXCLUSION_REASONS + (EXCLUDED_CURRENCY_NOT_LOCAL,)

JP_META: dict[str, Any] = {
    "market_label": "Japon",
    "classification": "GICS",
    "classification_note": FR_META["classification_note"],
    "calendar_mic": JP_MIC,
    "timezone": JP_TZ,
    "settle_tz": "UTC",
    "venue": JP_VENUE,
    "attachment_rule": (
        "une société par ISIN, cotée à Tokyo (écran Yahoo, place JPX), comptée "
        "pour le Japon si son domicile (`universe.country`) est le Japon ; "
        "sociétés du pays cotées dans une autre devise que le yen, cotations "
        "d'émetteurs étrangers, domicile inconnu, lignes absentes de `universe` "
        "et doublons : exclus et comptés ; domicile absent mais ISIN JP : "
        "comptée (`attached_by_isin`)"
    ),
}

#: La convention de change de la performance en euros (Tokyo) : celle de Londres.
JP_FX: dict[str, Any] = {
    "currency": "JPY",
    "source": "ecb_reference_rate",
    "series": "EXR.D.JPY.EUR.SP00.A",
    "max_age_days": 5,
    "convention": (
        "performance en yens convertie en euros par le fixing de référence BCE "
        "(yens pour un euro) : le dernier fixing publié au plus tard à la séance "
        "de début, et le dernier au plus tard à la séance de fin, chacun de moins "
        "de cinq jours ; valeur en euros = (1 + valeur en yens) × taux de début "
        "/ taux de fin − 1. Le fixing est arrêté à 14:15 CET, après la clôture de "
        "Tokyo (15:30 heure de Tokyo, 07:30 CET) : l'écart d'heure est assumé"
    ),
}


# --- Étape 2, cinquième pays : l'Australie, place ASX (30/12/2026) -------------
#
# Mesure du 30/12 à 12:50 UTC sur l'écran Yahoo de la place `ASX` (13 appels en
# séquence, 1 709 cotations, aucune coupe de capitalisation), rejouée contre
# `universe` (FinanceDatabase `ASX.csv`, lu en production le 30/12). Faits
# propres à l'ASX :
#
# - **dollars, pas cents** : cours et capitalisation en `AUD` sur les 1 709
#   lignes (aucune ligne en cents) ; une ligne cotée dans une autre devise
#   serait écartée et comptée (`currency_not_local`), et `price_unit_changed`
#   reste la garde si Yahoo changeait d'unité entre deux captures ;
# - **la séance se termine à 16:00 heure de Sydney** : 05:00 UTC l'été austral
#   (AEDT), 06:00 UTC l'hiver (AEST). Comme Tokyo, elle se lit sur le jour UTC
#   (`settle_tz`) ; mais l'ouverture suivante (10:00 Sydney) tombe à 23:00 UTC
#   l'été, AVANT minuit UTC : passé cette heure le cours n'est plus la
#   clôture, d'où `settle_before_next_open` ;
# - **CDI d'étrangères** : Newmont, Block, ResMed, News Corp, Alcoa… cotent à
#   l'ASX par des CDI à ISIN AU, domicile étranger : écartées et comptées
#   (`foreign_domicile`), la règle du domicile s'applique telle quelle ;
# - **Nouvelle-Zélande** : 45 sociétés néo-zélandaises (Fisher & Paykel
#   Healthcare, Xero, Auckland Airport, Meridian…) : domicile étranger, donc
#   écartées et comptées comme les autres ; la variante « cotation d'origine »
#   (Allemagne) est MESURÉE, pas appliquée (question ouverte) ;
# - **Rio Tinto Limited** (RIO.AX, domicile Australie) compte en Australie ;
#   Yahoo lui sert la capitalisation du GROUPE (plc + Limited, 1,63 Md
#   d'actions implicites) et non celle de Limited (371,75 M d'actions) :
#   corrigée depuis le 30/12 (`DUAL_LISTED_ENTITIES`, cours × actions de
#   Limited), le poids passe de 26,4 % à ~7,6 % des Matériaux ;
# - **le fixing BCE est arrêté APRÈS la clôture de Sydney** (14:15 CET contre
#   06:00 ou 08:00 CET) : l'écart d'heure est assumé, comme à Tokyo.

AU_VENUE = "ASX"
AU_MIC = "XASX"
AU_TZ = "Australia/Sydney"
AU_DOMICILE = "Australia"
AU_CURRENCY = "AUD"

AU_EXCLUSION_REASONS: tuple[str, ...] = EXCLUSION_REASONS + (EXCLUDED_CURRENCY_NOT_LOCAL,)

AU_META: dict[str, Any] = {
    "market_label": "Australie",
    "classification": "GICS",
    "classification_note": FR_META["classification_note"],
    "calendar_mic": AU_MIC,
    "timezone": AU_TZ,
    "settle_tz": "UTC",
    "settle_before_next_open": True,
    "venue": AU_VENUE,
    "attachment_rule": (
        "une société par ISIN, cotée à l'ASX (écran Yahoo, place ASX), comptée "
        "pour l'Australie si son domicile (`universe.country`) est l'Australie ; "
        "sociétés néo-zélandaises, CDI d'émetteurs étrangers (ISIN AU, domicile "
        "étranger), sociétés du pays cotées dans une autre devise que le dollar "
        "australien, domicile inconnu, lignes absentes de `universe` (dont les "
        "titres hybrides des banques) et doublons : exclus et comptés ; domicile "
        "absent mais ISIN AU : comptée (`attached_by_isin`)"
    ),
}

#: La convention de change de la performance en euros (ASX) : celle de Londres.
AU_FX: dict[str, Any] = {
    "currency": "AUD",
    "source": "ecb_reference_rate",
    "series": "EXR.D.AUD.EUR.SP00.A",
    "max_age_days": 5,
    "convention": (
        "performance en dollars australiens convertie en euros par le fixing de "
        "référence BCE (dollars australiens pour un euro) : le dernier fixing "
        "publié au plus tard à la séance de début, et le dernier au plus tard à "
        "la séance de fin, chacun de moins de cinq jours ; valeur en euros = "
        "(1 + valeur en dollars australiens) × taux de début / taux de fin − 1. "
        "Le fixing est arrêté à 14:15 CET, après la clôture de l'ASX (16:00 "
        "heure de Sydney, 06:00 ou 08:00 CET) : l'écart d'heure est assumé"
    ),
}


# --- Étape 2, sixième pays : l'Arabie saoudite, place Tadawul (30/12/2026) -----
#
# Mesure du 30/12 à 15:05 UTC sur l'écran Yahoo de la place `SAU` (11 appels en
# séquence, 373 cotations, aucune coupe de capitalisation), rejouée contre
# `universe` (FinanceDatabase, 369 symboles connus). Faits propres à Tadawul :
#
# - **semaine du dimanche au jeudi** (calendrier `XSAU` d'`exchange_calendars`,
#   10:00 à 15:00 heure de Riyad, 07:00 à 12:00 UTC, sans changement d'heure) :
#   à 18:15 UTC il est 21:15 à Riyad, la séance du jour est close depuis six
#   heures, l'heure de la place suffit (ni `settle_tz` ni
#   `settle_before_next_open`). Le cron du job passe au dimanche (`0-5`) : sans
#   lui la séance du dimanche n'est jamais capturée, et la « séance » du lundi
#   comparerait le lundi au jeudi (deux séances) ;
# - **Nomu (marché parallèle) COMPRIS** : Yahoo sert Nomu et le marché
#   principal sous la même place (`exchange` SAU, `market` sr_market), et
#   `universe` n'a aucun champ de segment. Seule la numérotation des codes
#   (95xx-96xx) les sépare, une convention de la place et non une donnée : 100
#   sociétés retenues, 0,31 % de la capitalisation listée (5,0 % au plus, en
#   Technologie). Comptées, et dit dans `attachment_rule` ;
# - **riyal, aucune sous-unité** : cours et capitalisations en `SAR` ; deux
#   lignes sans devise servie (Armah Sports, Ladun) sont écartées et comptées
#   (`currency_not_local`) ;
# - **aucun fixing BCE du riyal** : `EXR.D.SAR.EUR.SP00.A` répond 404 (lu le
#   30/12) et la liste des devises de la BCE ne le porte pas. Le riyal est
#   arrimé au dollar, mais aucun taux n'est fabriqué : `value_eur` absente avec
#   sa raison (`fx_not_published`) ;
# - **Takween Advanced Industries** (1201.SR, ISIN SA130G50IOH8) : domicile
#   « Taiwan » dans FinanceDatabase, une erreur de la source (ISIN saoudien,
#   seule cotation à Tadawul) : exception NOMMÉE par ISIN ;
# - **Aramco** pèse 98,8 % de l'Énergie : signalé (`top_over_half`), jamais
#   corrigé ; Saudi Telecom 69,6 % de la Communication, Elm 74,7 % de la
#   Technologie, ACWA Power 61,2 % des Services aux collectivités ;
# - **Petro Rabigh** (2380.SR) : capitalisation de Yahoo 1,315 fois cours ×
#   actions de la ligne, gardée et nommée (`source_market_cap_above_line_shares`).

SA_VENUE = "SAU"
SA_MIC = "XSAU"
SA_TZ = "Asia/Riyadh"
SA_DOMICILE = "Saudi Arabia"
SA_CURRENCY = "SAR"

SA_EXCLUSION_REASONS: tuple[str, ...] = EXCLUSION_REASONS + (EXCLUDED_CURRENCY_NOT_LOCAL,)

#: Exception NOMMÉE par ISIN : un domicile faux dans FinanceDatabase (mesuré le 30/12).
SA_ATTACHMENT_EXCEPTIONS: dict[str, str] = {
    "SA130G50IOH8": (
        "Takween Advanced Industries (1201.SR) : domicile « Taiwan » dans "
        "FinanceDatabase, ISIN saoudien, cotée à Tadawul seulement"
    ),
}

SA_META: dict[str, Any] = {
    "market_label": "Arabie saoudite",
    "classification": "GICS",
    "classification_note": FR_META["classification_note"],
    "calendar_mic": SA_MIC,
    "timezone": SA_TZ,
    "venue": SA_VENUE,
    "attachment_rule": (
        "une société par ISIN, cotée à Tadawul (écran Yahoo, place SAU, marché "
        "principal ET marché parallèle Nomu, que ni Yahoo ni `universe` ne "
        "distinguent), comptée pour l'Arabie saoudite si son domicile "
        "(`universe.country`) est l'Arabie saoudite ; émetteurs étrangers, "
        "lignes sans devise ou dans une autre devise que le riyal, domicile "
        "inconnu, lignes absentes de `universe` et doublons : exclus et comptés ; "
        "domicile absent mais ISIN SA : comptée (`attached_by_isin`) ; une "
        "exception nommée par ISIN (Takween, domicile faux dans la source)"
    ),
}

#: La BCE ne publie pas de fixing du riyal (`EXR.D.SAR.EUR.SP00.A` : 404, lu le
#: 30/12/2026) : aucune valeur en euros, et la raison est servie.
FX_NOT_PUBLISHED = "fx_not_published"
SA_FX: dict[str, Any] = {
    "currency": "SAR",
    "source": None,
    "series": None,
    "unavailable_reason": FX_NOT_PUBLISHED,
    "convention": (
        "aucune valeur en euros : la BCE ne publie pas de fixing de référence du "
        "riyal saoudien (série EXR.D.SAR.EUR.SP00.A absente, vérifié le "
        "30/12/2026). Le riyal est arrimé au dollar, mais aucun taux n'est "
        "déduit ni fabriqué : `value_eur` est absente, avec "
        "`value_eur_unavailable_reason` = `fx_not_published`"
    ),
}


#: Les pays servis par calcul : la place, son domicile, ses exceptions et les
#: phrases qui nomment le pays. Un pays de plus = une entrée ici.
COUNTRY: dict[str, dict[str, Any]] = {
    "fr": {
        **FR_META,
        "domicile": FR_DOMICILE,
        "isin_prefix": "FR",
        "currency": FR_CURRENCY,
        "exceptions": FR_ATTACHMENT_EXCEPTIONS,
        "absent_reason": (
            "aucune société retenue pour la France dans ce secteur à cette séance"
        ),
        "currency_note": (
            "cotations en euros à Paris : la valeur en devise locale et la valeur en "
            "euros sont la même, aucun taux de change n'entre dans le calcul ; une "
            "ligne cotée dans une autre devise est écartée et comptée (`currency_not_eur`)"
        ),
    },
    "de": {
        **DE_META,
        "domicile": DE_DOMICILE,
        "isin_prefix": "DE",
        "currency": "EUR",
        "exceptions": DE_ATTACHMENT_EXCEPTIONS,
        "primary_listing_rule": True,
        "primary_listing_refusals": DE_PRIMARY_LISTING_REFUSALS,
        "absent_reason": (
            "aucune société retenue pour l'Allemagne dans ce secteur à cette séance"
        ),
        "currency_note": (
            "cotations en euros à Xetra : la valeur en devise locale et la valeur en "
            "euros sont la même, aucun taux de change n'entre dans le calcul ; une "
            "ligne cotée dans une autre devise est écartée et comptée (`currency_not_eur`)"
        ),
    },
    "uk": {
        **UK_META,
        "domicile": UK_DOMICILE,
        "isin_prefix": "GB",
        "crown_dependencies": True,
        "currency": UK_CURRENCY,
        "exceptions": UK_ATTACHMENT_EXCEPTIONS,
        # Les devises de cotation de la livre : la pence (`GBp`, presque toutes
        # les lignes) et la livre (`GBP`, deux lignes le 28/12). Un rendement se
        # lit sur la même ligne, et une ligne qui change d'unité est écartée
        # (`price_unit_changed`) : le facteur 100 n'est jamais appliqué.
        "quote_currencies": ("GBp", "GBP"),
        "currency_reason": EXCLUDED_CURRENCY_NOT_LOCAL,
        "exclusion_reasons": UK_EXCLUSION_REASONS,
        "fx": UK_FX,
        "price_unit_note": (
            "`price` des sociétés dans `price_unit` (GBp : pence, ou GBP) ; "
            "`market_cap` et `market_cap_total` en GBP"
        ),
        "absent_reason": (
            "aucune société retenue pour le Royaume-Uni dans ce secteur à cette séance"
        ),
        "currency_note": (
            "cours en pence (GBp) à Londres, capitalisations en livres (GBP) : une "
            "performance est un rapport de cours de la même ligne, le facteur 100 "
            "s'annule, et toute somme porte des capitalisations en livres. Valeur "
            "en livres (`value`) et en euros (`value_eur`, fixing BCE, convention "
            "dans `fx_convention`) ; une société du pays cotée dans une autre devise "
            "est écartée et comptée (`currency_not_local`)"
        ),
    },
    "jp": {
        **JP_META,
        "domicile": JP_DOMICILE,
        "isin_prefix": "JP",
        "currency": JP_CURRENCY,
        "exceptions": {},
        # Les noms anglais se répètent entre sociétés distinctes : « Daiwa Co.,
        # Ltd. » (8247.T, grand magasin) et Daiwa Industries (6459.T), Toho
        # (8142.T, épicerie ; 9602.T, cinéma), Shinwa, TOA, JTEC — cinq paires
        # mesurées le 28/12, cinq ISIN d'émetteurs différents. Une catégorie
        # d'actions garde les neuf premiers caractères de l'ISIN (JP3 + code
        # société : SoftBank 9434.T JP3732000009, ses actions de préférence
        # 94345.T JP3732000108 et 94346.T JP3732000116 ; Ito En, INFRONEER,
        # Japan Airlines).
        "issuer_isin_chars": 9,
        "quote_currencies": ("JPY",),
        "currency_reason": EXCLUDED_CURRENCY_NOT_LOCAL,
        "exclusion_reasons": JP_EXCLUSION_REASONS,
        "fx": JP_FX,
        "price_unit_note": (
            "`price`, `market_cap` et `market_cap_total` en JPY (yen, aucune "
            "sous-unité)"
        ),
        "absent_reason": (
            "aucune société retenue pour le Japon dans ce secteur à cette séance"
        ),
        "currency_note": (
            "cours et capitalisations en yens (JPY) à Tokyo, aucune sous-unité. "
            "Valeur en yens (`value`) et en euros (`value_eur`, fixing BCE, "
            "convention dans `fx_convention`) ; une société du pays cotée dans une "
            "autre devise est écartée et comptée (`currency_not_local`)"
        ),
    },
    "au": {
        **AU_META,
        "domicile": AU_DOMICILE,
        "isin_prefix": "AU",
        "currency": AU_CURRENCY,
        "exceptions": {},
        "quote_currencies": ("AUD",),
        "currency_reason": EXCLUDED_CURRENCY_NOT_LOCAL,
        "exclusion_reasons": AU_EXCLUSION_REASONS,
        "fx": AU_FX,
        "price_unit_note": (
            "`price`, `market_cap` et `market_cap_total` en AUD (dollars, pas "
            "cents) ; RIO.AX pèse Rio Tinto Limited seule (cours × ses actions, "
            "`price_x_entity_shares`), pas le groupe que Yahoo lui sert"
        ),
        "absent_reason": (
            "aucune société retenue pour l'Australie dans ce secteur à cette séance"
        ),
        "currency_note": (
            "cours et capitalisations en dollars australiens (AUD) à l'ASX, en "
            "dollars et non en cents. Valeur en dollars australiens (`value`) et "
            "en euros (`value_eur`, fixing BCE, convention dans `fx_convention`) ; "
            "une société du pays cotée dans une autre devise est écartée et "
            "comptée (`currency_not_local`)"
        ),
    },
    "sa": {
        **SA_META,
        "domicile": SA_DOMICILE,
        "isin_prefix": "SA",
        "currency": SA_CURRENCY,
        "exceptions": SA_ATTACHMENT_EXCEPTIONS,
        "quote_currencies": ("SAR",),
        "currency_reason": EXCLUDED_CURRENCY_NOT_LOCAL,
        "exclusion_reasons": SA_EXCLUSION_REASONS,
        "fx": SA_FX,
        "price_unit_note": (
            "`price`, `market_cap` et `market_cap_total` en SAR (riyal, aucune "
            "sous-unité)"
        ),
        "absent_reason": (
            "aucune société retenue pour l'Arabie saoudite dans ce secteur à cette séance"
        ),
        "currency_note": (
            "cours et capitalisations en riyals saoudiens (SAR) à Tadawul, aucune "
            "sous-unité. Valeur en riyals (`value`) seulement : la BCE ne publie "
            "pas le riyal, `value_eur` est absente avec sa raison "
            "(`fx_not_published`, `fx_convention`) ; une ligne sans devise ou "
            "dans une autre devise est écartée et comptée (`currency_not_local`)"
        ),
    },
}


#: Les mots retirés d'un nom de société pour reconnaître un même émetteur
#: (formes juridiques, catégories d'actions). Mesure du 28/12 à Xetra : huit
#: émetteurs cotent deux catégories (ordinaires et préférentielles : VOW/VOW3,
#: HEN/HEN3, SRT/SRT3, FPE/FPE3, SIX2/SIX3, KSB/KSB3, DRW3/DRW8, BYW/BYW6),
#: deux ISIN, et Yahoo donne à chaque ligne une capitalisation proche de celle
#: de la société : sans ce dédoublonnage, ~94 Md EUR étaient comptés deux fois.
_ISSUER_NOISE: frozenset[str] = frozenset({
    "ag", "se", "kgaa", "co", "kg", "gmbh", "aktiengesellschaft", "vz", "vzo",
    "pref", "prf", "st", "inh", "sa", "nv", "plc", "spa", "sca", "sas",
})


def issuer_key(name: str | None) -> str | None:
    """Le nom d'émetteur normalisé : minuscules, sans accents, sans ponctuation,
    sans formes juridiques ni suffixes de catégorie. `None` si rien ne reste."""
    import re
    import unicodedata

    if not name:
        return None
    flat = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    words = [w for w in re.split(r"[^a-z0-9]+", flat) if w and w not in _ISSUER_NOISE]
    return " ".join(words) or None


def attachment_reason(universe_row: dict[str, Any] | None, market: str = "fr") -> str | None:
    """`None` si la cotation compte pour le pays, sinon la raison de l'exclusion."""
    c = COUNTRY[market]
    if universe_row is None:
        return EXCLUDED_UNKNOWN
    if universe_row.get("isin") in c["exceptions"]:
        return None
    country = universe_row.get("country")
    if country == c["domicile"] or _is_crown(universe_row, market):
        return None
    if country:
        return EXCLUDED_FOREIGN
    # Domicile absent : l'ISIN du pays de la place suffit (`attached_by_isin`).
    if str(universe_row.get("isin") or "")[:2] == c["isin_prefix"]:
        return None
    return EXCLUDED_DOMICILE_MISSING


def _is_crown(universe_row: dict[str, Any], market: str) -> bool:
    """Vrai à Londres pour Jersey, Guernesey, l'île de Man : par le domicile, ou
    par l'ISIN JE/GG/IM quand le domicile est absent (`crown_dependency`)."""
    if not COUNTRY[market].get("crown_dependencies"):
        return False
    country = universe_row.get("country")
    if country:
        return country in CROWN_DEPENDENCIES
    return str(universe_row.get("isin") or "")[:2] in CROWN_ISIN_PREFIXES


def is_iob(quote: dict[str, Any], universe_row: dict[str, Any] | None) -> bool:
    """Une ligne du carnet international de Londres (IOB, certificats étrangers).

    Trois marques, chacune suffit : le code place de Yahoo, le suffixe Yahoo
    `.IL`, le code place de FinanceDatabase. Mesuré le 28/12 : aucune des 1 415
    lignes de la place `LSE` n'en porte une (Yahoo sert l'IOB sous `.IL`, hors
    de cet écran).
    """
    return (quote.get("exchange") == "IOB"
            or str(quote.get("symbol") or "").endswith(".IL")
            or (universe_row or {}).get("exchange") == "IOB")


# --- Cotation d'origine : la règle « aucune cotation chez soi » (28/12/2026) ----
#
# Décision de Daoudi : une société cotée d'abord sur la place mais domiciliée
# ailleurs compte pour le pays de la place. Lue dans `universe` : l'émetteur
# (même ISIN, ou même nom normalisé ET même domicile) n'a AUCUNE cotation sur
# une place de son pays de domicile. Mesuré sur Xetra, cette condition seule
# rattachait aussi Linde, Alibaba, Airbus, Spotify, Medtronic, NXP, Stellantis,
# STMicroelectronics… (39 lignes) : un domicile sans place (Irlande, Jersey,
# Luxembourg, îles Caïmans) ne dit pas où la société cote d'abord. D'où la
# seconde condition : AUCUNE cotation non plus dans un pays TIERS, hors des
# segments qui accueillent des titres étrangers par construction
# (`FOREIGN_SHARE_SEGMENTS`). Active pour l'Allemagne seulement ; Paris et
# Londres la mesurent (`primary_listing_candidates`) sans l'appliquer.

EXCLUDED_ATTACHED_PRIMARY = "attached_primary_listing"

#: Le pays de chaque place de `universe` (MIC ISO 10383), au nom que
#: FinanceDatabase donne au domicile. Mesuré le 28/12 : 81 MIC dans les
#: 85 fichiers ; 29 lignes sans MIC (code `ENX`) n'ont pas de pays.
MIC_COUNTRY: dict[str, str] = {
    "AQXE": "United Kingdom", "ARCX": "United States", "ASEX": "Greece",
    "BATS": "United States", "BVCA": "Venezuela", "BVMF": "Brazil", "DSMD": "Qatar",
    "ETLX": "Italy", "MISX": "Russia", "NEOE": "Canada", "OTCM": "United States",
    "ROCO": "Taiwan", "XAMS": "Netherlands", "XASE": "United States",
    "XASX": "Australia", "XBER": "Germany", "XBKK": "Thailand", "XBOG": "Colombia",
    "XBOM": "India", "XBRU": "Belgium", "XBUD": "Hungary", "XBUE": "Argentina",
    "XCAI": "Egypt", "XCNQ": "Canada", "XCOL": "Sri Lanka", "XCSE": "Denmark",
    "XDFM": "United Arab Emirates", "XDUB": "Ireland", "XDUS": "Germany",
    "XETR": "Germany", "XFKA": "Japan", "XFRA": "Germany", "XHAM": "Germany",
    "XHAN": "Germany", "XHEL": "Finland", "XHKG": "Hong Kong", "XICE": "Iceland",
    "XIDX": "Indonesia", "XIST": "Turkey", "XJPX": "Japan", "XJSE": "South Africa",
    "XKLS": "Malaysia", "XKOS": "South Korea", "XKRX": "South Korea",
    "XKUW": "Kuwait", "XLIS": "Portugal", "XLIT": "Lithuania",
    "XLON": "United Kingdom", "XMAD": "Spain", "XMEX": "Mexico", "XMIL": "Italy",
    "XMUN": "Germany", "XNAI": "Kenya", "XNAS": "United States", "XNSE": "India",
    "XNYS": "United States", "XNZE": "New Zealand", "XOSL": "Norway",
    "XPAR": "France", "XPRA": "Czech Republic", "XRIS": "Latvia", "XSAP": "Japan",
    "XSAT": "Sweden", "XSAU": "Saudi Arabia", "XSES": "Singapore", "XSGO": "Chile",
    "XSHE": "China", "XSHG": "China", "XSTO": "Sweden", "XSTU": "Germany",
    "XSWX": "Switzerland", "XTAE": "Israel", "XTAI": "Taiwan", "XTAL": "Estonia",
    "XTSE": "Canada", "XTSX": "Canada", "XWAR": "Poland", "XWBO": "Austria",
}

#: Les segments ouverts aux titres étrangers par construction : une ligne là
#: ne dit pas qu'un émetteur y cote d'abord. OTC américain, marché global de
#: Vienne, SIC de Mexico, CEDEAR de Buenos Aires, BDR de São Paulo ; l'IOB de
#: Londres (code `IOB`) et ses lignes internationales (`0xxx.L`) ; le Global
#: Equity Market de Milan (symboles qui commencent par un chiffre, `1AIR.MI`).
FOREIGN_SHARE_SEGMENTS: frozenset[str] = frozenset({"OTCM", "XWBO", "XMEX", "XBUE", "BVMF"})


def is_foreign_share_segment(listing: dict[str, Any]) -> bool:
    """Une ligne d'un segment qui accueille des titres étrangers par construction."""
    import re

    mic, symbol = listing.get("mic"), str(listing.get("symbol") or "")
    if mic in FOREIGN_SHARE_SEGMENTS or listing.get("exchange") == "IOB":
        return True
    if mic == "XMIL" and symbol[:1].isdigit():
        return True
    return mic == "XLON" and re.fullmatch(r"0[A-Z0-9]{3}\.L", symbol) is not None


#: Mots retirés EN PLUS d'`issuer_key` pour rapprocher les cotations d'un même
#: émetteur entre places : la catégorie d'actions (« Class D », « Class H ») et
#: la forme « Ltd ». Mesuré le 28/12 : Haier Smart Home cote ses actions A à
#: Shanghai sous « Haier Smart Home Co., Ltd. » et ses actions D à Francfort
#: sous « … Class D », trois ISIN différents ; sans ce rapprochement, la règle
#: la croyait cotée seulement en Allemagne. Le dédoublonnage par émetteur
#: d'une place garde `issuer_key`, inchangé.
_LISTING_NOISE: frozenset[str] = frozenset({"class", "ltd", "limited"})


def listing_key(name: str | None) -> str | None:
    """Le nom d'émetteur pour rapprocher ses cotations entre places."""
    base = issuer_key(name)
    if base is None:
        return None
    words = base.split()
    out = [w for i, w in enumerate(words)
           if w not in _LISTING_NOISE
           and not (len(w) == 1 and i > 0 and words[i - 1] == "class")]
    return " ".join(out) or None


def listings_for(
    candidates: dict[str, dict[str, Any]], rows: list[dict[str, Any]]
) -> dict[str, list[dict[str, Any]]]:
    """Les cotations `universe` de l'émetteur de chaque candidat, par symbole.

    Une ligne de `rows` appartient à l'émetteur si elle porte le même ISIN, ou
    le même nom normalisé (`issuer_key`) ET le même domicile. `rows` : les
    lignes vivantes de `universe` (symbole, nom, ISIN, domicile, place, MIC).
    """
    by_isin: dict[str, list[dict[str, Any]]] = {}
    by_name: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for r in rows:
        if r.get("isin"):
            by_isin.setdefault(r["isin"], []).append(r)
        key = listing_key(r.get("name"))
        if key and r.get("country"):
            by_name.setdefault((key, r["country"]), []).append(r)
    out: dict[str, list[dict[str, Any]]] = {}
    for symbol, u in candidates.items():
        seen: dict[str, dict[str, Any]] = {}
        for r in by_isin.get(u.get("isin") or "", []):
            seen[r["symbol"]] = r
        for r in by_name.get((listing_key(u.get("name")) or "", u.get("country") or ""), []):
            seen[r["symbol"]] = r
        out[symbol] = [
            {k: seen[s].get(k) for k in ("symbol", "exchange", "mic", "country")}
            for s in sorted(seen)
        ]
    return out


def primary_listing_attached(
    universe_row: dict[str, Any], listings: list[dict[str, Any]], place_country: str
) -> bool:
    """Vrai si l'émetteur ne cote ni dans son pays de domicile, ni dans un pays tiers.

    Une cotation dans le pays de domicile, quel que soit le segment, suffit à
    dire que la société a une place chez elle. Une cotation dans un pays
    tiers compte, sauf sur un segment ouvert aux titres étrangers.
    """
    domicile = universe_row.get("country")
    if not domicile:
        return False
    for listing in listings:
        country = MIC_COUNTRY.get(listing.get("mic") or "")
        if country is None or country == place_country:
            continue
        if country == domicile or not is_foreign_share_segment(listing):
            return False
    return True


def primary_listing_candidates(
    rows: list[dict[str, Any]], universe: dict[str, dict[str, Any]],
    listings: dict[str, list[dict[str, Any]]], market: str,
) -> list[dict[str, Any]]:
    """Les lignes étrangères que la règle rattacherait au pays (mesure, rien d'écrit)."""
    c = COUNTRY[market]
    return [
        r for r in rows
        if r["excluded_reason"] == EXCLUDED_FOREIGN
        and r["isin"] not in c["exceptions"]
        and r["isin"] not in c.get("primary_listing_refusals", {})
        and primary_listing_attached(universe[r["symbol"]], listings.get(r["symbol"], []),
                                     c["domicile"])
    ]


def _num(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def _splits(quote: dict[str, Any]) -> str | None:
    """Les divisions que Yahoo annonce sur la ligne (`corporateActions`), en JSON.

    La date est lue à l'heure de la PLACE : Yahoo date le regroupement d'ALHPI.PA
    du 28/12 à minuit heure de Paris (`1798412400000`, le 27 à 23:00 UTC).
    """
    from zoneinfo import ZoneInfo

    tz = ZoneInfo(quote.get("exchangeTimezoneName") or FR_TZ)
    out = []
    for action in quote.get("corporateActions") or []:
        meta = (action or {}).get("meta") or {}
        if meta.get("eventType") != "SPLIT" or not _num(meta.get("dateEpochMs")):
            continue
        when = datetime.fromtimestamp(meta["dateEpochMs"] / 1000, tz=tz)
        out.append({"date": when.date().isoformat(), "ratio": meta.get("splitRatio")})
    return json.dumps(out) if out else None


def _major_price(price: float | None, currency: str | None) -> float | None:
    """Le cours dans l'unité MAJEURE de la devise (pence → livres), comme `marketCap`."""
    from app.services.total_return import MINOR_UNIT_FACTOR, is_minor_unit_currency
    from app.services.yahoo_global_screener import EXTRA_MINOR_UNIT_PARENT

    if price is None or currency in EXTRA_MINOR_UNIT_PARENT:
        return None
    return price / MINOR_UNIT_FACTOR if is_minor_unit_currency(currency) else price


def _cap_basis(
    quote: dict[str, Any], isin: str | None
) -> tuple[float | None, str, float | None]:
    """(capitalisation retenue, base, ratio `marketCap / (cours × actions de la ligne)`)."""
    cap = _num(quote.get("marketCap"))
    shares = _num(quote.get("sharesOutstanding"))
    price = _major_price(_num(quote.get("regularMarketPrice")), quote.get("currency"))
    own = price * shares if price and shares else None
    if isin in DUAL_LISTED_ENTITIES:
        return (own, BASIS_ENTITY_SHARES, None) if own else (cap, BASIS_SOURCE_UNCHECKED, None)
    if cap is None or own is None:
        return cap, BASIS_SOURCE_UNCHECKED, None
    ratio = cap / own
    return cap, (BASIS_SOURCE_ABOVE_LINE_SHARES if ratio > LINE_SHARES_TOLERANCE
                 else BASIS_SOURCE), ratio


def market_cap_basis(row: dict[str, Any]) -> str:
    """La base de `market_cap` d'une ligne capturée, lue dans `source`."""
    _, _, basis = str(row.get("source") or "").partition(";")
    return basis or BASIS_SOURCE_UNCHECKED


def read_row(row: dict[str, Any]) -> dict[str, Any]:
    """Une ligne lue en base : une entité de double cotation écrite AVANT le
    contrôle porte la capitalisation du groupe — écartée et comptée, pas pesée."""
    if (row.get("excluded_reason") is None and row.get("isin") in DUAL_LISTED_ENTITIES
            and market_cap_basis(row) != BASIS_ENTITY_SHARES):
        return {**row, "excluded_reason": EXCLUDED_GROUP_MARKET_CAP}
    return row


def capture_rows(
    pages: list[tuple[str, list[dict[str, Any]]]],
    universe: dict[str, dict[str, Any]],
    *,
    session_date: date,
    captured_at: datetime,
    market: str = "fr",
    listings: dict[str, list[dict[str, Any]]] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Les lignes à écrire pour une séance, retenues ET écartées, et leur compte.

    `listings` : les cotations `universe` de l'émetteur de chaque ligne
    étrangère (`listings_for`) ; lues seulement si la place applique la règle
    de cotation d'origine (`primary_listing_rule`, Allemagne).

    `pages` : (secteur de l'écran, cotations brutes Yahoo) ; `universe` : la
    ligne `universe` de chaque symbole (absente = inconnue de la base). Une
    société par ISIN : à ISIN égal, la plus grosse capitalisation est gardée
    (puis le symbole), l'autre est écrite `duplicate_isin`.
    """
    from app.services.yahoo_global_screener import market_cap_unit

    country = COUNTRY[market]
    venue = country["venue"]
    rows: dict[str, dict[str, Any]] = {}
    volumes: dict[str, float | None] = {}
    ratios: dict[str, float] = {}
    repeated: list[str] = []
    for yahoo_sector, quotes in pages:
        key = YAHOO_SCREENER_SECTORS[yahoo_sector]
        for q in quotes:
            symbol = str(q.get("symbol") or "")
            if not symbol:
                continue
            if symbol in rows:  # même symbole dans deux secteurs : le premier reste
                repeated.append(symbol)
                continue
            u = universe.get(symbol)
            volumes[symbol] = _num(q.get("regularMarketVolume"))
            currency = q.get("currency")
            stamp = _num(q.get("regularMarketTime"))
            reason = attachment_reason(u, market)
            if (reason == EXCLUDED_FOREIGN and country.get("primary_listing_rule")
                    and listings is not None
                    and (u or {}).get("isin") not in country["primary_listing_refusals"]
                    and primary_listing_attached(
                        u, listings.get(symbol, []), country["domicile"])):
                reason = None
            if EXCLUDED_IOB in country.get("exclusion_reasons", ()) and is_iob(q, u):
                reason = EXCLUDED_IOB
            elif (reason is None and "quote_currencies" in country
                  and currency not in country["quote_currencies"]):
                reason = country["currency_reason"]
            isin = (u or {}).get("isin")
            cap, basis, ratio = _cap_basis(q, isin)
            if reason is None and isin in DUAL_LISTED_ENTITIES and basis != BASIS_ENTITY_SHARES:
                reason = EXCLUDED_GROUP_MARKET_CAP
            if basis == BASIS_SOURCE_ABOVE_LINE_SHARES and ratio is not None:
                ratios[symbol] = round(ratio, 3)
            rows[symbol] = {
                "session_date": session_date,
                "venue": venue,
                "symbol": symbol,
                "isin": isin,
                "name": q.get("longName") or q.get("shortName") or (u or {}).get("name"),
                "yahoo_sector": yahoo_sector,
                "sector_key": key,
                "industry": (u or {}).get("industry"),
                "domicile": (u or {}).get("country"),
                "excluded_reason": reason,
                "market_cap": cap,
                "market_cap_unit": market_cap_unit(currency)[0],
                "currency": currency,
                "price": _num(q.get("regularMarketPrice")),
                "price_unit": currency,
                "quote_time": (datetime.fromtimestamp(stamp, tz=UTC)
                               if stamp else None),
                "split_events": _splits(q),
                "source": f"{SCREENER_SOURCE};{basis}",
                "captured_at": captured_at,
            }
    kept = sorted(
        (r for r in rows.values() if r["excluded_reason"] is None),
        key=lambda r: (-(r["market_cap"] or -1.0), r["symbol"]),
    )
    seen: set[str] = set()
    for r in kept:
        if r["isin"] is None:
            continue
        if r["isin"] in seen:
            r["excluded_reason"] = EXCLUDED_DUPLICATE_ISIN
        seen.add(r["isin"])
    # Une société par ÉMETTEUR : même nom normalisé ET même domicile = une
    # seule société. La ligne gardée est celle de plus forte capitalisation, à
    # défaut de plus fort volume, puis le symbole ; les autres catégories sont
    # écrites `share_class_duplicate`. À Tokyo (`issuer_isin_chars`), le nom ne
    # suffit pas : l'émetteur se lit AUSSI dans l'ISIN (JP3 + code société).
    isin_chars = country.get("issuer_isin_chars")
    issuers: set[tuple[str, str | None, str | None]] = set()
    by_size = sorted(
        (r for r in kept if r["excluded_reason"] is None),
        key=lambda r: (-(r["market_cap"] or -1.0), -(volumes.get(r["symbol"]) or -1.0),
                       r["symbol"]),
    )
    for r in by_size:
        key = issuer_key(r["name"])
        if key is None:
            continue
        issuer = (key, r["domicile"], (r["isin"] or "")[:isin_chars] if isin_chars else None)
        if issuer in issuers:
            r["excluded_reason"] = EXCLUDED_SHARE_CLASS
        issuers.add(issuer)
    # Une ligne hors devise d'une société dont une AUTRE ligne est gardée (même
    # ISIN : DGED.L en dollars, DGE.L en pence) est un doublon, pas une société
    # écartée pour sa devise.
    if "currency_reason" in country:
        kept_isins = {r["isin"] for r in rows.values()
                      if r["excluded_reason"] is None and r["isin"]}
        for r in rows.values():
            if r["excluded_reason"] == country["currency_reason"] and r["isin"] in kept_isins:
                r["excluded_reason"] = EXCLUDED_DUPLICATE_ISIN
    out = list(rows.values())
    retained = [r for r in out if r["excluded_reason"] is None]
    report = {
        "session_date": session_date.isoformat(),
        "venue": venue,
        "listed": len(out),
        "retained": len(retained),
        "excluded": dict(sorted(Counter(
            r["excluded_reason"] for r in out if r["excluded_reason"]).items())),
        "retained_without_price": sum(1 for r in retained if r["price"] is None),
        "retained_without_market_cap": sum(1 for r in retained if r["market_cap"] is None),
        "repeated_symbols": repeated,
        "market_cap_basis": dict(sorted(Counter(
            market_cap_basis(r) for r in retained).items())),
        "market_cap_above_line_shares": {
            r["symbol"]: ratios[r["symbol"]] for r in retained if r["symbol"] in ratios},
        "attached": _attached_counts(retained, market),
        "by_sector": {k: sum(1 for r in retained if r["sector_key"] == k)
                      for k in GICS_SECTORS},
    }
    return out, report


# --- Le calcul ------------------------------------------------------------------


def ref_capture(dates: list[date], d: date, horizon: str) -> date | None:
    """La capture de référence d'un horizon : la dernière au plus tard à la borne.

    `day` : la capture qui précède D. Les autres : borne calendaire (D − 7 j,
    D − 1 mois, D − 1 an), comme la vue US ; jamais une capture d'après.
    """
    earlier = [x for x in sorted(dates) if x < d]
    if horizon == "day":
        return earlier[-1] if earlier else None
    bound = (d - timedelta(days=7) if horizon == "week"
             else minus_months(d, 1 if horizon == "month" else 12))
    eligible = [x for x in earlier if x <= bound]
    return eligible[-1] if eligible else None


def weighted_return(
    start: list[dict[str, Any]],
    end: dict[str, dict[str, Any]],
    *,
    start_date: date,
    end_date: date,
    splits: dict[str, list[date]] | None = None,
    currency: str = FR_CURRENCY,
    quote_currencies: tuple[str, ...] | None = None,
    currency_reason: str = "currency_not_eur",
) -> dict[str, Any]:
    """Rendement de cours pondéré par la capitalisation de DÉBUT de période.

    `start` : les sociétés retenues du groupe à la capture de départ (la
    composition est celle du début) ; `end` : les lignes retenues de la capture
    D, par symbole. Une société est écartée, et comptée, si elle manque à D,
    n'a pas de capitalisation ou de cours, change d'unité, n'est pas cotée en
    euros, ou porte une division annoncée dans la fenêtre. Moins de cinq
    sociétés : pas de valeur.
    """
    excluded: Counter[str] = Counter()
    num = den = 0.0
    used = 0
    for s in start:
        e = end.get(s["symbol"])
        if e is None:
            excluded["absent_at_end"] += 1
        elif s["market_cap"] is None:
            excluded["no_start_market_cap"] += 1
        elif not s["price"] or e["price"] is None:
            excluded["no_price"] += 1
        elif s["price_unit"] != e["price_unit"]:
            excluded["price_unit_changed"] += 1
        elif e["currency"] not in (quote_currencies or (currency,)):
            excluded[currency_reason] += 1
        elif any(start_date < x <= end_date for x in (splits or {}).get(s["symbol"], [])):
            excluded["split_in_window"] += 1
        else:
            num += s["market_cap"] * (e["price"] / s["price"] - 1.0)
            den += s["market_cap"]
            used += 1
    out: dict[str, Any] = {
        "ref_date": start_date.isoformat(),
        "companies_used": used,
        "excluded": dict(sorted(excluded.items())),
    }
    if used < MIN_COMPANIES or den <= 0:
        out.update(value=None, value_eur=None, unavailable_reason="sample_too_small")
    else:
        value = round(num / den, 6)
        out.update(value=value, value_eur=value, unavailable_reason=None)
    return out


def _top(members: list[dict[str, Any]]) -> tuple[dict[str, Any] | None, float | None]:
    capped = [m for m in members if m["market_cap"] is not None]
    total = sum(m["market_cap"] for m in capped)
    if not capped or total <= 0:
        return None, None
    top = max(capped, key=lambda m: (m["market_cap"], m["symbol"]))
    w = round(top["market_cap"] / total, 6)
    return {"symbol": top["symbol"], "name": top["name"], "weight": w,
            "market_cap_basis": market_cap_basis(top)}, total


def fx_rate_on(fx: dict[str, float] | None, day: date, max_age_days: int = 5
               ) -> tuple[date, float] | None:
    """Le dernier fixing publié au plus tard à `day`, s'il a moins de `max_age_days`."""
    best = None
    for iso, rate in (fx or {}).items():
        when = date.fromisoformat(iso)
        fresh = when <= day and (day - when).days <= max_age_days and rate and rate > 0
        if fresh and (best is None or when > best[0]):
            best = (when, float(rate))
    return best


def to_eur(res: dict[str, Any], fx: dict[str, float] | None, conv: dict[str, Any],
           start_date: date, end_date: date) -> dict[str, Any]:
    """La valeur en euros d'un rendement en devise locale, et les deux fixings.

    `fx` : `{date ISO: devise pour un euro}` (BCE). Valeur en euros =
    (1 + valeur) × taux de début / taux de fin − 1. Un fixing manquant :
    `value_eur` absente, avec sa raison, jamais la valeur locale recopiée.
    """
    res = dict(res)
    if res.get("value") is None:
        res.update(value_eur=None, value_eur_unavailable_reason=None, fx=None)
        return res
    if conv.get("unavailable_reason"):  # Tadawul : aucun fixing BCE du riyal
        res.update(value_eur=None, value_eur_unavailable_reason=conv["unavailable_reason"],
                   fx=None)
        return res
    a = fx_rate_on(fx, start_date, conv["max_age_days"])
    b = fx_rate_on(fx, end_date, conv["max_age_days"])
    if a is None or b is None:
        res.update(value_eur=None, value_eur_unavailable_reason="fx_unavailable", fx=None)
        return res
    res.update(
        value_eur=round((1.0 + res["value"]) * a[1] / b[1] - 1.0, 6),
        value_eur_unavailable_reason=None,
        fx={"source": conv["source"], "unit": f"{conv['currency']} pour 1 EUR",
            "start_date": a[0].isoformat(), "start_rate": a[1],
            "end_date": b[0].isoformat(), "end_rate": b[1]},
    )
    return res


def _group_row(
    members: list[dict[str, Any]],
    group_of: Any,
    group: str,
    *,
    d: date,
    dates: list[date],
    by_date: dict[date, list[dict[str, Any]]],
    splits: dict[str, list[date]],
    started: date,
    currency: str = FR_CURRENCY,
    market: str = "fr",
    fx: dict[str, float] | None = None,
) -> dict[str, Any]:
    c = COUNTRY[market]
    conv = c.get("fx")
    top, total = _top(members)
    n = len(members)
    end = {r["symbol"]: r for r in by_date[d] if r["excluded_reason"] is None}
    horizons: dict[str, Any] = {}
    for h in HORIZONS:
        ref = ref_capture(dates, d, h)
        if ref is None:
            horizons[h] = {
                "value": None, "value_eur": None, "ref_date": None,
                "companies_used": 0, "excluded": {},
                "unavailable_reason": "capture_too_recent",
                "unavailable_detail": f"capture commencée le {started.isoformat()}",
            }
        elif n < MIN_COMPANIES:
            horizons[h] = {
                "value": None, "value_eur": None, "ref_date": ref.isoformat(),
                "companies_used": 0, "excluded": {},
                "unavailable_reason": "sample_too_small", "unavailable_detail": None,
            }
        else:
            start = [r for r in by_date[ref]
                     if r["excluded_reason"] is None and group_of(r) == group]
            res = weighted_return(start, end, start_date=ref, end_date=d, splits=splits,
                                  currency=currency,
                                  quote_currencies=c.get("quote_currencies"),
                                  currency_reason=c.get("currency_reason", "currency_not_eur"))
            if conv is not None:
                res = to_eur(res, fx, conv, ref, d)
            res["unavailable_detail"] = None
            horizons[h] = res
        if conv is not None and "fx" not in horizons[h]:
            horizons[h].update(value_eur_unavailable_reason=None, fx=None)
    return {
        "method": "calcul",
        "companies_count": n,
        "market_cap_total": total,
        "market_cap_unit": currency,
        "top_company": top,
        "top_over_half": None if top is None else top["weight"] > TOP_OVER_HALF,
        "sample_too_small": n < MIN_COMPANIES,
        "currency": currency,
        "horizons": horizons,
    }


def _sector_of(r: dict[str, Any]) -> str:
    return r["sector_key"]


_INDUSTRY_UNKNOWN = "industry_unknown"


def _industry_of(r: dict[str, Any]) -> str:
    return r["industry"] or _INDUSTRY_UNKNOWN


def _attached_counts(retained: list[dict[str, Any]], market: str) -> dict[str, int]:
    """Les sociétés retenues hors domicile du pays, par motif de rattachement.

    Exception nommée d'abord ; sinon domicile absent = ISIN du pays
    (`attached_by_isin`) ; sinon domicile étranger = cotation d'origine
    (`attached_primary_listing`, Allemagne seulement)."""
    c = COUNTRY[market]
    other = [r for r in retained if r["domicile"] != c["domicile"]]
    named = sum(1 for r in other if r["isin"] in c["exceptions"])
    rest = [r for r in other if r["isin"] not in c["exceptions"]]
    crown = [r for r in rest
             if _is_crown({"country": r["domicile"], "isin": r["isin"]}, market)]
    by_isin = sum(1 for r in rest if not r["domicile"]) - sum(
        1 for r in crown if not r["domicile"])
    out = {ATTACHED_BY_ISIN: by_isin, "named_exception": named}
    if c.get("crown_dependencies"):
        out[ATTACHED_CROWN] = len(crown)
    if c.get("primary_listing_rule"):
        out[EXCLUDED_ATTACHED_PRIMARY] = len(rest) - by_isin - len(crown)
    return out


def _country_root(
    market: str, dates: list[date], d: date, rows_d: list[dict[str, Any]]
) -> dict[str, Any]:
    c = COUNTRY[market]
    retained = [r for r in rows_d if r["excluded_reason"] is None]
    present = {r["sector_key"] for r in retained}
    return {
        "market": market,
        "market_label": c["market_label"],
        "classification": c["classification"],
        "classification_note": c["classification_note"],
        "calendar_mic": c["calendar_mic"],
        "venue": c["venue"],
        "method": "calcul",
        "capture_started_on": dates[0].isoformat(),
        "captures_count": len(dates),
        "survivorship_note": None,
        "absent": [
            {"sector_key": k, "label": GICS_SECTORS[k],
             "reason": c["absent_reason"]}
            for k in GICS_SECTORS if k not in present
        ],
        "attachment": {
            "rule": c["attachment_rule"],
            "exceptions": [{"isin": k, "reason": v}
                           for k, v in c["exceptions"].items()],
            "as_of": d.isoformat(),
            "listed": len(rows_d),
            "retained": len(retained),
            "excluded": {k: sum(1 for r in rows_d if r["excluded_reason"] == k)
                         for k in c.get("exclusion_reasons") or EXCLUSION_REASONS},
            "retained_without_price": sum(1 for r in retained if r["price"] is None),
            "retained_without_market_cap": sum(
                1 for r in retained if r["market_cap"] is None),
            "market_cap_basis": dict(sorted(Counter(
                market_cap_basis(r) for r in retained).items())),
            "market_cap_basis_note": MARKET_CAP_BASIS_NOTE,
            "dual_listed_entities": [{"isin": k, "reason": v}
                                     for k, v in DUAL_LISTED_ENTITIES.items()],
            "attached": _attached_counts(retained, market),
            **({"primary_listing_refusals": [
                    {"isin": k, "reason": v}
                    for k, v in c["primary_listing_refusals"].items()]}
               if c.get("primary_listing_rule") else {}),
        },
    }


def _country_data(market: str, d: date) -> dict[str, Any]:
    c = COUNTRY[market]
    return {
        "as_of": d.isoformat(),
        "unit": "ratio (0,0185 = +1,85 %)",
        "basis": (
            "variation de cours entre deux captures, hors dividendes, pondérée par "
            "la capitalisation de début de période"
        ),
        "weighting": "capitalisation boursière de chaque société à la capture de référence",
        "composition": (
            "les sociétés retenues du groupe à la capture de référence ; une société "
            "absente à D, sans cours ou sans capitalisation est écartée et comptée "
            "(`excluded`)"
        ),
        "horizons_definition": {
            "day": "capture qui précède D",
            "week": "dernière capture au plus tard à D - 7 jours",
            "month": "dernière capture au plus tard à D - 1 mois calendaire",
            "year": "dernière capture au plus tard à D - 1 an calendaire",
        },
        "d_definition": (
            "séance de la dernière capture, prise une heure au moins après la "
            f"cloche du calendrier {c['calendar_mic']}"
        ),
        "currency": c["currency"],
        "currency_note": c["currency_note"],
        **({"price_unit_note": c["price_unit_note"],
            "fx_convention": dict(c["fx"])} if "fx" in c else {}),
        "min_companies": MIN_COMPANIES,
        "source": SCREENER_SOURCE,
        "source_note": (
            "écran de Yahoo Finance, API interne sans contrat : liste, cours et "
            "capitalisations capturés chaque séance par le job `sector_markets`"
        ),
    }


def build_country(
    market: str,
    dates: list[date],
    by_date: dict[date, list[dict[str, Any]]],
    splits: dict[str, list[date]] | None = None,
    fx: dict[str, float] | None = None,
) -> dict[str, Any]:
    """La réponse `market=fr|de|uk` : racine, puis un bloc `data` par secteur GICS.

    `dates` : toutes les séances capturées de la place ; `by_date` : les lignes
    de D (la dernière) et des captures de référence ; `fx` (Londres) : les
    fixings BCE `{date ISO: livres pour un euro}`. Aucun appel, aucune horloge.
    """
    currency = COUNTRY[market]["currency"]
    dates = sorted(dates)
    d = dates[-1]
    rows_d = by_date[d]
    retained = [r for r in rows_d if r["excluded_reason"] is None]
    sectors = []
    for key, label in GICS_SECTORS.items():
        members = [r for r in retained if r["sector_key"] == key]
        if not members:
            continue
        sectors.append({
            "sector_key": key,
            "sector_label": label,
            "gics_sector": label,
            "yahoo_sector_name": members[0]["yahoo_sector"],
            **_group_row(members, _sector_of, key, d=d, dates=dates, by_date=by_date,
                         splits=splits or {}, started=dates[0], currency=currency,
                         market=market, fx=fx),
        })
    return {"source": "database", **_country_root(market, dates, d, rows_d),
            "data": {**_country_data(market, d), "sectors": sectors}}


def build_fr(
    dates: list[date],
    by_date: dict[date, list[dict[str, Any]]],
    splits: dict[str, list[date]] | None = None,
) -> dict[str, Any]:
    """La réponse `market=fr` (étape 2, France)."""
    return build_country("fr", dates, by_date, splits)


def _iso_utc(value: datetime | None) -> str | None:
    """Heure de cotation en ISO UTC ; SQLite rend une heure sans fuseau, écrite en UTC."""
    if value is None:
        return None
    return (value if value.tzinfo else value.replace(tzinfo=UTC)).isoformat()


def build_country_detail(
    market: str,
    sector_key: str,
    dates: list[date],
    by_date: dict[date, list[dict[str, Any]]],
    splits: dict[str, list[date]] | None = None,
    fx: dict[str, float] | None = None,
    *,
    companies_offset: int = 0,
    companies_limit: int | None = None,
) -> dict[str, Any]:
    """Le détail d'un secteur : sa ligne, ses industries, puis ses sociétés.

    `companies_limit` (outil MCP) : une page de sociétés, dans l'ordre des
    capitalisations, et `companies_page` dit laquelle sur combien. Mesuré à
    Tokyo le 28/12 : l'industrie (975 sociétés) pèse 393 ko entière, plus que
    le plafond MCP ; les poids restent ceux du secteur entier. Sans limite, la
    réponse est celle d'avant, octet pour octet.
    """
    currency = COUNTRY[market]["currency"]
    full = build_country(market, dates, by_date, splits, fx)
    dates = sorted(dates)
    d = dates[-1]
    members = [r for r in by_date[d]
               if r["excluded_reason"] is None and r["sector_key"] == sector_key]
    row = next((s for s in full["data"]["sectors"] if s["sector_key"] == sector_key), None)
    _, total = _top(members)
    industries = []
    for name in sorted({_industry_of(r) for r in members}):
        sub = [r for r in members if _industry_of(r) == name]
        industries.append({
            "industry": None if name == _INDUSTRY_UNKNOWN else name,
            "industry_unavailable_reason": "industry_missing_in_universe"
            if name == _INDUSTRY_UNKNOWN else None,
            **_group_row(sub, _industry_of, name, d=d, dates=dates, by_date=by_date,
                         splits=splits or {}, started=dates[0], currency=currency,
                         market=market, fx=fx),
        })
    industries.sort(key=lambda x: (-(x["market_cap_total"] or 0.0), x["industry"] or ""))
    companies = [
        {
            "symbol": r["symbol"],
            "name": r["name"],
            "isin": r["isin"],
            "industry": r["industry"],
            "domicile": r["domicile"],
            "market_cap": r["market_cap"],
            "market_cap_unit": r["market_cap_unit"],
            "market_cap_basis": market_cap_basis(r),
            "weight": (round(r["market_cap"] / total, 6)
                       if r["market_cap"] is not None and total else None),
            "price": r["price"],
            "price_unit": r["price_unit"],
            "quote_time": _iso_utc(r["quote_time"]),
            "ticker_route": f"/api/v1/ticker/{r['symbol']}/profile",
        }
        for r in sorted(members, key=lambda r: (-(r["market_cap"] or -1.0), r["symbol"]))
    ]
    page: dict[str, Any] | None = None
    if companies_limit is not None:
        page = {"offset": companies_offset, "limit": companies_limit,
                "total": len(companies),
                "order": "capitalisation décroissante, puis symbole ; poids sur le secteur entier"}
        companies = companies[companies_offset:companies_offset + companies_limit]
        page["returned"] = len(companies)
    data = {
        **full["data"],
        "sector": row,
        "industry_source": "universe.industry (FinanceDatabase)",
        "industries": industries,
        "companies": companies,
        **({"companies_page": page} if page is not None else {}),
    }
    data.pop("sectors")
    return {**{k: v for k, v in full.items() if k != "data"}, "sector_key": sector_key,
            "data": data}


def build_fr_detail(
    sector_key: str,
    dates: list[date],
    by_date: dict[date, list[dict[str, Any]]],
    splits: dict[str, list[date]] | None = None,
) -> dict[str, Any]:
    """Le détail d'un secteur France (étape 2)."""
    return build_country_detail("fr", sector_key, dates, by_date, splits)


__all__ = [
    "AU_EXCLUSION_REASONS",
    "AU_FX",
    "AU_META",
    "BASIS_ENTITY_SHARES",
    "BASIS_SOURCE",
    "BASIS_SOURCE_ABOVE_LINE_SHARES",
    "BASIS_SOURCE_UNCHECKED",
    "COUNTRY",
    "CROWN_DEPENDENCIES",
    "DE_ATTACHMENT_EXCEPTIONS",
    "DE_META",
    "DUAL_LISTED_ENTITIES",
    "EUROPE_ABSENT",
    "EUROPE_PANEL",
    "EXCLUDED_GROUP_MARKET_CAP",
    "FR_ATTACHMENT_EXCEPTIONS",
    "FR_META",
    "FX_NOT_PUBLISHED",
    "GICS_SECTORS",
    "ICB_SUPERSECTORS",
    "JP_EXCLUSION_REASONS",
    "JP_FX",
    "JP_META",
    "MARKETS",
    "META",
    "SA_ATTACHMENT_EXCEPTIONS",
    "SA_EXCLUSION_REASONS",
    "SA_FX",
    "SA_META",
    "SEASONALITY_NOTE",
    "UK_EXCLUSION_REASONS",
    "UK_FX",
    "UK_META",
    "WORLD_ABSENT",
    "WORLD_PANEL",
    "YAHOO_SCREENER_SECTORS",
    "attachment_reason",
    "build",
    "build_country",
    "build_country_detail",
    "build_fr",
    "build_fr_detail",
    "capture_rows",
    "fx_rate_on",
    "is_iob",
    "issuer_key",
    "market_cap_basis",
    "panel",
    "read_row",
    "ref_capture",
    "root_fields",
    "row_for",
    "settled",
    "symbols",
    "to_eur",
    "weighted_return",
]
