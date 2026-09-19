"""Tests des endpoints screener et peers.

Aucun mock : la fixture réelle est chargée dans un SCHÉMA POSTGRES DÉDIÉ
(`universe_test`), créé puis détruit par le test. Les requêtes exercées sont
donc le vrai SQL, avec le vrai moteur — la table `universe` de production n'est
jamais lue ni écrite. Le schéma est traduit via `schema_translate_map`, et le
moteur de test utilise NullPool car setup, requêtes et teardown tournent dans
des boucles asyncio distinctes.

## Ce module ÉCRIT et SUPPRIME. Il lui faut sa propre base.

« La table `universe` de production n'est jamais lue ni écrite » est vrai, et
c'était insuffisant : le module exécute `CREATE SCHEMA` puis
`DROP SCHEMA ... CASCADE` **sur la base que `DATABASE_URL` désigne**. Tant que
cette variable pointe la production — et sur ce poste elle pointait
`switchyard.proxy.rlwy.net`, base `railway` — la suite de tests par défaut
émettait un DDL destructeur sur la base qui porte `transactions`, la **seule
table non reconstructible du dépôt**.

Le schéma isole le CONTENU. Il n'isole ni la connexion, ni le serveur, ni la
personne qui se trompera un jour de nom de schéma. Un `DROP SCHEMA` mal ciblé
n'a pas de `rollback`.

**Variable attendue : `TEST_DATABASE_URL`.** Elle désigne un Postgres jetable :

    docker run --rm -d -p 5433:5432 -e POSTGRES_PASSWORD=test \
        --name ft-test postgres:16
    export TEST_DATABASE_URL="postgresql://postgres:test@localhost:5433/postgres"
    python -m pytest tests/test_universe_endpoints.py

Sans elle, le module retombe sur `DATABASE_URL` **et n'accepte que les hôtes
locaux** ; sur tout autre hôte il se SKIPPE avec sa raison. Le skip est
délibéré : un `fail` annoncerait une régression là où il n'y en a pas, et un
run silencieux annoncerait un vert qui n'a rien exercé. Un skip se voit dans le
récapitulatif et ne prétend rien.

Poser `TEST_DATABASE_URL` sur un hôte de production ne skippe pas : ça **lève**.
Une variable remplie à la main est une intention, pas un défaut.
"""

from __future__ import annotations

import asyncio
import math
from datetime import date
from pathlib import Path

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
from app.models.universe import SNAPSHOT_SOURCE_COMMIT
from scripts.refresh_universe import build_rows, build_upsert, parse_csv

FIXTURE = Path(__file__).parent / "fixtures" / "universe_sample.csv"
SCHEMA = "universe_test"
SNAPSHOT = date(2026, 8, 1)


def run(coro):
    """Pas de pytest-asyncio dans ce repo : on pilote la boucle à la main."""
    return asyncio.run(coro)


def fixture_rows() -> list[dict]:
    frame = parse_csv(FIXTURE.read_text(encoding="utf-8"), "universe_sample.csv")
    rows, rejets = build_rows(
        [("universe_sample.csv", frame)], SNAPSHOT, SNAPSHOT_SOURCE_COMMIT
    )
    assert rejets == []
    return rows


# Métriques de test, calquées sur des formes réelles du bulk. EOG porte des
# ratios complets ; APA n'a que le ROA ; COP a des capitaux propres négatifs,
# donc ni ROE ni levier ; AR ne porte AUCUNE métrique (ligne servie, ratios
# nuls, comme un émetteur ifrs-full). Les autres symboles de la fixture n'ont
# pas de ligne du tout — le LEFT JOIN doit quand même les rendre.
METRIC_ROWS = [
    dict(symbol="EOG", cik=821189, taxonomy="us-gaap", fiscal_year=2025,
         fiscal_period_end=date(2025, 12, 31), roe=18.4, roa=11.2,
         net_margin=22.5, operating_margin=28.1, lt_debt_to_equity=0.21,
         current_ratio=1.8, revenue_cagr_3y=9.4, revenue_cagr_5y=12.1,
         net_income_cagr_3y=7.7, revenues=2.4e10, net_income=5.4e9,
         stockholders_equity=2.9e10, assets=4.8e10),
    dict(symbol="APA", cik=1841666, taxonomy="us-gaap", fiscal_year=2025,
         fiscal_period_end=date(2025, 12, 31), roa=4.1, revenues=8.0e9,
         net_income=6.0e8, assets=1.5e10),
    dict(symbol="COP", cik=1163165, taxonomy="us-gaap", fiscal_year=2025,
         fiscal_period_end=date(2025, 6, 30), roa=-2.0, net_margin=-5.0,
         revenues=1.0e10, net_income=-5.0e8, stockholders_equity=-1.0e9,
         assets=2.5e10),
    dict(symbol="AR", cik=1433270, taxonomy="ifrs-full"),
]


def metric_fixture_rows() -> list[dict]:
    base = {c.name: None for c in FinancialMetrics.__table__.columns}
    return [
        {**base, **row, "source_snapshot": SNAPSHOT, "snapshot_date": SNAPSHOT}
        for row in METRIC_ROWS
    ]


# Capitalisations en MONTANT (`discovery_metrics`), sans quoi `/peers` n'a plus
# rien à classer : depuis la PR #113 c'est cette table qui porte le montant,
# `universe.market_cap` n'étant qu'une catégorie de texte. Les valeurs sont
# celles mesurées le 2026-09-19 en production, arrondies au dixième de milliard.
#
# `ET` est là SANS montant, et c'est le cas le plus utile de la liste : Energy
# Transfer est un vrai émetteur du pool dont `market_cap_status` vaut
# `share_basis_unverified`. Il doit être COMPTÉ dans les écartés, jamais servi
# comme si sa taille était connue.
DISCOVERY_CAPS: dict[str, float | None] = {
    "EOG": 75.65e9, "COP": 158.37e9, "EPD": 83.98e9, "KMI": 70.90e9,
    "LNG": 55.42e9, "DVN": 53.47e9, "FANG": 53.88e9, "MPC": 45.0e9,
    "CQP": 31.40e9, "EQT": 31.28e9, "EXE": 20.25e9, "APA": 15.72e9,
    "AR": 10.72e9, "AM": 10.06e9, "CHRD": 3.0e9, "CLMT": 1.6e9,
    "NGL": 0.5e9, "REPX": 0.39e9, "MCF": 0.35e9, "AGIG": 0.05e9,
    "BATL": 0.03e9, "ET": None,
}


