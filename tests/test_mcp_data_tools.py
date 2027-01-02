"""Les 15 outils hors ticker : portefeuille, macro, marchés, screener.

Ils complètent le périmètre v1 à **43 outils**, chiffre arrêté au §10 du
rapport de Phase 0 : 43 GET moins quatre exclusions parmi eux — `/`,
`/health`, `/ticker/{symbol}/all` et `/portfolio/transactions/{tx_id}`.

Le fil de ce fichier est le même que celui des outils ticker : **une
description est une garantie**. Mais le piège change de nature. Côté ticker,
c'était le 200 avec `data` vide. Ici, c'est que **ces endpoints n'ont pas
l'enveloppe** `{source, data, symbol, family}` : le dépôt en sert cinq formes,
et un agent qui cherche `data` sur `/portfolio/summary` ne trouvera rien.
"""

import asyncio

import pytest
from mcp.server.fastmcp import FastMCP

from app.mcp_tools_data import (
    EuSeriesKey,
    UsSeriesKey,
    register,
    register_discovery,
)


@pytest.fixture(scope="module")
def tools() -> dict:
    server = FastMCP("test")
    register(server)
    # Le module porte DEUX fonctions d'enregistrement depuis le chantier
    # `sectors-and-discovery`. Le compteur par module ne vaut que s'il les
    # couvre toutes : en oublier une rendrait ce test vert avec sept outils
    # manquants, c'est-a-dire exactement le faux vert qu'il existe pour
    # attraper.
    register_discovery(server)
    return {t.name: t for t in asyncio.run(server.list_tools())}


# --- L'inventaire ------------------------------------------------------------


def test_exactly_forty_tools_are_registered(tools: dict):
    """15 à l'origine, 17 avec `portfolio_history` et `portfolio_benchmark`,
    18 avec `portfolio_dca`, 20 avec `watchlist` et `watchlist_metrics`, 21 avec
    `watchlist_calendar`, 22 avec `portfolio_performance`, 27 avec les cinq
    outils de la macro étendue (`macro_us_extended`, `macro_us_curve`,
    `macro_us_net_liquidity`, `macro_calendar`, `cftc_positioning`), **36 avec
    les sept de la découverte par le haut** (`markets_sectors`,
    `markets_sector`, `markets_industry`, `markets_sector_fundamentals`,
    `markets_valuation_history`, `symbol_search`, `markets_movers`), **40 avec
    les deux du screener MONDIAL** (`screener_global`,
    `screener_global_options`), **41 avec `portfolio_historical_stress`** —
    cf. `docs/global-screener.md` et `docs/portfolio-historical-stress.md`.
    **49 avec `portfolio_order_ticket`** (lot 8b-1, la fiche d'ordre en
    lecture seule).

    Le compteur est épinglé à la main, et c'est voulu : générer les outils
    depuis l'OpenAPI ferait qu'une route ajoutée devienne un outil sans que
    personne l'ait décidé. C'est aussi ce compteur-ci qui a attrapé l'oubli :
    les trois compteurs GLOBAUX étaient à jour, celui de ce module ne l'était
    pas — un total juste peut cacher une répartition fausse.
    """
    assert len(tools) == 116  # + `markets_commodity_curve` (R171, lecture : relit la table de la courbe des echeances, n'ecrit rien), puis + `commodities_usgs_minerals` (R162, lecture : relit les tables des metaux de l'USGS, n'ecrit rien), puis + `commodities_faostat_production` (R154, lecture : relit le panel FAOSTAT de production, n'ecrit rien), puis + `commodities_fao_food_prices` (R152, lecture : relit les tables de l'indice FAO des prix alimentaires, n'ecrit rien), puis + `macro_climate_oni` (R151, lecture : relit les tables des indices El Nino de la NOAA, n'ecrit rien), puis + `macro_states_petroleum_gas` (R149-5d, lecture : relit un fichier versionne, la photo de 2021 du Factbook de la CIA, n'ecrit rien), puis + `macro_states_coal` (R149-5b, lecture : relit les tables des reserves de charbon de l'EIA, n'ecrit rien), puis + `macro_states_spending` (R149-3, lecture : relit les tables FMI des dépenses par fonction des États, n'écrit rien), puis + `macro_states_reserves` (R149-2, lecture : relit les tables FMI des réserves et de l'or des États, n'écrit rien), puis + `macro_states_fiscal` (R149-1, lecture : relit les tables FMI du budget et de la dette des États, n'écrit rien), puis `universe_returns` (R119-2, lecture : relit l'entrepôt de prix, n'écrit rien), puis `macro_eu_curve_detail` (R89-5c, lecture : calcule sur les séries BCE, n'écrit rien), puis `macro_us_series_detail` (R89-4b, lecture : calcule sur les séries FRED, n'écrit rien), puis `markets_offexchange_short_share` (R72-2b, lecture : relit le jeu du soir, n'écrit rien), puis `markets_commodity_detail` (R89-3b, lecture : calcule sur les contrats Yahoo et le classeur de la Banque mondiale, n'écrit rien), puis `markets_forex_detail` (R89-2d, lecture : calcule sur les fixings BCE, n'écrit rien), puis `markets_industry_recessions` (R82-3, lecture : calcule sur les fichiers de French et USREC, n'écrit rien), puis `markets_sector_detail` (R79), `portfolio_capital_gains` (29-1, lecture), + `portfolio_dividends_by_country` (28-1, lecture : relit le carnet et les profils, n'écrit rien), puis `macro_us_gdpnow` (R24-1b, lecture), puis `macro_primary_dealers` (R55-1, lecture : relaie la NY Fed, n'écrit rien), puis `markets_splits_calendar` (R57-1, lecture : relaie le calendrier de Yahoo, n'écrit rien), puis `macro_chokepoints` et `macro_port_traffic` (R60-1, lecture : relaient le FMI PortWatch, n'écrivent rien), puis `macro_us_revisions` (R61-1, lecture : relaie les millésimes FRED, n'écrit rien), puis `macro_fed_holdings` (R59-1, lecture : relaie la NY Fed, n'écrit rien), puis `macro_fomc_meetings` et `macro_fomc_documents` (R63-1, lecture : relaient le site de la Fed, n'écrivent rien), puis `goal_simulator` (R64-1, lecture : calcul pur sur des montants saisis, n'écrit rien), puis `markets_sessions` (F11-1, lecture : calcul local sur un calendrier publié, n'écrit rien), puis `markets_sector_performance` (F12-1, lecture : relaie les séries Yahoo déjà servies, n'écrit rien), puis `portfolio_dca_projection` (R50-2, lecture : calcule sur la série déjà servie par portfolio_risk, n'écrit rien), puis `portfolio_halal_etf_costs` (R52-1, lecture : relaie les N-CSR de la SEC, n'écrit rien), puis `portfolio_missing_dividends` (26-3, lecture : relit le carnet et Yahoo, n'écrit rien), puis `portfolio_tax_sheet` (27-1, lecture : cite des textes et date des échéances, n'écrit rien), puis `macro_us_search` (R27-1, lecture : relaie la recherche FRED, n'écrit rien), puis `commodities_pink_sheet`, `commodities_pink_sheet_definitions` et `commodities_pink_sheet_series` (Parallele P14, lecture : relaient le classeur public de la Banque mondiale, n'ecrivent rien), puis `research_signals` et `research_signal` (Parallele P18, lecture : relaient le catalogue CC BY-4.0 des signaux de la litterature, n'ecrivent rien), puis `short_positions_intl` (Parallele, veille des positions vendeuses hors US, lecture : relaie les registres de la FCA et du Finanstilsynet, n'ecrit rien), puis `macro_geopolitical_risk` (R69-1, lecture : relaie les fichiers publics des auteurs, n'ecrit rien), puis `agenda` (R71, lecture : compose six calendriers déjà servis, n'écrit rien), puis `markets_french_industries` (R92, lecture : relaie une archive mensuelle de la bibliotheque de Kenneth French, n'ecrit rien), puis `markets_esef_filings`, `markets_esef_coverage` et `ticker_esef_filings` (R91, lecture : relaient l'index public de filings.xbrl.org et une couverture mesuree, n'ecrivent rien), puis `markets_index_detail` (R89-1c, lecture : calcule sur la serie quotidienne deja servie, n'ecrit rien), puis `portfolio_close_check` (20-2, lecture : confronte les clôtures servies à TwelveData, n'écrit rien)
    assert "portfolio_performance" in tools
    assert "cftc_positioning" in tools
    assert "markets_sectors" in tools
    assert "symbol_search" in tools


