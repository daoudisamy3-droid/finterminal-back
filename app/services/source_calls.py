"""D310-1 — les appels et les échecs de chaque source, comptés au client httpx.

Phase 0 : `docs/phase0/d310-echecs-sources.md`. Ce qu'elle a tranché, et que
ce module applique :

- **on compte au client httpx de chaque module**, pas dans les routeurs : ceux-ci
  ne sont appelés qu'en 9 endroits de 4 fichiers de routes (M3), et le
  full-text SEC qui a rendu 44 HTTP 500 sur 987 appels n'y passe pas. Chaque
  module construit son client en un seul endroit (C1, 24 sur 24) ;
- **on enveloppe le transport que httpx a CHOISI**, jamais on n'en fournit un :
  avec httpx 0.28.1, `AsyncClient(transport=...)` abandonne `HTTPS_PROXY` (C5) ;
- **la clé est le module**, prise dans une liste fermée : jamais l'hôte ni
  l'URL (FMP porte sa clé dans la requête) ;
- **en mémoire seulement** : un seul processus uvicorn (C3), mais chaque fusion
  sur `main` remet tout à zéro (fenêtre médiane de 0,79 h à 06:00 UTC, C4).
  D'où `since`, servi à côté : aucun taux ne se lit sans sa fenêtre, et aucune
  alerte ne se pose sur ce bloc avant la persistance de D310-2.
"""

import threading
from datetime import datetime, timezone
from typing import Any

import httpx

# Les 30 modules de `app/services/` qui construisent un client httpx sortant
# (M1 de D310-0). `tests/test_source_calls.py` rougit si un module en construit
# un sans figurer ici, ou sans le passer par `count_calls`.
COUNTED_MODULES: tuple[str, ...] = (
    "bis",
    "bundesbank",
    "cftc",
    "climat_oni",
    "ecb",
    "edgar",
    "eia",
    "eia_coal",
    "esef_client",
    "eurostat",
    "fao_food_prices",
    "faostat_production",
    "finnhub",
    "finra",
    "fmp",
    "fomc",
    "fred",
    "gpr",
    "imf_fiscal",
    "industry_recessions",
    "multpl",
    "nyfed",
    "ofr",
    "portwatch",
    "research_signals",
    "short_positions_intl",
    "treasury",
    "twelvedata",
    "usgs_minerals",
    "worldbank",
)

# Ce que ce compteur ne voit pas, nommé plutôt que tu (B3 de D310-0) : ces
# bibliothèques ont leur propre pile HTTP. `edgar` y figure aussi pour la part
# qu'il confie à edgartools.
NOT_COUNTED: dict[str, list[str]] = {
    "yfinance": ["fx", "yahoo_discovery", "yahoo_global_screener", "yfinance_service"],
    "curl_cffi": ["atlantafed", "cboe", "yahoo_splits"],
    "edgartools": ["edgar"],
    "urllib": ["b3_listed"],
}

RULE = (
    "failures : exception de transport ou HTTP >= 500 ; HTTP 429 compté à part "
    "dans rate_limited ; une autre réponse 4xx est une réponse, pas un échec. "
    "Une requête par saut de redirection. Compteurs remis à zéro à chaque "
    "redémarrage du service (since) ; null = aucun appel depuis since."
)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class SourceCalls:
    """Compteurs par module, bornés par `COUNTED_MODULES`."""

    def __init__(self) -> None:
        self.since = _now()
        self._lock = threading.Lock()
        self._rows: dict[str, dict[str, Any]] = {}

    def record(self, module: str, failure_kind: str | None, rate_limited: bool) -> None:
        with self._lock:
            row = self._rows.setdefault(
                module,
                {
                    "calls": 0,
                    "failures": 0,
                    "rate_limited": 0,
                    "last_failure_at": None,
                    "last_failure_kind": None,
                },
            )
            row["calls"] += 1
            if rate_limited:
                row["rate_limited"] += 1
            if failure_kind is not None:
                row["failures"] += 1
                row["last_failure_at"] = _now()
                row["last_failure_kind"] = failure_kind

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            counted = {
                m: (dict(self._rows[m]) if m in self._rows else None)
                for m in COUNTED_MODULES
            }
        return {
            "since": self.since,
            "counted": counted,
            "not_counted": NOT_COUNTED,
            "rule": RULE,
        }


REGISTRY = SourceCalls()


class CountingTransport(httpx.AsyncBaseTransport):
    """Enveloppe un transport httpx : même requête, même réponse, même exception."""

    def __init__(self, inner: httpx.AsyncBaseTransport, module: str, registry: SourceCalls) -> None:
        self.inner = inner
        self.module = module
        self.registry = registry

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        try:
            response = await self.inner.handle_async_request(request)
        except Exception as e:
            # Le NOM de la classe seulement : le message porte souvent l'URL,
            # donc parfois une clé.
            self.registry.record(self.module, type(e).__name__, False)
            raise
        status = response.status_code
        self.registry.record(
            self.module,
            f"http_{status}" if status >= 500 else None,
            status == 429,
        )
        return response

    async def aclose(self) -> None:
        await self.inner.aclose()


def _wrap(transport, module: str, registry: SourceCalls):
    if transport is None or isinstance(transport, CountingTransport):
        return transport
    return CountingTransport(transport, module, registry)


def count_calls(
    client: httpx.AsyncClient, module: str, registry: SourceCalls | None = None
) -> httpx.AsyncClient:
    """Pose le compteur sur le transport choisi par httpx, proxies compris.

    Rend le même client, pour s'écrire autour de la construction.
    """
    if module not in COUNTED_MODULES:
        raise ValueError(f"module de source inconnu : {module}")
    registry = registry or REGISTRY
    client._transport = _wrap(client._transport, module, registry)
    client._mounts = {
        pattern: _wrap(transport, module, registry)
        for pattern, transport in client._mounts.items()
    }
    return client
