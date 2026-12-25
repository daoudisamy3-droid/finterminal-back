"""Propose les rapprochements APPROCHÉS, et n'en écrit aucun sans accord.

Les trois méthodes déterministes (ticker publié, nom exact, nom nettoyé de sa
forme juridique) sont écrites par le job du soir. Celle-ci ne l'est pas, et
c'est la décision structurante du lot :

    `token_sort_ratio` PROPOSE, un humain CONFIRME, et c'est gravé.

Mesuré en Phase 0 sur 200 noms non rapprochés, à seuil 90 : `WRatio` rend
**184 candidats de bruit** contre **26** pour `token_sort_ratio`, et il
rapproche « Agrifood Marketing Ltd. » de « d m ». Un rapprochement approché
écrit automatiquement finirait par exclure un titre sur une ressemblance de
chaîne — exactement ce qu'une liste d'exclusion ne doit jamais faire.

    python -m scripts.propose_exclusion_matches                  # propose
    python -m scripts.propose_exclusion_matches --source klp
    python -m scripts.propose_exclusion_matches --accept klp "Betsson AB" BETS-B.ST

**`--accept` écrit UNE ligne**, avec `method=approx_human`, son score et
`validated_at` : c'est la seule écriture du lot qui porte une décision humaine,
et aucune exécution ultérieure ne la réécrira.

Codes de sortie : 0 succès, 2 usage invalide, 3 base indisponible.
"""

from __future__ import annotations

import argparse
import asyncio
import io
import logging
import shlex
import sys
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func, select

# Charge .env avant l'import de app.db.database, qui lit DATABASE_URL à l'import.
from app import config  # noqa: F401
from app.db import database as db_module
from app.db.models import ExclusionEntry, ExclusionMatch, Universe
from app.services.exclusion_sources import SOURCE_KEYS, clean_name
from app.services.exclusions import METHOD_HUMAN, index_universe

logger = logging.getLogger("propose_exclusion_matches")

# Seuil et scoreur, tous deux mesurés. Ne pas remonter le seuil « pour voir » :
# à 85, le bruit de `token_sort_ratio` rejoint celui de `WRatio` à 90.
SCORE_MIN = 90
MAX_PROPOSALS = 50


def _write(text: str) -> None:
    out = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace", newline="")
    out.write(text + "\n")
    out.flush()
    out.detach()


async def _latest(session: Any, source: str | None) -> list[ExclusionEntry]:
    """Les entrées de l'instantané COURANT, source par source."""
    jours = await session.execute(
        select(ExclusionEntry.source, func.max(ExclusionEntry.snapshot_date)).group_by(
            ExclusionEntry.source
        )
    )
    paires = [(s, d) for s, d in jours.all() if source is None or s == source]
    entrees: list[ExclusionEntry] = []
    for src, jour in paires:
        rows = await session.execute(
            select(ExclusionEntry).where(
                ExclusionEntry.source == src, ExclusionEntry.snapshot_date == jour
            )
        )
        entrees.extend(rows.scalars().all())
    return entrees


