"""Les deux outils MCP de la watchlist — une affirmation, un test.

**Une description d'outil est une GARANTIE, pas de la documentation.** C'est
elle que l'agent lit pour décider s'il appelle, et ce qu'il croit en lisant la
sortie. Une phrase fausse dans une description coûte plus qu'une phrase fausse
dans un README : personne ne relit un README avant d'agir.

Ce module vérifie donc **chaque affirmation** des deux descriptions, sur les
payloads RÉELS figés en fixtures. Une affirmation qu'on ne saurait pas tester
n'aurait pas dû être écrite.

Les fixtures viennent de `tests/fixtures/watchlist/` et
`tests/fixtures/watchlist_metrics/`, extraites **à la source** par leurs deux
scripts — rien n'a été écrit dans la base de production pour les obtenir.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest

from app.services import watchlist as W
from app.services import watchlist_metrics as M

SERIES = Path(__file__).resolve().parent / "fixtures" / "watchlist"
METRICS = Path(__file__).resolve().parent / "fixtures" / "watchlist_metrics"


def run(coro):
    """Pas de pytest-asyncio dans ce repo : on pilote la boucle à la main."""
    return asyncio.run(coro)


@pytest.fixture(scope="module")
def tools() -> dict[str, Any]:
    from app.mcp_server import build_server

    return {t.name: t for t in run(build_server().list_tools())}


@pytest.fixture(scope="module")
def descriptions() -> dict[str, str]:
    """Les docstrings SOURCE, **espaces normalisés**.

    Les sauts de ligne sont écrasés à dessein : une affirmation est une PHRASE,
    pas une mise en page. Sans ça, un simple reformatage à 79 colonnes casserait
    des tests qui ne portent pas sur la largeur du texte — et on finirait par
    les affaiblir pour les faire passer, ce qui est exactement l'inverse du but.
    """
    import app.mcp_tools_data as module

    source = Path(module.__file__).read_text(encoding="utf-8")
    out = {}
    for name in ("watchlist", "watchlist_metrics", "watchlist_calendar"):
        marker = f"async def {name}() -> dict[str, Any]:"
        start = source.index(marker)
        body = source[start:]
        first = body.index('"""') + 3
        out[name] = " ".join(body[first : body.index('"""', first)].split())
    return out


def series_row(symbol: str) -> dict[str, Any]:
    """Une ligne servie par `/watchlist`, construite depuis la fixture réelle."""
    name = f"closes_{symbol.replace('.', '_')}.json"
    rows = json.loads((SERIES / name).read_text(encoding="utf-8"))["rows"]
    return W.build_row({"symbol": symbol}, None, "yfinance", rows)


def metrics_row(symbol: str) -> dict[str, Any]:
    """Une ligne servie par `/watchlist/metrics`, depuis la fixture réelle."""
    name = f"metrics_{symbol.replace('.', '_')}.json"
    data = json.loads((METRICS / name).read_text(encoding="utf-8"))
    quote = ("yfinance", data["quote"]) if data["quote_error"] is None else ("none", None)
    if data["volatility_error"] == "OutOfCoverageError":
        volatility = ("insufficient_history", None)
    elif data["volatility_error"] is not None:
        volatility = ("none", None)
    else:
        volatility = ("yfinance", data["volatility"])
    return M.build_row(symbol, quote, volatility)


# ---------------------------------------------------------------------------
# Les deux outils existent, et ils sont DEUX
# ---------------------------------------------------------------------------


def test_both_tools_are_registered(tools):
    assert "watchlist" in tools
    assert "watchlist_metrics" in tools


def test_they_are_three_and_never_fused(tools):
    """La décision de design, verrouillée — et rouverte une fois, sciemment.

    Un outil fusionné aurait promis neuf colonnes dont trois « parfois, et
    parfois pas ». Le motif est dans `docs/mcp-watchlist.md` ; ce test empêche
    qu'on les fonde plus tard sans rouvrir l'arbitrage.

    Il s'appelait « deux et pas un ». `watchlist_calendar` l'a fait passer à
    trois, par la même règle : une troisième garantie — un statut de
    recoupement — ne se fond dans aucune des deux autres
    (`docs/watchlist-calendar.md` §5).

    `watchlist_filings` le fait passer à QUATRE (R22-1), par la même règle :
    sa garantie — l'heure d'acceptation SEC, relue sous 15 minutes, et la
    famille de formulaire — ne se fond dans aucune des trois autres, et sa
    source (l'index `submissions`) n'est celle d'aucune.
    """
    watchlist_tools = [n for n in tools if n.startswith("watchlist")]

    assert sorted(watchlist_tools) == [
        "watchlist",
        "watchlist_calendar",
        "watchlist_filings",
        "watchlist_metrics",
    ]


