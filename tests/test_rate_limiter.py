"""Tests OFFLINE du limiteur de débit SEC.

Horloge et sommeils injectés : aucune de ces assertions ne fait attendre la
suite de tests. On mesure le temps *virtuel* consommé, ce qui rend les bornes
exactes plutôt qu'approximatives.
"""

from __future__ import annotations

import asyncio
import threading

import pytest

from app.services.rate_limiter import RateLimiter


class FakeClock:
    """Horloge monotone pilotée à la main, partagée coroutines/threads.

    `sleep` n'attend pas : il avance l'horloge. Sous verrou, parce que les tests
    de partage de budget font dormir de vrais threads.
    """

    def __init__(self) -> None:
        self.now = 0.0
        self._lock = threading.Lock()

    def monotonic(self) -> float:
        with self._lock:
            return self.now

    def sleep_sync(self, duration: float) -> None:
        with self._lock:
            self.now += duration

    async def sleep_async(self, duration: float) -> None:
        with self._lock:
            self.now += duration


def _run(coro):
    """Même helper que les autres tests du repo : pas de pytest-asyncio."""
    return asyncio.run(coro)


def _limiter(rate: float = 6.0, capacity: int | None = None) -> tuple[RateLimiter, FakeClock]:
    clock = FakeClock()
    limiter = RateLimiter(
        rate,
        capacity=capacity,
        clock=clock.monotonic,
        async_sleep=clock.sleep_async,
        sync_sleep=clock.sleep_sync,
    )
    return limiter, clock


# ---------------------------------------------------------------------------
# Débit
# ---------------------------------------------------------------------------


def test_rate_must_be_positive():
    with pytest.raises(ValueError):
        RateLimiter(0)


def test_burst_then_pacing_sync():
    """Les `capacity` premières autorisations sont immédiates, puis 1/intervalle."""
    limiter, clock = _limiter(rate=6.0, capacity=6)

    for _ in range(6):
        limiter.acquire_sync()
    assert clock.now == pytest.approx(0.0), "la rafale initiale ne doit pas attendre"

    limiter.acquire_sync()
    assert clock.now == pytest.approx(1 / 6, abs=1e-9)


def test_sustained_rate_never_exceeds_budget_sync():
    """30 autorisations à 6 req/s tiennent en ~5 s virtuelles, jamais moins."""
    limiter, clock = _limiter(rate=6.0, capacity=6)

    n = 30
    for _ in range(n):
        limiter.acquire_sync()

    # Les `capacity` premières sont gratuites ; le reste est cadencé.
    expected = (n - 6) * (1 / 6)
    assert clock.now == pytest.approx(expected, abs=1e-9)
    # Invariant qui compte vraiment : le débit moyen reste sous le nominal.
    elapsed = clock.now if clock.now > 0 else 1e-9
    assert (n - 6) / elapsed <= 6.0 + 1e-6


def test_async_path_is_paced_too():
    limiter, clock = _limiter(rate=6.0, capacity=1)

    async def scenario():
        await limiter.acquire()
        assert clock.now == pytest.approx(0.0)
        await limiter.acquire()
        assert clock.now == pytest.approx(1 / 6, abs=1e-9)
        await limiter.acquire()
        assert clock.now == pytest.approx(2 / 6, abs=1e-9)

    _run(scenario())


# ---------------------------------------------------------------------------
# Budget PARTAGÉ — la raison d'être du module
# ---------------------------------------------------------------------------


def test_async_and_sync_share_one_budget():
    """Le chemin httpx et le chemin edgartools puisent dans le même budget.

    Avec capacity=1, la 2e autorisation doit attendre un intervalle même si
    elle arrive par l'autre porte. C'est exactement le trou que le Semaphore
    laissait ouvert.
    """
    limiter, clock = _limiter(rate=6.0, capacity=1)

    async def scenario():
        await limiter.acquire()  # côté coroutine (httpx)
        assert clock.now == pytest.approx(0.0)

        limiter.acquire_sync()  # côté thread (edgartools)
        assert clock.now == pytest.approx(1 / 6, abs=1e-9)

        await limiter.acquire()
        assert clock.now == pytest.approx(2 / 6, abs=1e-9)

    _run(scenario())


def test_reservations_are_serialised_across_real_threads():
    """Sous concurrence réelle, chaque créneau n'est attribué qu'une fois."""
    limiter, _ = _limiter(rate=1000.0, capacity=1)
    waits: list[float] = []
    lock = threading.Lock()

    def worker() -> None:
        wait = limiter._reserve()
        with lock:
            waits.append(wait)

    threads = [threading.Thread(target=worker) for _ in range(50)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert len(waits) == 50
    # 50 créneaux distincts, espacés d'un intervalle : aucun doublon.
    assert len(set(round(w, 9) for w in waits)) == 50


def test_concurrent_coroutines_are_paced_not_starved():
    """gather de 10 acquisitions : toutes servies, aucune famine."""
    limiter, clock = _limiter(rate=6.0, capacity=1)
    order: list[int] = []

    async def scenario():
        async def task(i: int) -> None:
            await limiter.acquire()
            order.append(i)

        await asyncio.gather(*(task(i) for i in range(10)))

    _run(scenario())

    assert sorted(order) == list(range(10))
    assert clock.now == pytest.approx(9 / 6, abs=1e-9)


def test_idle_period_does_not_grant_unlimited_burst():
    """Après une longue accalmie, le crédit reste plafonné à `capacity`."""
    limiter, clock = _limiter(rate=6.0, capacity=6)

    limiter.acquire_sync()
    clock.now += 3600.0  # une heure d'inactivité

    for _ in range(6):
        limiter.acquire_sync()
    assert clock.now == pytest.approx(3600.0, abs=1e-9), "6 gratuites après accalmie"

    limiter.acquire_sync()
    assert clock.now == pytest.approx(3600.0 + 1 / 6, abs=1e-9), "la 7e est cadencée"
