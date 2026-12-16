"""Séances des places — ouverte, en pause ou fermée maintenant (F11-1).

CONSTAT d'un calendrier publié, jamais une observation de la place : le calcul
est local (`exchange_calendars`), sans réseau, sans table, donc ni cron ni
`/health`.

CE QUE LA MESURE A TRANCHÉ (`docs/phase0/seances-places.md` §5)
---------------------------------------------------------------

**1. Neuf places, et aucune autre.** XNYS, XNAS, XTSE, XLON et XTKS : 119
fermetures publiées par leurs opérateurs, 119 au calendrier, séances courtes et
horaires identiques à la minute. XETR s'y ajoute en F11-0b-1 (§6) : l'annonce
« Final trading session on 30 December 2026 » fixe l'appel de clôture à 14:00,
l'heure du calendrier. XASX en F11-0b-2 (§7) : l'ASX passe en séance continue
entre 09:59:45 et 10:00:00 (tirage au sort), et la règle écrite avant la
relecture sert la FIN de la fenêtre, 10:00:00, l'heure du calendrier ; la
fenêtre est dite dans `opening_note`. XHKG en F11-0b-3 (§8) : 26 fermetures
publiées par HKEX, 26 au calendrier, quatre demi-journées à 12:00, pause
12:00–13:00 de la règle 501 (la séance « Extended Morning » de 12:00 à 13:00
ne vaut que pour quelques titres, règle 501A). XPAR en F11-0b-4 (§10), sur
arbitrage de Daoudi (#435, option B) : jours fermés recoupés 8 sur 8, mais la
clôture des 24 et 31 décembre (14:05 au calendrier) attend l'annexe d'Euronext ;
elle est servie avec sa mention dans `closing_note`. La dernière candidate est
dans `not_served` avec la cause, jamais avec un état : Séoul (un jour fermé par
KRX que le calendrier ouvre).

**2. La pause de midi est un état nommé** (`break`), pas « fermé » : Tokyo
11:30–12:30, Hong Kong 12:00–13:00. `next_open` de la bibliothèque saute la
reprise et rend l'ouverture du lendemain ; la reprise se lit donc sur
`session_break_end`.

**3. Hors des bornes du calendrier, `null` nommé.** Le calendrier s'arrête un an
après son chargement ; au-delà, « fermé » serait une affirmation sur un jour
qu'il ne couvre pas.

Sens des bornes (côté `left` de la bibliothèque) : la minute d'ouverture est
ouverte, la minute de clôture est fermée.
"""

from __future__ import annotations

from datetime import date, timedelta
from importlib.metadata import version
from typing import Any

import exchange_calendars as xcals
import pandas as pd

# Phase 0 §5 : les places dont C1 à C4 tiennent, dans l'ordre du tableau.
SERVED: dict[str, str] = {
    "XNYS": "New York (NYSE)",
    "XNAS": "New York (Nasdaq)",
    "XTSE": "Toronto",
    "XLON": "Londres",
    "XETR": "Francfort (Xetra)",
    "XTKS": "Tokyo",
    "XASX": "Sydney",
    "XHKG": "Hong Kong",
    "XPAR": "Paris (Euronext)",
}

# Phase 0 §7, règle R4 : une ouverture publiée comme fenêtre tirée au sort est
# dite avec l'heure servie, qui n'est pas une minute exacte de l'opérateur.
OPENING_NOTES: dict[str, str] = {
    "XASX": ("L'ASX passe en séance continue à 09:59:45 plus un tirage au sort de "
             "15 secondes : l'heure servie, 10:00:00, est la fin de cette fenêtre, "
             "l'instant à partir duquel l'ouverture est certaine."),
}

# Phase 0 §10 (arbitrage #435, option B de Daoudi) : une clôture que l'opérateur
# n'a pas encore publiée est servie avec l'heure du calendrier ET cette mention.
CLOSING_NOTES: dict[str, str] = {
    "XPAR": ("Les jours fermés de Paris sont recoupés avec Euronext, mais pas la clôture "
             "des 24 et 31 décembre 2026 : Euronext publiera ces heures dans une annexe de "
             "fin d'année, pas encore parue. L'heure servie, 14:05, vient du calendrier et "
             "n'est pas recoupée ; les horaires ordinaires (09:00-17:30) non plus."),
}

# Phase 0 §5 : l'écart qui les écarte, tel que mesuré ; F11-0b les relit.
NOT_SERVED: tuple[tuple[str, str, str, str], ...] = (
    ("XKRX", "Séoul", "holiday_list_differs",
     "KRX ferme 17 jours en 2026, le calendrier 16 : il ouvre le 17 juillet "
     "(sans libellé sur la page), fermé par l'opérateur."),
)

