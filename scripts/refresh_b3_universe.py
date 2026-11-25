"""Ingestion dans `universe` des lignes brésiliennes que FinanceDatabase ignore.

    python -m scripts.refresh_b3_universe                 # SIMULATION (défaut)
    python -m scripts.refresh_b3_universe --dump mesures/ # idem, lignes déposées
    python -m scripts.refresh_b3_universe --apply         # écriture réelle

Décision : `docs/b3-universe.md`. Mesures : `docs/phase0/b3-universe-orphelins.md`
et `docs/phase0/b3-universe-orphelins.json`. Logique pure :
`app/services/b3_universe.py`. Transport et garde B3 : `app/services/b3_listed.py`.

**LA SIMULATION EST LE DÉFAUT, et c'est l'inverse des autres scripts
d'ingestion du dépôt.** `refresh_b3_market_cap` écrit sauf `--dry-run` ; ici il
faut `--apply` pour toucher la base. La raison est dans la cible : ce script
est le seul à écrire dans `universe`, la table que le screener lit en premier
et qui porte 112 687 lignes d'une autre source. Un défaut d'inattention doit
coûter une mesure, pas une écriture.

CE QUE CE SCRIPT ÉCRIT, ET CE QU'IL NE TOUCHE JAMAIS
----------------------------------------------------
Il insère une ligne par orphelin corroboré — un symbole de
`cvm_financial_metrics` qui n'a AUCUNE ligne dans `universe`. L'insertion n'en
met **aucune** à jour : `ON CONFLICT (symbol) DO NOTHING`. Une ligne
`provenance='financedatabase'` est **intouchable**, et c'est le test le plus
important du lot (`tests/test_b3_universe.py`). Un `DO UPDATE` — la forme
qu'a `refresh_universe`, et qu'on recopie d'instinct — effacerait le `sector`
GICS, l'`industry` et la catégorie de capitalisation de toute ligne que
FinanceDatabase rattraperait un jour, pour les remplacer par les `null` que les
arbitrages A3 et A6 imposent aux lignes B3.

La seule mise à jour (D27) : la colonne `snapshot_date`, sur les lignes
`b3_listed` que B3 déclare encore. Leur date est celle de la dernière lecture.

LE LEVIER, MESURÉ : PAS L'ANNUAIRE PAGINÉ
------------------------------------------
`cvm_financial_metrics` porte déjà `cvm_code` par symbole, et les 180
orphelins se replient sur **134 codes CVM distincts** : **134 appels
`GetDetail`, ~60 s**, au lieu des 3 525 appels / ~26 min qu'aurait coûtés
`GetInitialCompanies`. L'annuaire paginé n'est donc pas nécessaire à ce
chantier — et son piège `pageSize >= 150` (HTTP 200, `results: []`,
`totalRecords: null`) n'a pas à être affronté.

LE COÛT, MESURÉ LE 2026-10-03
------------------------------
| étape | volume | durée |
|---|---|---|
| périmètre (1 `SELECT`) | 180 lignes, 134 codes | < 1 s |
| B3 (`GetDetail`) | **134 requêtes**, 0 fiche vide, 0 échec | ~60 s |

Les 134 requêtes passent par la pause de politesse de 0,20 s de
`b3_listed.call`. B3 ne sert **aucun en-tête de quota** et Cloudflare est en
frontal : le nombre d'appels est journalisé à chaque exécution, précisément
parce qu'aucune réponse ne le dira.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
import time
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable

from sqlalchemy import inspect as sa_inspect
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# `app.config` AVANT `app.db.database`, et l'ordre n'est pas cosmétique :
# c'est son import qui appelle `load_dotenv()`. Inversé, `engine` vaudrait
# `None` sur un poste dont les variables ne sont que dans `.env`, et le script
# échouerait sur « DATABASE_URL absente » avec une base parfaitement joignable.
from app import config  # noqa: E402
from app.db.database import Base, engine  # noqa: E402
from app.db.models import CvmFinancialMetrics, Universe  # noqa: E402
from app.models.universe import PROVENANCE_B3_LISTED  # noqa: E402
from app.services import b3_listed, b3_universe as bu  # noqa: E402

logger = logging.getLogger("refresh_b3_universe")

UPSERT_BATCH = 500

# La colonne que ce chantier ajoute à une table PEUPLÉE. `create_all` n'émet
# que du `CREATE` conditionnel : il ne l'ajoutera JAMAIS, et le défaut ne se
# verrait qu'à la première écriture, en production, en colonne inconnue. D'où
# la vérification explicite, qui refuse d'écrire et rend le DDL exact — un
# `ALTER TABLE` sur une table peuplée est une décision du product owner et pas
# un effet de bord d'un script (`docs/no-nominal-ddl.md`). C'est le
# comportement qu'a eu `refresh_b3_market_cap` pour ses trois colonnes de
# change le 2026-09-23, et il a bien servi.
# `upstream_confirmed_at` rejoint la liste parce que `build_row` la NOMME
# désormais (à `null`, décidé) : un `INSERT` qui nomme une colonne absente
# échoue sur un message de driver au lieu du refus propre ci-dessous. La
# colonne vient de `feat/universe-withdrawn-upstream` ; ce script ne l'écrit
# jamais autrement qu'à `null` — FinanceDatabase ne porte pas ces symboles.
REQUIRED_COLUMNS = ("provenance", "upstream_confirmed_at")

# Le DDL exact, rendu dans le refus. Le défaut SERVEUR porte la migration :
# les 112 687 lignes existantes reçoivent `'financedatabase'` sans qu'aucun
# script ait à les parcourir. L'index suit dans le même geste — la colonne
# n'est lue que filtrée, sur 177 lignes parmi 112 864.
REQUIRED_DDL = (
    "ALTER TABLE universe\n"
    "  ADD COLUMN provenance varchar NOT NULL DEFAULT 'financedatabase';\n"
    "CREATE INDEX ix_universe_provenance ON universe (provenance);\n"
    # Celle-ci N'A PAS de défaut, et c'est l'inverse délibéré de la première :
    # il n'existe aucune valeur juste à écrire sur les lignes existantes —
    # personne n'a observé l'amont pour elles — et `null` est la seule réponse
    # honnête (`docs/universe-withdrawn-upstream.md`).
    "ALTER TABLE universe\n"
    "  ADD COLUMN upstream_confirmed_at date;\n"
    "CREATE INDEX ix_universe_upstream_confirmed_at\n"
    "  ON universe (upstream_confirmed_at);"
)


class IngestionError(RuntimeError):
    """Échec bloquant de l'ingestion."""


