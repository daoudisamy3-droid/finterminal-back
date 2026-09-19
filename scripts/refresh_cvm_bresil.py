"""Ingestion des ratios financiers brésiliens depuis les CSV DFP de la CVM.

MANUEL, jamais au boot — même contrat que `scripts/refresh_bulk_facts.py`.

    python -m scripts.refresh_cvm_bresil                    # ingestion complète
    python -m scripts.refresh_cvm_bresil --dry-run          # mesure, N'ÉCRIT RIEN
    python -m scripts.refresh_cvm_bresil --from-year 2020   # millésimes récents
    python -m scripts.refresh_cvm_bresil --archives-dir ./cvm   # archives locales

Décision : `docs/cvm-bresil.md`. Mesures : `docs/phase0/cvm-bresil.md`.

Ce que ça écrit, et ce que ça ne touche pas
-------------------------------------------
**Une seule table, `cvm_financial_metrics`, et elle est NEUVE** : `create_all` la
crée sans toucher aux autres. Rien dans `universe`, rien dans
`financial_metrics` (dont `cik` est `NOT NULL` sur 6 989 lignes peuplées), et
**rien dans `discovery_metrics.market_cap`** — un `Float` sans devise dont la clé
de tri s'appelle `market_cap_usd`. Le branchement au screener appartient à un
autre chantier.

Le coût, mesuré
---------------
Dix-sept millésimes (2010 à l'année courante), **17 requêtes HTTP et ~198 Mo**
vers `dados.cvm.gov.br`, sans clé ni compte. Puis **une requête B3 par déposant**
pour l'appariement — 1 218 mesurées, 551 s. Total : **1 235 requêtes pour 344
émetteurs servis, soit 3,6 par émetteur**.

À comparer aux **326 940 appels Yahoo** que `docs/phase0/screener-hors-us.md` a
chiffrés pour l'univers hors US, à 11,7 requêtes par émetteur réellement obtenu
et 4 exercices de profondeur. Ici : 3,6 requêtes et **dix-sept exercices**.

Aucun octet ne touche le DISQUE
-------------------------------
Chaque millésime est téléchargé en mémoire, digéré, puis libéré avant le suivant :
l'empreinte est celle d'UN millésime (13,6 Mo au pire), pas des dix-sept, et les
~4,3 Go de CSV cumulés ne sont jamais matérialisés. C'est ce qui rend ce job
planifiable sur Railway sans rouvrir la question qui maintient `quarterly_bulk`
en manuel — le disque d'un conteneur y est éphémère et sa taille n'est pas
mesurable depuis le dépôt. `--archives-dir` sert aux relectures locales et
n'écrit rien lui non plus : il ne fait que RELIRE des archives déjà là.

Durée mesurée bout en bout : **622 s**, dont 70 s de parse et 551 s
d'appariement. C'est l'appariement qui domine, et il est borné par la pause de
politesse envers B3, pas par le calcul.

Idempotence
-----------
`ON CONFLICT (symbol) DO UPDATE`. Deux exécutions de suite laissent la table dans
le même état, aux dates d'instantané près. Aucun `DELETE` : une ligne dont
l'émetteur cesse de déposer garde sa dernière valeur connue et **vieillit
visiblement** par `snapshot_date`, ce qui est plus honnête que de la faire
disparaître.

Codes de sortie
---------------
`0` succès · `2` échec nommé (`IngestionError`) · `1` échec inattendu.
`--dry-run` rend `0` s'il a pu tout mesurer, `2` sinon — un `--dry-run` qui
échoue doit échouer, sinon il vaut mieux ne pas l'avoir.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import csv
import io
import json
import logging
import re
import sys
import time
import urllib.error
import urllib.request
import zipfile
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Iterator

import httpx
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

# `app.config` AVANT `app.db.database`, et l'ordre est PORTANT.
#
# `app/config.py` appelle `load_dotenv()` à l'import ; `app/db/database.py` lit
# `os.getenv("DATABASE_URL")` **au moment de son propre import** et fige son
# engine. Importer la base en premier donne donc un `engine` à `None` même quand
# `.env` porte l'URL — et l'ingestion sort en « DATABASE_URL absente » après
# avoir payé le parse et l'appariement.
#
# Mesuré : le premier run complet de ce script a échoué exactement là, après
# **634 secondes** de travail utile. Les autres `refresh_*` y échappent par
# accident — ils importent `app.config` pour une constante, et l'ordre
# alphabétique le place avant `app.db`. Ici rien n'était nécessaire de
# `app.config`, donc la dépendance était invisible. Elle est maintenant écrite.
import app.config  # noqa: E402,F401  (charge `.env` avant que l'engine ne se fige)
from app.db.database import Base, engine  # noqa: E402
from app.db.models import CvmFinancialMetrics  # noqa: E402
from app.services import cvm_facts, financial_metrics  # noqa: E402

logger = logging.getLogger("refresh_cvm_bresil")

CVM_URL = (
    "https://dados.cvm.gov.br/dados/CIA_ABERTA/DOC/DFP/DADOS/"
    "dfp_cia_aberta_{year}.zip"
)

# 2010 est le premier millésime publié ; il n'y a rien avant, vérifié par `HEAD`.
# Chaque millésime porte deux exercices, donc 2010 ouvre la profondeur à 2009.
FIRST_YEAR = 2010

B3_DETAIL = (
    "https://sistemaswebb3-listados.b3.com.br/listedCompaniesProxy/"
    "CompanyCall/GetDetail/{payload}"
)

# B3 n'est PAS un régulateur du dépôt : elle n'a ni `SEC_LIMITER`, ni
# `FINRA_LIMITER`, ni `CFTC_LIMITER`, et la règle « un limiteur par régulateur »
# interdit d'emprunter celui d'un autre par commodité. Faute de limiteur propre,
# le script s'auto-borne par une pause explicite et **journalise le nombre
# d'appels émis**. 709 requêtes à 5 par seconde tiennent en ~2,5 minutes, une
# fois par an.
B3_DELAY_SECONDS = 0.20
B3_TIMEOUT = 30.0

DOWNLOAD_CHUNK = 1 << 20  # 1 Mio
UPSERT_BATCH = 500

# Suffixe numérique 31 à 39 : un BDR est le certificat d'un titre ÉTRANGER, dont
# l'émetteur ne dépose rien à la CVM. Convention publiée par la place.
BDR_SUFFIX_RE = re.compile(r"3[1-9]$")


class IngestionError(RuntimeError):
    """Échec bloquant de l'ingestion."""


