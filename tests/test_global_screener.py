"""Screener MONDIAL — tests HORS RÉSEAU sur fixtures RÉELLES.

Zéro appel sortant, zéro mock, zéro donnée synthétique : les fixtures de
`tests/fixtures/global_screener/` sont figées par
`python scripts/measure_global_screener.py fixtures` et sont les réponses
telles quelles de l'endpoint de screener de Yahoo, requête postée comprise.
Les ré-extraire fait bouger les nombres attendus — c'est voulu, et c'est la
doctrine du dépôt.

Chaque test nomme la décision qu'il protège. Les nombres attendus sont ceux
MESURÉS le 2026-10-04 et écrits dans `docs/phase0/global-screener.md`.
"""

from __future__ import annotations

import asyncio
import json
import re
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.models import global_screener as models
from app.routes import screener_global as route
from app.services import yahoo_global_screener as svc

REPO_ROOT = Path(__file__).resolve().parent.parent
FIXTURES = Path(__file__).parent / "fixtures" / "global_screener"

MEASUREMENT_DOC = "docs/phase0/global-screener.md"
DECISION_DOC = "docs/global-screener.md"
PROBE = "scripts/measure_global_screener.py"


def fixture(name: str) -> dict[str, Any]:
    return json.loads((FIXTURES / ("%s.json" % name)).read_text(encoding="utf-8"))


def response_of(name: str) -> dict[str, Any]:
    return fixture(name)["response"]


def quotes_of(name: str) -> list[dict[str, Any]]:
    return response_of(name).get("quotes") or []


def run(coro):
    return asyncio.run(coro)


class NullCache:
    """Un cache qui ne cache rien : le TTL n'est pas le sujet de ces tests.

    Ce n'est pas un mock de Redis — c'est l'absence de cache, l'état réel du
    poste quand `REDIS_URL` manque, et le `Cache` du dépôt se comporte déjà
    ainsi dans ce cas.
    """

    async def get(self, key: str) -> Any | None:
        return None

    async def set(self, key: str, value: Any, ttl: int) -> None:
        return None


class Replayer:
    """Rejoue des réponses FIGÉES en fonction de la requête réellement bâtie.

    Elle ne fabrique aucun payload : elle choisit, parmi les fixtures, celle
    dont la requête EXACTE correspond. L'égalité, et pas une correspondance
    approchée : une requête qu'aucune fixture ne couvre fait ÉCHOUER le test
    au lieu de rendre le compte d'une autre requête, qui serait plausible et
    faux — exactement le défaut que ce lot documente par ailleurs.
    """

    def __init__(self, cases: tuple[str, ...]) -> None:
        self.by_query: dict[str, str] = {}
        for name in cases:
            self.by_query[json.dumps(fixture(name)["query"], sort_keys=True)] = name
        self.seen: list[dict[str, Any]] = []

    def __call__(self, query, size, offset, sort_field, sort_desc):
        self.seen.append(
            {"query": query, "size": size, "offset": offset,
             "sort_field": sort_field, "sort_desc": sort_desc}
        )
        key = json.dumps(query, sort_keys=True)
        name = self.by_query.get(key)
        if name is None:
            raise AssertionError("aucune fixture pour la requête %s" % key)
        resp = response_of(name)
        return {"kind": "ok", "total": resp.get("total"),
                "quotes": resp.get("quotes") or []}


# =========================================================================
# 1. Le compte de critères, et le champ CONCATÉNÉ de la bibliothèque
# =========================================================================


def test_there_are_85_criteria_and_NOT_the_190_the_backlog_announced():
    """Le « ~190 critères » de l'arborescence est faux d'un facteur deux.

    Le test ne relit pas un chiffre écrit à la main : il recompte la table de
    la bibliothèque. Si une montée de version ajoute ou retire un critère, il
    casse — et c'est ce qu'on veut, parce que la mesure devra être refaite.
    """
    from yfinance.screener.query import EQUITY_SCREENER_FIELDS as fields

    raw = [name for group in fields.values() for name in group]
    unique = {name for name in raw}
    assert len(raw) == 90
    assert len(unique) == 89
    # Le doublon, nommé : `forward_dividend_yield` est listé sous
    # `profitability` ET sous `cash_flow`.
    assert sum(1 for n in raw if n == "forward_dividend_yield") == 2

    categorical = {"region", "sector", "industry", "exchange", "peer_group"}
    numeric = unique - categorical - {svc_concatenated()}
    assert len(numeric) == 83
    # Plus les deux vrais champs que la virgule manquante rend inatteignables.
    assert len(numeric) + 2 == 85
    assert 85 != 190


def svc_concatenated() -> str:
    return "netepsbasic.lasttwelvemonthsnetepsdiluted.lasttwelvemonths"


def test_the_concatenated_field_is_REFUSED_by_name_and_never_relayed():
    """Le piège mesuré : ce nom n'est pas une erreur chez Yahoo, c'est un
    filtre PERDU.

    Fixture à l'appui : `champ_concatene_elargit` rend **885** lignes, soit le
    total EXACT de `par_scope`. Relayer un nom inconnu élargit donc la réponse
    au périmètre entier, en 200 et sans un mot. D'où l'invariant : aucun nom de
    champ ne vient de l'appelant, et celui-là est refusé par NOM.
    """
    assert response_of("champ_concatene_elargit")["total"] == 885
    assert response_of("par_scope")["total"] == 885
    assert response_of("critere_inconnu_elargit")["total"] == 885

    assert svc.REFUSED_YAHOO_FIELDS[svc_concatenated()] == (
        "champ_concatene_dans_la_bibliotheque"
    )
    # Et il n'est le champ d'AUCUN critère acceptable.
    assert svc_concatenated() not in {c.yahoo_field for c in svc.CRITERIA.values()}


def test_the_two_REAL_neteps_fields_work_at_yahoo_and_are_refused_for_ANOTHER_reason():
    """Ils ne sont pas refusés parce qu'ils seraient cassés — ils marchent.

    Mesuré : 515 lignes chacun sur `region=fr`. Ils sont refusés parce qu'un
    bénéfice par action est un MONTANT, dans la devise de l'émetteur, et
    qu'aucune borne monétaire ne compare quoi que ce soit entre places. Les
    deux raisons sont DISJOINTES, et les confondre ferait croire que le jour où
    la bibliothèque corrigera sa virgule, les champs deviendront servables.
    """
    for field in ("netepsbasic.lasttwelvemonths", "netepsdiluted.lasttwelvemonths"):
        assert svc.REFUSED_YAHOO_FIELDS[field] == (
            "borne_monetaire_non_comparable_entre_places"
        )
    assert (
        svc.REFUSED_YAHOO_FIELDS[svc_concatenated()]
        != svc.REFUSED_YAHOO_FIELDS["netepsbasic.lasttwelvemonths"]
    )


