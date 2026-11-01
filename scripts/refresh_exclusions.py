"""Recharge les listes d'exclusion éthique depuis leurs sources officielles.

Planifié (`exclusions` dans `app/services/scheduled_refresh.py`) et lançable à
la main :

    python -m scripts.refresh_exclusions                  # les sept sources
    python -m scripts.refresh_exclusions --source klp     # une seule
    python -m scripts.refresh_exclusions --dry-run        # décide, n'écrit rien

**Ce script n'écrit un instantané que si le fichier a changé** — l'empreinte
SHA-256 du téléchargement est comparée à la dernière connue. Sept sources
rechargées chaque jour feraient 1,8 million de lignes par an pour des listes
dont trois bougent par mois.

**Une source muette ne fait échouer que sa propre ligne**, et surtout elle
n'efface pas sa dernière liste : seul l'état est écrit, avec son motif. C'est la
phrase du plan — « une source muette garde sa dernière liste et le dit, jamais
une liste vide » — et c'est une table qui la tient, pas une intention.

**`--rematch` recalcule les rapprochements SANS rien télécharger**, et ce
chemin existe parce que l'empreinte protège trop bien : une modification de la
règle de rapprochement (`clean_name`, la politique d'une source, des titres
neufs dans `universe`) ne se propage pas tant que le fichier source ne bouge
pas. C'est la leçon des versions de clé de cache du dépôt, sur un autre objet.

**Le rapprochement approché n'est PAS ici.** Ce job n'écrit que les
rapprochements déterministes (ticker publié, nom exact, nom nettoyé de sa forme
juridique) ; les candidats approchés demandent un humain et se proposent par
`python -m scripts.propose_exclusion_matches`.

Codes de sortie : 0 succès — y compris « rien n'a changé » —, 1 au moins une
source en échec ou refusée, 2 usage invalide, 3 base indisponible.
"""

from __future__ import annotations

import argparse
import asyncio
import io
import logging
import sys
from datetime import date
from typing import Any

import httpx

# Charge .env avant l'import de app.db.database, qui lit DATABASE_URL à l'import.
from app import config  # noqa: F401
from app.db import database as db_module
from app.services.exclusion_ingest import (
    OUTCOME_REFUSED,
    OUTCOME_UNREACHABLE,
    ExclusionIngestService,
)
from app.services.exclusion_sources import SOURCE_KEYS, ExclusionSourceError

logger = logging.getLogger("refresh_exclusions")

TIMEOUT = httpx.Timeout(120.0, connect=20.0)


def _write(text: str) -> None:
    """Écrit sur stdout en UTF-8, quelle que soit la page de code du poste."""
    out = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace", newline="")
    out.write(text + "\n")
    out.flush()
    out.detach()


def _report(rapport: dict[str, Any]) -> None:
    """Une ligne par source, lisible dans un journal Railway sans outil."""
    _write(f"EXCLUSIONS {rapport['as_of']}" + (" (DRY-RUN)" if rapport["dry_run"] else ""))
    for key, ligne in rapport["sources"].items():
        issue = ligne.get("outcome", "?")
        details = []
        if ligne.get("parsed_rows") is not None:
            details.append(f"{ligne['parsed_rows']} lignes lues")
        if ligne.get("ecrits") is not None:
            details.append(f"{ligne['ecrits']} écrites")
        if ligne.get("rapprochements_ecrits") is not None:
            details.append(f"{ligne['rapprochements_ecrits']} rapprochements neufs")
        # Un surclassement ne change aucun COUPLE, seulement la force servie
        # dans `match_method` : il est journalisé à part pour qu'il ne se lise
        # pas comme un rapprochement de plus.
        if ligne.get("rapprochements_surclasses"):
            details.append(f"{ligne['rapprochements_surclasses']} surclassés")
        if ligne.get("matches") is not None:
            details.append(f"{ligne['matches']} rapprochements au total")
        if ligne.get("list_date"):
            details.append(f"liste du {ligne['list_date']}")
        if ligne.get("announced_count") is not None:
            details.append(f"annoncé {ligne['announced_count']}")
        if ligne.get("error"):
            details.append(ligne["error"])
        _write(f"  {key:14} {issue:12} " + " | ".join(details))
    _write("  résumé : " + ", ".join(f"{k}={v}" for k, v in rapport["summary"].items() if v))