# ---------------------------------------------------------------------------
# Téléchargement
# ---------------------------------------------------------------------------


async def download_vintage(year: int) -> io.BytesIO:
    """Télécharge un millésime EN MÉMOIRE. Aucune clé, aucun compte, aucun disque.

    **Rien n'est écrit sur disque, et c'est ce qui rend ce job planifiable.** Un
    millésime pèse 8,9 à 13,6 Mo compressés ; il est lu, digéré, puis libéré
    avant le suivant, donc l'empreinte est celle d'UN millésime et non des seize.
    `zipfile` exige une source *seekable* et un `BytesIO` en est une — les neuf
    membres d'une archive sont donc relus sans nouvel appel réseau.

    L'alternative — 185 Mo écrits dans le conteneur — aurait rouvert la question
    qui maintient `quarterly_bulk` en manuel : le disque d'un conteneur Railway
    est éphémère et sa taille n'est pas mesurable depuis le dépôt. Ici la
    question ne se pose pas, plutôt que d'être tranchée à l'estime.
    """
    url = CVM_URL.format(year=year)
    buffer = io.BytesIO()
    async with httpx.AsyncClient(timeout=120.0, follow_redirects=True) as client:
        async with client.stream("GET", url) as response:
            if response.status_code != 200:
                raise IngestionError(
                    f"millésime {year} : HTTP {response.status_code} sur {url}"
                )
            media = (response.headers.get("content-type") or "").split(";")[0].strip()
            if media not in ("application/zip", "application/x-zip-compressed"):
                # Un portail qui rend une page d'erreur en HTTP 200 est le piège
                # d'OpenDART, mesuré dans `docs/phase0/screener-hors-us.md` §5.3 :
                # 200 et 975 octets de `text/html` au lieu d'un ZIP. On refuse sur
                # le TYPE et pas sur le code — un `200` n'est pas une réponse.
                raise IngestionError(
                    f"millésime {year} : type inattendu {media!r} — le portail a "
                    "probablement rendu une page d'erreur en HTTP 200"
                )
            async for chunk in response.aiter_bytes(DOWNLOAD_CHUNK):
                buffer.write(chunk)
    buffer.seek(0)
    if not zipfile.is_zipfile(buffer):
        raise IngestionError(
            f"millésime {year} : {buffer.getbuffer().nbytes} octets qui ne sont "
            "pas un ZIP"
        )
    buffer.seek(0)
    logger.info(
        "millésime %d téléchargé en mémoire : %s octets",
        year, f"{buffer.getbuffer().nbytes:,}",
    )
    return buffer


