"""Une matière première en détail : le contrat le plus proche, et la référence mensuelle (R89-3b).

Mesures : `docs/phase0/detail-matiere.md` (R89-3). Module PUR : il reçoit les
séances Yahoo et le classeur de la Banque mondiale déjà lus, la route
`/markets/commodities/{symbol}` les lit.

Le calcul quotidien est celui de `app/services/market_detail.py`, partagé avec
les secteurs, les indices et les devises. Ce module ne porte que ce qui
DIFFÈRE, et chaque différence est une mesure de R89-3.

## 1. Quatre vues sur neuf, et cinq refus nommés

La règle de R89-3 a été fixée avant lecture : Yahoo sert la vue d'un symbole
si sa base est stable (C0), s'il n'a aucun aller-retour au-delà de 15 % (C3),
si sa « clôture » en est une (C6) et si la réponse tient sous le plafond (C8).
**Brent, cuivre, blé, maïs passent.** Les cinq autres ne sont pas servis en
silence : la réponse dit pourquoi, avec les dates mesurées.

- WTI et gaz naturel : allers-retours (WTI le 2008-09-22, gaz les 2018-11-14,
  2022-01-27 et 2022-02-02), plus une clôture négative du WTI le 2020-04-20.
  Deux de ces dates ressemblent à des fins d'échéance, rapprochées de mémoire
  et pas d'un calendrier lu : la raison servie est donc `round_trips`, qui
  constate, et non « fin d'échéance », qui expliquerait. R89-3c les relira.
- Or, argent, platine : séances sans échange (barre plate, souvent à volume
  nul), jusqu'à 77,6 % des séances d'une année sur le platine.

## 2. La base nomme le prix

« Contrat à terme le plus proche, changements d'échéance sans raccord » pour
les quatre : un rendement long sur cette série n'est ni celui du comptant, ni
celui d'un placement qui roule ses contrats. Pour le blé et le maïs, C4 a
mesuré la série Yahoo **sous** la référence à l'export de 9,23 % et 11,49 % en
médiane (92,4 % et 100 % des mois) : la base dit « Chicago », jamais « le prix
du blé ».

## 3. La référence de la Banque mondiale : un niveau, rien d'autre

Le Pink Sheet publie une MOYENNE mensuelle. C5 a mesuré que la moyenne lisse
les rendements (ratio des écarts-types 0,786 à 0,883 retrouvé sur Yahoo
lui-même) : elle ne sert donc ni rendement, ni rendement glissant, ni baisse.
Elle est servie pour les neuf, y compris les cinq refusés, dans un bloc séparé
`reference_monthly_level`, avec son unité et son millésime, et **jamais
raccordée** à la série quotidienne (le dépôt a déjà refusé le raccord à FRED).

Aucun classement, aucun mot de jugement : des nombres datés.
"""

from __future__ import annotations

from typing import Any

from app.services.market_detail import HISTORY_PERIOD, MONTH_DEFINITION, compute, series

__all__ = [
    "BASIS_CHICAGO", "BASIS_NEAREST", "HISTORY_PERIOD", "PANEL", "REFUSED",
    "RELATED", "SEASONALITY_NOTE", "SERVED", "build", "normalise", "reference_block",
]

PINK_SOURCE = "world_bank"

#: Les neuf contrats de `YAHOO_COMMODITIES`, aucun écarté d'avance, chacun avec
#: la série du Pink Sheet appariée AVANT lecture par R89-3. Épinglé par test.
PANEL: dict[str, dict[str, str]] = {
    "GC=F": {"name": "Or", "pink_key": "gold"},
    "SI=F": {"name": "Argent", "pink_key": "silver"},
    "CL=F": {"name": "Pétrole WTI", "pink_key": "crude_oil_wti"},
    "BZ=F": {"name": "Pétrole Brent", "pink_key": "crude_oil_brent"},
    "NG=F": {"name": "Gaz naturel (États-Unis)", "pink_key": "natural_gas_us"},
    "HG=F": {"name": "Cuivre", "pink_key": "copper"},
    "ZW=F": {"name": "Blé", "pink_key": "wheat_us_srw"},
    "ZC=F": {"name": "Maïs", "pink_key": "maize"},
    "PL=F": {"name": "Platine", "pink_key": "platinum"},
}