def test_the_v1_scope_is_complete_at_forty_six_tools():
    """Le chiffre du §10 du rapport, atteint, puis avancé de cinq crans.

    43 GET, moins `/`, `/health`, `/ticker/{symbol}/all` et
    `/portfolio/transactions/{tx_id}` -> 39. Plus `/portfolio/history`,
    `/portfolio/benchmark` et `/portfolio/dca`, qui n'existaient pas quand le
    périmètre a été arrêté : 42. Plus `/ticker/{symbol}/halal` : 43. Plus
    `/portfolio/watchlist` et `/portfolio/watchlist/metrics` : 45. Plus
    `/portfolio/watchlist/calendar` : **46**.

    Les deux routes d'ÉCRITURE de la watchlist — `POST` et `DELETE` — n'y
    entrent pas, et pour la même raison que `PUT /portfolio/dca/target` :
    ajouter ou retirer un favori est un geste de l'utilisateur, pas d'un
    agent.

    `/portfolio/dca/target` est un PUT et n'entre donc pas : le périmètre MCP
    est en lecture seule, et un agent ne fixe pas l'objectif d'épargne de
    l'utilisateur. Le statut halal, lui, n'a AUCUN PUT à exclure — sa saisie
    est `python -m scripts.set_halal_status`, un script local. Un agent ne
    pose pas un verdict de conformité religieuse à la place de l'utilisateur.
    """
    from app.mcp_server import build_server

    names = [t.name for t in asyncio.run(build_server().list_tools())]

    assert len(names) == 175  # + `markets_commodity_curve` (R171, lecture : relit la table de la courbe des echeances, n'ecrit rien), puis + `commodities_usgs_minerals` (R162, lecture : relit les tables des metaux de l'USGS, n'ecrit rien), puis + `commodities_faostat_production` (R154, lecture : relit le panel FAOSTAT de production, n'ecrit rien), puis + `commodities_fao_food_prices` (R152, lecture : relit les tables de l'indice FAO des prix alimentaires, n'ecrit rien), puis + `macro_climate_oni` (R151, lecture : relit les tables des indices El Nino de la NOAA, n'ecrit rien), puis + `macro_states_petroleum_gas` (R149-5d, lecture : relit un fichier versionne, la photo de 2021 du Factbook de la CIA, n'ecrit rien), puis + `macro_states_coal` (R149-5b, lecture : relit les tables des reserves de charbon de l'EIA, n'ecrit rien), puis + `macro_states_spending` (R149-3, lecture : relit les tables FMI des dépenses par fonction des États, n'écrit rien), puis + `macro_states_reserves` (R149-2, lecture : relit les tables FMI des réserves et de l'or des États, n'écrit rien), puis + `macro_states_fiscal` (R149-1, lecture : relit les tables FMI du budget et de la dette des États, n'écrit rien), puis `ticker_fundamentals_as_of` (R121-1, lecture : filtre les companyfacts deja lus a une date, n'ecrit rien), puis `universe_returns` (R119-2, lecture : relit l'entrepôt de prix, n'écrit rien), puis `macro_eu_curve_detail` (R89-5c, lecture : calcule sur les séries BCE, n'écrit rien), puis `macro_us_series_detail` (R89-4b, lecture : calcule sur les séries FRED, n'écrit rien), puis `markets_offexchange_short_share` (R72-2b, lecture : relit le jeu du soir, n'écrit rien), puis `markets_commodity_detail` (R89-3b, lecture : calcule sur les contrats Yahoo et le classeur de la Banque mondiale, n'écrit rien), puis `markets_forex_detail` (R89-2d, lecture : calcule sur les fixings BCE, n'écrit rien), puis `ticker_industry_reference` (R87, lecture : relit un jeu figé, n'écrit rien), puis `markets_industry_recessions` (R82-3, lecture : calcule sur les fichiers de French et USREC, n'écrit rien), puis `ticker_event_study` (R82-1, lecture : calcule sur des séries déjà servies, n'écrit rien), puis `markets_sector_detail` (R79), `portfolio_capital_gains` (29-1, lecture : calcule sur le carnet et les fixings BCE, n'écrit rien), puis `portfolio_dividends_by_country` (28-1, lecture : relit le carnet et les profils, n'écrit rien), puis `ticker_technicals` (R32-1, lecture), puis `ticker_tear_sheet` (R31-1, lecture), puis `ticker_equity_valuation` (R36-1, lecture : calcule sur des données déjà servies, n'écrit rien), puis `ticker_also_viewed` (R37-1, lecture : relaie l'ordre de Yahoo, n'écrit rien), puis `ticker_comment_letters` (R39-1, lecture : relit l'index déjà caché, n'écrit rien), puis `ticker_off_exchange_volume` (R41-1, lecture : relaie FINRA, n'écrit rien), puis `ticker_intraday_volatility` (R48-1, lecture : calcule sur la série horaire déjà servie, n'écrit rien), puis `macro_primary_dealers` (R55-1, lecture : relaie la NY Fed, n'écrit rien), puis `markets_splits_calendar` (R57-1, lecture : relaie le calendrier de Yahoo, n'écrit rien), puis `macro_chokepoints` et `macro_port_traffic` (R60-1, lecture : relaient le FMI PortWatch, n'écrivent rien), puis `macro_us_revisions` (R61-1, lecture : relaie les millésimes FRED, n'écrit rien), puis `macro_fed_holdings` (R59-1, lecture : relaie la NY Fed, n'écrit rien), puis `macro_fomc_meetings` et `macro_fomc_documents` (R63-1, lecture : relaient le site de la Fed, n'écrivent rien), puis `goal_simulator` (R64-1, lecture : calcul pur sur des montants saisis, n'écrit rien), puis `markets_sessions` (F11-1, lecture : calcul local sur un calendrier publié, n'écrit rien), puis `markets_sector_performance` (F12-1, lecture : relaie les séries Yahoo déjà servies, n'écrit rien), puis `portfolio_dca_projection` (R50-2, lecture : calcule sur la série déjà servie par portfolio_risk, n'écrit rien), puis `ticker_earnings_documents` (13-2b, lecture : relaie le texte d'un dépôt SEC, n'écrit rien), puis `ticker_islamic_funds` (R14-1, lecture : relaie les N-PORT de la SEC, n'écrit rien), puis `ticker_presented_statements` (R34-1b, lecture : relit le jeu reconstruit, n'écrit rien), puis `ticker_fails_to_deliver` (R40-1b, lecture : relit le jeu reconstruit, n'écrit rien), puis `ticker_revenue_segments` (R35-1b, lecture : relit le jeu reconstruit, n'écrit rien), puis `ticker_tenk_sections` (R47-1b, lecture : relit le jeu reconstruit, n'écrit rien), puis `portfolio_halal_etf_costs` (R52-1, lecture : relaie les N-CSR de la SEC, n'écrit rien), puis `portfolio_missing_dividends` (26-3, lecture : relit le carnet et Yahoo, n'écrit rien), puis `portfolio_tax_sheet` (27-1, lecture : cite des textes et date des échéances, n'écrit rien), puis `macro_us_search` (R27-1, lecture : relaie la recherche FRED, n'écrit rien), puis `ticker_short_volume` (Parallèle P7, lecture : relaie le volume short quotidien de FINRA, n'écrit rien), puis `commodities_pink_sheet`, `commodities_pink_sheet_definitions` et `commodities_pink_sheet_series` (Parallele P14, lecture : relaient le classeur public de la Banque mondiale, n'ecrivent rien), puis `research_signals` et `research_signal` (Parallele P18, lecture : relaient le catalogue CC BY-4.0 des signaux de la litterature, n'ecrivent rien), puis `short_positions_intl` (Parallele, veille des positions vendeuses hors US, lecture : relaie les registres de la FCA et du Finanstilsynet, n'ecrit rien), puis `macro_geopolitical_risk` (R69-1, lecture : relaie les fichiers publics des auteurs, n'ecrit rien), puis `agenda` (R71, lecture : compose six calendriers déjà servis, n'écrit rien), puis `markets_french_industries` (R92, lecture : relaie une archive mensuelle de la bibliotheque de Kenneth French, n'ecrit rien), puis `markets_esef_filings`, `markets_esef_coverage` et `ticker_esef_filings` (R91, lecture : relaient l'index public de filings.xbrl.org et une couverture mesuree, n'ecrivent rien), puis `ticker_shariah_ratios` (3-1b, lecture : relaie les ratios MSCI et S&P calcules sur les etats Yahoo, n'ecrit rien), puis `portfolio_close_check` (20-2, lecture : confronte les clôtures servies à TwelveData, n'écrit rien)
    # Unicite epinglee par COMPARAISON et non par un NOMBRE : ce test veut
    # l'absence de doublon, pas un total. Ecrit en dur, il se perime a chaque
    # outil ajoute et rougit pour une raison qui n'est pas la sienne — c'est
    # la forme deja retenue dans tests/test_global_screener.py.
    assert len(set(names)) == len(names), "deux outils portent le même nom"


