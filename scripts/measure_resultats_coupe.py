"""Phase 0 du lot 13-2c — la coupe du communiqué d'EOG.

Protocole : `docs/phase0/resultats-coupe.md` (commité avant toute lecture).
Deux temps :

    python -m scripts.measure_resultats_coupe --fetch     # réseau SEC, fige
    python -m scripts.measure_resultats_coupe [--json <f>]  # relit le figé

`--fetch` lit les 8 communiqués par le chemin de l'application
(`pair_reports` puis `_fetch_earnings_document_sync`) et fige le PROFIL ligne
par ligne de chaque texte, jamais le texte. Il sort en 3 sans rien écrire si
l'identité SEC manque ou si un document reste en erreur réseau. La mesure,
elle, ne touche ni réseau ni base et se rejoue au bit près.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs" / "phase0"
INDEX = DOCS / "resultats-index.json"
FROZEN = DOCS / "resultats-coupe-brut.json"
OUT = DOCS / "resultats-coupe.json"

SYMBOL = "EOG"
CIK = 821189
#: Protocole §2 et §4.
PAYLOAD_LIMIT_BYTES = 200 * 1024
ENVELOPE_RESERVE_BYTES = 1_024
PART_BUDGET_BYTES = 192 * 1024
MAX_PARTS = 3
NETWORK_ATTEMPTS = 5
RETRY_PAUSE_S = 30
INDEX_COLUMNS = ("form", "filingDate", "reportDate", "items", "accessionNumber")


def _dumps(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def line_bytes(line: str) -> int:
    """Octets servis d'une ligne DANS une chaîne JSON (sans les guillemets)."""
    return len(_dumps(line)) - 2


def is_table_line(line: str) -> bool:
    """Protocole §2 B : un caractère au moins du bloc des traits de boîte."""
    return any("─" <= ch <= "╿" for ch in line)


def profile(text: str) -> list[list[int]]:
    """Par ligne : [octets servis, vide (0/1), tableau (0/1)]."""
    return [[line_bytes(ln), int(ln.strip() == ""), int(is_table_line(ln))]
            for ln in text.split("\n")]


# -------------------------------------------------------------------- coupe A


def cut_points(prof: list[list[int]], budget: int = PART_BUDGET_BYTES) -> list[dict[str, Any]]:
    """Coupe A sur le profil : les parties comme bornes de lignes [start, end).

    Une partie se termine après le `\\n` de sa dernière ligne (sauf la
    dernière partie). Ses octets servis : 2 guillemets + octets des lignes +
    2 par `\\n` échappé. La coupe est à la dernière ligne VIDE dont la partie
    tient et pèse au moins la moitié du budget, sinon à la dernière fin de
    ligne qui tient. Une ligne qui dépasse seule le budget est une coupe en
    milieu de ligne, comptée (elle ne se produit pas si aucune ligne ne pèse
    autant).
    """
    n = len(prof)
    parts: list[dict[str, Any]] = []
    start = 0
    while start < n:
        size = 2
        last_fit = None
        last_blank = None
        end = start
        while end < n:
            add = prof[end][0] + (2 if end < n - 1 else 0)
            if size + add > budget:
                break
            size += add
            end += 1
            last_fit = (end, size)
            if prof[end - 1][1] and size >= budget // 2:
                last_blank = (end, size)
        if end == n:
            parts.append({"start": start, "end": n, "bytes": size, "cut": "end_of_text"})
            break
        if last_fit is None:
            parts.append({"start": start, "end": start + 1, "bytes": None, "cut": "mid_line"})
            start += 1
            continue
        stop, sz = last_blank or last_fit
        kind = "blank_line" if last_blank else "end_of_line"
        in_table = bool(prof[stop - 1][2] and stop < n and prof[stop][2])
        parts.append({"start": start, "end": stop, "bytes": sz, "cut": kind, "inside_table": in_table})
        start = stop
    return parts


def join_parts(text: str, parts: list[dict[str, Any]]) -> list[str]:
    """Les textes des parties, découpés aux bornes de lignes de `cut_points`."""
    lines = text.split("\n")
    out = []
    for p in parts:
        chunk = "\n".join(lines[p["start"]:p["end"]])
        if p["end"] < len(lines):
            chunk += "\n"
        out.append(chunk)
    return out


# ------------------------------------------------------------------- lecture


class _Limiter:
    def acquire_sync(self) -> None:
        time.sleep(0.15)


def reports(index: dict[str, Any]) -> list[dict[str, Any]]:
    """Protocole §1 : les rapports d'EOG servis par `pair_reports` sur l'index de 13-0."""
    sys.path.insert(0, str(ROOT))
    from app.services import earnings_documents as ed

    rows = index["symbols"][SYMBOL]["rows"]
    return ed.pair_reports({c: [r.get(c, "") for r in rows] for c in INDEX_COLUMNS})["reports"]


