"""Phase 0 du lot 12 — ce que le fil d'actualités sert, et à qui il parle.

Protocole : `docs/phase0/actualites-regles.md` (commité avant la lecture du
fil). Relit le fil figé `docs/phase0/actualites-fil.json` : aucun réseau,
aucune base, aucun aléa, rejouable au bit près. Aucun texte n'est jugé : la
sonde compte des titres qui portent un nom ou un symbole.

    python -m scripts.measure_actualites_regles [--json <f>]
"""

from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any

from app.services.committee_risks import label_key

DOCS = Path(__file__).resolve().parents[1] / "docs" / "phase0"
FROZEN = DOCS / "actualites-fil.json"
OUT = DOCS / "actualites-regles.json"

#: Protocole §3, R_nom : mots retirés en fin de nom, liste fermée.
SUFFIXES = frozenset(
    "inc corp corporation co company group plc ltd limited se ag sa nv "
    "holdings class a common stock".split()
)
#: Protocole §3, R_symbole : préfixes de place reconnus devant le symbole.
PREFIXES = ("NYSE", "NASDAQ", "XETRA", "TSE")
#: Protocole §4.
FED_PER_30_DAYS = 4
MIN_FED_SYMBOLS = 6


def short_name(company: str) -> str:
    """Nom court : clé du lot 11d, puis formes juridiques retirées en fin."""
    s = label_key(company)
    while True:
        s = s.rstrip(" .,")
        words = s.split(" ")
        if len(words) > 1 and words[-1].strip(".,") in SUFFIXES:
            s = " ".join(words[:-1])
            continue
        return s


def bare_symbol(symbol: str) -> str:
    return symbol.split(".")[0]


def matches_name(title: str, name: str) -> bool:
    pattern = r"(?<!\w)" + re.escape(name) + r"(?!\w)"
    return re.search(pattern, label_key(title)) is not None


def matches_symbol(title: str, symbol: str) -> bool:
    sym = re.escape(bare_symbol(symbol))
    if re.search(r"\(\s*" + sym + r"\s*\)", title, re.IGNORECASE):
        return True
    prefixes = "|".join(PREFIXES)
    return re.search(rf"(?:{prefixes})\s*:\s*{sym}(?!\w)", title, re.IGNORECASE) is not None


def _parse(ts: str) -> datetime:
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


def measure(frozen: dict[str, Any]) -> dict[str, Any]:
    read_at = _parse(frozen["read_at"])
    limit = frozen["args"]["limit"]
    route_days = frozen["route_window_days"]
    per_symbol: dict[str, Any] = {}
    sites: Counter[str] = Counter()
    for symbol, row in frozen["symbols"].items():
        arts = row["articles"]
        name = short_name(row["company"])
        n = len(arts)
        r_nom = [a for a in arts if matches_name(a[2], name)]
        r_sym = [a for a in arts if matches_symbol(a[2], symbol)]
        attached = [a for a in arts if a in r_nom or a in r_sym]
        keys = Counter(label_key(a[2]) for a in arts)
        sites.update(a[1] for a in arts)
        truncated = n >= limit
        if n == 0:
            window = None
        elif truncated:
            window = (read_at - _parse(arts[-1][0])).total_seconds() / 86400
        else:
            window = float(route_days)
        rate = None if window is None else round(len(attached) * 30 / window, 2)
        per_symbol[symbol] = {
            "source": row["source"],
            "company": row["company"],
            "short_name": name,
            "articles": n,
            "newest": arts[0][0] if arts else None,
            "oldest": arts[-1][0] if arts else None,
            "truncated": truncated,
            "window_days": None if window is None else round(window, 2),
            "duplicate_titles": sum(c - 1 for c in keys.values() if c > 1),
            "r_nom": len(r_nom),
            "r_symbole": len(r_sym),
            "r_symbole_only": len([a for a in r_sym if a not in r_nom]),
            "attached": len(attached),
            "attached_share": None if n == 0 else round(len(attached) / n, 4),
            "attached_per_30_days": rate,
            "fed": rate is not None and rate >= FED_PER_30_DAYS,
            "not_attached_titles": [a[2] for a in arts if a not in attached],
        }
    total = sum(v["articles"] for v in per_symbol.values())
    attached_total = sum(v["attached"] for v in per_symbol.values())
    shares = [v["attached_share"] for v in per_symbol.values() if v["attached_share"] is not None]
    fed = [s for s, v in per_symbol.items() if v["fed"]]
    return {
        "protocol": "docs/phase0/actualites-regles.md",
        "frozen": "docs/phase0/actualites-fil.json",
        "read_at": frozen["read_at"],
        "panel": list(per_symbol),
        "per_symbol": per_symbol,
        "panel_totals": {
            "articles": total,
            "attached": attached_total,
            "attached_share": round(attached_total / total, 4) if total else None,
            "median_symbol_share": round(statistics.median(shares), 4) if shares else None,
            "symbols_without_articles": [s for s, v in per_symbol.items() if v["articles"] == 0],
            "sites": dict(sites.most_common()),
        },
        "criterion": {
            "fed_per_30_days": FED_PER_30_DAYS,
            "min_fed_symbols": MIN_FED_SYMBOLS,
            "fed_symbols": fed,
            "fed_count": len(fed),
            "continue_on_news_feed": len(fed) >= MIN_FED_SYMBOLS,
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", type=Path, default=OUT)
    args = parser.parse_args(argv)
    result = measure(json.loads(FROZEN.read_text(encoding="utf-8")))
    args.json.write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    c = result["criterion"]
    sys.stdout.write(
        f"alimentes {c['fed_count']}/{len(result['panel'])} "
        f"(seuil {c['min_fed_symbols']}) continuer={c['continue_on_news_feed']}\n"
    )
    for s, v in result["per_symbol"].items():
        sys.stdout.write(
            f"{s:8} src={v['source']:8} n={v['articles']:3} rattaches={v['attached']:3} "
            f"nom={v['r_nom']:3} sym={v['r_symbole']:3} fen={v['window_days']} "
            f"debit30={v['attached_per_30_days']} nom_court={v['short_name']!r}\n"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
