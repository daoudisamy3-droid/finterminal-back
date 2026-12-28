"""Lot 3-2a — les activités exclues par MSCI et S&P, une table par vocabulaire."""

import json
import re
from pathlib import Path

import pytest

from app.services import shariah_activities as sa

ROOT = Path(__file__).resolve().parent.parent
PHASE0 = json.loads((ROOT / "docs/phase0/equipe-fonds-mesures.json").read_text(encoding="utf-8"))
VOC = PHASE0["industry"]["vocabulaires"]


# --- Les vocabulaires sont ceux que la Phase 0 a relevés -------------------

def test_financedatabase_labels_are_the_69_measured():
    assert sa.FINANCEDATABASE_LABELS == set(PHASE0["industry"]["universe_industries"])
    assert len(sa.FINANCEDATABASE_LABELS) == 69


def test_yahoo_labels_are_the_89_usable_plus_56_empty():
    yahoo = VOC["screener_global_yahoo"]
    assert sa.YAHOO_SCREENER_EMPTY_LABELS == set(yahoo["liste_vides"])
    assert sa.YAHOO_SCREENER_LABELS == set(yahoo["liste_utilisables"]) | set(yahoo["liste_vides"])
    assert len(sa.YAHOO_SCREENER_LABELS) == 145


def test_yahoo_empty_labels_match_the_screener_module():
    from app.services.yahoo_global_screener import INDUSTRIES_DECLARED_BUT_EMPTY
    assert sa.YAHOO_SCREENER_EMPTY_LABELS == INDUSTRIES_DECLARED_BUT_EMPTY


def test_yahoo_labels_match_what_yfinance_declares():
    from app.services.yahoo_global_screener import _declared
    assert sa.YAHOO_SCREENER_LABELS == set(_declared("industry"))


@pytest.mark.parametrize("vocabulary", sorted(sa.VOCABULARIES))
def test_every_table_key_is_a_label_of_its_vocabulary(vocabulary):
    labels, table = sa.VOCABULARIES[vocabulary]
    assert set(table) <= labels


@pytest.mark.parametrize("vocabulary", sorted(sa.VOCABULARIES))
def test_every_match_points_to_a_published_activity(vocabulary):
    _, table = sa.VOCABULARIES[vocabulary]
    for label, matches in table.items():
        assert matches, label
        seen = set()
        for methodology, key, scope, why in matches:
            assert key in sa.ACTIVITIES[methodology], (label, key)
            assert scope in ("whole", "part")
            assert why.strip()
            assert (methodology, key) not in seen, (label, key)
            seen.add((methodology, key))


# --- Les activités sont recopiées des PDF, pages comprises ------------------

def _flat(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("’", "'")).strip()


def _pdf_pages(name: str) -> dict[int, str]:
    pypdf = pytest.importorskip("pypdf")
    reader = pypdf.PdfReader(str(ROOT / "docs/sources" / name))
    return {i + 1: _flat(p.extract_text()) for i, p in enumerate(reader.pages)}


def _tail(text: str, n: int = 4) -> str:
    return " ".join(_flat(text).rstrip(".").split()[-n:])


# S&P énumère en liste numérotée (« Islamic Banks a. ») : ses deux textes à
# sous-points se recousent ici et ne se retrouvent pas d'un seul tenant.
_SP_LISTS = {"advertising", "financial_services"}


def test_activity_texts_end_as_in_the_pdf():
    msci = _pdf_pages("msci-islamic-index-series-methodology-2025-12.pdf")
    sp = _pdf_pages("sp-shariah-indices-methodology-2026-12.pdf")
    for key, a in sa.ACTIVITIES["msci"].items():
        assert _tail(a["text"]) in " ".join(msci[p] for p in a["pages"]), key
    for key, a in sa.ACTIVITIES["sp"].items():
        if key in _SP_LISTS:
            continue
        assert _tail(a["text"]) in " ".join(sp[p + 1] for p in a["pages"]), key


def test_msci_activity_texts_are_on_their_printed_pages():
    pages = _pdf_pages("msci-islamic-index-series-methodology-2025-12.pdf")
    for key, a in sa.ACTIVITIES["msci"].items():
        # MSCI imprime « Page n of 26 » : index pypdf = numéro imprimé.
        body = " ".join(pages[p] for p in a["pages"])
        head = _flat(a["text"]).split(":")[0]
        assert head in body, key
        assert set(a["pages"]) <= {4, 5}