def test_every_ACCEPTED_criterion_field_is_known_to_the_library():
    """Le garde-fou contre le filtre perdu, et il doit tenir à chaque montée.

    Un champ que la bibliothèque ne connaît pas serait refusé par son
    validateur — ou, si on postait le corps à la main, IGNORÉ par Yahoo. Le
    test confronte donc chacun des champs servis à la table de la
    bibliothèque, et interdit qu'un champ refusé y rentre par la porte des
    critères.
    """
    from yfinance.screener.query import EQUITY_SCREENER_FIELDS as fields

    known = {name for group in fields.values() for name in group}
    for name, criterion in svc.CRITERIA.items():
        assert criterion.yahoo_field in known, (name, criterion.yahoo_field)
        assert criterion.yahoo_field not in svc.REFUSED_YAHOO_FIELDS, name
        assert criterion.operator in ("gt", "lt"), name
        assert criterion.unit in (svc.UNIT_PERCENT, svc.UNIT_RATIO), name


def test_no_accepted_criterion_is_a_MONETARY_bound():
    """Aucune borne monétaire, et le test le vérifie par la LISTE des champs.

    Mesure qui l'impose : `7203.T` rend 33 826 197 733 376 avec
    `currency: JPY`. Un seuil unique sur un montant ne compare rien entre
    places. Les familles monétaires de cette source sont nommées ici, et
    aucune ne doit apparaître dans `CRITERIA`.
    """
    # Des PRÉFIXES, et pas des sous-chaînes : `lastclosetevebitda` est un
    # RAPPORT (valeur d'entreprise sur EBITDA) et contient pourtant
    # « ebitda. ». Chercher la sous-chaîne refuserait un critère sans
    # dimension — un faux positif qui aurait l'air d'une rigueur.
    monetary_prefixes = (
        "intradaymarketcap", "lastclosemarketcap.", "totaldebt.", "ebitda.",
        "totalrevenues.", "netincomeis", "operatingincome", "ebit.",
        "grossprofit.", "neteps", "basiceps", "dilutedepscontinuing",
        "bookvalueshare", "totalassets", "totalequity", "totalcommonequity",
        "capitalexpenditure", "leveredfreecashflow", "unleveredfreecashflow",
        "cashfromoperations.", "forward_dividend_per_share", "intradayprice",
        "eodprice", "totalcurrent", "totalcashandshortterminvestments",
        "totalshares",
    )
    served = {c.yahoo_field for c in svc.CRITERIA.values()}
    for field in sorted(served):
        for prefix in monetary_prefixes:
            assert not field.startswith(prefix), (field, prefix)
    # Et le témoin : le préfixe attrape bien le champ monétaire qu'il visait.
    assert "ebitda.lasttwelvemonths".startswith("ebitda.")
    assert not "lastclosetevebitda.lasttwelvemonths".startswith("ebitda.")
    # Et les noms d'appelant monétaires sortent avec leur raison.
    for name in ("market_cap_min", "market_cap_max", "revenue_min", "ebitda_min"):
        assert svc.REFUSED_CRITERIA[name] == (
            "borne_monetaire_non_comparable_entre_places"
        )


def test_the_criterion_that_returns_a_500_is_refused_by_NAME():
    """`consecutive_years_of_dividend_growth_count` : HTTP 500, OpenSearch error.

    Il est annoncé par la bibliothèque et accepté comme champ de tri. Le
    servir à zéro serait un refus muet ; il sort donc nommé, et sa raison est
    DISJOINTE de celle d'une couverture américaine.
    """
    assert svc.REFUSED_YAHOO_FIELDS[
        "consecutive_years_of_dividend_growth_count"
    ] == "critere_en_erreur_chez_yahoo"
    assert svc.REFUSED_CRITERIA[
        "consecutive_years_of_dividend_growth_min"
    ] == "critere_en_erreur_chez_yahoo"
    assert svc.REFUSED_CRITERIA["short_interest_max"] == (
        "couverture_americaine_seulement"
    )
    assert len({
        "critere_en_erreur_chez_yahoo",
        "couverture_americaine_seulement",
        "borne_monetaire_non_comparable_entre_places",
        "score_de_jugement_tiers",
    }) == 4


def test_the_five_short_interest_criteria_are_US_only_and_say_so():
    """Mesuré : 0 ligne sur `region=fr`, 6 249 à 7 584 sur `region=us`.

    Un critère vide d'un côté et plein de l'autre n'est pas un critère mort :
    c'est une COUVERTURE. Le refus le dit, parce qu'un screener mondial qui
    accepterait ces bornes rendrait zéro sur chaque place hors US.
    """
    for field in (
        "short_interest.value",
        "short_percentage_of_float.value",
        "short_percentage_of_shares_outstanding.value",
        "short_interest_percentage_change.value",
        "days_to_cover_short.value",
    ):
        assert svc.REFUSED_YAHOO_FIELDS[field] == "couverture_americaine_seulement"


def test_no_esg_score_is_ever_a_criterion():
    """Zéro verdict : un score ESG est un jugement d'un tiers, pas une mesure.

    Et sa couverture le disqualifierait de toute façon : 126 lignes sur 7 549
    en France pour `environmental_score`.
    """
    for field in ("esg_score", "environmental_score", "social_score",
                  "governance_score", "highest_controversy"):
        assert svc.REFUSED_YAHOO_FIELDS[field] == "score_de_jugement_tiers"
        assert field not in {c.yahoo_field for c in svc.CRITERIA.values()}
    # Aucun champ de tri n'est un score non plus.
    for yahoo_field in route.SORT_FIELDS.values():
        assert "score" not in yahoo_field
        assert "controversy" not in yahoo_field


# =========================================================================
# 2. Les valeurs catégorielles mortes — un zéro muet refusé par NOM
# =========================================================================


