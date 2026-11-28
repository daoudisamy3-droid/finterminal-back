"""Tests OFFLINE des dépôts de propriété (13D/13G + Form 144).

Aucun réseau. Les fixtures reproduisent des dépôts RÉELS relevés pendant
l'étude de faisabilité :

- ALKT / JANA Partners — SCHEDULE 13D du 2026-06-29 (activisme, ère structurée)
- GME / RC Ventures — SC 13D/A du 2024-06-11, où GameStop co-dépose
- AAPL / Berkshire Hathaway — SC 13G/A du 2024-02-14, legacy renvoyant 0.0
- EOG / Charles Crisp — Form 144 du 2026-05-28, 1 887 actions à 136,17 $
"""

from __future__ import annotations

from datetime import date

import pytest

from app.services.ownership import (
    BLOCK_FORMS,
    BLOCK_FORMS_LEGACY,
    BLOCK_FORMS_STRUCTURED,
    ERA_LEGACY,
    ERA_STRUCTURED,
    INTENT_ACTIVE,
    INTENT_PASSIVE,
    MAX_BLOCKS,
    MAX_PLANNED_SALES,
    PARSE_BUDGET_SECONDS,
    build_block_row,
    build_planned_sale_row,
    build_payload,
    classify_form,
    coerce_date,
    coerce_disclosed,
    coerce_money,
    coerce_shares,
    pick_holder,
)


class _Person:
    """ReportingPerson edgartools minimal."""

    def __init__(self, **kw):
        for k, v in kw.items():
            setattr(self, k, v)


class _Info:
    def __init__(self, name, cik):
        self.name = name
        self.cik = cik


class _Filer:
    def __init__(self, name, cik):
        self.company_information = _Info(name, cik)


# Relevé réel : SCHEDULE 13G/A EOG du 2026-05-14
CAPITAL_WORLD = _Person(
    name="Capital World Investors",
    cik="",
    citizenship="DE",
    percent_of_class=9.7,
    aggregate_amount=52210897,
    sole_voting_power=51665843,
    shared_voting_power=0,
    sole_dispositive_power=52210897,
    shared_dispositive_power=0,
)

# Relevé réel : SC 13G/A AAPL du 2024-02-14 — legacy, tout à zéro
BERKSHIRE_LEGACY = _Person(
    name="BERKSHIRE HATHAWAY INC",
    cik="0001067983",
    citizenship=None,
    percent_of_class=0.0,
    aggregate_amount=0,
    sole_voting_power=0,
    shared_voting_power=0,
    sole_dispositive_power=0,
    shared_dispositive_power=0,
)


class _Form144:
    """Form 144 EOG / Charles Crisp du 2026-05-28."""

    person_selling = "CHARLES CRISP"
    relationships = ["Officer", "Director"]
    units_to_be_sold = 1887
    total_market_value = 256952.79
    avg_price_per_unit = 136.17000000000002
    security_class = "Common"
    broker_name = "Morgan Stanley Smith Barney LLC Executive Financial Services"
    exchange_name = "NYSE"
    is_10b5_1_plan = False
    holding_period_days = 1
    percent_of_holdings = 0.0003542806841383431
    approx_sale_date = "05/28/2026"


# ---------------------------------------------------------------------------
# Classification des formulaires
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "form, schedule, intent, amendment, era",
    [
        ("SCHEDULE 13D", "13D", INTENT_ACTIVE, False, ERA_STRUCTURED),
        ("SCHEDULE 13D/A", "13D", INTENT_ACTIVE, True, ERA_STRUCTURED),
        ("SCHEDULE 13G", "13G", INTENT_PASSIVE, False, ERA_STRUCTURED),
        ("SCHEDULE 13G/A", "13G", INTENT_PASSIVE, True, ERA_STRUCTURED),
        ("SC 13D", "13D", INTENT_ACTIVE, False, ERA_LEGACY),
        ("SC 13D/A", "13D", INTENT_ACTIVE, True, ERA_LEGACY),
        ("SC 13G", "13G", INTENT_PASSIVE, False, ERA_LEGACY),
        ("SC 13G/A", "13G", INTENT_PASSIVE, True, ERA_LEGACY),
    ],
)
def test_classify_form(form, schedule, intent, amendment, era):
    meta = classify_form(form)
    assert meta["schedule"] == schedule
    assert meta["intent"] == intent
    assert meta["is_amendment"] is amendment
    assert meta["era"] == era


