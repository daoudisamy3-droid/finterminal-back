"""Le screener sur la TROISIÈME source de ratios — la CVM brésilienne.

Un module à part, sur son PROPRE schéma Postgres (`bresil_test`), et non trois
lignes ajoutées à `test_universe_endpoints.py`. La raison est mesurable : cette
fixture-là épingle des totaux (33 lignes au défaut US, 11 et 7 sur le comptage de
couverture) qu'une ligne brésilienne de plus déplacerait tous à la fois. Un
chantier qui doit réécrire quinze nombres pour en vérifier deux finit par les
réécrire sans les mesurer.

Ce que ce module verrouille, et qui ne peut PAS se vérifier en compilant du SQL :

1. `country=Brazil` plus une borne financière cesse de rendre zéro ;
2. **une ligne sert les ratios d'UNE source**, jamais un mélange — `DUAL3.SA`
   existe dans les DEUX tables et doit servir la SEC, y compris quand la valeur
   SEC est `null` et que la valeur brésilienne, elle, franchirait le seuil ;
3. `rows_without_metrics_in_scope` reste JUSTE après l'arrivée de la troisième
   table ;
4. le chemin américain ne bouge pas d'une ligne.

Le garde-fou de base est celui de `tests/db_guard.py`, partagé : sans
`TEST_DATABASE_URL` sur un hôte local, le module se skippe plutôt que d'émettre
`CREATE SCHEMA` puis `DROP SCHEMA ... CASCADE` sur la production.
"""

from __future__ import annotations

import asyncio
from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.db.database import Base, get_db
from app.db.models import (
    CvmFinancialMetrics,
    DiscoveryMetrics,
    FinancialMetrics,
    Universe,
)
from app.models.universe import PROVENANCE_FINANCEDATABASE, SNAPSHOT_SOURCE_RUN
from tests.db_guard import make_engine as _make_engine

SCHEMA = "bresil_test"
SNAPSHOT = date(2026, 9, 13)
CVM_SNAPSHOT = date(2026, 9, 19)
CVM_SOURCE = date(2026, 9, 3)


def run(coro):
    """Pas de pytest-asyncio dans ce repo : on pilote la boucle à la main."""
    return asyncio.run(coro)


def make_engine():
    """Moteur de test sur le schéma de CE module."""
    return _make_engine(SCHEMA)


