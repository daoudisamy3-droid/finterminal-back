"""Phase 0 de R52 — frais et performances publiés des fonds halal US (N-CSR, XBRL `oef`).

Protocole : `docs/phase0/etf-halal-frais.md` (commité avant ce script). Deux temps :

    python -m scripts.measure_etf_halal_frais --fetch   # réseau SEC, fige
    python -m scripts.measure_etf_halal_frais           # relit le figé

`--fetch` exige `SEC_EDGAR_USER_AGENT` et sort en 3 sans rien écrire si la
variable manque, si une réponse n'est pas un 200 ou si un fichier n'a pas la
forme attendue : un refus réseau ne doit jamais se lire « frais absents ».
Sans gel, la sonde sort en 3 elle aussi. Le juge C6 (cours de marché) se lit
au MCP et se fige à part dans `etf-halal-frais-marche.json` ; sans lui, C6
sort `not_judged` pour chaque classe, jamais « passe ».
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
FROZEN = DOCS / "etf-halal-frais-brut.json"
MARKET = DOCS / "etf-halal-frais-marche.json"
OUT = DOCS / "etf-halal-frais.json"

#: Protocole §1 — des ENTRÉES, pas des faits : un symbole non résolu sort tel quel.
FAMILIES = {
    "SP Funds": ["SPUS"],
    "Wahed HLAL": ["HLAL"],
    "Wahed UMMA": ["UMMA"],
    "Amana": ["AMAGX", "AMIGX", "AMANX", "AMINX", "AMDWX", "AMIDX", "AMAPX", "AMIPX"],
}
MF_URL = "https://www.sec.gov/files/company_tickers_mf.json"
#: `type` est un PRÉFIXE : `N-CSR` rend aussi les N-CSRS. Cette page rend des 503 par
#: intermittence — mesuré le 2026-11-24 vers 11:20 UTC, la même requête en 503 puis en 200 —,
#: d'où trois essais espacés avant de sortir en 3.
LIST_URL = ("https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={series}"
            "&type={form}&dateb=&owner=include&count=40&output=atom")
#: `index.json` sort en 404 sur ces dossiers (mesuré le même jour, l'index HTML en 200).
INDEX_URL = "https://www.sec.gov/Archives/edgar/data/{cik}/{adsh}/{accession}-index.htm"
RETRIES_503 = 4
SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik:010d}.json"
#: Un trust de plusieurs dizaines de séries dépose un N-CSR par exercice et par groupe : douze
#: en-têtes lus couvrent au moins deux exercices de la série cherchée.
MAX_TRUST_CANDIDATES = 12
FILE_URL = "https://www.sec.gov/Archives/edgar/data/{cik}/{adsh}/{name}"
ANNUAL = ("N-CSR", "N-CSR/A")
SEMI = ("N-CSRS", "N-CSRS/A")
PROSPECTUS = ("497K",)
#: Protocole §1.5 — l'horizon d'un rendement se lit sur la longueur de sa période.
HORIZONS = {"1y": (355, 375), "5y": (1818, 1834), "10y": (3645, 3660)}
#: Protocole §2.
MAX_AGE_DAYS = 495
MAX_BYTES = 5 * 1024 * 1024
MAX_SECONDS = 15.0
MAX_MARKET_GAP_PT = 1.0

ATOM = "{http://www.w3.org/2005/Atom}"
KEEP_PREFIXES = ("oef", "rr")
#: Le gel ne garde que les concepts que les critères lisent (le rapport d'Amana porte 968
#: `AccmVal` du graphique de 10 000 $ et 240 `PctOfNav` d'allocation : sans objet ici).
KEEP_CONCEPTS = {"oef:ExpenseRatioPct", "oef:ExpensesPaidAmt", "oef:AvgAnnlRtrPct", "oef:ClassName",
                 "oef:FundName", "oef:PerfInceptionDate", "oef:NetAssets",
                 "rr:ExpensesOverAssets", "rr:NetExpensesOverAssets"}


class ShapeError(ValueError):
    """Un fichier SEC n'a pas la forme du protocole : on sort en 3, on ne devine pas."""