# ---------------------------------------------------------------------------
# Périmètre — un SELECT, aucune écriture
# ---------------------------------------------------------------------------


async def load_orphans() -> list[dict[str, Any]]:
    """Les symboles de `cvm_financial_metrics` absents d'`universe`.

    C'est exactement la question que pose le LEFT JOIN du screener, retournée :
    une ligne de ratios sans ligne d'univers ne peut être servie par aucune
    requête, quelle qu'elle soit.

    `roe` est lu avec, et il ne sert à rien d'autre qu'à CHIFFRER le gain : le
    script n'écarte jamais une ligne faute de ratio, et la présence d'un ROE
    n'est pas un témoin d'existence.
    """
    if engine is None:
        raise IngestionError("DATABASE_URL absente : ingestion impossible")

    async with engine.connect() as conn:
        rows = (
            await conn.execute(
                select(
                    CvmFinancialMetrics.symbol,
                    CvmFinancialMetrics.cvm_code,
                    CvmFinancialMetrics.roe,
                )
                .outerjoin(Universe, Universe.symbol == CvmFinancialMetrics.symbol)
                .where(Universe.symbol.is_(None))
                .order_by(CvmFinancialMetrics.symbol)
            )
        ).all()
    orphans = [
        {"symbol": symbol, "cvm_code": cvm_code, "roe": roe}
        for symbol, cvm_code, roe in rows
    ]
    logger.info(
        "périmètre : %d orphelins, %d codes CVM distincts, %d porteurs d'un ROE",
        len(orphans),
        len({o["cvm_code"] for o in orphans}),
        sum(1 for o in orphans if o["roe"] is not None),
    )
    return orphans


async def load_known() -> list[dict[str, Any]]:
    """Les lignes B3 déjà écrites, avec leur code CVM : celles à RELIRE.

    Sans elles la tranche n'a plus aucune date neuve dès que les orphelins sont
    écrits : mesuré le 2026-11-25, passage du 2026-11-01 en `ok` en 2 s,
    tranche restée au 2026-10-03, `stale: true` sans retour possible.
    """
    if engine is None:
        raise IngestionError("DATABASE_URL absente : ingestion impossible")

    async with engine.connect() as conn:
        rows = (
            await conn.execute(
                select(CvmFinancialMetrics.symbol, CvmFinancialMetrics.cvm_code)
                .join(Universe, Universe.symbol == CvmFinancialMetrics.symbol)
                .where(Universe.provenance == PROVENANCE_B3_LISTED)
                .order_by(CvmFinancialMetrics.symbol)
            )
        ).all()
    return [{"symbol": symbol, "cvm_code": cvm_code} for symbol, cvm_code in rows]


