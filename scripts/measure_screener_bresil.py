"""Mesures de la jointure `cvm_financial_metrics` au screener — LECTURE SEULE.

**Aucun `create_all`, aucun `INSERT`, aucun `UPDATE`, aucun DDL.** Le script
ouvre son propre moteur plutôt que d'appeler `app.db.init_db`, dont le
`create_all` toucherait le schéma de production.

Trois sous-commandes, parce que les trois questions n'ont ni la même source ni
le même coût :

    python -m scripts.measure_screener_bresil coverage --out couverture.txt
    python -m scripts.measure_screener_bresil overlap  --out recouvrement.txt
    python -m scripts.measure_screener_bresil latency  --out latence.txt

`coverage` compte ce que la troisième table apporte, et ce qu'elle n'apporte
pas : lignes appariées, lignes BVMF restées sans métrique, et le
**dénominateur honnête** — la Phase 0 a mesuré 670 BDR et 271 parts de fonds
parmi les lignes BVMF vivantes, qui ne peuvent structurellement rien déposer à
la CVM. Les compter au dénominateur ferait lire un échec là où il n'y en a pas.

`overlap` est le contrôle du piège n° 2 : combien de lignes portent un ratio
des DEUX côtés. Si le nombre est zéro, il doit être PROUVÉ et non supposé —
c'est lui qui dit que la règle de priorité n'arbitre rien aujourd'hui.

`latency` compare la requête d'AVANT à celle d'APRÈS, sur le même périmètre,
dans la même connexion. La version d'avant est **recopiée ici** plutôt que
reconstruite depuis le module : c'est la méthode de la PR #132, et c'est la
seule façon d'avoir un avant/après où tout le reste est constant. Un témoin
« même périmètre sans borne » ne vaudrait rien — il porte sur un périmètre plus
large, donc trie et sérialise autre chose.

**Toute sortie va dans un fichier UTF-8**, jamais dans un `print` : la console
Windows est en cp1252 et un nom d'émetteur brésilien (« PETRÓLEO BRASILEIRO »)
lèverait `UnicodeEncodeError` au milieu d'un run, c'est-à-dire entre la mesure
et sa lecture.

`DATABASE_PUBLIC_URL` est lue AVANT `DATABASE_URL` : sur Railway, `DATABASE_URL`
porte le domaine privé `*.railway.internal`, qui ne résout pas depuis un poste
de travail. Aucune des deux n'est jamais écrite dans la sortie.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import statistics
import time
from pathlib import Path
from typing import Any

from sqlalchemy import and_, func, or_, select, text
from sqlalchemy.dialects import postgresql
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.sql.elements import ColumnElement

from app.db.models import (
    CvmFinancialMetrics,
    DiscoveryMetrics,
    FinancialMetrics,
    Universe,
)
from app.models.universe import LIST_COLUMNS, SYMBOL_ORDER
from app.routes import screener as route


def async_database_url() -> str:
    """L'URL de base, ramenée au driver asyncpg. Lève si elle manque."""
    url = os.environ.get("DATABASE_PUBLIC_URL") or os.environ.get("DATABASE_URL", "")
    if not url:
        raise SystemExit(
            "Ni DATABASE_PUBLIC_URL ni DATABASE_URL : impossible de mesurer."
        )
    if url.startswith("postgres://"):
        return url.replace("postgres://", "postgresql+asyncpg://", 1)
    if url.startswith("postgresql://"):
        return url.replace("postgresql://", "postgresql+asyncpg://", 1)
    return url


# ---------------------------------------------------------------------------
# Périmètres mesurés
# ---------------------------------------------------------------------------
#
# Les quatre premiers sont ceux de la PR #132, pour que l'avant/après se lise
# sur la même échelle. Les deux derniers sont ceux que ce chantier ouvre.
SCOPES: dict[str, dict[str, Any]] = {
    "defaut_us": dict(country=None, mic=None, q=None),
    "japon": dict(country="Japan", mic="all", q=None),
    "monde": dict(country="all", mic="all", q=None),
    "recherche_bank": dict(country="all", mic="all", q="bank"),
    "bresil": dict(country="Brazil", mic="all", q=None),
    "bvmf": dict(country="all", mic="BVMF", q=None),
}

