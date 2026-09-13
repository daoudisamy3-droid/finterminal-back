"""Les trois endpoints de la watchlist, sur un VRAI Postgres.

Aucun mock de session : la contrainte d'unicité qui refuse un doublon est une
contrainte Postgres, et une doublure de session ne la porterait pas. Le test
qui la vérifierait sur un faux ne vérifierait rien.

## Ce module ÉCRIT et SUPPRIME. Il lui faut sa propre base.

`CREATE SCHEMA` puis `DROP SCHEMA ... CASCADE`, dans un schéma dédié
(`watchlist_test`). Le garde-fou qui empêche ce DDL de partir sur la production
vit dans `tests/db_guard.py`, en un seul exemplaire partagé avec
`test_universe_endpoints.py` — ses trois tests l'exercent là-bas.

Variable attendue : `TEST_DATABASE_URL`, un Postgres jetable.

    docker run --rm -d -p 5433:5432 -e POSTGRES_PASSWORD=test \\
        --name ft-test postgres:16
    export TEST_DATABASE_URL="postgresql://postgres:test@localhost:5433/postgres"
    python -m pytest tests/test_watchlist_endpoints.py

Sans elle, le module retombe sur `DATABASE_URL` et n'accepte que les hôtes
locaux ; ailleurs il se SKIPPE avec sa raison.

## L'application est montée SANS son lifespan, et c'est délibéré

`with TestClient(app)` démarre le lifespan, donc `init_db()`, donc
`create_all` **sur la base que `DATABASE_URL` désigne** — la production sur un
poste branché dessus. Le module monte donc une `FastAPI()` nue avec le seul
routeur de la watchlist, comme le fait déjà `test_halal_status`. Rien ne part
vers la prod, et le test exerce quand même les vraies routes.

Corollaire : `app.state.yfinance` n'existe pas tant qu'on ne le pose pas. C'est
exactement ce que la route doit supporter — elle lit `getattr(..., None)` — et
un des tests le vérifie.
"""

from __future__ import annotations

import asyncio
from datetime import date
from pathlib import Path
from typing import Any

import json
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.db.database import Base, get_db
from app.db.models import Universe, WatchlistItem
from app.routes.watchlist import router as watchlist_router
from app.services import watchlist as W
from tests.db_guard import make_engine

SCHEMA = "watchlist_test"
FIXTURES = Path(__file__).resolve().parent / "fixtures" / "watchlist"
SNAPSHOT = date(2026, 8, 1)


def run(coro):
    """Pas de pytest-asyncio dans ce repo : on pilote la boucle à la main."""
    return asyncio.run(coro)


def rows_of(symbol: str) -> list[dict[str, Any]]:
    name = f"closes_{symbol.replace('.', '_')}.json"
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))["rows"]


# Trois lignes d'univers réelles, recopiées de `universe` en production le
# 2026-09-13. `AIXA.DE` porte la forme que l'univers connaît ; `AIXA`, la forme
# portefeuille, n'y est PAS — et c'est le fait que le dernier test vérifie.
#
# `sector` porte la taxonomie RÉELLE de l'univers, GICS niveau 1 : « Information
# Technology », pas « Technology ». Les deux lignes concernées portaient la
# forme courte, invisible tant que le champ n'était pas servi, et un piège dès
# qu'un test viendrait s'appuyer dessus.
UNIVERSE_ROWS = [
    dict(symbol="EOG", name="EOG Resources, Inc.", sector="Energy",
         industry="Oil & Gas E&P", country="United States", market_cap="Large Cap",
         exchange="NYQ", mic="XNYS", summary=None, delisted=False),
    dict(symbol="TTAN", name="ServiceTitan Inc. Class A Common Stock",
         sector="Information Technology", industry="Software—Application",
         country="United States", market_cap="Mid Cap", exchange="NMS",
         mic="XNAS", summary=None, delisted=False),
    dict(symbol="AIXA.DE", name="AIXTRON SE", sector="Information Technology",
         industry="Semiconductor Equipment & Materials", country="Germany",
         market_cap="Small Cap", exchange="GER", mic="XETR", summary=None,
         delisted=False),
]


