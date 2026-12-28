"""Performances des onze secteurs, lues sur les ETF SPDR (F12-1).

Protocole et mesures : `docs/phase0/performances-sectorielles.md` (F12-0).
Module sans réseau : il reçoit les séries et les secteurs déjà lus, et
l'horloge s'injecte (calendrier publié, local). La route
`/markets/sector-performance` fait les lectures.

Ce que la Phase 0 a tranché, et que ce module applique :

- **la série se lit en `2y`** (C2, 0 / 11) : le `1y` de Yahoo lu le 2026-11-18
  commençait le 2025-11-19, deux jours APRÈS la borne d'un an ; la performance
  sur un an aurait été `null` partout, ou calculée sur un an moins deux jours
  sans que rien ne le dise ;
- **`D` est la dernière séance COMPLÈTE** : à 23:05 UTC la ligne du jour était
  encore nommée en cours par `partial_candles.last` ; elle est écartée, et dite ;
- **horizons calendaires** (§2) : `R` est la dernière séance au plus tard à la
  borne, jamais la plus proche d'après ; une borne hors série rend `null` nommé ;
- **la clôture est ajustée** (C3, `source_adj_close` sur les onze) : c'est un
  rendement, distributions réinvesties, pas une variation de prix ;
- **le poids Yahoo s'apparie par `top_etfs`** (C4, bijection 11 / 11) : c'est
  Yahoo qui rattache l'ETF au secteur, jamais une ressemblance de nom. Une
  bijection qui ne tient plus rend le poids `null`, pas un appariement deviné.

Aucun classement, aucune couleur, aucun mot de jugement : des nombres datés.
"""

from __future__ import annotations

import calendar
import logging
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from app.services.closing_quote import last_closed_session

logger = logging.getLogger(__name__)

#: Protocole §1 : les onze ETF sectoriels SPDR, un par secteur GICS, avec le
#: nom GICS du secteur qu'ils suivent. Aucun choix : il n'y en a pas d'autre.
PANEL: dict[str, str] = {
    "XLB": "Matériaux",
    "XLC": "Services de communication",
    "XLE": "Énergie",
    "XLF": "Finance",
    "XLI": "Industrie",
    "XLK": "Technologies de l'information",
    "XLP": "Consommation de base",
    "XLRE": "Immobilier",
    "XLU": "Services aux collectivités",
    "XLV": "Santé",
    "XLY": "Consommation discrétionnaire",
}

#: C2 : `1y` s'arrête deux jours avant la borne d'un an.
HISTORY_PERIOD = "2y"
#: C3 : la clôture servie est `source_adj_close` sur les onze.
BASIS = "rendement, distributions réinvesties"
#: C4 : ce que le poids est, et ce qu'il n'est pas (le poids GICS du S&P 500).
WEIGHT_LABEL = "part du marché US, taxonomie Yahoo"

HORIZONS: tuple[str, ...] = ("day", "week", "month", "year")

#: D146, règle R2 (`docs/phase0/ligne-du-soir.md`) : sous une heure après la
#: cloche, rien n'a été jugé.
SETTLE_DELAY = timedelta(minutes=60)


def settled_evening(
    now: datetime, *, mic: str = "XNYS", tz: str = "America/New_York"
) -> date | None:
    """La séance du jour de la place `mic` (à son heure), close depuis une heure au moins.

    `None` en séance, dans l'heure qui suit la cloche, un jour sans cotation,
    après minuit à l'heure de la place (la bougie n'y est plus nommée en cours)
    ou si le calendrier ne répond pas. Défaut XNYS : la vue US ; P30 passe XETR.
    """
    try:
        found = last_closed_session(mic, now - SETTLE_DELAY)
    except Exception as e:  # noqa: BLE001 — l'exclusion d'avant reste
        logger.warning("Secteurs : calendrier %s illisible (%s)", mic, e)
        return None
    if found is None or found[0] != now.astimezone(ZoneInfo(tz)).date():
        return None
    return found[0]


