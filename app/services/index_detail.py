"""Un indice de cours en détail, depuis sa première séance (R89-1c).

Mesures : `docs/phase0/detail-indice.md` (R89-1) et
`docs/phase0/r89-1b-decoupage-detail-indice.md` (R89-1b). Module PUR : il reçoit
les séances déjà lues, la route `/markets/indices/{symbol}` les lit.

Le calcul est celui de `app/services/market_detail.py`, partagé avec la vue
détaillée d'un secteur. Ce module ne porte que ce qui DIFFÈRE, et les trois
différences sont des décisions, pas des réglages.

## 1. La base : un indice de cours n'a pas ses dividendes

**C'est le piège que R89-1 a repéré avant d'écrire une ligne de route.** Le
gabarit de R79 écrit « rendement, distributions réinvesties » dès que la clôture
est ajustée. Sur un indice de cours, cette phrase serait **fausse** : `^GSPC` ne
réinvestit rien, son total return est une autre série (`^SP500TR`).

C0 l'a vérifié plutôt que supposé, en comparant `auto_adjust=True` et
`auto_adjust=False` séance par séance : **24 850 séances comparées, 0 écart, pire
écart 0,0** sur `^GSPC`. Ajusté et non ajusté coïncident parce qu'il n'y a rien à
ajuster. La base est donc servie **sans condition** et sans
`basis_unavailable_reason` : il n'existe pas d'état dégradé à nommer, là où un
ETF servi sur sa clôture brute en a un.

## 2. La saisonnalité : six sur douze, et le nombre est servi tel quel

R79 sert « un ETF sur onze s'écarte du hasard, ce que onze essais produisent
souvent ». Hériter de cette phrase pour les indices aurait nommé une population
jamais testée. C4 a mesuré : **six indices sur douze** sous 5 % (`^GSPC`, `^DJI`,
`^FCHI`, `^GDAXI`, `^FTSE`, `^AXJO`). Le protocole disait d'avance que « la note
servira ce nombre, et non la phrase "ne se distinguent pas du hasard" » — elle le
sert, avec la réserve qui compte : **ces douze essais ne sont pas indépendants**,
les indices bougeant ensemble, donc six sur douze ne vaut pas six preuves.

## 3. Le panel : douze, et `^VIX` écarté SANS mesure

`^VIX` est le treizième de `YAHOO_INDICES` et il est écarté d'avance : c'est une
volatilité implicite, pas le prix d'un panier — un « rendement mensuel » ou une
« baisse depuis le plus haut » n'y ont aucun sens. Le panel est écrit ici en
clair plutôt que dérivé, et **un test l'épingle à `YAHOO_INDICES` moins `^VIX`** :
un indice ajouté au snapshot fera donc échouer ce test au lieu d'entrer en
silence dans cette vue, qui demande une Phase 0 par famille.

Aucun classement, aucun mot de jugement : des nombres datés.
"""

from __future__ import annotations

from typing import Any

from app.config_portfolio import INDEX_DISPLAY_NAMES
from app.services.market_detail import HISTORY_PERIOD, MONTH_DEFINITION, compute

__all__ = ["BASIS", "HISTORY_PERIOD", "PANEL", "SEASONALITY_NOTE", "build"]

#: Les douze indices de COURS. `^VIX`, treizième de `YAHOO_INDICES`, est écarté
#: d'avance et sans mesure (cf. le docstring). Épinglé par test.
PANEL: tuple[str, ...] = (
    "^GSPC", "^IXIC", "^DJI", "^RUT", "^FCHI", "^GDAXI", "^FTSE",
    "^STOXX50E", "^N225", "^HSI", "^KS11", "^AXJO",
)

#: C0 : 24 850 séances comparées sur `^GSPC`, 0 écart entre ajusté et non
#: ajusté. Ce n'est PAS `sector_performance.BASIS` et ça ne doit jamais l'être.
BASIS = "cours de l'indice, dividendes non réinvestis"

SEASONALITY_NOTE = (
    "Moyennes passées, mois par mois du calendrier. Mesuré le 2026-12-21 sur les "
    "douze indices, au seuil de 5 % : six s'écartent du hasard (^GSPC, ^DJI, "
    "^FCHI, ^GDAXI, ^FTSE, ^AXJO). Ces douze essais ne sont pas indépendants — "
    "les indices bougent ensemble — donc six sur douze ne vaut pas six preuves. "
    "Ils ne disent rien du prochain mois."
)


def build(
    symbol: str,
    bars: list[dict[str, Any]],
    partial_last: str | None,
) -> dict[str, Any] | None:
    """Le bloc `data` de la route ; `None` si aucune séance complète n'est lisible.

    Pas de `close_basis` ici, et c'est la conséquence de C0 : ajusté et non
    ajusté coïncident sur un indice de cours, donc il n'y a pas deux bases entre
    lesquelles choisir ni d'état dégradé à nommer.
    """
    c = compute(symbol, bars, partial_last, SEASONALITY_NOTE)
    if c is None:
        return None
    return {
        "symbol": c["symbol"],
        "index_name": INDEX_DISPLAY_NAMES.get(symbol),
        "first_session": c["first_session"],
        "as_of": c["as_of"],
        "sessions": c["sessions"],
        "excluded_partial": c["excluded_partial"],
        "dropped_rows": c["dropped_rows"],
        "basis": BASIS,
        "month_definition": MONTH_DEFINITION,
        "level": c["level"],
        "monthly_returns": c["monthly_returns"],
        "running_month": c["running_month"],
        "rolling_returns": c["rolling_returns"],
        "drawdown": c["drawdown"],
        "seasonality": c["seasonality"],
        "distribution": c["distribution"],
        "related": {
            "recent_quotes": "/api/v1/markets/indices",
            "volatility_regime": "/api/v1/markets/volatility",
            "sp500_valuation_history": "/api/v1/markets/valuation-history",
        },
    }