class _FixtureYFinance:
    """Double de TRANSPORT. Les séries rendues sont les séries réelles.

    Le réseau est remplacé, la donnée ne l'est pas : chaque symbole connu rend
    la fixture extraite par `scripts/extract_watchlist_fixtures`. Un symbole
    inconnu lève `TickerNotFoundError`, ce que la vraie source fait aussi — et
    c'est ce qui produit une ligne muette.
    """

    def __init__(self) -> None:
        self.calls: list[str] = []
        self.series = {
            s: rows_of(s) for s in ("EOG", "TTAN", "AIXA.DE", "BHAV", "BCTXL")
        }

    async def get_history(self, symbol: str, **kwargs: Any) -> list[dict[str, Any]]:
        self.calls.append(symbol)
        if symbol not in self.series:
            from app.exceptions import TickerNotFoundError

            raise TickerNotFoundError()
        return self.series[symbol]


@pytest.fixture(scope="module")
def engine():
    engine = make_engine(SCHEMA)

    async def _setup() -> None:
        async with engine.begin() as conn:
            await conn.execute(text(f'CREATE SCHEMA IF NOT EXISTS "{SCHEMA}"'))
            await conn.run_sync(
                Base.metadata.create_all,
                tables=[WatchlistItem.__table__, Universe.__table__],
            )
            await conn.execute(
                Universe.__table__.insert(),
                [
                    {**row, "snapshot_date": SNAPSHOT, "snapshot_date_source": "test"}
                    for row in UNIVERSE_ROWS
                ],
            )

    async def _teardown() -> None:
        async with engine.begin() as conn:
            await conn.execute(text(f'DROP SCHEMA IF EXISTS "{SCHEMA}" CASCADE'))
        await engine.dispose()

    run(_setup())
    try:
        yield engine
    finally:
        run(_teardown())


@pytest.fixture
def client(engine):
    """Une `FastAPI()` nue, le seul routeur watchlist, aucun lifespan.

    La table est VIDÉE avant chaque test : ces tests écrivent, et l'ordre
    d'exécution ne doit pas décider de ce qu'ils trouvent.
    """
    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    async def _truncate() -> None:
        async with engine.begin() as conn:
            await conn.execute(text(f'TRUNCATE TABLE "{SCHEMA}".watchlist'))

    run(_truncate())

    async def _override_get_db():
        async with session_factory() as session:
            yield session

    app = FastAPI()
    app.include_router(watchlist_router)
    app.dependency_overrides[get_db] = _override_get_db
    app.state.yfinance = _FixtureYFinance()
    return TestClient(app)


PATH = "/api/v1/portfolio/watchlist"


# ---------------------------------------------------------------------------
# Liste vide
# ---------------------------------------------------------------------------


def test_an_empty_watchlist_answers_200_with_an_empty_list(client):
    """200 et `items: []`, jamais 404.

    Une watchlist sans titre n'est pas une ressource absente : c'est l'état du
    premier jour, et celui de tout utilisateur qui vient de tout retirer. Même
    arbitrage que `/portfolio/history`, qui rend `points: []` et une raison.
    """
    response = client.get(PATH)

    assert response.status_code == 200
    body = response.json()
    assert body["items"] == []
    assert body["count"] == 0
    assert body["total"] == 0
    assert body["shape_version"] == W.WATCHLIST_SHAPE_VERSION


def test_an_empty_watchlist_costs_zero_network_call(client):
    """Aucun titre, aucun appel. La page vide ne doit rien coûter."""
    client.get(PATH)

    assert client.app.state.yfinance.calls == []


# ---------------------------------------------------------------------------
# Ajout
# ---------------------------------------------------------------------------


def test_adding_a_symbol_answers_201_and_persists_it(client):
    created = client.post(PATH, json={"symbol": "EOG"})

    assert created.status_code == 201
    assert created.json()["symbol"] == "EOG"
    assert created.json()["notes"] is None
    assert created.json()["added_at"] is not None

    listed = client.get(PATH).json()
    assert [item["symbol"] for item in listed["items"]] == ["EOG"]
    assert listed["count"] == listed["total"] == 1


def test_the_symbol_is_normalised_to_upper_case(client):
    """`eog` et `EOG` sont le même favori, sans quoi l'unicité ne verrait rien."""
    assert client.post(PATH, json={"symbol": "  eog  "}).status_code == 201
    assert client.post(PATH, json={"symbol": "EOG"}).status_code == 409

    listed = client.get(PATH).json()
    assert [item["symbol"] for item in listed["items"]] == ["EOG"]


