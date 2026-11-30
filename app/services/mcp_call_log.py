"""Le journal des appels MCP (lot 23-1) : garder chaque réponse servie à un outil.

`relay_get` appelle `record` après chaque réponse de l'API. Décisions de la
Phase 0 (`docs/phase0/journal-mcp.md`) :

- **l'empreinte se prend sur les octets servis** (§2.1), avant toute
  désérialisation ;
- **le corps se garde en texte exact** (§2.2) : `sha256(convert_to(body,
  'UTF8'))` en SQL redonne la colonne `sha256`. Il n'est pas gardé (`NULL`)
  quand la réponse est refusée au-dessus du plafond — on ne garde pas ce qu'on
  n'a pas transporté — ni quand ses octets ne sont pas un texte que Postgres
  accepte (UTF-8 invalide, caractère nul) : taille et empreinte restent ;
- **le journal n'est pas une porte** (§2.4) : une écriture qui échoue
  s'écrit au journal applicatif (`logger.error`, chemin et empreinte) et la
  réponse part inchangée. Refuser de répondre faute de journal ferait tomber
  tous les outils avec la base, pour un registre de lecture. Sans
  `DATABASE_URL` (tests, poste), aucun journal, et c'est dit une fois.

Mesuré en 23-0 : médiane 37 appels par jour actif, pic 476 ; réponse servie
médiane 6 461 o, max 194 066. Une insertion par appel, sans verrou partagé
(la table est hors de `audit_chain`, §2.3).
"""

from __future__ import annotations

import hashlib
import json
import logging
from typing import Any

from sqlalchemy import insert

from app.db import database as db_module
from app.db.models import McpCallLog

logger = logging.getLogger(__name__)

# Dit une fois par processus, pas à chaque appel.
_absence_reported = False


def body_text(content: bytes, *, transported: bool) -> str | None:
    """Le corps à garder, ou `None`. Ne réencode jamais : l'empreinte doit se recalculer."""
    if not transported or b"\x00" in content:
        return None
    try:
        return content.decode("utf-8")
    except UnicodeDecodeError:
        return None


def params_text(params: dict[str, Any] | None) -> str | None:
    """Les paramètres tels qu'envoyés, en JSON compact ; `None` sans paramètre."""
    if not params:
        return None
    return json.dumps(params, ensure_ascii=False, separators=(",", ":"), default=str)


def row_values(
    path: str,
    params: dict[str, Any] | None,
    http_status: int,
    content: bytes,
    *,
    transported: bool,
) -> dict[str, Any]:
    """La ligne à insérer. Pur, testé sans base."""
    return {
        "path": path,
        "params": params_text(params),
        "http_status": http_status,
        "bytes": len(content),
        "sha256": hashlib.sha256(content).hexdigest(),
        "body": body_text(content, transported=transported),
    }


async def record(
    path: str,
    params: dict[str, Any] | None,
    http_status: int,
    content: bytes,
    *,
    transported: bool,
    session_factory: Any = None,
) -> None:
    """Inscrit un appel. Ne lève jamais : un échec se dit, la réponse part.

    `session_factory` injectable pour les tests sur Postgres ; par défaut, la
    fabrique de l'application, lue à l'appel (absente sans `DATABASE_URL`).
    """
    global _absence_reported
    factory = session_factory or db_module.AsyncSessionLocal
    if factory is None:
        if not _absence_reported:
            logger.info("Journal MCP désactivé : DATABASE_URL absente")
            _absence_reported = True
        return
    values = row_values(path, params, http_status, content, transported=transported)
    try:
        async with factory() as session:
            await session.execute(insert(McpCallLog).values(**values))
            await session.commit()
    except Exception as exc:  # noqa: BLE001 - le journal n'est pas une porte (§2.4)
        logger.error(
            "Journal MCP non écrit pour %s (sha256 %s, %s octets) : %s",
            path,
            values["sha256"],
            values["bytes"],
            exc,
        )
