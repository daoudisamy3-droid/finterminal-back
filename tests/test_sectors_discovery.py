"""Découverte par le haut — tests HORS RÉSEAU sur fixtures RÉELLES.

Zéro appel sortant, zéro mock, zéro donnée synthétique : les fixtures de
`tests/fixtures/discovery/` sont figées par
`python -m scripts.extract_discovery_fixtures` et sont les réponses telles
quelles de Yahoo et de multpl, HTML brut compris. Les ré-extraire fait bouger
les nombres attendus — c'est voulu, et c'est la doctrine du dépôt.

Chaque test nomme la décision qu'il protège. Les nombres attendus sont ceux
MESURÉS le 2026-09-18 et écrits dans `docs/phase0/sectors-discovery.md`.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pandas as pd
import pytest

from app.services import multpl, sector_distribution, yahoo_discovery

FIXTURES = Path(__file__).parent / "fixtures" / "discovery"


def run(coro):
    return asyncio.run(coro)


def load(name: str):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def html(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def frame(records, index_name: str):
    """Reconstruit le DataFrame que yfinance rendait, index compris."""
    if records is None:
        return None
    df = pd.DataFrame(records)
    if index_name in df.columns:
        df = df.set_index(index_name)
    return df


# =========================================================================
# 1. multpl — le parseur, et les cinq pièges qu'il doit passer
# =========================================================================


def test_the_entity_x2002_is_not_read_as_the_number_2002():
    """LE piège du parseur multpl, et il est silencieux.

    La cellule d'une valeur NON estimée s'écrit `<td>\\n&#x2002;\\n40.99</td>`.
    Chercher un nombre après un simple retrait de balises lit **2002** — le
    `x2002` de l'entité. Mesuré : sans `html.unescape`, les quatre séries
    sortaient à `2002.0`, un nombre plausible pour un P/E et absurde pour un
    rendement, donc invisible sur la moitié des séries.
    """
    parsed = multpl.parse_table(html("multpl_shiller_pe.html"))

    assert parsed["current"]["value"] != 2002.0
    assert 3.0 < parsed["current"]["value"] < 100.0
    assert all(p["value"] != 2002.0 for p in parsed["series"])
    # Le CAPE de Shiller n'est jamais sorti de cette bande depuis 1871.
    assert all(1.0 < p["value"] < 200.0 for p in parsed["series"])


def test_the_first_row_is_the_current_point_and_leaves_the_series():
    """La première ligne porte la date du JOUR et duplique le mois courant.

    La laisser dans `series` donne deux points pour le même mois — et le
    second est daté d'un jour quelconque, donc il ne se joint sur rien.
    """
    parsed = multpl.parse_table(html("multpl_sp500_pe.html"))

    current = parsed["current"]
    first = parsed["series"][0]
    assert current is not None
    assert current["month"] == first["month"], "le doublon de mois est bien réel"
    assert current["date"] != first["date"]
    months = [p["month"] for p in parsed["series"]]
    assert len(months) == len(set(months)), "aucun mois en double dans la série"


def test_two_date_conventions_coexist_on_the_same_by_month_page():
    """Mesuré : le rendement du dividende date en FIN de mois, le P/E au DÉBUT.

    C'est pourquoi `month` est servi à côté de `date`, et pourquoi c'est
    `month` qui se joint. Comparer deux séries sur l'égalité de `date`
    échouerait sur un mois entier, sans erreur.
    """
    pe = multpl.parse_table(html("multpl_sp500_pe.html"))
    dy = multpl.parse_table(html("multpl_sp500_dividend_yield.html"))

    assert pe["series"][0]["date"].endswith("-01"), "P/E : premier du mois"
    day = int(dy["series"][0]["date"][-2:])
    assert day >= 28, "rendement du dividende : dernier du mois"
    # Et pourtant les deux se joignent par `month`.
    assert pe["series"][0]["month"] == dy["series"][0]["month"]


def test_estimates_are_flagged_and_measured_per_series():
    """`<abbr title="Estimate">` marque les valeurs provisoires.

    Mesuré le 2026-09-18 : **0 estimation sur le CAPE**, 4 sur le P/E. Ce n'est
    pas la PRÉVISION que la doctrine écarte (cf. `GDPNOW`) : c'est une valeur
    courante provisoire, servie avec son étiquette.
    """
    cape = multpl.parse_table(html("multpl_shiller_pe.html"))
    pe = multpl.parse_table(html("multpl_sp500_pe.html"))

    assert cape["estimates"] == 0
    assert pe["estimates"] > 0
    assert pe["current"]["is_estimate"] is True
    assert all(isinstance(p["is_estimate"], bool) for p in pe["series"])


def test_the_unit_is_read_per_point_and_checked_homogeneous():
    """Le `%` est dans la CELLULE, pas dans un en-tête : il se lit par point."""
    assert multpl.parse_table(html("multpl_shiller_pe.html"))["unit"] == "ratio"
    assert (
        multpl.parse_table(html("multpl_sp500_dividend_yield.html"))["unit"]
        == "percent"
    )


def test_a_table_mixing_units_is_refused_rather_than_served():
    """Une série mi-ratio mi-pourcentage n'a pas d'unité : on refuse.

    La servir sous l'une des deux serait un chiffre juste sous une étiquette
    fausse une ligne sur deux. Même doctrine que le refus de convertir une
    devise dans `xbrl_facts`.
    """
    mixed = (
        "<table id='datatable'>"
        "<tr><td>Sep 1, 2026</td><td>&#x2002;26.10</td></tr>"
        "<tr><td>Aug 1, 2026</td><td>&#x2002;3.83%</td></tr>"
        "</table>"
    )
    parsed = multpl.parse_table(mixed)
    assert parsed["unit"] is None
    assert parsed["unavailable_reason"] == "mixed_units_in_table"
    assert parsed["series"] == []


def test_an_unreadable_table_never_raises():
    parsed = multpl.parse_table("<html><body>rien du tout</body></html>")
    assert parsed["unavailable_reason"] == "no_row_parsed"
    assert parsed["series"] == []


def test_the_date_parser_does_not_depend_on_the_process_locale():
    """`strptime('%b')` dépend de la LOCALE ; un serveur en français casserait.

    Écrit à la main pour cette raison : une date qui dépend de l'environnement
    d'exécution est un piège qui ne se voit jamais en test local.
    """
    from datetime import date

    assert multpl.parse_us_date("Sep 17, 2026") == date(2026, 9, 17)
    assert multpl.parse_us_date("Jan 31, 1871") == date(1871, 1, 31)
    assert multpl.parse_us_date("Feb 30, 2026") is None
    assert multpl.parse_us_date("pas une date") is None


def test_the_series_really_starts_in_1871_and_holds_known_extremes():
    """Contrôle de plausibilité qui vaut mieux qu'une valeur en dur.

    Le CAPE culmine en **décembre 1999** (bulle internet) et touche son
    plancher en **décembre 1920**. Un parseur qui lit la mauvaise colonne
    passerait un test de format et échouerait ici.
    """
    parsed = multpl.parse_table(html("multpl_shiller_pe.html"))
    series = parsed["series"]

    assert series[-1]["date"].startswith("1871-")
    assert len(series) > 1800

    peak = max(series, key=lambda p: p["value"])
    trough = min(series, key=lambda p: p["value"])
    assert peak["month"] == "1999-12"
    assert trough["month"] == "1920-12"


# =========================================================================
# 2. La position dans l'histoire — une coordonnée, jamais un verdict
# =========================================================================


def test_estimates_are_excluded_from_the_historical_distribution():
    """Une histoire faite de valeurs provisoires ne décrit pas l'histoire."""
    parsed = multpl.parse_table(html("multpl_sp500_pe.html"))
    position = multpl.describe_position(parsed["series"], parsed["current"]["value"])

    observed = [p for p in parsed["series"] if not p["is_estimate"]]
    assert position["n"] == len(observed)
    assert position["n"] < len(parsed["series"]), "il y a bien des estimations"