def test_a_duplicate_is_refused_with_409_and_says_when(client):
    """409 et non 200 : ajouter deux fois n'est pas un second favori.

    Ce n'est pas non plus un 422 — la requête est valide, c'est l'état qui ne
    permet pas de la satisfaire. Et le message dit depuis quand le titre est
    suivi, parce qu'un refus qui ne dit pas pourquoi se relit comme une panne.
    """
    assert client.post(PATH, json={"symbol": "EOG"}).status_code == 201

    duplicate = client.post(PATH, json={"symbol": "EOG"})

    assert duplicate.status_code == 409
    assert "EOG" in duplicate.json()["detail"]
    assert "déjà suivi" in duplicate.json()["detail"]
    assert client.get(PATH).json()["total"] == 1


def test_a_blank_note_is_stored_as_null_and_not_as_an_empty_string(client):
    """`null` ≠ chaîne vide, exactement comme `null` ≠ 0.

    Une note absente et une note effacée sont le même fait ; en garder deux
    écritures ferait deux états pour une seule chose.
    """
    client.post(PATH, json={"symbol": "EOG", "notes": "   "})

    assert client.get(PATH).json()["items"][0]["notes"] is None


def test_a_note_is_kept_verbatim(client):
    client.post(PATH, json={"symbol": "EOG", "notes": "à revoir après les résultats"})

    assert client.get(PATH).json()["items"][0]["notes"] == (
        "à revoir après les résultats"
    )


def test_a_symbol_outside_the_universe_is_accepted_and_flagged(client):
    """L'univers PROPOSE, il n'IMPOSE pas — même règle que `SymbolAutocomplete`.

    `AIXA` est une position réellement détenue et n'existe PAS dans
    `universe`, qui porte `AIXA.DE`. Refuser à la saisie ferait dépendre les
    favoris de la fraîcheur d'un CSV rafraîchi à la main ; `in_universe` dit
    ensuite ce qu'il en est, sans interdire.
    """
    assert client.post(PATH, json={"symbol": "AIXA"}).status_code == 201

    item = client.get(PATH).json()["items"][0]
    assert item["symbol"] == "AIXA"
    assert item["in_universe"] is False
    assert item["company"] is None


def test_an_empty_symbol_is_refused_at_validation(client):
    assert client.post(PATH, json={"symbol": "   "}).status_code == 422
    assert client.post(PATH, json={"symbol": ""}).status_code == 422


# ---------------------------------------------------------------------------
# Retrait
# ---------------------------------------------------------------------------


def test_removing_a_symbol_answers_200_and_it_is_gone(client):
    client.post(PATH, json={"symbol": "EOG"})

    removed = client.delete(f"{PATH}/EOG")

    assert removed.status_code == 200
    assert removed.json() == {"symbol": "EOG", "removed": True}
    assert client.get(PATH).json()["items"] == []


def test_removing_an_absent_symbol_answers_404(client):
    """« retiré » et « n'y était pas » ne disent pas la même chose.

    Un 204 dans les deux cas laisserait un front incapable d'afficher la
    différence entre un retrait réussi et un retrait qui a porté à côté.
    """
    response = client.delete(f"{PATH}/ZZZZ")

    assert response.status_code == 404
    assert "ZZZZ" in response.json()["detail"]


def test_removing_is_case_insensitive_like_adding(client):
    client.post(PATH, json={"symbol": "EOG"})

    assert client.delete(f"{PATH}/eog").status_code == 200
    assert client.get(PATH).json()["items"] == []


def test_removing_one_leaves_the_others(client):
    for symbol in ("EOG", "TTAN", "AIXA.DE"):
        client.post(PATH, json={"symbol": symbol})

    client.delete(f"{PATH}/TTAN")

    assert {i["symbol"] for i in client.get(PATH).json()["items"]} == {
        "EOG",
        "AIXA.DE",
    }


# ---------------------------------------------------------------------------
# Les six colonnes, servies par la route
# ---------------------------------------------------------------------------


