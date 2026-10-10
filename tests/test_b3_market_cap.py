"""Capitalisation brésilienne — les gardes, et ce qu'elles refusent.

Aucun réseau, aucune base. Les fiches sont RÉELLES, figées par
`python -m scripts.extract_b3_fixtures` : chacune protège une décision nommée
dans le docstring de ce script.

Le fil conducteur : **B3 ne dit jamais « inconnu »**. Elle répond 200 à tout,
apparie par préfixe, et rend la fiche de ce qu'elle trouve. Presque tous les
tests de ce module vérifient donc qu'on REFUSE quelque chose que la source a
servi avec succès.
"""

from __future__ import annotations

import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from app.services import b3_listed, b3_market_cap as mc
from app.services import discovery_metrics as dm

FIXTURES = Path(__file__).parent / "fixtures" / "b3"


def _load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


SUPPLEMENTS = _load("supplements.json")["fiches"]
DETAILS = _load("details.json")["fiches"]
FALSE_GREENS = _load("false_greens.json")["fiches"]
ECB = _load("ecb_rates.json")


# ---------------------------------------------------------------------------
# La garde à DEUX TÉMOINS — le faux vert que le dépôt proscrit
# ---------------------------------------------------------------------------


def test_B3_answers_200_and_a_full_sheet_on_a_root_that_does_not_exist():
    """Le fait, avant la garde : la source ne signale RIEN.

    Si ce test tombe un jour parce que B3 s'est mise à répondre « inconnu »,
    c'est une bonne nouvelle — mais elle doit être constatée, pas supposée.
    """
    fiche = FALSE_GREENS["QQQQQQ"]
    assert fiche is not None
    assert fiche["tradingName"].strip() == "ETF QQQQ"
    assert fiche["totalNumberShares"] == "30.000"


@pytest.mark.parametrize("root", ["QQQQQQ", "ZZZZ", "XXXX"])
def test_a_fiche_with_code_cvm_zero_is_refused(root: str):
    """Premier témoin : `codeCVM == "0"` est la marque des fiches de repli."""
    assert FALSE_GREENS[root]["codeCVM"] == "0"
    assert b3_listed.accepts_supplement(FALSE_GREENS[root], root) is False


def test_a_fiche_whose_code_is_not_the_requested_root_is_refused():
    """Second témoin : `QQQQQQ` est rabattu par PRÉFIXE sur l'ETF `QQQQ`."""
    assert FALSE_GREENS["QQQQQQ"]["code"] == "QQQQ"
    assert b3_listed.accepts_supplement(FALSE_GREENS["QQQQQQ"], "QQQQQQ") is False
    # Le même objet, demandé sous SON vrai code, passerait le second témoin —
    # ce n'est donc pas le contenu de la fiche qui est refusé, c'est le fait
    # qu'elle ne réponde pas à la question posée.
    assert b3_listed.accepts_supplement(
        {"codeCVM": "9512", "code": "QQQQ"}, "QQQQ"
    ) is True


def test_a_real_fiche_passes_both_witnesses():
    assert b3_listed.accepts_supplement(SUPPLEMENTS["PETR"], "PETR") is True
    assert SUPPLEMENTS["PETR"]["codeCVM"] == "9512"


def test_an_absent_or_malformed_fiche_is_refused_without_raising():
    assert b3_listed.accepts_supplement(None, "PETR") is False
    assert b3_listed.accepts_supplement({}, "PETR") is False
    assert b3_listed.accepts_supplement({"codeCVM": "9512"}, "PETR") is False
    assert b3_listed.accepts_supplement({"code": "PETR"}, "PETR") is False


# ---------------------------------------------------------------------------
# Les deux témoins NE SUFFISENT PAS — et c'est mesuré
# ---------------------------------------------------------------------------


def test_the_two_witnesses_pass_on_EMBR_which_is_not_embraer():
    """La mesure qui a justifié un troisième contrôle.

    `EMBR` est une racine RÉELLE, et elle appartient à « EMBRAST INDÚSTRIA E
    COMÉRCIO », pas à Embraer — qui cote sous `EMBJ3`. La fiche porte un
    `codeCVM` valide et le `code` demandé : **les deux témoins passent**.
    """
    assert b3_listed.accepts_supplement(SUPPLEMENTS["EMBR"], "EMBR") is True
    assert SUPPLEMENTS["EMBR"]["tradingName"].strip() == "EMBRAST"
    assert SUPPLEMENTS["EMBR"]["codeCVM"] != "0"


def test_EMBR3_is_refused_because_the_matched_issuer_has_no_share_capital():
    """Ce qui ferme le cas : `stockCapital` à zéro et zéro action.

    `EMBR3.SA` est présent dans `universe` sous le nom « Embraer S.A. » — donc
    la question n'est pas théorique, elle est dans le périmètre du chantier.
    """
    assert SUPPLEMENTS["EMBR"]["totalNumberShares"] == "0"
    assert (
        mc.issuer_is_corroborated(
            fiche=SUPPLEMENTS["EMBR"],
            root="EMBR",
            detail=DETAILS["EMBR"],
            trading_code="EMBR3",
        )
        is False
    )


def test_a_contradicted_trading_code_is_refused():
    """`JBSS3` : B3 dit que l'émetteur ne cote plus que `JBSS32`, un BDR."""
    served = b3_listed.trading_codes_of_detail(DETAILS["JBSS"])
    assert served == {"JBSS32"}
    assert (
        mc.issuer_is_corroborated(
            fiche=SUPPLEMENTS["JBSS"],
            root="JBSS",
            detail=DETAILS["JBSS"],
            trading_code="JBSS3",
        )
        is False
    )


def test_silence_of_the_detail_is_not_a_contradiction():
    """COSERN : `GetDetail` ne déclare AUCUN code, et l'émetteur est réel.

    Refuser sur le silence confondrait « la source dit non » et « la source ne
    dit rien » — la doctrine `null ≠ 0` appliquée à un témoin.
    """
    assert b3_listed.trading_codes_of_detail(DETAILS["CSRN"]) == set()
    assert (
        mc.issuer_is_corroborated(
            fiche=SUPPLEMENTS["CSRN"],
            root="CSRN",
            detail=DETAILS["CSRN"],
            trading_code="CSRN3",
        )
        is True
    )


