"""Fiche d'ordre — la séance de la place (lot 8b-2).

CONSTAT, jamais conseil : la place est-elle ouverte ce jour-là, à quelle heure
ouvre-t-elle et ferme-t-elle, et la clôture est-elle anticipée. Rien de plus.

TROIS DÉCISIONS QUE LA MESURE A IMPOSÉES (`docs/phase0/fiche-ordre.md` §4)
----------------------------------------------------------------------

**1. Les cinq places mesurées, et aucune autre.** XETR, XNYS, XNAS, XLON et
XTSE couvrent le portefeuille et la référence, et chacune a été recoupée sur
deux séances témoins (Thanksgiving 2026-11-26 et le 24 décembre).
`exchange_calendars` en connaît une soixantaine ; servir une place jamais
recoupée serait affirmer un calendrier qu'on n'a pas lu.

**2. La place est donnée, jamais devinée.** Un ticker sans suffixe peut coter
sur XNYS comme sur XNAS, et les deux n'ont pas le même code ; la fiche ne
déduit pas la place du symbole.

**3. Au-delà des bornes du calendrier, `null` nommé, jamais « fermé ».** Chaque
calendrier s'arrête un an après son chargement (`last_session` = 2027-11-09
mesuré le 2026-11-09). Une date hors bornes sort en erreur dans la
bibliothèque ; ici elle sort en `session: null` avec `outside_calendar_bounds`
et les bornes, parce que « fermé » serait une affirmation sur un jour que le
calendrier ne couvre pas.
"""

from __future__ import annotations

from datetime import date
from typing import Any

import exchange_calendars as xcals
import pandas as pd

# Phase 0 §4 : les cinq places recoupées le 2026-11-09.
SUPPORTED_EXCHANGES = ("XETR", "XNYS", "XNAS", "XLON", "XTSE")


def _iso(ts: pd.Timestamp, tz: Any) -> dict[str, str]:
    return {"utc": ts.tz_convert("UTC").isoformat(), "local": ts.tz_convert(tz).isoformat()}


def compute_session(exchange: str | None, on: date) -> dict[str, Any]:
    """La séance de `exchange` le jour `on`, ou la suivante si `on` est fermé."""
    if exchange is None:
        return {"exchange": None, "date": on.isoformat(), "session": None,
                "unavailable_reason": "no_exchange"}
    if exchange not in SUPPORTED_EXCHANGES:
        # La route refuse en 422 avant d'arriver ici ; garde pour l'appel direct.
        raise ValueError(f"place non recoupée : {exchange}")

    cal = xcals.get_calendar(exchange)
    day = pd.Timestamp(on)
    bounds = {"first_session": cal.first_session.date().isoformat(),
              "last_session": cal.last_session.date().isoformat()}
    base = {"exchange": exchange, "timezone": str(cal.tz), "date": on.isoformat(),
            "calendar_bounds": bounds}
    # `last_session` est une séance : tout jour en deçà a sa séance suivante.
    if not cal.first_session <= day <= cal.last_session:
        return {**base, "is_session": None, "session": None,
                "unavailable_reason": "outside_calendar_bounds"}

    is_session = bool(cal.is_session(day))
    session = day if is_session else cal.date_to_session(day, direction="next")
    return {
        **base,
        "is_session": is_session,
        "session": {
            "date": session.date().isoformat(),
            "open": _iso(cal.session_open(session), cal.tz),
            "close": _iso(cal.session_close(session), cal.tz),
            "early_close": bool(session in cal.early_closes),
        },
        "unavailable_reason": None,
    }