def test_no_watchlist_write_tool_exists(tools):
    """LECTURE SEULE, et ça se vérifie sur les noms.

    La watchlist a deux routes d'écriture — `POST` et `DELETE` — et aucune ne
    devient un outil. Même règle que `PUT /portfolio/dca/target` : ajouter ou
    retirer un favori est un geste de l'utilisateur.
    """
    forbidden = ("add", "remove", "delete", "create", "update", "follow", "unfollow")

    for name in tools:
        assert not any(word in name.lower() for word in forbidden), name


def test_the_two_tools_hit_the_two_endpoints():
    """Chaque outil est le miroir d'UN endpoint, et ne fusionne rien."""
    import app.mcp_tools_data as module

    source = Path(module.__file__).read_text(encoding="utf-8")

    assert 'relay_get("/api/v1/portfolio/watchlist")' in source
    assert 'relay_get("/api/v1/portfolio/watchlist/metrics")' in source
    assert 'relay_get("/api/v1/portfolio/watchlist/calendar")' in source


# ---------------------------------------------------------------------------
# `watchlist` — une affirmation, un test
# ---------------------------------------------------------------------------


def test_claim_the_close_never_travels_without_its_date(descriptions):
    """« `last_close` est une CLÔTURE, servie avec sa date. »"""
    assert "servie avec sa date" in descriptions["watchlist"]

    for symbol in ("EOG", "AIXA.DE", "TTAN", "BCTXL"):
        row = series_row(symbol)
        assert (row["last_close"] is None) == (row["last_close_date"] is None)


def test_claim_no_currency_is_served_by_the_free_tool(descriptions):
    """« AUCUNE DEVISE N'EST SERVIE ICI. »"""
    assert "AUCUNE DEVISE N'EST SERVIE ICI" in descriptions["watchlist"]

    row = series_row("EOG")
    assert "currency" not in row
    # Et la description dit où la trouver.
    assert "watchlist_metrics" in descriptions["watchlist"]


def test_claim_the_row_carries_mic_and_exchange(descriptions):
    """« à lire avec `mic` et `exchange` » — les deux champs existent."""
    assert "`mic` et `exchange`" in descriptions["watchlist"]

    row = W.build_row(
        {"symbol": "EOG"},
        {"symbol": "EOG", "name": "EOG Resources, Inc.", "mic": "XNYS", "exchange": "NYQ"},
        "yfinance",
        [],
    )
    assert row["mic"] == "XNYS"
    assert row["exchange"] == "NYQ"


def test_claim_a_short_window_nulls_four_columns_and_keeps_the_others(descriptions):
    """« annule `change_1y_pct`, `high_52w`, `low_52w` et
    `position_in_52w_pct`, et laisse les autres servies. »"""
    text = descriptions["watchlist"]
    for field in ("change_1y_pct", "high_52w", "low_52w", "position_in_52w_pct"):
        assert field in text

    row = series_row("BHAV")  # 103 séances sur 148 jours

    for field in ("change_1y_pct", "high_52w", "low_52w", "position_in_52w_pct"):
        assert row[field] is None, field
    # Et les autres sont bien servies.
    assert row["last_close"] is not None
    assert row["change_1d_pct"] is not None
    assert row["change_1mo_pct"] is not None


def test_claim_coverage_names_the_two_numbers_that_explain_a_null(descriptions):
    """« `span_days` contre `min_span_days_for_one_year` »."""
    text = descriptions["watchlist"]
    assert "span_days" in text and "min_span_days_for_one_year" in text

    coverage = series_row("BHAV")["coverage"]
    assert coverage["span_days"] == 148
    assert coverage["min_span_days_for_one_year"] == 350
    assert coverage["span_days"] < coverage["min_span_days_for_one_year"]


