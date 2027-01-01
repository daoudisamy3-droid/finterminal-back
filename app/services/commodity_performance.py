"""Les neuf matières premières par catégorie : séance, semaine, mois, un an.

Module PUR : il reçoit les séances Yahoo déjà lues ; la route
`/markets/commodities-performance` les lit. Le calcul des quatre horizons est
celui des secteurs (`sector_performance.performance`) : horizons CALENDAIRES,
`R` = dernière séance au plus tard à la borne, `null` NOMMÉ sans séance de
référence, bougie en cours écartée et dite.

Ce que cette vue EST, et ce qu'elle n'est pas :

- **la série est celle du détail** (`/markets/commodities/{symbol}`) : le
  contrat le plus proche de Yahoo (`GC=F`…), changements d'échéance sans
  raccord. Chaque ligne porte la base du détail (`commodity_detail.SERVED`),
  y compris la mesure du gaz (20 des 35 sauts au-delà de 15 % sont des
  changements de contrat). Ce n'est PAS le contrat coté des cartes de
  `/markets/commodities` (`closes_basis: listed_contract`) : les deux vues ne
  se comparent pas chiffre à chiffre, et `basis` le dit ;
- **lue en `2y`** : le `1y` de Yahoo s'arrête avant la borne d'un an (mesuré
  en F12-0 sur les secteurs) ;
- **aucun chiffre de catégorie** : aucune pondération publiée ne fait d'« or +
  argent + platine » un indice. Une moyenne serait un indice inventé ; la
  catégorie n'est qu'un regroupement de lignes.

Aucun classement, aucune couleur, aucun mot de jugement : des nombres datés.
"""

from __future__ import annotations

from typing import Any

from app.services.commodity_detail import PANEL, SERVED
from app.services.sector_performance import HORIZONS, clean_rows, performance

__all__ = ["CATEGORIES", "HISTORY_PERIOD", "KEYS", "build"]

#: C2 de F12-0 : `1y` s'arrête deux jours avant la borne d'un an.
HISTORY_PERIOD = "2y"

#: Les clés des cartes de `/markets/commodities` (`YAHOO_COMMODITIES`), pour
#: que le front rattache chaque ligne à sa carte sans deviner.
KEYS: dict[str, str] = {
    "GC=F": "GOLD", "SI=F": "SILVER", "PL=F": "PLATINUM",
    "CL=F": "WTI", "BZ=F": "BRENT", "NG=F": "NATGAS",
    "HG=F": "COPPER", "ZW=F": "WHEAT", "ZC=F": "CORN",
}

#: Regroupement d'affichage, celui de l'onglet (`COMMODITY_CATEGORIES` du
#: front). Épinglé par test : les neuf, chacun une fois.
CATEGORIES: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("precious", "Métaux précieux", ("GC=F", "SI=F", "PL=F")),
    ("energy", "Énergie", ("CL=F", "BZ=F", "NG=F")),
    ("industrial", "Métaux industriels", ("HG=F",)),
    ("agriculture", "Agriculture", ("ZW=F", "ZC=F")),
)

CATEGORY_NOTE = (
    "regroupement d'affichage, sans chiffre propre : aucune pondération publiée "
    "n'en fait un indice"
)


def _line(symbol: str, series: dict[str, Any] | None) -> dict[str, Any]:
    base = {
        "symbol": symbol,
        "key": KEYS[symbol],
        "name": PANEL[symbol]["name"],
        "contract": SERVED[symbol]["contract"],
        "basis": SERVED[symbol]["basis"],
    }
    series = series or {}
    reason = series.get("unavailable_reason")
    if reason or not series.get("rows"):
        return {**base, "served": False, "unavailable_reason": reason or "empty_series"}
    rows, dropped = clean_rows(series["rows"])
    if not rows:
        return {**base, "served": False, "unavailable_reason": "empty_series"}
    perf = performance(rows, series.get("partial_last"))
    return {
        **base,
        "served": True,
        "unavailable_reason": None,
        "first_session": rows[0][0].isoformat(),
        "dropped_rows": dropped,
        **perf,
    }


def build(series: dict[str, dict[str, Any] | None]) -> dict[str, Any]:
    """Les quatre catégories, leurs lignes dans l'ordre fixé, et le compte servi."""
    categories = []
    served = 0
    for key, label, symbols in CATEGORIES:
        lines = [_line(s, series.get(s)) for s in symbols]
        served += sum(1 for line in lines if line["served"])
        categories.append({"key": key, "label": label, "members": lines})
    return {
        "horizons": list(HORIZONS),
        "value_unit": "ratio",
        "horizon_rule": (
            "séance = clôture précédente ; semaine, mois, un an = dernière séance au "
            "plus tard à D − 7 jours, D − 1 mois, D − 1 an"
        ),
        "category_note": CATEGORY_NOTE,
        "served": served,
        "total": len(KEYS),
        "categories": categories,
    }