def discovery_fixture_rows() -> list[dict]:
    base = {c.name: None for c in DiscoveryMetrics.__table__.columns}
    return [
        {
            **base,
            "symbol": symbol,
            "market_cap": cap,
            "market_cap_status": "computed" if cap else "share_basis_unverified",
            "market_snapshot_date": SNAPSHOT,
        }
        for symbol, cap in DISCOVERY_CAPS.items()
    ]


# Le garde-fou vit dans `tests/db_guard.py` depuis qu'un SECOND module
# (`test_watchlist_endpoints.py`) en a eu besoin. Il n'en existe qu'une copie,
# à dessein : deux gardes identiques dérivent, et le jour où l'un est durci
# l'autre laisse passer.
#
# Les noms sont réimportés ici plutôt qu'appelés par leur module, pour que les
# trois tests ci-dessous continuent d'exercer le vrai garde-fou et non une
# doublure locale. `make_engine` prend désormais le nom de schéma en argument :
# c'est la seule chose qui change d'un module appelant à l'autre, et la
# partager ferait que deux modules lancés ensemble se détruiraient
# mutuellement leurs tables.
from tests.db_guard import (  # noqa: E402
    TEST_DB_ENV,
    _LOCAL_HOSTS,
    _PRODUCTION_HOST_MARKERS,
    refuse_if_production,
)
from tests.db_guard import make_engine as _make_engine  # noqa: E402


def make_engine():
    """Moteur de test sur le schéma de CE module."""
    return _make_engine(SCHEMA)


# --- Le garde-fou lui-même -------------------------------------------------
#
# Ces trois tests n'appellent PAS `make_engine` et ne touchent donc aucune
# base : ils tournent même quand le reste du module se skippe. C'est le point —
# un garde-fou dont la vérification serait skippée avec ce qu'il protège ne
# vérifierait rien.


def test_a_railway_host_is_refused_before_any_connection():
    """L'URL réellement configurée sur ce poste, refusée.

    `switchyard.proxy.rlwy.net` est la base `railway` de production : celle qui
    porte `transactions`. Le module y émettait `CREATE SCHEMA` puis
    `DROP SCHEMA ... CASCADE` à chaque `pytest` sans argument.
    """
    with pytest.raises(RuntimeError) as excinfo:
        refuse_if_production(
            "postgresql://user:s3cr3t@switchyard.proxy.rlwy.net:28575/railway",
            source="DATABASE_URL",
        )
    assert "PRODUCTION" in str(excinfo.value)


def test_the_refusal_names_the_variable_and_never_leaks_the_password():
    """Deux exigences opposées dans un même message.

    Il doit dire comment le satisfaire — sans quoi il finit supprimé plutôt que
    respecté — et ne rien laisser fuiter. Une URL Postgres complète porte le
    mot de passe, et un garde-fou qui l'écrit dans une sortie de test est un
    défaut de plus, pas de moins.
    """
    with pytest.raises(RuntimeError) as excinfo:
        refuse_if_production(
            "postgresql://user:s3cr3t@containers.railway.app:5432/railway",
            source=TEST_DB_ENV,
        )
    message = str(excinfo.value)
    assert TEST_DB_ENV in message
    assert "s3cr3t" not in message
    assert "user" not in message
    # L'hôte, lui, est nommé : sans lui le message ne dit pas ce qu'il a refusé.
    assert "containers.railway.app" in message


