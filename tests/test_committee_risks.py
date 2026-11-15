"""Lot 11d-1 — le dossier des risques du comité noté.

Quatre choses sont verrouillées ici, et aucune ne casserait autrement :

1. **la clé** : `nfkc_casefold_espaces`, le comparateur que la Phase 0
   (`docs/phase0/comite-risques.md` §4.2) a retenu — rejoué ici sur SES
   familles de chaînes, à travers le module de l'application et non la sonde :
   48 retapes sur 48 reconnues, 0 paire minimale fusionnée ;
2. **la liste figée** : les inscriptions STRICTEMENT antérieures au `drawn_at`
   du tirage (§4.1), du seul titre du tirage ; un dossier vide rend une liste
   vide, jamais `None` (§5.4) ;
3. **le schéma** : horloge de la base, ajout seul, `UNIQUE(symbol, label_key)`
   vérifiée sur une base réelle, étiquette et clé côte à côte ;
4. **le script** : ajout seul, `--dry-run` sans base, 2 sur un refus ou un
   doublon, 3 sans base — le contrat de `record_claim` et `record_draw`.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from typing import Any

import pytest
from sqlalchemy import insert, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.db import database as db_module
from app.db.database import _RECREATED_WHEN_EMPTY
from app.db.models import Base, CommitteeClaim, CommitteeRisk
from app.services.committee_risks import (
    COMPARATOR,
    REQUIRED_FIELDS,
    CommitteeRiskError,
    check_new_risk,
    frozen_risks,
    label_key,
    validate_risk,
)
from scripts import measure_comite_risques as phase0
from scripts import record_risk

GOOD: dict[str, Any] = {"symbol": "rio", "label": "  risque de change "}

ARGS = ["--symbol", "rio", "--label", "risque de change"]

T0 = datetime(2026, 11, 16, 9, 0, tzinfo=timezone.utc)


def _row(label: str, at: datetime, symbol: str = "RIO", **extra: Any) -> dict[str, Any]:
    return {**validate_risk({"symbol": symbol, "label": label}), "recorded_at": at, **extra}


# --- La clé --------------------------------------------------------------------


def test_le_comparateur_est_CELUI_que_la_phase_0_a_retenu():
    assert COMPARATOR == "nfkc_casefold_espaces"
    assert phase0.comparator_table()["chosen"] == COMPARATOR


def test_la_cle_rejoue_la_phase_0_48_retapes_sur_48():
    """§4.2, rejoué par le MODULE DE L'APPLICATION : une sonde et un code qui
    divergeraient feraient servir un comparateur que personne n'a mesuré."""
    caught = sum(
        label_key(variant) == label_key(label)
        for label in phase0.BASE_LABELS
        for variant in phase0.variants(label).values()
    )
    assert caught == 48
    for label in phase0.BASE_LABELS:
        for variant in phase0.variants(label).values():
            assert label_key(variant) == phase0.COMPARATORS[COMPARATOR](variant)


def test_la_cle_ne_fusionne_AUCUNE_paire_minimale():
    """`marché` et `marche` sont deux risques : retirer les accents en fusionnait 6."""
    assert [p for p in phase0.MINIMAL_PAIRS if label_key(p[0]) == label_key(p[1])] == []


def test_la_limite_nommee_de_la_phase_0_reste_vraie():
    """§4.2 : l'apostrophe typographique n'est pas l'apostrophe droite pour NFKC.
    Si ce test tombe, la limite écrite dans le document est devenue fausse."""
    assert label_key("rupture d’approvisionnement") != label_key("rupture d'approvisionnement")


# --- La garde ------------------------------------------------------------------


def test_une_inscription_valide_porte_l_etiquette_ET_sa_cle():
    assert validate_risk(GOOD) == {
        "symbol": "RIO",
        "label": "risque de change",
        "label_key": "risque de change",
        "comparator": COMPARATOR,
    }


def test_l_etiquette_garde_sa_casse_et_ses_accents_la_cle_les_replie():
    out = validate_risk({"symbol": "RIO", "label": "Dépendance  à un CLIENT"})
    assert out["label"] == "Dépendance  à un CLIENT"
    assert out["label_key"] == "dépendance à un client"


@pytest.mark.parametrize("name", ["recorded_at", "id", "label_key", "comparator"])
def test_l_horodatage_l_identifiant_et_la_cle_sont_refuses_en_entree(name: str):
    """Une clé fournie par l'opérateur pourrait ne pas être celle de l'étiquette."""
    with pytest.raises(CommitteeRiskError, match=name):
        validate_risk({**GOOD, name: "x"})