def test_a_cnpj_disagreement_between_the_two_authorities_is_refused():
    """Quatrième témoin : le CNPJ de B3 contre celui de l'index CVM.

    Mesuré le 2026-09-20 : **313 couples, 313 concordants, 0 désaccord.** Il
    n'arbitre donc rien aujourd'hui — et c'est exactement pour cela qu'il est
    gratuit à écrire.
    """
    assert (
        mc.issuer_is_corroborated(
            fiche=SUPPLEMENTS["PETR"], root="PETR", detail=DETAILS["PETR"],
            trading_code="PETR4", cvm_cnpj="33000167000101",
        )
        is True
    )
    assert (
        mc.issuer_is_corroborated(
            fiche=SUPPLEMENTS["PETR"], root="PETR", detail=DETAILS["PETR"],
            trading_code="PETR4", cvm_cnpj="60894730000105",  # celui d'Usiminas
        )
        is False
    )


def test_the_cnpj_is_compared_zero_padded_to_fourteen_digits():
    """B3 sert le CNPJ de Banco do Brasil comme `191`, la CVM comme 14 chiffres.

    Sans remplissage, `BBAS3` sortait de l'appariement du chantier CVM — le
    piège est déjà mesuré dans `docs/cvm-bresil.md` §6.1, et il se reproduirait
    ici à l'identique.
    """
    fiche = {"codeCVM": "1023", "code": "BBAS", "totalNumberShares": "5.730.834.040"}
    detail = {"cnpj": "191", "otherCodes": [{"code": "BBAS3"}]}
    assert (
        mc.issuer_is_corroborated(
            fiche=fiche, root="BBAS", detail=detail,
            trading_code="BBAS3", cvm_cnpj="00000000000191",
        )
        is True
    )


# ---------------------------------------------------------------------------
# Le nombre d'actions — par CATÉGORIE, jamais le total
# ---------------------------------------------------------------------------


def test_the_brazilian_number_format_is_read_with_the_brazilian_convention():
    """`7.442.231.382` est sept MILLIARDS, pas sept virgule quatre."""
    assert mc.parse_b3_amount("7.442.231.382") == Decimal("7442231382")
    assert mc.parse_b3_amount("205.431.960.490,52") == Decimal("205431960490.52")
    assert mc.parse_b3_amount("30.000") == Decimal("30000")


def test_zero_shares_is_not_a_denominator():
    """`numberPreferredShares` à `0` est un FAIT (WEGE n'a pas de PN), pas un trou.

    Mais il n'y a alors aucune ligne PN à capitaliser, donc aucun dénominateur.
    """
    assert SUPPLEMENTS["WEGE"]["numberPreferredShares"] == "0"
    assert mc.parse_b3_amount("0") is None
    assert mc.shares_for_class(SUPPLEMENTS["WEGE"], mc.SHARE_CLASS_PREFERRED) is None
    assert mc.shares_for_class(SUPPLEMENTS["WEGE"], mc.SHARE_CLASS_COMMON) == Decimal(
        "4197317998"
    )


def test_the_class_count_is_never_the_total():
    """PETR4 reçoit 5,45 Md d'actions PN, pas les 12,89 Md du total.

    Le total est ON + PN : l'appliquer à une ligne PN multiplierait sa
    capitalisation par 2,37.
    """
    common = mc.shares_for_class(SUPPLEMENTS["PETR"], mc.SHARE_CLASS_COMMON)
    preferred = mc.shares_for_class(SUPPLEMENTS["PETR"], mc.SHARE_CLASS_PREFERRED)
    total = mc.parse_b3_amount(SUPPLEMENTS["PETR"]["totalNumberShares"])
    assert preferred == Decimal("5446501379")
    assert common == Decimal("7442231382")
    assert common + preferred == total
    assert preferred != total


def test_the_preferred_count_is_shared_between_classes_so_both_lines_are_refused():
    """USIM5 et USIM6 pour UN seul `numberPreferredShares`.

    Mesuré le 2026-09-20 : **12 racines portent deux lignes PN vivantes**, soit
    24 lignes. Attribuer le total à chacune compterait le même capital deux
    fois ; le répartir demanderait une proportion que B3 ne publie pas.
    """
    shared = mc.preferred_classes_by_root(
        ["USIM3.SA", "USIM5.SA", "USIM6.SA", "PETR3.SA", "PETR4.SA"]
    )
    assert shared == {"USIM": ["USIM5.SA", "USIM6.SA"]}
    assert "PETR" not in shared

    status = mc.qualify_market_cap(
        klass=mc.SHARE_CLASS_PREFERRED,
        issuer_confirmed=True,
        preferred_class_is_shared=True,
        price_currency="BRL",
        has_price=True,
        has_shares=True,
        has_fx=True,
    )
    assert status == dm.MARKET_CAP_SHARED_PREFERRED


# ---------------------------------------------------------------------------
# Le code de négociation
# ---------------------------------------------------------------------------


def test_a_root_may_carry_a_digit():
    """`B3SA3` — la bourse elle-même. `[A-Z]{4}` la laissait tomber en silence."""
    assert mc.parse_trading_code("B3SA3.SA") == ("B3SA", "3")
    assert mc.share_class("3") == mc.SHARE_CLASS_COMMON


@pytest.mark.parametrize(
    "symbol, expected",
    [
        ("PETR3.SA", mc.SHARE_CLASS_COMMON),
        ("PETR4.SA", mc.SHARE_CLASS_PREFERRED),
        ("USIM5.SA", mc.SHARE_CLASS_PREFERRED),
        ("BRGE8.SA", mc.SHARE_CLASS_PREFERRED),
    ],
)
def test_the_share_class_is_the_numeric_suffix(symbol: str, expected: str):
    root, code = mc.parse_trading_code(symbol)  # type: ignore[misc]
    assert mc.share_class(code) == expected
    assert len(root) == 4