BASIS_NEAREST = (
    "contrat à terme le plus proche, changements d'échéance sans raccord : ni le "
    "prix comptant, ni le rendement d'un placement qui roule ses contrats"
)
BASIS_CHICAGO = (
    "contrat à terme de Chicago le plus proche, changements d'échéance sans "
    "raccord : ni le prix à l'export, ni le prix comptant, ni le rendement d'un "
    "placement qui roule ses contrats"
)

#: Les quatre que R89-3 sert (C0, C3, C6 et C8 tenus), et le contrat nommé.
SERVED: dict[str, dict[str, str]] = {
    "BZ=F": {"contract": "Brent, ICE", "basis": BASIS_NEAREST},
    "HG=F": {"contract": "cuivre, COMEX", "basis": BASIS_NEAREST},
    "ZW=F": {"contract": "blé tendre rouge d'hiver, CBOT (Chicago)", "basis": BASIS_CHICAGO},
    "ZC=F": {"contract": "maïs, CBOT (Chicago)", "basis": BASIS_CHICAGO},
}

#: Les cinq refusés, avec ce que R89-3 a mesuré le 2026-12-29. Des faits datés,
#: pas une explication : la cause des allers-retours reste à lire (R89-3c).
REFUSED: dict[str, dict[str, Any]] = {
    "CL=F": {
        "reasons": ["round_trips", "non_positive_close"],
        "detail": (
            "Mesuré le 2026-12-29 : un aller-retour au-delà de 15 % le 2008-09-22 "
            "(+15,66 % puis −11,83 % la séance suivante), et une clôture négative "
            "le 2020-04-20 (−37,63 $)."
        ),
    },
    "NG=F": {
        "reasons": ["round_trips"],
        "detail": (
            "Mesuré le 2026-12-29 : trois allers-retours au-delà de 15 %, les "
            "2018-11-14, 2022-01-27 (+46,48 % puis −25,95 %) et 2022-02-02."
        ),
    },
    "GC=F": {
        "reasons": ["no_trade_sessions"],
        "detail": (
            "Mesuré le 2026-12-29 : jusqu'à 25,2 % des séances d'une année (2018) "
            "ont une clôture collée à l'ouverture, surtout des barres plates "
            "(ouverture, plus haut, plus bas et clôture égaux) : des séances où le "
            "contrat suivi n'a pas échangé."
        ),
    },
    "SI=F": {
        "reasons": ["no_trade_sessions"],
        "detail": (
            "Mesuré le 2026-12-29 : jusqu'à 36,0 % des séances d'une année (2018) "
            "ont une clôture collée à l'ouverture, surtout des barres plates : des "
            "séances où le contrat suivi n'a pas échangé."
        ),
    },
    "PL=F": {
        "reasons": ["round_trips", "no_trade_sessions", "missing_months"],
        "detail": (
            "Mesuré le 2026-12-29 : un aller-retour le 2000-04-25 (+37,10 % puis "
            "−43,47 %), jusqu'à 77,6 % des séances d'une année (2023) à clôture "
            "collée à l'ouverture, et au moins huit mois sans aucune séance entre "
            "2002 et 2007."
        ),
    },
}

SEASONALITY_NOTE = (
    "Moyennes passées, mois par mois du calendrier. Mesuré le 2026-12-29 sur les "
    "neuf contrats (fins de mois), au seuil de 5 % : deux s'écartent du hasard, le "
    "gaz naturel et le maïs ; le blé, attendu lui aussi, non. Les neuf essais ne "
    "sont pas indépendants (deux pétroles). Ils ne disent rien du prochain mois."
)

REFERENCE_DEFINITION = (
    "moyenne mensuelle publiée par la Banque mondiale (Pink Sheet) : un niveau, "
    "ni rendement ni baisse — une moyenne lisse les variations — et jamais "
    "raccordée à la série quotidienne ci-dessus"
)

#: C4 : la référence à l'export est un AUTRE prix que le contrat de Chicago.
REFERENCE_GAP: dict[str, str] = {
    "ZW=F": (
        "prix à l'export (golfe du Mexique) : mesuré le 2026-12-29, le contrat de "
        "Chicago est en dessous de 9,23 % en médiane, 92,4 % des mois"
    ),
    "ZC=F": (
        "prix à l'export (golfe du Mexique) : mesuré le 2026-12-29, le contrat de "
        "Chicago est en dessous de 11,49 % en médiane, tous les mois"
    ),
}

