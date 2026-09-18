"""Les filtres de découverte du screener, sans base et sans réseau.

Deux façons de tester une route qui parle à Postgres sans Postgres :

1. **compiler le SQL** que les constructeurs purs produisent et le lire. C'est
   ce qui vérifie qu'un filtre porte sur la bonne colonne, avec le bon sens de
   comparaison, et qu'une jointure ne devient pas un produit cartésien ;
2. **exercer les refus 422**, qui tombent AVANT tout accès à la session. La
   dépendance de base est remplacée par une doublure qui LÈVE si on l'utilise :
   un 422 servi après une requête ne serait plus un refus avant travail.

Les tests qui exigent un vrai Postgres vivent dans `test_universe_endpoints.py`
et se skippent sans `TEST_DATABASE_URL`. Ceux-ci tournent toujours.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.dialects import postgresql

from app.db.database import get_db
from app.db.models import DiscoveryMetrics, FinancialMetrics, Universe
from app.main import app
from app.routes import screener as route
from app.services.discovery_metrics import SIC_DIVISIONS


def sql(element) -> str:
    """Le SQL réellement émis, valeurs comprises, dialecte Postgres."""
    return str(
        element.compile(
            dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}
        )
    )


class _SessionThatMustNotBeUsed:
    """Doublure de session qui LÈVE au premier usage.

    Un 422 rendu après une requête serait un 422 tardif : la base aurait déjà
    travaillé. Cette doublure transforme cette nuance invisible en échec de
    test.
    """

    def __getattr__(self, name):  # noqa: ANN001, ANN204
        raise AssertionError(
            f"la session a été utilisée ({name}) alors que le refus doit "
            "tomber avant tout accès à la base"
        )


@pytest.fixture(scope="module")
def client():
    """UN seul client pour tout le module, et ce n'est pas une micro-optimisation.

    `TestClient(app)` joue le `lifespan` complet : instanciation des treize
    services, ouverture de leurs clients httpx, démarrage éventuel du
    préchauffage macro. Une fixture par test rejoue tout ça à chaque fois —
    mesuré, 107 s pour 32 tests contre 4 s ici. Un module de test lent finit
    par être exclu de la boucle courte, et un test qu'on ne lance plus ne
    protège plus rien.
    """
    async def _fake_db():
        yield _SessionThatMustNotBeUsed()

    app.dependency_overrides[get_db] = _fake_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.pop(get_db, None)


# ---------------------------------------------------------------------------
# La capitalisation est devenue un MONTANT
# ---------------------------------------------------------------------------


def test_the_market_cap_amount_and_the_market_cap_category_are_two_filters():
    """`market_cap` reste la CATÉGORIE ; `min/max_market_cap` est le montant.

    Les confondre était tout le problème : la catégorie ne publie aucune
    borne, donc « entre 2 et 10 Md$ » n'y est pas exprimable. La catégorie
    n'est pas retirée — elle couvre des lignes que le montant ne couvrira
    jamais (un émetteur sans dépôt XBRL n'a pas de nombre d'actions).
    """
    categorical = route.build_filters(
        sector=None, industry=None, country=None, exchange=None, mic="all",
        market_cap="Large Cap", include_delisted=True,
    )
    assert any("universe.market_cap" in sql(f) for f in categorical)

    amounts = route.build_metric_filters(
        {"min_market_cap": 2e9, "max_market_cap": 1e10}
    )
    rendered = " ".join(sql(f) for f in amounts)
    assert "discovery_metrics.market_cap >= 2000000000" in rendered
    assert "discovery_metrics.market_cap <= 10000000000" in rendered


def test_a_bound_of_none_produces_no_clause_at_all():
    """Un filtre non demandé ne doit pas devenir `IS NULL` ni `>= 0`."""
    assert route.build_metric_filters(
        {"min_market_cap": None, "max_dividend_yield": None, "min_piotroski": None}
    ) == []


def test_debt_to_market_cap_guards_against_division_by_zero():
    """Sans le `CASE`, Postgres LÈVE au milieu d'une requête de screening.

    Ce n'est pas du style : une capitalisation à zéro fait échouer la requête
    entière, donc un seul émetteur mal calculé rendrait le screener
    indisponible pour tous.
    """
    rendered = sql(route.DEBT_TO_MARKET_CAP)
    assert "CASE" in rendered
    assert "discovery_metrics.market_cap > 0" in rendered
    # Le `CAST(... AS FLOAT)` vient de SQLAlchemy : une division entière
    # tronquerait le ratio à 0 ou 1. On vérifie le numérateur, l'opérateur et
    # le dénominateur, pas la ponctuation exacte du dialecte.
    assert "THEN discovery_metrics.total_debt /" in rendered
    assert "discovery_metrics.market_cap AS FLOAT" in rendered


def test_debt_to_market_cap_is_filterable_and_sortable_under_the_same_expression():
    """Une seule expression pour filtrer et pour trier.

    Deux définitions du même ratio divergeraient sur le cas limite — la
    capitalisation nulle — sans qu'aucun test ne casse : la liste triée et la
    liste filtrée ne contiendraient pas les mêmes titres.
    """
    filtered = route.build_metric_filters({"max_debt_to_market_cap": 0.5})
    assert sql(route.DEBT_TO_MARKET_CAP) in sql(filtered[0])
    assert route.DISCOVERY_SORTABLE["debt_to_market_cap"] is route.DEBT_TO_MARKET_CAP


# ---------------------------------------------------------------------------
# `null` n'est pas `0` — le contrat du filtrage
# ---------------------------------------------------------------------------


def test_an_active_discovery_filter_uses_a_comparison_never_a_coalesce():
    """`NULL >= 3` vaut `UNKNOWN`, donc la ligne est écartée. C'est VOULU.

    Le jour où quelqu'un « corrige » ça avec un `COALESCE(dividend_yield, 0)`,
    toutes les sociétés qui ne distribuent pas entreraient dans « rendement au
    plus 3 % ». Ce test refuse ce correctif par avance.
    """
    for name, value in (
        ("min_dividend_yield", 3.0),
        ("max_dividend_yield", 8.0),
        ("min_piotroski", 7.0),
        ("min_altman_z2", 2.6),
        ("min_roic", 10.0),
        ("min_insider_buyers", 2.0),
        ("min_market_cap", 1e9),
    ):
        rendered = sql(route.build_metric_filters({name: value})[0])
        assert "coalesce" not in rendered.lower(), name
        assert "IS NULL" not in rendered, name


def test_min_and_max_map_to_the_right_direction():
    assert ">=" in sql(route.build_metric_filters({"min_roic": 10.0})[0])
    assert "<=" in sql(route.build_metric_filters({"max_roic": 40.0})[0])
    assert ">=" in sql(route.build_metric_filters({"min_market_cap": 1.0})[0])
    assert "<=" in sql(route.build_metric_filters({"max_market_cap": 1.0})[0])


def test_every_declared_bound_points_at_a_real_column():
    """Chaque borne exposée doit être branchée. Une borne orpheline serait un
    paramètre accepté qui ne filtre rien — le pire des faux verts."""
    for name, (column, comparison) in route._METRIC_BOUNDS.items():
        assert comparison in ("min", "max"), name
        assert sql(column), name
        assert name.startswith(("min_", "max_")), name


# ---------------------------------------------------------------------------
# Les deux jointures restent des LEFT JOIN
# ---------------------------------------------------------------------------


def test_the_discovery_join_is_a_left_join_with_an_explicit_from():
    """Deux LEFT JOIN, et un `select_from` explicite.

    Sans borne active sur les colonnes de découverte, la simple présence de la
    jointure ne doit retirer aucune ligne. Et laisser SQLAlchemy inférer le
    FROM depuis les colonnes produirait, avec trois tables, DEUX produits
    cartésiens — signalés en simple `SAWarning`, jamais en erreur.
    """
    statement = (
        select(Universe.symbol)
        .select_from(Universe)
        .outerjoin(FinancialMetrics, FinancialMetrics.symbol == Universe.symbol)
        .outerjoin(DiscoveryMetrics, DiscoveryMetrics.symbol == Universe.symbol)
    )
    rendered = sql(statement)
    assert rendered.count("LEFT OUTER JOIN") == 2
    assert "CROSS JOIN" not in rendered
    assert rendered.index("FROM universe") < rendered.index("LEFT OUTER JOIN")


def test_the_options_aggregates_are_split_per_table():
    """Les bornes des deux tables ne peuvent PAS être agrégées ensemble.

    Un `select(min(financial_metrics.roe), min(discovery_metrics.market_cap))`
    sans FROM explicite joint les deux tables en produit cartésien : 5 763 ×
    6 985 lignes, aucun `min` juste, aucune erreur levée.
    """
    assert set(route.SORTABLE_METRICS) & set(route.DISCOVERY_SORTABLE) == set()
    assert set(route.ALL_SORTABLE) == set(route.SORTABLE_METRICS) | set(
        route.DISCOVERY_SORTABLE
    )
    for column in route.SORTABLE_METRICS.values():
        assert "discovery_metrics" not in sql(column)
    for name, column in route.DISCOVERY_SORTABLE.items():
        assert "financial_metrics" not in sql(column), name


# ---------------------------------------------------------------------------
# Le SIC, à côté du GICS et jamais à sa place
# ---------------------------------------------------------------------------


def test_the_sic_filter_is_separate_from_the_sector_filter():
    """Le SIC est le classement du RÉGULATEUR, `sector` le GICS approximé par
    la communauté. Aucun ne remplace l'autre, donc chacun son paramètre."""
    filters = route.build_filters(
        sector="Technology", industry=None, country=None, exchange=None, mic="all",
        market_cap=None, include_delisted=True, sic=2834, sic_division="d",
    )
    rendered = " ".join(sql(f) for f in filters)
    assert "universe.sector = 'Technology'" in rendered
    assert "discovery_metrics.sic = 2834" in rendered
    # La division est normalisée en majuscule : `sic_division=d` doit marcher.
    assert "discovery_metrics.sic_division = 'D'" in rendered


