"""D310-2a — garder les compteurs de D310-1, fenêtre par fenêtre.

Phase 0 : `docs/phase0/d310-echecs-sources.md`. Le compteur en mémoire de
`source_calls` repart de zéro à chaque fusion sur `main` : à 06:00 UTC, quand
le surveillant passe, il ne couvre en médiane que **0,79 h**, et 10 jours sur
14 moins de 12 h (C4). Aucun taux ne se juge sur une telle fenêtre.

Ce module fait écrire au service API LUI-MÊME, à chaque heure pleine, ce que le
compteur a vu depuis l'écriture précédente : une ligne par module compté dans
`source_call_hours`. **Pas de service Railway neuf** : le compteur vit dans la
mémoire de ce processus, aucun autre ne peut le lire. Le modèle est
`macro_prewarm` — tâche créée au démarrage, jamais attendue, annulée à l'arrêt —
plus une dernière écriture à l'arrêt, pour que la fusion qui redémarre le
service ne perde pas l'heure entamée.

Ce que ce module ne fait PAS : juger un taux. Le seuil se fixe sur une semaine
de ces lignes (D310-2b) ; ici, le surveillant ne lit que leur âge, comme pour
tout jeu du bloc `freshness`.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Awaitable, Callable

from app.db.models import SourceCallHour
from app.services.source_calls import COUNTED_MODULES, SourceCalls

logger = logging.getLogger(__name__)

__all__ = [
    "DATASET",
    "HourlyPersister",
    "next_hour",
    "persist_loop",
    "shutdown_flush",
    "window_delta",
]

# Le nom du jeu dans `freshness`, et dans `scheduled_refresh.schedule_view`.
DATASET = "source_call_hours"

# Une écriture à l'arrêt ne doit pas retenir l'arrêt : Railway tue le processus
# qui ne rend pas la main. Une base qui ne répond pas en 5 s perd l'heure
# entamée, et le journal le dit.
SHUTDOWN_FLUSH_TIMEOUT_SECONDS = 5.0

_ZERO = {
    "calls": 0,
    "failures": 0,
    "rate_limited": 0,
    "last_failure_at": None,
    "last_failure_kind": None,
}


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def next_hour(now: datetime) -> datetime:
    """L'heure pleine STRICTEMENT après `now` (pile sur l'heure : la suivante)."""
    return now.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)


def window_delta(
    before: dict[str, Any], after: dict[str, Any]
) -> dict[str, dict[str, Any]]:
    """Ce qui s'est passé entre deux instantanés `counted` de `SourceCalls`.

    Un module à `null` dans un instantané (jamais appelé depuis le démarrage)
    compte pour zéro : la différence de deux absences est 0 appel MESURÉ, puisque
    le compteur tournait. Le dernier échec n'est recopié que si la fenêtre en
    porte un : l'échec d'hier ne date pas la fenêtre d'aujourd'hui.
    """
    out: dict[str, dict[str, Any]] = {}
    for module in COUNTED_MODULES:
        a = after.get(module) or _ZERO
        b = before.get(module) or _ZERO
        failures = a["failures"] - b["failures"]
        out[module] = {
            "calls": a["calls"] - b["calls"],
            "failures": failures,
            "rate_limited": a["rate_limited"] - b["rate_limited"],
            "last_failure_at": a["last_failure_at"] if failures > 0 else None,
            "last_failure_kind": a["last_failure_kind"] if failures > 0 else None,
        }
    return out


class HourlyPersister:
    """Écrit la différence depuis la dernière écriture RÉUSSIE.

    Une écriture refusée ne fait pas avancer le point de départ : la fenêtre
    suivante couvre les deux heures et le dit (`window_start`), au lieu de
    perdre des appels ou de les ranger sous une heure qui n'est pas la leur.
    """

    def __init__(self, registry: SourceCalls, *, started_at: datetime) -> None:
        self.registry = registry
        self.window_start = started_at
        self._written: dict[str, Any] = {}

    async def flush(self, now: datetime, factory: Any) -> bool:
        """Une fenêtre `[window_start, now)`. Rend `True` si elle est écrite."""
        if factory is None:
            return False
        after = self.registry.snapshot()["counted"]
        delta = window_delta(self._written, after)
        since = datetime.fromisoformat(self.registry.since)
        rows = [
            SourceCallHour(
                module=module,
                window_start=self.window_start,
                window_end=now,
                recorded_on=now.astimezone(timezone.utc).date(),
                calls=d["calls"],
                failures=d["failures"],
                rate_limited=d["rate_limited"],
                last_failure_at=(
                    datetime.fromisoformat(d["last_failure_at"])
                    if d["last_failure_at"]
                    else None
                ),
                last_failure_kind=d["last_failure_kind"],
                process_since=since,
            )
            for module, d in delta.items()
        ]
        try:
            async with factory() as session:
                session.add_all(rows)
                await session.commit()
        except asyncio.CancelledError:
            raise
        except Exception as e:  # noqa: BLE001 — l'observabilité ne fait rien tomber
            logger.warning(
                "compteurs des sources : fenêtre depuis %s non écrite (%s)",
                self.window_start.isoformat(),
                type(e).__name__,
            )
            return False
        self._written = after
        self.window_start = now
        return True


async def persist_loop(
    persister: HourlyPersister,
    get_factory: Callable[[], Any],
    *,
    now: Callable[[], datetime] = _utcnow,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> None:
    """Une écriture à chaque heure pleine. Sort à l'annulation, sans l'avaler.

    La fabrique de sessions est relue à chaque tour (`get_factory`), comme le
    fait `check_schedules._record`, pour qu'un test la remplace. L'échéance
    suivante part de l'échéance visée et non de l'heure du réveil : un réveil en
    avance de quelques millisecondes écrirait sinon deux fenêtres la même heure.
    """
    target = next_hour(now())
    try:
        while True:
            await sleep(max(0.0, (target - now()).total_seconds()))
            try:
                factory = get_factory()
            except Exception as e:  # noqa: BLE001
                logger.warning("compteurs des sources : pas de base (%s)", type(e).__name__)
            else:
                await persister.flush(now(), factory)
            target = next_hour(max(now(), target))
    except asyncio.CancelledError:
        # Même règle que `macro_prewarm` : avalée, elle retiendrait l'arrêt.
        logger.info("compteurs des sources : boucle annulée")
        raise


async def shutdown_flush(persister: HourlyPersister, factory: Any) -> bool:
    """La dernière fenêtre, à l'arrêt, bornée par `SHUTDOWN_FLUSH_TIMEOUT_SECONDS`."""
    try:
        return await asyncio.wait_for(
            persister.flush(_utcnow(), factory), SHUTDOWN_FLUSH_TIMEOUT_SECONDS
        )
    except asyncio.TimeoutError:
        logger.warning("compteurs des sources : dernière fenêtre perdue (délai)")
        return False