async def _propose(source: str | None) -> int:
    from rapidfuzz import fuzz, process

    factory = db_module.AsyncSessionLocal
    if factory is None:
        logger.error("DATABASE_URL absente.")
        return 3

    try:
        session_cm = factory()
    except Exception as exc:  # noqa: BLE001
        logger.error("base indisponible : %s", exc)
        return 3
    async with session_cm as session:
        entrees = await _latest(session, source)
        if not entrees:
            _write("aucune entrée en base : lancer `python -m scripts.refresh_exclusions` d'abord.")
            return 0
        # `isin` est lu ici AUSSI, alors que ce script ne propose que des
        # noms approchés : un index dont `by_isin` serait vide se relirait
        # comme un univers sans ISIN, et c'est exactement le genre de vide
        # silencieux que le dépôt refuse ailleurs.
        rows = await session.execute(
            select(Universe.symbol, Universe.name, Universe.isin)
        )
        index = index_universe(
            {"symbol": r[0], "name": r[1], "isin": r[2]} for r in rows.all()
        )
        deja = await session.execute(select(ExclusionMatch.source, ExclusionMatch.name_clean))
        rapproches = {(s, n) for s, n in deja.all()}

    candidats = [e for e in entrees if (e.source, e.name_clean) not in rapproches]
    _write(
        f"{len(entrees)} entrées dans les instantanés courants, "
        f"{len(candidats)} sans aucun rapprochement."
    )
    noms_univers = list(index.by_clean)
    propositions: list[tuple[int, ExclusionEntry, str, str]] = []
    for entry in candidats:
        meilleur = process.extractOne(
            entry.name_clean, noms_univers, scorer=fuzz.token_sort_ratio, score_cutoff=SCORE_MIN
        )
        if meilleur is None:
            continue
        nom_cible, score, _ = meilleur
        symboles = index.by_clean[nom_cible]
        propositions.append((int(score), entry, nom_cible, symboles[0]))

    propositions.sort(key=lambda p: -p[0])
    _write(
        f"{len(propositions)} candidat(s) au-dessus de {SCORE_MIN} "
        f"(`token_sort_ratio`, jamais `WRatio`) — les {MAX_PROPOSALS} meilleurs :"
    )
    for score, entry, cible, symbole in propositions[:MAX_PROPOSALS]:
        _write(
            f"  {score:3}  {entry.source:14} {entry.company_name[:42]:42} "
            f"→ {symbole:12} ({index.by_symbol.get(symbole, '')[:34]})"
        )
        # D255 (F65) — LA COMMANDE IMPRIMÉE EST ÉCHAPPÉE.
        #
        # `company_name` vient d'une liste d'exclusion TIERCE, et cette ligne
        # est faite pour être copiée-collée dans un terminal. Avec des
        # guillemets doubles, un nom qui en contient un referme la chaîne et
        # ce qui suit devient une commande. Mesuré le 2026-12-25 :
        #
        #   nom   : Acme" ; echo COMPROMIS ; echo "
        #   AVANT : ... --accept src "Acme" ; echo COMPROMIS ; echo "" SYM
        #
        # **Et le cas qui emporte la décision n'est pas une attaque** :
        # `Berkshire Hathaway Inc. (Class "B")` est un nom parfaitement
        # légitime, et il casse la commande exactement pareil. Le défaut mord
        # sur de la donnée honnête, pas seulement sur de la donnée hostile.
        #
        # `shlex.quote` cite pour un shell POSIX — celui que `CLAUDE.md`
        # documente pour ce dépôt (Git Bash). Un nom porteur d'apostrophe
        # (« L'Oréal ») en sort avec la séquence `'"'"'`, correcte en Bash et
        # non en PowerShell : la limite est nommée plutôt que tue.
        _write(
            "       accepter (Bash) : python -m scripts.propose_exclusion_matches"
            f" --accept {shlex.quote(entry.source)}"
            f" {shlex.quote(entry.company_name)} {shlex.quote(symbole)}"
        )
    if not propositions:
        _write("  aucun : rien à valider, et c'est un résultat normal.")
    _write(
        "\nAucune de ces lignes n'est écrite. Un rapprochement approché n'entre en "
        "base que par `--accept`, et il y porte `validated_at`."
    )
    return 0


async def _accept(source: str, nom: str, symbole: str, score: float | None) -> int:
    factory = db_module.AsyncSessionLocal
    if factory is None:
        logger.error("DATABASE_URL absente.")
        return 3
    cle = clean_name(nom) or nom.casefold()

    async with factory() as session:
        # Le symbole doit exister dans l'univers : graver un rapprochement vers
        # un symbole inconnu produirait une exclusion que personne ne peut lire.
        connu = await session.execute(select(Universe.symbol).where(Universe.symbol == symbole))
        if connu.scalar_one_or_none() is None:
            logger.error("symbole absent de `universe` : %s", symbole)
            return 2
        # Et le nom doit figurer dans une liste : on ne grave pas un
        # rapprochement vers une société que personne n'a publiée.
        entree = await session.execute(
            select(ExclusionEntry).where(
                ExclusionEntry.source == source, ExclusionEntry.name_clean == cle
            )
        )
        ligne = entree.scalars().first()
        if ligne is None:
            logger.error(
                "aucune entrée %s ne porte le nom nettoyé %r — vérifier l'orthographe",
                source,
                cle,
            )
            return 2
        existant = await session.execute(
            select(ExclusionMatch).where(
                ExclusionMatch.source == source,
                ExclusionMatch.name_clean == cle,
                ExclusionMatch.symbol == symbole,
            )
        )
        if existant.scalars().first() is not None:
            _write(f"déjà rapproché : {source} / {cle} → {symbole}")
            return 0
        session.add(
            ExclusionMatch(
                source=source,
                name_clean=cle,
                company_name=ligne.company_name,
                symbol=symbole,
                method=METHOD_HUMAN,
                score=score,
                validated_at=datetime.now(timezone.utc),
                notes="validé à la main",
            )
        )
        await session.commit()
    _write(f"gravé : {source} / {ligne.company_name} → {symbole} ({METHOD_HUMAN})")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Propose des rapprochements approchés, et n'en écrit aucun sans accord."
    )
    parser.add_argument("--source", choices=list(SOURCE_KEYS), help="limite à une source")
    parser.add_argument(
        "--accept",
        nargs=3,
        metavar=("SOURCE", "NOM_PUBLIE", "SYMBOLE"),
        help="grave UN rapprochement validé à la main",
    )
    parser.add_argument("--score", type=float, help="le score proposé, pour mémoire")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    try:
        if args.accept:
            source, nom, symbole = args.accept
            if source not in SOURCE_KEYS:
                logger.error("source inconnue : %s", source)
                return 2
            return asyncio.run(_accept(source, nom, symbole, args.score))
        return asyncio.run(_propose(args.source))
    except Exception as exc:  # noqa: BLE001
        # Le cas le plus probable est un schéma non encore déployé : les trois
        # tables du lot naissent au `create_all` du démarrage de l'app.
        logger.error("base indisponible ou schéma absent : %s", type(exc).__name__)
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