def test_the_dead_categorical_values_are_counted_as_MEASURED():
    """9 régions, 8 places et 56 industries déclarées et mortes.

    Le test recompte les listes LIVE depuis la table de la bibliothèque, donc
    il casse si une montée de version change les déclarations — auquel cas la
    mesure doit être refaite avant de servir quoi que ce soit.
    """
    assert len(svc.REGIONS_DECLARED_BUT_EMPTY) == 9
    assert len(svc.EXCHANGES_DECLARED_BUT_EMPTY) == 8
    assert len(svc.INDUSTRIES_DECLARED_BUT_EMPTY) == 56
    assert len(svc.live_regions()) == 50
    assert len(svc.live_exchanges()) == 74
    assert len(svc.live_sectors()) == 11
    assert len(svc.live_industries()) == 89
    # `sw` n'est pas la Suède : c'est `se`, et elle répond.
    assert "sw" in svc.REGIONS_DECLARED_BUT_EMPTY
    assert "se" in svc.live_regions()


def test_the_exchange_map_is_a_DICT_of_countries_and_NOT_a_list_of_places():
    """La lecture qui coûte le plus cher si on la rate.

    `EQUITY_SCREENER_EQ_MAP["exchange"]` est un dictionnaire dont les CLÉS sont
    des codes pays et les VALEURS des codes de place. D'où le piège mesuré :
    `exchange=fr` rend 0 parce que `fr` est une clé, `exchange=PAR` rend 885.
    """
    from yfinance.screener.query import EQUITY_SCREENER_EQ_MAP as eq_map

    assert isinstance(eq_map["exchange"], dict)
    assert "fr" in eq_map["exchange"]
    assert "fr" not in svc.live_exchanges()
    assert "PAR" in svc.live_exchanges()


def test_a_dead_scope_value_is_refused_in_422_and_never_served_as_a_mute_zero():
    """Un zéro sous une borne financière n'est pas un verdict — back #132.

    Une place déclarée et morte rendrait `total: 0` en 200, indistinguable
    d'une borne trop étroite. La route la refuse donc AVANT d'appeler, et son
    message NOMME la valeur fautive.
    """
    with pytest.raises(HTTPException) as dead_region:
        route.validate_scope("ru", None, None, None)
    assert dead_region.value.status_code == 422
    assert "ru" in dead_region.value.detail

    with pytest.raises(HTTPException) as dead_industry:
        route.validate_scope("fr", None, None, "Oil Gas Integrated")
    assert dead_industry.value.status_code == 422
    assert "Oil Gas Integrated" in dead_industry.value.detail

    with pytest.raises(HTTPException) as unknown:
        route.validate_scope(None, "ZZZ", None, None)
    assert unknown.value.status_code == 422

    # Et un périmètre vivant passe.
    route.validate_scope("fr", None, None, None)
    route.validate_scope(None, "PAR", "Energy", None)


def test_the_scope_is_MANDATORY_because_an_empty_query_returns_the_whole_universe():
    """Mesuré : une requête vide rend 234 066 lignes — l'univers de Yahoo.

    Servir ça sous le nom d'une présélection serait servir un annuaire. La
    route refuse en 422 et le message dit le nombre.
    """
    with pytest.raises(HTTPException) as no_scope:
        route.validate_scope(None, None, "Energy", None)
    assert no_scope.value.status_code == 422
    assert "234 066" in no_scope.value.detail


# =========================================================================
# 3. La requête bâtie — et le `AND` à un seul opérande
# =========================================================================


def test_a_single_clause_is_NOT_wrapped_in_an_AND():
    """Mesuré deux fois, dans les deux sens.

    `EquityQuery('and', [une_seule])` lève `Operand must be length longer than
    1`, et un `AND` à opérandes vides rend `400 — Unable to generate query`
    chez Yahoo. Une clause unique part donc seule.
    """
    one = svc.scope_clauses("fr", None, None, None)
    assert svc.build_query(one) == {"operator": "EQ", "operands": ["region", "fr"]}

    two = svc.build_query([*one, *svc.bound_clauses({"roe_min": 10.0})])
    assert two["operator"] == "AND"
    assert len(two["operands"]) == 2

    with pytest.raises(ValueError):
        svc.build_query([])


def test_the_built_query_is_accepted_by_the_library_validator():
    """Le second garde-fou, exercé pour de vrai.

    Si un champ de `CRITERIA` cessait d'être connu de la bibliothèque, ce test
    casserait — avant que Yahoo n'ignore le filtre en silence.
    """
    clauses = [
        *svc.scope_clauses(None, "PAR", None, None),
        *svc.bound_clauses({name: 1.0 for name in svc.CRITERIA}),
    ]
    built = svc.to_equity_query(svc.build_query(clauses))
    rebuilt = built.to_dict()
    assert rebuilt["operator"] == "AND"
    assert len(rebuilt["operands"]) == 1 + len(svc.CRITERIA)


def test_the_bound_order_is_STABLE_so_the_cache_key_is():
    """Deux appels identiques doivent bâtir la MÊME requête, au même ordre.

    Sans ordre stable, la clé de cache changerait au gré de l'ordre des
    paramètres de l'URL et le cache ne servirait jamais.
    """
    first = svc.bound_clauses({"roe_min": 10.0, "net_debt_to_ebitda_max": 3.0})
    second = svc.bound_clauses({"net_debt_to_ebitda_max": 3.0, "roe_min": 10.0})
    assert first == second
    assert first[0]["operands"][0] == "netdebtebitda.lasttwelvemonths"


# =========================================================================
# 4. Les unités — le prix et la capitalisation n'ont pas la même
# =========================================================================


def test_the_price_unit_and_the_market_cap_unit_are_NOT_the_same_field():
    """La faute qu'on empêche : une capitalisation lue en pence.

    Mesuré sur les lignes de LSE : `currency` vaut `GBp` et la capitalisation
    est en GBP, le facteur cent déjà appliqué par Yahoo. Servir une seule
    unité pour les deux ferait lire l'une pour l'autre.
    """
    shaped = [svc.shape_item(q) for q in quotes_of("lse_subunit_page")]
    pence = [i for i in shaped if i["price_currency"] == "GBp"]
    assert pence, "la fixture LSE ne porte plus de ligne en GBp"
    for item in pence:
        assert item["price_unit"] == "GBp"
        assert item["market_cap_unit"] == "GBP"
        assert item["market_cap_unit_rule"] == models.CAP_UNIT_MAJOR_MEASURED
        assert "market_cap_unit" not in item["unavailable_reasons"]


