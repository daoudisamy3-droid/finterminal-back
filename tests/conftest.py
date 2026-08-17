"""Fixtures partagées pour les tests clients (cache factice + httpx mock)."""

from __future__ import annotations

from typing import Any, Callable

import httpx

# Charge .env avant tout import applicatif : `app.db.database` lit DATABASE_URL
# au moment de l'import. Sans ça, l'ordre d'import des modules de test décide
# si l'engine est configuré, et les tests passent ou échouent selon l'ordre des
# arguments passés à pytest.
from app import config  # noqa: E402,F401


class FakeCache:
    """Cache no-op : get renvoie toujours None, set ignore."""

    enabled = False

    async def get(self, key: str) -> Any:
        return None

    async def set(self, key: str, value: Any, ttl: int) -> None:
        return None

    @staticmethod
    def build_key(namespace: str, *parts: Any) -> str:
        chunks = [namespace]
        for p in parts:
            chunks.append(p.upper() if isinstance(p, str) else str(p))
        return ":".join(chunks)


def mock_transport(handler: Callable[[httpx.Request], httpx.Response]) -> httpx.MockTransport:
    return httpx.MockTransport(handler)


def attach_mock(client_obj: Any, handler: Callable[[httpx.Request], httpx.Response]) -> None:
    """Remplace le client httpx interne par un client à transport mocké."""
    client_obj.client = httpx.AsyncClient(
        transport=httpx.MockTransport(handler), timeout=15.0
    )