def test_a_local_host_passes_and_the_guard_is_a_whitelist():
    """Contrôle positif, et la raison du choix liste blanche.

    Une base locale passe. Un hébergeur qui n'est dans aucune liste — ici un
    Neon fictif — ne passe PAS le repli sur `DATABASE_URL`, alors qu'aucun
    marqueur ne le nomme : c'est `_LOCAL_HOSTS` qui l'arrête, pas
    `_PRODUCTION_HOST_MARKERS`. Énumérer les hébergeurs laisserait passer le
    prochain.
    """
    refuse_if_production("postgresql://postgres:test@localhost:5433/postgres",
                         source=TEST_DB_ENV)
    assert "localhost" in _LOCAL_HOSTS
    assert "ep-cool-name.eu-central-1.aws.neon.tech" not in _LOCAL_HOSTS
    assert not any(
        m in "ep-cool-name.eu-central-1.aws.neon.tech"
        for m in _PRODUCTION_HOST_MARKERS
    )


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
                    # CRÉÉE MAIS LAISSÉE VIDE, à dessein. Le screener la joint
                    # depuis le 2026-09-19 : sans la créer, chaque requête
                    # échouerait sur une relation inexistante. Sans ligne
                    # dedans, ce module continue de mesurer EXACTEMENT ce qu'il
                    # mesurait — non-régression du chemin américain, et les deux
                    # comptages épinglés plus bas (11 et 7) ne bougent pas :
                    # toutes les lignes ont `cvm.symbol IS NULL`, donc la
                    # troisième condition d'absence est vraie partout. Le Brésil
                    # se teste dans `test_screener_bresil.py`, sur son propre
                    # schéma, pour ne pas déplacer les totaux de cette fixture.
                    CvmFinancialMetrics.__table__,
                    DiscoveryMetrics.__table__,
                ],
            )
            await conn.execute(build_upsert(fixture_rows()))
            await conn.execute(
                FinancialMetrics.__table__.insert(), metric_fixture_rows()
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


def symbols(payload: dict, key: str = "items") -> list[str]:
    return [item["symbol"] for item in payload[key]]


# ---------------------------------------------------------------------------
# Screener : filtres et défauts
# ---------------------------------------------------------------------------


def test_defaut_us_places_us_actifs_uniquement(client):
    payload = client.get("/api/v1/screener", params={"limit": 200}).json()
    assert payload["total"] == len(payload["items"]) == 33
    assert payload["source"] == "financedatabase"
    assert payload["snapshot_date"] == SNAPSHOT.isoformat()
    assert payload["snapshot_date_source"] == SNAPSHOT_SOURCE_COMMIT
    for item in payload["items"]:
        assert item["country"] == "United States"
        assert item["mic"] in {"XNYS", "XNAS", "XASE", "ARCX", "BATS"}
    # Places non-US, OTC et lignes délistées sont hors du défaut.
    hors_defaut = {"0IDR.L", "EO5.F", "EO5.DE", "EOG.MX", "ADNY", "BCEI", "AIXA.DE"}
    assert hors_defaut.isdisjoint(set(symbols(payload)))


def test_tri_par_symbol_ascendant(client):
    payload = client.get("/api/v1/screener", params={"limit": 200}).json()
    assert symbols(payload) == sorted(symbols(payload))


def test_filtre_secteur(client):
    payload = client.get(
        "/api/v1/screener", params={"sector": "Energy", "limit": 200}
    ).json()
    assert payload["total"] == 29
    assert all(item["sector"] == "Energy" for item in payload["items"])
    assert "EOG" in symbols(payload)


def test_tri_independant_de_la_collation_du_serveur(client):
    """Régression collation : `en_US.utf8` classe `NGL^B` AVANT `NGL-PB`.

    Sans `COLLATE "C"`, l'ordre de l'API dépendrait de la locale du serveur
    Postgres et changerait si la base était recréée ailleurs — ce n'est pas un
    contrat d'API tenable, et la pagination reposerait sur une comparaison
    capable de déclarer deux symboles distincts égaux.
    """
    payload = client.get(
        "/api/v1/screener", params={"sector": "Energy", "limit": 200}
    ).json()
    bloc = [s for s in symbols(payload) if s.startswith("NGL")]
    assert bloc == ["NGL", "NGL-PB", "NGL-PC", "NGL^B", "NGL^C"]


def test_filtre_pays_explicite(client):
    payload = client.get(
        "/api/v1/screener", params={"country": "Germany", "mic": "all", "limit": 200}
    ).json()
    assert set(symbols(payload)) == {
        "AIXA.DE",
        "AIXN.DE",
        "WAF.DE",
        "ELG.DE",
        "IFX.DE",
        "SIS.DE",
        "SMHN.DE",
    }


def test_otc_hors_defaut_mais_atteignable_explicitement(client):
    payload = client.get("/api/v1/screener", params={"mic": "OTCM"}).json()
    assert set(symbols(payload)) == {"ADNY", "AEDC", "AEGG"}


def test_delistes_exclus_sauf_demande_explicite(client):
    defaut = client.get("/api/v1/screener", params={"limit": 200}).json()
    avec = client.get(
        "/api/v1/screener", params={"include_delisted": "true", "limit": 200}
    ).json()
    assert "BCEI" not in symbols(defaut)
    assert "BCEI" in symbols(avec)
    assert avec["total"] > defaut["total"]


def test_filtre_market_cap_est_une_categorie(client):
    payload = client.get(
        "/api/v1/screener", params={"market_cap": "Large Cap", "limit": 200}
    ).json()
    assert all(item["market_cap"] == "Large Cap" for item in payload["items"])
    assert "EOG" in symbols(payload)


def test_filtre_exchange(client):
    payload = client.get(
        "/api/v1/screener", params={"exchange": "NYQ", "limit": 200}
    ).json()
    assert all(item["exchange"] == "NYQ" for item in payload["items"])


# ---------------------------------------------------------------------------
# Screener : pagination déterministe
# ---------------------------------------------------------------------------


def test_pagination_sans_trou_ni_doublon(client):
    complet = client.get("/api/v1/screener", params={"limit": 200}).json()
    page1 = client.get("/api/v1/screener", params={"limit": 5, "offset": 0}).json()
    page2 = client.get("/api/v1/screener", params={"limit": 5, "offset": 5}).json()

    assert symbols(page1) + symbols(page2) == symbols(complet)[:10]
    assert set(symbols(page1)).isdisjoint(set(symbols(page2)))
    assert page1["total"] == page2["total"] == complet["total"]
    assert page2["offset"] == 5


def test_pagination_stable_entre_deux_appels(client):
    params = {"limit": 7, "offset": 14}
    assert symbols(client.get("/api/v1/screener", params=params).json()) == symbols(
        client.get("/api/v1/screener", params=params).json()
    )


def test_limit_plafonnee_a_200(client):
    assert client.get("/api/v1/screener", params={"limit": 201}).status_code == 422
    assert client.get("/api/v1/screener", params={"limit": 0}).status_code == 422
    assert client.get("/api/v1/screener", params={"offset": -1}).status_code == 422


def test_limit_par_defaut_a_50(client):
    assert client.get("/api/v1/screener").json()["limit"] == 50


# ---------------------------------------------------------------------------
# Screener : options
# ---------------------------------------------------------------------------


def test_options_alimente_les_dropdowns(client):
    payload = client.get("/api/v1/screener/options").json()
    assert "Energy" in payload["sector"]
    assert "Oil, Gas & Consumable Fuels" in payload["industry"]
    assert {"United States", "Germany", "Canada"} <= set(payload["country"])
    assert "OTCM" in payload["mic"]
    assert payload["sector"] == sorted(payload["sector"])
    # Ordre métier, pas alphabétique.
    assert payload["market_cap"].index("Large Cap") < payload["market_cap"].index(
        "Micro Cap"
    )
    assert payload["snapshot_date"] == SNAPSHOT.isoformat()


# ---------------------------------------------------------------------------
# Peers
# ---------------------------------------------------------------------------


def test_peers_eog_classes_par_proximite_de_capitalisation(client):
    """Les dix plus PROCHES en taille, plus jamais les dix premiers de l'alphabet.

    C'est le correctif du 2026-09-19 vu depuis le vrai SQL : l'ancienne liste
    commençait par `AM` (10,1 Md$, soit 0,13 fois EOG) parce qu'elle était
    triée par symbole. Elle commence maintenant par `KMI` (0,94 fois).
    """
    payload = client.get("/api/v1/ticker/EOG/peers").json()
    assert symbols(payload, "data") == [
        "KMI",
        "EPD",
        "LNG",
        "FANG",
        "DVN",
        "MPC",
        "COP",
        "CQP",
        "EQT",
        "EXE",
    ]
    assert payload["source"] == "financedatabase"
    assert payload["snapshot_date"] == SNAPSHOT.isoformat()
    assert payload["snapshot_date_source"] == SNAPSHOT_SOURCE_COMMIT
    assert payload["family"] == "peers"
    assert payload["reason"] is None
    for item in payload["data"]:
        assert item["industry"] == "Oil, Gas & Consumable Fuels"
        assert item["country"] == "United States"


def test_peers_la_distance_de_taille_croit_le_long_de_la_liste(client):
    """Le rapport servi permet de vérifier l'ordre sans refaire la sélection.

    `|ln(rapport)|` et non `|rapport − 1|` : deux fois plus gros doit être aussi
    loin que deux fois plus petit.
    """
    payload = client.get("/api/v1/ticker/EOG/peers").json()
    distances = [abs(math.log(item["market_cap_ratio"])) for item in payload["data"]]
    assert distances == sorted(distances)


def test_peers_la_selection_est_servie_avec_ses_effectifs(client):
    """Critère, effectif avant et après filtrage, candidats sans capitalisation."""
    s = client.get("/api/v1/ticker/EOG/peers").json()["selection"]
    assert s["criterion"] == "market_cap_proximity_within_band"
    assert s["band_factor"] == 10.0
    assert s["subject_market_cap_usd"] == 75.65e9
    assert s["subject_market_cap_status"] == "computed"
    assert s["candidates"] > s["candidates_with_market_cap"] > s["candidates_within_band"]
    assert s["candidates_within_band"] == 13
    assert s["served"] == 10
    assert s["nearest_candidate_symbol"] == "KMI"
    assert s["reason"] is None
    assert s["notice"]


def test_peers_ecarte_les_micro_capitalisations_et_compte_les_montants_inconnus(client):
    """Deux exclusions différentes, et le payload ne les confond pas.

    `AGIG` et `BATL` sont hors bande (0,05 et 0,03 Md$ contre 75,65) ; `ET` est
    dans le pool avec une capitalisation INCONNUE
    (`share_basis_unverified`). Le premier cas est un choix de taille, le second
    une absence de donnée — et une absence se compte.
    """
    payload = client.get("/api/v1/ticker/EOG/peers").json()
    served = set(symbols(payload, "data"))
    assert {"AGIG", "BATL", "CHRD", "CLMT", "MCF", "REPX"}.isdisjoint(served)
    assert "ET" not in served
    assert payload["selection"]["candidates_without_market_cap"] >= 1
    for item in payload["data"]:
        assert item["market_cap_usd"] is not None
        assert item["market_cap_status"] == "computed"


def test_peers_exclut_la_cible_et_ses_multi_cotations(client):
    data = symbols(client.get("/api/v1/ticker/EOG/peers").json(), "data")
    assert "EOG" not in data
    # Mêmes sociétés cotées ailleurs : ne doivent jamais remonter comme pairs.
    assert {"0IDR.L", "EO5.F", "EO5.DE", "EOG.MX"}.isdisjoint(set(data))


def test_peers_max_10(client):
    assert len(client.get("/api/v1/ticker/EOG/peers").json()["data"]) == 10


def test_peers_deterministe(client):
    a = symbols(client.get("/api/v1/ticker/EOG/peers").json(), "data")
    b = symbols(client.get("/api/v1/ticker/EOG/peers").json(), "data")
    assert a == b
    # L'ordre n'est plus alphabétique, et c'est tout l'objet du chantier.
    assert a != sorted(a)


def test_peers_le_montant_remplace_la_categorie_pour_trancher(client):
    """MCF (0,35 Md$) : ses pairs sont ceux de SA taille, pas de SA catégorie.

    La catégorie textuelle servait de premier critère, et elle est trop grossière
    pour ça : `Small Cap` couvre deux ordres de grandeur, et deux lignes de la
    même catégorie peuvent être 100 fois l'une de l'autre. Le montant tranche
    maintenant, la catégorie reste servie pour mémoire.
    """
    payload = client.get("/api/v1/ticker/MCF/peers").json()
    assert symbols(payload, "data") == ["REPX", "NGL", "CLMT", "AGIG", "CHRD"]
    assert payload["selection"]["candidates_within_band"] == 5
    # `AGIG` est Micro Cap et `CHRD` Mid Cap : deux catégories différentes de
    # celle de MCF, toutes deux à moins d'un ordre de grandeur. C'est la mesure
    # qui décide, plus l'étiquette.
    served = {item["symbol"]: item["market_cap"] for item in payload["data"]}
    assert served["AGIG"] == "Micro Cap"
    assert served["CHRD"] == "Mid Cap"


def test_peers_symbole_insensible_a_la_casse(client):
    assert symbols(client.get("/api/v1/ticker/eog/peers").json(), "data") == symbols(
        client.get("/api/v1/ticker/EOG/peers").json(), "data"
    )


def test_peers_hors_whitelist_reste_sur_sa_place(client):
    """AIXA.DE cote sur XETR : ses pairs sont allemands, pas américains."""
    payload = client.get("/api/v1/ticker/AIXA.DE/peers").json()
    assert symbols(payload, "data") == [
        "WAF.DE",
        "ELG.DE",
        "IFX.DE",
        "SIS.DE",
        "SMHN.DE",
    ]
    # AIXN.DE est la même société (AIXTRON SE) sous un autre symbole.
    assert "AIXN.DE" not in symbols(payload, "data")
    assert all(item["mic"] == "XETR" for item in payload["data"])
    # Aucune de ces lignes n'a de capitalisation en montant : l'ordre servi est
    # l'ordre HISTORIQUE, et le payload le dit au lieu de le laisser croire à un
    # classement par taille.
    assert payload["selection"]["criterion"] == "alphabetical_subject_market_cap_unknown"
    assert payload["selection"]["reason"] == "subject_market_cap_unknown"
    assert all(item["market_cap_ratio"] is None for item in payload["data"])


def test_peers_otc_reste_sur_lotc(client):
    payload = client.get("/api/v1/ticker/ADNY/peers").json()
    assert set(symbols(payload, "data")) == {"AEDC", "AEGG"}
    assert payload["selection"]["criterion"] == "alphabetical_subject_market_cap_unknown"


def test_peers_ticker_absent_renvoie_404_data_unavailable(client):
    response = client.get("/api/v1/ticker/FAKETICKER/peers")
    assert response.status_code == 404
    assert response.json() == {
        "error": "data_unavailable",
        "detail": (
            "Symbole FAKETICKER absent de l'univers FinanceDatabase "
            "(source financedatabase)"
        ),
        "symbol": "FAKETICKER",
    }


def test_peers_liste_vide_jamais_silencieuse(client):
    """TAIT n'a ni secteur ni industrie : liste vide, mais raison explicite."""
    payload = client.get("/api/v1/ticker/TAIT/peers").json()
    assert payload["data"] == []
    assert payload["reason"] is not None
    assert "aucun pair calculable" in payload["reason"]
    # Aucun candidat n'a été examiné, donc aucun critère n'a été appliqué : le
    # bloc de sélection est absent plutôt que rempli de zéros qui laisseraient
    # croire qu'une bande a écarté quelqu'un.
    assert payload["selection"] is None


def test_peers_exclut_les_delistes(client):
    """BCEI et BPMP sont des sociétés délistées de la même industrie qu'EOG."""
    payload = client.get(
        "/api/v1/screener", params={"sector": "Energy", "limit": 200}
    ).json()
    assert {"BCEI", "BPMP"}.isdisjoint(set(symbols(payload)))
    data = symbols(client.get("/api/v1/ticker/EOG/peers").json(), "data")
    assert {"BCEI", "BPMP"}.isdisjoint(set(data))


# ---------------------------------------------------------------------------
# Screener : filtres financiers (s'AJOUTENT aux catégoriels)
# ---------------------------------------------------------------------------


def test_sans_filtre_financier_la_jointure_ne_retire_aucune_ligne(client):
    """Non-régression du LEFT JOIN : le total doit être celui d'avant.

    Seules 4 lignes de la fixture portent des métriques ; si la jointure était
    un INNER, le total tomberait de 33 à 4.
    """
    payload = client.get("/api/v1/screener", params={"limit": 200}).json()
    assert payload["total"] == 33


def test_items_portent_les_metriques_quand_elles_existent(client):
    payload = client.get("/api/v1/screener", params={"limit": 200}).json()
    par_symbole = {item["symbol"]: item for item in payload["items"]}

    eog = par_symbole["EOG"]
    assert eog["roe"] == 18.4
    assert eog["current_ratio"] == 1.8
    assert eog["fiscal_year"] == 2025
    assert eog["fiscal_period_end"] == "2025-12-31"

    # Émetteur sans ligne de métriques : présent, tout à null — jamais 0.
    assert par_symbole["DVN"]["roe"] is None
    assert par_symbole["DVN"]["fiscal_period_end"] is None


def test_filtre_financier_exclut_les_emetteurs_sans_la_metrique(client):
    """`roe >= x` ne matche jamais NULL — comportement voulu, pas un effet de bord.

    Un ROE inconnu n'est pas un ROE de zéro : il est hors de portée de la
    question posée. C'est la doctrine `null ≠ 0` appliquée au filtrage.
    """
    payload = client.get(
        "/api/v1/screener", params={"min_roe": 0, "limit": 200}
    ).json()
    assert symbols(payload) == ["EOG"]
    assert payload["total"] == 1


def test_filtre_financier_borne_haute(client):
    payload = client.get(
        "/api/v1/screener", params={"max_lt_debt_to_equity": 0.5, "limit": 200}
    ).json()
    assert symbols(payload) == ["EOG"]


def test_capitaux_propres_negatifs_sortent_des_filtres_de_rentabilite(client):
    """COP a des capitaux propres négatifs : ni ROE ni levier, donc jamais retenu."""
    for param in ("min_roe", "max_roe"):
        payload = client.get(
            "/api/v1/screener", params={param: 1000 if param == "max_roe" else -1000,
                                        "limit": 200}
        ).json()
        assert "COP" not in symbols(payload)
    # Mais il reste atteignable sur une métrique qu'il porte réellement.
    payload = client.get(
        "/api/v1/screener", params={"min_roa": -10, "limit": 200}
    ).json()
    assert "COP" in symbols(payload)


def test_filtres_financiers_se_combinent_avec_les_categoriels(client):
    """Les financiers s'AJOUTENT : un secteur qui ne matche pas vide le résultat."""
    retenu = client.get(
        "/api/v1/screener",
        params={"sector": "Energy", "min_roe": 10, "limit": 200},
    ).json()
    assert symbols(retenu) == ["EOG"]

    ecarte = client.get(
        "/api/v1/screener",
        params={"sector": "Technology", "min_roe": 10, "limit": 200},
    ).json()
    assert ecarte["total"] == 0


def test_filtre_combine_serre_ne_rend_rien_plutot_qu_une_approximation(client):
    payload = client.get(
        "/api/v1/screener",
        params={"min_roe": 15, "min_net_margin": 20, "min_current_ratio": 5,
                "limit": 200},
    ).json()
    assert payload["total"] == 0
    assert payload["items"] == []


def test_tri_par_metrique_place_les_null_en_dernier_dans_les_deux_sens(client):
    """Une métrique absente n'est ni la plus petite ni la plus grande."""
    for order in ("desc", "asc"):
        payload = client.get(
            "/api/v1/screener",
            params={"sort": "roa", "order": order, "limit": 200},
        ).json()
        values = [item["roa"] for item in payload["items"]]
        renseignes = [v for v in values if v is not None]
        assert values[: len(renseignes)] == renseignes, "les null doivent finir la liste"
        assert renseignes == sorted(renseignes, reverse=(order == "desc"))


def test_tri_reste_deterministe_sur_les_ex_aequo(client):
    """Tiebreak `symbol` ASC : sans lui la pagination trouerait."""
    page1 = client.get(
        "/api/v1/screener", params={"sort": "roe", "limit": 10, "offset": 0}
    ).json()
    page2 = client.get(
        "/api/v1/screener", params={"sort": "roe", "limit": 10, "offset": 10}
    ).json()
    assert set(symbols(page1)) & set(symbols(page2)) == set()
    # Les ex aequo (tous à null) sont ordonnés par symbole.
    nulls = [i["symbol"] for i in page1["items"] + page2["items"] if i["roe"] is None]
    assert nulls == sorted(nulls)


def test_tri_inconnu_est_refuse_explicitement(client):
    response = client.get("/api/v1/screener", params={"sort": "market_cap"})
    assert response.status_code == 422
    assert "tri inconnu" in response.json()["detail"]


def test_reponse_porte_les_deux_snapshots_distincts(client):
    """Univers et bulk se rafraîchissent indépendamment — deux dates."""
    payload = client.get("/api/v1/screener", params={"limit": 1}).json()
    assert payload["snapshot_date"] == "2026-08-01"
    assert payload["metrics_snapshot_date"] == "2026-08-01"
    assert payload["metrics_source_snapshot"] == "2026-08-01"


def test_options_expose_les_bornes_observees_par_metrique(client):
    """Les SEIZE métriques servies, et l'histoire de ce test vaut la peine.

    Il épinglait NEUF métriques alors que la route en sert seize depuis la
    PR #113 (filtres de découverte : capitalisation en montant, Piotroski,
    Altman Z″, ROIC, dette/capitalisation, rendement du dividende, achats
    groupés d'initiés). Il n'a pas échoué pendant tout ce temps parce qu'il ne
    s'exécutait NULLE PART : il exige un vrai Postgres, le poste de travail n'en
    a pas, et la CI le sautait faute de `TEST_DATABASE_URL`.

    **Un test qui ne tourne pas ne protège rien, et il pourrit.** Celui-ci a
    échoué à la première seconde où un Postgres jetable est apparu en CI, et
    c'est la meilleure preuve que le service en valait la peine.

    La liste reste écrite à la main plutôt que dérivée de la route : la dériver
    ferait comparer la route à elle-même, et une métrique supprimée par erreur
    passerait sans bruit.
    """
    payload = client.get("/api/v1/screener/options").json()
    metrics = payload["metrics"]
    assert set(metrics) == {
        # Les neuf d'origine, adossées à `financial_metrics`.
        "roe", "roa", "net_margin", "operating_margin", "lt_debt_to_equity",
        "current_ratio", "revenue_cagr_3y", "revenue_cagr_5y",
        "net_income_cagr_3y",
        # Les sept de la PR #113, adossées à `discovery_metrics`.
        "market_cap_usd", "piotroski", "altman_z2", "roic",
        "debt_to_market_cap", "dividend_yield", "insider_buyers",
    }
    # `roa` est porté par 3 émetteurs de la fixture, `roe` par un seul.
    assert metrics["roa"]["count"] == 3
    assert metrics["roa"]["min"] == -2.0
    assert metrics["roa"]["max"] == 11.2
    assert metrics["roe"]["count"] == 1
    # Une métrique que personne ne porte s'annonce vide, pas à zéro.
    assert metrics["net_income_cagr_3y"]["count"] == 1


def test_options_ne_regresse_pas_sur_les_listes_categorielles(client):
    payload = client.get("/api/v1/screener/options").json()
    assert "Energy" in payload["sector"]
    assert "United States" in payload["country"]
    assert payload["source"] == "financedatabase"


# ---------------------------------------------------------------------------
# Screener : recherche de symbole (`q`)
# ---------------------------------------------------------------------------
#
# La fixture porte le cas multi-place en miniature : EOG Resources y occupe
# CINQ lignes — `EOG` (XNYS), `0IDR.L` (XLON), `EO5.F` (XFRA, place secondaire
# allemande), `EO5.DE` (XETR) et `EOG.MX` (XMEX). C'est exactement la forme qui
# rend `AIXTRON SE` sur dix-sept lignes dans l'univers réel.


def test_recherche_le_symbole_exact_arrive_en_premier(client):
    """Le problème n'est pas de trouver, c'est de trouver EN PREMIER."""
    payload = client.get("/api/v1/screener", params={"q": "EOG", "limit": 50}).json()
    assert symbols(payload)[0] == "EOG"


def test_recherche_les_deux_defauts_implicites_tombent(client):
    """Sans cette bascule, `q=EOG` ne rendrait que la ligne de New York.

    Les défauts `country=United States` et « places US » sont justes pour de la
    découverte sectorielle et faux pour une recherche : ils masqueraient les
    cotations étrangères du même émetteur, et le premier réflexe serait de
    conclure que le symbole n'existe pas.
    """
    trouves = set(symbols(client.get(
        "/api/v1/screener", params={"q": "EOG", "limit": 50}
    ).json()))
    assert {"EOG", "0IDR.L", "EO5.F", "EO5.DE", "EOG.MX"} <= trouves


def test_recherche_les_places_secondaires_allemandes_passent_apres(client):
    """`EO5.F` (Francfort) après `EO5.DE` (XETRA), à rang de pertinence égal.

    Déprioriser et non exclure : un porteur d'une ligne de Francfort doit
    pouvoir la trouver. Mesuré dans le brief Shariah, ces places pèsent 35 466
    lignes de l'univers — des doublons d'émetteurs, pas des titres nouveaux.
    """
    ordre = symbols(client.get(
        "/api/v1/screener", params={"q": "EO5", "limit": 50}
    ).json())
    assert ordre.index("EO5.DE") < ordre.index("EO5.F")


def test_recherche_le_symbole_le_plus_court_dabord(client):
    """La cotation principale porte presque toujours le code le plus simple."""
    ordre = symbols(client.get(
        "/api/v1/screener", params={"q": "NGL", "limit": 50}
    ).json())
    assert ordre[0] == "NGL"
    assert ordre.index("NGL") < ordre.index("NGL-PB")


def test_recherche_par_nom_et_casse_indifferente(client):
    """« aixtron » autant que « AIXA » : on cherche ce dont on se souvient."""
    minuscules = symbols(client.get(
        "/api/v1/screener", params={"q": "eog resources", "limit": 50}
    ).json())
    majuscules = symbols(client.get(
        "/api/v1/screener", params={"q": "EOG RESOURCES", "limit": 50}
    ).json())
    assert minuscules == majuscules
    assert "EOG" in minuscules


def test_recherche_un_nom_partiel_ramene_plusieurs_emetteurs(client):
    """Le terme peut être au milieu du nom : « Resources » n'est pas un préfixe."""
    trouves = set(symbols(client.get(
        "/api/v1/screener", params={"q": "Resources", "limit": 200}
    ).json()))
    assert {"EOG", "AR"} <= trouves


def test_recherche_un_prefixe_de_nom_passe_avant_un_nom_au_milieu(client):
    """« Antero » : les deux Antero avant tout titre qui ne fait que contenir
    le mot ailleurs."""
    items = client.get(
        "/api/v1/screener", params={"q": "Antero", "limit": 50}
    ).json()["items"]
    assert items, "la fixture porte deux émetteurs Antero"
    for item in items[:2]:
        assert item["name"].startswith("Antero")


def test_un_pourcent_saisi_est_cherche_LITTERALEMENT(client):
    """Un `%` tapé dans la barre ne doit pas devenir un joker.

    Ce n'est pas une injection — SQLAlchemy paramètre la valeur — c'est un
    joker involontaire, et il transformerait une recherche en dump : 54 lignes
    au lieu de 2 sur cette fixture.

    L'attendu n'est PAS « zéro résultat », et c'est ce test qui me l'a appris.
    La fixture porte deux préférentielles NGL dont le nom contient un vrai
    signe pourcent (« 9.00% Class B », « 9.625% Class C »). Un échappement qui
    marche les trouve — les rendre introuvables serait l'autre moitié du même
    défaut.
    """
    payload = client.get("/api/v1/screener", params={"q": "%", "limit": 200}).json()
    assert set(symbols(payload)) == {"NGL^B", "NGL^C"}

    # `_` est le joker « un caractère » de SQL : sans échappement, `_OG`
    # attraperait `EOG`. Aucun nom de la fixture ne porte de souligné.
    souligne = client.get("/api/v1/screener", params={"q": "_OG", "limit": 200}).json()
    assert souligne["total"] == 0


def test_un_terme_vide_rend_le_screener_a_ses_defauts(client):
    """Espaces seuls = pas de recherche : les défauts implicites reviennent."""
    sans = client.get("/api/v1/screener", params={"limit": 200}).json()
    vide = client.get("/api/v1/screener", params={"q": "   ", "limit": 200}).json()
    assert vide["total"] == sans["total"] == 33
    assert symbols(vide) == symbols(sans)


def test_un_filtre_explicite_sapplique_toujours_avec_q(client):
    """C'est le DÉFAUT qui tombe, pas la possibilité de filtrer."""
    xnys = client.get(
        "/api/v1/screener", params={"q": "EOG", "mic": "XNYS", "limit": 50}
    ).json()
    assert symbols(xnys) == ["EOG"]

    allemagne = client.get(
        "/api/v1/screener", params={"q": "EOG", "country": "Germany", "limit": 50}
    ).json()
    assert allemagne["total"] == 0


def test_un_tri_explicite_lemporte_sur_la_pertinence(client):
    """L'appelant a dit ce qu'il voulait ; le lui reprendre serait décider
    à sa place."""
    trie = client.get(
        "/api/v1/screener",
        params={"q": "EOG", "sort": "roe", "order": "desc", "limit": 50},
    ).json()
    assert symbols(trie)[0] == "EOG"  # seule ligne EOG porteuse d'un ROE
    roes = [i["roe"] for i in trie["items"] if i["roe"] is not None]
    assert roes == sorted(roes, reverse=True)


def test_la_pagination_reste_deterministe_sous_recherche(client):
    """Sans départage stable, deux pages se recouvriraient ou trouerait la liste."""
    page1 = symbols(client.get(
        "/api/v1/screener", params={"q": "e", "limit": 10, "offset": 0}
    ).json())
    page2 = symbols(client.get(
        "/api/v1/screener", params={"q": "e", "limit": 10, "offset": 10}
    ).json())
    complet = symbols(client.get(
        "/api/v1/screener", params={"q": "e", "limit": 20, "offset": 0}
    ).json())
    assert page1 + page2 == complet
    assert len(set(complet)) == len(complet)


def test_une_ligne_sans_nom_ne_fait_pas_tomber_la_recherche(client):
    """`KSMTU` porte un nom vide dans la fixture : le ILIKE sur `name` doit
    l'ignorer sans lever."""
    payload = client.get("/api/v1/screener", params={"q": "KSMTU", "limit": 50}).json()
    assert symbols(payload) == ["KSMTU"]


def test_un_terme_trop_long_est_refuse_avant_la_base(client):
    """Un symbole fait au plus 24 caractères : au-delà, rien à matcher."""
    reponse = client.get("/api/v1/screener", params={"q": "A" * 200, "limit": 50})
    assert reponse.status_code == 422


# ---------------------------------------------------------------------------
# Screener : `exchange` désigne une PLACE, donc il lève le défaut de place
# ---------------------------------------------------------------------------


def test_exchange_hors_us_ne_rend_plus_zero(client):
    """`exchange=LSE` rendait 0 : le défaut de MIC US survivait au paramètre.

    Dans la fixture, `0IDR.L` est la seule ligne `exchange=LSE` (`mic=XLON`,
    siège américain). La liste blanche par défaut étant disjointe de XLON, la
    requête rendait 0 — un zéro garanti par construction, qui se lit « il n'y a
    rien à Londres ».

    Mesuré en production le 2026-09-19 avant correctif : 0 ligne, alors que 3 391
    portent `exchange = 'LSE'`. Après : 533 avec le défaut de pays, 2 697 avec
    `country=all`.
    """
    payload = client.get(
        "/api/v1/screener", params={"exchange": "LSE", "limit": 200}
    ).json()
    assert payload["total"] == 1
    assert symbols(payload) == ["0IDR.L"]


def test_exchange_hors_us_avec_country_all_rend_toute_la_place(client):
    """Les deux axes se cumulent : la place par `exchange`, le siège par `country`."""
    payload = client.get(
        "/api/v1/screener",
        params={"exchange": "GER", "country": "all", "limit": 200},
    ).json()
    assert payload["total"] == 8
    assert "AIXA.DE" in symbols(payload)
    assert all(item["exchange"] == "GER" for item in payload["items"])


def test_exchange_seul_garde_le_defaut_de_pays(client):
    """Conséquence assumée : `exchange` lève le défaut de PLACE, pas celui de PAYS.

    `exchange=GER` rend la seule ligne XETRA de siège américain (`EO5.DE`), pas
    les huit. C'est exactement ce que rend `mic=XETR`, et c'est voulu : deux
    paramètres qui désignent la même chose ne doivent pas avoir deux portées.
    """
    payload = client.get(
        "/api/v1/screener", params={"exchange": "GER", "limit": 200}
    ).json()
    assert symbols(payload) == ["EO5.DE"]


def test_exchange_us_ne_regresse_pas(client):
    """Le correctif ne peut RIEN changer aux codes de places américaines.

    Un code `exchange` ne porte qu'un seul MIC (mesuré, zéro exception sur 84) :
    la clause de liste blanche était donc soit entièrement redondante — cas des
    codes US — soit entièrement excluante. `exchange=NYQ` rend 15 lignes avant
    comme après sur la fixture, 2 361 avant comme après en production.
    """
    payload = client.get(
        "/api/v1/screener", params={"exchange": "NYQ", "limit": 200}
    ).json()
    assert payload["total"] == 15
    assert all(item["mic"] == "XNYS" for item in payload["items"])


def test_exchange_atteint_lotc_comme_mic_le_faisait_deja(client):
    """`exchange=PNK` rend l'OTC, exactement comme `mic=OTCM`.

    Deux chemins vers le même périmètre, et c'est la preuve que la levée porte
    sur l'AXE et pas sur une place particulière.
    """
    par_exchange = client.get(
        "/api/v1/screener", params={"exchange": "PNK", "limit": 200}
    ).json()
    par_mic = client.get("/api/v1/screener", params={"mic": "OTCM"}).json()
    assert set(symbols(par_exchange)) == set(symbols(par_mic)) == {"ADNY", "AEDC", "AEGG"}


def test_exchange_all_ne_leve_aucun_defaut(client):
    """`all` neutralise SON filtre ; il ne redéfinit pas le périmètre par défaut."""
    avec_all = client.get(
        "/api/v1/screener", params={"exchange": "all", "limit": 200}
    ).json()
    defaut = client.get("/api/v1/screener", params={"limit": 200}).json()
    assert avec_all["total"] == defaut["total"] == 33


# ---------------------------------------------------------------------------
# Screener : COMBIEN la borne a écarté faute de métrique
# ---------------------------------------------------------------------------


def test_le_comptage_dit_combien_de_lignes_navaient_aucune_metrique(client):
    """Le chiffre qui manquait : la note disait que ça arrive, pas à quel point.

    Sur la fixture, le périmètre par défaut compte 33 lignes dont 11 n'ont de
    ligne NI dans `financial_metrics` NI dans `discovery_metrics`. `min_roe=0`
    rend 1 ligne (EOG) : sans le comptage, ce 1 sur 33 se lit « une seule société
    a un ROE positif », alors qu'un tiers du périmètre n'a pas pu être interrogé.

    Mesuré en production le 2026-09-19 sur le cas du brief : `country=Japan`
    compte 5 617 lignes vivantes, dont 5 586 sans aucune métrique — 99,4 %.
    """
    payload = client.get(
        "/api/v1/screener", params={"min_roe": 0, "limit": 200}
    ).json()
    assert payload["total"] == 1
    assert payload["financial_filters"]["rows_without_metrics_in_scope"] == 11
    assert payload["financial_filters"]["applied"] == ["min_roe"]


def test_le_comptage_porte_sur_le_perimetre_CATEGORIEL_et_pas_sur_le_total(client):
    """Le comptage ne bouge pas quand on serre la borne : il compte le périmètre.

    C'est la propriété qui le rend lisible. `min_roe=0` rend 1 ligne et
    `min_roe=99` en rend 0 ; les deux ont 11 lignes sans métrique, parce que
    l'absence de donnée ne dépend pas du seuil demandé. Un comptage qui suivrait
    le total serait un second total, pas une mesure de couverture.
    """
    large = client.get("/api/v1/screener", params={"min_roe": 0, "limit": 200}).json()
    serre = client.get("/api/v1/screener", params={"min_roe": 99, "limit": 200}).json()

    assert (large["total"], serre["total"]) == (1, 0)
    assert (
        large["financial_filters"]["rows_without_metrics_in_scope"]
        == serre["financial_filters"]["rows_without_metrics_in_scope"]
        == 11
    )

    # Et il SUIT le périmètre catégoriel : ajouter `sector=Energy` le fait
    # tomber de 11 à 7, parce que 7 des 11 lignes sans métrique sont classées
    # Energy. Un chiffre qui ne bougerait pas là serait un compteur global
    # déguisé en compteur de périmètre.
    sectoriel = client.get(
        "/api/v1/screener",
        params={"sector": "Energy", "min_roe": 0, "limit": 200},
    ).json()
    assert sectoriel["financial_filters"]["rows_without_metrics_in_scope"] == 7


def test_un_zero_de_couverture_se_distingue_dun_zero_de_critere(client):
    """DEUX zéros, deux causes, et c'est le champ qui les sépare.

    `country=Germany&mic=all&min_roe=0` rend 0 sur 7 lignes, dont **7** sans
    aucune métrique : le zéro est un zéro de COUVERTURE, la question n'a pas pu
    être posée. `min_roe=99` sur le périmètre US rend 0 sur 33 lignes dont 11
    sans métrique : là, 22 lignes ont été mesurées puis écartées sur leur mesure.
    Le même `total: 0` porte deux faits opposés.
    """
    couverture = client.get(
        "/api/v1/screener",
        params={"country": "Germany", "mic": "all", "min_roe": 0, "limit": 200},
    ).json()
    critere = client.get(
        "/api/v1/screener", params={"min_roe": 99, "limit": 200}
    ).json()

    assert couverture["total"] == critere["total"] == 0
    assert couverture["financial_filters"]["rows_without_metrics_in_scope"] == 7
    assert critere["financial_filters"]["rows_without_metrics_in_scope"] == 11


def test_le_comptage_est_null_sans_borne_active(client):
    """Sans borne, rien n'a été écarté faute de métrique — et rien n'est compté.

    `null` et pas `0` : zéro affirmerait qu'aucune ligne du périmètre n'est sans
    métrique, alors qu'il y en a 11 sur 33.
    """
    payload = client.get("/api/v1/screener", params={"limit": 200}).json()
    assert payload["total"] == 33
    assert payload["financial_filters"]["rows_without_metrics_in_scope"] is None
    assert payload["financial_filters"]["note"] is None


def test_le_total_est_inchange_par_larrivee_du_comptage(client):
    """Non-régression du total, sur toutes les bornes que la fixture exerce.

    Le comptage voyage dans la MÊME requête que le total, sous forme de
    `count(*) FILTER (WHERE …)`. Si cette réécriture changeait un seul total,
    c'est ici que ça se verrait — et en production les six périmètres mesurés
    rendent le même total avant et après.
    """
    cas = [
        ({"min_roe": 0}, 1),
        ({"max_lt_debt_to_equity": 0.5}, 1),
        ({"min_roa": 0}, 2),
        ({"min_market_cap": 50e9}, 7),
        ({"min_roe": 0, "min_roa": 0}, 1),
        ({"sector": "Energy", "min_roe": 0}, 1),
    ]
    for params, attendu in cas:
        payload = client.get(
            "/api/v1/screener", params={**params, "limit": 200}
        ).json()
        assert payload["total"] == attendu, params
        assert payload["total"] == len(payload["items"]), params
