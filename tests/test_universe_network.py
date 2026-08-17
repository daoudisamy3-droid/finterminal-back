"""Test réseau unique de la couche universe : téléchargement réel.

PORTÉE VOLONTAIREMENT RESTREINTE À `ENX.csv` (969 octets, la plus petite place
du dataset). Le dossier `database/equities` pèse 93 Mo répartis sur 85 CSV :
les rapatrier dans la suite de tests la rendrait lente et dépendante d'un gros
transfert réseau, sans rien prouver de plus. Ce test valide le chemin complet —
résolution de la liste via l'API GitHub, téléchargement raw, parsing, validation
de schéma — contre la vraie source. La couverture fonctionnelle (filtres,
pagination, peers, rejets) est assurée hors ligne sur `universe_sample.csv`.
"""

from __future__ import annotations

import httpx
import pytest

from app.models.universe import EXPECTED_COLUMNS
from scripts.refresh_universe import (
    HTTP_TIMEOUT,
    list_equity_files,
    parse_csv,
)

pytestmark = pytest.mark.network


def test_telechargement_reel_dun_fichier_du_dataset():
    with httpx.Client(
        timeout=HTTP_TIMEOUT,
        follow_redirects=True,
        headers={"User-Agent": "FinTerminal/tests"},
    ) as client:
        files = list_equity_files(client)
        assert len(files) > 50, "database/equities doit contenir des dizaines de CSV"

        cible = next((f for f in files if f["name"] == "ENX.csv"), None)
        assert cible is not None, "ENX.csv a disparu du dataset amont"

        resp = client.get(cible["download_url"])
        resp.raise_for_status()
        frame = parse_csv(resp.text, cible["name"])

    for column in EXPECTED_COLUMNS:
        assert column in frame.columns
    assert len(frame) > 0
    assert frame["symbol"].notna().all()
    assert frame["symbol"].is_unique
