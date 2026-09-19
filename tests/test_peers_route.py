"""La route `/peers` — son SQL et son enveloppe, sans Postgres.

Même méthode que `test_screener_discovery.py` : on lit le SQL réellement émis,
et on exerce la route avec une doublure de session qui rend des lignes mesurées.
Les tests qui exigent un vrai Postgres vivent dans `test_universe_endpoints.py`
et se skippent sans `TEST_DATABASE_URL` — ceux-ci tournent toujours, et c'est ce
qui les rend utiles : le correctif de sélection ne doit pas dépendre d'une base
de test pour être vérifié.
"""

from __future__ import annotations

from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.dialects import postgresql

from app.db.database import get_db
from app.main import app
from app.services import peer_selection as sel

SNAPSHOT = date(2026, 9, 6)

# Le pool d'AAPL tel que la base le rend, dans l'ordre historique (catégorie
# textuelle identique d'abord, puis symbole) — capitalisations réelles du
# 2026-09-19. AAPL n'a AUCUN candidat dans un ordre de grandeur : c'est le cas
# qui produisait `ATER` en quatrième pair.
AAPL_ROWS = [
    {"symbol": "APH", "name": "Amphenol Corporation Class A", "market_cap": "Large Cap",
     "market_cap_usd": 191_240_000_000.0, "market_cap_status": "computed"},
    {"symbol": "ATER", "name": "Aterian, Inc.", "market_cap": "Nano Cap",
     "market_cap_usd": 12_600_000.0, "market_cap_status": "computed"},
    {"symbol": "BELFA", "name": "Bel Fuse Inc.", "market_cap": "Mid Cap",
     "market_cap_usd": None, "market_cap_status": "share_count_unavailable"},
    {"symbol": "SNDK", "name": "Sandisk Corporation", "market_cap": "Large Cap",
     "market_cap_usd": 262_360_000_000.0, "market_cap_status": "computed"},
]

# Le pool d'EOG, où la bande MORD sans vider la liste : les midstream et grandes
# E&P entrent, les micro-capitalisations sortent.
EOG_ROWS = [
    {"symbol": "AM", "name": "Antero Midstream Corporation", "market_cap": "Large Cap",
     "market_cap_usd": 10_060_000_000.0, "market_cap_status": "computed"},
    {"symbol": "ATER2", "name": "Nano Energy Inc.", "market_cap": "Nano Cap",
     "market_cap_usd": 600_000.0, "market_cap_status": "computed"},
    {"symbol": "COP", "name": "ConocoPhillips", "market_cap": "Large Cap",
     "market_cap_usd": 158_370_000_000.0, "market_cap_status": "computed"},
    {"symbol": "KMI", "name": "Kinder Morgan Inc Class P", "market_cap": "Large Cap",
     "market_cap_usd": 70_900_000_000.0, "market_cap_status": "computed"},
    {"symbol": "ET", "name": "Energy Transfer LP", "market_cap": "Large Cap",
     "market_cap_usd": None, "market_cap_status": "share_basis_unverified"},
]


class _Target:
    """La ligne d'univers de la cible, réduite à ce que la route lit."""

    def __init__(self, symbol: str, cap_category: str | None = "Mega Cap") -> None:
        self.symbol = symbol
        self.name = f"{symbol} Inc."
        self.industry = "Electronic Equipment, Instruments & Components"
        self.country = "United States"
        self.mic = "XNAS"
        self.market_cap = cap_category


class _Result:
    def __init__(self, rows: list[dict] | None = None, scalar=None, first=None) -> None:
        self._rows, self._scalar, self._first = rows or [], scalar, first

    def scalar_one_or_none(self):
        return self._scalar

    def first(self):
        return self._first

    def mappings(self):
        return self

    def all(self):
        return self._rows


