"""R124 — la note du livre fictif que rend le carnet marimo, et ses garde-fous.

Le module de la note est en bibliothèque standard : ces tests tournent dans la
suite du back, sans marimo installé.
"""

import re
from datetime import datetime, timezone
from pathlib import Path

from app.services.fund_book import build_book_payload
from recherche.note_livre import EN_TETE_CLE, lire_gel, rediger_note

RACINE = Path(__file__).resolve().parent.parent
GEL = RACINE / "docs" / "phase0" / "r124-fund-book-2026-12-28.json"
LU_LE = datetime(2026, 12, 28, 20, 40, tzinfo=timezone.utc)


def _reponse(data):
    return {"source": "fund_book", "data": data, "family": "fund"}


def test_la_note_du_livre_vide_dit_qu_il_est_vide_et_ne_fabrique_aucun_total():
    note = rediger_note(lire_gel(GEL), LU_LE, "gel")
    assert "au 28/12/2026" in note
    assert "Rédigée le 28/12/2026 à 20:40 UTC" in note
    assert "`GET /api/v1/fund/book`" in note
    assert "aucune ligne" in note
    # Totaux nuls servis à `null` : « — », jamais « 0,00 ».
    assert "| 0 | 0 | 0 | — | — | — |" in note
    assert "0,00" not in note


def test_la_note_d_un_livre_peuple_porte_chaque_ligne_et_le_compte_des_non_valorisees():
    proposals = [
        {"id": 1, "role": "FO", "notional_eur": 1000.0, "recorded_at": "x"},
        {"id": 2, "role": "FO", "notional_eur": 1000.0, "recorded_at": "x"},
    ]
    positions = [
        {"id": 1, "proposal_id": 1, "symbol": "A", "quote_symbol": "A", "currency": "USD",
         "entry_date": "2026-10-20", "entry_price": 1234.5, "quantity": 1.0,
         "exit_date": None, "exit_price": None},
        {"id": 2, "proposal_id": 2, "symbol": "B", "quote_symbol": "B", "currency": "USD",
         "entry_date": "2026-10-20", "entry_price": 50.0, "quantity": 20.0,
         "exit_date": None, "exit_price": None},
    ]
    valuations = [
        {"position_id": 1, "session_date": "2026-10-21", "value_eur": 1100.0,
         "cost_eur": 1000.0, "pnl_eur": 100.0},
    ]
    note = rediger_note(
        _reponse(build_book_payload(proposals, positions, valuations)), LU_LE, "test"
    )
    assert "1 ligne(s) ouverte(s) sans valorisation" in note
    assert "| A | FO | ouverte | 20/10/2026 | 1\u202f234,50 USD | 21/10/2026 | 1\u202f100,00 | 100,00 |" in note
    # B n'a aucune valorisation : valeur et résultat absents, pas nuls.
    assert "| B | FO | ouverte | 20/10/2026 | 50,00 USD | — | — | — |" in note


def test_la_note_dit_pourquoi_une_entree_attend():
    data = {
        "lines": [{"symbol": "C", "role": "FO", "status": "PENDING_ENTRY",
                   "pending_reason": "fx_rate_unavailable"}],
        "totals": {"lines": 1, "open": 0, "unpriced_lines": 0,
                   "value_eur": None, "cost_eur": None, "pnl_eur": None},
        "book_currencies": ["EUR", "USD"],
    }
    note = rediger_note(_reponse(data), LU_LE, "test")
    assert "entrée en attente (aucun fixing BCE pour la séance d'entrée)" in note


def test_le_carnet_ne_fait_que_lire_la_route():
    """Troisième condition de P9-DECISION : aucune écriture vers l'API."""
    textes = (RACINE / "recherche" / "note_livre.py").read_text(encoding="utf-8")
    textes += (RACINE / "recherche" / "carnet_livre_fictif.py").read_text(encoding="utf-8")
    assert re.search(r"\b(POST|PUT|PATCH|DELETE)\b", textes) is None
    assert 'method="GET"' in textes


def test_l_en_tete_de_cle_est_celui_que_le_back_attend():
    from app import config

    assert EN_TETE_CLE == config.API_KEY_HEADER


def test_marimo_reste_hors_de_l_image_servie_et_epingle():
    """Conditions 1 et 2 de P9-DECISION : à part, et à 0.26.0 (12 paquets,
    zéro épingle déplacée ; 0.26.1 monterait uvicorn à 0.50+)."""
    for nom in ("requirements.txt", "requirements-dev.txt"):
        assert "marimo" not in (RACINE / nom).read_text(encoding="utf-8").lower()
    lignes = [
        l.strip()
        for l in (RACINE / "requirements-research.txt").read_text(encoding="utf-8").splitlines()
        if l.strip() and not l.lstrip().startswith("#")
    ]
    assert lignes == ["marimo==0.26.0"]


def test_l_application_n_importe_rien_de_la_recherche():
    """`tests/test_railway_watch_paths.py` range `recherche/` hors de la
    surveillance Railway sur cette garantie : ni le code servi ni les crons."""
    for chemin in [*(RACINE / "app").rglob("*.py"), *(RACINE / "scripts").rglob("*.py")]:
        assert "recherche" not in re.findall(
            r"^\s*(?:from|import)\s+(\w+)", chemin.read_text(encoding="utf-8"), re.M
        ), chemin
