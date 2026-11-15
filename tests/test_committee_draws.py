"""Lot 11c-3d-1 — le tirage inscrit du comité noté.

Trois choses sont verrouillées ici, et aucune ne casserait autrement :

1. **la garde et la pièce** : un tirage par PAIRE d'agents distincts, p = ½
   par `secrets.randbelow(2)` (Phase 0 `docs/phase0/comite-tirage.md` §1 et
   §3), jamais `random` ; la pièce n'est lue qu'une fois la saisie acceptée ;
2. **le schéma** : horloge de la base, aucune colonne de modification, table
   de liaison qui porte `claim_id` UNIQUE et UNIQUE (`draw_id`, `side`) —
   un tirage désigne UN haussier et UN baissier, jamais deux de chaque ;
3. **le script** : ajout seul, `--dry-run` sans base ET sans pièce, sortie 2
   sur un refus, 3 sans base — le contrat de `record_claim`.
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
from sqlalchemy import insert, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.db import database as db_module
from app.db.database import _RECREATED_WHEN_EMPTY
from app.db.models import Base, CommitteeClaim, CommitteeClaimDraw, CommitteeDraw
from app.services import committee_draws
from app.services.committee_claims import validate_claim
from app.services.committee_draws import (
    METHOD,
    REQUIRED_FIELDS,
    CommitteeDrawError,
    draw_row,
    toss,
    validate_draw,
)
from scripts import record_draw

GOOD: dict[str, Any] = {
    "symbol": "rio",
    "agents": ["comité · Saturne", "comité · Jupiter"],
    "horizon_days": 90,
}

ARGS = [
    "--symbol", "rio",
    "--agent", "comité · Saturne",
    "--agent", "comité · Jupiter",
    "--horizon-days", "90",
]


def _with(**changes: Any) -> dict[str, Any]:
    fields = dict(GOOD)
    for name, value in changes.items():
        if value is _DROP:
            fields.pop(name)
        else:
            fields[name] = value
    return fields


_DROP = object()


# --- La garde ------------------------------------------------------------------


def test_une_paire_valide_est_normalisee_et_RANGEE():
    """L'ordre de saisie ne compte pas : la paire est la même dans les deux sens."""
    out = validate_draw(GOOD)
    assert out == {
        "symbol": "RIO",
        "agent_a": "comité · Jupiter",
        "agent_b": "comité · Saturne",
        "horizon_days": 90,
    }
    assert validate_draw(_with(agents=list(reversed(GOOD["agents"])))) == out


def test_un_agent_contre_LUI_MEME_n_est_pas_une_partie():
    with pytest.raises(CommitteeDrawError, match="distincts"):
        validate_draw(_with(agents=["comité · Jupiter", " comité · Jupiter "]))


def test_l_agent_est_la_chaine_inscrite_sans_regroupement():
    """11c-3a §5 : « Haussier » et « haussier » sont deux agents."""
    out = validate_draw(_with(agents=["Haussier", "haussier"]))
    assert {out["agent_a"], out["agent_b"]} == {"Haussier", "haussier"}


@pytest.mark.parametrize(
    "agents", [["seul"], ["a", "b", "c"], [], "a,b", None, ["a", 3]]
)
def test_il_faut_EXACTEMENT_deux_agents_textuels(agents: Any):
    with pytest.raises(CommitteeDrawError, match="agent"):
        validate_draw(_with(agents=agents))


@pytest.mark.parametrize("name", ["drawn_at", "id", "bull_agent", "method", "coin"])
def test_l_horodatage_la_piece_et_son_issue_sont_refuses_en_entree(name: str):
    """Un opérateur qui fournirait le haussier choisirait son tirage."""
    with pytest.raises(CommitteeDrawError, match=name):
        validate_draw(_with(**{name: "x"}))


@pytest.mark.parametrize("horizon", [0, 1827, 30.0, True, "90"])
def test_un_horizon_hors_bornes_ou_non_entier_est_refuse(horizon: Any):
    """Mêmes bornes que l'affirmation : le tirage fixe l'horizon qu'elle portera."""
    with pytest.raises(CommitteeDrawError, match="horizon_days"):
        validate_draw(_with(horizon_days=horizon))


def test_les_bornes_d_horizon_sont_CELLES_de_l_affirmation():
    """Un tirage que `validate_claim` refuserait ne pourrait jamais être joué."""
    for horizon in (committee_draws.MIN_HORIZON_DAYS, committee_draws.MAX_HORIZON_DAYS):
        validate_draw(_with(horizon_days=horizon))
        validate_claim(
            {
                "symbol": "RIO", "agent": "a", "side": "BULL",
                "variable": "total_return", "comparator": ">=", "threshold": 5,
                "horizon_days": horizon, "return_basis": "total", "argument": "x",
            }
        )