# ---------------------------------------------------------------------------
# Lecture en flux
# ---------------------------------------------------------------------------


def index_name(year: int) -> str:
    return f"dfp_cia_aberta_{year}.csv"


def statement_name(statement: str, scope: str, year: int) -> str:
    return f"dfp_cia_aberta_{statement}_{scope}_{year}.csv"


def stream_csv(bundle: zipfile.ZipFile, member: str) -> Iterator[dict[str, str]]:
    """Itère un CSV de l'archive SANS la décompresser sur disque."""
    if member not in bundle.namelist():
        return
    with bundle.open(member) as raw:
        wrapper = io.TextIOWrapper(raw, encoding=cvm_facts.ENCODING, newline="")
        yield from csv.DictReader(wrapper, delimiter=cvm_facts.DELIMITER)


def vintage_of(bundle: zipfile.ZipFile) -> int:
    """L'année du millésime, lue DANS l'archive et non dans le nom de fichier.

    Un fichier renommé à la main ne doit pas décider de l'exercice qu'on croit
    lire — c'est le genre d'erreur qui ne se voit qu'au chiffre servi.
    """
    for name in bundle.namelist():
        match = re.fullmatch(r"dfp_cia_aberta_(\d{4})\.csv", name)
        if match:
            return int(match.group(1))
    raise IngestionError("archive sans index `dfp_cia_aberta_<ANNÉE>.csv`")


def digest_vintage(
    bundle: zipfile.ZipFile,
    collector: cvm_facts.Collector,
    index_by_vintage: dict[int, dict[str, Any]],
) -> int:
    """Pousse un millésime dans le collecteur, puis rend son année.

    Pour chaque état, le périmètre `con` AVANT `ind`. Le collecteur vérifie cet
    ordre et lève s'il est rompu : le repli individuel ne peut pas se décider
    avant que tout le consolidé du couple soit connu, et un mélange silencieux
    des deux périmètres associerait un actif consolidé à un résultat social.
    """
    year = vintage_of(bundle)
    rows = list(stream_csv(bundle, index_name(year)))
    if not rows:
        raise IngestionError(f"millésime {year} : index vide ou absent")
    collector.note_documents(year, rows)
    index_by_vintage[year] = {
        cvm_facts.normalize_cnpj(r["CNPJ_CIA"]): r for r in rows
    }
    for statement in cvm_facts.STATEMENTS:
        for scope in cvm_facts.SCOPES:
            collector.begin(year, statement, scope)
            for row in stream_csv(bundle, statement_name(statement, scope, year)):
                collector.feed(row)
    logger.info(
        "millésime %d lu : %d faits retenus, %d émetteurs cumulés",
        year, collector.counters.kept, len(collector.issuers()),
    )
    return year


# ---------------------------------------------------------------------------
# L'appariement, et ce qui le prouve
# ---------------------------------------------------------------------------