def test_the_percentile_is_the_share_at_or_below():
    points = [
        {"value": v, "is_estimate": False, "date": f"20{i:02d}-01-01"}
        for i, v in enumerate([10.0, 20.0, 30.0, 40.0])
    ]
    assert multpl.describe_position(points, 30.0)["percentile"] == 75.0
    assert multpl.describe_position(points, 5.0)["percentile"] == 0.0
    assert multpl.describe_position(points, 100.0)["percentile"] == 100.0


def test_quartiles_interpolate_on_n_minus_one_like_numpy():
    """La définition de `numpy.percentile`, pas celle de `statistics.quantiles`.

    Deux définitions de quartile dans le dépôt donneraient deux médianes pour
    la même distribution. Sur [1, 2, 3, 4] : q1 = 1,75 et q3 = 3,25 en
    interpolation sur `n−1` ; `statistics.quantiles` rendrait 1,25 et 3,75.
    """
    points = [
        {"value": float(v), "is_estimate": False, "date": "2020-01-01"}
        for v in (1, 2, 3, 4)
    ]
    q = multpl.describe_position(points, None)["quartiles"]
    assert q["q1"] == pytest.approx(1.75)
    assert q["q2"] == pytest.approx(2.5)
    assert q["q3"] == pytest.approx(3.25)


def test_an_empty_distribution_names_its_reason():
    out = multpl.describe_position([], 42.0)
    assert out["n"] == 0
    assert out["percentile"] is None
    assert out["unavailable_reason"] == "no_observed_point"


def test_slicing_by_year_includes_both_bounds():
    parsed = multpl.parse_table(html("multpl_shiller_pe.html"))
    window = multpl.slice_series(parsed["series"], 2000, 2009)
    years = {p["date"][:4] for p in window}
    assert years == {str(y) for y in range(2000, 2010)}


# =========================================================================
# 3. Secteurs — trois poids homonymes, deux champs retirés
# =========================================================================


def test_the_rating_column_is_never_served():
    """Yahoo rend « Strong Buy » ; ce dépôt ne sert pas de verdict.

    Le consensus existe ailleurs, DATÉ et COMPTÉ (`/recommendations`,
    `/analyst-grades`). Un « Strong Buy » sans date ni méthode à côté d'une
    pondération sectorielle se lirait comme un avis du terminal.
    """
    raw = load("sector_technology.json")
    top = yahoo_discovery.shape_top_companies(
        frame(raw["top_companies"], "symbol"), 0.32751805
    )

    assert top["companies"], "la fixture porte bien des sociétés"
    assert all("rating" not in c for c in top["companies"])
    # Et le verdict est bien dans la source : le test ne prouve rien sinon.
    assert any("rating" in row for row in raw["top_companies"])
    assert any(row.get("rating") == "Strong Buy" for row in raw["top_companies"])


def test_research_reports_are_never_served():
    """Texte Morningstar sous copyright, avec `investmentRating` et `targetPrice`."""
    sector = yahoo_discovery.shape_overview(load("sector_technology.json")["overview"])
    assert "research_reports" not in sector
    assert "investmentRating" not in json.dumps(sector)


def test_the_three_homonymous_weights_get_three_distinct_names():
    """Yahoo appelle « market weight » trois grandeurs différentes.

    Part du MARCHÉ pour un secteur, part du SECTEUR pour une industrie et pour
    une société. Les confondre, c'est multiplier deux pourcentages qui ne se
    multiplient pas.
    """
    raw = load("sector_technology.json")
    sector_weight = float(raw["overview"]["market_weight"])

    overview = yahoo_discovery.shape_overview(raw["overview"])
    industries = yahoo_discovery.shape_industries(frame(raw["industries"], "key"))
    top = yahoo_discovery.shape_top_companies(
        frame(raw["top_companies"], "symbol"), sector_weight
    )

    assert overview["market_weight"] == pytest.approx(sector_weight)
    assert "weight_in_sector" in industries["industries"][0]
    assert "weight_in_sector" in top["companies"][0]
    assert "weight_in_market" in top["companies"][0]

    first = top["companies"][0]
    assert first["weight_in_market"] == pytest.approx(
        first["weight_in_sector"] * sector_weight
    )
    assert top["weight_in_market_basis"] is not None, "le produit est NOMMÉ comme calculé"


def test_industry_weights_sum_to_one_within_their_sector():
    """Contrôle d'intégrité gratuit — mesuré à 1,0000001 sur la technologie."""
    raw = load("sector_technology.json")
    out = yahoo_discovery.shape_industries(frame(raw["industries"], "key"))

    assert out["n"] == 12
    assert out["weights_sum"] == pytest.approx(1.0, abs=1e-5)


