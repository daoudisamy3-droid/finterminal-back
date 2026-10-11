"""Mesure : les DEUX tranches de `discovery_metrics.market_snapshot_date`.

    python -m scripts.measure_discovery_freshness_filter freshness --out <fichier>
    python -m scripts.measure_discovery_freshness_filter runs --out <fichier>
    python -m scripts.measure_discovery_freshness_filter null-semantics --out <fichier>
    python -m scripts.measure_discovery_freshness_filter all --out <fichier>

**Mode POSITIONNEL**, comme les deux plus gros `measure_*` du dépôt
(`measure_cvm_bresil.py` : `parser.add_argument("mode", choices=…)`,
`measure_devise_dcf.py` : `parser.add_argument("mesure", …)`). Pas de septième
convention de ligne de commande dans ce dépôt.

## Ce que cette sonde existe pour montrer

`discovery_metrics.market_snapshot_date` est écrite par DEUX jobs sur deux
places — `discovery_market` (`0 23 * * 1-5`, les lignes US) et `b3_market_cap`
(`30 21 * * 1-5`, les lignes `.SA`). Le nom du jeu dans `/api/v1/health` et
dans le planificateur est dédoublé en conséquence
(`discovery_metrics_market` / `…_bvmf`), mais tant que la clé US n'était pas
dans les deux registres de filtres, les deux lisaient le MÊME `max()` non
filtré : la tranche brésilienne du jour datait la tranche américaine.

Les trois lignes que `freshness` relève sont donc le relevé minimal qui
tranche : un `max()` global, un `max()` US, un `max()` `.SA`, chacun avec son
compte de lignes. Si les trois dates sont égales, il n'y a rien à corriger ;
si l'US est en retard sur le global, la garde d'âge du job US est inerte.

**Lecture seule, `SELECT` uniquement.** Aucun `INSERT`, `UPDATE`, `DELETE`,
`ALTER` ni `CREATE` n'est émis par ce module. Il est rejouable autant de fois
qu'on veut, y compris sur la base de production, et c'est la raison pour
laquelle il est commité plutôt que jeté : un chiffre servi sans sa mesure
rejouable est un chiffre sur parole.

**Aucun chiffre de cette sonde n'a sa place en dur dans un texte servi.** Un
âge, un compte de lignes et une date sont des relevés qui bougent à chaque
séance ; ils vivent dans `docs/phase0/`, daté, et dans cette sortie.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import sys
from datetime import date, datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import Integer as _INT  # noqa: E402
from sqlalchemy import func, not_, select, text  # noqa: E402

logger = logging.getLogger("measure_discovery_freshness_filter")

ENV_FILE = Path(__file__).resolve().parents[1] / ".env"

# Le suffixe de cotation de la place BVMF. Le discriminant est le SUFFIXE et
# non `price_currency` : une ligne brésilienne dont le cours est absent n'a pas
# de devise et doit quand même compter dans l'âge de sa tranche. C'est le
# commentaire déjà écrit dans `_FRESHNESS_FILTERS`, et cette sonde mesure sur
# le même critère que le code qu'elle contrôle.
BVMF_SUFFIX = "%.SA"

MODES = ("freshness", "runs", "null-semantics")


def load_env_file(path: Path) -> None:
    """Charge `.env` sans écraser l'environnement déjà posé (`railway run`).

    **Le chemin est EXPLICITE**, jamais un `load_dotenv()` nu : celui-ci
    cherche depuis le fichier qui l'appelle, donc depuis la racine du dépôt —
    et un worktree n'a pas de `.env`. Le piège a déjà été payé.
    """
    if not path.exists():
        logger.info("pas de .env à %s : on s'en remet à l'environnement", path)
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def async_database_url() -> str:
    """`DATABASE_URL` ramenée au driver asyncpg. Lève si elle manque."""
    url = os.environ.get("DATABASE_URL", "")
    if not url:
        raise SystemExit("DATABASE_URL absente : impossible de mesurer.")
    if url.startswith("postgres://"):
        return url.replace("postgres://", "postgresql+asyncpg://", 1)
    if url.startswith("postgresql://"):
        return url.replace("postgresql://", "postgresql+asyncpg://", 1)
    return url


def _fmt(value: object) -> str:
    return "null" if value is None else str(value)


def _age(d: date | None, today: date) -> str:
    return "null" if d is None else str((today - d).days)


async def measure_freshness(engine, today: date) -> list[str]:
    """Les trois `max()` et les trois comptes. Le relevé qui tranche.

    `null` n'est JAMAIS `0` : une tranche sans ligne rend `null` en date comme
    en âge, et le compte dit combien de lignes ont porté la réponse.
    """
    from app.db.models import DiscoveryMetrics

    us = not_(DiscoveryMetrics.symbol.like(BVMF_SUFFIX))
    br = DiscoveryMetrics.symbol.like(BVMF_SUFFIX)
    column = DiscoveryMetrics.market_snapshot_date

    lines = [
        "## Les trois tranches de `discovery_metrics.market_snapshot_date`",
        "",
        f"Relevé le {today.isoformat()} (date **UTC**, celle que `/health` compte).",
        "",
        "| périmètre | max(market_snapshot_date) | âge (j) | lignes datées | lignes totales |",
        "|---|---|---|---|---|",
    ]
    perimetres: tuple[tuple[str, object | None], ...] = (
        ("toutes — ce que `max()` nu rend", None),
        (f"US (`symbol NOT LIKE '{BVMF_SUFFIX}'`)", us),
        (f"`.SA` (`symbol LIKE '{BVMF_SUFFIX}'`)", br),
    )
    async with engine.connect() as conn:
        for label, condition in perimetres:
            newest_q = select(func.max(column))
            # `select_from` EXPLICITE sur les deux comptes. Sans lui,
            # `select(func.count())` sans `where` n'a aucune clause FROM à
            # inférer : SQLAlchemy émet `SELECT count(*)` tout court, qui rend
            # **1** et pas le nombre de lignes de la table. Le défaut a été
            # mesuré dans cette sonde même, au premier passage — une sonde qui
            # se trompe est pire qu'une absence de sonde.
            dated_q = (
                select(func.count())
                .select_from(DiscoveryMetrics)
                .where(column.is_not(None))
            )
            total_q = select(func.count()).select_from(DiscoveryMetrics)
            if condition is not None:
                newest_q = newest_q.where(condition)
                dated_q = dated_q.where(condition)
                total_q = total_q.where(condition)
            newest = (await conn.execute(newest_q)).scalar_one_or_none()
            dated = (await conn.execute(dated_q)).scalar_one()
            total = (await conn.execute(total_q)).scalar_one()
            lines.append(
                f"| {label} | {_fmt(newest)} | {_age(newest, today)} "
                f"| {dated} | {total} |"
            )

        # Le `symbol` NULL est la question qui décide de la FORME du filtre :
        # `NOT (symbol LIKE …)` vaut `UNKNOWN` sur un NULL, donc une telle
        # ligne tomberait HORS des deux tranches et ne serait datée par
        # personne. Le compte est mesuré, jamais supposé — même quand le
        # schéma le rend impossible (`symbol` est la clé PRIMAIRE de la table,
        # donc NOT NULL par contrainte). Une contrainte de schéma est une
        # garantie plus forte qu'un compte, mais un compte se rejoue.
        nulls = (
            await conn.execute(
                select(func.count()).where(DiscoveryMetrics.symbol.is_(None))
            )
        ).scalar_one()
        primary_keys = [c.name for c in DiscoveryMetrics.__table__.primary_key]
        # Et la dernière écriture US, la date qui dit depuis quand le job
        # `discovery_market` ne travaille plus.
        us_newest = (
            await conn.execute(select(func.max(column)).where(us))
        ).scalar_one_or_none()

    lines += [
        "",
        f"- `symbol` NULL dans `discovery_metrics` : **{nulls}**.",
        f"- clé primaire de `discovery_metrics` : `{', '.join(primary_keys)}` — "
        "donc `symbol` est NOT NULL **par contrainte de schéma**, et le compte "
        "ci-dessus ne peut pas valoir autre chose que zéro.",
        f"- dernière écriture datée de la tranche US : **{_fmt(us_newest)}** "
        f"(âge {_age(us_newest, today)} j).",
        "",
        "Les deux tranches partitionnent la table SI ET SEULEMENT SI aucun "
        "`symbol` n'est NULL — c'est ce que les deux lignes ci-dessus établissent, "
        "la première par la mesure, la seconde par le schéma.",
        "",
        "### La distribution des dates, tranche par tranche",
        "",
        "Un `max()` dit quand la dernière écriture a eu lieu ; il ne dit pas "
        "**depuis quand** la tranche qui date l'autre écrit. C'est la "
        "distribution qui le dit, et c'est elle qui situe le début de la panne.",
        "",
        "| date | lignes US | lignes `.SA` |",
        "|---|---|---|",
    ]
    async with engine.connect() as conn:
        rows = (
            await conn.execute(
                select(
                    column,
                    func.sum(func.cast(us, _INT)),
                    func.sum(func.cast(br, _INT)),
                )
                .where(column.is_not(None))
                .group_by(column)
                .order_by(column)
            )
        ).all()
    for snapshot, n_us, n_br in rows:
        lines.append(f"| {_fmt(snapshot)} | {_fmt(n_us)} | {_fmt(n_br)} |")
    return lines


async def measure_runs(engine, today: date) -> list[str]:
    """Le journal `scheduler_runs` des deux jobs qui écrivent la colonne.

    C'est lui qui distingue « personne n'a essayé » de « on a essayé et on a
    sauté » — un âge seul ne le dira jamais.
    """
    from app.db.models import SchedulerRun

    lines = [
        "## Le journal `scheduler_runs` des deux jobs",
        "",
        f"Relevé le {today.isoformat()}.",
        "",
    ]
    async with engine.connect() as conn:
        for job in ("discovery_market", "b3_market_cap"):
            rows = (
                await conn.execute(
                    select(
                        SchedulerRun.started_at,
                        SchedulerRun.outcome,
                        SchedulerRun.reason,
                        SchedulerRun.age_days_before,
                    )
                    .where(SchedulerRun.job == job)
                    .order_by(SchedulerRun.started_at.desc())
                    .limit(15)
                )
            ).all()
            counts = (
                await conn.execute(
                    select(SchedulerRun.outcome, func.count())
                    .where(SchedulerRun.job == job)
                    .group_by(SchedulerRun.outcome)
                    .order_by(SchedulerRun.outcome)
                )
            ).all()
            lines += [
                f"### `{job}`",
                "",
                "Issues cumulées : "
                + (
                    ", ".join(f"`{o}` × {n}" for o, n in counts)
                    if counts
                    else "aucune ligne"
                ),
                "",
                "| démarré | issue | raison | âge lu (j) |",
                "|---|---|---|---|",
            ]
            for started, outcome, reason, age_days in rows:
                lines.append(
                    f"| {_fmt(started)} | {_fmt(outcome)} | {_fmt(reason)} "
                    f"| {_fmt(age_days)} |"
                )
            lines.append("")
    return lines


async def measure_null_semantics(engine, today: date) -> list[str]:
    """`NOT (col LIKE …)` contre `col NOT LIKE …` sur une valeur NULL.

    Les deux formes sont SQL-équivalentes sur une valeur non NULL et toutes
    deux `UNKNOWN` sur un NULL — mais c'est une affirmation, et une
    affirmation se mesure. La mesure est faite sur le moteur RÉEL de la
    production (`SELECT` seul, aucune table touchée : les valeurs sont
    produites par un `VALUES` en mémoire).
    """
    lines = [
        "## `~like` contre `not_like` sur un `symbol` NULL",
        "",
        f"Relevé le {today.isoformat()}.",
        "",
        "| valeur | `LIKE '%.SA'` | `NOT (… LIKE)` | `NOT LIKE` | compté par l'une des deux tranches ? |",
        "|---|---|---|---|---|",
    ]
    probes = ("PETR4.SA", "AAPL", None)
    async with engine.connect() as conn:
        for value in probes:
            # Les `CAST(… AS text)` ne sont pas décoratifs : asyncpg refuse un
            # paramètre NULL dont il ne peut pas déduire le type
            # (« could not determine data type of parameter »). Le cast est la
            # seule façon de poser la question sur un NULL.
            row = (
                await conn.execute(
                    text(
                        "SELECT (CAST(:v AS text) LIKE CAST(:p AS text)) AS a, "
                        "(NOT (CAST(:v AS text) LIKE CAST(:p AS text))) AS b, "
                        "(CAST(:v AS text) NOT LIKE CAST(:p AS text)) AS c"
                    ),
                    {"v": value, "p": BVMF_SUFFIX},
                )
            ).one()
            a, b, c = row
            covered = bool(a) or bool(b)
            lines.append(
                f"| {_fmt(value)} | {_fmt(a)} | {_fmt(b)} | {_fmt(c)} "
                f"| {'oui' if covered else '**non**'} |"
            )
    lines += [
        "",
        "Les deux formes se comportent à l'identique, NULL compris : aucune "
        "des deux ne range une ligne sans symbole d'un côté. Le choix de forme "
        "est donc indifférent ; ce qui compte est de savoir si des `symbol` "
        "NULL existent — c'est le mode `freshness` qui le dit.",
    ]
    return lines


async def amain(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=list(MODES) + ["all"])
    parser.add_argument("--out", required=True, help="fichier de sortie UTF-8")
    parser.add_argument(
        "--env",
        default=str(ENV_FILE),
        help="chemin EXPLICITE du .env (un worktree n'en a pas)",
    )
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    load_env_file(Path(args.env))

    from sqlalchemy.ext.asyncio import create_async_engine

    engine = create_async_engine(async_database_url())
    # **`datetime.now(timezone.utc).date()` et JAMAIS `date.today()`.**
    # `_freshness()` compte ses âges en UTC ; une sonde en heure locale rend un
    # âge d'un jour de plus pendant les deux premières heures de la nuit à
    # Paris, donc un relevé qui ne reproduit pas ce que l'API sert. Le piège
    # est déjà documenté dans `/api/v1/health` (sept tests de
    # `test_source_resilience.py` mesurés faux le 2026-10-04 pour cette raison
    # exacte) et cette sonde l'a repayé à son premier passage.
    today = datetime.now(timezone.utc).date()
    modes = MODES if args.mode == "all" else (args.mode,)
    lines = [
        "# Mesure — les deux tranches de `discovery_metrics.market_snapshot_date`",
        "",
        f"Sonde : `python -m scripts.measure_discovery_freshness_filter "
        f"{args.mode} --out …`",
        "",
    ]
    try:
        for mode in modes:
            if mode == "freshness":
                lines += await measure_freshness(engine, today)
            elif mode == "runs":
                lines += await measure_runs(engine, today)
            else:
                lines += await measure_null_semantics(engine, today)
            lines.append("")
    finally:
        await engine.dispose()

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    logger.info("relevé déposé dans %s", out)
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(amain()))