@pytest.mark.parametrize(
    "symbol",
    ["AAPL34.SA", "A1AP34.SA", "KNRI11.SA", "TRPL12.SA", "VALE.SA", "PETR39.SA"],
)
def test_bdr_units_rights_and_malformed_codes_are_out_of_scope(symbol: str):
    """Trois refus de NATURE, pas trois trous.

    Un BDR est le certificat d'un titre étranger, une unit est un panier dont
    B3 ne publie pas la composition, un droit n'est pas un capital.
    """
    parsed = mc.parse_trading_code(symbol)
    assert parsed is None or mc.share_class(parsed[1]) is None


# ---------------------------------------------------------------------------
# Le change — deux jambes, une date, et jamais un taux nu
# ---------------------------------------------------------------------------


def test_the_cross_rate_takes_both_legs_from_the_same_fixing_date():
    usd = ECB["usd_per_eur"]
    brl = ECB["brl_per_eur"]
    common = sorted(set(usd) & set(brl))
    assert common, "les deux séries doivent se recouvrir"
    last = date.fromisoformat(common[-1])

    resolved = mc.usd_per_brl(usd, brl, last)
    assert resolved is not None
    rate, when = resolved
    assert when == last
    assert rate == pytest.approx(usd[common[-1]] / brl[common[-1]], rel=1e-12)
    # Un réal vaut quelques dizaines de cents, jamais quelques dollars : c'est
    # le contrôle qui attraperait une inversion des deux jambes.
    assert 0.05 < rate < 0.60


def test_a_day_where_only_one_leg_publishes_is_not_used():
    """Un croisement entre deux jours fabriquerait un taux qui n'a jamais existé."""
    usd = {"2026-09-17": 1.1481, "2026-09-18": 1.1460}
    brl = {"2026-09-17": 5.8905}
    resolved = mc.usd_per_brl(usd, brl, date(2026, 9, 18))
    assert resolved is not None
    rate, when = resolved
    assert when == date(2026, 9, 17)
    assert rate == pytest.approx(1.1481 / 5.8905, rel=1e-12)


def test_the_rate_is_reported_back_in_time_but_never_forward():
    usd = {"2026-09-18": 1.1460}
    brl = {"2026-09-18": 5.8857}
    assert mc.usd_per_brl(usd, brl, date(2026, 9, 17)) is None
    assert mc.usd_per_brl(usd, brl, date(2026, 9, 30)) is not None


def test_no_rate_at_all_is_a_named_refusal_not_a_silent_one():
    assert mc.usd_per_brl(None, None, date(2026, 9, 18)) is None
    assert mc.usd_per_brl({}, {}, date(2026, 9, 18)) is None
    status = mc.qualify_market_cap(
        klass=mc.SHARE_CLASS_COMMON,
        issuer_confirmed=True,
        preferred_class_is_shared=False,
        price_currency="BRL",
        has_price=True,
        has_shares=True,
        has_fx=False,
    )
    assert status == dm.MARKET_CAP_FX_UNAVAILABLE


# ---------------------------------------------------------------------------
# Le produit, et la devise
# ---------------------------------------------------------------------------


def test_the_amount_is_written_in_dollars():
    """PETR4 au 2026-09-18 : 48,65 BRL × 5,446 Md d'actions PN × 0,194709.

    Le repère qui compte : le montant en dollars est **cinq fois plus petit**
    que le même produit laissé en réaux. Le front épingle le `$` sur le NOM du
    champ ; y écrire des réaux afficherait « $ 264 Md » pour 51,6 Md.
    """
    shares = mc.shares_for_class(SUPPLEMENTS["PETR"], mc.SHARE_CLASS_PREFERRED)
    cap = mc.market_cap_usd(48.65, shares, 0.19470921045924866)
    assert cap is not None
    assert cap == pytest.approx(51.59e9, rel=1e-3)
    en_reais = mc.market_cap_usd(48.65, shares, 1)
    assert en_reais / cap == pytest.approx(5.1359, rel=1e-3)


def test_the_two_lines_of_a_dual_class_issuer_do_not_share_one_capitalisation():
    """La mesure qui interdit de recopier le `marketCap` de yfinance.

    PETR4 264,16 Md BRL + PETR3 397,49 Md BRL = 661,64 Md ≈ le `marketCap` de
    662,68 Md, servi IDENTIQUE sur les DEUX lignes. Recopier ce champ
    attribuerait la société entière à chaque ligne.
    """
    on = mc.shares_for_class(SUPPLEMENTS["PETR"], mc.SHARE_CLASS_COMMON)
    pn = mc.shares_for_class(SUPPLEMENTS["PETR"], mc.SHARE_CLASS_PREFERRED)
    cap_on = mc.market_cap_usd(53.41, on, 1)
    cap_pn = mc.market_cap_usd(48.50, pn, 1)
    assert cap_pn == pytest.approx(264.16e9, rel=1e-3)
    assert cap_on == pytest.approx(397.49e9, rel=1e-3)
    assert (cap_on + cap_pn) == pytest.approx(662.68e9, rel=3e-3)
    # Et chaque ligne prise seule en est très loin : c'est tout le sujet.
    assert cap_pn / (cap_on + cap_pn) == pytest.approx(0.399, rel=1e-2)


def test_the_quoted_currency_is_read_and_not_assumed():
    """Une ligne servie dans une autre devise est REFUSÉE, jamais convertie.

    C'est la leçon de `RIO.L` : le suffixe `.L` porte du GBP, du GBp et de
    l'USD, donc la devise se lit dans la réponse et jamais dans le symbole.
    """
    common = dict(
        klass=mc.SHARE_CLASS_COMMON,
        issuer_confirmed=True,
        preferred_class_is_shared=False,
        has_price=True,
        has_shares=True,
        has_fx=True,
    )
    assert mc.qualify_market_cap(price_currency="BRL", **common) == dm.MARKET_CAP_COMPUTED
    assert (
        mc.qualify_market_cap(price_currency="USD", **common)
        == dm.MARKET_CAP_PRICE_CURRENCY
    )
    assert (
        mc.qualify_market_cap(price_currency=None, **common)
        == dm.MARKET_CAP_PRICE_CURRENCY
    )


