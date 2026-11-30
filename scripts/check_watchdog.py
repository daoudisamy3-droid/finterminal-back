"""Le témoin du surveillant : rougir quand `check_schedules` s'est tu.

    python -m scripts.check_watchdog

**Lot 26-2b** (`docs/phase0/saisie-fraicheur.md` §3-4). Mesuré le 2026-11-30 :
un surveillant mort affichait le même rouge qu'un surveillant qui parle. Depuis
26-2a il laisse sa ligne dans `scheduler_runs` et `/health` la sert ; ce
service, à une autre heure (`0 12 * * *`), la lit par la même fonction et laisse
la sienne, que le surveillant lit le lendemain.

Il ne juge QUE la présence du surveillant, jamais ses alertes : un passage en
code 1 a parlé, et le redire ici doublerait le même rouge.

| code | sens |
|---|---|
| **0** | le surveillant est passé, OU rien de décidable |
| **1** | passage de 06:00 manqué, ou en échec |
| **3** | base indisponible |
"""

from __future__ import annotations

import asyncio
import logging
import sys
from datetime import datetime, timezone

# Charge .env avant l'import de app.db.database, qui lit DATABASE_URL à l'import.
from app import config  # noqa: F401
from app.log_redaction import install_secret_redaction
from app.routes.health import _postgres_connected, _watchdog
from app.services.scheduled_refresh import WITNESS
from scripts.check_schedules import (
    EXIT_ALERT,
    EXIT_NO_DATABASE,
    EXIT_OK,
    _record,
    watcher_state,
)

logger = logging.getLogger("check_watchdog")


async def _watch(started_at: datetime) -> int:
    # `_watchdog` ne lève jamais : sur une base morte il rend `null`, qui
    # sortirait en 0. La connexion se contrôle donc à part.
    if not await _postgres_connected():
        outcome, code = "failed", EXIT_NO_DATABASE
        summary = "base indisponible : surveillant illisible"
    else:
        silent, line = watcher_state(await _watchdog())
        outcome, code = "ok", EXIT_ALERT if silent else EXIT_OK
        summary = f"{'SURVEILLANT MUET | ' if silent else ''}{line}"
    logger.log(logging.ERROR if code else logging.INFO, "TÉMOIN | %s", summary)
    await _record(
        outcome=outcome,
        reason=summary,
        exit_code=code,
        started_at=started_at,
        job=WITNESS,
    )
    return code


def main(argv: list[str] | None = None) -> int:
    started_at = datetime.now(timezone.utc)
    install_secret_redaction()
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    # UNE boucle pour la lecture et l'écriture (cf. `check_schedules.main`).
    return asyncio.run(_watch(started_at))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
