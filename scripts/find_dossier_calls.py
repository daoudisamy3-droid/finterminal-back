"""Lot 24-1b — retrouver dans le journal les appels qu'un dossier cite. Lecture seule.

Le dossier (24-1) cite chaque corps par son empreinte **canonique** (RFC 8785),
le journal garde celle des **octets servis** et le corps en texte exact (23-1).
La voie retenue est de recalculer l'empreinte canonique à la relecture, sans
colonne de plus : une colonne déclarée au modèle avant son `ALTER TABLE` passé à
la main ferait échouer CHAQUE insertion du journal, qui ne le dit qu'au journal
applicatif (`mcp_call_log.record` ne lève jamais). Le prix : ceci ne se fait pas
en `psql` seul. 23-0 mesurait au plus 476 appels par jour actif, donc relire la
fenêtre d'un dossier reste petit.

    python -m scripts.find_dossier_calls <dossier.json>     # avec DATABASE_URL

Codes de sortie : 0 chaque empreinte citée est retrouvée ; 1 erreur de lecture ;
2 dossier illisible ou sans heure ; 3 sans base ; 4 au moins une empreinte
absente du journal. Un appel sans empreinte (erreur, réponse illisible) est
compté à part et nommé : il n'y a rien à chercher.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import select

# Charge .env avant l'import de app.db.database, qui lit DATABASE_URL à l'import.
from app import config  # noqa: F401
from app.db import database as db_module
from app.db.models import McpCallLog
from app.services.canonical_json import canonical_sha256

logger = logging.getLogger("find_dossier_calls")

# Le dossier date ses appels à l'horloge du poste, le journal à celle de la base.
MARGIN = timedelta(minutes=5)


def cited_calls(dossier: dict[str, Any]) -> list[dict[str, Any]]:
    """Une entrée par ligne de journal attendue : un lot de titres en a une par symbole."""
    cited = []
    for call in dossier["calls"]:
        for item in call.get("items") or [call]:
            cited.append({
                "tool": call["tool"],
                "symbol": item.get("symbol"),
                "called_at": call.get("called_at"),
                "sha256": item.get("body_canonical_sha256"),
            })
    return cited


def window(dossier: dict[str, Any]) -> tuple[datetime, datetime] | None:
    times = [
        datetime.fromisoformat(call[key]).astimezone(UTC)
        for call in dossier["calls"]
        for key in ("called_at", "received_at")
        if call.get(key)
    ]
    if not times:
        return None
    return min(times) - MARGIN, max(times) + MARGIN


def match(cited: list[dict[str, Any]], rows: Iterable[tuple[int, str | None]]) -> list[dict[str, Any]]:
    """Chaque appel cité, avec les lignes `(id, body)` de même empreinte canonique."""
    by_sha: dict[str, list[int]] = {}
    for row_id, body in rows:
        if body is None:
            continue
        try:
            parsed = json.loads(body)
        except ValueError:
            continue
        by_sha.setdefault(canonical_sha256(parsed), []).append(row_id)
    return [{**call, "journal_ids": by_sha.get(call["sha256"], [])} for call in cited]


async def read_rows(conn: Any, start: datetime, end: datetime) -> list[tuple[int, str | None]]:
    query = (
        select(McpCallLog.id, McpCallLog.body)
        .where(McpCallLog.called_at >= start, McpCallLog.called_at <= end)
        .order_by(McpCallLog.id)
    )
    return [(row.id, row.body) for row in (await conn.execute(query)).all()]


def report(found: list[dict[str, Any]]) -> int:
    searched = [c for c in found if c["sha256"] is not None]
    missing = 0
    for call in found:
        name = call["tool"] + (f" {call['symbol']}" if call["symbol"] else "")
        if call["sha256"] is None:
            print(f"  {name} ({call['called_at']}) : sans empreinte, rien a chercher")
        elif not call["journal_ids"]:
            missing += 1
            print(f"  {name} ({call['called_at']}) : ABSENT du journal, {call['sha256']}")
        else:
            ids = ", ".join(str(i) for i in call["journal_ids"])
            print(f"  {name} ({call['called_at']}) : ligne(s) {ids}")
    print(
        f"{len(searched) - missing} sur {len(searched)} empreintes retrouvees ; "
        f"{len(found) - len(searched)} appel(s) sans empreinte."
    )
    return 4 if missing else 0


async def _run(dossier: dict[str, Any], bounds: tuple[datetime, datetime]) -> int:
    try:
        async with db_module.engine.connect() as conn:
            rows = await read_rows(conn, *bounds)
    finally:
        await db_module.engine.dispose()
    return report(match(cited_calls(dossier), rows))


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Retrouve au journal les appels d'un dossier")
    parser.add_argument("dossier")
    args = parser.parse_args(list(argv) if argv is not None else None)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    try:
        dossier = json.loads(Path(args.dossier).read_text(encoding="utf-8"))
        bounds = window(dossier)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        logger.error("Dossier illisible : %s", exc)
        return 2
    if bounds is None:
        logger.error("Dossier sans aucune heure d'appel : aucune fenetre a lire.")
        return 2
    if db_module.engine is None:
        logger.error("DATABASE_URL absente : impossible de lire la base.")
        return 3
    try:
        return asyncio.run(_run(dossier, bounds))
    except Exception as exc:  # noqa: BLE001 - le script doit échouer bruyamment
        logger.exception("ECHEC lecture : %s", exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
