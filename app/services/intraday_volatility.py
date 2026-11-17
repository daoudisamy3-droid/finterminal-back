"""Profil de volatilité intrajournalier : l'amplitude moyenne d'un rendement
horaire, case par case, en heure locale de la place (R48-1).

Module PUR : il prend les barres horaires telles que `/ohlcv?timeframe=1hour`
les sert (yfinance, 5 mois) et rend le bloc. Aucune source neuve, aucune table.
Mesures : `docs/phase0/volatilite-horaire.md` (R48-0), protocole poussé avant
toute lecture.

Ce que la Phase 0 a tranché, et que ce module applique sans le rejouer :

- **la statistique est la moyenne de |r|** (A), et non la racine de la moyenne
  de r² : médiane des corrélations de rang entre moitiés 0,845 contre 0,742 ;
- **aucune moyenne signée n'est servie** : la direction par case ne tient pas
  hors échantillon (1 cotation sur 10 au seuil de 0,6, médiane 0,018) ;
- **la case se lit en HEURE LOCALE**, sur le décalage servi par la ligne : en
  UTC, le changement d'heure crée une case fantôme (8 cases contre 7 à New
  York, 10 contre 9 à Londres et Francfort) ;
- **le saut entre deux séances n'entre dans aucune case** : rapporté au |r| de
  la case d'ouverture, sa médiane va de 0,42 à 2,54 (au-dessus de 1 sur 7
  cotations sur 10) — le verser à l'ouverture la doublerait souvent ;
- **une case sous 40 observations est retirée et nommée** ;
- **la dernière case de la séance est NOMMÉE, jamais renormalisée** : New
  York 15:30, Londres 16:00, Francfort 17:00 couvrent 30 minutes et pèsent
  pourtant autant qu'une heure de milieu de séance (EOG 0,24 % contre 0,27 % à
  13:30). Sa durée se lirait sur le calendrier de la place, pas sur la ligne ;
  ce module ne la devine pas ;
- **la première séance de la fenêtre est écartée quand elle ne commence pas à
  l'ouverture** : la fenêtre de 5 mois s'ouvrait à 11:30 à New York et à 15:00
  à Sydney, et sa première barre aurait compté comme une ouverture.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Any

#: Profondeur et intervalle LUS : ceux de la Phase 0, sous le plafond MCP de
#: `/ohlcv` (5 mois, pire cas 188 099 octets sur AIXA.DE).
PERIOD = "5mo"
INTERVAL = "1h"

#: Protocole R48-0 §2 : une case n'est gardée qu'à 40 observations au moins.
MIN_OBSERVATIONS = 40

SHAPE_VERSION = "v1"

METHOD = (
    "Rendement d'une barre : ln(clôture / clôture de la barre précédente de la "
    "même séance), et ln(clôture / ouverture) pour la première barre de la "
    "séance. Case : l'heure LOCALE de début de la barre, lue sur le décalage "
    "servi. Valeur d'une case : la moyenne de |r|, en pourcentage par barre. "
    "Une amplitude, jamais un sens : aucune moyenne signée n'est servie, la "
    "direction par case ne tient pas hors échantillon (Phase 0 R48-0 : 1 "
    "cotation sur 10). Barres horaires de prix, NON ajustées des dividendes : "
    "un détachement tombe dans le saut entre deux séances, servi à part."
)

LAST_BUCKET_NOTE = (
    "La dernière case de la séance peut couvrir moins de 60 minutes (New York "
    "15:30, Londres 16:00, Francfort 17:00 : 30 minutes). Elle est servie "
    "telle quelle, jamais renormalisée, et sa durée n'est pas lue sur la ligne."
)


def _instant(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        moment = value
    elif isinstance(value, str):
        try:
            moment = datetime.fromisoformat(value)
        except ValueError:
            return None
    else:
        return None
    # Sans décalage, l'heure locale de la place n'est pas lisible : la ligne
    # ne peut entrer dans aucune case.
    return moment if moment.utcoffset() is not None else None


def _price(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) and number > 0 else None


def _pct(value: float) -> float:
    return round(value * 100, 4)


def intraday_volatility_profile(
    rows: Sequence[Mapping[str, Any]], *, last_in_progress: bool
) -> dict[str, Any]:
    """Le bloc servi, sur les barres horaires d'UNE cotation, dans l'ordre servi.

    `last_in_progress` : la dernière barre est nommée en cours par
    `partial_candles` (règle de seau de `/ohlcv`) ; elle est écartée et comptée.
    """
    usable_rows = list(rows)
    dropped_in_progress = 0
    if last_in_progress and usable_rows:
        usable_rows = usable_rows[:-1]
        dropped_in_progress = 1

    # (séance locale, case HH:MM, ouverture, clôture). Un prix illisible garde
    # sa place, pour que la barre suivante ne se rende pas sur une clôture
    # vieille de deux heures.
    bars: list[tuple[str, str, float | None, float | None]] = []
    unreadable = 0
    for row in usable_rows:
        moment = _instant(row.get("Datetime"))
        if moment is None:
            unreadable += 1
            continue
        bars.append(
            (
                moment.date().isoformat(),
                moment.strftime("%H:%M"),
                _price(row.get("Open")),
                _price(row.get("Close")),
            )
        )

    first_bucket_of: dict[str, str] = {}
    last_bucket_of: dict[str, str] = {}
    for day, bucket, _, _ in bars:
        first_bucket_of.setdefault(day, bucket)
        last_bucket_of[day] = bucket
    opening = (
        Counter(first_bucket_of.values()).most_common(1)[0][0]
        if first_bucket_of
        else None
    )

    # La première séance qui ne commence pas à l'ouverture est coupée par la
    # fenêtre : écartée entière, et nommée.
    incomplete_first: dict[str, Any] | None = None
    if bars:
        first_day = bars[0][0]
        if first_bucket_of[first_day] != opening:
            dropped = [b for b in bars if b[0] == first_day]
            incomplete_first = {
                "session": first_day,
                "first_bucket": first_bucket_of[first_day],
                "bars": len(dropped),
            }
            bars = [b for b in bars if b[0] != first_day]
            first_bucket_of.pop(first_day)
            last_bucket_of.pop(first_day)

    closing = (
        Counter(last_bucket_of.values()).most_common(1)[0][0]
        if last_bucket_of
        else None
    )

    by_bucket: dict[str, list[float]] = {}
    gaps: list[float] = []
    unusable = 0
    prev_day: str | None = None
    prev_close: float | None = None
    session_broken = False
    for day, bucket, open_, close in bars:
        new_session = day != prev_day
        if new_session:
            session_broken = False
        if open_ is None or close is None:
            unusable += 1
            # La barre suivante de la même séance n'a plus de clôture voisine.
            session_broken = True
            prev_day, prev_close = day, None
            continue
        if new_session:
            if prev_close is not None:
                gaps.append(abs(math.log(open_ / prev_close)))
            r: float | None = math.log(close / open_)
        elif session_broken or prev_close is None:
            r = None
            session_broken = False
        else:
            r = math.log(close / prev_close)
        if r is not None:
            by_bucket.setdefault(bucket, []).append(abs(r))
        else:
            unusable += 1
        prev_day, prev_close = day, close

    kept: list[dict[str, Any]] = []
    dropped_buckets: list[dict[str, Any]] = []
    for bucket in sorted(by_bucket):
        values = by_bucket[bucket]
        if len(values) < MIN_OBSERVATIONS:
            dropped_buckets.append(
                {"start": bucket, "n": len(values), "reason": "below_min_observations"}
            )
            continue
        kept.append(
            {
                "start": bucket,
                "n": len(values),
                "mean_abs_return_pct": _pct(sum(values) / len(values)),
                "is_opening": bucket == opening,
                "is_session_last": bucket == closing,
            }
        )

    sessions = sorted(first_bucket_of)
    return {
        "shape_version": SHAPE_VERSION,
        "statistic": "mean_abs_log_return",
        "unit": "pourcentage par barre",
        "timezone_basis": "heure locale de la place, lue sur le décalage servi",
        "interval": INTERVAL,
        "period": PERIOD,
        "window": {
            "first_session": sessions[0] if sessions else None,
            "last_session": sessions[-1] if sessions else None,
            "sessions": len(sessions),
        },
        "min_observations": MIN_OBSERVATIONS,
        "opening_bucket": opening,
        "session_last_bucket": closing,
        "session_last_bucket_note": LAST_BUCKET_NOTE,
        "buckets": kept,
        "buckets_dropped": dropped_buckets,
        "overnight_gap": {
            "n": len(gaps),
            "mean_abs_return_pct": _pct(sum(gaps) / len(gaps)) if gaps else None,
            "note": (
                "Saut entre la clôture d'une séance et l'ouverture de la "
                "suivante (nuit ou week-end) : il n'entre dans aucune case."
            ),
        },
        "excluded": {
            "in_progress_bar": dropped_in_progress,
            "incomplete_first_session": incomplete_first,
            "unreadable_timestamp_bars": unreadable,
            # Prix absent ou non positif, plus la barre qui le suit dans la
            # même séance : ni l'une ni l'autre n'a de rendement d'une heure.
            "bars_without_return": unusable,
        },
        "method": METHOD,
    }