def test_both_naming_eras_are_queried():
    """La SEC a renommé SC 13* en SCHEDULE 13* fin 2024.

    Interroger un seul jeu de noms ferait disparaître soit tout l'historique,
    soit tout ce qui suit novembre 2024.
    """
    assert set(BLOCK_FORMS) == set(BLOCK_FORMS_STRUCTURED) | set(BLOCK_FORMS_LEGACY)
    assert len(BLOCK_FORMS) == 8


def test_13d_is_active_and_13g_passive():
    """C'est la distinction porteuse de sens de tout le bloc."""
    assert classify_form("SCHEDULE 13D")["intent"] == INTENT_ACTIVE
    assert classify_form("SCHEDULE 13G")["intent"] == INTENT_PASSIVE


def test_unknown_form_degrades_without_raising():
    meta = classify_form("SC 14D9")
    assert meta["schedule"] is None
    assert meta["intent"] is None


def test_classify_form_tolerates_none():
    assert classify_form(None)["schedule"] is None


# ---------------------------------------------------------------------------
# Coercitions — le zéro menteur
# ---------------------------------------------------------------------------


def test_legacy_zero_becomes_null_not_zero():
    """Berkshire ne détient pas 0 % d'Apple.

    Sur les dépôts legacy edgartools renvoie 0.0 faute d'avoir su lire le
    document. Un détenteur qui dépose un 13G détient par construction plus de
    5 % : un 0 est un trou, jamais une mesure.
    """
    assert coerce_disclosed(0.0) is None
    assert coerce_disclosed(0) is None
    assert coerce_shares(0) is None


def test_disclosed_keeps_real_values():
    assert coerce_disclosed(9.7) == 9.7
    assert coerce_shares(52210897) == 52210897


def test_disclosed_handles_garbage():
    assert coerce_disclosed(None) is None
    assert coerce_disclosed("abc") is None
    assert coerce_disclosed(float("nan")) is None
    assert coerce_shares("abc") is None


def test_money_keeps_zero_but_uses_decimal():
    """Un montant nul est une valeur possible, contrairement aux % déclarés."""
    assert coerce_money(0) == 0.0
    assert coerce_money("256952.79") == pytest.approx(256952.79)
    assert coerce_money(None) is None
    assert coerce_money("abc") is None


def test_coerce_date_handles_us_format():
    """Le Form 144 expose approx_sale_date en MM/DD/YYYY."""
    assert coerce_date("05/28/2026") == "2026-05-28"
    assert coerce_date(date(2026, 5, 28)) == "2026-05-28"
    assert coerce_date("2026-05-28") == "2026-05-28"
    assert coerce_date(None) is None


# ---------------------------------------------------------------------------
# Choix du détenteur — exclusion de l'émetteur co-déposant
# ---------------------------------------------------------------------------


def test_issuer_is_excluded_from_holders():
    """GME : sans exclusion, le 13D remonterait GameStop au lieu de RC Ventures."""
    filers = [_Filer("GameStop Corp.", "0001326380"), _Filer("RC Ventures LLC", "0001822844")]
    name, cik = pick_holder(filers, "1326380")
    assert name == "RC Ventures LLC"
    assert cik == "0001822844"


def test_issuer_alone_yields_no_holder():
    """~30 % des 13D/A n'ont que l'émetteur en filer : détenteur null assumé."""
    name, cik = pick_holder([_Filer("GameStop Corp.", "0001326380")], "1326380")
    assert name is None
    assert cik is None


def test_holder_matching_ignores_leading_zeros():
    filers = [_Filer("Coca-Cola Co", "0000021344")]
    assert pick_holder(filers, "21344") == (None, None)


def test_pick_holder_tolerates_empty_and_malformed():
    assert pick_holder(None, "1") == (None, None)
    assert pick_holder([], "1") == (None, None)
    assert pick_holder([object()], "1") == (None, None)


# ---------------------------------------------------------------------------
# Lignes de bloc
# ---------------------------------------------------------------------------