def test_sic_zero_is_a_filter_and_not_an_absence():
    """`sic=0` est un entier, pas « pas de filtre ». Le test le fixe parce que
    `if sic:` — la faute naturelle — l'aurait avalé en silence."""
    filters = route.build_filters(
        sector=None, industry=None, country=None, exchange=None, mic="all",
        market_cap=None, include_delisted=True, sic=0,
    )
    assert any("discovery_metrics.sic = 0" in sql(f) for f in filters)


# ---------------------------------------------------------------------------
# 422 avant tout travail
# ---------------------------------------------------------------------------


def test_an_inverted_range_is_refused_rather_than_served_empty(client):
    """Zéro ligne serait une RÉPONSE, et une réponse fausse.

    `min_market_cap=1e10&max_market_cap=2e9` est du SQL valide qui ne matche
    rien. L'appelant lirait « aucune société entre 10 et 2 milliards », un
    fait, là où il a simplement échangé deux bornes.
    """
    response = client.get(
        "/api/v1/screener", params={"min_market_cap": 1e10, "max_market_cap": 2e9}
    )
    assert response.status_code == 422
    assert "fourchette inversée" in response.json()["detail"]


@pytest.mark.parametrize(
    "params",
    [
        {"min_dividend_yield": 8, "max_dividend_yield": 2},
        {"min_roic": 30, "max_roic": 10},
        {"min_roe": 40, "max_roe": 15},
        {"min_current_ratio": 3, "max_current_ratio": 1},
    ],
)
def test_every_pair_of_bounds_is_checked_not_only_the_new_one(client, params):
    """Les fourchettes ANCIENNES sont vérifiées aussi.

    `min_roe`/`max_roe` et `min_current_ratio`/`max_current_ratio` existaient
    avant ce chantier et servaient une liste vide sur une inversion. Ajouter
    la garde pour les seules bornes neuves aurait laissé deux pièges en place.
    """
    response = client.get("/api/v1/screener", params=params)
    assert response.status_code == 422


