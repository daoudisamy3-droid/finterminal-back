"""Logique pure des volumes échangés hors bourse (FINRA OTC Transparency).

Transforme les lignes du jeu `otcMarket/weeklySummary` en la forme servie par
`/ticker/{symbol}/off-exchange`. Aucun réseau, aucune I/O : testable sur les
réponses réelles de `tests/fixtures/finra_weekly_*.json`.

Mesures : `docs/phase0/volumes-hors-bourse.md` (R41-0, `#351`).

- **Totaux publiés, jamais recalculés.** `ATS_W_SMBL` et `OTC_W_SMBL` sont
  servis tels que FINRA les publie ; la somme des participants égale le total
  sur 350 semaines-titres sur 350 (C3), mais c'est le total publié qui fait foi.
- **Un volume hors bourse n'est ni un achat ni une vente.** FINRA ne publie pas
  le sens des échanges ; aucun mot de ce registre n'est servi.
- **La part du volume consolidé porte ses deux sources**, et sort `null` avec
  sa raison quand elle ne veut rien dire. FINRA publie les volumes TELS QUE
  NÉGOCIÉS, Yahoo les ajuste d'un fractionnement : sur CRWD (4:1 du
  2026-07-02) la part ATS passe de 4,4-6,4 % à 21-23 % sans que le marché y
  soit pour rien. Toute semaine commencée avant un fractionnement connu sort
  donc `split_in_window`.
- **Le palier explique l'âge.** Tier 1 publié 17 jours après le vendredi de la
  semaine, Tier 2 31 jours (C5) : une dernière semaine « vieille » de quatre
  semaines sur un Tier 2 est un calendrier, pas une panne.
"""

from __future__ import annotations

from datetime import date
from typing import Any, Iterable, Mapping

__all__ = [
    "DEFAULT_WEEKS",
    "LABEL",
    "MAX_WEEKS",
    "MEASURED_PUBLICATION_LAG_DAYS",
    "PARTICIPANT_CODES",
    "TOTAL_CODES",
    "build_off_exchange",
    "slim_rows",
    "split_dates",
    "weekly_volumes",
]

LABEL = "volume échangé hors bourse, déclaré à FINRA"
NOT_SERVED = (
    "ni achat ni vente : FINRA ne publie pas le sens des échanges, ni "
    "l'identité des donneurs d'ordre"
)

TOTAL_CODES = ("ATS_W_SMBL", "OTC_W_SMBL")
PARTICIPANT_CODES = ("ATS_W_SMBL_FIRM", "OTC_W_SMBL_FIRM")

# C7 de R41-0 : ~1 062 octets de lignes totales brutes par semaine, donc 18
# semaines tiennent les 20 000 octets du critère. Plafond : la fenêtre de 26
# semaines lue en Phase 0.
DEFAULT_WEEKS = 18
MAX_WEEKS = 26

# C5 de R41-0, mesuré le 2026-11-17 sur 14 titres : `initialPublishedDate`
# moins le vendredi de la semaine, pour la dernière semaine servie. Aucun
# titre du panel n'était au palier OTC : son délai n'est pas mesuré (`null`).
MEASURED_PUBLICATION_LAG_DAYS: dict[str, int] = {"T1": 17, "T2": 31}

# Champs gardés d'une ligne FINRA (cache et calcul) — le reste est vide sur
# les lignes totales (`MPID`, nom du participant) ou redondant.
_KEPT = (
    "weekStartDate",
    "summaryTypeCode",
    "tierIdentifier",
    "tierDescription",
    "totalWeeklyShareQuantity",
    "totalWeeklyTradeCount",
    "totalNotionalSum",
    "initialPublishedDate",
    "lastUpdateDate",
    "MPID",
    "marketParticipantName",
)


