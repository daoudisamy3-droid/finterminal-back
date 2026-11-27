"""D43-1 — la même transaction déclarée sous plusieurs noms.

Mesuré (`docs/phase0/ventes-doublees.md`) : sur `TTAN`, six ventes du fonds
ICONIQ sont aussi déclarées par son administrateur (détention indirecte) ; sur
`NAVN`, la vente de Lightspeed sort trois fois. Une transaction n'a eu lieu
qu'une fois : elle compte une fois, le doublon est écarté et compté. Une égalité
de chiffres seule n'est pas une preuve.
"""

from __future__ import annotations

from datetime import date

import pandas as pd

from app.services.edgar_smart_money import (
    compute_smart_money_signal,
    form4_declarations,
    split_duplicate_transactions,
)


def _xml(owners, lines, notes=None):
    """Un Form 4 réduit aux champs lus. `lines` : (code, D|I, nature, [notes])."""
    who = "".join(
        f"<reportingOwner><reportingOwnerId><rptOwnerCik>{cik}</rptOwnerCik>"
        f"<rptOwnerName>{name}</rptOwnerName></reportingOwnerId></reportingOwner>"
        for cik, name in owners
    )
    trades = "".join(
        "<nonDerivativeTransaction>"
        "<transactionDate><value>2026-06-22</value></transactionDate>"
        f"<transactionCoding><transactionCode>{code}</transactionCode></transactionCoding>"
        "<ownershipNature>"
        f"<directOrIndirectOwnership><value>{held}</value></directOrIndirectOwnership>"
        f"<natureOfOwnership><value>{nature}</value>"
        + "".join(f'<footnoteId id="{i}"/>' for i in ids)
        + "</natureOfOwnership></ownershipNature></nonDerivativeTransaction>"
        for code, held, nature, ids in lines
    )
    feet = "".join(f'<footnote id="{i}">{t}</footnote>' for i, t in (notes or {}).items())
    return (
        f"<ownershipDocument>{who}<nonDerivativeTable>{trades}</nonDerivativeTable>"
        f"<footnotes>{feet}</footnotes></ownershipDocument>"
    )


def _rows(accession, insider, xml, shares=(85,), price=61.0, ttype="sale"):
    rows = [
        {
            "date": "2026-06-22",
            "insider": insider,
            "type": ttype,
            "shares": n,
            "price": price,
            "value": None if price is None or n is None else n * price,
        }
        for n in shares
    ]
    return form4_declarations(rows, xml, accession)


FUND = [("1", "ICONIQ Strategic Partners V, L.P.")]
DIRECTOR = [("2", "Griffith William J.G.")]


def _fund(shares=(85,)):
    return _rows("a1", "Fonds", _xml(FUND, [("S", "D", "", [])] * len(shares)), shares)


def _director(nature="By ICONIQ Strategic Partners V, L.P.", shares=(85,)):
    xml = _xml(DIRECTOR, [("S", "I", nature, [])] * len(shares))
    return _rows("a2", "Administrateur", xml, shares)


def test_an_indirect_line_naming_the_other_filer_counts_once_under_the_holder():
    kept, excluded = split_duplicate_transactions(_director() + _fund())

    assert [t["insider"] for t in kept] == ["Fonds"]
    assert excluded == 1
    # Les champs de travail ne sont pas servis.
    assert set(kept[0]) == {"date", "insider", "type", "shares", "price", "value"}


def test_the_name_may_sit_in_a_footnote_and_company_forms_are_normalised():
    holder = _rows("a1", "Fonds", _xml([("1", "Nova Capital Limited")], [("S", "D", "", [])]))
    xml = _xml(DIRECTOR, [("S", "I", "See footnote", ["F1"])], {"F1": "Held by Nova Capital Ltd."})

    kept, excluded = split_duplicate_transactions(holder + _rows("a2", "Administrateur", xml))

    assert excluded == 1
    assert kept[0]["insider"] == "Fonds"


def test_a_shared_filer_makes_one_transaction():
    both = _rows("a3", "Groupe", _xml(FUND + DIRECTOR, [("S", "D", "", [])]))

    _, excluded = split_duplicate_transactions(_fund() + both)

    assert excluded == 1


def test_the_same_indirect_holder_makes_one_transaction():
    other = _xml([("3", "Autre")], [("S", "I", "By Opportunity Fund, L.P.", [])])

    _, excluded = split_duplicate_transactions(
        _director("By Opportunity Fund L.P.") + _rows("a4", "Autre", other)
    )

    assert excluded == 1


def test_a_bare_see_footnote_does_not_name_a_holder():
    other = _xml([("3", "Autre")], [("S", "I", "See footnote", [])])

    _, excluded = split_duplicate_transactions(
        _director("See footnote") + _rows("a4", "Autre", other)
    )

    assert excluded == 0


