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


def test_the_ff48_filter_reads_the_indexed_sic_column_by_ranges():
    """R62-1 : aucune colonne neuve, le filtre est un `BETWEEN` par plage.

    Insensible à la casse (`drugs`), et `sic` reste la seule colonne lue :
    une colonne `ff48` aurait exigé un `ALTER TABLE` à la main.
    """
    filters = route.build_filters(
        sector=None, industry=None, country=None, exchange=None, mic="all",
        market_cap=None, include_delisted=True, ff48="drugs",
    )
    rendered = " ".join(sql(f) for f in filters)
    assert "discovery_metrics.sic BETWEEN 2834 AND 2834" in rendered
    assert rendered.count("discovery_metrics.sic BETWEEN") == 6
    assert "ff48" not in rendered


def test_ff48_all_neutralises_the_filter():
    filters = route.build_filters(
        sector=None, industry=None, country=None, exchange=None, mic="all",
        market_cap=None, include_delisted=True, ff48="all",
    )
    assert not any("discovery_metrics.sic" in sql(f) for f in filters)


@pytest.mark.parametrize("value", ["Nope", "Other", "other"])
def test_an_unknown_ff48_or_the_catchall_is_refused_before_any_work(client, value):
    """Le fourre-tout « Other » de la source n'est pas une industrie filtrable."""
    response = client.get("/api/v1/screener", params={"ff48": value})
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert "industrie Fama-French inconnue" in detail
    assert "Drugs" in detail and "Whlsl" in detail
    assert "Other" not in detail.split("Valeurs acceptées")[1]


def test_a_known_ff48_is_accepted_whatever_the_case(client):
    with pytest.raises(AssertionError, match="la session a été utilisée"):
        client.get("/api/v1/screener", params={"ff48": "CHIPS"})


def test_each_row_carries_its_ff48_code_and_number_never_the_label():
    """Phase 0 C7 : 47 o par ligne avec code et numéro, 86 o avec le libellé."""
    assert route._with_ff48({"symbol": "LLY", "sic": 2834}) == {
        "symbol": "LLY", "sic": 2834, "ff48_number": 13, "ff48": "Drugs",
        # D262 : la grandeur de la capitalisation entre dans la ligne. Ici
        # aucune n'est servie, donc il n'y a aucune grandeur à nommer — et
        # `no_capitalisation` le dit plutôt que de supposer l'émetteur.
        "market_cap_basis": "no_capitalisation",
    }
    # Sans code SEC, ou dans le fourre-tout : `null`, jamais le voisin.
    assert route._with_ff48({"symbol": "X", "sic": None})["ff48"] is None
    assert route._with_ff48({"symbol": "Y", "sic": 4955})["ff48_number"] is None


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
        # DEUX univers depuis le 2026-09-19, et la liste est servie à côté du
        # code composite pour qu'un consommateur n'ait pas à découper une chaîne.
        # Elle ne dépend PAS de la borne : ce sont les univers que les bornes
        # peuvent lire, pas ceux que la requête a touchés.
        "universes": ["sec_xbrl_filers_us", "cvm_dfp_filers_br"],
        # Le comptage ajouté le 2026-09-19 suit la même règle que la note : il
        # ne dit quelque chose que quand une borne est active. `null` et pas `0`
        # — zéro affirmerait qu'aucune ligne du périmètre n'est sans métrique.
        "rows_without_metrics_in_scope": None,
        "note": None,
    }
    active = route.financial_filters_coverage(["min_roe"])
    assert active["applied"] == ["min_roe"]
    assert active["note"] == route.financial_filters_note(False)
    # La note DIT les univers et DIT où aller pour un ratio ailleurs : un
    # avertissement qui ne donne pas la sortie ne laisse que le renoncement.
    assert "SEC" in active["note"]
    assert "CVM" in active["note"]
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


# ---------------------------------------------------------------------------
# `exchange` et `mic` sont DEUX colonnes, et le défaut de place ne survit pas
# à une désignation de place explicite
# ---------------------------------------------------------------------------


def whitelist_clauses(filters) -> list[str]:
    """Les clauses qui portent la liste blanche de MIC américaine."""
    return [rendered for f in filters if "universe.mic IN" in (rendered := sql(f))]