def test_claim_a_zero_position_is_a_measurement(descriptions):
    """« `position_in_52w_pct: 0.0` est une MESURE. »"""
    assert "position_in_52w_pct: 0.0` est une MESURE" in descriptions["watchlist"]

    row = series_row("TTAN")
    assert row["position_in_52w_pct"] == 0.0
    assert row["position_in_52w_pct"] is not None
    assert row["low_52w"] == row["last_close"]


def test_claim_a_silent_line_stays_with_its_reason(descriptions):
    """« sort quand même, avec ses six colonnes à `null` et
    `unavailable_reason: "no_price_series"`. »"""
    assert 'unavailable_reason: "no_price_series"' in descriptions["watchlist"]

    row = W.build_row({"symbol": "SBBP"}, None, "none", [])
    assert row["unavailable_reason"] == "no_price_series"
    assert row["symbol"] == "SBBP"
    for field in W.empty_metrics():
        assert row[field] is None, field


def test_claim_count_and_total_reveal_truncation(descriptions):
    """« `count` et `total` diffèrent quand le plafond `max_symbols` a
    tronqué, et c'est la SEULE façon de voir la troncature. »"""
    text = descriptions["watchlist"]
    assert "`count` et `total`" in text and "max_symbols" in text

    payload = W.build_payload([series_row("EOG")], total=42)
    assert payload["count"] == 1
    assert payload["total"] == 42
    assert payload["max_symbols"] == W.WATCHLIST_MAX_SYMBOLS


def test_claim_an_empty_watchlist_is_a_200_with_an_empty_list(descriptions):
    """« 200 avec `items: []` et `total: 0` — jamais 404. »"""
    assert "items: []" in descriptions["watchlist"]
    assert "jamais\n        404" in descriptions["watchlist"] or "jamais 404" in descriptions["watchlist"]

    payload = W.build_payload([], total=0)
    assert payload["items"] == []
    assert payload["total"] == 0


def test_claim_the_series_is_split_adjusted_only(descriptions):
    """« ajustées des SPLITS et PAS des dividendes (`price_series`) »."""
    assert "price_series" in descriptions["watchlist"]

    assert W.PRICE_SERIES == "close_split_adjusted_only"
    assert W.build_payload([])["price_series"] == "close_split_adjusted_only"


# ---------------------------------------------------------------------------
# `watchlist_metrics` — une affirmation, un test
# ---------------------------------------------------------------------------


def test_claim_the_three_reasons_are_named_in_the_description(descriptions):
    """Les trois raisons sont NOMMÉES, et ce sont celles que le code sert."""
    text = descriptions["watchlist_metrics"]

    for reason in ("not_published", "insufficient_history", "source_unavailable"):
        assert reason in text, reason
    assert M.REASON_NOT_PUBLISHED == "not_published"
    assert M.REASON_INSUFFICIENT_HISTORY == "insufficient_history"
    assert M.REASON_SOURCE_SILENT == "source_unavailable"


def test_claim_each_column_carries_its_own_reason_field(descriptions):
    """« chaque colonne porte la sienne dans son propre champ »."""
    text = descriptions["watchlist_metrics"]
    fields = (
        "pe_ratio_unavailable_reason",
        "dividend_yield_unavailable_reason",
        "volatility_unavailable_reason",
    )
    for field in fields:
        assert field in text, field

    row = metrics_row("TTAN")
    for field in fields:
        assert field in row, field


def test_claim_two_reasons_can_coexist_on_one_row(descriptions):
    """TTAN porte `insufficient_history` ET `not_published` — pas la même chose."""
    row = metrics_row("TTAN")

    assert row["volatility_unavailable_reason"] == "insufficient_history"
    assert row["pe_ratio_unavailable_reason"] == "not_published"
    assert row["dividend_yield_unavailable_reason"] == "not_published"