def test_equal_bounds_are_accepted(client):
    """`min == max` est une question légitime — « exactement 9 au Piotroski ».

    Elle ne doit pas tomber dans le refus d'inversion. Le test s'arrête au
    code : il ne peut pas aller plus loin sans base, et la doublure de session
    lèverait — ce qui est exactement ce qu'on veut vérifier (le refus ne
    s'applique pas).
    """
    with pytest.raises(AssertionError, match="la session a été utilisée"):
        client.get("/api/v1/screener", params={"min_roic": 10, "max_roic": 10})


def test_an_unknown_sic_division_is_refused_with_the_list(client):
    response = client.get("/api/v1/screener", params={"sic_division": "Z"})
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert "division SIC inconnue" in detail
    for _low, _high, letter, _label in SIC_DIVISIONS:
        assert letter in detail


def test_an_unknown_sort_is_refused_with_the_new_keys_listed(client):
    response = client.get("/api/v1/screener", params={"sort": "capitalisation"})
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert "market_cap_usd" in detail and "insider_buyers" in detail


def test_the_new_sort_keys_are_accepted(client):
    """Un tri neuf ne doit pas tomber dans le 422 de tri inconnu."""
    for key in route.DISCOVERY_SORTABLE:
        with pytest.raises(AssertionError, match="la session a été utilisée"):
            client.get("/api/v1/screener", params={"sort": key})