def test_the_market_cap_identity_is_what_MEASURED_the_unit():
    """La mesure refaite sur la fixture, et c'est elle qui tranche.

    `capitalisation / (prix × actions)` vaut 0,0100 sur les lignes cotées en
    sous-unité. Le test le recalcule plutôt que de croire une étiquette : si
    Yahoo changeait de convention, l'identité tomberait et ce test avec.
    """
    checked = 0
    for name, expected in (("lse_subunit_page", 0.01), ("jnb_subunit_page", 0.01)):
        for quote in quotes_of(name):
            price = quote.get("regularMarketPrice")
            shares = quote.get("sharesOutstanding")
            cap = quote.get("marketCap")
            if not (price and shares and cap):
                continue
            if quote.get("currency") not in ("GBp", "ZAc"):
                continue
            ratio = cap / (price * shares)
            # 1 % de tolérance : les lignes à plusieurs classes d'actions
            # s'écartent (Alphabet 2,0845 mesuré), et celles-là sont écartées
            # par la borne, pas par une moyenne.
            if abs(ratio - expected) / expected > 0.01:
                continue
            checked += 1
    assert checked >= 5, checked


def test_the_reporting_currency_is_served_APART_and_is_the_unit_of_NOTHING():
    """`financialCurrency` est la devise des COMPTES, pas celle du montant.

    Mesuré : des lignes dont `financialCurrency` vaut USD portent une
    capitalisation en GBP. Le lire comme l'unité servie serait l'erreur exacte
    que ce dépôt appelle « une place de cotation n'est pas une source
    comptable ».
    """
    divergent = 0
    for quote in quotes_of("lse_subunit_page") + quotes_of("jnb_subunit_page"):
        item = svc.shape_item(quote)
        if item["reporting_currency"] and item["market_cap_unit"]:
            if item["reporting_currency"] != item["market_cap_unit"]:
                divergent += 1
                assert item["market_cap_unit_rule"] == models.CAP_UNIT_MAJOR_MEASURED
    assert divergent >= 1, "les fixtures ne portent plus de devise divergente"


def test_the_kuwaiti_fils_has_a_factor_of_a_THOUSAND_and_lives_OUTSIDE_total_return():
    """Le dépôt supposait que toute sous-unité valait un centième. Faux.

    Mesuré : l'identité vaut 0,00100 sur les quatre lignes de `KUW` qui portent
    les trois champs. `KWF` est le millième du dinar. L'ajouter à
    `total_return.MINOR_UNIT_PARENT`, dont le facteur vaut 100, casserait la
    reconstruction du rendement total en SILENCE — ce test épingle la
    séparation.
    """
    from app.services import total_return

    assert total_return.MINOR_UNIT_FACTOR == 100
    assert "KWF" not in total_return.MINOR_UNIT_PARENT
    assert svc.EXTRA_MINOR_UNIT_PARENT["KWF"] == "KWD"
    unit, rule, reason = svc.market_cap_unit("KWF")
    assert (unit, rule, reason) == ("KWD", models.CAP_UNIT_MAJOR_MEASURED, None)


def test_the_case_of_the_currency_code_is_NEVER_read_as_a_subunit_marker():
    """L'heuristique séduisante que la mesure interdit.

    `GBp`, `ZAc` et `ILA` ont une casse mixte ; `KWF` est tout en capitales et
    EST une sous-unité. Lire la casse classerait donc KWF à tort. Hors tables
    mesurées, l'unité servie est la devise de cotation TELLE QUELLE, et la
    règle le dit.
    """
    assert "KWF".isupper()
    for currency in ("EUR", "JPY", "BRL", "CLP", "DKK"):
        unit, rule, reason = svc.market_cap_unit(currency)
        assert (unit, rule, reason) == (
            currency, models.CAP_UNIT_QUOTE_CURRENCY, None
        )
    unit, rule, reason = svc.market_cap_unit(None)
    assert unit is None
    assert reason == models.REASON_CAP_UNIT_NOT_MEASURED


def test_an_absent_quote_field_is_null_with_a_NAMED_reason_and_never_zero():
    """Un champ qu'on ne sait pas remplir reste `null` et dit pourquoi.

    La forme de cotation est fixe mais ses clés sont facultatives : une ligne
    sans `trailingPE` ne doit pas sortir à 0,0, qui se lirait comme un P/E nul.
    """
    quote = dict(quotes_of("par_leverage_page")[0])
    quote.pop("trailingPE", None)
    quote.pop("marketCap", None)
    item = svc.shape_item(quote)
    assert item["pe_trailing"] is None
    assert item["market_cap"] is None
    assert item["unavailable_reasons"]["pe_trailing"] == (
        models.REASON_QUOTE_FIELD_ABSENT
    )
    assert item["unavailable_reasons"]["market_cap"] == (
        models.REASON_QUOTE_FIELD_ABSENT
    )
    assert 0.0 not in (item["pe_trailing"], item["market_cap"])


def test_every_line_carries_its_PROVENANCE_like_metrics_source_does():
    """Deux référentiels ne se fondent pas en silence — back #136.

    Le front n'en consommait aucun au 2026-10-03 ; il est servi quand même,
    parce qu'une liste sans provenance se mélange à la première occasion.
    """
    for quote in quotes_of("par_leverage_page"):
        item = svc.shape_item(quote)
        assert item["metrics_source"] == models.METRICS_SOURCE
        assert item["metrics_source"] == "yahoo_screener_quote"
    assert models.REFERENTIAL == "yahoo_listing_level"


# =========================================================================
# 5. Aucun zéro muet — les raisons, DISJOINTES et toutes ATTEIGNABLES
# =========================================================================


def test_the_zero_reasons_are_DISJOINT_and_each_one_is_REACHABLE():
    """Sept raisons, et une raison inatteignable est du code mort qui se lit
    comme une garantie.

    Le test les atteint toutes, une par une, avec les comptes des fixtures.
    """
    assert len(set(models.ZERO_REASONS)) == len(models.ZERO_REASONS) == 7

    seen = set()
    # Périmètre déclaré et mort : il prime sur tout le reste.
    seen.add(svc.zero_reason(0, 0, 0, 0, [], models.ZERO_REGION_DEAD))
    seen.add(svc.dead_scope_reason(None, "BER", None))
    seen.add(svc.dead_scope_reason(None, None, "Reit Office"))
    # Périmètre vivant mais vide chez Yahoo.
    seen.add(svc.zero_reason(0, 0, 0, 0, [], None))
    # Le périmètre a des lignes, aucune ne porte le critère.
    seen.add(svc.zero_reason(
        0, 0, 0, 885,
        [{"criterion": "roe_min", "rows_with_criterion": 0}], None))
    # Le périmètre a des lignes, elles portent le critère, aucune ne passe.
    seen.add(svc.zero_reason(
        0, 0, 0, 885,
        [{"criterion": "roe_min", "rows_with_criterion": 507}], None))
    # Page au-delà du total.
    seen.add(svc.zero_reason(55, 0, 9999, 55, [], None))
    assert seen == set(models.ZERO_REASONS)


