"""Ingestion du référentiel d'instruments hors ligne (R106, P15-3).

Source : https://github.com/JerBouma/FinanceDatabase (MIT), fichiers
`compression/<classe>.bz2` de la branche `main`, lus via raw.githubusercontent.
Le paquet pip `financedatabase` n'est PAS une dépendance, et il est INTERDIT :
32 paquets, Polars, et un conflit `yfinance>=1.6` contre notre épingle
`yfinance<0.3`. Lecture : `app/services/instrument_reference.py`, qui n'emploie
que `bz2` et `csv` de la bibliothèque standard.

**MANUEL, JAMAIS AU BOOT**, comme `refresh_13f` et `refresh_bulk_facts` :

    python -m scripts.refresh_instrument_reference
    python -m scripts.refresh_instrument_reference --classes etfs,indices
    python -m scripts.refresh_instrument_reference --dry-run

**LES ACTIONS NE SONT PAS INGÉRÉES ICI.** `universe` les porte déjà, avec leur
ISIN, depuis la même source. Les redoubler donnerait deux sources de vérité pour
les mêmes lignes. Le script REFUSE `--classes equities` plutôt que de l'ignorer
en silence : un refus se voit, un filtre muet ne se voit pas.

Cadence naturelle : **hebdomadaire au plus**, la source étant rafraîchie par un
cron dominical (vérifié sur trois dimanches par R105). Rien n'oblige à la suivre :
un référentiel d'instruments ne bouge pas vite, et `snapshot_date` dit son âge.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from datetime import date, datetime, timezone
from typing import Any

import httpx
from sqlalchemy import delete, select, func

from app.db.database import AsyncSessionLocal
from app.db.models import InstrumentReference
from app.services.instrument_reference import (
    CLASSES,
    CLASSES_ABSENTES_DE_LA_SOURCE,
    couverture_isin,
    lire,
)

logger = logging.getLogger("refresh_instrument_reference")

#: Les six classes ingérées : les sept de la source MOINS les actions.
CLASSES_INGEREES: tuple[str, ...] = tuple(c for c in CLASSES if c != "equities")

BASE_BRUTE = (
    "https://raw.githubusercontent.com/JerBouma/FinanceDatabase/main/compression"
)
API_COMMITS = (
    "https://api.github.com/repos/JerBouma/FinanceDatabase/commits"
    "?path=compression&per_page=1&sha=main"
)
#: Nom de client GENERIQUE. Jamais l'adresse de l'utilisateur dans un en-tete.
AGENT = "FinTerminal-research/1.0"
DELAI = 120.0


async def _dernier_commit(client: httpx.AsyncClient) -> str | None:
    """Le sha du dernier commit touchant `compression/`, ou `None`.

    `None` et pas la date du jour : l'âge de la SOURCE est une autre question que
    l'âge de NOTRE lecture, et deviner la première depuis la seconde ferait
    passer une lecture fraîche de données anciennes pour un référentiel frais.
    """
    try:
        reponse = await client.get(API_COMMITS)
        reponse.raise_for_status()
        corps = reponse.json()
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("Commit amont illisible (%s) : source_commit restera null", exc)
        return None
    if not isinstance(corps, list) or not corps:
        return None
    return str(corps[0].get("sha") or "") or None


async def _telecharger(client: httpx.AsyncClient, classe: str) -> bytes:
    reponse = await client.get(f"{BASE_BRUTE}/{classe}.bz2")
    reponse.raise_for_status()
    return reponse.content


async def ingerer(classes: tuple[str, ...], dry_run: bool) -> dict[str, Any]:
    """Télécharge, lit et écrit. Une requête par classe, jamais de martelage."""
    entetes = {"User-Agent": AGENT, "Accept": "application/vnd.github+json"}
    rapport: dict[str, Any] = {
        "snapshot_date": date.today().isoformat(),
        "classes": {},
        "absent_from_source": list(CLASSES_ABSENTES_DE_LA_SOURCE),
        "equities_handled_by": "table `universe`",
    }
    lignes_par_classe: dict[str, list[dict[str, Any]]] = {}

    async with httpx.AsyncClient(timeout=DELAI, headers=entetes) as client:
        rapport["source_commit"] = await _dernier_commit(client)
        for classe in classes:
            octets = await _telecharger(client, classe)
            lignes = lire(classe, octets)
            lignes_par_classe[classe] = lignes
            rapport["classes"][classe] = {
                "compressed_bytes": len(octets),
                **couverture_isin(lignes),
            }
            logger.info(
                "%s : %d lignes, %d octets compresses",
                classe,
                len(lignes),
                len(octets),
            )

    rapport["rows_total"] = sum(len(v) for v in lignes_par_classe.values())
    if dry_run:
        rapport["written"] = False
        return rapport

    if AsyncSessionLocal is None:
        raise SystemExit("DATABASE_URL absente : rien a ecrire")

    aujourdhui = date.today()
    async with AsyncSessionLocal() as session:
        for classe, lignes in lignes_par_classe.items():
            # Remplacement PAR CLASSE, dans la meme transaction que son ecriture :
            # un echec laisse la classe precedente intacte et celle-ci telle
            # qu'elle etait. Purger les six d'abord laisserait un referentiel
            # vide si la troisieme classe echouait.
            await session.execute(
                delete(InstrumentReference).where(
                    InstrumentReference.asset_class == classe
                )
            )
            session.add_all(
                InstrumentReference(
                    symbol=l["symbol"],
                    asset_class=l["asset_class"],
                    name=l["name"],
                    currency=l["currency"],
                    exchange=l["exchange"],
                    mic=l["mic"],
                    isin=l["isin"],
                    isin_unavailable_reason=l["isin_unavailable_reason"],
                    delisted=l["delisted"],
                    snapshot_date=aujourdhui,
                    source_commit=rapport["source_commit"],
                )
                for l in lignes
            )
            await session.commit()
            logger.info("%s : %d lignes ecrites", classe, len(lignes))

        total = await session.scalar(select(func.count()).select_from(InstrumentReference))
    rapport["written"] = True
    rapport["rows_in_table"] = int(total or 0)
    return rapport


def _classes_demandees(brut: str | None) -> tuple[str, ...]:
    if not brut:
        return CLASSES_INGEREES
    demandees = tuple(c.strip() for c in brut.split(",") if c.strip())
    if "equities" in demandees:
        raise SystemExit(
            "equities n'est pas ingere ici : la table `universe` le porte deja, "
            "avec son ISIN, depuis la meme source. Deux sources de verite pour "
            "les memes lignes divergeraient au premier rafraichissement decale."
        )
    inconnues = [c for c in demandees if c not in CLASSES_INGEREES]
    if inconnues:
        raise SystemExit(
            f"classes inconnues : {inconnues} — connues : {list(CLASSES_INGEREES)}"
        )
    return demandees


def main() -> None:
    analyseur = argparse.ArgumentParser(description=__doc__)
    analyseur.add_argument("--classes", default=None, help="Liste separee par des virgules.")
    analyseur.add_argument(
        "--dry-run",
        action="store_true",
        help="Telecharge, lit et compte, mais n'ecrit rien.",
    )
    arguments = analyseur.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    rapport = asyncio.run(ingerer(_classes_demandees(arguments.classes), arguments.dry_run))
    import json

    print(json.dumps(rapport, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