def test_an_explicit_exchange_lifts_the_us_mic_default():
    """`exchange=LSE` rendait ZÉRO, et le zéro était garanti par construction.

    Mesuré sur la base de production le 2026-09-19 : 3 391 lignes portent
    `exchange = 'LSE'`, toutes avec `mic = 'XLON'`. La liste blanche par défaut
    (`XNYS, XNAS, XASE, ARCX, BATS`) est DISJOINTE de `XLON`, donc la
    conjonction ne pouvait rien rendre quoi que porte la base — un zéro qui ne
    mesure rien.

    Ce n'était pas le cas particulier de Londres : **77 des 84 codes
    `exchange`** rendaient 0 avec `exchange=` seul, soit **92 236 lignes
    vivantes** inatteignables. Les 7 qui marchaient sont exactement les codes des
    places américaines, pour lesquels la clause était redondante.

    La cause n'est donc ni la liste blanche (juste comme défaut), ni un défaut du
    filtre `exchange` (il compare la bonne colonne) : c'est qu'un défaut de PLACE
    survivait à une désignation de PLACE. `exchange` et `mic` nomment la même
    chose — 84 codes pour 71 MIC, et aucun code ne porte deux MIC.
    """
    filtres = route.build_filters(
        sector=None, industry=None, country=None, exchange="LSE", mic=None,
        market_cap=None, include_delisted=False,
    )
    rendu = " ".join(sql(f) for f in filtres)

    assert "universe.exchange = 'LSE'" in rendu
    assert whitelist_clauses(filtres) == [], (
        "le défaut de place a survécu à une désignation de place : "
        "c'est exactement le défaut mesuré"
    )


def test_a_us_exchange_code_cannot_regress_and_the_proof_is_structural():
    """Lever le défaut ne peut RIEN changer aux codes de places américaines.

    La non-régression est prouvée, pas relue : un code `exchange` ne portant
    qu'un seul MIC (mesuré, zéro exception sur 84), la clause de liste blanche
    est soit entièrement redondante — code d'une place US — soit entièrement
    excluante. La lever ne peut donc qu'ajouter des lignes aux codes non US.

    Vérifié par la route sur la base de production le 2026-09-19 :
    `exchange=NMS` rend 3 852 avant comme après, `exchange=NYQ` 2 361 avant comme
    après. Ce test verrouille la forme du SQL qui rend ça vrai.
    """
    filtres = route.build_filters(
        sector=None, industry=None, country=None, exchange="NMS", mic=None,
        market_cap=None, include_delisted=False,
    )
    rendu = " ".join(sql(f) for f in filtres)

    assert "universe.exchange = 'NMS'" in rendu
    # La clause retirée était redondante pour ce code : NMS n'existe que sous
    # XNAS, qui est dans la liste blanche. Aucune ligne ne peut donc entrer ni
    # sortir — et c'est pour ça qu'on peut la retirer sans arbitrage.
    assert "XNAS" in route.WHITELIST_MIC_US


def test_exchange_all_neutralises_its_own_filter_and_lifts_NOTHING():
    """`all` neutralise un filtre, il ne DÉSIGNE pas une place.

    La nuance n'est pas cosmétique : si `exchange=all` levait le défaut de place,
    écrire « toutes les places » ferait passer le screener de 7 309 lignes
    américaines à 102 268 lignes mondiales sans qu'aucun paramètre n'ait nommé
    une place. Le sentinel dit « ne filtre pas sur cet axe », pas « change le
    périmètre par défaut ».
    """
    filtres = route.build_filters(
        sector=None, industry=None, country=None, exchange="all", mic=None,
        market_cap=None, include_delisted=False,
    )
    rendu = " ".join(sql(f) for f in filtres)

    assert "universe.exchange" not in rendu
    assert len(whitelist_clauses(filtres)) == 1


def test_a_blank_venue_value_designates_NOTHING_on_either_column():
    """`exchange="   "` ne doit ni filtrer ni lever : ce n'est pas une place.

    `exchange=""` était déjà traité comme absent — une chaîne vide est falsy —
    mais `"   "` passait la garde et produisait `universe.exchange = ''`, soit un
    filtre sur « la place dont le code est vide » : zéro ligne, et rien pour le
    dire. Tant que le défaut de place s'appliquait par-dessus, ce zéro se
    confondait avec les 77 autres ; maintenant qu'un `exchange` explicite lève le
    défaut, il deviendrait un zéro qu'on attribuerait à la levée — donc au
    correctif.

    Deux valeurs qui veulent dire la même chose doivent se comporter pareil, et
    la même normalisation vaut pour `mic` : sinon les deux paramètres de la même
    colonne divergent sur le même caractère.
    """
    for blanc in ("", "   ", "\t"):
        par_exchange = route.build_filters(
            sector=None, industry=None, country=None, exchange=blanc, mic=None,
            market_cap=None, include_delisted=True,
        )
        par_mic = route.build_filters(
            sector=None, industry=None, country=None, exchange=None, mic=blanc,
            market_cap=None, include_delisted=True,
        )
        for filtres in (par_exchange, par_mic):
            rendu = " ".join(sql(f) for f in filtres)
            assert "= ''" not in rendu, f"{blanc!r} a produit un filtre sur le vide"
            # Et le défaut de place tient : une valeur blanche ne lève rien.
            assert len(whitelist_clauses(filtres)) == 1, blanc