def test_a_missing_term_never_becomes_zero():
    assert mc.market_cap_usd(None, Decimal(10), 0.19) is None
    assert mc.market_cap_usd(48.65, None, 0.19) is None
    assert mc.market_cap_usd(48.65, Decimal(10), None) is None
    assert mc.market_cap_usd(0, Decimal(10), 0.19) is None
    assert mc.market_cap_usd(-1, Decimal(10), 0.19) is None


# ---------------------------------------------------------------------------
# Le vocabulaire des refus
# ---------------------------------------------------------------------------


def test_every_refusal_has_a_distinct_and_speaking_name():
    """Une ligne sans capitalisation doit dire POURQUOI, et pas la même chose."""
    values = [
        dm.MARKET_CAP_ISSUER_UNVERIFIED,
        dm.MARKET_CAP_SHARED_PREFERRED,
        dm.MARKET_CAP_PRICE_CURRENCY,
        dm.MARKET_CAP_FX_UNAVAILABLE,
        dm.MARKET_CAP_NO_PRICE,
        dm.MARKET_CAP_NO_SHARES,
    ]
    assert len(set(values)) == len(values)
    assert all(v and v != dm.MARKET_CAP_COMPUTED for v in values)


def test_the_brazilian_vocabulary_does_not_overlap_the_american_one():
    """Un seul registre pour toute la colonne, mais des valeurs disjointes.

    `market_cap_status` est indexée et lue par un seul consommateur : deux
    vocabulaires qui se recouvriraient obligeraient chaque lecteur à savoir de
    quelle place vient la ligne avant de savoir ce que le mot veut dire.
    """
    american = {
        dm.MARKET_CAP_NOT_COMMON,
        dm.MARKET_CAP_ADR,
        dm.MARKET_CAP_SECONDARY,
        dm.MARKET_CAP_UNVERIFIED,
    }
    brazilian = {
        dm.MARKET_CAP_ISSUER_UNVERIFIED,
        dm.MARKET_CAP_SHARED_PREFERRED,
        dm.MARKET_CAP_PRICE_CURRENCY,
        dm.MARKET_CAP_FX_UNAVAILABLE,
    }
    assert american.isdisjoint(brazilian)


def test_an_unverified_issuer_is_refused_before_anything_else_is_looked_up():
    """Le refus le plus structurel d'abord : inutile de chercher un cours."""
    status = mc.qualify_market_cap(
        klass=mc.SHARE_CLASS_COMMON,
        issuer_confirmed=False,
        preferred_class_is_shared=False,
        price_currency="BRL",
        has_price=False,
        has_shares=False,
        has_fx=False,
    )
    assert status == dm.MARKET_CAP_ISSUER_UNVERIFIED


def test_the_shares_basis_is_served_and_says_that_the_count_is_undated():
    """B3 ne date PAS son décompte, et la base servie le dit dans son nom.

    `quotedPerSharSince` est la date de première cotation, le `lastDate` de
    `GetDetail` date la FICHE : aucun des deux ne date les actions.
    """
    assert mc.shares_basis(mc.SHARE_CLASS_COMMON).endswith("_undated")
    assert mc.shares_basis(mc.SHARE_CLASS_PREFERRED).endswith("_undated")
    assert mc.shares_basis("unit") is None
    assert "quotedPerSharSince" in SUPPLEMENTS["PETR"]


# ---------------------------------------------------------------------------
# La cadence fait partie de la livraison
# ---------------------------------------------------------------------------


def test_the_bvmf_dataset_has_its_own_job_threshold_and_health_reader():
    """Les trois obligations de `docs/doctrine-donnee-reconstruite.md`.

    Le test paramétré de `test_scheduled_refresh.py` vérifie déjà l'invariant
    `min_interval_days < cadence < max_age_days` sur tout job planifié ; celui-ci
    fixe ce qui lui est propre.
    """
    from app import config
    from app.routes.health import _FRESHNESS_SOURCES
    from app.services.scheduled_refresh import JOBS

    job = JOBS["b3_market_cap"]
    assert job.dataset == "discovery_metrics_market_bvmf"
    assert job.scheduled and job.where == "railway"
    assert job.cron == "30 21 * * 1-5"
    assert job.dataset in config.FRESHNESS_MAX_AGE_DAYS
    assert job.dataset in _FRESHNESS_SOURCES
    # Un jeu, un verrou : deux jobs qui partageraient une clé s'excluraient.
    assert job.lock_key != JOBS["discovery_market"].lock_key
    assert job.lock_key != JOBS["cvm_bresil"].lock_key


def test_the_cron_fires_after_the_B3_close_and_on_the_SAME_brazilian_day():
    """B3 clôture à 20:00 UTC (17:00 à São Paulo, sans heure d'été depuis 2019)
    et son after-market à 20:55. 21:30 UTC est donc après la séance, et c'est
    encore le 20 à São Paulo — donc l'instantané date bien la séance du jour."""
    from app.services.scheduled_refresh import cron_fields

    minutes, hours, dom, month, dow = cron_fields("30 21 * * 1-5")
    assert minutes == frozenset({30})
    assert hours == frozenset({21})
    assert dow == frozenset({1, 2, 3, 4, 5})  # lundi à vendredi
    assert dom == frozenset(range(1, 32)) and month == frozenset(range(1, 13))