BOUND = {"min_roe": 15.0}


def categorical_of(scope: dict[str, Any]) -> list[ColumnElement[bool]]:
    """Les clauses catégorielles d'un périmètre, par le code de la route."""
    country = scope["country"]
    if scope["q"]:
        country = country if country is not None else "all"
    elif country is None:
        country = "United States"
    clauses = route.build_search_filter(scope["q"])
    clauses += route.build_filters(
        sector=None,
        industry=None,
        country=country,
        exchange=None,
        mic=scope["mic"],
        market_cap=None,
        include_delisted=False,
    )
    return clauses


# ---------------------------------------------------------------------------
# La version d'AVANT, recopiée — deux jointures, expressions SEC nues
# ---------------------------------------------------------------------------
#
# Recopiée et non importée : le module ne la porte plus. C'est ce qui rend
# l'avant/après honnête, et c'est la méthode que la PR #132 a utilisée pour son
# propre comptage.
BEFORE_ABSENT = and_(
    FinancialMetrics.symbol.is_(None), DiscoveryMetrics.symbol.is_(None)
)
BEFORE_BOUND = FinancialMetrics.roe >= BOUND["min_roe"]
BEFORE_METRIC_COLUMNS = (
    FinancialMetrics.fiscal_year,
    FinancialMetrics.fiscal_period_end,
    FinancialMetrics.roe,
    FinancialMetrics.roa,
    FinancialMetrics.net_margin,
    FinancialMetrics.operating_margin,
    FinancialMetrics.lt_debt_to_equity,
    FinancialMetrics.current_ratio,
    FinancialMetrics.revenue_cagr_3y,
    FinancialMetrics.revenue_cagr_5y,
    FinancialMetrics.net_income_cagr_3y,
)


def before_count(categorical: list[ColumnElement[bool]]) -> Any:
    return (
        select(
            func.count().filter(BEFORE_BOUND).label("total"),
            func.count().filter(BEFORE_ABSENT).label("without_metrics"),
        )
        .select_from(Universe)
        .outerjoin(FinancialMetrics, route.METRICS_JOIN)
        .outerjoin(DiscoveryMetrics, route.DISCOVERY_JOIN)
        .where(*categorical)
    )


def after_count(categorical: list[ColumnElement[bool]]) -> Any:
    bound = route.build_metric_filters(BOUND)
    return (
        select(
            func.count().filter(*bound).label("total"),
            func.count()
            .filter(route.ABSENT_FROM_ALL_METRIC_TABLES)
            .label("without_metrics"),
        )
        .select_from(Universe)
        .outerjoin(FinancialMetrics, route.METRICS_JOIN)
        .outerjoin(CvmFinancialMetrics, route.CVM_JOIN)
        .outerjoin(DiscoveryMetrics, route.DISCOVERY_JOIN)
        .where(*categorical)
    )


def before_items(categorical: list[ColumnElement[bool]]) -> Any:
    return (
        select(*LIST_COLUMNS, *BEFORE_METRIC_COLUMNS, *route.DISCOVERY_LIST_COLUMNS)
        .select_from(Universe)
        .outerjoin(FinancialMetrics, route.METRICS_JOIN)
        .outerjoin(DiscoveryMetrics, route.DISCOVERY_JOIN)
        .where(*categorical, BEFORE_BOUND)
        .order_by(SYMBOL_ORDER)
        .limit(50)
    )