def test_sp_activity_texts_are_on_their_printed_pages():
    pages = _pdf_pages("sp-shariah-indices-methodology-2026-12.pdf")
    # L'impression S&P porte « Methodology n » en pied : index = n + 1.
    for key, a in sa.ACTIVITIES["sp"].items():
        body = " ".join(pages[p + 1] for p in a["pages"])
        head = " ".join(_flat(a["text"]).split(":")[0].split()[:5])
        assert head in body, key
        assert set(a["pages"]) <= {6, 7}
    assert "Trading of gold and silver as cash on deferred basis" in pages[7]


def test_sp_lists_neither_defense_nor_hotels():
    pages = _pdf_pages("sp-shariah-indices-methodology-2026-12.pdf")
    screens = pages[7].split("Sector-Based Screens")[1] + pages[8].split("Revenue Share")[0]
    assert "efense" not in screens and "otel" not in screens
    assert not any("defense" in k or "hotel" in k for k in sa.ACTIVITIES["sp"])


# --- Ce que la réponse dit ---------------------------------------------------

def _keys(res, methodology):
    return [(a["activity"], a["scope"]) for a in res[methodology]["activities"]]


def test_banks_are_conventional_finance_for_both_with_islamic_exceptions():
    res = sa.activity_screen("financedatabase", "Banks")
    assert _keys(res, "msci") == [("conventional_financial_services", "whole")]
    assert _keys(res, "sp") == [("financial_services", "whole")]
    assert res["msci"]["activities"][0]["pages"] == [4, 5]
    assert "Islamic" in res["msci"]["activities"][0]["exceptions"][0]
    assert "Islamic Banks" in res["sp"]["activities"][0]["exceptions"][0]


def test_defense_is_msci_only_and_only_part_of_the_label():
    res = sa.activity_screen("financedatabase", "Aerospace & Defense")
    assert _keys(res, "msci") == [("defense_weapons", "part")]
    assert res["sp"]["activities"] == []


def test_a_gold_miner_is_not_deferred_gold_trading():
    res = sa.activity_screen("yahoo_screener", "Gold")
    assert res["msci"]["activities"] == [] and res["sp"]["activities"] == []


def test_lodging_is_msci_hotels_with_note_7():
    res = sa.activity_screen("yahoo_screener", "Lodging")
    assert _keys(res, "msci") == [("hotels", "whole")]
    assert "predominantly Islamic countries" in res["msci"]["activities"][0]["exceptions"][0]
    assert res["sp"]["activities"] == []


def test_common_label_tobacco_reads_the_same_in_both_vocabularies():
    a = sa.activity_screen("financedatabase", "Tobacco")
    b = sa.activity_screen("yahoo_screener", "Tobacco")
    assert _keys(a, "msci") == _keys(b, "msci") == [("tobacco", "whole")]
    assert _keys(a, "sp") == _keys(b, "sp") == [("tobacco", "whole")]


def test_label_without_activity_is_an_empty_list_not_a_verdict():
    res = sa.activity_screen("financedatabase", "Software")
    assert res["label_known"] is True and res["reason"] is None
    assert res["msci"]["activities"] == [] and res["sp"]["activities"] == []
    assert res["revenue_tolerance"]["served"] is False
    blob = json.dumps(res).lower()
    assert '"compliant"' not in blob and "halal" not in blob
    assert "status" not in {k.lower() for k in res}


def test_unknown_label_is_null_not_empty():
    # L'orthographe de la fiche (`/profile`) n'est pas celle du screener : 3-2b.
    res = sa.activity_screen("yahoo_screener", "Banks - Regional")
    assert res["label_known"] is False
    assert res["reason"] == "label_not_in_vocabulary"
    assert res["msci"]["activities"] is None and res["sp"]["activities"] is None
    assert res["label_empty_in_screener"] is None