def test_an_explicit_mic_still_wins_and_both_clauses_coexist():
    """Nommer les deux colonnes filtre sur les deux — l'une ne mange pas l'autre.

    `mic=XLON&exchange=IOB` est une question légitime et précise : XLON porte
    DEUX codes de place, `LSE` (3 391 lignes) et `IOB` (786), et l'appelant a le
    droit de ne vouloir que le second.
    """
    filtres = route.build_filters(
        sector=None, industry=None, country=None, exchange="IOB", mic="XLON",
        market_cap=None, include_delisted=False,
    )
    rendu = " ".join(sql(f) for f in filtres)

    assert "universe.mic = 'XLON'" in rendu
    assert "universe.exchange = 'IOB'" in rendu


def test_an_explicit_exchange_does_NOT_lift_the_country_default():
    """Chaque paramètre explicite lève le défaut de SON axe, pas des autres.

    Conséquence assumée et mesurée : `exchange=LSE` rend **533** lignes — des
    sociétés de siège américain cotées à Londres — et pas 2 697. C'est exactement
    ce que rend déjà `mic=XLON` (572, l'écart étant les 786 lignes `IOB` que
    XLON porte aussi). Faire lever les deux défauts par `exchange` l'aurait rendu
    plus permissif que `mic`, pour deux paramètres qui désignent la même chose.

    Tout Londres s'écrit `exchange=LSE&country=all`, et la description du
    paramètre le dit.
    """
    filtres = route.build_filters(
        sector=None, industry=None, country="United States", exchange="LSE",
        mic=None, market_cap=None, include_delisted=False,
    )
    rendu = " ".join(sql(f) for f in filtres)

    assert "universe.country = 'United States'" in rendu
    assert "universe.exchange = 'LSE'" in rendu


# ---------------------------------------------------------------------------
# Le chiffre qui manquait : COMBIEN la borne a écarté faute de donnée
# ---------------------------------------------------------------------------


class _CountingSession:
    """Session qui capture les requêtes et rend des comptes convenus.

    Elle sert à lire le SQL RÉELLEMENT émis par `count_total_and_scope` sans
    Postgres. Le NOMBRE de requêtes émises fait partie du contrat mesuré : une
    de plus, c'est un aller-retour de plus par appel de screener.
    """

    def __init__(self, total: int = 42, without: int = 5586) -> None:
        self.statements: list[str] = []
        self._total = total
        self._without = without

    async def execute(self, statement):  # noqa: ANN001, ANN202
        self.statements.append(sql(statement))
        total, without = self._total, self._without

        class _Row:
            pass

        row = _Row()
        row.total = total
        row.without_metrics = without

        class _Result:
            def one(self):  # noqa: ANN202
                return row

            def scalar_one(self):  # noqa: ANN202
                return total

            def first(self):  # noqa: ANN202
                # Les lecteurs de dates d'instantané appellent `first()`. La
                # doublure rend la MÊME forme que la vraie requête — quatre
                # dates plus le booléen qui fait basculer la note — parce
                # qu'une doublure d'une forme plus courte ne mesure plus la
                # requête qu'elle double. Les valeurs, elles, n'importent pas :
                # ce qui est vérifié ici est le NOMBRE de requêtes émises.
                return (None, None, None, None, False)

        return _Result()