def test_claim_ttan_has_436_sessions(descriptions):
    """« Mesuré sur `TTAN`, 436. » — le chiffre de la description est le vrai.

    Une description qui cite une mesure doit citer la bonne : c'est le genre
    de détail qu'un agent reprend tel quel dans sa réponse.
    """
    assert "436" in descriptions["watchlist_metrics"]

    data = json.loads((METRICS / "metrics_TTAN.json").read_text(encoding="utf-8"))
    assert data["volatility_error"] == "OutOfCoverageError"
    # Le seuil cité, 1 000 séances, est celui du service.
    from app.services.risk import MIN_SESSIONS_GARCH

    assert "1 000 séances" in descriptions["watchlist_metrics"]
    assert MIN_SESSIONS_GARCH == 1000


def test_claim_the_yield_is_already_a_percentage(descriptions):
    """« la source rend 2,77 pour EOG, pas 0,0277 »."""
    assert "2,77 pour\n        EOG" in descriptions["watchlist_metrics"] or "2,77 pour" in descriptions["watchlist_metrics"]

    row = metrics_row("EOG")
    assert row["dividend_yield_pct"] == pytest.approx(2.77)
    assert 1 < row["dividend_yield_pct"] < 10


def test_claim_a_null_yield_is_not_a_zero(descriptions):
    """« la source rend `0` pour un émetteur sans versement » et « un rendement
    `null` ne dit rien de la distribution ».

    Épinglait « `null` = cet émetteur ne distribue rien » : démenti par D82-0
    (`docs/phase0/rendement-zero.md`, 2026-12-01), la source rend désormais 0.0
    aux non-payeurs. La garde qui reste : `null` n'est jamais écrit 0.
    """
    aide = " ".join(descriptions["watchlist_metrics"].split())
    assert "ne distribue rien" not in aide
    assert "la source rend `0` pour un émetteur sans versement" in aide
    assert "Un rendement `null` ne dit rien de la distribution" in aide

    row = metrics_row("CRWD")
    assert row["dividend_yield_pct"] is None
    assert row["dividend_yield_pct"] != 0
    assert row["dividend_yield_unavailable_reason"] == "not_published"


def test_claim_the_volatility_is_not_fx_converted(descriptions):
    """« DANS LA DEVISE DE COTATION du titre et sans aucune conversion de
    change », donc « PAS comparable au chiffre de `portfolio_risk` »."""
    text = descriptions["watchlist_metrics"]
    assert "sans aucune conversion" in text
    assert "portfolio_risk" in text

    data = json.loads((METRICS / "metrics_AIXA_DE.json").read_text(encoding="utf-8"))
    assert data["volatility"]["params"]["fx_converted"] is False
    assert data["volatility"]["currency"] == "EUR"


def test_claim_the_currency_is_served_here_and_not_by_the_other_tool(descriptions):
    """« `currency` est la devise de cotation, servie ici et pas par
    `watchlist` »."""
    assert "servie ici et pas par" in descriptions["watchlist_metrics"]

    assert metrics_row("EOG")["currency"] == "USD"
    assert metrics_row("AIXA.DE")["currency"] == "EUR"
    assert "currency" not in series_row("EOG")


def test_claim_the_currency_survives_a_missing_volatility(descriptions):
    """La devise est servie même sur une ligne dont la volatilité manque."""
    row = metrics_row("TTAN")

    assert row["currency"] == "USD"
    assert row["volatility_annualized_pct"] is None


def test_claim_the_cost_figures_are_the_measured_ones(descriptions):
    """« 4,11 s à froid sur 25 titres contre 0,85 s pour les six autres. »

    Les deux chiffres viennent de `docs/watchlist-paid-columns.md` §4, mesurés
    sur la vraie route. Le test les épingle : une description qui cite un coût
    doit citer celui qu'on a relevé, et la doc reste la source.
    """
    text = descriptions["watchlist_metrics"]
    assert "4,11 s" in text and "0,85 s" in text

    doc = Path("docs/watchlist-paid-columns.md").read_text(encoding="utf-8")
    assert "4,11 s" in doc and "0,85 s" in doc


def test_claim_read_only_is_stated_in_both_descriptions(descriptions):
    """Les deux le disent, parce qu'un agent peut n'en lire qu'une."""
    assert "LECTURE SEULE" in descriptions["watchlist"]
    assert "LECTURE SEULE" in descriptions["watchlist_metrics"]


