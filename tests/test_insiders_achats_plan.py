"""D117 : un achat fait par un plan (salariés, dividendes réinvestis) n'est pas un
achat décidé sur le marché, même déclaré en code `P`.

Règle de `docs/phase0/achats-plan.md` §5, poussée avant la lecture du jeu qui l'a
jugée (`2026q2` : 167 lignes, 25 notes, toutes un plan). `TSM` y passait pour le
premier titre du marché avec 29 acheteurs ; 3 ont décidé d'acheter.
"""
from __future__ import annotations

from decimal import Decimal

import pytest

from app.services import discovery_metrics as dm
from app.services.edgar_smart_money import (
    compute_smart_money_signal,
    form4_declarations,
    mark_purchases_beside_plan,
    names_purchase_plan,
    split_duplicate_transactions,
    split_plan_purchases,
)
from scripts import refresh_discovery_metrics as rdm

TSM_NOTE = (
    "Common Shares purchased by the administrator of the issuer's Employee Stock "
    'Purchase Plan ("ESPP") on behalf of the filer pursuant to terms predetermined '
    "by the issuer."
)


@pytest.mark.parametrize(
    "note",
    [
        TSM_NOTE,
        "ESPP Purchase",  # `COLB`
        "Reinvestment of cash dividends.",  # `JMSB`
        "Shares acquired from the Dividend Reinvestment Plan",  # `FNWD`
        "Represents shares of common stock acquired through the reinvestment of "
        "dividends received on restricted stock",  # `SPG`
        "Represents the automatic reinvestment of dividends accrued",  # `AZN`
    ],
)
def test_the_note_names_a_plan(note):
    assert names_purchase_plan(note)


@pytest.mark.parametrize(
    "note",
    [
        "",
        "The transactions were effected pursuant to a Rule 10b5-1 trading plan.",
        "Voluntary Cash for DRIP.",  # `OVBC` : un versement décidé
        "Purchases made with optional cash contribution pursuant to the RGC Resources, "
        "Inc. Dividend Reinvestment and Stock Purchase Plan.",
        "Purchase of shares through the Dividend Reinvestment and Stock Purchase Plan",
        "Includes 1,137 shares acquired through dividend reinvestment in 2026",  # `CCAP`
        "12/5/2025 Purchased 17.000 shares @ $43.88 12/10/2025 dividend reinvestment "
        "0.078 @ $44.344",  # `FDBC`
        "Shares issued under 2023 Non-Employee Director Compensation Plan",  # `QNBC`
        "Shares purchased through a directed share program in the initial public offering.",
    ],
)
def test_the_note_does_not_prove_a_plan(note):
    assert not names_purchase_plan(note)


def _line(accession, shares="50", **notes):
    return {
        "ACCESSION_NUMBER": accession,
        "SECURITY_TITLE": "Common Shares",
        "TRANS_CODE": "P",
        "TRANS_DATE": "07-AUG-2026",
        "TRANS_SHARES": shares,
        "TRANS_PRICEPERSHARE": "73.31",
        "DIRECT_INDIRECT_OWNERSHIP": "I",
        "NATURE_OF_OWNERSHIP": "By ESPP Trust",
        **notes,
    }


def _run(lines, notes, **kwargs):
    accessions = {line["ACCESSION_NUMBER"] for line in lines}
    return dm.aggregate_insider_buys(
        {a: {"ISSUERCIK": "42", "ISSUERTRADINGSYMBOL": "XYZ"} for a in accessions},
        {a: {f"o{a}"} for a in accessions},
        lines,
        footnotes=notes,
        **kwargs,
    )