def test_the_scope_count_rides_in_the_SAME_query_as_the_total():
    """UNE requête, deux `count(*) FILTER`, un seul parcours du périmètre.

    Le total et le comptage ont des sélectivités OPPOSÉES : le total part de
    l'index de la borne (≤ 6 989 lignes de `financial_metrics`), le comptage du
    parcours de `universe` (112 671 lignes, 187 Mo). Deux requêtes parcourent
    donc deux fois le périmètre et paient deux allers-retours. Mesuré sur la base
    de production le 2026-09-19, travail serveur ajouté au seul total :

    | périmètre | deux requêtes | une requête |
    |---|---:|---:|
    | défaut US + `min_roe=15` | +9,67 ms | +4,97 ms |
    | `country=Japan` + `min_roe=15` | +7,76 ms | +3,39 ms |
    | `country=all&mic=all` + `min_roe=15` | +41,33 ms | +38,63 ms |
    | `q=bank` + `min_roe=15` | +125,62 ms | **+51,24 ms** |

    Le pire cas est la recherche libre, parce que `name` n'est pas indexé : deux
    parcours séquentiels au lieu d'un doublent le poste dominant. C'est ce que ce
    test empêche de réintroduire par une « simplification » en deux requêtes.
    """
    import asyncio

    session = _CountingSession()
    categorical = route.build_filters(
        sector=None, industry=None, country="Japan", exchange=None, mic="all",
        market_cap=None, include_delisted=False,
    )
    metric_filters = route.build_metric_filters({"min_roe": 15.0})

    total, without = asyncio.run(
        route.count_total_and_scope(
            session, categorical=categorical, metric_filters=metric_filters
        )
    )

    assert (total, without) == (42, 5586)
    assert len(session.statements) == 1, session.statements
    rendu = session.statements[0]
    # Deux agrégats filtrés, et le PÉRIMÈTRE en WHERE : la borne ne doit pas
    # entrer dans le WHERE, sinon le comptage porterait sur les lignes déjà
    # écartées par la borne, c'est-à-dire sur l'ensemble vide.
    assert rendu.count("FILTER (WHERE") == 2, rendu
    # La borne interroge les DEUX tables de ratios depuis le 2026-09-19, sous la
    # priorité de ligne. Sans le garde `financial_metrics.symbol IS NULL`, une
    # ligne présente des deux côtés serait comptée sur un ratio qu'elle ne sert
    # pas.
    assert (
        "FILTER (WHERE financial_metrics.roe >= 15.0 OR "
        "financial_metrics.symbol IS NULL AND cvm_financial_metrics.roe >= 15.0)"
    ) in rendu
    assert "WHERE universe.delisted IS false AND universe.country = 'Japan'" in rendu
    # TROIS jointures, toutes en LEFT, et un seul FROM explicite.
    assert rendu.count("LEFT OUTER JOIN") == 3, rendu
    assert "CROSS JOIN" not in rendu


def test_the_count_asks_ALL_THREE_metric_tables_for_absence():
    """Une absence de métrique, c'est l'absence dans les TROIS tables.

    Les bornes de découverte (`min_market_cap`, `min_piotroski`, `min_altman_z2`,
    `min_roic`, `min_insider_*`) lisent `discovery_metrics`, les onze bornes de
    ratio lisent `financial_metrics` ET `cvm_financial_metrics`. Oublier la
    troisième compterait comme « sans métrique » 322 lignes brésiliennes qui
    portent désormais leurs neuf ratios — mesuré en production le 2026-09-19 sur
    `country=Brazil` : le compteur passe de 1 202 à 880.

    N'interroger qu'une table donnerait par ailleurs un compte juste aujourd'hui
    entre les deux tables SEC — les deux jeux de symboles sont identiques,
    6 989 lignes chacune — et faux le jour où les deux ingestions divergeront.
    S'appuyer sur l'égalité mesurée serait s'appuyer sur un invariant
    d'ingestion, pas sur le schéma.
    """
    rendu = sql(route.ABSENT_FROM_ALL_METRIC_TABLES)

    assert "financial_metrics.symbol IS NULL" in rendu
    assert "cvm_financial_metrics.symbol IS NULL" in rendu
    assert "discovery_metrics.symbol IS NULL" in rendu
    assert rendu.count(" AND ") == 2, rendu


def test_without_a_bound_the_query_is_EXACTLY_the_one_from_before():
    """Aucun octet de SQL en plus sur la découverte purement catégorielle.

    Deux raisons, et la seconde est la plus forte : le comptage coûte son
    parcours (jusqu'à 41 ms serveur sur l'univers entier), et sans borne active
    il répondrait à une question que personne n'a posée — aucune ligne n'a été
    écartée faute de métrique, puisque aucune métrique n'a été demandée.
    """
    import asyncio

    session = _CountingSession()
    categorical = route.build_filters(
        sector=None, industry=None, country="Japan", exchange=None, mic="all",
        market_cap=None, include_delisted=False,
    )

    total, without = asyncio.run(
        route.count_total_and_scope(
            session, categorical=categorical, metric_filters=[]
        )
    )

    assert without is None
    assert total == 42
    assert len(session.statements) == 1
    assert "FILTER" not in session.statements[0]


