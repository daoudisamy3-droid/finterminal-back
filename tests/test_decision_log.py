"""R121-2 — le journal des verdicts, sans base : la garde et la ligne qu'elle rend.

L'écriture elle-même se teste dans `tests/test_fund_scripts.py` (moteur
SQLite, `record_proposal.main`) ; le refus d'UPDATE et de DELETE ne se teste
que sur Postgres (`tests/test_audit_trail_pg.py`), SQLite ne voyant pas les
triggers.
"""

from __future__ import annotations

import json

import pytest

from app.db import models  # noqa: F401  (enregistre les tables)
from app.db.database import Base
from app.services import decision_log as dl
from app.services.canonical_json import canonical_sha256
from app.services.fund_compliance import MOTIFS
from app.services.fund_limits import LIMITS

FIELDS = {
    "symbol": "MPWR",
    "role": "FO · analyste actions",
    "action": "BUY",
    "conviction": 4.0,
    "horizon_days": 180,
    "notional_eur": 1000.0,
    "thesis": "Marge brute en hausse.",
    "notes": None,
}

GATE = {
    "verdict": "REVIEW",
    "reasons": [
        {"code": "fee_unknown", "verdict": "REVIEW", "detail": "aucun frais observé"},
    ],
    "state": "ALLOWED",
    "weights": {"line_after": 0.1, "sector": None},
    "cash": {
        "capital_eur": 10_000.0,
        "cash_flows_total_eur": 0.0,
        "cash_eur": 10_000.0,
        "reconciles": True,
        "flows": [{"position_id": 1, "kind": "entry", "cash_impact_eur": -1010.0}],
        "fee_convention": {"assumed_fee_rate": 0.01},
    },
}


def test_la_version_des_regles_est_l_empreinte_des_regles_elles_memes():
    """Changer un seuil change la version : personne n'a à penser à l'incrémenter."""
    assert dl.RULES == {"limits": dict(LIMITS), "compliance_motifs": list(MOTIFS)}
    assert dl.RULES_VERSION == canonical_sha256(dl.RULES)
    assert len(dl.RULES_VERSION) == 64


def test_sans_prevision_les_cinq_champs_sont_nuls_et_non_inventes():
    assert dl.validate_forecast() == {
        "probability": None,
        "p10": None,
        "p50": None,
        "p90": None,
        "prompt_version": None,
        "model": None,
    }


def test_une_prevision_complete_passe():
    forecast = dl.validate_forecast(
        probability=0.55, fan=(-12.0, 4.0, 18.5), prompt_version=" v3 ", model="claude-opus-5-5"
    )
    assert forecast == {
        "probability": 0.55,
        "p10": -12.0,
        "p50": 4.0,
        "p90": 18.5,
        "prompt_version": "v3",
        "model": "claude-opus-5-5",
    }


@pytest.mark.parametrize("probability", [-0.01, 1.01, float("nan"), float("inf"), True])
def test_une_probabilite_hors_de_0_1_est_refusee(probability):
    with pytest.raises(dl.DecisionLogError):
        dl.validate_forecast(probability=probability)


@pytest.mark.parametrize(
    "fan", [(5.0, 4.0, 18.0), (-1.0, 20.0, 18.0), (0.0, float("nan"), 1.0), (1.0, 2.0)]
)
def test_une_fourchette_desordonnee_ou_incomplete_est_refusee(fan):
    with pytest.raises(dl.DecisionLogError):
        dl.validate_forecast(fan=fan)


def test_un_texte_vide_est_refuse_plutot_que_garde_vide():
    with pytest.raises(dl.DecisionLogError):
        dl.validate_forecast(model="   ")


def test_une_proposition_inscrite_garde_les_regles_declenchees_et_l_instantane():
    row = dl.decision_row(
        FIELDS, GATE, outcome=dl.OUTCOME_WRITTEN, proposal_id=7, forecast=dl.validate_forecast()
    )
    assert row["proposal_id"] == 7
    assert row["outcome"] == "written"
    assert row["gate_verdict"] == "REVIEW"
    assert json.loads(row["rules_triggered"]) == GATE["reasons"]
    snapshot = json.loads(row["snapshot"])
    # Les flux de trésorerie ne sont pas recopiés : ils se refont depuis les
    # registres du livre, et les recopier ferait grossir chaque ligne avec le livre.
    assert snapshot == {
        "state": "ALLOWED",
        "weights": {"line_after": 0.1, "sector": None},
        "cash": {
            "capital_eur": 10_000.0,
            "cash_flows_total_eur": 0.0,
            "cash_eur": 10_000.0,
            "reconciles": True,
        },
        "compliance_gate": "passed",
        "limits": dict(LIMITS),
    }
    assert row["rules_version"] == dl.RULES_VERSION
    for name in ("symbol", "role", "action", "horizon_days", "notional_eur"):
        assert row[name] == FIELDS[name]
    assert "recorded_at" not in row  # l'horloge de la BASE, jamais celle du script


