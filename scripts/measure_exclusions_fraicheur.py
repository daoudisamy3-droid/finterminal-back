"""D101 : l'âge du bloc `exclusions` de `/health`, par `max` et par `min`.

Rejouable hors réseau sur le gel `docs/phase0/exclusions-fraicheur.json`.
Aucune écriture. Sortie sans accent : la console du poste est en cp1252.
"""

from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

from app import config
from app.services.exclusion_sources import SOURCE_KEYS

FREEZE = Path(__file__).resolve().parents[1] / "docs" / "phase0" / "exclusions-fraicheur.json"


def main() -> int:
    data = json.loads(FREEZE.read_text(encoding="utf-8"))
    today = date.fromisoformat(data["read_on"])
    threshold = config.FRESHNESS_MAX_AGE_DAYS["exclusions"]
    ages = {
        s["source"]: (today - date.fromisoformat(s["checked_on"])).days
        for s in data["sources"]
    }
    print(f"seuil {threshold} j ; {len(ages)} sources servies, {len(SOURCE_KEYS)} dans le code")
    print(f"hors du code : {sorted(set(ages) - set(SOURCE_KEYS)) or 'aucune'}")
    print(f"sans date : {sorted(set(SOURCE_KEYS) - set(ages)) or 'aucune'}")
    print(f"age par max(checked_on) : {min(ages.values())} j (servi : {data['health_exclusions']['age_days']} j)")
    print(f"age par min(checked_on) : {max(ages.values())} j")
    for source, age in sorted(ages.items()):
        if age > threshold:
            print(f"en retard : {source}, {age} j")
    return 0


if __name__ == "__main__":
    sys.exit(main())