def slim_rows(rows: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Ne garde que les champs lus : ce qui est caché est ce qui est servi."""
    return [{k: r.get(k) for k in _KEPT} for r in rows]


def weekly_volumes(records: Iterable[Mapping[str, Any]]) -> dict[str, float]:
    """Bougies hebdomadaires yfinance -> {lundi ISO: volume}.

    La bougie est datée du lundi de son seau (mesuré, description de
    `ticker_ohlcv`). Un volume absent ou nul n'entre pas : un dénominateur nul
    n'est pas une mesure de part.
    """
    out: dict[str, float] = {}
    for rec in records:
        day = str(rec.get("Date") or rec.get("Datetime") or "")[:10]
        vol = rec.get("Volume")
        if len(day) == 10 and isinstance(vol, (int, float)) and vol > 0:
            out[day] = float(vol)
    return out


def split_dates(splits: Mapping[str, Any]) -> list[str]:
    """`{"2026-07-02 00:00:00-04:00": 4}` -> `["2026-07-02"]`, ratio ≠ 1 seulement."""
    out = []
    for key, ratio in splits.items():
        if isinstance(ratio, (int, float)) and ratio not in (0, 1):
            out.append(str(key)[:10])
    return sorted(out)


def _line(row: Mapping[str, Any] | None) -> dict[str, Any] | None:
    if row is None:
        return None
    return {
        "shares": row.get("totalWeeklyShareQuantity"),
        "trades": row.get("totalWeeklyTradeCount"),
        "notional_usd": row.get("totalNotionalSum"),
        "published_on": row.get("initialPublishedDate"),
        "updated_on": row.get("lastUpdateDate"),
    }


def _share(
    week: str,
    ats: Mapping[str, Any] | None,
    otc: Mapping[str, Any] | None,
    consolidated: Mapping[str, float] | None,
    splits: list[str] | None,
) -> tuple[dict[str, Any] | None, float | None, str | None]:
    """(parts, volume consolidé, raison d'absence)."""
    if consolidated is None:
        return None, None, "consolidated_unavailable"
    cons = consolidated.get(week)
    if cons is None:
        return None, None, "consolidated_missing_for_week"
    if splits is None:
        # Sans la liste des fractionnements, aucune semaine n'est comparable
        # à coup sûr : FINRA et Yahoo n'ont peut-être pas la même base.
        return None, cons, "splits_unavailable"
    if any(s > week for s in splits):
        return None, cons, "split_in_window"
    ats_q = ats.get("totalWeeklyShareQuantity") if ats else None
    otc_q = otc.get("totalWeeklyShareQuantity") if otc else None
    if (ats_q or 0) + (otc_q or 0) > cons:
        # Contradiction vérifiable entre les deux sources (0 sur 322 en
        # Phase 0) : on ne sert pas une part supérieure à 100 %.
        return None, cons, "exceeds_consolidated"
    return (
        {
            "ats": round(ats_q / cons, 4) if ats_q is not None else None,
            "otc": round(otc_q / cons, 4) if otc_q is not None else None,
        },
        cons,
        None,
    )


def _participants(rows: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    rows = list(rows)
    if not rows:
        # Demandé, rien de publié : listes vides, distinctes du `None` « non
        # demandé ».
        return {"week_start": None, "ats": [], "otc": []}
    week = max(r["weekStartDate"] for r in rows)
    out: dict[str, Any] = {"week_start": week, "ats": [], "otc": []}
    for r in rows:
        if r["weekStartDate"] != week:
            continue
        kind = "ats" if r["summaryTypeCode"] == "ATS_W_SMBL_FIRM" else "otc"
        out[kind].append(
            {
                "name": r.get("marketParticipantName"),
                "mpid": r.get("MPID"),
                "shares": r.get("totalWeeklyShareQuantity"),
                "trades": r.get("totalWeeklyTradeCount"),
            }
        )
    for kind in ("ats", "otc"):
        out[kind].sort(key=lambda p: -(p["shares"] or 0))
    return out


def build_off_exchange(
    rows: Iterable[Mapping[str, Any]],
    *,
    weeks: int,
    window: Mapping[str, str],
    consolidated: Mapping[str, float] | None,
    splits: list[str] | None,
    participant_rows: Iterable[Mapping[str, Any]] | None = None,
    today: date,
) -> dict[str, Any]:
    """Forme servie. `rows` : lignes totales FINRA ; `[]` = aucune ligne (204).

    `consolidated` `None` = Yahoo muet ; `splits` `None` = fractionnements
    illisibles. Les deux dégradent la part en `null` nommé, jamais les volumes.
    """
    by_week: dict[str, dict[str, Mapping[str, Any]]] = {}
    for r in rows:
        code = r.get("summaryTypeCode")
        if code not in TOTAL_CODES:
            continue
        by_week.setdefault(r["weekStartDate"], {})[code] = r
    kept = sorted(by_week)[-weeks:]

    series = []
    for wk in kept:
        ats = by_week[wk].get("ATS_W_SMBL")
        otc = by_week[wk].get("OTC_W_SMBL")
        share, cons, reason = _share(wk, ats, otc, consolidated, splits)
        series.append(
            {
                "week_start": wk,
                "ats": _line(ats),
                "otc": _line(otc),
                "consolidated_volume": cons,
                "share_of_consolidated": share,
                "share_unavailable_reason": reason,
            }
        )

    tier = None
    latest = None
    if kept:
        last = by_week[kept[-1]]
        line = last.get("ATS_W_SMBL") or last.get("OTC_W_SMBL")
        code = line.get("tierIdentifier")
        tier = {
            "code": code,
            "description": line.get("tierDescription"),
            "measured_publication_lag_days": MEASURED_PUBLICATION_LAG_DAYS.get(code),
        }
        published = line.get("initialPublishedDate")
        latest = {
            "week_start": kept[-1],
            "published_on": published,
            "age_days": (today - date.fromisoformat(published)).days
            if published
            else None,
        }

    return {
        "label": LABEL,
        "not_served": NOT_SERVED,
        "status": "ok" if series else "no_rows",
        "tier": tier,
        "latest": latest,
        "series": series,
        "participants": (
            _participants(participant_rows) if participant_rows is not None else None
        ),
        "coverage": {
            "weeks_requested": weeks,
            "weeks_served": len(series),
            "window": dict(window),
            "splits_in_window": [s for s in (splits or []) if s >= window["from"]],
        },
        "sources": {
            "volumes": "FINRA otcMarket/weeklySummary (ATS_W_SMBL, OTC_W_SMBL)",
            "consolidated_volume": "yfinance, bougie hebdomadaire du lundi (ajustée des fractionnements)",
        },
    }