COMMON = {
    "accession_number": "0000902664-26-002944",
    "edgar_url": "https://www.sec.gov/Archives/edgar/data/1529274/x-index.html",
}


def test_structured_block_row_is_complete():
    row = build_block_row(
        form="SCHEDULE 13G/A",
        filed_date=date(2026, 5, 14),
        person=CAPITAL_WORLD,
        **COMMON,
    )
    assert row["holder"] == "Capital World Investors"
    assert row["percent_of_class"] == 9.7
    assert row["aggregate_shares"] == 52210897
    assert row["sole_voting_power"] == 51665843
    assert row["sole_dispositive_power"] == 52210897
    assert row["citizenship"] == "DE"
    assert row["era"] == ERA_STRUCTURED
    assert row["intent"] == INTENT_PASSIVE
    assert row["degraded"] is False
    assert row["degraded_reason"] is None


def test_shared_powers_of_zero_become_null():
    """0 sur un pouvoir partagé est indistinguable d'une non-déclaration."""
    row = build_block_row(
        form="SCHEDULE 13G/A", filed_date=date(2026, 5, 14),
        person=CAPITAL_WORLD, **COMMON,
    )
    assert row["shared_voting_power"] is None
    assert row["shared_dispositive_power"] is None


def test_legacy_block_row_is_degraded_with_nulls():
    """Fixture Berkshire/AAPL : nom conservé, chiffres à null, jamais 0."""
    row = build_block_row(
        form="SC 13G/A",
        filed_date=date(2024, 2, 14),
        person=BERKSHIRE_LEGACY,
        **COMMON,
    )
    assert row["holder"] == "BERKSHIRE HATHAWAY INC"
    assert row["percent_of_class"] is None
    assert row["aggregate_shares"] is None
    assert row["sole_voting_power"] is None
    assert row["era"] == ERA_LEGACY
    assert row["degraded"] is True
    assert row["degraded_reason"] == "legacy_unstructured"


def test_legacy_row_from_header_only():
    """Chemin nominal du legacy : nom depuis l'en-tête, aucun .obj()."""
    row = build_block_row(
        form="SC 13D/A",
        filed_date=date(2024, 6, 11),
        holder="RC Ventures LLC",
        holder_cik="0001822844",
        **COMMON,
    )
    assert row["holder"] == "RC Ventures LLC"
    assert row["intent"] == INTENT_ACTIVE
    assert row["percent_of_class"] is None
    assert row["degraded"] is True


def test_totally_unparsed_row_still_carries_identifiers():
    """Jamais d'omission silencieuse : accession et lien EDGAR toujours là."""
    row = build_block_row(
        form="SCHEDULE 13D",
        filed_date=date(2026, 6, 29),
        degraded_reason="parse_failed",
        **COMMON,
    )
    assert row["holder"] is None
    assert row["accession_number"] == COMMON["accession_number"]
    assert row["edgar_url"] == COMMON["edgar_url"]
    assert row["degraded"] is True
    assert row["degraded_reason"] == "parse_failed"
    assert row["schedule"] == "13D"  # la classification survit toujours


def test_budget_exhausted_row_is_marked_as_such():
    row = build_block_row(
        form="SCHEDULE 13G", filed_date=date(2026, 4, 29),
        degraded_reason="parse_budget_exhausted", **COMMON,
    )
    assert row["degraded_reason"] == "parse_budget_exhausted"


def test_block_row_keys_are_stable():
    row = build_block_row(form="SCHEDULE 13D", filed_date=None, **COMMON)
    assert set(row) == {
        "filed_date", "form", "schedule", "intent", "is_amendment", "era",
        "holder", "holder_cik", "percent_of_class", "aggregate_shares",
        "sole_voting_power", "shared_voting_power", "sole_dispositive_power",
        "shared_dispositive_power", "citizenship", "accession_number",
        "edgar_url", "degraded", "degraded_reason",
    }


# ---------------------------------------------------------------------------
# Lignes de préavis de vente
# ---------------------------------------------------------------------------

SALE_COMMON = {
    "accession_number": "0001015825-26-000123",
    "edgar_url": "https://www.sec.gov/Archives/edgar/data/821189/y-index.html",
}


