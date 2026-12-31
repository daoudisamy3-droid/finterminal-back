"""Client FMI PortWatch — trafic des détroits et des ports (ArcGIS public, sans clé).

Accès
-----
Deux services ArcGIS du propriétaire `IMF-portwatch_imf_dataviz`, publics,
sans clé. Mesuré à R60-0 (`docs/phase0/portwatch.md`) : les 28 détroits sur
400 jours en 0,257 s (2 pages, 11 144 lignes), un port en 0,018 à 0,044 s,
aucun jour manquant, données au plus 5 jours d'âge — d'où une lecture À LA
REQUÊTE, cachée 6 h (`CACHE_TTL["portwatch"]`) : PortWatch met à jour par lots
hebdomadaires.

Ce que la mesure a tranché sur la forme
---------------------------------------
- Les NOMBRES de navires se servent comme une décomposition de leur total :
  `n_total = n_cargo + n_tanker` a tenu sur 100 % des lignes (I2).
- Les TONNAGES sont des ESTIMATIONS de la source (charge estimée × port en
  lourd) et leurs catégories ne somment pas exactement (arrondis à la tonne,
  I3 26 %, I6 45 %) : chacun est servi SEUL, jamais additionné.
- Un jour sans ligne rend la somme sur 7 jours `null` ; un zéro publié reste
  `0` (Ormuz : 14 jours à zéro passage sur 400, une mesure, pas un trou).

Contrat d'erreur
----------------
Ce client **ne lève jamais** : une panne rend `(None, raison)` et un
`logger.warning`. Rien n'est mis en cache sur une panne ni sur une réponse
vide.
"""

from __future__ import annotations

import logging
import re
from datetime import date, datetime, timedelta, timezone
from typing import Any

import httpx

from app.cache import Cache
from app.config import (
    CACHE_TTL,
    PORTWATCH_BASE_URL,
    PORTWATCH_RATE_BURST,
    PORTWATCH_RATE_LIMIT_PER_SEC,
)
from app.services.rate_limiter import RateLimiter
from app.services.source_calls import count_calls

logger = logging.getLogger(__name__)

PORTWATCH_LIMITER = RateLimiter(PORTWATCH_RATE_LIMIT_PER_SEC, capacity=PORTWATCH_RATE_BURST)

# Version du payload caché. Entre dans la clé.
PORTWATCH_CACHE_VERSION = "v1"

CHOKE_URL = PORTWATCH_BASE_URL + "/Daily_Chokepoints_Data/FeatureServer/0/query"
PORTS_URL = PORTWATCH_BASE_URL + "/Daily_Ports_Data/FeatureServer/0/query"

# Citation demandée par les deux éléments ArcGIS (R60-0 §2).
CITATION = "Sources: UN Global Platform; IMF PortWatch (portwatch.imf.org)"
TERMS_URL = "https://www.imf.org/external/terms.htm"
TONNAGE_NOTE = (
    "Tonnage ESTIMÉ par PortWatch (charge estimée × port en lourd), pas un "
    "tonnage déclaré. Chaque tonnage est servi seul : ses catégories ne somment "
    "pas exactement (arrondies à la tonne), il n'est jamais additionné."
)

# 400 jours couvrent les 7 jours d'il y a un an (364 + 6) avec 30 jours de
# marge sur l'âge des données (5 jours mesurés, 14 au seuil de R60-0).
WINDOW_DAYS = 400
YEAR_AGO_DAYS = 364  # même jour de semaine un an plus tôt
SUM_DAYS = 7
WEEKS = 52
CHOKE_PAGE = 10_000  # plafond `maxRecordCount` déclaré par le service
PORT_PAGE = 1_000
MAX_PAGES = 10  # 2 pages mesurées : au-delà, la réponse n'est plus celle qu'on connaît

# Identifiant PortWatch d'un port (`port276`). Il entre dans une clause
# `where` : rien d'autre ne passe.
PORT_ID_RE = re.compile(r"^port\d{1,6}$")

CHOKE_COUNTS = {"total": "n_total", "cargo": "n_cargo", "tanker": "n_tanker"}
CHOKE_FIELDS = ["date", "portid", "portname", *CHOKE_COUNTS.values(), "capacity"]
PORT_FIELDS = ["date", "portid", "portname", "country", "portcalls", "import", "export"]


