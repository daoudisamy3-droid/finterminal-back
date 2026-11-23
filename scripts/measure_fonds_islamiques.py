"""Phase 0 de R14 — la présence d'un titre dans les fonds islamiques US (N-PORT).

Protocole : `docs/phase0/fonds-islamiques.md` (commité avant ce script). Deux temps :

    python -m scripts.measure_fonds_islamiques --fetch   # réseau SEC, fige
    python -m scripts.measure_fonds_islamiques           # relit le figé

`--fetch` exige `SEC_EDGAR_USER_AGENT` et sort en 3 sans rien écrire si la
variable manque, si une réponse n'est pas un 200 ou si un fichier n'a pas la
forme attendue : un refus réseau ne doit jamais se lire « non détenu ».
Sans gel, la sonde sort en 3 elle aussi.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import xml.etree.ElementTree as ET
from datetime import date
from pathlib import Path
from typing import Any

DOCS = Path(__file__).resolve().parents[1] / "docs" / "phase0"
FROZEN = DOCS / "fonds-islamiques-brut.json"
OUT = DOCS / "fonds-islamiques.json"

#: Protocole §1 — des ENTRÉES, pas des faits : un symbole non résolu sort tel quel.
FAMILIES = {
    "SP Funds": ["SPUS"],
    "Wahed HLAL": ["HLAL"],
    "Wahed UMMA": ["UMMA"],
    "Amana": ["AMAGX", "AMIGX", "AMANX", "AMINX", "AMDWX", "AMIDX", "AMAPX", "AMIPX"],
}
#: Protocole §1 — les huit ISIN servis par `portfolio_summary` le 2026-11-16.
PANEL = {
    "RIO": "US7672041008", "AIXA": "DE000A0WMPJ6", "EOG": "US26875P1012", "TMDX": "US89377M1099",
    "TTAN": "US81764X1037", "CRWD": "US22788C1053", "NVO": "US6701002056", "VOXR": "CA92919F1036",
}
MF_URL = "https://www.sec.gov/files/company_tickers_mf.json"
LIST_URL = ("https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={series}"
            "&type=NPORT-P&dateb=&owner=include&count=40&output=atom")
DOC_URL = "https://www.sec.gov/Archives/edgar/data/{cik}/{adsh}/primary_doc.xml"
FORMS = ("NPORT-P", "NPORT-P/A")
#: Protocole §2.
KEY_SHARE = 0.95
MAX_AGE_DAYS = 150
MAX_BYTES = 2 * 1024 * 1024
MAX_SECONDS = 10.0

ATOM = "{http://www.w3.org/2005/Atom}"
ISIN_RE = re.compile(r"^[A-Z0-9]{12}$")
CUSIP_RE = re.compile(r"^[A-Z0-9]{9}$")


class ShapeError(ValueError):
    """Un fichier SEC n'a pas la forme du protocole : on sort en 3, on ne devine pas."""


# ------------------------------------------------------------------ lecture pure


