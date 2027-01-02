"""Les 31 outils ticker : schémas, descriptions, et ce qu'elles doivent dire.

Les trois familles lourdes — `ohlcv`, `filings`, `filings/search` — sont
entrées sous le plafond de la PR 2, avec un `narrow_with` chacune. `/all`
reste exclu du périmètre v1 — mesuré, son bloc `quote` sert le `.info` yfinance brut (170
clés, 9 155 octets) là où `ticker_quote` sert 433 octets normalisés, et son
`news` vient d'une autre source. Deux outils qui prétendent la même chose et
rendent autre chose est le pire cas pour un agent.

**Ce fichier teste surtout les DESCRIPTIONS**, ce qui est inhabituel et
délibéré. Le rapport de Phase 0 (§7.3) a mesuré que 10 des 20 familles rendent
200 avec `data` vide sur un ticker inexistant, dont une qui annonce `source:
"fmp"` en pleine panne FMP. Le MCP ne peut RIEN y faire sans inférer — « `data`
vide ⇒ le ticker n'existe pas » serait faux pour un titre réel sans dividende.
Le seul levier honnête est la description. Une description est donc ici une
garantie, pas de la documentation : si elle disparaît, l'agent perd le seul
avertissement qu'il aura.
"""

import asyncio

import pytest
from mcp.server.fastmcp import FastMCP

from app.mcp_tools_ticker import _EMPTY_ON_UNKNOWN, register

# Les familles mesurées à 200 + `data` vide sur `ZZZZ` le 2026-08-20.
# `fundamentals`, `dividends_splits`, `earnings_surprises` et `holders` en sont
# SORTIES au 2026-11-28 (D67) : les trois premières LÈVENT quand aucune source
# ne répond, `holders` sert son bloc sous un nom de source. Leur contrat propre
# est épinglé plus bas (`docs/phase0/reponse-sans-source.md`).
EMPTY_ON_UNKNOWN_TOOLS = {
    "ticker_quote",
    "ticker_recommendations",
    "ticker_analyst_grades",
    "ticker_earnings_calendar",
    "ticker_short_interest",
    "ticker_news",
    # Mesurées sur `ZZZZ` le 2026-09-16 : 200 et `data` vide, `source: none`.
    "ticker_growth_estimates",
    "ticker_analyst_actions",
}

# Les familles adossées à EDGAR, au 13F ou à FINRA : 404 `out_of_coverage`.
#
# `ticker_fundamentals_long` et `ticker_quality` en sont SORTIES le 2026-09-18 :
# elles y étaient parce que leur seule source était la SEC, et les états
# normalisés de Yahoo leur en donnent une seconde (mesurée sur 31 cotations
# locales, `docs/phase0/non-us-coverage.md`). Les treize restantes ne sortent
# PAS pour la même raison — la SEC est la source pour huit d'entre elles, la
# profondeur manque pour cinq — et `docs/non-us-coverage.md` tient le tableau.
US_ONLY_TOOLS = {
    "ticker_insiders",
    # `ticker_holders` EST SORTI DE CETTE LISTE au lot 7b, sur une mesure du
    # 2026-11-09 (`docs/phase0/inities-hors-us.md` §5) : ses trois jambes
    # yfinance répondent hors US — `institutional_holders` et
    # `mutualfund_holders` 27 fois sur 30 à 40 jours d'âge médian,
    # `heldPercentInstitutions` 7 fois sur 7. Seule la breadth 13F reste
    # américaine, et son absence est désormais NOMMÉE
    # (`breadth_unavailable_reason`) au lieu d'un 404 sur tout l'endpoint.
    # Troisième fois que cette liste maigrit sur une mesure, après
    # `fundamentals/long` et `quality`.
    "ticker_ownership_filings",
    "ticker_governance",
    "ticker_short_interest",
    "ticker_filings",
    "ticker_filings_search",
    # Coût du capital, DCF et les trois familles « cher ou pas cher » : elles
    # lisent le payload de `/fundamentals/long`, qui répond désormais hors US,
    # et restent pourtant fermées — sur une MESURE, plus par héritage. Une
    # bande, un percentile ou un DCF demandent dix exercices et un nombre
    # d'actions daté de son dépôt ; la source hors SEC sert 4 à 5 exercices et
    # ne date aucune publication. Leur `detail` ne dit donc plus « la SEC ne
    # couvre pas ce titre », qui serait faux.
    "ticker_cost_of_capital",
    "ticker_dcf",
    "ticker_shareholder_returns",
    "ticker_valuation_bands",
    "ticker_relative_valuation",
    # Les alertes de dépôt lisent l'index `submissions` de la SEC, donc la
    # gate y est définitive et sa raison exacte. Comme `ticker_filings`, un symbole inexistant
    # y sort en 404 FRANC (`TickerNotFoundError` sur la résolution du CIK), pas
    # en 200 avec `data` vide.
    "ticker_filing_alerts",
    # Les lettres de commentaires (R39-1) lisent le même index `submissions` :
    # même gate, définitive pour la même raison.
    "ticker_comment_letters",
    # Les documents de résultats (13-2b) partent du même index, puis lisent
    # le 8-K et le rapport à la SEC : même gate.
    "ticker_earnings_documents",
    # Les volumes hors bourse (R41-1) passent la gate de `/short-interest` :
    # FINRA, symbole US sans séparateur.
    "ticker_off_exchange_volume",
    # Le volume short quotidien (Parallèle P7) passe la même gate FINRA,
    # ouverte en plus aux classes d'actions à tiret (D155 : `BRK/B` ici).
    "ticker_short_volume",
}

