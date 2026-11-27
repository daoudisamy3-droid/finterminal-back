"""D46-1 : un prix par action aberrant n'entre pas dans la valeur des achats groupés.

Règle de `docs/phase0/prix-aberrants.md` §5, poussée avant la lecture des jeux
qui l'ont jugée : référence = médiane des AUTRES lignes `P`, `S`, `F` du même
émetteur et du même titre du papier ; écarté si le prix dépasse 100 fois la
référence, ou si le montant de la ligne dépasse 100 Md$. Mesuré : 6 lignes
écartées sur `2025q4` et `2025q3`, 6 prix faux à la relecture ; sur `2026q1`,
`REEMF`, `MYNZ` et le CIK 1950803 écartés, les actions de préférence de `PRHI`
et `GPUS` gardées.
"""
import csv
import io
import zipfile
from decimal import Decimal

from app.services import discovery_metrics as dm
from scripts import refresh_discovery_metrics as rdm


def _line(accession, shares, price, code="P", when="05-JAN-2026", title="Common Stock"):
    return {
        "ACCESSION_NUMBER": accession,
        "SECURITY_TITLE": title,
        "TRANS_CODE": code,
        "TRANS_DATE": when,
        "TRANS_SHARES": shares,
        "TRANS_PRICEPERSHARE": price,
        "DIRECT_INDIRECT_OWNERSHIP": "D",
    }


def _run(lines, owners=None, **kwargs):
    accessions = {line["ACCESSION_NUMBER"] for line in lines}
    owners = owners or {a: {f"o{a}"} for a in accessions}
    submissions = {a: {"ISSUERCIK": "42", "ISSUERTRADINGSYMBOL": "XYZ"} for a in accessions}
    return dm.aggregate_insider_buys(submissions, owners, lines, **kwargs)[42]


def test_a_total_written_in_the_price_box_is_kept_out_of_the_value():
    """Le cas `REEMF` : deux lignes aberrantes ne se servent plus de référence."""
    bucket = _run([
        _line("a", "100149060", "24035774.4", when="05-JAN-2026"),
        _line("b", "100149060", "24035774.4", when="06-JAN-2026"),
    ])

    assert bucket["value"] == Decimal(0)
    assert bucket["transactions"] == 2  # l'achat reste un achat
    assert len(bucket["buyers"]) == 2  # et l'acheteur un acheteur
    assert bucket["aberrant_prices_excluded"] == 2


def test_a_price_far_above_the_same_paper_is_kept_out():
    """Le CIK 1950803 : 100 000 $ par action, le dépôt refait dit 26,03 $."""
    bucket = _run([
        _line("a", "3841", "100000"),
        _line("b", "3841", "26.03"),
    ])

    assert bucket["value"] == Decimal("3841") * Decimal("26.03")
    assert bucket["transactions"] == 2
    assert bucket["aberrant_prices_excluded"] == 1


def test_a_preferred_share_is_not_judged_against_the_common():
    """`PRHI` : 5 000 $ par action de préférence est un prix vrai.

    Depuis D47-2, l'action de préférence sort tout entière des achats
    (`test_insiders_papier_autre.py`) ; la règle D46-1 se juge donc ici sans
    elle, sur le même cas, parce que la référence par papier reste sa garde.
    """
    bucket = _run([
        _line("a", "1600", "5000", title="Series C Preferred Stock"),
        _line("b", "1000", "1.00"),
        _line("c", "2000", "1.00", code="S"),
    ], exclude_other_paper=False)

    assert bucket["value"] == Decimal(1600 * 5000 + 1000)
    assert bucket["aberrant_prices_excluded"] == 0


def test_the_title_is_compared_without_case_or_extra_spaces():
    bucket = _run([
        _line("a", "10", "5000", title="Common  stock"),
        _line("b", "10", "1.00", code="S", title="COMMON STOCK"),
    ])

    assert bucket["aberrant_prices_excluded"] == 1
    assert bucket["value"] == Decimal(0)


def test_sales_and_tax_withholdings_are_references_awards_are_not():
    """Une attribution (`A`) porte un prix d'exercice ou zéro : jamais une référence."""
    sold = _run([
        _line("a", "10", "500"),
        _line("b", "10", "2", code="F"),
    ])
    awarded = _run([
        _line("a", "10", "500"),
        _line("b", "10", "2", code="A"),
    ])

    assert sold["aberrant_prices_excluded"] == 1
    assert awarded["aberrant_prices_excluded"] == 0
    assert awarded["value"] == Decimal(5000)


def test_a_price_within_a_hundredfold_of_the_reference_is_kept():
    """Le facteur 100 de D46-0, non retouché : 99 fois la référence reste un prix."""
    bucket = _run([
        _line("a", "10", "99"),
        _line("b", "10", "1", code="S"),
    ])

    assert bucket["aberrant_prices_excluded"] == 0
    assert bucket["value"] == Decimal(990)


def test_the_ceiling_applies_without_a_reference():
    """`HYEX`, `KYN` : seule ligne de leur papier, plus de 100 Md$."""
    alone = _run([_line("a", "13075920", "23536656")])
    just_below = _run([_line("a", "1000000", "100000")])  # 100 Md$ tout juste

    assert alone["aberrant_prices_excluded"] == 1
    assert alone["value"] == Decimal(0)
    assert just_below["aberrant_prices_excluded"] == 0


def test_a_missing_price_is_not_aberrant():
    bucket = _run([_line("a", "10", ""), _line("b", "10", "1", code="S")])

    assert bucket["aberrant_prices_excluded"] == 0
    assert bucket["transactions"] == 1


def _tsv(rows):
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=list(rows[0]), delimiter="\t")
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue()


def test_read_form345_reads_sales_as_references():
    """Bout en bout : le jeu trimestriel passe aussi les ventes à la règle."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zf:
        zf.writestr("SUBMISSION.tsv", _tsv([
            {"ACCESSION_NUMBER": a, "ISSUERCIK": "42", "ISSUERTRADINGSYMBOL": "XYZ",
             "FILING_DATE": "07-JAN-2026"}
            for a in ("a", "b")
        ]))
        zf.writestr("REPORTINGOWNER.tsv", _tsv([
            {"ACCESSION_NUMBER": "a", "RPTOWNERCIK": "1", "RPTOWNERNAME": "Doe John"},
            {"ACCESSION_NUMBER": "b", "RPTOWNERCIK": "2", "RPTOWNERNAME": "Roe Jane"},
        ]))
        zf.writestr("NONDERIV_TRANS.tsv", _tsv([
            _line("a", "3600", "1377"),
            _line("b", "3300", "1.5", code="S"),
        ]))

    aggregates, _window = rdm.read_form345(buffer.getvalue())

    assert aggregates[42]["transactions"] == 1
    assert aggregates[42]["value"] == Decimal(0)
    assert aggregates[42]["aberrant_prices_excluded"] == 1


def test_merging_a_predecessor_adds_the_aberrant_counts():
    own = {"cik": 7, "symbol": "X", "buyers": {"1"}, "owner_groups": set(),
           "transactions": 1, "value": Decimal(1), "first_trade": None,
           "last_trade": None, "duplicates_excluded": 0, "aberrant_prices_excluded": 1}
    filer = {**own, "cik": 8, "buyers": {"2"}, "aberrant_prices_excluded": 2}

    merged = rdm.merge_predecessor_insiders({7: own, 8: filer}, [("X", 7)], {"X": 8})

    assert merged[7]["aberrant_prices_excluded"] == 3
