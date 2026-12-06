"""D47-2 : un achat d'un autre papier que l'action n'est ni un achat, ni un
acheteur, ni une valeur des achats groupés.

Règle de `docs/phase0/papier-ordinaire.md` §5 et §8, poussée avant la lecture
du jeu qui l'a jugée (`2024q4`, `800c989`) : (n) un libellé fait des seuls mots
du nom de l'émetteur reste l'action ; sinon (a) un mot d'une liste fermée
(préférence, obligation, bon), (b) un certificat de dépôt qui ne se dit ni
« American » ni d'actions ordinaires, (c) un certificat de dépôt dont une note
du dépôt dit « preferred ». Mesuré : `2024q4` 66 lignes écartées, toutes un
autre papier, aucun manqué ; `ISD` (« PGIM High Yield Bond Fund, Inc. ») gardée
en `2025q1` ; les ADS de `QFIN`, `SBSW`, `ZLAB`, `IPX`, `TOUR` gardés en `2026q1`.
"""
import csv
import io
import zipfile
from decimal import Decimal

import pytest

from app.services import discovery_metrics as dm
from scripts import refresh_discovery_metrics as rdm


def _line(accession, title, shares="100", price="10", code="P"):
    return {
        "ACCESSION_NUMBER": accession,
        "SECURITY_TITLE": title,
        "TRANS_CODE": code,
        "TRANS_DATE": "05-JAN-2026",
        "TRANS_SHARES": shares,
        "TRANS_PRICEPERSHARE": price,
        "DIRECT_INDIRECT_OWNERSHIP": "D",
    }


def _run(lines, issuer="Example Corp", footnotes=None, **kwargs):
    accessions = {line["ACCESSION_NUMBER"] for line in lines}
    owners = {a: {f"o{a}"} for a in accessions}
    submissions = {
        a: {"ISSUERCIK": "42", "ISSUERTRADINGSYMBOL": "XYZ", "ISSUERNAME": issuer}
        for a in accessions
    }
    return dm.aggregate_insider_buys(
        submissions, owners, lines, footnotes=footnotes, **kwargs
    )


@pytest.mark.parametrize(
    "title",
    [
        "Series C Preferred Stock",  # `PRHI`, 8,0 M$ en `2026q1`
        "4.43% Series AAA Notes",  # `KYN`, `2025q4`
        "Warrants to purchase Class A Common Stock",  # `JFB`, `2025q1`
        "Depositary Shares",  # `BWB`, `2025q2` : (b)
        "Series E Depositary Shares",  # `MBIN`, `2024q4` : (b)
    ],
)
def test_another_paper_is_neither_a_buy_a_buyer_nor_a_value(title):
    aggregates = _run([_line("a", title, "1600", "5000"), _line("b", "Common Stock")])

    bucket = aggregates[42]
    assert bucket["transactions"] == 1
    assert bucket["buyers"] == {"ob"}
    assert bucket["value"] == Decimal(1000)
    assert bucket["other_paper_excluded"] == 1


@pytest.mark.parametrize(
    "title",
    [
        "American Depositary Shares",  # `QFIN`, `SBSW`, `ZLAB`
        "American Depository Shares",  # `IPX`
        "Common Stock",
        "Class B",
        "Units",
        "",  # un libellé vide n'est pas une preuve
    ],
)
def test_the_share_is_kept(title):
    bucket = _run([_line("a", title)])[42]

    assert bucket["transactions"] == 1
    assert bucket["other_paper_excluded"] == 0


def test_a_depositary_share_whose_filing_names_a_preferred_is_another_paper():
    """Clause (c) : toute note du dépôt, pas seulement celle que la ligne appelle."""
    lines = [
        _line("a", "Depositary Shares representing Common Stock"),
        _line("b", "Common Stock"),
    ]
    notes = {("a", "F1"): "Each depositary share represents 1/40th of a share of Series C Preferred Stock."}

    bucket = _run(lines, footnotes=notes)[42]

    assert bucket["other_paper_excluded"] == 1
    assert bucket["transactions"] == 1


def test_a_title_made_of_the_issuer_name_is_the_share():
    """`ISD` : un fonds déclare ses parts sous son nom, « … Bond Fund »."""
    bucket = _run(
        [_line("a", "PGIM High Yield Bond Fund, Inc.", "9000", "13.70")],
        issuer="PGIM High Yield Bond Fund, Inc.",
    )[42]

    assert bucket["transactions"] == 1
    assert bucket["value"] == Decimal("123300.00")
    assert bucket["other_paper_excluded"] == 0


