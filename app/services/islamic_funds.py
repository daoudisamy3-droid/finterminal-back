"""Présence d'un titre dans les fonds islamiques US, lue sur leur N-PORT (R14-1).

Un **signal, jamais un verdict** : un fonds charia qui détient un titre au
rapport du 2026-08-31 ne dit pas que le titre est conforme, et un fonds qui ne
le détient pas ne dit pas qu'il ne l'est pas — un fonds ne détient pas tout ce
qu'il pourrait détenir. Un titre absent se sert « non détenu au rapport du … »
(`held: false` avec `report_date`), jamais « non conforme » (règle 7 de la
doctrine). Le statut se vérifie chez le certificateur, par Daoudi.

Tranché par la Phase 0 (`docs/phase0/fonds-islamiques.md`, R14-0, lu le
2026-11-23) :

- symbole -> série par `company_tickers_mf.json` (la table symbole -> CIK du
  back ne porte pas les fonds) ; les classes d'une série (Amana : parts
  investisseur et institutionnelles) se lisent une fois ;
- le dernier `NPORT-P` / `NPORT-P/A` de la série, son `primary_doc.xml` ;
  C2 : la série se reconnaît à son `genInfo/seriesId` — un trust dépose pour
  plusieurs séries. Depuis D26, les dépôts se listent par l'index
  `submissions` du trust et chaque document dit sa série ;
- **rapprochement par ISIN seul** (C3 : ≥ 99,5 % des actions en portent un),
  jamais par le nom ni par le symbole ;
- la date du rapport est `repPdDate` : `repPdEnd` est la FIN D'EXERCICE du
  fonds (2027-05-31 chez Wahed et Amana pour un rapport au 2026-08-31) ;
- C5 : sept documents, 734 Ko, 1,77 s -> **lecture à la requête**, et c'est le
  résultat RÉDUIT (les ISIN des actions détenues) qui se cache un jour ;
- une série sans action (Amana Participation, sukuk seuls) sert `held: null`
  (`no_equities`), jamais `false`.
"""

from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from datetime import date
from typing import Any

from app.cache import Cache
from app.config import CACHE_TTL

FAMILY = "islamic_funds"
SOURCE = "sec_nport"
MEANING = "held_by_the_fund_at_its_report_date_not_a_compliance_verdict"

#: Protocole §1 de la Phase 0 — des ENTRÉES : un symbole que la SEC ne résout
#: pas sort dans `unresolved_symbols`, il n'est jamais remplacé de mémoire.
FAMILIES: dict[str, tuple[str, ...]] = {
    "SP Funds": ("SPUS",),
    "Wahed": ("HLAL", "UMMA"),
    "Amana": ("AMAGX", "AMIGX", "AMANX", "AMINX", "AMDWX", "AMIDX", "AMAPX", "AMIPX"),
}
MF_URL = "https://www.sec.gov/files/company_tickers_mf.json"
#: D26 : l'index JSON du TRUST, et non la liste Atom `cgi-bin/browse-edgar` de
#: la série, qui répondait en 0,3 à 13,8 s et dépassait les 15 s du client :
#: 8 tours sur 24 en échec, les 9 timeouts tous sur cette page. La route livrée
#: par `#507` sortait en 503 en production.
SUBMISSIONS_URL = "https://data.sec.gov/submissions/CIK{cik:010d}.json"
#: N-PORT lus au plus par trust pour trouver ses séries (mesuré : 16 requêtes
#: en tout pour les sept séries, dont 6 N-PORT d'autres séries de SP Funds).
MAX_DOCS_PER_TRUST = 12
DOC_URL = "https://www.sec.gov/Archives/edgar/data/{cik}/{adsh}/primary_doc.xml"
FILING_URL = "https://www.sec.gov/Archives/edgar/data/{cik}/{adsh}/"
FORMS = ("NPORT-P", "NPORT-P/A")
#: C4 : un trimestre plus les 60 jours de dépôt que la règle accorde.
MAX_AGE_DAYS = 150
#: Version de la FORME du résultat réduit mis en cache.
CACHE_VERSION = "v1"

