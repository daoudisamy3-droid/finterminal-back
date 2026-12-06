"""Ingestion de `discovery_metrics` — ce qui rend l'univers DÉCOUVRABLE.

MANUEL, jamais au boot — même contrat que `refresh_13f.py` et
`refresh_bulk_facts.py`.

    python -m scripts.refresh_discovery_metrics --stage market
    python -m scripts.refresh_discovery_metrics --stage bulk --archive companyfacts.zip
    python -m scripts.refresh_discovery_metrics --stage classification
    python -m scripts.refresh_discovery_metrics --stage insiders
    python -m scripts.refresh_discovery_metrics --stage all --archive companyfacts.zip
    python -m scripts.refresh_discovery_metrics --stage bulk --stage classification --stage insiders --archive companyfacts.zip

QUATRE ÉTAPES INDÉPENDANTES, ET C'EST LA DÉCISION STRUCTURANTE
--------------------------------------------------------------
Elles n'ont ni la même source, ni la même cadence, ni la même fraîcheur :

| étape | source | cadence | coût mesuré (2026-09-18) |
|---|---|---|---|
| `market` | SEC `frames` + yfinance par lots | quotidienne | 4 appels SEC + 24 lots, ~4 min |
| `bulk` | `companyfacts.zip` | trimestrielle | +4 s sur un parse de 236 s |
| `classification` | Financial Statement Data Sets | trimestrielle | 60 Mo, ~4 s |
| `insiders` | Insider Transactions Data Sets | trimestrielle | 14 Mo, ~3 s |

Les lier dans un seul passage obligerait à télécharger 1,41 Go pour
rafraîchir un cours. Chaque étape écrit ses colonnes ET sa date de snapshot :
`--stage market` ne touche jamais `insider_buyers`, et un `COALESCE` d'upsert
conserve ce que l'étape n'écrit pas.

`financial_metrics` n'est PAS modifiée, et `scripts/refresh_bulk_facts.py` non
plus. C'est ce qui permet d'ajouter la capitalisation en montant sans un seul
`ALTER TABLE` sur une table peuplée.

L'ENTITÉ QUI DÉPOSE (D29-1)
---------------------------
Le périmètre porte le CIK de `company_tickers.json`. Pour XOM, DMRC et XPRO,
c'est une holding sans aucun rapport annuel, et `refresh_bulk_facts` lit
leurs comptes sous l'entité qui dépose (D28) sans garder son CIK — une
colonne de plus exigerait un `ALTER TABLE`. Avec `--archive`, la résolution
est donc REJOUÉE ici, une fois par passage, par la fonction de
`refresh_bulk_facts`, et chaque étape applique la décision mesurée dans
`docs/phase0/decouverte-predecesseur.md`. La ligne garde le CIK de la table.
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import io
import json
import logging
import os
import sys
import time
import zipfile
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Iterable

import httpx
from sqlalchemy import or_, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import SEC_EDGAR_USER_AGENT, SEC_RATE_LIMIT_PER_SEC  # noqa: E402
from app.db.database import Base, engine  # noqa: E402
from app.db.models import DiscoveryMetrics, FinancialMetrics  # noqa: E402
from app.services import discovery_metrics as dm  # noqa: E402
from app.services import financial_metrics, quality_scores, xbrl_facts  # noqa: E402
from app.services.rate_limiter import RateLimiter  # noqa: E402
from app.services.yf_fundamentals import SHARES_END_BAND  # noqa: E402
from scripts import refresh_bulk_facts  # noqa: E402

logger = logging.getLogger("refresh_discovery_metrics")

SEC_DATA = "https://data.sec.gov"
SEC_FILES = "https://www.sec.gov/files"

FRAMES_COVER_PAGE = ("dei", "EntityCommonStockSharesOutstanding", "shares")
FSDS_URL = SEC_FILES + "/dera/data/financial-statement-data-sets/{quarter}.zip"
FORM345_URL = SEC_FILES + "/structureddata/data/insider-transactions-data-sets/{quarter}_form345.zip"
# Depuis `2026q2`, la SEC range les jeux à une autre adresse (mesuré le
# 2026-11-27, D56 : 200 à l'une, 404 à l'autre, colonnes identiques).
# `FORM345_URL` reste l'adresse des jeux jusqu'à `2026q1`, que les sondes
# datées relisent ; l'étape essaie les deux, la plus récente d'abord.
FORM345_URLS = (
    SEC_FILES + "/datastandardsinnovation/data/insider-transactions-data-sets/{quarter}_form345.zip",
    FORM345_URL,
)

# Taille de lot yfinance. Mesuré le 2026-09-18 sur 600 symboles du périmètre :
# 100 par lot → 36,1 s ; 200 → 17,8 s ; 300 → 14,4 s, pour la même couverture
# de 98,7 %. Au-delà, Yahoo tronque silencieusement la réponse — un lot plus
# gros n'est donc pas « encore plus rapide », il est faux sans le dire.
PRICE_BATCH = 300

# Profondeur de l'historique demandé. UN AN et pas cinq jours, et ce n'est pas
# du confort : la même réponse porte le dernier cours, les SPLITS de l'année
# (indispensables au facteur de capitalisation) et les DIVIDENDES sur douze
# mois glissants. Trois besoins, un seul téléchargement.
PRICE_PERIOD = "1y"

UPSERT_BATCH = 1000

# Le script partage la politique de débit SEC, pas une copie.
LIMITER = RateLimiter(SEC_RATE_LIMIT_PER_SEC)

STAGES = ("market", "bulk", "classification", "insiders")


class IngestionError(RuntimeError):
    """Échec bloquant de l'ingestion."""


def _user_agent() -> str:
    agent = SEC_EDGAR_USER_AGENT or os.environ.get("EDGAR_IDENTITY")
    if not agent:
        raise IngestionError(
            "SEC_EDGAR_USER_AGENT (ou EDGAR_IDENTITY) absent : la SEC exige "
            "un User-Agent identifiant l'appelant"
        )
    return agent


async def _sec_get(url: str, timeout: float = 300.0) -> httpx.Response:
    """GET vers la SEC, TOUJOURS derrière `LIMITER`.

    Pas de `httpx.get` nu vers `sec.gov` dans ce dépôt : un appel hors budget
    ne casse aucun test, il fait juste sortir le process de la conformité SEC,
    et la sanction est un ban par IP à déblocage manuel.
    """
    await LIMITER.acquire()
    async with httpx.AsyncClient(
        headers={"User-Agent": _user_agent(), "Accept-Encoding": "gzip, deflate"},
        timeout=httpx.Timeout(timeout, connect=30.0),
        follow_redirects=True,
    ) as client:
        return await client.get(url)