def test_the_two_slices_of_discovery_metrics_are_aged_SEPARATELY():
    """Deux jobs écrivent la même colonne sur deux places : un `max()` global
    rendrait la date la plus fraîche des deux, donc **chacune** daterait
    l'autre — dans le sens qu'on avait prévu comme dans celui qu'on n'avait
    pas prévu.

    **L'assertion de ce test disait `us not in _FRESHNESS_FILTERS`, et elle
    avait l'air juste pour une raison qu'il faut garder écrite : le docstring
    ne raisonnait QUE DANS UN SENS.** Il disait « une tranche brésilienne
    morte depuis trois semaines se lirait 0 jour derrière la tranche
    américaine du jour » — vrai, et c'est le scénario que
    `test_the_brazilian_age_ignores_the_american_lines_ON_A_REAL_ENGINE`
    éprouve. Le scénario INVERSE n'était testé nulle part, et c'est lui qui est
    arrivé en production : `b3_market_cap` (`30 21 * * 1-5`) écrit la date du
    jour sur ses 546 lignes `.SA`, puis 90 minutes plus tard `discovery_market`
    (`0 23 * * 1-5`) lit le `max()` NON FILTRÉ de la même colonne, y trouve la
    date du jour, et saute. Journal réel : `skipped | frais : 0 j < 1 j` à
    chaque jour ouvré, et les 6 989 émetteurs US ne se rafraîchissaient **plus
    jamais**. Mesures : `docs/phase0/discovery-metrics-symmetric-filter.md`.

    **Deux jeux qui partagent une colonne de date doivent TOUS DEUX porter un
    filtre.** Celui qui écrit le plus souvent date sinon celui qui écrit le
    moins souvent, et la garde d'âge devient inerte sans rien casser. C'est la
    règle qu'`universe` / `universe_b3_listed` appliquait déjà et que la paire
    `discovery_metrics` avait oubliée — sur sa propre table.
    """
    from sqlalchemy import not_

    from app.db.models import DiscoveryMetrics
    from app.routes.health import _FRESHNESS_FILTERS, _FRESHNESS_SOURCES
    from scripts.scheduled_refresh import _SNAPSHOT_COLUMNS, _SNAPSHOT_FILTERS

    us, br = "discovery_metrics_market", "discovery_metrics_market_bvmf"
    assert _FRESHNESS_SOURCES[us] is _FRESHNESS_SOURCES[br]  # même colonne
    # LES DEUX, et dans LES DEUX registres.
    assert us in _FRESHNESS_FILTERS and br in _FRESHNESS_FILTERS
    assert us in _SNAPSHOT_FILTERS and br in _SNAPSHOT_FILTERS

    # **Disjoints et complémentaires, et le contrôle ne réécrit AUCUN
    # littéral.** Le filtre américain est comparé à la NÉGATION du filtre
    # brésilien, par comparaison structurelle d'expressions SQLAlchemy : le
    # jour où le suffixe de cotation change, les deux bougent ensemble et ce
    # test reste vrai. Épingler `'%.SA'` ici en ferait une troisième copie du
    # discriminant, donc un troisième endroit à tenir en phase.
    for registre in (_FRESHNESS_FILTERS, _SNAPSHOT_FILTERS):
        assert registre[us].compare(not_(registre[br])), (
            "le filtre US doit être le complément EXACT du filtre BVMF, "
            "sinon une ligne tombe dans les deux tranches ou dans aucune"
        )
        assert registre[br].compare(not_(registre[us]))
        # Le discriminant porte bien sur la colonne `symbol`, et la partition
        # est donc totale : `symbol` est la clé PRIMAIRE de la table, donc NOT
        # NULL par contrainte — aucune ligne ne peut rendre `UNKNOWN` sur le
        # `LIKE` et s'échapper des deux tranches. Mesuré : 0 `symbol` NULL.
        # `is` ne marche pas ici : SQLAlchemy annote la colonne quand
        # l'expression est bâtie depuis un attribut de modèle, donc `.left`
        # est un clone qui s'affiche à l'identique. Le nom et la table sont ce
        # qu'on veut vérifier de toute façon.
        gauche = registre[br].left
        assert gauche.name == "symbol"
        assert gauche.table is DiscoveryMetrics.__table__
    assert [c.name for c in DiscoveryMetrics.__table__.primary_key] == ["symbol"]
    assert DiscoveryMetrics.__table__.c.symbol.nullable is False

    # Les deux registres décrivent la même chose et rien ne garantit qu'ils
    # restent en phase — sauf ce test. **Il ne suffit pas** : les deux ont
    # vécu dix mois faux de la MÊME façon, donc en phase, et cette égalité
    # passait sans rien attraper. C'est la garde structurelle de
    # `test_source_resilience.py` qui mesure la COMPLÉTUDE.
    assert set(_FRESHNESS_FILTERS) == set(_SNAPSHOT_FILTERS)
    assert _SNAPSHOT_COLUMNS[br] is _FRESHNESS_SOURCES[br]
    assert _SNAPSHOT_COLUMNS[us] is _FRESHNESS_SOURCES[us]


def test_the_brazilian_age_ignores_the_american_lines_ON_A_REAL_ENGINE():
    """Sur un moteur réel : c'est la REQUÊTE qui est testée, pas le registre.

    Scénario : la tranche américaine est du jour, la tranche brésilienne a
    trois semaines. Sans filtre, `/health` annoncerait un jeu brésilien frais.

    **Ce test est la MOITIÉ d'une paire, et c'est la paire qui dit que le
    filtre marche.** Son miroir —
    `test_the_american_age_ignores_the_brazilian_lines_ON_A_REAL_ENGINE`,
    juste en dessous — joue le sens INVERSE, celui qui est réellement arrivé en
    production. Celui-ci a existé seul pendant tout le chantier B3, et c'est
    précisément pour ça que l'autre sens n'a pas été vu. Les deux restent.
    """
    import asyncio
    from datetime import date as _date

    from sqlalchemy import insert
    from sqlalchemy.ext.asyncio import create_async_engine

    import app.routes.health as health_module
    from app.db.models import Base, DiscoveryMetrics

    async def scenario() -> dict:
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            await conn.execute(
                insert(DiscoveryMetrics).values(
                    symbol="AAPL", market_snapshot_date=_date(2026, 9, 18)
                )
            )
            await conn.execute(
                insert(DiscoveryMetrics).values(
                    symbol="PETR4.SA", market_snapshot_date=_date(2026, 8, 28)
                )
            )
        original = health_module.engine
        health_module.engine = engine
        try:
            return await health_module._freshness()
        finally:
            health_module.engine = original
            await engine.dispose()

    payload = asyncio.run(scenario())
    assert payload["discovery_metrics_market"]["snapshot_date"] == "2026-09-18"
    assert payload["discovery_metrics_market_bvmf"]["snapshot_date"] == "2026-08-28"
    assert payload["discovery_metrics_market_bvmf"]["stale"] is True