def test_the_served_field_is_null_and_not_zero_when_no_bound_is_active():
    """`null` ≠ `0`, et ici le zéro serait l'INVERSE de la vérité.

    Servir 0 se lirait « aucune ligne du périmètre n'est sans métrique », alors
    que sur le périmètre par défaut 2 032 lignes sur 7 309 n'en ont aucune
    (mesuré le 2026-09-19). Le champ ne dit quelque chose que quand une borne est
    active ; le reste du temps il dit qu'il n'a pas regardé.
    """
    sans_borne = route.financial_filters_coverage([])
    assert sans_borne["rows_without_metrics_in_scope"] is None
    assert sans_borne["note"] is None

    avec_borne = route.financial_filters_coverage(["min_roe"], 5586)
    assert avec_borne["rows_without_metrics_in_scope"] == 5586
    assert avec_borne["applied"] == ["min_roe"]


def test_the_block_keeps_its_keys_and_universe_changes_VALUE_not_NAME():
    """Le front lit ce bloc. Quatre clés gardent leur nom ; une change de VALEUR.

    `universe` passe de `sec_xbrl_filers_us` au code composite, et c'était le
    choix le moins mauvais. Le front l'affiche sous « univers réellement
    couvert » via une table de libellés : garder l'ancien code l'aurait laissé
    afficher « déposants XBRL à la SEC (émetteurs américains) » sur un screener
    qui couvre aussi le Brésil — une affirmation FAUSSE servie à l'utilisateur.
    Le code composite sort tel quel tant que le front ne l'a pas appris : moins
    lisible, jamais faux. C'est la règle d'`ECB_MAIN_RATE` — on corrige la
    donnée sous une clé stable plutôt que d'ajouter une clé juste à côté d'une
    fausse.

    `universes` est ADDITIF et porte la liste, pour qu'un consommateur n'ait pas
    à découper la chaîne composite.
    """
    bloc = route.financial_filters_coverage(["min_piotroski"], 880)

    assert set(bloc) == {
        "applied",
        "universe",
        "universes",
        "note",
        "rows_without_metrics_in_scope",
    }
    assert bloc["universe"] == route.FINANCIAL_FILTERS_UNIVERSE
    assert bloc["note"] == route.financial_filters_note(False)
    # Le code composite CONTIENT les deux codes élémentaires, donc un
    # consommateur qui teste `universe.startswith("sec_xbrl_filers_us")` ne
    # devient pas faux : il devient incomplet, ce qui est le but.
    assert bloc["universe"] == "sec_xbrl_filers_us_and_cvm_dfp_filers_br"
    assert bloc["universes"] == list(route.FINANCIAL_FILTERS_UNIVERSES)


def test_the_note_names_the_field_that_carries_the_number():
    """Une note qui dit « ça arrive » sans dire où lire à quel point est à moitié faite.

    Mesuré sur `country=Japan` : 5 586 lignes sur 5 617, soit **99,4 %**, sont
    sorties parce que la borne n'avait rien à leur appliquer. `min_piotroski=7`
    y rend 0 et `min_roe=15` y rend 9 : sans le nombre, les deux se lisent « le
    critère est rare au Japon », ce qui est faux.
    """
    # Les DEUX états de la note, parce qu'une phrase qui n'est vraie que dans
    # un des deux est une phrase qui deviendra fausse sans prévenir.
    for note in (route.financial_filters_note(False), route.financial_filters_note(True)):
        assert "rows_without_metrics_in_scope" in note
        # Et la note ne doit plus confondre les deux colonnes de place. Cette
        # exigence portait le relevé « 84 codes de place pour 71 MIC » ; il a
        # été RETIRÉ le 2026-10-10 parce qu'il était devenu FAUX (mesuré : 89
        # codes pour 77 MIC, l'amont ayant en prime renommé des places). Elle
        # porte donc maintenant sur l'INTENTION : la note renvoie à l'endpoint
        # qui COMPTE et ne fige aucun effectif.
        # `tests/test_universe_withdrawn.py` interdit leur retour.
        assert "84 codes de place pour 71 MIC" not in note
        assert "screener/options" in note


def test_every_active_bound_produces_exactly_one_clause():
    """L'invariant qui tient ensemble `applied` et le choix de la requête.

    `financial_filters_coverage` décide d'après `applied` (les bornes non nulles)
    et `count_total_and_scope` d'après `metric_filters` (les clauses produites).
    Les deux doivent être vides ensemble ou pleines ensemble, sans quoi on
    servirait un `rows_without_metrics_in_scope` calculé sur un périmètre qui
    n'est pas celui du total — ou l'inverse, un `null` alors que le comptage a
    été payé.
    """
    bornes = {
        "min_roe": 15.0,
        "max_roe": None,
        "min_piotroski": 7.0,
        "min_market_cap": 2e9,
        "max_debt_to_market_cap": None,
    }
    actives = [k for k, v in bornes.items() if v is not None]

    assert len(route.build_metric_filters(bornes)) == len(actives) == 3
    assert route.build_metric_filters({k: None for k in bornes}) == []