class FakeSession:
    """Session qui répond à chacune des quatre requêtes de la route.

    Le dispatch se fait sur le SQL COMPILÉ, pas sur un compteur d'appels : un
    compteur casserait au premier ajout de requête sans dire pourquoi, et il
    n'exercerait pas ce qu'on veut vérifier — la forme du SQL émis.
    """

    def __init__(self, target, pool_rows: list[dict], subject: tuple | None) -> None:
        self.target, self.pool_rows, self.subject = target, pool_rows, subject
        self.statements: list[str] = []

    async def execute(self, statement):  # noqa: ANN001, ANN201
        sql = str(statement.compile(dialect=postgresql.dialect()))
        self.statements.append(sql)
        if "row_number" in sql:
            rows = [dict(r, sector="Information Technology",
                         industry=self.target.industry,
                         country="United States", exchange="NMS", mic="XNAS")
                    for r in self.pool_rows]
            return _Result(rows=rows)
        if sql.startswith("SELECT discovery_metrics.market_cap"):
            return _Result(first=self.subject)
        if "universe.symbol = " in sql:
            return _Result(scalar=self.target)
        # Ce qui reste est la lecture du snapshot : pas de `WHERE`, un `LIMIT 1`.
        assert "LIMIT" in sql and "snapshot_date_source" in sql
        return _Result(first=(SNAPSHOT, "github_commit"))


def peers(target, pool_rows, subject) -> tuple[dict, FakeSession]:
    """Appelle `/peers` sur une doublure et rend le payload ET le SQL émis."""
    session = FakeSession(target, pool_rows, subject)

    async def _fake_db():
        yield session

    app.dependency_overrides[get_db] = _fake_db
    try:
        with TestClient(app) as client:
            response = client.get(f"/api/v1/ticker/{target.symbol}/peers")
    finally:
        app.dependency_overrides.pop(get_db, None)
    assert response.status_code == 200
    return response.json(), session


# ---------------------------------------------------------------------------
# Le SQL : la jointure du MONTANT, et la disparition du `LIMIT 10`
# ---------------------------------------------------------------------------


def test_the_pool_query_joins_the_amount_in_LEFT_and_never_in_INNER():
    """Un candidat sans ligne de découverte doit RESTER dans le pool.

    En INNER JOIN il disparaîtrait, et `candidates_without_market_cap`
    compterait zéro écarté alors que 34,4 % des candidats n'ont pas de montant :
    le payload affirmerait une couverture qu'il n'a pas.
    """
    _, session = peers(_Target("AAPL"), AAPL_ROWS, (4_905_541_794_660.6, "computed"))
    pool_sql = next(s for s in session.statements if "row_number" in s)
    assert "LEFT OUTER JOIN discovery_metrics" in pool_sql
    assert "JOIN discovery_metrics" in pool_sql and "INNER JOIN" not in pool_sql
    assert "discovery_metrics.market_cap" in pool_sql


def test_the_pool_query_has_no_row_limit_because_the_ten_nearest_are_not_the_ten_first():
    """`LIMIT 10` en SQL servirait les dix premiers de l'alphabet.

    C'est littéralement le défaut : le classement par taille ne peut pas se
    faire sur un échantillon déjà tronqué par un autre ordre. Coût mesuré en
    production sur le plus gros pool du dépôt (1 006 candidats) : 30,9 ms →
    85,8 ms.
    """
    _, session = peers(_Target("AAPL"), AAPL_ROWS, (4_905_541_794_660.6, "computed"))
    pool_sql = next(s for s in session.statements if "row_number" in s)
    assert "LIMIT" not in pool_sql
    # L'ordre demandé reste l'ordre HISTORIQUE : c'est lui que sert le repli.
    assert 'COLLATE "C"' in pool_sql


# ---------------------------------------------------------------------------
# L'enveloppe : `data` reste une LISTE, `selection` est additif
# ---------------------------------------------------------------------------


def test_data_stays_a_list_and_the_metadata_lives_beside_it():
    """Changer `data` en objet aurait cassé le front pour ranger deux nombres."""
    payload, _ = peers(_Target("EOG", "Large Cap"), EOG_ROWS, (75_652_840_813.4, "computed"))
    assert isinstance(payload["data"], list)
    assert payload["family"] == "peers"
    assert payload["snapshot_date"] == SNAPSHOT.isoformat()
    assert isinstance(payload["selection"], dict)