def test_planned_sale_row_is_complete():
    row = build_planned_sale_row(
        notice_date=date(2026, 5, 28), notice=_Form144(), **SALE_COMMON
    )
    assert row["seller"] == "CHARLES CRISP"
    assert row["relationships"] == ["Officer", "Director"]
    assert row["shares_to_be_sold"] == 1887
    assert row["market_value_usd"] == pytest.approx(256952.79)
    assert row["avg_price_per_unit"] == pytest.approx(136.17, abs=0.01)
    assert row["approx_sale_date"] == "2026-05-28"
    assert row["exchange"] == "NYSE"
    assert row["is_10b5_1_plan"] is False
    assert row["holding_period_days"] == 1
    assert row["degraded"] is False


def test_planned_sale_percent_is_named_for_the_capital():
    """edgartools nomme `percent_of_holdings` ce qu'il calcule sur les actions en
    CIRCULATION (D70) : l'ancien nom ferait lire la part de la ligne du vendeur.
    """
    row = build_planned_sale_row(
        notice_date=date(2026, 5, 28), notice=_Form144(), **SALE_COMMON
    )
    assert row["percent_of_outstanding"] == pytest.approx(0.000354, abs=1e-6)
    assert "percent_of_holdings" not in row


def test_planned_sale_vocabulary_never_says_transaction():
    """Le Form 144 est un PRÉAVIS : le vocabulaire doit l'imposer."""
    row = build_planned_sale_row(
        notice_date=date(2026, 5, 28), notice=_Form144(), **SALE_COMMON
    )
    assert "notice_date" in row and "shares_to_be_sold" in row
    for forbidden in ("date", "shares", "value", "type", "insider"):
        assert forbidden not in row, forbidden


def test_10b5_1_flag_distinguishes_programmed_sales():
    """Une vente programmée est précisément le bruit que le signal insiders
    cherche à écarter — le drapeau doit remonter tel quel, y compris à False."""
    class _Programmed(_Form144):
        is_10b5_1_plan = True

    assert build_planned_sale_row(
        notice_date=date(2026, 5, 28), notice=_Programmed(), **SALE_COMMON
    )["is_10b5_1_plan"] is True

    class _Unknown(_Form144):
        is_10b5_1_plan = None

    assert build_planned_sale_row(
        notice_date=date(2026, 5, 28), notice=_Unknown(), **SALE_COMMON
    )["is_10b5_1_plan"] is None


def test_unparsed_planned_sale_keeps_identifiers():
    row = build_planned_sale_row(
        notice_date=date(2026, 5, 28), degraded_reason="parse_failed", **SALE_COMMON
    )
    assert row["seller"] is None
    assert row["accession_number"] == SALE_COMMON["accession_number"]
    assert row["edgar_url"] == SALE_COMMON["edgar_url"]
    assert row["degraded"] is True


def test_planned_sale_tolerates_missing_attributes():
    """Un Form 144 partiel ne doit jamais lever."""
    row = build_planned_sale_row(
        notice_date=date(2026, 1, 1), notice=object(), **SALE_COMMON
    )
    assert row["seller"] is None
    assert row["relationships"] == []
    assert row["degraded"] is True


# ---------------------------------------------------------------------------
# Enveloppe et constantes
# ---------------------------------------------------------------------------


def test_payload_shape_and_disclaimer():
    payload = build_payload([], [], {"parse_failed": 0})
    # `block_changes` ajouté par R16-1b : la comparaison au dépôt précédent est
    # servie À CÔTÉ des blocs, pour que chaque ligne reste le dépôt tel quel.
    assert set(payload) == {
        "blocks", "block_changes", "planned_sales", "counts", "disclaimer",
    }
    assert "PRÉAVIS" in payload["disclaimer"]["planned_sales"]
    assert "Form 4" in payload["disclaimer"]["planned_sales"]


def test_payload_does_not_rebuild_the_envelope():
    """L'enveloppe {source, data, symbol, family} est posée par _route."""
    payload = build_payload([], [], {})
    for key in ("source", "data", "symbol", "family"):
        assert key not in payload


def test_limits_match_the_measured_budget():
    assert MAX_BLOCKS == 20
    assert MAX_PLANNED_SALES == 10
    assert PARSE_BUDGET_SECONDS == 10.0