@pytest.mark.parametrize("name", REQUIRED_FIELDS)
def test_chaque_champ_obligatoire_absent_est_refuse(name: str):
    fields = dict(GOOD)
    fields.pop(name)
    with pytest.raises(CommitteeRiskError, match=name):
        validate_risk(fields)


@pytest.mark.parametrize("name", ["symbol", "label"])
@pytest.mark.parametrize("value", ["   ", " ", 3, None])
def test_un_champ_vide_ou_non_textuel_est_refuse(name: str, value: Any):
    with pytest.raises(CommitteeRiskError, match=name):
        validate_risk({**GOOD, name: value})


def test_un_champ_inconnu_est_refuse_et_non_ignore():
    with pytest.raises(CommitteeRiskError, match="champs inconnus : severity"):
        validate_risk({**GOOD, "severity": 3})


def test_la_garde_ne_mute_pas_son_entree():
    fields = dict(GOOD)
    validate_risk(fields)
    assert fields == GOOD


def test_chaque_refus_s_ecrit_sur_la_console_cp1252_du_poste():
    cases = [{**GOOD, "label": " "}, {**GOOD, "label_key": "x"}, {"symbol": "RIO"}, {**GOOD, "x": 1}]
    for fields in cases:
        with pytest.raises(CommitteeRiskError) as exc:
            validate_risk(fields)
        str(exc.value).encode("cp1252")


# --- La liste figée ------------------------------------------------------------


def test_la_liste_figee_est_STRICTEMENT_anterieure_au_tirage():
    """§4.1 : une inscription faite à l'instant du tirage ou après est faite en
    pouvant connaître le baissier ; elle compte pour les tirages suivants."""
    before = _row("risque de change", T0 - timedelta(seconds=1), id=1)
    same = _row("endettement à taux variable", T0, id=2)
    after = _row("expiration d'un brevet", T0 + timedelta(seconds=1), id=3)
    out = frozen_risks([after, same, before], symbol="RIO", drawn_at=T0)
    assert [r["id"] for r in out] == [1]


def test_la_liste_figee_ne_porte_que_le_TITRE_du_tirage():
    out = frozen_risks(
        [_row("risque de change", T0 - timedelta(days=1), symbol="EOG", id=1)],
        symbol="RIO",
        drawn_at=T0,
    )
    assert out == []


def test_un_dossier_vide_rend_une_liste_VIDE_et_jamais_none():
    assert frozen_risks([], symbol="RIO", drawn_at=T0) == []


def test_la_liste_figee_est_rangee_par_inscription():
    rows = [
        _row("b", T0 - timedelta(hours=1), id=2),
        _row("a", T0 - timedelta(hours=2), id=1),
    ]
    assert [r["id"] for r in frozen_risks(rows, symbol="RIO", drawn_at=T0)] == [1, 2]


def test_des_horloges_naive_et_datee_sont_refusees_plutot_que_comparees():
    with pytest.raises(CommitteeRiskError, match="fuseau"):
        frozen_risks(
            [_row("a", datetime(2026, 11, 16, 8, 0), id=1)], symbol="RIO", drawn_at=T0
        )


# --- La règle du baissier ------------------------------------------------------


def test_un_risque_ABSENT_de_la_liste_figee_est_neuf():
    frozen = [_row("risque de change", T0 - timedelta(days=1), id=1)]
    assert check_new_risk("rupture d'approvisionnement", frozen) == {
        "label": "rupture d'approvisionnement",
        "label_key": "rupture d'approvisionnement",
        "comparator": COMPARATOR,
    }


@pytest.mark.parametrize(
    "retape", ["Risque de change", "RISQUE DE CHANGE", " risque  de change", "risque de change"]
)
def test_une_RETAPE_d_un_risque_au_dossier_est_refusee_et_le_nomme(retape: str):
    frozen = [_row("risque de change", T0 - timedelta(days=1), id=7)]
    with pytest.raises(CommitteeRiskError, match="#7") as exc:
        check_new_risk(retape, frozen)
    str(exc.value).encode("cp1252")


def test_contre_un_dossier_vide_tout_risque_est_neuf():
    assert check_new_risk("marché", [])["label_key"] == "marché"


def test_une_paire_minimale_reste_un_risque_neuf():
    frozen = [_row("marché", T0 - timedelta(days=1), id=1)]
    assert check_new_risk("marche", frozen)["label_key"] == "marche"


