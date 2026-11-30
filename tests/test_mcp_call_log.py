"""Lot 23-1 — le journal des appels MCP, sans base : la ligne écrite et le relais inchangé.

L'écriture réelle, l'empreinte recalculée en SQL et le refus d'UPDATE se
testent sur Postgres (`tests/test_mcp_call_log_pg.py`).
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
from typing import Any

from fastapi import FastAPI
from starlette.responses import Response

from app import mcp_server
from app.mcp_server import PAYLOAD_LIMIT_BYTES, relay_get
from app.services import mcp_call_log as log


def test_l_empreinte_et_le_corps_sont_ceux_des_octets_servis():
    content = '{"symbol":"RIO","label":"Marché"}'.encode("utf-8")
    row = log.row_values("/api/v1/x", {"years": 5}, 200, content, transported=True)
    assert row == {
        "path": "/api/v1/x",
        "params": '{"years":5}',
        "http_status": 200,
        "bytes": len(content),
        "sha256": hashlib.sha256(content).hexdigest(),
        "body": content.decode("utf-8"),
    }
    # Le corps n'est jamais réencodé : l'empreinte se recalcule sur lui.
    assert hashlib.sha256(row["body"].encode("utf-8")).hexdigest() == row["sha256"]


def test_sans_parametre_la_colonne_est_nulle_pas_vide():
    assert log.params_text(None) is None
    assert log.params_text({}) is None
    assert log.params_text({"q": "société"}) == '{"q":"société"}'


def test_une_reponse_refusee_garde_taille_et_empreinte_pas_le_corps():
    content = b'{"d":"' + b"x" * 300_000 + b'"}'
    row = log.row_values("/gros", None, 200, content, transported=False)
    assert row["body"] is None
    assert row["bytes"] == len(content)
    assert row["sha256"] == hashlib.sha256(content).hexdigest()


def test_un_corps_que_postgres_refuserait_n_est_pas_garde():
    """`text` refuse le caractère nul et l'UTF-8 invalide : l'empreinte reste."""
    assert log.body_text(b'{"a":"\x00"}', transported=True) is None
    assert log.body_text(b"\xff\xfe", transported=True) is None
    # L'échappement JSON `\u0000`, lui, est du texte ordinaire.
    assert log.body_text(b'{"a":"\\u0000"}', transported=True) == '{"a":"\\u0000"}'


def test_sans_base_aucun_journal_et_aucune_erreur(monkeypatch, caplog):
    monkeypatch.setattr(log.db_module, "AsyncSessionLocal", None)
    monkeypatch.setattr(log, "_absence_reported", False)
    with caplog.at_level(logging.INFO, logger=log.logger.name):
        for _ in range(3):
            asyncio.run(log.record("/x", None, 200, b"{}", transported=True))
    assert [r.message for r in caplog.records] == ["Journal MCP désactivé : DATABASE_URL absente"]


def test_une_ecriture_qui_echoue_se_dit_et_ne_leve_pas(caplog):
    def broken_factory():
        raise ConnectionError("base coupée")

    with caplog.at_level(logging.ERROR, logger=log.logger.name):
        asyncio.run(
            log.record("/x", None, 200, b"{}", transported=True, session_factory=broken_factory)
        )
    (record,) = caplog.records
    assert record.levelno == logging.ERROR
    assert "/x" in record.message and hashlib.sha256(b"{}").hexdigest() in record.message
    assert "base coupée" in record.message


def _app(content: bytes, status: int = 200) -> FastAPI:
    app = FastAPI()

    @app.get("/r")
    async def r() -> Any:
        return Response(content=content, status_code=status, media_type="application/json")

    return app


def _captured(monkeypatch) -> list[tuple]:
    calls: list[tuple] = []

    async def fake_record(path, params, http_status, content, *, transported):
        calls.append((path, params, http_status, content, transported))

    monkeypatch.setattr(log, "record", fake_record)
    return calls


def test_le_relais_inscrit_chaque_appel_avec_les_octets_servis(monkeypatch):
    calls = _captured(monkeypatch)
    content = '{"source":"sec","note":"été"}'.encode("utf-8")
    payload = asyncio.run(relay_get("/r", params={"years": 3}, app=_app(content)))
    assert payload == {"http_status": 200, "body": {"source": "sec", "note": "été"}}
    assert calls == [("/r", {"years": 3}, 200, content, True)]


def test_une_erreur_http_est_inscrite_avec_son_statut(monkeypatch):
    calls = _captured(monkeypatch)
    content = b'{"error":"out_of_coverage","detail":"x"}'
    payload = asyncio.run(relay_get("/r", app=_app(content, 404)))
    assert payload == {"http_status": 404, "error": "out_of_coverage", "detail": "x"}
    assert calls[0][2] == 404 and calls[0][4] is True


def test_une_reponse_au_dessus_du_plafond_est_inscrite_non_transportee(monkeypatch):
    calls = _captured(monkeypatch)
    content = b'{"d":"' + b"x" * PAYLOAD_LIMIT_BYTES + b'"}'
    payload = asyncio.run(relay_get("/r", app=_app(content)))
    assert payload["error"] == "payload_too_large"
    assert calls[0][3] == content and calls[0][4] is False


def test_un_journal_en_panne_ne_change_pas_la_reponse(monkeypatch):
    """23-0 §2.4 : le journal n'est pas une porte."""

    def broken_factory():
        raise ConnectionError("base coupée")

    monkeypatch.setattr(log.db_module, "AsyncSessionLocal", broken_factory)
    content = b'{"source":"yfinance","data":[1,2]}'
    assert asyncio.run(relay_get("/r", app=_app(content))) == {
        "http_status": 200,
        "body": {"source": "yfinance", "data": [1, 2]},
    }


def test_le_module_de_transport_n_importe_pas_sqlalchemy_au_chargement():
    """L'import du journal est paresseux, dans `relay_get` seulement."""
    source = open(mcp_server.__file__, encoding="utf-8").read()
    head = source.split("async def relay_get", 1)[0]
    assert "mcp_call_log" not in head