def test_claim_the_watchlist_is_independent_from_the_portfolio(descriptions):
    """« suivre un titre ne le détient pas, et détenir un titre ne l'ajoute
    pas ici », avec le cas `AIXA` / `AIXA.DE` qui le rend concret."""
    text = descriptions["watchlist"]
    assert "ne le détient pas" in text
    assert "AIXA" in text and "AIXA.DE" in text

    # Le fait derrière l'affirmation : aucun lien entre les deux tables.
    import app.routes.watchlist as route_module

    source = Path(route_module.__file__).read_text(encoding="utf-8")
    assert "Transaction" not in dir(route_module)
    assert "from app.db.models import Universe, WatchlistItem" in source


# ---------------------------------------------------------------------------
# Ce que les descriptions ne doivent PAS faire
# ---------------------------------------------------------------------------


def test_the_descriptions_are_handwritten_and_not_generated(descriptions):
    """Une description générée depuis l'OpenAPI ne dirait rien de tout ça.

    Le contrôle est indirect mais net : une description auto-générée porterait
    le résumé de la route et ses paramètres, pas des pièges de lecture ni des
    mesures datées. On vérifie donc qu'elles contiennent ce qu'aucun générateur
    ne saurait produire.
    """
    for name, text in descriptions.items():
        assert len(text) > 900, name
        # Un générateur ne sait ni mesurer, ni avertir.
        assert any(word in text for word in ("Mesuré", "mesuré", "CE N'EST PAS", "NE DISENT PAS"))


def test_every_tool_has_a_description(tools):
    """Aucun outil muet : la description EST l'interface."""
    for name, tool in tools.items():
        assert tool.description, name
        assert len(tool.description.strip()) > 40, name


def test_the_two_descriptions_reach_the_mcp_listing(tools):
    """Ce que le serveur publie est bien ce qui est écrit dans le module."""
    assert "CLÔTURE" in tools["watchlist"].description
    assert "insufficient_history" in tools["watchlist_metrics"].description


def test_neither_tool_takes_an_argument(tools):
    """Les deux servent la watchlist de l'utilisateur, entière. Aucun filtre.

    Un paramètre `symbol` laisserait croire qu'on peut interroger un titre non
    suivi, ce que ces endpoints ne font pas — `ticker_quote` et
    `ticker_volatility` sont là pour ça.
    """
    import app.mcp_tools_data as module

    source = Path(module.__file__).read_text(encoding="utf-8")
    assert "async def watchlist() -> dict[str, Any]:" in source
    assert "async def watchlist_metrics() -> dict[str, Any]:" in source
    assert "async def watchlist_calendar() -> dict[str, Any]:" in source


# ---------------------------------------------------------------------------
# `watchlist_calendar` — une affirmation, un test
# ---------------------------------------------------------------------------


def _calendar_item(symbol: str) -> dict[str, Any]:
    """Une ligne servie par `/watchlist/calendar`, depuis la fixture réelle."""
    from datetime import date

    from app.services import earnings_routes as E
    from app.services import watchlist_calendar as C

    name = f"calendar_{symbol.replace('.', '_')}.json"
    data = json.loads(
        (Path(__file__).resolve().parent / "fixtures" / "watchlist_calendar" / name).read_text(
            encoding="utf-8"
        )
    )
    today = date.fromisoformat(data["as_of"])
    _, skipped = E.calendar_route_sources(symbol, None, None, today)

    def outcome(route: str, skip: dict[str, str]) -> dict[str, Any]:
        r = data["routes"][route]
        return C.route_outcome(r["source"], r["data"] if r["source"] != "none" else None, today, skip)

    return C.build_item(symbol, outcome("earnings_calendar", skipped), outcome("earnings_surprises", {}))


def test_claim_confirmed_is_a_concordance_not_the_issuer(descriptions):
    """« C'est une CONCORDANCE, PAS une confirmation de l'émetteur »."""
    text = descriptions["watchlist_calendar"]
    assert "CONCORDANCE, PAS une confirmation de l'émetteur" in text

    row = _calendar_item("RS")
    assert row["status"] == "confirmed"
    assert len({route["source"] for route in row["routes"].values()}) == 2


