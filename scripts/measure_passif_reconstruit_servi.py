"""D33 — la règle SERVIE du passif reconstruit, rejouée sur le bulk SEC.

La Phase 0 (`docs/phase0/passif-reconstruit.md`) jugeait une formule écrite à
part. Cette sonde rejoue le code servi, `xbrl_facts.liabilities_reconstructed`,
garde-fous compris, sur la même archive : là où `Liabilities` est publié, on
le cache à la règle et on compare ; là où il manque, on compte ce qu'elle sert
et ce qu'elle retient, avec la raison. EOG et KEX sont nommés.

    python -m scripts.measure_passif_reconstruit_servi --archive mesures/companyfacts.zip

Hors réseau : l'archive seule. `--fixture EOG` écrit en plus le jeu de test
réel (tags du passif et du Z″ seulement) dans `tests/fixtures/quality/`.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import zipfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services import xbrl_facts  # noqa: E402

OUT_JSON = Path("docs/phase0/passif-reconstruit-servi.json")
FIXTURE_DIR = Path("tests/fixtures/quality")
# Comme la Phase 0 : les bilans des rapports annuels déposés depuis 2024.
FILED_SINCE = "2024-01-01"
NAMED = {"EOG": 821189, "KEX": 56047}
# Ce que le Z″ et la reconstruction lisent, pour un jeu de test réduit.
FIXTURE_TAGS = (
    "Liabilities", "LiabilitiesAndStockholdersEquity", "StockholdersEquity",
    "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest",
    "MinorityInterest", "LiabilitiesCurrent", "AssetsCurrent", "Assets",
    "RetainedEarningsAccumulatedDeficit", "OperatingIncomeLoss", "NetIncomeLoss",
    "Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax",
    "TemporaryEquityCarryingAmountIncludingPortionAttributableToNoncontrollingInterest",
    "TemporaryEquityCarryingAmountAttributableToParent",
    "RedeemableNoncontrollingInterestEquityCarryingAmount",
)


def _empty_concepts() -> dict[str, Any]:
    return {"liabilities": {"series": []}}


def _recent(row: dict[str, Any]) -> bool:
    return str(row.get("filed") or "") >= FILED_SINCE


def read_one(facts: dict[str, Any]) -> dict[str, Any] | None:
    taxonomy, currency = xbrl_facts.profile(facts)
    if taxonomy != xbrl_facts.USGAAP:
        return None
    closings = xbrl_facts.fiscal_year_ends(facts)
    fundamentals = {"liabilities": {"series": xbrl_facts.build_concept(
        facts, xbrl_facts.CONCEPTS["liabilities"], currency,
        (xbrl_facts.USGAAP,), closings)[0]}}
    published = {p["year"]: p for p in fundamentals["liabilities"]["series"]}
    # La règle sans le total publié : elle reconstruit TOUS les exercices.
    blind = xbrl_facts.liabilities_reconstructed(
        facts, taxonomy, currency, closings, _empty_concepts())
    served = xbrl_facts.liabilities_reconstructed(
        facts, taxonomy, currency, closings, fundamentals)
    judged = []
    for row in blind["series"]:
        pub = published.get(row["year"])
        if pub and _recent(row) and pub["end"] == row["end"] and pub["value"] > 0:
            judged.append({"year": row["year"], "l_star": row["value"],
                           "published": pub["value"],
                           "e": abs(row["value"] - pub["value"]) / pub["value"],
                           "minority_interest_filed": row["minority_interest_filed"]})
    withheld_blind = [w for w in blind["withheld"] if w["year"] in published]
    return {
        "judged": judged,
        "withheld_where_published": withheld_blind,
        "served": [r for r in served["series"] if _recent(r)],
        "served_withheld": [w for w in served["withheld"]],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--archive", required=True)
    parser.add_argument("--fixture", action="append", default=[])
    args = parser.parse_args(argv)
    started = time.time()
    archive = Path(args.archive)
    if not archive.exists():
        sys.stdout.write("archive absente\n")
        return 3

    judged: list[float] = []
    over: list[dict[str, Any]] = []
    withheld_published = Counter()
    served_years = 0
    served_issuers = 0
    served_withheld = Counter()
    minority_missing_over = 0
    named: dict[str, Any] = {}
    named_cik = {cik: sym for sym, cik in NAMED.items()}
    files = 0
    with zipfile.ZipFile(archive) as zf:
        for name in zf.namelist():
            if not name.endswith(".json"):
                continue
            files += 1
            facts = json.loads(zf.read(name))
            cik = int(facts.get("cik") or 0)
            out = read_one(facts)
            if cik in named_cik:
                sym = named_cik[cik]
                named[sym] = out
                if sym in args.fixture:
                    gaap = (facts.get("facts") or {}).get("us-gaap") or {}
                    slim = {
                        "cik": facts.get("cik"),
                        "entityName": facts.get("entityName"),
                        "facts": {"us-gaap": {t: gaap[t] for t in FIXTURE_TAGS if t in gaap}},
                        "_fixture": (f"bulk SEC companyfacts du 2026-11-23, {name}, "
                                     "tags du passif et du Z'' seulement "
                                     "(scripts/measure_passif_reconstruit_servi.py)"),
                    }
                    path = FIXTURE_DIR / f"{sym}_passif.json"
                    path.write_text(json.dumps(slim, ensure_ascii=False, separators=(",", ":")),
                                    encoding="utf-8")
            if out is None:
                continue
            # Un bilan jugé par émetteur, le plus récent : comme la Phase 0.
            if out["judged"]:
                row = max(out["judged"], key=lambda r: r["year"])
                judged.append(row["e"])
                if row["e"] > 0.01:
                    over.append({"cik": cik, "entity": facts.get("entityName"), **row})
                    if not row["minority_interest_filed"]:
                        minority_missing_over += 1
            for w in out["withheld_where_published"]:
                withheld_published[w["reason"]] += 1
            if out["served"]:
                served_issuers += 1
                served_years += len(out["served"])
            for w in out["served_withheld"]:
                served_withheld[w["reason"]] += 1

    n = len(judged)
    within_1 = sum(1 for e in judged if e <= 0.01)
    within_01 = sum(1 for e in judged if e <= 0.001)
    result = {
        "read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "archive": archive.name,
        "files": files,
        "judged_balance_sheets": n,
        "within_1_percent": within_1,
        "within_1_percent_share": round(within_1 / n, 4) if n else None,
        "within_0_1_percent_share": round(within_01 / n, 4) if n else None,
        "over_1_percent_minority_not_filed": minority_missing_over,
        "withheld_by_guards_where_published": dict(withheld_published),
        "served_issuers_filed_since_2024": served_issuers,
        "served_years_filed_since_2024": served_years,
        "served_withheld_all_years": dict(served_withheld),
        "named": named,
        "over_1_percent_largest": sorted(over, key=lambda r: -r["e"])[:20],
        "seconds": round(time.time() - started),
    }
    OUT_JSON.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    sys.stdout.write(
        f"juges {n}, a 1 %: {within_1} ({result['within_1_percent_share']}), "
        f"servis {served_issuers} emetteurs, {result['seconds']} s\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
