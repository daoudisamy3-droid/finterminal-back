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

from datetime import date, datetime
from typing import Any

from app.services.sector_performance import (
    BASIS,
    HISTORY_PERIOD,
    HORIZONS,
    clean_rows,
    performance,
    settled_evening,
)

#: Marchés servis. `us` est la vue d'origine, servie par `sector_performance`.
MARKETS: tuple[str, ...] = ("us", "world", "europe")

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
    """La séance du jour sur la place du marché, close depuis une heure (D146)."""
    m = META[market]
    return settled_evening(now, mic=m["calendar_mic"], tz=m["timezone"])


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

__all__ = [
    "EUROPE_ABSENT", "EUROPE_PANEL", "GICS_SECTORS", "ICB_SUPERSECTORS", "MARKETS",
    "META", "SEASONALITY_NOTE", "WORLD_ABSENT", "WORLD_PANEL", "build", "panel",
    "root_fields", "row_for", "settled", "symbols",
]