REASON_NO_PUBLIC_NPORT = "no_public_nport"
REASON_DOCUMENT_UNREADABLE = "document_unreadable"
REASON_NO_EQUITIES = "no_equities"
REASON_ISIN_UNKNOWN = "isin_unknown"
REASON_ISIN_CONFLICT = "isin_conflict"

ISIN_SOURCE_FMP = "fmp_profile"
ISIN_SOURCE_PORTFOLIO = "portfolio_entry"

_ISIN_RE = re.compile(r"^[A-Z0-9]{12}$")


class ShapeError(ValueError):
    """Un fichier SEC n'a pas la forme attendue : la série tombe, on ne devine pas."""


# ------------------------------------------------------------------ lecture pure


def resolve_series(mf: Any) -> tuple[dict[str, dict[str, Any]], list[str]]:
    """`company_tickers_mf.json` -> `({seriesId: {family, cik, symbols}}, non résolus)`."""
    fields = mf.get("fields") if isinstance(mf, dict) else None
    if not fields or not {"cik", "seriesId", "symbol"} <= set(fields):
        raise ShapeError("company_tickers_mf.json : champs cik/seriesId/symbol absents")
    i_cik, i_ser, i_sym = fields.index("cik"), fields.index("seriesId"), fields.index("symbol")
    by_symbol = {row[i_sym]: (row[i_cik], row[i_ser]) for row in mf.get("data") or []}
    series: dict[str, dict[str, Any]] = {}
    unresolved: list[str] = []
    for family, symbols in FAMILIES.items():
        for sym in symbols:
            if sym not in by_symbol:
                unresolved.append(sym)
                continue
            cik, ser = by_symbol[sym]
            rec = series.setdefault(ser, {"family": family, "cik": int(cik), "symbols": []})
            rec["symbols"].append(sym)
    return series, unresolved


def nport_filings(submissions: Any) -> list[dict[str, str]]:
    """Les `NPORT-P` / `NPORT-P/A` de l'index `submissions` d'un trust, le plus récent d'abord."""
    recent = submissions.get("filings", {}).get("recent") if isinstance(submissions, dict) else None
    cols = [recent.get(k) if isinstance(recent, dict) else None
            for k in ("form", "accessionNumber", "filingDate")]
    if not all(isinstance(c, list) for c in cols) or len({len(c) for c in cols}) != 1:
        raise ShapeError("index submissions sans colonnes form / accessionNumber / filingDate")
    rows = [{"form": f, "accession_number": a, "filing_date": d}
            for f, a, d in zip(*cols) if f in FORMS and a and d]
    return sorted(rows, key=lambda r: (r["filing_date"], r["accession_number"]), reverse=True)


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _child_text(node: ET.Element | None, name: str) -> str | None:
    if node is None:
        return None
    c = next((c for c in node if _local(c.tag) == name), None)
    return None if c is None or c.text is None else c.text.strip()


def _num(raw: str | None) -> float | None:
    try:
        return None if raw in (None, "", "N/A") else float(raw)
    except ValueError:
        return None