def test_one_word_beyond_the_issuer_name_is_judged_by_the_list():
    """« Series A Preferred Stock » chez Preferred Bank : `series`, `a`, `stock` en plus."""
    aggregates = _run(
        [_line("a", "Series A Preferred Stock"), _line("b", "Common Stock")],
        issuer="Preferred Bank",
    )

    assert aggregates[42]["other_paper_excluded"] == 1


def test_an_issuer_with_only_another_paper_has_no_buyers():
    """14 émetteurs en `2025q2` perdent tous leurs achats : ils sortent du jeu."""
    counts: dict[int, int] = {}

    aggregates = _run([_line("a", "Series D Preferred Stock")], other_paper_counts=counts)

    assert 42 not in aggregates
    assert counts == {42: 1}


def test_the_rule_can_be_switched_off_for_the_measurement():
    """La sonde de D47 rejoue le code d'avant pour comparer."""
    bucket = _run([_line("a", "Series D Preferred Stock")], exclude_other_paper=False)[42]

    assert bucket["transactions"] == 1
    assert bucket["other_paper_excluded"] == 0


def _tsv(rows):
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=list(rows[0]), delimiter="\t")
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue()


def test_read_form345_excludes_and_counts_another_paper():
    """Bout en bout : nom de l'émetteur et notes lus dans le jeu trimestriel."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zf:
        zf.writestr("SUBMISSION.tsv", _tsv([
            {"ACCESSION_NUMBER": "a", "ISSUERCIK": "42", "ISSUERTRADINGSYMBOL": "XYZ",
             "ISSUERNAME": "Example Corp", "FILING_DATE": "07-JAN-2026"},
            {"ACCESSION_NUMBER": "b", "ISSUERCIK": "42", "ISSUERTRADINGSYMBOL": "XYZ",
             "ISSUERNAME": "Example Corp", "FILING_DATE": "07-JAN-2026"},
            {"ACCESSION_NUMBER": "c", "ISSUERCIK": "43", "ISSUERTRADINGSYMBOL": "PFD",
             "ISSUERNAME": "Other Corp", "FILING_DATE": "07-JAN-2026"},
        ]))
        zf.writestr("REPORTINGOWNER.tsv", _tsv([
            {"ACCESSION_NUMBER": "a", "RPTOWNERCIK": "1", "RPTOWNERNAME": "Doe John"},
            {"ACCESSION_NUMBER": "b", "RPTOWNERCIK": "2", "RPTOWNERNAME": "Roe Jane"},
            {"ACCESSION_NUMBER": "c", "RPTOWNERCIK": "3", "RPTOWNERNAME": "Poe Jim"},
        ]))
        zf.writestr("NONDERIV_TRANS.tsv", _tsv([
            _line("a", "Depositary Shares"),
            _line("b", "Common Stock"),
            _line("c", "Series B Preferred Stock"),
        ]))
        zf.writestr("FOOTNOTES.tsv", _tsv([
            {"ACCESSION_NUMBER": "a", "FOOTNOTE_ID": "F1", "FOOTNOTE_TXT": "1/100th of a preferred share."},
        ]))
    counters: dict[str, int] = {}

    aggregates, _window = rdm.read_form345(buffer.getvalue(), counters=counters)

    assert aggregates[42]["transactions"] == 1
    assert aggregates[42]["other_paper_excluded"] == 1
    assert 43 not in aggregates
    # `plan_excluded` s'y ajoute depuis D117 : aucun plan dans ce jeu.
    assert counters == {"other_paper_excluded": 2, "plan_excluded": 0}

    before, _ = rdm.read_form345(buffer.getvalue(), exclude_other_paper=False)
    assert before[42]["transactions"] == 2
    assert before[43]["transactions"] == 1


def test_merging_a_predecessor_adds_the_other_paper_counts():
    own = {"cik": 7, "symbol": "X", "buyers": {"1"}, "owner_groups": set(),
           "transactions": 1, "value": Decimal(1), "first_trade": None,
           "last_trade": None, "duplicates_excluded": 0, "aberrant_prices_excluded": 0,
           "other_paper_excluded": 1}
    filer = {**own, "cik": 8, "buyers": {"2"}, "other_paper_excluded": 2}

    merged = rdm.merge_predecessor_insiders({7: own, 8: filer}, [("X", 7)], {"X": 8})

    assert merged[7]["other_paper_excluded"] == 3