def test_the_american_age_ignores_the_brazilian_lines_ON_A_REAL_ENGINE():
    """**Le sens que la production a pris, et qu'aucun test ne jouait.**

    Miroir exact du test ci-dessus : la tranche brésilienne est du jour, la
    tranche américaine a neuf jours. Sans filtre sur la tranche US, `/health`
    annonce `discovery_metrics_market` à 1 jour et `stale: false` pour un
    seuil de 4 — c'est-à-dire le jeu le plus périssable du dépôt annoncé frais
    alors que ses 6 989 émetteurs ne bougent plus.

    Les chiffres du scénario sont ceux mesurés en production le 2026-10-10
    (`docs/phase0/discovery-metrics-symmetric-filter.md`), rejoués ici sur un
    moteur réel : tranche US au 2026-10-01, tranche `.SA` au 2026-10-09.

    **L'horloge est DONNÉE, jamais lue.** `_freshness` compte en UTC, et
    23:30 UTC le 10 octobre est déjà le 11 à Paris : si quelqu'un réintroduit
    une lecture d'horloge locale, les deux âges se décalent d'un jour et ce
    test rougit tout de suite, au lieu d'attendre la fenêtre de minuit à 02h00
    qui a déjà caché ce défaut sept fois.
    """
    import asyncio
    from datetime import date as _date, datetime as _dt, timezone as _tz

    from sqlalchemy import insert
    from sqlalchemy.ext.asyncio import create_async_engine

    import app.routes.health as health_module
    from app.db.models import Base, DiscoveryMetrics

    maintenant = _dt(2026, 10, 10, 23, 30, tzinfo=_tz.utc)

    async def scenario() -> dict:
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            # 6 989 lignes US en production ; deux suffisent à poser la
            # question, et un `max()` ne compte pas les lignes.
            await conn.execute(
                insert(DiscoveryMetrics).values(
                    symbol="AAPL", market_snapshot_date=_date(2026, 10, 1)
                )
            )
            await conn.execute(
                insert(DiscoveryMetrics).values(
                    symbol="MSFT", market_snapshot_date=_date(2026, 10, 1)
                )
            )
            await conn.execute(
                insert(DiscoveryMetrics).values(
                    symbol="PETR4.SA", market_snapshot_date=_date(2026, 10, 9)
                )
            )
        original = health_module.engine
        health_module.engine = engine
        try:
            return await health_module._freshness(now=maintenant)
        finally:
            health_module.engine = original
            await engine.dispose()

    payload = asyncio.run(scenario())
    us = payload["discovery_metrics_market"]
    br = payload["discovery_metrics_market_bvmf"]

    # La tranche US est datée par SES lignes, et son âge est le vrai.
    assert us["snapshot_date"] == "2026-10-01"
    assert us["age_days"] == 9
    assert us["max_age_days"] == 4
    assert us["stale"] is True

    # Et la tranche brésilienne reste fraîche : le correctif ne déplace pas
    # l'autre moitié. Un filtre qui rendrait les DEUX vieilles serait une
    # régression silencieuse de la ligne BVMF.
    assert br["snapshot_date"] == "2026-10-09"
    assert br["age_days"] == 1
    assert br["stale"] is False


def test_the_B3_job_does_NOT_make_the_daily_discovery_market_job_INERT():
    """**La panne MUETTE qui a réellement eu lieu, et la moitié du correctif
    qui débloque le rafraîchissement.**

    `/health` ne fait que DIRE l'âge. C'est `read_snapshot_date` qui décide si
    le job travaille, et sans ce test la moitié « planificateur » du correctif
    n'est gardée par rien — or c'est elle qui remet les 6 989 émetteurs US en
    mouvement. Le mécanisme, lu dans `scheduler_runs` : `b3_market_cap`
    (`30 21 * * 1-5`) écrit la date du jour sur ses 546 lignes `.SA`, puis 90
    minutes plus tard `discovery_market` (`0 23 * * 1-5`) lit un `max()` non
    filtré, y trouve la date du jour, et rend `skip`.

    Les deux lectures sont faites côte à côte — sans filtre et avec — parce
    que c'est l'ÉCART qui est la mesure : un test qui ne lirait que la valeur
    filtrée passerait aussi sur une table où les deux tranches sont à la même
    date, donc sur un scénario qui ne pose pas la question.
    """
    import asyncio
    from datetime import date as _date

    from sqlalchemy import func, insert, select
    from sqlalchemy.ext.asyncio import create_async_engine

    import scripts.scheduled_refresh as sr
    from app.db.models import Base, DiscoveryMetrics
    from app.services.scheduled_refresh import JOBS, decide

    aujourdhui = _date(2026, 10, 10)

    async def lire() -> tuple[_date | None, _date | None]:
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
            await conn.execute(
                insert(DiscoveryMetrics).values(
                    symbol="AAPL", market_snapshot_date=_date(2026, 10, 1)
                )
            )
            await conn.execute(
                insert(DiscoveryMetrics).values(
                    symbol="PETR4.SA", market_snapshot_date=aujourdhui
                )
            )
        colonne = sr._SNAPSHOT_COLUMNS["discovery_metrics_market"]
        original = sr.engine
        sr.engine = engine
        try:
            async with engine.connect() as conn:
                # Ce que le planificateur lisait AVANT : le `max()` nu.
                sans = (await conn.execute(select(func.max(colonne)))).scalar_one()
            # Ce qu'il lit MAINTENANT : la vraie fonction, filtre compris.
            avec = await sr.read_snapshot_date("discovery_metrics_market")
        finally:
            sr.engine = original
            await engine.dispose()
        return sans, avec

    sans_filtre, avec_filtre = asyncio.run(lire())
    assert sans_filtre == aujourdhui  # la tranche .SA masquait la tranche US
    assert avec_filtre == _date(2026, 10, 1)

    job = JOBS["discovery_market"]
    # Sans filtre : `skip`, tous les jours ouvrés, pour toujours.
    avant = decide(job, snapshot_date=sans_filtre, today=aujourdhui)
    assert avant.action == "skip" and avant.age_days == 0
    assert avant.reason == "frais : 0 j < 1 j"  # la ligne exacte du journal
    # Avec filtre : `run`, dès le premier passage après déploiement.
    apres = decide(job, snapshot_date=avec_filtre, today=aujourdhui)
    assert apres.action == "run" and apres.should_run is True
    assert apres.age_days == 9

    # Et le job brésilien n'est pas déplacé : sa propre lecture reste celle de
    # ses propres lignes. Un correctif qui rendrait les deux jobs actifs tous
    # les jours sur toute la table coûterait 627 requêtes B3 par séance pour
    # rien.
    bvmf = decide(
        JOBS["b3_market_cap"], snapshot_date=aujourdhui, today=aujourdhui
    )
    assert bvmf.action == "skip"


