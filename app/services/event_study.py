"""Étude d'événements : ce qu'un titre a fait autour de ses dates (R82-1).

Méthode et mesures : `docs/phase0/etudes-evenements.md`. Module PUR : il reçoit
les séances et les instants déjà lus, la route `/ticker/{symbol}/event-study`
les lit.

Ce que la Phase 0 a tranché, et que ce module applique :

- modèle de marché estimé sur **120 séances finissant à -11** (C1, C2) ;
- les résultats passés, à une séance près, sont **retirés de l'estimation** et
  comptés (C3) ;
- jour 0 = la première séance dont la clôture suit l'instant publié (C4) ;
- **pas de moyenne sous quatre événements** (C5) ;
- un événement à une séance d'un résultat est **marqué**, et la moyenne est
  servie aussi sans lui (C7).

Il décrit le passé : aucune prévision, aucun mot de jugement.
"""

from __future__ import annotations

import math
from bisect import bisect_left
from collections.abc import Mapping, Sequence
from datetime import date, datetime, time, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np

from app.services.filing_alerts import ITEM_TO_TYPE

KINDS: tuple[str, ...] = ("earnings", "dividends", "fed", "filings")
ESTIMATION_SESSIONS = 120
ESTIMATION_END = -11
MIN_EVENTS_FOR_MEAN = 4
#: Dates ordinaires : à plus de cinq séances de tout résultat (C1).
ORDINARY_DISTANCE = 5
#: Au-delà de cinq jours sans séance, la série ne couvre pas la date.
MAX_DAYS_TO_SESSION = 5

#: Fin de la séance continue, par fuseau, pour les deux places du panel de C4.
#: Ce n'est PAS `risk._MARKET_CLOSE_LOCAL` : ses 18 h de Berlin sont une marge
#: pour lire une barre finie, et rangeraient une annonce de 17 h 45 dans une
#: séance déjà close.
CLOSE_LOCAL: dict[str, time] = {
    "America/New_York": time(16, 0),
    "Europe/Berlin": time(17, 30),
}

REASON_TOO_FEW = "fewer_than_four_events"
REASON_EARNINGS_UNAVAILABLE = "earnings_dates_unavailable"
#: RIO : Yahoo ne sert que onze résultats, tous antérieurs à 2017. Aucune date
#: dans la série ne veut pas dire aucun résultat.
REASON_NO_EARNINGS_IN_SERIES = "no_earnings_date_in_series"

METHOD: dict[str, Any] = {
    "model": "market_model",
    "estimation_sessions": ESTIMATION_SESSIONS,
    "estimation_ends_at": ESTIMATION_END,
    "event_window": [-1, 1],
    "min_events_for_mean": MIN_EVENTS_FOR_MEAN,
    "day_zero": (
        "première séance dont la clôture suit l'instant publié ; une date sans "
        "heure garde son jour"
    ),
    "stock_series": "rendement total (clôture et dividendes)",
    "benchmark_series": "indice de prix, séances communes seulement",
}

NOTE = (
    "Rendement du titre moins ce que l'indice explique. Description du passé, "
    "pas une prévision. `mean_abs_car_pct` est toujours positif : il se lit "
    "contre `ordinary.mean_abs_car_pct`, la même mesure les jours sans "
    "résultats. Une moyenne à moins de deux erreurs-types de zéro ne se "
    "distingue pas du hasard."
)


def earnings_instants(rows: Sequence[Mapping[str, Any]]) -> list[str]:
    """Les publications passées de Yahoo : celles qui portent un bénéfice publié."""
    out = []
    for row in rows or []:
        at, eps = row.get("Earnings Date"), row.get("Reported EPS")
        if at and eps is not None and eps == eps:
            out.append(str(at))
    return sorted(out)


def fed_instants(meetings: Sequence[Mapping[str, Any]]) -> list[str]:
    """Réunions programmées et tenues : le communiqué paraît à 14 h à New York."""
    zone = ZoneInfo("America/New_York")
    return sorted(
        datetime.combine(date.fromisoformat(m["meeting_date"]), time(14), zone).isoformat()
        for m in meetings
        if m["meeting_date"] and m["held"] and m["scheduled"] and m["statement_url"]
    )