def test_a_page_with_rows_has_NO_zero_reason():
    """Un `zero_reason` servi à côté de lignes serait un mensonge."""
    assert svc.zero_reason(140, 5, 0, 885, [], None) is None


def test_the_precedence_of_the_zero_reasons_is_WRITTEN_and_not_guessed():
    """Confondre « place morte » et « bornes trop étroites » enverrait chercher
    la panne au mauvais endroit — la leçon du `reason` de FINRA.

    Un périmètre mort prime sur une absence de critère, qui prime sur des
    bornes trop étroites.
    """
    coverage = [{"criterion": "roe_min", "rows_with_criterion": 0}]
    assert svc.zero_reason(0, 0, 0, 0, coverage, models.ZERO_EXCHANGE_DEAD) == (
        models.ZERO_EXCHANGE_DEAD
    )
    assert svc.zero_reason(0, 0, 0, 885, coverage, None) == (
        models.ZERO_NO_ROW_CARRIES_CRITERION
    )
    assert svc.zero_reason(
        0, 0, 0, 885,
        [{"criterion": "roe_min", "rows_with_criterion": 507}], None
    ) == models.ZERO_BOUNDS_TOO_NARROW


def test_the_page_beyond_the_total_is_NAMED_and_not_an_empty_list():
    """Mesuré : `offset = 9 999` sur DOH rend 0 ligne, `total: 55`, statut 200.

    Une liste vide sans raison se lit « rien ne correspond » là où il faut
    lire « vous avez dépassé la dernière page ».
    """
    response = response_of("page_au_dela_du_total")
    assert response["total"] == 55
    assert response["quotes"] == []
    assert svc.zero_reason(55, 0, 9999, 55, [], None) == models.ZERO_PAGE_BEYOND_TOTAL


# =========================================================================
# 6. Le service, rejoué sur les fixtures — payload complet
# =========================================================================


def leverage_service() -> tuple[svc.YahooGlobalScreener, Replayer]:
    replayer = Replayer((
        "par_leverage_page",
        "par_scope",
        "par_with_net_debt_to_ebitda",
        "par_with_roe",
    ))
    return svc.YahooGlobalScreener(cache=NullCache(), fetcher=replayer), replayer


def test_the_payload_serves_the_scope_the_coverage_and_the_filters():
    """Le payload complet d'une présélection HORS US, sur fixture réelle.

    Il doit dire quatre choses qu'un appelant ne peut pas deviner : combien de
    lignes a le périmètre, combien en portent le critère, quelles bornes sont
    réellement parties chez Yahoo, et dans quelle unité.
    """
    service, replayer = leverage_service()
    out = run(service.screen(
        region=None, exchange="PAR", sector=None, industry=None,
        bounds={"net_debt_to_ebitda_max": 3.0, "roe_min": 10.0},
        limit=5, offset=0, sort_field="intradaymarketcap", sort_desc=True,
    ))
    assert out["kind"] == "ok"
    assert out["total"] == 140
    assert out["scope_total"] == 885
    assert len(out["items"]) == 5
    assert out["zero_reason"] is None

    applied = {f["criterion"]: f for f in out["filters_applied"]}
    assert applied["net_debt_to_ebitda_max"]["operator"] == "lt"
    assert applied["net_debt_to_ebitda_max"]["unit"] == svc.UNIT_RATIO
    assert applied["net_debt_to_ebitda_max"]["yahoo_field"] == (
        "netdebtebitda.lasttwelvemonths"
    )
    assert applied["roe_min"]["unit"] == svc.UNIT_PERCENT

    coverage = {c["criterion"]: c for c in out["criteria_coverage"]}
    assert set(coverage) == {"net_debt_to_ebitda_max", "roe_min"}
    assert coverage["net_debt_to_ebitda_max"]["rows_with_criterion"] == 507
    assert coverage["net_debt_to_ebitda_max"]["rows_without_criterion"] == 885 - 507
    # Les deux critères ont leur PROPRE compte : servir celui de l'un pour
    # l'autre serait un chiffre plausible et faux.
    assert coverage["roe_min"]["rows_with_criterion"] == 542
    assert coverage["roe_min"]["rows_without_criterion"] == 885 - 542

    first = out["items"][0]
    assert first["symbol"].endswith(".PA")
    assert first["price_unit"] == "EUR"
    assert first["market_cap_unit"] == "EUR"
    assert first["metrics_source"] == "yahoo_screener_quote"


def test_the_coverage_count_is_served_EVEN_when_rows_come_back():
    """Dire qu'une absence arrive sans dire à quel point laisse lire « le
    critère est rare » là où il faut lire « la question n'a pas pu être
    posée » — back #132, et ça vaut aussi quand la page est pleine.

    Mesuré : sur `JPX`, 3 433 des 3 834 lignes portent la dette nette/EBITDA,
    donc 401 ne la portent PAS et sortent de la liste sans qu'aucune valeur
    ne soit fausse — dont les banques, cf. 8306.T.
    """
    replayer = Replayer((
        "jpx_leverage_page", "jpx_scope", "jpx_leverage_coverage",
    ))
    service = svc.YahooGlobalScreener(cache=NullCache(), fetcher=replayer)
    out = run(service.screen(
        region=None, exchange="JPX", sector=None, industry=None,
        bounds={"net_debt_to_ebitda_max": 3.0},
        limit=5, offset=0, sort_field="intradaymarketcap", sort_desc=True,
    ))
    assert out["total"] == 2790
    assert out["scope_total"] == 3834
    coverage = out["criteria_coverage"][0]
    assert coverage["rows_with_criterion"] == 3433
    assert coverage["rows_without_criterion"] == 3834 - 3433 == 401


def test_an_unavailable_source_NEVER_becomes_a_500_and_names_itself():
    """Back #130 a fermé trois routes qui rendaient des 500.

    Une panne de cette API interne sort en 200 avec `unavailable_reason`
    nommée, items vides, et SANS `zero_reason` : une source injoignable n'est
    pas un zéro de présélection, et les confondre ferait croire qu'aucune
    société ne passe les bornes.
    """
    def broken(query, size, offset, sort_field, sort_desc):
        return {"kind": "unavailable", "http_status": 503}

    service = svc.YahooGlobalScreener(cache=NullCache(), fetcher=broken)
    out = run(service.screen(
        region="fr", exchange=None, sector=None, industry=None,
        bounds={}, limit=5, offset=0, sort_field="ticker", sort_desc=True,
    ))
    assert out["kind"] == "unavailable"
    assert out["http_status"] == 503
    assert "items" not in out