# Les seules à passer un `narrow_with` : elles concentrent 89 % des octets
# d'un balayage complet, et un refus muet sur le « comment réduire » ne
# laisserait à l'agent que le renoncement.
HEAVY_TOOLS = {"ticker_ohlcv", "ticker_filings", "ticker_filings_search"}

# Pas lourde par famille mais lourde par PARAMÈTRE : un titre FMP pèse ~390
# octets par jour et par exercice, et dépasse le plafond vers 50 jours.
#
# `ticker_quality` : jusqu'à 169 Ko sur les historiques les plus longs
# (mesuré sur le bulk, MNKD), `years` les borne.
#
# `ticker_shareholder_returns` (max mesuré 54 Ko) et `ticker_valuation_bands`
# (41 Ko) sont sous le plafond partout où ils ont été mesurés, mais portent
# `years` pour la même raison que `ticker_quality` : un émetteur à très long
# historique n'a pas encore été rencontré, et un refus qui ne nomme pas
# l'alternative laisse l'agent renoncer.
NARROWED_TOOLS = HEAVY_TOOLS | {
    "ticker_estimate_revisions", "ticker_quality",
    "ticker_shareholder_returns", "ticker_valuation_bands",
    # R91 : vingt-quatre depots pesent 9,8 Ko, donc le plafond ne mord pas
    # aujourd'hui — mais un emetteur trimestriel sur vingt ans le
    # heurterait, et `years` est alors ce que le refus doit nommer.
    "ticker_esef_filings",
}

# Mesuré : ces trois-là ne servent pas la même FORME selon la source.
SHAPE_DEPENDS_ON_SOURCE = {
    "ticker_profile",
    "ticker_dividends_splits",
    "ticker_earnings_surprises",
}


@pytest.fixture(scope="module")
def tools() -> dict:
    server = FastMCP("test")
    register(server)
    return {t.name: t for t in asyncio.run(server.list_tools())}


# --- L'inventaire ------------------------------------------------------------


