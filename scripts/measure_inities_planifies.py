"""D57 — Phase 0 : l'étape `insiders` seule, planifiée, sans l'archive de 1,41 Go.

Trois questions, protocole écrit avant la lecture dans
`docs/phase0/inities-planifies.md` :

1. **Coût** de l'étape sans archive : téléchargement du jeu le plus récent et
   `read_form345`, chronométrés.
2. **Les trois substitués de D29** (XOM, DMRC, XPRO) : leurs dépôts et leurs
   acheteurs sous le CIK de la table (T) et sous l'entité qui dépose (D), dans
   le jeu le plus récent. Sans archive, l'étape ne connaît pas D.
3. **Les lignes restantes** : émetteurs acheteurs dans le jeu servi (`2026q1`)
   et absents du jeu le plus récent — ceux dont l'upsert actuel garderait le
   compte de l'ancien jeu.

    python -m scripts.measure_inities_planifies

Réseau : `www.sec.gov` sous `SEC_EDGAR_USER_AGENT`, lue par le code de l'étape
et jamais imprimée. Le jeu `2026q1` est relu sur le disque
(`mesures/form345-2026q1.zip`) s'il y est. Erreur réseau persistante après
deux reprises : sortie 3, rien d'écrit.
"""

from __future__ import annotations

import asyncio
import csv
import io
import json
import sys
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services import discovery_metrics as dm  # noqa: E402
from scripts import refresh_discovery_metrics as rdm  # noqa: E402

D28_JSON = Path("docs/phase0/bulk-predecesseur.json")
OUT_JSON = Path("docs/phase0/inities-planifies.json")
SERVED = "2026q1"
SERVED_LOCAL = Path("mesures/form345-2026q1.zip")
RETRIES = 2


class NetworkDown(RuntimeError):
    """Le jeu n'a pas répondu après les reprises : on n'écrit rien."""


def substituted() -> list[tuple[str, int, int]]:
    """(symbole, CIK de la table, CIK qui dépose) des substitués de D28."""
    data = json.loads(D28_JSON.read_text(encoding="utf-8"))
    out = []
    for value in data.values():
        if not isinstance(value, list):
            continue
        for row in value:
            if isinstance(row, dict) and row.get("decision") == "substitue":
                out.append((row["symbol"], int(row["mapped_cik"]), int(row["reporting_cik"])))
    return sorted(out)


async def fetch(quarter: str) -> bytes | None:
    """Le jeu par la fonction de l'étape ; `None` en 404 aux deux adresses."""
    last: Exception | None = None
    for attempt in range(RETRIES + 1):
        try:
            response = await rdm.fetch_form345(quarter)
            return None if response is None else response.content
        except rdm.IngestionError as exc:
            last = exc
        await asyncio.sleep(5.0 * (attempt + 1))
    raise NetworkDown(f"{quarter}: {type(last).__name__}")


def filings_by_issuer(payload: bytes) -> dict[int, int]:
    out: dict[int, int] = {}
    with zipfile.ZipFile(io.BytesIO(payload)) as zf, zf.open("SUBMISSION.tsv") as handle:
        for row in csv.DictReader(
            io.TextIOWrapper(handle, "utf-8", errors="replace"), delimiter="\t"
        ):
            try:
                cik = int(str(row.get("ISSUERCIK") or "").strip())
            except ValueError:
                continue
            out[cik] = out.get(cik, 0) + 1
    return out


async def main() -> int:
    started = datetime.now(timezone.utc)
    today = started.date()
    # 1. Le jeu le plus récent, comme l'étape le choisit.
    latest: str | None = None
    payload = b""
    unpublished: list[str] = []
    seconds_fetch = seconds_read = 0.0
    try:
        for quarter in rdm.calendar_quarters(today, 4):
            t = time.monotonic()
            content = await fetch(quarter)
            if content is None:
                unpublished.append(quarter)
                continue
            seconds_fetch = time.monotonic() - t
            latest, payload = quarter, content
            break
        if latest is None:
            raise NetworkDown("aucun jeu publié sur quatre trimestres")
        if SERVED_LOCAL.exists():
            served_payload = SERVED_LOCAL.read_bytes()
        else:
            served = await fetch(SERVED)
            if served is None:
                raise NetworkDown(f"{SERVED}: 404")
            served_payload = served
    except NetworkDown as exc:
        sys.stdout.write(f"reseau : {exc} -- rien d'ecrit\n")
        return 3

    t = time.monotonic()
    aggregates, window = rdm.read_form345(payload)
    seconds_read = time.monotonic() - t
    served_aggregates, served_window = rdm.read_form345(served_payload)

    # 2. Les substitués, sous T et sous D, avec et sans l'union de l'étape.
    filings = filings_by_issuer(payload)
    triples = substituted()
    scope = [(symbol, table) for symbol, table, _ in triples]
    predecessors = {symbol: filer for symbol, _, filer in triples}
    merged = rdm.merge_predecessor_insiders(aggregates, scope, predecessors)
    tickers = []
    for symbol, table, filer in triples:
        alone = aggregates.get(table)
        union = merged.get(table)
        tickers.append(
            {
                "symbol": symbol,
                "cik_table": table,
                "cik_filer": filer,
                "filings_T": filings.get(table, 0),
                "filings_D": filings.get(filer, 0),
                "buyers_T": dm.count_buyers(alone) if alone else 0,
                "buyers_D": dm.count_buyers(aggregates[filer]) if filer in aggregates else 0,
                "buyers_sans_archive": dm.count_buyers(alone) if alone else 0,
                "buyers_avec_archive": dm.count_buyers(union) if union else 0,
            }
        )

    # 3. Les émetteurs acheteurs du jeu servi absents du jeu le plus récent.
    served_ciks = {c for c, a in served_aggregates.items() if dm.count_buyers(a) >= 1}
    latest_ciks = {c for c, a in aggregates.items() if dm.count_buyers(a) >= 1}
    left_over = served_ciks - latest_ciks
    left_over_2 = {
        c for c in left_over if dm.count_buyers(served_aggregates[c]) >= 2
    }

    result: dict[str, Any] = {
        "measured_at": started.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "latest_dataset": latest,
        "unpublished": unpublished,
        "latest_window": [str(window[0]), str(window[1])],
        "latest_megabytes": round(len(payload) / 1e6, 1),
        "seconds_fetch": round(seconds_fetch, 1),
        "seconds_read_form345": round(seconds_read, 1),
        "served_dataset": SERVED,
        "served_window": [str(served_window[0]), str(served_window[1])],
        "served_issuers_buyers_ge1": len(served_ciks),
        "latest_issuers_buyers_ge1": len(latest_ciks),
        "left_over_ge1": len(left_over),
        "left_over_ge2": len(left_over_2),
        "substituted": tickers,
        "seconds": round((datetime.now(timezone.utc) - started).total_seconds(), 1),
    }
    OUT_JSON.write_text(
        json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
    )
    sys.stdout.write(json.dumps(result, ensure_ascii=True) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
