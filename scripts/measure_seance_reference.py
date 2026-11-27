"""D50 : combien de jours la « séance de référence » servie n'en était pas une.

Hors réseau et rejouable : compare, à 17:00 New York chaque jour d'une année,
la date de l'horloge (`last_closed_session_date`) et celle du calendrier XNYS
(`valuation.current_session`).

    python -m scripts.measure_seance_reference [annee]
"""

from __future__ import annotations

import sys
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import exchange_calendars as xcals

from app.services.risk import last_closed_session_date
from app.services.valuation import current_session


def main(year: int) -> int:
    calendar = xcals.get_calendar("XNYS")
    day, not_sessions, differing, total = date(year, 1, 1), [], 0, 0
    while day.year == year:
        instant = datetime.combine(day, time(17, 0), tzinfo=ZoneInfo("America/New_York"))
        clock = last_closed_session_date(instant)
        total += 1
        if not calendar.is_session(clock.isoformat()):
            not_sessions.append(clock)
        differing += clock != current_session(instant)
        day += timedelta(days=1)
    weekends = sum(d.weekday() >= 5 for d in not_sessions)
    print(f"annee {year}, {total} jours a 17:00 New York")
    print(f"horloge : {len(not_sessions)} dates sans seance "
          f"({weekends} en week-end, {len(not_sessions) - weekends} feries)")
    print("feries rendus : "
          + ", ".join(d.isoformat() for d in not_sessions if d.weekday() < 5))
    print(f"jours ou horloge et calendrier different : {differing}")
    return 0


if __name__ == "__main__":
    sys.exit(main(int(sys.argv[1]) if len(sys.argv) > 1 else 2026))
