"""Phase 0 du lot 13-1 — le texte du communiqué et du MD&A.

Protocole : `docs/phase0/resultats-texte.md` (commité avant toute lecture d'un
document). Deux temps :

    python -m scripts.measure_resultats_texte --fetch     # réseau SEC, fige
    python -m scripts.measure_resultats_texte [--json <f>]  # relit le figé

`--fetch` exige `SEC_EDGAR_USER_AGENT` (politique SEC) et sort en 3 sans rien
écrire si la variable manque, si le premier document ne se lit pas, ou si un
document reste en erreur réseau après cinq essais : un refus réseau ne doit
jamais se lire « aucun communiqué ». La mesure, elle, ne
touche ni réseau ni base et se rejoue au bit près sur le fichier figé.
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time
from pathlib import Path
from typing import Any

DOCS = Path(__file__).resolve().parents[1] / "docs" / "phase0"
INDEX = DOCS / "resultats-index.json"
FROZEN = DOCS / "resultats-texte-brut.json"
OUT = DOCS / "resultats-texte.json"

#: Protocole §1 — CIK lus par le MCP (`ticker_filing_alerts`) le 2026-11-15.
CIKS = {
    "EOG": 821189, "TMDX": 1756262, "TTAN": 1638826, "RS": 861884,
    "MPWR": 1280452, "KEX": 56047, "ARDX": 1437402,
}
PANEL = tuple(CIKS)
PERIODIC = ("10-Q", "10-K")
#: Protocole §2 — pièces écartées de la liste, comptées à part.
SKIPPED_PREFIXES = ("EX-101", "GRAPHIC", "XML", "JSON", "ZIP", "JS", "CSS")
RELEASE_HEAD = 300
ITEM_HEAD = 600
MDNA_HEAD, MDNA_TAIL = 300, 200
#: Protocole §3 T4 — `app.mcp_server.PAYLOAD_LIMIT_BYTES`, recopié pour ne pas
#: charger l'application (et son `.env`) en relecture ; un test les compare.
PAYLOAD_LIMIT_BYTES = 200 * 1024
#: Protocole §3 T5 et §4.
MDNA_MIN_CHARS = 2000
K1_MIN_SHARE = 0.90
K3_MIN_SHARE = 0.95
K4_MIN_SHARE = 0.90
#: Une panne du POSTE n'est pas une réponse de la SEC. Mesuré le 2026-11-22 à
#: 22:10 UTC : contrôle passé, puis DNS perdu — 119 `ConnectError` et un
#: `ReadTimeout` figés comme 120 documents illisibles. Un document en erreur
#: réseau est relu ; s'il le reste, rien n'est figé (code 3). Au relancement
#: de 22:25 UTC, le DNS est retombé au 8e document puis revenu en moins d'une
#: minute : 3 essais à 10 s ne suffisaient pas, 5 à 30 s couvrent 2 minutes.
NETWORK_ERRORS = (
    "ConnectError", "ConnectTimeout", "ReadTimeout", "WriteTimeout", "PoolTimeout",
    "ReadError", "WriteError", "RemoteProtocolError", "NetworkError", "TimeoutException",
    "ConnectionError", "TimeoutError", "OSError", "gaierror",
)
NETWORK_ATTEMPTS = 5
RETRY_PAUSE_S = 30


def served_bytes(text: str) -> int:
    """Octets du texte au format servi : JSON compact, UTF-8 (protocole §2)."""
    return len(json.dumps(text, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def _items(row: dict[str, Any]) -> list[str]:
    return [s.strip() for s in (row.get("items") or "").split(",") if s.strip()]


def documents(index: dict[str, Any]) -> list[dict[str, Any]]:
    """Les 66 + 56 documents du protocole §1, lus dans l'index figé de 13-0."""
    out = []
    for s in PANEL:
        for r in index["symbols"][s]["rows"]:
            is_202 = r["form"].split("/")[0] == "8-K" and "2.02" in _items(r)
            if is_202 or r["form"] in PERIODIC:
                out.append({"symbol": s, **r})
    return out