def after_items(
    categorical: list[ColumnElement[bool]], bound: list[Any] | None = None
) -> Any:
    if bound is None:
        bound = route.build_metric_filters(BOUND)
    return (
        select(
            *LIST_COLUMNS, *route.METRIC_LIST_COLUMNS, *route.DISCOVERY_LIST_COLUMNS
        )
        .select_from(Universe)
        .outerjoin(FinancialMetrics, route.METRICS_JOIN)
        .outerjoin(CvmFinancialMetrics, route.CVM_JOIN)
        .outerjoin(DiscoveryMetrics, route.DISCOVERY_JOIN)
        .where(*categorical, *bound)
        .order_by(SYMBOL_ORDER)
        .limit(50)
    )


# LES DEUX FORMES DE LA BORNE, mises en concurrence sur la même requête.
#
# La forme `CASE` compare l'expression SERVIE — une seule définition pour filtrer,
# trier et servir, ce que le dépôt exige déjà de `DEBT_TO_MARKET_CAP`. La forme
# `OR` gardée est logiquement identique et rend le garde de priorité visible dans
# le SQL, au prix d'une seconde écriture de la même règle.
#
# On ne choisit pas entre les deux à l'estime : la première est non indexable, et
# la question est de savoir si ça se paie. Le résultat est dans
# `docs/phase0/screener-bresil.md` §5.
def bound_as_case() -> list[Any]:
    return [route.SORTABLE_METRICS["roe"] >= BOUND["min_roe"]]


def bound_as_or() -> list[Any]:
    no_sec_row = FinancialMetrics.symbol.is_(None)
    return [
        or_(
            FinancialMetrics.roe >= BOUND["min_roe"],
            and_(no_sec_row, CvmFinancialMetrics.roe >= BOUND["min_roe"]),
        )
    ]


# ---------------------------------------------------------------------------
# coverage
# ---------------------------------------------------------------------------
#
# LE DÉNOMINATEUR HONNÊTE. Le suffixe numérique d'un code de négociation B3 est
# une convention PUBLIÉE par la place : `3` ordinaire, `4` à `8`
# préférentielle, `11` unit ou part de fonds, `31` à `39` BDR. Un BDR est le
# certificat d'un titre étranger et son émetteur ne dépose rien au Brésil ; un
# FII ne dépose pas de DFP de société. Les compter au dénominateur ferait lire
# 23 % là où la population qui peut répondre est à 74,5 %.
FAMILY_SQL = """
select case
         when u.symbol ~ '^[A-Z0-9]+3[1-9]\\.SA$' then 'bdr'
         when u.symbol ~ '^[A-Z0-9]+11B?\\.SA$'   then 'unit_ou_fonds'
         when u.symbol ~ '^[A-Z0-9]+[3-8]\\.SA$'  then 'action'
         else 'autre'
       end as famille,
       count(*) as lignes,
       count(c.symbol) as appariees
  from universe u
  left join cvm_financial_metrics c on c.symbol = u.symbol
 where u.mic = 'BVMF' and u.delisted is false
 group by 1
 order by 2 desc
"""


