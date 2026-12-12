"""La note du matin : le vide a deux causes, et une note n'est pas une séance.

Mesures : `docs/phase0/note-du-matin.md`. Décision : `docs/note-du-matin.md`.

Toute la doctrine du lot vit dans `app/services/morning_note.py`, qui est pur :
ces tests tournent hors ligne et sans réseau ; un seul ouvre une base, locale.
"""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.db.database import Base
from app.routes import morning as route_morning
from app.services import morning_note as mn


# --- Le vide a DEUX causes ---------------------------------------------------


def test_une_source_muette_ne_prouve_pas_quil_ne_sest_rien_passe():
    """`served=False` l'emporte, même si le bloc prétend porter des lignes."""
    assert mn.empty_reason(False, 12) == mn.EMPTY_UNAVAILABLE
    assert mn.empty_reason(False, 0) == mn.EMPTY_UNAVAILABLE


def test_une_fenetre_vide_sur_une_source_qui_a_repondu_est_un_fait():
    assert mn.empty_reason(True, 0) == mn.EMPTY_NOTHING
    assert mn.empty_reason(True, 3) is None


def test_un_bloc_qui_ne_compte_pas_ses_lignes_ne_declare_pas_de_vide():
    """L'agenda macro a un horizon, pas une fenêtre de lignes."""
    assert mn.empty_reason(True, None) is None


def test_les_deux_vides_ne_produisent_PAS_le_meme_payload():
    """C'est la raison d'être du lot : `rien` et `on ne sait pas` diffèrent."""
    rien = mn.build(
        [{"id": "notes_analystes", "served": True, "rows_in_window": 0, "rows_available": 253}],
        generated_at="2026-12-12T12:00:00+00:00",
    )["blocks"][0]
    muet = mn.build(
        [{"id": "notes_analystes", "served": False, "unavailable_reason": "panel_unavailable"}],
        generated_at="2026-12-12T12:00:00+00:00",
    )["blocks"][0]

    assert rien["empty_reason"] == mn.EMPTY_NOTHING
    assert muet["empty_reason"] == mn.EMPTY_UNAVAILABLE
    assert rien != muet
    # Et le compte disponible est ce qui rend le premier LISIBLE : 0 sur 253.
    assert rien["rows_available"] == 253
    assert rien["rows_in_window"] == 0
    # Un bloc muet ne sert aucun compte de fenêtre : il n'en a pas mesuré.
    assert muet["rows_in_window"] is None


def test_un_bloc_non_servi_ne_fuit_aucune_ligne():
    bloc = mn.build(
        [{"id": "devises", "served": False, "unavailable_reason": "x", "items": [{"a": 1}]}],
        generated_at="T",
    )["blocks"][0]
    assert bloc["items"] == []


# --- Une note n'est pas UNE séance ------------------------------------------


def test_aligned_vaut_None_quand_une_date_manque_jamais_False():
    """Un `False` par défaut accuserait un bloc d'une séance qu'on ignore."""
    assert mn.aligned_on_anchor(None, "2026-12-11") is None
    assert mn.aligned_on_anchor("2026-12-11", None) is None
    assert mn.aligned_on_anchor("2026-12-11", "2026-12-11") is True
    assert mn.aligned_on_anchor("2026-12-10", "2026-12-11") is False


def test_lancre_est_la_seance_actions_et_le_change_garde_la_sienne():
    note = mn.build(
        [
            {"id": "marches_secteurs", "served": True, "session": "2026-12-11", "items": [1]},
            {"id": "devises", "served": True, "session": "2026-12-12", "items": [1]},
        ],
        generated_at="T",
    )
    assert note["as_of"] == "2026-12-11"
    assert note["as_of_basis"] == "derniere_seance_complete_actions"
    par_id = {b["id"]: b for b in note["blocks"]}
    assert par_id["marches_secteurs"]["aligned_on_anchor"] is True
    assert par_id["devises"]["aligned_on_anchor"] is False
    # Les deux dates sont VISIBLES : une note qui en affiche une seule mentirait.
    assert note["sessions_distinct"] == ["2026-12-11", "2026-12-12"]


def test_sans_bloc_dancre_la_note_dit_pourquoi_au_lieu_de_choisir():
    note = mn.build([{"id": "devises", "served": True, "session": "2026-12-12"}], generated_at="T")
    assert note["as_of"] is None
    assert note["as_of_unavailable_reason"] == "anchor_block_unavailable"

    muet = mn.build(
        [{"id": "marches_secteurs", "served": False, "unavailable_reason": "x"}], generated_at="T"
    )
    assert muet["as_of"] is None
    assert muet["as_of_unavailable_reason"] == "anchor_block_unavailable"

    sans_date = mn.build([{"id": "marches_secteurs", "served": True}], generated_at="T")
    assert sans_date["as_of_unavailable_reason"] == "anchor_block_without_session"


# --- L'ordre est une lecture, jamais un classement --------------------------


def test_lordre_de_lecture_ne_depend_pas_de_lordre_dentree():
    entree = [{"id": b, "served": True} for b in reversed(mn.BLOCK_ORDER)]
    note = mn.build(entree, generated_at="T")
    assert [b["id"] for b in note["blocks"]] == list(mn.BLOCK_ORDER)