def test_the_service_refuses_an_empty_scope_before_calling_anything():
    """Il ne doit même pas y avoir d'appel sortant sans périmètre."""
    calls: list[Any] = []

    def counting(query, size, offset, sort_field, sort_desc):
        calls.append(query)
        raise AssertionError("appel sortant sans périmètre")

    service = svc.YahooGlobalScreener(cache=NullCache(), fetcher=counting)
    with pytest.raises(ValueError):
        run(service.screen(
            region=None, exchange=None, sector=None, industry=None,
            bounds={"roe_min": 10.0}, limit=5, offset=0,
            sort_field="ticker", sort_desc=True,
        ))
    assert calls == []


# =========================================================================
# 7. La route — bornes de page, tri, et le refus de `repair`
# =========================================================================


def app_with_route(fetcher: Any) -> TestClient:
    app = FastAPI()
    app.state.yahoo_global_screener = svc.YahooGlobalScreener(
        cache=NullCache(), fetcher=fetcher
    )
    app.include_router(route.router)
    return TestClient(app)


def test_the_page_size_ceiling_is_250_and_refused_above():
    """Mesuré : 250 passe, 251 rend `400 — size is too large` chez Yahoo.

    La route borne en 422 AVANT d'appeler : laisser passer ferait remonter un
    400 d'une API interne comme s'il venait de nous.
    """
    assert svc.PAGE_SIZE_MAX == 250
    _, replayer = leverage_service()
    client = app_with_route(replayer)
    assert client.get("/api/v1/screener/global?exchange=PAR&limit=251").status_code == 422
    assert client.get("/api/v1/screener/global?exchange=PAR&limit=0").status_code == 422
    assert client.get(
        "/api/v1/screener/global?exchange=PAR&limit=250"
        "&net_debt_to_ebitda_max=3&roe_min=10"
    ).status_code == 200


def test_a_REFUSED_bound_is_422_and_NEVER_silently_ignored():
    """Le défaut que ce lot combat, et qu'il aurait été ridicule de reproduire.

    FastAPI ignore par défaut un paramètre de requête inconnu. Un appelant qui
    écrit `market_cap_min=2e9` — la première chose qu'on veut dans un screener
    mondial — recevrait une liste NON filtrée sans aucun moyen de le savoir.
    C'est l'exact pendant de ce que fait Yahoo avec un nom de critère inconnu :
    élargir la réponse au périmètre entier, en statut 200 et sans un mot.
    """
    _, replayer = leverage_service()
    client = app_with_route(replayer)

    refused = client.get(
        "/api/v1/screener/global?exchange=PAR&market_cap_min=2000000000"
    )
    assert refused.status_code == 422
    assert "market_cap_min" in refused.json()["detail"]
    assert "borne_monetaire_non_comparable_entre_places" in refused.json()["detail"]

    esg = client.get("/api/v1/screener/global?exchange=PAR&esg_score_min=50")
    assert esg.status_code == 422
    assert "score_de_jugement_tiers" in esg.json()["detail"]

    unknown = client.get("/api/v1/screener/global?exchange=PAR&roe_minimum=10")
    assert unknown.status_code == 422
    assert "roe_minimum" in unknown.json()["detail"]

    # Et la liste des noms acceptés est DÉRIVÉE de la table des critères.
    assert set(svc.CRITERIA) <= route.ACCEPTED_QUERY_NAMES
    assert not set(svc.REFUSED_CRITERIA) & route.ACCEPTED_QUERY_NAMES


def test_the_response_has_NO_always_empty_criteria_refused_field():
    """Un champ toujours vide se lit comme une garantie et n'en est pas une.

    Une borne refusée ne traverse jamais la route : elle fait 422. Servir à
    côté une liste `criteria_refused` éternellement vide laisserait croire
    qu'elle se remplirait un jour. Le détail des refus est servi par
    `/options`, où il est réellement rempli.
    """
    assert "criteria_refused" not in models.GlobalScreenerResponse.model_fields
    assert "criteria_refused" in models.GlobalScreenerOptions.model_fields


def test_an_unknown_sort_field_is_refused_by_the_route_and_not_relayed():
    """Yahoo refuse un champ de tri inconnu en 400 — le seul endroit de cette
    API où un nom faux se voit. On ne compte pas sur lui pour autant.
    """
    _, replayer = leverage_service()
    client = app_with_route(replayer)
    response = client.get("/api/v1/screener/global?exchange=PAR&sort=qualite")
    assert response.status_code == 422
    assert "qualite" in response.json()["detail"]


def test_the_route_serves_the_note_and_says_criterion_values_are_NOT_served():
    """Le contrat que le front doit lire avant de dessiner une colonne.

    Aucune valeur de critère n'est jamais rendue par cette source : une
    colonne « dette nette / EBITDA » est impossible, et c'est servi en clair
    plutôt que laissé à deviner.
    """
    _, replayer = leverage_service()
    client = app_with_route(replayer)
    body = client.get(
        "/api/v1/screener/global?exchange=PAR&net_debt_to_ebitda_max=3&roe_min=10"
    ).json()
    assert body["criterion_values_served"] is False
    assert body["criterion_values_reason"] == models.REASON_CRITERION_VALUE_NOT_SERVED
    assert body["source"] == "yahoo_screener"
    assert body["source_kind"] == "unofficial_yahoo_internal_api"
    assert body["referential"] == "yahoo_listing_level"
    assert body["page_size_max"] == 250
    assert MEASUREMENT_DOC in body["note"]


def test_the_options_route_serves_the_LIVE_lists_AND_the_dead_ones():
    """Servir les deux listes côte à côte est le seul moyen de distinguer
    « cette place n'existe pas » de « cette place rend zéro en silence ».
    """
    client = app_with_route(None)
    body = client.get("/api/v1/screener/global/options").json()
    assert len(body["regions"]) == 50
    assert len(body["exchanges"]) == 74
    assert len(body["sectors"]) == 11
    assert len(body["industries"]) == 89
    assert len(body["regions_declared_but_empty"]) == 9
    assert len(body["exchanges_declared_but_empty"]) == 8
    assert len(body["industries_declared_but_empty"]) == 56
    assert len(body["criteria"]) == len(svc.CRITERIA)
    refused = {c["criterion"]: c["unavailable_reason"] for c in body["criteria_refused"]}
    assert refused["market_cap_min"] == "borne_monetaire_non_comparable_entre_places"
    assert refused["esg_score_min"] == "score_de_jugement_tiers"
    # Aucune valeur morte ne traîne dans une liste vivante.
    assert not set(body["regions"]) & set(body["regions_declared_but_empty"])
    assert not set(body["exchanges"]) & set(body["exchanges_declared_but_empty"])
    assert not set(body["industries"]) & set(body["industries_declared_but_empty"])


