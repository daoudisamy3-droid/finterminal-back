"""Dette D48 — SPUS, HLAL et UMMA ne sont plus lus : à quel rang est leur N-PORT ?

    .venv/Scripts/python -m scripts.measure_fonds_islamiques_fenetre --fetch

Protocole et critères fixés avant la lecture :
`docs/phase0/fonds-islamiques-fenetre.md` §2. Référence (index `submissions`
du trust parcouru jusqu'au bout), voie `atom` (`browse-edgar` par série) et
voie `efts` (recherche plein texte du `seriesId`).

`--fetch` exige `SEC_EDGAR_USER_AGENT`, sort en 3 sans rien écrire sinon.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

OUT = Path("docs/phase0/fonds-islamiques-fenetre.json")
ROUNDS = 6
MAX_SCAN = 600
ATOM_URL = ("https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={series}"
            "&type=NPORT-P&dateb=&owner=include&count=40&output=atom")
EFTS_URL = "https://efts.sec.gov/LATEST/search-index?q=%22{series}%22&forms=NPORT-P"
_ATOM = "{http://www.w3.org/2005/Atom}"
#: La voie de D26, que le service ne lit plus depuis D48 : elle reste la référence.
SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik:010d}.json"


def nport_filings(submissions: Any) -> list[dict[str, str]]:
    """Les `NPORT-P` / `NPORT-P/A` de l'index d'un trust, le plus récent d'abord."""
    from app.services.islamic_funds import FORMS

    recent = submissions["filings"]["recent"]
    rows = [{"form": f, "accession_number": a, "filing_date": d}
            for f, a, d in zip(recent["form"], recent["accessionNumber"], recent["filingDate"])
            if f in FORMS and a and d]
    return sorted(rows, key=lambda r: (r["filing_date"], r["accession_number"]), reverse=True)


def latest_from_atom(raw: bytes) -> str | None:
    from app.services.islamic_funds import FORMS

    rows = []
    for entry in ET.fromstring(raw).iter(f"{_ATOM}entry"):
        content = entry.find(f"{_ATOM}content")
        if content is None:
            continue
        form, adsh, day = ((content.findtext(f"{_ATOM}{k}") or "").strip()
                           for k in ("filing-type", "accession-number", "filing-date"))
        if form in FORMS and adsh and day:
            rows.append((day, adsh))
    return max(rows)[1] if rows else None


def latest_from_efts(raw: bytes) -> str | None:
    from app.services.islamic_funds import FORMS

    rows = []
    for hit in json.loads(raw)["hits"]["hits"]:
        src = hit.get("_source") or {}
        adsh = src.get("adsh") or hit["_id"].split(":")[0]
        if src.get("form") in FORMS and src.get("file_date"):
            rows.append((src["file_date"], adsh))
    return max(rows)[1] if rows else None


