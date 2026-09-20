"""Mesures du chantier `b3-market-cap` — LECTURE SEULE.

    python -m scripts.measure_b3_market_cap perimetre  --out perimetre.txt
    python -m scripts.measure_b3_market_cap faux-verts --out faux-verts.txt

**Aucun `create_all`, aucun `INSERT`, aucun `UPDATE`, aucun DDL.** Le script
ouvre son propre moteur plutôt que d'appeler `app.db.init_db`, dont le
`create_all` toucherait le schéma de production — même règle que
`scripts/measure_screener_bresil.py` et `scripts/measure_cvm_bresil.py`.

Deux sous-commandes, parce que les deux questions n'ont ni la même source ni le
même coût.

`perimetre` répond « combien de lignes ce chantier peut-il capitaliser, et
combien doit-il refuser d'avance ? ». Il ne touche que notre base : le
découpage par code de classe B3, les racines, et **les racines qui portent
plusieurs classes préférentielles vivantes** — celles pour lesquelles B3 publie
UN seul `numberPreferredShares` et qui sont donc refusées par construction.

`faux-verts` répond « la source signale-t-elle une entrée inconnue ? ». Elle ne
la signale pas, et c'est le fait fondateur de toutes les gardes du chantier :
trois racines inventées rendent trois fiches complètes en HTTP 200, et une
quatrième — `EMBR`, bien réelle et qui n'est pas Embraer — **passe les deux
témoins de la fiche**. **Quatre requêtes**, la seule sortie réseau de ce script.

**Toute sortie va dans un fichier UTF-8**, jamais dans un `print` : la console
Windows est en cp1252 et « PETRÓLEO BRASILEIRO » y lèverait
`UnicodeEncodeError` au milieu d'un run, c'est-à-dire entre la mesure et sa
lecture.

Le tableau complet de l'entonnoir — statut par statut, les 421 lignes — se
rejoue autrement, et sans une ligne de code de plus :

    python -m scripts.refresh_b3_market_cap --dry-run --dump <dir>
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from collections import Counter
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import app.config  # noqa: E402,F401  (charge `.env` avant toute lecture d'URL)
from app.services import b3_listed, b3_market_cap as mc  # noqa: E402

# Les racines qui n'existent pas, et ce que chacune fait dire à B3.
FALSE_GREEN_ROOTS = ("QQQQQQ", "ZZZZ", "XXXX", "EMBR")


def async_database_url() -> str:
    """L'URL de base, ramenée au driver asyncpg. Lève si elle manque.

    `DATABASE_PUBLIC_URL` est lue AVANT `DATABASE_URL` : sur Railway,
    `DATABASE_URL` porte le domaine privé `*.railway.internal`, qui ne résout
    pas depuis un poste de travail. Aucune des deux n'est jamais écrite dans la
    sortie.
    """
    url = os.environ.get("DATABASE_PUBLIC_URL") or os.environ.get("DATABASE_URL", "")
    if not url:
        raise SystemExit("DATABASE_URL absente : mesure impossible")
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return url.replace(prefix, "postgresql+asyncpg://", 1)
    return url


async def measure_perimetre() -> list[str]:
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine

    engine = create_async_engine(async_database_url(), pool_pre_ping=True)
    try:
        async with engine.connect() as conn:
            rows = [
                dict(r._mapping)
                for r in await conn.execute(
                    text(
                        "SELECT u.symbol, u.delisted, "
                        "(c.symbol IS NOT NULL) AS a_cvm "
                        "FROM universe u "
                        "LEFT JOIN cvm_financial_metrics c ON c.symbol = u.symbol "
                        "WHERE u.mic = 'BVMF'"
                    )
                )
            ]
            deja = (
                await conn.execute(
                    text(
                        "SELECT count(*) FROM discovery_metrics "
                        "WHERE symbol LIKE '%.SA'"
                    )
                )
            ).scalar_one()
    finally:
        await engine.dispose()

    alive = [r for r in rows if not r["delisted"]]
    familles: Counter[str] = Counter()
    scope: list[dict[str, Any]] = []
    for row in alive:
        parsed = mc.parse_trading_code(row["symbol"])
        if parsed is None:
            familles["code_non_reconnu"] += 1
            continue
        root, code = parsed
        klass = mc.share_class(code)
        if klass is None:
            familles[f"hors_perimetre_suffixe_{code}"] += 1
            continue
        familles[klass] += 1
        scope.append({"symbol": row["symbol"], "root": root, "a_cvm": row["a_cvm"]})

    shared = mc.preferred_classes_by_root([row["symbol"] for row in scope])
    out = [
        "# Périmètre de la capitalisation BVMF — lecture seule",
        "",
        f"lignes BVMF en base ............ {len(rows)}",
        f"dont vivantes .................. {len(alive)}",
        f"lignes d'action (ON + PN) ...... {len(scope)}",
        f"racines distinctes ............. {len({r['root'] for r in scope})}",
        f"dont portant déjà des ratios CVM {sum(1 for r in scope if r['a_cvm'])}",
        f"lignes `.SA` déjà dans `discovery_metrics` {deja}",
        "",
        "## Découpage par code de classe B3",
        "",
    ]
    for famille, count in familles.most_common():
        out.append(f"{famille:<34} {count}")
    out += [
        "",
        "## Racines à PLUSIEURS classes préférentielles vivantes",
        "",
        "B3 publie UN seul `numberPreferredShares` pour toutes les classes :",
        "ces lignes sont refusées par construction, jamais réparties.",
        "",
        f"racines concernées ............. {len(shared)}",
        f"lignes concernées .............. {sum(len(v) for v in shared.values())}",
        "",
    ]
    for root, lines in sorted(shared.items()):
        out.append(f"  {root} : {', '.join(lines)}")
    return out


def measure_false_greens() -> list[str]:
    out = [
        "# B3 ne dit jamais « inconnu » — quatre requêtes",
        "",
        "Une racine inventée rend HTTP 200 et une fiche COMPLÈTE, rabattue par",
        "préfixe sur autre chose. C'est le fait fondateur des gardes du",
        "chantier : un refus de la source n'existe pas, il faut le fabriquer.",
        "",
        "| racine demandée | `codeCVM` | `code` servi | `tradingName` | actions | 2 témoins |",
        "|---|---|---|---|---:|---|",
    ]
    for root in FALSE_GREEN_ROOTS:
        decoded = b3_listed.call(
            "GetListedSupplementCompany",
            {"issuingCompany": root, "language": "pt-br"},
        )
        fiche = decoded[0] if isinstance(decoded, list) and decoded else None
        if fiche is None:
            out.append(f"| `{root}` | — | — | *aucune fiche* | — | — |")
            continue
        passes = b3_listed.accepts_supplement(fiche, root)
        out.append(
            f"| `{root}` | `{fiche.get('codeCVM')}` | `{fiche.get('code')}` | "
            f"{str(fiche.get('tradingName') or '').strip()} | "
            f"{fiche.get('totalNumberShares')} | "
            f"{'**PASSENT**' if passes else 'refusée'} |"
        )
    out += [
        "",
        "La dernière ligne est celle qui compte : `EMBR` est une racine RÉELLE",
        "(« EMBRAST INDÚSTRIA E COMÉRCIO »), donc les deux témoins de la fiche",
        "passent. Ce qui la disqualifie est son capital social nul — et c'est",
        "pour cela que `issuer_is_corroborated` en compte quatre, pas deux.",
    ]
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Mesures du chantier b3-market-cap")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("perimetre", "faux-verts"):
        one = sub.add_parser(name)
        one.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)

    if args.command == "perimetre":
        lines = asyncio.run(measure_perimetre())
    else:
        lines = measure_false_greens()
    args.out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