def test_a_full_history_line_carries_its_six_columns(client):
    """EOG : les six colonnes, avec les valeurs mesurées sur la fixture réelle."""
    client.post(PATH, json={"symbol": "EOG"})

    item = client.get(PATH).json()["items"][0]

    assert item["company"] == "EOG Resources, Inc."
    assert item["mic"] == "XNYS"
    assert item["in_universe"] is True
    assert item["source"] == "yfinance"
    assert item["unavailable_reason"] is None

    assert item["last_close"] == pytest.approx(147.36000061035156)
    assert item["last_close_date"] == "2026-09-11"
    assert item["change_1d_pct"] == pytest.approx(-0.06781913668950104)
    assert item["change_1mo_pct"] == pytest.approx(2.948163503351465)
    assert item["change_1y_pct"] == pytest.approx(24.712251221439168)
    assert item["high_52w"] == pytest.approx(153.0500030517578)
    assert item["low_52w"] == pytest.approx(101.77999877929688)
    assert item["position_in_52w_pct"] == pytest.approx(88.90188810757996)
    assert item["coverage"]["sessions"] == 251
    assert item["coverage"]["covers_one_year"] is True


def test_a_short_history_line_does_not_fail_the_row_nor_the_page(client):
    """BHAV, 103 séances, à côté d'EOG : les deux lignes sortent.

    C'est l'exigence du chantier — un titre dont l'historique est trop court
    sert ses colonnes disponibles et `null` sur les autres, sans faire échouer
    ni la ligne ni la page.
    """
    client.post(PATH, json={"symbol": "EOG"})
    client.post(PATH, json={"symbol": "BHAV"})

    items = {i["symbol"]: i for i in client.get(PATH).json()["items"]}

    assert set(items) == {"EOG", "BHAV"}

    short = items["BHAV"]
    assert short["last_close"] == pytest.approx(10.029999732971191)
    assert short["change_1d_pct"] == pytest.approx(0.09979316118465761)
    assert short["change_1mo_pct"] == pytest.approx(0.29999732971191406)
    assert short["change_1y_pct"] is None
    assert short["high_52w"] is None
    assert short["position_in_52w_pct"] is None
    assert short["coverage"]["span_days"] == 148
    assert short["coverage"]["covers_one_year"] is False
    # La ligne n'est PAS en erreur : elle a une série, simplement plus courte.
    assert short["unavailable_reason"] is None
    assert short["source"] == "yfinance"

    # Et la ligne complète est intacte à côté.
    assert items["EOG"]["change_1y_pct"] == pytest.approx(24.712251221439168)


def test_a_zero_column_survives_the_round_trip_as_zero(client):
    """TTAN au plus bas de sa bande : `position_in_52w_pct` sort à 0.0, pas à null.

    Le test existe au niveau de la route et pas seulement du service parce que
    la sérialisation est un endroit où un `0.0` se perd — un `or None`, un
    `?? null`, un modèle Pydantic trop zélé.
    """
    client.post(PATH, json={"symbol": "TTAN"})

    item = client.get(PATH).json()["items"][0]

    assert item["position_in_52w_pct"] == 0.0
    assert item["position_in_52w_pct"] is not None
    assert item["low_52w"] == item["last_close"]


def test_a_silent_source_keeps_its_row_with_a_named_reason(client):
    """Un favori dont la source est muette reste affiché.

    Le faire disparaître le rendrait indiscernable d'un favori perdu. Mesuré :
    12 symboles sur 60 tirés de l'univers ne rendent aucune séance.
    """
    client.post(PATH, json={"symbol": "EOG"})
    client.post(PATH, json={"symbol": "SBBP"})

    items = {i["symbol"]: i for i in client.get(PATH).json()["items"]}

    assert set(items) == {"EOG", "SBBP"}
    silent = items["SBBP"]
    assert silent["source"] == "none"
    assert silent["unavailable_reason"] == W.REASON_NO_PRICE_SERIES
    assert silent["last_close"] is None
    assert silent["coverage"]["sessions"] == 0
    # La forme ne change pas : les douze champs sont là, tous à `null`.
    assert set(W.empty_metrics()) <= set(silent)


def test_one_network_call_per_symbol_and_not_one_more(client):
    """Le chiffrage de la Phase 0 tient parce que c'est UN appel par titre."""
    for symbol in ("EOG", "TTAN", "AIXA.DE"):
        client.post(PATH, json={"symbol": symbol})
    client.app.state.yfinance.calls.clear()

    client.get(PATH)

    assert sorted(client.app.state.yfinance.calls) == ["AIXA.DE", "EOG", "TTAN"]


