"""Les 20 outils ticker bornés : schémas, descriptions, et ce qu'elles doivent dire.

Trois familles restent dehors et arriveront en PR 4, avec le plafond de la
PR 2 déjà en place : `ohlcv`, `filings`, `filings/search`. `/all` est exclu du
périmètre v1 — mesuré, son bloc `quote` sert le `.info` yfinance brut (170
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

# Les dix familles mesurées à 200 + `data` vide sur `ZZZZ` le 2026-08-20.
EMPTY_ON_UNKNOWN_TOOLS = {
    "ticker_quote",
    "ticker_fundamentals",
    "ticker_dividends_splits",
    "ticker_recommendations",
    "ticker_analyst_grades",
    "ticker_earnings_surprises",
    "ticker_earnings_calendar",
    "ticker_holders",
    "ticker_short_interest",
    "ticker_news",
}

# Les familles adossées à EDGAR, au 13F ou à FINRA : 404 `out_of_coverage`.
US_ONLY_TOOLS = {
    "ticker_fundamentals_long",
    "ticker_insiders",
    "ticker_holders",
    "ticker_ownership_filings",
    "ticker_governance",
    "ticker_short_interest",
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


def test_exactly_twenty_ticker_tools_are_registered(tools: dict):
    assert len(tools) == 20


def test_the_three_heavy_families_are_not_here_yet(tools: dict):
    """`ohlcv`, `filings` et `filings/search` attendent la PR 4.

    Elles concentrent 89 % des octets d'un balayage complet et n'entrent
    qu'avec le plafond effectivement branché sur elles.
    """
    for absent in ("ticker_ohlcv", "ticker_filings", "ticker_filings_search"):
        assert absent not in tools


def test_all_is_excluded_from_the_v1_scope(tools: dict):
    """Arbitrage confirmé : `/all` ne devient pas un outil.

    Son bloc `quote` sert le `.info` yfinance brut là où `ticker_quote` sert
    la forme normalisée. Le champ porte le même nom et ne contient pas la
    même chose.
    """
    assert "ticker_all" not in tools


def test_the_full_server_exposes_health_plus_the_twenty():
    from app.mcp_server import build_server

    names = [t.name for t in asyncio.run(build_server().list_tools())]

    assert len(names) == 21
    assert "health" in names
    assert len([n for n in names if n.startswith("ticker_")]) == 20


# --- Les schémas d'entrée ----------------------------------------------------


def test_every_tool_requires_a_symbol(tools: dict):
    for name, tool in tools.items():
        schema = tool.inputSchema
        assert "symbol" in schema["properties"], name
        assert schema.get("required") == ["symbol"], name


@pytest.mark.parametrize(
    "name,param,default",
    [
        ("ticker_fundamentals", "period", "annual"),
        ("ticker_insiders", "window_days", 180),
        ("ticker_short_interest", "years", 2),
        ("ticker_news", "limit", 20),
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
    owners = {
        "period": "ticker_fundamentals",
        "window_days": "ticker_insiders",
        "years": "ticker_short_interest",
        "limit": "ticker_news",
    }
    for param, owner in owners.items():
        carriers = [n for n, t in tools.items() if param in t.inputSchema["properties"]]
        assert carriers == [owner], f"{param} porté par {carriers}"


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
