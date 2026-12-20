"""D233 — Phase 0 : la raison d'un coût de la dette vide nomme-t-elle le bon poste ?

`_cost_of_debt_one_year` rendait `debt_not_reported` dès que `total_debt` est
`null` aux deux bouts, même quand une jambe (long terme, courante) est publiée
(`NAVN`). Cette sonde passe l'archive SEC par le code servi et compte, par raison,
les émetteurs au coût de la dette vide faute de dette. Protocole et critères,
écrits avant la lecture : `docs/phase0/cout-dette-raison.md`.

    python -m scripts.measure_cout_dette_raison --archive mesures/companyfacts.zip

Hors réseau : l'archive seule.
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

from app.services import dcf  # noqa: E402
from app.services import quality_scores as qs  # noqa: E402
from app.services.xbrl_facts import extract_fundamentals  # noqa: E402

OUT_JSON = Path("docs/phase0/cout-dette-raison.json")
MIN_YEAR = 2024
NAMED_CIK = 1639723  # NAVN


def classify(raw: dict[str, Any]) -> dict[str, Any] | None:
    fundamentals = extract_fundamentals(raw)
    series = qs._Series(fundamentals)
    classified = series.has_any("assets_current") or series.has_any("liabilities_current")
    years = sorted(series.values.get("net_income", {}), reverse=True)
    if not classified or not years or years[0] < MIN_YEAR:
        return None
    year = years[0]
    one = dcf._cost_of_debt_one_year(series, year)
    line: dict[str, Any] = {
        "cik": int(raw.get("cik") or 0), "entity": raw.get("entityName"),
        "taxonomy": fundamentals.get("taxonomy"), "year": year,
        "value_known": one["value"] is not None, "reason": one["reason"],
    }
    if one["value"] is not None or one["debt_end"] is not None or one["debt_begin"] is not None:
        return line
    if one["reason"] in (dcf.REASON_NO_INTEREST,):
        return line
    ends = []
    for y in (year, year - 1):
        ltd = series.value("long_term_debt", y)
        ends.append({
            "year": y, "long_term_debt": dcf._f(ltd),
            "current": any(series.value(c, y) is not None for c in (
                "debt_current", "long_term_debt_current", "short_term_borrowings")),
        })
    line["leg_published"] = any(e["long_term_debt"] is not None or e["current"] for e in ends)
    line["ends"] = ends
    return line


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--archive", type=Path, required=True)
    args = parser.parse_args()
    started = time.monotonic()

    counts: Counter = Counter()
    reasons: Counter = Counter()
    empty: list[dict[str, Any]] = []
    with zipfile.ZipFile(args.archive) as zf:
        for name in zf.namelist():
            if not name.startswith("CIK") or not name.endswith(".json"):
                continue
            counts["files"] += 1
            try:
                line = classify(json.loads(zf.read(name)))
            except Exception as exc:  # noqa: BLE001 - compté et nommé
                counts["error:" + type(exc).__name__] += 1
                continue
            if line is None:
                counts["outside_population"] += 1
                continue
            counts["population"] += 1
            reasons[str(line["reason"])] += 1
            if "leg_published" in line:
                empty.append(line)

    no_leg = [r for r in empty if not r["leg_published"]]
    with_leg = [r for r in empty if r["leg_published"]]
    named = [r for r in empty if r["cik"] == NAMED_CIK]
    c1 = bool(named) and named[0]["reason"] == "current_debt_not_reported"
    c3_exceptions = [r for r in empty if r["reason"] == dcf.REASON_NO_DEBT and r["leg_published"]]
    out = {
        "read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "archive": str(args.archive),
        "counts": dict(counts),
        "reasons_served": dict(reasons.most_common()),
        "empty_for_missing_debt": len(empty),
        "empty_no_leg_published": len(no_leg),
        "empty_a_leg_published": len(with_leg),
        "by_reason_with_leg": dict(Counter(r["reason"] for r in with_leg)),
        "C1": {"named_line": named[0] if named else None, "passes": c1},
        "C3": {"exceptions": len(c3_exceptions), "passes": not c3_exceptions},
        "seconds": round(time.monotonic() - started),
    }
    OUT_JSON.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(f"ecrit {OUT_JSON} en {out['seconds']} s\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
