"""Phase 0 de la dette D4 — le témoin de journalisation est GLOBAL, et ce qu'un témoin par jeu rouvrirait.

    python -m scripts.measure_watchdog_temoin --out docs/phase0/watchdog-temoin-mesure.md

**LECTURE SEULE.** Deux `SELECT` sur `scheduler_runs`, aucune écriture, et
`transactions` n'est pas touchée.

## Le défaut, tel que la file le nomme

`recording_since` est le `min(started_at)` de `scheduler_runs` **toutes lignes
confondues** (`app/routes/health.py`, `_last_scheduler_runs`). Or
`_expected_run_observed` ne rend `null` — « rien ne peut être dit » — que si ce
témoin est POSTÉRIEUR à l'heure attendue. Comme le témoin global est ancien dès
le deuxième cron du projet, **tout cron neuf reçoit `false` au lieu de `null`**
à son premier passage attendu : la grâce prévue pour une mise en service ne
protège que le premier cron de l'histoire du dépôt.

## Le piège que la file nomme AUSSI, et qui interdit la correction évidente

Un témoin **par jeu** rendrait `null` pour toujours sur un cron qui n'a JAMAIS
journalisé — c'est-à-dire exactement le trou du 2026-09-18, un service Railway
qui a échoué cinq fois avant que Python démarre, sans laisser une ligne. La
correction ne peut donc pas être « par jeu » toute seule : il manque une
troisième entrée, **la date à laquelle la planification a été DÉCLARÉE**.

## Ce que le script mesure

1. le témoin global, et le témoin **par jeu** (`min(started_at)` et le compte) ;
2. pour chaque jeu planifié, ce que `/health` rend aujourd'hui, et ce qu'il
   rendrait avec un témoin par jeu — donc **qui changerait de verdict** ;
3. les jeux qui n'ont **aucune** ligne : ceux-là sont le cas que la troisième
   entrée doit couvrir.
"""

from __future__ import annotations

import argparse
import asyncio
import io
import logging
import sys
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import text

from app import config  # noqa: F401 — charge .env avant la base
from app.db.database import engine as _engine
from app.log_redaction import install_secret_redaction

logger = logging.getLogger("measure_watchdog_temoin")

EXIT_OK = 0
EXIT_NO_DATABASE = 3

_GLOBAL = text("SELECT min(started_at) AS since, count(*) AS runs FROM scheduler_runs")
_BY_DATASET = text(
    """
    SELECT dataset,
           min(started_at) AS first_run,
           max(started_at) AS last_run,
           count(*)        AS runs
      FROM scheduler_runs
     GROUP BY dataset
     ORDER BY 2
    """
)


async def measure() -> dict[str, Any]:
    """Les deux témoins, et le verdict de `/health` tel qu'il est servi."""
    if _engine is None:
        return {}
    from app.routes.health import _expected_run_observed, _freshness

    async with _engine.connect() as conn:
        g = (await conn.execute(_GLOBAL)).one()
        rows = (await conn.execute(_BY_DATASET)).all()
    by_dataset = {
        r.dataset: {
            "first_run": r.first_run,
            "last_run": r.last_run,
            "runs": int(r.runs),
        }
        for r in rows
    }

    served = await _freshness()
    verdicts: list[dict[str, Any]] = []
    for name, entry in sorted(served.items()):
        schedule = (entry or {}).get("schedule") or {}
        if schedule.get("mode") != "scheduled":
            continue
        own = by_dataset.get(name)
        # Le verdict qu'un témoin PAR JEU produirait, calculé par la fonction
        # servie elle-même : on ne réimplémente pas la règle, on lui change son
        # troisième argument.
        par_jeu = _expected_run_observed(
            schedule,
            schedule.get("last_run"),
            _as_utc(own["first_run"]) if own else None,
        )
        verdicts.append(
            {
                "dataset": name,
                "cron": schedule.get("cron"),
                "last_expected_run_at": schedule.get("last_expected_run_at"),
                "served": schedule.get("expected_run_observed"),
                "per_dataset": par_jeu,
                "runs": own["runs"] if own else 0,
                "first_run": own["first_run"] if own else None,
            }
        )
    return {
        "global_since": g.since,
        "global_runs": int(g.runs),
        "by_dataset": by_dataset,
        "verdicts": verdicts,
        "measured_at": datetime.now(timezone.utc),
    }


def _as_utc(value: Any) -> Any:
    if value is None:
        return None
    if getattr(value, "tzinfo", None) is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def render(m: dict[str, Any]) -> str:
    if not m:
        return "Base indisponible : aucune mesure.\n"
    out = io.StringIO()
    w = out.write
    w("# Mesure — le témoin de journalisation du surveillant (dette D4)\n\n")
    w(
        f"`python -m scripts.measure_watchdog_temoin`, lecture seule, "
        f"{m['measured_at'].isoformat(timespec='seconds')}.\n\n"
    )
    w(
        f"**Témoin GLOBAL** (`min(started_at)` toutes lignes confondues) : "
        f"**{m['global_since']}**, sur **{m['global_runs']}** exécutions "
        f"enregistrées.\n\n"
    )
    w("## Le témoin par jeu\n\n")
    w("| jeu | première exécution | dernière | exécutions |\n|---|---|---|---:|\n")
    for name, d in m["by_dataset"].items():
        w(f"| `{name}` | {d['first_run']} | {d['last_run']} | {d['runs']} |\n")
    w("\n## Ce que le verdict devient avec un témoin par jeu\n\n")
    w(
        "| jeu | cron | dernier passage attendu | servi aujourd'hui | avec un témoin par jeu | exécutions |\n"
        "|---|---|---|---|---|---:|\n"
    )
    for v in m["verdicts"]:
        w(
            f"| `{v['dataset']}` | `{v['cron']}` | {v['last_expected_run_at']} | "
            f"**{v['served']}** | **{v['per_dataset']}** | {v['runs']} |\n"
        )
    flips = [v for v in m["verdicts"] if v["served"] != v["per_dataset"]]
    jamais = [v for v in m["verdicts"] if v["runs"] == 0]
    w(f"\n**Verdicts qui changeraient : {len(flips)}.**")
    for v in flips:
        w(f" `{v['dataset']}` ({v['served']} → {v['per_dataset']})")
    w("\n\n")
    w(
        f"**Jeux planifiés sans AUCUNE exécution enregistrée : {len(jamais)}**"
        + (
            " — " + ", ".join(f"`{v['dataset']}`" for v in jamais)
            if jamais
            else ""
        )
        + ". Ce sont eux que la troisième entrée doit couvrir : avec un témoin "
        "par jeu seul, ils resteraient `null` pour toujours, c'est-à-dire "
        "muets.\n"
    )
    return out.getvalue()


def main(argv: list[str] | None = None) -> int:
    install_secret_redaction()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", default="")
    args = parser.parse_args(argv)

    m = asyncio.run(measure())
    trace = render(m)
    if args.out:
        io.open(args.out, "w", encoding="utf-8", newline="").write(trace)
        logger.info("Trace écrite dans %s", args.out)
    else:
        sys.stdout.write(trace)
    return EXIT_OK if m else EXIT_NO_DATABASE


if __name__ == "__main__":
    sys.exit(main())