def reduce_nport(xml_bytes: bytes) -> dict[str, Any]:
    """`primary_doc.xml` -> en-tête et actions (`EC`) indexées par ISIN.

    Lu par nom local : l'espace de noms du N-PORT varie d'un déposant à
    l'autre. Une action sans ISIN est COMPTÉE (`equities`) mais n'entre pas
    dans l'index : elle ne peut être rapprochée de rien (SPUS : 1 sur 219).
    """
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError as exc:
        raise ShapeError(f"primary_doc.xml illisible : {exc}") from exc
    gen = next((n for n in root.iter() if _local(n.tag) == "genInfo"), None)
    fund = next((n for n in root.iter() if _local(n.tag) == "fundInfo"), None)
    secs = next((n for n in root.iter() if _local(n.tag) == "invstOrSecs"), None)
    if gen is None:
        raise ShapeError("primary_doc.xml sans genInfo")
    equities = 0
    by_isin: dict[str, dict[str, Any]] = {}
    for sec in [] if secs is None else [c for c in secs if _local(c.tag) == "invstOrSec"]:
        if _child_text(sec, "assetCat") != "EC":
            continue
        equities += 1
        ids = next((c for c in sec if _local(c.tag) == "identifiers"), None)
        isin = None
        if ids is not None:
            node = next((c for c in ids if _local(c.tag) == "isin"), None)
            isin = None if node is None else (node.get("value") or "").strip().upper()
        if not isin or not _ISIN_RE.match(isin):
            continue
        by_isin[isin] = {
            "percent_of_net_assets": _num(_child_text(sec, "pctVal")),
            "value_usd": _num(_child_text(sec, "valUSD")),
            "balance": _num(_child_text(sec, "balance")),
            "units": _child_text(sec, "units"),
        }
    return {
        "series_id": _child_text(gen, "seriesId"),
        "report_date": _child_text(gen, "repPdDate"),
        "fiscal_year_end": _child_text(gen, "repPdEnd"),
        "net_assets_usd": _num(_child_text(fund, "netAssets")),
        "equities": equities,
        "holdings": by_isin,
    }


def build_payload(
    symbol: str,
    isin: str | None,
    isin_source: str | None,
    isin_reason: str | None,
    snapshot: dict[str, Any],
    today: date,
) -> dict[str, Any]:
    """Le bloc servi, depuis le résultat réduit et l'ISIN du titre. Pur."""
    funds = []
    for rec in snapshot["series"]:
        row = {k: rec.get(k) for k in (
            "family", "series_id", "fund_symbols", "form", "filing_date", "accession_number",
            "url", "report_date", "fiscal_year_end", "net_assets_usd", "equities")}
        report = rec.get("report_date")
        age = (today - date.fromisoformat(report)).days if report else None
        row["age_days"] = age
        row["stale"] = None if age is None else age > MAX_AGE_DAYS
        reason = rec.get("unavailable_reason")
        if reason is None and not rec.get("equities"):
            reason = REASON_NO_EQUITIES
        if reason is None and isin is None:
            reason = isin_reason
        hit = None if reason else (rec.get("holdings") or {}).get(isin)
        row["held"] = None if reason else hit is not None
        row["held_unavailable_reason"] = reason
        for k in ("percent_of_net_assets", "value_usd", "balance", "units"):
            row[k] = hit.get(k) if hit else None
        funds.append(row)
    answered = [f for f in funds if f["held"] is not None]
    return {
        "symbol": symbol,
        "meaning": MEANING,
        "isin": isin,
        "isin_source": isin_source,
        "isin_unavailable_reason": None if isin else isin_reason,
        "as_of": today.isoformat(),
        "funds": funds,
        "funds_answered": len(answered),
        "funds_holding": sum(1 for f in answered if f["held"]),
        "unresolved_symbols": snapshot.get("unresolved_symbols") or [],
    }


def choose_isin(fmp_isin: str | None, portfolio_isins: set[str]) -> tuple[str | None, str | None, str | None]:
    """`(isin, source, raison)`. Le profil FMP d'abord, la saisie du portefeuille ensuite.

    Mesuré le 2026-11-23 au MCP : sur les sept titres du portefeuille que FMP
    couvre, l'ISIN du profil est celui saisi à la main (RIO, EOG, TMDX, TTAN,
    CRWD, NVO, VOXR) ; AIXA.DE passe par yfinance, dont le profil ne porte
    aucun ISIN, et seule la saisie le donne. yfinance n'est jamais lu pour
    l'ISIN : mesuré faux hors US (`app/services/yahoo_discovery.py`). Deux
    sources en désaccord : aucun ISIN, rien n'est deviné.
    """
    from app.utils.isin import is_valid_isin

    fmp = fmp_isin.strip().upper() if fmp_isin and is_valid_isin(fmp_isin) else None
    entered = {i.strip().upper() for i in portfolio_isins if i and is_valid_isin(i)}
    if len(entered) > 1 or (fmp and entered and fmp not in entered):
        return None, None, REASON_ISIN_CONFLICT
    if fmp:
        return fmp, ISIN_SOURCE_FMP, None
    if entered:
        return next(iter(entered)), ISIN_SOURCE_PORTFOLIO, None
    return None, None, REASON_ISIN_UNKNOWN


