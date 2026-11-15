"""`record_claim --new-risk` (lot 11d-2) : la règle du baissier et sa liaison.

Trois choses sont verrouillées ici :

1. **la règle** (`committee_risks.claim_risk`, pure) : le baissier d'un tirage
   APPORTE un risque, le haussier n'en apporte pas, et le risque est refusé si
   sa clé est dans la liste figée au `drawn_at` (Phase 0
   `docs/phase0/comite-risques.md` §5) ;
2. **la liaison** `committee_claim_risk` : `claim_id` UNIQUE, étiquette, clé et
   comparateur portés par la liaison elle-même — une clé inscrite au dossier
   APRÈS le tirage ne fait pas refuser le baissier, et ne l'empêche pas d'être
   lié ;
3. **le dossier** : le risque neuf y entre dans la même transaction, sauf si sa
   clé y est déjà (inscrite après le tirage) — sinon le même risque « neuf »
   resservirait à chaque tirage suivant du titre.

Base réelle : SQLite en mémoire, schéma de `Base.metadata`.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import func, insert, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.db import database as db_module
from app.db.database import _RECREATED_WHEN_EMPTY
from app.db.models import (
    Base,
    CommitteeClaim,
    CommitteeClaimDraw,
    CommitteeClaimRisk,
    CommitteeDraw,
    CommitteeRisk,
)
from app.services.committee_risks import (
    COMPARATOR,
    CommitteeRiskError,
    claim_risk,
    validate_risk,
)
from scripts import record_claim

JUPITER = "comité · Jupiter"
SATURNE = "comité · Saturne"

#: Naïf, comme SQLite rend `CURRENT_TIMESTAMP` : les deux horloges comparées
#: sont de la même base.
DRAWN_AT = datetime(2026, 11, 16, 9, 0)


def _claim_args(agent: str, side: str, *extra: str) -> list[str]:
    values = {
        "--symbol": "RIO",
        "--agent": agent,
        "--side": side,
        "--variable": "total_return",
        "--comparator": ">=" if side == "BULL" else "<=",
        "--threshold": "5" if side == "BULL" else "-5",
        "--horizon-days": "90",
        "--return-basis": "total",
        "--argument": "x",
    }
    return [*(item for pair in values.items() for item in pair), *extra]


# Saturne est haussier, Jupiter baissier, sur le tirage #1.
BULL = _claim_args(SATURNE, "BULL", "--draw-id", "1")


def _bear(label: str | None = "risque de change") -> list[str]:
    extra = ["--draw-id", "1"]
    if label is not None:
        extra += ["--new-risk", label]
    return _claim_args(JUPITER, "BEAR", *extra)


def _risk(label: str, at: datetime, **extra: Any) -> dict[str, Any]:
    return {**validate_risk({"symbol": "RIO", "label": label}), "recorded_at": at, **extra}


# --- La règle, pure ------------------------------------------------------------


def test_le_baissier_apporte_un_risque_neuf_qui_porte_sa_cle_et_son_comparateur():
    assert claim_risk("BEAR", " Risque  de change ", []) == {
        "label": "Risque  de change",
        "label_key": "risque de change",
        "comparator": COMPARATOR,
    }


def test_le_baissier_SANS_risque_est_refuse():
    """La cellule du lot 11 : le baissier DOIT apporter un risque absent du
    dossier. Un baissier sans risque jouerait la partie sans la règle."""
    with pytest.raises(CommitteeRiskError, match="new-risk"):
        claim_risk("BEAR", None, [])


def test_le_haussier_n_apporte_pas_de_risque():
    assert claim_risk("BULL", None, []) is None
    with pytest.raises(CommitteeRiskError, match="baissier"):
        claim_risk("BULL", "risque de change", [])


def test_un_risque_deja_dans_la_liste_figee_est_refuse_et_la_ligne_nommee():
    frozen = [_risk("risque de change", DRAWN_AT - timedelta(days=1), id=4)]
    with pytest.raises(CommitteeRiskError, match="#4"):
        claim_risk("BEAR", "RISQUE DE CHANGE", frozen)


def test_un_cote_inconnu_est_refuse_plutot_que_lu_comme_haussier():
    with pytest.raises(CommitteeRiskError, match="side"):
        claim_risk("bear", "risque de change", [])


# --- Le schéma -----------------------------------------------------------------


def test_la_liaison_porte_l_etiquette_sa_cle_et_son_comparateur():
    names = set(CommitteeClaimRisk.__table__.c.keys())
    assert names == {"id", "claim_id", "label", "label_key", "comparator"}
    assert CommitteeClaimRisk.__table__.c.claim_id.unique is True


def test_la_liaison_n_a_AUCUNE_unicite_sur_la_cle():
    """L'unicité de la clé est celle du DOSSIER. Sur la liaison, elle referait
    le défaut que la liaison existe pour éviter : deux tirages du même titre
    peuvent porter la même clé si elle n'était au dossier pour aucun d'eux."""
    constraints = {
        tuple(c.name for c in constraint.columns)
        for constraint in CommitteeClaimRisk.__table__.constraints
        if constraint.__class__.__name__ == "UniqueConstraint"
    }
    assert not any("label_key" in cols for cols in constraints)


def test_aucune_colonne_neuve_sur_committee_claim():
    assert not set(CommitteeClaim.__table__.c.keys()) & {"risk_id", "new_risk", "label_key"}


def test_la_table_n_est_jamais_recreee_au_boot():
    assert "committee_claim_risk" not in _RECREATED_WHEN_EMPTY


# --- Le script, sur une base réelle --------------------------------------------


class _Engine:
    def __init__(self) -> None:
        self.engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        self.factory = async_sessionmaker(
            self.engine, expire_on_commit=False, class_=AsyncSession
        )

    def __enter__(self) -> "_Engine":
        async def _create() -> None:
            async with self.engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
            async with self.factory() as session:
                # Le tirage #1, horloge FIXÉE pour placer les inscriptions de
                # part et d'autre : Saturne haussier, Jupiter baissier.
                await session.execute(
                    insert(CommitteeDraw).values(
                        drawn_at=DRAWN_AT, symbol="RIO", agent_a=JUPITER,
                        agent_b=SATURNE, bull_agent=SATURNE, horizon_days=90,
                        method="secrets.randbelow(2)",
                    )
                )
                await session.commit()

        asyncio.run(_create())
        self._original = db_module.AsyncSessionLocal
        db_module.AsyncSessionLocal = self.factory
        return self

    def __exit__(self, *exc: Any) -> None:
        db_module.AsyncSessionLocal = self._original
        asyncio.run(self.engine.dispose())

    def inscribe(self, label: str, at: datetime, symbol: str = "RIO") -> None:
        async def _go() -> None:
            async with self.factory() as session:
                row = validate_risk({"symbol": symbol, "label": label})
                await session.execute(insert(CommitteeRisk).values(**row, recorded_at=at))
                await session.commit()

        asyncio.run(_go())

    def rows(self, model: Any) -> list[dict[str, Any]]:
        async def _go() -> list[dict[str, Any]]:
            async with self.factory() as session:
                found = (await session.execute(select(model).order_by(model.id))).scalars().all()
                return [row.to_dict() for row in found]

        return asyncio.run(_go())

    def count(self, model: Any) -> int:
        async def _go() -> int:
            async with self.factory() as session:
                return (await session.execute(select(func.count()).select_from(model))).scalar_one()

        return asyncio.run(_go())


def test_le_baissier_et_son_risque_s_ecrivent_ensemble_et_le_risque_entre_au_dossier():
    with _Engine() as db:
        assert record_claim.main(_bear(" Risque  de change ")) == 0
        assert db.rows(CommitteeClaimRisk) == [
            {
                "id": 1,
                "claim_id": 1,
                "label": "Risque  de change",
                "label_key": "risque de change",
                "comparator": COMPARATOR,
            }
        ]
        dossier = db.rows(CommitteeRisk)
        assert [(r["symbol"], r["label"], r["label_key"]) for r in dossier] == [
            ("RIO", "Risque  de change", "risque de change")
        ]
        assert db.rows(CommitteeClaimDraw)[0]["side"] == "BEAR"


def test_un_risque_au_dossier_AVANT_le_tirage_fait_refuser_le_baissier_sans_rien_ecrire():
    with _Engine() as db:
        db.inscribe("risque de change", DRAWN_AT - timedelta(seconds=1))
        assert record_claim.main(_bear("RISQUE de change")) == 2
        assert db.count(CommitteeClaim) == 0
        assert db.count(CommitteeClaimDraw) == 0
        assert db.count(CommitteeClaimRisk) == 0


def test_un_risque_inscrit_AU_MEME_INSTANT_que_le_tirage_n_est_pas_dans_la_liste():
    """STRICTEMENT antérieures : une inscription à l'instant du tirage peut
    avoir été faite en le connaissant (Phase 0 §4.1)."""
    with _Engine() as db:
        db.inscribe("risque de change", DRAWN_AT)
        assert record_claim.main(_bear()) == 0


def test_un_risque_inscrit_APRES_le_tirage_ne_fait_pas_refuser_le_baissier():
    """Le défaut que la liaison existe pour éviter : sans l'étiquette et la clé
    portées par la liaison, `UNIQUE(symbol, label_key)` du dossier aurait
    refusé ce baissier — l'inscription informée que la Phase 0 a fermée."""
    with _Engine() as db:
        db.inscribe("risque de change", DRAWN_AT + timedelta(hours=1))
        assert record_claim.main(_bear("Risque de change")) == 0
        assert db.rows(CommitteeClaimRisk)[0]["label"] == "Risque de change"
        # Le dossier garde son inscription, et n'en reçoit pas une seconde.
        assert [r["label"] for r in db.rows(CommitteeRisk)] == ["risque de change"]


