"""Limiteur de débit process-wide, partagé entre coroutines et threads.

Motivation
----------
La politique SEC plafonne à 10 requêtes/seconde par IP. Avant ce module,
`EDGARService` utilisait un `asyncio.Semaphore(8)` : un sémaphore borne la
**concurrence**, pas le **débit**. À 60 ms de RTT, 8 requêtes en vol se
renouvellent ~16 fois par seconde, soit ~130 req/s — un ordre de grandeur
au-dessus du plafond.

Deuxième trou : le chemin edgartools tourne dans un thread (`asyncio.to_thread`)
et ne voyait pas ce sémaphore. Les deux chemins consommaient donc deux budgets
indépendants, sans aucune coordination.

Ce limiteur corrige les deux : un seul budget, réclamable depuis une coroutine
(`acquire`) comme depuis un thread worker (`acquire_sync`). L'état est protégé
par un `threading.Lock` — jamais tenu au travers d'un `await` ni d'un `sleep`,
donc pas de risque d'interblocage.

Algorithme
----------
GCRA (token bucket exprimé en dates plutôt qu'en compteur). L'état tient en un
seul horodatage, `_tat` — la date théorique d'arrivée de la prochaine requête
au rythme nominal. Chaque demandeur avance `_tat` d'un intervalle et dort
jusqu'à son créneau, hors du verrou.

Le compteur de jetons a été essayé d'abord et rejeté : deux demandeurs arrivant
dans le même tick lisaient tous deux un bucket à sec, calculaient la même
attente et repartaient ensemble — précisément la rafale qu'on veut éviter.
Avancer `_tat` à la réservation les met en file (cf.
`test_reservations_are_serialised_across_real_threads`).

Propriétés :

- débit moyen exactement borné par `rate_per_sec`, sans attente active ;
- FIFO : les demandeurs sont servis dans l'ordre d'arrivée, pas de famine ;
- après une période d'inactivité, une rafale de `capacity` autorisations part
  immédiatement, puis le rythme nominal reprend.

Horloge et sommeils sont injectables, ce qui rend le tout testable offline sans
faire dormir la suite de tests.
"""

from __future__ import annotations

import asyncio
import threading
import time
from typing import Awaitable, Callable

from app.exceptions import RateLimiterSaturatedError

__all__ = ["DEFAULT_MAX_WAIT_SECONDS", "RateLimiter", "RateLimiterSaturatedError"]

# Plafond d'attente par défaut, en secondes. **Il est volontairement large.**
#
# L'attente ne grandit qu'avec la CONCURRENCE : un appelant séquentiel attend
# au plus un intervalle, parce que l'horloge avance entre deux demandes. Les
# scripts de mesure et d'ingestion du dépôt, qui partagent `SEC_LIMITER`,
# appellent en série — ils ne peuvent donc pas être refusés par ce plafond, et
# c'est ce qui autorise à le poser par DÉFAUT plutôt que limiteur par limiteur.
#
# Soixante secondes au débit SEC (6 req/s) représentent 360 demandes déjà en
# file : très au-delà de tout usage légitime, et très en deçà des 332 s
# mesurées sur 2 000. Chaque limiteur peut le resserrer ; `SEC_LIMITER` le
# cale sur son propre plafond dur de 18 s.
DEFAULT_MAX_WAIT_SECONDS = 60.0


class RateLimiter:
    """Budget de requêtes partagé, à `rate_per_sec` autorisations par seconde.

    Une instance = un budget. Pour partager un budget entre plusieurs appelants,
    il faut leur passer la MÊME instance (cf. `app.services.edgar.SEC_LIMITER`).
    """

    def __init__(
        self,
        rate_per_sec: float,
        capacity: int | None = None,
        clock: Callable[[], float] | None = None,
        async_sleep: Callable[[float], Awaitable[None]] | None = None,
        sync_sleep: Callable[[float], None] | None = None,
        max_wait: float | None = DEFAULT_MAX_WAIT_SECONDS,
        name: str = "source",
    ) -> None:
        if rate_per_sec <= 0:
            raise ValueError("rate_per_sec doit être > 0")
        self.rate_per_sec = float(rate_per_sec)
        self._interval = 1.0 / self.rate_per_sec
        # Rafale par défaut = 1 seconde de budget : après une accalmie, on peut
        # repartir à plein régime sans jamais dépasser le débit moyen.
        self.capacity = max(1, int(capacity if capacity is not None else rate_per_sec))
        self._clock = clock or time.monotonic
        self._async_sleep = async_sleep or asyncio.sleep
        self._sync_sleep = sync_sleep or time.sleep
        # Tolérance de rafale : de combien une requête peut devancer sa date
        # théorique. `capacity - 1` intervalles => `capacity` départs immédiats
        # après une accalmie.
        self._burst_tolerance = (self.capacity - 1) * self._interval
        # D252 (F12) : au-delà de ce délai, le créneau est REFUSÉ au lieu
        # d'être accordé pour plus tard. `None` = sans borne, réservé aux tests
        # et aux traitements par lots qui doivent réellement attendre.
        self.max_wait = None if max_wait is None else float(max_wait)
        self.name = name
        self._lock = threading.Lock()
        self._tat: float | None = None

    def _reserve(self) -> float:
        """Réserve un créneau. Renvoie l'attente à observer, en secondes.

        Sous verrou, sans I/O : l'appelant dort *après* la libération du verrou.
        """
        with self._lock:
            now = self._clock()
            if self._tat is None:
                self._tat = now

            earliest = self._tat - self._burst_tolerance
            if now >= earliest:
                # Conforme : départ immédiat. `max` réinitialise la date
                # théorique après une accalmie, sinon le crédit inutilisé
                # s'accumulerait sans borne.
                self._tat = max(now, self._tat) + self._interval
                return 0.0

            attente = earliest - now

            # D252 (F12) — LE REFUS NE CONSOMME PAS DE CRÉNEAU.
            #
            # L'ordre de ces deux lignes est tout le correctif. Repousser
            # `_tat` puis refuser ferait payer au demandeur suivant une place
            # que personne n'occupe : une rafale de refus pousserait la date
            # théorique aussi loin qu'une rafale d'acceptations, et le budget
            # resterait saturé alors même que plus aucun appel n'est en vol.
            # On lève AVANT de réserver.
            if self.max_wait is not None and attente > self.max_wait:
                raise RateLimiterSaturatedError(self.name, attente, self.max_wait)

            # Conforme sous le plafond : on part au plus tôt autorisé et on
            # réserve le créneau tout de suite, pour que le demandeur suivant
            # se place derrière plutôt qu'à côté.
            self._tat += self._interval
            return attente

    async def acquire(self) -> None:
        """Consomme une autorisation depuis une coroutine."""
        wait = self._reserve()
        if wait > 0:
            await self._async_sleep(wait)

    def acquire_sync(self) -> None:
        """Consomme une autorisation depuis un thread worker (edgartools).

        Bloque le thread appelant — jamais la boucle d'événements, puisque ce
        chemin n'est atteint que sous `asyncio.to_thread`.
        """
        wait = self._reserve()
        if wait > 0:
            self._sync_sleep(wait)

    def reset(self) -> None:
        """Remet le crédit à plein. Réservé aux tests."""
        with self._lock:
            self._tat = None
