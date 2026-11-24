"""Extrait de `company_tickers_exchange.json` pour les tests de R30-1b.

Relit le fichier déposé par R30-1a
(`python -m scripts.measure_poids_company_tickers_exchange`, dans `mesures/`)
et n'en garde que les lignes RÉELLES dont les tests ont besoin : les cotations
US des recherches figées dans `tests/fixtures/discovery/`, plus un exemple de
chaque libellé de place (dont `CBOE`, `TXSE` et un `exchange: null`). Aucune
ligne n'est écrite à la main : un symbole absent du fichier reste absent.

    .venv/Scripts/python -m scripts.extract_sec_exchange_fixtures
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "mesures" / "company_tickers_exchange.json"
OUT = ROOT / "tests" / "fixtures" / "discovery" / "sec_company_tickers_exchange_extract.json"

# Les cotations US des recherches figées, plus le préfixe `RIO`, plus
# Berkshire (classe à tiret, D19) : présentes ou non, on les cherche toutes.
SYMBOLS = (
    "RIO", "RTNTF", "AIXXF", "AIIXY", "AAPL", "APLE", "SNY", "SNYNF",
    "SAN", "BSBR", "BSAC", "RIOT", "RIOFF", "RIOX", "RTYY", "BRK-B",
)
# Un exemple de chaque libellé, pris au premier rang de la table.
LABELS = ("CBOE", "TXSE", None)


def main() -> int:
    if not SOURCE.exists():
        sys.stdout.write(f"absent : {SOURCE} (lancer R30-1a d'abord)\n")
        return 2
    raw = json.loads(SOURCE.read_text(encoding="utf-8"))
    rows = raw["data"]
    by_ticker = {r[2]: r for r in rows}
    kept = [by_ticker[s] for s in SYMBOLS if s in by_ticker]
    for label in LABELS:
        kept.append(next(r for r in rows if r[3] == label))
    OUT.write_text(
        json.dumps({"fields": raw["fields"], "data": kept}, ensure_ascii=False, indent=1)
        + "\n",
        encoding="utf-8",
    )
    sys.stdout.write(f"{len(kept)} lignes ecrites dans {OUT.name}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
