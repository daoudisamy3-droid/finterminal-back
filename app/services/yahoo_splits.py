"""Splits à venir, monde — le calendrier de Yahoo (`v1/finance/visualization`).

Accès
-----
Point d'accès INTERNE de Yahoo, non documenté : `POST`, entité `splits`,
derrière le couple cookie + `crumb` (le même que R26-0). Mesuré à R57-0
(`docs/phase0/splits-a-venir.md`) depuis le poste le 2026-11-17 : 458 + 266
lignes lues pour autant de déclarées, 53 places, 18 616 o pour un mois. Source
non officielle : elle peut changer de forme sans prévenir, d'où les colonnes
revérifiées à chaque lecture (une colonne manquante → indisponible, jamais
une ligne devinée).

Ce que la mesure impose (R57-0 §5.3)
------------------------------------
- rapport `share_worth / old_share_worth` ; un 0 (12 lignes sur 724) ou un
  1 pour 1 (24 lignes, vraisemblablement des dividendes en actions arrondis :
  `688610.SS` est à 1,4 dans l'historique) → `null` avec sa raison ;
- 515 lignes sur 724 sont des regroupements : le sens se sert ;
- une ligne par cotation, nom servi, jamais fusionnée (346 noms, 724 lignes) ;
- `optionable` vaut `false` sur 724 lignes sur 724 : non servi ;
- le témoin de C3 était l'historique de cours de Yahoo lui-même : la réserve
  se sert avec les lignes (`WITNESS_CAVEAT`).

Contrat d'erreur
----------------
Ce client **ne lève jamais** : `(None, raison)` + `logger.warning`. Une
réponse vide n'est jamais lue « aucun split » (266 lignes pour un mois au gel).
"""

from __future__ import annotations

import asyncio
import logging
from datetime import date, datetime, timedelta, timezone
from typing import Any, Callable
from zoneinfo import ZoneInfo

from app.cache import Cache
from app.config import CACHE_TTL

logger = logging.getLogger(__name__)

URL = "https://query1.finance.yahoo.com/v1/finance/visualization"
COOKIE_URL = "https://fc.yahoo.com"
CRUMB_URL = "https://query1.finance.yahoo.com/v1/test/getcrumb"
FIELDS = ("ticker", "companyshortname", "startdatetime", "old_share_worth", "share_worth")
PAGE = 100
MAX_PAGES = 20
NEW_YORK = ZoneInfo("America/New_York")

#: R57-0 §5.4 : un mois au plus (18,6 Ko au gel, aucune borne plus serrée requise).
MAX_DAYS = 31

# Version du payload caché. Entre dans la clé.
SPLITS_CACHE_VERSION = "v2"

SOURCE_NOTE = (
    "Calendrier interne de Yahoo, non documenté et non officiel : sa forme peut "
    "changer sans préavis."
)
WITNESS_CAVEAT = (
    "Recoupé à la mise en place (R57-0, 2026-11-17) sur 10 témoins sur 12, mais "
    "contre l'historique de cours de Yahoo lui-même, pas contre une source "
    "indépendante. Deux désaccords mesurés : une date décalée de 14 jours, un "
    "rapport 1 pour 1 servi pour 1,4."
)


# ------------------------------------------------------------------ logique pure


def ny_date(value: Any) -> str | None:
    """Date New York de `startdatetime` (ISO avec fuseau) ; `None` si illisible."""
    if not isinstance(value, str):
        return None
    try:
        moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if moment.tzinfo is None:
        return None
    return moment.astimezone(NEW_YORK).date().isoformat()


def place(symbol: Any) -> str | None:
    """Suffixe après le dernier point, `US` sans point (R57-0 §1). Jamais devinée."""
    if not isinstance(symbol, str) or not symbol.strip():
        return None
    return symbol.rsplit(".", 1)[1] if "." in symbol else "US"


def _number(v: Any) -> float | int | None:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    return v


def shape_row(row: dict[str, Any]) -> dict[str, Any]:
    """Une cotation. Rapport `null` avec sa raison s'il n'est pas un vrai split."""
    old, new = _number(row.get("old_share_worth")), _number(row.get("share_worth"))
    ratio: float | None = None
    direction: str | None = None
    reason: str | None = None
    if old is None or new is None:
        reason = "not_a_number"
    elif old <= 0 or new <= 0:
        reason = "zero_value"
    elif old == new:
        reason = "one_for_one"
    else:
        # Sept chiffres significatifs, pas six décimales : 1 pour 2 975 211
        # (`3676.T`, 2026-11-28) sortait à 0.
        ratio = float(f"{new / old:.7g}")
        direction = "split" if new > old else "reverse_split"
    symbol = row.get("ticker")
    return {
        "symbol": symbol,
        "name": row.get("companyshortname"),
        "place": place(symbol),
        "payable_on": ny_date(row.get("startdatetime")),
        "old_shares": old,
        "new_shares": new,
        "ratio": ratio,
        "direction": direction,
        "ratio_unavailable_reason": reason,
    }