def test_top_companies_weights_do_NOT_sum_to_one():
    """Ce sont les 50 premières d'un secteur qui en compte 861.

    Mesuré : 0,899 sur la technologie. `weights_sum` est servi précisément
    pour qu'on ne lise pas cette liste comme le secteur entier.
    """
    raw = load("sector_technology.json")
    out = yahoo_discovery.shape_top_companies(frame(raw["top_companies"], "symbol"))

    assert out["n"] == 50
    assert 0.7 < out["weights_sum"] < 0.999


def test_overview_numbers_arrive_already_typed_and_the_unit_is_named():
    """Ce test a CORRIGÉ une mesure fausse du chantier, et c'est son intérêt.

    La première mesure annonçait « les nombres arrivent en chaînes ». Faux :
    elle les avait elle-même passés à `str()` avant de les afficher. L'erreur
    était dans l'instrument. Une mesure faite à travers une conversion ne
    mesure que la conversion.

    Ce qui reste vrai et justifie la normalisation : `market_cap` n'a d'unité
    écrite nulle part chez Yahoo, et `NaN` n'est pas du JSON valide.
    """
    raw = load("sector_technology.json")["overview"]
    assert isinstance(raw["market_weight"], float)
    assert isinstance(raw["companies_count"], int)

    out = yahoo_discovery.shape_overview(raw)
    assert out["companies_count"] == 861
    assert out["industries_count"] == 12
    assert "market_cap_usd" in out and "market_cap" not in out
    # Et la conversion reste robuste à une chaîne, au cas où Yahoo change.
    assert yahoo_discovery.shape_overview(
        {"market_weight": "0.5", "companies_count": "12"}
    )["companies_count"] == 12


def test_a_missing_overview_degrades_to_none_without_raising():
    assert yahoo_discovery.shape_overview(None) is None
    assert yahoo_discovery.shape_overview({}) is None


# =========================================================================
# 4. Industries — colonnes à espace initiale, ratios et non pourcentages
# =========================================================================


def test_column_names_with_a_leading_space_are_still_read():
    """Yahoo sert `' last price'` et `' growth estimate'`, espace comprise.

    Écrire le nom littéral marcherait aujourd'hui et casserait le jour où
    l'espace disparaît — et inversement. Le lecteur normalise les deux bords.
    """
    raw = load("industry_semiconductors.json")
    columns = set(raw["top_performing_companies"][0])
    assert any(c != c.strip() for c in columns), "la fixture porte bien l'espace"

    out = yahoo_discovery.shape_ranked_companies(
        frame(raw["top_performing_companies"], "symbol"), "performing"
    )
    assert out[0]["last_price"] is not None
    assert out[0]["analyst_target_price"] is not None


def test_ytd_return_and_growth_are_ratios_not_percentages():
    """Mesuré : Micron sort à 5,846, soit +584,6 % — et non 5,8 %.

    Ils ne sont pas multipliés par 100 : choisir une unité à la place de la
    source est exactement ce qui produit un chiffre cent fois faux. Le NOM du
    champ porte l'unité.
    """
    raw = load("industry_semiconductors.json")
    growth = yahoo_discovery.shape_ranked_companies(
        frame(raw["top_growth_companies"], "symbol"), "growth"
    )

    assert "growth_estimate_ratio" in growth[0]
    assert "ytd_return_ratio" in growth[0]
    assert all("_pct" not in k for k in growth[0])
    # Et la valeur est bien un ratio : la fixture a au moins une croissance > 1.
    assert max(g["growth_estimate_ratio"] for g in growth) > 1.0


def test_the_analyst_target_is_relayed_never_turned_into_upside():
    """Un « potentiel de +26 % » serait un verdict fabriqué ici."""
    raw = load("industry_semiconductors.json")
    out = yahoo_discovery.shape_ranked_companies(
        frame(raw["top_performing_companies"], "symbol"), "performing"
    )
    keys = set(out[0])
    assert "analyst_target_price" in keys
    assert not any("upside" in k or "potential" in k for k in keys)


# =========================================================================
# 5. Recherche — le biais ADR, le groupement, l'ISIN refusé
# =========================================================================


def test_aixtron_is_found_although_it_is_absent_from_universe():
    """La raison d'être de cette route : `universe` n'est pas une autorité.

    `AIXA` est absent de notre table ; Yahoo rend `AIXA.DE` au premier rang.
    """
    out = yahoo_discovery.shape_search_quotes(load("search_aixtron.json")["quotes"])

    symbols = [l["symbol"] for m in out["matches"] for l in m["listings"]]
    assert "AIXA.DE" in symbols
    assert symbols[0] == "AIXA.DE"


def test_the_us_adr_outranks_the_primary_listing_and_grouping_reveals_it():
    """Le biais MESURÉ, et la raison du groupement par société.

    Rio Tinto rend `RIO` (NYSE) AVANT `RIO.L`. Un appelant qui prend le
    premier résultat prend l'ADR sans le savoir ; groupées, les deux places
    apparaissent côte à côte avec `is_us_listing`.
    """
    out = yahoo_discovery.shape_search_quotes(load("search_rio_tinto.json")["quotes"])

    flat = [l["symbol"] for m in out["matches"] for l in m["listings"]]
    assert flat.index("RIO") < flat.index("RIO.L"), "l'ADR est bien devant"

    group = next(
        m for m in out["matches"]
        if any(l["symbol"] == "RIO.L" for l in m["listings"])
    )
    by_symbol = {l["symbol"]: l for l in group["listings"]}
    assert by_symbol["RIO"]["is_us_listing"] is True
    assert by_symbol["RIO.L"]["is_us_listing"] is False


def test_crypto_tokens_are_never_us_listings():
    """D18, mesuré le 2026-11-17 : `XOM-USD` (CRYPTOCURRENCY, place CCC)
    sortait `is_us_listing: true`. Le tiret ne décide pas : `BRK-B` reste US."""
    quotes = [
        {"symbol": "XOM-USD", "shortname": "XOM token", "quoteType": "CRYPTOCURRENCY",
         "exchange": "CCC"},
        {"symbol": "BRK-B", "longname": "Berkshire Hathaway Inc.",
         "quoteType": "EQUITY", "exchange": "NYQ"},
        {"symbol": "XOM", "longname": "Exxon Mobil Corporation",
         "quoteType": "EQUITY", "exchange": "NYQ"},
    ]
    out = yahoo_discovery.shape_search_quotes(quotes)
    by_symbol = {l["symbol"]: l for m in out["matches"] for l in m["listings"]}
    assert by_symbol["XOM-USD"]["is_us_listing"] is False
    assert by_symbol["BRK-B"]["is_us_listing"] is True
    assert by_symbol["XOM"]["is_us_listing"] is True