def test_the_served_peers_are_the_nearest_in_size_and_carry_their_ratio():
    """EOG : les grandes lignes entrent, la nano-capitalisation sort."""
    payload, _ = peers(_Target("EOG", "Large Cap"), EOG_ROWS, (75_652_840_813.4, "computed"))
    served = [row["symbol"] for row in payload["data"]]
    assert served == ["KMI", "COP", "AM"]
    assert "ATER2" not in served  # 8e-06 fois la cible
    assert "ET" not in served  # montant inconnu, compté et non servi
    first = payload["data"][0]
    assert first["market_cap_usd"] == 70_900_000_000.0
    assert round(first["market_cap_ratio"], 4) == 0.9372
    assert first["market_cap_status"] == "computed"


def test_the_selection_block_reports_the_counts_before_and_after_filtering():
    payload, _ = peers(_Target("EOG", "Large Cap"), EOG_ROWS, (75_652_840_813.4, "computed"))
    s = payload["selection"]
    assert s["criterion"] == sel.CRITERION_SIZE_BAND
    assert s["band_factor"] == 10.0
    assert s["candidates"] == 5
    assert s["candidates_with_market_cap"] == 4
    assert s["candidates_without_market_cap"] == 1
    assert s["candidates_within_band"] == 3
    assert s["served"] == 3
    assert s["nearest_candidate_symbol"] == "KMI"
    assert s["reason"] is None
    assert s["subject_market_cap_usd"] == 75_652_840_813.4


def test_a_mega_cap_without_any_comparable_gets_an_empty_list_that_explains_itself():
    """AAPL : zéro candidat dans la bande, et le payload le dit en trois champs."""
    payload, _ = peers(_Target("AAPL"), AAPL_ROWS, (4_905_541_794_660.6, "computed"))
    assert payload["data"] == []
    s = payload["selection"]
    assert s["candidates_within_band"] == 0
    assert s["served"] == 0
    assert s["reason"] == sel.REASON_NO_CANDIDATE_IN_BAND
    assert s["nearest_candidate_symbol"] == "SNDK"
    assert round(s["nearest_candidate_ratio"], 4) == 0.0535


def test_an_unknown_subject_cap_serves_the_historical_order_and_names_it():
    """Le cas RIO : aucun montant pour la cible (`share_basis_unverified`).

    La liste est celle d'avant — et c'est la différence qui compte : avant, rien
    ne distinguait cet ordre d'un choix. Maintenant `criterion` le nomme.
    """
    payload, _ = peers(_Target("RIO", "Large Cap"), AAPL_ROWS, (None, "share_basis_unverified"))
    assert [row["symbol"] for row in payload["data"]] == ["APH", "ATER", "BELFA", "SNDK"]
    s = payload["selection"]
    assert s["criterion"] == sel.CRITERION_ALPHABETICAL
    assert s["reason"] == sel.REASON_SUBJECT_CAP_UNKNOWN
    assert s["subject_market_cap_status"] == "share_basis_unverified"
    assert s["candidates_within_band"] is None
    assert all(row["market_cap_ratio"] is None for row in payload["data"])


def test_a_symbol_without_a_discovery_row_is_the_same_case_as_an_unknown_amount():
    """Aucune ligne dans `discovery_metrics` : repli nommé, pas un plantage.

    C'est l'état d'un univers dont l'étape `market` n'a jamais tourné — 3 555
    des 6 989 lignes de `discovery_metrics` n'ont pas de montant, et 105 682
    lignes d'univers n'ont aucune ligne du tout.
    """
    payload, _ = peers(_Target("AAPL"), AAPL_ROWS, None)
    s = payload["selection"]
    assert s["criterion"] == sel.CRITERION_ALPHABETICAL
    assert s["subject_market_cap_status"] is None
    assert len(payload["data"]) == 4


def test_the_notice_travels_with_the_payload():
    """Un lecteur de l'API n'a pas à ouvrir le dépôt pour savoir ce qu'il lit."""
    payload, _ = peers(_Target("EOG", "Large Cap"), EOG_ROWS, (75_652_840_813.4, "computed"))
    assert payload["selection"]["notice"] == sel.SELECTION_NOTICE


@pytest.mark.parametrize("symbol", ["eog", "EOG"])
def test_the_case_of_the_symbol_changes_nothing(symbol: str):
    payload, _ = peers(_Target(symbol, "Large Cap"), EOG_ROWS, (75_652_840_813.4, "computed"))
    assert payload["symbol"] == "EOG"
    assert [row["symbol"] for row in payload["data"]] == ["KMI", "COP", "AM"]
