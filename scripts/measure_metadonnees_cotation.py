"""Phase 0 de R33 - premiere cotation, place, fuseau.

Relit `docs/phase0/metadonnees-cotation-gel.json`, recopie des reponses
`ticker_profile` du MCP FinTerminal : aucun reseau, rejouable au bit pres.

    python -m scripts.measure_metadonnees_cotation

Sort en 3 sans rien ecrire si le gel manque.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FROZEN = ROOT / "docs" / "phase0" / "metadonnees-cotation-gel.json"
FIELDS = ("exchange_name", "exchangeTimezoneName", "firstTradeDateMilliseconds")


def first_trade_iso(ms: int | None) -> str | None:
    if ms is None:
        return None
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).date().isoformat()


def coverage(symbols: dict[str, dict]) -> dict[str, dict[str, bool]]:
    """Par titre, quels des trois champs sont servis (non nuls)."""
    return {s: {f: row.get(f) is not None for f in FIELDS} for s, row in symbols.items()}


def main() -> int:
    if not FROZEN.exists():
        sys.stdout.write("gel absent : " + str(FROZEN) + "\n")
        return 3
    gel = json.loads(FROZEN.read_text(encoding="utf-8"))
    symbols = gel["symbols"]
    cov = coverage(symbols)
    for s, row in symbols.items():
        flags = " ".join(f"{f}={'oui' if cov[s][f] else 'non'}" for f in FIELDS)
        sys.stdout.write(
            f"{s:8s} {row['source']:9s} {flags} "
            f"premiere_seance={first_trade_iso(row['firstTradeDateMilliseconds'])} "
            f"ipoDate={row['ipoDate']}\n"
        )
    by_source: dict[str, list[bool]] = {}
    for s, row in symbols.items():
        by_source.setdefault(row["source"], []).append(all(cov[s].values()))
    for src, oks in sorted(by_source.items()):
        sys.stdout.write(f"{src}: {sum(oks)}/{len(oks)} titres avec les trois champs\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
