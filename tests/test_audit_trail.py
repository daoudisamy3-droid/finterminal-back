"""Lot 16-1b — la piste d'audit, sans base : le DDL rendu et la règle qui le juge.

Les triggers eux-mêmes ne se testent QUE sur Postgres
(`tests/test_audit_trail_pg.py`, réveillé par `TEST_DATABASE_URL` dans la
CI) : SQLite ne les voit pas, et aucun test ici ne prétend le contraire.
"""

from __future__ import annotations

import re

from app.db.database import Base
from app.db import models  # noqa: F401  (enregistre les tables)
from app.services import audit_trail as at
from scripts import audit_trail_ddl


def _complete_state() -> dict:
    return {
        "server_version_num": 160004,
        "chain_table_exists": True,
        "triggers": [(t, trg, fn) for (t, trg), fn in at.expected_triggers().items()],
        "function_sources": dict(at.FUNCTION_BODIES),
    }


def test_les_registres_chaines_sont_ceux_de_la_phase_0_plus_l_historique():
    """16-0 §2 : les huit tables en ajout seul, plus `halal_status_history` (16-1a).

    16-2a y ajoute la demande de dérogation et son approbation : `#716` les
    veut « inscrites dans le registre infalsifiable ». 16-2b y ajoute la
    liaison proposition ↔ dérogation : sans elle, le cumul levé sous une
    dérogation se récrirait sans trace.
    """
    assert set(at.CHAINED_TABLES) == {
        "fund_proposal",
        "fund_valuation",
        "committee_claim",
        "committee_draw",
        "committee_claim_draw",
        "committee_verdict",
        "committee_risk",
        "committee_claim_risk",
        "halal_status_history",
        "compliance_override",
        "compliance_override_approval",
        "compliance_override_use",
    }
    for table in (*at.CHAINED_TABLES, at.CHAIN_TABLE, at.WRITE_ONCE_TABLE):
        assert table in Base.metadata.tables, table


def test_chaque_registre_chaine_a_une_cle_id():
    """Le trigger lit `NEW.id` : une table sans elle casserait à la première ligne."""
    for table in at.CHAINED_TABLES:
        assert "id" in Base.metadata.tables[table].c, table


def test_transactions_et_halal_status_ne_sont_jamais_touchees():
    """`transactions` est éditée par le front (16-0 §2), `halal_status` écrasée par conception."""
    ddl = at.required_ddl()
    assert not re.search(r"\bON transactions\b", ddl)
    assert not re.search(r"\bON halal_status\b", ddl)


# 32 au lot 16-1b ; +6 au lot 16-2a (trois par registre de la dérogation :
# refus d'UPDATE/DELETE, refus de TRUNCATE, maillon de chaîne).
# +3 au lot 16-2b, les mêmes trois pour la liaison proposition ↔ dérogation.
# +2 au lot 23-1 : le journal des appels MCP refuse UPDATE/DELETE et TRUNCATE,
# SANS maillon de chaîne (`docs/phase0/journal-mcp.md` §2.3).
# +2 à R121-2 : le journal des verdicts, de même, sans maillon (une ligne écrite
# avant le DDL resterait hors chaîne pour toujours, raison de `fund_refusal`).
TRIGGERS = 45


def test_quarante_cinq_triggers_tous_crees_par_le_ddl():
    expected = at.expected_triggers()
    assert len(expected) == TRIGGERS
    created = set(
        re.findall(r"CREATE TRIGGER (\w+) [A-Z ]+? ON (\w+)\n", at.required_ddl())
    )
    assert {(table, trigger) for trigger, table in created} == set(expected)


def test_le_ddl_est_idempotent_et_tient_en_une_transaction():
    ddl = at.required_ddl()
    assert ddl.startswith("BEGIN;") and ddl.endswith("COMMIT;")
    assert ddl.count("DROP TRIGGER IF EXISTS") == ddl.count("CREATE TRIGGER") == TRIGGERS
    assert ddl.count("CREATE OR REPLACE FUNCTION") == 3


def test_la_chaine_est_verrouillee_elle_aussi():
    expected = at.expected_triggers()
    assert expected[(at.CHAIN_TABLE, at.TRG_APPEND_ONLY)] == at.FN_APPEND_ONLY
    assert expected[(at.CHAIN_TABLE, at.TRG_APPEND_ONLY_TRUNCATE)] == at.FN_APPEND_ONLY
    assert (at.CHAIN_TABLE, at.TRG_CHAIN_APPEND) not in expected


def test_le_journal_mcp_est_en_ajout_seul_hors_de_la_chaine():
    """23-0 §2.3 : le maillon recopierait chaque corps et verrouillerait la chaîne."""
    expected = at.expected_triggers()
    assert at.APPEND_ONLY_TABLES == ("mcp_call_log", "decision_log")
    assert "mcp_call_log" in Base.metadata.tables
    assert "mcp_call_log" not in at.CHAINED_TABLES
    assert expected[("mcp_call_log", at.TRG_APPEND_ONLY)] == at.FN_APPEND_ONLY
    assert expected[("mcp_call_log", at.TRG_APPEND_ONLY_TRUNCATE)] == at.FN_APPEND_ONLY
    assert ("mcp_call_log", at.TRG_CHAIN_APPEND) not in expected
    assert "BEFORE UPDATE OR DELETE ON mcp_call_log" in at.required_ddl()