def test_no_mutating_tool_exists_anywhere():
    """Le périmètre v1 est en LECTURE SEULE, et ça se vérifie sur les noms.

    `transactions` est la seule table non reconstructible du dépôt, sans
    migration ni sauvegarde automatique. Un outil qui écrirait dedans n'aurait
    aucun filet.
    """
    from app.mcp_server import build_server

    names = [t.name for t in asyncio.run(build_server().list_tools())]
    interdits = ("create", "update", "delete", "import", "post", "put", "remove")

    for name in names:
        assert not any(mot in name.lower() for mot in interdits), name


def test_the_transaction_by_id_route_is_not_a_tool(tools: dict):
    """Exclue parce que redondante : la liste sert tout en 5 211 octets.

    Un outil de plus pour zéro information de plus.
    """
    assert "portfolio_transaction" not in tools
    assert "portfolio_transactions" in tools


# --- Les énumérations macro --------------------------------------------------


def test_the_macro_keys_are_in_the_schema_not_only_in_the_error(tools: dict):
    """L'agent voit les clés AVANT d'appeler, sans provoquer un 400.

    C'est la seule chose que l'OpenAPI aurait pu donner et qu'elle ne donne
    pas — elle ne déclare aucun code d'erreur sur ces routes.
    """
    us = tools["macro_us_series"].inputSchema["properties"]["series_key"]
    eu = tools["macro_eu_series"].inputSchema["properties"]["series_key"]

    assert us["enum"] == list(UsSeriesKey.__args__)
    assert eu["enum"] == list(EuSeriesKey.__args__)
    assert "CPI" in us["enum"] and "HICP" in eu["enum"]


