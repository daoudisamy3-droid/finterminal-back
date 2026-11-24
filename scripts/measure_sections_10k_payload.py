"""Le poids du payload servi par `/tenk-sections` sur les deux gels (R47-1b).

Hors réseau : rejoue `classify` puis `build_payload` sur chaque titre des gels de
R47-0 et R47-0b, tel que le job l'écrirait, et imprime le poids JSON compact de
la réponse entière et les écarts servis, du plus léger au plus lourd.

    python -m scripts.measure_sections_10k_payload
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from app.routes import tenk_sections as route
from app.services.tenk_sections import classify

PHASE0 = Path(__file__).resolve().parents[1] / "docs" / "phase0"
GELS = ("sections-10k-brut.json", "sections-10k-bornes-brut.json")
CHECKED = date(2026, 11, 28)


def payloads() -> list[tuple[int, str, dict]]:
    raw: dict = {}
    for name in GELS:
        raw.update(json.loads((PHASE0 / name).read_text(encoding="utf-8"))["symbols"])
    out = []
    for symbol, row in raw.items():
        rows = []
        for f in row["filings"][:2]:
            items = classify({it: c.get("chars") for it, c in f["items"].items()},
                             f["items"]["1A"].get("heads") or [])
            rows.append({"accession_no": f["accession_no"],
                         "filing_date": date.fromisoformat(f["filing_date"]),
                         "period_of_report": date.fromisoformat(f["period"]),
                         "primary_document": f["primary_document"], "read_on": CHECKED,
                         "items": json.dumps(items), "error": None})
        data = route.build_payload(cik=row["filings"][0]["cik"], checked_on=CHECKED,
                                   tenk_count=row["tenk_count"], rows=rows, today=CHECKED)
        body = {"source": route.SOURCE, "data": data, "symbol": symbol, "family": route.FAMILY}
        size = len(json.dumps(body, separators=(",", ":"), ensure_ascii=False).encode())
        out.append((size, symbol, data))
    return sorted(out, key=lambda t: t[0])


def main() -> int:
    rows = payloads()
    for size, symbol, data in rows:
        changes = {s["item"]: s["change_pct"] if s["change_reason"] is None else s["change_reason"]
                   for s in data["sections"]}
        print(f"{symbol:5} {size:5d} o  {changes}")
    print(f"{len(rows)} titres ; plus léger {rows[0][0]} o ({rows[0][1]}), "
          f"plus lourd {rows[-1][0]} o ({rows[-1][1]})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