def b3_detail(cvm_code: int) -> dict[str, Any] | None:
    """La fiche B3 d'un déposant, par son code CVM.

    Deux pièges de transport, tous deux mesurés et non supposés :

    1. **La réponse est du JSON DOUBLEMENT encodé** — un `json.loads` rend une
       `str`. Sans le second, chaque réponse passait sans lever et ressortait
       sans `cnpj` : 709 requêtes pour 0 appariement, et zéro erreur signalée.
       Le faux vert exact que le dépôt proscrit.
    2. **Le jeu de caractères diffère d'un point d'entrée à l'autre** — ce
       point-ci sert du `ISO-8859-1`. Il est lu dans l'en-tête, jamais présumé.
    """
    body = json.dumps(
        {"codeCVM": str(cvm_code), "language": "pt-br"}, separators=(",", ":")
    )
    payload = base64.b64encode(body.encode("utf-8")).decode("ascii")
    request = urllib.request.Request(
        B3_DETAIL.format(payload=payload),
        headers={"Accept": "application/json", "User-Agent": "finterminal-cvm"},
    )
    try:
        with urllib.request.urlopen(request, timeout=B3_TIMEOUT) as response:
            charset = response.headers.get_content_charset() or "utf-8"
            text = response.read().decode(charset, errors="replace")
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        logger.warning("B3 codeCVM %s : %s", cvm_code, type(exc).__name__)
        return None
    try:
        decoded = json.loads(text)
        if isinstance(decoded, str):
            decoded = json.loads(decoded)
    except json.JSONDecodeError:
        return None
    return decoded if isinstance(decoded, dict) else None


def resolve_symbols(
    index: dict[str, dict[str, Any]],
) -> tuple[dict[str, tuple[str, int]], dict[str, int], int]:
    """Codes de négociation → (CNPJ, code CVM), et les compteurs de l'appariement.

    **L'appariement repose sur DEUX identifiants écrits par DEUX autorités.** B3
    publie, dans une seule réponse, les codes de négociation, le `cnpj` et le
    `codeCVM` ; la CVM écrit les deux derniers dans son index. Le contrôle est
    que les deux désignent la MÊME société. Un désaccord n'est pas tranché, il
    est ÉCARTÉ — c'est la règle de `docs/cik-entite-vide.md`, où deux entités
    portaient un nom identique au caractère près et l'une était la mauvaise.

    **La voie courte est interdite, et elle a été mesurée fausse.** Dériver
    l'émetteur de la racine du symbole (`PETR4.SA` → `PETR`) et la chercher dans
    `issuingCompany` donne, pour `EMBR`, « EMBRAST INDÚSTRIA E COMÉRCIO » — pas
    Embraer. 1 604 des 3 525 entrées de l'annuaire B3 portent une racine sans
    être cotées. `EMBR3.SA` aurait reçu les comptes d'une autre société.
    """
    by_code: dict[int, str] = {}
    for cnpj, row in index.items():
        try:
            by_code[int(row["CD_CVM"])] = cnpj
        except (TypeError, ValueError, KeyError):
            continue

    mapping: dict[str, tuple[str, int]] = {}
    counters: dict[str, int] = {
        "filers": len(index),
        "b3_queried": 0,
        "b3_answered": 0,
        "concordant": 0,
        "discordant_skipped": 0,
        "no_quoted_code": 0,
        "bdr_codes_skipped": 0,
        "tickers": 0,
    }
    calls = 0
    for cvm_code in sorted(by_code):
        counters["b3_queried"] += 1
        detail = b3_detail(cvm_code)
        calls += 1
        time.sleep(B3_DELAY_SECONDS)
        if not detail or not detail.get("cnpj"):
            continue
        counters["b3_answered"] += 1
        cnpj_b3 = cvm_facts.normalize_cnpj(str(detail.get("cnpj")))
        cnpj_cvm = by_code[cvm_code]
        if cnpj_b3 != cnpj_cvm or cnpj_b3 not in index:
            # Les deux autorités ne désignent pas la même société : on ne choisit
            # pas, on renonce à cette ligne.
            counters["discordant_skipped"] += 1
            continue
        counters["concordant"] += 1
        codes = {str(detail.get("code") or "").strip().upper()}
        for other in detail.get("otherCodes") or []:
            codes.add(str(other.get("code") or "").strip().upper())
        kept = 0
        for code in sorted(codes):
            # `PETR-DEB62` est une débenture, pas une action.
            if not code or not code.isalnum():
                continue
            if BDR_SUFFIX_RE.search(code):
                counters["bdr_codes_skipped"] += 1
                continue
            mapping[code] = (cnpj_cvm, cvm_code)
            kept += 1
        if kept == 0:
            counters["no_quoted_code"] += 1
        counters["tickers"] += kept
    return mapping, counters, calls


# ---------------------------------------------------------------------------
# Construction des lignes
# ---------------------------------------------------------------------------


def _as_date(value: Any) -> date | None:
    try:
        return date.fromisoformat(str(value)[:10]) if value else None
    except (TypeError, ValueError):
        return None


