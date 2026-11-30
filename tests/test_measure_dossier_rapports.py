"""Lot 24-0 : la règle qui retrouve l'empreinte du journal depuis le texte reçu.

Sur le panel de la Phase 0 (`docs/phase0/dossier-rapports.md` §2) : 267 sur
267. Ces tests épinglent la règle et son témoin sur des corps choisis pour les
pièges mesurés (accents, flottants, imbrication), sans réseau ni base.
"""

from __future__ import annotations

import asyncio
import hashlib

import pytest

from scripts.measure_dossier_rapports import _measure_one, check_sources, client_recompute

PIEGES = [
    {"société": "Nestlé", "prix": 0.1, "petit": 1e-07, "grand": 12345678901234567890},
    [{"a": [1, 2.5, None, True]}, {"ε": "→ €"}],
    {"vide": {}, "liste": [], "négatif": -0.0},
]


@pytest.mark.parametrize("body", PIEGES)
def test_le_redacteur_retrouve_l_empreinte_du_journal(body):
    row = asyncio.run(_measure_one("piege", body))
    assert row["status"] == "match"
    assert row["journal_sha256_visible"] is False
    assert row["envelope_keys"] == ["body", "http_status"]


def test_le_temoin_echoue_sinon_la_regle_ne_prouve_rien():
    row = asyncio.run(_measure_one("piege", PIEGES[0]))
    assert row["witness_differs"] is True


def test_une_erreur_n_a_pas_de_corps_a_hacher():
    assert client_recompute('{"http_status": 404, "error": "out_of_coverage"}') is None


def test_un_nan_est_exclu_et_nomme():
    row = asyncio.run(_measure_one("nan", {"x": float("nan")}))
    assert row == {"file": "nan", "status": "excluded", "reason": "nan_refused_by_starlette"}


def test_les_sources_deposees_n_ont_pas_bouge():
    assert check_sources() == []


def test_empreinte_attendue_est_celle_des_octets_starlette():
    # Starlette : ensure_ascii=False, separators compacts.
    served = '{"société":"Nestlé"}'.encode("utf-8")
    text = '{\n  "http_status": 200,\n  "body": {\n    "société": "Nestlé"\n  }\n}'
    assert client_recompute(text) == hashlib.sha256(served).hexdigest()