def test_both_indirect_keeps_the_filing_of_the_named_holder():
    # `TTAN` : le dépôt du fonds déclare lui aussi « By <fonds> », en indirect.
    held = _xml(FUND, [("S", "I", f"By {FUND[0][1]}", [])])

    kept, _ = split_duplicate_transactions(_director() + _rows("a1", "Fonds", held))

    assert [t["insider"] for t in kept] == ["Fonds"]


def test_two_direct_holders_keep_their_two_sales():
    other = _rows("a5", "Autre", _xml([("3", "Autre")], [("S", "D", "", [])]))

    kept, excluded = split_duplicate_transactions(_fund() + other)

    assert excluded == 0
    assert len(kept) == 2


def test_two_lines_of_one_filing_stay_two_and_pair_one_to_one():
    kept, excluded = split_duplicate_transactions(
        _fund((85, 85)) + _director(shares=(85, 85, 85))
    )

    assert excluded == 2
    assert [t["insider"] for t in kept] == ["Fonds", "Fonds", "Administrateur"]


def test_three_declarations_of_one_sale_count_once():
    second = _rows("a3", "Fonds bis", _xml(FUND, [("S", "D", "", [])]))

    kept, excluded = split_duplicate_transactions(_director() + _fund() + second)

    assert excluded == 2
    assert len(kept) == 1


def test_two_missing_prices_link_only_by_what_is_declared():
    """D45 remplace la décision de D43-1 (« un prix absent n'est pas une
    égalité ») : les chiffres ne font que désigner les candidates, la preuve
    reste la déclaration. Mesuré sur `2026q1` : 14 paires reliées en plus, toutes
    la même détention (`docs/phase0/achats-sans-prix.md`)."""
    a = _rows("a1", "Fonds", _xml(FUND, [("S", "D", "", [])]), price=None)
    b = _rows("a2", "Groupe", _xml(FUND, [("S", "D", "", [])]), price=None)
    other = _rows("a5", "Autre", _xml([("3", "Autre")], [("S", "D", "", [])]), price=None)
    priced = _rows("a6", "Fonds", _xml(FUND, [("S", "D", "", [])]))

    assert split_duplicate_transactions(a + b)[1] == 1
    # Sans rien de déclaré qui les relie, deux prix vides restent deux ventes.
    assert split_duplicate_transactions(a + other)[1] == 0
    # Un prix vide n'égale jamais un prix déclaré.
    assert split_duplicate_transactions(a + priced)[1] == 0


def test_an_unreadable_or_misaligned_filing_drops_nothing():
    unread = _rows("a2", "Administrateur", None)
    misaligned = _rows("a3", "Groupe", _xml(FUND, [("S", "D", "", [])] * 2))

    kept, excluded = split_duplicate_transactions(_fund() + unread + misaligned)

    assert excluded == 0
    assert len(kept) == 3
    assert all("_form4" not in t for t in kept)


def test_the_signal_carries_the_count():
    kept, excluded = split_duplicate_transactions(_director() + _fund())

    signal = compute_smart_money_signal(kept, 2, 0, duplicates_excluded=excluded)

    assert signal["n_duplicate_excluded"] == 1
    assert signal["n_sellers"] == 1
    assert signal["shares_disposed"] == 85
    assert compute_smart_money_signal([], 0, 0)["n_duplicate_excluded"] == 0


def test_the_fetch_serves_each_transaction_once(monkeypatch):
    """Bout en bout, depuis le bloc synchrone."""
    import sys
    import types

    from app.services import edgar as edgar_module

    class _Form4:
        aff10b5_one = False
        market_trades = pd.DataFrame(
            [{"AcquiredDisposed": "D", "Shares": 85, "Price": 61.0, "Date": "2026-06-22"}]
        )

        def __init__(self, insider):
            self.insider_name = insider

    class _Filing:
        filing_date = date.today()

        def __init__(self, accession, insider, xml):
            self.accession_no, self._insider, self._xml = accession, insider, xml

        def obj(self):
            return _Form4(self._insider)

        def xml(self):
            return self._xml

    class _Company:
        def __init__(self, symbol):
            pass

        def get_filings(self, **kwargs):
            return [
                _Filing("a2", "Administrateur", _xml(DIRECTOR, [("S", "I", FUND[0][1], [])])),
                _Filing("a1", "Fonds", _xml(FUND, [("S", "D", "", [])])),
            ]

    class _Limiter:
        def acquire_sync(self):
            pass

    monkeypatch.setitem(sys.modules, "edgar", types.SimpleNamespace(Company=_Company))

    out = edgar_module._fetch_smart_money_sync("TTAN", 180, 50, None, _Limiter())

    assert [t["insider"] for t in out["transactions"]] == ["Fonds"]
    assert "_form4" not in out["transactions"][0]
    assert out["signal"]["n_duplicate_excluded"] == 1