# --- La fixture, et ce que chaque ligne protège -----------------------------
#
# Huit lignes, et aucune n'est décorative. Chacune porte un cas nommé, comme les
# fixtures XBRL du dépôt portent RIO pour l'IFRS en dollars et DEO pour un
# changement de devise.
UNIVERSE_ROWS = [
    # Le témoin AMÉRICAIN. Il doit sortir exactement comme avant la troisième
    # jointure — sans lui, on ne saurait pas si un total brésilien juste a été
    # payé par un total américain faux.
    dict(symbol="EOG", name="EOG Resources, Inc.", country="United States",
         mic="XNYS", exchange="NYQ", sector="Energy"),
    # Vale à NEW YORK : siège brésilien, cotation américaine, ratios SEC. C'est
    # la ligne qui explique pourquoi `country=Brazil&min_roe=15` rendait déjà
    # quelque chose avant ce chantier (10 lignes en production).
    dict(symbol="VALE", name="Vale S.A.", country="Brazil", mic="XNYS",
         exchange="NYQ", sector="Basic Materials"),
    # Vale à SÃO PAULO : le MÊME émetteur, l'autre cotation, ratios CVM. Deux
    # titres, deux lignes, et le screener filtre des titres.
    dict(symbol="VALE3.SA", name="Vale S.A.", country="Brazil", mic="BVMF",
         exchange="SAO", sector="Basic Materials"),
    dict(symbol="PETR4.SA", name="Petroleo Brasileiro S.A. - Petrobras",
         country="Brazil", mic="BVMF", exchange="SAO", sector="Energy"),
    # La BANQUE. Bilan non classé : `current_ratio` à `null` et `revenues` à
    # `null` — le produit d'intermédiation financière n'est pas un chiffre
    # d'affaires. Un mapping par code seul lui aurait donné les deux, tous deux
    # faux (`docs/cvm-bresil.md` §3).
    dict(symbol="ITUB4.SA", name="Itau Unibanco Holding S.A.", country="Brazil",
         mic="BVMF", exchange="SAO", sector="Financial Services"),
    # Cotée à B3 et SANS ratio : l'appariement ne couvre que 74 % des lignes
    # d'action. Elle doit rester dans la liste avec des `null`, et compter dans
    # `rows_without_metrics_in_scope`.
    dict(symbol="MGLU3.SA", name="Magazine Luiza S.A.", country="Brazil",
         mic="BVMF", exchange="SAO", sector="Consumer Cyclical"),
    # Un BDR — certificat d'un titre étranger, dont l'émetteur ne dépose RIEN au
    # Brésil. 670 des lignes BVMF vivantes sont dans ce cas : elles ne peuvent
    # structurellement pas être appariées, et les compter au dénominateur ferait
    # lire 23 % là où la population qui peut répondre est à 74 %.
    dict(symbol="AAPL34.SA", name="Apple Inc BDR", country="Brazil", mic="BVMF",
         exchange="SAO", sector="Technology"),
    # LA LIGNE LA PLUS IMPORTANTE DU MODULE, et elle n'existe pas en production :
    # présente dans les DEUX tables de ratios. Le recouvrement mesuré le
    # 2026-09-19 est de ZÉRO ligne, donc la règle de priorité n'arbitre rien
    # aujourd'hui ; elle est écrite pour le jour où une société brésilienne
    # déposera aussi un 20-F, et c'est CETTE ligne qui la teste.
    dict(symbol="DUAL3.SA", name="Dual Filer S.A.", country="Brazil",
         mic="BVMF", exchange="SAO", sector="Industrials"),
    # Radiée ET appariée : le filtre de radiation doit continuer de mordre avant
    # la métrique.
    dict(symbol="OLDX3.SA", name="Old Company S.A.", country="Brazil",
         mic="BVMF", exchange="SAO", sector="Industrials", delisted=True),
]

# Ratios SEC. `DUAL3.SA` a un `current_ratio` NUL côté SEC et un `current_ratio`
# de 3,0 côté CVM : c'est le couple qui distingue « priorité de ligne » de
# « coalesce par colonne ». Sous un coalesce, la ligne passerait
# `min_current_ratio=2` ; sous la priorité de ligne, elle est écartée, parce que
# c'est bien `null` qu'elle SERT.
SEC_ROWS = [
    dict(symbol="EOG", cik=821189, roe=18.4, roa=11.2, current_ratio=1.8),
    dict(symbol="VALE", cik=917851, roe=18.0, roa=9.0, current_ratio=1.2),
    dict(symbol="DUAL3.SA", cik=999001, roe=5.0, roa=2.0, current_ratio=None),
]

CVM_ROWS = [
    dict(symbol="PETR4.SA", cnpj="33000167000101", cvm_code=9512, roe=20.0,
         roa=6.0, current_ratio=0.9, revenue_cagr_5y=8.0, revenues=5.1e11),
    dict(symbol="VALE3.SA", cnpj="33592510000154", cvm_code=4170, roe=12.0,
         roa=7.0, current_ratio=1.1, revenue_cagr_5y=5.0, revenues=2.0e11),
    # La banque : sept concepts sur vingt et un, pas de ratio de liquidité, pas
    # de chiffre d'affaires, mais un ROE calculé et plausible.
    dict(symbol="ITUB4.SA", cnpj="60872504000123", cvm_code=19348, roe=21.3,
         roa=1.4, current_ratio=None, revenue_cagr_5y=None, revenues=None),
    dict(symbol="DUAL3.SA", cnpj="11111111000199", cvm_code=12345, roe=99.0,
         roa=50.0, current_ratio=3.0, revenue_cagr_5y=40.0, revenues=1.0e9),
    dict(symbol="OLDX3.SA", cnpj="22222222000188", cvm_code=54321, roe=30.0,
         roa=15.0, current_ratio=2.0, revenue_cagr_5y=None, revenues=5.0e8),
]