def test_un_blocage_s_ecrit_sans_proposition():
    blocked = {**GATE, "verdict": "BLOCK"}
    row = dl.decision_row(
        FIELDS, blocked, outcome=dl.OUTCOME_BLOCKED, proposal_id=None,
        forecast=dl.validate_forecast(probability=0.6),
    )
    assert row["proposal_id"] is None
    assert row["outcome"] == "blocked"
    assert row["probability"] == 0.6


def test_un_EXIT_n_a_pas_de_porte_et_le_dit_par_null():
    """`record_proposal` ne passe pas les portes sur un EXIT : rien n'est jugé."""
    row = dl.decision_row(
        {**FIELDS, "action": "EXIT"}, None, outcome=dl.OUTCOME_WRITTEN, proposal_id=8,
        forecast=dl.validate_forecast(),
    )
    assert row["gate_verdict"] is None
    assert row["rules_triggered"] is None
    assert row["snapshot"] is None
    assert row["rules_version"] == dl.RULES_VERSION


@pytest.mark.parametrize(
    "outcome, proposal_id, gate_verdict",
    [
        ("written", None, "PASS"),  # inscrite sans proposition
        ("blocked", 3, "BLOCK"),  # bloquée avec une proposition
        ("blocked", None, "PASS"),  # bloquée par une porte qui laisse passer
        ("ignored", 3, "PASS"),
    ],
)
def test_les_combinaisons_incoherentes_sont_refusees(outcome, proposal_id, gate_verdict):
    with pytest.raises(dl.DecisionLogError):
        dl.decision_row(
            FIELDS, {**GATE, "verdict": gate_verdict}, outcome=outcome,
            proposal_id=proposal_id, forecast=dl.validate_forecast(),
        )


def test_la_page_des_verdicts_au_pire_tient_sous_le_plafond_mcp():
    """`fund_proposals` porte maintenant le journal. Pire cas construit : les
    six raisons que la porte peut rendre à la fois, des détails longs, un
    secteur nommé, une prévision complète — au format SERVI (JSON compact).

    Mesuré par `scripts.measure_r121_2_decision_log` : 100 lignes = 213 759
    octets, au-dessus des 200 Ko à elles seules ; d'où la page bornée à
    `DECISIONS_MAX_ROWS`, même sous `limit=500`."""
    from app.db.models import DecisionLog
    from app.services.fund_book import DECISIONS_MAX_ROWS, build_decisions_payload

    reasons = [
        {"code": code, "verdict": "BLOCK", "detail": "x" * 120}
        for code in (
            "insufficient_cash", "line_over_limit_by_drift", "sector_over_limit_by_drift",
            "stop_loss_hit", "fee_over_limit", "fund_value_unknown",
        )
    ]
    weights = {
        "value_before_eur": 10_123.456789, "value_after_eur": 10_113.456789,
        "cash_after_eur": -1234.56789, "line_before": 0.212345678, "line_after": 0.312345678,
        "sector": "Information Technology", "sector_before": 0.41234567, "sector_after": 0.51234567,
    }
    gate = {**GATE, "verdict": "BLOCK", "reasons": reasons, "state": "REDUCING", "weights": weights}
    forecast = dl.validate_forecast(
        probability=0.123456, fan=(-12.345678, 4.567891, 18.912345),
        prompt_version="comite-v12", model="claude-opus-5-5",
    )
    rows = []
    for i in range(100):
        row = dl.decision_row(
            {**FIELDS, "role": "FO · analyste actions secteur technologie"}, gate,
            outcome=dl.OUTCOME_BLOCKED, proposal_id=None, forecast=forecast,
        )
        rows.append(DecisionLog(id=i + 1, **row).to_dict() | {"recorded_at": "2026-12-30T15:00:00.123456+00:00"})
    page = build_decisions_payload(rows, limit=500)
    assert page["rows_served"] == DECISIONS_MAX_ROWS == 25
    assert page["rows_available"] == 100 and page["truncated"] is True
    size = len(json.dumps(page, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    # 25 lignes au pire : 53 481 octets au script, 27 % du plafond ; le reste
    # de la page (propositions, refus) garde sa part.
    assert size < 200_000 // 3, size


def test_la_table_porte_ses_gardes_dans_le_schema():
    """Les mêmes règles que la garde, posées dans la base : un autre écrivain
    que le script les rencontre aussi."""
    table = Base.metadata.tables["decision_log"]
    names = {c.name for c in table.constraints if c.name}
    assert {
        "ck_decision_log_outcome",
        "ck_decision_log_outcome_proposal",
        "ck_decision_log_probability",
        "ck_decision_log_fan",
    } <= names
    assert table.c.proposal_id.unique
    assert table.c.recorded_at.server_default is not None
    # Les colonnes sont celles que la garde rend, plus l'id et l'horloge.
    row = dl.decision_row(
        FIELDS, GATE, outcome=dl.OUTCOME_WRITTEN, proposal_id=1, forecast=dl.validate_forecast()
    )
    assert set(table.c.keys()) == {"id", "recorded_at", *row}