def test_une_cle_ecrite_par_un_AUTRE_comparateur_n_est_pas_comparee():
    """La clé est écrite par ligne pour que changer de comparateur ne réécrive
    pas le passé ; la comparer à une clé d'un autre comparateur serait un
    verdict sans règle."""
    frozen = [{**_row("risque de change", T0 - timedelta(days=1), id=1), "comparator": "exact"}]
    with pytest.raises(CommitteeRiskError, match="comparateur"):
        check_new_risk("exposition au dollar", frozen)


def test_une_etiquette_vide_n_est_pas_un_risque_neuf():
    with pytest.raises(CommitteeRiskError, match="label"):
        check_new_risk("  ", [])


# --- Le schéma -----------------------------------------------------------------


def test_l_horodatage_a_un_defaut_SERVEUR_et_aucun_defaut_python():
    column = CommitteeRisk.__table__.c.recorded_at
    assert column.server_default is not None
    assert column.default is None
    assert column.nullable is False


def test_le_dossier_n_a_PAS_de_colonne_de_modification():
    names = set(CommitteeRisk.__table__.c.keys())
    assert not names & {"updated_at", "status", "deleted_at", "retired_at", "active"}


def test_les_colonnes_sont_exactement_celles_que_la_garde_rend():
    names = set(CommitteeRisk.__table__.c.keys()) - {"id", "recorded_at"}
    assert names == set(validate_risk(GOOD))


def test_aucune_colonne_neuve_sur_committee_claim():
    """Phase 0 §5 : table neuve, aucun ALTER sur une table peuplée."""
    assert not set(CommitteeClaim.__table__.c.keys()) & {"risk_id", "label", "label_key"}


def test_la_table_n_est_jamais_recreee_au_boot():
    assert "committee_risk" not in _RECREATED_WHEN_EMPTY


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
                    await session.execute(select(CommitteeRisk).order_by(CommitteeRisk.id))
                ).scalars().all()
                return [row.to_dict() for row in found]

        return asyncio.run(_read())


def test_le_script_inscrit_un_risque_horodate_par_la_base():
    with _Engine() as db:
        assert record_risk.main(ARGS) == 0
        rows = db.rows()
    assert len(rows) == 1
    row = rows[0]
    assert row["recorded_at"] is not None
    assert (row["symbol"], row["label"], row["label_key"]) == (
        "RIO", "risque de change", "risque de change"
    )
    assert row["comparator"] == COMPARATOR


def test_une_RETAPE_au_dossier_du_meme_titre_sort_en_2_sans_rien_ecrire():
    with _Engine() as db:
        assert record_risk.main(ARGS) == 0
        assert record_risk.main(["--symbol", "RIO", "--label", "RISQUE  de change"]) == 2
        assert len(db.rows()) == 1


def test_la_meme_etiquette_sur_un_AUTRE_titre_s_inscrit():
    """Le dossier est celui du titre (Phase 0 §5.1)."""
    with _Engine() as db:
        assert record_risk.main(ARGS) == 0
        assert record_risk.main(["--symbol", "EOG", "--label", "risque de change"]) == 0
        assert len(db.rows()) == 2


def test_l_unicite_est_tenue_par_le_SCHEMA_et_pas_seulement_par_le_script():
    with _Engine() as db:

        async def twice(session: AsyncSession) -> None:
            await session.execute(insert(CommitteeRisk).values(**validate_risk(GOOD)))
            await session.execute(
                insert(CommitteeRisk).values(
                    **validate_risk({"symbol": "RIO", "label": "Risque de change"})
                )
            )
            await session.commit()

        async def run() -> None:
            async with db.factory() as session:
                await twice(session)

        with pytest.raises(IntegrityError):
            asyncio.run(run())


def test_un_dry_run_n_ecrit_rien_et_n_a_pas_besoin_de_base(monkeypatch):
    monkeypatch.setattr(db_module, "AsyncSessionLocal", None)
    assert record_risk.main([*ARGS, "--dry-run"]) == 0


def test_une_saisie_refusee_sort_en_2_et_n_ecrit_rien():
    with _Engine() as db:
        assert record_risk.main(["--symbol", "RIO", "--label", "   "]) == 2
        assert db.rows() == []


def test_sans_base_le_script_sort_en_3(monkeypatch):
    monkeypatch.setattr(db_module, "AsyncSessionLocal", None)
    assert record_risk.main(ARGS) == 3


@pytest.mark.parametrize("flag", ["--update", "--delete", "--force", "--id", "--label-key"])
def test_le_script_n_a_AUCUN_drapeau_de_reecriture(flag: str):
    with pytest.raises(SystemExit):
        record_risk.main([*ARGS, flag, "x"])
