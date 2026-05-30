"""Tests des mappings portfolio → indices / commodities."""

from app.config_portfolio import (
    PORTFOLIO_COMMODITY_MAPPING,
    PORTFOLIO_INDEX_MAPPING,
    commodity_display_name,
    get_commodities_for_ticker,
    get_index_for_ticker,
    index_display_name,
)


def test_index_mapping_real_positions():
    assert get_index_for_ticker("RIO") == "^FTSE"
    assert get_index_for_ticker("EOG") == "^GSPC"
    assert get_index_for_ticker("AIXA") == "^GDAXI"
    assert get_index_for_ticker("VOXR") == "^GSPC"


def test_index_mapping_unknown_returns_none():
    assert get_index_for_ticker("ZZZZ") is None
    assert get_index_for_ticker("") is None
    assert get_index_for_ticker(None) is None


def test_index_mapping_case_insensitive():
    assert get_index_for_ticker("aixa") == "^GDAXI"
    assert get_index_for_ticker("Aixa") == "^GDAXI"


def test_commodity_mapping_real_positions():
    assert get_commodities_for_ticker("RIO") == ["HG=F", "GC=F"]
    assert get_commodities_for_ticker("EOG") == ["CL=F", "BZ=F", "NG=F"]
    assert get_commodities_for_ticker("VOXR") == ["GC=F", "SI=F"]
    assert get_commodities_for_ticker("AIXA") == []
    assert get_commodities_for_ticker("NVDA") == []


def test_commodity_mapping_unknown_returns_empty():
    assert get_commodities_for_ticker("ZZZZ") == []


def test_display_names():
    assert index_display_name("^FTSE") == "FTSE 100"
    assert index_display_name("^GDAXI") == "DAX"
    assert index_display_name("UNKNOWN") == "UNKNOWN"  # fallback identité
    assert commodity_display_name("HG=F") == "Cuivre"
    assert commodity_display_name("GC=F") == "Or"
    assert commodity_display_name("UNKNOWN") == "UNKNOWN"


def test_mappings_keys_are_uppercase():
    for k in PORTFOLIO_INDEX_MAPPING:
        assert k == k.upper(), f"Clé mapping non-upper : {k}"
    for k in PORTFOLIO_COMMODITY_MAPPING:
        assert k == k.upper(), f"Clé mapping non-upper : {k}"