def test_the_module_never_passes_repair_to_yfinance():
    """`repair=True` est interdit dans ce dépôt : 10 échecs sur 10 sous pandas 3."""
    source = (REPO_ROOT / "app" / "services" / "yahoo_global_screener.py").read_text(
        encoding="utf-8"
    )
    assert "repair=True" not in source
    assert "repair" not in source.replace("`repair` n'a rien à faire ici", "")


def test_the_existing_screener_route_is_UNTOUCHED_by_this_lot():
    """Collision attendue, et l'invariant de l'autre route doit survivre.

    `/api/v1/screener` est servi à 100 % depuis Postgres. Ce lot ne lui ajoute
    aucun chemin réseau, et le test épingle les deux phrases qui le disent.
    """
    source = (REPO_ROOT / "app" / "routes" / "screener.py").read_text(encoding="utf-8")
    assert "Servis 100 % depuis Postgres" in source
    assert "yahoo" not in source.lower()
    assert "yf.screen" not in source


# =========================================================================
# 8. Aucun chiffre servi sans sa mesure commitée
# =========================================================================

#: Un nombre tel que ces textes le SERVENT : entier à séparateur de milliers
#: à la française, décimal à la virgule, ou entier de deux chiffres et plus.
#: Aucune liste de nombres à tenir à jour — c'est la forme du test
#: `test_every_working_capital_figure_SERVED_has_its_MEASUREMENT` de
#: `tests/test_dcf.py`, reprise ici.
SERVED_NUMBER = re.compile(
    r"\d+(?:[    ]\d{3})+|\d+,\d+|\b\d{2,}\b"
)

#: Ce qui n'est PAS un chiffre servi, et qu'il faut retirer avant d'extraire :
#: les renvois de lot (`back #132`), les versions de bibliothèque
#: (`yfinance 0.2.66`) et les codes de statut HTTP, qui sont des IDENTIFIANTS.
#: Les laisser exigerait de « mesurer » un numéro de PR — et un test qui exige
#: l'absurde finit désactivé.
NOT_A_FIGURE = re.compile(
    r"#\d+|yfinance\s*[\d.]+|HTTP\s*\d{3}|`?[45]\d\d\s*—|statut\s*\d{3}|"
    r"\b(?:200|400|422|500|503)\b"
)


def _figures(text: str) -> set[str]:
    return set(SERVED_NUMBER.findall(NOT_A_FIGURE.sub(" ", text)))


def _openapi_descriptions() -> dict[str, str]:
    """Les descriptions telles que l'appelant HTTP les REÇOIT, via l'OpenAPI.

    Pas une relecture du source : l'objet que FastAPI publie.
    """
    app = FastAPI()
    app.include_router(route.router)
    schema = app.openapi()
    out: dict[str, str] = {}
    for path, methods in schema["paths"].items():
        for method, spec in methods.items():
            if spec.get("description"):
                out["%s %s (docstring)" % (method, path)] = spec["description"]
            for parameter in spec.get("parameters") or []:
                description = (parameter.get("description")
                               or (parameter.get("schema") or {}).get("description"))
                if description:
                    out["%s %s ?%s" % (method, path, parameter["name"])] = description
    return out


def _mcp_descriptions() -> dict[str, str]:
    """Les descriptions des deux outils MCP, telles que `list_tools()` les rend.

    Pas une relecture des docstrings : l'objet que l'agent reçoit. C'est la
    forme de `_mcp_dcf_description` de `tests/test_dcf.py`, et elle compte
    parce qu'une description d'outil est lue par un modèle qui décide d'appeler
    ou non — donc un chiffre faux y pèse plus lourd qu'ailleurs.
    """
    from app.mcp_server import build_server

    tools = {t.name: t for t in asyncio.run(build_server().list_tools())}
    return {
        "description MCP de %s" % name: tools[name].description
        for name in ("screener_global", "screener_global_options")
    }


def test_every_figure_SERVED_by_the_global_screener_has_its_MEASUREMENT():
    """Tout nombre servi est LITTÉRALEMENT dans le document de mesure.

    La leçon du 2026-10-04 : la route `/dcf` servait quatorze pourcentages dont
    onze justes par accident, sans que rien ne les distingue des trois
    impossibles à mesurer. Ce test applique la même règle au présent lot, et
    comme son modèle il n'a AUCUNE liste de nombres à maintenir : il extrait
    les nombres des textes servis et exige leur présence dans
    `docs/phase0/global-screener.md`. Ajouter un chiffre quelque part sans le
    mesurer casse ce test.
    """
    assert (REPO_ROOT / MEASUREMENT_DOC).exists(), MEASUREMENT_DOC
    assert (REPO_ROOT / DECISION_DOC).exists(), DECISION_DOC
    assert (REPO_ROOT / PROBE).exists(), PROBE
    measurement = (REPO_ROOT / MEASUREMENT_DOC).read_text(encoding="utf-8")

    served: dict[str, str] = {
        "note servie sur chaque réponse": models.GLOBAL_SCREENER_NOTE,
        "docstring du module de service": svc.__doc__,
        "docstring du module de route": route.__doc__,
        "docstring de market_cap_unit": svc.market_cap_unit.__doc__,
        "décision de docs/global-screener.md": (
            REPO_ROOT / DECISION_DOC
        ).read_text(encoding="utf-8"),
        **_openapi_descriptions(),
        **_mcp_descriptions(),
    }
    # Les deux textes SERVIS que l'agent lit sont bien dans le balayage : sans
    # ça, ce test se contenterait de l'OpenAPI et laisserait passer un chiffre
    # faux là où il coûte le plus cher.
    assert "description MCP de screener_global" in served

    for where, text in served.items():
        for figure in sorted(_figures(text)):
            assert figure in measurement, (
                f"{figure} est servi dans {where} mais absent de "
                f"{MEASUREMENT_DOC} : un chiffre servi sans mesure est "
                "exactement ce que ce dépôt interdit."
            )