def test_exactly_thirty_one_ticker_tools_are_registered(tools: dict):
    """23 -> 24 avec `ticker_halal_status`, puis 27 avec les trois analystes.

    `ticker_halal_status` est le seul de la famille qui ne relaie AUCUNE
    source externe : il sert une saisie manuelle du product owner. Il entre
    quand même ici, parce qu'il est adressé par symbole comme les autres.

    Les trois ajouts du chantier analysts-yfinance (2026-09-16) :
    `ticker_estimate_revisions` (notre table de snapshot),
    `ticker_growth_estimates` et `ticker_analyst_actions` (yfinance).
    Puis 28 avec `ticker_risk_metrics` (chantier risque et performance).
    Puis 29 avec `ticker_quality` (scores de qualité, calculés en interne).
    Puis 30 avec `ticker_filing_alerts` (alertes de dépôt, lues dans l'index
    `submissions` déjà caché — zéro appel réseau supplémentaire).
    """
    assert len(tools) == 57  # + `ticker_fundamentals_as_of` (R121-1, lecture : filtre les companyfacts deja lus a une date, n'ecrit rien), puis `ticker_industry_reference` (R87, lecture : relit un jeu figé, n'écrit rien), puis `ticker_event_study` (R82-1, lecture : calcule sur des séries déjà servies, n'écrit rien), puis `ticker_technicals` (R32-1, lecture), puis `ticker_tear_sheet` (R31-1, lecture : relit huit outils, n'écrit rien), puis `ticker_equity_valuation` (R36-1, lecture : calcule sur des données déjà servies, n'écrit rien), puis `ticker_also_viewed` (R37-1, lecture : relaie l'ordre de Yahoo, n'écrit rien), puis `ticker_comment_letters` (R39-1, lecture : relit l'index déjà caché, n'écrit rien), puis `ticker_off_exchange_volume` (R41-1, lecture : relaie FINRA, n'écrit rien), puis `ticker_intraday_volatility` (R48-1, lecture : calcule sur la série horaire déjà servie, n'écrit rien), puis `ticker_earnings_documents` (13-2b, lecture : relaie le texte d'un dépôt SEC, n'écrit rien), puis `ticker_islamic_funds` (R14-1, lecture : relaie les N-PORT de la SEC, n'écrit rien), puis `ticker_presented_statements` (R34-1b, lecture : relit le jeu reconstruit, n'écrit rien), puis `ticker_fails_to_deliver` (R40-1b, lecture : relit le jeu reconstruit, n'écrit rien), puis `ticker_revenue_segments` (R35-1b, lecture : relit le jeu reconstruit, n'écrit rien), puis `ticker_tenk_sections` (R47-1b, lecture : relit le jeu reconstruit, n'écrit rien), puis `ticker_short_volume` (Parallèle P7, lecture : relaie le volume short quotidien de FINRA, n'écrit rien) — **ce compteur PAR MODULE est le huitième, celui que `CLAUDE.md` dit toujours manqué : les cinq compteurs globaux étaient déjà à 130 quand celui-ci était encore à 51**, puis `markets_esef_filings`, `markets_esef_coverage` et `ticker_esef_filings` (R91, lecture : relaient l'index public de filings.xbrl.org et une couverture mesuree, n'ecrivent rien), puis `ticker_shariah_ratios` (3-1b, lecture : relaie les ratios MSCI et S&P calcules sur les etats Yahoo, n'ecrit rien)
    for name in (
        "ticker_filing_alerts",
        "ticker_estimate_revisions",
        "ticker_growth_estimates",
        "ticker_analyst_actions",
        "ticker_risk_metrics",
        "ticker_quality",
    ):
        assert name in tools, name


def test_the_three_heavy_families_are_here_and_carry_a_narrowing_hint(tools: dict):
    """Elles n'entrent qu'avec le « comment réduire ».

    Un refus de plafond qui ne dirait que « trop gros » laisserait l'agent
    sans recours. Le conseil vient de l'appelant parce que lui seul le
    connaît — et `ticker_filings` n'en a pas, ce que sa description dit.
    """
    import inspect

    import app.mcp_tools_ticker as module

    source = inspect.getsource(module)
    for name in HEAVY_TOOLS:
        assert name in tools

    assert source.count("narrow_with=") == len(NARROWED_TOOLS), (
        "les trois familles lourdes, l'historique des révisions, les scores de "
        "qualité et les deux familles de valorisation relative"
    )
    assert "AUCUN PARAMÈTRE DE BORNAGE" in tools["ticker_filings"].description
    # Le REFUS lui-même doit nommer l'alternative, pas seulement la
    # description : mesuré en prod, un refus générique laissait l'agent avec
    # « passer par une famille plus étroite » sans dire laquelle.
    assert "ticker_filings_search" in tools["ticker_filings"].description
    assert "`ticker_filings_search`" in source


def test_all_is_excluded_from_the_v1_scope(tools: dict):
    """Arbitrage confirmé : `/all` ne devient pas un outil.

    Son bloc `quote` sert le `.info` yfinance brut là où `ticker_quote` sert
    la forme normalisée. Le champ porte le même nom et ne contient pas la
    même chose.
    """
    assert "ticker_all" not in tools