# `discovery_metrics` ne porte QUE des lignes américaines, et c'est le fait, pas
# une simplification : elle est bâtie sur les companyfacts et sur un cours
# yfinance, et aucune capitalisation brésilienne n'est calculée.
DISCOVERY_ROWS = [
    dict(symbol="EOG", market_cap=75.65e9, market_cap_status="computed",
         piotroski=7.0),
    dict(symbol="VALE", market_cap=48.0e9, market_cap_status="computed",
         piotroski=6.0),
]


def universe_fixture_rows() -> list[dict]:
    """Les lignes d'univers de la fixture, TOUTES colonnes posées.

    **`base` met chaque colonne à `None` explicitement, et c'est ce qui rend
    `provenance` obligatoire ici.** Un défaut Python ne s'applique qu'à une clé
    ABSENTE du dict : mesuré, une ligne sans la clé ressort à
    `'financedatabase'`, une ligne avec la clé à `None` est refusée par la
    contrainte `NOT NULL`. Le `base` à `None` défait donc le défaut par
    construction, quel que soit le modèle — c'est pour cela que la correction
    est ici et pas sur la colonne.

    Ces lignes sont des lignes d'amont : elles portent la provenance d'amont.
    `tests/test_b3_universe.py` épingle les deux comportements pour que
    personne ne « répare » ça en rendant la colonne nullable.
    """
    base = {c.name: None for c in Universe.__table__.columns}
    return [
        {
            **base,
            "delisted": False,
            "provenance": PROVENANCE_FINANCEDATABASE,
            **row,
            "snapshot_date": SNAPSHOT,
            "snapshot_date_source": SNAPSHOT_SOURCE_RUN,
        }
        for row in UNIVERSE_ROWS
    ]


def sec_fixture_rows() -> list[dict]:
    base = {c.name: None for c in FinancialMetrics.__table__.columns}
    return [
        {
            **base,
            **row,
            "taxonomy": "us-gaap",
            "fiscal_year": 2025,
            "fiscal_period_end": date(2025, 12, 31),
            "snapshot_date": SNAPSHOT,
        }
        for row in SEC_ROWS
    ]


def cvm_fixture_rows() -> list[dict]:
    base = {c.name: None for c in CvmFinancialMetrics.__table__.columns}
    return [
        {
            **base,
            **row,
            "source": "cvm_dfp",
            "currency": "BRL",
            "consolidation": "con",
            "fiscal_year": 2024,
            "fiscal_period_end": date(2024, 12, 31),
            "source_snapshot": CVM_SOURCE,
            "snapshot_date": CVM_SNAPSHOT,
        }
        for row in CVM_ROWS
    ]


def discovery_fixture_rows() -> list[dict]:
    base = {c.name: None for c in DiscoveryMetrics.__table__.columns}
    return [
        {
            **base,
            **row,
            "market_snapshot_date": SNAPSHOT,
            "bulk_snapshot_date": SNAPSHOT,
        }
        for row in DISCOVERY_ROWS
    ]


@pytest.fixture(scope="module")
def client():
    import app.main as main_module

    engine = make_engine()
    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    async def _setup() -> None:
        async with engine.begin() as conn:
            await conn.execute(text(f'CREATE SCHEMA IF NOT EXISTS "{SCHEMA}"'))
            await conn.run_sync(
                Base.metadata.create_all,
                tables=[
                    Universe.__table__,
                    FinancialMetrics.__table__,
                    CvmFinancialMetrics.__table__,
                    DiscoveryMetrics.__table__,
                ],
            )
            await conn.execute(Universe.__table__.insert(), universe_fixture_rows())
            await conn.execute(FinancialMetrics.__table__.insert(), sec_fixture_rows())
            await conn.execute(
                CvmFinancialMetrics.__table__.insert(), cvm_fixture_rows()
            )
            await conn.execute(
                DiscoveryMetrics.__table__.insert(), discovery_fixture_rows()
            )

    async def _teardown() -> None:
        async with engine.begin() as conn:
            await conn.execute(text(f'DROP SCHEMA IF EXISTS "{SCHEMA}" CASCADE'))
        await engine.dispose()

    async def _override_get_db():
        async with session_factory() as session:
            yield session

    run(_setup())
    main_module.app.dependency_overrides[get_db] = _override_get_db
    try:
        with TestClient(main_module.app) as test_client:
            yield test_client
    finally:
        main_module.app.dependency_overrides.pop(get_db, None)
        run(_teardown())


