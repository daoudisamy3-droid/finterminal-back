"""D29 — Phase 0 : les quatre étapes de découverte, lues sous chaque CIK.

D28 (`#568`) calcule les ratios de trois tickers (XOM, DMRC, XPRO) sur
l'entité qui dépose les comptes annuels, mais la ligne de `financial_metrics`
garde le CIK de la table (la holding), sur lequel
`scripts/refresh_discovery_metrics.py` joint ses quatre étapes. Cette sonde
rejoue chaque étape, PAR SES PROPRES FONCTIONS, sous les deux CIK, et relève
ce qu'elle servirait. Protocole et règle de décision, écrits avant la
lecture : `docs/phase0/decouverte-predecesseur.md`.

    python -m scripts.measure_decouverte_predecesseur --archive mesures/companyfacts.zip

Réseau : SEC (cadres `frames`, jeux FSDS, jeux Form 345) sous le User-Agent
du poste, lu dans l'environnement et jamais imprimé ; Yahoo pour trois cours.
Erreur réseau persistante après deux reprises : sortie 3, rien d'écrit.
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import io
import json
import os
import sys
import time
import zipfile
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services import discovery_metrics as dm  # noqa: E402
from scripts import refresh_discovery_metrics as rdm  # noqa: E402

D28_JSON = Path("docs/phase0/bulk-predecesseur.json")
OUT_JSON = Path("docs/phase0/decouverte-predecesseur.json")
RETRIES = 2
# Bande de `withhold_shares_end` (D20-2), fixée dans le protocole.
BAND = (0.9, 1.1)


class NetworkDown(RuntimeError):
    """Une source n'a pas répondu après les reprises : on n'écrit rien."""


def _plain(value: Any) -> Any:
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return value


async def _get(url: str) -> Any:
    """`None` sur un 404 (jeu non publié), la réponse sur un 200, sinon lève."""
    last: Exception | None = None
    for attempt in range(RETRIES + 1):
        try:
            resp = await rdm._sec_get(url, timeout=300.0)
            if resp.status_code == 200:
                return resp
            if resp.status_code == 404:
                return None
            last = RuntimeError(f"HTTP {resp.status_code}")
        except Exception as exc:  # noqa: BLE001 - relu, puis sortie 3
            last = exc
        await asyncio.sleep(5.0 * (attempt + 1))
    raise NetworkDown(f"{url}: {type(last).__name__}")


def substituted() -> list[dict[str, Any]]:
    rows = json.loads(D28_JSON.read_text(encoding="utf-8"))["cas_c"]
    return [
        {"symbol": r["symbol"], "T": int(r["mapped_cik"]), "D": int(r["reporting_cik"])}
        for r in rows
        if r.get("decision") == "substitue"
    ]


def stage_bulk(archive: Path, symbol: str, cik: int, today) -> dict[str, Any]:
    rows, _counters = rdm.build_bulk_rows(archive, [(symbol, cik)], today)
    if not rows:
        return {"row": None}
    row = rows[0]
    keep = ("piotroski", "piotroski_criteria_evaluated", "altman_z2", "roic",
            "beneish_m", "total_debt")
    return {k: row.get(k) for k in keep}


def latest_shares_end(fundamentals: dict[str, Any] | None) -> dict[str, Any] | None:
    series = (((fundamentals or {}).get("concepts") or {})
              .get("shares_outstanding_end") or {}).get("series") or []
    dated = [p for p in series if p.get("end") and p.get("value") is not None]
    if not dated:
        return None
    best = max(dated, key=lambda p: str(p["end"]))
    return {"value": best["value"], "end": best["end"], "form": best.get("form")}


async def read_frames(today) -> dict[int, dict[str, Any]]:
    taxonomy, concept, unit = rdm.FRAMES_COVER_PAGE
    out: dict[int, dict[str, Any]] = {}
    for quarter in rdm.quarters_before(today, 3):
        url = f"{rdm.SEC_DATA}/api/xbrl/frames/{taxonomy}/{concept}/{unit}/{quarter}.json"
        resp = await _get(url)
        if resp is None:
            continue
        for row in (resp.json() or {}).get("data") or []:
            try:
                cik = int(row["cik"])
            except (KeyError, TypeError, ValueError):
                continue
            out.setdefault(cik, {"val": row.get("val"), "end": row.get("end"),
                                 "frame": quarter})
    return out


async def read_fsds(today) -> tuple[dict[str, dict[int, dict[str, Any]]], list[str]]:
    per_quarter: dict[str, dict[int, dict[str, Any]]] = {}
    missing: list[str] = []
    for quarter in rdm.calendar_quarters(today, 4):
        resp = await _get(rdm.FSDS_URL.format(quarter=quarter))
        if resp is None:
            missing.append(quarter)
            continue
        per_quarter[quarter] = rdm.read_sub_txt(resp.content)
    return per_quarter, missing


async def read_insiders(today) -> tuple[str | None, bytes | None, list[str]]:
    missing: list[str] = []
    for quarter in rdm.calendar_quarters(today, 4):
        resp = await _get(rdm.FORM345_URL.format(quarter=quarter))
        if resp is None:
            missing.append(quarter)
            continue
        return quarter, resp.content, missing
    return None, None, missing


def issuer_filings(payload: bytes) -> dict[int, int]:
    """Dépôts par CIK ÉMETTEUR dans `SUBMISSION.tsv` (achats ou non)."""
    counts: dict[int, int] = {}
    with zipfile.ZipFile(io.BytesIO(payload)) as zf:
        with zf.open("SUBMISSION.tsv") as handle:
            for row in csv.DictReader(
                io.TextIOWrapper(handle, "utf-8", errors="replace"), delimiter="\t"
            ):
                try:
                    cik = int(str(row.get("ISSUERCIK") or "").strip())
                except ValueError:
                    continue
                counts[cik] = counts.get(cik, 0) + 1
    return counts


def decide(t_value: Any, d_value: Any) -> str:
    if t_value is not None:
        if d_value is not None and d_value != t_value:
            return "garder_T_ecart_nomme"
        return "T_a_raison"
    return "lire_D" if d_value is not None else "rien_a_changer"


async def run(archive: Path) -> dict[str, Any]:
    today = datetime.now(timezone.utc).date()
    pairs = substituted()
    frames = await read_frames(today)
    fsds, fsds_missing = await read_fsds(today)
    insider_quarter, insider_payload, insider_missing = await read_insiders(today)
    if insider_payload is not None:
        aggregates, window = rdm.read_form345(insider_payload)
        filings = issuer_filings(insider_payload)
    else:
        aggregates, window, filings = {}, (None, None), {}

    symbols = [p["symbol"] for p in pairs]
    prices = rdm.fetch_prices(symbols)
    if any(s not in prices for s in symbols):
        raise NetworkDown("cours Yahoo manquants")

    # L'union de l'étape : le jeu le plus récent l'emporte (`setdefault`).
    union: dict[int, dict[str, Any]] = {}
    for quarter in rdm.calendar_quarters(today, 4):
        for cik, value in (fsds.get(quarter) or {}).items():
            union.setdefault(cik, value)

    results = []
    for pair in pairs:
        symbol = pair["symbol"]
        entry: dict[str, Any] = {"symbol": symbol, "T": pair["T"], "D": pair["D"]}
        for side in ("T", "D"):
            cik = pair[side]
            scope = [(symbol, cik)]
            archive_shares = rdm.read_archive_shares(archive, scope)
            market_rows, _ = rdm.build_market_rows(
                scope, frames, prices, archive_shares, {}, today)
            market = market_rows[0]
            fundamentals = archive_shares.get(cik)
            entry[side] = {
                "bulk": stage_bulk(archive, symbol, cik, today),
                "market": {
                    "cover_page": frames.get(cik),
                    "archive_share_form": dm.latest_share_form(fundamentals),
                    "latest_shares_end": latest_shares_end(fundamentals),
                    "shares_basis": market["shares_basis"],
                    "shares_outstanding": market["shares_outstanding"],
                    "market_cap_status": market["market_cap_status"],
                    "market_cap": market["market_cap"],
                },
                "classification": {
                    "per_quarter": {q: (fsds[q].get(cik) or {}).get("sic") for q in fsds},
                    "union": union.get(cik),
                },
                "insiders": {
                    "filings_as_issuer": filings.get(cik, 0),
                    "buyers": len((aggregates.get(cik) or {}).get("buyers") or []),
                },
            }
        t, d = entry["T"], entry["D"]
        decisions = {
            "bulk": {k: decide(t["bulk"].get(k), d["bulk"].get(k))
                     for k in ("piotroski", "altman_z2", "roic", "beneish_m", "total_debt")},
            "classification": decide((t["classification"]["union"] or {}).get("sic"),
                                     (d["classification"]["union"] or {}).get("sic")),
            "insiders": decide(t["insiders"]["filings_as_issuer"] or None,
                               d["insiders"]["filings_as_issuer"] or None),
        }
        cover = (t["market"]["cover_page"] or {}).get("val")
        end = (d["market"]["latest_shares_end"] or {}).get("value")
        ratio = (float(cover) / float(end)) if cover and end else None
        in_band = ratio is not None and BAND[0] <= ratio <= BAND[1]
        decisions["market"] = {
            "T_status": t["market"]["market_cap_status"],
            "D_form": d["market"]["archive_share_form"],
            "ratio_cover_T_over_end_D": ratio,
            "in_band": in_band,
            "decision": (
                "T_a_raison" if t["market"]["market_cap_status"] == dm.MARKET_CAP_COMPUTED
                else "lire_forme_D" if in_band and d["market"]["archive_share_form"]
                else "rien_a_changer"
            ),
        }
        entry["decisions"] = decisions
        results.append(entry)

    return {
        "measured_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "archive": archive.name,
        "archive_bytes": archive.stat().st_size,
        "frames_ciks": len(frames),
        "fsds_quarters_read": sorted(fsds),
        "fsds_quarters_unpublished": fsds_missing,
        "insider_quarter": insider_quarter,
        "insider_quarters_unpublished": insider_missing,
        "insider_window": list(window),
        "tickers": results,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--archive", type=Path, required=True)
    args = parser.parse_args(argv)
    if not (os.environ.get("SEC_EDGAR_USER_AGENT") or os.environ.get("EDGAR_IDENTITY")):
        sys.stderr.write("User-Agent SEC absent de l'environnement\n")
        return 3
    started = time.monotonic()
    try:
        out = asyncio.run(run(args.archive))
    except NetworkDown as exc:
        sys.stderr.write(f"reseau : {exc}\n")
        return 3
    out["seconds"] = round(time.monotonic() - started)
    OUT_JSON.write_text(json.dumps(_plain(out), ensure_ascii=False, indent=1),
                        encoding="utf-8")
    sys.stdout.write(json.dumps(_plain(out), ensure_ascii=True, indent=1)[:6000] + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