# ---------------------------------------------------------------------------
# La TROISIÈME source de ratios — la CVM brésilienne
# ---------------------------------------------------------------------------


def test_a_ratio_bound_asks_both_tables_under_a_ROW_LEVEL_guard():
    """La borne interroge les deux tables, et le garde dit laquelle compte.

    Sans le garde `financial_metrics.symbol IS NULL`, `or_(fm.roe >= v,
    cvm.roe >= v)` rendrait une ligne présente des DEUX côtés parce que son
    ratio brésilien franchit le seuil, alors qu'elle SERT son ratio SEC : la
    liste contiendrait un titre dont la valeur affichée ne satisfait pas le
    filtre. Invisible aujourd'hui — le recouvrement mesuré en production le
    2026-09-19 est de ZÉRO ligne — et indétectable demain.
    """
    rendu = sql(route.build_metric_filters({"min_roe": 15.0})[0])

    assert "financial_metrics.roe >= 15.0" in rendu
    assert "cvm_financial_metrics.roe >= 15.0" in rendu
    assert "financial_metrics.symbol IS NULL" in rendu
    assert " OR " in rendu
    # Et le sens de comparaison suit la borne, des deux côtés.
    plafond = sql(route.build_metric_filters({"max_current_ratio": 3.0})[0])
    assert "financial_metrics.current_ratio <= 3.0" in plafond
    assert "cvm_financial_metrics.current_ratio <= 3.0" in plafond


def test_the_or_form_is_EQUIVALENT_to_comparing_the_served_expression():
    """L'équivalence est le seul argument qui autorise la forme rapide.

    La forme évidente — comparer l'expression servie, donc un `CASE` — est
    logiquement identique et NON indexable. Mesuré en production le 2026-09-19,
    travail serveur de la requête d'items : `CASE` 14,60 ms contre `OR` 10,74 ms
    sur le défaut US, 9,26 contre 5,65 au Japon, 3,99 contre 2,72 sur le Brésil —
    de 13 à 39 % moins cher, sauf sur la recherche libre (49,45 contre 49,89) où
    le parcours séquentiel de `universe.name` domine.

    La forme `OR` écrit donc la règle de priorité une SECONDE fois, à côté du
    `CASE` de `served()`. C'est ce que ce test paie : deux écritures de la même
    règle divergeraient sur le cas limite — une ligne présente des deux côtés —
    sans qu'aucun autre test ne casse. L'équivalence est vérifiée sur la TABLE DE
    VÉRITÉ et non sur le SQL, parce que c'est le comportement qui doit coïncider,
    pas la syntaxe.
    """
    for served_value, sec_present, cvm_value, expected in (
        # (valeur servie, ligne SEC présente, valeur CVM, la borne passe-t-elle)
        (20.0, True, None, True),  # SEC seule, au-dessus
        (10.0, True, None, False),  # SEC seule, en dessous
        (None, True, 20.0, False),  # SEC présente mais nulle : la CVM ne prend PAS
        (20.0, False, 20.0, True),  # CVM seule, au-dessus
        (10.0, False, 10.0, False),  # CVM seule, en dessous
        (None, False, None, False),  # aucune des deux
    ):
        # Forme `CASE` : la ligne passe si la valeur SERVIE franchit le seuil.
        par_le_case = served_value is not None and served_value >= 15.0
        # Forme `OR` : première branche sur la valeur SEC, seconde gardée.
        sec_value = served_value if sec_present else None
        par_le_or = (sec_value is not None and sec_value >= 15.0) or (
            not sec_present and cvm_value is not None and cvm_value >= 15.0
        )
        assert par_le_case == par_le_or == expected, (served_value, sec_present)


def test_no_discovery_bound_ever_reaches_the_cvm_table():
    """Les onze bornes de découverte restent SEC, et ce n'est pas un oubli.

    `discovery_metrics` est bâtie sur les companyfacts et sur un cours yfinance :
    aucune ligne brésilienne n'y est, et aucune capitalisation brésilienne n'est
    calculée. Les brancher sur la CVM demanderait un nombre d'actions, que la
    Phase 0 a mesuré INEXPLOITABLE — 183 émetteurs sur 611 déclarent leur capital
    en milliers, sans rien qui les distingue.
    """
    for name in (
        "min_market_cap",
        "max_market_cap",
        "min_dividend_yield",
        "max_dividend_yield",
        "max_debt_to_market_cap",
        "min_piotroski",
        "min_altman_z2",
        "min_roic",
        "max_roic",
        "min_insider_buyers",
        "min_insider_buy_value",
    ):
        rendu = sql(route.build_metric_filters({name: 1.0})[0])
        assert "cvm_financial_metrics" not in rendu, name
        assert name not in route._RATIO_OF_BOUND, name