# ------------------------------------------------------------------ réseau


def _empty_row(series_id: str, rec: dict[str, Any]) -> dict[str, Any]:
    return {
        "family": rec["family"], "series_id": series_id, "fund_symbols": rec["symbols"],
        "form": None, "filing_date": None, "accession_number": None, "url": None,
        "report_date": None, "fiscal_year_end": None, "net_assets_usd": None,
        "equities": None, "holdings": {}, "unavailable_reason": None,
    }


async def _read_trust(edgar: Any, cik: int, recs: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """Les séries voulues d'un trust : son index, puis ses N-PORT du plus récent au plus ancien.

    Le premier N-PORT qui porte une série (`genInfo/seriesId`) est son dernier
    dépôt : la série se reconnaît dans le document, jamais à la position dans
    la liste — un trust dépose pour plusieurs séries.
    """
    rows = {s: _empty_row(s, rec) for s, rec in recs.items()}
    try:
        filings = nport_filings(json.loads(await edgar.get_raw(SUBMISSIONS_URL.format(cik=cik))))
    except (ShapeError, ValueError):
        for row in rows.values():
            row["unavailable_reason"] = REASON_DOCUMENT_UNREADABLE
        return list(rows.values())
    missing = set(rows)
    for filing in filings[:MAX_DOCS_PER_TRUST]:
        if not missing:
            break
        adsh = filing["accession_number"].replace("-", "")
        try:
            reduced = reduce_nport(await edgar.get_raw(DOC_URL.format(cik=cik, adsh=adsh)))
        except ShapeError:
            # De quelle série était-il ? Inconnu : les séries encore cherchées tombent,
            # un dépôt plus ancien ne les remplace pas.
            for s in missing:
                rows[s]["unavailable_reason"] = REASON_DOCUMENT_UNREADABLE
            return list(rows.values())
        ser = reduced["series_id"]
        if ser not in missing:
            continue  # une autre série du trust, ou un dépôt plus ancien d'une série trouvée
        missing.discard(ser)
        rows[ser].update(filing, url=FILING_URL.format(cik=cik, adsh=adsh))
        rows[ser].update({k: reduced[k] for k in (
            "report_date", "fiscal_year_end", "net_assets_usd", "equities", "holdings")})
    for s in missing:
        rows[s]["unavailable_reason"] = REASON_NO_PUBLIC_NPORT
    return list(rows.values())


async def read_snapshot(edgar: Any) -> dict[str, Any]:
    """Les séries lues et leurs ISIN détenus, cachés un jour.

    Lève `SourceUnavailableError` / `RateLimitError` (de `edgar`) ou
    `ShapeError` : une SEC muette ne se sert jamais en « non détenu ».

    Les trusts se lisent l'un après l'autre, comme la voie mesurée par D26
    (6 tours sur 6, 1,90 s au plus, `docs/phase0/fonds-islamiques-lecture.md`).
    """
    key = Cache.build_key("edgar", FAMILY, CACHE_VERSION)
    cached = await edgar.cache.get(key)
    if isinstance(cached, dict):
        return cached
    mf = json.loads(await edgar.get_raw(MF_URL))
    series, unresolved = resolve_series(mf)
    trusts: dict[int, dict[str, dict[str, Any]]] = {}
    for s, rec in series.items():
        trusts.setdefault(rec["cik"], {})[s] = rec
    by_series: dict[str, dict[str, Any]] = {}
    for cik, recs in trusts.items():
        for row in await _read_trust(edgar, cik, recs):
            by_series[row["series_id"]] = row
    snapshot = {"series": [by_series[s] for s in series], "unresolved_symbols": unresolved}
    await edgar.cache.set(key, snapshot, CACHE_TTL[FAMILY])
    return snapshot
