"""Frais et rendements publiés des fonds halal US, lus sur leur rapport annuel N-CSR (R52-1).

Des chiffres **publiés et constatés**, à la date du rapport : ce que la classe
a coûté sur l'exercice clos (en % de l'actif et en dollars pour 10 000 $
placés) et ce qu'elle a rendu, à côté de l'indice large que la règle des
rapports simplifiés (en vigueur le 2024-07-24) impose. **Jamais un
classement** : deux fonds à frais différents n'ont ni le même univers ni le
même filtre charia, et ce bloc ne dit pas lequel est « meilleur ». Les
rendements passés sont des rendements passés.

Tranché par la Phase 0 (`docs/phase0/etf-halal-frais.md`, R52-0, lu le
2026-11-24) :

- symbole -> (trust, série, classe) par `company_tickers_mf.json` ; Amana a
  deux classes par série, à frais différents : c'est la CLASSE qui se sert ;
- le dernier `N-CSR` / `N-CSR/A` de la série, son instance XBRL (`oef`) ; C2 :
  le frais d'une classe est le seul `ExpenseRatioPct` sous son propre membre
  de `oef:ClassAxis` — un trust dépose pour plusieurs séries ;
- C5 : trois instances, 2,5 Mo -> **lecture à la requête**, et c'est le
  résultat RÉDUIT qui se cache un jour (le document ne change qu'à l'exercice) ;
- l'indice ne porte PAS la classe dans le XBRL : il est rattaché à la dernière
  classe nommée avant lui dans l'ordre du document, et ce rattachement n'est
  servi que si chaque indice couvre EXACTEMENT les périodes de la classe
  (11 classes sur 11) ; sinon `null` + `index_not_attributable` ;
- seul l'indice LARGE se sert : un `0` exact d'indice additionnel est une
  absence (Amana Participation, 5 et 10 ans), et la règle n'impose que le large ;
- C7 : aucun prospectus (497K) n'est balisé -> le ratio CONTRACTUEL n'est pas
  servi, seulement le constaté ;
- pas d'actif net balisé (`oef:NetAssets` absent des trois trusts) : non servi.
"""

from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from datetime import date
from typing import Any

from app.cache import Cache
from app.config import CACHE_TTL

FAMILY = "halal_etf_costs"
SOURCE = "sec_ncsr"
MEANING = "published_costs_and_past_returns_at_the_report_date_not_a_ranking"

#: Protocole §1 de la Phase 0 — des ENTRÉES : un symbole que la SEC ne résout
#: pas sort dans `unresolved_symbols`, il n'est jamais remplacé de mémoire.
FAMILIES: dict[str, tuple[str, ...]] = {
    "SP Funds": ("SPUS",),
    "Wahed": ("HLAL", "UMMA"),
    "Amana": ("AMAGX", "AMIGX", "AMANX", "AMINX", "AMDWX", "AMIDX", "AMAPX", "AMIPX"),
}
MF_URL = "https://www.sec.gov/files/company_tickers_mf.json"
#: L'index JSON du TRUST, jamais la liste Atom `cgi-bin/browse-edgar` de la
#: série : D26 (R14-1) l'a vue dépasser les 15 s du client en production, et
#: remesurée le 2026-11-24 depuis le poste elle a encore mis 23,3 s une fois
#: sur 21 (HLAL).
SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik:010d}.json"
#: L'en-tête d'un dépôt dit ses séries ET nomme ses fichiers (instance, base
#: d'étiquettes) en ~10 Ko. `-index.htm` sort en 404 sur des dépôts dont
#: celui-ci sort en 200 (R52-0, 0001999371-26-017240).
HEADERS_URL = "https://www.sec.gov/Archives/edgar/data/{cik}/{adsh}/{accession}-index-headers.html"
FILE_URL = "https://www.sec.gov/Archives/edgar/data/{cik}/{adsh}/{name}"
FILING_URL = "https://www.sec.gov/Archives/edgar/data/{cik}/{adsh}/"
FORMS = ("N-CSR", "N-CSR/A")
#: C4 : un exercice plus les 130 jours de rédaction et de dépôt. Un rapport
#: plus vieux se sert, marqué `stale` ; il ne borne pas la recherche.
MAX_AGE_DAYS = 495
#: Tidal Trust I (SPUS) dépose ~24 N-CSR par an pour ses autres séries : le
#: rapport de SPUS du 2026-02-09 était au rang 19 le 2026-11-24. 40 en-têtes
#: couvrent un exercice et demi.
MAX_HEADERS_PER_TRUST = 40
#: Protocole §1.5 — l'horizon d'un rendement se lit sur la longueur de sa période.
HORIZONS = {"1y": (355, 375), "5y": (1818, 1834), "10y": (3645, 3660)}
#: Version de la FORME du résultat réduit mis en cache.
CACHE_VERSION = "v1"