UNSCHEDULED_CLOSURES = (
    "Une fermeture imprévue (intempérie, deuil national, panne) n'est dans aucun "
    "calendrier publié d'avance : l'état servi est celui du calendrier, pas une "
    "observation de la place."
)


def recent_sessions(mic: str, today: date, days: int = 30) -> list[str]:
    """Dates de séance de la place autour d'aujourd'hui, de `days` jours avant à demain.

    Demain compris : à Sydney, la séance du lendemain a commencé avant minuit UTC.
    """
    found = xcals.get_calendar(mic).sessions_in_range(
        pd.Timestamp(today - timedelta(days=days)), pd.Timestamp(today + timedelta(days=1))
    )
    return [day.date().isoformat() for day in found]


def _iso(ts: pd.Timestamp | None, tz: Any) -> dict[str, str] | None:
    if ts is None or pd.isna(ts):
        return None
    return {"utc": ts.tz_convert("UTC").isoformat(), "local": ts.tz_convert(tz).isoformat()}


def _session(cal: Any, day: pd.Timestamp) -> dict[str, Any]:
    return {
        "date": day.date().isoformat(),
        "open": _iso(cal.session_open(day), cal.tz),
        "close": _iso(cal.session_close(day), cal.tz),
        "break_start": _iso(cal.session_break_start(day), cal.tz),
        "break_end": _iso(cal.session_break_end(day), cal.tz),
        "early_close": bool(day in cal.early_closes),
        "late_open": bool(day in cal.late_opens),
    }


def _place(mic: str, name: str, now: pd.Timestamp) -> dict[str, Any]:
    cal = xcals.get_calendar(mic)
    local = now.tz_convert(cal.tz)
    day = pd.Timestamp(local.date())
    base: dict[str, Any] = {
        "exchange": mic,
        "name": name,
        "timezone": str(cal.tz),
        "local_time": local.isoformat(),
        "opening_note": OPENING_NOTES.get(mic),
        "closing_note": CLOSING_NOTES.get(mic),
        "calendar_bounds": {"first_session": cal.first_session.date().isoformat(),
                            "last_session": cal.last_session.date().isoformat()},
    }
    # `last_session` est une séance : tout jour en deçà a sa séance suivante.
    if not cal.first_session <= day <= cal.last_session:
        return {**base, "status": None, "closed_reason": None, "next_change": None,
                "session": None, "unavailable_reason": "outside_calendar_bounds"}

    if cal.is_session(day):
        open_, close = cal.session_open(day), cal.session_close(day)
        bs, be = cal.session_break_start(day), cal.session_break_end(day)
        if now < open_:
            status, reason, target, nxt = "closed", "before_open", day, ("open", open_)
        elif now >= close:
            if day == cal.last_session:
                return {**base, "status": "closed", "closed_reason": "after_close",
                        "next_change": None, "session": None,
                        "unavailable_reason": "outside_calendar_bounds"}
            target = cal.next_session(day)
            status, reason, nxt = "closed", "after_close", ("open", cal.session_open(target))
        elif not pd.isna(bs) and bs <= now < be:
            status, reason, target, nxt = "break", None, day, ("open", be)
        elif not pd.isna(bs) and now < bs:
            status, reason, target, nxt = "open", None, day, ("break", bs)
        else:
            status, reason, target, nxt = "open", None, day, ("closed", close)
    else:
        target = cal.date_to_session(day, direction="next")
        status = "closed"
        reason = "weekend" if day.dayofweek >= 5 else "holiday"
        nxt = ("open", cal.session_open(target))

    return {
        **base,
        "status": status,
        "closed_reason": reason,
        "next_change": {"to": nxt[0], "at": _iso(nxt[1], cal.tz)},
        "session": _session(cal, target),
        "unavailable_reason": None,
    }


def compute_sessions(now: pd.Timestamp) -> dict[str, Any]:
    """L'état des places servies à l'instant `now` (avec fuseau)."""
    if now.tzinfo is None:
        raise ValueError("instant sans fuseau : préciser Z ou un décalage")
    now = now.tz_convert("UTC")
    return {
        "as_of": now.isoformat(),
        "exchanges": [_place(mic, name, now) for mic, name in SERVED.items()],
        "not_served": [
            {"exchange": mic, "name": name, "reason": reason, "reason_text": text}
            for mic, name, reason, text in NOT_SERVED
        ],
        "scope": "séance continue régulière ; enchères d'ouverture et de clôture exclues",
        "unscheduled_closures": UNSCHEDULED_CLOSURES,
        "calendar": {
            "library": "exchange_calendars",
            "version": version("exchange_calendars"),
            "verified_in": "docs/phase0/seances-places.md",
        },
    }
