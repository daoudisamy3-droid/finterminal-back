"""D285-a — la colonne `exit_pending_reason` : rendue par un script, jamais mappée avant le DDL.

Le comportement sur un vrai Postgres (le script avant / après l'`ALTER`, et le
trigger d'écriture unique qui laisse bouger le motif de sortie) est dans
`tests/test_audit_trail_pg.py`.
"""

from __future__ import annotations

from app.db.models import FundPosition
from app.services import audit_trail as at
from scripts import fund_position_ddl as ddl


def test_une_base_sans_la_colonne_rend_son_alter():
    state, reasons, to_add = ddl.check_state(
        table_exists=True, columns_present={"id", "pending_reason", "exit_price"}
    )
    assert state == "ddl_required"
    assert to_add == ["exit_pending_reason"]
    assert reasons == ["colonne fund_position.exit_pending_reason absente"]


def test_une_base_qui_porte_la_colonne_n_a_rien_a_faire():
    assert ddl.check_state(
        table_exists=True, columns_present={"id", "exit_pending_reason"}
    ) == ("ok", [], [])


def test_sans_la_table_aucun_ddl_n_est_rendu(capsys):
    state, reasons, to_add = ddl.check_state(table_exists=False, columns_present=set())
    assert (state, to_add) == ("refused", [])
    assert ddl.report(state, reasons, to_add) == 2
    assert "ALTER" not in capsys.readouterr().out


def test_le_ddl_est_rejouable_et_tient_en_une_transaction():
    rendered = ddl.required_ddl()
    assert rendered.startswith("BEGIN;") and rendered.endswith("COMMIT;")
    assert (
        "ALTER TABLE fund_position ADD COLUMN IF NOT EXISTS exit_pending_reason VARCHAR"
        in rendered
    )
    # Aucune instruction destructrice : le script ne fait qu'ajouter.
    assert "DROP" not in rendered and "UPDATE" not in rendered


def test_le_rapport_sort_en_2_avec_le_ddl_puis_en_0(capsys):
    assert ddl.report(*ddl.check_state(table_exists=True, columns_present={"id"})) == 2
    assert "exit_pending_reason VARCHAR" in capsys.readouterr().out
    assert (
        ddl.report(
            *ddl.check_state(table_exists=True, columns_present={"exit_pending_reason"})
        )
        == 0
    )


def test_print_rend_le_ddl_sans_base(capsys):
    assert ddl.main(["--print"]) == 0
    assert "exit_pending_reason" in capsys.readouterr().out


def test_sans_base_le_script_sort_en_3(monkeypatch):
    monkeypatch.setattr(ddl.db_module, "engine", None)
    assert ddl.main([]) == 3


def test_la_colonne_n_est_pas_mappee_avant_le_ddl():
    """La garde de l'ordre : mappée avant l'`ALTER` de production, `select(FundPosition)`
    la nommerait et chaque lecture du livre sortirait en « column does not exist ».
    Ce test tombe le jour où D285-b la mappe — c'est voulu : ce jour-là, le
    script doit sortir en 0 sur la production, et le test se retourne en disant
    pourquoi."""
    assert "exit_pending_reason" not in FundPosition.__table__.columns


def test_le_trigger_laisse_bouger_le_motif_de_sortie_tant_que_la_sortie_n_est_pas_posee():
    body = at.FUNCTION_BODIES[at.FN_WRITE_ONCE]
    assert "col = 'exit_pending_reason'" in body
    assert "old_row ->> 'exit_price' IS NULL" in body