# ------------------------------------------------------------------ lecture


def _text_record(text: str | None, head: int, tail: int = 0) -> dict[str, Any] | None:
    if text is None:
        return None
    rec: dict[str, Any] = {"chars": len(text), "bytes": served_bytes(text), "head": text[:head]}
    if tail:
        rec["tail"] = text[-tail:]
    return rec


def _error(exc: BaseException) -> str:
    return f"{type(exc).__name__}: {exc}"[:500]


_INDEX_FIELDS = ("symbol", "form", "filingDate", "reportDate", "items", "accessionNumber")


def network_errors(rec: dict[str, Any]) -> list[str]:
    """Les erreurs RÉSEAU d'un record, où que `read_one` les ait nommées."""
    slots = [rec.get("error"), (rec.get("item_202") or {}).get("error")]
    slots += [r.get("error") for r in rec.get("release_exhibits") or []]
    return [e for e in slots if e and e.split(":", 1)[0] in NETWORK_ERRORS]


def read_one(doc: dict[str, Any]) -> dict[str, Any]:
    """Lit un document sur la SEC (protocole §2). Toute exception est nommée."""
    from edgar import Filing

    filing = Filing(cik=CIKS[doc["symbol"]], company=doc["symbol"], form=doc["form"],
                    filing_date=doc["filingDate"], accession_no=doc["accessionNumber"])
    rec: dict[str, Any] = {k: doc[k] for k in _INDEX_FIELDS}
    if doc["form"] in PERIODIC:
        try:
            obj = filing.obj()
            text = obj["Part I, Item 2"] if doc["form"] == "10-Q" else obj.management_discussion
            rec["mdna"] = _text_record(text, MDNA_HEAD, MDNA_TAIL)
        except Exception as exc:  # noqa: BLE001 — nommée dans le figé, jamais avalée
            rec["error"] = _error(exc)
        return rec
    atts, skipped = [], 0
    for a in filing.attachments:
        dt = a.document_type or ""
        if dt.startswith(SKIPPED_PREFIXES):
            skipped += 1
            continue
        atts.append({"document_type": dt, "document": a.document, "description": a.description})
    rec["attachments"] = atts
    rec["attachments_skipped"] = skipped
    obj = filing.obj()
    releases = []
    pr = obj.press_releases
    for i in range(len(pr) if pr is not None else 0):
        r = pr[i]
        try:
            rel = _text_record(r.text(), RELEASE_HEAD) or {"chars": None}
        except Exception as exc:  # noqa: BLE001
            rel = {"error": _error(exc)}
        rel.update(document_type=r.attachment.document_type, document=r.document)
        releases.append(rel)
    rec["release_exhibits"] = releases
    try:
        rec["item_202"] = _text_record(obj["Item 2.02"], ITEM_HEAD)
    except Exception as exc:  # noqa: BLE001
        rec["item_202"] = {"error": _error(exc)}
    return rec


def fetch(index: dict[str, Any], agent: str) -> tuple[int, dict[str, Any] | None]:
    from edgar import set_identity

    set_identity(agent)
    from edgar import Filing

    docs = documents(index)
    # Contrôle : l'index de pièces du premier document doit se lire. `read_one`
    # nomme ses erreurs sans lever ; sans ce contrôle, un refus de la SEC se
    # figerait en 122 documents « en erreur » au lieu d'un refus franc.
    d0 = docs[0]
    try:
        list(Filing(cik=CIKS[d0["symbol"]], company=d0["symbol"], form=d0["form"],
                    filing_date=d0["filingDate"], accession_no=d0["accessionNumber"]).attachments)
    except Exception as exc:  # noqa: BLE001
        sys.stdout.write(f"controle SEC en echec : {_error(exc)}\n")
        return 3, None
    records = []
    for i, d in enumerate(docs, start=1):
        for attempt in range(1, NETWORK_ATTEMPTS + 1):
            try:
                rec = read_one(d)
            except Exception as exc:  # noqa: BLE001
                rec = {k: d.get(k) for k in _INDEX_FIELDS} | {"error": _error(exc)}
            if not network_errors(rec):
                break
            if attempt < NETWORK_ATTEMPTS:
                time.sleep(RETRY_PAUSE_S)
        else:
            sys.stdout.write(f"reseau perdu sur {d['symbol']} {d['form']} {d['filingDate']} "
                             f"apres {NETWORK_ATTEMPTS} essais : {network_errors(rec)[0]}\n")
            return 3, None
        records.append(rec)
        sys.stdout.write(f"{i}/{len(docs)} {d['symbol']} {d['form']} {d['filingDate']}\n")
    from importlib.metadata import version

    return 0, {"edgartools": version("edgartools"), "documents": records}


