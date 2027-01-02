"""Point d'entrée UNIQUE des refresh planifiés.

    python -m scripts.scheduled_refresh --list
    python -m scripts.scheduled_refresh --job discovery_market
    python -m scripts.scheduled_refresh --job thirteenf --dry-run
    python -m scripts.scheduled_refresh --job universe --force

## Pourquoi un point d'entrée et pas six commandes de cron

Six commandes, ce sont six endroits où poser la même garde, et six endroits où
l'oublier. Les six scripts d'ingestion existants sont bons — ils sont
idempotents, ils valident avant d'écrire, ils rendent un code de sortie
discipliné — mais aucun ne sait **s'il est utile de le lancer**. Ils font le
travail qu'on leur demande, à chaque fois, intégralement.

Ce module ajoute les quatre choses qui manquent, une fois pour tous :

1. **Il lit l'âge du jeu AVANT de travailler.** Un jeu encore frais ne se
   retravaille pas. Conséquence directe : une exécution ratée se rattrape toute
   seule au tour suivant (le jeu est encore vieux), et une exécution en double
   ne coûte presque rien (une requête `max(snapshot_date)`, puis la sortie).
2. **Il respecte la règle de publication de la source.** Le 13F n'est pas un
   jeu qu'on rafraîchit : c'est un jeu que la SEC publie, 70 jours après la
   clôture. Un cron déclenché avant retéléchargerait 180 Mo pour réécrire les
   mêmes lignes.
3. **Il journalise UNE ligne** qui dit ce qu'il a fait ou pas fait, et il en
   garde une trace en base (`scheduler_runs`), parce que le code de sortie part
   dans des journaux que personne n'ouvre sans raison.
4. **Il sort en code non nul quand le travail a échoué.** Sans ça, un cron qui
   échoue tous les jours ressemble à un cron qui marche : le jeu vieillit,
   l'alerte de péremption finit par s'allumer des semaines plus tard, et rien
   ne dit que la cause est une exécution qui a essayé et raté.

## Codes de sortie — mêmes conventions que les scripts qu'il appelle

| code | sens |
|---|---|
| **0** | travail fait, OU rien à faire (jeu frais, rien de publié, verrou tenu) |
| **1** | au moins une étape a échoué |
| **2** | usage invalide (job inconnu) |
| **3** | base indisponible — on ne peut même pas lire l'âge |

**« Rien à faire » sort en 0 et c'est délibéré.** Un `skip` n'est pas une
panne ; le faire sortir en non nul apprendrait à ignorer les alertes du cron,
ce qui coûterait exactement la panne qu'on cherche à voir.

## Le verrou : consultatif Postgres, et rien en base

`pg_try_advisory_lock` prend un verrou attaché à la SESSION : il tombe tout
seul si le process meurt, se déconnecte ou est tué par la plateforme. Une table
de verrous aurait le défaut inverse — un conteneur tué au milieu laisse une
ligne « en cours » que plus rien n'efface, et le job suivant refuse de partir
pour toujours. Un verrou qui survit à celui qui le tenait est pire que pas de
verrou.

Sur un moteur sans verrou consultatif (SQLite, en test), l'acquisition réussit
toujours et le dit dans le journal : la garde d'âge reste la protection
principale, et deux exécutions simultanées sur le même jeu ne peuvent de toute
façon qu'écrire les mêmes lignes (tous les `refresh_*` sont des upserts
idempotents).

## Les étapes tournent en SOUS-PROCESSUS

Pas par import. Trois raisons, dans l'ordre :

1. **Le code de sortie est ce qui nous intéresse**, et il vient gratuitement
   d'un sous-processus. Appeler `main()` par import obligerait à faire
   confiance à chaque script pour ne jamais lever au-dessus de sa propre garde.
2. **Chaque étape part d'un process neuf** : le parse de 1,4 Go de
   `refresh_bulk_facts` ne laisse rien derrière lui pour l'étape suivante.
3. **La commande journalisée est exactement celle qu'un humain peut recopier**
   pour rejouer l'étape à la main.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import subprocess
import sys
import time
from datetime import date, datetime, timezone
from typing import Any, Awaitable, Callable, Iterable

from sqlalchemy import func, not_, select

# Charge .env avant l'import de app.db.database, qui lit DATABASE_URL à l'import.
from app import config  # noqa: F401
from app.db.database import engine
from app.db.models import (
    AnalystEstimatesCapture,
    CvmFinancialMetrics,
    DiscoveryMetrics,
    EurostatObservation,
    ExclusionSourceState,
    FailsToDeliverFile,
    FinancialMetrics,
    ForeignReportCheck,
    FundCloseCheck,
    FundValuation,
    InsiderForm345Line,
    MacroRegimeStress,
    OffExchangeShortShare,
    OfrObservation,
    PresentedStatements,
    SectorConstituentSnapshot,
    ProxyContestCheck,
    RevenueSegments,
    SchedulerRun,
    TenKSectionCheck,
    ThirteenFBreadth,
    TreasuryFiscalValue,
    Universe,
    ValuationMultiplesCapture,
    WorldBankIndicatorValue,
    YahooLineWatch,
)
from app.db.models import BisSeries
from app.db.models import ImfFiscalSeries
from app.db.models import EiaCoalSeries
from app.db.models import ClimatOniSeries
from app.db.models import FaoFoodPriceSeries
from app.db.models import FaostatProductionFile
from app.db.models import UsgsMcsEdition
from app.db.models import FuturesCurveClose
from app.log_redaction import install_secret_redaction
from app.models.universe import PROVENANCE_B3_LISTED, PROVENANCE_FINANCEDATABASE
from app.services.scheduled_refresh import JOBS, NOT_SCHEDULED, Decision, Job, decide
from app.services.thirteenf import latest_available_quarter, quarter_end

logger = logging.getLogger("scheduled_refresh")


# La colonne qui date chaque jeu. Volontairement définie ICI et non dans
# `app/services/scheduled_refresh.py` : ce module-là ne doit rien savoir de
# SQLAlchemy pour rester testable sans base, et `/api/v1/health` a déjà sa
# propre table de correspondance pour la même raison.
_SNAPSHOT_COLUMNS: dict[str, Any] = {
    "universe": Universe.snapshot_date,
    "thirteenf_breadth": ThirteenFBreadth.snapshot_date,
    "financial_metrics": FinancialMetrics.snapshot_date,
    "analyst_estimates_capture": AnalystEstimatesCapture.snapshot_date,
    # D236-5 : ce qui vieillit est NOTRE passage, pas une date publiée par
    # Yahoo — ses états n'en portent aucune. Même décision que
    # `macro_regime_stress.computed_on`.
    "yahoo_line_watch": YahooLineWatch.checked_on,
    "discovery_metrics_market": DiscoveryMetrics.market_snapshot_date,
    "discovery_metrics_insiders": DiscoveryMetrics.insider_snapshot_date,
    "insider_form345_lines": InsiderForm345Line.snapshot_date,
    "cvm_financial_metrics": CvmFinancialMetrics.snapshot_date,
    "discovery_metrics_market_bvmf": DiscoveryMetrics.market_snapshot_date,
    "universe_b3_listed": Universe.snapshot_date,
    # Livre fictif : la date de la SÉANCE valorisée, jamais `recorded_at`.
    # Un passage relancé à la main ce soir pour une séance ancienne
    # porterait un `recorded_at` du jour, et le planificateur croirait le
    # jeu frais — ce qui vieillit est la donnée, pas son écriture.
    "fund_valuation": FundValuation.session_date,
    "fund_close_check": FundCloseCheck.session_date,
    # R72-2a : la séance calculée, même raison que le livre fictif.
    "offexchange_short_share": OffExchangeShortShare.session_date,
    # Même raison que dans `/health` : ce qui vieillit ici est la DATE DE
    # VÉRIFICATION, pas l'instantané — une liste inchangée depuis 16 mois
    # (AFSC) n'écrit rien et ne doit pas pour autant paraître périmée.
    "exclusions": ExclusionSourceState.last_checked_on,
    "macro_regime_stress": MacroRegimeStress.computed_on,
    "presented_statements": PresentedStatements.checked_on,
    "fails_to_deliver": FailsToDeliverFile.checked_on,
    "proxy_contests": ProxyContestCheck.checked_on,
    "foreign_reports": ForeignReportCheck.checked_on,
    "revenue_segments": RevenueSegments.checked_on,
    "tenk_sections": TenKSectionCheck.checked_on,
    "valuation_multiples_capture": ValuationMultiplesCapture.capture_date,
    "eurostat_observations": EurostatObservation.captured_on,
    "treasury_fiscal": TreasuryFiscalValue.captured_on,
    "bis": BisSeries.checked_on,
    # Banque mondiale, WDI (R131) : le jour de CAPTURE, réécrit sur chaque
    # ligne relue — jamais l'année de la valeur, qui a un an quand tout va bien.
    "worldbank_wdi": WorldBankIndicatorValue.captured_on,
    "imf_fiscal": ImfFiscalSeries.checked_on,
    # R149-5b : seconde étape de `worldbank_wdi`, le jour de la vérification.
    "eia_coal": EiaCoalSeries.checked_on,
    # R151 : seconde étape de `bis`, le jour de la vérification.
    "climat_oni": ClimatOniSeries.checked_on,
    # R152 : troisième étape de `bis`, le jour de la vérification.
    "fao_food_prices": FaoFoodPriceSeries.checked_on,
    # R154 : quatrième étape de `bis`, le jour de la vérification de l'archive.
    "faostat_production": FaostatProductionFile.checked_on,
    # R162 : troisième étape de `worldbank_wdi`, le jour de la vérification.
    "usgs_minerals": UsgsMcsEdition.checked_on,
    # R171 : seconde étape de `valuation_multiples`, le jour de la lecture.
    "futures_curve": FuturesCurveClose.captured_on,
    "ofr_observations": OfrObservation.checked_on,
    # Secteurs France (P30 étape 2) : la séance capturée.
    "sector_constituent_snapshot": SectorConstituentSnapshot.session_date,
}

# Les jeux dont l'âge se lit sur un SOUS-ENSEMBLE de lignes. Même registre
# additif que dans `/api/v1/health`, et pour la même raison : sans filtre, une
# tranche hériterait de l'âge de l'autre, donc le planificateur la croirait
# fraîche et ne travaillerait jamais. Une garde d'âge qui lit la mauvaise ligne
# rend le job inerte sans rien casser de visible.
#
# **LA RÈGLE, et elle vaut dans LES DEUX SENS : deux jeux qui partagent une
# colonne de date doivent TOUS DEUX porter un filtre.** Sinon celui qui écrit
# le plus souvent date celui qui écrit le moins souvent, et laquelle des deux
# moitiés masque l'autre ne dépend pas de l'ordre d'arrivée des chantiers mais
# de la CADENCE d'écriture. Ce commentaire ne raisonnait que dans un sens — la
# tranche brésilienne héritant de l'américaine — et c'est l'autre sens qui est
# arrivé en production.
#
# La tranche BVMF, nommée UNE FOIS et réutilisée par son complément juste en
# dessous : la négation d'une expression ne peut pas se désynchroniser d'elle,
# là où un second littéral `"%.SA"` le pourrait.
_BVMF_SLICE = DiscoveryMetrics.symbol.like("%.SA")

_SNAPSHOT_FILTERS: dict[str, Any] = {
    "discovery_metrics_market_bvmf": _BVMF_SLICE,
    # **ET LA TRANCHE AMÉRICAINE — c'est ICI que l'oubli coûtait vraiment.**
    # `/health` ne fait que DIRE l'âge ; `read_snapshot_date` DÉCIDE. Sans ce
    # filtre, le `max()` nu trouvait la date du jour écrite 90 minutes plus tôt
    # par `b3_market_cap` sur les 546 lignes `.SA`, et `discovery_market`
    # rendait `skip` — **tous les jours ouvrés, et pour toujours**. Journal réel
    # relevé dans `scheduler_runs` : `skipped | frais : 0 j < 1 j` les 2, 5, 6,
    # 7, 8 et 9 octobre 2026, soit chaque passage du cron depuis la première
    # écriture brésilienne. Les capitalisations, Piotroski, Altman, ROIC, SIC et
    # achats d'initiés des 6 989 émetteurs US ne se rafraîchissaient plus.
    #
    # Rien ne cassait, rien ne criait : `/health` servait `stale: false` parce
    # qu'il lisait la même date fausse que le planificateur. **Deux lecteurs
    # faux de la même façon se confirment l'un l'autre** — c'est pour ça que la
    # garde qui compte est structurelle (complétude des filtres par colonne
    # partagée) et pas une comparaison des deux registres entre eux.
    #
    # Mesures : `docs/phase0/discovery-metrics-symmetric-filter.md`,
    # décision : `docs/discovery-metrics-symmetric-filter.md`.
    "discovery_metrics_market": not_(_BVMF_SLICE),
    # La tranche B3 d'`universe`, par sa COLONNE de provenance et jamais par le
    # suffixe `.SA` : l'univers porte 1 453 lignes `.SA` venues de
    # FinanceDatabase, dont 659 BDR.
    "universe_b3_listed": Universe.provenance == PROVENANCE_B3_LISTED,
    # **ET l'univers amont, restreint lui aussi — c'est la moitié qu'on
    # oublie, et c'est une panne MUETTE.** `read_snapshot_date` lit
    # `max(snapshot_date)` : sans ce filtre, l'ingestion B3 du mois rendrait
    # l'univers FinanceDatabase perpétuellement « frais » (jamais plus de 31
    # jours, pour une garde de 60) et le job trimestriel `universe` ne
    # travaillerait **plus jamais**. Rien ne casserait, rien ne crierait : le
    # jeu vieillirait simplement sans fin.
    "universe": Universe.provenance == PROVENANCE_FINANCEDATABASE,
}


class DatabaseUnavailable(RuntimeError):
    """La base ne répond pas — on ne peut même pas décider."""


# ---------------------------------------------------------------------------
# Lecture de l'âge
# ---------------------------------------------------------------------------


async def read_snapshot_date(dataset: str) -> date | None:
    """`max(<colonne de date>)` du jeu, ou `None` si la table est vide.

    Une table absente ou illisible rend `None` elle aussi, et `decide` en
    conclura qu'il faut travailler. C'est le bon défaut : on préfère un refresh
    inutile à un jeu jamais construit parce qu'une lecture a échoué.
    """
    if engine is None:
        raise DatabaseUnavailable("DATABASE_URL absente")
    column = _SNAPSHOT_COLUMNS[dataset]
    statement = select(func.max(column))
    condition = _SNAPSHOT_FILTERS.get(dataset)
    if condition is not None:
        statement = statement.where(condition)
    async with engine.connect() as conn:
        try:
            return (await conn.execute(statement)).scalar_one_or_none()
        except Exception as exc:  # noqa: BLE001 — table pas encore créée
            logger.info("âge de %s illisible (%s) : traité comme absent", dataset, exc)
            return None


async def read_thirteenf_published_through() -> date | None:
    """Fin du dernier trimestre 13F déjà ingéré, pour la règle de publication."""
    if engine is None:
        raise DatabaseUnavailable("DATABASE_URL absente")
    async with engine.connect() as conn:
        try:
            return (
                await conn.execute(select(func.max(ThirteenFBreadth.period)))
            ).scalar_one_or_none()
        except Exception as exc:  # noqa: BLE001
            logger.info("dernier trimestre 13F illisible (%s)", exc)
            return None


# ---------------------------------------------------------------------------
# Le verrou
# ---------------------------------------------------------------------------


class AdvisoryLock:
    """Verrou consultatif Postgres, ouvert le temps d'une exécution.

    Rend `True` s'il a été obtenu. **Ne bloque jamais** : `pg_try_advisory_lock`
    et non `pg_advisory_lock`. Un job qui attendrait son tour finirait par en
    accumuler autant que le cron a de déclenchements, et un conteneur plein de
    processus en attente est une panne plus difficile à lire qu'un `skip`.
    """

    def __init__(self, key: int) -> None:
        self.key = key
        self._conn: Any = None
        self.supported = False

    async def __aenter__(self) -> bool:
        if engine is None:
            return True
        if engine.dialect.name != "postgresql":
            logger.info(
                "verrou consultatif indisponible sur %s : la garde d'âge reste "
                "la seule protection (les refresh sont idempotents)",
                engine.dialect.name,
            )
            return True
        from sqlalchemy import text

        self.supported = True
        self._conn = await engine.connect()
        got = (
            await self._conn.execute(
                text("SELECT pg_try_advisory_lock(:k)"), {"k": self.key}
            )
        ).scalar()
        if not got:
            await self._conn.close()
            self._conn = None
        return bool(got)

    async def __aexit__(self, *_exc: object) -> None:
        if self._conn is not None:
            # Fermer la connexion suffit à relâcher un verrou de session ; le
            # `pg_advisory_unlock` explicite est là pour que le relâchement soit
            # LISIBLE dans le code, pas déduit d'un effet de bord.
            from sqlalchemy import text

            try:
                await self._conn.execute(
                    text("SELECT pg_advisory_unlock(:k)"), {"k": self.key}
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning("relâchement du verrou %s : %s", self.key, exc)
            await self._conn.close()
            self._conn = None


# ---------------------------------------------------------------------------
# Exécution des étapes
# ---------------------------------------------------------------------------


def run_step(step: tuple[str, ...]) -> int:
    """Lance une étape en sous-processus et rend son code de sortie."""
    command = [sys.executable, "-m", *step]
    logger.info("→ %s", " ".join(command[1:]))
    completed = subprocess.run(command, check=False)
    return completed.returncode


def run_steps(
    job: Job, runner: Callable[[tuple[str, ...]], int] = run_step
) -> tuple[int, str]:
    """Enchaîne les étapes du job. S'arrête à la PREMIÈRE qui échoue.

    Ne pas continuer après un échec est la seule option sûre : les étapes
    trimestrielles se passent une archive de 1,4 Go, et enchaîner sur un
    téléchargement raté ferait lire un fichier absent ou tronqué — donc écrire
    des lignes fausses dans une table peuplée.
    """
    total = len(job.steps)
    for index, step in enumerate(job.steps, start=1):
        code = runner(step)
        if code != 0:
            return code, f"étape {index}/{total} en échec (code {code}) : {' '.join(step)}"
    return 0, f"{total} étape(s) exécutée(s)"


# ---------------------------------------------------------------------------
# Journal en base
# ---------------------------------------------------------------------------


async def record_run(
    job: Job,
    *,
    outcome: str,
    reason: str,
    exit_code: int,
    started_at: datetime,
    age_days_before: int | None,
) -> None:
    """Écrit la ligne `scheduler_runs`. **Ne fait jamais échouer le job.**

    Un journal qui fait tomber ce qu'il observe est un journal nuisible. Si la
    table n'existe pas encore (premier déploiement de ce chantier) ou si la
    base est tombée pendant le travail, on logge l'incident et on sort avec le
    code du TRAVAIL, pas celui du journal.
    """
    if engine is None:
        return
    finished_at = datetime.now(timezone.utc)
    try:
        from app.db.database import AsyncSessionLocal

        async with AsyncSessionLocal() as session:  # type: ignore[misc]
            session.add(
                SchedulerRun(
                    job=job.name,
                    dataset=job.dataset,
                    started_at=started_at,
                    finished_at=finished_at,
                    duration_seconds=(finished_at - started_at).total_seconds(),
                    outcome=outcome,
                    reason=reason,
                    exit_code=exit_code,
                    age_days_before=age_days_before,
                )
            )
            await session.commit()
    except Exception as exc:  # noqa: BLE001
        logger.warning("trace `scheduler_runs` non écrite (%s)", exc)


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------


async def resolve_decision(job: Job, today: date, force: bool) -> Decision:
    """Lit ce qu'il faut en base, puis décide. Aucun octet réseau ici."""
    snapshot_date = await read_snapshot_date(job.dataset)
    latest_published: date | None = None
    already_through: date | None = None
    if job.publication_rule == "thirteenf_latest_published":
        year, quarter = latest_available_quarter(today)
        latest_published = quarter_end(year, quarter)
        already_through = await read_thirteenf_published_through()
    return decide(
        job,
        snapshot_date=snapshot_date,
        today=today,
        force=force,
        already_published_through=already_through,
        latest_published=latest_published,
    )