REASON_NO_PUBLIC_NCSR = "no_public_ncsr"
REASON_NO_XBRL = "no_xbrl_instance"
REASON_DOCUMENT_UNREADABLE = "document_unreadable"
REASON_CLASS_NOT_IN_REPORT = "class_not_in_report"
REASON_EXPENSE_AMBIGUOUS = "expense_ratio_ambiguous"
REASON_INDEX_NOT_ATTRIBUTABLE = "index_not_attributable"
REASON_NO_LABEL = "no_label_in_filing"

_INSTANCE_RE = re.compile(r"([A-Za-z0-9_.\-]+_htm\.xml)")
_LABEL_RE = re.compile(r"([A-Za-z0-9_.\-]+_lab\.xml)")
_KEEP = {"ExpenseRatioPct", "ExpensesPaidAmt", "AvgAnnlRtrPct", "ClassName", "FundName"}
_XLINK = "{http://www.w3.org/1999/xlink}"


class ShapeError(ValueError):
    """Un fichier SEC n'a pas la forme attendue : la série tombe, on ne devine pas."""


# ------------------------------------------------------------------ lecture pure


def resolve_classes(mf: Any) -> tuple[list[dict[str, Any]], list[str]]:
    """`company_tickers_mf.json` -> (classes dans l'ordre des familles, symboles non résolus)."""
    fields = mf.get("fields") if isinstance(mf, dict) else None
    if not fields or not {"cik", "seriesId", "classId", "symbol"} <= set(fields):
        raise ShapeError("company_tickers_mf.json : champs cik/seriesId/classId/symbol absents")
    i_cik, i_ser, i_cls, i_sym = (fields.index(k) for k in ("cik", "seriesId", "classId", "symbol"))
    by_symbol = {row[i_sym]: row for row in mf.get("data") or []}
    classes: list[dict[str, Any]] = []
    unresolved: list[str] = []
    for family, symbols in FAMILIES.items():
        for sym in symbols:
            row = by_symbol.get(sym)
            if row is None:
                unresolved.append(sym)
                continue
            classes.append({"family": family, "symbol": sym, "cik": int(row[i_cik]),
                            "series_id": row[i_ser], "class_id": row[i_cls]})
    return classes, unresolved


def ncsr_filings(submissions: Any) -> list[dict[str, str]]:
    """Les `N-CSR` / `N-CSR/A` de l'index `submissions` d'un trust, le plus récent d'abord.

    Les `N-CSRS` (semestriels) n'entrent pas : ils ne portent pas les
    rendements, que la règle n'impose qu'au rapport annuel.
    """
    recent = submissions.get("filings", {}).get("recent") if isinstance(submissions, dict) else None
    cols = [recent.get(k) if isinstance(recent, dict) else None
            for k in ("form", "accessionNumber", "filingDate")]
    if not all(isinstance(c, list) for c in cols) or len({len(c) for c in cols}) != 1:
        raise ShapeError("index submissions sans colonnes form / accessionNumber / filingDate")
    rows = [{"form": f, "accession_number": a, "filing_date": d}
            for f, a, d in zip(*cols) if f in FORMS and a and d]
    return sorted(rows, key=lambda r: (r["filing_date"], r["accession_number"]), reverse=True)


def read_headers(text: str, wanted: set[str]) -> dict[str, Any]:
    """L'en-tête d'un dépôt : les séries voulues qu'il porte, son instance et sa base d'étiquettes."""
    instances = sorted(set(_INSTANCE_RE.findall(text)))
    labels = sorted(set(_LABEL_RE.findall(text)))
    return {"series": {s for s in wanted if s in text},
            "instance": instances[0] if instances else None,
            "labels": labels[0] if labels else None}