# --------------------------------------------------------------- logique pure
def _day(v: Any) -> str | None:
    """`date` du service → AAAA-MM-JJ (DateOnly servi en chaîne ; époque ms en repli)."""
    if isinstance(v, str):
        return v[:10]
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return datetime.fromtimestamp(v / 1000, tz=timezone.utc).strftime("%Y-%m-%d")
    return None


def _num(v: Any) -> float | None:
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    return None


def _clean(x: float | None) -> int | float | None:
    if x is None:
        return None
    return int(x) if x.is_integer() else x


def _sum_window(by_day: dict[str, dict[str, Any]], end: str, field: str, n: int = SUM_DAYS) -> float | None:
    """Somme de `field` sur les `n` jours finissant à `end` ; un jour absent ou vide → `None`."""
    total = 0.0
    d_end = date.fromisoformat(end)
    for i in range(n):
        v = _num(by_day.get((d_end - timedelta(days=i)).isoformat(), {}).get(field))
        if v is None:
            return None
        total += v
    return total


def _compare(by_day: dict[str, dict[str, Any]], last: str, field: str) -> dict[str, Any]:
    ya_end = (date.fromisoformat(last) - timedelta(days=YEAR_AGO_DAYS)).isoformat()
    now, ago = _sum_window(by_day, last, field), _sum_window(by_day, ya_end, field)
    return {
        "last_7d": _clean(now),
        "same_7d_year_ago": _clean(ago),
        # Base nulle : pas de variation, jamais un infini ni un 0.
        "change_pct": round((now - ago) / ago * 100, 2) if now is not None and ago else None,
    }


def _weekly(by_day: dict[str, dict[str, Any]], last: str, field: str) -> list[list[Any]]:
    d_last = date.fromisoformat(last)
    out = []
    for w in range(WEEKS - 1, -1, -1):
        end = (d_last - timedelta(days=7 * w)).isoformat()
        out.append([end, _clean(_sum_window(by_day, end, field))])
    return out


def _by_id(rows: list[dict[str, Any]]) -> dict[str, dict[str, dict[str, Any]]]:
    out: dict[str, dict[str, dict[str, Any]]] = {}
    for r in rows:
        d, pid = _day(r.get("date")), r.get("portid")
        if d and pid:
            out.setdefault(pid, {})[d] = r
    return out


def build_chokepoints(rows: list[dict[str, Any]], since: str) -> dict[str, Any] | None:
    """Les détroits, une entrée chacun, triés par identifiant. `None` sans aucune ligne."""
    groups = _by_id(rows)
    if not groups:
        return None
    blocks = []
    for pid in sorted(groups, key=lambda p: (len(p), p)):
        days = groups[pid]
        last = max(days)
        blocks.append({
            "id": pid,
            "name": days[last].get("portname"),
            "last_date": last,
            "passages": {k: _compare(days, last, f) for k, f in CHOKE_COUNTS.items()},
            "capacity_estimated_t": _compare(days, last, "capacity"),
            "zero_passage_days": sum(_num(r.get("n_total")) == 0 for r in days.values()),
            "weekly_passages": _weekly(days, last, "n_total"),
        })
    return {
        "as_of": max(b["last_date"] for b in blocks),
        "read_window_from": since,
        "count": len(blocks),
        "chokepoints": blocks,
        **_frame(),
        "decomposition": "passages.total = passages.cargo + passages.tanker (100 % des lignes, R60-0 I2)",
    }


def build_port(rows: list[dict[str, Any]], port_id: str, since: str) -> dict[str, Any] | None:
    """Un port. `None` sans aucune ligne dans la fenêtre."""
    days = _by_id(rows).get(port_id)
    if not days:
        return None
    last = max(days)
    return {
        "as_of": last,
        "read_window_from": since,
        "port": {
            "id": port_id,
            "name": days[last].get("portname"),
            "country": days[last].get("country"),
            "last_date": last,
            "port_calls": _compare(days, last, "portcalls"),
            "import_estimated_t": _compare(days, last, "import"),
            "export_estimated_t": _compare(days, last, "export"),
            "zero_port_call_days": sum(_num(r.get("portcalls")) == 0 for r in days.values()),
            "weekly_port_calls": _weekly(days, last, "portcalls"),
        },
        **_frame(),
    }


def _frame() -> dict[str, Any]:
    return {
        "window": {"sum_days": SUM_DAYS, "year_ago_offset_days": YEAR_AGO_DAYS, "weeks": WEEKS},
        "tonnage_note": TONNAGE_NOTE,
        "citation": CITATION,
        "terms_url": TERMS_URL,
        "update_frequency": "weekly",
    }