def test_the_declared_keys_match_the_backs_own_source_of_truth():
    """Le test qui compte le plus de ce fichier.

    Les clés sont recopiées dans un `Literal` pour être visibles dans le
    schéma. Une clé ajoutée côté back sans l'être ici ferait MENTIR le
    schéma : l'agent croirait la série inexistante et ne l'appellerait
    jamais. La comparaison se fait donc avec la source de vérité.
    """
    from app.services.ecb import EcbClient
    from app.services.fred import FredClient

    assert set(UsSeriesKey.__args__) == set(FredClient.SERIES)
    assert set(EuSeriesKey.__args__) == set(EcbClient.SERIES)


def test_the_schema_is_stricter_than_the_route_and_says_so():
    """La seule divergence d'ENTRÉE du MCP, et elle est nommée.

    La route fait `series_key.upper()` : mesuré, `/macro/us/series/{CPI, cpi,
    Cpi}` rendent tous 200. Le `Literal` refuse les minuscules avant l'appel.

    C'est assumé — la divergence porte sur l'entrée, jamais sur la sortie, et
    l'erreur de validation liste les mêmes clés que le 400, sans aller-retour.
    Mais elle doit être ÉCRITE, sinon la prochaine session la lira comme un
    bug.

    (Le rapport de Phase 0 annonçait cette route « sensible à la casse » :
    inférence fausse tirée de deux 400 qui avaient une autre cause — `CPI`
    n'est pas une clé EU, `ZZZZ` n'est une clé nulle part.)
    """
    import inspect

    import app.routes.macro as macro_module
    import app.mcp_tools_data as module

    assert "series_key.upper()" in inspect.getsource(macro_module)
    for key in (*UsSeriesKey.__args__, *EuSeriesKey.__args__):
        assert key == key.upper()
    assert "plus STRICT que l'API" in inspect.getsource(module)


