"""D109-0 — la vérité de la sonde (`docs/phase0/capitalisation-intitule.md` §4).

Trois défauts de lecture, vus à la première lecture et corrigés avant la
dernière : chacun rangeait une vraie action en « autre papier ».
"""

import io
import zipfile

from scripts import measure_capitalisation_intitule as m


def _month(tmp_path, sub_rows, txt_rows):
    path = tmp_path / "2026_11_notes.zip"
    sub = "adsh\tcik\tform\tfiled\taciks\n" + "".join(
        f"{a}\t{c}\t{f}\t{d}\t{x}\n" for a, c, f, d, x in sub_rows
    )
    txt = "adsh\ttag\tdimh\tcoreg\tvalue\n" + "".join(
        f"{a}\t{t}\t{h}\t\t{v}\n" for a, t, h, v in txt_rows
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zf:
        zf.writestr("sub.tsv", sub)
        zf.writestr("txt.tsv", txt)
    path.write_bytes(buffer.getvalue())
    return path


def test_a_symbol_named_on_its_share_and_its_notes_is_a_share(tmp_path):
    """`MSFT` est nommé sur son action ET sur ses obligations : action."""
    path = _month(
        tmp_path,
        [("a1", 789019, "10-Q", "20261028", "")],
        [
            ("a1", "TradingSymbol", "h1", "MSFT"),
            ("a1", "Security12bTitle", "h1", "Common stock, $0.00000625 par value"),
            ("a1", "TradingSymbol", "h2", "MSFT"),
            ("a1", "Security12bTitle", "h2", "2.625% Notes due 2033"),
        ],
    )
    _subs, named = m.read_month(path, {"MSFT": 789019})
    assert m.truth_of(named["MSFT"][2]) == "common"


def test_a_spaced_or_slashed_symbol_is_never_cut_into_words(tmp_path):
    """`EFC PR B` et `VNO/PM` ne nomment ni `B` ni `PM`."""
    assert m._tokens("EFC PR B") == []
    assert m._tokens("VNO/PM") == []
    assert m._tokens("CHSCL, CHSCM") == ["CHSCL", "CHSCM"]


def test_another_issuers_cover_page_does_not_speak_for_a_symbol(tmp_path):
    """Une filiale de crédit qui nomme `CAT` sur ses obligations ne dit rien
    de Caterpillar ; un co-déposant (`aciks`, les filiales d'Entergy) parle
    pour lui-même."""
    path = _month(
        tmp_path,
        [("a1", 1, "10-Q", "20261101", ""), ("a2", 65984, "10-Q", "20261101", "71508")],
        [
            ("a1", "TradingSymbol", "h1", "CAT"),
            ("a1", "Security12bTitle", "h1", "4.850% Notes Due 2029"),
            ("a2", "TradingSymbol", "h9", "ENO"),
            ("a2", "Security12bTitle", "h9", "Mortgage Bonds, 5.50% Series due April 2066"),
        ],
    )
    _subs, named = m.read_month(path, {"CAT": 18230, "ENO": 71508})
    assert "CAT" not in named
    assert m.truth_of(named["ENO"][2]) == "other"


def test_the_nasdaq_rule_reads_the_company_name_too():
    """Ce qui fait échouer N (C1, §5) : `Senior` et `Bond` dans un NOM."""
    assert m.classify("Brookdale Senior Living Inc. Common Stock") == "other"
    assert m.classify("Common Stock, $0.01 Par Value Per Share") == "common"