def test_un_risque_au_dossier_d_un_AUTRE_titre_ne_compte_pas():
    with _Engine() as db:
        db.inscribe("risque de change", DRAWN_AT - timedelta(days=1), symbol="EOG")
        assert record_claim.main(_bear()) == 0
        assert db.count(CommitteeRisk) == 2


def test_le_baissier_SANS_risque_sort_en_2_sans_rien_ecrire():
    with _Engine() as db:
        assert record_claim.main(_bear(None)) == 2
        assert db.count(CommitteeClaim) == 0


def test_le_haussier_avec_un_risque_sort_en_2_sans_rien_ecrire():
    with _Engine() as db:
        assert record_claim.main([*BULL, "--new-risk", "risque de change"]) == 2
        assert db.count(CommitteeClaim) == 0
        assert db.count(CommitteeRisk) == 0


def test_le_haussier_sans_risque_s_ecrit_sans_liaison_de_risque():
    with _Engine() as db:
        assert record_claim.main(BULL) == 0
        assert db.count(CommitteeClaimRisk) == 0


def test_un_risque_sans_tirage_est_refuse_meme_en_dry_run(monkeypatch):
    """Sans tirage, aucun `drawn_at` : aucune liste figée ne juge le risque."""
    monkeypatch.setattr(db_module, "AsyncSessionLocal", None)
    args = _claim_args(JUPITER, "BEAR", "--new-risk", "risque de change")
    assert record_claim.main(args) == 2
    assert record_claim.main([*args, "--dry-run"]) == 2


