"""Lecture de `eurostat_observations` pour `GET /api/v1/macro/eurostat/{indicator}` (P24, R130).

La route ne lit JAMAIS Eurostat : elle sert ce que `scripts/refresh_eurostat.py`
a écrit. Deux vues :

- **sans `geo`** : la dernière valeur de chaque zone publiée (le tableau de
  l'écran « Inflation et activité ») ;
- **avec `geo`** : en plus, l'historique de ces zones, depuis `start`.

Chaque valeur sort avec sa source, sa période, son unité, sa fréquence et son
drapeau. Une zone demandée sans ligne est NOMMÉE dans `unknown_geos`, jamais
servie à 0. Les codes de zone sont ceux du jeu : `EA20` et `EA21` restent deux
zones distinctes, et la zone euro agrégée du tableau de bord reste servie par la
BCE (`/api/v1/macro/eu/dashboard`).
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import func, select

from app.config import FRESHNESS_MAX_AGE_DAYS
from app.db.models import EurostatObservation
from app.services.eurostat import (
    ATTRIBUTION,
    INDICATORS,
    LICENCE_URL,
    SOURCE,
    period_end,
    period_start,
)

DATASET_KEY = "eurostat_observations"
MAX_GEOS = 10

#: Libellés des drapeaux, lus dans `extension.status.label` des quatre réponses
#: du 2026-12-28. Recopiés ici parce que la table garde le code, pas le libellé.
STATUS_LABELS = {
    "b": "break in time series",
    "d": "definition differs (see metadata)",
    "e": "estimated",
    "i": "value imputed by Eurostat or other receiving agencies",
    "p": "provisional",
}

ZONE_NOTE = (
    "Codes de zone d'origine, propres à chaque jeu : EA20 et EA21 sont deux "
    "zones distinctes, jamais fusionnées. La zone euro agrégée du tableau de "
    "bord reste servie par la BCE (/api/v1/macro/eu/dashboard)."
)


def today_utc() -> date:
    """Jour de référence des âges servis. UTC, comme `captured_on` écrit par le job."""
    return datetime.now(UTC).date()


def _point(r: EurostatObservation) -> dict[str, Any]:
    return {
        "period": r.period,
        "period_end": period_end(r.period).isoformat(),
        "value": r.value,
        "status": r.status,
        "status_label": STATUS_LABELS.get(r.status) if r.status else None,
    }


def _zone(r: EurostatObservation) -> dict[str, Any]:
    return {
        "geo": r.geo,
        "geo_label": r.geo_label,
        **_point(r),
        "unit": r.unit,
        "frequency": r.frequency,
        "source": r.source,
    }


async def read_indicator(
    session: Any, key: str, *, geos: list[str] | None, start: str | None, today: date
) -> dict[str, Any] | None:
    """Le payload `data` de la route, ou `None` si le jeu n'a aucune ligne."""
    ind = INDICATORS[key]
    t = EurostatObservation
    newest = (
        select(t.geo, func.max(t.period_start).label("ps"))
        .where(t.dataset == ind.dataset)
        .group_by(t.geo)
        .subquery()
    )
    latest = list(
        (
            await session.execute(
                select(t)
                .join(newest, (t.geo == newest.c.geo) & (t.period_start == newest.c.ps))
                .where(t.dataset == ind.dataset)
                .order_by(t.geo)
            )
        ).scalars()
    )
    if not latest:
        return None

    first = latest[0]
    last = max(latest, key=lambda r: r.period_start)
    captured_on = max(r.captured_on for r in latest)
    period_age = (today - period_end(last.period)).days
    captured_age = (today - captured_on).days
    updated = max((r.dataset_updated for r in latest if r.dataset_updated), default=None)
    data: dict[str, Any] = {
        "indicator": key,
        "label": ind.label,
        "dataset": ind.dataset,
        "unit": first.unit,
        "unit_label": first.unit_label,
        "frequency": first.frequency,
        "dataset_updated": updated.isoformat() if updated else None,
        "captured_on": captured_on.isoformat(),
        "captured_age_days": captured_age,
        "stale": captured_age > FRESHNESS_MAX_AGE_DAYS[DATASET_KEY],
        "last_period": last.period,
        "last_period_age_days": period_age,
        "period_stale": period_age > ind.max_period_age_days,
        "max_period_age_days": ind.max_period_age_days,
        "zone_note": ZONE_NOTE,
        "zones": [_zone(r) for r in latest],
    }
    if geos:
        known = {r.geo for r in latest}
        wanted = [g for g in geos if g in known]
        query = select(t).where(t.dataset == ind.dataset, t.geo.in_(wanted))
        if start:
            query = query.where(t.period_start >= period_start(start))
        rows = list((await session.execute(query.order_by(t.geo, t.period_start))).scalars())
        history: dict[str, list[dict[str, Any]]] = {g: [] for g in wanted}
        for r in rows:
            history[r.geo].append(_point(r))
        data["history"] = history
        data["history_start"] = start
        data["unknown_geos"] = [g for g in geos if g not in known]
    return data


def envelope(data: dict[str, Any]) -> dict[str, Any]:
    return {
        "source": SOURCE,
        "attribution": ATTRIBUTION,
        "licence_url": LICENCE_URL,
        "data": data,
    }