def test_the_page_survives_a_missing_yfinance_service(client):
    """Sans service de cotation, la liste sort quand même, muette et le disant.

    C'est l'état d'une app démarrée sans lifespan, et la dégradation gracieuse
    que le dépôt applique partout : l'absence d'une source ne fait pas tomber
    un endpoint qui a autre chose à servir.
    """
    client.post(PATH, json={"symbol": "EOG"})
    del client.app.state.yfinance

    body = client.get(PATH).json()

    assert body["count"] == 1
    item = body["items"][0]
    assert item["symbol"] == "EOG"
    assert item["company"] == "EOG Resources, Inc."
    assert item["source"] == "none"
    assert item["unavailable_reason"] == W.REASON_NO_PRICE_SERIES


# ---------------------------------------------------------------------------
# Ce que la watchlist ne fait PAS
# ---------------------------------------------------------------------------


def test_no_halal_column_is_served(client):
    """Le CHAMP existe en base, la COLONNE n'est pas servie.

    `halal_status` contient 0 ligne en production et sa clé est la forme
    PORTEFEUILLE du symbole, que l'univers ne porte pas. Une colonne qui dirait
    « jamais vérifié » sur 100 % des lignes serait du bruit, et le bruit finit
    par être lu comme un verdict.
    """
    client.post(PATH, json={"symbol": "EOG"})

    item = client.get(PATH).json()["items"][0]

    assert not [key for key in item if "halal" in key.lower()]
    # Le champ est bien dans le schéma, lui — ajouté après coup il ne serait
    # jamais émis par `create_all`.
    assert "halal_symbol" in WatchlistItem.__table__.columns


def test_the_table_is_never_recreated_at_boot(client):
    """`watchlist` ne doit PAS entrer dans `_RECREATED_WHEN_EMPTY`.

    Une watchlist vide est un état normal — celui du premier jour. L'y mettre
    ferait perdre les favoris au premier boot qui suivrait un retrait du
    dernier titre.
    """
    from app.db.database import _RECREATED_WHEN_EMPTY

    assert "watchlist" not in _RECREATED_WHEN_EMPTY


def test_the_watchlist_never_touches_transactions():
    """Aucune référence à `transactions` dans le module de route ni de service.

    Contrainte de chantier, et elle a une raison mesurée : `AIXA` n'existe pas
    dans `universe` et `AIXA.DE` n'existe pas dans `transactions`. Les deux
    espaces de tickers ne se rencontrent pas, et un lien entre les deux serait
    faux sur une des neuf lignes du portefeuille, en silence.
    """
    import ast

    import app.routes.watchlist as route_module

    for module in (route_module, W):
        source = Path(module.__file__).read_text(encoding="utf-8")
        tree = ast.parse(source)

        # 1. Aucun nom importé ne vient du modèle `Transaction`.
        imported = {
            alias.asname or alias.name
            for node in ast.walk(tree)
            if isinstance(node, (ast.Import, ast.ImportFrom))
            for alias in node.names
        }
        assert "Transaction" not in imported
        assert "Transaction" not in dir(module)

        # 2. Le mot `transactions` n'apparaît que dans des commentaires et des
        #    docstrings — ceux qui EXPLIQUENT pourquoi le lien n'existe pas.
        #    Aucune chaîne littérale de code, donc aucun SQL, ne le porte.
        #    Les docstrings sont repérées par IDENTITÉ de nœud — première
        #    instruction d'un corps — et non en comparant leur texte :
        #    `ast.get_docstring` rend la version nettoyée, qui n'est plus égale
        #    au littéral brut, et la comparaison de texte laisserait tout passer.
        docstring_nodes = {
            id(node.body[0].value)
            for node in ast.walk(tree)
            if isinstance(
                node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
            )
            and node.body
            and isinstance(node.body[0], ast.Expr)
            and isinstance(node.body[0].value, ast.Constant)
            and isinstance(node.body[0].value.value, str)
        }
        for node in ast.walk(tree):
            if not (isinstance(node, ast.Constant) and isinstance(node.value, str)):
                continue
            if id(node) in docstring_nodes:
                continue
            assert "transaction" not in node.value.lower(), node.value
