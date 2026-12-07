"""Historique amputé par la source : le reconnaître, pour le refuser en le nommant.

D134, mesuré le 2026-12-07 (`docs/phase0/division-historique.md`) : la veille et
le jour d'une division d'actions, Yahoo ne rend plus qu'une à sept lignes
quotidiennes ou hebdomadaires d'un titre américain, en 200. Le mensuel reste
entier : c'est lui qui prouve l'amputation. Règle mesurée sur 208 titres, 14
amputés sur 14 reconnus, aucun faux positif sur 174 séries entières.

Aucune division n'est supposée ici : la règle ne regarde que des bougies. La
cause se lit ensuite au calendrier (`split_near`).
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import date, datetime, time, timedelta, timezone
from typing import Any

from app.services.ohlcv_intervals import relative_window_start

#: Intervalles amputés à la mesure, et jours de semaine que couvre une bougie.
#: Le mensuel et l'horaire étaient entiers.
WEEKDAYS_PER_CANDLE = {"1d": 1, "1wk": 5}

#: En dessous, une série courte ne se distingue pas d'une série entière.
MIN_WEEKDAYS = 20

#: Une fenêtre plus courte ne contient pas toujours un mois civil clos : la
#: preuve se fait alors sur trois mois.
PROOF_PERIOD = "3mo"
PROOF_DAYS = 90

#: Où chercher la division autour du jour de lecture : quatre jours devant (la
#: veille d'un lundi est un vendredi, plus un férié), quatorze derrière
#: (`RLYB`, encore amputé quatorze jours après la sienne).
SPLIT_DAYS_BEFORE = 14
SPLIT_DAYS_AFTER = 4


def weekdays(start: date, end: date) -> int:
    """Jours de semaine de `[start, end[`."""
    return sum((start + timedelta(n)).weekday() < 5 for n in range((end - start).days))


def expected_start(period: str, first_trade: Any, today: date) -> date | None:
    """Début attendu : celui de la période, ou la première cotation si plus récente."""
    start = date(today.year, 1, 1) if period == "ytd" else None
    if start is None and period != "max":
        noon = datetime.combine(today, time(12), tzinfo=timezone.utc)
        start = relative_window_start(period, now=noon)
    if isinstance(first_trade, (int, float)) and not isinstance(first_trade, bool):
        # Pas `fromtimestamp` : il lève sous Windows avant 1970 (indices).
        listed = date(1970, 1, 1) + timedelta(seconds=first_trade)
        start = listed if start is None else max(start, listed)
    return start


def looks_truncated(
    closes: Sequence[date], start: date | None, today: date, interval: str
) -> bool:
    """Soupçon, sans requête : moins de la moitié des bougies attendues."""
    if interval not in WEEKDAYS_PER_CANDLE:
        return False
    if start is None:
        return not closes
    expected = weekdays(start, today)
    return expected >= MIN_WEEKDAYS and (
        2 * len(closes) * WEEKDAYS_PER_CANDLE[interval] < expected
    )


def proves_truncation(
    closes: Iterable[date],
    monthly: Iterable[tuple[date, float | None]],
    start: date,
    today: date,
    interval: str,
) -> bool:
    """Preuve : un mois civil clos a été échangé, et il manque à la série.

    `monthly` : `(début du mois, volume)`. Un volume nul ou absent ne prouve
    rien : le mois d'un titre sans échange peut légitimement être vide.
    """
    days = list(closes)
    for stamp, volume in monthly:
        month = stamp.replace(day=1)
        following = (month + timedelta(days=32)).replace(day=1)
        if month < start or following > today or not volume:
            continue
        inside = sum(month <= d < following for d in days)
        if 2 * inside * WEEKDAYS_PER_CANDLE[interval] < weekdays(month, following):
            return True
    return False


def split_near(splits: Iterable[dict[str, Any]], symbol: str, today: date) -> dict[str, Any] | None:
    """La ligne du calendrier de ce titre la plus proche d'aujourd'hui, ou `None`."""
    mine = [
        s
        for s in splits
        if s.get("symbol") == symbol and s.get("payable_on") and s.get("ratio") is not None
    ]
    return min(
        mine, key=lambda s: abs(date.fromisoformat(s["payable_on"]) - today), default=None
    )


def describe(
    symbol: str, received: int, start: date, split: dict[str, Any] | None, calendar_read: bool
) -> str:
    """Le message servi. Il ne cite une division que si le calendrier la porte."""
    text = (
        f"L'historique de {symbol} existe mais la source n'en rend que {received} "
        f"bougie(s) depuis le {start:%d/%m/%Y} : aucune série n'est servie plutôt "
        "qu'une série amputée."
    )
    if split is not None:
        when = date.fromisoformat(split["payable_on"])
        return (
            f"{text} Division d'actions de {split['new_shares']:g} pour "
            f"{split['old_shares']:g} datée du {when:%d/%m/%Y} au calendrier de Yahoo. "
            "Mesuré le 07/12/2026 : l'historique manque la veille et le jour d'une "
            "division, et il est revenu à la séance suivante."
        )
    if calendar_read:
        return f"{text} Aucune division proche au calendrier de Yahoo : cause non établie."
    return f"{text} Calendrier des divisions illisible : cause non établie."