def resolve_series(mf: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Protocole §1.1 : symbole -> (cik, seriesId), classes regroupées par série."""
    fields = mf.get("fields")
    if fields is None or not {"cik", "seriesId", "symbol"} <= set(fields):
        raise ShapeError("company_tickers_mf.json : champs cik/seriesId/symbol absents")
    i_cik, i_ser, i_sym = fields.index("cik"), fields.index("seriesId"), fields.index("symbol")
    by_symbol = {row[i_sym]: (row[i_cik], row[i_ser]) for row in mf["data"]}
    out: dict[str, dict[str, Any]] = {}
    for family, symbols in FAMILIES.items():
        series: dict[str, dict[str, Any]] = {}
        unresolved = []
        for sym in symbols:
            if sym not in by_symbol:
                unresolved.append(sym)
                continue
            cik, ser = by_symbol[sym]
            series.setdefault(ser, {"cik": int(cik), "symbols": []})["symbols"].append(sym)
        out[family] = {"series": series, "unresolved": unresolved}
    return out


def latest_filing(atom_xml: str) -> dict[str, str] | None:
    """Protocole §1.2 : le NPORT-P ou NPORT-P/A le plus récent par date de dépôt."""
    try:
        root = ET.fromstring(atom_xml)
    except ET.ParseError as exc:
        raise ShapeError(f"liste des depots illisible : {exc}") from exc
    rows = []
    for entry in root.iter(f"{ATOM}entry"):
        content = entry.find(f"{ATOM}content")
        if content is None:
            continue
        get = lambda tag: (content.findtext(f"{ATOM}{tag}") or "").strip()  # noqa: E731
        form, adsh, day = get("filing-type"), get("accession-number"), get("filing-date")
        if form in FORMS and adsh and day:
            rows.append({"form": form, "accession": adsh, "filing_date": day})
    return max(rows, key=lambda r: (r["filing_date"], r["accession"])) if rows else None


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _child(node: ET.Element, name: str) -> ET.Element | None:
    return next((c for c in node if _local(c.tag) == name), None)


def _text(node: ET.Element | None, name: str) -> str | None:
    c = None if node is None else _child(node, name)
    return None if c is None or c.text is None else c.text.strip()


def _num(raw: str | None) -> float | None:
    try:
        return None if raw in (None, "", "N/A") else float(raw)
    except ValueError:
        return None


def parse_nport(xml_bytes: bytes) -> dict[str, Any]:
    """Protocole §1.3 : en-tête et positions, lus par nom local (l'espace de noms varie)."""
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError as exc:
        raise ShapeError(f"primary_doc.xml illisible : {exc}") from exc
    gen = next((n for n in root.iter() if _local(n.tag) == "genInfo"), None)
    fund = next((n for n in root.iter() if _local(n.tag) == "fundInfo"), None)
    secs = next((n for n in root.iter() if _local(n.tag) == "invstOrSecs"), None)
    if gen is None:
        raise ShapeError("primary_doc.xml sans genInfo")
    positions = []
    for sec in [] if secs is None else [c for c in secs if _local(c.tag) == "invstOrSec"]:
        ids = _child(sec, "identifiers")
        isin = ticker = None
        if ids is not None:
            for c in ids:
                if _local(c.tag) == "isin":
                    isin = c.get("value")
                elif _local(c.tag) == "ticker":
                    ticker = c.get("value")
        positions.append({
            "name": _text(sec, "name"), "title": _text(sec, "title"), "cusip": _text(sec, "cusip"),
            "isin": isin, "ticker": ticker, "balance": _num(_text(sec, "balance")),
            "units": _text(sec, "units"), "cur": _text(sec, "curCd"), "val_usd": _num(_text(sec, "valUSD")),
            "pct_val": _num(_text(sec, "pctVal")), "asset_cat": _text(sec, "assetCat"),
        })
    return {
        "series_id": _text(gen, "seriesId"), "rep_pd_end": _text(gen, "repPdEnd"),
        "rep_pd_date": _text(gen, "repPdDate"), "net_assets": _num(_text(fund, "netAssets")),
        "positions": positions,
    }


# ------------------------------------------------------------------ critères


def key_shares(positions: list[dict[str, Any]]) -> dict[str, Any]:
    """C3 : part des actions (`EC`) portant un ISIN, puis un ISIN ou un CUSIP."""
    eq = [p for p in positions if p["asset_cat"] == "EC"]
    if not eq:
        return {"equities": 0, "isin_share": None, "isin_or_cusip_share": None, "key": None}
    isin = sum(bool(p["isin"] and ISIN_RE.match(p["isin"])) for p in eq)
    either = sum(bool((p["isin"] and ISIN_RE.match(p["isin"])) or (p["cusip"] and CUSIP_RE.match(p["cusip"])))
                 for p in eq)
    s1, s2 = isin / len(eq), either / len(eq)
    key = "isin" if s1 >= KEY_SHARE else ("isin_then_cusip" if s2 >= KEY_SHARE else None)
    return {"equities": len(eq), "isin_share": s1, "isin_or_cusip_share": s2, "key": key}


def match_panel(positions: list[dict[str, Any]], key: str | None) -> dict[str, Any]:
    """§3 : présence par ISIN (puis CUSIP si C3 l'a ouvert). Jamais par le nom."""
    out: dict[str, Any] = {}
    if not any(p["asset_cat"] == "EC" for p in positions):
        return {sym: {"held": None, "reason": "no_equities"} for sym in PANEL}
    for sym, isin in PANEL.items():
        if key is None:
            out[sym] = {"held": None, "reason": "no_identifier_key"}
            continue
        hit = next((p for p in positions if p["isin"] == isin), None)
        via = "isin"
        if hit is None and key == "isin_then_cusip" and isin[:2] in ("US", "CA"):
            hit = next((p for p in positions if p["cusip"] == isin[2:11]), None)
            via = "cusip"
        out[sym] = ({"held": True, "via": via, "pct_val": hit["pct_val"], "val_usd": hit["val_usd"],
                     "balance": hit["balance"]} if hit else {"held": False})
    return out


def measure(frozen: dict[str, Any], today: date) -> dict[str, Any]:
    fams: dict[str, Any] = {}
    c2_ok, total_bytes, total_s = True, 0, 0.0
    for family, rec in frozen["families"].items():
        rows = []
        for ser, s in rec["series"].items():
            doc = s.get("document")
            if doc is None:
                rows.append({"series": ser, "symbols": s["symbols"], "read": False, "reason": s.get("reason")})
                continue
            parsed = doc["parsed"]
            same = parsed["series_id"] == ser
            c2_ok &= same
            total_bytes += doc["bytes"]
            total_s += doc["seconds"]
            # L'âge se lit sur `repPdDate`, la date du rapport : `repPdEnd` est la fin d'EXERCICE
            # du fonds — mesuré le 2026-11-23, HLAL au 2026-08-31 porte `repPdEnd` 2027-05-31 (-189 j).
            end = date.fromisoformat(parsed["rep_pd_date"]) if parsed.get("rep_pd_date") else None
            age = (today - end).days if end else None
            lag = (date.fromisoformat(s["filing"]["filing_date"]) - end).days if end else None
            keys = key_shares(parsed["positions"])
            rows.append({
                "series": ser, "symbols": s["symbols"], "read": True, "same_series": same,
                "form": s["filing"]["form"], "filing_date": s["filing"]["filing_date"],
                "rep_pd_date": parsed.get("rep_pd_date"), "fiscal_year_end": parsed["rep_pd_end"], "age_days": age, "filing_lag_days": lag,
                "stale": age is None or age > MAX_AGE_DAYS, "positions": len(parsed["positions"]),
                "keys": keys, "bytes": doc["bytes"], "seconds": doc["seconds"],
                "panel": match_panel(parsed["positions"], keys["key"]) if same else None,
            })
        read = [r for r in rows if r["read"]]
        fams[family] = {"series": rows, "unresolved": rec["unresolved"], "ok": bool(read)}
    n_ok = sum(f["ok"] for f in fams.values())
    all_rows = [r for f in fams.values() for r in f["series"] if r["read"]]
    # C3 se juge série par série (protocole §2) ; une série sans action (sukuk seuls) n'a rien à rapprocher.
    eq_rows = [r for r in all_rows if r["keys"]["equities"]]
    return {
        "measured_on": today.isoformat(), "families": fams,
        "C1": "passe" if n_ok == len(FAMILIES) else ("partiel" if n_ok >= 3 else "refuse"),
        "C2": "passe" if c2_ok and all_rows else "refuse",
        "C3": "passe" if eq_rows and all(r["keys"]["key"] for r in eq_rows) else "refuse",
        "C3_out_of_scope": [r["series"] for r in all_rows if not r["keys"]["equities"]],
        "C4": "passe" if all_rows and not any(r["stale"] for r in all_rows) else "tombe",
        "C5": {"bytes": total_bytes, "seconds": round(total_s, 3),
               "decision": "request_time" if total_bytes <= MAX_BYTES and total_s <= MAX_SECONDS
               else "rebuilt_dataset"},
    }


# ------------------------------------------------------------------ réseau


def fetch(agent: str) -> dict[str, Any]:
    """Lit la SEC ; lève `ShapeError` ou `RuntimeError` au premier refus, sans rien écrire."""
    import httpx

    client = httpx.Client(headers={"User-Agent": agent}, timeout=60, follow_redirects=True)

    def get(url: str) -> tuple[bytes, float]:
        time.sleep(0.2)  # 10 requêtes par seconde au plus côté SEC
        t0 = time.perf_counter()
        resp = client.get(url)
        if resp.status_code != 200:
            raise RuntimeError(f"SEC en {resp.status_code} sur {url}")
        return resp.content, time.perf_counter() - t0

    mf, _ = get(MF_URL)
    families = resolve_series(json.loads(mf))
    for rec in families.values():
        for ser, s in rec["series"].items():
            atom, _ = get(LIST_URL.format(series=ser))
            filing = latest_filing(atom.decode("utf-8"))
            if filing is None:
                s["reason"] = "no_public_nport"
                continue
            body, secs = get(DOC_URL.format(cik=s["cik"], adsh=filing["accession"].replace("-", "")))
            s["filing"] = filing
            s["document"] = {"bytes": len(body), "seconds": round(secs, 3), "parsed": parse_nport(body)}
    return {"read_at": date.today().isoformat(), "families": families}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fetch", action="store_true", help="lit la SEC et fige (exige SEC_EDGAR_USER_AGENT)")
    args = ap.parse_args(argv)
    if args.fetch:
        from dotenv import load_dotenv

        load_dotenv()
        agent = os.environ.get("SEC_EDGAR_USER_AGENT")
        if not agent:
            sys.stdout.write("SEC_EDGAR_USER_AGENT absent : la SEC refuse un client sans contact\n")
            return 3
        try:
            frozen = fetch(agent)
        except Exception as exc:  # noqa: BLE001 — tout refus sort en 3, nommé, rien n'est écrit
            sys.stdout.write(f"lecture SEC interrompue ({type(exc).__name__}: {exc}) : rien n'est ecrit\n")
            return 3
        FROZEN.write_text(json.dumps(frozen, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    if not FROZEN.exists():
        sys.stdout.write("aucun gel : lancer --fetch sur le poste qui porte SEC_EDGAR_USER_AGENT\n")
        return 3
    frozen = json.loads(FROZEN.read_text(encoding="utf-8"))
    result = measure(frozen, date.fromisoformat(frozen["read_at"]))
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(f"C1 {result['C1']} C2 {result['C2']} C3 {result['C3']} C4 {result['C4']} "
                     f"C5 {result['C5']['decision']}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