def test_the_three_exchange_rate_columns_exist_on_the_model():
    """Un taux ne se sert jamais sans sa date. Les trois colonnes sont le seul
    endroit où ce chantier touche une table PEUPLÉE : le script d'ingestion
    refuse d'écrire tant qu'elles n'existent pas, et rend le DDL exact."""
    from app.db.models import DiscoveryMetrics
    from scripts.refresh_b3_market_cap import REQUIRED_COLUMNS

    columns = {c.name for c in DiscoveryMetrics.__table__.columns}
    assert set(REQUIRED_COLUMNS) <= columns
    assert "market_cap_fx_rate" in columns
    assert "market_cap_fx_rate_date" in columns
    assert "market_cap_fx_source" in columns


# ---------------------------------------------------------------------------
# La note servie BASCULE sur la donnée — et le test peut échouer
# ---------------------------------------------------------------------------


def _note_on_a_real_engine(rows: list[dict]) -> tuple[str, bool]:
    """Monte une base réelle, y insère `rows`, et rend la note que `/screener` servirait.

    SQLite en mémoire, comme les tests de fraîcheur : ce qui est vérifié est la
    REQUÊTE, pas le registre. Une sonde qui ne compile pas ne se verrait qu'en
    production, sur la réponse la plus lue du dépôt.
    """
    import asyncio

    from sqlalchemy import insert
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from app.db.models import Base, DiscoveryMetrics, Universe
    from app.routes import screener as route

    async def scenario() -> tuple[str, bool]:
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        maker = async_sessionmaker(engine, expire_on_commit=False)
        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
            async with maker() as session:
                for row in rows:
                    await session.execute(
                        insert(Universe).values(
                            symbol=row["symbol"],
                            mic=row["mic"],
                            delisted=False,
                            snapshot_date=date(2026, 9, 20),
                            snapshot_date_source="test",
                        )
                    )
                    await session.execute(
                        insert(DiscoveryMetrics).values(
                            symbol=row["symbol"], market_cap=row["market_cap"]
                        )
                    )
                await session.commit()
                probe = (await route.read_metrics_snapshot(session))[4]
            return route.financial_filters_coverage(["min_roe"], 0, probe)["note"], probe
        finally:
            await engine.dispose()

    return asyncio.run(scenario())


def test_the_served_note_is_DERIVED_from_the_data_and_flips_with_it():
    """Le défaut que la PR #64 vient de corriger côté front, refusé ici.

    Une note qui affirme en DUR « `min_market_cap` restera américaine » devient
    fausse le jour de l'ingestion B3, et rien dans le code ne le signale. Elle
    est donc calculée sur l'état réel : `discovery_metrics` porte-t-elle au
    moins une capitalisation hors des places américaines ?

    Les deux moitiés du test sont indispensables. Sans la seconde, un `return
    NOTE_EN_DUR` passerait la première.
    """
    us_only = [{"symbol": "AAPL", "mic": "XNAS", "market_cap": 3.4e12}]
    avec_bvmf = us_only + [
        {"symbol": "PETR4.SA", "mic": "BVMF", "market_cap": 51.6e9}
    ]

    note_us, probe_us = _note_on_a_real_engine(us_only)
    note_br, probe_br = _note_on_a_real_engine(avec_bvmf)

    # 1. Sans capitalisation hors US : la note NOMME la borne qui ne répondra pas.
    assert probe_us is False
    assert "AUCUNE capitalisation hors des" in note_us
    assert "min_market_cap" in note_us

    # 2. UNE SEULE ligne BVMF avec une capitalisation, et la phrase BASCULE.
    assert probe_br is True
    assert "RÉPONDENT désormais hors des États-Unis" in note_br
    assert "AUCUNE capitalisation hors des" not in note_br

    # 3. Et les deux notes sont bien DIFFÉRENTES : c'est ce qu'un `return` en
    #    dur ferait échouer, et c'est tout l'objet de ce test.
    assert note_us != note_br


def test_a_null_mic_is_not_a_proof_that_a_line_is_non_american():
    """Le booléen doit AFFIRMER, pas supposer.

    Une ligne sans MIC porte une place inconnue : la compter comme non
    américaine ferait basculer la note sur une ignorance.
    """
    import asyncio

    from sqlalchemy import insert
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from app.db.models import Base, DiscoveryMetrics, Universe
    from app.routes import screener as route

    async def scenario() -> bool:
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        maker = async_sessionmaker(engine, expire_on_commit=False)
        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
            async with maker() as session:
                await session.execute(
                    insert(Universe).values(
                        symbol="ZZZZ", mic=None, delisted=False,
                        snapshot_date=date(2026, 9, 20), snapshot_date_source="test",
                    )
                )
                await session.execute(
                    insert(DiscoveryMetrics).values(symbol="ZZZZ", market_cap=1.0)
                )
                await session.commit()
                return (await route.read_metrics_snapshot(session))[4]
        finally:
            await engine.dispose()

    assert asyncio.run(scenario()) is False