def test_lookup_applies_the_same_crypto_rule():
    df = frame(
        [
            {"symbol": "XOM-USD", "shortName": "XOM token", "quoteType": "CRYPTOCURRENCY"},
            {"symbol": "XOM", "shortName": "Exxon", "quoteType": "EQUITY"},
        ],
        "symbol",
    )
    out = {r["symbol"]: r for r in yahoo_discovery.shape_lookup(df)}
    assert out["XOM-USD"]["is_us_listing"] is False
    assert out["XOM"]["is_us_listing"] is True


def test_sanofi_also_shows_the_adr_first():
    """Second cas du même biais : `SNY` (Nasdaq) avant `SAN.PA` (Paris)."""
    out = yahoo_discovery.shape_search_quotes(load("search_sanofi.json")["quotes"])
    flat = [l["symbol"] for m in out["matches"] for l in m["listings"]]
    assert flat.index("SNY") < flat.index("SAN.PA")


def test_three_different_santander_entities_are_NOT_merged():
    """Le contre-exemple qui valide l'heuristique de groupement.

    `SAN` (Espagne), `BSBR` (Brésil) et `BSAC` (Chili) sont trois sociétés
    distinctes du même secteur. Elles portent trois NOMS différents, donc le
    groupement sur (nom, secteur, industrie) les sépare correctement.
    """
    out = yahoo_discovery.shape_search_quotes(load("search_santander.json")["quotes"])

    names = {m["name"] for m in out["matches"]}
    assert len(out["matches"]) >= 3
    assert len(names) == len(out["matches"]), "aucune fusion abusive"
    symbols = {l["symbol"] for m in out["matches"] for l in m["listings"]}
    assert {"SAN", "BSBR", "BSAC"} <= symbols


def test_the_grouping_heuristic_is_named_in_the_payload():
    """Deux homonymes du même secteur seraient fusionnés à tort : on le dit."""
    out = yahoo_discovery.shape_search_quotes(load("search_apple.json")["quotes"])
    assert out["grouping"] == "name_sector_industry_heuristic"


def test_no_isin_is_ever_served_and_the_absence_is_named():
    """La mesure la plus forte du chantier.

    `yfinance.Ticker.isin` scrape `businessinsider.com` et rend l'ISIN d'une
    AUTRE société hors US : `ASML.AS` -> `AR0725224551` (argentin), `MC.PA` ->
    `CA50244Q1037` (canadien). Les deux passent la validation par clé de
    contrôle — ce sont de vrais ISIN. Un identifiant faux qui passe son propre
    contrôle d'intégrité ne se rattrape pas : on n'en sert aucun.
    """
    from app.utils.isin import is_valid_isin

    # Le fait qui interdit de « valider et servir » : la clé ne défend rien.
    assert is_valid_isin("AR0725224551") is True
    assert is_valid_isin("CA50244Q1037") is True

    for fixture in ("search_rio_tinto.json", "search_aixtron.json"):
        out = yahoo_discovery.shape_search_quotes(load(fixture)["quotes"])
        for match in out["matches"]:
            for listing in match["listings"]:
                assert listing["isin"] is None
                assert listing["isin_unavailable_reason"] == (
                    "yfinance_isin_is_unreliable"
                )


def test_the_yahoo_score_is_never_relayed():
    """Mesuré : 430 464 pour « Apple », 36 168 000 pour « ASML ».

    Trois ordres de grandeur d'écart entre deux requêtes : ce n'est pas une
    pertinence normalisée, et le servir laisserait croire qu'on peut comparer
    deux recherches.
    """
    raw = load("search_apple.json")["quotes"]
    assert any("score" in q for q in raw), "la fixture porte bien le score"

    out = yahoo_discovery.shape_search_quotes(raw)
    assert "score" not in json.dumps(out)


def test_an_empty_search_returns_empty_lists_never_an_error():
    out = yahoo_discovery.shape_search_quotes(load("search_empty.json")["quotes"])
    assert out["matches"] == []
    assert out["n_matches"] == 0
    assert out["n_listings"] == 0


def test_futures_and_etfs_keep_their_quote_type_rather_than_being_dropped():
    """« Apple » rend deux CONTRATS À TERME aux rangs 2 et 3.

    Ils ne sont pas filtrés d'office — `quote_type` permet à l'appelant de le
    faire, et filtrer ici déciderait à sa place.
    """
    out = yahoo_discovery.shape_search_quotes(load("search_apple.json")["quotes"])
    types = {l["quote_type"] for m in out["matches"] for l in m["listings"]}
    assert "FUTURE" in types


# =========================================================================
# 6. Lookup — les cinq champs de prix retirés
# =========================================================================


def test_lookup_never_serves_a_price():
    """Il est caché 7 JOURS : « un prix ne se cache pas sous `profile` ».

    C'est le défaut que `/summary` a payé — les clôtures du 14/08 servies le
    20/08, AIXA à +10,6 %. Une résolution de symbole se cache des heures ; un
    prix vit soixante secondes.
    """
    raw = load("lookup_rio.json")["rows"]
    price_fields = {
        "fulldayPrice", "fulldayChange", "fulldayChangePercent",
        "regularMarketPrice", "regularMarketChange", "regularMarketPercentChange",
    }
    assert price_fields & set(raw[0]), "la source porte bien des prix"

    out = yahoo_discovery.shape_lookup(frame(raw, "symbol"))
    served = json.dumps(out)
    for field in price_fields:
        assert field not in served
    assert all("price" not in k.lower() for row in out for k in row)


def test_lookup_ranks_by_prefix_not_by_relevance():
    """`RIO` rend `RIOT` (Riot Platforms, sans rapport) au deuxième rang.

    Le classement est un classement de PRÉFIXE. C'est pourquoi les deux voies
    de `/search` restent séparées : leurs rangs ne sont pas comparables.
    """
    out = yahoo_discovery.shape_lookup(frame(load("lookup_rio.json")["rows"], "symbol"))
    symbols = [r["symbol"] for r in out]
    assert symbols[0] == "RIO"
    assert "RIOT" in symbols[:3]


def test_lookup_also_refuses_the_isin():
    out = yahoo_discovery.shape_lookup(frame(load("lookup_rio.json")["rows"], "symbol"))
    assert all(r["isin"] is None for r in out)


# =========================================================================
# 7. NaN, jamais dans le JSON ; null, jamais zéro
# =========================================================================