async def load_scope() -> list[tuple[str, int]]:
    """Périmètre : les émetteurs que `financial_metrics` a déjà résolus en CIK.

    On ne refait PAS la résolution ticker → CIK de `refresh_bulk_facts` : elle
    coûte un appel de plus et produirait, le jour où les deux scripts ne
    tournent pas le même jour, deux périmètres différents pour deux tables
    jointes sur la même clé.
    """
    if engine is None:
        raise IngestionError("DATABASE_URL absente : ingestion impossible")
    from app.db.database import AsyncSessionLocal

    async with AsyncSessionLocal() as session:  # type: ignore[misc]
        rows = (
            await session.execute(select(FinancialMetrics.symbol, FinancialMetrics.cik))
        ).all()
    scope = sorted((str(r[0]), int(r[1])) for r in rows if r[0] and r[1] is not None)
    logger.info("périmètre : %d émetteurs (financial_metrics)", len(scope))
    return scope


async def load_predecessors(archive: Path, scope: list[tuple[str, int]]) -> dict[str, int]:
    """`{symbole: CIK qui dépose}` pour le cas C du périmètre (D28 rejouée).

    Coût : un parse du périmètre dans l'archive, plus un appel à l'index de
    la SEC par ticker du cas C (946 sur l'archive du 2026-11-23, 3 substitués).
    Un index injoignable laisse le ticker sous la holding : rien n'est
    substitué sans la preuve, comme dans `refresh_bulk_facts`.
    """
    started = time.monotonic()
    empties = refresh_bulk_facts.find_case_c(archive, scope)
    if not empties:
        return {}
    filers = await refresh_bulk_facts.fetch_annual_filers([s for s, _ in empties])
    counters = dict.fromkeys(refresh_bulk_facts.PREDECESSOR_COUNTERS, 0)
    found = refresh_bulk_facts.find_reporting_entities(archive, empties, filers, counters)
    logger.info(
        "COMPTEURS predecesseurs %s",
        json.dumps({"cas_c": len(empties), **counters}, ensure_ascii=False),
    )
    logger.info("prédécesseurs résolus en %.0f s", time.monotonic() - started)
    return {symbol: int(cik) for symbol, (cik, _fundamentals) in found.items()}


# ---------------------------------------------------------------------------
# Étape `market` — la capitalisation en montant
# ---------------------------------------------------------------------------


async def fetch_cover_page_shares(quarters: Iterable[str]) -> dict[int, dict[str, Any]]:
    """`{cik: {"val", "end"}}` depuis les cadres `dei` de la page de garde.

    Un cadre = UNE requête pour tout le marché. Mesuré : 0,5 à 0,8 s et
    ~580 Ko pour 4 412 sociétés sur `CY2026Q2I`. Le trimestre le plus récent
    passe en premier et les suivants ne COMPLÈTENT que ce qu'il n'a pas : un
    émetteur qui a déposé récemment garde son nombre le plus frais.

    Ne lève jamais. Un cadre absent (le trimestre courant n'est publié qu'une
    fois les dépôts arrivés) est une donnée, pas une panne.
    """
    taxonomy, concept, unit = FRAMES_COVER_PAGE
    out: dict[int, dict[str, Any]] = {}
    for quarter in quarters:
        url = f"{SEC_DATA}/api/xbrl/frames/{taxonomy}/{concept}/{unit}/{quarter}.json"
        try:
            response = await _sec_get(url, timeout=120.0)
        except Exception as exc:  # noqa: BLE001 — une panne réseau n'arrête pas l'étape
            logger.warning("cadre %s indisponible : %s", quarter, exc)
            continue
        if response.status_code != 200:
            logger.info("cadre %s : HTTP %d (non publié ?)", quarter, response.status_code)
            continue
        rows = (response.json() or {}).get("data") or []
        added = 0
        for row in rows:
            try:
                cik = int(row["cik"])
            except (KeyError, TypeError, ValueError):
                continue
            if cik in out:
                continue
            out[cik] = {"val": row.get("val"), "end": row.get("end")}
            added += 1
        logger.info("cadre %s : %d sociétés, %d nouvelles", quarter, len(rows), added)
    return out


async def fetch_sec_order() -> dict[str, int] | None:
    """`{symbole: rang}` dans `company_tickers.json`, ou `None` s'il ne se lit pas.

    Une requête par passage. Ne lève jamais : sans l'ordre, les émetteurs à
    plusieurs symboles sortent `primary_ticker_undetermined` (D108), les
    autres lignes ne changent pas.
    """
    try:
        response = await _sec_get(f"{SEC_FILES}/company_tickers.json", timeout=120.0)
        if response.status_code != 200:
            logger.warning("company_tickers.json : HTTP %d", response.status_code)
            return None
        order: dict[str, int] = {}
        for rank, row in enumerate((response.json() or {}).values()):
            order.setdefault(str(row["ticker"]).upper(), rank)
    except Exception as exc:  # noqa: BLE001 — nommé, puis `null` servi avec sa raison
        logger.warning("company_tickers.json illisible : %s", exc)
        return None
    logger.info("ordre SEC : %d symboles", len(order))
    return order


def quarters_before(today: date, count: int) -> list[str]:
    """Les `count` trimestres civils clos les plus récents, du plus récent au plus ancien.

    Format `CY2026Q2I` — le `I` final n'est pas décoratif : sans lui la SEC
    cherche un cadre de DURÉE et rend 404 sur un concept d'encours.
    """
    year, quarter = today.year, (today.month - 1) // 3 + 1
    out: list[str] = []
    for _ in range(count):
        quarter -= 1
        if quarter == 0:
            year, quarter = year - 1, 4
        out.append(f"CY{year}Q{quarter}I")
    return out