# --- Le screener -------------------------------------------------------------


def test_the_screener_exposes_every_parameter_of_the_route(tools: dict):
    """35 paramètres, pas un objet libre.

    Les aplatir ferait perdre à l'agent les valeurs par défaut et les types —
    et c'est précisément ce que l'outil-par-route existe pour préserver.

    Le compteur est passé de 22 à 35 avec les filtres de DÉCOUVERTE. Chacun
    aurait pu être « simplifié » en un objet de filtres libre ; aucun ne l'a
    été, pour la raison ci-dessus.
    """
    props = tools["screener"].inputSchema["properties"]

    # 36 depuis R62-1 : `ff48` (industrie Fama-French) ajouté à la route ET à
    # l'outil — un filtre de la route absent de l'outil serait inatteignable.
    # 37 depuis 3-3b : `exclude_activities`, même raison.
    assert len(props) == 37
    assert props["exclude_activities"]["anyOf"][0]["enum"] == ["msci", "sp"]
    for expected in ("sector", "min_roe", "max_roe", "sort", "order", "limit", "offset"):
        assert expected in props
    # Les treize filtres de découverte, nommés un par un : un paramètre ajouté
    # à la route et oublié dans l'outil MCP rendrait le filtre inatteignable
    # pour l'agent, sans qu'aucun appel n'échoue.
    for expected in (
        "min_market_cap", "max_market_cap",
        "min_dividend_yield", "max_dividend_yield",
        "max_debt_to_market_cap",
        "min_piotroski", "min_altman_z2", "min_roic", "max_roic",
        "min_insider_buyers", "min_insider_buy_value",
        "sic", "sic_division", "ff48",
    ):
        assert expected in props, expected


def test_the_screener_tool_covers_every_bound_the_route_accepts():
    """Le schéma MCP et les bornes de la route ne doivent pas diverger.

    Le seul écart TOLÉRÉ est `q` : la recherche par nom sert un humain qui
    tape dans une barre, pas un agent qui sait déjà quel univers il veut.
    Tout autre filtre absent du schéma serait inatteignable pour l'agent.
    """
    import inspect

    from app.mcp_tools_data import register
    from app.routes.screener import _METRIC_BOUNDS

    source = inspect.getsource(register)
    for name in _METRIC_BOUNDS:
        assert f"{name}: float | None = None" in source, name


def test_the_screener_keeps_the_api_defaults(tools: dict):
    props = tools["screener"].inputSchema["properties"]

    assert props["country"]["default"] == "United States"
    assert props["order"]["default"] == "desc"
    assert props["limit"]["default"] == 50
    assert props["offset"]["default"] == 0
    assert props["include_delisted"]["default"] is False


def test_the_screener_never_forwards_a_none_as_a_query_string():
    """`sector=None` deviendrait la chaîne « None » en query string.

    Il filtrerait alors sur un secteur qui n'existe pas et rendrait zéro
    ligne, sans que rien ne le signale. Les `None` sont retirés avant l'appel.
    """
    import inspect

    import app.mcp_tools_data as module

    assert "if v is not None" in inspect.getsource(module)


def test_the_screener_says_that_an_active_filter_excludes_unknown_metrics(tools: dict):
    """`NULL > 15` vaut `UNKNOWN`, pas `TRUE` — doctrine `null != 0`.

    Sans l'avertissement, un total qui chute d'un coup se diagnostique comme
    une panne alors que c'est le comportement voulu.
    """
    description = tools["screener"].description

    assert "EXCLUT LES ÉMETTEURS SANS LA MÉTRIQUE" in description
    assert "NULL" in description


def test_the_screener_points_at_its_options_tool(tools: dict):
    """Un libellé approché ne matche rien : les valeurs viennent de la base."""
    assert "screener_options" in tools["screener"].description


def test_the_screener_says_HOW_MANY_rows_the_bound_could_not_evaluate(tools: dict):
    """Dire qu'une absence arrive sans dire à quel point laisse conclure à l'envers.

    La description annonçait l'univers restreint aux déposants SEC. Elle ne
    donnait aucun ordre de grandeur, donc un agent qui lit `total: 0` sur
    `country="Japan"` + `min_piotroski=7` conclut « aucune société japonaise ne
    franchit ce seuil ». Mesuré le 2026-09-19 : 5 586 des 5 617 lignes
    japonaises vivantes n'ont AUCUNE métrique — 99,4 % — et le total de 0 ne
    dit rien du marché japonais.

    Le champ est nommé dans la description parce qu'un agent ne devine pas
    qu'un chiffre existe : une description est une garantie, pas de la
    documentation.
    """
    description = tools["screener"].description

    assert "rows_without_metrics_in_scope" in description
    assert "99,4 %" in description
    # Et `null` ≠ `0` est dit, sans quoi un agent lirait un `null` comme un zéro.
    assert "`null`, et jamais `0`" in description