async def execute(
    job: Job,
    *,
    today: date,
    force: bool,
    dry_run: bool,
    runner: Callable[[tuple[str, ...]], int] = run_step,
) -> int:
    """Un tour complet : verrou, décision, travail, trace, code de sortie."""
    started_at = datetime.now(timezone.utc)
    lock = AdvisoryLock(job.lock_key)
    acquired = await lock.__aenter__()
    try:
        if not acquired:
            logger.warning(
                "JOB %s | verrou tenu | une autre exécution travaille déjà sur "
                "%s — rien fait",
                job.name,
                job.dataset,
            )
            await record_run(
                job,
                outcome="locked",
                reason="verrou consultatif déjà tenu",
                exit_code=0,
                started_at=started_at,
                age_days_before=None,
            )
            return 0

        decision = await resolve_decision(job, today, force)

        if not decision.should_run:
            logger.info(
                "JOB %s | RIEN FAIT | %s | jeu %s | prochaine fenêtre %s",
                job.name,
                decision.reason,
                job.dataset,
                job.cron or "manuelle",
            )
            await record_run(
                job,
                outcome="skipped",
                reason=decision.reason,
                exit_code=0,
                started_at=started_at,
                age_days_before=decision.age_days,
            )
            return 0

        if dry_run:
            logger.info(
                "JOB %s | DRY-RUN | aurait travaillé (%s) | %d étape(s) : %s",
                job.name,
                decision.reason,
                len(job.steps),
                " ; ".join(" ".join(step) for step in job.steps),
            )
            return 0

        elapsed = time.monotonic()
        code, detail = run_steps(job, runner)
        duration = time.monotonic() - elapsed

        if code == 0:
            logger.info(
                "JOB %s | FAIT | %s | %s | %.0f s",
                job.name,
                decision.reason,
                detail,
                duration,
            )
            await record_run(
                job,
                outcome="ok",
                reason=f"{decision.reason} ; {detail}",
                exit_code=0,
                started_at=started_at,
                age_days_before=decision.age_days,
            )
            return 0

        # Le code du sous-processus est RELAYÉ tel quel, jamais aplati en 1 :
        # les scripts d'ingestion distinguent déjà 2 (refus de configuration)
        # de 1 (le reste), et cette distinction est utile au bout du cron.
        logger.error(
            "JOB %s | ÉCHEC | %s | %s | %.0f s",
            job.name,
            decision.reason,
            detail,
            duration,
        )
        await record_run(
            job,
            outcome="failed",
            reason=f"{decision.reason} ; {detail}",
            exit_code=code,
            started_at=started_at,
            age_days_before=decision.age_days,
        )
        return code
    finally:
        await lock.__aexit__()