async def measure_coverage(conn: Any) -> list[str]:
    out: list[str] = ["# Couverture", ""]

    scalars = {
        "universe, lignes": "select count(*) from universe",
        "universe, lignes vivantes": "select count(*) from universe where delisted is false",
        "financial_metrics, lignes": "select count(*) from financial_metrics",
        "discovery_metrics, lignes": "select count(*) from discovery_metrics",
        "cvm_financial_metrics, lignes": "select count(*) from cvm_financial_metrics",
        "cvm, emetteurs distincts (CNPJ)": "select count(distinct cnpj) from cvm_financial_metrics",
        "cvm, lignes avec revenue_cagr_5y": (
            "select count(*) from cvm_financial_metrics where revenue_cagr_5y is not null"
        ),
        "cvm appariees a universe": (
            "select count(*) from cvm_financial_metrics c "
            "join universe u on u.symbol = c.symbol"
        ),
        "cvm appariees a universe, vivantes": (
            "select count(*) from cvm_financial_metrics c "
            "join universe u on u.symbol = c.symbol where u.delisted is false"
        ),
        "cvm SANS ligne d'univers (orphelines)": (
            "select count(*) from cvm_financial_metrics c "
            "left join universe u on u.symbol = c.symbol where u.symbol is null"
        ),
        "BVMF vivantes": (
            "select count(*) from universe where mic = 'BVMF' and delisted is false"
        ),
        "BVMF vivantes avec ratios CVM": (
            "select count(*) from universe u join cvm_financial_metrics c "
            "on c.symbol = u.symbol where u.mic = 'BVMF' and u.delisted is false"
        ),
        "country=Brazil vivantes": (
            "select count(*) from universe where country = 'Brazil' and delisted is false"
        ),
        "country=Brazil vivantes avec ratios CVM": (
            "select count(*) from universe u join cvm_financial_metrics c "
            "on c.symbol = u.symbol where u.country = 'Brazil' and u.delisted is false"
        ),
    }
    for label, sql in scalars.items():
        value = (await conn.execute(text(sql))).scalar_one()
        out.append(f"{label}: {value}")

    out += ["", "## Lignes BVMF vivantes par famille de code B3", ""]
    for famille, lignes, appariees in (await conn.execute(text(FAMILY_SQL))).all():
        taux = f"{100 * appariees / lignes:.1f} %" if lignes else "—"
        out.append(f"{famille}: {lignes} lignes, {appariees} appariees ({taux})")

    out += ["", "## Le compteur `rows_without_metrics_in_scope`, avant et apres", ""]
    for name, scope in SCOPES.items():
        categorical = categorical_of(scope)
        before = (await conn.execute(before_count(categorical))).one()
        after = (await conn.execute(after_count(categorical))).one()
        out.append(
            f"{name}: total {before.total} -> {after.total} | "
            f"sans metrique {before.without_metrics} -> {after.without_metrics}"
        )

    out += ["", "## Dates d'instantane", ""]
    rows = (
        await conn.execute(
            text(
                "select max(snapshot_date), max(source_snapshot) "
                "from cvm_financial_metrics"
            )
        )
    ).one()
    out.append(f"cvm_financial_metrics: snapshot {rows[0]}, source {rows[1]}")
    rows = (
        await conn.execute(
            text("select snapshot_date, snapshot_date_source from universe limit 1")
        )
    ).one()
    out.append(f"universe: snapshot {rows[0]}, source {rows[1]}")

    out += ["", "## Bornes reellement observees, par table", ""]
    for label, columns, table in (
        ("financial_metrics", route.RATIO_COLUMNS_SEC, FinancialMetrics),
        ("cvm_financial_metrics", route.RATIO_COLUMNS_CVM, CvmFinancialMetrics),
    ):
        aggregates: list[Any] = []
        for column in columns.values():
            aggregates += [func.min(column), func.max(column), func.count(column)]
        values = (await conn.execute(select(*aggregates).select_from(table))).one()
        for index, name in enumerate(columns):
            low, high, count = values[index * 3 : index * 3 + 3]
            out.append(f"{label}.{name}: min {low}, max {high}, lignes {count}")

    return out


# ---------------------------------------------------------------------------
# overlap
# ---------------------------------------------------------------------------


