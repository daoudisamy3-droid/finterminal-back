"""Réserves de pétrole et de gaz des États — la photo de 2021 du Factbook (R149-5d, lot P25).

Un jeu **statique** : `app/data/etats_petrole_gaz.json`, écrit une seule fois par
`scripts/build_etats_petrole_gaz.py` à partir de la copie JSON du Factbook de la
CIA, fermé depuis février 2026 (mesure : `docs/phase0/etats-petrole-gaz.md`).
Rien ne se rafraîchit : ni job, ni service Railway, ni entrée dans `/health`.
Le module ne fait aucun appel réseau.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

SOURCE = "cia_factbook"
ATTRIBUTION = "Source : CIA World Factbook (domaine public), fermé en février 2026 ; copie JSON factbook/factbook.json"

_PATH = Path(__file__).resolve().parent.parent / "data" / "etats_petrole_gaz.json"


@lru_cache(maxsize=1)
def dataset() -> dict[str, Any]:
    return json.loads(_PATH.read_text(encoding="utf-8"))
