"""Phase 0 de R18 — la guidance et la réconciliation non-GAAP du communiqué.

Protocole : `docs/phase0/resultats-guidance.md` (commité avant toute lecture
d'un document). Deux temps :

    python -m scripts.measure_resultats_guidance --fetch     # réseau SEC, fige
    python -m scripts.measure_resultats_guidance [--json <f>]  # relit le figé

`--fetch` lit `SEC_EDGAR_USER_AGENT` dans l'environnement (jamais `.env`,
jamais imprimée) et sort en 3 sans rien écrire si elle manque, si le premier
document ne se lit pas, ou si un document reste en erreur réseau après cinq
essais : un refus réseau ne doit jamais se lire « aucune guidance ». La
mesure, elle, ne touche ni réseau ni base et se rejoue au bit près.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import statistics
import sys
import time
from pathlib import Path
from typing import Any

from scripts.measure_resultats_texte import (
    CIKS, NETWORK_ATTEMPTS, NETWORK_ERRORS, PANEL, PAYLOAD_LIMIT_BYTES, RETRY_PAUSE_S,
)

DOCS = Path(__file__).resolve().parents[1] / "docs" / "phase0"
SOURCE = DOCS / "resultats-texte-brut.json"
FROZEN = DOCS / "resultats-guidance-brut.json"
OUT = DOCS / "resultats-guidance.json"

#: Protocole §2.
HEADER_MAX, LABEL_MAX, LABELS_KEPT = 80, 120, 6
GUIDANCE_LINE_MAX, RECON_LINE_MAX, LINES_KEPT, AFTER_CHARS = 120, 200, 12, 400
SENTENCE_MAX, SENTENCES_KEPT, SENTENCE_HEAD = 600, 8, 300
GUIDANCE_WORD = re.compile(r"\b(?:outlook|guidance|forecast)\b", re.I)
FORWARD_WORD = re.compile(
    r"\b(?:expect|expects|expected|anticipates?|projects?|guidance|outlook|forecasts?)\b", re.I)
QUANTITY = re.compile(r"\$\s?\d|\d[\d,.]*\s?(?:%|percent\b|million\b|billion\b)", re.I)
BOILERPLATE = ("forward-looking", "safe harbor", "private securities")
RECON_WORD = ("non-gaap", "adjusted")
#: Protocole §3 — la confirmation d'une table, lue sur le figé seul.
CONFIRM_GUIDANCE = re.compile(r"outlook|guidance|forecast|expect|estimate", re.I)
CONFIRM_RECON = re.compile(r"non-gaap|adjusted|reconcil", re.I)
YEAR = re.compile(r"\b(20\d\d)\b")
GUIDANCE_TYPES = ("guidance",)
RECON_TYPES = ("gaap_reconciliation", "eps_reconciliation")
#: Protocole §4.
KG_TEXT_MIN_SHARE = 0.5
K_SOURCE_MIN_SHARE = 0.90
KP_MIN_SHARE = 0.95
KT_MIN_SHARE = 0.95

_DASHES = dict.fromkeys(map(ord, "‐‑‒–—―−"), "-")
_DASHES[0xA0] = " "


def normalize(text: str) -> str:
    """Tirets Unicode ramenés à `-`, espaces insécables à l'espace (§2)."""
    return text.translate(_DASHES)