def test_yahoo_empty_label_is_flagged():
    res = sa.activity_screen("yahoo_screener", "Banks Regional")
    assert res["label_empty_in_screener"] is True
    assert _keys(res, "sp") == [("financial_services", "whole")]
    assert sa.activity_screen("yahoo_screener", "Gambling")["label_empty_in_screener"] is False
    assert "label_empty_in_screener" not in sa.activity_screen("financedatabase", "Banks")


def test_unknown_vocabulary_raises():
    with pytest.raises(ValueError):
        sa.activity_screen("fmp", "Banks")
    with pytest.raises(ValueError):
        sa.labels_naming("financedatabase", "dowjones")


def test_labels_naming_for_the_us_screener_clause():
    whole_msci = sa.labels_naming("financedatabase", "msci", "whole")
    assert whole_msci == sorted([
        "Banks", "Capital Markets", "Consumer Finance", "Diversified Financial Services",
        "Insurance", "Mortgage Real Estate Investment Trusts (REITs)",
        "Thrifts & Mortgage Finance", "Tobacco",
    ])
    assert "Aerospace & Defense" in sa.labels_naming("financedatabase", "msci", "part")
    assert "Aerospace & Defense" not in sa.labels_naming("financedatabase", "sp")


def test_screen_is_small():
    for vocabulary, (labels, _t) in sa.VOCABULARIES.items():
        for label in labels:
            size = len(json.dumps(sa.activity_screen(vocabulary, label), separators=(",", ":")))
            assert size < 8_000, (vocabulary, label, size)


# --- Lot 3-2b : le vocabulaire des fiches ----------------------------------

FICHES = json.loads((ROOT / "docs/phase0/filtre-sectoriel-fiches.json").read_text(encoding="utf-8"))["fiches"]


def test_fmp_labels_are_exactly_the_ones_the_profiles_served():
    seen = {f["industry"] for f in FICHES if f["source"] == "fmp"}
    assert sa.FMP_PROFILE_LABELS == seen
    assert len(seen) == 19


def test_fmp_spelling_is_not_the_screener_spelling():
    # `Banks - Diversified` (fiche FMP) n'est ni `Banks Diversified` (screener) ni une
    # industrie FinanceDatabase : une normalisation de chaines mentirait.
    assert "Banks - Diversified" in sa.FMP_PROFILE_LABELS
    assert "Banks - Diversified" not in sa.YAHOO_SCREENER_LABELS
    assert "Banks Diversified" not in sa.FMP_PROFILE_LABELS


def test_fmp_gambling_is_part_not_whole_and_lodging_is_whole():
    g = sa.activity_screen("fmp_profile", "Gambling, Resorts & Casinos")
    assert {a["scope"] for a in g["msci"]["activities"]} == {"part"}
    assert [a["activity"] for a in g["sp"]["activities"]] == ["gambling"]
    lodging = sa.activity_screen("fmp_profile", "Travel Lodging")
    assert [(a["activity"], a["scope"]) for a in lodging["msci"]["activities"]] == [("hotels", "whole")]
    assert lodging["sp"]["activities"] == []


def test_fmp_unlisted_label_names_nothing_and_unknown_label_is_null():
    software = sa.activity_screen("fmp_profile", "Software - Application")
    assert software["label_known"] and software["msci"]["activities"] == []
    unknown = sa.activity_screen("fmp_profile", "Banks - Regional")
    assert unknown["label_known"] is False and unknown["msci"]["activities"] is None


def test_yahoo_key_maps_to_the_screener_label():
    aixa = next(f for f in FICHES if f["source"] == "yfinance")
    assert sa.yahoo_label_from_key(aixa["industryKey"]) == "Semiconductor Equipment Materials"
    assert sa.yahoo_label_from_key("banks-regional") == "Banks Regional"
    assert sa.yahoo_label_from_key("beverages-wineries-distilleries") == "Beverages - Wineries & Distilleries"
    assert sa.yahoo_label_from_key("furnishings-fixtures-appliances") == "Furnishings, Fixtures & Appliances"
    assert sa.yahoo_label_from_key(None) is None and sa.yahoo_label_from_key("nope") is None


def test_yahoo_keys_are_unique_over_the_145_labels():
    assert len(sa._YAHOO_LABEL_BY_KEY) == len(sa.YAHOO_SCREENER_LABELS) == 145