def get(client, **params) -> dict:
    response = client.get("/api/v1/screener", params={"limit": 200, **params})
    assert response.status_code == 200, response.text
    return response.json()


def symbols(payload: dict) -> list[str]:
    return [item["symbol"] for item in payload["items"]]


# ---------------------------------------------------------------------------
# Le zéro qui tombe
# ---------------------------------------------------------------------------


def test_brazil_plus_a_financial_bound_stops_returning_zero(client):
    """C'est la raison d'être du chantier, et elle se lit en un total.

    Mesuré en production le 2026-09-19 : `country=Brazil&mic=all&min_roe=15`
    rendait **10** lignes — toutes cotées à New York — et en rend **121** ;
    `mic=BVMF&min_roe=15` rendait **0** et en rend **112**. Sur cette fixture, la
    même bascule se lit sur des nombres qu'on peut compter à la main.
    """
    brazil = get(client, country="Brazil", mic="all", min_roe=15)

    # VALE par la SEC, PETR4 et ITUB4 par la CVM. VALE3 (12,0) et DUAL3 (5,0
    # servi) échouent au SEUIL, pas à la couverture.
    assert brazil["total"] == 3
    assert set(symbols(brazil)) == {"VALE", "PETR4.SA", "ITUB4.SA"}

    # Et la place, pas seulement le pays du siège : B3 seule.
    bvmf = get(client, country="all", mic="BVMF", min_roe=15)
    assert bvmf["total"] == 2
    assert set(symbols(bvmf)) == {"PETR4.SA", "ITUB4.SA"}


def test_the_us_path_does_not_move_by_a_single_row(client):
    """Un total brésilien juste ne doit pas être payé par un total US faux.

    La non-régression n'est pas relue, elle est mesurée : le défaut US ne connaît
    qu'`EOG`, avant comme après, avec le même ROE et la même provenance.
    """
    default = get(client)
    assert default["total"] == 1
    assert symbols(default) == ["EOG"]

    borne = get(client, min_roe=15)
    assert borne["total"] == 1
    assert borne["items"][0]["roe"] == pytest.approx(18.4)
    assert borne["items"][0]["metrics_source"] == "sec_xbrl"


def test_a_line_without_any_metric_stays_in_the_list_with_nulls(client):
    """LEFT JOIN, jamais INNER : la troisième table ne retire aucune ligne.

    `MGLU3.SA` cote à B3 et n'est pas appariée ; `AAPL34.SA` est un BDR, dont
    l'émetteur ne dépose rien au Brésil. Sans borne, les deux sont servies, avec
    des ratios nuls et une provenance nulle.
    """
    payload = get(client, country="Brazil", mic="all")

    assert payload["total"] == 7  # les huit lignes brésiliennes moins la radiée
    assert "OLDX3.SA" not in symbols(payload)

    par_symbole = {item["symbol"]: item for item in payload["items"]}
    for symbol in ("MGLU3.SA", "AAPL34.SA"):
        assert par_symbole[symbol]["roe"] is None
        assert par_symbole[symbol]["metrics_source"] is None


def test_delisted_still_bites_before_the_metric(client):
    """`OLDX3.SA` est appariée et radiée : elle n'entre que sur demande."""
    sans = get(client, country="Brazil", mic="all", min_roe=15)
    avec = get(client, country="Brazil", mic="all", min_roe=15, include_delisted="true")

    assert "OLDX3.SA" not in symbols(sans)
    assert "OLDX3.SA" in symbols(avec)
    assert avec["total"] == sans["total"] + 1


