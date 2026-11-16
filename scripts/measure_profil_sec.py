"""Phase 0 de R7 — le profil enrichi depuis l'index `submissions` de la SEC.

Protocole : `docs/phase0/profil-sec.md` (commité avant la lecture, `3f13345`).
Relit les points figés `docs/phase0/profil-sec-brut.json` et les index des
deux CIK déjà figés dans `tests/fixtures/cik_cinq_familles/` : aucun réseau,
aucune base, rejouable au bit près.

    python -m scripts.measure_profil_sec [--json <f>]
    python -m scripts.measure_profil_sec --freeze <réponse MCP>... --extra <f>

`--freeze` réécrit les points figés à partir des réponses brutes de
`ticker_filings` enregistrées par le client MCP, en ne gardant que les champs
d'entité du protocole §2, `cik_source` et la taille servie — jamais `filings`.
Un symbole hors couverture SEC se fige avec `--out-of-coverage SYM` ; `--extra`
ajoute les réponses que le client a rendues en ligne, recopiées dans
`docs/phase0/profil-sec-transcrit.json`.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs" / "phase0"
FROZEN = DOCS / "profil-sec-brut.json"
OUT = DOCS / "profil-sec.json"
FIXTURES = ROOT / "tests" / "fixtures" / "cik_cinq_familles"

#: Protocole §1.
PANEL = (
    "RIO", "AIXA.DE", "EOG", "TMDX", "TTAN", "RS", "MPWR", "KEX", "ARDX", "6525.T",
    "XOM", "CLBK", "DMRC",
)
#: Les émetteurs dont les DEUX index sont figés (`docs/phase0/cik-cinq-familles.md`).
TWO_CIK = ("XOM", "CLBK", "DMRC")
#: Protocole §2.
FIELDS = (
    "cik", "name", "entityType", "sic", "sicDescription", "category",
    "fiscalYearEnd", "exchanges", "tickers", "stateOfIncorporation", "ownerOrg",
)
#: Les quatre champs de la feuille (protocole §3, C1).
LEAF = ("sic", "category", "fiscalYearEnd", "exchanges")
#: Seuils du protocole §3.
C1_MIN_SHARE = 0.80
C4_MAX_BYTES = 1024
CATEGORY_SEPARATOR = "<br>"


def _compact(obj: Any) -> int:
    """Taille au format SERVI (JSON compact), cf. la doctrine."""
    return len(json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode())


def _empty(value: Any) -> bool:
    return value is None or value == "" or value == []


def freeze(
    paths: list[str], out_of_coverage: list[str], extra: str | None = None
) -> dict[str, Any]:
    rows: dict[str, Any] = {}
    if extra:
        rows.update(json.loads(Path(extra).read_text(encoding="utf-8"))["rows"])
    for p in paths:
        raw = Path(p).read_text(encoding="utf-8")
        body = json.loads(raw)["body"]
        data = body["data"]
        source = data.get("cik_source") or {}
        rows[body["symbol"]] = {
            "http_status": 200,
            "served_bytes": len(raw.encode()),
            "entity": {k: data.get(k) for k in FIELDS},
            "cik_source": {
                k: source.get(k)
                for k in ("cik", "merged", "reporting_cik", "reporting_entity_name")
            },
        }
    for sym in out_of_coverage:
        rows[sym] = {"http_status": 404, "error": "out_of_coverage"}
    missing = [s for s in PANEL if s not in rows]
    if missing:
        raise SystemExit(f"panel incomplet, manquent : {missing}")
    return {
        "read_on": "2026-11-16",
        "tool": "ticker_filings",
        "rows": {s: rows[s] for s in PANEL},
    }


def _fixture(sym: str, side: str) -> dict[str, Any] | None:
    path = FIXTURES / f"submissions_{sym}_{side}.json"
    if not path.exists():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    return {k: data.get(k) for k in FIELDS}


def measure(frozen: dict[str, Any]) -> dict[str, Any]:
    rows = frozen["rows"]
    served = {s: r for s, r in rows.items() if r["http_status"] == 200}

    # C1 — couverture des quatre champs, sur les seuls titres servis.
    c1 = {}
    for field in LEAF:
        present = [s for s, r in served.items() if not _empty(r["entity"][field])]
        c1[field] = {
            "present": len(present),
            "served": len(served),
            "share": round(len(present) / len(served), 4) if served else None,
            "missing": sorted(set(served) - set(present)),
        }
    c1_pass = all(v["share"] is not None and v["share"] >= C1_MIN_SHARE for v in c1.values())

    # C2 — les deux CIK, champ par champ, sur les index figés.
    c2: dict[str, Any] = {}
    diverging: set[str] = set()
    for sym in TWO_CIK:
        table, reporting = _fixture(sym, "table"), _fixture(sym, "reporting")
        if table is None or reporting is None:
            continue
        diff = {
            k: {"table": table[k], "reporting": reporting[k]}
            for k in FIELDS
            if k != "cik" and table[k] != reporting[k]
        }
        diverging |= set(diff)
        served_entity = served.get(sym, {}).get("entity") or {}
        c2[sym] = {
            "merged_now": (served.get(sym, {}).get("cik_source") or {}).get("merged"),
            "served_entity_is": (
                "table" if served_entity.get("cik") == table["cik"]
                else "reporting" if served_entity.get("cik") == reporting["cik"]
                else None
            ),
            "diverging_fields": diff,
        }

    # C3 — formes.
    with_sep = sorted(
        s for s, r in served.items()
        if CATEGORY_SEPARATOR in (r["entity"]["category"] or "")
    )
    fye = {s: r["entity"]["fiscalYearEnd"] for s, r in served.items()}
    fye_ok = all(isinstance(v, str) and len(v) == 4 and v.isdigit() for v in fye.values())
    not_december = sorted(s for s, v in fye.items() if v and not v.startswith("12"))
    multi_listing = {
        s: {"tickers": r["entity"]["tickers"], "exchanges": r["entity"]["exchanges"]}
        for s, r in served.items()
        if len(r["entity"]["exchanges"] or []) > 1
    }

    # C4 — poids du bloc relayé contre l'index entier.
    block = {s: _compact({k: r["entity"][k] for k in FIELDS}) for s, r in served.items()}
    c4_max = max(block.values()) if block else None
    index_bytes = {s: r["served_bytes"] for s, r in served.items()}

    return {
        "protocol": "docs/phase0/profil-sec.md",
        "panel": list(PANEL),
        "out_of_coverage": sorted(set(rows) - set(served)),
        "C1": {"by_field": c1, "threshold": C1_MIN_SHARE, "pass": c1_pass},
        "C2": {
            "by_issuer": c2,
            "fields_diverging_somewhere": sorted(diverging),
            "leaf_fields_diverging": sorted(diverging & set(LEAF)),
        },
        "C3": {
            "category_separator": CATEGORY_SEPARATOR,
            "category_with_separator": with_sep,
            "fiscal_year_end_all_mmdd": fye_ok,
            "fiscal_year_end_not_december": {s: fye[s] for s in not_december},
            "several_listings": multi_listing,
        },
        "C4": {
            "block_bytes_by_symbol": block,
            "block_bytes_max": c4_max,
            "threshold": C4_MAX_BYTES,
            "pass": c4_max is not None and c4_max < C4_MAX_BYTES,
            "index_bytes_by_symbol": index_bytes,
        },
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--freeze", nargs="*")
    ap.add_argument("--out-of-coverage", nargs="*", default=[])
    ap.add_argument("--extra")
    ap.add_argument("--json", default=str(OUT))
    args = ap.parse_args(argv)

    if args.freeze:
        frozen = freeze(args.freeze, args.out_of_coverage, args.extra)
        FROZEN.write_text(
            json.dumps(frozen, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
        )
    frozen = json.loads(FROZEN.read_text(encoding="utf-8"))
    result = measure(frozen)
    Path(args.json).write_text(
        json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )
    sys.stdout.write(
        f"C1 {'passe' if result['C1']['pass'] else 'echoue'} ; "
        f"C2 champs divergents {result['C2']['fields_diverging_somewhere']} ; "
        f"C4 max {result['C4']['block_bytes_max']} o\n"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