def parse_instance(xml_bytes: bytes) -> list[dict[str, Any]]:
    """Les faits `oef` utiles, DANS L'ORDRE DU DOCUMENT, avec période et membres, dédoublonnés.

    L'ordre porte le rattachement des indices (cf. `attach_indexes`). Le
    dédoublonnage sur (concept, période, membres, valeur) vient de R35-0 : un
    fait peut paraître deux fois.
    """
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
                axis = node.get("dimension", "").split(":")[-1]
                members[axis] = (node.text or "").strip()
        contexts[ctx.get("id", "")] = {"start": start, "end": end, "members": members}
    seen: set[tuple[Any, ...]] = set()
    facts = []
    for el in root:
        ref = el.get("contextRef")
        if ref is None or "}" not in el.tag:
            continue
        uri, local = el.tag[1:].split("}", 1)
        if "/oef/" not in uri or local not in _KEEP or ref not in contexts:
            continue
        ctx = contexts[ref]
        value = (el.text or "").strip()
        key = (local, ctx["start"], ctx["end"], tuple(sorted(ctx["members"].items())), value)
        if key in seen:
            continue
        seen.add(key)
        facts.append({"concept": local, "value": value, "start": ctx["start"], "end": ctx["end"],
                      "members": ctx["members"]})
    return facts


def parse_labels(xml_bytes: bytes) -> dict[str, str]:
    """Base d'étiquettes (`*_lab.xml`) -> {identifiant d'élément : libellé}.

    Wahed nomme ses indices `bench20260715115487_7915Member` : le nom lisible
    n'est que là (R52-0 §4.2). Le libellé COURT (`terseLabel`) passe avant le
    standard, qui chez Wahed porte sa cuisine interne (« Broad Based
    Index:23C000213140-S&P 500 TR_ » contre « S&P 500 TR [Member] », lus le
    2026-11-24) ; le suffixe « [Member] » de la convention XBRL est retiré.
    """
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError as exc:
        raise ShapeError(f"base d'étiquettes illisible : {exc}") from exc
    locs: dict[str, str] = {}
    texts: dict[str, list[tuple[str, str]]] = {}
    arcs: list[tuple[str, str]] = []
    for node in root.iter():
        local = node.tag.rsplit("}", 1)[-1]
        if local == "loc":
            locs[node.get(f"{_XLINK}label", "")] = node.get(f"{_XLINK}href", "").split("#")[-1]
        elif local == "label":
            texts.setdefault(node.get(f"{_XLINK}label", ""), []).append(
                (node.get(f"{_XLINK}role", ""), (node.text or "").strip()))
        elif local == "labelArc":
            arcs.append((node.get(f"{_XLINK}from", ""), node.get(f"{_XLINK}to", "")))
    out: dict[str, str] = {}
    for frm, to in arcs:
        element = locs.get(frm)
        by_role = {role.rsplit("/", 1)[-1]: t for role, t in texts.get(to, []) if t}
        text = by_role.get("terseLabel") or by_role.get("label")
        if element and text:
            out.setdefault(element, text.removesuffix("[Member]").strip())
    return out


def _horizon(start: str | None, end: str | None) -> str:
    if not start or not end:
        return "other"
    days = (date.fromisoformat(end) - date.fromisoformat(start)).days
    return next((h for h, (lo, hi) in HORIZONS.items() if lo <= days <= hi), "other")


def _pct(raw: str) -> float | None:
    """Le XBRL `oef` écrit les pourcentages en fraction (0.0065) : servis EN POUR CENT (0.65)."""
    try:
        return round(float(raw) * 100, 4) + 0.0
    except ValueError:
        return None


def _class_of(members: dict[str, str]) -> str | None:
    val = members.get("ClassAxis")
    return None if val is None else val.split(":")[-1].removesuffix("Member")


def _index_of(members: dict[str, str]) -> tuple[str, str] | None:
    for axis, kind in (("BroadBasedIndexAxis", "broad"), ("AdditionalIndexAxis", "additional")):
        if axis in members:
            return kind, members[axis]
    return None


def _sales_load(members: dict[str, str]) -> str | None:
    val = members.get("SalesLoadAxis")
    if val is None:
        return None
    return "without" if "WithoutSalesLoad" in val else "with" if "WithSalesLoad" in val else val


