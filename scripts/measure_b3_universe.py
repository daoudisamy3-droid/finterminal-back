"""Phase 0 du chantier `b3_universe` — rejouable, et en LECTURE SEULE.

    python -m scripts.measure_b3_universe                  # périmètre seul
    python -m scripts.measure_b3_universe --latence        # + 10 appels B3
    python -m scripts.measure_b3_universe --sortie x.json  # dépose le JSON

Ce script ne fait que des `SELECT` et, sur demande, dix appels `GetDetail`. Il
n'écrit jamais en base. Les mesures qu'il rejoue sont celles de
`docs/phase0/b3-universe-orphelins.md` ; la décision qu'elles justifient est
dans `docs/b3-universe.md`.

**Il existe parce qu'un chiffre publié doit pouvoir être refait.** Les 180
orphelins, les 134 codes CVM et les 157 ROE ont d'abord été mesurés depuis un
scratchpad de session, qui ne survit pas à la session — une règle payée
plusieurs fois sur ce projet. Le JSON complet des 180 lignes est versionné
(`docs/phase0/b3-universe-orphelins.json`) ; ceci en est le producteur.

**La latence est mesurée À PART, et sur dix appels seulement.** La passe
complète du 2026-10-03 a rendu 30 971,9 s bout en bout, ce qui est impossible :
le transport borne chaque appel à 30 s, donc 134 appels ne peuvent pas dépasser
~4 050 s. Le processus avait été suspendu par le poste. Dix appels suffisent à
chiffrer honnêtement ce que la passe coûte, sans refaire 134 requêtes chez une
source qui ne sert aucun en-tête de quota et dont Cloudflare est le frontal.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import statistics
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any, Iterable

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# `app.config` AVANT `app.db.database` : c'est son import qui appelle
# `load_dotenv()`. Inversé, `engine` vaudrait `None` sur un poste dont les
# variables ne sont que dans `.env`.
from app import config  # noqa: E402,F401
from sqlalchemy import text  # noqa: E402

from app.db.database import engine  # noqa: E402
from app.services import b3_listed, b3_universe as bu  # noqa: E402

logger = logging.getLogger("measure_b3_universe")

ORPHELINS_SQL = """
SELECT c.symbol, c.cvm_code, c.roe, c.currency
FROM cvm_financial_metrics c
LEFT JOIN universe u ON u.symbol = c.symbol
WHERE u.symbol IS NULL
ORDER BY c.symbol
"""

# Les contrôles de NON-RÉGRESSION à relever avant et après toute ingestion
# réelle. Le contrôle qui compte n'est pas « ça marche » mais « rien d'autre
# n'a bougé », et il se vérifie par un `count`, pas sur parole.
CONTROLES: tuple[tuple[str, str], ...] = (
    ("universe_total", "SELECT count(*) FROM universe"),
    ("universe_bvmf", "SELECT count(*) FROM universe WHERE mic='BVMF'"),
    (
        "screener_bvmf_brazil",
        "SELECT count(*) FROM universe WHERE mic='BVMF' "
        "AND country='Brazil' AND delisted IS false",
    ),
    (
        "temoin_us",
        "SELECT count(*) FROM universe WHERE country='United States' "
        "AND mic IN ('XNYS','XNAS','XASE','ARCX','BATS') AND delisted IS false",
    ),
    ("cvm_symboles", "SELECT count(*) FROM cvm_financial_metrics"),
    (
        "universe_bvmf_summary_rempli",
        "SELECT count(*) FROM universe WHERE mic='BVMF' AND summary IS NOT NULL",
    ),
)

# Dix codes CVM réels pour la latence. Pas d'échantillon tiré au hasard : les
# mêmes à chaque passage, pour que deux mesures se comparent.
CODES_LATENCE: tuple[str, ...] = (
    "26174", "9512", "11975", "23825", "24112",
    "19305", "906", "14311", "20060", "25461",
)


async def mesurer_base() -> dict[str, Any]:
    """Le périmètre et les contrôles de non-régression. Que des `SELECT`."""
    if engine is None:
        raise RuntimeError(
            "DATABASE_URL absente : la mesure a besoin de LIRE la base"
        )
    async with engine.connect() as conn:
        orphelins = [
            {
                "symbol": s,
                "cvm_code": code,
                "roe": float(roe) if roe is not None else None,
                "currency": devise,
            }
            for s, code, roe, devise in (
                await conn.execute(text(ORPHELINS_SQL))
            ).all()
        ]
        controles = {
            nom: (await conn.execute(text(sql))).scalar_one()
            for nom, sql in CONTROLES
        }
        provenance = {}
        try:
            provenance = {
                str(p): int(n)
                for p, n in (
                    await conn.execute(
                        text(
                            "SELECT provenance, count(*) FROM universe "
                            "GROUP BY 1 ORDER BY 2 DESC"
                        )
                    )
                ).all()
            }
        except Exception as exc:  # noqa: BLE001 — colonne pas encore créée
            logger.info("`universe.provenance` pas encore là (%s)", exc)
    await engine.dispose()

    symboles = [o["symbol"] for o in orphelins]
    return {
        "orphelins": len(orphelins),
        "codes_cvm_distincts": len({o["cvm_code"] for o in orphelins}),
        "orphelins_a_roe": sum(1 for o in orphelins if o["roe"] is not None),
        "longueurs_de_code": dict(
            sorted(Counter(len(bu.trading_code(s)) for s in symboles).items())
        ),
        "suffixes": bu.suffix_census(symboles),
        "controles_non_regression": controles,
        "universe_par_provenance": provenance,
        "lignes": orphelins,
    }


def mesurer_latence(codes: Iterable[str] = CODES_LATENCE) -> dict[str, Any]:
    """La latence réelle d'un `GetDetail`, sur dix appels. Rien n'est écrit."""
    durees: list[float] = []
    vides = 0
    for code in codes:
        debut = time.monotonic()
        fiche = b3_listed.get_detail(code)
        durees.append(time.monotonic() - debut)
        vides += 0 if fiche else 1
        logger.info("  %s : %.3f s%s", code, durees[-1], "" if fiche else " VIDE")
    return {
        "appels": len(durees),
        "fiches_vides": vides,
        "mediane_s": round(statistics.median(durees), 3),
        "moyenne_s": round(statistics.fmean(durees), 3),
        "min_s": round(min(durees), 3),
        "max_s": round(max(durees), 3),
        "extrapolation_134_appels_s": round(statistics.fmean(durees) * 134, 1),
        "note": (
            "pause de politesse de 0,20 s comprise (b3_listed.B3_DELAY_SECONDS)"
        ),
    }


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Phase 0 du chantier b3_universe — lecture seule"
    )
    parser.add_argument(
        "--latence",
        action="store_true",
        help="mesurer aussi la latence B3 (10 appels GetDetail)",
    )
    parser.add_argument(
        "--sortie", type=Path, default=None, help="fichier JSON de sortie"
    )
    args = parser.parse_args(list(argv) if argv is not None else None)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    mesure: dict[str, Any] = asyncio.run(mesurer_base())
    if args.latence:
        mesure["latence_b3"] = mesurer_latence()

    resume = {k: v for k, v in mesure.items() if k != "lignes"}
    logger.info("MESURE %s", json.dumps(resume, ensure_ascii=False))
    if args.sortie:
        args.sortie.parent.mkdir(parents=True, exist_ok=True)
        args.sortie.write_text(
            json.dumps(mesure, ensure_ascii=False, indent=1), encoding="utf-8"
        )
        logger.info("mesure déposée dans %s", args.sortie)
    return 0


if __name__ == "__main__":
    sys.exit(main())