def test_un_dry_run_n_ouvre_aucune_base_et_dit_que_le_dossier_n_est_pas_lu(monkeypatch, capsys):
    monkeypatch.setattr(db_module, "AsyncSessionLocal", None)
    assert record_claim.main([*_bear(), "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "non verifiee" in out
    assert "dossier" in out


def test_le_meme_risque_au_tirage_suivant_est_refuse_parce_qu_il_est_entre_au_dossier():
    """Sans l'entrée au dossier, le même risque resservirait à chaque tirage."""
    with _Engine() as db:
        assert record_claim.main(_bear()) == 0

        async def second_draw() -> None:
            async with db.factory() as session:
                await session.execute(
                    insert(CommitteeDraw).values(
                        drawn_at=datetime(2100, 1, 1), symbol="RIO",
                        agent_a=JUPITER, agent_b=SATURNE, bull_agent=SATURNE,
                        horizon_days=90, method="secrets.randbelow(2)",
                    )
                )
                await session.commit()

        # L'inscription au dossier porte l'horloge RÉELLE de la base : le
        # second tirage est placé loin devant pour qu'elle lui soit antérieure.
        asyncio.run(second_draw())
        args = _claim_args(JUPITER, "BEAR", "--draw-id", "2", "--new-risk", "risque de change")
        assert record_claim.main(args) == 2
        assert db.count(CommitteeClaim) == 1


def test_un_baissier_refuse_par_le_tirage_n_ecrit_ni_liaison_ni_dossier():
    with _Engine() as db:
        assert record_claim.main(_bear()) == 0
        # Le baissier du tirage #1 est déjà pris : le second est refusé, et
        # son risque n'entre nulle part.
        assert record_claim.main(_bear("risque de taux")) == 2
        assert db.count(CommitteeClaim) == 1
        assert db.count(CommitteeClaimRisk) == 1
        assert [r["label"] for r in db.rows(CommitteeRisk)] == ["risque de change"]


def test_claim_id_est_UNIQUE_dans_le_schema():
    with _Engine() as db:
        assert record_claim.main(_bear()) == 0

        async def again() -> None:
            async with db.factory() as session:
                await session.execute(
                    insert(CommitteeClaimRisk).values(
                        claim_id=1, label="x", label_key="x", comparator=COMPARATOR
                    )
                )
                await session.commit()

        with pytest.raises(IntegrityError):
            asyncio.run(again())