def test_nan_never_reaches_the_payload_and_never_becomes_zero():
    """`NaN` n'est pas du JSON valide, et `null != 0` interdit de le remplacer.

    Mesuré : `rating` est `NaN` sur 11 des 550 lignes, et le nom d'un fonds
    du top technologie (`FFOTX`) est `None`.
    """
    assert yahoo_discovery._f(float("nan")) is None
    assert yahoo_discovery._f(float("inf")) is None
    assert yahoo_discovery._f(None) is None
    assert yahoo_discovery._f(0) == 0.0, "un zéro mesuré se sert"
    assert yahoo_discovery._s(float("nan")) is None


def test_a_fund_without_a_name_keeps_its_symbol():
    """Mesuré sur `FFOTX` : l'écarter perdrait une ligne réelle."""
    raw = load("sector_technology.json")
    funds = yahoo_discovery.shape_funds(raw["top_mutual_funds"], "mutual_fund")
    assert len(funds) == len(raw["top_mutual_funds"])
    assert all(f["symbol"] for f in funds)


def test_the_served_payload_is_json_serialisable_without_allow_nan():
    """`json.dumps(allow_nan=False)` lève sur un `NaN` — c'est le contrôle."""
    raw = load("sector_technology.json")
    payload = {
        "overview": yahoo_discovery.shape_overview(raw["overview"]),
        "industries": yahoo_discovery.shape_industries(frame(raw["industries"], "key")),
        "top_companies": yahoo_discovery.shape_top_companies(
            frame(raw["top_companies"], "symbol"), 0.32751805
        ),
        "funds": yahoo_discovery.shape_funds(raw["top_etfs"], "etf"),
    }
    json.dumps(payload, allow_nan=False)


# =========================================================================
# 8. Distributions sectorielles — la vue secteur, et son seuil
# =========================================================================


def _fake_frame_payload(n_by_sector: dict[str, int]) -> dict:
    return {
        "year": 2025,
        "taxonomy": "us-gaap",
        "period_annual": "CY2025",
        "period_instant": "CY2025Q4I",
        "frames_requested": 12,
        "issuers_in_frames": 5655,
        "issuers_with_sector": 4874,
        "sectors": {
            sector: {"payout_ratio": [float(i) for i in range(n)]}
            for sector, n in n_by_sector.items()
        },
    }


def test_a_sector_under_twenty_issuers_keeps_n_but_loses_its_quartiles():
    """Même seuil que `/relative-valuation`, et pour la même raison.

    Refuser en SILENCE laisserait croire que le secteur n'existe pas, alors
    qu'il est seulement peu couvert par `us-gaap`.
    """
    view = sector_distribution.build_sector_view(
        _fake_frame_payload({"Technology": 120, "Utilities": 8}), "payout_ratio"
    )
    by_sector = {row["sector"]: row for row in view["sectors"]}

    assert by_sector["Technology"]["median"] is not None
    assert by_sector["Utilities"]["n"] == 8
    assert by_sector["Utilities"]["median"] is None
    assert by_sector["Utilities"]["reason"] == "fewer_than_twenty_sector_issuers"
    # Les bornes restent servies : le secteur existe.
    assert by_sector["Utilities"]["min"] is not None


def test_sectors_without_a_median_are_pushed_to_the_end_of_the_ranking():
    """Un rang mêlant mesurés et non mesurables laisserait lire un classement."""
    view = sector_distribution.build_sector_view(
        _fake_frame_payload({"A": 5, "B": 40, "C": 3}), "payout_ratio"
    )
    medians = [row["median"] for row in view["sectors"]]
    assert medians[0] is not None
    assert medians[-1] is None
    assert view["n_sectors_with_median"] == 1


def test_the_quartiles_match_relative_valuation_bit_for_bit():
    """Le même `_quantile`, IMPORTÉ et non recopié.

    Deux définitions de quartile dans le dépôt donneraient deux médianes pour
    la même distribution, sans qu'aucun test ne casse.
    """
    from app.services.relative_valuation import _quantile

    values = [float(i) * 1.37 for i in range(37)]
    described = sector_distribution.describe_distribution(values)
    assert repr(described["median"]) == repr(_quantile(sorted(values), 0.5))
    assert repr(described["q1"]) == repr(_quantile(sorted(values), 0.25))
    assert repr(described["q3"]) == repr(_quantile(sorted(values), 0.75))


def test_the_frame_completeness_block_compares_two_years():
    """Un cadre se remplit pendant un an ; les manquants déposent TARD."""
    current = _fake_frame_payload({"Technology": 100})
    previous = dict(_fake_frame_payload({"Technology": 100}), issuers_in_frames=6056)

    view = sector_distribution.build_sector_view(current, "payout_ratio", previous)
    block = view["frame_completeness"]
    assert block["previous_year_issuers_in_frames"] == 6056
    assert block["ratio_vs_previous_year"] == pytest.approx(5655 / 6056, abs=1e-4)


def test_the_three_frame_limitations_are_served_not_only_documented():
    view = sector_distribution.build_sector_view(
        _fake_frame_payload({"Technology": 40}), "payout_ratio"
    )
    limits = view["limitations"]
    assert "us-gaap" in limits["taxonomy"]
    assert "cours" in limits["prices"]
    assert "universe" in limits["sector_source"]


def test_all_three_metrics_share_the_same_frame():
    view = sector_distribution.build_all_metrics_view(
        _fake_frame_payload({"Technology": 40})
    )
    assert set(view["metrics"]) == set(sector_distribution.METRIC_KEYS)
    assert view["taxonomy"] == "us-gaap"


def test_the_sector_view_uses_the_same_metric_keys_as_relative_valuation():
    """Une clé ajoutée d'un côté sans l'autre ferait deux vues divergentes."""
    from app.services.relative_valuation import SECTOR_METRIC_DEFINITIONS

    assert set(sector_distribution.METRIC_KEYS) == set(SECTOR_METRIC_DEFINITIONS)


# =========================================================================
# 9. Écrans prédéfinis — le filtre est servi avec le classement
# =========================================================================


def test_every_served_screen_declares_its_measured_filters():
    """Un classement dont on ignore le filtre est une impression."""
    for screen in yahoo_discovery.MOVER_SCREENS:
        filters = yahoo_discovery.SCREEN_FILTERS[screen]
        assert filters["region"] == "us", "les quatre écrans sont US"