def test_the_full_server_exposes_health_plus_the_ticker_family():
    from app.mcp_server import build_server

    names = [t.name for t in asyncio.run(build_server().list_tools())]

    assert len(names) == 175  # + `markets_commodity_curve` (R171, lecture : relit la table de la courbe des echeances, n'ecrit rien), puis + `commodities_usgs_minerals` (R162, lecture : relit les tables des metaux de l'USGS, n'ecrit rien), puis + `commodities_faostat_production` (R154, lecture : relit le panel FAOSTAT de production, n'ecrit rien), puis + `commodities_fao_food_prices` (R152, lecture : relit les tables de l'indice FAO des prix alimentaires, n'ecrit rien), puis + `macro_climate_oni` (R151, lecture : relit les tables des indices El Nino de la NOAA, n'ecrit rien), puis + `macro_states_petroleum_gas` (R149-5d, lecture : relit un fichier versionne, la photo de 2021 du Factbook de la CIA, n'ecrit rien), puis + `macro_states_coal` (R149-5b, lecture : relit les tables des reserves de charbon de l'EIA, n'ecrit rien), puis + `macro_states_spending` (R149-3, lecture : relit les tables FMI des dépenses par fonction des États, n'écrit rien), puis + `macro_states_reserves` (R149-2, lecture : relit les tables FMI des réserves et de l'or des États, n'écrit rien), puis + `macro_states_fiscal` (R149-1, lecture : relit les tables FMI du budget et de la dette des États, n'écrit rien), puis `ticker_fundamentals_as_of` (R121-1, lecture : filtre les companyfacts deja lus a une date, n'ecrit rien), puis `universe_returns` (R119-2, lecture : relit l'entrepôt de prix, n'écrit rien), puis `macro_eu_curve_detail` (R89-5c, lecture : calcule sur les séries BCE, n'écrit rien), puis `macro_us_series_detail` (R89-4b, lecture : calcule sur les séries FRED, n'écrit rien), puis `markets_offexchange_short_share` (R72-2b, lecture : relit le jeu du soir, n'écrit rien), puis `markets_commodity_detail` (R89-3b, lecture : calcule sur les contrats Yahoo et le classeur de la Banque mondiale, n'écrit rien), puis `markets_forex_detail` (R89-2d, lecture : calcule sur les fixings BCE, n'écrit rien), puis `ticker_industry_reference` (R87, lecture : relit un jeu figé, n'écrit rien), puis `markets_industry_recessions` (R82-3, lecture : calcule sur les fichiers de French et USREC, n'écrit rien), puis `ticker_event_study` (R82-1, lecture : calcule sur des séries déjà servies, n'écrit rien), puis `markets_sector_detail` (R79), `portfolio_capital_gains` (29-1, lecture : calcule sur le carnet et les fixings BCE, n'écrit rien), puis `portfolio_dividends_by_country` (28-1, lecture : relit le carnet et les profils, n'écrit rien), puis `ticker_technicals` (R32-1, lecture), puis `ticker_tear_sheet` (R31-1, lecture), puis `ticker_equity_valuation` (R36-1, lecture : calcule sur des données déjà servies, n'écrit rien), puis `ticker_also_viewed` (R37-1, lecture : relaie l'ordre de Yahoo, n'écrit rien), puis `ticker_comment_letters` (R39-1, lecture : relit l'index déjà caché, n'écrit rien), puis `ticker_off_exchange_volume` (R41-1, lecture : relaie FINRA, n'écrit rien), puis `ticker_intraday_volatility` (R48-1, lecture : calcule sur la série horaire déjà servie, n'écrit rien), puis `macro_primary_dealers` (R55-1, lecture : relaie la NY Fed, n'écrit rien), puis `markets_splits_calendar` (R57-1, lecture : relaie le calendrier de Yahoo, n'écrit rien), puis `macro_chokepoints` et `macro_port_traffic` (R60-1, lecture : relaient le FMI PortWatch, n'écrivent rien), puis `macro_us_revisions` (R61-1, lecture : relaie les millésimes FRED, n'écrit rien), puis `macro_fed_holdings` (R59-1, lecture : relaie la NY Fed, n'écrit rien), puis `macro_fomc_meetings` et `macro_fomc_documents` (R63-1, lecture : relaient le site de la Fed, n'écrivent rien), puis `goal_simulator` (R64-1, lecture : calcul pur sur des montants saisis, n'écrit rien), puis `markets_sessions` (F11-1, lecture : calcul local sur un calendrier publié, n'écrit rien), puis `markets_sector_performance` (F12-1, lecture : relaie les séries Yahoo déjà servies, n'écrit rien), puis `portfolio_dca_projection` (R50-2, lecture : calcule sur la série déjà servie par portfolio_risk, n'écrit rien), puis `ticker_earnings_documents` (13-2b, lecture : relaie le texte d'un dépôt SEC, n'écrit rien), puis `ticker_islamic_funds` (R14-1, lecture : relaie les N-PORT de la SEC, n'écrit rien), puis `ticker_presented_statements` (R34-1b, lecture : relit le jeu reconstruit, n'écrit rien), puis `ticker_fails_to_deliver` (R40-1b, lecture : relit le jeu reconstruit, n'écrit rien), puis `ticker_revenue_segments` (R35-1b, lecture : relit le jeu reconstruit, n'écrit rien), puis `ticker_tenk_sections` (R47-1b, lecture : relit le jeu reconstruit, n'écrit rien), puis `portfolio_halal_etf_costs` (R52-1, lecture : relaie les N-CSR de la SEC, n'écrit rien), puis `portfolio_missing_dividends` (26-3, lecture : relit le carnet et Yahoo, n'écrit rien), puis `portfolio_tax_sheet` (27-1, lecture : cite des textes et date des échéances, n'écrit rien), puis `macro_us_search` (R27-1, lecture : relaie la recherche FRED, n'écrit rien), puis `ticker_short_volume` (Parallèle P7, lecture : relaie le volume short quotidien de FINRA, n'écrit rien), puis `commodities_pink_sheet`, `commodities_pink_sheet_definitions` et `commodities_pink_sheet_series` (Parallele P14, lecture : relaient le classeur public de la Banque mondiale, n'ecrivent rien), puis `research_signals` et `research_signal` (Parallele P18, lecture : relaient le catalogue CC BY-4.0 des signaux de la litterature, n'ecrivent rien), puis `short_positions_intl` (Parallele, veille des positions vendeuses hors US, lecture : relaie les registres de la FCA et du Finanstilsynet, n'ecrit rien), puis `macro_geopolitical_risk` (R69-1, lecture : relaie les fichiers publics des auteurs, n'ecrit rien), puis `agenda` (R71, lecture : compose six calendriers déjà servis, n'écrit rien), puis `markets_french_industries` (R92, lecture : relaie une archive mensuelle de la bibliotheque de Kenneth French, n'ecrit rien), puis `markets_esef_filings`, `markets_esef_coverage` et `ticker_esef_filings` (R91, lecture : relaient l'index public de filings.xbrl.org et une couverture mesuree, n'ecrivent rien), puis `ticker_shariah_ratios` (3-1b, lecture : relaie les ratios MSCI et S&P calcules sur les etats Yahoo, n'ecrit rien), puis `portfolio_close_check` (20-2, lecture : confronte les clôtures servies à TwelveData, n'écrit rien)
    assert "health" in names
    assert len([n for n in names if n.startswith("ticker_")]) == 57  # + `ticker_fundamentals_as_of` (R121-1, lecture : filtre les companyfacts deja lus a une date, n'ecrit rien), puis `ticker_industry_reference` (R87, lecture : relit un jeu figé, n'écrit rien), puis `ticker_event_study` (R82-1, lecture : calcule sur des séries déjà servies, n'écrit rien), puis `ticker_short_volume` (Parallèle P7, lecture) — **DIXIÈME compteur, et le quatrième trouvé par la suite complète plutôt que par un grep** : cinq globaux à 130, un par module à 52, deux par préfixe à 52. + `ticker_equity_valuation` (R36-1, lecture), puis `ticker_also_viewed` (R37-1, lecture : relaie l'ordre de Yahoo, n'écrit rien), puis `ticker_comment_letters` (R39-1, lecture : relit l'index déjà caché, n'écrit rien), puis `ticker_off_exchange_volume` (R41-1, lecture : relaie FINRA, n'écrit rien), puis `ticker_intraday_volatility` (R48-1, lecture : calcule sur la série horaire déjà servie, n'écrit rien), puis `ticker_earnings_documents` (13-2b, lecture : relaie le texte d'un dépôt SEC, n'écrit rien), puis `ticker_islamic_funds` (R14-1, lecture : relaie les N-PORT de la SEC, n'écrit rien), puis `ticker_presented_statements` (R34-1b, lecture : relit le jeu reconstruit, n'écrit rien), puis `ticker_fails_to_deliver` (R40-1b, lecture : relit le jeu reconstruit, n'écrit rien), puis `ticker_revenue_segments` (R35-1b, lecture : relit le jeu reconstruit, n'écrit rien), puis `ticker_tenk_sections` (R47-1b, lecture : relit le jeu reconstruit, n'écrit rien), puis `markets_esef_filings`, `markets_esef_coverage` et `ticker_esef_filings` (R91, lecture : relaient l'index public de filings.xbrl.org et une couverture mesuree, n'ecrivent rien), puis `ticker_shariah_ratios` (3-1b, lecture : relaie les ratios MSCI et S&P calcules sur les etats Yahoo, n'ecrit rien)