def minus_months(d: date, months: int) -> date:
    """`d` moins `months` mois calendaires, jour borné à la fin du mois."""
    y, m = divmod(d.year * 12 + d.month - 1 - months, 12)
    m += 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def _bound(d: date, horizon: str) -> date:
    if horizon == "week":
        return d - timedelta(days=7)
    if horizon == "month":
        return minus_months(d, 1)
    return minus_months(d, 12)


def clean_rows(bars: list[dict[str, Any]]) -> tuple[list[tuple[date, float]], int]:
    """(date, clôture) dans l'ordre servi ; une clôture absente est écartée et COMPTÉE."""
    rows: list[tuple[date, float]] = []
    dropped = 0
    for b in bars:
        raw_day = b.get("Date", b.get("date"))
        close = b.get("Close", b.get("close"))
        try:
            day = date.fromisoformat(str(raw_day)[:10])
            value = float(close)
        except (TypeError, ValueError):
            dropped += 1
            continue
        if value != value or value <= 0:  # NaN ou clôture non positive
            dropped += 1
            continue
        rows.append((day, value))
    return rows, dropped


def performance(
    rows: list[tuple[date, float]], partial_last: str | None
) -> dict[str, Any]:
    """Les quatre horizons d'un ETF (protocole §2), sur sa dernière séance complète."""
    i_d = len(rows) - 1
    excluded = None
    if i_d >= 0 and partial_last and rows[i_d][0].isoformat() == partial_last:
        excluded = partial_last
        i_d -= 1
    if i_d < 0:
        return {
            "d": None,
            "excluded_partial": excluded,
            "horizons": {
                h: {"value": None, "ref_date": None, "unavailable_reason": "empty_series"}
                for h in HORIZONS
            },
        }
    d, close_d = rows[i_d]
    horizons: dict[str, Any] = {}
    for h in HORIZONS:
        if h == "day":
            if i_d == 0:
                horizons[h] = {"value": None, "ref_date": None,
                               "unavailable_reason": "no_prior_session"}
                continue
            ref_day, ref_close = rows[i_d - 1]
        else:
            bound = _bound(d, h)
            before = [r for r in rows[: i_d + 1] if r[0] <= bound]
            if not before:
                # La plus proche séance d'APRÈS raccourcirait l'horizon sans le
                # dire : c'est exactement le défaut que C2 a mesuré sur `1y`.
                horizons[h] = {
                    "value": None,
                    "ref_date": None,
                    "unavailable_reason": "window_starts_after_bound",
                    "bound": bound.isoformat(),
                    "missing_days": (rows[0][0] - bound).days,
                }
                continue
            ref_day, ref_close = before[-1]
        horizons[h] = {
            "value": round(close_d / ref_close - 1, 6),
            "ref_date": ref_day.isoformat(),
            "unavailable_reason": None,
        }
    return {"d": d.isoformat(), "excluded_partial": excluded, "horizons": horizons}