# ------------------------------------------------------------------- mesure


def _stats(values: list[int]) -> dict[str, Any] | None:
    if not values:
        return None
    return {"n": len(values), "median": statistics.median(values), "max": max(values),
            "under_limit": sum(v <= PAYLOAD_LIMIT_BYTES for v in values),
            "under_limit_share": round(sum(v <= PAYLOAD_LIMIT_BYTES for v in values) / len(values), 4)}


def _release_bytes(rec: dict[str, Any]) -> int | None:
    sizes = [r["bytes"] for r in rec.get("release_exhibits") or [] if r.get("bytes") is not None]
    return max(sizes) if sizes else None


def _pair(report: dict[str, Any], releases: list[dict[str, Any]],
          with_exhibit: bool) -> dict[str, Any] | None:
    lo, hi = report["reportDate"], report["filingDate"]
    cands = [k for k in releases if lo and lo <= k["filingDate"] <= hi
             and (not with_exhibit or _release_bytes(k) is not None)]
    return max(cands, key=lambda k: k["filingDate"]) if cands else None


def mdna_status(rec: dict[str, Any]) -> str:
    if "error" in rec:
        return "error"
    if rec.get("mdna") is None:
        return "none"
    return "extracted" if rec["mdna"]["chars"] >= MDNA_MIN_CHARS else "short"


def measure_symbol(recs: list[dict[str, Any]]) -> dict[str, Any]:
    eightk = [r for r in recs if r["form"] not in PERIODIC]
    reports = sorted((r for r in recs if r["form"] in PERIODIC), key=lambda r: r["filingDate"])
    cross = {"9.01_with_release": 0, "9.01_without_release": 0,
             "no_9.01_with_release": 0, "no_9.01_without_release": 0, "error": 0}
    without = []
    for k in eightk:
        if "error" in k:
            cross["error"] += 1
            continue
        has = _release_bytes(k) is not None
        key = ("9.01" if "9.01" in _items(k) else "no_9.01") + ("_with_release" if has else "_without_release")
        cross[key] += 1
        if not has:
            item = k.get("item_202") or {}
            without.append({"filingDate": k["filingDate"], "items": k["items"],
                            "item_202_chars": item.get("chars"), "item_202_head": item.get("head"),
                            "attachments": [a["document_type"] for a in k.get("attachments", [])]})
    pairs, changed, release_sizes = [], 0, []
    for rep in reports:
        old = _pair(rep, eightk, with_exhibit=False)
        new = _pair(rep, eightk, with_exhibit=True)
        if (old or {}).get("accessionNumber") != (new or {}).get("accessionNumber"):
            changed += 1
        if new is not None:
            release_sizes.append(_release_bytes(new))
        pairs.append({"form": rep["form"], "filingDate": rep["filingDate"],
                      "release_13_0": old["filingDate"] if old else None,
                      "release_13_1": new["filingDate"] if new else None,
                      "mdna": mdna_status(rep)})
    status = [p["mdna"] for p in pairs]
    mdna_sizes = [r["mdna"]["bytes"] for r in reports if mdna_status(r) == "extracted"]
    return {
        "eight_k_202": len(eightk),
        "exhibit_cross": cross,
        "without_release": without,
        "reports": len(reports),
        "paired_with_release": sum(p["release_13_1"] is not None for p in pairs),
        "paired_share": round(sum(p["release_13_1"] is not None for p in pairs) / len(pairs), 4) if pairs else None,
        "pairing_changed": changed,
        "pairs": pairs,
        "release_bytes": _stats(release_sizes),
        "release_bytes_values": release_sizes,
        "mdna_status": {s: status.count(s) for s in ("extracted", "short", "none", "error")},
        "mdna_extracted_share": round(status.count("extracted") / len(status), 4) if status else None,
        "mdna_bytes": _stats(mdna_sizes),
        "mdna_bytes_values": mdna_sizes,
    }