def build_payload(
    columns: list[dict[str, Any]],
    rows: list[list[Any]],
    total: Any,
    start: date,
    end: date,
    read_at: str,
) -> tuple[dict[str, Any] | None, str | None]:
    """`(data, None)` ou `(None, raison)`. Colonnes revérifiées, doublons comptés."""
    ids = [c.get("id") for c in columns if isinstance(c, dict)]
    missing = [f for f in FIELDS if f not in ids]
    if missing:
        logger.warning("yahoo splits : colonnes absentes %s", missing)
        return None, "yahoo_shape_changed"
    if not rows:
        return None, "yahoo_empty_response"

    seen: set[tuple[Any, Any]] = set()
    splits: list[dict[str, Any]] = []
    duplicates = 0
    for raw in rows:
        line = shape_row(dict(zip(ids, raw)))
        key = (line["symbol"], line["payable_on"])
        if key in seen:
            duplicates += 1
            continue
        seen.add(key)
        splits.append(line)

    declared = total if isinstance(total, int) and not isinstance(total, bool) else None
    return {
        "window": {"from": start.isoformat(), "to": end.isoformat(), "days": (end - start).days + 1},
        "read_at": read_at,
        "source_status": "unofficial",
        "source_note": SOURCE_NOTE,
        "witness_caveat": WITNESS_CAVEAT,
        "date_meaning": "Date « Payable On » de Yahoo, à l'heure de New York ; ce n'est pas la date d'annonce.",
        "rows_declared": declared,
        "rows_read": len(rows),
        "complete": declared is not None and declared == len(rows),
        "duplicates_dropped": duplicates,
        "counts": {
            "splits": sum(1 for s in splits if s["direction"] == "split"),
            "reverse_splits": sum(1 for s in splits if s["direction"] == "reverse_split"),
            "ratio_unavailable": sum(1 for s in splits if s["ratio"] is None),
            "places": len({s["place"] for s in splits if s["place"]}),
        },
        "splits": splits,
    }, None


def request_body(start: date, end: date, offset: int) -> dict[str, Any]:
    # R26-0 §5.0 : une date nue vaut minuit à New York ; fin incluse → `lt` le lendemain.
    return {
        "sortType": "ASC", "sortField": "startdatetime", "entityIdType": "splits",
        "includeFields": list(FIELDS), "size": PAGE, "offset": offset,
        "query": {"operator": "and", "operands": [
            {"operator": "gte", "operands": ["startdatetime", start.isoformat()]},
            {"operator": "lt", "operands": ["startdatetime", (end + timedelta(days=1)).isoformat()]},
        ]},
    }


def today_new_york() -> date:
    return datetime.now(NEW_YORK).date()


# ------------------------------------------------------------------ réseau


class YahooSplitsClient:
    """Lecture à la requête, cachée `CACHE_TTL["yahoo_splits"]`.

    `session_factory` est injectable uniquement pour les tests.
    """

    def __init__(self, cache: Cache, session_factory: Callable[[], Any] | None = None) -> None:
        self.cache = cache
        self._factory = session_factory
        self._session: Any = None
        self._crumb: str | None = None
        self._lock = asyncio.Lock()

    def _curl(self) -> Any:
        if self._session is None:
            if self._factory is not None:
                self._session = self._factory()
            else:
                from curl_cffi import requests as curl_requests

                self._session = curl_requests.Session(impersonate="chrome124")
        return self._session

    async def close(self) -> None:
        if self._session is not None:
            try:
                self._session.close()
            except Exception as e:  # noqa: BLE001 - fermeture, rien à servir
                logger.warning("yahoo splits fermeture: %s", type(e).__name__)

    def _get_crumb(self) -> str | None:
        session = self._curl()
        session.get(COOKIE_URL, timeout=30)  # pose le cookie ; le code rendu est sans objet
        resp = session.get(CRUMB_URL, timeout=30)
        text = (resp.text or "").strip()
        if resp.status_code != 200 or not text or "<" in text:
            logger.warning("yahoo splits : crumb refusé (%s)", resp.status_code)
            return None
        return text

    def _read_sync(self, start: date, end: date) -> tuple[tuple[list, list, Any] | None, str | None]:
        columns: list[dict[str, Any]] = []
        rows: list[list[Any]] = []
        total: Any = None
        retried = False
        n = 0
        while n < MAX_PAGES:
            if self._crumb is None:
                self._crumb = self._get_crumb()
                if self._crumb is None:
                    return None, "yahoo_crumb_refused"
            resp = self._curl().post(
                URL, params={"lang": "en-US", "region": "US", "crumb": self._crumb},
                json=request_body(start, end, n * PAGE), timeout=60,
            )
            if resp.status_code in (401, 403) and not retried:
                # Crumb expiré : un seul nouvel essai, puis la panne est nommée.
                self._crumb, retried = None, True
                continue
            if resp.status_code != 200:
                logger.warning("yahoo splits HTTP %s", resp.status_code)
                return None, "yahoo_http_error"
            try:
                result = resp.json()["finance"]["result"][0]
                doc = result["documents"][0]
            except Exception:
                logger.warning("yahoo splits : réponse sans document")
                return None, "yahoo_shape_changed"
            columns = columns or doc.get("columns") or []
            page = doc.get("rows") or []
            rows.extend(page)
            # Le total est porté par le résultat, à côté de `documents` (R26-0 §5.0).
            total = result.get("total", total)
            n += 1
            if not page or len(page) < PAGE or (isinstance(total, int) and len(rows) >= total):
                break
        return (columns, rows, total), None

    async def get_splits(self, start: date, end: date) -> tuple[dict[str, Any] | None, str | None]:
        """`(data, None)` ou `(None, raison)`. Jamais d'exception."""
        key = Cache.build_key("yahoo", "splits", SPLITS_CACHE_VERSION, start.isoformat(), end.isoformat())
        cached = await self.cache.get(key)
        if cached is not None:
            return cached, None
        async with self._lock:
            cached = await self.cache.get(key)
            if cached is not None:
                return cached, None
            try:
                read, reason = await asyncio.to_thread(self._read_sync, start, end)
            except Exception as e:  # noqa: BLE001 - nommé, jamais muet
                logger.warning("yahoo splits erreur réseau: %s", type(e).__name__)
                return None, "yahoo_unreachable"
            if read is None:
                return None, reason
            read_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            data, reason = build_payload(*read, start, end, read_at)
            if data is None:
                return None, reason
            await self.cache.set(key, data, CACHE_TTL["yahoo_splits"])
            return data, None