def test_a_plan_purchase_is_neither_a_buy_a_buyer_nor_a_duplicate():
    """Deux dirigeants à 50 titres « By ESPP Trust » étaient aussi pris pour un doublon."""
    lines = [
        _line("a", TRANS_SHARES_FN="F1"),
        _line("b", TRANS_PRICEPERSHARE_FN="F2,F1"),
        _line("c", "10", NATURE_OF_OWNERSHIP=""),
    ]
    counts: dict[int, int] = {}

    bucket = _run(
        lines, {("a", "F1"): TSM_NOTE, ("b", "F1"): TSM_NOTE}, plan_counts=counts
    )[42]

    assert bucket["buyers"] == {"oc"}
    assert bucket["transactions"] == 1
    assert bucket["value"] == Decimal("733.10")
    assert bucket["duplicates_excluded"] == 0
    assert bucket["plan_excluded"] == 2
    assert counts == {42: 2}


@pytest.mark.parametrize(
    "column",
    ["SHRS_OWND_FOLWNG_TRANS_FN", "VALU_OWND_FOLWNG_TRANS_FN",
     "DIRECT_INDIRECT_OWNERSHIP_FN", "NATURE_OF_OWNERSHIP_FN"],
)
def test_a_note_on_the_holding_says_nothing_of_the_purchase(column):
    bucket = _run([_line("a", **{column: "F1"})], {("a", "F1"): TSM_NOTE})[42]

    assert bucket["transactions"] == 1
    assert bucket["plan_excluded"] == 0


def test_an_issuer_with_only_plan_purchases_has_no_buyers():
    counts: dict[int, int] = {}

    aggregates = _run(
        [_line("a", TRANS_SHARES_FN="F1")], {("a", "F1"): TSM_NOTE}, plan_counts=counts
    )

    assert aggregates == {}
    assert counts == {42: 1}


def test_merging_a_predecessor_adds_the_plan_counts():
    own = {"cik": 7, "symbol": "X", "buyers": {"1"}, "owner_groups": set(),
           "transactions": 1, "value": Decimal(1), "first_trade": None,
           "last_trade": None, "plan_excluded": 1}
    filer = {**own, "cik": 8, "buyers": {"2"}, "plan_excluded": 2}

    merged = rdm.merge_predecessor_insiders({7: own, 8: filer}, [("X", 7)], {"X": 8})

    assert merged[7]["plan_excluded"] == 3


def _filing(accession, insider, code="P", on="transactionAmounts", note=TSM_NOTE):
    """Une ligne de Form 4 dont la note est appelée sous le noeud `on`."""
    inner = {
        "transactionAmounts": "<transactionShares><value>50</value>%s</transactionShares>",
        "postTransactionAmounts": "<sharesOwnedFollowingTransaction>%s</sharesOwnedFollowingTransaction>",
        "ownershipNature": "<natureOfOwnership><value>By ESPP Trust</value>%s</natureOfOwnership>",
    }
    nodes = "".join(
        f"<{name}>{body % ('<footnoteId id=%sF1%s/>' % (chr(34), chr(34)) if name == on else '')}</{name}>"
        for name, body in inner.items()
    )
    xml = (
        "<ownershipDocument><reportingOwner><reportingOwnerId>"
        f"<rptOwnerCik>{accession}</rptOwnerCik><rptOwnerName>{insider}</rptOwnerName>"
        "</reportingOwnerId></reportingOwner><nonDerivativeTable><nonDerivativeTransaction>"
        f"<transactionCoding><transactionCode>{code}</transactionCode></transactionCoding>"
        f"{nodes}</nonDerivativeTransaction></nonDerivativeTable>"
        f'<footnotes><footnote id="F1">{note}</footnote></footnotes></ownershipDocument>'
    )
    row = {
        "date": "2026-08-07", "insider": insider, "shares": 50, "price": 73.31,
        "type": "purchase" if code == "P" else "sale", "value": 3665.5,
    }
    return form4_declarations([row], xml, accession)


def test_ticker_insiders_sets_plan_purchases_aside_and_counts_them():
    rows = _filing("1", "Un") + _filing("2", "Deux")

    kept, excluded = split_plan_purchases(rows)
    signal = compute_smart_money_signal(
        kept, filings_count=2, filings_failed=0, plan_purchases_excluded=excluded
    )

    assert kept == []
    assert signal["n_plan_purchase_excluded"] == 2
    assert (signal["verdict"], signal["verdict_reason"]) == ("NEUTRE", "no_market_trades")


