"""D149 : combien de fois le contrat coté d'un `…=F` est refusé, et par quelle branche.

Critères écrits avant toute lecture (`docs/phase0/contrat-refus.md`). Lit la
chaîne de l'application, en parallèle sur les neuf symboles comme la route :

    python -m scripts.measure_contrat_refus [tours]

Réseau (Yahoo). Sort en 3 sans rien écrire si aucun symbole ne répond.
"""

from __future__ import annotations

import asyncio
import json
import logging
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from app.services.yfinance_service import YFinanceService

OUT = Path(__file__).resolve().parents[1] / "docs" / "phase0" / "contrat-refus.json"


class _Refusals(logging.Handler):
    def __init__(self) -> None:
        super().__init__()
        self.messages: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        if "contrat" in record.getMessage():
            self.messages.append(record.getMessage())


async def _run(rounds: int) -> list[dict]:
    handler = _Refusals()
    logging.getLogger("app.services.yfinance_service").addHandler(handler)
    service = YFinanceService(cache=None)  # le relevé ne passe par aucun cache
    out = []
    for _ in range(rounds):
        handler.messages = []
        started = time.monotonic()
        snapshot = await service.get_ycommodities_snapshot()
        out.append(
            {
                "at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "seconds": round(time.monotonic() - started, 1),
                "answered": sum(v is not None for v in snapshot.values()),
                "refused": sorted(
                    v["symbol"]
                    for v in snapshot.values()
                    if v and v["closes_basis"] == "futures_contract_unavailable"
                ),
                "warnings": handler.messages,
            }
        )
    await service.close()
    return out


def main() -> int:
    rounds = int(sys.argv[1]) if len(sys.argv) > 1 else 20
    result = asyncio.run(_run(rounds))
    if not any(r["answered"] for r in result):
        sys.stdout.write("aucune reponse de la source\n")
        return 3
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for r in result:
        sys.stdout.write(f"{r['at']} {r['seconds']}s {r['answered']}/9 refus={r['refused']}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
