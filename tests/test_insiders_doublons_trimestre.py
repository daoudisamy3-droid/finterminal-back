"""D43-2 : un achat déclaré par deux dépôts compte une fois dans les achats groupés.

Règle C3 de `docs/phase0/ventes-doublees.md`, la même que `ticker_insiders`
(D43-1), lue dans les colonnes du jeu trimestriel et dans `FOOTNOTES.tsv`.
Mesuré sur `2026q1` : 267 paires d'achats `memes_titres`, 14 émetteurs qui
n'atteignaient deux acheteurs que par elles.
"""
import csv
import io
import zipfile
from decimal import Decimal

from app.services import discovery_metrics as dm
from scripts import refresh_discovery_metrics as rdm


def _buy(accession, held, nature="", fn="", shares="1000", price="10", when="05-JAN-2026"):
    return {
        "ACCESSION_NUMBER": accession,
        "TRANS_CODE": "P",
        "TRANS_DATE": when,
        "TRANS_SHARES": shares,
        "TRANS_PRICEPERSHARE": price,
        "DIRECT_INDIRECT_OWNERSHIP": held,
        "NATURE_OF_OWNERSHIP": nature,
        "NATURE_OF_OWNERSHIP_FN": fn,
    }


def _submissions(*accessions):
    return {a: {"ISSUERCIK": "42", "ISSUERTRADINGSYMBOL": "XYZ"} for a in accessions}


def test_a_fund_and_the_director_who_declares_it_are_one_buyer():
    """Le cas `AHCO` : le fonds déclare en direct, l'administrateur « By » le fonds."""
    owners = {"f": {"900"}, "d": {"111"}}
    names = {"f": ["One Equity Partners Fund VII, L.P."], "d": ["Cashin Richard"]}
    result = dm.aggregate_insider_buys(
        _submissions("f", "d"),
        owners,
        [_buy("d", "I", "See footnote", fn="F1"), _buy("f", "D")],
        owner_names=names,
        footnotes={("d", "F1"): "Held by One Equity Partners Fund VII, L.P."},
    )

    bucket = result[42]
    assert bucket["buyers"] == {"900"}  # le porteur des titres, le fonds
    assert bucket["transactions"] == 1
    assert bucket["value"] == Decimal(10000)
    assert bucket["duplicates_excluded"] == 1


def test_a_limited_named_ltd_is_the_same_holder():
    """`NBRG`, `XSLLU` : « Ltd » contre « Limited » faisait manquer le porteur."""
    result = dm.aggregate_insider_buys(
        _submissions("f", "d"),
        {"f": {"900"}, "d": {"111"}},
        [_buy("d", "I", "By Acme Holdings Limited"), _buy("f", "D")],
        owner_names={"f": ["Acme Holdings Ltd"], "d": ["Doe John"]},
    )

    assert result[42]["buyers"] == {"900"}
    assert result[42]["duplicates_excluded"] == 1


def test_the_same_declarant_in_two_filings_is_one_purchase():
    """`GAM` : même déclarant, deux dépôts (un dépôt refait)."""
    result = dm.aggregate_insider_buys(
        _submissions("a1", "a2"),
        {"a1": {"111"}, "a2": {"111"}},
        [_buy("a1", "D"), _buy("a2", "D")],
    )

    assert result[42]["transactions"] == 1
    assert result[42]["value"] == Decimal(10000)
    assert result[42]["duplicates_excluded"] == 1


def test_two_direct_holders_with_equal_figures_are_two_buyers():
    """`HTGC` : quatre administrateurs payés en actions, mêmes chiffres chacun."""
    result = dm.aggregate_insider_buys(
        _submissions("a1", "a2"),
        {"a1": {"111"}, "a2": {"222"}},
        [_buy("a1", "D"), _buy("a2", "D")],
        owner_names={"a1": ["Doe John"], "a2": ["Roe Jane"]},
    )

    assert result[42]["buyers"] == {"111", "222"}
    assert result[42]["transactions"] == 2
    assert result[42]["duplicates_excluded"] == 0


def test_nothing_declared_linking_the_holders_keeps_both():
    """`GSM` : deux époux, rien de déclaré ne les relie. Une égalité de chiffres
    n'est pas une preuve ; « See footnote » n'est pas un porteur commun."""
    result = dm.aggregate_insider_buys(
        _submissions("a1", "a2"),
        {"a1": {"111"}, "a2": {"222"}},
        [_buy("a1", "I", "See footnote", fn="F1"), _buy("a2", "I", "See footnote", fn="F1")],
        owner_names={"a1": ["Doe John"], "a2": ["Doe Mary"]},
        footnotes={("a1", "F1"): "By spouse.", ("a2", "F1"): "By spouse."},
    )

    assert result[42]["buyers"] == {"111", "222"}
    assert result[42]["duplicates_excluded"] == 0


