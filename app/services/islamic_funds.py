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
- le dernier `NPORT-P` / `NPORT-P/A` de la série, son `primary_doc.xml`,
  trouvé par la recherche plein texte de la SEC sur son `seriesId` (D48) ;
  C2 : la série se reconnaît à son `genInfo/seriesId` — un trust dépose pour
  plusieurs séries ;
- **rapprochement par ISIN seul** (C3 : ≥ 99,5 % des actions en portent un),
  jamais par le nom ni par le symbole ;
- la date du rapport est `repPdDate` : `repPdEnd` est la FIN D'EXERCICE du
  fonds (2027-05-31 chez Wahed et Amana pour un rapport au 2026-08-31) ;
- C5 : sept documents, 734 Ko -> **lecture à la requête** (quatorze requêtes,
  4,9 s au plus, `docs/phase0/fonds-islamiques-fenetre.md`), et c'est le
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
from app.config import CACHE_TTL, SEC_EDGAR_SEARCH_URL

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
#: D48 : la recherche de la SÉRIE. L'index `submissions` du trust (D26) ne dit
#: pas la série d'un dépôt : le dernier N-PORT de HLAL était au rang 37, celui
#: de SPUS au rang 17, et les douze lus au plus ne les atteignaient plus ; lire
#: jusqu'à eux coûtait 19,4 s. La liste `browse-edgar` échouait 3 tours sur 6.
#: Cette recherche : 6 tours sur 6, même dépôt que le parcours complet.
SEARCH_URL = SEC_EDGAR_SEARCH_URL + "?q=%22{series}%22&forms=NPORT-P"
DOC_URL = "https://www.sec.gov/Archives/edgar/data/{cik}/{adsh}/primary_doc.xml"
FILING_URL = "https://www.sec.gov/Archives/edgar/data/{cik}/{adsh}/"
FORMS = ("NPORT-P", "NPORT-P/A")
#: C4 : un trimestre plus les 60 jours de dépôt que la règle accorde.
MAX_AGE_DAYS = 150
#: Version de la FORME du résultat réduit mis en cache.
CACHE_VERSION = "v2"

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


def latest_filing(search: Any, cik: int) -> dict[str, str] | None:
    """Le `NPORT-P` / `NPORT-P/A` le plus récent du trust dans la recherche d'une série.

    La page est triée par pertinence, pas par date : si elle ne montre pas tous
    les résultats (mesuré : 19 à 32 par série, 100 par page), le plus récent
    n'est pas sûr et rien n'est choisi.
    """
    try:
        total = search["hits"]["total"]["value"]
        rows = [hit["_source"] for hit in search["hits"]["hits"]]
        if total > len(rows):
            raise ShapeError(f"recherche tronquée : {len(rows)} résultats sur {total}")
        own = [{"form": r["form"], "accession_number": r["adsh"], "filing_date": r["file_date"]}
               for r in rows if r["form"] in FORMS and cik in {int(c) for c in r["ciks"]}]
    except (KeyError, TypeError) as exc:
        raise ShapeError(f"réponse de recherche sans {exc}") from exc
    return max(own, key=lambda r: (r["filing_date"], r["accession_number"]), default=None)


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


async def _read_series(edgar: Any, series_id: str, rec: dict[str, Any]) -> dict[str, Any]:
    """Le dernier N-PORT d'une série : sa recherche, puis son document.

    Le document doit dire la série cherchée (`genInfo/seriesId`) ; sinon il ne
    se lit pas, et un dépôt plus ancien ne le remplace pas.
    """
    row = _empty_row(series_id, rec)
    try:
        search = json.loads(await edgar.get_raw(SEARCH_URL.format(series=series_id)))
        filing = latest_filing(search, rec["cik"])
        if filing is None:
            row["unavailable_reason"] = REASON_NO_PUBLIC_NPORT
            return row
        adsh = filing["accession_number"].replace("-", "")
        reduced = reduce_nport(await edgar.get_raw(DOC_URL.format(cik=rec["cik"], adsh=adsh)))
        if reduced["series_id"] != series_id:
            raise ShapeError(f"le document porte la série {reduced['series_id']}")
    except (ShapeError, ValueError):
        row["unavailable_reason"] = REASON_DOCUMENT_UNREADABLE
        return row
    row.update(filing, url=FILING_URL.format(cik=rec["cik"], adsh=adsh))
    row.update({k: reduced[k] for k in (
        "report_date", "fiscal_year_end", "net_assets_usd", "equities", "holdings")})
    return row


async def read_snapshot(edgar: Any) -> dict[str, Any]:
    """Les séries lues et leurs ISIN détenus, cachés un jour.

    Lève `SourceUnavailableError` / `RateLimitError` (de `edgar`) ou
    `ShapeError` : une SEC muette ne se sert jamais en « non détenu ».

    Les séries se lisent l'une après l'autre, comme la voie mesurée par D48.
    """
    key = Cache.build_key("edgar", FAMILY, CACHE_VERSION)
    cached = await edgar.cache.get(key)
    if isinstance(cached, dict):
        return cached
    mf = json.loads(await edgar.get_raw(MF_URL))
    series, unresolved = resolve_series(mf)
    snapshot = {"series": [await _read_series(edgar, s, rec) for s, rec in series.items()],
                "unresolved_symbols": unresolved}
    await edgar.cache.set(key, snapshot, CACHE_TTL[FAMILY])
    return snapshot