def test_un_bloc_inconnu_est_servi_APRES_jamais_jete():
    note = mn.build(
        [{"id": "zzz_inconnu", "served": True}, {"id": "devises", "served": True}],
        generated_at="T",
    )
    ids = [b["id"] for b in note["blocks"]]
    assert ids == ["devises", "zzz_inconnu"]
    assert note["blocks_total"] == 2


# --- Aucun avis -------------------------------------------------------------


def test_la_note_ne_porte_aucun_avis_ni_aucun_mot_de_verdict():
    note = mn.build(
        [{"id": b, "served": True, "items": [1]} for b in mn.BLOCK_ORDER],
        generated_at="2026-12-12T12:00:00+00:00",
    )
    assert note["opinion"] is None
    texte = json.dumps(note, ensure_ascii=False).lower()
    for mot in ("acheter", "vendre", "recommand", "surveiller", "opportunit", "extrême"):
        assert mot not in texte, mot


def test_le_trou_des_previsions_de_direction_est_NOMME_pas_comble():
    note = mn.build([], generated_at="T")
    trous = {g["id"]: g for g in note["known_gaps"]}
    assert "revisions_guidance" in trous
    assert trous["revisions_guidance"]["reason"] == "no_free_source"
    # Et il ne doit jamais être comblé par le consensus d'analystes.
    assert "consensus" in trous["revisions_guidance"]["detail"].lower()


def test_known_gaps_est_une_copie_le_payload_ne_peut_pas_muter_la_constante():
    note = mn.build([], generated_at="T")
    note["known_gaps"][0]["reason"] = "saboté"
    assert mn.KNOWN_GAPS[0]["reason"] == "no_free_source"


# --- La route : validation avant appel, et isolation des pannes -------------


def test_blocks_absent_demande_tout_et_un_bloc_inconnu_sort_en_422():
    assert route_morning._demandes(None) == list(mn.BLOCK_ORDER)
    assert route_morning._demandes("devises") == ["devises"]
    assert route_morning._demandes(" devises , agenda_macro ") == ["devises", "agenda_macro"]

    with pytest.raises(HTTPException) as e:
        route_morning._demandes("devises,inconnu")
    assert e.value.status_code == 422
    assert e.value.detail["unknown"] == ["inconnu"]

    with pytest.raises(HTTPException) as vide:
        route_morning._demandes(" , ")
    assert vide.value.status_code == 422


def test_un_panneau_qui_leve_devient_un_bloc_non_servi_la_note_ne_tombe_pas():
    async def casse():
        raise RuntimeError("yfinance muet")

    bloc = asyncio.run(route_morning._isole("devises", casse()))
    assert bloc["served"] is False
    assert bloc["unavailable_reason"] == "panel_unavailable"
    assert bloc["id"] == "devises"


def test_un_panneau_qui_refuse_garde_son_statut_http_dans_letiquette():
    async def refuse():
        raise HTTPException(status_code=503, detail="source indisponible")

    bloc = asyncio.run(route_morning._isole("marches_secteurs", refuse()))
    assert bloc["unavailable_reason"] == "panel_http_503"


def test_les_deux_blocs_qui_lisent_la_watchlist_vivent_ensemble(tmp_path):
    """Une `AsyncSession` ne sert qu'une requête à la fois.

    Les blocs partent en parallèle : deux lectures de la watchlist sur la même
    session font lever la seconde, et le bloc sort « illisible » à chaque appel.
    """

    async def scenario():
        # `pool_pre_ping` comme en production : la sortie d'une connexion du
        # pool rend alors la main, et c'est là que la seconde requête arrive.
        engine = create_async_engine(
            f"sqlite+aiosqlite:///{tmp_path / 'note.db'}", pool_pre_ping=True
        )
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        etat = SimpleNamespace(fmp=None, edgar=None, yfinance=None, finnhub=None)
        request = SimpleNamespace(app=SimpleNamespace(state=etat))
        try:
            async with sessions() as db:
                return await route_morning.morning_note_route(
                    request, blocks="notes_analystes,resultats_a_venir", db=db
                )
        finally:
            await engine.dispose()

    note = asyncio.run(scenario())
    raisons = {b["id"]: b.get("unavailable_reason") for b in note["blocks"]}
    assert raisons == {"notes_analystes": "no_covered_symbol", "resultats_a_venir": None}


def test_la_seance_du_change_est_lue_dans_le_panneau_jamais_remplacee():
    """Le change ferme du vendredi 17:00 au dimanche 17:00 à New York."""
    rep = {
        "source": "yfinance",
        "data": {"items": [{"pair": "EURUSD"}], "last_row": {"date": "2026-12-11"}},
    }
    bloc = route_morning._bloc_instantane("devises", rep)
    assert bloc["session"] == "2026-12-11"
    assert bloc["served"] is True
    assert bloc["rows_in_window"] == 1


def test_un_panneau_instantane_servi_en_LISTE_nue_est_lu_lui_aussi():
    bloc = route_morning._bloc_instantane("matieres_premieres", {"data": [{"s": "GC=F"}]})
    assert bloc["rows_in_window"] == 1
    assert bloc["served"] is True


def test_un_panneau_instantane_vide_est_non_servi_avec_sa_raison():
    bloc = route_morning._bloc_instantane("devises", {"data": []})
    assert bloc["served"] is False
    assert bloc["unavailable_reason"] == "no_row_served"