async def _run(
    keys: list[str] | None, dry_run: bool, today: date | None, rematch: bool = False
) -> int:
    session_factory = db_module.AsyncSessionLocal
    if session_factory is None:
        logger.error("DATABASE_URL absente : rien à ingérer.")
        return 3

    if rematch:
        # Aucun client HTTP : ce chemin ne télécharge rien, par construction.
        service = ExclusionIngestService(session_factory, None)
        try:
            rapport = await service.rematch(keys)
        except Exception as exc:  # noqa: BLE001
            logger.error("base indisponible ou schéma absent : %s", type(exc).__name__)
            return 3
        _write("EXCLUSIONS — RECALCUL DES RAPPROCHEMENTS (aucun téléchargement)")
        for key, ligne in rapport["sources"].items():
            _write(
                f"  {key:14} {ligne['outcome']:12} "
                + " | ".join(
                    part
                    for part in (
                        f"instantané du {ligne['snapshot_date']}" if ligne.get("snapshot_date") else "",
                        f"{ligne['parsed_rows']} entrées" if ligne.get("parsed_rows") else "",
                        f"{ligne['rapprochements_ecrits']} rapprochements neufs"
                        if ligne.get("rapprochements_ecrits") is not None
                        else "",
                        f"{ligne['rapprochements_surclasses']} surclassés"
                        if ligne.get("rapprochements_surclasses")
                        else "",
                        f"{ligne['matches']} au total" if ligne.get("matches") is not None else "",
                    )
                    if part
                )
            )
        return 0

    async with httpx.AsyncClient(timeout=TIMEOUT) as client:
        service = ExclusionIngestService(session_factory, client)
        try:
            rapport = await service.refresh(keys, today=today, dry_run=dry_run)
        except ExclusionSourceError as exc:
            logger.error("%s", exc)
            return 2
        except Exception as exc:  # noqa: BLE001
            # Le cas le plus probable est un schéma non encore déployé : les
            # trois tables naissent au `create_all` du démarrage de l'app.
            logger.error("base indisponible ou schéma absent : %s", type(exc).__name__)
            return 3

    _report(rapport)
    en_echec = [
        k
        for k, v in rapport["sources"].items()
        if v.get("outcome") in (OUTCOME_UNREACHABLE, OUTCOME_REFUSED)
    ]
    if en_echec:
        logger.error("source(s) en échec : %s", ", ".join(en_echec))
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Recharge les listes d'exclusion éthique depuis leurs sources officielles."
    )
    parser.add_argument(
        "--source",
        action="append",
        choices=list(SOURCE_KEYS),
        help="limite à une source (répétable). Par défaut : les sept.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="télécharge, parse et rapproche, mais n'écrit rien.",
    )
    parser.add_argument(
        "--rematch",
        action="store_true",
        help=(
            "recalcule les rapprochements de l'instantané courant SANS rien "
            "télécharger. À lancer après une modification de la règle de "
            "rapprochement : sinon elle ne se propage qu'au prochain changement "
            "du fichier source."
        ),
    )
    parser.add_argument(
        "--today",
        help="date de l'instantané (ISO), pour rejouer une ingestion. Défaut : aujourd'hui UTC.",
    )
    args = parser.parse_args(argv)

    jour: date | None = None
    if args.today:
        try:
            jour = date.fromisoformat(args.today)
        except ValueError:
            logger.error("--today illisible : %s", args.today)
            return 2

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    if args.rematch and (args.dry_run or args.today):
        logger.error("--rematch ne se combine ni avec --dry-run ni avec --today.")
        return 2
    return asyncio.run(_run(args.source, args.dry_run, jour, args.rematch))


if __name__ == "__main__":
    raise SystemExit(main())