# --- Les schémas d'entrée ----------------------------------------------------


def test_every_tool_requires_a_symbol(tools: dict):
    for name, tool in tools.items():
        schema = tool.inputSchema
        assert "symbol" in schema["properties"], name
        assert "symbol" in schema.get("required", []), name


def test_no_ticker_tool_requires_more_than_the_symbol(tools: dict):
    """`q` était le seul paramètre obligatoire hors `symbol` ; R19-1 l'a rendu
    facultatif dès qu'une borne (`forms`, ou `start` et `end`) est posée.

    La règle « une phrase ou une borne » est tenue par la route (422
    `missing_query`, `tests/test_filings_search.py`), pas par le schéma : un
    schéma JSON ne sait pas dire « l'un ou l'autre » de façon lisible par un
    agent. La réponse reste bornée : 64 072 octets au plus pour une page de
    100 8-K (MSTR, R19-0), sous le plafond.
    """
    multi = {n: t.inputSchema["required"] for n, t in tools.items()
             if len(t.inputSchema.get("required", [])) > 1}

    # R121-1, seule exception et elle est voulue : `date` EST la question
    # (« tels que connus à quelle date ? »). Un défaut « aujourd'hui » servirait
    # `ticker_fundamentals_long` sous un autre nom ; un défaut passé serait une
    # date inventée.
    assert multi == {"ticker_fundamentals_as_of": ["symbol", "date"]}
    props = tools["ticker_filings_search"].inputSchema["properties"]
    assert {"q", "forms", "items", "start", "end", "offset"} <= set(props)


