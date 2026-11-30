"""Lot 24-1b : retrouver dans le journal les appels qu'un dossier cite.

Sans colonne ajoutée : le journal garde déjà le corps en texte exact (23-1), et
l'empreinte canonique se recalcule à la relecture. Le témoin est celui de 24-1
(`docs/phase0/dossier-transport-temoin.json`) : `2200.0` servi, `2200` reçu.
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

from app.services.canonical_json import canonical_sha256
from scripts.find_dossier_calls import cited_calls, main, match, window

WITNESS = json.loads(
    (Path(__file__).resolve().parents[1] / "docs" / "phase0" / "dossier-transport-temoin.json").read_text(
        encoding="utf-8"
    )
)
RECEIVED_BODY = json.loads(WITNESS["text"])["body"]
# Les octets que l'API sert : les flottants gardent leur point.
SERVED = json.dumps(RECEIVED_BODY, separators=(",", ":"), ensure_ascii=False).replace(":2200,", ":2200.0,")
SHA = canonical_sha256(RECEIVED_BODY)


def _call(**over) -> dict:
    call = {
        "tool": "goal_simulator",
        "arguments": {},
        "called_at": "2026-12-01T06:00:01.250Z",
        "received_at": "2026-12-01T06:00:02Z",
        "http_status": 200,
        "body_canonical_sha256": SHA,
        "unavailable_reason": None,
    }
    call.update(over)
    return call


def test_le_temoin_servi_n_a_pas_les_octets_recus_mais_la_meme_empreinte():
    assert ":2200.0," in SERVED
    received = json.dumps(RECEIVED_BODY, separators=(",", ":"), ensure_ascii=False)
    assert hashlib.sha256(SERVED.encode()).hexdigest() != hashlib.sha256(received.encode()).hexdigest()
    (found,) = match(cited_calls({"calls": [_call()]}), [(7, SERVED)])
    assert found["journal_ids"] == [7]


def test_deux_reponses_identiques_rendent_les_deux_lignes():
    (found,) = match(cited_calls({"calls": [_call()]}), [(7, SERVED), (9, SERVED)])
    assert found["journal_ids"] == [7, 9]


def test_une_ligne_sans_corps_ou_non_json_n_est_pas_une_preuve():
    (found,) = match(cited_calls({"calls": [_call()]}), [(1, None), (2, "<html>"), (3, '{"autre":1}')])
    assert found["journal_ids"] == []


def test_un_lot_de_titres_se_cherche_symbole_par_symbole():
    batch = _call(
        tool="tickers_batch",
        http_status=None,
        body_canonical_sha256=None,
        items=[
            {"symbol": "RIO", "http_status": 200, "body_canonical_sha256": SHA},
            {"symbol": "ZZZZ", "http_status": 404, "body_canonical_sha256": None},
        ],
    )
    cited = cited_calls({"calls": [batch]})
    assert [(c["tool"], c["symbol"], c["sha256"]) for c in cited] == [
        ("tickers_batch", "RIO", SHA),
        ("tickers_batch", "ZZZZ", None),
    ]
    assert [c["journal_ids"] for c in match(cited, [(4, SERVED)])] == [[4], []]


def test_la_fenetre_couvre_les_appels_avec_cinq_minutes_de_marge():
    dossier = {"calls": [_call(), _call(called_at="2026-12-01T06:03:00Z", received_at="2026-12-01T06:03:09Z")]}
    assert window(dossier) == (
        datetime(2026, 12, 1, 5, 55, 1, 250000, tzinfo=UTC),
        datetime(2026, 12, 1, 6, 8, 9, tzinfo=UTC),
    )


def test_sans_aucune_heure_la_fenetre_est_absente():
    assert window({"calls": [_call(called_at=None, received_at=None)]}) is None


def test_un_dossier_illisible_sort_en_2(tmp_path):
    assert main([str(tmp_path / "absent.json")]) == 2
    bad = tmp_path / "bad.json"
    bad.write_text("pas du json", encoding="utf-8")
    assert main([str(bad)]) == 2


def test_sans_base_la_sortie_est_3(tmp_path, monkeypatch):
    from app.db import database as db_module

    monkeypatch.setattr(db_module, "engine", None)
    path = tmp_path / "d.json"
    path.write_text(json.dumps({"calls": [_call()]}), encoding="utf-8")
    assert main([str(path)]) == 3