async def measure_overlap(conn: Any) -> list[str]:
    out = ["# Recouvrement des sources de ratios", ""]

    pairs = {
        "financial_metrics inter cvm_financial_metrics": (
            "select count(*) from financial_metrics f "
            "join cvm_financial_metrics c on c.symbol = f.symbol"
        ),
        "discovery_metrics inter cvm_financial_metrics": (
            "select count(*) from discovery_metrics d "
            "join cvm_financial_metrics c on c.symbol = d.symbol"
        ),
        "financial_metrics inter cvm, au moins un ratio des deux cotes": (
            "select count(*) from financial_metrics f "
            "join cvm_financial_metrics c on c.symbol = f.symbol "
            "where (f.roe is not null or f.roa is not null) "
            "and (c.roe is not null or c.roa is not null)"
        ),
        "lignes d'univers servies par les DEUX (jointure de la route)": (
            "select count(*) from universe u "
            "left join financial_metrics f on f.symbol = u.symbol "
            "left join cvm_financial_metrics c on c.symbol = u.symbol "
            "where f.symbol is not null and c.symbol is not null"
        ),
    }
    for label, sql in pairs.items():
        out.append(f"{label}: {(await conn.execute(text(sql))).scalar_one()}")

    out += ["", "## Provenance servie, par perimetre", ""]
    for name in ("bresil", "bvmf", "defaut_us"):
        categorical = categorical_of(SCOPES[name])
        rows = (
            await conn.execute(
                select(route.METRICS_SOURCE.label("src"), func.count())
                .select_from(Universe)
                .outerjoin(FinancialMetrics, route.METRICS_JOIN)
                .outerjoin(CvmFinancialMetrics, route.CVM_JOIN)
                .where(*categorical)
                .group_by(route.METRICS_SOURCE)
            )
        ).all()
        out.append(f"{name}: " + ", ".join(f"{src or 'null'}={count}" for src, count in rows))

    return out


# ---------------------------------------------------------------------------
# latency
# ---------------------------------------------------------------------------

REPEATS = 7

# Plus d'appels par perimетre pour la mesure PAR LA ROUTE : elle porte cinq
# allers-retours vers Railway au lieu d'un, donc plus de bruit a moyenner.
ROUTE_REPEATS = 11


async def _time(conn: Any, statement: Any) -> float:
    """Médiane de `REPEATS` exécutions, en millisecondes.

    Médiane et non moyenne : une exécution isolée peut porter un checkpoint
    Postgres ou une latence réseau, et la moyenne la transporte dans le
    résultat. Un tour de chauffe est jeté — le premier paie le plan et le cache
    de pages.
    """
    await conn.execute(statement)
    durations: list[float] = []
    for _ in range(REPEATS):
        start = time.perf_counter()
        await conn.execute(statement)
        durations.append((time.perf_counter() - start) * 1000)
    return statistics.median(durations)


def _literal_sql(statement: Any) -> str:
    """Le SQL avec ses valeurs, prêt à être envoyé derrière un `EXPLAIN`.

    DEUX RÉÉCRITURES OBLIGATOIRES, toutes deux dues au fait qu'on sort du
    chemin paramétré. Elles ne changent pas la requête mesurée, elles la rendent
    envoyable en texte :

    - `paramstyle="named"` évite le doublement des `%` que le style `pyformat`
      impose (`'%%bank%%'` au lieu de `'%bank%'`) ;
    - `ESCAPE '\\\\'` est réécrit en `ESCAPE '\\'` : `literal_binds` double
      l'antislash comme si `standard_conforming_strings` était à `off`, alors
      que Postgres l'a à `on` depuis la 9.1 — la chaîne d'échappement fait donc
      deux caractères et le serveur refuse (« Escape string must be empty or one
      character »). Le défaut ne se voit que sur les périmètres avec `q`, et
      c'est justement le pire cas de latence.
    """
    compiled = statement.compile(
        dialect=postgresql.dialect(paramstyle="named"),
        compile_kwargs={"literal_binds": True},
    )
    return str(compiled).replace("ESCAPE '\\\\'", "ESCAPE '\\'")


async def _explain_ms(conn: Any, statement: Any) -> float | None:
    """`Execution Time` rendu par Postgres, en millisecondes.

    Un tour de chauffe est jeté : le premier `EXPLAIN ANALYZE` paie le plan et
    les pages froides, exactement comme la mesure chronométrée.
    """
    sql = _literal_sql(statement)
    await conn.execute(text(f"EXPLAIN (ANALYZE) {sql}"))  # tour de chauffe
    plan = (await conn.execute(text(f"EXPLAIN (ANALYZE) {sql}"))).scalars().all()
    for line in plan:
        if "Execution Time:" in line:
            return float(line.split("Execution Time:")[1].strip().split(" ")[0])
    return None