def test_a_tie_keeps_the_same_filing_whatever_the_row_order():
    """`TPVG` : deux dirigeants déclarent chacun « By TriplePoint Capital LLC »
    les mêmes achats. À égalité, l'ordre des lignes gardait tantôt l'un, tantôt
    l'autre : la même détention passait pour deux acheteurs."""
    rows = [
        _buy("a2", "I", "By TriplePoint Capital LLC", when="05-JAN-2026"),
        _buy("a1", "I", "By TriplePoint Capital LLC", when="05-JAN-2026"),
        _buy("b1", "I", "By TriplePoint Capital LLC", when="06-JAN-2026"),
        _buy("b2", "I", "By TriplePoint Capital LLC", when="06-JAN-2026"),
    ]
    owners = {"a1": {"111"}, "b1": {"111"}, "a2": {"222"}, "b2": {"222"}}
    result = dm.aggregate_insider_buys(
        _submissions("a1", "a2", "b1", "b2"),
        owners,
        rows,
        owner_names={a: ["Labe James" if o == {"111"} else "Srivastava Sajal"] for a, o in owners.items()},
    )

    assert result[42]["buyers"] == {"111"}
    assert result[42]["transactions"] == 2
    assert result[42]["duplicates_excluded"] == 2


def test_private_units_without_price_declared_twice_are_one_purchase():
    """D45, le cas `BWIV` : le sponsor déclare en direct les parts privées de la
    SPAC, sans prix ; son dirigeant les déclare « See footnote », la note nomme
    le sponsor. Mesuré sur `2026q1` : 8 émetteurs n'avaient deux acheteurs que
    par elles (`docs/phase0/achats-sans-prix.md`). Remplace la décision de D43-1
    (« un prix absent ne relie rien ») : la preuve reste la déclaration."""
    result = dm.aggregate_insider_buys(
        _submissions("s", "d"),
        {"s": {"900"}, "d": {"111"}},
        [_buy("d", "I", "See footnote", fn="F1", price=""), _buy("s", "D", price="")],
        owner_names={"s": ["Blue Water Acquisition IV LLC"], "d": ["Hernandez Joseph"]},
        footnotes={("d", "F1"): "Reflects the private units owned by Blue Water Acquisition IV LLC."},
    )

    assert result[42]["buyers"] == {"900"}
    assert result[42]["transactions"] == 1
    assert result[42]["value"] == Decimal(0)
    assert result[42]["duplicates_excluded"] == 1


def test_a_missing_price_never_equals_a_declared_one():
    result = dm.aggregate_insider_buys(
        _submissions("a1", "a2"),
        {"a1": {"111"}, "a2": {"111"}},
        [_buy("a1", "D", price=""), _buy("a2", "D", price="10")],
    )

    assert result[42]["transactions"] == 2
    assert result[42]["duplicates_excluded"] == 0


def test_two_lines_of_one_filing_stay_two_purchases():
    result = dm.aggregate_insider_buys(
        _submissions("a1"), {"a1": {"111"}}, [_buy("a1", "D"), _buy("a1", "D")]
    )

    assert result[42]["transactions"] == 2
    assert result[42]["duplicates_excluded"] == 0


def test_equal_figures_on_two_issuers_are_never_compared():
    submissions = {
        "a1": {"ISSUERCIK": "1", "ISSUERTRADINGSYMBOL": "A"},
        "a2": {"ISSUERCIK": "2", "ISSUERTRADINGSYMBOL": "B"},
    }
    result = dm.aggregate_insider_buys(
        submissions, {"a1": {"111"}, "a2": {"111"}}, [_buy("a1", "D"), _buy("a2", "D")]
    )

    assert result[1]["transactions"] == result[2]["transactions"] == 1


def test_a_predecessor_merge_adds_the_excluded_duplicates():
    own = {"cik": 7, "symbol": "X", "buyers": {"1"}, "transactions": 1,
           "value": Decimal(1), "first_trade": None, "last_trade": None,
           "duplicates_excluded": 2}
    filer = {**own, "cik": 8, "buyers": {"2"}, "duplicates_excluded": 3}
    merged = rdm.merge_predecessor_insiders({7: own, 8: filer}, [("X", 7)], {"X": 8})

    assert merged[7]["duplicates_excluded"] == 5


def _tsv(rows):
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=list(rows[0]), delimiter="\t")
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue()


def test_read_form345_reads_names_and_footnotes_and_excludes_the_duplicate():
    """Bout en bout sur un jeu en mémoire : noms des déclarants et notes lus."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zf:
        zf.writestr("SUBMISSION.tsv", _tsv([
            {"ACCESSION_NUMBER": a, "ISSUERCIK": "42", "ISSUERTRADINGSYMBOL": "XYZ",
             "FILING_DATE": "07-JAN-2026"}
            for a in ("f", "d")
        ]))
        zf.writestr("REPORTINGOWNER.tsv", _tsv([
            {"ACCESSION_NUMBER": "f", "RPTOWNERCIK": "900", "RPTOWNERNAME": "Lightspeed Opportunity Fund, L.P."},
            {"ACCESSION_NUMBER": "d", "RPTOWNERCIK": "111", "RPTOWNERNAME": "Janmohamed Arif"},
        ]))
        zf.writestr("NONDERIV_TRANS.tsv", _tsv([
            _buy("d", "I", "See footnote", fn="F2"),
            _buy("f", "D"),
            {**_buy("f", "D"), "TRANS_CODE": "S"},
        ]))
        zf.writestr("FOOTNOTES.tsv", _tsv([
            {"ACCESSION_NUMBER": "d", "FOOTNOTE_ID": "F2",
             "FOOTNOTE_TXT": "Shares held by Lightspeed Opportunity Fund, L.P."},
        ]))

    aggregates, _window = rdm.read_form345(buffer.getvalue())

    assert aggregates[42]["buyers"] == {"900"}
    assert aggregates[42]["transactions"] == 1
    assert aggregates[42]["duplicates_excluded"] == 1