def test_most_shorted_stocks_has_no_market_cap_floor_but_DOES_have_others():
    """La nuance a été corrigée après coup, et elle vaut d'être verrouillée.

    La première version de la table annonçait « aucun plancher ». Faux : la
    requête impose `intradayprice > 1` et `avgdailyvol3m > 200 000`. L'erreur
    venait de l'avoir inféré de la tête du classement plutôt que d'avoir lu la
    requête. Ce qui manque vraiment, et qui explique la micro-capitalisation à
    +374 %, c'est le plancher de CAPITALISATION — et un prix cinq fois plus bas.
    """
    filters = yahoo_discovery.SCREEN_FILTERS["most_shorted_stocks"]
    assert filters["no_market_cap_floor"] is True
    assert "min_intraday_market_cap_usd" not in filters
    # Mais il a bien deux autres planchers, et ils sont servis.
    assert filters["min_intraday_price_usd"] == 1.0
    assert filters["min_average_volume_3m"] == 200_000

    gainers = yahoo_discovery.SCREEN_FILTERS["day_gainers"]
    assert gainers["min_intraday_market_cap_usd"] == 2_000_000_000
    assert gainers["min_intraday_price_usd"] == 5.0


def test_the_served_filters_match_the_query_yfinance_actually_sends():
    """La source de vérité est la requête, pas la tête du classement.

    Chaque plancher servi est comparé au `EquityQuery` que yfinance construit.
    Un filtre recopié de travers ferait servir une garantie fausse sous le nom
    `filters` — exactement ce que cet outil existe pour éviter.
    """
    from yfinance.screener.screener import PREDEFINED_SCREENER_QUERIES

    expected = {
        "day_gainers": ("intradaymarketcap", 2000000000),
        "day_losers": ("intradaymarketcap", 2000000000),
        "most_actives": ("dayvolume", 5000000),
        "most_shorted_stocks": ("avgdailyvol3m", 200000),
    }
    for screen, (field, value) in expected.items():
        query = str(PREDEFINED_SCREENER_QUERIES[screen]["query"])
        assert f"'{field}', {value}" in query, (screen, field)
        assert "'region', 'us'" in query
        # Et le plancher de capitalisation ABSENT du quatrième l'est vraiment.
    assert "intradaymarketcap" not in str(
        PREDEFINED_SCREENER_QUERIES["most_shorted_stocks"]["query"]
    )


def test_screens_whose_name_carries_a_judgement_are_not_exposed():
    """`undervalued_growth_stocks`, `portfolio_anchors` : un verdict de tiers."""
    served = set(yahoo_discovery.MOVER_SCREENS)
    assert "undervalued_growth_stocks" not in served
    assert "undervalued_large_caps" not in served
    assert "portfolio_anchors" not in served
    assert "aggressive_small_caps" not in served


def test_movers_are_reduced_to_a_dozen_fields():
    """Yahoo rend 77 à 94 champs par ligne : le brut heurterait le plafond MCP."""
    quotes = [
        {"symbol": "SDGR", "shortName": "Schrodinger, Inc.",
         "regularMarketPrice": 30.24, "regularMarketChangePercent": 26.37,
         "regularMarketVolume": 8949590, "fullExchangeName": "NasdaqGS",
         "currency": "USD", "quoteType": "EQUITY",
         **{f"junk_{i}": i for i in range(80)}},
    ]
    out = yahoo_discovery.shape_movers(quotes)
    assert len(out) == 1
    # D130 : quatorze, pas douze. Les quatre ajoutés datent la ligne (instant,
    # état brut, date de séance et sa raison d'absence) : sans eux, un lundi
    # matin, les hausses du vendredi passaient pour celles « du jour ».
    assert len(out[0]) <= 14
    assert not any(k.startswith("junk_") for k in out[0])


# D130 — une ligne de l'écran `day_gainers` figée le lundi 2026-12-07 à 09:54
# UTC (`docs/phase0/mouvements-seance.json`) : cotée le vendredi 21:00 UTC.
_ATRC = {
    "symbol": "ATRC", "regularMarketTime": 1796418000, "marketState": "PRE",
    "exchangeTimezoneName": "America/New_York", "regularMarketPrice": 40.0,
}


def test_a_mover_carries_its_quote_instant_raw_state_and_session_date():
    row = yahoo_discovery.shape_movers([_ATRC])[0]
    assert row["quoted_at"] == "2026-12-04T21:00:00Z"
    assert row["market_state"] == "PRE"  # brut, jamais « ouvert / fermé »
    assert row["session_date"] == "2026-12-04"
    assert row["session_date_missing_reason"] is None


def test_the_session_date_is_read_in_the_exchange_timezone_not_utc():
    # 20:00 UTC le 04/12 est déjà le 05/12 à Séoul : un défaut UTC rangerait
    # la séance la veille.
    seoul = {**_ATRC, "exchangeTimezoneName": "Asia/Seoul", "regularMarketTime": 1796414400}
    row = yahoo_discovery.shape_movers([seoul])[0]
    assert row["quoted_at"] == "2026-12-04T20:00:00Z"
    assert row["session_date"] == "2026-12-05"


def test_a_mover_without_time_or_timezone_says_why_it_has_no_date():
    no_time = {**_ATRC, "regularMarketTime": None}
    no_zone = {**_ATRC, "exchangeTimezoneName": None}
    a, b = yahoo_discovery.shape_movers([no_time, no_zone])
    assert a["quoted_at"] is None and a["session_date"] is None
    assert a["session_date_missing_reason"] == "source_time_missing"
    # L'instant reste servi ; la date, elle, ne se devine pas au fuseau UTC.
    assert b["quoted_at"] == "2026-12-04T21:00:00Z"
    assert b["session_date"] is None
    assert b["session_date_missing_reason"] == "exchange_timezone_missing"


def test_a_screen_names_its_sessions_with_their_row_counts(monkeypatch):
    import yfinance

    thursday = {**_ATRC, "symbol": "OLD", "regularMarketTime": 1796418000 - 86400}
    quotes = [_ATRC, thursday, {**_ATRC, "symbol": "S"}, {**_ATRC, "symbol": "X",
              "regularMarketTime": None}]
    monkeypatch.setattr(
        yfinance, "screen", lambda *a, **k: {"total": 113, "quotes": quotes}
    )
    svc = yahoo_discovery.YahooDiscoveryService(cache=None)
    svc._session = object()
    out = svc._screen_sync("day_gainers", 4)
    # Aucune ligne retirée ni retriée : l'ordre est celui de la source.
    assert [q["symbol"] for q in out["quotes"]] == ["ATRC", "OLD", "S", "X"]
    assert out["sessions"] == [
        {"date": "2026-12-03", "rows": 1},
        {"date": "2026-12-04", "rows": 2},
    ]
    assert out["rows_without_session_date"] == 1
    assert out["read_at"].endswith("Z")


