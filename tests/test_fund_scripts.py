"""Les deux scripts d'écriture du livre fictif — et ce qu'ils refusent de faire.

Un chemin d'écriture sans test est un chemin qui se vérifie en production.
Ces tests montent un vrai moteur `sqlite+aiosqlite`, remplacent la fabrique de
session du module `app.db.database` le temps de l'appel, et appellent `main()`
exactement comme le ferait la ligne de commande.

Ils vérifient aussi une ABSENCE : ni `--update`, ni `--delete`, ni `--force`.
C'est une propriété de l'outil, pas une consigne dans un document, et c'est
elle qui fait de la table un journal.
"""

from __future__ import annotations

import asyncio
from datetime import date
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.db import database as db_module
from app.db.models import (
    Base,
    DecisionLog,
    ExclusionEntry,
    FundPosition,
    FundProposal,
    HalalStatus,
    Universe,
)
from app.services.decision_log import RULES_VERSION
from app.services.exclusion_sources import SOURCE_KEYS
from app.services.ticker_mapping import resolve_quote_ticker
from scripts import record_proposal, value_fund_book

BUY_ARGS = [
    "--symbol", "mpwr",
    "--role", "FO · analyste actions",
    "--action", "BUY",
    "--conviction", "4",
    "--horizon-days", "180",
    "--thesis", "Marge brute en hausse six trimestres.",
]


async def _seed_compliant(factory: Any, *symbols: str) -> None:
    """Ce que la porte de conformité (R90) exige avant tout achat : les sept
    listes lues, le titre dans l'univers, un statut charia saisi et frais."""
    today = date.today()
    async with factory() as session:
        for key in SOURCE_KEYS:
            session.add(
                ExclusionEntry(
                    source=key, snapshot_date=today, company_name="Temoin",
                    name_clean="temoin", evidence_url="https://example.org",
                )
            )
        for symbol in symbols:
            session.add(
                Universe(
                    symbol=resolve_quote_ticker(symbol), snapshot_date=today,
                    snapshot_date_source="test",
                )
            )
            session.add(
                HalalStatus(
                    symbol=symbol, verdict="COMPLIANT", verified_source="test",
                    verified_at=today, valid_for_days=90,
                )
            )
        await session.commit()


class _Engine:
    """Moteur jetable branché à la place de celui de l'application."""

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
        await _seed_compliant(self.factory, "MPWR", "AIXA")

    def rows(self, model: Any) -> list[dict[str, Any]]:
        async def _read() -> list[dict[str, Any]]:
            async with self.factory() as session:
                found = (await session.execute(select(model).order_by(model.id))).scalars().all()
                return [row.to_dict() for row in found]

        return asyncio.run(_read())


# --- Ce que le script d'enregistrement fait ---------------------------------


def test_un_dry_run_n_ecrit_RIEN_et_n_a_pas_besoin_de_base():
    assert record_proposal.main([*BUY_ARGS, "--dry-run"]) == 0


def test_un_BUY_ecrit_la_proposition_ET_sa_ligne_en_attente_dans_la_meme_passe():
    """Une proposition sans ligne, ou une ligne sans proposition, n'existe jamais.

    Les deux insertions partagent une transaction : c'est ce qui évite le cas
    où une proposition serait enregistrée sans ligne fictive et ne serait donc
    jamais notée, tout en restant visible au journal.
    """
    with _Engine() as db:
        assert record_proposal.main(BUY_ARGS) == 0
        proposals = db.rows(FundProposal)
        positions = db.rows(FundPosition)

    assert len(proposals) == 1
    assert proposals[0]["symbol"] == "MPWR"  # normalisé en majuscules
    assert proposals[0]["recorded_at"] is not None  # posé par la BASE
    assert len(positions) == 1
    assert positions[0]["proposal_id"] == proposals[0]["id"]
    assert positions[0]["entry_price"] is None
    assert positions[0]["pending_reason"] == "no_session_after_proposal"