async def measure_latency(conn: Any) -> list[str]:
    out = [
        "# Cout de la troisieme jointure",
        "",
        f"Mediane de {REPEATS} executions, un tour de chauffe jete.",
        "",
        "## Requete de comptage (total + rows_without_metrics_in_scope)",
        "",
    ]
    for name, scope in SCOPES.items():
        categorical = categorical_of(scope)
        before = await _time(conn, before_count(categorical))
        after = await _time(conn, after_count(categorical))
        out.append(
            f"{name}: {before:.1f} ms -> {after:.1f} ms "
            f"({after - before:+.1f} ms, x{after / before:.2f})"
        )

    out += ["", "## Requete d'items (limit 50)", ""]
    for name, scope in SCOPES.items():
        categorical = categorical_of(scope)
        before = await _time(conn, before_items(categorical))
        after = await _time(conn, after_items(categorical))
        out.append(
            f"{name}: {before:.1f} ms -> {after:.1f} ms "
            f"({after - before:+.1f} ms, x{after / before:.2f})"
        )

    out += [
        "",
        "## Travail serveur seul (EXPLAIN ANALYZE), requete de comptage",
        "",
        "Le temps ci-dessus porte l'aller-retour reseau vers Railway ; celui-ci",
        "ne porte que le travail de Postgres. Les deux sont utiles, et l'un ne",
        "remplace pas l'autre.",
        "",
    ]
    for section, builders in (
        ("comptage", (before_count, after_count)),
        ("items", (before_items, after_items)),
        ("les deux additionnees", None),
    ):
        out += [f"", f"### {section}", ""]
        for name, scope in SCOPES.items():
            categorical = categorical_of(scope)
            if builders is None:
                before = (await _explain_ms(conn, before_count(categorical)) or 0) + (
                    await _explain_ms(conn, before_items(categorical)) or 0
                )
                after = (await _explain_ms(conn, after_count(categorical)) or 0) + (
                    await _explain_ms(conn, after_items(categorical)) or 0
                )
            else:
                build_before, build_after = builders
                before = await _explain_ms(conn, build_before(categorical))
                after = await _explain_ms(conn, build_after(categorical))
            if not before or after is None:
                out.append(f"{name}: plan illisible")
                continue
            out.append(
                f"{name}: {before:.2f} ms -> {after:.2f} ms "
                f"({after - before:+.2f} ms, x{after / before:.2f})"
            )

    out += [
        "",
        "### les deux formes de la borne, requete d'items",
        "",
        "CASE = comparaison de l'expression servie (une seule definition pour",
        "filtrer, trier et servir). OR = la meme regle reecrite avec son garde",
        "visible. La premiere est non indexable ; la question est si ca se paie.",
        "",
    ]
    for name, scope in SCOPES.items():
        categorical = categorical_of(scope)
        cas = await _explain_ms(conn, after_items(categorical, bound_as_case()))
        ou = await _explain_ms(conn, after_items(categorical, bound_as_or()))
        base = await _explain_ms(conn, before_items(categorical))
        if not cas or not ou or not base:
            out.append(f"{name}: plan illisible")
            continue
        out.append(
            f"{name}: avant {base:.2f} ms | CASE {cas:.2f} ms (x{cas / base:.2f}) | "
            f"OR {ou:.2f} ms (x{ou / base:.2f})"
        )

    return out