def measure(frozen: dict[str, Any]) -> dict[str, Any]:
    by = {s: [r for r in frozen["documents"] if r["symbol"] == s] for s in PANEL}
    per = {s: measure_symbol(by[s]) for s in PANEL}
    rel_stats = _stats([b for s in PANEL for b in per[s]["release_bytes_values"]])
    mdna_stats = _stats([b for s in PANEL for b in per[s]["mdna_bytes_values"]])
    tmdx = [r for r in by["TMDX"] if r["form"] not in PERIODIC
            and "2026-02-20" <= r["filingDate"] <= "2026-02-27"]
    return {
        "edgartools": frozen.get("edgartools"),
        "symbols": per,
        "tmdx_2026_02": [{"filingDate": r["filingDate"], "items": r["items"],
                          "release_exhibits": r.get("release_exhibits"),
                          "item_202": r.get("item_202"), "error": r.get("error")} for r in tmdx],
        "panel": {"release_bytes": rel_stats, "mdna_bytes": mdna_stats,
                  "pairing_changed": sum(per[s]["pairing_changed"] for s in PANEL)},
        "verdict": {
            "K1_failing": [s for s in PANEL if (per[s]["paired_share"] or 0) < K1_MIN_SHARE],
            "K2_rule_with_exhibit": sum(per[s]["pairing_changed"] for s in PANEL) >= 1,
            "K3_release_whole": bool(rel_stats) and rel_stats["under_limit_share"] >= K3_MIN_SHARE,
            "K3_mdna_whole": bool(mdna_stats) and mdna_stats["under_limit_share"] >= K3_MIN_SHARE,
            "K4_failing": [s for s in PANEL if (per[s]["mdna_extracted_share"] or 0) < K4_MIN_SHARE],
        },
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fetch", action="store_true", help="lit la SEC et fige (exige SEC_EDGAR_USER_AGENT)")
    ap.add_argument("--json", type=Path, default=OUT)
    args = ap.parse_args(argv)
    if args.fetch:
        from dotenv import load_dotenv

        load_dotenv()
        agent = os.environ.get("SEC_EDGAR_USER_AGENT")
        if not agent:
            sys.stdout.write("SEC_EDGAR_USER_AGENT absent : la SEC refuse un client sans contact\n")
            return 3
        code, frozen = fetch(json.loads(INDEX.read_text(encoding="utf-8")), agent)
        if code:
            return code
        FROZEN.write_text(json.dumps(frozen, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        errors = sum("error" in r for r in frozen["documents"])
        sys.stdout.write(f"fige : {len(frozen['documents'])} documents, {errors} en erreur\n")
    if not FROZEN.exists():
        sys.stdout.write("aucun fichier fige : lancer d'abord --fetch\n")
        return 3
    result = measure(json.loads(FROZEN.read_text(encoding="utf-8")))
    args.json.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    v = result["verdict"]
    sys.stdout.write(
        f"K1 {v['K1_failing']} | K2 {v['K2_rule_with_exhibit']} | K3 communique "
        f"{v['K3_release_whole']} mdna {v['K3_mdna_whole']} | K4 {v['K4_failing']}\n"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
