"""Ingestion de la capitalisation BRÉSILIENNE dans `discovery_metrics`.

    python -m scripts.refresh_b3_market_cap --dry-run --dump mesures/
    python -m scripts.refresh_b3_market_cap

Décision : `docs/b3-market-cap.md`. Mesures : `docs/phase0/b3-market-cap.md`.
Logique pure : `app/services/b3_market_cap.py`. Transport et gardes B3 :
`app/services/b3_listed.py`.

CE QUE CE SCRIPT ÉCRIT, ET CE QU'IL N'ÉCRIT PAS
-----------------------------------------------
Il écrit, pour les seules lignes d'ACTION vivantes de la place BVMF, les
colonnes de l'étape `market` de `discovery_metrics` : `price`, `price_date`,
`price_currency`, `shares_outstanding`, `shares_basis`, `market_cap`,
`market_cap_status`, les trois colonnes de change et `market_snapshot_date`.
**L'upsert ne touche que les colonnes présentes dans les lignes** — c'est la
même mécanique que `scripts/refresh_discovery_metrics.py`, et c'est ce qui
garantit qu'il n'efface ni les scores, ni la classification, ni les initiés.

Il n'écrit **aucune ligne** pour les 670 BDR, les 271 parts de fonds et les
11 droits et reçus de la place. Ce n'est pas un trou, c'est un refus de
nature : un BDR est le certificat d'un titre étranger, une unit est un panier
dont B3 ne publie pas la composition, un droit n'est pas un capital. Leur
écrire une ligne de refus ferait en prime tomber à zéro le compteur
`rows_without_metrics_in_scope` du screener sur `mic=BVMF`, qui mesure les
lignes sans AUCUNE métrique — une ligne qui ne porte qu'un refus n'est pas une
métrique.

Il n'écrit **ni dividende ni rendement** : `dividend_ttm_per_share` et
`dividend_yield` restent intouchés. La mesure amont a montré que **10 des 55
rendements brésiliens recalculés sont invraisemblables** (`AMER3` à 1 310 %,
`PMAM3` à 288,9 %) faute d'ajustement des opérations sur titre. C'est un
chantier à part, avec sa propre garde.

LE COÛT, MESURÉ
---------------
| étape | volume | durée mesurée le 2026-09-20 |
|---|---|---|
| périmètre (2 `SELECT`) | 1 454 + 512 lignes | < 1 s |
| B3 (328 `supplement` + 299 `detail`) | **627 requêtes** | ~5 min, 0 échec |
| cours yfinance (8 fils) | 421 symboles | **34,7 s** |
| change BCE | 2 requêtes | < 1 s |

Les 627 requêtes B3 sont émises derrière la pause de politesse de 0,20 s
portée par `b3_listed.call`. B3 ne sert **aucun en-tête de quota** et
Cloudflare est en frontal : le nombre d'appels est journalisé à chaque
exécution, précisément parce qu'aucune réponse ne le dira.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
import time
import warnings
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable

from sqlalchemy import inspect as sa_inspect
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.cache import Cache  # noqa: E402
from app.db.database import Base, engine  # noqa: E402
from app.db.models import CvmFinancialMetrics, DiscoveryMetrics, Universe  # noqa: E402
from app.services import b3_listed, b3_market_cap as mc  # noqa: E402
from app.services.ecb import EcbClient  # noqa: E402

logger = logging.getLogger("refresh_b3_market_cap")

# MIC de la place de São Paulo dans `universe`. Le filtre est sur le MIC et non
# sur le suffixe `.SA` : le suffixe est une convention de Yahoo, le MIC est un
# identifiant ISO 10383 porté par la ligne.
BVMF_MIC = "BVMF"

# Nombre de fils pour les cours. Mesuré le 2026-09-20 : les 421 lignes en
# **34,7 s** à 8 fils, contre ~4 min en séquentiel. Monter plus haut n'a pas
# été mesuré, et on ne pousse pas un fournisseur sur une intuition.
PRICE_WORKERS = 8
PRICE_PERIOD = "1y"

# Profondeur demandée à la BCE AVANT la clôture la plus ancienne du lot.
#
# 15 jours calendaires couvrent le plus long pont TARGET plus un week-end : il
# faut la dernière date où les DEUX séries publient, pas la dernière date de
# chacune.
#
# **La borne part de la clôture la plus ANCIENNE, pas du jour d'ingestion**, et
# c'est l'alignement par ligne qui l'a exigé : mesuré le 2026-09-20, une ligne
# du lot close au 2026-09-03 sortait en `fx_rate_unavailable` parce que la
# fenêtre commençait au 2026-09-05. Le taux existait, on ne l'avait pas
# demandé — un refus pour une raison qui n'est pas dans la donnée.
FX_WINDOW_DAYS = 15
FX_SOURCE = "ecb_reference_rate"

UPSERT_BATCH = 500

# Les trois colonnes que ce chantier ajoute à une table PEUPLÉE. `create_all`
# n'émet que du `CREATE` conditionnel : il ne les ajoutera JAMAIS, et le défaut
# ne se verrait qu'à la première écriture, en production, en colonne inconnue.
# D'où la vérification explicite ci-dessous, qui refuse d'écrire et rend le DDL
# exact — un `ALTER TABLE` sur une table peuplée est une décision du product
# owner et pas un effet de bord d'un script (`docs/no-nominal-ddl.md`).
REQUIRED_COLUMNS = (
    "market_cap_fx_rate",
    "market_cap_fx_rate_date",
    "market_cap_fx_source",
)

REQUIRED_DDL = (
    "ALTER TABLE discovery_metrics\n"
    "  ADD COLUMN market_cap_fx_rate double precision,\n"
    "  ADD COLUMN market_cap_fx_rate_date date,\n"
    "  ADD COLUMN market_cap_fx_source varchar;"
)

DRY_RUN = False
DUMP_DIR: Path | None = None


class IngestionError(RuntimeError):
    """Échec bloquant de l'ingestion."""