# ---------------------------------------------------------------------------
# B3 — une fiche GetDetail par code CVM, jamais par symbole
# ---------------------------------------------------------------------------


def fetch_details(
    codes: Iterable[Any],
    *,
    get_detail: Callable[[Any], dict[str, Any] | None] = b3_listed.get_detail,
) -> tuple[dict[str, dict[str, Any] | None], dict[str, Any]]:
    """`{code CVM: fiche}`, et les compteurs de l'étape.

    **Un appel par CODE, pas par symbole** : les 180 orphelins se replient sur
    134 codes, et une racine à deux classes partage sa fiche. Appeler par
    symbole coûterait 46 requêtes de plus pour des réponses identiques.

    `get_detail` est injectable pour les tests seulement, comme le `limiter`
    d'`EDGARService` ; en production tout passe par `b3_listed`.
    """
    details: dict[str, dict[str, Any] | None] = {}
    appels = 0
    debut = time.monotonic()
    for code in codes:
        details[str(code)] = get_detail(code)
        appels += 1
        if appels % 25 == 0:
            logger.info("  ...%d/%d fiches B3", appels, len(details))
    vides = sum(1 for fiche in details.values() if not fiche)
    compteurs = {
        "appels": appels,
        "fiches_vides": vides,
        "secondes": round(time.monotonic() - debut, 1),
    }
    logger.info(
        "B3 : %d appels, %d fiche(s) vide(s), %.1f s",
        appels,
        vides,
        compteurs["secondes"],
    )
    return details, compteurs


# ---------------------------------------------------------------------------
# Construction des lignes et rapport chiffré
# ---------------------------------------------------------------------------


