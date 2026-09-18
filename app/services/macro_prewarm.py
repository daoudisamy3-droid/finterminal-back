"""Préchauffage de `/macro/us/extended`, un groupe à la fois.

## Le problème, chiffré

Mesuré et consigné dans `docs/macro-extended.md` : les **sept groupes à froid
coûtent 63 appels FRED et 28,7 s** d'attente imposée par `FRED_LIMITER`. Le
front charge donc groupe par groupe, et l'outil MCP `macro_us_extended` exige
1 à 3 groupes — deux bornes posées sur l'APPELANT. Il restait un cas que ni
l'une ni l'autre ne couvre : **le premier visiteur après expiration du cache
paie l'intégralité**, et il le paie au moment où il ne s'y attend pas, sur une
page qui répondait en 0 s la minute d'avant.

## Ce que cette tâche fait, et surtout ce qu'elle ne fait pas

Elle réchauffe **un groupe à la fois**, espacés, en boucle. Elle n'appelle rien
de neuf : `FredClient.get_extended_group` est exactement ce que la route
appelle, cache compris.

**Quand tout est chaud, elle ne coûte AUCUN appel sortant.** C'est la propriété
qui rend le balayage fréquent gratuit : `get_extended_group` passe par
`get_series_history`, qui lit le cache de chaque série avant d'appeler FRED.
Un balayage sur cache chaud, ce sont 63 lectures Redis. Seul le groupe
réellement expiré est repayé, et il l'est **avant** qu'un visiteur ne le
demande.

## Quatre gardes, et aucune n'est décorative

1. **Redis absent ⇒ la tâche ne démarre pas.** Sans cache, le préchauffage
   n'est plus un préchauffage : c'est un client automatique qui consomme le
   budget FRED sans que personne ne lise le résultat. La dégradation gracieuse
   du dépôt dit « pas de Redis ⇒ pas de cache » ; elle dit donc aussi, ici,
   « pas de Redis ⇒ pas de réchauffage ».
2. **Clé FRED absente ⇒ la tâche ne démarre pas**, et l'application démarre
   comme avant. `get_extended_group` rendrait sept groupes `unavailable` sans
   émettre un appel — du travail de fond pour écrire `fred_key_missing` en
   boucle.
3. **Le démarrage n'attend jamais.** La tâche est créée, pas attendue, et son
   premier groupe part après `MACRO_PREWARM_FIRST_DELAY_SECONDS`. Un `await`
   ici retarderait le healthcheck Railway, qui redémarre le service en boucle
   quand il échoue.
4. **Annulable proprement.** `CancelledError` sort de la boucle sans être
   avalée : une tâche qui attrape sa propre annulation empêche le shutdown de
   se terminer, et Railway finit par tuer le process — un arrêt propre devenu
   un arrêt brutal, par excès de robustesse.

## Le budget, et pourquoi il n'est pas desserré

`FRED_LIMITER` reste inchangé : son pire cas sur 60 s (110 requêtes contre un
plafond de 120/min) est la seule chose qui tienne le plafond. Espacer les
groupes de 20 s garantit qu'un balayage à froid — 4 à 18 appels par groupe —
ne heurte jamais la rafale de 20. **On borne l'appelant, on ne desserre pas le
budget**, et une tâche de fond est un appelant comme un autre.
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any, Awaitable, Callable

from app.services import macro_extended as mx

logger = logging.getLogger(__name__)

__all__ = ["prewarm_loop", "prewarm_once", "should_prewarm"]


def should_prewarm(fred: Any, cache: Any, *, enabled: bool) -> tuple[bool, str]:
    """`(faut-il préchauffer, raison)`. La raison est TOUJOURS rendue.

    Un démarrage silencieux ne se distingue pas d'un démarrage cassé : le log
    dit à chaque boot si la tâche part et, sinon, laquelle des quatre gardes a
    mordu. Même esprit que le `pytest_report_header` du garde-fou de base.
    """
    if not enabled:
        return False, "désactivé (MACRO_PREWARM_ENABLED)"
    if fred is None:
        return False, "service FRED absent"
    if getattr(fred, "api_key", None) is None:
        return False, "clé FRED absente"
    if not getattr(cache, "enabled", False):
        return False, "Redis absent"
    return True, "actif"


async def prewarm_once(
    fred: Any,
    *,
    spacing: float,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> dict[str, str]:
    """Un balayage : chaque groupe, l'un APRÈS l'autre. Rend `{groupe: statut}`.

    Séquentiel et non `gather` : sept groupes lancés ensemble, ce sont 63
    appels d'un coup dans `FRED_LIMITER`, donc 28,7 s d'attente pendant
    lesquelles toute requête d'un vrai visiteur passe derrière. Le but est
    l'inverse — que le visiteur ne paie jamais.

    L'espacement est appliqué ENTRE les groupes, jamais après le dernier : une
    attente finale décalerait le cycle suivant sans rien réchauffer.

    Un groupe qui échoue est journalisé et n'arrête pas le balayage. C'est un
    réchauffage : son échec ne dégrade rien, il laisse juste le cache froid, et
    l'appelant suivant retombe sur le comportement d'avant cette tâche.
    """
    outcome: dict[str, str] = {}
    groups = mx.GROUP_IDS
    for index, group in enumerate(groups):
        if index:
            await sleep(spacing)
        started = time.monotonic()
        try:
            payload = await fred.get_extended_group(group)
        except asyncio.CancelledError:
            raise
        except Exception as e:  # noqa: BLE001
            logger.warning("préchauffage macro : groupe %s en échec (%s)", group, e)
            outcome[group] = "error"
            continue
        status = (payload or {}).get("status", "unknown")
        outcome[group] = str(status)
        logger.info(
            "préchauffage macro : %s -> %s en %.0f ms",
            group,
            status,
            (time.monotonic() - started) * 1000,
        )
    return outcome


async def prewarm_loop(
    fred: Any,
    *,
    first_delay: float,
    spacing: float,
    cycle: float,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    max_cycles: int | None = None,
) -> None:
    """Boucle de préchauffage. Sort proprement à l'annulation.

    `max_cycles` n'existe que pour les tests : en production la boucle est
    infinie et c'est l'annulation du shutdown qui la termine. Borner le nombre
    de cycles depuis la configuration donnerait une tâche qui s'arrête toute
    seule au bout de quelques heures, sans que rien ne le dise.
    """
    cycles = 0
    try:
        await sleep(first_delay)
        while max_cycles is None or cycles < max_cycles:
            await prewarm_once(fred, spacing=spacing, sleep=sleep)
            cycles += 1
            if max_cycles is not None and cycles >= max_cycles:
                break
            await sleep(cycle)
    except asyncio.CancelledError:
        # Relevée telle quelle : c'est le shutdown qui l'a demandée, et
        # l'avaler laisserait `lifespan` attendre une tâche qui ne s'arrête
        # jamais.
        logger.info("préchauffage macro : annulé")
        raise