@pytest.mark.parametrize("name", REQUIRED_FIELDS)
def test_chaque_champ_obligatoire_absent_est_refuse(name: str):
    with pytest.raises(CommitteeDrawError, match=name):
        validate_draw(_with(**{name: _DROP}))


def test_un_symbole_vide_une_fois_nettoye_est_refuse():
    with pytest.raises(CommitteeDrawError, match="symbol"):
        validate_draw(_with(symbol="   "))


def test_un_champ_inconnu_est_refuse_et_non_ignore():
    with pytest.raises(CommitteeDrawError, match="champs inconnus : conviction"):
        validate_draw(_with(conviction=4))


def test_la_garde_ne_mute_pas_son_entree():
    fields = {**GOOD, "agents": list(GOOD["agents"])}
    validate_draw(fields)
    assert fields == {**GOOD, "agents": list(GOOD["agents"])}


def test_chaque_refus_s_ecrit_sur_la_console_cp1252_du_poste():
    cases = [
        _with(agents=["a", "a"]),
        _with(agents=["a"]),
        _with(horizon_days=0),
        _with(bull_agent="a"),
        _with(conviction=1),
    ]
    for fields in cases:
        with pytest.raises(CommitteeDrawError) as exc:
            validate_draw(fields)
        str(exc.value).encode("cp1252")


# --- La pièce ------------------------------------------------------------------


def test_la_piece_designe_le_haussier_PARMI_la_paire():
    pair = validate_draw(GOOD)
    assert draw_row(pair, 0)["bull_agent"] == pair["agent_a"]
    assert draw_row(pair, 1)["bull_agent"] == pair["agent_b"]
    assert draw_row(pair, 0)["method"] == METHOD


@pytest.mark.parametrize("coin", [2, -1, True, 0.0, None])
def test_une_piece_qui_n_est_pas_0_ou_1_est_refusee(coin: Any):
    with pytest.raises(CommitteeDrawError, match="coin"):
        draw_row(validate_draw(GOOD), coin)


def test_la_piece_est_secrets_randbelow_2_et_jamais_random(monkeypatch):
    """Phase 0 §3 : `secrets`, jamais `random` — une graine se rejoue."""
    calls: list[int] = []

    def fake(n: int) -> int:
        calls.append(n)
        return 1

    monkeypatch.setattr(committee_draws.secrets, "randbelow", fake)
    assert toss() == 1
    assert calls == [2]
    assert METHOD == "secrets.randbelow(2)"
    assert "random" not in vars(committee_draws)


def test_la_piece_tombe_des_deux_cotes():
    """Pas un test d'équité (la Phase 0 l'a fait), un test de câblage."""
    assert {toss() for _ in range(200)} == {0, 1}


# --- Le schéma -----------------------------------------------------------------


def test_l_horodatage_a_un_defaut_SERVEUR_et_aucun_defaut_python():
    column = CommitteeDraw.__table__.c.drawn_at
    assert column.server_default is not None
    assert column.default is None
    assert column.nullable is False


def test_un_tirage_n_a_PAS_de_colonne_de_modification():
    names = set(CommitteeDraw.__table__.c.keys()) | set(CommitteeClaimDraw.__table__.c.keys())
    assert not names & {"updated_at", "status", "outcome", "verdict", "redrawn_at"}


def test_les_colonnes_sont_exactement_celles_que_la_garde_rend():
    names = set(CommitteeDraw.__table__.c.keys()) - {"id", "drawn_at"}
    assert names == set(draw_row(validate_draw(GOOD), 0))


def test_aucune_colonne_neuve_sur_committee_claim():
    """Phase 0 §3 : une colonne sur une table peuplée exige un ALTER à la main."""
    names = set(CommitteeClaim.__table__.c.keys())
    assert not names & {"draw_id", "drawn_at", "bull_agent"}


@pytest.mark.parametrize("table", ["committee_draw", "committee_claim_draw"])
def test_les_tables_ne_sont_jamais_recreees_au_boot(table: str):
    assert table not in _RECREATED_WHEN_EMPTY


# --- Le script et la base ------------------------------------------------------


class _Engine:
    def __init__(self) -> None:
        self.engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        self.factory = async_sessionmaker(
            self.engine, expire_on_commit=False, class_=AsyncSession
        )

    def __enter__(self) -> Any:
        asyncio.run(self._create())
        self._original = db_module.AsyncSessionLocal
        db_module.AsyncSessionLocal = self.factory
        return self

    def __exit__(self, *exc: Any) -> None:
        db_module.AsyncSessionLocal = self._original
        asyncio.run(self.engine.dispose())

    async def _create(self) -> None:
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    def rows(self) -> list[dict[str, Any]]:
        async def _read() -> list[dict[str, Any]]:
            async with self.factory() as session:
                found = (
                    await session.execute(select(CommitteeDraw).order_by(CommitteeDraw.id))
                ).scalars().all()
                return [row.to_dict() for row in found]

        return asyncio.run(_read())

    def run(self, coro_fn: Any) -> Any:
        async def _go() -> Any:
            async with self.factory() as session:
                return await coro_fn(session)

        return asyncio.run(_go())