@pytest.mark.parametrize(
    "name,param,default",
    [
        ("ticker_ohlcv", "period", "max"),
        ("ticker_ohlcv", "timeframe", "1day"),
        ("ticker_fundamentals", "period", "annual"),
        ("ticker_insiders", "window_days", 180),
        ("ticker_short_interest", "years", 2),
        ("ticker_off_exchange_volume", "weeks", 18),
        ("ticker_off_exchange_volume", "detail", False),
        ("ticker_news", "limit", 20),
        ("ticker_estimate_revisions", "days", 30),
        ("ticker_analyst_actions", "months", 24),
        ("ticker_analyst_actions", "limit", 200),
    ],
)
def test_the_optional_parameters_keep_the_api_defaults(
    tools: dict, name: str, param: str, default
):
    """Les quatre paramètres facultatifs, chacun sur UNE seule famille.

    C'est la deuxième raison de l'outil-par-route : un schéma-union les
    rendrait tous optionnels partout, et l'agent perdrait l'information
    « celui-ci existe ici et nulle part ailleurs ».
    """
    prop = tools[name].inputSchema["properties"][param]

    assert prop["default"] == default


def test_no_tool_carries_a_parameter_that_belongs_to_another(tools: dict):
    """Chaque paramètre facultatif vit là où la route l'accepte, et nulle part ailleurs.

    `limit` a désormais DEUX porteurs, et c'est délibéré : `/news` et
    `/analyst-actions` bornent tous deux un nombre de lignes. Le test le dit
    plutôt que de le tolérer en silence. `years` aussi : années de short
    interest d'un côté, exercices de scores de qualité de l'autre — deux
    bornages de profondeur, même nom, et c'est chaque description qui dit
    ce qu'il compte. Les deux familles de valorisation relative l'ajoutent
    avec un troisième sens : sur `ticker_valuation_bands`, `years` coupe
    l'HISTORIQUE sans toucher aux quartiles, et sa description le dit.

    `months` en a deux depuis les alertes de dépôt, et `limit` trois : les deux
    familles bornent une fenêtre d'ÉVÉNEMENTS DATÉS puis un nombre de lignes,
    dans cet ordre. Une note de courtier et un dépôt SEC n'ont ni la même
    profondeur utile ni le même volume.
    """
    owners = {
        "window_days": {"ticker_insiders"},
        # `years` compte partout le NOMBRE D'EXERCICES RECENTS servis, et
        # c'est pour ca que `ticker_esef_filings` le reprend au lieu d'un nom
        # neuf : un cinquieme sens aurait demande un cinquieme mot.
        # `ticker_fundamentals_as_of` (R121-1) aussi : les exercices les plus
        # recents CONNUS A LA DATE, meme sens.
        "years": {
            "ticker_short_interest", "ticker_quality",
            "ticker_shareholder_returns", "ticker_valuation_bands",
            "ticker_esef_filings", "ticker_fundamentals_as_of",
        },
        "limit": {"ticker_news", "ticker_analyst_actions", "ticker_filing_alerts"},
        "days": {"ticker_estimate_revisions"},
        "months": {"ticker_analyst_actions", "ticker_filing_alerts"},
        "source": {"ticker_estimate_revisions"},
    }
    for param, owner in owners.items():
        carriers = {n for n, t in tools.items() if param in t.inputSchema["properties"]}
        assert carriers == owner, f"{param} porté par {carriers}"


# --- Les descriptions, qui sont des garanties --------------------------------