def test_the_served_note_and_the_two_modules_NAME_the_measurement_document():
    """Des chiffres servis sans nommer le document qui les mesure sont
    irrécupérables : on ne sait plus lequel croire.
    """
    for where, text in (
        ("note", models.GLOBAL_SCREENER_NOTE),
        ("service", svc.__doc__),
        ("route", route.__doc__),
        ("modèles", models.__doc__),
    ):
        assert MEASUREMENT_DOC in text, where
    decision = (REPO_ROOT / DECISION_DOC).read_text(encoding="utf-8")
    assert MEASUREMENT_DOC in decision
    assert PROBE in decision


def test_the_probe_is_POSITIONAL_and_offers_every_measured_mode():
    """Mode positionnel, jamais `--mesure`, et chaque mesure du document a son
    mode — sinon le document n'est pas reproductible.
    """
    source = (REPO_ROOT / PROBE).read_text(encoding="utf-8")
    assert "import argparse" not in source
    assert "add_argument" not in source
    assert "argv[1]" in source
    for mode in ("criteres", "categories", "places", "pannes", "bornes",
                 "unites", "base", "fixtures"):
        assert '"%s":' % mode in source, mode


def test_the_two_mcp_tools_exist_and_live_in_the_DATA_module():
    """Le compteur, mesuré depuis `list_tools()` — jamais par un grep.

    `grep -c "@server.tool"` sur `app/mcp_tools_*.py` rend un chiffre faux :
    il manque `health`, déclaré dans `app/mcp_server.py`. Le compteur se lit
    donc où l'agent le lit.

    Et les deux outils vivent dans le module DATA, à côté de `screener` et
    `screener_options`, pas dans le module ticker. Le compteur PAR MODULE est
    ce qui attrape une répartition fausse derrière un total juste — c'est lui
    qui a rattrapé un oubli du dépôt par le passé.
    """
    from app.mcp_server import build_server

    names = [t.name for t in asyncio.run(build_server().list_tools())]
    assert "screener_global" in names
    assert "screener_global_options" in names
    assert len(names) == len(set(names)), "deux outils portent le même nom"

    data = (REPO_ROOT / "app" / "mcp_tools_data.py").read_text(encoding="utf-8")
    assert "async def screener_global(" in data
    assert "async def screener_global_options(" in data
    # Le module ticker n'est PAS touché : un autre chantier y travaille.
    ticker = (REPO_ROOT / "app" / "mcp_tools_ticker.py").read_text(encoding="utf-8")
    assert "screener_global" not in ticker
    # Et la règle de ces trois modules, qui casse le démarrage si on l'oublie.
    # Lue LIGNE PAR LIGNE : le module parle de cet import dans un commentaire,
    # et chercher la sous-chaîne y trouverait sa propre mise en garde.
    assert not any(
        line.strip() == "from __future__ import annotations"
        for line in data.splitlines()
    )


def test_the_mcp_tool_is_SEPARATE_from_the_existing_screener_tool():
    """Deux référentiels ne passent pas sous un seul nom d'outil.

    Un commutateur `source=` sur l'outil `screener` existant ferait que
    l'agent lirait une description promettant à la fois le pays du siège et le
    niveau de cotation, donc aucun des deux. C'est la raison même de la règle
    « un outil par route » de ce module, et c'est ce que `metrics_source`
    empêche côté payload.
    """
    from app.mcp_server import build_server

    tools = {t.name: t for t in asyncio.run(build_server().list_tools())}
    assert "screener" in tools and "screener_global" in tools
    schema = tools["screener"].inputSchema["properties"]
    # L'outil existant n'a gagné NI commutateur de source NI vocabulaire Yahoo.
    for forbidden in ("source", "referential", "region"):
        assert forbidden not in schema, forbidden


def test_the_mcp_description_carries_the_three_REFUSALS_an_agent_must_read():
    """Un agent décide d'appeler sur la seule lecture de la description.

    Les trois refus doivent donc y être, pas seulement dans le payload : sinon
    il appelle en espérant une colonne de dette nette/EBITDA, ou pose une
    borne de capitalisation, et ne comprend le refus qu'après coup.
    """
    description = _mcp_descriptions()["description MCP de screener_global"]
    # 1. Les critères sont des FILTRES, jamais des colonnes.
    assert "FILTRES" in description
    assert "AUCUNE VALEUR DE CRITÈRE N'EST RENDUE" in description
    assert "criterion_values_served" in description
    # 2. Aucune borne monétaire, et la mesure qui l'impose.
    assert "AUCUNE BORNE MONÉTAIRE" in description
    assert "33 826 197 733 376" in description
    # 3. Le référentiel, et le fait que les comptes ne se comparent pas.
    # `list_tools()` DÉSINDENTE la docstring : comparer avec l'indentation du
    # source ne vérifierait rien de ce que l'agent lit réellement.
    assert "NIVEAU DE" in description and "COTATION" in description
    assert "ne se comparent pas" in description
    assert "metrics_source: yahoo_screener_quote" in description
    # Et la borne de page, qui diffère de celle de la route HTTP.
    assert "150" in description and "250" in description
    # Zéro verdict.
    assert "AUCUN VERDICT" in description


def test_the_mcp_limit_is_bounded_BELOW_the_http_route_by_MEASURE():
    """Mesuré : une page de 250 lignes pèse jusqu'à 254 436 octets, soit
    124,2 % du plafond de relais — le refus serait systématique sur les places
    dont les lignes portent peu de cotation.

    La borne de 150 n'est pas le plus grand `limit` qui passe : c'est le plus
    grand qui passe MÊME SI chaque ligne était la plus lourde jamais mesurée
    (1 091 octets), soit 163 650 octets pour un plafond de 204 800.
    """
    from app.mcp_server import PAYLOAD_LIMIT_BYTES, build_server

    tools = {t.name: t for t in asyncio.run(build_server().list_tools())}
    limit = tools["screener_global"].inputSchema["properties"]["limit"]
    assert limit["maximum"] == 150
    assert limit["minimum"] == 1
    assert limit["default"] == 50
    # La route HTTP, elle, garde 250 : les deux bornes diffèrent exprès.
    assert svc.PAGE_SIZE_MAX == 250
    assert limit["maximum"] < svc.PAGE_SIZE_MAX
    # Et l'arithmétique du pire cas tient, plafond du dépôt à l'appui.
    assert PAYLOAD_LIMIT_BYTES == 204800
    assert limit["maximum"] * 1091 == 163650 < PAYLOAD_LIMIT_BYTES
    assert 200 * 1091 > PAYLOAD_LIMIT_BYTES