def build_rows(
    collector: cvm_facts.Collector,
    symbols: dict[str, tuple[str, int]],
    source_snapshot: date | None,
    today: date,
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """Une ligne par code de négociation apparié.

    Les ratios viennent de `financial_metrics.compute_metrics`, **sans
    adaptation** : c'est ce qui garantit que le ROE d'un brésilien est calculé
    par le même code, avec les mêmes gardes de signe (capitaux propres ≤ 0 →
    `null`) et le même CAGR à deux bornes strictement positives, que celui d'un
    déposant SEC.

    Les quatre entrées BRUTES, elles, sont remplies ici et non par
    `compute_metrics`, qui les nulle hors USD (`RAW_INPUTS_CURRENCY`). Ce n'est
    pas un contournement de sa garde : cette garde existe parce que
    `financial_metrics` **n'a pas de colonne de devise**, et cette table en a
    une. Le montant part avec sa devise ou ne part pas.
    """
    counters: dict[str, int] = {
        "rows": 0,
        "issuers": 0,
        "with_a_ratio": 0,
        "without_any_ratio": 0,
        "no_reference_year": 0,
        "consolidation_mixed": 0,
        "unmatched_issuers": 0,
    }
    payload_cache: dict[str, dict[str, Any]] = {}
    rows: list[dict[str, Any]] = []
    matched_issuers = {cnpj for cnpj, _code in symbols.values()}
    counters["unmatched_issuers"] = len(collector.issuers() - matched_issuers)

    for ticker, (cnpj, cvm_code) in sorted(symbols.items()):
        if cnpj not in payload_cache:
            payload_cache[cnpj] = collector.fundamentals(cnpj)
        fundamentals = payload_cache[cnpj]
        metrics = financial_metrics.compute_metrics(fundamentals)
        coverage = fundamentals["coverage"]
        if metrics["fiscal_year"] is None:
            counters["no_reference_year"] += 1
            continue
        year = metrics["fiscal_year"]
        consolidation = cvm_facts.consolidation_of_year(fundamentals, year)
        if consolidation == "mixed":
            counters["consolidation_mixed"] += 1
        row: dict[str, Any] = {
            "symbol": f"{ticker}.SA",
            "cnpj": cnpj,
            "cvm_code": cvm_code,
            "source": cvm_facts.SOURCE,
            "currency": cvm_facts.CURRENCY,
            "consolidation": consolidation,
            "fiscal_year": year,
            "fiscal_period_end": _as_date(metrics["fiscal_period_end"]),
            "years_min": coverage["years_min"],
            "years_max": coverage["years_max"],
            "concepts_with_data": coverage["concepts_with_data"],
            "source_snapshot": source_snapshot,
            "snapshot_date": today,
        }
        for column in financial_metrics.METRIC_COLUMNS:
            row[column] = metrics[column]
        for name in financial_metrics.RAW_INPUTS:
            series = financial_metrics.series_by_year(fundamentals["concepts"], name)
            value = series.get(year)
            row[name] = float(value) if value is not None else None
        rows.append(row)
        counters["rows"] += 1
        if financial_metrics.has_any_metric(row):
            counters["with_a_ratio"] += 1
        else:
            counters["without_any_ratio"] += 1
    counters["issuers"] = len({r["cnpj"] for r in rows})
    return rows, counters


# ---------------------------------------------------------------------------
# Écriture
# ---------------------------------------------------------------------------


def build_upsert(rows: list[dict[str, Any]]) -> Any:
    statement = pg_insert(CvmFinancialMetrics).values(rows)
    updatable = {
        column.name: statement.excluded[column.name]
        for column in CvmFinancialMetrics.__table__.columns
        if column.name != "symbol"
    }
    return statement.on_conflict_do_update(index_elements=["symbol"], set_=updatable)


async def upsert_rows(rows: list[dict[str, Any]]) -> tuple[int, int]:
    """Écrit les lignes. Retourne (insérées, mises à jour)."""
    if engine is None:
        raise IngestionError("DATABASE_URL absente : ingestion impossible")

    # `create_all` crée la table ABSENTE et ne touche à aucune autre. C'est le
    # seul DDL de ce script, et il est conditionnel.
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async with engine.begin() as conn:
        known = set(
            (await conn.execute(select(CvmFinancialMetrics.symbol))).scalars().all()
        )
        inserted = sum(1 for row in rows if row["symbol"] not in known)
        for start in range(0, len(rows), UPSERT_BATCH):
            await conn.execute(build_upsert(rows[start : start + UPSERT_BATCH]))
    return inserted, len(rows) - inserted


# ---------------------------------------------------------------------------
# Orchestration
# ---------------------------------------------------------------------------


async def refresh(
    *,
    from_year: int,
    to_year: int,
    archives_dir: Path | None,
    dry_run: bool,
    limit_issuers: int | None,
) -> int:
    started = time.monotonic()
    today = datetime.now(timezone.utc).date()
    years = list(range(from_year, to_year + 1))
    if not years:
        raise IngestionError(f"plage de millésimes vide : {from_year}..{to_year}")

    # La base est vérifiée AVANT le premier octet téléchargé, et pas au moment
    # d'écrire. Mesuré : sans cette garde, l'échec « DATABASE_URL absente »
    # tombait après **634 secondes** de parse et d'appariement — tout le travail
    # payé, rien d'écrit, et 1 218 requêtes émises chez B3 pour rien. Une
    # précondition se vérifie quand elle est connue, pas quand elle sert.
    if not dry_run and engine is None:
        raise IngestionError(
            "DATABASE_URL absente : ingestion impossible. Rien n'a été "
            "téléchargé. Utiliser `--dry-run` pour mesurer sans écrire."
        )

    # Les millésimes sont digérés du plus ANCIEN au plus RÉCENT, **un à la
    # fois**, et chacun est libéré avant le suivant : l'empreinte mémoire est
    # celle d'un millésime (13,6 Mo au pire) et non des seize, et rien ne touche
    # le disque.
    t_parse = time.monotonic()
    collector = cvm_facts.Collector()
    index_by_vintage: dict[int, dict[str, Any]] = {}
    read = 0
    for year in years:
        local = (archives_dir / f"dfp_cia_aberta_{year}.zip") if archives_dir else None
        if local is not None and local.exists() and zipfile.is_zipfile(local):
            logger.info("millésime %d : archive locale réutilisée", year)
            with zipfile.ZipFile(local) as bundle:
                digest_vintage(bundle, collector, index_by_vintage)
        else:
            buffer = await download_vintage(year)
            try:
                with zipfile.ZipFile(buffer) as bundle:
                    digest_vintage(bundle, collector, index_by_vintage)
            finally:
                buffer.close()
        read += 1
    logger.info(
        "parse : %d millésimes, %d faits retenus, %d émetteurs, en %.0f s",
        read, collector.counters.kept, len(collector.issuers()),
        time.monotonic() - t_parse,
    )
    if not collector.issuers():
        raise IngestionError("aucun émetteur collecté : les archives sont-elles lisibles ?")

    # L'APPARIEMENT PART DE L'UNION DES INDEX, PAS DU MILLÉSIME LE PLUS RÉCENT.
    #
    # Le piège, mesuré : **le millésime de l'année courante EXISTE dès le premier
    # dépôt reçu.** Lancé en septembre 2026, le script trouve un
    # `dfp_cia_aberta_2026.zip` bien formé qui ne porte que **8 déposants** — la
    # saison de dépôt de l'exercice 2026 n'aura lieu qu'au premier trimestre 2027.
    # Prendre « le plus récent » comme référence d'appariement réduisait donc le
    # périmètre de 709 déposants à 8, **sans lever et sans qu'aucun compteur ne
    # crie** : les 1 210 autres émetteurs sortaient en `unmatched_issuers`, ce qui
    # ressemble trait pour trait à un problème d'appariement.
    #
    # « Le plus récent » et « le plus complet » ne sont donc pas le même
    # millésime, et c'est le second qu'il faut. Plutôt qu'un seuil sur le nombre
    # de déposants — une heuristique — on prend l'UNION : pour chaque CNPJ, la
    # fiche du millésime le plus récent où il apparaît. Le code CVM y est stable,
    # et un émetteur qui a déposé en 2025 sans avoir encore déposé en 2026 garde
    # son symbole.
    index: dict[str, dict[str, Any]] = {}
    for vintage in sorted(index_by_vintage):
        index.update(index_by_vintage[vintage])
    logger.info(
        "index d'appariement : %d déposants issus de l'union de %d millésimes "
        "(le plus récent, %d, n'en porte que %d)",
        len(index), len(index_by_vintage),
        max(index_by_vintage), len(index_by_vintage[max(index_by_vintage)]),
    )
    if limit_issuers:
        index = dict(sorted(index.items())[:limit_issuers])
        logger.info("appariement borné à %d déposants (--limit-issuers)", len(index))

    t_match = time.monotonic()
    symbols, match_counters, b3_calls = resolve_symbols(index)
    logger.info(
        "appariement : %d codes de négociation pour %d déposants, "
        "%d requêtes B3, en %.0f s",
        len(symbols), match_counters["concordant"], b3_calls,
        time.monotonic() - t_match,
    )
    if not symbols:
        raise IngestionError(
            "aucun symbole apparié : B3 est-elle joignable ? Aucune ligne ne "
            "sera écrite plutôt que des ratios attribués au hasard."
        )

    # `source_snapshot` est la DATE DE RÉCEPTION la plus récente vue dans les
    # index, et pas l'année du dernier fichier lu ni la clôture la plus récente
    # servie. C'est la seule des trois qui ne puisse pas être dans le FUTUR : un
    # émetteur à exercice décalé sert légitimement une clôture en juin 2026, et
    # `{exercice}-12-31` aurait daté l'instantané du 31 décembre 2026 — un
    # instantané postérieur au jour où il est pris.
    source_snapshot = _as_date(collector.latest_received)
    served_years = [year for series in collector.values.values() for year in series]

    rows, row_counters = build_rows(collector, symbols, source_snapshot, today)
    if not rows:
        raise IngestionError("aucune ligne calculée")

    counters = {
        "millesimes": read,
        "millesime_le_plus_recent": max(index_by_vintage),
        "exercice_le_plus_recent_servi": max(served_years) if served_years else None,
        "reception_la_plus_recente": collector.latest_received or None,
        "deposants_index_union": len(index),
        "requetes_b3": b3_calls,
        **collector.counters.as_dict(),
        **match_counters,
        **row_counters,
    }

    if dry_run:
        logger.info("COMPTEURS %s", json.dumps(counters, ensure_ascii=False))
        logger.info(
            "--dry-run : %d lignes calculées, AUCUNE écriture en base", len(rows)
        )
        logger.info("terminé en %.0f s", time.monotonic() - started)
        return 0

    t_write = time.monotonic()
    inserted, updated = await upsert_rows(rows)
    logger.info(
        "écriture : %d insérées, %d mises à jour en %.0f s",
        inserted, updated, time.monotonic() - t_write,
    )

    logger.info("COMPTEURS %s", json.dumps(counters, ensure_ascii=False))
    logger.info("terminé en %.0f s", time.monotonic() - started)
    return 0


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Ingestion des ratios financiers brésiliens (CVM DFP)"
    )
    parser.add_argument("--from-year", type=int, default=FIRST_YEAR)
    parser.add_argument(
        "--to-year", type=int, default=datetime.now(timezone.utc).year,
        help="millésime le plus récent à lire (défaut : l'année courante)",
    )
    parser.add_argument(
        "--archives-dir", type=Path, default=None,
        help="répertoire des archives déjà téléchargées (évite les ~185 Mo)",
    )
    parser.add_argument(
        "--dry-run", action="store_true",
        help="mesure et journalise les compteurs, N'ÉCRIT RIEN en base",
    )
    parser.add_argument(
        "--limit-issuers", type=int, default=None,
        help="borne le nombre de déposants interrogés chez B3 (échantillon)",
    )
    args = parser.parse_args(list(argv) if argv is not None else None)

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    try:
        return asyncio.run(
            refresh(
                from_year=args.from_year,
                to_year=args.to_year,
                archives_dir=args.archives_dir,
                dry_run=args.dry_run,
                limit_issuers=args.limit_issuers,
            )
        )
    except IngestionError as exc:
        logger.error("ÉCHEC : %s", exc)
        return 2
    except Exception as exc:  # noqa: BLE001 - le script doit échouer bruyamment
        logger.exception("ÉCHEC ingestion : %s", exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