def test_a_non_us_line_WITHOUT_a_market_cap_does_not_flip_the_note():
    """Contrôle négatif : c'est la capitalisation qui compte, pas la place.

    Les 115 lignes brésiliennes refusées portent un `market_cap_status` et
    aucun montant. Elles ne doivent pas faire promettre une borne qu'elles ne
    peuvent pas satisfaire.
    """
    note, probe = _note_on_a_real_engine(
        [{"symbol": "USIM5.SA", "mic": "BVMF", "market_cap": None}]
    )
    assert probe is False
    assert "AUCUNE capitalisation hors des" in note


# ---------------------------------------------------------------------------
# Le décompte non daté : converti en refus MESURÉ là où un témoin existe
# ---------------------------------------------------------------------------


def test_the_witness_exists_only_where_B3_declares_ONE_share_category():
    """`marketCap` porte la SOCIÉTÉ. Il ne parle de notre ligne que si l'émetteur
    n'a qu'une catégorie — sinon un ratio de 0,4 sortirait sur une ligne juste."""
    assert mc.has_single_share_category(SUPPLEMENTS["WEGE"]) is True   # PN = 0
    assert mc.has_single_share_category(SUPPLEMENTS["CSRN"]) is True   # PN = 0
    assert mc.has_single_share_category(SUPPLEMENTS["PETR"]) is False  # ON et PN
    assert mc.has_single_share_category(SUPPLEMENTS["USIM"]) is False
    assert mc.has_single_share_category(None) is False


def test_the_band_comes_from_the_measurement_and_not_from_a_habit():
    """159 lignes sur 160 entre 0,918 et 1,108 ; une seule à 0,054 ; RIEN entre
    les deux. La bande est quatre fois et demie plus large que l'écart légitime
    maximal, et elle attrape le plus petit split qui existe — le facteur 2."""
    low, high = mc.CORROBORATION_BAND
    assert (low, high) == (0.5, 2.0)
    # Les extrêmes LÉGITIMES mesurés passent, avec une marge confortable.
    for observed in (0.9175, 1.1081, 1.0055):
        assert mc.share_count_is_disputed(observed) is False
    # Un split 2:1 non répercuté tombe pile sur la borne : il est refusé.
    assert mc.share_count_is_disputed(2.0) is True
    assert mc.share_count_is_disputed(0.5) is True
    # Et le seul cas réel du périmètre, `JFEN3` : un facteur 18,6.
    assert mc.share_count_is_disputed(0.0538) is True


def test_a_missing_witness_never_refuses_anything():
    """261 lignes sur 421 n'ont aucun témoin. `null ≠ 0` : on sert, et le
    document nomme ce qui n'a pas pu être corroboré."""
    assert mc.corroboration_ratio(48.65, Decimal("5446501379"), None) is None
    assert mc.corroboration_ratio(None, Decimal("10"), 1e9) is None
    assert mc.corroboration_ratio(48.65, None, 1e9) is None
    assert mc.corroboration_ratio(48.65, Decimal("10"), 0) is None
    assert mc.share_count_is_disputed(None) is False


def test_the_disputed_count_is_refused_BEFORE_the_rate_and_AFTER_the_shares():
    """On ne dispute un décompte qu'une fois qu'on l'a, et un décompte disputé
    ne mérite pas qu'on lui cherche un taux."""
    common = dict(
        klass=mc.SHARE_CLASS_COMMON,
        issuer_confirmed=True,
        preferred_class_is_shared=False,
        price_currency="BRL",
        has_price=True,
    )
    assert (
        mc.qualify_market_cap(has_shares=False, share_count_disputed=True, has_fx=True, **common)
        == dm.MARKET_CAP_NO_SHARES
    )
    assert (
        mc.qualify_market_cap(has_shares=True, share_count_disputed=True, has_fx=False, **common)
        == dm.MARKET_CAP_SHARE_COUNT_DISPUTED
    )
    assert (
        mc.qualify_market_cap(has_shares=True, share_count_disputed=False, has_fx=True, **common)
        == dm.MARKET_CAP_COMPUTED
    )


def test_the_ratio_is_taken_BEFORE_conversion_so_the_rate_cannot_cause_a_refusal():
    """Les deux membres sont en réaux. Si le change entrait dans le contrôle,
    une ligne serait refusée pour une raison qui n'est pas la sienne."""
    shares = Decimal("4197317998")
    ratio = mc.corroboration_ratio(51.28, shares, 217_260_061_399.98)
    assert ratio == pytest.approx(0.9907, rel=1e-3)
    assert mc.share_count_is_disputed(ratio) is False


# ---------------------------------------------------------------------------
# Le taux suit la SÉANCE DE CHAQUE LIGNE
# ---------------------------------------------------------------------------


def test_two_lines_closed_on_different_days_get_different_rates():
    """Mesuré : dans une même passe, 229 lignes closent au 2026-09-16 et 75 au
    2026-09-18. Un taux unique aurait daté les premières de deux jours de trop —
    0,19 % d'inexactitude connue, gratuite à supprimer."""
    usd, brl = ECB["usd_per_eur"], ECB["brl_per_eur"]
    vieille = mc.usd_per_brl(usd, brl, date(2026, 9, 16))
    fraiche = mc.usd_per_brl(usd, brl, date(2026, 9, 18))
    assert vieille is not None and fraiche is not None
    assert vieille[1] == date(2026, 9, 16)
    assert fraiche[1] == date(2026, 9, 18)
    assert vieille[0] != fraiche[0]
    # L'écart mesuré entre les deux fixings, sur lequel repose l'arbitrage.
    assert abs(fraiche[0] / vieille[0] - 1) == pytest.approx(0.0019, abs=5e-4)
