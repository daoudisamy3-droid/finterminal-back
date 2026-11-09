"""Phase 0 de la dette D1 — QUI porte le `min` d'`universe`, et qui peut le rajeunir.

    python -m scripts.measure_universe_min_tranche
    python -m scripts.measure_universe_min_tranche --out docs/phase0/universe-min-tranche-retiree.md

**LECTURE SEULE.** Trois `SELECT` et aucune écriture : le script mesure l'état
de la table, il ne la corrige pas. Il ne touche jamais `transactions`.

## La question

`/health` sert `universe.age_days: 99` sur un seuil de 100 (mesuré le
2026-11-09 sur le payload du MCP), donc `stale` passe à `true` le 2026-11-10 et
le surveillant criera chaque jour. La file d'attente note que
« `refresh_universe` ne les rajeunit pas : chaque tranche est datée par son
propre fichier amont ». Ce n'est pas assez précis pour décider : un fichier
amont republié rajeunit SA tranche. La vraie question est **de quelles lignes
est faite la tranche la plus vieille**, et si un rafraîchissement peut les
atteindre.

## Ce que le script mesure

1. **La composition par date de tranche** : lignes, lignes jamais confirmées
   (`upstream_confirmed_at IS NULL`), dernière confirmation, nombre de places.
   Une tranche entièrement « jamais confirmée » est une tranche que l'amont ne
   publie plus : aucun `refresh_universe` ne la touchera, puisqu'il upserte ce
   qu'il TROUVE en amont.
2. **La tranche la plus vieille, par place** : pour voir si le retard est
   géographique (une place lente) ou transversal (des symboles retirés).
3. **Le `min` sur les seules lignes confirmées** par la dernière ingestion :
   c'est l'âge que le seuil de péremption devrait juger, puisque c'est le seul
   qu'un refresh fait bouger.

## Ce qu'il NE décide pas

Il ne dit pas s'il faut cesser de servir ces lignes — le screener part
d'`universe`, donc c'est un choix de périmètre produit, et une absence en amont
n'est pas une disparition (`BTS`, `OEM`, `OQX` : 126 jours de silence puis
retour le 2026-10-06, `docs/universe-withdrawn-upstream.md`). Il établit
seulement **qui porte le retard et qui peut le réparer**.
"""

from __future__ import annotations

import argparse
import asyncio
import io
import logging
import sys
from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy import text

# Charge .env avant l'import de la base, qui lit DATABASE_URL à l'import.
from app import config  # noqa: F401
from app.db.database import engine as _engine
from app.log_redaction import install_secret_redaction

logger = logging.getLogger("measure_universe_min_tranche")

PROVENANCE = "financedatabase"

#: La source de date qu'`universe` écrit quand l'historique amont du fichier
#: tient en UN commit. `/health` la range dans `abandoned_slices`, hors du `min`
#: servi : une place abandonnée vieillit sans borne et aucun seuil ne la répare.
SOURCE_NEVER_UPDATED = "github_commit_never_updated"

EXIT_OK = 0
EXIT_NO_DATABASE = 3

_COMPOSITION = text(
    """
    SELECT snapshot_date,
           snapshot_date_source,
           count(*)                                              AS rows,
           count(*) FILTER (WHERE upstream_confirmed_at IS NULL)  AS never_confirmed,
           max(upstream_confirmed_at)                             AS last_confirmed,
           count(DISTINCT exchange)                               AS venues
      FROM universe
     WHERE provenance = :prov
     GROUP BY 1, 2
     ORDER BY 1
    """
)

_OLDEST_BY_VENUE = text(
    """
    SELECT exchange,
           count(*)                                              AS rows,
           count(*) FILTER (WHERE upstream_confirmed_at IS NULL)  AS never_confirmed
      FROM universe
     WHERE provenance = :prov AND snapshot_date = :when
     GROUP BY 1
     ORDER BY 2 DESC
    """
)

_MIN_ON_CONFIRMED = text(
    """
    WITH last AS (
        SELECT max(upstream_confirmed_at) AS at
          FROM universe WHERE provenance = :prov
    )
    SELECT min(snapshot_date) AS oldest, count(*) AS rows
      FROM universe, last
     WHERE provenance = :prov AND upstream_confirmed_at = last.at
    """
)