# ---------------------------------------------------------------------------
# Périmètre
# ---------------------------------------------------------------------------


async def load_scope() -> tuple[list[dict[str, Any]], dict[str, str]]:
    """Les lignes d'action BVMF vivantes, et le CNPJ que la CVM leur connaît.

    Deux `SELECT`, aucune écriture. Le second sert le **quatrième témoin** de
    `issuer_is_corroborated` : `cvm_financial_metrics.cnpj` vient d'un
    appariement à deux autorités déjà vérifié (`docs/cvm-bresil.md` §6), donc
    le confronter au CNPJ que B3 déclare ne coûte rien et ferme un désaccord
    futur.
    """
    if engine is None:
        raise IngestionError("DATABASE_URL absente : ingestion impossible")
    from app.db.database import AsyncSessionLocal

    async with AsyncSessionLocal() as session:  # type: ignore[misc]
        rows = (
            await session.execute(
                select(Universe.symbol).where(
                    Universe.mic == BVMF_MIC, Universe.delisted.is_(False)
                )
            )
        ).all()
        cvm = (
            await session.execute(
                select(CvmFinancialMetrics.symbol, CvmFinancialMetrics.cnpj)
            )
        ).all()

    scope: list[dict[str, Any]] = []
    for (symbol,) in rows:
        parsed = mc.parse_trading_code(symbol)
        if parsed is None:
            continue
        root, class_code = parsed
        klass = mc.share_class(class_code)
        if klass is None:
            continue
        scope.append(
            {
                "symbol": symbol,
                "trading_code": symbol.upper().removesuffix(".SA"),
                "root": root,
                "class": klass,
            }
        )
    scope.sort(key=lambda row: row["symbol"])
    cnpj = {str(s): str(c) for s, c in cvm if s and c}
    logger.info(
        "périmètre : %d lignes d'action BVMF vivantes, %d racines, "
        "%d CNPJ connus de la CVM",
        len(scope),
        len({row["root"] for row in scope}),
        len(cnpj),
    )
    return scope, cnpj