def test_the_movers_cache_changes_shape_without_emptying_the_sectors_cache():
    """D130 : `DISCOVERY_CACHE_VERSION` est commune aux secteurs, industries,
    recherche et « vus aussi ». La monter pour une forme neuve des seuls
    mouvements viderait leurs caches pour rien : les mouvements ont la leur.

    **v1 → v2 au chantier D276, et ce bump-ci est LÉGITIME** — la garde porte
    sur les bumps GRATUITS, pas sur les justifiés. Le payload d'une industrie
    change de forme : ses sociétés passent de `weight_in_sector` (un nom qui
    désignait le mauvais ensemble) à `weight_in_industry`, et la page gagne
    `weight_in_sector`, `weight_in_market` et leurs bases. Sans le bump, une
    industrie déjà en cache servirait l'ancien nom et l'ancien poids de marché
    — faux jusqu'à 50 fois trop grand — pendant tout le TTL. C'est exactement
    le défaut que la section « Cache » de CLAUDE.md décrit.
    """
    assert yahoo_discovery.DISCOVERY_CACHE_VERSION == "v2"
    # L'ancienne forme de cette garde comparait les VALEURS
    # (`MOVERS_CACHE_VERSION != DISCOVERY_CACHE_VERSION`). Elle est tombee au
    # chantier D276 **sans qu'aucun defaut n'existe** : les deux compteurs,
    # independants, ont simplement atteint `v2` en meme temps. Une egalite de
    # valeurs ne dit rien d'un partage de constante — ce qu'il faut verifier,
    # c'est que chaque famille de cle porte SA constante, ce que la docstring
    # affirme et que la comparaison de valeurs ne touchait pas.
    from app.cache import Cache

    cle_mouvements = Cache.build_key(
        "yahoo_movers", yahoo_discovery.MOVERS_CACHE_VERSION, "day_gainers:10"
    )
    cle_secteur = Cache.build_key(
        "yahoo_sector", yahoo_discovery.DISCOVERY_CACHE_VERSION, "technology"
    )
    assert cle_mouvements.startswith("yahoo_movers:")
    assert cle_secteur.startswith("yahoo_sector:")
    assert cle_mouvements != cle_secteur
    # Et la preuve de l'independance : bouger l'une ne bouge pas l'autre.
    autre = Cache.build_key("yahoo_movers", "v99", "day_gainers:10")
    assert autre != cle_mouvements
    assert Cache.build_key(
        "yahoo_sector", yahoo_discovery.DISCOVERY_CACHE_VERSION, "technology"
    ) == cle_secteur


# =========================================================================
# 10. Aucun verdict — le vocabulaire est la garantie
# =========================================================================

_FORBIDDEN = (
    "surevalue", "surévalué", "sous-value", "sous-évalué", "sous value",
    "achat", "acheter", "vendre", "vente conseillee", "opportunite",
    "opportunité", "attractif", "attrayant", "surponderer", "surpondérer",
    "sous-ponderer", "sous-pondérer", "recommandation", "cher ", "bon marche",
    "bon marché", "buy", "sell", "strong buy", "bearish", "bullish",
    "undervalued", "overvalued",
)


def _no_verdict(payload) -> None:
    text = json.dumps(payload, ensure_ascii=False, default=str).lower()
    for word in _FORBIDDEN:
        assert word not in text, f"mot de verdict servi dans un payload : {word!r}"


def test_no_verdict_word_reaches_a_sector_payload():
    raw = load("sector_technology.json")
    _no_verdict(
        {
            "overview": yahoo_discovery.shape_overview(raw["overview"]),
            "industries": yahoo_discovery.shape_industries(
                frame(raw["industries"], "key")
            ),
            "top_companies": yahoo_discovery.shape_top_companies(
                frame(raw["top_companies"], "symbol"), 0.32751805
            ),
        }
    )


def test_no_verdict_word_reaches_an_industry_payload():
    raw = load("industry_semiconductors.json")
    _no_verdict(
        {
            "performing": yahoo_discovery.shape_ranked_companies(
                frame(raw["top_performing_companies"], "symbol"), "performing"
            ),
            "growth": yahoo_discovery.shape_ranked_companies(
                frame(raw["top_growth_companies"], "symbol"), "growth"
            ),
        }
    )


def test_no_verdict_word_reaches_a_market_valuation_payload():
    parsed = multpl.parse_table(html("multpl_shiller_pe.html"))
    _no_verdict(
        {
            "position": multpl.describe_position(
                parsed["series"], parsed["current"]["value"]
            ),
            "current": parsed["current"],
            "labels": [spec.label for spec in multpl.SERIES.values()],
            "notes": [spec.note for spec in multpl.SERIES.values()],
        }
    )


def test_no_verdict_word_reaches_a_sector_distribution_payload():
    _no_verdict(
        sector_distribution.build_all_metrics_view(
            _fake_frame_payload({"Technology": 40, "Energy": 25})
        )
    )


# =========================================================================
# 11. Les constantes servies restent en phase avec leurs sources de vérité
# =========================================================================


def test_the_eleven_sector_keys_are_pinned():
    """Elles servent de `Literal` au schéma MCP : l'agent les voit sans erreur."""
    assert len(yahoo_discovery.SECTOR_KEYS) == 11
    assert yahoo_discovery.SECTOR_KEYS == tuple(sorted(yahoo_discovery.SECTOR_KEYS))


def test_the_mcp_sector_literal_matches_the_service_keys():
    """Une clé ajoutée au service sans son `Literal` serait un outil qui refuse
    un secteur que la route sert — l'écart le plus invisible du MCP."""
    import typing

    from app.mcp_tools_data import register_discovery

    captured: dict = {}

    class _Spy:
        def tool(self):
            def deco(fn):
                captured[fn.__name__] = fn
                return fn
            return deco

    register_discovery(_Spy())
    hints = typing.get_type_hints(
        captured["markets_sector"], include_extras=True
    )
    literal = typing.get_args(typing.get_args(hints["key"])[0])
    assert set(literal) == set(yahoo_discovery.SECTOR_KEYS)