def test_le_script_inscrit_un_tirage_horodate_par_la_base(monkeypatch):
    monkeypatch.setattr(committee_draws.secrets, "randbelow", lambda n: 1)
    with _Engine() as db:
        assert record_draw.main(ARGS) == 0
        rows = db.rows()
    assert len(rows) == 1
    row = rows[0]
    assert row["drawn_at"] is not None
    assert row["symbol"] == "RIO"
    assert (row["agent_a"], row["agent_b"]) == ("comité · Jupiter", "comité · Saturne")
    assert row["bull_agent"] == "comité · Saturne"
    assert row["method"] == METHOD


def test_un_dry_run_n_ecrit_rien_n_a_pas_besoin_de_base_et_ne_LANCE_PAS_la_piece(
    monkeypatch,
):
    """Une pièce lancée à blanc se relancerait jusqu'à tomber du bon côté."""
    monkeypatch.setattr(db_module, "AsyncSessionLocal", None)

    def interdit(n: int) -> int:
        raise AssertionError("la pièce a été lancée en --dry-run")

    monkeypatch.setattr(committee_draws.secrets, "randbelow", interdit)
    assert record_draw.main([*ARGS, "--dry-run"]) == 0


def test_une_saisie_refusee_sort_en_2_n_ecrit_rien_et_ne_lance_pas_la_piece(monkeypatch):
    def interdit(n: int) -> int:
        raise AssertionError("la pièce a été lancée sur une saisie refusée")

    monkeypatch.setattr(committee_draws.secrets, "randbelow", interdit)
    args = list(ARGS)
    args[args.index("comité · Jupiter")] = "comité · Saturne"
    with _Engine() as db:
        assert record_draw.main(args) == 2
        assert db.rows() == []


def test_sans_base_le_script_sort_en_3_sans_lancer_la_piece(monkeypatch):
    monkeypatch.setattr(db_module, "AsyncSessionLocal", None)

    def interdit(n: int) -> int:
        raise AssertionError("la pièce a été lancée sans base pour l'inscrire")

    monkeypatch.setattr(committee_draws.secrets, "randbelow", interdit)
    assert record_draw.main(ARGS) == 3


@pytest.mark.parametrize("flag", ["--update", "--delete", "--force", "--id", "--bull"])
def test_le_script_n_a_AUCUN_drapeau_de_reecriture_ni_de_choix(flag: str):
    with pytest.raises(SystemExit):
        record_draw.main([*ARGS, flag, "x"])


def _claim(agent: str, side: str) -> dict[str, Any]:
    return validate_claim(
        {
            "symbol": "RIO", "agent": agent, "side": side,
            "variable": "total_return", "comparator": ">=" if side == "BULL" else "<=",
            "threshold": 5 if side == "BULL" else -5, "horizon_days": 90,
            "return_basis": "total", "argument": "x",
        }
    )


def test_la_liaison_porte_les_DEUX_unicites_du_schema(monkeypatch):
    """`claim_id` UNIQUE : une affirmation ne joue qu'un tirage. UNIQUE
    (`draw_id`, `side`) : un tirage n'a qu'un haussier et qu'un baissier."""
    monkeypatch.setattr(committee_draws.secrets, "randbelow", lambda n: 0)
    with _Engine() as db:
        assert record_draw.main(ARGS) == 0
        assert record_draw.main(ARGS) == 0
        draw_id, other_draw_id = (row["id"] for row in db.rows())

        async def seed(session: AsyncSession) -> list[int]:
            ids = []
            for agent, side in (("a", "BULL"), ("b", "BEAR"), ("c", "BULL")):
                result = await session.execute(insert(CommitteeClaim).values(**_claim(agent, side)))
                ids.append(result.inserted_primary_key[0])
            await session.execute(
                insert(CommitteeClaimDraw).values(claim_id=ids[0], draw_id=draw_id, side="BULL")
            )
            await session.execute(
                insert(CommitteeClaimDraw).values(claim_id=ids[1], draw_id=draw_id, side="BEAR")
            )
            await session.commit()
            return ids

        ids = db.run(seed)

        async def second_bull(session: AsyncSession) -> None:
            await session.execute(
                insert(CommitteeClaimDraw).values(claim_id=ids[2], draw_id=draw_id, side="BULL")
            )
            await session.commit()

        async def same_claim_twice(session: AsyncSession) -> None:
            await session.execute(
                insert(CommitteeClaimDraw).values(
                    claim_id=ids[0], draw_id=other_draw_id, side="BULL"
                )
            )
            await session.commit()

        with pytest.raises(IntegrityError):
            db.run(second_bull)
        with pytest.raises(IntegrityError):
            db.run(same_claim_twice)