def test_every_tool_has_a_substantial_description(tools: dict):
    """Un outil sans description est un outil qu'un agent utilisera de travers."""
    for name, tool in tools.items():
        assert tool.description, name
        assert len(tool.description) > 80, name


def test_the_shared_warning_is_copied_verbatim_everywhere(tools: dict):
    """La phrase du « 200 avec data vide » doit être IDENTIQUE dans les dix.

    Elle est recopiée et non interpolée — une docstring ne s'interpole pas.
    Le risque de la recopie est la divergence silencieuse : deux formulations
    proches qu'un agent lirait comme une nuance là où il n'y en a aucune.
    Ce test est ce qui l'écarte.
    """
    canonical = " ".join(_EMPTY_ON_UNKNOWN.split())

    for name, tool in tools.items():
        normalised = " ".join(tool.description.split())
        if name in EMPTY_ON_UNKNOWN_TOOLS:
            assert canonical in normalised, name
        else:
            assert canonical not in normalised, f"{name} porte l'avertissement à tort"


@pytest.mark.parametrize(
    "name", ["ticker_fundamentals", "ticker_dividends_splits", "ticker_earnings_surprises"]
)
def test_the_raising_families_announce_their_errors(tools: dict, name: str):
    """Une absence de réponse n'est pas une réponse vide, et l'inverse non plus."""
    text = " ".join(tools[name].description.split())

    assert "404" in text and "503" in text, name
    # Mesuré sur `ZZZZQQ` : `source: "yfinance"` et un contenu vide en 200.
    # `dividends_splits` n'en est plus depuis D137 et D139 : un symbole inconnu y
    # sort en 404, une panne en 503, et le vide y est une réponse.
    assert ("peut aussi répondre vide" in text) is (name != "ticker_dividends_splits"), name


def test_holders_says_it_never_raises_and_names_a_source_anyway(tools: dict):
    text = " ".join(tools["ticker_holders"].description.split())

    assert "Une source muette ne lève pas" in text
    assert "même sur un symbole inexistant" in text


def test_the_families_whose_shape_depends_on_the_source_say_so(tools: dict):
    """L'invariant « forme FMP quelle que soit la source » n'est pas tenu.

    Trois familles le violent en production. Un agent qui lit `epsActual` ne
    trouvera rien sur un `earnings-surprises` servi par yfinance. La
    description est le seul endroit où on peut l'en avertir.
    """
    for name in SHAPE_DEPENDS_ON_SOURCE:
        assert "FORME DÉPEND DE LA SOURCE" in tools[name].description, name


def test_the_us_only_families_announce_their_404(tools: dict):
    """404 `out_of_coverage` est PERMANENT : inutile de retenter.

    C'est la distinction que le back a payée en trois PRs pour construire, et
    la perdre au niveau de l'outil la rendrait inutile.
    """
    for name in US_ONLY_TOOLS:
        assert "404" in tools[name].description, name
        assert "US" in tools[name].description, name


def test_the_ohlcv_default_stays_the_one_the_api_uses(tools: dict):
    """`max` et non un `1y` de confort, et sa description l'assume.

    Un défaut différent ferait rendre à l'outil autre chose que l'endpoint
    REST pour les mêmes arguments ; et restreindre la fenêtre par défaut
    serait une troncature déguisée en réglage — exactement ce que le plafond
    de la PR 2 refuse de faire. Le refus, lui, dit quoi faire.
    """
    schema = tools["ticker_ohlcv"].inputSchema["properties"]
    description = tools["ticker_ohlcv"].description

    assert schema["period"]["default"] == "max"
    assert "DÉPASSE LE PLAFOND" in description
    assert "period=1y" in description


def test_the_dormant_fmp_bug_is_named_where_it_would_bite(tools: dict):
    """`period` ignoré sur le chemin FMP : dormant, pas corrigé.

    Mesuré le 2026-08-20, AAPL rendait 206 099 octets pour `1y` comme pour
    `max`. Le 2026-08-21, FMP ne sert plus du tout cette famille, donc le
    paramètre est honoré partout — il cessera de l'être le jour où FMP
    reviendra. Une dette qu'on ne nomme pas est une dette qu'on redécouvre.
    """
    description = tools["ticker_ohlcv"].description

    assert "IGNORÉ" in description
    assert "206 099" in description


def test_the_slow_families_warn_about_their_latency(tools: dict):
    """Mesuré : 10,6 s sur `insiders`, 5,9 s sur `ownership-filings`.

    Un agent qui l'ignore lira une lenteur comme une panne.
    """
    assert "LENT" in tools["ticker_insiders"].description
    assert "LENT" in tools["ticker_ownership_filings"].description


