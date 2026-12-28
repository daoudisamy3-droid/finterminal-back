"""Un secteur en détail, lu sur son ETF SPDR depuis sa cotation (R79).

Protocole et mesures : `docs/phase0/detail-secteur.md`. Module PUR : il reçoit
les séances déjà lues, la route `/markets/sector-performance/{symbol}` les lit.

**Le calcul vit dans `app/services/market_detail.py` depuis R89-1c**, partagé
avec la vue détaillée d'un indice : il était générique, et deux copies du même
calcul divergeraient un jour sur un cas limite sans qu'aucun test ne casse. Ce
module garde ce qui est PROPRE aux secteurs — le panel, la base de clôture, la
note de saisonnalité, les routes voisines — et l'ORDRE DES CLÉS du payload.
L'extraction a été vérifiée par empreinte au moment où elle a été faite : 22
payloads (onze ETF × deux bases), 0 écart. Le contrôle n'est pas rejouable,
le code d'avant n'existant plus ; `tests/test_market_detail.py` verrouille
l'ordre des clés et l'absence de calcul recopié.

Les noms privés historiques (`_series`, `_rolling`, `_month`, `_index`,
`_annual_last`) sont RÉEXPORTÉS et non recopiés, comme `risk_metrics` réexporte
la reconstruction du rendement total. Aucun test n'a été réécrit pour
accommoder le déplacement : c'était la condition pour le faire.

Ce que la Phase 0 a tranché, et que ce module applique :

- **les mois viennent des séances** (C1 : identiques aux bougies `1mo` de Yahoo à
  0,0002 point près) : une seule lecture sert la courbe et les baisses ;
- **un mois n'est entier que si la série porte une séance d'un mois postérieur**
  (C2) : le mois de cotation (décembre 1998, amputé) ne sert que de départ, le
  mois en cours sort à part dans `running_month` ;
- **ni asymétrie ni aplatissement** (C3 : erreur-type de 1,03 sur XLE, pour 1,0) ;
- **la saisonnalité est servie avec ce qu'elle vaut** (C4 : un ETF sur onze
  s'écarte du hasard au seuil de 5 %, ce que onze essais produisent souvent).

Aucun classement, aucun mot de jugement : des nombres datés.
"""

from __future__ import annotations

from typing import Any

from app.services.market_detail import (
    HISTORY_PERIOD,
    MONTH_DEFINITION,
    REASON_INSUFFICIENT_HISTORY,
    ROLLING_YEARS,
    SAMPLING_ANNUAL,
    SOURCE,
    annual_last as _annual_last,
    compute,
    distribution as _distribution,
    month_index as _index,
    month_label as _month,
    rolling as _rolling,
    seasonality as _seasonality,
    series as _series,
)
from app.services.sector_performance import BASIS, PANEL, clean_rows

__all__ = [
    "BASIS", "HISTORY_PERIOD", "MONTH_DEFINITION", "PANEL",
    "REASON_INSUFFICIENT_HISTORY", "ROLLING_YEARS", "SAMPLING_ANNUAL",
    "SEASONALITY_NOTE", "SOURCE", "build", "clean_rows",
]

SEASONALITY_NOTE = (
    "Moyennes passées, mois par mois du calendrier. Mesuré le 2026-12-13 sur les "
    "onze ETF, au seuil de 5 % : ces écarts entre mois ne se distinguent du "
    "hasard que pour un seul (XLB), et onze essais au hasard en donnent souvent "
    "un. Ils ne disent rien du prochain mois."
)


def build(
    symbol: str,
    bars: list[dict[str, Any]],
    partial_last: str | None,
    close_basis: str | None,
    market: str = "us",
) -> dict[str, Any] | None:
    """Le bloc `data` de la route ; `None` si aucune séance complète n'est lisible.

    `partial_last` est la séance en cours nommée par `partial_candles` : sa
    clôture est écartée, mais elle prouve que le mois d'avant est fini.

    `market` hors `us` (P30) : l'ETF vient du panneau de ce marché, la même
    forme sort, plus le secteur, sa classification et la fiche `etf`.
    """
    if market != "us":
        return _build_market(symbol, bars, partial_last, close_basis, market)
    c = compute(symbol, bars, partial_last, SEASONALITY_NOTE)
    if c is None:
        return None
    adjusted = close_basis == "source_adj_close"
    return {
        "symbol": c["symbol"],
        "gics_sector": PANEL[symbol],
        "first_session": c["first_session"],
        "as_of": c["as_of"],
        "sessions": c["sessions"],
        "excluded_partial": c["excluded_partial"],
        "dropped_rows": c["dropped_rows"],
        "basis": BASIS if adjusted else None,
        "basis_unavailable_reason": None if adjusted
        else f"close_basis_not_adjusted:{close_basis}",
        "month_definition": MONTH_DEFINITION,
        "level": c["level"],
        "monthly_returns": c["monthly_returns"],
        "running_month": c["running_month"],
        "rolling_returns": c["rolling_returns"],
        "drawdown": c["drawdown"],
        "seasonality": c["seasonality"],
        "distribution": c["distribution"],
        "related": {
            "recent_performance_and_weight": "/api/v1/markets/sector-performance",
            "sector_fundamentals": "/api/v1/markets/sector-fundamentals",
            "sp500_valuation_history": "/api/v1/markets/valuation-history",
        },
    }


def _build_market(
    symbol: str,
    bars: list[dict[str, Any]],
    partial_last: str | None,
    close_basis: str | None,
    market: str,
) -> dict[str, Any] | None:
    """La vue détaillée d'un ETF Monde ou Europe (P30 étape 1)."""
    from app.services import sector_markets as M

    prow = M.row_for(market, symbol)
    c = compute(symbol, bars, partial_last, M.SEASONALITY_NOTE)
    if c is None or prow is None:
        return None
    adjusted = close_basis == "source_adj_close"
    etf = dict(prow["etf"])
    # Ici la série est lue en `max` : la première séance est celle de CETTE
    # lecture, pas la mesure figée du panneau.
    etf["history_start_served"] = c["first_session"]
    etf["history_start_basis"] = "première séance de la série lue par cette réponse (period=max)"
    meta = M.META[market]
    q = f"?market={market}"
    return {
        "symbol": c["symbol"],
        "gics_sector": prow["label"] if market == "world" else None,
        "first_session": c["first_session"],
        "as_of": c["as_of"],
        "sessions": c["sessions"],
        "excluded_partial": c["excluded_partial"],
        "dropped_rows": c["dropped_rows"],
        "basis": BASIS if adjusted else None,
        "basis_unavailable_reason": None if adjusted
        else f"close_basis_not_adjusted:{close_basis}",
        "month_definition": MONTH_DEFINITION,
        "level": c["level"],
        "monthly_returns": c["monthly_returns"],
        "running_month": c["running_month"],
        "rolling_returns": c["rolling_returns"],
        "drawdown": c["drawdown"],
        "seasonality": c["seasonality"],
        "distribution": c["distribution"],
        "market": market,
        "market_label": meta["market_label"],
        "classification": meta["classification"],
        "calendar_mic": meta["calendar_mic"],
        "sector_key": prow["sector_key"],
        "sector_label": prow["label"],
        **({"icb_code": prow["icb_code"]} if market == "europe" else {}),
        "classification_note": prow["classification_note"],
        "etf": etf,
        "related": {
            "recent_performance": f"/api/v1/markets/sector-performance{q}",
        },
    }