# ---------------------------------------------------------------------------
# UNE ligne, UNE source
# ---------------------------------------------------------------------------


def test_a_dual_filer_serves_the_SEC_side_and_says_so(client):
    """Le cas qui distingue la priorité de LIGNE d'un coalesce par COLONNE.

    `DUAL3.SA` porte un `roe` de 5,0 à la SEC et de 99,0 à la CVM. Sous un
    coalesce par colonne, `min_roe=50` la rendrait — avec un 99,0 affiché que le
    référentiel SEC n'a jamais produit. Sous la priorité de ligne, elle est
    écartée, et `metrics_source` dit pourquoi.
    """
    payload = get(client, country="Brazil", mic="all")
    dual = {item["symbol"]: item for item in payload["items"]}["DUAL3.SA"]

    assert dual["metrics_source"] == "sec_xbrl"
    assert dual["roe"] == pytest.approx(5.0)
    assert dual["roa"] == pytest.approx(2.0)

    haut = get(client, country="Brazil", mic="all", min_roe=50)
    assert haut["total"] == 0
    assert symbols(haut) == []


def test_a_null_on_the_served_side_is_NOT_filled_from_the_other(client):
    """La moitié la plus discrète du mélange, et elle est refusée aussi.

    `DUAL3.SA` n'a pas de `current_ratio` à la SEC et en a un de 3,0 à la CVM. Un
    coalesce par colonne servirait le brésilien à côté d'un `roe` américain —
    deux référentiels dans une seule ligne, sous une seule étiquette. La ligne
    sert donc `null`, et `min_current_ratio` l'écarte comme elle écarte toute
    métrique absente.
    """
    payload = get(client, country="Brazil", mic="all")
    dual = {item["symbol"]: item for item in payload["items"]}["DUAL3.SA"]
    assert dual["current_ratio"] is None

    filtre = get(client, country="Brazil", mic="all", min_current_ratio=2)
    assert "DUAL3.SA" not in symbols(filtre)
    # Et la banque non plus : bilan non classé, `current_ratio` réellement absent.
    assert "ITUB4.SA" not in symbols(filtre)


def test_the_bank_serves_a_roe_without_a_current_ratio(client):
    """Sept concepts sur vingt et un, et les absences sont des absences.

    La CVM ne publie pas de total du passif et son plan bancaire n'a pas d'actif
    courant : `current_ratio` et `revenues` sont `null` chez `ITUB4.SA`, et son
    ROE est calculé. Un mapping par code seul lui aurait donné les deux, tous
    deux faux — c'est le piège central de `docs/cvm-bresil.md` §3.
    """
    payload = get(client, country="Brazil", mic="all")
    bank = {item["symbol"]: item for item in payload["items"]}["ITUB4.SA"]

    assert bank["metrics_source"] == "cvm_dfp"
    assert bank["roe"] == pytest.approx(21.3)
    assert bank["current_ratio"] is None
    assert bank["revenue_cagr_5y"] is None
    # La date d'exercice suit la même source que les ratios.
    assert bank["fiscal_year"] == 2024
    assert bank["fiscal_period_end"] == "2024-12-31"


def test_the_provenance_is_served_on_every_line(client):
    """Un ratio dont on ne sait pas d'où il vient n'est pas un ratio servi.

    Un suffixe `.SA` est une place de COTATION : `VALE` et `VALE3.SA` sont le même
    émetteur, et leurs ratios ne viennent pas du même référentiel. Sans le champ,
    rien dans la réponse ne le dirait.
    """
    payload = get(client, country="Brazil", mic="all")
    sources = {item["symbol"]: item["metrics_source"] for item in payload["items"]}

    assert sources == {
        "VALE": "sec_xbrl",
        "VALE3.SA": "cvm_dfp",
        "PETR4.SA": "cvm_dfp",
        "ITUB4.SA": "cvm_dfp",
        "DUAL3.SA": "sec_xbrl",
        "MGLU3.SA": None,
        "AAPL34.SA": None,
    }


# ---------------------------------------------------------------------------
# `rows_without_metrics_in_scope` reste JUSTE
# ---------------------------------------------------------------------------