def test_every_ratio_bound_is_DERIVED_and_none_is_forgotten():
    """Les onze bornes de ratio sont dérivées du registre, pas réécrites.

    Une borne de ratio ajoutée au registre et oubliée dans la table de
    correspondance serait servie sur la seule table SEC — donc muette au Brésil —
    sans qu'aucun test de branchement ne s'en aperçoive : elle pointerait bien
    une colonne réelle.
    """
    assert len(route._RATIO_OF_BOUND) == 11
    assert set(route._RATIO_OF_BOUND.values()) == set(route.RATIO_NAMES)
    for bound, ratio in route._RATIO_OF_BOUND.items():
        assert route._METRIC_BOUNDS[bound][0] is route.SORTABLE_METRICS[ratio], bound


def test_a_served_row_never_blends_two_ratio_sources():
    """UNE ligne, UNE source, et la provenance est SERVIE.

    Un `coalesce(fm.roe, cvm.roe)` par colonne servirait, sur une ligne présente
    des deux côtés, un `roe` brésilien à côté d'un `current_ratio` américain sous
    une seule étiquette. Les deux référentiels n'ont pas les mêmes conventions —
    la CVM ne publie aucun « total du passif », son `sga` est scindé, son
    `goodwill` manque chez les banques — donc le mélange est exactement la fusion
    muette que le dépôt refuse.

    Le discriminant est la PRÉSENCE de la ligne SEC, identique pour les neuf
    ratios ET les deux dates d'exercice.
    """
    labels = [c.name for c in route.METRIC_LIST_COLUMNS]
    assert labels[-1] == "metrics_source"
    assert set(route.RATIO_NAMES) <= set(labels)
    assert {"fiscal_year", "fiscal_period_end"} <= set(labels)

    for column in route.METRIC_LIST_COLUMNS:
        if column.name == "metrics_source":
            continue
        rendu = sql(column)
        assert "CASE WHEN (financial_metrics.symbol IS NOT NULL)" in rendu, column.name
        assert "coalesce" not in rendu.lower(), column.name


def test_metrics_source_NAMES_the_table_and_is_null_when_there_is_none():
    """Un ratio sans provenance nommée est un ratio dont on ne sait rien.

    Un suffixe `.SA` est une place de COTATION, pas une source comptable : rien
    d'autre dans la ligne ne permettrait de savoir quel référentiel a produit un
    `roe` de 21,3 %. Et `null` quand la ligne n'a aucune métrique — la provenance
    est alors absente avec ce qu'elle qualifie, pas à sa place.
    """
    rendu = sql(route.METRICS_SOURCE)

    assert "'sec_xbrl'" in rendu
    assert "'cvm_dfp'" in rendu
    assert "ELSE NULL" in rendu
    # L'ordre est une PRIORITÉ : la SEC d'abord. L'inverse servirait un ratio
    # brésilien sur une ligne qui a aussi un dépôt SEC.
    assert rendu.index("'sec_xbrl'") < rendu.index("'cvm_dfp'")
    assert route.METRICS_SOURCE_SEC == "sec_xbrl"
    assert route.METRICS_SOURCE_CVM == "cvm_dfp"

    from app.models.universe import UniverseItem

    assert UniverseItem.model_fields["metrics_source"].annotation == (str | None)


def test_the_three_joins_are_LEFT_with_ONE_explicit_from():
    """Trois LEFT JOIN, un `select_from`, zéro produit cartésien.

    Avec trois tables jointes, laisser SQLAlchemy inférer le FROM depuis les
    colonnes ne produirait plus un produit cartésien mais TROIS : 112 688 ×
    6 989 × 512 × 6 989 lignes, signalées en simple `SAWarning`, sans qu'aucune
    requête n'échoue.
    """
    from app.db.models import CvmFinancialMetrics

    statement = (
        select(Universe.symbol)
        .select_from(Universe)
        .outerjoin(FinancialMetrics, route.METRICS_JOIN)
        .outerjoin(CvmFinancialMetrics, route.CVM_JOIN)
        .outerjoin(DiscoveryMetrics, route.DISCOVERY_JOIN)
    )
    rendu = sql(statement)

    assert rendu.count("LEFT OUTER JOIN") == 3
    assert "CROSS JOIN" not in rendu
    assert sql(route.CVM_JOIN) == "cvm_financial_metrics.symbol = universe.symbol"


