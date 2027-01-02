"""R162 : la reponse servie sur le fichier ENTIER de l'USGS, mesuree hors reseau.

    python -m scripts.measure_r162_usgs_servi     # apres `python -m scripts.measure_p22_usgs --fetch`

Charge `mesures/usgs/<fichier>` (telecharge par R156, empreinte dans `meta.json`)
par le VRAI job dans un SQLite en memoire, appelle la VRAIE route, et releve :
- la taille de la reponse au format servi (JSON compact), totale et par produit,
  contre le plafond MCP de 200 Ko ;
- le nombre de cases par produit et de cases sans valeur numerique, par raison ;
- que chaque `World total` est publie sous un detail « rounded » (la raison du
  repli de la route).

Sortie 0 si la mesure va au bout, 3 si le fichier est absent.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import sys
from collections import Counter
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOSSIER = ROOT / "mesures" / "usgs"
PLAFOND_MCP = 200 * 1024


def main() -> int:
    meta_path = DOSSIER / "meta.json"
    if not meta_path.exists():
        sys.stdout.write("jeu absent : lancer python -m scripts.measure_p22_usgs --fetch\n")
        return 3
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    content = (DOSSIER / meta["fichier"]).read_bytes()
    if hashlib.sha256(content).hexdigest() != meta["sha256"]:
        sys.stdout.write("empreinte differente de meta.json : fichier change\n")
        return 3

    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

    from app.db import database as db_module
    from app.db.database import Base
    from app.routes import usgs_minerals as route
    from app.services import usgs_minerals as usgs
    from scripts import refresh_usgs_minerals as job

    rows = usgs.parse_csv(content)
    edition = usgs.Edition(meta["edition"], meta["item_id"], meta["doi"], date.fromisoformat(meta["publication"]),
                           meta["droits"], meta["fichier"], "mesure-locale")
    download = usgs.Download(edition, rows, meta["sha256"], len(content))
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")

    async def init() -> None:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(init())
    factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)

    async def read():
        return download

    today = date.fromisoformat(meta["telecharge_le"])
    code = asyncio.run(job.run(session_factory=factory, read=read, today=today, dry_run=False))
    db_module.AsyncSessionLocal = factory
    route.today_utc = lambda: today
    app = FastAPI()
    app.include_router(route.router)
    tailles = {}
    with TestClient(app) as client:
        total = client.get("/api/v1/macro/commodities/usgs-minerals").json()
        for key in usgs.PANEL:
            one = client.get("/api/v1/macro/commodities/usgs-minerals", params={"commodity": key}).json()
            tailles[key] = len(json.dumps(one, separators=(",", ":"), ensure_ascii=False).encode())
    octets = len(json.dumps(total, separators=(",", ":"), ensure_ascii=False).encode())
    world = [r for r in rows if r.country == "World total"]
    sortie = {
        "fichier": meta["fichier"],
        "sha256": meta["sha256"],
        "code_du_job": code,
        "cases": len(rows),
        "cases_par_produit": dict(Counter(r.commodity for r in rows)),
        "sans_valeur_par_raison": dict(Counter(r.cell.absent_reason for r in rows if r.cell.value is None)),
        "cases_a_zero": sum(1 for r in rows if r.cell.value == 0),
        "world_total": len(world),
        "world_total_sous_rounded": sum(1 for r in world if "rounded" in r.detail.lower()),
        "octets_reponse_complete": octets,
        "part_du_plafond_mcp": round(octets / PLAFOND_MCP, 3),
        "octets_par_produit": tailles,
        "series_servies": sum(len(c["series"]) for c in total["data"]["commodities"].values()),
    }
    (ROOT / "docs" / "phase0" / "r162-usgs-servi.json").write_text(
        json.dumps(sortie, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps(sortie, ensure_ascii=True) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