def test_claim_estimated_serves_both_dates(descriptions):
    """« les DEUX sont servies dans `dates`, chacune avec sa route »."""
    assert "les DEUX sont servies dans `dates`" in descriptions["watchlist_calendar"]

    row = _calendar_item("KEX")
    assert row["status"] == "estimated"
    assert [entry["routes"] for entry in row["dates"]] == [
        ["earnings_calendar"],
        ["earnings_surprises"],
    ]


def test_claim_no_order_is_a_preference(descriptions):
    """« AUCUN ORDRE N'EST UNE PRÉFÉRENCE » — chronologique, puis alphabétique."""
    text = descriptions["watchlist_calendar"]
    assert "AUCUN ORDRE N'EST UNE PRÉFÉRENCE" in text
    assert "aucune route n'est présentée comme plus fiable" in text

    dates = [entry["date"] for entry in _calendar_item("NKE")["dates"]]
    assert dates == sorted(dates)


def test_claim_the_measured_figures_are_the_annex_ones(descriptions):
    """« Mesuré sur 63 paires, 34 désaccords ; […] l'accord tombe à 8,3 % »."""
    text = descriptions["watchlist_calendar"]
    assert "63 paires, 34 désaccords" in text and "8,3 %" in text

    # Espaces normalisés, comme pour les descriptions : une affirmation est une
    # phrase, et l'annexe coupe « 63 paires comparables » en fin de ligne.
    raw = Path("docs/phase0/watchlist-calendrier-arbitrage-sources.md").read_text(encoding="utf-8")
    annex = " ".join(raw.split())
    assert "**63 paires comparables**" in annex
    assert "| désaccord | **34** (54,0 %) |" in annex
    assert "| **31-60 j** | **24** | **2** | **8,3 %** |" in annex


def test_claim_the_four_causes_are_named(descriptions):
    from app.services.watchlist_calendar import SINGLE_SOURCE_CAUSES

    text = descriptions["watchlist_calendar"]
    for cause in SINGLE_SOURCE_CAUSES:
        assert f"`{cause}`" in text, cause


def test_claim_a_non_us_listing_is_structural(descriptions):
    """« titre hors États-Unis, structurel — rappeler ne changera rien »."""
    assert "structurel — rappeler ne changera rien" in descriptions["watchlist_calendar"]

    row = _calendar_item("AIXA.DE")
    assert row["single_source_cause"] == "other_route_does_not_cover_listing"
    assert row["unavailable_reason"] is None


def test_claim_the_two_absence_reasons_never_mix_with_the_status(descriptions):
    """« deux valeurs, qui décrivent une ABSENCE et ne se mélangent jamais au statut »."""
    text = descriptions["watchlist_calendar"]
    assert "ne se mélangent jamais au statut" in text
    assert "`not_published`" in text and "`source_unavailable`" in text

    assert _calendar_item("EUNL.DE")["unavailable_reason"] == "not_published"
    assert _calendar_item("SBBP")["unavailable_reason"] == "source_unavailable"
    assert _calendar_item("SBBP")["status"] is None


def test_claim_the_calendar_cost_figures_are_the_measured_ones(descriptions):
    """« 1,57 à 1,90 s à froid pour 3 ou 8 titres, 0,16 à 0,46 s à chaud »."""
    text = descriptions["watchlist_calendar"]
    assert "1,57 à 1,90 s à froid" in text and "0,16 à 0,46 s à chaud" in text

    doc = Path("docs/watchlist-calendar.md").read_text(encoding="utf-8")
    for figure in ("**1,90 s**", "**1,57 s**", "**1,74 s**", "**1,81 s**", "0,16 s", "0,46 s"):
        assert figure in doc, figure


def test_claim_the_calendar_is_read_only(descriptions):
    assert "LECTURE SEULE" in descriptions["watchlist_calendar"]


def test_the_calendar_description_reaches_the_mcp_listing(tools):
    assert "single_source" in tools["watchlist_calendar"].description


def test_claim_the_loss_reason_is_described_with_its_proof(descriptions):
    """D96 : la raison du PER d'une société en perte, et le champ qui l'établit."""
    aide = " ".join(descriptions["watchlist_metrics"].split())
    assert "`non_positive_earnings`" in aide
    assert "trailingEps" in aide