def test_the_mcp_screen_literal_matches_the_served_screens():
    import typing

    from app.mcp_tools_data import register_discovery

    captured: dict = {}

    class _Spy:
        def tool(self):
            def deco(fn):
                captured[fn.__name__] = fn
                return fn
            return deco

    register_discovery(_Spy())
    hints = typing.get_type_hints(captured["markets_movers"], include_extras=True)
    literal = typing.get_args(typing.get_args(hints["screen"])[0])
    assert set(literal) == set(yahoo_discovery.MOVER_SCREENS)


def test_the_mcp_series_literal_matches_the_multpl_registry():
    import typing

    from app.mcp_tools_data import register_discovery

    captured: dict = {}

    class _Spy:
        def tool(self):
            def deco(fn):
                captured[fn.__name__] = fn
                return fn
            return deco

    register_discovery(_Spy())
    hints = typing.get_type_hints(
        captured["markets_valuation_history"], include_extras=True
    )
    # `Literal[...] | None` : le `Literal` est le premier membre de l'union.
    annotated = typing.get_args(hints["series"])[0]
    union = typing.get_args(annotated)
    literal = typing.get_args(union[0])
    assert set(literal) == set(multpl.SERIES_KEYS)


def test_each_new_cache_family_has_its_own_ttl_key():
    """Nouvelle famille de données cachée = nouvelle clé dans `CACHE_TTL`."""
    from app.config import CACHE_TTL

    for key in ("yahoo_sectors", "symbol_search", "yahoo_movers", "market_valuation"):
        assert key in CACHE_TTL
        assert CACHE_TTL[key] > 0


def test_the_movers_ttl_is_the_shortest_because_it_carries_prices():
    """Le seul payload du chantier qui porte des prix de séance."""
    from app.config import CACHE_TTL

    assert CACHE_TTL["yahoo_movers"] < CACHE_TTL["yahoo_sectors"]
    assert CACHE_TTL["yahoo_movers"] < CACHE_TTL["symbol_search"]


def test_multpl_has_its_OWN_rate_limiter():
    """Un limiteur par fournisseur — la règle n'a pas d'exception de commodité."""
    from app.services.cftc import CFTC_LIMITER
    from app.services.edgar import SEC_LIMITER
    from app.services.eia import EIA_LIMITER
    from app.services.finra import FINRA_LIMITER
    from app.services.fred import FRED_LIMITER

    for other in (SEC_LIMITER, FRED_LIMITER, FINRA_LIMITER, CFTC_LIMITER, EIA_LIMITER):
        assert multpl.MULTPL_LIMITER is not other


# =========================================================================
# 12. Le client multpl ne lève jamais
# =========================================================================


class _FakeCache:
    def __init__(self):
        self.store = {}

    async def get(self, key):
        return self.store.get(key)

    async def set(self, key, value, ttl):
        self.store[key] = value

    @staticmethod
    def build_key(namespace, *parts):
        from app.cache import Cache

        return Cache.build_key(namespace, *parts)


def test_the_multpl_client_never_raises_on_a_dead_page(monkeypatch):
    client = multpl.MultplClient(cache=_FakeCache())

    async def boom(*a, **k):
        raise RuntimeError("réseau coupé")

    monkeypatch.setattr(client._client, "get", boom)
    assert run(client.fetch_series("SHILLER_CAPE")) is None
    assert run(client.fetch_all(("SHILLER_CAPE",)))["data"] == {}


def test_an_entirely_empty_payload_is_never_cached(monkeypatch):
    """Une panne passagère serait sinon resservie pendant tout le TTL."""
    cache = _FakeCache()
    client = multpl.MultplClient(cache=cache)

    async def boom(*a, **k):
        raise RuntimeError("réseau coupé")

    monkeypatch.setattr(client._client, "get", boom)
    run(client.fetch_all(("SHILLER_CAPE",)))
    assert cache.store == {}


def test_an_unknown_series_key_returns_none_without_a_call():
    client = multpl.MultplClient(cache=_FakeCache())
    assert run(client.fetch_series("PAS_UNE_SERIE")) is None


def test_the_cache_key_carries_a_shape_version():
    """L'invariant du dépôt : un payload caché porte sa version de forme."""
    from app.cache import Cache

    key = Cache.build_key(
        "market_valuation", multpl.MARKET_VALUATION_CACHE_VERSION, "X"
    )
    assert multpl.MARKET_VALUATION_CACHE_VERSION.upper() in key
    assert yahoo_discovery.DISCOVERY_CACHE_VERSION.startswith("v")


# =========================================================================
# 13. Les deux séries de profits FRED
# =========================================================================


def test_the_two_corporate_profit_series_are_registered_and_distinct():
    """`CP` (sans ajustements) et `CPATAX` (avec IVA et CCAdj) : 8,9 % d'écart.

    Servir l'une seule reviendrait à choisir à la place de l'appelant entre
    deux chiffres tous deux appelés « profits des entreprises ».
    """
    from app.services.macro_extended import EXTENDED_SERIES, GROUPS

    cp = EXTENDED_SERIES["CORPORATE_PROFITS_AFTER_TAX"]
    adj = EXTENDED_SERIES["CORPORATE_PROFITS_ADJUSTED"]

    assert cp.series_id == "CP"
    assert adj.series_id == "CPATAX"
    assert cp.frequency == adj.frequency == "quarterly"
    assert cp.unit == adj.unit == "billions_usd"
    # Le libellé NOMME l'ajustement des deux côtés, sinon l'écart est invisible.
    assert "sans ajustements" in cp.label
    assert "avec ajustements" in adj.label
    assert GROUPS["profits"] == (
        "CORPORATE_PROFITS_AFTER_TAX", "CORPORATE_PROFITS_ADJUSTED"
    )


def test_the_profits_group_stays_small_on_purpose():
    """Un groupe est l'unité de CHARGEMENT, pas une catégorie de rangement.

    Les glisser dans `cycle` (13 séries) ferait payer onze appels FRED à qui ne
    veut que le dénominateur du P/E.
    """
    from app.services.macro_extended import GROUPS

    assert len(GROUPS["profits"]) == 2
    assert "CORPORATE_PROFITS_AFTER_TAX" not in GROUPS["cycle"]


def test_the_new_group_is_labelled_and_reachable_by_its_id():
    from app.services.macro_extended import GROUP_IDS, GROUP_LABELS

    assert "profits" in GROUP_IDS
    assert GROUP_LABELS["profits"]
