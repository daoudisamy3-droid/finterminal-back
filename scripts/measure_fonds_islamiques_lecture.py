"""Dette D26 — pourquoi `/islamic-funds` sort en 503, et quelle lecture tient.

    .venv/Scripts/python -m scripts.measure_fonds_islamiques_lecture --fetch

Rejoue la lecture de `app/services/islamic_funds.read_snapshot` avec le VRAI
`EDGARService` (même client httpx, même timeout de 15 s, même limiteur SEC),
sans cache, sous deux ordonnancements :

- `parallele` : celui de la route livrée par `#507` (`asyncio.gather` sur les
  sept séries, liste Atom puis document) ;
- `serie` : les mêmes requêtes une à une.

Chaque requête est notée (URL, durée, issue, type d'exception). Critères
fixés AVANT la lecture (`docs/phase0/fonds-islamiques-lecture.md` §2) :

- C1 : un tour est réussi si ses 15 requêtes rendent 200 ;
- C2 : l'ordonnancement retenu réussit tous ses tours ;
- C3 : son tour le plus long reste sous 15 s (timeout de la plupart des
  clients, et le MCP ne doit pas attendre davantage).

`--fetch` exige `SEC_EDGAR_USER_AGENT`, sort en 3 sans rien écrire sinon.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

OUT = Path("docs/phase0/fonds-islamiques-lecture.json")
ROUNDS = 6


async def _timed(edgar: Any, url: str, log: list[dict[str, Any]]) -> bytes | None:
    t0 = time.perf_counter()
    entry: dict[str, Any] = {"url": url}
    try:
        body = await edgar.get_raw(url)
        entry.update(outcome="ok", bytes=len(body))
        return body
    except Exception as exc:  # noqa: BLE001 — l'issue EST la mesure
        cause = exc.__cause__ or exc.__context__
        entry.update(outcome="error", error=type(exc).__name__, message=str(exc)[:120],
                     cause=type(cause).__name__ if cause else None)
        return None
    finally:
        entry["seconds"] = round(time.perf_counter() - t0, 3)
        log.append(entry)


async def _series(edgar: Any, series_id: str, rec: dict[str, Any], log: list) -> None:
    from app.services import islamic_funds as m

    atom = await _timed(edgar, m.LIST_URL.format(series=series_id), log)
    if atom is None:
        return
    filing = m.latest_filing(atom)
    if filing is None:
        return
    adsh = filing["accession_number"].replace("-", "")
    await _timed(edgar, m.DOC_URL.format(cik=rec["cik"], adsh=adsh), log)


async def _round(edgar: Any, series: dict[str, dict[str, Any]], mode: str) -> dict[str, Any]:
    log: list[dict[str, Any]] = []
    t0 = time.perf_counter()
    if mode == "parallele":
        await asyncio.gather(*(_series(edgar, s, rec, log) for s, rec in series.items()))
    else:
        for s, rec in series.items():
            await _series(edgar, s, rec, log)
    errors = [e for e in log if e["outcome"] != "ok"]
    return {"mode": mode, "seconds": round(time.perf_counter() - t0, 3), "requests": len(log),
            "errors": len(errors), "ok": not errors and len(log) == 2 * len(series),
            "slowest": sorted(log, key=lambda e: -e["seconds"])[:3], "error_detail": errors}


async def fetch() -> dict[str, Any]:
    from app.cache import Cache
    from app.services import islamic_funds as m
    from app.services.edgar import EDGARService

    edgar = EDGARService(os.environ["SEC_EDGAR_USER_AGENT"], Cache())
    try:
        mf = json.loads(await edgar.get_raw(m.MF_URL))
        series, unresolved = m.resolve_series(mf)
        rounds = []
        for i in range(ROUNDS):
            for mode in ("parallele", "serie"):
                r = await _round(edgar, series, mode)
                r["round"] = i + 1
                rounds.append(r)
                sys.stdout.write(f"tour {i + 1} {mode:9s} ok={r['ok']} {r['seconds']:6.2f} s "
                                 f"erreurs={r['errors']} lente={r['slowest'][0]['seconds']} s\n")
                await asyncio.sleep(2)
    finally:
        await edgar.close()
    return {"read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "series": len(series), "unresolved": unresolved, "rounds": rounds}


def summarise(frozen: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {"read_at": frozen["read_at"]}
    for mode in ("parallele", "serie"):
        rs = [r for r in frozen["rounds"] if r["mode"] == mode]
        out[mode] = {"rounds": len(rs), "ok": sum(r["ok"] for r in rs),
                     "max_seconds": max(r["seconds"] for r in rs),
                     "median_seconds": sorted(r["seconds"] for r in rs)[len(rs) // 2],
                     "errors": [(e["error"], e["cause"], e["seconds"], e["url"][-60:])
                                for r in rs for e in r["error_detail"]]}
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fetch", action="store_true")
    args = ap.parse_args(argv)
    if not args.fetch:
        if not OUT.exists():
            sys.stdout.write("aucun gel : lancer --fetch\n")
            return 3
        sys.stdout.write(json.dumps(json.loads(OUT.read_text(encoding="utf-8"))["summary"],
                                    ensure_ascii=False, indent=1) + "\n")
        return 0
    from dotenv import load_dotenv

    load_dotenv()
    if not os.environ.get("SEC_EDGAR_USER_AGENT"):
        sys.stdout.write("SEC_EDGAR_USER_AGENT absent : la SEC refuse un client sans contact\n")
        return 3
    frozen = asyncio.run(fetch())
    frozen["summary"] = summarise(frozen)
    OUT.write_text(json.dumps(frozen, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps(frozen["summary"], ensure_ascii=False, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
