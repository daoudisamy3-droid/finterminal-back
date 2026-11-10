"""Lot 11b — le registre des affirmations du comité noté.

Trois choses sont verrouillées ici, et aucune ne casserait autrement :

1. **la garde** refuse ce que la Phase 0 (`docs/phase0/comite-note.md`) a
   mesuré comme non tranchable : un NIVEAU de cours (dérive de 10,47 % sur
   RIO), un rendement de PRIX (23 fenêtres sur 192 basculent), une variable
   qui ne se relit pas tant que le job de 11c n'existe pas ;
2. **le schéma** : horloge de la base, aucune colonne de modification, table
   jamais recréée au boot ;
3. **le script** : ajout seul, `--dry-run` sans base, sortie 2 sur un refus,
   3 sans base — le contrat de `record_proposal`.
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.db import database as db_module
from app.db.database import _RECREATED_WHEN_EMPTY
from app.db.models import Base, CommitteeClaim
from app.services.committee_claims import (
    CATALOGUE,
    REQUIRED_FIELDS,
    CommitteeClaimError,
    validate_claim,
)
from scripts import record_claim

GOOD: dict[str, Any] = {
    "symbol": "rio",
    "agent": "comité · baissier",
    "side": "bear",
    "variable": "total_return",
    "comparator": "<=",
    "threshold": -15,
    "horizon_days": 90,
    "return_basis": "total",
    "argument": "Le minerai de fer recule.",
}

ARGS = [
    "--symbol", "rio",
    "--agent", "comité · baissier",
    "--side", "BEAR",
    "--variable", "total_return",
    "--comparator", "<=",
    "--threshold", "-15",
    "--horizon-days", "90",
    "--return-basis", "total",
    "--argument", "Le minerai de fer recule.",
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


def test_une_affirmation_de_rendement_total_est_inscriptible_et_normalisee():
    out = validate_claim(GOOD)
    assert out["symbol"] == "RIO"
    assert out["side"] == "BEAR"
    assert out["threshold"] == -15.0
    assert out["unit"] == "percent"
    assert out["return_basis"] == "total"
    assert out["notes"] is None


def test_l_outil_qui_tranche_vient_du_CATALOGUE_jamais_de_l_agent():
    assert validate_claim(GOOD)["resolution_tool"] == "ticker_ohlcv:1day"
    with pytest.raises(CommitteeClaimError, match="resolution_tool"):
        validate_claim(_with(resolution_tool="ticker_quote"))


@pytest.mark.parametrize("name", ["recorded_at", "id"])
def test_l_horodatage_et_l_identifiant_sont_refuses_en_entree(name: str):
    with pytest.raises(CommitteeClaimError, match=name):
        validate_claim(_with(**{name: "2026-11-10"}))


def test_un_NIVEAU_de_cours_est_refuse_avec_la_derive_mesuree():
    """Phase 0 §1 : « RIO ≥ 55 $ fin 2024 » était vraie et se lit fausse."""
    with pytest.raises(CommitteeClaimError, match="10,47 %"):
        validate_claim(_with(variable="price_level"))


def test_un_rendement_de_PRIX_est_refuse_comme_variable_et_comme_base():
    with pytest.raises(CommitteeClaimError, match="23 fenêtres sur 192"):
        validate_claim(_with(variable="price_return"))
    with pytest.raises(CommitteeClaimError, match="return_basis 'price'"):
        validate_claim(_with(return_basis="price"))


@pytest.mark.parametrize("variable", ["price_target", "macro_us_series"])
def test_une_variable_qui_ne_se_relit_pas_attend_le_job_du_lot_11c(variable: str):
    with pytest.raises(CommitteeClaimError, match="11c"):
        validate_claim(_with(variable=variable))


def test_une_variable_hors_catalogue_est_refusee_en_nommant_le_catalogue():
    with pytest.raises(CommitteeClaimError, match="hors catalogue.*total_return"):
        validate_claim(_with(variable="sentiment"))


def test_le_catalogue_couvre_les_huit_familles_de_la_phase_0_et_n_en_ouvre_qu_une():
    """Ouvrir une variable est une DÉCISION : ce test casse et il faut l'écrire."""
    assert len(CATALOGUE) == 8
    assert [k for k, v in CATALOGUE.items() if v["open"]] == ["total_return"]
    for name, entry in CATALOGUE.items():
        assert entry["tool"], name
        assert entry["open"] or entry["reason"], name


@pytest.mark.parametrize("threshold", [-100, -150.0, float("nan"), float("inf")])
def test_un_seuil_decide_d_avance_ou_non_fini_est_refuse(threshold: float):
    with pytest.raises(CommitteeClaimError, match="threshold"):
        validate_claim(_with(threshold=threshold))


@pytest.mark.parametrize("threshold", [True, "-15", None])
def test_un_seuil_qui_n_est_pas_un_nombre_est_refuse(threshold: Any):
    with pytest.raises(CommitteeClaimError, match="threshold"):
        validate_claim(_with(threshold=threshold))