@pytest.mark.parametrize(
    "params",
    [
        {"min_piotroski": 10},  # le F-score va de 0 à 9
        {"min_piotroski": -1},
        {"min_market_cap": -1},
        {"min_dividend_yield": -1},
        {"min_insider_buyers": -1},
        {"sic": 10000},
        {"sic": -1},
    ],
)
def test_out_of_range_values_are_refused_by_the_schema(client, params):
    assert client.get("/api/v1/screener", params=params).status_code == 422


def test_insider_cluster_buys_refuses_an_impossible_buyer_count(client):
    assert (
        client.get(
            "/api/v1/screener/insider-cluster-buys", params={"min_buyers": 0}
        ).status_code
        == 422
    )
    assert (
        client.get(
            "/api/v1/screener/insider-cluster-buys", params={"sort": "nom"}
        ).status_code
        == 422
    )


# ---------------------------------------------------------------------------
# Le vocabulaire de la famille initiés
# ---------------------------------------------------------------------------


# Mots de JUGEMENT, jamais de mesure. La liste ne contient pas « recommandation »
# tout court, et c'est délibéré : la phrase servie dit « pas une recommandation ».
# Interdire le mot interdirait le démenti — et un test qui force à retirer le
# démenti ferait le contraire de ce qu'il protège.
FORBIDDEN_WORDS = (
    "nous recommandons", "il faut acheter", "signal d'achat", "opportunité",
    "sous-évalué", "surévalué", "bon marché", "à éviter", "conseil",
    "achetez", "vendez",
)


def test_the_insider_family_never_speaks_like_a_recommendation():
    """Une mesure, jamais un signal d'achat — même règle que `/insiders`.

    Le vocabulaire EST la garantie, comme pour les scores de qualité : c'est
    lui qu'on relit, pas le code. Un test qui l'épingle empêche la phrase de
    dériver au fil des reformulations.
    """
    from app.models.universe import INSIDER_CLUSTER_NOTICE

    lowered = INSIDER_CLUSTER_NOTICE.lower()
    for word in FORBIDDEN_WORDS:
        assert word not in lowered, word
    assert "mesure" in lowered
    assert "pas une recommandation" in lowered


def test_the_insider_route_names_its_window_in_the_response_model():
    """La fenêtre est OBLIGATOIRE dans la réponse.

    Le jeu trimestriel le plus récent au 2026-09-18 est `2026q1` : « récemment »
    veut dire janvier-mars 2026. Servir cette famille sans dater sa fenêtre
    serait la seule vraie façon de mentir ici.
    """
    from app.models.universe import InsiderClusterResponse

    for field in ("window_start", "window_end", "dataset", "notice", "min_buyers"):
        assert field in InsiderClusterResponse.model_fields, field


# ---------------------------------------------------------------------------
# Les quatre dates de snapshot
# ---------------------------------------------------------------------------


def test_the_response_carries_one_snapshot_date_per_ingestion_stage():
    """Quatre étapes, quatre dates. Les fondre ferait passer un jeu d'initiés
    vieux d'un trimestre pour aussi frais que le cours du jour."""
    from app.models.universe import ScreenerOptions, ScreenerResponse

    expected = {
        "snapshot_date",
        "metrics_snapshot_date",
        "market_snapshot_date",
        "quality_snapshot_date",
        "classification_snapshot_date",
        "insider_snapshot_date",
    }
    assert expected <= set(ScreenerResponse.model_fields)
    assert expected <= set(ScreenerOptions.model_fields)


