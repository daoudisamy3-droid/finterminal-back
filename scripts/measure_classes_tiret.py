"""Phase 0 de D19 — les actions de classe à tiret et la règle `is_us_ticker`.

Protocole : `docs/phase0/classes-tiret.md` (commité avant toute lecture au
MCP, `48aca13`). Deux entrées, aucune lecture réseau :

- l'instantané de la table SEC qu'embarque `edgartools` 5.49.0
  (`edgar/reference/data/company_tickers.parquet`), contrôlé par son SHA-256 —
  un autre fichier sort en 3 sans rien écrire ;
- les réponses MCP figées dans `docs/phase0/classes-tiret-brut.json`.

    python -m scripts.measure_classes_tiret [--json <f>]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs" / "phase0"
FROZEN = DOCS / "classes-tiret-brut.json"
OUT = DOCS / "classes-tiret.json"

SNAPSHOT_SHA256 = "992d61ad828ae74192f261e4c2a891966c69928ca56bd092d636c7d001e0b562"

STRICT = re.compile(r"^[A-Z]{1,5}$")
DASH_ONE = re.compile(r"^[A-Z]{1,5}-[A-Z]$")
DASH_MORE = re.compile(r"^[A-Z]{1,5}-[A-Z]{2,}$")

#: Protocole §3 (C2), fixé avant la lecture. `class` l'emporte sur le reste.
PREFERRED_WORDS = ("preferred", "pfd", "pref", "depositary", "%", "series")


def snapshot_path() -> Path:
    import edgar  # noqa: PLC0415 — seule la donnée embarquée est lue

    return Path(edgar.__file__).resolve().parent / "reference" / "data" / "company_tickers.parquet"


def census(rows: list[tuple[str, str]]) -> dict[str, Any]:
    """`rows` = (ticker, cik). Formes, panel à une lettre, voisins par CIK."""
    tickers = [t.upper() for t, _ in rows]
    by_cik: dict[str, list[str]] = {}
    for t, cik in rows:
        by_cik.setdefault(cik, []).append(t.upper())
    panel = sorted(t for t in tickers if DASH_ONE.match(t))
    cik_of = {t.upper(): c for t, c in rows}
    orphans = sorted({
        cik_of[t] for t in panel
        if not any(STRICT.match(s) for s in by_cik[cik_of[t]])
    })
    return {
        "rows": len(tickers),
        "strict": sum(1 for t in tickers if STRICT.match(t)),
        "dash_one_letter": len(panel),
        "dash_two_or_more": sum(1 for t in tickers if DASH_MORE.match(t)),
        "other": sum(
            1 for t in tickers
            if not (STRICT.match(t) or DASH_ONE.match(t) or DASH_MORE.match(t))
        ),
        "panel": panel,
        "panel_ending_p": [t for t in panel if t.endswith("-P")],
        "ciks_without_strict_ticker": orphans,
        "panel_symbols_of_those_ciks": [t for t in panel if cik_of[t] in orphans],
    }


def classify(profile: dict[str, Any]) -> str:
    if profile.get("quoteType") != "EQUITY":
        return "preferred"
    names = " ".join(n for n in (profile.get("longName"), profile.get("shortName")) if n).lower()
    if "class" in names:
        return "common_class"
    if any(w in names for w in PREFERRED_WORDS):
        return "preferred"
    return "common_class"


def measure(snapshot: dict[str, Any], frozen: dict[str, Any]) -> dict[str, Any]:
    profiles = {p["symbol"]: p for p in frozen["profiles"]}
    panel = snapshot["panel"]

    served = [s for s in panel if profiles.get(s, {}).get("http_status") == 200]
    not_served = [s for s in panel if s not in served]

    kinds = {s: classify(profiles[s]) for s in served}
    ending_p = [s for s in served if s.endswith("-P")]
    others = [s for s in served if not s.endswith("-P")]
    p_preferred = [s for s in ending_p if kinds[s] == "preferred"]
    others_preferred = [s for s in others if kinds[s] == "preferred"]
    letter_rule_holds = len(p_preferred) == len(ending_p) and not others_preferred

    out_of_cov = [
        s for s in served
        if profiles[s].get("sec_entity_unavailable_reason") == "out_of_coverage"
    ]

    fl = frozen["fundamentals_long"]
    a_eps = {r["year"]: r["value"] for r in fl["BRK-A"]["eps_diluted"]}
    b_eps = {r["year"]: r["value"] for r in fl["BRK-B"]["eps_diluted"]}
    eps_ratio = {
        y: round(a_eps[y] / b_eps[y], 3) for y in sorted(a_eps) if y in b_eps and b_eps[y]
    }
    b = fl["BRK-B"]
    b_dil = {r["year"]: r["value"] for r in b["shares_outstanding_diluted"]}
    b_end = {r["year"]: r["value"] for r in b["shares_outstanding_end"]}
    share_basis_ratio = {
        y: round(b_dil[y] / b_end[y], 1) for y in sorted(b_dil) if y in b_end and b_end[y]
    }

    return {
        "snapshot": snapshot,
        "C1_existence": {"served": len(served), "panel": len(panel), "not_served": not_served},
        "C2_class_or_preferred": {
            "kinds": kinds,
            "ending_p": len(ending_p),
            "ending_p_preferred": p_preferred,
            "others": len(others),
            "others_preferred": others_preferred,
            "letter_rule_holds": letter_rule_holds,
        },
        "C3_out_of_coverage": {"count": len(out_of_cov), "of": len(served)},
        "C4_eps_ratio_brk_a_over_b_yahoo": eps_ratio,
        "outside_protocol_brk_b_diluted_over_end_shares_yahoo": share_basis_ratio,
        "sources": {s: profiles[s]["source"] for s in served},
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", type=Path, default=OUT)
    args = ap.parse_args(argv)

    path = snapshot_path()
    if not path.exists():
        sys.stdout.write("instantane SEC absent : rien ecrit\n")
        return 3
    if hashlib.sha256(path.read_bytes()).hexdigest() != SNAPSHOT_SHA256:
        sys.stdout.write("instantane SEC different de celui du protocole : rien ecrit\n")
        return 3

    import pandas as pd  # noqa: PLC0415

    df = pd.read_parquet(path)
    snap = census(list(zip(df["ticker"].astype(str), df["cik"].astype(str))))
    frozen = json.loads(FROZEN.read_text(encoding="utf-8"))
    result = measure(snap, frozen)
    args.json.write_text(
        json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )
    c2 = result["C2_class_or_preferred"]
    sys.stdout.write(
        f"C1 {result['C1_existence']['served']}/{result['C1_existence']['panel']} ; "
        f"C2 -P preferentielles {len(c2['ending_p_preferred'])}/{c2['ending_p']}, "
        f"autres {len(c2['others_preferred'])}/{c2['others']}, "
        f"regle de lettre {'tenue' if c2['letter_rule_holds'] else 'non tenue'} ; "
        f"C3 {result['C3_out_of_coverage']['count']}/{result['C3_out_of_coverage']['of']} ; "
        f"C4 {result['C4_eps_ratio_brk_a_over_b_yahoo']}\n"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