# ---------------------------------------------------------------------------
# B3 — le nombre d'actions par catégorie
# ---------------------------------------------------------------------------


def fetch_b3(roots: Iterable[str]) -> tuple[dict[str, dict[str, Any]], dict[str, int]]:
    """`{racine: {"supplement", "detail"}}`, et les compteurs de l'étape.

    Deux appels par racine, et le second n'est pas du confort : `GetDetail`
    porte les codes de négociation que l'émetteur déclare, et c'est le seul
    moyen de constater que `JBSS3` ne cote plus (« JBS N.V. » ne déclare que
    `JBSS32`, un BDR). `GetDetail` ne porte en revanche **aucun** nombre
    d'actions — c'est `GetListedSupplementCompany` qui les sert, et c'est la
    raison pour laquelle le chantier CVM ne les avait pas trouvées.

    Une racine dont la fiche ne passe pas la garde à deux témoins n'est pas
    interrogée une seconde fois : il n'y a pas de `codeCVM` à interroger.
    """
    counters = {"racines": 0, "supplement_servi": 0, "supplement_refuse": 0,
                "detail_servi": 0, "appels": 0}
    out: dict[str, dict[str, Any]] = {}
    started = time.monotonic()
    for root in roots:
        counters["racines"] += 1
        supplement = b3_listed.get_supplement(root)
        counters["appels"] += 1
        if supplement is None:
            counters["supplement_refuse"] += 1
            out[root] = {"supplement": None, "detail": None}
            continue
        counters["supplement_servi"] += 1
        detail = b3_listed.get_detail(str(supplement.get("codeCVM")))
        counters["appels"] += 1
        if detail is not None:
            counters["detail_servi"] += 1
        out[root] = {"supplement": supplement, "detail": detail}
        if counters["racines"] % 50 == 0:
            logger.info(
                "B3 : %d racines, %d appels, %.0f s",
                counters["racines"], counters["appels"], time.monotonic() - started,
            )
    logger.info(
        "B3 : %d appels en %.0f s", counters["appels"], time.monotonic() - started
    )
    return out, counters


# ---------------------------------------------------------------------------
# Cours — et la devise lue dans la MÊME réponse
# ---------------------------------------------------------------------------


def _one_quote(job: tuple[str, bool]) -> dict[str, Any]:
    """Cours, date, devise et splits d'une ligne. Ne lève jamais.

    **`auto_adjust=False`, et `Adj Close` n'est jamais lu.** Un prix de
    capitalisation est un prix COTÉ, pas un rendement total — même arbitrage
    que l'Altman Z de `/quality` et que `/portfolio/history`.

    **La devise est lue dans `history_metadata` de la MÊME réponse**, jamais
    déduite du suffixe `.SA`. C'est la règle que le dépôt a payée sur `RIO.L`,
    où le suffixe `.L` porte du GBP, du GBp et de l'USD. Mesuré ici : 322
    lignes servies, **322 en `BRL`**, 322 `instrumentType: EQUITY` — mais la
    règle ne dépend pas de ce résultat, elle dépend de la méthode.
    """
    import yfinance as yf

    symbol, want_witness = job
    record: dict[str, Any] = {"symbol": symbol}
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            ticker = yf.Ticker(symbol)
            frame = ticker.history(
                period=PRICE_PERIOD, interval="1d", auto_adjust=False, actions=True
            )
            metadata = getattr(ticker, "history_metadata", {}) or {}
    except Exception as exc:  # noqa: BLE001 — une ligne muette n'arrête rien
        logger.debug("cours %s : %s", symbol, type(exc).__name__)
        return record
    record["currency"] = metadata.get("currency")
    record["instrument_type"] = metadata.get("instrumentType")
    # Le TÉMOIN du décompte d'actions, lu sur le même `Ticker`, et **seulement
    # sur les lignes qui peuvent en avoir un**.
    #
    # `fast_info` coûte une requête de cotation de plus (0,28 s mesurées) là où
    # `.info` en coûte plusieurs. La demander sur les 421 lignes doublerait la
    # charge Yahoo du job pour un témoin qui n'existe que sur les émetteurs à
    # UNE catégorie d'actions. On ne demande donc que ce qu'on va lire :
    # `want_witness` est calculé depuis les fiches B3, qui sont déjà là quand
    # les cours partent — 195 requêtes au lieu de 421.
    #
    # **La raison est le gaspillage, pas la couverture.** Celle-ci varie d'une
    # passe à l'autre (322 lignes servies sur 421 à quatre passes sur cinq, 291
    # à la cinquième, le 2026-09-20) et la passe qui demandait le plus de
    # témoins a servi 322 : le lien n'est pas établi, et on ne l'affirme pas.
    if want_witness:
        try:
            fast = ticker.fast_info
            record["quoted_market_cap"] = float(fast["marketCap"])
            record["quoted_currency"] = str(fast["currency"])
        except Exception:  # noqa: BLE001 — un témoin muet n'est pas un refus
            pass
    if frame is None or frame.empty:
        return record
    closes = frame["Close"].dropna()
    if not closes.empty:
        record["close"] = float(closes.iloc[-1])
        record["close_date"] = closes.index[-1].date()
    if "Stock Splits" in frame.columns:
        ratios = frame["Stock Splits"]
        ratios = ratios[ratios > 0]
        record["splits"] = [(when.date(), float(v)) for when, v in ratios.items()]
    return record