def test_le_symbole_de_COTATION_est_resolu_par_le_mapping_du_depot():
    """`AIXA` → `AIXA.DE`, jamais une heuristique locale.

    C'est le même mapping explicite que le portefeuille réel : la série de prix
    d'une ligne du livre et celle de la position détenue doivent être la même
    série, sinon les deux divergeraient sans que rien ne le dise.
    """
    with _Engine() as db:
        args = [*BUY_ARGS]
        args[args.index("--symbol") + 1] = "AIXA"
        assert record_proposal.main(args) == 0
        positions = db.rows(FundPosition)

    assert positions[0]["symbol"] == "AIXA"
    assert positions[0]["quote_symbol"] == "AIXA.DE"


def test_une_saisie_refusee_sort_en_2_et_n_ecrit_rien():
    with _Engine() as db:
        args = [*BUY_ARGS]
        args[args.index("--conviction") + 1] = "9"
        assert record_proposal.main(args) == 2
        assert db.rows(FundProposal) == []


def test_un_EXIT_sans_ligne_ouverte_est_REFUSE_et_n_ecrit_pas_la_proposition():
    """Un `EXIT` solde une ligne ; il n'en crée pas.

    Et il ne laisse pas de trace au journal quand il ne solde rien : une
    proposition `EXIT` orpheline compterait dans l'activité d'un poste sans
    correspondre à aucune décision exécutable.
    """
    with _Engine() as db:
        args = [
            "--symbol", "MPWR", "--role", "FO · analyste actions", "--action", "EXIT",
            "--conviction", "2", "--horizon-days", "1", "--thesis", "Thèse invalidée.",
        ]
        assert record_proposal.main(args) == 2
        assert db.rows(FundProposal) == []
        assert db.rows(FundPosition) == []


def test_un_EXIT_s_attache_a_la_ligne_du_MEME_POSTE_et_pas_deux_fois():
    """Le poste porte sa ligne de bout en bout — c'est ce qui rend la notation
    par poste interprétable. Et une ligne ne se solde qu'une fois : la garde
    est dans la requête (`WHERE exit_proposal_id IS NULL`).
    """
    exit_args = [
        "--symbol", "MPWR", "--role", "FO · analyste actions", "--action", "EXIT",
        "--conviction", "2", "--horizon-days", "1", "--thesis", "Thèse invalidée.",
    ]
    with _Engine() as db:
        assert record_proposal.main(BUY_ARGS) == 0
        assert record_proposal.main(exit_args) == 0
        positions = db.rows(FundPosition)
        proposals = db.rows(FundProposal)
        # Un second EXIT ne trouve plus de ligne ouverte pour ce poste.
        assert record_proposal.main(exit_args) == 2
        apres = db.rows(FundPosition)

    assert len(proposals) == 2
    assert positions[0]["exit_proposal_id"] == proposals[1]["id"]
    assert apres[0]["exit_proposal_id"] == positions[0]["exit_proposal_id"]


def test_un_EXIT_d_un_AUTRE_poste_ne_solde_pas_la_ligne():
    exit_autre = [
        "--symbol", "MPWR", "--role", "BO · contrôleur", "--action", "EXIT",
        "--conviction", "2", "--horizon-days", "1", "--thesis", "Je solde la ligne du voisin.",
    ]
    with _Engine() as db:
        assert record_proposal.main(BUY_ARGS) == 0
        assert record_proposal.main(exit_autre) == 2
        assert db.rows(FundPosition)[0]["exit_proposal_id"] is None


def test_la_porte_de_limites_BLOQUE_une_ligne_trop_grosse_et_rien_n_est_ecrit():
    """Lot 15-1 : 5 000 € sur un fonds de 10 000 € pèse 50 % (limite 20 %, #714)."""
    with _Engine() as db:
        assert record_proposal.main([*BUY_ARGS, "--notional-eur", "5000"]) == 2
        assert db.rows(FundProposal) == []
        assert db.rows(FundPosition) == []


def test_la_porte_juge_un_BUY_contre_les_lignes_DEJA_inscrites():
    """1 500 € passe seul (15 %) ; le second porte la ligne à 30 %."""
    with _Engine() as db:
        assert record_proposal.main([*BUY_ARGS, "--notional-eur", "1500"]) == 0
        assert record_proposal.main([*BUY_ARGS, "--notional-eur", "1500"]) == 2
        assert len(db.rows(FundProposal)) == 1