def test_the_coverage_counter_drops_by_exactly_what_the_cvm_brings(client):
    """Le compteur change, et il change de la BONNE quantité.

    Sept lignes brésiliennes vivantes. Quatre portent désormais une métrique par
    la CVM (`VALE3.SA`, `PETR4.SA`, `ITUB4.SA`, et `DUAL3.SA` qui en a des deux
    côtés) et une par la SEC (`VALE`) : il reste `MGLU3.SA` et `AAPL34.SA`. Avant
    la troisième table, le compteur en voyait CINQ — les quatre brésiliennes
    appariées plus les deux orphelines, moins `DUAL3.SA` déjà couverte par la SEC.

    Mesuré en production le 2026-09-19 : `country=Brazil` passe de **1 202** à
    **880**, et `mic=BVMF` de **1 394** à **1 070**. L'écart vaut exactement le
    nombre de lignes appariées, 322 et 324.
    """
    bloc = get(client, country="Brazil", mic="all", min_roe=15)["financial_filters"]

    assert bloc["rows_without_metrics_in_scope"] == 2
    assert bloc["applied"] == ["min_roe"]


def test_the_counter_does_not_follow_the_threshold(client):
    """La propriété qui le distingue d'un second total, et elle survit.

    Serrer le seuil change le total et ne doit PAS changer le comptage : il
    mesure une couverture, pas un résultat. C'est l'invariant que la PR #132 a
    posé, et la troisième table ne l'entame pas.
    """
    large = get(client, country="Brazil", mic="all", min_roe=0)
    serre = get(client, country="Brazil", mic="all", min_roe=999)

    assert large["total"] != serre["total"]
    assert (
        large["financial_filters"]["rows_without_metrics_in_scope"]
        == serre["financial_filters"]["rows_without_metrics_in_scope"]
        == 2
    )


def test_the_counter_does_not_count_what_a_discovery_bound_discards(client):
    """La limite du compteur, nommée dans la note plutôt que corrigée en silence.

    `min_piotroski` sur les lignes de B3 rend ZÉRO : `discovery_metrics` est
    entièrement SEC. Les lignes écartées portent pourtant leurs ratios, donc
    elles ne sont PAS « sans aucune métrique » et le compteur ne les compte pas.
    Le redéfinir en « lignes que les bornes demandées n'ont pu mesurer » en
    ferait un second total, qui bougerait avec le seuil — exactement ce que le
    test ci-dessus interdit.

    Le périmètre est `mic=BVMF` et non `country=Brazil` : `VALE` a son siège au
    Brésil, cote à New York et porte bien un Piotroski. Prendre le pays du siège
    aurait mesuré autre chose que ce que ce test veut montrer.
    """
    payload = get(client, country="all", mic="BVMF", min_piotroski=1)

    assert payload["total"] == 0
    assert payload["financial_filters"]["rows_without_metrics_in_scope"] == 2
    assert "min_piotroski" in payload["financial_filters"]["note"]


def test_a_brazil_scope_can_never_satisfy_a_market_cap_bound(client):
    """Ce qu'un screener Brésil NE PEUT PAS promettre, vérifié et pas seulement dit.

    **Cette fixture ne porte aucune capitalisation hors des places américaines**
    — les deux lignes de `discovery_metrics` sont `EOG` et `VALE`, toutes deux
    en `XNYS`. C'est CETTE condition, et elle seule, qui fait que la note nomme
    `min_market_cap` : depuis `feat/b3-market-cap`, la phrase est DÉRIVÉE de
    l'état réel de la base et non écrite en dur.

    Le test ne peut donc pas rester vert le jour où la note deviendra fausse :
    il resterait vert sur SA fixture, qui restera juste. La bascule, elle, est
    vérifiée sur un moteur réel par
    `tests/test_b3_market_cap.py::test_the_served_note_is_DERIVED_from_the_data_and_flips_with_it`,
    qui échoue si la note redevient une constante.
    """
    payload = get(client, country="all", mic="BVMF", min_market_cap=1)

    assert payload["total"] == 0
    note = payload["financial_filters"]["note"]
    assert "min_market_cap" in note
    assert "AUCUNE capitalisation hors des" in note
    assert "Beneish" in note


