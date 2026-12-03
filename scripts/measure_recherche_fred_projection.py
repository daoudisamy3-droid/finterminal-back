"""R27-1 — la borne de `limit`, remesurée sur la PROJECTION servie.

R27-0 a mesuré la charge BRUTE de FRED : 58 060 octets pour 20 lignes au pire,
au-delà des 25 000 de C4. Le protocole avait écrit la suite : « `limit` borné
plus bas, la borne tirée de la mesure ». La route projette ; cette sonde relit
le gel (`docs/phase0/recherche-fred-brut.json`, aucun appel réseau), passe
chaque ligne par `app.services.fred_search.build_payload` — la fonction même
que la route appelle — et mesure en JSON compact, le format servi.

Borne pessimiste : la page de N lignes est formée des N lignes projetées les
PLUS LOURDES de tout le gel (toutes requêtes confondues), dans l'enveloppe la
plus lourde (la requête la plus longue). La borne est le plus grand N dont
cette page tient sous 25 000 octets.

    .venv/Scripts/python -m scripts.measure_recherche_fred_projection

Écrit `docs/phase0/recherche-fred-projection.json`. Sortie 0.
"""

from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path
from typing import Any

from app.services import fred_search as fs
from app.services.fred import FredClient

ROOT = Path(__file__).resolve().parents[1]
FROZEN = ROOT / "docs" / "phase0" / "recherche-fred-brut.json"
OUT = ROOT / "docs" / "phase0" / "recherche-fred-projection.json"


def compact(value: Any) -> int:
    return len(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def measure(frozen: dict[str, Any]) -> dict[str, Any]:
    keys = fs.servable_keys(FredClient.SERIES)
    today = date.fromisoformat(frozen["read_at"][:10])
    read_at = frozen["read_at"]
    rows: list[dict[str, Any]] = []
    raw_rows = 0
    pages: list[dict[str, Any]] = []
    for call in frozen["calls"]:
        body = call.get("body") or {}
        raw_rows += len(body.get("seriess") or [])
        payload = fs.build_payload(
            q=call["query"], order_by=call["order_by"], limit=call["limit"],
            body=body, keys_by_id=keys, today=today, read_at=read_at,
        )
        served = {"source": "fred", "cached": False, **payload}
        rows.extend(payload["data"])
        pages.append({
            "query": call["query"], "order_by": call["order_by"], "limit": call["limit"],
            "raw_bytes": compact(body), "served_bytes": compact(served),
            "returned": payload["returned"],
        })

    longest_q = max((c["query"] for c in frozen["calls"]), key=len)
    heaviest = sorted(rows, key=compact, reverse=True)

    def page_of(n: int) -> int:
        payload = fs.build_payload(
            q=longest_q, order_by="search_rank", limit=n,
            body={"count": 999_999, "seriess": []}, keys_by_id=keys,
            today=today, read_at=read_at,
        )
        payload["data"] = heaviest[:n]
        payload["returned"] = n
        payload["observation_end_over_2y"] = n
        return compact({"source": "fred", "cached": False, **payload})

    bound = 0
    for n in range(1, len(heaviest) + 1):
        if page_of(n) > fs.PAGE_MAX_BYTES:
            break
        bound = n

    worst20 = max(p["served_bytes"] for p in pages if p["limit"] == 20)
    at100 = next(p for p in pages if p["limit"] == 100)
    return {
        "frozen_read_at": read_at,
        "calls": len(frozen["calls"]),
        "rows_projected": len(rows),
        "rows_raw": raw_rows,
        "row_bytes_max": compact(heaviest[0]) if heaviest else None,
        "row_bytes_median": compact(heaviest[len(heaviest) // 2]) if heaviest else None,
        "title_chars_max": max((len(r["title"] or "") for r in rows), default=None),
        "worst_served_page_20_bytes": worst20,
        "served_page_100_bytes": at100["served_bytes"],
        "raw_page_100_bytes": at100["raw_bytes"],
        "pessimistic_page_bytes_at_bound": page_of(bound) if bound else None,
        "limit_bound": bound,
        "limit_retained": fs.MAX_LIMIT,
        "pessimistic_page_bytes_at_retained": page_of(fs.MAX_LIMIT),
        "servable_rows": sum(1 for r in rows if r["series_key"]),
        "pages": pages,
    }


def main(argv: list[str] | None = None) -> int:
    frozen = json.loads(FROZEN.read_text(encoding="utf-8"))
    result = measure(frozen)
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for k, v in result.items():
        if k != "pages":
            sys.stdout.write(f"{k}: {v}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
