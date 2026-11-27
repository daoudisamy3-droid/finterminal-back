"""D44 : les déclarants d'un dépôt conjoint sont un seul acheteur.

17 CFR 240.16a-3(j) ne permet le dépôt conjoint qu'aux détenteurs des MÊMES
titres (`docs/sources/ecfr-17-cfr-240-16a-3-2026-11-27.md`). Mesuré sur
`2026q1` (D43-0) : 241 dépôts d'achats conjoints, 56 émetteurs qui
n'atteignaient deux acheteurs que par un seul dépôt (`MLYS`, 5 pour 1).
"""
from decimal import Decimal

from app.services import discovery_metrics as dm
from scripts import refresh_discovery_metrics as rdm


def _buy(accession, shares="1000", price="10", when="05-JAN-2026"):
    return {
        "ACCESSION_NUMBER": accession,
        "TRANS_CODE": "P",
        "TRANS_DATE": when,
        "TRANS_SHARES": shares,
        "TRANS_PRICEPERSHARE": price,
        "DIRECT_INDIRECT_OWNERSHIP": "D",
    }


def _submissions(*accessions):
    return {a: {"ISSUERCIK": "42", "ISSUERTRADINGSYMBOL": "XYZ"} for a in accessions}


def test_five_declarants_of_one_joint_filing_are_one_buyer():
    """`MLYS` : un dépôt de Lightspeed, cinq déclarants."""
    result = dm.aggregate_insider_buys(
        _submissions("j"), {"j": {"1", "2", "3", "4", "5"}}, [_buy("j")]
    )

    bucket = result[42]
    assert dm.count_buyers(bucket) == 1
    assert bucket["transactions"] == 1
    assert bucket["value"] == Decimal(10000)
    assert dm.insider_rows(result, {42: "XYZ"}, (None, None), "2026q1", None)[0][
        "insider_buyers"
    ] == 1


def test_separate_single_filers_stay_separate_buyers():
    result = dm.aggregate_insider_buys(
        _submissions("a", "b"),
        {"a": {"1"}, "b": {"2"}},
        [_buy("a"), _buy("b", shares="500", when="06-JAN-2026")],
    )

    assert dm.count_buyers(result[42]) == 2


def test_a_joint_filing_links_its_declarants_across_filings():
    """Un gérant achète seul, puis signe avec son fonds : une détention commune
    déclarée, un acheteur. Un troisième, sans dépôt commun, reste à part."""
    result = dm.aggregate_insider_buys(
        _submissions("solo", "joint", "other"),
        {"solo": {"1"}, "joint": {"1", "9"}, "other": {"7"}},
        [
            _buy("solo"),
            _buy("joint", shares="2000", when="07-JAN-2026"),
            _buy("other", shares="300", when="08-JAN-2026"),
        ],
    )

    assert dm.count_buyers(result[42]) == 2


def test_two_joint_filings_sharing_nobody_are_two_buyers():
    result = dm.aggregate_insider_buys(
        _submissions("j1", "j2"),
        {"j1": {"1", "2"}, "j2": {"3", "4"}},
        [_buy("j1"), _buy("j2", shares="700", when="06-JAN-2026")],
    )

    assert dm.count_buyers(result[42]) == 2


def test_a_declarant_only_on_an_excluded_duplicate_links_nobody():
    """Le lien ne vient que des dépôts dont un achat est GARDÉ : le doublon
    écarté par D43 ne réunit pas ses déclarants."""
    result = dm.aggregate_insider_buys(
        _submissions("a1", "a2", "b"),
        {"a1": {"1"}, "a2": {"1", "8"}, "b": {"8"}},
        [_buy("a1"), _buy("a2"), _buy("b", shares="50", when="09-JAN-2026")],
    )

    bucket = result[42]
    assert bucket["duplicates_excluded"] == 1
    assert dm.count_buyers(bucket) == 2


def test_the_predecessor_merge_unites_the_groups():
    own = {"cik": 7, "symbol": "X", "buyers": {"1", "2"}, "owner_groups": {frozenset({"1", "2"})},
           "transactions": 1, "value": Decimal(1), "first_trade": None, "last_trade": None,
           "duplicates_excluded": 0}
    filer = {**own, "cik": 8, "buyers": {"2", "3"}, "owner_groups": {frozenset({"2", "3"})}}
    merged = rdm.merge_predecessor_insiders({7: own, 8: filer}, [("X", 7)], {"X": 8})

    assert dm.count_buyers(merged[7]) == 1
    assert dm.count_buyers(own) == 1 and own["owner_groups"] == {frozenset({"1", "2"})}


def test_a_bucket_without_groups_counts_its_declarants():
    """Un agrégat écrit avant D44 (sans `owner_groups`) garde son compte."""
    assert dm.count_buyers({"buyers": {"a", "b"}}) == 2
    assert dm.count_buyers({}) == 0