def test_the_two_smart_money_vocabularies_are_kept_apart(tools: dict):
    """`ACCUMULATION` compte des ACTIONS, `BREADTH_UP` des DÉTENTEURS.

    Deux signaux, deux vocabulaires, jamais croisés. Chaque description doit
    nommer le sien sans emprunter celui de l'autre.
    """
    insiders = tools["ticker_insiders"].description
    holders = tools["ticker_holders"].description

    assert "ACCUMULATION" in insiders and "BREADTH" not in insiders
    assert "BREADTH_UP" in holders and "ACCUMULATION" not in holders


def test_the_10b5_1_flag_announces_that_it_does_not_move_the_verdict(tools: dict):
    """Le piège qu'un agent tomberait sans ça.

    Une part programmée à 96 % se lit spontanément comme « la DISTRIBUTION
    n'en est pas une ». Mesuré, faire entrer le drapeau dans l'arbitrage
    déplacerait 8 verdicts sur 16 — on ne l'a donc PAS fait, et la description
    doit le dire, sans quoi elle laisse l'agent conclure à notre place.
    """
    insiders = tools["ticker_insiders"].description

    assert "filing_10b5_1_plan" in insiders
    assert "rule_10b5_1" in insiders
    assert "NE CHANGE PAS LE VERDICT" in insiders
    # L'INTENTION est épinglée, pas le NOMBRE. Le compte de verdicts déplacés
    # est un tirage sur une fenêtre GLISSANTE : le rejouer un autre jour rend
    # un autre chiffre, et une épingle littérale finirait par mesurer la date
    # au lieu de la garantie. Ce qui doit tenir, c'est que la description
    # ADOSSE son refus à une mesure datée plutôt qu'à une opinion.
    assert "mesuré" in insiders.lower()
    assert "docs/smart-money-10b5-1.md" in insiders


def test_the_two_10b5_1_families_say_they_are_not_the_same_thing(tools: dict):
    """Form 4 = exécutions, Form 144 = préavis. Deux dates, deux faits.

    Les deux outils portent un drapeau 10b5-1 et ils ne parlent pas du même
    événement. Chacun doit nommer l'autre pour que la confusion coûte cher à
    faire plutôt qu'à éviter.
    """
    insiders = tools["ticker_insiders"].description
    ownership = tools["ticker_ownership_filings"].description

    # Le signal dit qu'il ne lit PAS les Form 144 pour son drapeau.
    assert "Form 144" in insiders
    assert "ticker_ownership_filings" in insiders
    # Et les préavis disent qu'ils ne sont pas des transactions exécutées.
    assert "PRÉAVIS" in ownership.upper()


def test_estimates_and_recommendations_point_at_each_other(tools: dict):
    """Deux données différentes qui ont partagé un nom de famille.

    Le comptage d'avis était servi en repli des prévisions de chiffres, et le
    front devait renifler la forme. La séparation ne tient que si chaque
    description dit ce que l'autre fait.
    """
    assert "recommendations" in tools["ticker_analyst_estimates"].description
    assert "PRÉVISIONS" in tools["ticker_analyst_estimates"].description
    assert "COMPTAGE D'AVIS" in tools["ticker_recommendations"].description


# --- Le piège du module ------------------------------------------------------


def test_the_ticker_tools_module_has_no_future_annotations_import():
    """Même piège qu'`app/mcp_server.py`, et il mord ici aussi.

    `mcp` inspecte la signature de chacune des 20 fonctions pour bâtir son
    schéma. Avec l'import, les annotations deviennent des chaînes et
    `issubclass(param.annotation, Context)` lève `TypeError` à l'import du
    module : l'application ne démarre plus.
    """
    import inspect

    import app.mcp_tools_ticker as module

    statements = [line.strip() for line in inspect.getsource(module).splitlines()]

    assert "from __future__ import annotations" not in statements


def test_risk_metrics_description_carries_its_guarantees(tools: dict):
    """L'indice toujours servi, les seuils, pas de VaR 10 jours, le défaut pence.

    Quatre avertissements que l'agent ne peut pas inférer du payload seul.
    """
    tool = tools["ticker_risk_metrics"]
    text = tool.description
    for needle in (
        "TOUJOURS SERVI",
        "insufficient_history",
        "PAS DE VaR 10 JOURS",
        "facteur 100",
        "close_time_mismatch",
    ):
        assert needle in text, needle
    props = tool.inputSchema["properties"]
    assert set(props) == {"symbol", "benchmark"}
    assert tool.inputSchema["required"] == ["symbol"]
