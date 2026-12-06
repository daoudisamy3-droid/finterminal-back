"""D125-0 — l'évolution GDPNow du trimestre en un ou plusieurs blocs de colonnes.

    .venv/Scripts/python -m scripts.measure_gdpnow_blocs <classeur.xlsx>

**LECTURE SEULE.** Lit un classeur déjà téléchargé (`ATLANTAFED_GDPNOW_XLSX_URL`)
et écrit `docs/phase0/gdpnow-blocs.json`. Critères dans
`docs/phase0/gdpnow-blocs.md`, commités avant la mesure (`d15882b9`).

Sortie : 0 si C1, C2 et C3 passent ; 1 si l'un échoue ; 2 si un en-tête
inattendu empêche la lecture (C1).
"""

from __future__ import annotations

import hashlib
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

import openpyxl

OUT = Path(__file__).resolve().parents[1] / "docs" / "phase0" / "gdpnow-blocs.json"
BLOCK = ("Date", "Major Releases", "GDP*")
FRED = {"date": "2026-12-01", "value": 3.1036}  # relu au MCP le 2026-12-06 à 23:51 UTC
MATCH_TOL = 1e-3


def _iso(v: Any) -> str | None:
    return v.date().isoformat() if isinstance(v, datetime) else None


def blocks(header: list[Any]) -> list[int] | None:
    """Colonnes de début des blocs ; `None` si une cellule d'en-tête sort du motif."""
    starts, i = [], 0
    while i < len(header):
        if header[i] is None:
            i += 1
            continue
        if tuple(header[i : i + 3]) != BLOCK:
            return None
        starts.append(i)
        i += 3
    return starts


def main(argv: list[str]) -> int:
    path = Path(argv[0])
    body = path.read_bytes()
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    rows = list(wb["CurrentQtrEvolution"].iter_rows(values_only=True))
    header = list(rows[0])
    starts = blocks(header)
    out: dict[str, Any] = {
        "workbook_sha256": hashlib.sha256(body).hexdigest(),
        "workbook_bytes": len(body),
        "header": [h for h in header if h is not None],
        "block_starts": starts,
    }
    if starts is None:
        out["verdict"] = "C1 echoue : en-tete hors motif"
        OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print("C1 echoue")
        return 2

    per_block, union = [], []
    for s in starts:
        got = [
            {"date": _iso(r[s]), "releases": r[s + 1], "gdp": r[s + 2]}
            for r in rows[1:]
            if len(r) > s + 2 and isinstance(r[s], datetime) and isinstance(r[s + 2], (int, float))
        ]
        per_block.append({"start_column": s, "rows": len(got),
                          "first": got[0]["date"] if got else None, "last": got[-1]["date"] if got else None})
        union.extend(got)
    union.sort(key=lambda e: e["date"])
    out["blocks"] = per_block
    out["union"] = union

    arch = list(wb["TrackingArchives"].iter_rows(values_only=True))
    head = list(arch[0])
    i_gdp = head.index("GDP Nowcast")
    lines = [(r[0], r[1], r[i_gdp]) for r in arch[1:] if isinstance(r[0], datetime) and isinstance(r[1], datetime)]
    quarter = max(q for _, q, _ in lines)
    archived = sorted(
        ({"date": _iso(f), "gdp": v} for f, q, v in lines if q == quarter and isinstance(v, (int, float))),
        key=lambda e: e["date"],
    )
    out["archives_quarter_end"] = _iso(quarter)
    out["archives_current_quarter_count"] = len(archived)

    # C2b, AJOUTÉ APRÈS LECTURE : `TrackingArchives` ne porte que les trimestres
    # clos (C2 inapplicable). L'onglet `Table` liste les estimations du trimestre
    # en cours en UN bloc, de « Initial GDPNow » à la première ligne vide, puis
    # le maximum et le minimum du trimestre sur des lignes à part.
    table = list(wb["Table"].iter_rows(values_only=True))
    est, started = [], False
    for r in table[1:]:
        if isinstance(r[1], str) and r[1].startswith("Initial GDPNow"):
            started = True
        if not started:
            continue
        if not isinstance(r[0], datetime):
            break
        est.append({"date": _iso(r[0]), "gdp": r[2]})
    wb.close()
    by_date = {u["date"]: u["gdp"] for u in union}
    c2b = bool(est) and all(e["date"] in by_date and abs(by_date[e["date"]] - e["gdp"]) <= 1e-9 for e in est)
    out["table_estimates"] = est
    out["union_not_in_table"] = sorted(set(by_date) - {e["date"] for e in est})

    c2 = len(archived) == len(union)
    c3 = bool(union) and union[-1]["date"] == FRED["date"] and abs(union[-1]["gdp"] - FRED["value"]) <= MATCH_TOL
    out["first_block_last"] = per_block[0]["last"]
    out["criteria"] = {
        "C1": True,
        "C2": "inapplicable" if _iso(quarter) < union[0]["date"] else c2,
        "C2b_after_reading": c2b,
        "C3": c3,
    }
    ok = c2b and c3
    out["verdict"] = "lire tous les blocs" if ok else "ne pas corriger par blocs"
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("blocs", [(b["start_column"], b["rows"], b["first"], b["last"]) for b in per_block])
    print("union", len(union), "table", len(est), "hors table", out["union_not_in_table"], "C2b", c2b, "C3", c3)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