def served_bytes(obj: Any) -> int:
    return len(json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def _cell(v: Any) -> Any:
    if isinstance(v, bool) or v is None:
        return v
    if isinstance(v, (int, float)):
        return None if isinstance(v, float) and math.isnan(v) else v
    try:
        import numpy as np

        if isinstance(v, np.generic):
            return _cell(v.item())
    except ImportError:  # pragma: no cover
        pass
    return str(v)


# ------------------------------------------------------------- relevés texte


def text_markers(raw: str) -> dict[str, Any]:
    """Les trois relevés du §2, indépendants des classes d'`edgartools`."""
    text = normalize(raw)
    low = text.lower()
    guidance, recon = [], []
    pos = 0
    for line in text.splitlines(keepends=True):
        start, pos = pos, pos + len(line)
        s = line.strip()
        if not s:
            continue
        sl = s.lower()
        if len(s) <= GUIDANCE_LINE_MAX and GUIDANCE_WORD.search(s) and "forward-looking" not in sl:
            if len(guidance) < LINES_KEPT:
                guidance.append({"line": s, "after": text[pos:pos + AFTER_CHARS]})
        if len(s) <= RECON_LINE_MAX and "reconcil" in sl and any(w in sl for w in RECON_WORD):
            if len(recon) < LINES_KEPT:
                recon.append(s)
    sentences = []
    n_sent = 0
    for sent in re.split(r"(?<=[.;])\s+", text):
        s = " ".join(sent.split())
        if not s or len(s) > SENTENCE_MAX:
            continue
        sl = s.lower()
        if any(b in sl for b in BOILERPLATE):
            continue
        if FORWARD_WORD.search(s) and QUANTITY.search(s):
            n_sent += 1
            if len(sentences) < SENTENCES_KEPT:
                sentences.append(s[:SENTENCE_HEAD])
    return {"guidance_headings": guidance, "forward_sentences_n": n_sent,
            "forward_sentences": sentences, "reconciliation_headings": recon,
            "non_gaap_mentions": low.count("non-gaap")}


def table_record(t: Any) -> dict[str, Any]:
    df = t.dataframe
    values = [[_cell(v) for v in row] for row in df.itertuples(index=False, name=None)]
    cells = [v for row in values for v in row]
    numeric = sum(isinstance(v, (int, float)) and not isinstance(v, bool) for v in cells)
    split = {"index": [str(i) for i in df.index], "columns": [str(c) for c in df.columns],
             "data": values}
    return {
        "raw_index": t.raw_index,
        "statement_type": t.statement_type.value,
        "title": (t.title or None) and normalize(t.title)[:LABEL_MAX],
        "shape": list(df.shape),
        "columns": [normalize(str(c))[:HEADER_MAX] for c in df.columns],
        "labels": [normalize(str(i))[:LABEL_MAX] for i in list(df.index)[:LABELS_KEPT]],
        "numeric_share": round(numeric / len(cells), 4) if cells else None,
        "bytes": served_bytes(split),
    }


# ------------------------------------------------------------------ lecture


def _error(exc: BaseException) -> str:
    return f"{type(exc).__name__}: {exc}"[:500]


def panel(source: dict[str, Any]) -> list[dict[str, Any]]:
    """Les 57 8-K 2.02 à pièce de communiqué du figé de 13-1 (§1)."""
    return [r for r in source["documents"]
            if r["form"].split("/")[0] == "8-K"
            and any(x.get("bytes") is not None for x in r.get("release_exhibits") or [])]


def _filing(doc: dict[str, Any]) -> Any:
    from edgar import Filing

    return Filing(cik=CIKS[doc["symbol"]], company=doc["symbol"], form=doc["form"],
                  filing_date=doc["filingDate"], accession_no=doc["accessionNumber"])


def network_errors(rec: dict[str, Any]) -> list[str]:
    slots = [rec.get("error")] + [e.get("error") for e in rec.get("exhibits") or []]
    return [e for e in slots if e and e.split(":", 1)[0] in NETWORK_ERRORS]


def read_one(doc: dict[str, Any]) -> dict[str, Any]:
    """Lit un communiqué sur la SEC (§2). Toute exception est nommée."""
    from edgar.earnings import EarningsRelease, find_earnings_exhibits

    rec: dict[str, Any] = {k: doc[k] for k in ("symbol", "form", "filingDate", "accessionNumber")}
    filing = _filing(doc)
    try:
        chosen = EarningsRelease.from_filing(filing)
        rec["chosen"] = chosen.attachment.document if chosen is not None else None
    except Exception as exc:  # noqa: BLE001 — nommée dans le figé, jamais avalée
        rec["chosen_error"] = _error(exc)
    # §2 bis — le chercheur d'edgartools ne lit jamais le TYPE de la pièce :
    # 20 communiqués sur 57 sans pièce à la première lecture (RS 8/8, EOG 6/8,
    # MPWR 6/8). On y ajoute les pièces HTML de type `EX-99*`, marquées.
    found = find_earnings_exhibits(filing.attachments)
    names = {a.document for a in found}
    extra = [a for a in filing.attachments
             if (a.document_type or "").upper().startswith("EX-99") and a.is_html()
             and a.document not in names]
    exhibits = []
    for att in list(found) + extra:
        ex: dict[str, Any] = {"document": att.document, "document_type": att.document_type,
                              "description": att.description,
                              "edgartools_finder": att.document in names}
        try:
            er = EarningsRelease(att)
            if er.document is None:
                ex["error"] = "NoDocument: contenu de la piece illisible"
            else:
                ex["tables"] = [table_record(t) for t in er.tables]
                ex.update(text_markers(er.document.text()))
        except Exception as exc:  # noqa: BLE001
            ex["error"] = _error(exc)
        exhibits.append(ex)
    rec["exhibits"] = exhibits
    return rec


def fetch(source: dict[str, Any], agent: str) -> tuple[int, dict[str, Any] | None]:
    from edgar import set_identity

    set_identity(agent)
    docs = panel(source)
    try:
        list(_filing(docs[0]).attachments)
    except Exception as exc:  # noqa: BLE001
        sys.stdout.write(f"controle SEC en echec : {_error(exc)}\n")
        return 3, None
    records = []
    for i, d in enumerate(docs, start=1):
        for attempt in range(1, NETWORK_ATTEMPTS + 1):
            try:
                rec = read_one(d)
            except Exception as exc:  # noqa: BLE001
                rec = {k: d.get(k) for k in ("symbol", "form", "filingDate", "accessionNumber")}
                rec["error"] = _error(exc)
            if not network_errors(rec):
                break
            if attempt < NETWORK_ATTEMPTS:
                time.sleep(RETRY_PAUSE_S)
        else:
            sys.stdout.write(f"reseau perdu sur {d['symbol']} {d['filingDate']} "
                             f"apres {NETWORK_ATTEMPTS} essais : {network_errors(rec)[0]}\n")
            return 3, None
        records.append(rec)
        sys.stdout.write(f"{i}/{len(docs)} {d['symbol']} {d['filingDate']}\n")
    from importlib.metadata import version

    return 0, {"edgartools": version("edgartools"), "documents": records}


# ------------------------------------------------------------------- mesure


def _table_text(t: dict[str, Any]) -> str:
    return " ".join([t.get("title") or ""] + t["columns"] + t["labels"])


def confirmed(t: dict[str, Any], filing_year: int) -> bool:
    """Règle de confirmation du §3, sur le figé seul."""
    txt = _table_text(t)
    if t["statement_type"] in GUIDANCE_TYPES:
        later = any(int(y) > filing_year for y in YEAR.findall(txt))
        return bool(CONFIRM_GUIDANCE.search(txt)) or later
    if t["statement_type"] in RECON_TYPES:
        return bool(CONFIRM_RECON.search(txt.lower()))
    return False


def _exhibits(rec: dict[str, Any]) -> list[dict[str, Any]]:
    return [e for e in rec.get("exhibits") or [] if "error" not in e]


def release_view(rec: dict[str, Any]) -> dict[str, Any]:
    year = int(rec["filingDate"][:4])
    exs = _exhibits(rec)
    g_text = [e["document"] for e in exs if e["guidance_headings"] or e["forward_sentences_n"]]
    g_head = [e["document"] for e in exs if e["guidance_headings"]]
    r_text = [e["document"] for e in exs if e["reconciliation_headings"]]
    g_tab, r_tab, g_conf, r_conf, conf_tables = [], [], [], [], []
    for e in exs:
        for t in e["tables"]:
            ok = confirmed(t, year)
            if t["statement_type"] in GUIDANCE_TYPES:
                g_tab.append((e["document"], t, ok))
            elif t["statement_type"] in RECON_TYPES:
                r_tab.append((e["document"], t, ok))
            else:
                continue
            if ok:
                conf_tables.append(t)
                (g_conf if t["statement_type"] in GUIDANCE_TYPES else r_conf).append(e["document"])
    return {
        "filingDate": rec["filingDate"], "chosen": rec.get("chosen"),
        "errors": [e["error"] for e in rec.get("exhibits") or [] if "error" in e]
        + ([rec["error"]] if "error" in rec else []),
        "guidance_text": bool(g_text), "guidance_heading": bool(g_head),
        "guidance_table": bool(g_conf), "guidance_tables_any": len(g_tab),
        "recon_text": bool(r_text), "recon_table": bool(r_conf), "recon_tables_any": len(r_tab),
        "guidance_elsewhere": bool(set(g_text) | set(g_conf))
        and rec.get("chosen") not in (set(g_text) | set(g_conf)),
        "unconfirmed": [{"document": d, "statement_type": t["statement_type"], "title": t["title"],
                         "labels": t["labels"], "columns": t["columns"]}
                        for d, t, ok in g_tab + r_tab if not ok],
        "confirmed_numeric": [t["numeric_share"] for t in conf_tables if t["numeric_share"] is not None],
        "confirmed_bytes": sum(t["bytes"] for t in conf_tables) if conf_tables else None,
        "tables_classified": {"guidance": len(g_tab), "guidance_confirmed": sum(ok for *_, ok in g_tab),
                              "recon": len(r_tab), "recon_confirmed": sum(ok for *_, ok in r_tab)},
    }


def _cross(views: list[dict[str, Any]], text_key: str, tab_key: str) -> dict[str, int]:
    out = {"both": 0, "text_only": 0, "table_only": 0, "neither": 0}
    for v in views:
        k = ("both" if v[tab_key] else "text_only") if v[text_key] else ("table_only" if v[tab_key] else "neither")
        out[k] += 1
    return out


def _share(n: int, d: int) -> float | None:
    return round(n / d, 4) if d else None


def _disagreement(rec: dict[str, Any], v: dict[str, Any], which: str) -> dict[str, Any]:
    exs = _exhibits(rec)
    if which == "guidance":
        return {"filingDate": v["filingDate"], "text": v["guidance_text"], "table": v["guidance_table"],
                "headings": [h["line"] for e in exs for h in e["guidance_headings"]][:6],
                "sentences": [s for e in exs for s in e["forward_sentences"]][:4]}
    return {"filingDate": v["filingDate"], "text": v["recon_text"], "table": v["recon_table"],
            "headings": [h for e in exs for h in e["reconciliation_headings"]][:6],
            "non_gaap_mentions": sum(e["non_gaap_mentions"] for e in exs)}


def measure_symbol(recs: list[dict[str, Any]]) -> dict[str, Any]:
    recs = sorted(recs, key=lambda r: r["filingDate"])
    views = [release_view(r) for r in recs]
    n = len(views)
    g_text = [v for v in views if v["guidance_text"]]
    r_text = [v for v in views if v["recon_text"]]
    g_text_share = _share(len(g_text), n)
    g_table_share = _share(sum(v["guidance_table"] for v in g_text), len(g_text))
    g_head_share = _share(sum(v["guidance_heading"] for v in g_text), len(g_text))
    r_table_share = _share(sum(v["recon_table"] for v in r_text), len(r_text))
    if not g_text_share or g_text_share < KG_TEXT_MIN_SHARE:
        kg = "null_no_guidance_in_release"
    elif g_table_share is not None and g_table_share >= K_SOURCE_MIN_SHARE:
        kg = "edgartools_table"
    elif g_head_share is not None and g_head_share >= K_SOURCE_MIN_SHARE:
        kg = "text_section"
    else:
        kg = "null_not_located"
    if not r_text:
        kn = "null_no_reconciliation_in_release"
    elif r_table_share is not None and r_table_share >= K_SOURCE_MIN_SHARE:
        kn = "edgartools_table"
    else:
        kn = "null_not_located"
    numeric = [x for v in views for x in v["confirmed_numeric"]]
    sizes = [v["confirmed_bytes"] for v in views if v["confirmed_bytes"] is not None]
    by_date = {r["filingDate"]: r for r in recs}
    return {
        "releases": n,
        "errors": sum(bool(v["errors"]) for v in views),
        # M0 (§2 bis) : la règle d'edgartools ne trouve pas la pièce
        "chosen_none": [r["filingDate"] for r in recs if r.get("chosen") is None and r.get("exhibits")],
        "exhibits_missed_by_finder": sum(not e.get("edgartools_finder", True)
                                         for r in recs for e in r.get("exhibits") or []),
        "guidance_cross": _cross(views, "guidance_text", "guidance_table"),
        "guidance_text_share": g_text_share,
        "guidance_table_share_of_text": g_table_share,
        "guidance_heading_share_of_text": g_head_share,
        "guidance_elsewhere": [v["filingDate"] for v in views if v["guidance_elsewhere"]],
        "recon_cross": _cross(views, "recon_text", "recon_table"),
        "recon_table_share_of_text": r_table_share,
        "tables_classified": {k: sum(v["tables_classified"][k] for v in views)
                              for k in ("guidance", "guidance_confirmed", "recon", "recon_confirmed")},
        "unconfirmed": [dict(u, filingDate=v["filingDate"]) for v in views for u in v["unconfirmed"]],
        "confirmed_numeric_median": statistics.median(numeric) if numeric else None,
        "confirmed_bytes": sizes,
        "KG": kg, "KN": kn,
        "disagreements": {
            "guidance": [_disagreement(by_date[v["filingDate"]], v, "guidance") for v in views
                         if v["guidance_text"] != v["guidance_table"]],
            "reconciliation": [_disagreement(by_date[v["filingDate"]], v, "recon") for v in views
                               if v["recon_text"] != v["recon_table"]],
        },
    }


def measure(frozen: dict[str, Any]) -> dict[str, Any]:
    per = {s: measure_symbol([r for r in frozen["documents"] if r["symbol"] == s]) for s in PANEL}
    tc = {k: sum(per[s]["tables_classified"][k] for s in PANEL)
          for k in ("guidance", "guidance_confirmed", "recon", "recon_confirmed")}
    sizes = [b for s in PANEL for b in per[s]["confirmed_bytes"]]
    under = sum(b <= PAYLOAD_LIMIT_BYTES for b in sizes)
    return {
        "edgartools": frozen.get("edgartools"),
        "symbols": per,
        "panel": {
            "releases": sum(per[s]["releases"] for s in PANEL),
            "chosen_none": sum(len(per[s]["chosen_none"]) for s in PANEL),
            "tables_classified": tc,
            "confirmed_bytes": {"n": len(sizes), "median": statistics.median(sizes) if sizes else None,
                                "max": max(sizes) if sizes else None, "under_limit": under,
                                "under_limit_share": _share(under, len(sizes))},
        },
        "verdict": {
            "KG": {s: per[s]["KG"] for s in PANEL},
            "KN": {s: per[s]["KN"] for s in PANEL},
            "KP_guidance_filter": _share(tc["guidance_confirmed"], tc["guidance"]) is not None
            and tc["guidance_confirmed"] / tc["guidance"] < KP_MIN_SHARE,
            "KP_recon_filter": _share(tc["recon_confirmed"], tc["recon"]) is not None
            and tc["recon_confirmed"] / tc["recon"] < KP_MIN_SHARE,
            "KT_whole": bool(sizes) and under / len(sizes) >= KT_MIN_SHARE,
        },
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fetch", action="store_true", help="lit la SEC et fige (exige SEC_EDGAR_USER_AGENT)")
    ap.add_argument("--json", type=Path, default=OUT)
    args = ap.parse_args(argv)
    if args.fetch:
        agent = os.environ.get("SEC_EDGAR_USER_AGENT")
        if not agent:
            sys.stdout.write("SEC_EDGAR_USER_AGENT absent : la SEC refuse un client sans contact\n")
            return 3
        code, frozen = fetch(json.loads(SOURCE.read_text(encoding="utf-8")), agent)
        if code:
            return code
        FROZEN.write_text(json.dumps(frozen, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        errors = sum(bool(network_errors(r)) or "error" in r for r in frozen["documents"])
        sys.stdout.write(f"fige : {len(frozen['documents'])} communiques, {errors} en erreur\n")
    if not FROZEN.exists():
        sys.stdout.write("aucun fichier fige : lancer d'abord --fetch\n")
        return 3
    result = measure(json.loads(FROZEN.read_text(encoding="utf-8")))
    args.json.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    v = result["verdict"]
    sys.stdout.write(f"KG {v['KG']}\nKN {v['KN']}\nKP guidance {v['KP_guidance_filter']} "
                     f"recon {v['KP_recon_filter']} | KT {v['KT_whole']}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