def fetch_prices(
    symbols: list[str], witness_for: set[str]
) -> dict[str, dict[str, Any]]:
    """Les cours des lignes, en parallèle borné. Mesuré : 421 lignes en 34,7 s.

    `witness_for` porte les seules lignes dont l'émetteur n'a qu'une catégorie
    d'actions : ce sont les seules pour lesquelles le `marketCap` coté peut
    contredire le décompte de B3. Demander le témoin ailleurs serait une
    requête payée pour un nombre qu'on jetterait.
    """
    started = time.monotonic()
    jobs = [(symbol, symbol in witness_for) for symbol in symbols]
    with ThreadPoolExecutor(max_workers=PRICE_WORKERS) as pool:
        quotes = list(pool.map(_one_quote, jobs))
    served = sum(1 for q in quotes if q.get("close") is not None)
    logger.info(
        "cours : %d/%d lignes servies en %.0f s (%d témoins demandés)",
        served, len(symbols), time.monotonic() - started, len(witness_for),
    )
    return {q["symbol"]: q for q in quotes}


# ---------------------------------------------------------------------------
# Change — un taux, une date, et les deux jambes du même jour
# ---------------------------------------------------------------------------


async def fetch_fx(
    today: date, oldest_close: date | None = None
) -> tuple[dict[str, float], dict[str, float]]:
    """Les deux jambes du change, telles que la BCE les publie. Jamais un taux nu.

    Passe par l'euro : la BCE ne publie pas de série USD/BRL, mais publie les
    deux jambes sur le MÊME flux `EXR`, à une lettre de clé près. Le
    croisement, lui, se fait **par ligne** dans `build_rows`.

    **Les SÉRIES sont rendues, pas un taux unique, et c'est la correction du
    2026-09-20.** La première version convertissait tout l'instantané au fixing
    du jour de l'ingestion. Mesuré : dans la même passe, 246 lignes closent au
    2026-09-16 et 75 au 2026-09-18 — les premières portaient donc un taux
    postérieur de deux jours à leur propre clôture, soit **0,19 %**
    d'inexactitude. Petit devant le facteur 5,14 que la conversion corrige,
    mais **connu et gratuit à supprimer** : la série entière est déjà chargée,
    aligner coûte une lecture de dictionnaire. Une inexactitude connue qu'on
    laisse est une dette qui se raconte mal.

    Le fixing BCE et non un spot yfinance, et c'est l'arbitrage déjà tranché
    par `docs/phase0/etape0_fx.md` : un taux **figé une fois publié** rend
    l'instantané rejouable, là où « la barre yfinance du jour bouge d'une
    requête à l'autre ».

    La fenêtre part de `FX_WINDOW_DAYS` avant la clôture la plus ANCIENNE du
    lot, et non avant le jour d'ingestion. Sans quoi une ligne peu liquide,
    dont Yahoo sert une clôture de deux semaines, se verrait refuser un taux
    qui existe — un refus pour une raison qui n'est pas dans la donnée.
    """
    cache = Cache()
    client = EcbClient(cache=cache)
    floor = min(oldest_close, today) if oldest_close is not None else today
    start = floor - timedelta(days=FX_WINDOW_DAYS)
    try:
        usd = await client.get_reference_rates("USD", start, today)
        brl = await client.get_reference_rates("BRL", start, today)
    finally:
        await client.close()
    usd, brl = usd or {}, brl or {}
    common = sorted(set(usd) & set(brl))
    if not common:
        logger.warning(
            "change BCE indisponible sur [%s ; %s] : aucune capitalisation ne "
            "sera écrite, chaque ligne dira pourquoi",
            start, today,
        )
    else:
        logger.info(
            "change BCE : %d fixings communs, du %s au %s",
            len(common), common[0], common[-1],
        )
    return usd, brl