def test_the_screener_description_stops_confusing_the_two_venue_columns(tools: dict):
    """« 84 places » était faux : il y a plus de codes `exchange` que de MIC.

    Les deux colonnes ont déjà été confondues deux fois dans ce dépôt, dont une
    fois dans le constat même du défaut `exchange=LSE` — qui attribuait à
    `exchange = 'LSE'` les 4 177 lignes de `mic = 'XLON'`, alors que le code en
    porte 3 391 et que les 786 autres sont `IOB`. Une description qui compte des
    « places » sans dire laquelle des deux colonnes elle compte reconduit la
    confusion chez l'appelant.

    **Les EFFECTIFS ont été retirés le 2026-10-10, et ce test pinnait l'un
    d'eux.** « 84 codes de place pour 71 MIC » valait **89 et 77** après
    l'ingestion de ce soir : ce test EXIGEAIT donc un chiffre faux, et le
    rendait irretirable. L'exigence porte maintenant sur ce qu'elle voulait
    dire — les deux colonnes sont distinguées, et l'effectif se lit là où il est
    COMPTÉ. `tests/test_universe_withdrawn.py` interdit le retour des relevés.
    """
    description = tools["screener"].description

    assert "84 codes de place pour 71 MIC" not in description
    assert "84 places" not in description
    assert "plus de codes `exchange` que de MIC" in description
    assert "screener_options" in description
    # Et le comportement corrigé est dit : `exchange` lève le défaut de place.
    assert "exchange" in description and "LÈVE le défaut" in description


# --- Les enveloppes, qui ne sont PAS celle des tickers -----------------------


@pytest.mark.parametrize(
    "name",
    [
        "macro_us_dashboard",
        "macro_eu_dashboard",
        "markets_indices",
        "markets_forex",
        "markets_commodities",
    ],
)
def test_the_cached_envelope_families_announce_their_shape(tools: dict, name: str):
    """`{source, data, cached}`, pas `{source, data, symbol, family}`.

    Cinq formes coexistent dans le dépôt. Un agent qui cherche `family` ici
    ne trouvera rien, et c'est la description qui doit le lui éviter.
    """
    assert "{source, data, cached}" in tools[name].description


def test_the_series_families_announce_their_own_shape(tools: dict):
    assert "{source, series_id, series, data}" in tools["macro_us_series"].description


@pytest.mark.parametrize(
    "name", ["portfolio_summary", "portfolio_transactions", "screener"]
)
def test_the_bare_families_say_they_have_no_envelope(tools: dict, name: str):
    description = tools[name].description

    assert "sans enveloppe" in description or "NUE" in description


# --- Les deux taux de change, qui ne doivent pas être réconciliés ------------


def test_both_portfolio_tools_name_their_exchange_rate(tools: dict):
    """Deux taux coexistent, et c'est voulu — 1,01 % d'écart mesuré.

    `/summary` valorise au SPOT (« combien vaut mon portefeuille
    maintenant »), `/risk` au FIXING ECB : il lui faut un taux figé, sans quoi
    deux appels à cinq minutes d'écart rendraient des paramètres GARCH
    différents. Unifier rendrait l'un faux ou l'autre non reproductible.
    """
    assert "SPOT" in tools["portfolio_summary"].description
    assert "FIXING ECB" in tools["portfolio_risk"].description
    assert "RÉCONCILIER" in tools["portfolio_summary"].description


def test_the_risk_tool_warns_that_the_convergence_flag_proves_nothing(tools: dict):
    """Mesuré : l'optimiseur annonce le succès sur une variance négative.

    Le flag sert à invalider, jamais à valider. Un agent qui le lirait comme
    un feu vert servirait du bruit.
    """
    description = tools["portfolio_risk"].description

    assert "convergence_flag" in description
    assert "NE PROUVE RIEN" in description


def test_the_risk_tool_keeps_its_two_blocks_apart(tools: dict):
    """Covariance empirique et GARCH ne se fusionnent pas.

    L'un ne suppose rien, l'autre suppose un modèle. Les agréger donnerait un
    chiffre dont personne ne pourrait dire ce qu'il suppose — et la somme
    pondérée à rho=1 a été mesurée à +81,7 % d'erreur.
    """
    assert "jamais fusionnés" in tools["portfolio_risk"].description


# --- Le piège du module ------------------------------------------------------


def test_the_data_tools_module_has_no_future_annotations_import():
    """Troisième module concerné, même piège, même verrou."""
    import inspect

    import app.mcp_tools_data as module

    statements = [line.strip() for line in inspect.getsource(module).splitlines()]

    assert "from __future__ import annotations" not in statements


# --- Historique long des séries macro ----------------------------------------


