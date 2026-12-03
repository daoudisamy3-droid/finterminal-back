"""Recherche libre de séries FRED (`series/search`) — R27-1.

Cette route CHERCHE, elle ne lit pas : aucune observation n'est servie. Une
série trouvée n'entre pas pour autant dans `/macro/us/series/{clé}`, dont la
liste est fermée (`docs/macro-extended.md`) ; chaque ligne dit donc par
`series_key` si elle y est lisible, et sous quelle clé.

Mesures qui ont tranché (`docs/phase0/recherche-fred.md`, gel du 2026-12-03) :

- **la projection** : relayée telle quelle, une page de 20 lignes pesait
  58 060 octets au pire des 13 requêtes (C4 : 25 000 autorisés). Les `notes`
  de FRED en font l'essentiel. Seuls les champs ci-dessous sont servis ;
- **la borne de `limit`** : remesurée sur la projection
  (`scripts/measure_recherche_fred_projection.py`), voir `MAX_LIMIT` ;
- **l'ordre** : `search_rank` (défaut de FRED) retrouve la série attendue 12
  fois sur 12 dans les 5 premières lignes, `popularity` aussi (C2, C3) ;
- **les séries arrêtées** : 13,2 % des lignes rendues ont une dernière
  observation de plus de deux ans. Elles sont servies, jamais filtrées ; leur
  nombre est dit dans la réponse (`observation_end_over_2y`), sans verdict.
"""

from __future__ import annotations

from datetime import date
from typing import Any, Iterable

# Champs FRED repris, sous le même nom. `seasonal_adjustment_short` est gardé
# parce que deux séries de même titre ne se distinguent que par lui
# (`UNRATE` « SA » contre `UNRATENSA` « NSA », mesuré dans le gel).
PROJECTED_FIELDS: tuple[str, ...] = (
    "id",
    "title",
    "frequency",
    "units",
    "seasonal_adjustment_short",
    "observation_start",
    "observation_end",
    "last_updated",
    "popularity",
)

ORDERS: tuple[str, ...] = ("search_rank", "popularity")
DEFAULT_LIMIT = 20
# Plafond de C4 (protocole R27-0 §3), en JSON compact.
PAGE_MAX_BYTES = 25_000
# Mesuré sur les 494 lignes du gel (26 appels,
# `scripts/measure_recherche_fred_projection.py`) : la page PESSIMISTE — les N
# lignes projetées les plus lourdes du gel, toutes requêtes confondues — tient
# sous 25 000 octets jusqu'à N = 69. On retient 50 (18 428 octets au pire) : la
# marge couvre un titre plus long que les 229 caractères du panel, qui n'est
# pas le pire cas de FRED. La page réelle de 20 la plus lourde pèse 7 124
# octets (58 060 en brut).
MAX_LIMIT = 50
# Seuil du relevé « séries arrêtées » de la Phase 0 (`_old`, deux ans).
STALE_YEARS = 2


def servable_keys(series: dict[str, str]) -> dict[str, str]:
    """`{identifiant FRED: clé de /macro/us/series}`, la première clé triée.

    Deux clés peuvent viser le même identifiant ; on en nomme une, stable.
    """
    out: dict[str, str] = {}
    for key in sorted(series):
        out.setdefault(series[key], key)
    return out


def _value(raw: Any) -> Any:
    """Une chaîne vide de FRED sort `null` : absente, pas « vide »."""
    if isinstance(raw, str) and not raw.strip():
        return None
    return raw


def project_row(row: dict[str, Any], keys_by_id: dict[str, str]) -> dict[str, Any]:
    """Une ligne servie : les champs projetés, plus `series_key` (ou `null`)."""
    out = {f: _value(row.get(f)) for f in PROJECTED_FIELDS}
    out["series_key"] = keys_by_id.get(row.get("id"))  # type: ignore[arg-type]
    return out


def _older_than(end: Any, today: date, years: int) -> bool | None:
    if not isinstance(end, str):
        return None
    try:
        d = date.fromisoformat(end[:10])
    except ValueError:
        return None
    try:
        limit = today.replace(year=today.year - years)
    except ValueError:  # 29 février
        limit = today.replace(year=today.year - years, day=28)
    return d < limit


def count_stale(rows: Iterable[dict[str, Any]], today: date) -> int:
    """Lignes dont `observation_end` a plus de `STALE_YEARS` ans."""
    return sum(1 for r in rows if _older_than(r.get("observation_end"), today, STALE_YEARS))


def project_page(
    body: dict[str, Any], keys_by_id: dict[str, str]
) -> tuple[int | None, list[dict[str, Any]]]:
    """`(count total chez FRED, lignes projetées)` d'une réponse `series/search`."""
    rows = [r for r in (body.get("seriess") or []) if isinstance(r, dict)]
    try:
        total = int(body.get("count"))
    except (TypeError, ValueError):
        total = None
    return total, [project_row(r, keys_by_id) for r in rows]


NOTE = (
    "Recherche seulement : aucune observation servie. `series_key` non nul = "
    "série lisible par /macro/us/series/{series_key} ; nul = trouvée chez FRED, "
    "non servie par le terminal. FRED rend aussi des séries arrêtées : lire "
    "`observation_end`."
)


def build_payload(
    *,
    q: str,
    order_by: str,
    limit: int,
    body: dict[str, Any],
    keys_by_id: dict[str, str],
    today: date,
    read_at: str,
) -> dict[str, Any]:
    """Réponse servie, hors `source` et `cached` que la route pose."""
    total, rows = project_page(body, keys_by_id)
    return {
        "query": {"q": q, "order_by": order_by, "limit": limit},
        "read_at": read_at,
        "count": total,
        "returned": len(rows),
        "observation_end_over_2y": count_stale(rows, today),
        "note": NOTE,
        "data": rows,
    }