async def measure() -> dict[str, Any]:
    """Les trois mesures, en lecture seule. Base absente ⇒ `None`."""
    engine = _engine
    if engine is None:
        return {}
    today = datetime.now(timezone.utc).date()
    async with engine.connect() as conn:
        composition = [
            {
                "snapshot_date": r.snapshot_date,
                "source": r.snapshot_date_source,
                "rows": r.rows,
                "never_confirmed": r.never_confirmed,
                "last_confirmed": r.last_confirmed,
                "venues": r.venues,
                "age_days": (today - r.snapshot_date).days,
            }
            for r in (await conn.execute(_COMPOSITION, {"prov": PROVENANCE})).all()
        ]
        # `/health` range les tranches dont l'amont n'a JAMAIS republié le
        # fichier dans `abandoned_slices`, hors de `slices` : la tranche qui
        # porte le `min` servi — donc le futur rouge — est la plus vieille des
        # ENTRETENUES. Mesuré le 2026-11-09 : la plus vieille tout court est le
        # 2026-06-02 (4 lignes, 3 places, déjà classée abandonnée), et celle qui
        # compte est le 2026-08-02 (2 785 lignes, 46 places).
        maintained = [c for c in composition if c["source"] != SOURCE_NEVER_UPDATED]
        oldest = maintained[0]["snapshot_date"] if maintained else None
        abandoned_rows = sum(
            c["rows"] for c in composition if c["source"] == SOURCE_NEVER_UPDATED
        )
        by_venue = (
            [
                {
                    "exchange": r.exchange,
                    "rows": r.rows,
                    "never_confirmed": r.never_confirmed,
                }
                for r in (
                    await conn.execute(
                        _OLDEST_BY_VENUE, {"prov": PROVENANCE, "when": oldest}
                    )
                ).all()
            ]
            if oldest is not None
            else []
        )
        row = (
            await conn.execute(_MIN_ON_CONFIRMED, {"prov": PROVENANCE})
        ).one_or_none()
    return {
        "today": today,
        "composition": composition,
        "oldest_slice": oldest,
        "oldest_by_venue": by_venue,
        "confirmed_oldest": getattr(row, "oldest", None) if row else None,
        "confirmed_rows": getattr(row, "rows", None) if row else None,
        "abandoned_rows": abandoned_rows,
    }


def render(m: dict[str, Any]) -> str:
    """La trace, en français, avec les deux nombres qui tranchent en tête."""
    if not m:
        return "Base indisponible : aucune mesure.\n"
    today: date = m["today"]
    comp = m["composition"]
    retirees = [
        c
        for c in comp
        if c["rows"] == c["never_confirmed"] and c["source"] != SOURCE_NEVER_UPDATED
    ]
    poids = sum(c["rows"] for c in retirees)
    out = io.StringIO()
    w = out.write
    w(f"# Mesure — le `min` d'`universe`, et qui peut le rajeunir ({today})\n\n")
    w(
        f"`python -m scripts.measure_universe_min_tranche`, lecture seule, "
        f"provenance `{PROVENANCE}`.\n\n"
    )
    if m["oldest_slice"] is not None:
        w(
            f"**Tranche entretenue la plus vieille : {m['oldest_slice']}**, "
            f"{(today - m['oldest_slice']).days} jours — c'est elle que `/health` "
            "sert en `slices.oldest`, donc elle qui portera le rouge.\n"
        )
    w(
        f"**{m['abandoned_rows']} ligne(s)** portent `{SOURCE_NEVER_UPDATED}` : "
        "`/health` les range déjà dans `abandoned_slices`, hors du `min` servi.\n"
    )
    if m["confirmed_oldest"] is not None:
        w(
            f"**Sur les seules lignes confirmées par la dernière ingestion : "
            f"{m['confirmed_oldest']}**, {(today - m['confirmed_oldest']).days} jours "
            f"({m['confirmed_rows']} lignes).\n"
        )
    w(
        f"\n**{poids} lignes** réparties sur {len(retirees)} tranche(s) ne sont "
        "JAMAIS confirmées par une ingestion : l'amont ne les publie plus, donc "
        "aucun `refresh_universe` ne les atteint.\n\n"
    )
    w("| tranche | source | lignes | jamais confirmées | dernière confirmation | places | âge (j) |\n")
    w("|---|---|---:|---:|---|---:|---:|\n")
    for c in comp:
        w(
            f"| {c['snapshot_date']} | `{c['source']}` | {c['rows']} | "
            f"{c['never_confirmed']} | {c['last_confirmed'] or '—'} | "
            f"{c['venues']} | {c['age_days']} |\n"
        )
    if m["oldest_by_venue"]:
        w(f"\n## La tranche du {m['oldest_slice']}, par place\n\n")
        w("| place | lignes | jamais confirmées |\n|---|---:|---:|\n")
        for v in m["oldest_by_venue"]:
            w(f"| {v['exchange'] or '— (sans place)'} | {v['rows']} | {v['never_confirmed']} |\n")
    return out.getvalue()


def main(argv: list[str] | None = None) -> int:
    install_secret_redaction()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", default="", help="fichier de trace UTF-8")
    args = parser.parse_args(argv)

    m = asyncio.run(measure())
    trace = render(m)
    if args.out:
        io.open(args.out, "w", encoding="utf-8", newline="").write(trace)
        logger.info("Trace écrite dans %s", args.out)
    else:
        sys.stdout.write(trace)
    return EXIT_OK if m else EXIT_NO_DATABASE


if __name__ == "__main__":
    sys.exit(main())