# ------------------------------------------------------------------ lecture pure


def resolve_classes(mf: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Protocole §1.1 : symbole -> (cik, série, classe), regroupés par série."""
    fields = mf.get("fields")
    if fields is None or not {"cik", "seriesId", "classId", "symbol"} <= set(fields):
        raise ShapeError("company_tickers_mf.json : champs cik/seriesId/classId/symbol absents")
    i_cik, i_ser, i_cls, i_sym = (fields.index(k) for k in ("cik", "seriesId", "classId", "symbol"))
    by_symbol = {row[i_sym]: (row[i_cik], row[i_ser], row[i_cls]) for row in mf["data"]}
    out: dict[str, dict[str, Any]] = {}
    for family, symbols in FAMILIES.items():
        series: dict[str, dict[str, Any]] = {}
        unresolved = []
        for sym in symbols:
            if sym not in by_symbol:
                unresolved.append(sym)
                continue
            cik, ser, cls = by_symbol[sym]
            series.setdefault(ser, {"cik": int(cik), "classes": {}})["classes"][cls] = sym
        out[family] = {"series": series, "unresolved": unresolved}
    return out


def trust_filings(sub: dict[str, Any]) -> list[dict[str, str]]:
    """Repli du §1.2 : les dépôts récents du trust, du plus récent au plus ancien."""
    recent = sub.get("filings", {}).get("recent")
    if not isinstance(recent, dict) or not {"form", "accessionNumber", "filingDate"} <= set(recent):
        raise ShapeError("submissions : filings.recent sans form/accessionNumber/filingDate")
    rows = [{"form": f, "accession": a, "filing_date": d}
            for f, a, d in zip(recent["form"], recent["accessionNumber"], recent["filingDate"])]
    return sorted(rows, key=lambda r: (r["filing_date"], r["accession"]), reverse=True)


def atom_filings(atom_xml: str, forms: tuple[str, ...]) -> list[dict[str, str]]:
    """Protocole §1.2 : les dépôts de la série d'une des formes."""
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
        if form in forms and adsh and day:
            rows.append({"form": form, "accession": adsh, "filing_date": day, "index_url": get("filing-href"),
                         "listed_by": "series_atom"})
    return rows


def instance_name(index_html: str) -> str | None:
    """Protocole §1.3 : l'instance XBRL extraite par la SEC, lue dans l'index HTML du dépôt."""
    hits = sorted(set(re.findall(r'([A-Za-z0-9_.\-]+_htm\.xml)', index_html)))
    return hits[0] if hits else None


def _prefix(uri: str) -> str | None:
    for p in KEEP_PREFIXES:
        if f"/{p}/" in uri or uri.endswith(f"/{p}"):
            return p
    return None


def parse_instance(xml_bytes: bytes) -> list[dict[str, Any]]:
    """Protocole §1.3-1.4 : les faits `oef` et `rr`, avec période et membres, dédoublonnés."""
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError as exc:
        raise ShapeError(f"instance XBRL illisible : {exc}") from exc
    contexts: dict[str, dict[str, Any]] = {}
    for ctx in root:
        if not ctx.tag.endswith("}context"):
            continue
        start = end = None
        members: dict[str, str] = {}
        for node in ctx.iter():
            local = node.tag.rsplit("}", 1)[-1]
            if local == "startDate":
                start = (node.text or "").strip()
            elif local in ("endDate", "instant"):
                end = (node.text or "").strip()
            elif local == "explicitMember":
                members[node.get("dimension", "")] = (node.text or "").strip()
        contexts[ctx.get("id", "")] = {"start": start, "end": end, "members": members}
    seen: set[tuple[Any, ...]] = set()
    facts = []
    for el in root:
        ref = el.get("contextRef")
        if ref is None or "}" not in el.tag:
            continue
        uri, local = el.tag[1:].split("}", 1)
        prefix = _prefix(uri)
        if prefix is None or ref not in contexts or f"{prefix}:{local}" not in KEEP_CONCEPTS:
            continue
        ctx = contexts[ref]
        value = (el.text or "").strip()
        key = (local, ctx["start"], ctx["end"], tuple(sorted(ctx["members"].items())), value)
        if key in seen:
            continue
        seen.add(key)
        facts.append({"concept": f"{prefix}:{local}", "value": value, "unit": el.get("unitRef"),
                      "start": ctx["start"], "end": ctx["end"], "members": ctx["members"]})
    return facts


# ------------------------------------------------------------------ critères


def _member_is(members: dict[str, str], axis_local: str, class_id: str) -> bool:
    return any(dim.endswith(f":{axis_local}") and val.split(":")[-1] == f"{class_id}Member"
               for dim, val in members.items())


def _has_axis(members: dict[str, str], axis_local: str) -> bool:
    return any(dim.endswith(f":{axis_local}") for dim in members)


def _num(raw: str) -> float | None:
    try:
        return float(raw)
    except ValueError:
        return None


def horizon(start: str | None, end: str | None) -> str:
    """Protocole §1.5 : 1y, 5y, 10y par la longueur de période, sinon `other`."""
    if not start or not end:
        return "other"
    days = (date.fromisoformat(end) - date.fromisoformat(start)).days
    return next((h for h, (lo, hi) in HORIZONS.items() if lo <= days <= hi), "other")


def _class_of(members: dict[str, str]) -> str | None:
    val = next((v for d, v in members.items() if d.endswith(":ClassAxis")), None)
    return None if val is None else val.split(":")[-1].removesuffix("Member")


def _index_of(members: dict[str, str]) -> tuple[str, str] | None:
    for axis, kind in (("BroadBasedIndexAxis", "broad"), ("AdditionalIndexAxis", "additional")):
        val = next((v for d, v in members.items() if d.endswith(f":{axis}")), None)
        if val is not None:
            return kind, val
    return None


def index_by_order(facts: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """Hors protocole (§4) : un rendement d'indice ne porte PAS la classe dans le XBRL — mesuré
    le 2026-11-24 sur les trois trusts, seul l'axe de l'indice est posé. On l'attribue à la
    dernière classe nommée avant lui dans l'ordre du document ; `order_rule` le contrôle."""
    out: dict[str, list[dict[str, Any]]] = {}
    current = None
    for f in facts:
        cls = _class_of(f["members"])
        if cls is not None:
            current = cls
            continue
        idx = _index_of(f["members"])
        if f["concept"] == "oef:AvgAnnlRtrPct" and idx is not None and current is not None:
            out.setdefault(current, []).append({
                "kind": idx[0], "index": idx[1], "horizon": horizon(f["start"], f["end"]),
                "start": f["start"], "end": f["end"], "value": _num(f["value"])})
    return out


def class_block(facts: list[dict[str, Any]], class_id: str) -> dict[str, Any]:
    """C2 et C3 pour une classe : frais, rendements de la classe et des indices larges."""
    mine = [f for f in facts if _member_is(f["members"], "ClassAxis", class_id)]
    # C3 tel qu'écrit : un indice large sur la même période, où qu'il soit dans le rapport.
    broad_periods = {(f["start"], f["end"]) for f in facts if f["concept"] == "oef:AvgAnnlRtrPct"
                     and _has_axis(f["members"], "BroadBasedIndexAxis")}
    ratios = sorted({f["value"] for f in mine if f["concept"] == "oef:ExpenseRatioPct"
                     and not _has_axis(f["members"], "BroadBasedIndexAxis")
                     and not _has_axis(f["members"], "AdditionalIndexAxis")})
    paid = sorted({f["value"] for f in mine if f["concept"] == "oef:ExpensesPaidAmt"})
    status = "ok" if len(ratios) == 1 else ("missing" if not ratios else "ambiguous")
    own = [{"horizon": horizon(f["start"], f["end"]), "start": f["start"], "end": f["end"],
            "value": _num(f["value"]), "sales_load": f["members"].get("oef:SalesLoadAxis")}
           for f in mine if f["concept"] == "oef:AvgAnnlRtrPct" and _index_of(f["members"]) is None]
    one_year = [r for r in own if r["horizon"] == "1y"]
    index = index_by_order(facts).get(class_id, [])
    # Contrôle de la règle d'ordre : chaque indice attribué couvre EXACTEMENT les périodes de la
    # classe (un indice d'une voisine lancée à une autre date se trahit par sa période d'origine).
    own_periods = {(r["start"], r["end"]) for r in own}
    per_index: dict[str, set[tuple[Any, Any]]] = {}
    for i in index:
        per_index.setdefault(i["index"], set()).add((i["start"], i["end"]))
    order_ok = (bool(index) and any(i["kind"] == "broad" for i in index)
                and all(p == own_periods for p in per_index.values()))
    return {
        "class_name": next((f["value"] for f in mine if f["concept"] == "oef:ClassName"), None),
        "fund_name": next((f["value"] for f in mine if f["concept"] == "oef:FundName"), None),
        "expense_ratio": {"status": status, "values": ratios},
        "expenses_paid_per_10k": paid,
        "returns": sorted(own, key=lambda r: (r["horizon"], r["start"] or "")),
        "index_returns_by_order": index,
        "order_rule": "holds" if order_ok else "broken",
        "one_year_with_broad_index": any((r["start"], r["end"]) in broad_periods for r in one_year),
        "one_year": one_year[0] if len(one_year) == 1 else None,
        "one_year_count": len(one_year),
    }


def market_gap(cls: dict[str, Any], market: dict[str, Any] | None) -> dict[str, Any]:
    """C6 : rendement total de marché (clôtures ajustées, MCP) contre le 1 an publié (valeur liquidative)."""
    published = cls.get("one_year")
    if not published or published["value"] is None:
        return {"verdict": "not_judged", "reason": "no_published_one_year"}
    if not market or not market.get("close_start") or market.get("close_end") is None:
        return {"verdict": "not_judged", "reason": (market or {}).get("reason", "no_market_series")}
    if (market["start"], market["end"]) != (published["start"], published["end"]):
        return {"verdict": "not_judged", "reason": "market_period_differs"}
    # Le XBRL `oef` écrit les pourcentages en fraction (0.1234) : on compare en points.
    pub_pt = published["value"] * 100
    market_pt = (market["close_end"] / market["close_start"] - 1) * 100
    gap = round(market_pt - pub_pt, 3) + 0.0  # un écart sous le millième sortait « -0.0 » (AMAGX)
    return {"verdict": "passe" if abs(gap) <= MAX_MARKET_GAP_PT else "tombe",
            "published_pt": round(pub_pt, 3), "market_pt": round(market_pt, 3), "gap_pt": gap}


def measure(frozen: dict[str, Any], market: dict[str, Any], today: date) -> dict[str, Any]:
    fams: dict[str, Any] = {}
    instances = frozen["instances"]

    def facts_of(doc: dict[str, Any] | None) -> list[dict[str, Any]] | None:
        return None if not doc or not doc.get("instance") else instances[doc["accession"]]["facts"]

    # C5 : un rapport de trust couvre plusieurs séries (Amana : quatre) et ne se lit qu'une fois.
    read_once = {s["annual"]["accession"] for rec in frozen["families"].values() for s in rec["series"].values()
                 if (s.get("annual") or {}).get("instance")}
    total_bytes = sum(instances[a]["bytes"] for a in read_once)
    total_s = sum(instances[a]["seconds"] for a in read_once)
    all_classes: list[dict[str, Any]] = []
    for family, rec in frozen["families"].items():
        rows = []
        for ser, s in rec["series"].items():
            annual = s.get("annual")
            row: dict[str, Any] = {"series": ser, "classes": {}}
            facts = facts_of(annual)
            if facts is None:
                row.update({"read": False, "reason": (annual or {}).get("reason", "no_public_ncsr")})
                rows.append(row)
                continue
            ends = sorted({f["end"] for f in facts if f["concept"] == "oef:ExpenseRatioPct" and f["end"]})
            period_end = ends[-1] if ends else None
            age = (today - date.fromisoformat(period_end)).days if period_end else None
            semi = s.get("semiannual") or {}
            semi_facts = facts_of(semi)
            for cls_id, sym in s["classes"].items():
                block = class_block(facts, cls_id)
                semi_block = class_block(semi_facts, cls_id) if semi_facts is not None else None
                block.update({
                    "symbol": sym, "class_id": cls_id,
                    "semiannual_expense_ratio": None if semi_block is None else semi_block["expense_ratio"],
                    "market_check": market_gap(block, market.get(sym)),
                })
                row["classes"][cls_id] = block
                all_classes.append(block)
            prosp = s.get("prospectus") or {}
            row.update({
                "read": True, "form": annual["form"], "filing_date": annual["filing_date"],
                "accession": annual["accession"], "period_end": period_end, "age_days": age,
                "stale": age is None or age > MAX_AGE_DAYS, "bytes": instances[annual["accession"]]["bytes"],
                "seconds": instances[annual["accession"]]["seconds"], "facts_kept": len(facts),
                "semiannual": None if not semi.get("form") else {
                    "form": semi["form"], "filing_date": semi["filing_date"], "read": semi_facts is not None},
                "prospectus": {
                    "form": prosp.get("form"), "filing_date": prosp.get("filing_date"),
                    "xbrl": facts_of(prosp) is not None,
                    "rr_expense_facts": sum(f["concept"] in ("rr:ExpensesOverAssets", "rr:NetExpensesOverAssets")
                                            for f in facts_of(prosp) or []),
                    "reason": prosp.get("reason"),
                },
            })
            rows.append(row)
        fams[family] = {"series": rows, "unresolved": rec["unresolved"], "ok": any(r["read"] for r in rows)}
    n_ok = sum(f["ok"] for f in fams.values())
    read = [r for f in fams.values() for r in f["series"] if r["read"]]
    c2_bad = [c["symbol"] for c in all_classes if c["expense_ratio"]["status"] != "ok"]
    c3_bad = [c["symbol"] for c in all_classes if not c["one_year_with_broad_index"]]
    judged = [c for c in all_classes if c["market_check"]["verdict"] != "not_judged"]
    return {
        "measured_on": today.isoformat(), "families": fams,
        "C1": "passe" if n_ok == len(FAMILIES) else ("partiel" if n_ok >= 3 else "refuse"),
        "C2": "passe" if all_classes and not c2_bad else "refuse", "C2_classes_out": c2_bad,
        "C3": "passe" if all_classes and not c3_bad else "partiel", "C3_classes_out": c3_bad,
        "C4": "passe" if read and not any(r["stale"] for r in read) else "tombe",
        "C5": {"bytes": total_bytes, "seconds": round(total_s, 3),
               "decision": "request_time" if total_bytes <= MAX_BYTES and total_s <= MAX_SECONDS
               else "rebuilt_dataset"},
        "C6": ("not_judged" if not judged else
               "passe" if all(c["market_check"]["verdict"] == "passe" for c in judged) else "refuse"),
        "C6_not_judged": [c["symbol"] for c in all_classes if c["market_check"]["verdict"] == "not_judged"],
        "order_rule_broken": [c["symbol"] for c in all_classes if c["order_rule"] != "holds"],
    }


# ------------------------------------------------------------------ réseau


def fetch(agent: str) -> dict[str, Any]:
    """Lit la SEC ; lève `ShapeError` ou `RuntimeError` au premier refus, sans rien écrire."""
    import httpx

    client = httpx.Client(headers={"User-Agent": agent}, timeout=60, follow_redirects=True)

    def get(url: str) -> tuple[bytes, float]:
        for attempt in range(RETRIES_503):
            time.sleep(0.2 if attempt == 0 else 5.0)  # sous les 10 requêtes par seconde de la SEC
            t0 = time.perf_counter()
            resp = client.get(url)
            if resp.status_code != 503:
                break
        if resp.status_code != 200:
            raise RuntimeError(f"SEC en {resp.status_code} sur {url}")
        return resp.content, time.perf_counter() - t0

    trust_lists: dict[int, list[dict[str, str]]] = {}
    instances: dict[str, dict[str, Any]] = {}

    def series_filings(cik: int, ser: str, prefix: str, forms: tuple[str, ...]) -> list[dict[str, str]]:
        """Les dépôts de la série, par la liste atom, ou à défaut par ceux du trust vérifiés un à un."""
        try:
            atom = get(LIST_URL.format(series=ser, form=prefix))[0].decode("utf-8")
            return atom_filings(atom, forms)
        except RuntimeError:
            pass
        # La liste par série reste en 503 après quatre essais (mesuré le 2026-11-24 vers 11:00 UTC,
        # S000065986) : on parcourt les dépôts du trust, et l'en-tête de chacun dit ses séries.
        if cik not in trust_lists:
            trust_lists[cik] = trust_filings(json.loads(get(SUBMISSIONS_URL.format(cik=cik))[0]))
        out = []
        for f in [f for f in trust_lists[cik] if f["form"] in forms][:MAX_TRUST_CANDIDATES]:
            url = INDEX_URL.format(cik=cik, adsh=f["accession"].replace("-", ""), accession=f["accession"])
            headers = get(url.replace("-index.htm", "-index-headers.html"))[0].decode("utf-8", "replace")
            if ser in headers:
                out.append({**f, "index_url": url, "listed_by": "trust_submissions"})
        return out

    def read(cik: int, rows: list[dict[str, str]], forms: tuple[str, ...]) -> dict[str, Any] | None:
        mine = [r for r in rows if r["form"] in forms]
        if not mine:
            return None
        filing = max(mine, key=lambda r: (r["filing_date"], r["accession"]))
        # Le dossier vit sous le CIK du DÉPOSANT, pas forcément celui de `company_tickers_mf`
        # (mesuré le 2026-11-24 : 404 sous 1742912 pour un N-CSR de SPUS) : on suit `filing-href`.
        index_url = filing["index_url"] or INDEX_URL.format(
            cik=cik, adsh=filing["accession"].replace("-", ""), accession=filing["accession"])
        try:
            index, _ = get(index_url)
        except RuntimeError:
            # `-index.htm` sort en 404 sur certains dépôts dont `-index-headers.html` sort en 200
            # (mesuré le 2026-11-24 sur 0001999371-26-017240, deux fois) : même liste de fichiers.
            index, _ = get(index_url.replace("-index.htm", "-index-headers.html"))
        name = instance_name(index.decode("utf-8", "replace"))
        if name is None:
            return {**filing, "reason": "no_xbrl_instance"}
        if filing["accession"] not in instances:
            body, secs = get(index_url.rsplit("/", 1)[0] + "/" + name)
            instances[filing["accession"]] = {"bytes": len(body), "seconds": round(secs, 3),
                                              "facts": parse_instance(body)}
        return {**filing, "instance": name}

    mf, _ = get(MF_URL)
    families = resolve_classes(json.loads(mf))
    for rec in families.values():
        for ser, s in rec["series"].items():
            reports = series_filings(s["cik"], ser, "N-CSR", ANNUAL + SEMI)
            s["annual"] = read(s["cik"], reports, ANNUAL) or {"reason": "no_public_ncsr"}
            s["semiannual"] = read(s["cik"], reports, SEMI)
            # C7 n'a pas de seuil : un refus SEC s'y nomme (`sec_unavailable`), il ne se lit jamais
            # « prospectus sans XBRL » et n'interrompt pas la lecture des rapports.
            try:
                prosp = series_filings(s["cik"], ser, "497K", PROSPECTUS)
                s["prospectus"] = read(s["cik"], prosp, PROSPECTUS) or {"reason": "no_public_497k"}
            except RuntimeError as exc:
                s["prospectus"] = {"reason": "sec_unavailable", "detail": str(exc)}
    return {"read_at": date.today().isoformat(), "families": families, "instances": instances}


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
    market = json.loads(MARKET.read_text(encoding="utf-8"))["classes"] if MARKET.exists() else {}
    result = measure(frozen, market, date.fromisoformat(frozen["read_at"]))
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(f"C1 {result['C1']} C2 {result['C2']} C3 {result['C3']} C4 {result['C4']} "
                     f"C5 {result['C5']['decision']} C6 {result['C6']}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
