"""Une matière première en détail : le contrat le plus proche, et la référence mensuelle (R89-3b, R89-3d).

Mesures : `docs/phase0/detail-matiere.md` (R89-3) et
`docs/phase0/echeances-seances-sans-echange.md` (R89-3c). Module PUR : il
reçoit les séances Yahoo et le classeur de la Banque mondiale déjà lus, la
route `/markets/commodities/{symbol}` les lit.

Le calcul quotidien est celui de `app/services/market_detail.py`, partagé avec
les secteurs, les indices et les devises. Ce module ne porte que ce qui
DIFFÈRE, et chaque différence est une mesure de R89-3 ou de R89-3c.

## 1. Les neuf servis, et ce que R89-3 avait vu nommé à côté

R89-3 avait refusé cinq contrats (WTI, gaz, or, argent, platine). R89-3c a lu
les règlements CME et appliqué une règle fixée AVANT lecture : **les cinq
refus tombent**, et ce qui les fondait est servi nommé, jamais coupé :

- `round_trips` : chaque aller-retour au-delà de 15 % (la séance suivante en
  efface au moins 80 %), avec sa date et ses deux variations, calculé sur la
  série servie. Qualifié « fin d'échéance » **seulement** pour le WTI le
  2008-09-22 et le gaz le 2022-01-27, que E1 a placés LE jour de la fin de
  cotation (règles 200102.F et 220102.F citées). Les trois autres (gaz
  2018-11-14 et 2022-02-02, platine 2000-04-25) sont nommés sans
  qualification ; E4 a mesuré qu'aucun ne fixe la pire baisse ni un mois
  extrême.
- `non_positive_closes` : la clôture négative du WTI le 2020-04-20, que le
  moteur écarte (`dropped_rows`) — la pire baisse se calcule sans elle.
- `no_trade_sessions` (or, argent, platine) : la part de barres plates par
  année. S1 et S2 ont mesuré des cours de compensation NEUFS (0,6 à 1,9 %
  seulement répètent la veille) qui suivent le fonds adossé au métal : une
  information, pas un refus.
- les mois sans séance du platine (2002 à 2007) : `missing_months` du moteur.

## 2. La base nomme le prix

« Contrat à terme le plus proche, changements d'échéance sans raccord » pour
les neuf : un rendement long sur cette série n'est ni celui du comptant, ni
celui d'un placement qui roule ses contrats. Pour le blé et le maïs, C4 a
mesuré la série Yahoo **sous** la référence à l'export de 9,23 % et 11,49 % en
médiane (92,4 % et 100 % des mois) : la base dit « Chicago », jamais « le prix
du blé ». Pour le gaz, E2 a mesuré que 20 des 35 sauts au-delà de 15 % sont des
changements de contrat : sa base le chiffre.

## 3. La référence de la Banque mondiale : un niveau, rien d'autre

Le Pink Sheet publie une MOYENNE mensuelle. C5 a mesuré que la moyenne lisse
les rendements (ratio des écarts-types 0,786 à 0,883 retrouvé sur Yahoo
lui-même) : elle ne sert donc ni rendement, ni rendement glissant, ni baisse.
Elle est servie pour les neuf, dans un bloc séparé
`reference_monthly_level`, avec son unité et son millésime, et **jamais
raccordée** à la série quotidienne (le dépôt a déjà refusé le raccord à FRED).

Aucun classement, aucun mot de jugement : des nombres datés.
"""

from __future__ import annotations

from typing import Any

from app.services.market_detail import HISTORY_PERIOD, MONTH_DEFINITION, compute, series
from app.services.sector_performance import clean_rows