def attach_indexes(facts: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """Rendements d'indice rattachés à la dernière classe nommée avant eux (R52-0 §4.1).

    Mesuré le 2026-11-24 sur les trois trusts : un rendement d'indice ne porte
    que l'axe de l'indice, ni la classe ni l'entité. `class_reduction` contrôle
    le rattachement par les périodes avant de le servir.
    """
    out: dict[str, list[dict[str, Any]]] = {}
    current = None
    for f in facts:
        cls = _class_of(f["members"])
        if cls is not None:
            current = cls
            continue
        idx = _index_of(f["members"])
        if f["concept"] == "AvgAnnlRtrPct" and idx is not None and current is not None:
            out.setdefault(current, []).append({"kind": idx[0], "member": idx[1], "start": f["start"],
                                                "end": f["end"], "value": f["value"]})
    return out


def class_reduction(facts: list[dict[str, Any]], class_id: str, labels: dict[str, str] | None,
                    attached: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    """Le bloc d'une classe : frais, rendements, indice large. Pur."""
    mine = [f for f in facts if _class_of(f["members"]) == class_id and _index_of(f["members"]) is None]
    if not mine:
        return {"unavailable_reason": REASON_CLASS_NOT_IN_REPORT}
    ratios = [f for f in mine if f["concept"] == "ExpenseRatioPct"]
    distinct = {f["value"] for f in ratios}
    ratio = ratios[0] if len(distinct) == 1 else None
    paid = {f["value"] for f in mine if f["concept"] == "ExpensesPaidAmt"}
    own = [{"horizon": _horizon(f["start"], f["end"]), "start": f["start"], "end": f["end"],
            "return_pct": _pct(f["value"]), "sales_load": _sales_load(f["members"])}
           for f in mine if f["concept"] == "AvgAnnlRtrPct"]
    own.sort(key=lambda r: (r["start"] or "", r["sales_load"] or ""), reverse=True)
    # Contrôle du rattachement : chaque indice attribué couvre EXACTEMENT les périodes de la
    # classe — un indice d'une voisine lancée à une autre date se trahit par sa période.
    index = attached.get(class_id, [])
    own_periods = {(r["start"], r["end"]) for r in own}
    per_index: dict[str, set[tuple[Any, Any]]] = {}
    for i in index:
        per_index.setdefault(i["member"], set()).add((i["start"], i["end"]))
    holds = (any(i["kind"] == "broad" for i in index)
             and all(p == own_periods for p in per_index.values()))
    broad: list[dict[str, Any]] = []
    if holds:
        for member in dict.fromkeys(i["member"] for i in index if i["kind"] == "broad"):
            element = member.replace(":", "_", 1)
            broad.append({
                "member": member,
                "label": None if labels is None else labels.get(element),
                "returns": [{"horizon": _horizon(i["start"], i["end"]), "start": i["start"], "end": i["end"],
                             "return_pct": _pct(i["value"])}
                            for i in index if i["member"] == member],
            })
    return {
        "fund_name": next((f["value"] for f in mine if f["concept"] == "FundName"), None),
        "class_name": next((f["value"] for f in mine if f["concept"] == "ClassName"), None),
        "period_start": ratio["start"] if ratio else None,
        "period_end": ratio["end"] if ratio else max((f["end"] for f in ratios if f["end"]), default=None),
        "expense_ratio_pct": _pct(ratio["value"]) if ratio else None,
        "expense_ratio_unavailable_reason": None if ratio else (
            REASON_EXPENSE_AMBIGUOUS if distinct else REASON_CLASS_NOT_IN_REPORT),
        "expenses_paid_per_10k_usd": float(next(iter(paid))) if len(paid) == 1 else None,
        "returns": own,
        "broad_indexes": broad,
        "index_unavailable_reason": None if holds else REASON_INDEX_NOT_ATTRIBUTABLE,
        "index_label_unavailable_reason": REASON_NO_LABEL if broad and labels is None else None,
        "unavailable_reason": None,
    }


def build_payload(snapshot: dict[str, Any], today: date) -> dict[str, Any]:
    """Le bloc servi : l'âge se calcule au jour de la requête, pas à celui du cache. Pur."""
    funds = []
    for rec in snapshot["classes"]:
        row = dict(rec)
        end = rec.get("period_end")
        age = (today - date.fromisoformat(end)).days if end else None
        row["age_days"] = age
        row["stale"] = None if age is None else age > MAX_AGE_DAYS
        funds.append(row)
    return {
        "meaning": MEANING,
        "as_of": today.isoformat(),
        "expense_ratio_kind": "actual_paid_over_the_fiscal_year_not_the_prospectus_ratio",
        "returns_are_past": True,
        "funds": funds,
        "funds_read": sum(1 for f in funds if f["unavailable_reason"] is None),
        "unresolved_symbols": snapshot.get("unresolved_symbols") or [],
    }


# ------------------------------------------------------------------ réseau


def _empty(cls: dict[str, Any]) -> dict[str, Any]:
    return {
        "family": cls["family"], "symbol": cls["symbol"], "series_id": cls["series_id"],
        "class_id": cls["class_id"], "fund_name": None, "class_name": None,
        "form": None, "filing_date": None, "accession_number": None, "url": None,
        "period_start": None, "period_end": None, "expense_ratio_pct": None,
        "expense_ratio_unavailable_reason": None, "expenses_paid_per_10k_usd": None,
        "returns": [], "broad_indexes": [], "index_unavailable_reason": None,
        "index_label_unavailable_reason": None, "unavailable_reason": None,
    }


async def _find_reports(edgar: Any, cik: int, wanted: set[str]) -> dict[str, dict[str, Any]]:
    """Série -> son dernier N-CSR (accession, en-tête lu), par l'index du trust puis les en-têtes.

    Lus un à un, du plus récent au plus ancien : le premier qui porte une
    série est son dernier rapport. Un par un et non par vagues : le limiteur
    SEC du client sert ~6 requêtes par seconde quoi qu'on lance (mesuré le
    2026-11-24), et des vagues de huit lisaient 40 en-têtes là où 26 suffisent.
    """
    filings = ncsr_filings(json.loads(await edgar.get_raw(SUBMISSIONS_URL.format(cik=cik))))
    found: dict[str, dict[str, Any]] = {}
    for filing in filings[:MAX_HEADERS_PER_TRUST]:
        missing = wanted - set(found)
        if not missing:
            break
        acc = filing["accession_number"]
        body = await edgar.get_raw(HEADERS_URL.format(cik=cik, adsh=acc.replace("-", ""), accession=acc))
        head = read_headers(body.decode("utf-8", "replace"), missing)
        for ser in head["series"]:
            found[ser] = {**filing, **head}
    return found


async def _read_trust(edgar: Any, cik: int, classes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = {c["class_id"]: _empty(c) for c in classes}
    try:
        reports = await _find_reports(edgar, cik, {c["series_id"] for c in classes})
    except (ShapeError, ValueError):
        for row in rows.values():
            row["unavailable_reason"] = REASON_DOCUMENT_UNREADABLE
        return list(rows.values())
    read: dict[str, tuple[list[dict[str, Any]] | None, dict[str, str] | None, str | None]] = {}
    for cls in classes:
        row = rows[cls["class_id"]]
        report = reports.get(cls["series_id"])
        if report is None:
            row["unavailable_reason"] = REASON_NO_PUBLIC_NCSR
            continue
        adsh = report["accession_number"].replace("-", "")
        row.update(form=report["form"], filing_date=report["filing_date"],
                   accession_number=report["accession_number"], url=FILING_URL.format(cik=cik, adsh=adsh))
        acc = report["accession_number"]
        if acc not in read:  # un rapport de trust couvre plusieurs séries (Amana : quatre) : lu une fois
            if report["instance"] is None:
                read[acc] = (None, None, REASON_NO_XBRL)
            else:
                try:
                    facts = parse_instance(await edgar.get_raw(
                        FILE_URL.format(cik=cik, adsh=adsh, name=report["instance"])))
                    labels = None if report["labels"] is None else parse_labels(await edgar.get_raw(
                        FILE_URL.format(cik=cik, adsh=adsh, name=report["labels"])))
                    read[acc] = (facts, labels, None)
                except ShapeError:
                    read[acc] = (None, None, REASON_DOCUMENT_UNREADABLE)
        facts, labels, reason = read[acc]
        if facts is None:
            row["unavailable_reason"] = reason
            continue
        row.update(class_reduction(facts, cls["class_id"], labels, attach_indexes(facts)))
    return list(rows.values())


async def read_snapshot(edgar: Any) -> dict[str, Any]:
    """Les classes lues, réduites, cachées un jour.

    Lève `SourceUnavailableError` / `RateLimitError` (de `edgar`) ou
    `ShapeError` : une SEC muette ne se sert jamais en « frais absents ».
    """
    key = Cache.build_key("edgar", FAMILY, CACHE_VERSION)
    cached = await edgar.cache.get(key)
    if isinstance(cached, dict):
        return cached
    classes, unresolved = resolve_classes(json.loads(await edgar.get_raw(MF_URL)))
    trusts: dict[int, list[dict[str, Any]]] = {}
    for c in classes:
        trusts.setdefault(c["cik"], []).append(c)
    by_class: dict[str, dict[str, Any]] = {}
    for cik, members in trusts.items():
        for row in await _read_trust(edgar, cik, members):
            by_class[row["class_id"]] = row
    snapshot = {"classes": [by_class[c["class_id"]] for c in classes], "unresolved_symbols": unresolved}
    await edgar.cache.set(key, snapshot, CACHE_TTL[FAMILY])
    return snapshot
