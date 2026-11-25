"""D28 — Phase 0 : combien d'émetteurs du bulk ont un prédécesseur lisible ?

Le défaut (MCP `screener`, 2026-11-25) : `XOM` sort du filtre d'actions avec
ses neuf ratios `null`. `company_tickers.json` désigne la holding 0002115436,
qui n'a que des 10-Q ; `scripts/refresh_bulk_facts.py` écrit alors une ligne
vide et la compte en `sans_fait_exploitable`.

**La règle est fixée AVANT la lecture, et ce n'est pas une règle neuve** :
c'est celle que `/fundamentals/long` applique déjà depuis
`docs/cik-entite-vide.md` (`app/services/cik_resolution.py`), rejouée hors
réseau sur l'archive, l'index full-text excepté :

1. le CIK de la table porte une taxonomie mais **aucune** série annuelle
   (cas C de `docs/phase0/cik-entite-vide.md` ; le cas B n'a pas de fait à
   recouper, la règle y est inapplicable par construction) ;
2. `efts.sec.gov` attache le ticker EXACT à d'autres CIK déposant un
   10-K / 20-F / 40-F (`candidates_from_entity_filter`), trois au plus ;
3. un candidat est retenu si `crosscheck` passe (zéro contradiction, au moins
   dix montants > 1 M$ concordants) ET qu'il porte au moins une série annuelle ;
4. **un seul** candidat retenu, sinon rien.

Ce qui est relevé par ticker : candidats nommés, preuves, et si les ratios du
screener sortent non nuls une fois calculés sur le candidat.

    python -m scripts.measure_bulk_predecesseur --archive mesures/companyfacts.zip

Réseau : `company_tickers.json` (1 appel) et `efts.sec.gov` (1 appel par cas
C), sous le User-Agent SEC du poste, lu dans l'environnement et jamais
imprimé. Une erreur réseau persistante après deux reprises : sortie 3, rien
d'écrit.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import zipfile
from pathlib import Path
from typing import Any

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import SEC_EDGAR_SEARCH_URL  # noqa: E402
from app.services import cik_resolution, financial_metrics, xbrl_facts  # noqa: E402

TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
OUT_JSON = Path("docs/phase0/bulk-predecesseur.json")
PAUSE_S = 0.15  # sous les 10 requêtes/s de la SEC
RETRIES = 2


def _agent() -> str:
    agent = os.environ.get("SEC_EDGAR_USER_AGENT") or os.environ.get("EDGAR_IDENTITY")
    if not agent:
        sys.stderr.write("User-Agent SEC absent de l'environnement\n")
        sys.exit(3)
    return agent


def _get(client: httpx.Client, url: str, params: dict[str, str] | None = None) -> Any:
    last: Exception | None = None
    for attempt in range(RETRIES + 1):
        try:
            time.sleep(PAUSE_S)
            resp = client.get(url, params=params)
            if resp.status_code == 200:
                return resp.json()
            last = RuntimeError(f"HTTP {resp.status_code}")
        except (httpx.HTTPError, ValueError) as exc:
            last = exc
        time.sleep(2.0 * (attempt + 1))
    raise RuntimeError(f"{url} {params}: {last}")


def judge(zf: zipfile.ZipFile, available: set[str], symbol: str,
          mapped_cik: int, mapped_facts: dict[str, Any],
          buckets: list[dict[str, Any]]) -> dict[str, Any]:
    candidates = cik_resolution.candidates_from_entity_filter(
        buckets, symbol, f"{mapped_cik:010d}")
    out: dict[str, Any] = {"candidates_named": len(candidates), "candidates": []}
    mapped_index = cik_resolution.latest_fact_index(mapped_facts)
    accepted = []
    for cand in candidates[: cik_resolution.MAX_CANDIDATES]:
        name = f"CIK{cand['cik']}.json"
        entry: dict[str, Any] = {"cik": cand["cik"], "names": cand["names"]}
        if name not in available:
            entry["refused"] = "absent_de_l_archive"
            out["candidates"].append(entry)
            continue
        facts = json.loads(zf.read(name))
        evidence = cik_resolution.crosscheck(
            mapped_index, cik_resolution.latest_fact_index(facts))
        entry["evidence"] = evidence
        fundamentals = xbrl_facts.extract_fundamentals(facts)
        series = fundamentals["coverage"]["concepts_with_data"]
        entry["concepts_with_data"] = series
        if not evidence["passes"]:
            entry["refused"] = "crosscheck"
        elif series == 0:
            entry["refused"] = "aucune_serie_annuelle"
        else:
            metrics = financial_metrics.compute_metrics(fundamentals)
            entry["metrics_non_null"] = financial_metrics.has_any_metric(metrics)
            entry["fiscal_year"] = metrics.get("fiscal_year")
            entry["roe"] = metrics.get("roe")
            accepted.append(entry)
        out["candidates"].append(entry)
    if len(accepted) == 1:
        out["decision"] = "substitue"
        out["reporting_cik"] = accepted[0]["cik"]
    elif len(accepted) > 1:
        out["decision"] = "ambigu"
    else:
        out["decision"] = "aucun_candidat" if not candidates else "refuse"
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--archive", type=Path, required=True)
    args = parser.parse_args(argv)

    headers = {"User-Agent": _agent()}
    client = httpx.Client(headers=headers, timeout=60.0)
    try:
        raw = _get(client, TICKERS_URL)
    except RuntimeError as exc:
        sys.stderr.write(f"company_tickers illisible : {type(exc).__name__}\n")
        return 3
    table = sorted({(str(e["ticker"]).upper(), int(e["cik_str"])) for e in raw.values()
                    if e.get("ticker") and e.get("cik_str") is not None})

    counts = {"tickers": len(table), "ok": 0, "absent_du_bulk": 0, "cas_b": 0,
              "cas_c": 0, "illisibles": 0}
    rows: list[dict[str, Any]] = []
    started = time.monotonic()
    with zipfile.ZipFile(args.archive) as zf:
        available = set(zf.namelist())
        case_c: list[tuple[str, int, dict[str, Any]]] = []
        for symbol, cik in table:
            name = f"CIK{cik:010d}.json"
            if name not in available:
                counts["absent_du_bulk"] += 1
                continue
            try:
                facts = json.loads(zf.read(name))
                fundamentals = xbrl_facts.extract_fundamentals(facts)
            except Exception:  # noqa: BLE001 - compté, comme l'ingestion
                counts["illisibles"] += 1
                continue
            if fundamentals["coverage"]["concepts_with_data"]:
                counts["ok"] += 1
            elif fundamentals["taxonomy"] is None:
                counts["cas_b"] += 1
            else:
                counts["cas_c"] += 1
                case_c.append((symbol, cik, facts))
        parse_s = time.monotonic() - started

        sys.stderr.write(f"parse {round(parse_s)} s, cas C {len(case_c)}\n")
        pending = list(case_c)
        # Deux passes : un ticker en erreur est relu à la fin (mesuré au
        # premier passage : SPME en échec trois fois de suite, 200 une minute
        # après). Il ne reste en erreur que s'il échoue aux deux passes.
        for passe in (1, 2):
            failed = []
            for symbol, cik, facts in pending:
                try:
                    data = _get(client, SEC_EDGAR_SEARCH_URL, {
                        "entityName": symbol,
                        "forms": ",".join(cik_resolution.ANNUAL_SEARCH_FORMS)})
                except RuntimeError:
                    failed.append((symbol, cik, facts))
                    continue
                buckets = (((data or {}).get("aggregations") or {})
                           .get("entity_filter") or {}).get("buckets") or []
                rows.append({"symbol": symbol, "mapped_cik": cik,
                             "mapped_entity_name": facts.get("entityName"),
                             **judge(zf, available, symbol, cik, facts, buckets)})
            sys.stderr.write(f"passe {passe} : {len(failed)} en erreur\n")
            pending = failed
            if not pending:
                break
            time.sleep(30)
        errors = [symbol for symbol, _, _ in pending]
    if errors:
        sys.stderr.write(f"index full-text illisible pour {len(errors)} tickers : {errors[:20]}\n")
        return 3

    decisions: dict[str, int] = {}
    for row in rows:
        decisions[row["decision"]] = decisions.get(row["decision"], 0) + 1
    substituted = [r for r in rows if r["decision"] == "substitue"]
    with_ratios = [r["symbol"] for r in substituted
                   if any(c.get("metrics_non_null") for c in r["candidates"]
                          if c["cik"] == r["reporting_cik"])]
    summary = {
        "archive": args.archive.name,
        "archive_bytes": args.archive.stat().st_size,
        "measured_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "counts": counts,
        "decisions_cas_c": decisions,
        "substitues": [r["symbol"] for r in substituted],
        "substitues_avec_ratios": with_ratios,
        "parse_seconds": round(parse_s),
        "total_seconds": round(time.monotonic() - started),
    }
    OUT_JSON.write_text(json.dumps({"summary": summary, "cas_c": rows},
                                   ensure_ascii=False, indent=1), encoding="utf-8")
    sys.stdout.write(json.dumps(summary, ensure_ascii=True, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