def test_the_options_bounds_UNION_the_two_tables_and_keep_the_detail():
    """`/options` promet « les bornes réellement observées ». Deux tables, donc.

    Mesuré en production le 2026-09-19 : le `roa` minimal vaut −27 816 côté SEC
    et **−2 114 023** côté CVM. Un curseur calibré sur la première valeur ne peut
    pas atteindre des lignes que le screener, lui, rend — la promesse serait
    fausse, et pas d'un cheveu.

    `count_by_source` garde ce que la somme efface : un front peut dire
    « 6 040 lignes SEC et 509 brésiliennes » au lieu de « 6 549 » sans savoir de
    quoi elles sont faites.
    """
    sec = route.merge_bounds(None, -27815.8, 1613.0, 6040, "sec_xbrl_filers_us")
    assert sec.count_by_source == {"sec_xbrl_filers_us": 6040}

    both = route.merge_bounds(sec, -2114022.7, 986.9, 509, "cvm_dfp_filers_br")
    assert both.min == -2114022.7
    assert both.max == 1613.0
    assert both.count == 6549
    assert both.count_by_source == {
        "sec_xbrl_filers_us": 6040,
        "cvm_dfp_filers_br": 509,
    }


def test_a_table_with_no_value_on_a_ratio_does_not_pull_the_bound_to_zero():
    """Un `None` ne participe pas à l'union. Sinon un minimum tomberait à zéro.

    `null` ≠ `0`, y compris dans un agrégat : une table sans aucune valeur sur un
    ratio n'a pas observé zéro, elle n'a rien observé.
    """
    sec = route.merge_bounds(None, 2.0, 8.0, 12, "sec_xbrl_filers_us")
    vide = route.merge_bounds(sec, None, None, 0, "cvm_dfp_filers_br")

    assert (vide.min, vide.max) == (2.0, 8.0)
    assert vide.count == 12
    assert vide.count_by_source == {"sec_xbrl_filers_us": 12, "cvm_dfp_filers_br": 0}


def test_the_note_NAMES_what_a_brazil_screener_cannot_promise():
    """Une promesse imprécise ramène le zéro japonais sous une autre forme.

    Le zéro de `country=Japan` avait été mal nommé une première fois ; un
    screener « Brésil » qui porte les neuf ratios mais ni la capitalisation ni le
    Beneish doit le dire avant qu'on le découvre sur un total nul.
    """
    note = route.financial_filters_note(False)

    assert "metrics_source" in note
    assert "min_market_cap" in note
    assert "Beneish" in note
    assert "sga" in note
    # Et la limite du compteur, nommée plutôt que corrigée en silence.
    assert "rows_without_metrics_in_scope" in note
    assert "min_piotroski" in note
    # Les deux mesures qui prouvent que le zéro est levé.
    assert "121" in note
    assert "112" in note


def test_the_response_carries_the_two_cvm_dates_too():
    """Six dates de métriques, jamais fondues : deux cadences différentes.

    Le bulk SEC est trimestriel et manuel, la CVM semestrielle et planifiée
    (`0 3 1 6,12 *`). Les fondre ferait passer une CVM vieille de huit mois pour
    aussi fraîche qu'un bulk du trimestre — la faute exacte que
    `metrics_snapshot_date` a été créée pour éviter, un cran au-dessus.
    """
    from app.models.universe import ScreenerOptions, ScreenerResponse

    assert {"cvm_snapshot_date", "cvm_source_snapshot"} <= set(
        ScreenerResponse.model_fields
    )
    assert "cvm_snapshot_date" in ScreenerOptions.model_fields


def test_the_four_metric_dates_ride_in_ONE_query():
    """Une date de plus ne doit pas coûter un aller-retour de plus.

    Mesuré depuis ce poste vers Railway EU West, l'aller-retour vaut ~21 ms, soit
    plus que le travail serveur de la troisième jointure sur la plupart des
    périmètres : une seconde requête de dates aurait coûté, sur CHAQUE réponse du
    screener, borne active ou non, davantage que la fonctionnalité elle-même.
    Mesuré par la route, l'écart apparié est passé de +29,5 à −3,7 ms sur le
    témoin sans borne — c'est-à-dire dans le bruit.
    """
    import asyncio

    session = _CountingSession()
    result = asyncio.run(route.read_metrics_snapshot(session))

    assert len(session.statements) == 1, session.statements
    assert len(result) == 5  # quatre dates + le booléen de la note
    rendu = session.statements[0]
    assert "financial_metrics" in rendu
    assert "cvm_financial_metrics" in rendu