def fetch_prices(symbols: list[str]) -> dict[str, dict[str, Any]]:
    """`{symbole: {"close", "close_date", "dividends_ttm", "splits"}}`, par lots.

    Import local de yfinance : la lib est lourde et un script qui ne fait pas
    cette étape n'a pas à la payer au démarrage.

    **`auto_adjust=False`, et `Adj Close` n'est jamais lu.** Un prix de
    capitalisation est un prix COTÉ, pas un rendement total — même arbitrage
    que l'Altman Z de `/quality` et que `/portfolio/history`. La règle du
    dépôt sur `Adj Close` (faux d'un facteur 100 en sous-unité) ne s'applique
    donc pas ici : on ne le lit pas.
    """
    import warnings

    import yfinance as yf

    out: dict[str, dict[str, Any]] = {}
    total = len(symbols)
    for start in range(0, total, PRICE_BATCH):
        chunk = symbols[start : start + PRICE_BATCH]
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            frame = yf.download(
                chunk,
                period=PRICE_PERIOD,
                interval="1d",
                auto_adjust=False,
                actions=True,
                progress=False,
                threads=True,
                group_by="column",
            )
        if frame is None or frame.empty:
            logger.warning("lot %d-%d : réponse vide", start, start + len(chunk))
            continue
        available = set(frame.columns.get_level_values(0))
        for symbol in chunk:
            record: dict[str, Any] = {}
            if "Close" in available:
                series = frame["Close"].get(symbol)
                if series is not None:
                    series = series.dropna()
                    if not series.empty:
                        record["close"] = float(series.iloc[-1])
                        record["close_date"] = series.index[-1].date()
            if "Dividends" in available:
                series = frame["Dividends"].get(symbol)
                if series is not None:
                    paid = series.dropna()
                    paid = paid[paid > 0]
                    if not paid.empty:
                        # Les coupons sont gardés AVEC leur date, pas sommés
                        # ici : chacun doit être ramené dans la base d'actions
                        # d'aujourd'hui par les splits qui l'ont suivi. Sommer
                        # d'abord perdrait l'information qui permet de le faire
                        # — c'est ce qui donnait 13 340 % de rendement à GMEX.
                        record["dividends"] = [
                            (when.date(), float(value)) for when, value in paid.items()
                        ]
            if "Stock Splits" in available:
                series = frame["Stock Splits"].get(symbol)
                if series is not None:
                    ratios = series.dropna()
                    ratios = ratios[ratios > 0]
                    record["splits"] = [
                        (when.date(), float(value)) for when, value in ratios.items()
                    ]
            if record.get("close") is not None:
                out[symbol] = record
        logger.info("cours : %d/%d symboles traités", min(start + PRICE_BATCH, total), total)
    return out


def borrowed_share_form(
    cover_page: dict[str, Any] | None, filer: dict[str, Any] | None
) -> str | None:
    """La forme du dépôt de l'entité qui dépose, si sa base d'actions est la même.

    Garde fixée avant la lecture (`docs/phase0/decouverte-predecesseur.md`) :
    actions de la page de garde de la holding / dernier encours de fin
    d'exercice de l'entité qui dépose, dans la bande de `withhold_shares_end`.
    Mesuré le 2026-11-25 : XOM 0,976 et XPRO 0,961 dedans ; DMRC 1,264
    dehors — 26 % d'actions de plus que le dernier bilan de Digimarc, ce
    n'est pas la même base, la capitalisation reste `null`.
    """
    cover = dm._dec((cover_page or {}).get("val"))
    ends = [
        c for c in dm.shares_candidates(filer or {})
        if c["basis"] == dm.SHARES_BASIS_PERIOD_END
    ]
    if cover is None or not ends:
        return None
    low, high = SHARES_END_BAND
    if not low <= float(cover / ends[0]["value"]) <= high:
        return None
    return dm.latest_share_form(filer)


