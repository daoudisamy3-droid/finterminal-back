"""Lot 16-1c — le vérificateur de la chaîne, sans base : la règle et son compte rendu.

La comparaison des maillons aux lignes des registres ne se teste QUE sur
Postgres (`tests/test_audit_trail_pg.py`).
"""

from __future__ import annotations

from app.services import audit_trail as at
from scripts import audit_trail_verify


def _chain(*rows: tuple[str, str]) -> list[tuple]:
    """(id, table, row_id, row_json, prev_hash, hash), chaînés comme le trigger."""
    links, prev = [], at.GENESIS_HASH
    for index, (table, payload) in enumerate(rows, start=1):
        digest = at.chain_hash(prev, table, payload)
        links.append((index, table, index, payload, prev, digest))
        prev = digest
    return links


THREE = (("fund_proposal", '{"id":1}'), ("committee_risk", '{"id":2}'), ("fund_proposal", '{"id":3}'))


def test_une_chaine_intacte_ne_rompt_nulle_part():
    assert at.first_broken_link(_chain(*THREE)) is None


def test_une_chaine_vide_est_intacte():
    assert at.first_broken_link([]) is None


def test_des_id_a_trous_ne_sont_pas_une_rupture():
    """Une transaction annulée consomme un numéro de séquence."""
    links = [(link[0] * 10, *link[1:]) for link in _chain(*THREE)]
    assert at.first_broken_link(links) is None


def test_un_contenu_reecrit_est_nomme():
    links = _chain(*THREE)
    links[1] = (*links[1][:3], '{"id":99}', *links[1][4:])
    assert at.first_broken_link(links) == {
        "link_id": 2,
        "table": "committee_risk",
        "row_id": 2,
        "reason": "hash_mismatch",
    }


def test_un_maillon_retire_rompt_au_suivant():
    links = _chain(*THREE)
    del links[1]
    broken = at.first_broken_link(links)
    assert (broken["link_id"], broken["reason"]) == (3, "prev_hash_mismatch")


def test_le_premier_maillon_retire_se_voit():
    broken = at.first_broken_link(_chain(*THREE)[1:])
    assert (broken["link_id"], broken["reason"]) == (2, "prev_hash_mismatch")


def test_seule_la_premiere_rupture_est_rendue():
    links = _chain(*THREE)
    for index in (1, 2):
        links[index] = (*links[index][:3], "{}", *links[index][4:])
    assert at.first_broken_link(links)["link_id"] == 2


def test_une_table_hors_registre_est_une_rupture():
    """Même recalculée juste : le trigger n'écrit que les douze registres."""
    broken = at.first_broken_link(_chain(("transactions", '{"id":1}')))
    assert broken["reason"] == "unknown_table"


def _facts(**overrides) -> dict:
    return {
        "state": "ok",
        "state_reasons": [],
        "links": 3,
        "head": "a" * 64,
        "first_break": None,
        "unchained": [],
        **overrides,
    }


def test_intacte_sort_en_0_et_donne_la_tete_a_noter(capsys):
    assert audit_trail_verify.report(_facts()) == 0
    out = capsys.readouterr().out
    assert "3 maillon(s)" in out and "a" * 64 in out


def test_une_rupture_sort_en_4_et_se_nomme(capsys):
    broken = {"link_id": 7, "table": "fund_proposal", "row_id": 12, "reason": "row_differs"}
    assert audit_trail_verify.report(_facts(first_break=broken)) == 4
    out = capsys.readouterr().out
    assert "maillon 7" in out and "fund_proposal" in out and "12" in out and "row_differs" in out


def test_une_ligne_hors_chaine_sort_en_4(capsys):
    assert audit_trail_verify.report(_facts(unchained=[("committee_risk", 4)])) == 4
    assert "committee_risk id=4" in capsys.readouterr().out


def test_des_triggers_absents_ne_rendent_jamais_intacte(capsys):
    facts = _facts(state="ddl_required", state_reasons=["trigger x absent de y"], links=0)
    assert audit_trail_verify.report(facts) == 2
    out = capsys.readouterr().out
    assert "trigger x absent de y" in out and "intacte" not in out


def test_avant_le_ddl_des_lignes_hors_chaine_ne_sont_pas_une_rupture():
    """Entre le déploiement et le passage du DDL, rien n'entre encore dans la chaîne."""
    facts = _facts(
        state="ddl_required", state_reasons=["x"], links=0, unchained=[("fund_proposal", 1)]
    )
    assert audit_trail_verify.report(facts) == 2


def test_une_rupture_prime_sur_des_triggers_absents():
    broken = {"link_id": 1, "table": "fund_proposal", "row_id": 1, "reason": "hash_mismatch"}
    facts = _facts(state="ddl_required", state_reasons=["x"], first_break=broken)
    assert audit_trail_verify.report(facts) == 4


def test_sans_base_sort_en_3(monkeypatch):
    monkeypatch.setattr(audit_trail_verify.db_module, "engine", None)
    assert audit_trail_verify.main([]) == 3
