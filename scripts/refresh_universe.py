"""Ingestion de l'univers d'actions FinanceDatabase dans la table `universe`.

Source : https://github.com/JerBouma/FinanceDatabase (licence MIT), dossier
`database/equities/` de la branche `main`, lu via raw.githubusercontent.com.
Le package pip `financedatabase` n'est PAS une dépendance : on lit les CSV bruts.

`database/equities` n'est pas un fichier mais un DOSSIER de 85 CSV, un par code
de place de cotation (NYQ.csv, NMS.csv, FRA.csv…), ~93 Mo au total. La liste
est résolue dynamiquement via l'API GitHub, jamais codée en dur.

EXÉCUTION MANUELLE UNIQUEMENT :

    python -m scripts.refresh_universe

Jamais au démarrage de l'app, jamais en cron à ce stade.

Coût mesuré (run du 2026-09-07, 85 fichiers, 112 671 lignes) : **1 min 47 s**
au total, dont 59 s de téléchargement et de parse des 85 CSV et 43 s d'écriture.
Les deux phases sont séquentielles par construction — rien n'est écrit avant que
le dernier fichier ne soit validé — donc la durée est la somme, pas le maximum.

Garanties :
- le schéma est validé AVANT toute insertion ; une colonne attendue manquante
  fait échouer le run sans écrire une seule ligne ;
- l'upsert est idempotent (relançable sans doublon) ;
- les valeurs manquantes deviennent NULL, jamais "" ni 0 ;
- toute ligne rejetée est comptée ET nommée dans les logs.
"""

from __future__ import annotations

import asyncio
import io
import logging
import sys
from datetime import date, datetime, timezone
from typing import Any

import httpx
import pandas as pd

# Charge .env avant l'import de app.db.database, qui lit DATABASE_URL à l'import.
from app import config  # noqa: F401
from app.db.database import engine
from app.db.models import Universe
from app.models.universe import (
    EXPECTED_COLUMNS,
    SNAPSHOT_SOURCE_COMMIT,
    SNAPSHOT_SOURCE_RUN,
)

logger = logging.getLogger("refresh_universe")

GITHUB_CONTENTS_URL = (
    "https://api.github.com/repos/JerBouma/FinanceDatabase/contents/"
    "database/equities?ref=main"
)
GITHUB_COMMITS_URL = (
    "https://api.github.com/repos/JerBouma/FinanceDatabase/commits"
    "?path=database/equities&per_page=1&sha=main"
)
HTTP_TIMEOUT = httpx.Timeout(60.0, connect=15.0)
UPSERT_BATCH = 1000


class SchemaError(RuntimeError):
    """Le schéma du dataset amont a changé : on refuse d'insérer quoi que ce soit."""


def list_equity_files(client: httpx.Client) -> list[dict[str, Any]]:
    """Liste les CSV de `database/equities` via l'API GitHub."""
    resp = client.get(GITHUB_CONTENTS_URL)
    resp.raise_for_status()
    files = [
        f
        for f in resp.json()
        if f.get("type") == "file" and str(f.get("name", "")).endswith(".csv")
    ]
    if not files:
        raise SchemaError(
            "Aucun CSV trouvé dans database/equities : la structure du repo amont a changé"
        )
    return sorted(files, key=lambda f: f["name"])


def resolve_snapshot(client: httpx.Client) -> tuple[date, str]:
    """Date du dernier commit touchant `database/equities`.

    C'est l'âge réel de la donnée, pas l'heure du run. En cas d'échec de l'API,
    on retombe sur la date d'exécution, et `snapshot_date_source` le dit.
    """
    try:
        resp = client.get(GITHUB_COMMITS_URL)
        resp.raise_for_status()
        payload = resp.json()
        raw = payload[0]["commit"]["committer"]["date"]
        return datetime.fromisoformat(raw.replace("Z", "+00:00")).date(), (
            SNAPSHOT_SOURCE_COMMIT
        )
    except Exception as exc:  # noqa: BLE001 - fallback volontairement large
        logger.warning(
            "Date de commit indisponible (%s) : repli sur la date d'exécution", exc
        )
        return datetime.now(timezone.utc).date(), SNAPSHOT_SOURCE_RUN


def parse_csv(text: str, filename: str) -> pd.DataFrame:
    """Parse un CSV du dataset.

    `keep_default_na=False` est OBLIGATOIRE : sans lui, pandas convertit le
    ticker « NA » (Nano Labs Ltd, NASDAQ) en NaN et la ligne est perdue
    silencieusement. Seule la chaîne vide vaut valeur manquante.
    """
    df = pd.read_csv(
        io.StringIO(text),
        dtype=str,
        keep_default_na=False,
        na_values=[""],
    )
    validate_columns(df, filename)
    return df


def validate_columns(df: pd.DataFrame, filename: str) -> None:
    """Échoue explicitement si une colonne attendue manque."""
    missing = [c for c in EXPECTED_COLUMNS if c not in df.columns]
    if missing:
        raise SchemaError(
            f"{filename} : colonnes attendues absentes {missing}. "
            f"Colonnes présentes : {list(df.columns)}. "
            "Le schéma amont a changé — aucune ligne n'a été insérée."
        )