def fetch(index: dict[str, Any]) -> tuple[int, dict[str, Any] | None]:
    ident = os.environ.get("EDGAR_IDENTITY") or os.environ.get("SEC_EDGAR_USER_AGENT")
    if not ident:
        sys.stdout.write("identite SEC absente\n")
        return 3, None
    from edgar import set_identity

    set_identity(ident)
    from app.services import earnings_documents as ed
    from app.services.edgar import EARNINGS_NETWORK_ERRORS, _fetch_earnings_document_sync

    records = []
    for i, rep in enumerate(reports(index), start=1):
        for attempt in range(1, NETWORK_ATTEMPTS + 1):
            t0 = time.time()
            try:
                read = _fetch_earnings_document_sync(SYMBOL, rep, "release", CIK, _Limiter())
                break
            except EARNINGS_NETWORK_ERRORS as exc:
                if attempt == NETWORK_ATTEMPTS:
                    sys.stdout.write(f"reseau perdu sur {rep['filing_date']} : {type(exc).__name__}\n")
                    return 3, None
                time.sleep(RETRY_PAUSE_S)
        seconds = round(time.time() - t0, 1)
        text = read.get("text")
        rec: dict[str, Any] = {
            "form": rep["form"], "filing_date": rep["filing_date"],
            "accession_number": rep["accession_number"],
            "release_accession": (rep.get("release") or {}).get("accession_number"),
            "seconds": seconds, "unavailable_reason": read.get("unavailable_reason"),
            "error_class": read.get("error_class"),
        }
        if text is not None:
            # La forme du payload de 13-2b, texte vide, plus `part` et `parts` :
            # ses octets hors texte, pour juger chaque partie sur le payload servi.
            empty = ed.document_payload(rep, "release", source_document=read["source_document"], text="x")
            empty.update(text="", part=1, parts=1)
            prof = profile(text)
            parts = cut_points(prof)
            joined = "".join(join_parts(text, parts))
            rec.update(
                chars=len(text), served_bytes=len(_dumps(text)),
                sha256=hashlib.sha256(text.encode("utf-8")).hexdigest(),
                joined_sha256=hashlib.sha256(joined.encode("utf-8")).hexdigest(),
                part_bytes_checked=[len(_dumps(t)) for t in join_parts(text, parts)],
                meta_bytes=len(_dumps(empty)) - 2,
                head=text[:200], profile=prof,
            )
        records.append(rec)
        sys.stdout.write(f"{i} {rep['form']} {rep['filing_date']} {seconds}s\n")
    from importlib.metadata import version

    return 0, {"edgartools": version("edgartools"), "symbol": SYMBOL, "documents": records}


# -------------------------------------------------------------------- mesure


def measure_one(rec: dict[str, Any]) -> dict[str, Any]:
    prof = rec["profile"]
    total = 2 + sum(p[0] for p in prof) + 2 * (len(prof) - 1)
    table = sum(p[0] for p in prof if p[2])
    prose_lines = [p for p in prof if not p[2]]
    prose = 2 + sum(p[0] for p in prose_lines) + 2 * max(len(prose_lines) - 1, 0)
    parts = cut_points(prof)
    payloads = [rec["meta_bytes"] + p["bytes"] - 2 if p["bytes"] is not None else None for p in parts]
    return {
        "form": rec["form"], "filing_date": rec["filing_date"], "seconds": rec["seconds"],
        "chars": rec["chars"], "served_bytes": rec["served_bytes"],
        "profile_bytes_match": total == rec["served_bytes"],
        "bytes_per_char": round(rec["served_bytes"] / rec["chars"], 3),
        "lines": len(prof), "table_lines": sum(p[2] for p in prof),
        "table_bytes_share": round(table / total, 3),
        "prose_only_bytes": prose,
        "parts": len(parts),
        "part_bytes": [p["bytes"] for p in parts],
        "part_bytes_checked": rec["part_bytes_checked"],
        "part_payload_bytes": payloads,
        "cuts": [p["cut"] for p in parts[:-1]],
        "cuts_inside_table": sum(1 for p in parts[:-1] if p.get("inside_table")),
        "lossless": rec["sha256"] == rec["joined_sha256"],
        "head": rec["head"][:120],
    }


def measure(frozen: dict[str, Any]) -> dict[str, Any]:
    docs = [d for d in frozen["documents"] if d.get("profile") is not None]
    rows = [measure_one(d) for d in docs]
    limit = PAYLOAD_LIMIT_BYTES - ENVELOPE_RESERVE_BYTES
    c1 = len(rows) == 8 and all(r["lossless"] for r in rows)
    c2 = len(rows) == 8 and all(
        b is not None and b <= limit for r in rows for b in r["part_payload_bytes"])
    c3 = len(rows) == 8 and all(r["parts"] <= MAX_PARTS for r in rows)
    cuts = [c for r in rows for c in r["cuts"]]
    return {
        "edgartools": frozen["edgartools"],
        "symbol": frozen["symbol"],
        "read": len(frozen["documents"]),
        "with_text": len(rows),
        "not_read": [{k: d.get(k) for k in ("filing_date", "unavailable_reason", "error_class")}
                     for d in frozen["documents"] if d.get("profile") is None],
        "documents": rows,
        "verdict": {
            "C1_lossless": c1, "C2_under_limit": c2, "C3_max_parts": c3,
            "C4_cuts": {"total": len(cuts), "blank_line": cuts.count("blank_line"),
                        "end_of_line": cuts.count("end_of_line"), "mid_line": cuts.count("mid_line"),
                        "inside_table": sum(r["cuts_inside_table"] for r in rows)},
            "B_prose_only_max_bytes": max((r["prose_only_bytes"] for r in rows), default=None),
            "max_cache_text_bytes": max((r["served_bytes"] for r in rows), default=None),
            "retained": "A" if (c1 and c2 and c3) else None,
        },
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fetch", action="store_true", help="lit la SEC et fige (exige l'identite SEC)")
    ap.add_argument("--json", type=Path, default=OUT)
    args = ap.parse_args(argv)
    if args.fetch:
        index = json.loads(INDEX.read_text(encoding="utf-8"))
        code, frozen = fetch(index)
        if code:
            return code
        FROZEN.write_text(json.dumps(frozen, ensure_ascii=False, separators=(",", ":")) + "\n",
                          encoding="utf-8")
    frozen = json.loads(FROZEN.read_text(encoding="utf-8"))
    result = measure(frozen)
    args.json.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    v = result["verdict"]
    sys.stdout.write(f"C1 {v['C1_lossless']} C2 {v['C2_under_limit']} C3 {v['C3_max_parts']} "
                     f"retenue {v['retained']}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