# ---------------------------------------------------------------------------
# Tri, options et dates
# ---------------------------------------------------------------------------


def test_sorting_by_a_ratio_ranks_the_two_sources_together(client):
    """Trier sur la colonne SEC nue aurait rangé tout le Brésil en `nullslast`.

    `sort=roe` sur un périmètre brésilien aurait alors rendu un ordre
    alphabétique en annonçant un classement par rentabilité — un tri faux ne se
    remarque pas, contrairement à un tri absent.
    """
    payload = get(client, country="Brazil", mic="all", sort="roe", order="desc")

    assert symbols(payload)[:5] == [
        "ITUB4.SA",  # 21,3 CVM
        "PETR4.SA",  # 20,0 CVM
        "VALE",      # 18,0 SEC
        "VALE3.SA",  # 12,0 CVM
        "DUAL3.SA",  # 5,0 SEC, et pas 99,0 CVM
    ]
    # Les deux sans ratio ferment la liste, dans les deux sens du tri.
    assert set(symbols(payload)[5:]) == {"AAPL34.SA", "MGLU3.SA"}


def test_the_options_bounds_cover_both_tables(client):
    """`/options` promet les bornes réellement observées : les deux tables, donc.

    Un curseur calibré sur les seules bornes SEC ne pourrait pas atteindre des
    lignes que le screener rend. Et `count_by_source` garde le détail que la
    somme efface.
    """
    response = client.get("/api/v1/screener/options")
    assert response.status_code == 200, response.text
    metrics = response.json()["metrics"]

    roe = metrics["roe"]
    assert roe["min"] == pytest.approx(5.0)    # DUAL3 côté SEC
    assert roe["max"] == pytest.approx(99.0)   # DUAL3 côté CVM
    assert roe["count"] == 8                   # 3 lignes SEC + 5 CVM
    assert roe["count_by_source"] == {
        "sec_xbrl_filers_us": 3,
        "cvm_dfp_filers_br": 5,
    }

    # Les métriques de DÉCOUVERTE n'ont qu'une source, et le champ le dit plutôt
    # que de laisser deviner.
    assert metrics["piotroski"]["count_by_source"] == {"sec_xbrl_filers_us": 2}
    assert "cvm_dfp_filers_br" not in metrics["market_cap_usd"]["count_by_source"]


def test_the_two_cvm_dates_are_served_and_never_folded(client):
    """Quatre dates de métriques, deux cadences, aucune fusion.

    Le bulk SEC est trimestriel et manuel, la CVM semestrielle et planifiée. Les
    confondre ferait passer une CVM vieille de huit mois pour aussi fraîche qu'un
    bulk du trimestre.
    """
    payload = get(client, country="Brazil", mic="all")

    assert payload["snapshot_date"] == SNAPSHOT.isoformat()
    assert payload["metrics_snapshot_date"] == SNAPSHOT.isoformat()
    assert payload["cvm_snapshot_date"] == CVM_SNAPSHOT.isoformat()
    assert payload["cvm_source_snapshot"] == CVM_SOURCE.isoformat()

    options = client.get("/api/v1/screener/options").json()
    assert options["cvm_snapshot_date"] == CVM_SNAPSHOT.isoformat()


def test_the_served_universe_code_names_BOTH_sources(client):
    """Le code d'univers a changé de VALEUR, pas de nom, et il ne ment plus.

    Garder `sec_xbrl_filers_us` aurait laissé le front afficher « déposants XBRL
    à la SEC (émetteurs américains) » sous « univers réellement couvert » sur un
    screener qui couvre aussi le Brésil.
    """
    bloc = get(client, country="Brazil", mic="all", min_roe=15)["financial_filters"]

    assert bloc["universe"] == "sec_xbrl_filers_us_and_cvm_dfp_filers_br"
    assert bloc["universes"] == ["sec_xbrl_filers_us", "cvm_dfp_filers_br"]