def build_market_rows(
    scope: list[tuple[str, int]],
    cover_page: dict[int, dict[str, Any]],
    prices: dict[str, dict[str, Any]],
    archive_shares: dict[int, dict[str, Any]],
    known_forms: dict[str, str],
    today: date,
    predecessors: dict[str, int] | None = None,
    order: dict[str, int] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """Une ligne de capitalisation par émetteur, et les compteurs de l'étape.

    `order` : le rang de chaque symbole dans `company_tickers.json`, qui
    désigne celui d'un CIK qui porte la capitalisation (D108). `None` : les
    émetteurs à plusieurs symboles sortent `primary_ticker_undetermined`.

    Les ACTIONS restent celles de la holding (sa page de garde est la plus
    fraîche) ; seule la FORME du dépôt, qui dit 10-K ou 20-F, s'emprunte à
    l'entité qui dépose, sous la garde de `borrowed_share_form`.
    """
    predecessors = predecessors or {}
    counters: dict[str, int] = {
        "scope": len(scope),
        "avec_cours": 0,
        "avec_actions": 0,
        "actions_page_de_garde": 0,
        "actions_cloture_xbrl": 0,
        "actions_moyenne_diluee": 0,
        "avec_capitalisation": 0,
        "splits_appliques": 0,
        "avec_dividende": 0,
        "dividendes_recales_par_split": 0,
        "forme_empruntee_au_predecesseur": 0,
        "forme_non_empruntee": 0,
    }
    primary, undetermined = dm.listed_first_tickers(scope, order)
    rows: list[dict[str, Any]] = []
    for symbol, cik in scope:
        quote = prices.get(symbol) or {}
        close = quote.get("close")
        if close is not None:
            counters["avec_cours"] += 1

        fundamentals = archive_shares.get(cik)
        shares = dm.resolve_shares(cover_page.get(cik), fundamentals)
        if shares is not None:
            counters["avec_actions"] += 1
            counters[
                {
                    dm.SHARES_BASIS_COVER_PAGE: "actions_page_de_garde",
                    dm.SHARES_BASIS_PERIOD_END: "actions_cloture_xbrl",
                    dm.SHARES_BASIS_DILUTED_AVERAGE: "actions_moyenne_diluee",
                }[shares["basis"]]
            ] += 1

        splits = quote.get("splits")
        factor = dm.split_factor_since(splits, shares["as_of"] if shares else None)
        if factor != 1:
            counters["splits_appliques"] += 1

        # La forme du dépôt vient de l'archive quand elle est là, sinon de ce
        # qu'une passe précédente avait déjà écrit. C'est ce qui permet de
        # rafraîchir les COURS tous les jours sans retélécharger 1,41 Go, sans
        # pour autant qualifier une base d'actions qu'on n'a pas vue.
        form = (
            dm.latest_share_form(fundamentals)
            if fundamentals is not None
            else known_forms.get(symbol)
        )
        filer_cik = predecessors.get(symbol)
        if form is None and fundamentals is not None and filer_cik is not None:
            form = borrowed_share_form(cover_page.get(cik), archive_shares.get(filer_cik))
            counters[
                "forme_empruntee_au_predecesseur" if form else "forme_non_empruntee"
            ] += 1
        status = dm.qualify_market_cap(
            symbol,
            has_price=close is not None,
            has_shares=shares is not None,
            filer_form=form,
            is_primary_ticker=None if cik in undetermined else symbol in primary,
            verified=form is not None,
        )
        if status == dm.MARKET_CAP_COMPUTED:
            status = dm.stale_market_cap_reason(
                quote.get("close_date"), shares["as_of"] if shares else None, today
            ) or status
        cap = (
            dm.market_capitalization(close, shares, factor)
            if status == dm.MARKET_CAP_COMPUTED
            else None
        )
        if cap is None and status == dm.MARKET_CAP_COMPUTED:
            status = dm.MARKET_CAP_NO_SHARES
        if cap is not None:
            counters["avec_capitalisation"] += 1
        counters[f"statut_{status}"] = counters.get(f"statut_{status}", 0) + 1

        dividends = quote.get("dividends")
        coupon = dm.dividends_in_current_basis(dividends, splits)
        if dividends and splits:
            counters["dividendes_recales_par_split"] += 1
        coupon_value = float(coupon) if coupon is not None else None
        yield_pct = dm.dividend_yield(coupon_value, close)
        if yield_pct is not None:
            counters["avec_dividende"] += 1

        rows.append(
            {
                "symbol": symbol,
                "cik": cik,
                "price": close,
                "price_date": quote.get("close_date"),
                # Le périmètre est borné aux places US (`WHITELIST_MIC_US`) par
                # `refresh_bulk_facts`, donc la cotation est en dollars. La
                # devise est ÉCRITE plutôt que sous-entendue : le jour où le
                # périmètre s'élargit, une colonne vide se verra, une hypothèse
                # tacite non.
                "price_currency": "USD" if close is not None else None,
                "shares_outstanding": float(shares["value"]) if shares else None,
                "shares_as_of": shares["as_of"] if shares else None,
                "shares_basis": shares["basis"] if shares else None,
                "split_factor_since_shares": float(factor) if shares else None,
                "market_cap": cap,
                "market_cap_status": status,
                "dividend_ttm_per_share": coupon_value,
                "dividend_yield": yield_pct,
                "market_snapshot_date": today,
            }
        )
    return rows, counters


def read_archive_shares(
    archive: Path,
    scope: list[tuple[str, int]],
    predecessors: dict[str, int] | None = None,
) -> dict[int, dict[str, Any]]:
    """Les séries d'actions du bulk, pour les émetteurs que les cadres ratent.

    Optionnel : sans archive, la capitalisation repose sur les seuls cadres
    `dei`. Le gain est mesuré dans `docs/phase0/screener-discovery.md` §2.
    L'entité qui dépose est lue aussi : sa forme de dépôt peut s'emprunter.
    """
    ciks = [cik for _symbol, cik in scope] + list((predecessors or {}).values())
    out: dict[int, dict[str, Any]] = {}
    with zipfile.ZipFile(archive) as zf:
        available = set(zf.namelist())
        for cik in ciks:
            name = f"CIK{cik:010d}.json"
            if name not in available:
                continue
            try:
                out[cik] = xbrl_facts.extract_fundamentals(json.loads(zf.read(name)))
            except Exception:  # noqa: BLE001 — un émetteur illisible n'arrête rien
                continue
    return out


async def read_known_forms() -> dict[str, str]:
    """La forme de dépôt déjà qualifiée par une passe précédente.

    Permet un `--stage market` SANS archive : les cours se rafraîchissent tous
    les jours, la qualification de la base d'actions ne change qu'au rythme des
    dépôts annuels. Une ligne jamais qualifiée reste `share_basis_unverified`
    et n'obtient pas de capitalisation — jamais un nombre dont on ignore s'il
    est faux d'un facteur cinq.
    """
    if engine is None or DRY_RUN:
        return {}
    from app.db.database import AsyncSessionLocal

    try:
        async with AsyncSessionLocal() as session:  # type: ignore[misc]
            rows = (
                await session.execute(
                    select(
                        DiscoveryMetrics.symbol, DiscoveryMetrics.market_cap_status
                    ).where(DiscoveryMetrics.market_cap_status.is_not(None))
                )
            ).all()
    except Exception as exc:  # noqa: BLE001 — table absente au premier passage
        logger.info("aucune qualification antérieure lisible : %s", exc)
        return {}
    # Seul un statut `computed` prouve qu'un 10-K a été vu. Les autres refus
    # (ADR, préférentielle, second ticker) sont reconstruits à chaque passe :
    # ils ne dépendent que du symbole et du périmètre.
    return {
        symbol: "10-K"
        for symbol, status in rows
        if status == dm.MARKET_CAP_COMPUTED
    }


async def stage_market(
    scope: list[tuple[str, int]],
    archive: Path | None,
    today: date,
    predecessors: dict[str, int],
) -> int:
    started = time.monotonic()
    cover_page = await fetch_cover_page_shares(quarters_before(today, 3))
    archive_shares: dict[int, dict[str, Any]] = {}
    if archive is not None and archive.exists():
        t = time.monotonic()
        archive_shares = read_archive_shares(archive, scope, predecessors)
        logger.info(
            "actions du bulk : %d émetteurs lus en %.0f s",
            len(archive_shares), time.monotonic() - t,
        )
    else:
        logger.info(
            "aucune archive : la base d'actions n'est pas requalifiée, "
            "seules les lignes déjà qualifiées auront une capitalisation"
        )
    known_forms = await read_known_forms() if not archive_shares else {}
    order = await fetch_sec_order()
    t = time.monotonic()
    prices = fetch_prices([symbol for symbol, _ in scope])
    logger.info("cours : %d symboles en %.0f s", len(prices), time.monotonic() - t)

    rows, counters = build_market_rows(
        scope, cover_page, prices, archive_shares, known_forms, today, predecessors, order
    )
    written = await upsert(rows)
    logger.info("COMPTEURS market %s", json.dumps(counters, ensure_ascii=False))
    logger.info("étape market : %d lignes en %.0f s", written, time.monotonic() - started)
    return written


# ---------------------------------------------------------------------------
# Étape `bulk` — les scores de qualité pré-calculés
# ---------------------------------------------------------------------------


def build_bulk_rows(
    archive: Path,
    scope: list[tuple[str, int]],
    today: date,
    predecessors: dict[str, int] | None = None,
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """Scores de qualité et dette totale, depuis l'archive companyfacts.

    Un ticker de `predecessors` est lu sous l'entité qui dépose (sa holding
    n'a aucun rapport annuel) ; la ligne garde le CIK de la table. Mesuré le
    2026-11-25 : Piotroski XOM 4, DMRC 2, XPRO 5, rien sous la holding.

    Le coût marginal est celui de `compute_quality` : **0,54 ms par émetteur**
    mesuré sur 500 émetteurs réels, soit +4 s sur les 236 s de parse du
    périmètre (+1,6 %). C'est le chiffre qui autorise le pré-calcul ; sans lui
    la réponse était « on ne sait pas ».

    `years=1` : filtrer l'univers demande une valeur par émetteur. Demander
    tous les exercices coûterait le parcours complet pour jeter tout sauf le
    premier.
    """
    counters = {
        "scope": len(scope),
        "absent_du_bulk": 0,
        "parses": 0,
        "illisibles": 0,
        "avec_piotroski": 0,
        "avec_altman_z2": 0,
        "avec_roic": 0,
        "avec_beneish": 0,
        "avec_dette": 0,
        "dette_non_usd": 0,
        "lus_sous_le_predecesseur": 0,
    }
    predecessors = predecessors or {}
    rows: list[dict[str, Any]] = []
    with zipfile.ZipFile(archive) as zf:
        available = set(zf.namelist())
        for symbol, cik in scope:
            filer_cik = predecessors.get(symbol, cik)
            name = f"CIK{filer_cik:010d}.json"
            if filer_cik != cik and name in available:
                counters["lus_sous_le_predecesseur"] += 1
            if name not in available:
                counters["absent_du_bulk"] += 1
                continue
            try:
                facts = json.loads(zf.read(name))
                fundamentals = xbrl_facts.extract_fundamentals(facts)
                quality = quality_scores.compute_quality(fundamentals, None, None, years=1)
                flat = dm.flatten_quality(quality)
                year = financial_metrics.reference_year(fundamentals.get("concepts") or {})
                debt = dm.total_debt(fundamentals, year)
            except Exception as exc:  # noqa: BLE001
                counters["illisibles"] += 1
                logger.warning(
                    "émetteur %s (CIK %d) illisible : %s: %s",
                    symbol, cik, type(exc).__name__, exc,
                )
                continue
            counters["parses"] += 1
            for key, column in (
                ("avec_piotroski", "piotroski"),
                ("avec_altman_z2", "altman_z2"),
                ("avec_roic", "roic"),
                ("avec_beneish", "beneish_m"),
            ):
                if flat.get(column) is not None:
                    counters[key] += 1

            # Même règle que les entrées brutes de `financial_metrics` : un
            # MONTANT sans colonne de devise ferait lire des euros comme des
            # dollars. Les scores sont sans unité et restent calculés partout.
            currency = fundamentals.get("currency")
            keep_debt = debt is not None and currency in (
                financial_metrics.RAW_INPUTS_CURRENCY, None
            )
            if debt is not None and not keep_debt:
                counters["dette_non_usd"] += 1
            if keep_debt:
                counters["avec_dette"] += 1

            rows.append(
                {
                    "symbol": symbol,
                    "cik": cik,
                    **flat,
                    "total_debt": float(debt) if keep_debt else None,
                    "total_debt_currency": (
                        financial_metrics.RAW_INPUTS_CURRENCY if keep_debt else None
                    ),
                    "bulk_snapshot_date": today,
                }
            )
    return rows, counters


async def stage_bulk(
    scope: list[tuple[str, int]], archive: Path, today: date, predecessors: dict[str, int]
) -> int:
    started = time.monotonic()
    rows, counters = build_bulk_rows(archive, scope, today, predecessors)
    written = await upsert(rows)
    logger.info("COMPTEURS bulk %s", json.dumps(counters, ensure_ascii=False))
    logger.info("étape bulk : %d lignes en %.0f s", written, time.monotonic() - started)
    return written


# ---------------------------------------------------------------------------
# Étape `classification` — le SIC de la SEC
# ---------------------------------------------------------------------------


def calendar_quarters(today: date, count: int) -> list[str]:
    """Les `count` trimestres civils les plus récents, format `2026q2`."""
    year, quarter = today.year, (today.month - 1) // 3 + 1
    out: list[str] = []
    for _ in range(count):
        out.append(f"{year}q{quarter}")
        quarter -= 1
        if quarter == 0:
            year, quarter = year - 1, 4
    return out


def read_sub_txt(payload: bytes) -> dict[int, dict[str, Any]]:
    """`{cik: {"sic", "sic_description", "country_incorporation"}}` depuis `sub.txt`.

    **Seul `sub.txt` est décompressé.** L'archive trimestrielle pèse 60 Mo et
    contient `num.txt` à 600 Mo décompressé ; `sub.txt` en fait 2,3 Mo et se
    lit en 0,08 s. Extraire l'archive entière coûterait 700 Mo de disque pour
    un fichier sur cinq.
    """
    out: dict[int, dict[str, Any]] = {}
    with zipfile.ZipFile(io.BytesIO(payload)) as zf:
        if "sub.txt" not in zf.namelist():
            return out
        with zf.open("sub.txt") as handle:
            reader = csv.DictReader(
                io.TextIOWrapper(handle, "utf-8", errors="replace"), delimiter="\t"
            )
            for row in reader:
                try:
                    cik = int(row["cik"])
                except (KeyError, TypeError, ValueError):
                    continue
                try:
                    sic = int(str(row.get("sic") or "").strip())
                except (TypeError, ValueError):
                    sic = None
                if sic is None:
                    continue
                letter, label = dm.sic_division(sic)
                out[cik] = {
                    "sic": sic,
                    "sic_division": letter,
                    "sic_description": label,
                    "country_incorporation": (row.get("countryinc") or "").strip() or None,
                }
    return out


def build_classification_rows(
    scope: list[tuple[str, int]],
    known: dict[int, dict[str, Any]],
    predecessors: dict[str, int],
    today: date,
) -> list[dict[str, Any]]:
    """Une ligne par ticker dont le CIK a un code SIC dans les jeux lus.

    Le code de l'entité qui dépose ne sert que si la holding n'en a AUCUN :
    mesuré le 2026-11-25, la holding de XOM n'est dans aucun des trois jeux
    publiés (son premier dépôt tombe en `2026q4`), Exxon Mobil Corp y porte
    2911 ; partout où les deux existent le code est le même, et le pays de
    constitution diffère (XPRO : `KY` contre `NL`) — la holding l'emporte.
    """
    rows = []
    for symbol, cik in scope:
        record = known.get(cik)
        if record is None and symbol in predecessors:
            record = known.get(predecessors[symbol])
        if record is None:
            continue
        rows.append(
            {
                "symbol": symbol,
                "cik": cik,
                **record,
                "classification_snapshot_date": today,
            }
        )
    return rows


async def stage_classification(
    scope: list[tuple[str, int]], quarters: int, today: date, predecessors: dict[str, int]
) -> int:
    started = time.monotonic()
    known: dict[int, dict[str, Any]] = {}
    used: list[str] = []
    for quarter in calendar_quarters(today, quarters):
        try:
            response = await _sec_get(FSDS_URL.format(quarter=quarter))
        except Exception as exc:  # noqa: BLE001
            logger.warning("jeu %s indisponible : %s", quarter, exc)
            continue
        if response.status_code != 200:
            logger.info("jeu %s : HTTP %d (non publié ?)", quarter, response.status_code)
            continue
        parsed = read_sub_txt(response.content)
        added = sum(1 for cik in parsed if cik not in known)
        # Le trimestre le plus récent l'emporte : un émetteur qui change de
        # code SIC garde le dernier que la SEC lui a appliqué, jamais un
        # ancien qui arriverait plus tard dans la boucle.
        for cik, value in parsed.items():
            known.setdefault(cik, value)
        used.append(quarter)
        logger.info(
            "jeu %s : %.1f Mo, %d CIK, %d nouveaux",
            quarter, len(response.content) / 1e6, len(parsed), added,
        )

    rows = build_classification_rows(scope, known, predecessors, today)
    written = await upsert(rows)
    logger.info(
        "COMPTEURS classification %s",
        json.dumps(
            {"jeux": used, "perimetre": len(scope), "avec_sic": written},
            ensure_ascii=False,
        ),
    )
    logger.info(
        "étape classification : %d lignes en %.0f s", written, time.monotonic() - started
    )
    return written


# ---------------------------------------------------------------------------
# Étape `insiders` — les achats groupés sur tout le marché
# ---------------------------------------------------------------------------


def read_form345(
    payload: bytes,
    exclude_other_paper: bool = True,
    counters: dict[str, int] | None = None,
    declared: dict[int, list[set[str]]] | None = None,
) -> tuple[dict[int, dict[str, Any]], tuple[date | None, date | None]]:
    """Agrégats d'achats par CIK émetteur, et la fenêtre de DÉPÔT du jeu.

    La fenêtre est celle des dates de dépôt du jeu, pas une promesse de
    fraîcheur. Elle est rendue pour être stockée par ligne : servir
    « plusieurs initiés ont acheté récemment » sans dater la fenêtre serait la
    seule vraie façon de mentir dans cette famille.

    `counters`, s'il est passé, reçoit `other_paper_excluded` et
    `plan_excluded` : toutes les lignes d'un autre papier (D47-2) et tous les
    achats par un plan (D117), y compris ceux des émetteurs qui en sortent.
    `exclude_other_paper=False` rend le calcul d'avant, pour la sonde.
    `declared`, s'il est passé, reçoit par CIK les symboles écrits par chaque
    dépôt (D107).
    """
    with zipfile.ZipFile(io.BytesIO(payload)) as zf:
        submissions: dict[str, dict[str, Any]] = {}
        filed: list[date] = []
        with zf.open("SUBMISSION.tsv") as handle:
            for row in csv.DictReader(
                io.TextIOWrapper(handle, "utf-8", errors="replace"), delimiter="\t"
            ):
                submissions[row["ACCESSION_NUMBER"]] = row
                when = dm.parse_dataset_date(row.get("FILING_DATE"))
                if when is not None:
                    filed.append(when)
                cik = (row.get("ISSUERCIK") or "").strip()
                if declared is not None and cik.isdigit():
                    declared.setdefault(int(cik), []).append(
                        dm.declared_symbols(row.get("ISSUERTRADINGSYMBOL"))
                    )

        owners: dict[str, set[str]] = {}
        names: dict[str, list[str]] = {}
        with zf.open("REPORTINGOWNER.tsv") as handle:
            for row in csv.DictReader(
                io.TextIOWrapper(handle, "utf-8", errors="replace"), delimiter="\t"
            ):
                owners.setdefault(row["ACCESSION_NUMBER"], set()).add(
                    str(row.get("RPTOWNERCIK") or "").strip()
                )
                names.setdefault(row["ACCESSION_NUMBER"], []).append(
                    str(row.get("RPTOWNERNAME") or "").strip()
                )

        # Les lignes au prix du marché seules (achats, plus les ventes et
        # retenues qui servent de référence aux prix aberrants, D46-1), puis
        # les notes des seuls dépôts d'achats : la règle des doublons (D43-2)
        # lit les notes, et le jeu entier n'a pas à tenir en mémoire (5 935
        # achats, 22 822 ventes, 27 019 retenues sur 103 733 lignes, `2026q1`).
        with zf.open("NONDERIV_TRANS.tsv") as handle:
            market = [
                row
                for row in csv.DictReader(
                    io.TextIOWrapper(handle, "utf-8", errors="replace"), delimiter="\t"
                )
                if (row.get("TRANS_CODE") or "").strip() in dm.MARKET_PRICE_CODES
            ]
        wanted = {
            row.get("ACCESSION_NUMBER")
            for row in market
            if (row.get("TRANS_CODE") or "").strip() == dm.INSIDER_BUY_CODE
        }
        footnotes: dict[tuple[str, str], str] = {}
        if "FOOTNOTES.tsv" in zf.namelist():
            with zf.open("FOOTNOTES.tsv") as handle:
                for row in csv.DictReader(
                    io.TextIOWrapper(handle, "utf-8", errors="replace"), delimiter="\t"
                ):
                    if row.get("ACCESSION_NUMBER") in wanted:
                        footnotes[
                            (row["ACCESSION_NUMBER"], (row.get("FOOTNOTE_ID") or "").strip())
                        ] = row.get("FOOTNOTE_TXT") or ""
        other_paper: dict[int, int] = {}
        planned: dict[int, int] = {}
        aggregates = dm.aggregate_insider_buys(
            submissions,
            owners,
            market,
            owner_names=names,
            footnotes=footnotes,
            exclude_other_paper=exclude_other_paper,
            other_paper_counts=other_paper,
            plan_counts=planned,
        )
        if counters is not None:
            counters["other_paper_excluded"] = sum(other_paper.values())
            counters["plan_excluded"] = sum(planned.values())

    window = (min(filed) if filed else None, max(filed) if filed else None)
    return aggregates, window


def merge_predecessor_insiders(
    aggregates: dict[int, dict[str, Any]],
    scope: list[tuple[str, int]],
    predecessors: dict[str, int],
) -> dict[int, dict[str, Any]]:
    """Les achats déposés sous l'entité qui dépose, unis à ceux de la holding.

    Un jeu trimestriel peut chevaucher la réorganisation : `2026q1` précède
    les trois holdings (0 dépôt sous elles, 19, 11 et 14 sous l'entité qui
    dépose, mesuré le 2026-11-25). Un initié présent des deux côtés reste UN
    initié (`buyers` est un ensemble de CIK de déclarants). L'agrégat rendu
    est clé par le CIK de la table ; celui reçu n'est pas modifié.
    """
    merged = dict(aggregates)
    for symbol, cik in scope:
        filer = aggregates.get(predecessors[symbol]) if symbol in predecessors else None
        if filer is None:
            continue
        own = aggregates.get(cik)
        if own is None:
            merged[cik] = {
                **filer,
                "cik": cik,
                "buyers": set(filer["buyers"]),
                "owner_groups": set(filer.get("owner_groups") or ()),
            }
            continue
        firsts = [d for d in (own["first_trade"], filer["first_trade"]) if d is not None]
        lasts = [d for d in (own["last_trade"], filer["last_trade"]) if d is not None]
        merged[cik] = {
            **own,
            "buyers": own["buyers"] | filer["buyers"],
            "owner_groups": set(own.get("owner_groups") or ())
            | set(filer.get("owner_groups") or ()),
            "transactions": own["transactions"] + filer["transactions"],
            "value": own["value"] + filer["value"],
            "first_trade": min(firsts) if firsts else None,
            "last_trade": max(lasts) if lasts else None,
            "duplicates_excluded": own.get("duplicates_excluded", 0)
            + filer.get("duplicates_excluded", 0),
            "aberrant_prices_excluded": own.get("aberrant_prices_excluded", 0)
            + filer.get("aberrant_prices_excluded", 0),
            "other_paper_excluded": own.get("other_paper_excluded", 0)
            + filer.get("other_paper_excluded", 0),
            "plan_excluded": own.get("plan_excluded", 0) + filer.get("plan_excluded", 0),
        }
    return merged


async def fetch_form345(quarter: str) -> httpx.Response | None:
    """Le jeu du trimestre, ou `None` s'il est en 404 aux deux adresses.

    Tout autre échec est une panne et arrête l'étape : lire un trimestre plus
    ancien à sa place écraserait la table avec du périmé, sans erreur.
    """
    for template in FORM345_URLS:
        try:
            response = await _sec_get(template.format(quarter=quarter))
        except httpx.HTTPError as exc:
            raise IngestionError(f"jeu initiés {quarter} illisible : {exc!r}") from exc
        if response.status_code == 404:
            continue
        if response.status_code != 200:
            raise IngestionError(
                f"jeu initiés {quarter} illisible : HTTP {response.status_code}"
            )
        return response
    return None


async def stage_insiders(
    scope: list[tuple[str, int]], today: date, predecessors: dict[str, int]
) -> int:
    started = time.monotonic()
    for quarter in calendar_quarters(today, 4):
        response = await fetch_form345(quarter)
        if response is None:
            logger.info("jeu initiés %s : 404 aux deux adresses (non publié)", quarter)
            continue
        counters: dict[str, int] = {}
        declared: dict[int, list[set[str]]] = {}
        aggregates, window = read_form345(
            response.content, counters=counters, declared=declared
        )
        # Les dépôts de l'entité qui dépose nomment le symbole de la holding.
        for cik, filer in {(c, predecessors[s]) for s, c in scope if s in predecessors}:
            declared[cik] = declared.get(cik, []) + declared.get(filer, [])
        cik_to_symbol = dm.insider_symbols(scope, declared)
        merged = merge_predecessor_insiders(aggregates, scope, predecessors)
        rows = dm.insider_rows(merged, cik_to_symbol, window, quarter, today)
        # Le jeu se remplace entier, dans la transaction de l'écriture (D57) :
        # sans cela, 738 émetteurs acheteurs de `2026q1` sans achat dans
        # `2026q3` gardaient leur ancien compte (`docs/phase0/inities-planifies.md`).
        written = await upsert(
            rows,
            after=build_clear_insiders(quarter, today, [r["symbol"] for r in rows]),
        )
        logger.info(
            "COMPTEURS insiders %s",
            json.dumps(
                {
                    "jeu": quarter,
                    "poids_mo": round(len(response.content) / 1e6, 1),
                    "emetteurs_acheteurs": len(aggregates),
                    "dans_le_perimetre": written,
                    "acheteurs_sans_symbole_designe": len(
                        {c for _, c in scope if c in merged and c not in cik_to_symbol}
                    ),
                    "fenetre": [str(window[0]), str(window[1])],
                    "au_moins_2_inities": sum(
                        1 for a in aggregates.values() if dm.count_buyers(a) >= 2
                    ),
                    "au_moins_3_inities": sum(
                        1 for a in aggregates.values() if dm.count_buyers(a) >= 3
                    ),
                    "doublons_ecartes": sum(
                        a.get("duplicates_excluded", 0) for a in aggregates.values()
                    ),
                    "prix_aberrants_ecartes": sum(
                        a.get("aberrant_prices_excluded", 0) for a in aggregates.values()
                    ),
                    "autre_papier_ecarte": counters.get("other_paper_excluded", 0),
                    "achats_par_un_plan_ecartes": counters.get("plan_excluded", 0),
                },
                ensure_ascii=False,
            ),
        )
        logger.info(
            "étape insiders : %d lignes en %.0f s", written, time.monotonic() - started
        )
        return written
    raise IngestionError("aucun jeu Form 345 publié sur les quatre derniers trimestres")


# ---------------------------------------------------------------------------
# Écriture
# ---------------------------------------------------------------------------


def build_upsert(rows: list[dict[str, Any]]) -> Any:
    """Upsert qui ne met à jour QUE les colonnes présentes dans les lignes.

    C'est ce qui rend les étapes indépendantes : `--stage market` ne doit pas
    remettre `insider_buyers` à `null` sous prétexte qu'il ne l'écrit pas.
    Sans cette restriction, chaque étape effacerait les trois autres et
    l'ordre d'exécution deviendrait un contrat implicite — le genre de
    dépendance qui ne se découvre qu'en production, un jour où on a lancé les
    étapes dans un autre ordre.
    """
    statement = pg_insert(DiscoveryMetrics).values(rows)
    touched = {key for row in rows for key in row}
    updatable = {
        column.name: statement.excluded[column.name]
        for column in DiscoveryMetrics.__table__.columns
        if column.name != "symbol" and column.name in touched
    }
    return statement.on_conflict_do_update(index_elements=["symbol"], set_=updatable)


# Les colonnes que l'étape `insiders` écrit, donc celles qu'elle efface.
INSIDER_COLUMNS = (
    "insider_buyers",
    "insider_buy_transactions",
    "insider_buy_value",
    "insider_window_start",
    "insider_window_end",
    "insider_dataset",
    "insider_snapshot_date",
)


def build_clear_insiders(
    dataset: str, today: date, symbols: Iterable[str] | None = None
) -> Any:
    """Efface les colonnes d'initiés de toute ligne que ce passage n'a pas écrite.

    Un émetteur sans achat dans le jeu lu n'a pas « 0 acheteur » : il n'a pas
    de mesure, donc `null`, comme celui qui n'a jamais acheté. Les autres
    colonnes de la ligne (cours, scores, SIC) ne sont pas touchées. `symbols`
    nomme les lignes écrites : un achat passé d'un symbole à l'autre le même
    jour ne reste pas sur les deux (D107).
    """
    table = DiscoveryMetrics.__table__.c
    stale = [
        DiscoveryMetrics.insider_dataset.is_distinct_from(dataset),
        DiscoveryMetrics.insider_snapshot_date.is_distinct_from(today),
    ]
    if symbols is not None:
        stale.append(DiscoveryMetrics.symbol.not_in(list(symbols)))
    return (
        update(DiscoveryMetrics)
        .where(or_(*(table[name].is_not(None) for name in INSIDER_COLUMNS)))
        .where(or_(*stale))
        .values(dict.fromkeys(INSIDER_COLUMNS))
    )


# `--dry-run` : tout calculer, n'écrire NULLE PART. Le drapeau n'est pas un
# confort de développement, c'est ce qui rend l'étape mesurable sur la base de
# production sans y toucher — et c'est ainsi que les couvertures de
# `docs/phase0/screener-discovery.md` ont été relevées, en lecture seule.
DRY_RUN = False

# Répertoire de dépôt des lignes calculées en `--dry-run`. Une mesure qui ne
# laisse pas sa matière première derrière elle n'est pas rejouable — et le
# dépôt interdit ailleurs qu'une vérification tronque sa propre entrée.
DUMP_DIR: Path | None = None


async def upsert(rows: list[dict[str, Any]], after: Any = None) -> int:
    """Écrit les lignes, puis `after` dans la MÊME transaction.

    Aucune ligne : rien n'est écrit et `after` ne s'exécute pas — un jeu qui
    ne touche aucun émetteur du périmètre n'efface pas celui d'avant.
    """
    if not rows:
        return 0
    if DUMP_DIR is not None:
        DUMP_DIR.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%H%M%S")
        target = DUMP_DIR / f"rows_{stamp}.json"
        target.write_text(
            json.dumps(rows, ensure_ascii=False, default=str), encoding="utf-8"
        )
        logger.info("lignes déposées dans %s", target)
    if DRY_RUN:
        logger.info("--dry-run : %d lignes calculées, AUCUNE écriture", len(rows))
        return len(rows)
    if engine is None:
        raise IngestionError("DATABASE_URL absente : ingestion impossible")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with engine.begin() as conn:
        for start in range(0, len(rows), UPSERT_BATCH):
            await conn.execute(build_upsert(rows[start : start + UPSERT_BATCH]))
        if after is not None:
            cleared = await conn.execute(after)
            logger.info("lignes d'un autre passage effacées : %d", cleared.rowcount)
    return len(rows)


async def refresh(args: argparse.Namespace) -> int:
    global DRY_RUN, DUMP_DIR
    DRY_RUN = bool(args.dry_run)
    DUMP_DIR = args.dump
    if DRY_RUN:
        logger.info("MODE --dry-run : aucune écriture, aucun DDL")
    today = datetime.now(timezone.utc).date()
    scope = await load_scope()
    if args.limit:
        scope = scope[: args.limit]
        logger.info("périmètre tronqué à %d émetteurs (--limit)", len(scope))
    if not scope:
        raise IngestionError("périmètre vide : `refresh_bulk_facts` a-t-il tourné ?")

    stages = parse_stages(args.stage)
    has_archive = args.archive is not None and args.archive.exists()
    if "bulk" in stages and not has_archive:
        raise IngestionError(
            "l'étape `bulk` exige --archive (companyfacts.zip). Elle ne "
            "télécharge pas les 1,41 Go elle-même : `refresh_bulk_facts` "
            "le fait déjà, et deux téléchargements du même jour seraient "
            "2,8 Go pour la même archive."
        )
    # Une résolution par PASSAGE, pas par étape : c'est pourquoi le job
    # trimestriel lance ses trois étapes dans un seul process (D29-1).
    predecessors: dict[str, int] = {}
    if has_archive:
        predecessors = await load_predecessors(args.archive, scope)
    else:
        logger.info("aucune archive : chaque ticker est lu sous le CIK de la table")
    for stage in stages:
        if stage == "market":
            await stage_market(scope, args.archive, today, predecessors)
        elif stage == "bulk":
            await stage_bulk(scope, args.archive, today, predecessors)
        elif stage == "classification":
            await stage_classification(scope, args.quarters, today, predecessors)
        elif stage == "insiders":
            await stage_insiders(scope, today, predecessors)
    return 0


def parse_stages(chosen: list[str] | None) -> tuple[str, ...]:
    """Les étapes demandées, dans l'ordre de `STAGES` ; aucune ou `all` = toutes."""
    if not chosen or "all" in chosen:
        return STAGES
    return tuple(stage for stage in STAGES if stage in chosen)


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Ingestion des colonnes de découverte du screener"
    )
    parser.add_argument(
        "--stage",
        choices=(*STAGES, "all"),
        action="append",
        default=None,
        help="répétable : plusieurs étapes partagent une seule résolution des CIK",
    )
    parser.add_argument(
        "--archive",
        type=Path,
        default=None,
        help="companyfacts.zip déjà téléchargée (obligatoire pour `bulk`)",
    )
    parser.add_argument(
        "--quarters",
        type=int,
        default=4,
        help="trimestres de Financial Statement Data Sets à unir pour le SIC",
    )
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="tout calculer et n'écrire nulle part (mesure sans toucher la base)",
    )
    parser.add_argument(
        "--dump",
        type=Path,
        default=None,
        help="répertoire où déposer les lignes calculées (JSON), pour mesurer",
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
    except Exception as exc:  # noqa: BLE001 - le script doit échouer bruyamment
        logger.exception("ÉCHEC ingestion : %s", exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