# ---------------------------------------------------------------------------
# route — l'avant/après PAR LA ROUTE, comme l'a fait la PR #132
# ---------------------------------------------------------------------------
#
# Le chiffre que l'utilisateur ressent n'est ni le travail serveur ni le temps
# d'une requête isolée : c'est la réponse HTTP complète, sérialisation comprise.
# La version d'AVANT est un handler recopié, monté sur une application jetable :
# même framework, même modèle de réponse, même base, même connexion — seul le
# code de la route change. Patcher les constantes du module ne suffirait pas,
# parce que la troisième jointure est écrite en clair dans le corps de `screen`.
#
# Ni l'une ni l'autre application ne joue le `lifespan` : `ASGITransport` ne
# l'exécute pas, donc `init_db` n'est jamais appelée et **aucun DDL ne part vers
# la production**. C'est la propriété qui rend cette mesure sûre.
ROUTE_QUERIES: dict[str, dict[str, str]] = {
    "defaut_us": {"min_roe": "15", "limit": "50"},
    "japon": {"country": "Japan", "mic": "all", "min_roe": "15", "limit": "50"},
    "monde": {"country": "all", "mic": "all", "min_roe": "15", "limit": "50"},
    "recherche_bank": {"q": "bank", "min_roe": "15", "limit": "50"},
    "bresil": {"country": "Brazil", "mic": "all", "min_roe": "15", "limit": "50"},
    "bvmf": {"country": "all", "mic": "BVMF", "min_roe": "15", "limit": "50"},
    "temoin_sans_borne": {"limit": "50"},
}


def _before_app(session_factory: Any) -> Any:
    """Application jetable portant la route d'AVANT, recopiée."""
    from fastapi import APIRouter, Depends, FastAPI
    from sqlalchemy.ext.asyncio import AsyncSession

    from app.db.database import get_db
    from app.models.universe import (
        UNIVERSE_SOURCE,
        ScreenerResponse,
        read_snapshot,
    )

    before_router = APIRouter(prefix="/api/v1/screener")

    @before_router.get("", response_model=ScreenerResponse)
    async def screen_before(  # noqa: ANN202
        q: str | None = None,
        country: str | None = None,
        mic: str | None = None,
        min_roe: float | None = None,
        limit: int = 50,
        session: AsyncSession = Depends(get_db),
    ):
        searching = bool((q or "").strip())
        if searching:
            country = country if country is not None else "all"
            mic = mic if mic is not None else "all"
        elif country is None:
            country = "United States"
        categorical = route.build_search_filter(q)
        categorical += route.build_filters(
            sector=None,
            industry=None,
            country=country,
            exchange=None,
            mic=mic,
            market_cap=None,
            include_delisted=False,
        )
        applied = ["min_roe"] if min_roe is not None else []
        if min_roe is not None:
            counts = (await session.execute(before_count(categorical))).one()
            total, without = counts.total, counts.without_metrics
            bound = [FinancialMetrics.roe >= min_roe]
        else:
            total = (
                await session.execute(
                    select(func.count())
                    .select_from(Universe)
                    .outerjoin(FinancialMetrics, route.METRICS_JOIN)
                    .outerjoin(DiscoveryMetrics, route.DISCOVERY_JOIN)
                    .where(*categorical)
                )
            ).scalar_one()
            without, bound = None, []
        rows = (
            (
                await session.execute(
                    select(
                        *LIST_COLUMNS,
                        *BEFORE_METRIC_COLUMNS,
                        *route.DISCOVERY_LIST_COLUMNS,
                    )
                    .select_from(Universe)
                    .outerjoin(FinancialMetrics, route.METRICS_JOIN)
                    .outerjoin(DiscoveryMetrics, route.DISCOVERY_JOIN)
                    .where(*categorical, *bound)
                    .order_by(SYMBOL_ORDER)
                    .limit(limit)
                )
            )
            .mappings()
            .all()
        )
        snapshot_date, snapshot_source = await read_snapshot(session)
        # La version d'avant ne lisait que DEUX dates, et en UNE requête : le
        # helper du module en rend quatre depuis, dans la même requête. On ignore
        # les deux nouvelles pour que l'avant reste l'avant.
        metrics_snapshot, metrics_source, _cvm, _cvm_src = (
            await route.read_metrics_snapshot(session)
        )
        discovery = await route.read_discovery_snapshots(session)
        return ScreenerResponse(
            items=[dict(row) for row in rows],
            total=total,
            limit=limit,
            offset=0,
            source=UNIVERSE_SOURCE,
            snapshot_date=snapshot_date,
            snapshot_date_source=snapshot_source,
            metrics_snapshot_date=metrics_snapshot,
            metrics_source_snapshot=metrics_source,
            financial_filters={
                "applied": applied,
                "universe": "sec_xbrl_filers_us",
                "rows_without_metrics_in_scope": without if applied else None,
                "note": route.FINANCIAL_FILTERS_NOTE if applied else None,
            },
            **discovery,
        )

    app = FastAPI()
    app.include_router(before_router)

    async def _override():  # noqa: ANN202
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = _override
    return app