def render_list() -> str:
    """La grille, telle qu'elle est configurée. Sert de documentation vivante."""
    lines = ["JOBS PLANIFIÉS", ""]
    for job in JOBS.values():
        where = "Railway (service cron)" if job.where == "railway" else "poste (manuel)"
        lines.append(f"  {job.name}")
        lines.append(f"      jeu            {job.dataset}")
        lines.append(f"      cadence        {job.cron or 'aucune — lancement manuel'}")
        lines.append(f"      tourne sur     {where}")
        lines.append(f"      retravaille si {job.min_interval_days} j ou plus")
        for step in job.steps:
            lines.append(f"      étape          python -m {' '.join(step)}")
        lines.append("")
    lines.append("JAMAIS PLANIFIÉS, ET C'EST UNE DÉCISION")
    lines.append("")
    for name, why in NOT_SCHEDULED.items():
        lines.append(f"  {name}")
        lines.append(f"      {why}")
        lines.append("")
    return "\n".join(lines)


def main(argv: Iterable[str] | None = None) -> int:
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    install_secret_redaction()

    parser = argparse.ArgumentParser(
        prog="python -m scripts.scheduled_refresh",
        description="Point d'entrée unique des refresh planifiés.",
    )
    parser.add_argument("--job", help="nom du job (cf. --list)")
    parser.add_argument(
        "--list", action="store_true", help="affiche la grille et sort"
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="travaille même si le jeu est frais (décision humaine explicite)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="décide et affiche, sans lancer une seule étape",
    )
    parser.add_argument(
        "--date",
        help="date logique (AAAA-MM-JJ) — pour rejouer une décision passée",
    )
    args = parser.parse_args(list(argv) if argv is not None else None)

    if args.list:
        print(render_list())
        return 0

    if not args.job:
        parser.error("--job est requis (ou --list)")

    job = JOBS.get(args.job)
    if job is None:
        known = ", ".join(sorted(JOBS))
        logger.error("job inconnu « %s ». Connus : %s", args.job, known)
        return 2

    today = date.fromisoformat(args.date) if args.date else datetime.now(timezone.utc).date()

    try:
        return asyncio.run(
            execute(job, today=today, force=args.force, dry_run=args.dry_run)
        )
    except DatabaseUnavailable as exc:
        logger.error("JOB %s | BASE INDISPONIBLE | %s", job.name, exc)
        return 3
    except KeyboardInterrupt:
        logger.warning("JOB %s | interrompu", job.name)
        return 1


if __name__ == "__main__":
    sys.exit(main())