def test_le_journal_des_verdicts_est_en_ajout_seul_hors_de_la_chaine():
    """R121-2 : « ajout seul garanti par la base », sans maillon."""
    expected = at.expected_triggers()
    assert "decision_log" in Base.metadata.tables
    assert "decision_log" not in at.CHAINED_TABLES
    assert expected[("decision_log", at.TRG_APPEND_ONLY)] == at.FN_APPEND_ONLY
    assert expected[("decision_log", at.TRG_APPEND_ONLY_TRUNCATE)] == at.FN_APPEND_ONLY
    assert ("decision_log", at.TRG_CHAIN_APPEND) not in expected
    assert "BEFORE UPDATE OR DELETE ON decision_log" in at.required_ddl()


def test_sans_journal_mcp_il_faut_deployer_d_abord():
    """Le script de 23-1 lancé avant le déploiement : `CREATE TRIGGER` échouerait."""
    state = {**_complete_state(), "missing_tables": ["mcp_call_log"]}
    verdict, reasons = at.check_state(**state)
    assert verdict == "refused"
    assert reasons == [
        "table mcp_call_log absente : elle naît du create_all du démarrage, "
        "déployer la version qui la porte avant de passer le DDL"
    ]


def test_fund_position_a_sa_regle_par_colonne_et_pas_le_refus_d_update():
    """Ses quatre UPDATE du code doivent passer (16-0 §2)."""
    expected = at.expected_triggers()
    assert expected[(at.WRITE_ONCE_TABLE, at.TRG_WRITE_ONCE)] == at.FN_WRITE_ONCE
    assert "BEFORE DELETE ON fund_position" in at.required_ddl()
    assert "BEFORE UPDATE OR DELETE ON fund_position" not in at.required_ddl()


def test_les_refus_sont_nommes():
    assert "'audit_append_only:" in at.FUNCTION_BODIES[at.FN_APPEND_ONLY]
    assert "'audit_write_once:" in at.FUNCTION_BODIES[at.FN_WRITE_ONCE]


def test_chain_hash_suit_la_formule_ecrite():
    assert at.chain_hash(at.GENESIS_HASH, "t", "{}") == __import__("hashlib").sha256(
        ("0" * 64 + "\nt\n{}").encode("utf-8")
    ).hexdigest()
    assert len(at.GENESIS_HASH) == 64


def test_postgres_trop_ancien_est_refuse_sans_ddl():
    state = {**_complete_state(), "server_version_num": 100023}
    verdict, reasons = at.check_state(**state)
    assert verdict == "refused"
    assert "110000" in reasons[0]


def test_sans_audit_chain_il_faut_deployer_d_abord():
    state = {**_complete_state(), "chain_table_exists": False}
    verdict, reasons = at.check_state(**state)
    assert verdict == "refused"
    assert "create_all" in reasons[0]


def test_base_nue_tout_est_a_poser():
    state = {**_complete_state(), "triggers": [], "function_sources": {}}
    verdict, reasons = at.check_state(**state)
    assert verdict == "ddl_required"
    assert len(reasons) == 3 + TRIGGERS


def test_base_complete_rien_a_faire():
    assert at.check_state(**_complete_state()) == ("ok", [])


def test_une_fonction_perimee_se_voit():
    state = _complete_state()
    state["function_sources"][at.FN_CHAIN_APPEND] += "-- retouchée"
    verdict, reasons = at.check_state(**state)
    assert verdict == "ddl_required"
    assert reasons == [f"fonction {at.FN_CHAIN_APPEND} périmée"]


def test_un_trigger_branche_sur_une_autre_fonction_se_voit():
    state = _complete_state()
    state["triggers"] = [
        (t, trg, "autre" if (t, trg) == ("fund_proposal", at.TRG_APPEND_ONLY) else fn)
        for t, trg, fn in state["triggers"]
    ]
    verdict, reasons = at.check_state(**state)
    assert verdict == "ddl_required"
    assert reasons == [
        f"trigger {at.TRG_APPEND_ONLY} de fund_proposal appelle autre, pas {at.FN_APPEND_ONLY}"
    ]


def test_le_script_rend_le_ddl_et_sort_en_2(capsys):
    code = audit_trail_ddl.report("ddl_required", ["trigger x absent de y"])
    assert code == 2
    assert at.required_ddl() in capsys.readouterr().out


def test_le_script_refuse_sans_ddl(capsys):
    code = audit_trail_ddl.report("refused", ["Postgres 100023"])
    assert code == 2
    assert "CREATE TRIGGER" not in capsys.readouterr().out


def test_le_script_sort_en_0_quand_tout_est_pose(capsys):
    assert audit_trail_ddl.report("ok", []) == 0
    assert f"{TRIGGERS} triggers" in capsys.readouterr().out


def test_print_rend_le_ddl_sans_base(capsys):
    assert audit_trail_ddl.main(["--print"]) == 0
    assert capsys.readouterr().out.strip() == at.required_ddl()


def test_sans_base_le_script_sort_en_3(monkeypatch):
    monkeypatch.setattr(audit_trail_ddl.db_module, "engine", None)
    assert audit_trail_ddl.main([]) == 3


def test_audit_chain_ne_fourche_pas():
    table = Base.metadata.tables[at.CHAIN_TABLE]
    assert table.c.prev_hash.unique and table.c.hash.unique
    assert not table.c.row_json.nullable