def _after_app(session_factory: Any) -> Any:
    """Application jetable portant la route d'APRÈS, telle quelle."""
    from fastapi import FastAPI

    from app.db.database import get_db

    app = FastAPI()
    app.include_router(route.router)

    async def _override():  # noqa: ANN202
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = _override
    return app


async def measure_route(_conn: Any) -> list[str]:
    import httpx
    from sqlalchemy.ext.asyncio import async_sessionmaker

    engine = create_async_engine(async_database_url(), pool_pre_ping=True)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    apps = {"avant": _before_app(factory), "apres": _after_app(factory)}

    out = [
        "# Latence PAR LA ROUTE",
        "",
        f"Mediane de {ROUTE_REPEATS} appels HTTP complets, ENTRELACES : avant,",
        "apres, avant, apres... sur le meme peri" + "metre, plutot que tous les",
        "avants puis tous les apres. Un premier passage de chauffe est jete.",
        "",
        "L'ENTRELACEMENT N'EST PAS UNE PRECAUTION DE STYLE. Mesure en series",
        "separees le 2026-09-19, le temoin SANS borne -- dont le chemin de",
        "comptage n'a pas change -- rendait +45,8 ms, soit plus que la moitie",
        "des peri" + "metres mesures : la derive de la liaison vers Railway est du",
        "meme ordre que l'effet cherche. Une mesure qui ne peut pas distinguer",
        "son signal de son bruit n'est pas une mesure.",
        "",
    ]
    samples: dict[str, dict[str, list[float]]] = {
        label: {name: [] for name in ROUTE_QUERIES} for label in apps
    }
    try:
        clients = {}
        for label, app in apps.items():
            clients[label] = httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://mesure"
            )
        for name, params in ROUTE_QUERIES.items():
            for label, client in clients.items():
                await client.get("/api/v1/screener", params=params)
            for _ in range(ROUTE_REPEATS):
                for label, client in clients.items():
                    start = time.perf_counter()
                    response = await client.get("/api/v1/screener", params=params)
                    samples[label][name].append(
                        (time.perf_counter() - start) * 1000
                    )
                    assert response.status_code == 200, (
                        label,
                        name,
                        response.status_code,
                    )
        for client in clients.values():
            await client.aclose()
    finally:
        await engine.dispose()

    for name in ROUTE_QUERIES:
        before = statistics.median(samples["avant"][name])
        after = statistics.median(samples["apres"][name])
        # La mediane des ECARTS APPARIES, et non l'ecart des medianes : chaque
        # couple avant/apres est pris dans la meme seconde, donc il porte la
        # meme derive. C'est le seul chiffre de ce tableau qui la neutralise.
        paired = statistics.median(
            after_i - before_i
            for before_i, after_i in zip(samples["avant"][name], samples["apres"][name])
        )
        out.append(
            f"{name}: {before:.1f} ms -> {after:.1f} ms "
            f"(ecart apparie {paired:+.1f} ms)"
        )
    return out


# ---------------------------------------------------------------------------
# Entrée
# ---------------------------------------------------------------------------

COMMANDS = {
    "coverage": measure_coverage,
    "overlap": measure_overlap,
    "latency": measure_latency,
    "route": measure_route,
}


async def run(command: str, out: Path) -> None:
    engine = create_async_engine(async_database_url(), pool_pre_ping=True)
    try:
        async with engine.connect() as conn:
            lines = await COMMANDS[command](conn)
    finally:
        await engine.dispose()
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=sorted(COMMANDS))
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    asyncio.run(run(args.command, args.out))


if __name__ == "__main__":
    main()