def test_un_REVIEW_s_inscrit_et_dit_pourquoi(capsys: pytest.CaptureFixture[str]):
    """Base de test sans secteur ni opérations : secteur et frais inconnus."""
    with _Engine() as db:
        assert record_proposal.main(BUY_ARGS) == 0
        assert len(db.rows(FundProposal)) == 1
    out = capsys.readouterr().out
    assert "porte de limites : REVIEW" in out
    assert "sector_unknown" in out and "fee_unknown" in out


def test_un_REVIEW_inscrit_garde_son_verdict_et_ses_regles_au_journal():
    """R121-2 : ce que la porte AFFICHAIT seulement est maintenant gardé."""
    with _Engine() as db:
        assert record_proposal.main(BUY_ARGS) == 0
        proposal = db.rows(FundProposal)[0]
        decisions = db.rows(DecisionLog)

    assert len(decisions) == 1
    decision = decisions[0]
    assert decision["proposal_id"] == proposal["id"]
    assert decision["outcome"] == "written"
    assert decision["gate_verdict"] == "REVIEW"
    assert {r["code"] for r in decision["rules_triggered"]} == {"sector_unknown", "fee_unknown"}
    assert decision["snapshot"]["cash"]["cash_eur"] == 10_000.0
    assert decision["snapshot"]["weights"]["line_after"] == pytest.approx(1000 / 9990)
    assert decision["rules_version"] == RULES_VERSION
    assert decision["recorded_at"] is not None  # posé par la BASE
    # Aucune prévision donnée : NULL, pas un défaut.
    assert [decision[k] for k in ("probability", "p10", "p50", "p90", "model")] == [None] * 5


def test_un_BLOCK_entre_au_journal_sans_proposition():
    with _Engine() as db:
        assert record_proposal.main([*BUY_ARGS, "--notional-eur", "5000"]) == 2
        assert db.rows(FundProposal) == []
        decisions = db.rows(DecisionLog)

    assert len(decisions) == 1
    assert decisions[0]["outcome"] == "blocked"
    assert decisions[0]["proposal_id"] is None
    assert decisions[0]["gate_verdict"] == "BLOCK"
    assert "line_limit" in {r["code"] for r in decisions[0]["rules_triggered"]}


def test_la_prevision_donnee_est_gardee_telle_quelle():
    with _Engine() as db:
        args = [
            *BUY_ARGS, "--probability", "0.55", "--range", "-12", "4", "18.5",
            "--prompt-version", "comite-v1", "--model", "claude-opus-5-5",
        ]
        assert record_proposal.main(args) == 0
        decision = db.rows(DecisionLog)[0]

    assert decision["probability"] == 0.55
    assert (decision["p10"], decision["p50"], decision["p90"]) == (-12.0, 4.0, 18.5)
    assert decision["prompt_version"] == "comite-v1"
    assert decision["model"] == "claude-opus-5-5"


def test_une_prevision_incoherente_sort_en_2_et_n_ecrit_rien():
    with _Engine() as db:
        assert record_proposal.main([*BUY_ARGS, "--range", "5", "1", "9"]) == 2
        assert record_proposal.main([*BUY_ARGS, "--probability", "1.2"]) == 2
        assert db.rows(FundProposal) == []
        assert db.rows(DecisionLog) == []


def test_un_EXIT_entre_au_journal_sans_porte():
    exit_args = [
        "--symbol", "MPWR", "--role", "FO · analyste actions", "--action", "EXIT",
        "--conviction", "2", "--horizon-days", "1", "--thesis", "Thèse invalidée.",
    ]
    with _Engine() as db:
        assert record_proposal.main(BUY_ARGS) == 0
        assert record_proposal.main(exit_args) == 0
        decisions = db.rows(DecisionLog)

    assert [d["action"] for d in decisions] == ["BUY", "EXIT"]
    assert decisions[1]["gate_verdict"] is None
    assert decisions[1]["rules_triggered"] is None