def with_age(payload: dict[str, Any], today: date) -> dict[str, Any]:
    """L'âge se calcule au service, jamais au cache."""
    return {**payload, "data_age_days": (today - date.fromisoformat(payload["as_of"])).days}


# --------------------------------------------------------------------- client
class PortWatchClient:
    """Client async des deux services PortWatch.

    `limiter` est injectable uniquement pour les tests ; en production tout le
    monde partage `PORTWATCH_LIMITER`.
    """

    def __init__(self, cache: Cache, limiter: RateLimiter | None = None) -> None:
        self.cache = cache
        self.limiter = limiter or PORTWATCH_LIMITER
        self.client = count_calls(httpx.AsyncClient(
            timeout=httpx.Timeout(20.0, connect=10.0),
            headers={"Accept": "application/json"},
        ), "portwatch")

    async def close(self) -> None:
        await self.client.aclose()

    async def _read_all(self, url: str, where: str, fields: list[str], page: int) -> tuple[list[dict[str, Any]] | None, str | None]:
        rows: list[dict[str, Any]] = []
        offset = 0
        for _ in range(MAX_PAGES):
            await self.limiter.acquire()
            try:
                resp = await self.client.get(url, params={
                    "where": where, "outFields": ",".join(fields), "orderByFields": "date,portid",
                    "returnGeometry": "false", "resultOffset": offset, "resultRecordCount": page,
                    "f": "json",
                })
            except httpx.TimeoutException as e:
                logger.warning("portwatch timeout: %s", type(e).__name__)
                return None, "portwatch_unreachable"
            except httpx.RequestError as e:
                logger.warning("portwatch erreur réseau: %s", type(e).__name__)
                return None, "portwatch_unreachable"
            if resp.status_code != 200:
                logger.warning("portwatch HTTP %s", resp.status_code)
                return None, "portwatch_http_error"
            try:
                body = resp.json()
                feats = body["features"] if "error" not in body else None
            except Exception:
                feats = None
            if not isinstance(feats, list):
                # Un 200 qui porte une erreur ArcGIS est une panne, pas une liste vide.
                logger.warning("portwatch forme inattendue ou erreur ArcGIS")
                return None, "portwatch_error"
            rows.extend(f.get("attributes", {}) for f in feats)
            if not body.get("exceededTransferLimit") or not feats:
                return rows, None
            offset += len(feats)
        logger.warning("portwatch plus de %s pages", MAX_PAGES)
        return None, "portwatch_too_many_pages"

    async def get_chokepoints(self, today: date) -> tuple[dict[str, Any] | None, str | None]:
        since = (today - timedelta(days=WINDOW_DAYS)).isoformat()
        key = Cache.build_key("portwatch", "chokepoints", PORTWATCH_CACHE_VERSION, since)
        cached = await self.cache.get(key)
        if cached is None:
            rows, reason = await self._read_all(CHOKE_URL, f"date >= DATE '{since}'", CHOKE_FIELDS, CHOKE_PAGE)
            if rows is None:
                return None, reason
            cached = build_chokepoints(rows, since)
            if cached is None:
                return None, "portwatch_empty_response"
            await self.cache.set(key, cached, CACHE_TTL["portwatch"])
        return with_age(cached, today), None

    async def get_port(self, port_id: str, today: date) -> tuple[dict[str, Any] | None, str | None]:
        if not PORT_ID_RE.match(port_id):
            return None, "invalid_port_id"
        since = (today - timedelta(days=WINDOW_DAYS)).isoformat()
        key = Cache.build_key("portwatch", "port", PORTWATCH_CACHE_VERSION, port_id, since)
        cached = await self.cache.get(key)
        if cached is None:
            where = f"portid = '{port_id}' AND date >= DATE '{since}'"
            rows, reason = await self._read_all(PORTS_URL, where, PORT_FIELDS, PORT_PAGE)
            if rows is None:
                return None, reason
            cached = build_port(rows, port_id, since)
            if cached is None:
                # Identifiant inconnu ou port sans ligne dans la fenêtre : la
                # source ne distingue pas les deux, la raison non plus.
                return None, "no_rows_in_window"
            await self.cache.set(key, cached, CACHE_TTL["portwatch"])
        return with_age(cached, today), None