@pytest.mark.parametrize("on", ["postTransactionAmounts", "ownershipNature"])
def test_ticker_insiders_ignores_a_note_on_the_holding(on):
    kept, excluded = split_plan_purchases(_filing("1", "Un", on=on))

    assert excluded == 0
    assert len(split_duplicate_transactions(kept)[0]) == 1


def test_a_sale_of_shares_bought_through_the_plan_stays_a_sale():
    _, excluded = split_plan_purchases(_filing("1", "Un", code="S"))

    assert excluded == 0


def test_a_line_whose_filing_was_not_read_stays_counted():
    row = {"type": "purchase", "insider": "Un", "shares": 50}

    assert split_plan_purchases([row]) == ([row], 0)


def _spg_filing(*lines):
    """Un Form 4 : `(code, jour, titre, note appelée sur la quantité)` par ligne (D164)."""
    body = "".join(
        f"<nonDerivativeTransaction><transactionCoding><transactionCode>{code}</transactionCode>"
        "</transactionCoding><transactionAmounts><transactionShares><value>2</value>"
        + (f'<footnoteId id="{note}"/>' if note else "")
        + "</transactionShares></transactionAmounts></nonDerivativeTransaction>"
        for code, _, _, note in lines
    )
    xml = (
        "<ownershipDocument><reportingOwner><reportingOwnerId><rptOwnerCik>1</rptOwnerCik>"
        "<rptOwnerName>Un</rptOwnerName></reportingOwnerId></reportingOwner>"
        f"<nonDerivativeTable>{body}</nonDerivativeTable><footnotes>"
        '<footnote id="F1">Shares acquired through the reinvestment of dividends</footnote>'
        '<footnote id="F2">Weighted average price.</footnote></footnotes></ownershipDocument>'
    )
    rows = [
        {"date": day, "insider": "Un", "security_title": title, "shares": 2, "price": 223.37,
         "type": "purchase" if code == "P" else "sale", "value": 446.74}
        for code, day, title, _ in lines
    ]
    return form4_declarations(rows, xml, "a")


SPG_PLAN = ("P", "2026-06-30", "Common Stock", "F1")


@pytest.mark.parametrize(
    "line, beside",
    [
        (("P", "2026-06-30", "Common Stock", None), True),
        (("P", "2026-06-30", "Common Stock", "F2"), False),  # sa note dit autre chose
        (("P", "2026-07-01", "Common Stock", None), False),
        (("P", "2026-06-30", "Preferred Stock", None), False),
        (("S", "2026-06-30", "Common Stock", None), False),
    ],
)
def test_a_silent_purchase_beside_a_plan_purchase_is_named_and_stays_counted(line, beside):
    """`docs/phase0/achats-plan-voisins.md` : aucune règle ne prouve qu'elle vient du plan."""
    marked = mark_purchases_beside_plan(_spg_filing(SPG_PLAN, line))
    kept, excluded = split_plan_purchases(marked)
    kept, _ = split_duplicate_transactions(kept)
    signal = compute_smart_money_signal(kept, filings_count=1, filings_failed=0)

    assert excluded == 1
    assert [t["beside_plan_purchase"] for t in kept] == [beside]
    assert signal["n_purchase_beside_plan"] == int(beside)
    assert signal["n_buyers"] == int(line[0] == "P")


def test_a_plan_purchase_of_another_filing_says_nothing():
    silent = _spg_filing(("P", "2026-06-30", "Common Stock", None))
    silent[0]["_form4"]["accession"] = "b"

    marked = mark_purchases_beside_plan(_spg_filing(SPG_PLAN) + silent)

    assert [t["beside_plan_purchase"] for t in marked] == [False, False]


def test_an_unread_filing_is_unknown_not_false():
    [row] = mark_purchases_beside_plan([{"type": "purchase", "insider": "Un", "shares": 50}])

    assert row["beside_plan_purchase"] is None
