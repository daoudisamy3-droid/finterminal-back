"""Recalcule l'axe stress du régime macro et l'écrit en base (lot 10a-2).

Planifié (`macro_regime_stress` dans `app/services/scheduled_refresh.py`) et
lançable à la main :

    python -m scripts.refresh_macro_regime              # calcule et écrit
    python -m scripts.refresh_macro_regime --dry-run    # calcule, n'écrit rien

La règle est celle du lot 10a-1 (`app/services/macro_regime.py`), appelée telle
quelle : ce script va chercher `NFCI` chez FRED, la passe à `stress_regime`, et
écrit le résultat. **Il ne recalcule rien lui-même** — une seconde lecture de la
même série produirait un second avis, et deux avis divergent tôt ou tard sans
que rien ne le dise.

**Pourquoi au rafraîchissement et pas à la requête** : mesuré en Phase 0
(`docs/phase0/regime-macro.md` §5), l'ajustement coûte 0,62 s sur 2 913 points,
et son résultat ne change qu'à chaque publication de `NFCI`, une fois par
semaine.

**Un ajustement qui renonce s'écrit quand même**, avec une probabilité `null` et
sa raison (`fit_did_not_converge`, `fit_failed`, `insufficient_observations`),
et le script sort en 1 pour que le service passe au rouge. « On a regardé et
l'estimateur a renoncé » n'est pas « on n'a pas regardé ».

**Une source muette n'écrit RIEN** : aucune ligne, sortie en 1. L'âge du jeu
monte alors dans `/health`, et c'est le signal voulu — écrire une ligne vide
rajeunirait le jeu sur une absence.

Codes de sortie : 0 calcul écrit, 1 source muette ou ajustement sans
probabilité, 2 usage invalide, 3 base indisponible.
"""

from __future__ import annotations

import argparse
import asyncio
import io
import json
import logging
import sys
from datetime import date, datetime, timezone
from typing import Any, Awaitable, Callable

from sqlalchemy import select

# Charge .env avant l'import de app.db.database, qui lit DATABASE_URL à l'import.
from app import config
from app.db import database as db_module
from app.db.models import MacroRegimeStress
from app.exceptions import SourceUnavailableError
from app.log_redaction import install_secret_redaction
from app.services.macro_regime import stress_regime

logger = logging.getLogger("refresh_macro_regime")

#: La série de l'axe stress, choisie en Phase 0 (§7) : déjà dans le registre
#: (`EXTENDED_SERIES["NFCI"]`), hebdomadaire, publiée depuis 1971.
STRESS_SERIES_ID = "NFCI"

#: Le plafond d'observations demandé à FRED. `NFCI` en porte 2 913 au
#: 2026-10-30 (mesuré en Phase 0) et en gagne 52 par an : 10 000 couvre plus
#: d'un siècle de plus. FRED accepte jusqu'à 100 000 par requête.
HISTORY_LIMIT = 10_000

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_NO_DATABASE = 3

Fetcher = Callable[[str], Awaitable[list[tuple[date, float]] | None]]


def _write(text: str) -> None:
    """Écrit sur stdout en UTF-8, quelle que soit la page de code du poste."""
    out = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace", newline="")
    out.write(text + "\n")
    out.flush()
    out.detach()


async def fetch_from_fred(series_id: str) -> list[tuple[date, float]] | None:
    """L'historique complet de la série, par le client FRED du dépôt.

    Le cache n'est pas connecté : un job hebdomadaire n'a rien à gagner d'une
    entrée Redis de six heures, et il doit lire ce que FRED publie AUJOURD'HUI.
    """
    from app.cache import Cache
    from app.services.fred import FredClient

    client = FredClient(api_key=config.FRED_API_KEY, cache=Cache())
    try:
        return await client.get_series_history(series_id, last_n=HISTORY_LIMIT)
    finally:
        await client.close()