async def reference(edgar: Any, series: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """Par trust : les N-PORT dans l'ordre de la route jusqu'à toutes les séries voulues."""
    from app.services import islamic_funds as m

    trusts: dict[int, list[str]] = {}
    for s, rec in series.items():
        trusts.setdefault(rec["cik"], []).append(s)
    out = []
    for cik, wanted in trusts.items():
        t0 = time.perf_counter()
        filings = nport_filings(json.loads(await edgar.get_raw(SUBMISSIONS_URL.format(cik=cik))))
        missing = set(wanted)
        found: dict[str, dict[str, Any]] = {}
        read = size = unreadable = 0
        seconds_at_15 = None
        for rank, filing in enumerate(filings[:MAX_SCAN], start=1):
            if not missing:
                break
            adsh = filing["accession_number"].replace("-", "")
            body = await edgar.get_raw(m.DOC_URL.format(cik=cik, adsh=adsh))
            read, size = rank, size + len(body)
            if seconds_at_15 is None and time.perf_counter() - t0 > 15:
                seconds_at_15 = rank  # rang atteint quand les 15 s sont passées
            try:
                ser = m.reduce_nport(body)["series_id"]
            except m.ShapeError:
                unreadable += 1
                continue
            if ser in missing:
                missing.discard(ser)
                found[ser] = {"rank": rank, **filing}
                sys.stdout.write(f"  trust {cik} : {ser} au rang {rank} ({filing['filing_date']})\n")
                sys.stdout.flush()
        out.append({"cik": cik, "wanted": wanted, "nport_filings_in_index": len(filings),
                    "documents_read": read, "bytes": size, "unreadable": unreadable,
                    "seconds": round(time.perf_counter() - t0, 3),
                    "documents_read_in_15_s": seconds_at_15,
                    "found": found, "missing": sorted(missing)})
    return out


async def voie_round(edgar: Any, series: dict[str, dict[str, Any]], voie: str) -> dict[str, Any]:
    from app.services import islamic_funds as m

    url, parse = ((ATOM_URL, latest_from_atom) if voie == "atom" else (EFTS_URL, latest_from_efts))
    chosen: dict[str, str | None] = {}
    series_ok: dict[str, bool] = {}
    errors: list[tuple[str, str, str]] = []
    requests = 0
    t0 = time.perf_counter()
    for s, rec in series.items():
        chosen[s], series_ok[s] = None, False
        try:
            requests += 1
            chosen[s] = parse(await edgar.get_raw(url.format(series=s)))
            if chosen[s] is None:
                continue
            requests += 1
            adsh = chosen[s].replace("-", "")
            doc = await edgar.get_raw(m.DOC_URL.format(cik=rec["cik"], adsh=adsh))
            series_ok[s] = m.reduce_nport(doc)["series_id"] == s
        except Exception as exc:  # noqa: BLE001 — l'issue EST la mesure
            errors.append((s, type(exc).__name__, str(exc)[:120]))
    return {"voie": voie, "seconds": round(time.perf_counter() - t0, 3), "requests": requests,
            "chosen": chosen, "series_id_matches": series_ok, "errors": errors}


async def fetch() -> dict[str, Any]:
    from app.cache import Cache
    from app.services import islamic_funds as m
    from app.services.edgar import EDGARService

    edgar = EDGARService(os.environ["SEC_EDGAR_USER_AGENT"], Cache())
    try:
        series, unresolved = m.resolve_series(json.loads(await edgar.get_raw(m.MF_URL)))
        ref = await reference(edgar, series)
        rounds = []
        for i in range(ROUNDS):
            for voie in ("atom", "efts"):
                r = await voie_round(edgar, series, voie)
                r["round"] = i + 1
                rounds.append(r)
                sys.stdout.write(f"tour {i + 1} {voie:5s} {r['seconds']:6.2f} s "
                                 f"requetes={r['requests']} erreurs={len(r['errors'])}\n")
                sys.stdout.flush()
                await asyncio.sleep(2)
    finally:
        await edgar.close()
    return {"read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "series": series, "unresolved": unresolved, "reference": ref, "rounds": rounds}


def summarise(frozen: dict[str, Any]) -> dict[str, Any]:
    truth = {s: f["accession_number"] for t in frozen["reference"] for s, f in t["found"].items()}
    out: dict[str, Any] = {
        "read_at": frozen["read_at"],
        "rangs": {s: {"symboles": frozen["series"][s]["symbols"], "rang": f["rank"],
                      "depose_le": f["filing_date"]}
                  for t in frozen["reference"] for s, f in t["found"].items()},
        "fenetre": [{k: t[k] for k in ("cik", "nport_filings_in_index", "documents_read", "bytes",
                                       "seconds", "documents_read_in_15_s", "missing")}
                    for t in frozen["reference"]],
        "fenetre_secondes_au_total": round(sum(t["seconds"] for t in frozen["reference"]), 2),
    }
    for voie in ("atom", "efts"):
        rs = [r for r in frozen["rounds"] if r["voie"] == voie]
        out[voie] = {
            "C1_ecarts": sorted({(s, r["chosen"][s] or "aucun") for r in rs if not r["errors"]
                                 for s in frozen["series"]
                                 if r["chosen"][s] != truth.get(s) or not r["series_id_matches"][s]}),
            "C2_tours_reussis": sum(not r["errors"] for r in rs),
            "tours": len(rs),
            "C3_max_secondes": max(r["seconds"] for r in rs),
            "requetes_par_tour": max(r["requests"] for r in rs),
            "erreurs": sorted({(e[1], e[2]) for r in rs for e in r["errors"]}),
        }
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fetch", action="store_true")
    args = ap.parse_args(argv)
    if not args.fetch:
        if not OUT.exists():
            sys.stdout.write("aucun gel : lancer --fetch\n")
            return 3
        frozen = json.loads(OUT.read_text(encoding="utf-8"))
        sys.stdout.write(json.dumps(summarise(frozen), indent=1) + "\n")
        return 0
    if not os.environ.get("SEC_EDGAR_USER_AGENT"):
        sys.stdout.write("SEC_EDGAR_USER_AGENT absent : la SEC refuse un client sans contact\n")
        return 3
    try:
        frozen = asyncio.run(fetch())
    except Exception as exc:  # noqa: BLE001 — sans référence, aucun gel
        sys.stdout.write(f"reference non lue, rien d'ecrit : {type(exc).__name__} {exc}\n")
        return 3
    frozen["summary"] = summarise(frozen)
    OUT.write_text(json.dumps(frozen, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps(frozen["summary"], indent=1) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