def filing_events(rows: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Les 8-K portant une rubrique d'alerte (`watchlist_filings.rows_from_index`)."""
    out = []
    for row in rows:
        types = sorted({ITEM_TO_TYPE[i] for i in row["items"] or [] if i in ITEM_TO_TYPE})
        if row["form"] == "8-K" and types:
            out.append({
                # Sans instant d'acceptation, le jour 0 serait deviné : écarté.
                "at": row["accepted_at"],
                "filing_date": row["filing_date"],
                "types": types,
                "accession": row["accession"],
                "url": row["url"],
            })
    return out


def common_returns(
    closes: Mapping[date, float],
    dividends: Mapping[date, float],
    index: Mapping[date, float],
) -> tuple[list[date], np.ndarray, np.ndarray]:
    """Séances communes, rendement total du titre, rendement de l'indice."""
    common = sorted(set(closes) & set(index))
    paid = dict.fromkeys(common, 0.0)
    for day, amount in dividends.items():
        # Un détachement tombé entre deux séances communes revient à la seconde.
        rank = bisect_left(common, day)
        if rank < len(common):
            paid[common[rank]] += amount
    y = [(closes[b] + paid[b]) / closes[a] - 1 for a, b in zip(common, common[1:])]
    x = [index[b] / index[a] - 1 for a, b in zip(common, common[1:])]
    return common[1:], np.array(y), np.array(x)


def day_zero(
    sessions: Sequence[date], instant: str, timezone_name: str | None
) -> tuple[int | None, str | None]:
    """`(rang, None)` de la séance du jour 0, ou `(None, raison)`."""
    if len(instant) > 10:
        close = CLOSE_LOCAL.get(timezone_name or "")
        if close is None:
            return None, "close_hour_not_measured"
        local = datetime.fromisoformat(instant.replace("Z", "+00:00")).astimezone(
            ZoneInfo(timezone_name)
        )
        day = local.date() + timedelta(days=local.time() >= close)
    else:
        day = date.fromisoformat(instant)
    if not sessions or day < sessions[0]:
        return None, "before_series"
    rank = bisect_left(sessions, day)
    if rank >= len(sessions):
        return None, "window_not_complete"
    if (sessions[rank] - day).days > MAX_DAYS_TO_SESSION:
        return None, "no_session_near_date"
    return rank, None


def abnormal(
    y: np.ndarray, x: np.ndarray, rank: int, skip: set[int]
) -> tuple[dict[str, Any] | None, str | None]:
    """Rendements anormaux de -1 à +1 ; `(None, raison)` si la fenêtre manque."""
    stop = rank + ESTIMATION_END + 1
    start = stop - ESTIMATION_SESSIONS
    if start < 0:
        return None, "insufficient_estimation_window"
    if rank + 1 >= len(y):
        return None, "window_not_complete"
    kept = [i for i in range(start, stop) if i not in skip]
    ye, xe = y[kept], x[kept]
    centred = xe - xe.mean()
    beta = float(centred @ ye / (centred @ centred))
    alpha = float(ye.mean() - beta * xe.mean())
    residual = ye - alpha - beta * xe
    window = slice(rank - 1, rank + 2)
    ar = y[window] - alpha - beta * x[window]
    return {
        "ar": ar,
        "car": float(ar.sum()),
        "beta": beta,
        "sigma": math.sqrt(float(residual @ residual) / (len(kept) - 2)),
        "start": start,
        "stop": stop,
        "used": len(kept),
    }, None


def _summary(events: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    cars = np.array([e["car_pct"] for e in events])
    enough = len(cars) >= MIN_EVENTS_FOR_MEAN
    return {
        "events": len(cars),
        "mean_car_pct": round(float(cars.mean()), 4) if enough else None,
        "standard_error_pct": (
            round(float(cars.std(ddof=1)) / math.sqrt(len(cars)), 4) if enough else None
        ),
        "mean_abs_car_pct": round(float(np.abs(cars).mean()), 4) if enough else None,
        "mean_abs_day_zero_pct": (
            round(float(np.mean([abs(e["abnormal_pct"][1]) for e in events])), 4)
            if enough else None
        ),
        "unavailable_reason": None if enough else REASON_TOO_FEW,
    }


def _ordinary(
    y: np.ndarray, x: np.ndarray, earnings: Sequence[int] | None, skip: set[int],
    missing: str | None,
) -> dict[str, Any]:
    """Ampleur moyenne du même cumul les jours ordinaires : le point de comparaison."""
    if earnings is None:
        return {"sessions": None, "mean_abs_car_pct": None,
                "unavailable_reason": missing}
    near = {r + k for r in earnings for k in range(-ORDINARY_DISTANCE, ORDINARY_DISTANCE + 1)}
    first = ESTIMATION_SESSIONS - ESTIMATION_END - 1
    cars = [
        abs(found["car"])
        for rank in range(first, len(y) - 1)
        if rank not in near and (found := abnormal(y, x, rank, skip)[0]) is not None
    ]
    return {
        "sessions": len(cars),
        "mean_abs_car_pct": round(float(np.mean(cars)) * 100, 4) if cars else None,
        "unavailable_reason": None if cars else "insufficient_history",
    }


def build(
    kind: str,
    raw_events: Sequence[Mapping[str, Any]],
    earnings: Sequence[str] | None,
    *,
    closes: Mapping[date, float],
    dividends: Mapping[date, float],
    index: Mapping[date, float],
    timezone_name: str | None,
) -> dict[str, Any]:
    """Le bloc de calcul de la route.

    `raw_events` : `{"at": instant ou date, …}`, les autres champs sont relayés.
    `earnings` : les instants de résultats, `None` si leur lecture a échoué.
    Sans aucune date dans la série, l'estimation garde ces séances et aucun
    événement n'est dit confondu ou non (`null`, jamais `false`).
    """
    sessions, y, x = common_returns(closes, dividends, index)
    ranks = {day_zero(sessions, i, timezone_name)[0] for i in earnings or []} - {None}
    earnings_ranks = sorted(ranks) or None
    missing = None
    if earnings_ranks is None:
        missing = REASON_EARNINGS_UNAVAILABLE if earnings is None else REASON_NO_EARNINGS_IN_SERIES
    skip = {r + k for r in earnings_ranks or [] for k in (-1, 0, 1)}

    # Plusieurs dépôts d'une même séance sont UN événement : le compter deux
    # fois donnerait deux voix au même mouvement de cours.
    by_rank: dict[int, list[dict[str, Any]]] = {}
    not_measured: list[dict[str, Any]] = []
    for event in raw_events:
        if event["at"] is None:
            rank, reason = None, "acceptance_time_missing"
        else:
            rank, reason = day_zero(sessions, event["at"], timezone_name)
        if rank is None:
            not_measured.append({**event, "reason": reason})
        else:
            by_rank.setdefault(rank, []).append(dict(event))

    events, measured = [], []
    for rank in sorted(by_rank, reverse=True):
        found, reason = abnormal(y, x, rank, skip)
        if found is None:
            not_measured += [{**e, "reason": reason} for e in by_rank[rank]]
            continue
        confounded = None
        if kind != "earnings" and earnings_ranks is not None:
            confounded = any(abs(rank - r) <= 1 for r in earnings_ranks)
        measured.append(rank)
        events.append({
            "day_zero": sessions[rank].isoformat(),
            "published": by_rank[rank],
            "abnormal_pct": [round(float(v) * 100, 4) for v in found["ar"]],
            "car_pct": round(found["car"] * 100, 4),
            "beta": round(found["beta"], 4),
            "residual_sd_pct": round(found["sigma"] * 100, 4),
            "estimation": {
                "from": sessions[found["start"]].isoformat(),
                "to": sessions[found["stop"] - 1].isoformat(),
                "sessions_used": found["used"],
                "sessions_excluded": ESTIMATION_SESSIONS - found["used"],
            },
            "confounded_with_earnings": confounded,
        })

    without = None
    if kind != "earnings":
        if earnings_ranks is None:
            without = {**_summary([]), "events": None, "unavailable_reason": missing}
        else:
            without = _summary([e for e in events if not e["confounded_with_earnings"]])
    return {
        "type": kind,
        "method": METHOD,
        "series": {
            "first_session": sessions[0].isoformat() if sessions else None,
            "last_session": sessions[-1].isoformat() if sessions else None,
            "sessions": len(sessions),
        },
        "earnings_excluded_from_estimation": earnings_ranks is not None,
        "earnings_unavailable_reason": missing,
        "summary": _summary(events),
        "summary_without_confounded": without,
        "ordinary": _ordinary(y, x, earnings_ranks, skip, missing),
        # Deux fenêtres (-1, +1) à deux séances ou moins partagent une séance :
        # ces événements ne sont pas indépendants, et l'erreur-type l'ignore.
        "overlapping_windows": sum(a - b <= 2 for a, b in zip(measured, measured[1:])),
        "events": events,
        "not_measured": not_measured,
        "note": NOTE,
    }


def since(closes: Mapping[date, float]) -> datetime:
    """Début de la série de cours : rien n'est étudiable avant."""
    return datetime.combine(min(closes), time(), timezone.utc)