def _row_values(
    result: dict[str, Any], series_id: str, computed_on: date, now: datetime
) -> dict[str, Any]:
    first = result.get("first_observation")
    last = result.get("last_observation")
    return {
        "series_id": series_id,
        "computed_on": computed_on,
        "computed_at": now,
        "first_observation": date.fromisoformat(first) if first else None,
        "last_observation": date.fromisoformat(last) if last else None,
        "observations": int(result["observations"]),
        "probability_basis": result["probability_basis"],
        "threshold": float(result["threshold"]),
        "stress_probability": result.get("stress_probability"),
        "regime": result.get("regime"),
        "stressed_regime_index": result.get("stressed_regime_index"),
        "variances": (
            json.dumps(result["variances"]) if result.get("variances") is not None else None
        ),
        "converged": result.get("converged"),
        "unavailable_reason": result.get("unavailable_reason"),
        "fit_error": result.get("fit_error"),
        "series": json.dumps(result.get("series") or [], separators=(",", ":")),
    }


async def persist(
    session_factory: Any,
    result: dict[str, Any],
    *,
    series_id: str,
    computed_on: date,
    now: datetime,
) -> str:
    """Écrit le calcul du jour, en place s'il existe déjà. Rend `insert` ou `update`.

    En place et non en ajout : un `--force` relancé le même jour remplace le
    calcul, il n'en empile pas un second que `/health` compterait pareil.
    """
    values = _row_values(result, series_id, computed_on, now)
    async with session_factory() as session:
        existing = (
            await session.execute(
                select(MacroRegimeStress).where(
                    MacroRegimeStress.series_id == series_id,
                    MacroRegimeStress.computed_on == computed_on,
                )
            )
        ).scalar_one_or_none()
        if existing is None:
            session.add(MacroRegimeStress(**values))
            outcome = "insert"
        else:
            for key, value in values.items():
                setattr(existing, key, value)
            outcome = "update"
        await session.commit()
    return outcome


async def run(
    *,
    session_factory: Any,
    fetch: Fetcher,
    today: date,
    dry_run: bool,
    now: datetime | None = None,
) -> int:
    """Une exécution complète. Les I/O sont injectées pour que les tests la jouent."""
    if session_factory is None and not dry_run:
        logger.error("DATABASE_URL absente : rien à écrire.")
        return EXIT_NO_DATABASE
    now = now or datetime.now(timezone.utc)

    try:
        history = await fetch(STRESS_SERIES_ID)
    except SourceUnavailableError as exc:
        logger.error("REGIME %s | SOURCE MUETTE | %s", STRESS_SERIES_ID, exc)
        return EXIT_FAILED
    if not history:
        logger.error("REGIME %s | SOURCE MUETTE | aucune observation", STRESS_SERIES_ID)
        return EXIT_FAILED

    result = stress_regime([(d.isoformat(), v) for d, v in history])
    _write(
        f"REGIME {STRESS_SERIES_ID} {today.isoformat()}"
        + (" (DRY-RUN)" if dry_run else "")
        + f" | {result['observations']} obs {result['first_observation']} -> "
        f"{result['last_observation']} | base {result['probability_basis']}"
        + (
            f" | p={result['stress_probability']} {result['regime']}"
            if result["stress_probability"] is not None
            else f" | AUCUNE PROBABILITE : {result['unavailable_reason']}"
        )
    )
    if not dry_run:
        try:
            outcome = await persist(
                session_factory,
                result,
                series_id=STRESS_SERIES_ID,
                computed_on=today,
                now=now,
            )
        except Exception as exc:  # noqa: BLE001
            # Le cas le plus probable est un schéma non encore déployé : la
            # table naît au `create_all` du démarrage de l'app.
            logger.error("base indisponible ou schéma absent : %s", type(exc).__name__)
            return EXIT_NO_DATABASE
        _write(f"  ligne {outcome}")
    return EXIT_OK if result["stress_probability"] is not None else EXIT_FAILED


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Recalcule l'axe stress du régime macro et l'écrit en base."
    )
    parser.add_argument("--dry-run", action="store_true", help="calcule, n'écrit rien.")
    parser.add_argument(
        "--today",
        help="jour de calcul (ISO), pour rejouer. Défaut : aujourd'hui UTC.",
    )
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    # httpx journalise l'URL complète, et FRED prend sa clé en query string.
    install_secret_redaction()

    today = datetime.now(timezone.utc).date()
    if args.today:
        try:
            today = date.fromisoformat(args.today)
        except ValueError:
            logger.error("--today illisible : %s", args.today)
            return 2
    return asyncio.run(
        run(
            session_factory=db_module.AsyncSessionLocal,
            fetch=fetch_from_fred,
            today=today,
            dry_run=args.dry_run,
        )
    )


if __name__ == "__main__":
    raise SystemExit(main())