def test_the_list_view_serves_the_amount_next_to_the_category():
    """Les deux capitalisations sont servies côte à côte, sous deux noms.

    `market_cap_usd` porte son unité dans son nom : aucun lecteur n'a à
    deviner si le nombre est en dollars ou en millions.
    """
    from app.models.universe import UniverseItem

    assert UniverseItem.model_fields["market_cap"].annotation == (str | None)
    assert UniverseItem.model_fields["market_cap_usd"].annotation == (float | None)
    labels = {getattr(c, "name", getattr(c, "key", None)) for c in route.DISCOVERY_LIST_COLUMNS}
    assert "market_cap_usd" in labels
    assert "debt_to_market_cap" in labels
    # `shares_basis` accompagne toujours le nombre d'actions : trois bases ne
    # mesurent pas la même chose, et la substitution silencieuse est le défaut
    # que `docs/relative-valuation.md` nomme.
    assert {"shares_outstanding", "shares_basis", "shares_as_of"} <= labels
    # `piotroski_criteria_evaluated` accompagne toujours le score.
    assert {"piotroski", "piotroski_criteria_evaluated"} <= labels


# ---------------------------------------------------------------------------
# L'univers des BORNES FINANCIÈRES n'est pas celui des filtres catégoriels
# ---------------------------------------------------------------------------


def test_the_financial_filter_universe_is_named_only_when_a_bound_is_active():
    """Un zéro hors US venait d'un univers, pas d'un seuil — et rien ne le disait.

    Mesuré le 2026-09-18 en base réelle : `country=all&mic=all` rend 102 268
    lignes et 117 pays ; la MÊME requête avec `min_roe=15` en rend 1 064, dont
    aucune à suffixe de place (MIC : BATS, XASE, XNAS, XNYS seulement).
    `country=Japan&mic=all&min_roe=15` rend 9 lignes, et les neuf cotent à New
    York. Un appelant sans cet avertissement conclut « aucune société
    japonaise ne franchit ce seuil » : c'est faux, elles n'entrent simplement
    pas dans `financial_metrics`.

    La note est ABSENTE sans borne active : sur une découverte purement
    catégorielle, la jointure ne retire rien et l'avertissement serait du bruit
    sur chaque réponse.
    """
    assert route.financial_filters_coverage([]) == {
        "applied": [],
        "universe": route.FINANCIAL_FILTERS_UNIVERSE,
        "note": None,
    }
    active = route.financial_filters_coverage(["min_roe"])
    assert active["applied"] == ["min_roe"]
    assert active["note"] == route.FINANCIAL_FILTERS_NOTE
    # La note DIT l'univers et DIT où aller pour un ratio hors US : un
    # avertissement qui ne donne pas la sortie ne laisse que le renoncement.
    assert "SEC" in active["note"]
    assert "fundamentals/long" in active["note"]


def test_the_coverage_block_is_part_of_the_served_contract():
    """Le champ est dans le modèle de réponse, pas seulement dans un helper.

    `/screener` est l'une des trois seules opérations de l'OpenAPI à porter un
    modèle Pydantic exploitable : un bloc servi hors modèle serait invisible
    pour tout consommateur qui lit le schéma.
    """
    from app.models.universe import ScreenerResponse

    assert "financial_filters" in ScreenerResponse.model_fields


def test_every_field_the_insider_model_promises_is_actually_selected():
    """Un champ déclaré et jamais demandé sort `null` sur TOUTES les lignes.

    C'est le défaut que ce test ferme : `market_cap_status` était dans
    `InsiderClusterItem` et absent du `select` de la route, donc servi vide
    y compris pour les émetteurs dont la capitalisation, elle, était servie.
    Un `null` uniforme ne se lit pas comme un oubli de requête — il se lit
    comme une donnée que la source n'a pas, et envoie chercher la panne à
    l'ingestion.

    Le test compare les DEUX listes plutôt qu'un champ : le prochain champ
    ajouté au modèle sans entrée dans les colonnes cassera ici, pas en
    production.
    """
    from app.models.universe import InsiderClusterItem

    served = {
        getattr(column, "name", getattr(column, "key", None))
        for column in route.INSIDER_CLUSTER_COLUMNS
    }
    promised = set(InsiderClusterItem.model_fields)
    # `insider_window_*` et `insider_dataset` sont servis à la fois par ligne
    # et en tête de réponse : la fenêtre borne le JEU, pas chaque titre.
    assert promised <= served, f"promis mais jamais demandé : {sorted(promised - served)}"
    assert "market_cap_status" in served