def pair_sectors(
    sectors: dict[str, dict[str, Any] | None],
) -> dict[str, Any]:
    """Apparie chaque ETF au secteur Yahoo qui le liste dans `top_etfs` (C4).

    La bijection se vérifie sur les ONZE secteurs : un secteur illisible laisse
    ouverte la possibilité qu'il liste lui aussi l'ETF, donc aucun poids n'est
    servi tant que les onze n'ont pas répondu. Un ETF listé par deux secteurs,
    ou un secteur qui en liste deux, n'est pas apparié — et c'est nommé.
    """
    unreachable = sorted(k for k, v in sectors.items() if v is None)
    if unreachable:
        return {"pairs": {}, "weights": {}, "names": {},
                "unreachable_sectors": unreachable,
                "unmatched_etfs": sorted(PANEL), "unmatched_sectors": []}
    where: dict[str, list[str]] = {s: [] for s in PANEL}
    for key, sec in sectors.items():
        for fund in sec.get("top_etfs") or []:
            sym = fund.get("symbol") if isinstance(fund, dict) else fund
            if sym in where:
                where[sym].append(key)
    per_sector = {k: [s for s in PANEL if k in where[s]] for k in sectors}
    pairs = {
        s: v[0] for s, v in where.items()
        if len(v) == 1 and len(per_sector[v[0]]) == 1
    }
    weights: dict[str, float | None] = {}
    names: dict[str, str | None] = {}
    for s, k in pairs.items():
        sec = sectors[k] or {}
        weights[s] = (sec.get("overview") or {}).get("market_weight")
        names[s] = sec.get("name")
    return {
        "pairs": pairs,
        "weights": weights,
        "names": names,
        "unreachable_sectors": [],
        "unmatched_etfs": sorted(s for s in PANEL if s not in pairs),
        "unmatched_sectors": sorted(k for k, v in per_sector.items() if len(v) != 1),
    }


def build(
    series: dict[str, dict[str, Any]],
    sectors: dict[str, dict[str, Any] | None],
    close_basis: str | None,
) -> dict[str, Any]:
    """Le bloc `data` de la route.

    `close_basis` est la règle d'ajustement que la route lit dans
    `adjustment_rule_block` : le libellé « rendement » n'est servi que si elle
    vaut `source_adj_close` (C3) ; une autre règle rend `basis` nul et nommé,
    plutôt qu'un libellé qui ne décrirait plus la clôture.

    `series[sym]` vaut `{"rows": [...], "partial_last": str | None}` quand la
    série est servie, `{"unavailable_reason": str}` sinon.
    """
    pairing = pair_sectors(sectors)
    out_rows: list[dict[str, Any]] = []
    for sym, gics in PANEL.items():
        s = series.get(sym) or {"unavailable_reason": "not_requested"}
        row: dict[str, Any] = {
            "symbol": sym,
            "gics_sector": gics,
            "yahoo_sector_key": pairing["pairs"].get(sym),
            "yahoo_sector_name": pairing["names"].get(sym),
            "yahoo_market_weight": pairing["weights"].get(sym),
            "yahoo_market_weight_unavailable_reason": None,
        }
        if row["yahoo_sector_key"] is None:
            row["yahoo_market_weight_unavailable_reason"] = (
                "yahoo_sector_unreachable" if pairing["unreachable_sectors"]
                else "not_in_a_single_yahoo_sector"
            )
        elif row["yahoo_market_weight"] is None:
            row["yahoo_market_weight_unavailable_reason"] = "weight_not_served_by_yahoo"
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
        out_rows.append(row)

    ds = {r["d"] for r in out_rows if r["d"] is not None}
    return {
        # Une date commune ou aucune : comparer XLK au 17 et XLE au 14 sans le
        # voir serait comparer deux marchés.
        "as_of": next(iter(ds)) if len(ds) == 1 else None,
        "as_of_unavailable_reason": None if len(ds) == 1
        else ("no_series_served" if not ds else "d_differs_between_etfs"),
        "basis": BASIS if close_basis == "source_adj_close" else None,
        "basis_unavailable_reason": None if close_basis == "source_adj_close"
        else f"close_basis_not_adjusted:{close_basis}",
        "unit": "ratio (0,0185 = +1,85 %)",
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
            "d'une heure après la cloche du calendrier XNYS publié"
        ),
        "weight_label": WEIGHT_LABEL,
        "pairing": {
            "rule": "l'ETF figure dans top_etfs d'un seul secteur Yahoo, qui n'en liste qu'un du panel",
            "unreachable_sectors": pairing["unreachable_sectors"],
            "unmatched_etfs": pairing["unmatched_etfs"],
            "unmatched_sectors": pairing["unmatched_sectors"],
        },
        "served": sum(1 for r in out_rows if r["served"]),
        "of": len(PANEL),
        "sectors": out_rows,
    }