def build_rows(
    orphans: list[dict[str, Any]],
    details: dict[str, dict[str, Any] | None],
    today: date,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Une ligne d'`universe` par orphelin corroboré, et le rapport chiffré.

    **Chaque refus est NOMMÉ par ligne**, jamais agrégé en un total : « 3
    refusés » n'aide personne, « `AZEV11.SA` : B3 déclare `AZEV3`, `AZEV4` »
    se vérifie à la main en une minute.
    """
    retenus: list[dict[str, Any]] = []
    refuses: list[dict[str, Any]] = []
    activity_servis = 0

    for orphan in orphans:
        symbol = orphan["symbol"]
        detail = details.get(str(orphan["cvm_code"]))
        raison = bu.refusal(detail, symbol)
        if raison is not None:
            refuses.append(
                {
                    "symbol": symbol,
                    "cvm_code": orphan["cvm_code"],
                    "raison": raison,
                    "societe": (detail or {}).get("companyName"),
                    "codes_declares_par_b3": sorted(
                        b3_listed.trading_codes_of_detail(detail)
                    ),
                    "roe": orphan["roe"],
                }
            )
            continue
        assert detail is not None  # `refusal` l'a déjà garanti
        # A4 — le trou de la mesure du 2026-10-03, comblé ici : `activity`
        # avait été vu peuplé sur la fiche témoin et JAMAIS compté sur les 177.
        # C'était un trou de la mesure, pas un fait sur la donnée.
        if str(detail.get("activity") or "").strip():
            activity_servis += 1
        retenus.append(bu.build_row(symbol=symbol, detail=detail, today=today))

    symboles = [row["symbol"] for row in retenus]
    rapport: dict[str, Any] = {
        "orphelins": len(orphans),
        "codes_cvm_distincts": len({o["cvm_code"] for o in orphans}),
        "corrobores": len(retenus),
        "refuses": len(refuses),
        "refuses_par_raison": dict(
            sorted(Counter(r["raison"] for r in refuses).items())
        ),
        "refuses_nommes": refuses,
        # A4 — compté et écrit, comme la spec l'exige.
        "activity_servis": activity_servis,
        "activity_absents": len(retenus) - activity_servis,
        "summary_non_nuls": sum(1 for row in retenus if row["summary"]),
        # A5 — les suffixes de droit et de reçu, comptés et nommés.
        "suffixes": bu.suffix_census(symboles),
        # Le GAIN, et c'est ce que le chantier promet de rendre visible.
        "orphelins_a_roe": sum(1 for o in orphans if o["roe"] is not None),
        "corrobores_a_roe": sum(
            1
            for o in orphans
            if o["roe"] is not None
            and o["symbol"] in {row["symbol"] for row in retenus}
        ),
        "refuses_a_roe": sum(1 for r in refuses if r["roe"] is not None),
        # A3 — dit dans le rapport, pas seulement dans la doc : ces lignes ne
        # répondront à aucun filtre sectoriel.
        "sector_ecrits": sum(1 for row in retenus if row["sector"] is not None),
        "market_cap_ecrits": sum(
            1 for row in retenus if row["market_cap"] is not None
        ),
    }
    return retenus, rapport


# ---------------------------------------------------------------------------
# Écriture
# ---------------------------------------------------------------------------


def build_upsert(rows: list[dict[str, Any]], *, insert: Any = pg_insert) -> Any:
    """`ON CONFLICT (symbol) DO NOTHING`. **Jamais un `DO UPDATE`.**

    C'est la garde centrale du chantier. `universe` porte 112 687 lignes
    FinanceDatabase ; cette ingestion n'en ajoute que 177 et n'a aucune
    autorité sur les autres. Un `DO UPDATE` — la forme de `refresh_universe`,
    celle qu'on recopie d'instinct — écraserait leur `sector` GICS, leur
    `industry` et leur catégorie de capitalisation par les `null` que A3 et A6
    imposent aux lignes B3, et un `sector` disparu ne se remarque pas : le
    filtre rend juste moins de lignes.

    `insert` est injectable **pour les tests seulement** — même seam que le
    `limiter` d'`EDGARService` — pour que la garde se vérifie sur un moteur
    réel et pas seulement sur une chaîne SQL compilée. En production, c'est
    toujours le dialecte Postgres.
    """
    return (
        insert(Universe)
        .values(rows)
        .on_conflict_do_nothing(index_elements=["symbol"])
    )


async def check_columns() -> list[str]:
    """Les colonnes manquantes d'`universe`. Vide si tout est là.

    Ne lève pas : l'appelant décide quoi en faire — la simulation avertit,
    `--apply` refuse.
    """
    if engine is None:
        raise IngestionError("DATABASE_URL absente : ingestion impossible")

    def _columns(connection: Any) -> set[str]:
        inspector = sa_inspect(connection)
        if not inspector.has_table(Universe.__tablename__):
            return set()
        return {c["name"] for c in inspector.get_columns(Universe.__tablename__)}

    async with engine.connect() as conn:
        present = await conn.run_sync(_columns)
    if not present:
        return []  # table absente : `create_all` la créera complète
    return [name for name in REQUIRED_COLUMNS if name not in present]


async def write(rows: list[dict[str, Any]]) -> int:
    """Insère les lignes. Appelée seulement sous `--apply`."""
    if not rows:
        return 0
    missing = await check_columns()
    if missing:
        raise IngestionError(
            "colonnes absentes de `universe` : "
            + ", ".join(missing)
            + ". `create_all` n'ajoute jamais une colonne à une table qui "
            "existe (docs/no-nominal-ddl.md). Le DDL à passer À LA MAIN, une "
            "fois, est une décision du product owner :\n\n"
            + REQUIRED_DDL
        )
    async with engine.begin() as conn:  # type: ignore[union-attr]
        await conn.run_sync(Base.metadata.create_all)
    async with engine.begin() as conn:  # type: ignore[union-attr]
        for start in range(0, len(rows), UPSERT_BATCH):
            await conn.execute(build_upsert(rows[start : start + UPSERT_BATCH]))
    return len(rows)


async def redate(symbols: list[str], today: date) -> None:
    """La date de lecture des lignes que B3 déclare encore. **Rien d'autre**,
    et jamais une ligne d'une autre provenance : la garde de `build_upsert`
    reste entière."""
    async with engine.begin() as conn:  # type: ignore[union-attr]
        for start in range(0, len(symbols), UPSERT_BATCH):
            await conn.execute(
                update(Universe)
                .where(
                    Universe.symbol.in_(symbols[start : start + UPSERT_BATCH]),
                    Universe.provenance == PROVENANCE_B3_LISTED,
                )
                .values(snapshot_date=today)
            )


async def count_by_provenance() -> dict[str, int]:
    """Le compte de lignes par provenance. Le contrôle AVANT/APRÈS d'une
    ingestion réelle se vérifie par un `count`, jamais sur parole."""
    from sqlalchemy import func

    if engine is None:
        raise IngestionError("DATABASE_URL absente")
    try:
        async with engine.connect() as conn:
            rows = (
                await conn.execute(
                    select(Universe.provenance, func.count()).group_by(
                        Universe.provenance
                    )
                )
            ).all()
    except Exception as exc:  # noqa: BLE001 — colonne pas encore créée
        logger.info("comptage par provenance indisponible (%s)", exc)
        return {}
    return {str(p): int(n) for p, n in rows}


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------


async def refresh(args: argparse.Namespace) -> int:
    today = datetime.now(timezone.utc).date()
    if not args.apply:
        logger.info(
            "MODE SIMULATION (défaut) : B3 est interrogée, la base est LUE, "
            "rien n'est écrit. `--apply` pour écrire."
        )

    orphans = await load_orphans()
    # Colonne `provenance` absente : aucune ligne B3 ne peut exister à relire.
    missing = await check_columns()
    known = [] if missing else await load_known()
    if not orphans and not known:
        logger.info("aucun orphelin et aucune ligne B3 à relire. Rien à faire.")
        return 0
    if args.limit:
        orphans, known = orphans[: args.limit], known[: args.limit]
        logger.info(
            "périmètre tronqué à %d orphelins et %d lignes connues (--limit)",
            len(orphans),
            len(known),
        )

    codes = sorted({str(o["cvm_code"]) for o in orphans + known})
    details, compteurs_b3 = fetch_details(codes)
    rows, rapport = build_rows(orphans, details, today)
    confirmes: list[str] = []
    non_confirmes: list[str] = []
    for ligne in known:
        refus = bu.refusal(details.get(str(ligne["cvm_code"])), ligne["symbol"])
        (confirmes if refus is None else non_confirmes).append(ligne["symbol"])
    rapport["connues"] = len(known)
    rapport["connues_confirmees"] = len(confirmes)
    rapport["connues_non_confirmees"] = non_confirmes
    if non_confirmes:
        logger.warning(
            "%d ligne(s) B3 non relue(s), date inchangée : %s",
            len(non_confirmes),
            ", ".join(non_confirmes),
        )
    rapport["b3"] = compteurs_b3
    rapport["snapshot_date"] = today.isoformat()
    rapport["provenance_ecrite"] = PROVENANCE_B3_LISTED
    # Le seuil auquel `/health` tiendra la tranche écrite, rendu dans le
    # rapport : un jeu qu'on reconstruit sans savoir à quel âge il criera est
    # un jeu dont personne ne saura qu'il est mort.
    rapport["seuil_fraicheur_jours"] = config.FRESHNESS_MAX_AGE_DAYS[
        "universe_b3_listed"
    ]

    rapport["colonnes_manquantes"] = missing
    rapport["provenance_avant"] = await count_by_provenance()

    if args.dump:
        args.dump.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        cible = args.dump / f"b3_universe_{stamp}.json"
        cible.write_text(
            json.dumps(
                {"rapport": rapport, "lignes": rows},
                ensure_ascii=False,
                default=str,
                indent=1,
            ),
            encoding="utf-8",
        )
        logger.info("lignes et rapport déposés dans %s", cible)

    for refus in rapport["refuses_nommes"]:
        logger.warning(
            "REFUS %-12s cvm=%-8s %-30s %s | codes déclarés par B3 : %s",
            refus["symbol"],
            refus["cvm_code"],
            str(refus["societe"] or "—")[:30],
            refus["raison"],
            ", ".join(refus["codes_declares_par_b3"]) or "—",
        )

    if args.apply:
        if missing:
            raise IngestionError(
                "colonnes absentes de `universe` : "
                + ", ".join(missing)
                + ". DDL à passer à la main, une fois :\n\n"
                + REQUIRED_DDL
            )
        ecrites = await write(rows)
        await redate(confirmes, today)
        rapport["lignes_inserees_tentees"] = ecrites
        rapport["provenance_apres"] = await count_by_provenance()
        logger.info("%d lignes présentées à l'insertion", ecrites)
    else:
        rapport["lignes_inserees_tentees"] = 0
        if missing:
            logger.warning(
                "la colonne `provenance` manque : `--apply` REFUSERAIT "
                "d'écrire. DDL à passer à la main, une fois :\n\n%s",
                REQUIRED_DDL,
            )

    logger.info(
        "RAPPORT b3_universe %s",
        json.dumps(rapport, ensure_ascii=False, default=str),
    )
    return 0


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Ajoute à `universe` les lignes brésiliennes porteuses de ratios "
            "CVM que FinanceDatabase ignore. SIMULATION par défaut."
        )
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="écrire réellement en base (sans ce drapeau : simulation)",
    )
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument(
        "--dump",
        type=Path,
        default=None,
        help="répertoire où déposer le rapport et les lignes calculées (JSON)",
    )
    args = parser.parse_args(list(argv) if argv is not None else None)

    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    try:
        return asyncio.run(refresh(args))
    except IngestionError as exc:
        logger.error("ÉCHEC : %s", exc)
        return 2
    except Exception as exc:  # noqa: BLE001 — le script doit échouer bruyamment
        logger.exception("ÉCHEC ingestion : %s", exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