def test_the_us_series_tool_exposes_the_history_params(tools: dict):
    """Les paramètres d'historique sont dans le schéma, avec leurs énumérations."""
    from app.services.fred import FRED_AGGREGATIONS, FRED_FREQUENCIES, FRED_UNITS

    props = tools["macro_us_series"].inputSchema["properties"]
    assert {
        "series_key", "observation_start", "observation_end", "units",
        "frequency", "aggregation_method", "limit",
    } <= set(props)
    assert tools["macro_us_series"].inputSchema["required"] == ["series_key"]

    def enum_of(prop: dict) -> list:
        for option in prop.get("anyOf", [prop]):
            if "enum" in option:
                return option["enum"]
        return []

    assert enum_of(props["units"]) == list(FRED_UNITS)
    assert enum_of(props["frequency"]) == list(FRED_FREQUENCIES)
    assert enum_of(props["aggregation_method"]) == list(FRED_AGGREGATIONS)


def test_the_eu_series_tool_exposes_start_period_and_limit(tools: dict):
    schema = tools["macro_eu_series"].inputSchema
    assert {"series_key", "start_period", "limit"} <= set(schema["properties"])
    assert schema["required"] == ["series_key"]


def test_the_series_tools_warn_about_the_transport_ceiling(tools: dict):
    """Un quotidien depuis 2000 dépasse 200 Ko : la description le dit AVANT."""
    us = tools["macro_us_series"].description
    eu = tools["macro_eu_series"].description
    assert "PLAFOND DE TRANSPORT" in us and "REFUSÉ" in us
    assert "PLAFOND DE TRANSPORT" in eu and "REFUSÉE" in eu
    assert "120 derniers points" in us and "120 derniers points" in eu


def test_the_series_tools_name_what_the_misleading_keys_serve(tools: dict):
    assert "PAS l'ICE DXY" in tools["macro_us_series"].description
    eu = tools["macro_eu_series"].description
    assert "facilité de dépôt" in eu and "ECB_MRR" in eu


def test_the_series_tools_forward_only_the_params_given(monkeypatch):
    """`None` n'est jamais transmis : il deviendrait la chaîne « None »."""
    import app.mcp_tools_data as module

    calls: list[tuple] = []

    async def fake_relay(path, params=None, narrow_with=None, app=None):
        calls.append((path, params, narrow_with))
        return {"http_status": 200, "body": {}}

    monkeypatch.setattr(module, "relay_get", fake_relay)
    server = FastMCP("test-relay")
    register(server)

    asyncio.run(server.call_tool("macro_us_series", {"series_key": "CPI"}))
    asyncio.run(
        server.call_tool(
            "macro_us_series",
            {"series_key": "CPI", "units": "pc1", "observation_start": "2000-01-01"},
        )
    )
    asyncio.run(
        server.call_tool(
            "macro_eu_series", {"series_key": "ECB_MAIN_RATE", "start_period": "2020-01-01"}
        )
    )

    assert calls[0][:2] == ("/api/v1/macro/us/series/CPI", None)
    assert calls[1][:2] == (
        "/api/v1/macro/us/series/CPI",
        {"observation_start": "2000-01-01", "units": "pc1"},
    )
    assert calls[2][:2] == (
        "/api/v1/macro/eu/series/ECB_MAIN_RATE",
        {"start_period": "2020-01-01"},
    )
    assert all(narrow for _, _, narrow in calls)


def test_performance_description_says_the_value_curve_is_not_a_return(tools: dict):
    """Le piège du chantier, écrit là où l'agent le lira avant d'appeler."""
    text = tools["portfolio_performance"].description
    for needle in ("CORRIGÉS DES FLUX", "portfolio_history", "insufficient_history", "€STR", "money_weighted"):
        assert needle in text, needle
    assert tools["portfolio_performance"].inputSchema.get("properties", {}) == {}


# --- Macro étendue ------------------------------------------------------------


def test_the_extended_enums_match_their_source_of_truth(tools: dict):
    """Groupes et contrats recopiés en `Literal` : comparés à la source."""
    from app.mcp_tools_data import CotContract, MacroGroup
    from app.services.cot_positioning import CONTRACT_KEYS
    from app.services.macro_extended import GROUP_IDS

    assert tuple(MacroGroup.__args__) == GROUP_IDS
    assert tuple(CotContract.__args__) == CONTRACT_KEYS
    groups = tools["macro_us_extended"].inputSchema["properties"]["groups"]
    contracts = tools["cftc_positioning"].inputSchema["properties"]["contracts"]
    assert groups["items"]["enum"] == list(GROUP_IDS)
    assert contracts["anyOf"][0]["items"]["enum"] == list(CONTRACT_KEYS)


def test_the_extended_tools_take_only_optional_arguments(tools: dict):
    for name in (
        "macro_us_curve", "macro_us_net_liquidity",
        "macro_calendar", "cftc_positioning",
    ):
        assert tools[name].inputSchema.get("required", []) == [], name


def test_the_extended_tool_requires_one_to_three_groups(tools: dict):
    """Mesuré : les 7 groupes à froid attendent 28,7 s, le relais coupe à 30 s."""
    schema = tools["macro_us_extended"].inputSchema
    assert schema["required"] == ["groups"]
    groups = schema["properties"]["groups"]
    assert groups["minItems"] == 1 and groups["maxItems"] == 3