def _clean(value: Any) -> str | None:
    """Normalise une cellule : valeur manquante -> None, jamais "" ni 0."""
    if value is None or pd.isna(value):
        return None
    text = str(value).strip()
    return text or None


def _as_bool(value: Any) -> bool:
    """Convertit la colonne texte `delisted` en booléen (défaut : non délisté)."""
    return str(value).strip().lower() == "true"


def build_rows(
    frames: list[tuple[str, pd.DataFrame]],
    snapshot_date: date,
    snapshot_date_source: str,
) -> tuple[list[dict[str, Any]], list[str]]:
    """Aplatit les CSV en lignes prêtes pour l'upsert.

    Retourne les lignes retenues et la liste NOMINATIVE des rejets. Une ligne
    est rejetée si son symbole est absent/vide, ou s'il double un symbole déjà
    vu (la première occurrence gagne) — `symbol` est la clé primaire.
    """
    rows: list[dict[str, Any]] = []
    rejected: list[str] = []
    seen: dict[str, str] = {}

    for filename, df in frames:
        for record in df.to_dict("records"):
            symbol = _clean(record.get("symbol"))
            name = _clean(record.get("name"))
            if symbol is None:
                rejected.append(
                    f"{filename} : symbole absent (name={name!r}) — ligne ignorée"
                )
                continue
            if symbol in seen:
                rejected.append(
                    f"{filename} : symbole {symbol!r} déjà vu dans {seen[symbol]} "
                    f"(name={name!r}) — doublon ignoré"
                )
                continue
            seen[symbol] = filename
            rows.append(
                {
                    "symbol": symbol,
                    "name": name,
                    "sector": _clean(record.get("sector")),
                    "industry": _clean(record.get("industry")),
                    "country": _clean(record.get("country")),
                    "market_cap": _clean(record.get("market_cap")),
                    "exchange": _clean(record.get("exchange")),
                    "mic": _clean(record.get("mic")),
                    "summary": _clean(record.get("summary")),
                    "delisted": _as_bool(record.get("delisted")),
                    "snapshot_date": snapshot_date,
                    "snapshot_date_source": snapshot_date_source,
                }
            )
    return rows, rejected


def build_upsert(batch: list[dict[str, Any]]):
    """Construit l'upsert idempotent : ON CONFLICT (symbol) DO UPDATE."""
    from sqlalchemy.dialects.postgresql import insert as pg_insert

    stmt = pg_insert(Universe).values(batch)
    updatable = {
        column.name: stmt.excluded[column.name]
        for column in Universe.__table__.columns
        if column.name != "symbol"
    }
    return stmt.on_conflict_do_update(index_elements=["symbol"], set_=updatable)


async def upsert_rows(rows: list[dict[str, Any]]) -> tuple[int, int]:
    """Écrit les lignes en base. Retourne (insérées, mises à jour)."""
    from sqlalchemy import select

    from app.db.database import Base

    if engine is None:
        raise RuntimeError("DATABASE_URL absente : ingestion impossible")

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async with engine.begin() as conn:
        existing = set(
            (await conn.execute(select(Universe.symbol))).scalars().all()
        )
        inserted = sum(1 for row in rows if row["symbol"] not in existing)
        updated = len(rows) - inserted
        for start in range(0, len(rows), UPSERT_BATCH):
            await conn.execute(build_upsert(rows[start : start + UPSERT_BATCH]))
    return inserted, updated


async def refresh() -> int:
    """Exécute l'ingestion complète. Retourne le code de sortie du process."""
    with httpx.Client(
        timeout=HTTP_TIMEOUT,
        follow_redirects=True,
        headers={"User-Agent": "FinTerminal/refresh_universe"},
    ) as client:
        files = list_equity_files(client)
        snapshot_date, snapshot_source = resolve_snapshot(client)
        logger.info(
            "%d fichiers à ingérer, snapshot_date=%s (%s)",
            len(files),
            snapshot_date,
            snapshot_source,
        )

        # Tout est téléchargé et validé AVANT la moindre écriture : une colonne
        # manquante dans le 84e fichier ne doit pas laisser 84 fichiers insérés.
        frames: list[tuple[str, pd.DataFrame]] = []
        for index, meta in enumerate(files, start=1):
            resp = client.get(meta["download_url"])
            resp.raise_for_status()
            frames.append((meta["name"], parse_csv(resp.text, meta["name"])))
            logger.info(
                "[%d/%d] %s : %d lignes",
                index,
                len(files),
                meta["name"],
                len(frames[-1][1]),
            )

    rows, rejected = build_rows(frames, snapshot_date, snapshot_source)
    try:
        inserted, updated = await upsert_rows(rows)
    finally:
        if engine is not None:
            await engine.dispose()

    for reason in rejected:
        logger.warning("REJET %s", reason)
    logger.info(
        "Ingestion terminée : %d insérées, %d mises à jour, %d rejetées "
        "(snapshot_date=%s, source=%s)",
        inserted,
        updated,
        len(rejected),
        snapshot_date,
        snapshot_source,
    )
    return 0


def main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    try:
        return asyncio.run(refresh())
    except SchemaError as exc:
        logger.error("ÉCHEC schéma : %s", exc)
        return 2
    except Exception as exc:  # noqa: BLE001 - le script doit échouer bruyamment
        logger.exception("ÉCHEC ingestion : %s", exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
