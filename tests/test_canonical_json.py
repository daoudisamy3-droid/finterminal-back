"""Lot 24-1 : la forme canonique RFC 8785 et son empreinte.

Les nombres et l'ordre des clés sont les vecteurs de la RFC 8785 (annexe B
pour les nombres, §3.2.3 pour le tri) ; le témoin réel est l'appel
`goal_simulator` reçu par le connecteur claude.ai le 2026-11-30
(`docs/phase0/dossier-transport-temoin.json`), rejoué par la vraie route.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import struct
from pathlib import Path

import httpx
import pytest

from app.services.canonical_json import canonical, canonical_sha256
from scripts.measure_dossier_rapports import client_recompute

WITNESS = Path(__file__).resolve().parents[1] / "docs" / "phase0" / "dossier-transport-temoin.json"

# RFC 8785, annexe B : motif IEEE 754 → texte attendu.
RFC_NUMBERS = [
    ("0000000000000000", "0"),
    ("8000000000000000", "0"),
    ("0000000000000001", "5e-324"),
    ("8000000000000001", "-5e-324"),
    ("7fefffffffffffff", "1.7976931348623157e+308"),
    ("ffefffffffffffff", "-1.7976931348623157e+308"),
    ("4340000000000000", "9007199254740992"),
    ("c340000000000000", "-9007199254740992"),
    ("4430000000000000", "295147905179352830000"),
    ("44b52d02c7e14af5", "9.999999999999997e+22"),
    ("44b52d02c7e14af6", "1e+23"),
    ("44b52d02c7e14af7", "1.0000000000000001e+23"),
    ("444b1ae4d6e2ef4e", "999999999999999700000"),
    ("444b1ae4d6e2ef4f", "999999999999999900000"),
    ("444b1ae4d6e2ef50", "1e+21"),
    ("3eb0c6f7a0b5ed8c", "9.999999999999997e-7"),
    ("3eb0c6f7a0b5ed8d", "0.000001"),
    ("41b3de4355555553", "333333333.3333332"),
    ("41b3de4355555554", "333333333.33333325"),
    ("41b3de4355555555", "333333333.3333333"),
    ("41b3de4355555556", "333333333.3333334"),
    ("41b3de4355555557", "333333333.33333343"),
    ("becbf647612f3696", "-0.0000033333333333333333"),
    ("43143ff3c1cb0959", "1424953923781206.2"),
]


@pytest.mark.parametrize(("bits", "expected"), RFC_NUMBERS)
def test_les_nombres_suivent_la_rfc(bits, expected):
    value = struct.unpack(">d", bytes.fromhex(bits))[0]
    assert canonical(value) == expected


def test_un_flottant_a_partie_entiere_s_ecrit_comme_l_entier():
    # Le cas mesuré : Python sert `2200.0`, le connecteur rend `2200`.
    assert canonical(2200.0) == canonical(2200) == "2200"
    assert canonical_sha256({"x": 2200.0}) == canonical_sha256({"x": 2200})


def test_les_cles_se_trient_par_unites_utf16():
    # RFC 8785 §3.2.3 : l'émoji (paire de substitution) passe avant U+FB33.
    value = {"€": 1, "\r": 2, "דּ": 3, "1": 4, "😀": 5, "\x80": 6, "ö": 7}
    keys = list(json.loads(canonical(value)))
    assert keys == ["\r", "1", "\x80", "ö", "€", "😀", "דּ"]


def test_l_ordre_des_cles_reçues_ne_compte_pas():
    # JavaScript remet les clés entières en tête : 228 objets sur 228 reçus.
    assert canonical_sha256({"b": 1, "10": 2, "2": 3}) == canonical_sha256({"2": 3, "10": 2, "b": 1})


def test_les_chaines_et_les_litteraux():
    assert canonical({"a": "é\n\"\\\x01", "b": [True, False, None]}) == '{"a":"é\\n\\"\\\\\\u0001","b":[true,false,null]}'


def test_nan_refuse():
    with pytest.raises(ValueError):
        canonical(float("nan"))


def test_le_temoin_reel_la_regle_24_0_rate_la_forme_canonique_retrouve():
    from app.main import app

    witness = json.loads(WITNESS.read_text(encoding="utf-8"))

    async def served() -> bytes:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://t") as client:
            return (await client.get("/api/v1/goal/simulate", params=witness["route_params"])).content

    raw = asyncio.run(served())
    received = json.loads(witness["text"])
    assert json.loads(raw) == received["body"]
    assert b"2200.0" in raw and "2200.0" not in witness["text"]
    assert client_recompute(witness["text"]) is not None
    assert client_recompute(witness["text"]) != hashlib.sha256(raw).hexdigest()
    assert canonical_sha256(received["body"]) == canonical_sha256(json.loads(raw))