#: Les noms de `YAHOO_COMMODITIES`, acceptés en plus des symboles.
_ALIASES = {
    "GOLD": "GC=F", "SILVER": "SI=F", "WTI": "CL=F", "BRENT": "BZ=F",
    "NATGAS": "NG=F", "COPPER": "HG=F", "WHEAT": "ZW=F", "CORN": "ZC=F",
    "PLATINUM": "PL=F",
}

RELATED = {
    "recent_quotes": "/api/v1/markets/commodities",
    "reference_series": "/api/v1/macro/commodities/pink-sheet/series",
}


def normalise(symbol: str) -> str | None:
    """`BZ=F`, `bz` ou `BRENT` → `BZ=F` ; hors des neuf → `None`."""
    s = symbol.strip().upper()
    if s in _ALIASES:
        return _ALIASES[s]
    s = s if s.endswith("=F") else f"{s}=F"
    return s if s in PANEL else None


def reference_block(
    symbol: str, parsed: dict[str, Any] | None, reason: str | None = None
) -> dict[str, Any]:
    """Le niveau mensuel du Pink Sheet apparié, ou la raison de son absence.

    Toute la profondeur (depuis 1960 pour sept des neuf) : 803 points au plus,
    environ 16 Ko — la réponse reste sous le plafond de R89-3 avec la vue
    quotidienne (54 891 octets au plus lourd).
    """
    key = PANEL[symbol]["pink_key"]
    block: dict[str, Any] = {"key": key, "definition": REFERENCE_DEFINITION}
    if symbol in REFERENCE_GAP:
        block["price"] = REFERENCE_GAP[symbol]
    s = (parsed or {}).get("series", {}).get(key)
    if s is None:
        return {
            **block,
            **series([], "monthly", None, PINK_SOURCE),
            "unavailable_reason": reason or ("series_missing" if parsed else "world_bank_unreachable"),
        }
    points = [[p["period"][:4] + "-" + p["period"][5:7], p["value"]] for p in s["points"]]
    return {
        **block,
        "label": s["label"],
        "vintage": parsed.get("updated_on"),
        "source_url": parsed.get("source_url"),
        **series(points, "monthly", s["unit"], PINK_SOURCE),
        "unavailable_reason": None,
    }


def build(
    symbol: str,
    bars: list[dict[str, Any]] | None,
    partial_last: str | None,
    reference: dict[str, Any],
    detail_unavailable_reason: str | None = None,
) -> dict[str, Any]:
    """Le bloc `data` de la route.

    Un symbole refusé ne lit pas Yahoo : `bars` est `None`, la réponse porte
    ses raisons et la référence mensuelle. Un symbole servi dont Yahoo se tait
    porte `detail_unavailable_reason` (la raison de la lecture) et la référence.
    """
    head = {"symbol": symbol, "name": PANEL[symbol]["name"]}
    if symbol in REFUSED:
        return {
            **head,
            "detail_unavailable_reason": "refused_by_measure",
            "refusal": {**REFUSED[symbol], "measured_in": "docs/phase0/detail-matiere.md"},
            "reference_monthly_level": reference,
            "related": RELATED,
        }
    c = compute(symbol, bars, partial_last, SEASONALITY_NOTE) if bars else None
    if c is None:
        return {
            **head,
            "detail_unavailable_reason": detail_unavailable_reason or "empty_series",
            "reference_monthly_level": reference,
            "related": RELATED,
        }
    return {
        **head,
        "contract": SERVED[symbol]["contract"],
        "detail_unavailable_reason": None,
        "first_session": c["first_session"],
        "as_of": c["as_of"],
        "sessions": c["sessions"],
        "excluded_partial": c["excluded_partial"],
        "dropped_rows": c["dropped_rows"],
        "basis": SERVED[symbol]["basis"],
        "month_definition": MONTH_DEFINITION,
        "level": c["level"],
        "monthly_returns": c["monthly_returns"],
        "running_month": c["running_month"],
        "rolling_returns": c["rolling_returns"],
        "drawdown": c["drawdown"],
        "seasonality": c["seasonality"],
        "distribution": c["distribution"],
        "reference_monthly_level": reference,
        "related": RELATED,
    }