@pytest.mark.parametrize("horizon", [0, 1827, 30.0, True])
def test_un_horizon_hors_bornes_ou_non_entier_est_refuse(horizon: Any):
    with pytest.raises(CommitteeClaimError, match="horizon_days"):
        validate_claim(_with(horizon_days=horizon))


@pytest.mark.parametrize("name", REQUIRED_FIELDS)
def test_chaque_champ_obligatoire_absent_est_refuse(name: str):
    with pytest.raises(CommitteeClaimError, match=name):
        validate_claim(_with(**{name: _DROP}))


@pytest.mark.parametrize("name", ["symbol", "agent", "argument"])
def test_un_texte_vide_une_fois_nettoye_est_refuse(name: str):
    with pytest.raises(CommitteeClaimError, match=name):
        validate_claim(_with(**{name: "   "}))


@pytest.mark.parametrize(
    ("name", "value"), [("side", "NEUTRAL"), ("comparator", ">"), ("comparator", "==")]
)
def test_un_cote_ou_un_comparateur_inconnu_est_refuse(name: str, value: str):
    with pytest.raises(CommitteeClaimError, match=name):
        validate_claim(_with(**{name: value}))


def test_un_champ_inconnu_est_refuse_et_non_ignore():
    with pytest.raises(CommitteeClaimError, match="champs inconnus : conviction"):
        validate_claim(_with(conviction=4))


def test_la_garde_ne_mute_pas_son_entree():
    fields = dict(GOOD)
    validate_claim(fields)
    assert fields == GOOD


def test_chaque_refus_s_ecrit_sur_la_console_cp1252_du_poste():
    """Doctrine : `→` ou `−` (U+2212) lèvent `UnicodeEncodeError` sous cp1252.

    Un refus qui plante en s'écrivant se lit comme un échec du script, pas
    comme une saisie refusée.
    """
    cases = [_with(variable=name) for name in CATALOGUE if not CATALOGUE[name]["open"]]
    cases += [_with(threshold=-100), _with(variable="sentiment"), _with(return_basis="price")]
    for fields in cases:
        with pytest.raises(CommitteeClaimError) as exc:
            validate_claim(fields)
        str(exc.value).encode("cp1252")


# --- Le schéma -----------------------------------------------------------------


def test_l_horodatage_a_un_defaut_SERVEUR_et_aucun_defaut_python():
    column = CommitteeClaim.__table__.c.recorded_at
    assert column.server_default is not None
    assert column.default is None
    assert column.nullable is False


def test_une_affirmation_n_a_PAS_de_colonne_de_modification_ni_de_verdict():
    """La résolution (11c) écrira dans sa propre table, jamais sur cette ligne."""
    names = set(CommitteeClaim.__table__.c.keys())
    assert not names & {"updated_at", "status", "outcome", "resolved_at", "verdict"}


def test_les_colonnes_sont_exactement_celles_que_la_garde_rend():
    names = set(CommitteeClaim.__table__.c.keys()) - {"id", "recorded_at"}
    assert names == set(validate_claim(GOOD))


def test_la_table_n_est_jamais_recreee_au_boot():
    assert "committee_claim" not in _RECREATED_WHEN_EMPTY


# --- Le script -----------------------------------------------------------------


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
                    await session.execute(select(CommitteeClaim).order_by(CommitteeClaim.id))
                ).scalars().all()
                return [row.to_dict() for row in found]

        return asyncio.run(_read())


def test_le_script_inscrit_une_ligne_horodatee_par_la_base():
    with _Engine() as db:
        assert record_claim.main(ARGS) == 0
        rows = db.rows()
    assert len(rows) == 1
    assert rows[0]["recorded_at"] is not None
    assert rows[0]["resolution_tool"] == "ticker_ohlcv:1day"
    assert rows[0]["symbol"] == "RIO"


def test_un_dry_run_n_ecrit_rien_et_n_a_pas_besoin_de_base(monkeypatch):
    monkeypatch.setattr(db_module, "AsyncSessionLocal", None)
    assert record_claim.main([*ARGS, "--dry-run"]) == 0


def test_une_saisie_refusee_sort_en_2_et_n_ecrit_rien():
    args = list(ARGS)
    args[args.index("total_return")] = "price_level"
    with _Engine() as db:
        assert record_claim.main(args) == 2
        assert db.rows() == []


def test_sans_base_le_script_sort_en_3(monkeypatch):
    monkeypatch.setattr(db_module, "AsyncSessionLocal", None)
    assert record_claim.main(ARGS) == 3


@pytest.mark.parametrize("flag", ["--update", "--delete", "--force", "--id"])
def test_le_script_n_a_AUCUN_drapeau_de_reecriture(flag: str):
    with pytest.raises(SystemExit):
        record_claim.main([*ARGS, flag, "x"])