__all__ = [
    "BASIS_CHICAGO", "BASIS_GAS", "BASIS_NEAREST", "EXPIRY", "HISTORY_PERIOD", "PANEL",
    "RELATED", "SEASONALITY_NOTE", "SERVED", "UNQUALIFIED", "build", "no_trade_sessions",
    "normalise", "reference_block", "round_trips",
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

#: E2 de R89-3c : sur le gaz, les changements de contrat pèsent six fois leur part.
BASIS_GAS = (
    BASIS_NEAREST + ". Mesuré le 2026-12-29 : 20 des 35 sauts au-delà de 15 % "
    "(57,1 %) tombent le jour d'une fin de cotation ou à la séance de changement "
    "de contrat, qui ne font que 9,5 % des séances — l'écart entre le contrat qui "
    "expire et le suivant, enregistré comme une variation de prix"
)

#: Les neuf, et le contrat nommé. R89-3 servait les quatre premiers ; R89-3c a
#: rouvert les cinq autres par la règle fixée avant lecture.
SERVED: dict[str, dict[str, str]] = {
    "BZ=F": {"contract": "Brent, ICE", "basis": BASIS_NEAREST},
    "HG=F": {"contract": "cuivre, COMEX", "basis": BASIS_NEAREST},
    "ZW=F": {"contract": "blé tendre rouge d'hiver, CBOT (Chicago)", "basis": BASIS_CHICAGO},
    "ZC=F": {"contract": "maïs, CBOT (Chicago)", "basis": BASIS_CHICAGO},
    "CL=F": {"contract": "pétrole brut léger WTI, NYMEX", "basis": BASIS_NEAREST},
    "NG=F": {"contract": "gaz naturel Henry Hub, NYMEX", "basis": BASIS_GAS},
    "GC=F": {"contract": "or, COMEX", "basis": BASIS_NEAREST},
    "SI=F": {"contract": "argent, COMEX", "basis": BASIS_NEAREST},
    "PL=F": {"contract": "platine, NYMEX", "basis": BASIS_NEAREST},
}

#: Seuils de R89-3 (`scripts/measure_detail_matiere.py`), inchangés par R89-3c.
JUMP_PCT = 15.0
ROUND_TRIP_SHARE = 0.80
CME_SOURCE = "docs/sources/cme-fin-de-cotation-2026-12-29.md"
MEASURED_IN = "docs/phase0/echeances-seances-sans-echange.md"

ROUND_TRIP_DEFINITION = (
    "séance dont la clôture s'écarte de plus de 15 % de la précédente, et dont la "
    "séance suivante efface au moins 80 % de l'écart ; servie telle quelle, "
    "jamais coupée, et qualifiée seulement quand un règlement publié la place"
)

#: E1 : les deux allers-retours tombés LE jour de la fin de cotation du contrat
#: qui expire, d'après le règlement en vigueur appliqué au passé (hypothèse dite).
#: Un couple (contrat, date), jamais une date seule. Épinglé au gel par test.
EXPIRY: dict[tuple[str, str], dict[str, str]] = {
    ("CL=F", "2008-09-22"): {
        "qualification": "fin d'échéance",
        "rule": "CME, chapitre 200 (WTI), règle 200102.F : dernier jour de cotation du contrat d'octobre 2008",
        "source": CME_SOURCE,
        "measured_in": MEASURED_IN,
        "assumption": "règlement en vigueur en 2026, appliqué à 2008",
    },
    ("NG=F", "2022-01-27"): {
        "qualification": "fin d'échéance",
        "rule": "CME, chapitre 220 (Henry Hub), règle 220102.F : dernier jour de cotation du contrat de février 2022",
        "source": CME_SOURCE,
        "measured_in": MEASURED_IN,
        "assumption": "règlement en vigueur en 2026, appliqué à 2022",
    },
}

#: E1 et E4 : les trois que le calendrier n'explique pas, nommés sans
#: qualification ; aucun ne fixe la pire baisse ni un mois extrême.
UNQUALIFIED: dict[tuple[str, str], str] = {
    ("NG=F", "2018-11-14"): (
        "non qualifié : fin de cotation la plus proche le 2018-11-28, neuf séances "
        "après ; mesuré le 2026-12-29, la pire baisse et les mois extrêmes sont "
        "les mêmes sans cette séance"
    ),
    ("NG=F", "2022-02-02"): (
        "non qualifié : fin de cotation la plus proche le 2022-01-27, quatre "
        "séances avant ; mesuré le 2026-12-29, la pire baisse et les mois extrêmes "
        "sont les mêmes sans cette séance"
    ),
    ("PL=F", "2000-04-25"): (
        "non qualifié : la règle d'aujourd'hui place la fin de cotation le "
        "2000-04-26, une séance après, et aucun règlement de 2000 n'est lu ; "
        "mesuré le 2026-12-29, la pire baisse et les mois extrêmes sont les mêmes "
        "sans cette séance"
    ),
}

NON_POSITIVE_RULE = (
    "clôture nulle ou négative, servie nommée : le moteur l'écarte (comptée dans "
    "dropped_rows), donc rendements et pire baisse se calculent sans elle"
)

NO_TRADE_DEFINITION = (
    "barre plate : ouverture, plus haut, plus bas et clôture égaux, une séance où "
    "le contrat suivi n'a pas échangé mais où la bourse publie un cours de "
    "compensation ; part servie par année civile, comme une information et pas un "
    "refus : chaque séance reste dans les calculs"
)

#: S1 et S2 de R89-3c, mesurés le 2026-12-29 sur les trois métaux seulement :
#: hors d'eux, la part de barres plates n'a pas de lecture mesurée.
NO_TRADE_MEASURED: dict[str, str] = {
    "GC=F": (
        "mesuré le 2026-12-29 : 14 des 751 barres plates (1,9 %) répètent la "
        "clôture de la veille ; corrélation au fonds GLD de 0,8209 sur les barres "
        "plates contre 0,8910 sur les séances échangées (depuis 2004-11-18)"
    ),
    "SI=F": (
        "mesuré le 2026-12-29 : 10 des 1 683 barres plates (0,6 %) répètent la "
        "clôture de la veille ; corrélation au fonds SLV de 0,9079 sur les barres "
        "plates contre 0,8961 sur les séances échangées (depuis 2006-04-28)"
    ),
    "PL=F": (
        "mesuré le 2026-12-29 : 17 des 3 070 barres plates (0,6 %) répètent la "
        "clôture de la veille ; corrélation au fonds PPLT de 0,9155 sur les barres "
        "plates contre 0,9167 sur les séances échangées (depuis 2010-01-08)"
    ),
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


def _complete(bars: list[dict[str, Any]], partial_last: str | None) -> list[dict[str, Any]]:
    """Les séances que le moteur garde : la séance en cours écartée, comme dans `compute`."""
    if bars and partial_last and str(bars[-1].get("Date", bars[-1].get("date")))[:10] == partial_last:
        return bars[:-1]
    return bars


def round_trips(symbol: str, bars: list[dict[str, Any]]) -> dict[str, Any]:
    """Chaque aller-retour de la série servie, avec la règle de R89-3 telle quelle.

    Calculé sur les clôtures positives, celles que le moteur garde : une
    variation depuis un prix négatif n'a pas de sens.
    """
    rows, _ = clean_rows(bars)
    events = []
    for k in range(1, len(rows) - 1):
        (_, prev), (day, close), (_, nxt) = rows[k - 1], rows[k], rows[k + 1]
        move = close / prev - 1
        if abs(move) * 100 <= JUMP_PCT or (close - nxt) / (close - prev) < ROUND_TRIP_SHARE:
            continue
        key = (symbol, day.isoformat())
        events.append({
            "date": day.isoformat(),
            "move_pct": round(move * 100, 2),
            "next_move_pct": round((nxt / close - 1) * 100, 2),
            "expiry": EXPIRY.get(key),
            "note": UNQUALIFIED.get(key),
        })
    return {
        "threshold_pct": JUMP_PCT,
        "erased_share_min": ROUND_TRIP_SHARE,
        "definition": ROUND_TRIP_DEFINITION,
        "events": events,
    }


def non_positive_closes(bars: list[dict[str, Any]]) -> dict[str, Any]:
    sessions = []
    for b in bars:
        close = b.get("Close", b.get("close"))
        if isinstance(close, (int, float)) and close == close and close <= 0:
            sessions.append({"date": str(b.get("Date", b.get("date")))[:10], "close": round(float(close), 4)})
    return {"rule": NON_POSITIVE_RULE, "sessions": sessions}


def no_trade_sessions(symbol: str, bars: list[dict[str, Any]]) -> dict[str, Any] | None:
    """La part de barres plates par année (S1, S2 de R89-3c), métaux seulement.

    Sans ouverture ni extrêmes dans les séances, le bloc dit `ohlc_missing` :
    compter zéro barre plate serait fabriquer une mesure.
    """
    if symbol not in NO_TRADE_MEASURED:
        return None
    years: dict[int, list[int]] = {}
    for b in bars:
        try:
            o, h, lo, c = (float(b[k]) for k in ("Open", "High", "Low", "Close"))
            year = int(str(b["Date"])[:4])
        except (KeyError, TypeError, ValueError):
            continue
        if not (o > 0 and c > 0):  # NaN compris : écartée comme par le moteur
            continue
        row = years.setdefault(year, [0, 0])
        row[0] += h == lo and o == c
        row[1] += 1
    return {
        "definition": NO_TRADE_DEFINITION,
        "measured": NO_TRADE_MEASURED[symbol],
        "measured_in": MEASURED_IN,
        "by_year": [
            {"year": y, "flat": f, "sessions": n, "share_pct": round(f / n * 100, 2)}
            for y, (f, n) in sorted(years.items())
        ],
        "unavailable_reason": None if years else "ohlc_missing",
    }


def build(
    symbol: str,
    bars: list[dict[str, Any]] | None,
    partial_last: str | None,
    reference: dict[str, Any],
    detail_unavailable_reason: str | None = None,
) -> dict[str, Any]:
    """Le bloc `data` de la route.

    Un contrat dont Yahoo se tait porte `detail_unavailable_reason` (la raison
    de la lecture) et la référence mensuelle, qui ne dépend pas de Yahoo.
    """
    head = {"symbol": symbol, "name": PANEL[symbol]["name"]}
    c = compute(symbol, bars, partial_last, SEASONALITY_NOTE) if bars else None
    if c is None:
        return {
            **head,
            "detail_unavailable_reason": detail_unavailable_reason or "empty_series",
            "reference_monthly_level": reference,
            "related": RELATED,
        }
    complete = _complete(bars, partial_last)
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
        "round_trips": round_trips(symbol, complete),
        "non_positive_closes": non_positive_closes(complete),
        "no_trade_sessions": no_trade_sessions(symbol, complete),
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
