"""Logique pure de la découverte : capitalisation, scores aplatis, initiés.

Aucun réseau, aucune base, aucun mock. Tout ce qui est testé ici est une
fonction pure de `app/services/discovery_metrics.py`, et chaque test protège
une décision NOMMÉE — pas une ligne de code.

Les fixtures XBRL réelles (`tests/fixtures/xbrl/`) sont réutilisées plutôt que
recréées : elles protègent déjà des décisions de `xbrl_facts` (RIO en IFRS et
USD, SAP en euros, Toyota à deux référentiels), et les faire passer par la
chaîne de capitalisation vérifie que ces décisions survivent au nouveau
module.
"""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from app.services import discovery_metrics as dm
from app.services import quality_scores, xbrl_facts

FIXTURES = Path(__file__).parent / "fixtures" / "xbrl"


def load(symbol: str) -> dict:
    return json.loads((FIXTURES / f"{symbol}.json").read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# Divisions SIC
# ---------------------------------------------------------------------------


def test_sic_division_places_manufacturing_where_altman_expects_it():
    """2000-3999 est la population d'estimation de l'Altman Z de 1968.

    La borne n'est pas décorative : `quality_scores.MANUFACTURING_SIC` décide
    avec elle si le Z d'origine s'applique. Les deux définitions doivent
    coïncider, sinon le screener classerait « industriel » un émetteur que
    `/quality` refuse, ou l'inverse.
    """
    low, high = quality_scores.MANUFACTURING_SIC
    assert dm.sic_division(low) == ("D", "Industrie manufacturière")
    assert dm.sic_division(high) == ("D", "Industrie manufacturière")
    assert dm.sic_division(low - 1)[0] != "D"
    assert dm.sic_division(high + 1)[0] != "D"


def test_sic_division_returns_null_rather_than_the_neighbouring_division():
    """Un code hors des bornes du manuel ne se range PAS dans la division voisine.

    `null` plutôt que le voisin, comme partout dans le dépôt. Un code inventé
    rangé dans « Services » serait une classification fabriquée.
    """
    assert dm.sic_division(9050) == (None, None)  # entre J et I, dans aucune
    assert dm.sic_division(0) == (None, None)
    assert dm.sic_division(None) == (None, None)
    assert dm.sic_division("pas un code") == (None, None)


def test_sic_division_reads_a_string_code_as_the_sec_publishes_it():
    """`sub.txt` sert le SIC en TEXTE. Le lire comme un entier est notre travail."""
    assert dm.sic_division("2834") == dm.sic_division(2834)
    assert dm.sic_division(" 6022 ")[0] == "H"


# ---------------------------------------------------------------------------
# Le facteur de splits — le troisième terme du produit
# ---------------------------------------------------------------------------


def test_split_factor_is_one_without_splits():
    assert dm.split_factor_since([], date(2025, 12, 31)) == 1
    assert dm.split_factor_since(None, date(2025, 12, 31)) == 1


def test_split_factor_ignores_splits_at_or_before_the_share_count_date():
    """Un split du jour même de la clôture est DÉJÀ dans le nombre déposé.

    L'inclure le compterait deux fois — et un facteur 2 de trop sur une
    capitalisation ne ressemble pas à une panne, seulement à une société deux
    fois plus grosse.
    """
    as_of = date(2025, 12, 31)
    assert dm.split_factor_since([(date(2025, 12, 31), 2)], as_of) == 1
    assert dm.split_factor_since([(date(2025, 6, 1), 4)], as_of) == 1
    assert dm.split_factor_since([(date(2026, 1, 2), 2)], as_of) == 2


def test_split_factor_multiplies_several_reverse_splits():
    """ADTX a subi TROIS regroupements en douze mois. Mesuré, pas inventé.

    Le produit est ce qui ramène le nombre d'actions déposé dans la base du
    cours d'aujourd'hui ; n'en appliquer qu'un laisserait la capitalisation
    fausse d'un facteur huit.
    """
    splits = [
        ("2025-11-03", 0.008849557522123894),
        ("2026-03-09", 0.125),
        ("2026-05-18", 0.037037037037037035),
    ]
    factor = dm.split_factor_since(splits, date(2025, 9, 30))
    expected = Decimal("0.008849557522123894") * Decimal("0.125") * Decimal(
        "0.037037037037037035"
    )
    assert factor == expected
    assert factor < 1  # des regroupements RÉDUISENT le nombre d'actions


def test_split_factor_skips_unusable_entries_rather_than_failing():
    """Un ratio nul ou illisible n'arrête pas le calcul et ne vaut pas zéro.

    Un facteur à zéro écraserait la capitalisation de l'émetteur à zéro —
    c'est-à-dire un chiffre faux et plausible, le pire des deux mondes.
    """
    splits = [("2026-01-02", 0), ("pas une date", 2), ("2026-02-02", None), ("2026-03-02", 3)]
    assert dm.split_factor_since(splits, date(2025, 12, 31)) == 3


# ---------------------------------------------------------------------------
# La base d'actions
# ---------------------------------------------------------------------------


def test_cover_page_wins_because_the_price_is_todays():
    """`/quality` ÉCARTE la page de garde `dei` ; ici elle passe en tête.

    Ce n'est pas une contradiction, c'est le même raisonnement appliqué à une
    autre question. `dei` est daté du DÉPÔT : disqualifiant face à un cours de
    fin d'exercice (Altman Z), exactement ce qu'on cherche face au cours
    d'aujourd'hui.
    """
    # ASML porte 18 points de `shares_outstanding_end` : sans la priorité, la
    # page de garde perdrait contre eux, et le test ne prouverait rien.
    fundamentals = xbrl_facts.extract_fundamentals(load("ASML"))
    assert dm.resolve_shares(None, fundamentals)["basis"] == dm.SHARES_BASIS_PERIOD_END

    cover = {"val": 390_000_000, "end": "2026-07-18"}
    chosen = dm.resolve_shares(cover, fundamentals)
    assert chosen["basis"] == dm.SHARES_BASIS_COVER_PAGE
    assert chosen["as_of"] == date(2026, 7, 18)
    assert chosen["value"] == Decimal(390_000_000)


def test_the_xbrl_close_is_the_fallback_when_the_frame_misses_the_issuer():
    """Les cadres `dei` ne couvrent pas tout le périmètre, et de loin.

    Mesuré : les trois cadres `dei` unis couvrent 5 644 sociétés, dont 3 979
    des 5 763 CIK du périmètre (69,0 %). Le repli XBRL n'est donc pas un cas
    limite, c'est un tiers des lignes.

    Les deux bases de repli sont exercées : ASML tague la clôture d'exercice,
    RIO ne tague QUE la moyenne diluée — le trou que
    `docs/relative-valuation.md` mesure sur la moitié de son panel.
    """
    asml = dm.resolve_shares(None, xbrl_facts.extract_fundamentals(load("ASML")))
    assert asml["basis"] == dm.SHARES_BASIS_PERIOD_END
    assert asml["value"] > 0 and isinstance(asml["as_of"], date)

    rio = dm.resolve_shares(None, xbrl_facts.extract_fundamentals(load("RIO")))
    assert rio["basis"] == dm.SHARES_BASIS_DILUTED_AVERAGE
    assert rio["value"] > 0 and isinstance(rio["as_of"], date)


def test_no_share_count_returns_none_rather_than_a_guess():
    assert dm.resolve_shares(None, {}) is None
    assert dm.resolve_shares(None, {"concepts": {}}) is None
    assert dm.resolve_shares({"val": None, "end": "2026-06-30"}, {}) is None
    assert dm.resolve_shares({"val": 0, "end": "2026-06-30"}, {}) is None
    # Une valeur sans date est inutilisable : sans date, aucun facteur de
    # splits n'est calculable, donc aucune base commune avec le cours.
    assert dm.resolve_shares({"val": 1000}, {}) is None


def test_the_most_recent_point_of_a_concept_wins_and_it_is_dated_by_end():
    """`fy` porte l'exercice du DÉPÔT, jamais celui de la donnée.

    Piège documenté dans `xbrl_facts` : la première ligne d'Apple couvre
    2006-2007 et porte `fy: 2009`. Le tri se fait sur `end`.
    """
    fundamentals = {
        "concepts": {
            "shares_outstanding_end": {
                "series": [
                    {"year": 2009, "end": "2007-09-29", "value": 900},
                    {"year": 2024, "end": "2024-09-28", "value": 100},
                ]
            }
        }
    }
    chosen = dm.resolve_shares(None, fundamentals)
    assert chosen["as_of"] == date(2024, 9, 28)
    assert chosen["value"] == Decimal(100)


# ---------------------------------------------------------------------------
# La capitalisation
# ---------------------------------------------------------------------------


def test_market_capitalization_is_the_product_of_the_three_terms():
    shares = {"value": Decimal(1_000_000), "as_of": date(2025, 12, 31), "basis": "x"}
    assert dm.market_capitalization(10, shares, Decimal(1)) == 10_000_000
    assert dm.market_capitalization(10, shares, Decimal("0.25")) == 2_500_000


def test_market_capitalization_is_null_and_never_zero_when_a_term_is_missing():
    """`null` n'est pas `0` — c'est la doctrine du dépôt appliquée ici.

    Une capitalisation à zéro passerait `max_market_cap=1e9` et rendrait une
    société inconnue dans une liste de petites capitalisations. L'absence
    l'écarte des DEUX bornes, ce qui est le seul comportement défendable.
    """
    shares = {"value": Decimal(1000), "as_of": date(2025, 12, 31), "basis": "x"}
    assert dm.market_capitalization(None, shares, Decimal(1)) is None
    assert dm.market_capitalization(0, shares, Decimal(1)) is None
    assert dm.market_capitalization(-3, shares, Decimal(1)) is None
    assert dm.market_capitalization(10, None, Decimal(1)) is None
    assert dm.market_capitalization(10, {"value": 0}, Decimal(1)) is None
    assert dm.market_capitalization(10, shares, Decimal(0)) is None


def test_market_capitalization_uses_decimal_so_the_price_is_not_dusted():
    """`Decimal(str(x))` et non `Decimal(float)` : la poussière binaire coûte cher.

    Sur un milliard d'actions, l'écart entre les deux conversions se compte en
    milliers de dollars — invisible à l'œil et présent dans la colonne triée.
    """
    shares = {"value": Decimal(1_000_000_000), "as_of": date(2025, 1, 1), "basis": "x"}
    assert dm.market_capitalization(0.1, shares, Decimal(1)) == 100_000_000.0


# ---------------------------------------------------------------------------
# Rendement du dividende
# ---------------------------------------------------------------------------


def test_dividend_yield_is_null_for_a_company_that_pays_nothing():
    """AUCUN dividende rend `null`, pas `0`, et c'est tout l'enjeu.

    Écrire zéro ferait apparaître une société qui ne distribue rien dans
    « rendement au plus 3 % ». Elle n'y a pas sa place : elle ne distribue pas
    peu, elle ne distribue pas.
    """
    assert dm.dividend_yield(None, 100) is None
    assert dm.dividend_yield(0, 100) is None
    assert dm.dividend_yield(0.0, 100) is None


def test_dividend_yield_refuses_a_non_positive_price():
    assert dm.dividend_yield(2, 0) is None
    assert dm.dividend_yield(2, None) is None
    assert dm.dividend_yield(2, -5) is None


def test_dividend_yield_is_a_percentage():
    assert dm.dividend_yield(2.5, 50) == pytest.approx(5.0)


# ---------------------------------------------------------------------------
# Dette totale
# ---------------------------------------------------------------------------


def test_total_debt_never_sums_the_current_debt_components():
    """La règle de `resolve_current_debt` traverse intacte.

    Deux composantes sans total publié : `null` côté courant, donc la dette
    totale se réduit à la dette long terme. Leur somme dépasse le total publié
    chez 22,5 % des émetteurs qui publient les trois.
    """
    fundamentals = {
        "concepts": {
            "long_term_debt": {"series": [{"year": 2025, "value": 1000}]},
            "long_term_debt_current": {"series": [{"year": 2025, "value": 100}]},
            "short_term_borrowings": {"series": [{"year": 2025, "value": 50}]},
        }
    }
    assert dm.total_debt(fundamentals, 2025) == Decimal(1000)


def test_total_debt_adds_the_published_total_when_there_is_one():
    fundamentals = {
        "concepts": {
            "long_term_debt": {"series": [{"year": 2025, "value": 1000}]},
            "debt_current": {"series": [{"year": 2025, "value": 120}]},
            "long_term_debt_current": {"series": [{"year": 2025, "value": 100}]},
            "short_term_borrowings": {"series": [{"year": 2025, "value": 50}]},
        }
    }
    assert dm.total_debt(fundamentals, 2025) == Decimal(1120)


def test_total_debt_is_null_when_nothing_is_tagged():
    """Ne rien publier n'est pas publier zéro. Un émetteur sans tag de dette
    n'est pas un émetteur sans dette."""
    assert dm.total_debt({"concepts": {}}, 2025) is None
    assert dm.total_debt({"concepts": {}}, None) is None


# ---------------------------------------------------------------------------
# Scores aplatis
# ---------------------------------------------------------------------------


def test_flatten_quality_serves_the_latest_year_only():
    """Une valeur par émetteur, pas une série : c'est ce que filtrer exige.

    `/quality` reste la route qui sert l'historique complet avec ses statuts
    et ses raisons ; la colonne SQL n'est qu'une coordonnée de filtrage.
    """
    fundamentals = xbrl_facts.extract_fundamentals(load("ASML"))
    quality = quality_scores.compute_quality(fundamentals, None, None, years=1)
    flat = dm.flatten_quality(quality)
    assert len(quality["years"]) == 1
    assert flat["quality_fiscal_year"] == quality["years"][0]["fiscal_year"]

    # Sans `years`, tous les exercices sont calculés — et c'est toujours le
    # PREMIER, le plus récent, qui est aplati.
    full = quality_scores.compute_quality(fundamentals, None, None)
    assert len(full["years"]) > 1
    assert dm.flatten_quality(full)["quality_fiscal_year"] == flat["quality_fiscal_year"]


def test_flatten_quality_converts_roic_and_roe_to_percent():
    """`/quality` sert des FRACTIONS, le screener des POURCENTS.

    Mélanger les deux unités dans une même ligne rendrait « ROIC ≥ 10 »
    ambigu, et l'ambiguïté se trancherait au détriment de l'appelant :
    `roe` et `roa` de `financial_metrics` sont déjà en pourcent.
    """
    quality = {
        "years": [
            {
                "fiscal_year": 2025,
                "roic": {"value": 0.125, "status": "computed"},
                "dupont": {"three_factor": {"value": 0.25, "status": "computed"}},
                "piotroski": {"value": 7, "criteria_evaluated": 9},
                "altman": {"z_double_prime": {"value": 3.1}},
                "beneish": {"value": -2.5},
            }
        ]
    }
    flat = dm.flatten_quality(quality)
    assert flat["roic"] == pytest.approx(12.5)
    assert flat["dupont_roe"] == pytest.approx(25.0)
    # Le Piotroski et le Z″ ne sont PAS des ratios : ils ne sont pas convertis.
    assert flat["piotroski"] == 7
    assert flat["altman_z2"] == 3.1


def test_flatten_quality_keeps_the_piotroski_denominator():
    """6 sur 7 n'est pas 6 sur 9. Le dénominateur accompagne toujours le score.

    Sans lui, un score partiel se lirait comme un score complet médiocre, et
    un trou de données deviendrait un jugement défavorable — la forme la plus
    discrète du chiffre faux.
    """
    quality = {
        "years": [
            {
                "fiscal_year": 2025,
                "roic": {},
                "dupont": {"three_factor": {}},
                "piotroski": {"value": 6, "criteria_evaluated": 7, "complete": False},
                "altman": {"z_double_prime": {}},
                "beneish": {},
            }
        ]
    }
    flat = dm.flatten_quality(quality)
    assert flat["piotroski"] == 6
    assert flat["piotroski_criteria_evaluated"] == 7


def test_flatten_quality_reads_a_null_value_as_absent_whatever_the_status():
    """`status` prime sur `value` : `undefined` et `missing_inputs` rendent `null`.

    Une garde de signe (capitaux propres ≤ 0) et une entrée manquante donnent
    la même absence côté colonne. Le POURQUOI reste servi par `/quality` ;
    une colonne SQL ne porte qu'une valeur.
    """
    quality = {
        "years": [
            {
                "fiscal_year": 2025,
                "roic": {"value": None, "status": "undefined"},
                "dupont": {"three_factor": {"value": None, "status": "missing_inputs"}},
                "piotroski": {"value": None},
                "altman": {"z_double_prime": {"value": None, "status": "not_applicable"}},
                "beneish": {"value": None},
            }
        ]
    }
    flat = dm.flatten_quality(quality)
    assert all(
        flat[key] is None
        for key in ("roic", "dupont_roe", "piotroski", "altman_z2", "beneish_m")
    )


def test_flatten_quality_on_an_issuer_without_a_fiscal_year_is_all_null():
    flat = dm.flatten_quality({"years": []})
    assert set(flat) == {
        "quality_fiscal_year",
        "piotroski",
        "piotroski_criteria_evaluated",
        "altman_z2",
        "roic",
        "dupont_roe",
        "beneish_m",
    }
    assert all(value is None for value in flat.values())
    assert dm.flatten_quality(None) == flat


def test_the_flattened_roe_is_the_screener_roe():
    """Le ROE du DuPont EST celui de `financial_metrics`, à l'unité près.

    `docs/quality-scores.md` en fait une égalité vérifiée par test plutôt
    qu'un nombre écrit à la main. Elle doit survivre à l'aplatissement,
    sinon le screener afficherait deux ROE différents pour la même société.
    """
    from app.services import financial_metrics

    for symbol in ("ASML", "RIO", "SAP", "TM", "DEO"):
        fundamentals = xbrl_facts.extract_fundamentals(load(symbol))
        quality = quality_scores.compute_quality(fundamentals, None, None, years=1)
        flat = dm.flatten_quality(quality)
        row = financial_metrics.compute_metrics(fundamentals)
        if flat["dupont_roe"] is None or row["roe"] is None:
            continue
        assert flat["dupont_roe"] == pytest.approx(row["roe"], rel=1e-9)


def test_ifrs_issuers_get_their_scores_too():
    """RIO publie en `ifrs-full` : les scores sont sans unité, donc calculables.

    C'est la même propriété qui donne des ratios aux 552 émetteurs IFRS du
    bulk. Seuls les MONTANTS (la dette) restent bornés au dollar.
    """
    fundamentals = xbrl_facts.extract_fundamentals(load("RIO"))
    assert fundamentals["taxonomy"] == "ifrs-full"
    quality = quality_scores.compute_quality(fundamentals, None, None, years=1)
    flat = dm.flatten_quality(quality)
    assert flat["quality_fiscal_year"] is not None


# ---------------------------------------------------------------------------
# Achats groupés d'initiés
# ---------------------------------------------------------------------------


def test_the_issuer_symbol_sentinels_are_refused():
    """« NONE » et « N/A » ne sont pas des chaînes vides — mesuré sur `2026q1`.

    141 dépôts portent littéralement « NONE » et 34 « N/A ». Un traitement
    qui ne teste que la vacuité les laisse passer, et « NONE » arrive EN TÊTE
    du classement des achats groupés avec 141 initiés et 1,04 Md$.
    """
    assert dm.clean_issuer_symbol("NONE") is None
    assert dm.clean_issuer_symbol("n/a") is None
    assert dm.clean_issuer_symbol("  ") is None
    assert dm.clean_issuer_symbol(None) is None
    assert dm.clean_issuer_symbol(" aapl ") == "AAPL"


def test_only_market_purchases_are_counted():
    """Code `P` seulement. `A` (attribution) et `F` (retenue fiscale) sont plus
    fréquents et ne sont pas des convictions."""
    submissions = {"a1": {"ISSUERCIK": "320193", "ISSUERTRADINGSYMBOL": "AAPL"}}
    owners = {"a1": {"111"}}
    transactions = [
        {"ACCESSION_NUMBER": "a1", "TRANS_CODE": "A", "TRANS_SHARES": "10", "TRANS_PRICEPERSHARE": "5"},
        {"ACCESSION_NUMBER": "a1", "TRANS_CODE": "F", "TRANS_SHARES": "10", "TRANS_PRICEPERSHARE": "5"},
        {"ACCESSION_NUMBER": "a1", "TRANS_CODE": "S", "TRANS_SHARES": "10", "TRANS_PRICEPERSHARE": "5"},
    ]
    assert dm.aggregate_insider_buys(submissions, owners, transactions) == {}


def test_insiders_are_counted_as_people_not_as_transactions():
    """Un dirigeant qui achète trois fois dépose trois Form 4.

    Le compter trois fois ferait passer une conviction individuelle pour un
    mouvement collectif — précisément ce que la famille prétend mesurer.
    """
    submissions = {
        "a1": {"ISSUERCIK": "320193", "ISSUERTRADINGSYMBOL": "AAPL"},
        "a2": {"ISSUERCIK": "320193", "ISSUERTRADINGSYMBOL": "AAPL"},
        "a3": {"ISSUERCIK": "320193", "ISSUERTRADINGSYMBOL": "AAPL"},
    }
    owners = {"a1": {"111"}, "a2": {"111"}, "a3": {"222"}}
    # Trois jours différents : le même déclarant, le même jour et les mêmes
    # chiffres dans deux dépôts, c'est UN achat déclaré deux fois (D43-2, un
    # dépôt refait) — ce test-là porte sur trois achats réels.
    transactions = [
        {"ACCESSION_NUMBER": acc, "TRANS_CODE": "P", "TRANS_SHARES": "10",
         "TRANS_PRICEPERSHARE": "5", "TRANS_DATE": f"0{day}-JAN-2026"}
        for acc, day in (("a1", 5), ("a2", 6), ("a3", 7))
    ]
    result = dm.aggregate_insider_buys(submissions, owners, transactions)
    assert len(result[320193]["buyers"]) == 2
    assert result[320193]["transactions"] == 3
    assert result[320193]["value"] == Decimal(150)


def test_aggregation_keys_on_the_cik_not_on_the_declared_symbol():
    """Le CIK est l'identifiant de la SEC ; le symbole est déclaratif.

    Joindre par CIK écarte d'un coup les sentinelles, les symboles vides et
    les changements de ticker — et c'est la clé que `financial_metrics` porte
    déjà.
    """
    submissions = {"a1": {"ISSUERCIK": "1234", "ISSUERTRADINGSYMBOL": "NONE"}}
    owners = {"a1": {"9"}}
    transactions = [
        {"ACCESSION_NUMBER": "a1", "TRANS_CODE": "P", "TRANS_SHARES": "1",
         "TRANS_PRICEPERSHARE": "1"}
    ]
    result = dm.aggregate_insider_buys(submissions, owners, transactions)
    assert set(result) == {1234}
    assert result[1234]["symbol"] is None  # la sentinelle n'a pas survécu


def test_a_purchase_without_a_price_still_counts_as_a_purchase():
    """Prix absent → pas de valeur, mais la transaction et l'acheteur comptent.

    L'écrire à zéro écraserait la valeur totale du titre ; l'ignorer ferait
    disparaître un acheteur réel.
    """
    submissions = {"a1": {"ISSUERCIK": "1", "ISSUERTRADINGSYMBOL": "X"}}
    owners = {"a1": {"9"}}
    transactions = [
        {"ACCESSION_NUMBER": "a1", "TRANS_CODE": "P", "TRANS_SHARES": "100",
         "TRANS_PRICEPERSHARE": ""},
    ]
    result = dm.aggregate_insider_buys(submissions, owners, transactions)
    assert result[1]["transactions"] == 1
    assert result[1]["buyers"] == {"9"}
    assert result[1]["value"] == Decimal(0)


def test_a_transaction_whose_submission_is_unknown_is_dropped():
    """Sans dépôt, pas d'émetteur. Un achat rattaché à rien n'est pas rattaché
    au hasard."""
    transactions = [
        {"ACCESSION_NUMBER": "inconnu", "TRANS_CODE": "P", "TRANS_SHARES": "1",
         "TRANS_PRICEPERSHARE": "1"}
    ]
    assert dm.aggregate_insider_buys({}, {}, transactions) == {}


def test_the_dataset_date_format_is_not_iso_and_does_not_depend_on_the_locale():
    """`31-MAR-2026`. `strptime('%b')` lirait les mois dans la langue du process
    et refuserait `MAR` sur un serveur en français."""
    assert dm.parse_dataset_date("31-MAR-2026") == date(2026, 3, 31)
    assert dm.parse_dataset_date("01-JAN-2025") == date(2025, 1, 1)
    assert dm.parse_dataset_date("2026-03-31") == date(2026, 3, 31)
    assert dm.parse_dataset_date("n'importe quoi") is None
    assert dm.parse_dataset_date(None) is None


def test_insider_rows_drop_issuers_outside_the_screener_scope():
    """Un achat groupé sur un titre que le screener ne sert pas n'est
    atteignable par aucun filtre : la ligne n'a pas lieu d'être écrite."""
    aggregates = {
        1: {"buyers": {"a", "b"}, "transactions": 3, "value": Decimal(100)},
        2: {"buyers": {"c"}, "transactions": 1, "value": Decimal(50)},
    }
    rows = dm.insider_rows(
        aggregates, {1: "AAA"}, (date(2026, 1, 1), date(2026, 3, 31)), "2026q1",
        date(2026, 9, 18),
    )
    assert [r["symbol"] for r in rows] == ["AAA"]
    assert rows[0]["insider_buyers"] == 2
    assert rows[0]["insider_window_start"] == date(2026, 1, 1)
    assert rows[0]["insider_dataset"] == "2026q1"


def test_insider_rows_never_write_a_zero_value():
    """Zéro dollar acheté n'est pas « zéro » : c'est « aucun prix déclaré »."""
    aggregates = {1: {"buyers": {"a"}, "transactions": 1, "value": Decimal(0)}}
    rows = dm.insider_rows(aggregates, {1: "AAA"}, (None, None), "2026q1", date(2026, 9, 18))
    assert rows[0]["insider_buy_value"] is None


# ---------------------------------------------------------------------------
# Les quatre refus de capitalisation — chacun corrige un chiffre FAUX ET PLAUSIBLE
# ---------------------------------------------------------------------------


def test_a_preferred_share_ticker_gets_no_market_cap():
    """`BAC-PL` sortait à 8 741 Md$ avant cette garde.

    `company_tickers.json` fait pointer la préférentielle sur le CIK de la
    banque : son cours (1 250 $) rencontrait le nombre d'actions ORDINAIRES.
    La garde est la regex `is_us_ticker` du dépôt, pas une liste de suffixes —
    elle existe déjà et écarte la même chose sur les neuf endpoints US.
    """
    for symbol in ("BAC-PL", "WFC-PL", "BRK.B"):
        assert dm.qualify_market_cap(
            symbol, has_price=True, has_shares=True, filer_form="10-K",
            is_primary_ticker=True, verified=True,
        ) == dm.MARKET_CAP_NOT_COMMON


def test_a_foreign_private_issuer_gets_no_market_cap():
    """VIK 37 561 Md$, BBD 36 491, LTM 29 443, TSM 11 264 — quatre mesurés faux.

    Chez un déposant 20-F/40-F, les companyfacts comptent des actions
    ORDINAIRES et le cours est celui d'un ADR, dont le ratio (1 pour 5 chez
    TSMC) n'est nulle part dans les données. Même refus que les multiples de
    `/relative-valuation`, pour la même raison.
    """
    for form in ("20-F", "40-F", "20-F/A"):
        assert dm.qualify_market_cap(
            "TSM", has_price=True, has_shares=True, filer_form=form,
            is_primary_ticker=True, verified=True,
        ) == dm.MARKET_CAP_ADR


def test_a_domestic_filer_is_computed():
    for form in sorted(dm.DOMESTIC_ANNUAL_FORMS):
        assert dm.qualify_market_cap(
            "AAPL", has_price=True, has_shares=True, filer_form=form,
            is_primary_ticker=True, verified=True,
        ) == dm.MARKET_CAP_COMPUTED


def test_the_domestic_forms_are_imported_and_not_rewritten():
    """Deux listes de formes divergeraient le jour où la SEC en ajoute une."""
    assert dm.DOMESTIC_ANNUAL_FORMS is quality_scores.DOMESTIC_ANNUAL_FORMS


def test_only_one_ticker_per_cik_carries_the_market_cap():
    """`GOOG` et `GOOGL` recevaient tous deux la capitalisation du GROUPE.

    Dans une liste de découverte, la même société apparaissait deux fois avec
    4 300 Md$ chacune. Et `HQWWW`, un bon de souscription, héritait du compte
    d'actions de `HQ`. Le symbole le plus court gagne — c'est presque toujours
    la ligne principale, et c'est déjà le départage de la recherche `q`.
    """
    scope = [("GOOGL", 1652044), ("GOOG", 1652044), ("HQWWW", 9), ("HQ", 9)]
    assert dm.primary_tickers(scope) == {"GOOG", "HQ"}
    assert dm.qualify_market_cap(
        "GOOGL", has_price=True, has_shares=True, filer_form="10-K",
        is_primary_ticker=False, verified=True,
    ) == dm.MARKET_CAP_SECONDARY


def test_primary_ticker_ties_are_broken_alphabetically_so_the_run_is_reproducible():
    """Deux symboles de même longueur ne doivent pas dépendre de l'ordre du dict.

    Un départage instable ferait changer la société qui porte la
    capitalisation d'une ingestion à l'autre, sans qu'aucune donnée n'ait
    bougé.
    """
    assert dm.primary_tickers([("BBB", 1), ("AAA", 1)]) == {"AAA"}
    assert dm.primary_tickers([("AAA", 1), ("BBB", 1)]) == {"AAA"}


# D108 — `docs/phase0/capitalisation-symbole.md`. Rangs relevés dans
# `company_tickers.json` le 2026-12-06 (`capitalisation-symbole-gel.json`).
PRU_SCOPE = [("PFH", 1137774), ("PRH", 1137774), ("PRS", 1137774), ("PRU", 1137774)]
SEC_ORDER = {
    "PFH": 9779, "PRH": 9780, "PRS": 9781, "PRU": 395,
    "CRBD": 9476, "CRBG": 748, "GOOG": 7385, "GOOGL": 2,
}


def test_the_market_cap_goes_to_the_symbol_the_sec_lists_first():
    """`PRH`, une obligation à 20,42 $, sortait à 7,00 Md$ et `PRU` à `null`.

    Le plus court puis l'alphabet donnait `PFH` (une dette). L'ordre de
    `company_tickers.json` rend une action pour 517 émetteurs sur 520 dont la
    page de garde nomme les titres, et s'accorde avec les initiés sur 234 / 234
    sur quatre trimestres jamais lus avant (C6).
    """
    scope = PRU_SCOPE + [("CRBD", 1889539), ("CRBG", 1889539), ("AAPL", 320193)]
    primary, undetermined = dm.listed_first_tickers(scope, SEC_ORDER)
    assert primary == {"PRU", "CRBG", "AAPL"}
    assert undetermined == set()


def test_two_common_classes_give_the_market_cap_to_one_of_them_only():
    """`GOOGL` vient avant `GOOG` à la SEC : l'une ou l'autre, jamais les deux."""
    primary, _ = dm.listed_first_tickers([("GOOG", 1), ("GOOGL", 1)], SEC_ORDER)
    assert primary == {"GOOGL"}


def test_without_the_sec_order_a_multi_symbol_issuer_is_undetermined():
    """Fichier SEC illisible : on ne retombe pas sur le plus court.

    Retomber sur l'ancienne règle remettrait la capitalisation de Prudential
    sur une obligation. Un émetteur à un seul symbole n'a rien à départager.
    """
    primary, undetermined = dm.listed_first_tickers(PRU_SCOPE + [("AAPL", 320193)], None)
    assert primary == {"AAPL"}
    assert undetermined == {1137774}


def test_an_issuer_whose_symbols_the_sec_no_longer_lists_is_undetermined():
    primary, undetermined = dm.listed_first_tickers([("OLDA", 7), ("OLDB", 7)], SEC_ORDER)
    assert primary == set()
    assert undetermined == {7}


def _prudential_rows(order):
    from scripts import refresh_discovery_metrics as rdm

    cover = {1137774: {"val": 343_000_000, "end": "2026-09-30"}}
    prices = {
        "PRU": {"close": 105.0, "close_date": date(2026, 12, 4)},
        "PRH": {"close": 20.42, "close_date": date(2026, 12, 4)},
    }
    forms = {s: "10-K" for s, _ in PRU_SCOPE}
    rows, _ = rdm.build_market_rows(
        PRU_SCOPE, cover, prices, {}, forms, date(2026, 12, 6), None, order
    )
    return {r["symbol"]: r for r in rows}


def test_the_market_stage_puts_prudential_on_pru_and_not_on_its_bond():
    rows = _prudential_rows(SEC_ORDER)
    assert rows["PRU"]["market_cap_status"] == dm.MARKET_CAP_COMPUTED
    assert rows["PRU"]["market_cap"] == pytest.approx(105.0 * 343_000_000)
    assert rows["PRH"]["market_cap_status"] == dm.MARKET_CAP_SECONDARY
    assert rows["PRH"]["market_cap"] is None


def test_the_market_stage_without_the_sec_order_serves_no_market_cap():
    rows = _prudential_rows(None)
    assert {r["market_cap_status"] for r in rows.values()} == {
        dm.MARKET_CAP_PRIMARY_UNDETERMINED
    }
    assert all(r["market_cap"] is None for r in rows.values())


def test_an_undetermined_primary_symbol_has_its_own_status():
    """Ni `computed`, ni « ligne secondaire » : on ne sait pas laquelle porte."""
    assert dm.qualify_market_cap(
        "PRU", has_price=True, has_shares=True, filer_form="10-K",
        is_primary_ticker=None, verified=True,
    ) == dm.MARKET_CAP_PRIMARY_UNDETERMINED
    assert dm.MARKET_CAP_PRIMARY_UNDETERMINED == "primary_ticker_undetermined"


def test_an_unverified_share_basis_gets_no_market_cap():
    """Sans la forme du dépôt, on ne sait pas si le produit a un sens.

    `null` plutôt qu'un nombre dont on ignore s'il est faux d'un facteur cinq.
    C'est ce qui permet de rafraîchir les COURS sans retélécharger 1,41 Go
    tout en refusant de qualifier une base qu'on n'a pas vue.
    """
    assert dm.qualify_market_cap(
        "AAPL", has_price=True, has_shares=True, filer_form=None,
        is_primary_ticker=True, verified=False,
    ) == dm.MARKET_CAP_UNVERIFIED
    assert dm.qualify_market_cap(
        "AAPL", has_price=True, has_shares=True, filer_form=None,
        is_primary_ticker=True, verified=True,
    ) == dm.MARKET_CAP_UNVERIFIED


def test_the_missing_price_and_the_missing_shares_are_two_different_reasons():
    assert dm.qualify_market_cap(
        "AAPL", has_price=False, has_shares=True, filer_form="10-K",
        is_primary_ticker=True, verified=True,
    ) == dm.MARKET_CAP_NO_PRICE
    assert dm.qualify_market_cap(
        "AAPL", has_price=True, has_shares=False, filer_form="10-K",
        is_primary_ticker=True, verified=True,
    ) == dm.MARKET_CAP_NO_SHARES


def test_the_filer_form_is_read_on_the_most_recent_share_point():
    """Sur `end`, jamais sur l'ordre de la liste ni sur `fy`."""
    fundamentals = {
        "concepts": {
            "shares_outstanding_end": {
                "series": [
                    {"year": 2020, "end": "2020-12-31", "form": "10-K"},
                    {"year": 2025, "end": "2025-12-31", "form": "20-F"},
                ]
            }
        }
    }
    assert dm.latest_share_form(fundamentals) == "20-F"
    assert dm.latest_share_form({"concepts": {}}) is None
    assert dm.latest_share_form(None) is None


def test_the_filer_form_falls_back_on_the_diluted_average_concept():
    """RIO ne tague AUCUN `shares_outstanding_end` : sans ce repli, sa forme
    serait inconnue et sa capitalisation refusée pour la mauvaise raison."""
    fundamentals = xbrl_facts.extract_fundamentals(load("RIO"))
    assert not (fundamentals["concepts"].get("shares_outstanding_end") or {}).get("series")
    assert dm.latest_share_form(fundamentals) == "20-F"


# ---------------------------------------------------------------------------
# Le piège des splits, quatrième instance : dans les DIVIDENDES
# ---------------------------------------------------------------------------


def test_each_coupon_is_brought_into_todays_share_basis():
    """GMEX sortait à 13 340 % de rendement. Mesuré, pas imaginé.

    50,40 $ de coupons sur douze mois pour un cours de 0,38 $, après un
    regroupement de 1 pour 8 064 dans la fenêtre. Les coupons versés avant
    valent, par action d'aujourd'hui, 8 064 fois moins.
    """
    dividends = [("2026-01-15", 40.0), ("2026-07-15", 0.5)]
    splits = [("2026-03-01", Decimal("0.0001240079365079365"))]
    total = dm.dividends_in_current_basis(dividends, splits)
    assert total == Decimal("40.0") * Decimal("0.0001240079365079365") + Decimal("0.5")
    # Sans le recalage, la somme brute serait 80 fois plus grande.
    assert total < Decimal("40.5") / 80


def test_a_coupon_after_the_split_is_not_touched():
    dividends = [("2026-07-15", 1.0)]
    splits = [("2026-03-01", Decimal("0.1"))]
    assert dm.dividends_in_current_basis(dividends, splits) == Decimal("1.0")


def test_without_a_split_the_sum_is_the_plain_sum():
    dividends = [("2026-01-15", 0.25), ("2026-04-15", 0.25), ("2026-07-15", 0.30)]
    assert dm.dividends_in_current_basis(dividends, None) == Decimal("0.80")


def test_no_coupon_returns_none_and_never_zero():
    assert dm.dividends_in_current_basis([], None) is None
    assert dm.dividends_in_current_basis(None, None) is None
    assert dm.dividends_in_current_basis([("2026-01-01", 0)], None) is None
    assert dm.dividends_in_current_basis([("pas une date", 1)], None) is None


def test_a_real_liquidating_distribution_is_not_clipped():
    """ELME à 894 %, NLOP à 183 %, AIV à 226 % : des distributions RÉELLES.

    Douze des treize rendements au-dessus de 50 % mesurés le 2026-09-18 sont
    des distributions de liquidation de foncières, sans aucun split. Les
    écrêter serait l'heuristique d'invraisemblance que le dépôt proscrit —
    même arbitrage que le ROE de 649 % de HALO. `max_dividend_yield` est le
    levier de l'appelant.
    """
    total = dm.dividends_in_current_basis([("2026-02-01", 14.67)], None)
    assert dm.dividend_yield(float(total), 1.64) == pytest.approx(894.5, abs=0.5)


# ---------------------------------------------------------------------------
# D110 : aucune capitalisation sur un cours ou des actions périmés
# ---------------------------------------------------------------------------


def test_a_price_older_than_a_week_has_its_own_status():
    """`SWKHL` : cours du 2026-11-02 pour un passage du 2026-12-04 (32 jours).

    D110-0 (`docs/phase0/capitalisation-perimee.md`) : 14 lignes sur 3 039,
    dont 13 symboles que `company_tickers.json` ne porte plus.
    """
    today = date(2026, 12, 4)
    fresh_shares = date(2026, 10, 31)
    assert dm.stale_market_cap_reason(date(2026, 11, 27), fresh_shares, today) is None
    assert (
        dm.stale_market_cap_reason(date(2026, 11, 26), fresh_shares, today)
        == dm.MARKET_CAP_PRICE_STALE
    )
    assert dm.MARKET_CAP_PRICE_STALE == "price_stale"


def test_a_share_count_older_than_two_hundred_days_has_its_own_status():
    """`CTNT` : actions du 2026-03-19 (260 jours), capitalisation servie 1 700 $."""
    today = date(2026, 12, 4)
    fresh_price = date(2026, 12, 4)
    assert dm.stale_market_cap_reason(fresh_price, date(2026, 5, 18), today) is None
    assert (
        dm.stale_market_cap_reason(fresh_price, date(2026, 5, 17), today)
        == dm.MARKET_CAP_SHARES_STALE
    )
    assert dm.MARKET_CAP_SHARES_STALE == "share_count_stale"


def test_the_stale_price_is_named_first():
    """Les deux périmés : le cours d'abord, c'est lui qui dit « ne cote plus »."""
    assert (
        dm.stale_market_cap_reason(date(2026, 11, 2), date(2026, 3, 16), date(2026, 12, 4))
        == dm.MARKET_CAP_PRICE_STALE
    )


def test_the_market_stage_serves_no_market_cap_on_a_stale_price_or_share_count():
    from scripts import refresh_discovery_metrics as rdm

    scope = [("SWKHL", 1089907), ("CTNT", 1951667), ("PRU", 1137774)]
    cover = {
        1089907: {"val": 12_095_979, "end": "2026-03-16"},
        1951667: {"val": 36_177_712, "end": "2026-03-19"},
        1137774: {"val": 343_000_000, "end": "2026-09-30"},
    }
    prices = {
        "SWKHL": {"close": 25.21, "close_date": date(2026, 11, 2)},
        "CTNT": {"close": 1.41, "close_date": date(2026, 12, 4)},
        "PRU": {"close": 105.0, "close_date": date(2026, 12, 4)},
    }
    forms = {s: "10-K" for s, _ in scope}
    order = {"SWKHL": 0, "CTNT": 1, "PRU": 2}
    rows, counters = rdm.build_market_rows(
        scope, cover, prices, {}, forms, date(2026, 12, 4), None, order
    )
    by = {r["symbol"]: r for r in rows}
    assert by["SWKHL"]["market_cap_status"] == dm.MARKET_CAP_PRICE_STALE
    assert by["CTNT"]["market_cap_status"] == dm.MARKET_CAP_SHARES_STALE
    assert by["SWKHL"]["market_cap"] is None
    assert by["CTNT"]["market_cap"] is None
    # Cours et actions restent servis, datés : c'est le montant qui est refusé.
    assert by["SWKHL"]["price"] == 25.21
    assert by["CTNT"]["shares_as_of"] == date(2026, 3, 19)
    assert by["PRU"]["market_cap_status"] == dm.MARKET_CAP_COMPUTED
    assert counters["avec_capitalisation"] == 1
    assert counters["statut_price_stale"] == 1
    assert counters["statut_share_count_stale"] == 1