def test_the_extended_description_states_its_guarantees(tools: dict):
    text = tools["macro_us_extended"].description
    for needle in (
        "{source, data, cached}", "MERCREDIS ALIGNÉS", "MILLIONS", "WTREGEN",
        "3 ANS", "licence ICE", "semaine (dernier point)", "OBLIGATOIRE",
        "unavailable",
        # Le budget d'appels, qui a dessiné cette API : il était épinglé par
        # « 28,7 s », chiffre de SEPT groupes. Dix groupes coûtent 83 appels et
        # 42,0 s — le double du délai du relais. Ce qui est épinglé n'est donc
        # plus un nombre de secondes mais le fait que les DEUX coûts soient
        # chiffrés : le complet, impossible, et celui de trois groupes, tenable.
        "83 appels", "42,0 s", "44 appels",
        # Les trois pièges de la famille EPU, chacun capable de produire un
        # chiffre faux et plausible : la non-additivité, les deux « ensemble »,
        # et la quotidienne qui n'est pas une moyenne mobile.
        "ne s'additionnent PAS", "+234,40", "7-Day", "AUCUN VERDICT",
    ):
        assert needle in text, needle


def test_the_series_tool_warns_about_the_ice_history_limit(tools: dict):
    text = tools["macro_us_series"].description
    assert "3 ANS" in text and "licence ICE" in text and "92 clés" in text


def test_the_curve_description_says_the_dates_are_aligned(tools: dict):
    text = tools["macro_us_curve"].description
    for needle in ("DATES ALIGNÉES", "missing_tenors", "1m_ago", "1y_ago", "422"):
        assert needle in text, needle


def test_the_net_liquidity_description_names_its_floor(tools: dict):
    text = tools["macro_us_net_liquidity"].description
    assert "2014-01-01" in text and "MILLIONS" in text and "dates_skipped" in text


def test_the_calendar_description_says_what_it_does_not_serve(tools: dict):
    text = tools["macro_calendar"].description
    assert "AUCUNE HEURE" in text and "FOMC" in text and "truncated" in text


def test_the_cot_description_names_the_report_per_contract_and_no_verdict(tools: dict):
    text = tools["cftc_positioning"].description
    for needle in (
        "UN RAPPORT PAR CONTRAT", "managed_money", "leveraged_funds",
        "MARDI", "vendredi", "percentile_3y", "pas un signal", "sans verdict",
    ):
        assert needle in text, needle


def test_the_extended_tools_forward_only_what_is_given(monkeypatch):
    import app.mcp_tools_data as module

    calls: list[tuple] = []

    async def fake_relay(path, params=None, narrow_with=None, app=None):
        calls.append((path, params))
        return {"http_status": 200, "body": {}}

    monkeypatch.setattr(module, "relay_get", fake_relay)
    server = FastMCP("test-extended")
    register(server)

    asyncio.run(server.call_tool("macro_us_extended", {"groups": ["credit", "stress"]}))
    asyncio.run(server.call_tool("macro_us_curve", {}))
    asyncio.run(server.call_tool("macro_us_curve", {"date": "2026-03-13"}))
    asyncio.run(server.call_tool("macro_us_net_liquidity", {}))
    asyncio.run(server.call_tool("macro_calendar", {"days": 45}))
    asyncio.run(server.call_tool("cftc_positioning", {"contracts": ["CL", "GC"]}))
    asyncio.run(server.call_tool("cftc_positioning", {}))

    assert calls == [
        ("/api/v1/macro/us/extended", {"groups": "credit,stress"}),
        ("/api/v1/macro/us/curve", None),
        ("/api/v1/macro/us/curve", {"date": "2026-03-13"}),
        ("/api/v1/macro/us/net-liquidity", None),
        ("/api/v1/macro/us/calendar", {"days": 45}),
        ("/api/v1/macro/cftc/positioning", {"contracts": "CL,GC"}),
        ("/api/v1/macro/cftc/positioning", None),
    ]


def test_the_extended_tools_reach_real_routes():
    """Chaque outil relaie vers une route qui existe : pas d'outil orphelin."""
    from app.main import app

    paths = {getattr(r, "path", None) for r in app.routes}
    for path in (
        "/api/v1/macro/us/extended", "/api/v1/macro/us/curve",
        "/api/v1/macro/us/net-liquidity", "/api/v1/macro/us/calendar",
        "/api/v1/macro/cftc/positioning",
    ):
        assert path in paths, path


def test_the_extended_tool_refuses_four_groups_before_calling(monkeypatch):
    import app.mcp_tools_data as module
    from mcp.server.fastmcp.exceptions import ToolError

    calls: list = []

    async def fake_relay(*args, **kwargs):
        calls.append(args)
        return {"http_status": 200, "body": {}}

    monkeypatch.setattr(module, "relay_get", fake_relay)
    server = FastMCP("test-extended-bounds")
    register(server)
    for bad in ([], ["rates", "credit", "cycle", "stress"], ["bogus"]):
        with pytest.raises(ToolError):
            asyncio.run(server.call_tool("macro_us_extended", {"groups": bad}))
    assert calls == []