def test_la_route_du_journal_sert_les_verdicts_filtres_et_fenetres():
    """Le MCP LIT le journal par `fund_proposals` ; aucun outil ne l'écrit."""
    from app.routes import fund

    with _Engine():
        assert record_proposal.main([*BUY_ARGS, "--notional-eur", "5000"]) == 2
        args = [*BUY_ARGS]
        args[args.index("--symbol") + 1] = "AIXA"
        assert record_proposal.main(args) == 0
        data = asyncio.run(fund.get_fund_proposals(role=None, symbol=None, limit=1))["data"]
        only = asyncio.run(fund.get_fund_proposals(role=None, symbol="mpwr", limit=100))["data"]

    page = data["decisions"]
    assert [r["symbol"] for r in page["rows"]] == ["AIXA"]  # le plus récent d'abord
    assert page["rows_available"] == 2 and page["truncated"] is True
    assert page["rules_version_current"] == RULES_VERSION
    assert page["rows"][0]["rules_triggered"][0]["code"] in {"sector_unknown", "fee_unknown"}
    assert [r["outcome"] for r in only["decisions"]["rows"]] == ["blocked"]


def test_sans_base_le_script_sort_en_3_et_le_dit():
    original = db_module.AsyncSessionLocal
    db_module.AsyncSessionLocal = None
    try:
        assert record_proposal.main(BUY_ARGS) == 3
    finally:
        db_module.AsyncSessionLocal = original


# --- Ce que les deux scripts REFUSENT de faire ------------------------------


@pytest.mark.parametrize("flag", ["--update", "--delete", "--force", "--recorded-at"])
def test_le_script_de_saisie_n_a_AUCUN_drapeau_de_reecriture(flag: str):
    """L'ajout seul est une propriété de l'OUTIL, pas une consigne écrite.

    `--recorded-at` est dans cette liste pour la même raison que les trois
    autres : un horodatage fourni par l'appelant daterait la transcription, et
    « prix d'entrée = première clôture APRÈS la proposition » tomberait avec.
    """
    with pytest.raises(SystemExit):
        record_proposal.main([*BUY_ARGS, flag, "x"])


def test_le_job_du_soir_sort_en_3_sans_base_plutot_que_de_ne_rien_faire():
    original = db_module.AsyncSessionLocal
    db_module.AsyncSessionLocal = None
    try:
        assert value_fund_book.main([]) == 3
    finally:
        db_module.AsyncSessionLocal = original


def test_le_job_du_soir_refuse_un_instant_ILLISIBLE():
    assert value_fund_book.main(["--now", "hier soir"]) == 1


def test_le_job_du_soir_est_dans_la_grille_avec_sa_cadence_et_son_seuil():
    """La règle du dépôt appliquée à ce lot : planification, seuil d'âge, watchdog.

    Les trois se vérifient ailleurs de façon générique (`test_scheduled_refresh`
    parcourt toute la grille) ; ce test épingle que le jeu du livre fictif EST
    dans la grille, parce que l'oubli le plus probable n'est pas une cadence
    fausse — c'est une table peuplée dont personne ne lit l'âge.
    """
    from app import config
    from app.routes.health import _FRESHNESS_SOURCES
    from app.services.scheduled_refresh import JOBS

    job = JOBS["fund_valuation"]
    # La valorisation PUIS le passage du comité (lot 11c-2b2) : `run_steps`
    # s'arrête au premier échec, donc cet ordre est ce qui garantit qu'un
    # passage en échec n'empêche jamais la séance du livre d'être écrite.
    # TROIS étapes depuis S10-1 (R116) : la valorisation, les créances, puis
    # le SECOND avis sur les clôtures que la première vient d'écrire.
    # L'ordre est la garantie — un contrôle placé avant vérifierait une
    # valorisation qui n'existe pas encore.
    assert job.steps == (
        ("scripts.value_fund_book",),
        ("scripts.resolve_claims",),
        ("scripts.check_fund_closes",),
    )
    assert job.scheduled is True
    assert job.dataset in config.FRESHNESS_MAX_AGE_DAYS
    assert job.dataset in _FRESHNESS_SOURCES
    assert len({j.lock_key for j in JOBS.values()}) == len(JOBS)