# ---------------------------------------------------------------------------
# Construction des lignes
# ---------------------------------------------------------------------------


def build_rows(
    scope: list[dict[str, Any]],
    cvm_cnpj: dict[str, str],
    b3_by_root: dict[str, dict[str, Any]],
    quotes: dict[str, dict[str, Any]],
    fx: tuple[dict[str, float], dict[str, float]],
    today: date,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Une ligne de `discovery_metrics` par ligne de cotation, et les compteurs.

    **Chaque ligne repart avec son statut**, y compris les refusées : une
    capitalisation absente et une capitalisation refusée ne se diagnostiquent
    pas pareil, et « pourquoi `USIM5` n'a-t-il pas de capitalisation ? » doit
    avoir sa réponse dans la ligne elle-même.

    **Le taux est résolu LIGNE PAR LIGNE, à la date de la clôture servie**, et
    pas une fois pour tout le lot. Deux dates de clôture cohabitent dans une
    même passe ; un taux unique aurait daté 246 lignes de deux jours de trop.
    La valeur reste auditable ligne à ligne, puisque `market_cap_fx_rate` et
    `market_cap_fx_rate_date` sont écrits à côté du montant — c'est cette
    condition-là qui rend l'alignement honnête plutôt que cosmétique.
    """
    shared = mc.preferred_classes_by_root([row["symbol"] for row in scope])
    shared_lines = {symbol for lines in shared.values() for symbol in lines}
    usd_per_eur, brl_per_eur = fx

    counters: dict[str, Any] = {
        "perimetre": len(scope),
        "racines": len({row["root"] for row in scope}),
        "racines_PN_partagees": len(shared),
        "lignes_PN_partagees": len(shared_lines),
        "fx": {
            "source": FX_SOURCE,
            "fixings_communs": len(set(usd_per_eur) & set(brl_per_eur)),
            "dates_de_taux_servies": {},
        },
        "temoin_du_decompte": {
            "corroborables": 0,
            "dans_la_bande": 0,
            "hors_bande": [],
            "sans_temoin": 0,
        },
        "statuts": {},
    }

    rows: list[dict[str, Any]] = []
    for row in scope:
        symbol = row["symbol"]
        klass = row["class"]
        served = b3_by_root.get(row["root"]) or {}
        supplement = served.get("supplement")
        confirmed = mc.issuer_is_corroborated(
            fiche=supplement,
            root=row["root"],
            detail=served.get("detail"),
            trading_code=row["trading_code"],
            cvm_cnpj=cvm_cnpj.get(symbol),
        )
        # **Le compte n'est écrit QUE s'il est celui de CETTE ligne.** Sur une
        # racine à deux classes préférentielles, `numberPreferredShares` est le
        # total des deux : l'écrire sur chacune affirmerait, dans une colonne
        # qui s'appelle `shares_outstanding`, le double-comptage que le statut
        # vient précisément de refuser. Un refus qui laisse derrière lui le
        # chiffre qu'il refuse n'est pas un refus.
        shares = (
            mc.shares_for_class(supplement, klass)
            if confirmed and symbol not in shared_lines
            else None
        )
        quote = quotes.get(symbol) or {}
        close = quote.get("close")

        # LE TÉMOIN DU DÉCOMPTE. Il n'existe que là où B3 déclare une seule
        # catégorie d'actions : le `marketCap` coté porte alors la même société
        # que notre ligne. Le quotient est pris AVANT conversion, donc le taux
        # de change ne peut pas en être la cause. Devise du témoin différente
        # de celle du cours ⇒ pas de témoin, jamais un refus.
        ratio = None
        if shares is not None and mc.has_single_share_category(supplement):
            if quote.get("quoted_currency") == quote.get("currency"):
                ratio = mc.corroboration_ratio(
                    close, shares, quote.get("quoted_market_cap")
                )
        disputed = mc.share_count_is_disputed(ratio)
        temoin = counters["temoin_du_decompte"]
        if ratio is None:
            temoin["sans_temoin"] += 1
        else:
            temoin["corroborables"] += 1
            if disputed:
                temoin["hors_bande"].append([symbol, round(ratio, 4)])
            else:
                temoin["dans_la_bande"] += 1

        # LE TAUX DE LA SÉANCE DE CETTE LIGNE, pas celui du jour d'ingestion.
        resolved = (
            mc.usd_per_brl(usd_per_eur, brl_per_eur, quote["close_date"])
            if close is not None and quote.get("close_date") is not None
            else None
        )
        rate, rate_date = resolved if resolved is not None else (None, None)

        status = mc.qualify_market_cap(
            klass=klass,
            issuer_confirmed=confirmed,
            preferred_class_is_shared=symbol in shared_lines,
            price_currency=quote.get("currency"),
            has_price=close is not None,
            has_shares=shares is not None,
            share_count_disputed=disputed,
            has_fx=rate is not None,
        )
        cap = (
            mc.market_cap_usd(close, shares, rate)
            if status == mc.MARKET_CAP_COMPUTED
            else None
        )
        if cap is None and status == mc.MARKET_CAP_COMPUTED:
            # Le produit n'a pas abouti alors que ses trois termes étaient là :
            # on ne sert pas `computed` sur un montant absent.
            status = mc.MARKET_CAP_NO_SHARES
        counters["statuts"][status] = counters["statuts"].get(status, 0) + 1
        if cap is not None and rate_date is not None:
            dates = counters["fx"]["dates_de_taux_servies"]
            key = rate_date.isoformat()
            dates[key] = dates.get(key, 0) + 1

        rows.append(
            {
                "symbol": symbol,
                "price": close,
                "price_date": quote.get("close_date"),
                # La devise est celle que la source a DÉCLARÉE, jamais « BRL »
                # posé par nous : une ligne servie dans une autre devise est
                # refusée par `qualify_market_cap`, et sa devise réelle reste
                # lisible dans la colonne.
                "price_currency": quote.get("currency"),
                "shares_outstanding": float(shares) if shares is not None else None,
                # **`shares_as_of` reste `null`, et c'est la source qui ne date
                # pas.** B3 ne porte aucune date d'arrêté du décompte :
                # `quotedPerSharSince` est la date de première cotation et le
                # `lastDate` de `GetDetail` date la FICHE. Y écrire la date de
                # lecture affirmerait un arrêté qui n'existe pas.
                "shares_as_of": None,
                "shares_basis": mc.shares_basis(klass) if shares is not None else None,
                # **Pas de facteur de splits, et ce n'est pas un oubli.** Le
                # facteur américain remet un nombre d'actions DATÉ dans la base
                # d'aujourd'hui ; ici le nombre n'a pas de date, donc il n'y a
                # pas de base de départ à convertir. Écrire `1.0` affirmerait
                # « aucun split depuis l'arrêté », ce qu'on ne peut pas savoir.
                "split_factor_since_shares": None,
                "market_cap": cap,
                "market_cap_status": status,
                "market_cap_fx_rate": rate if cap is not None else None,
                "market_cap_fx_rate_date": rate_date if cap is not None else None,
                "market_cap_fx_source": FX_SOURCE if cap is not None else None,
                "market_snapshot_date": today,
            }
        )
    counters["capitalisation_emetteur"] = issuer_counters(scope, rows, b3_by_root)
    return rows, counters


def issuer_counters(
    scope: list[dict[str, Any]],
    rows: list[dict[str, Any]],
    b3_by_root: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """D262-a : la capitalisation de l'ÉMETTEUR, comptée, PAS ENCORE écrite.

    Sa colonne n'existe pas sur la table peuplée : la mapper avant l'`ALTER`
    de production ferait tomber toute lecture de `discovery_metrics` (même
    ordre que 22-3a / 22-3b). `python -m scripts.discovery_metrics_issuer_ddl`
    rend ce DDL ; jusque-là chaque passe dit ici ce qu'elle écrirait, racine par
    racine pour celles à plusieurs classes, et D262-b l'écrit.
    """
    by_symbol = {row["symbol"]: row for row in rows}
    lines = [
        {
            "symbol": line["symbol"],
            "root": line["root"],
            "class": line["class"],
            "market_cap": by_symbol[line["symbol"]]["market_cap"],
            "price_date": by_symbol[line["symbol"]]["price_date"],
        }
        for line in scope
    ]
    fiches = {root: (served or {}).get("supplement") for root, served in b3_by_root.items()}
    caps = mc.issuer_market_caps(lines, fiches)

    by_root: dict[str, list[str]] = {}
    for line in lines:
        by_root.setdefault(line["root"], []).append(line["symbol"])
    statuts: dict[str, int] = {}
    multi: dict[str, Any] = {}
    for root, symbols in sorted(by_root.items()):
        total, status = caps[symbols[0]]
        statuts[status] = statuts.get(status, 0) + 1
        if len(symbols) > 1:
            multi[root] = {
                "statut": status,
                "emetteur_usd": total,
                "classes_usd": {s: by_symbol[s]["market_cap"] for s in sorted(symbols)},
            }
    return {"racines_par_statut": statuts, "racines_a_plusieurs_lignes": multi}


# ---------------------------------------------------------------------------
# Écriture
# ---------------------------------------------------------------------------


def build_upsert(rows: list[dict[str, Any]]) -> Any:
    """Upsert qui ne met à jour QUE les colonnes présentes dans les lignes.

    Reprise mot pour mot de la mécanique de `refresh_discovery_metrics` : sans
    cette restriction, cette ingestion remettrait à `null` les scores, la
    classification et les initiés des lignes qu'elle touche. Sur le périmètre
    brésilien ces colonnes sont vides aujourd'hui — mais une garde qui ne sert
    qu'au jour où elle servira est exactement celle qu'on n'écrit jamais après
    coup.
    """
    statement = pg_insert(DiscoveryMetrics).values(rows)
    touched = {key for row in rows for key in row}
    updatable = {
        column.name: statement.excluded[column.name]
        for column in DiscoveryMetrics.__table__.columns
        if column.name != "symbol" and column.name in touched
    }
    return statement.on_conflict_do_update(index_elements=["symbol"], set_=updatable)


async def _check_columns() -> None:
    """Refuse d'écrire tant que les trois colonnes de change n'existent pas.

    `create_all` ne les ajoutera jamais à une table qui existe déjà. Sans cette
    garde, l'ingestion échouerait à l'`INSERT`, en production, sur un message
    de driver — et le dépôt exige qu'un défaut se voie avant, pas pendant.
    """
    if engine is None:
        raise IngestionError("DATABASE_URL absente : ingestion impossible")

    def _columns(connection: Any) -> set[str]:
        inspector = sa_inspect(connection)
        if not inspector.has_table(DiscoveryMetrics.__tablename__):
            return set()
        return {c["name"] for c in inspector.get_columns(DiscoveryMetrics.__tablename__)}

    async with engine.connect() as conn:
        present = await conn.run_sync(_columns)
    if not present:
        return  # table absente : `create_all` la créera complète
    missing = [name for name in REQUIRED_COLUMNS if name not in present]
    if missing:
        raise IngestionError(
            "colonnes absentes de `discovery_metrics` : "
            + ", ".join(missing)
            + ". `create_all` n'ajoute jamais une colonne à une table qui "
            "existe (docs/no-nominal-ddl.md). Le DDL à passer À LA MAIN, une "
            "fois, est une décision du product owner :\n\n"
            + REQUIRED_DDL
        )


async def upsert(rows: list[dict[str, Any]]) -> int:
    if not rows:
        return 0
    if DUMP_DIR is not None:
        DUMP_DIR.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%H%M%S")
        target = DUMP_DIR / f"b3_rows_{stamp}.json"
        target.write_text(
            json.dumps(rows, ensure_ascii=False, default=str, indent=1),
            encoding="utf-8",
        )
        logger.info("lignes déposées dans %s", target)
    if DRY_RUN:
        logger.info("--dry-run : %d lignes calculées, AUCUNE écriture", len(rows))
        return len(rows)
    await _check_columns()
    async with engine.begin() as conn:  # type: ignore[union-attr]
        await conn.run_sync(Base.metadata.create_all)
    async with engine.begin() as conn:  # type: ignore[union-attr]
        for start in range(0, len(rows), UPSERT_BATCH):
            await conn.execute(build_upsert(rows[start : start + UPSERT_BATCH]))
    return len(rows)


async def refresh(args: argparse.Namespace) -> int:
    global DRY_RUN, DUMP_DIR
    DRY_RUN = bool(args.dry_run)
    DUMP_DIR = args.dump
    if DRY_RUN:
        logger.info("MODE --dry-run : aucune écriture, aucun DDL")
    today = datetime.now(timezone.utc).date()

    scope, cvm_cnpj = await load_scope()
    if args.limit:
        scope = scope[: args.limit]
        logger.info("périmètre tronqué à %d lignes (--limit)", len(scope))
    if not scope:
        raise IngestionError(
            "périmètre vide : `universe` ne porte aucune ligne BVMF vivante — "
            "`refresh_universe` a-t-il tourné ?"
        )

    roots = sorted({row["root"] for row in scope})
    b3_by_root, b3_counters = fetch_b3(roots)
    # Le témoin n'existe que là où B3 déclare une seule catégorie d'actions :
    # les fiches sont déjà là, donc on sait avant de partir chercher les cours.
    witness_for = {
        row["symbol"]
        for row in scope
        if mc.has_single_share_category(
            (b3_by_root.get(row["root"]) or {}).get("supplement")
        )
    }
    quotes = fetch_prices([row["symbol"] for row in scope], witness_for)
    closes = [q["close_date"] for q in quotes.values() if q.get("close_date")]
    fx = await fetch_fx(today, min(closes) if closes else None)

    rows, counters = build_rows(scope, cvm_cnpj, b3_by_root, quotes, fx, today)
    counters["b3"] = b3_counters
    written = await upsert(rows)
    logger.info("COMPTEURS b3_market_cap %s", json.dumps(counters, ensure_ascii=False))
    logger.info("%d lignes écrites", written)
    return 0


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Capitalisation des lignes d'action de la place BVMF"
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
    except Exception as exc:  # noqa: BLE001 — le script doit échouer bruyamment
        logger.exception("ÉCHEC ingestion : %s", exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
