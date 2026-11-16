"""Tests OFFLINE de la comparaison d'un bloc 13D/G au dépôt précédent (R16-1b).

Les chiffres sont ceux servis par `ticker_ownership_filings` le 2026-11-16,
relus au MCP après le déploiement de R16-1a :

- CVI / Icahn Enterprises Holdings (CIK 0001034563) : 71 201 875 actions le
  2026-11-03 ET le 2026-11-06, mais 70,8 % puis 64,1 % — le dénominateur a
  bougé (`docs/phase0/blocs-13dg.md` §5.2) ;
- TTAN / Millennium Management (CIK 0001273087) : 4 383 747 actions (5,3 %) le
  2026-05-26, 3 149 920 (3,8 %) le 2026-07-21 ;
- TTAN / The Vanguard Group (CIK 0000102909) : 13G/A du 2026-03-27 servi sans
  aucun chiffre (`partial_disclosure`).
"""

from __future__ import annotations

import json

from app.services.ownership import (
    MAX_BLOCKS,
    build_payload,
    compare_blocks,
)


def _row(
    filed_date,
    holder_cik,
    percent,
    shares,
    *,
    accession,
    schedule="13D",
    era="structured",
    degraded_reason=None,
    holder="X",
):
    readable = percent is not None
    return {
        "filed_date": filed_date,
        "form": f"SCHEDULE {schedule}/A" if era == "structured" else f"SC {schedule}/A",
        "schedule": schedule,
        "intent": "active" if schedule == "13D" else "passive",
        "is_amendment": True,
        "era": era,
        "holder": holder,
        "holder_cik": holder_cik,
        "percent_of_class": percent,
        "aggregate_shares": shares,
        "accession_number": accession,
        "degraded": not readable,
        "degraded_reason": degraded_reason
        if degraded_reason is not None
        else (None if readable else ("legacy_unstructured" if era == "legacy" else "partial_disclosure")),
    }


ICAHN = "0001034563"
CVI = [
    _row("2026-11-06", ICAHN, 64.1, 71201875, accession="0001193125-26-451979"),
    _row("2026-11-03", ICAHN, 70.8, 71201875, accession="0001193125-26-445965"),
    _row("2026-02-24", ICAHN, 70.8, 71201875, accession="0001193125-26-067602"),
    _row(
        "2025-07-16", "0002012383", 4.9, 4885921,
        accession="0002052113-25-002490", schedule="13G",
    ),
    _row(
        "2025-01-10", ICAHN, None, None,
        accession="0001104659-25-002604", era="legacy",
    ),
]


def _by_accession(result):
    return {r["accession_number"]: r for r in result["rows"]}


# ---------------------------------------------------------------------------
# La comparaison elle-même
# ---------------------------------------------------------------------------


def test_one_change_per_block_in_the_served_order():
    result = compare_blocks(CVI)
    assert [r["accession_number"] for r in result["rows"]] == [
        b["accession_number"] for b in CVI
    ]


def test_the_key_is_the_cik_and_says_so():
    assert compare_blocks(CVI)["basis"] == "holder_cik"


def test_shares_and_percent_are_served_side_by_side():
    """CVI : pas une action de moins, 6,7 points de moins. Le Δ du pourcentage
    seul aurait dit qu'Icahn vendait (Phase 0 §5.2, règle 1)."""
    row = _by_accession(compare_blocks(CVI))["0001193125-26-451979"]
    assert row["status"] == "compared"
    assert row["previous_accession_number"] == "0001193125-26-445965"
    assert row["previous_filed_date"] == "2026-11-03"
    assert row["shares_before"] == 71201875
    assert row["shares_after"] == 71201875
    assert row["delta_shares"] == 0
    assert row["percent_before"] == 70.8
    assert row["percent_after"] == 64.1
    assert row["delta_percent_points"] == -6.7


def test_a_real_decrease_in_shares():
    millennium = "0001273087"
    blocks = [
        _row(
            "2026-07-21", millennium, 3.8, 3149920,
            accession="0001104659-26-085473", schedule="13G",
        ),
        _row(
            "2026-05-26", millennium, 5.3, 4383747,
            accession="0001104659-26-066396", schedule="13G",
        ),
    ]
    row = compare_blocks(blocks)["rows"][0]
    assert row["status"] == "compared"
    assert row["delta_shares"] == -1233827
    assert row["delta_percent_points"] == -1.5


def test_zero_change_is_zero_not_null():
    """0 est une mesure (2026-02-24 → 2026-11-03 : mêmes actions, même %)."""
    row = _by_accession(compare_blocks(CVI))["0001193125-26-445965"]
    assert row["status"] == "compared"
    assert row["delta_shares"] == 0
    assert row["delta_percent_points"] == 0


def test_another_holder_is_never_the_previous():
    row = _by_accession(compare_blocks(CVI))["0002052113-25-002490"]
    assert row["status"] == "no_previous_in_window"
    assert row["previous_accession_number"] is None
    assert row["delta_shares"] is None


def test_unreadable_previous_gives_null_named_never_a_delta_against_zero():
    """2026-02-24 a pour précédent un SC 13D/A legacy, sans chiffres :
    la comparaison est `null` avec sa raison, jamais un Δ contre 0."""
    row = _by_accession(compare_blocks(CVI))["0001193125-26-067602"]
    assert row["status"] == "previous_unreadable"
    assert row["previous_accession_number"] == "0001104659-25-002604"
    assert row["previous_degraded_reason"] == "legacy_unstructured"
    assert row["shares_before"] is None
    assert row["percent_before"] is None
    assert row["delta_shares"] is None
    assert row["delta_percent_points"] is None
    # La ligne courante, elle, reste dite.
    assert row["shares_after"] == 71201875


def test_unreadable_row_is_not_compared():
    vanguard = "0000102909"
    blocks = [
        _row("2026-03-27", vanguard, None, None, accession="a2", schedule="13G"),
        _row("2025-10-30", vanguard, 5.55, 4429930, accession="a1", schedule="13G"),
    ]
    row = compare_blocks(blocks)["rows"][0]
    assert row["status"] == "row_unreadable"
    assert row["previous_accession_number"] == "a1"
    assert row["delta_shares"] is None
    assert row["delta_percent_points"] is None


def test_shares_without_percent_is_unreadable():
    """Jamais Δ des actions sans Δ du pourcentage (règle 1)."""
    blocks = [
        _row("2026-03-01", "1", 6.0, None, accession="b"),
        _row("2026-01-01", "1", 5.5, 100, accession="a"),
    ]
    assert compare_blocks(blocks)["rows"][0]["status"] == "row_unreadable"


def test_no_cik_is_never_matched_by_name():
    """Une ligne sans CIK ne se compare pas, même si le nom est identique :
    le nom n'est jamais un repli (Phase 0 §4, C2)."""
    blocks = [
        _row("2026-03-01", None, 6.0, 120, accession="b", holder="BlackRock, Inc."),
        _row("2026-01-01", None, 5.5, 100, accession="a", holder="BlackRock, Inc."),
    ]
    rows = compare_blocks(blocks)["rows"]
    assert [r["status"] for r in rows] == ["no_holder_cik", "no_holder_cik"]
    assert all(r["previous_accession_number"] is None for r in rows)


def test_leading_zeros_do_not_split_a_holder():
    blocks = [
        _row("2026-03-01", "0000102909", 6.0, 120, accession="b"),
        _row("2026-01-01", "102909", 5.5, 100, accession="a"),
    ]
    assert compare_blocks(blocks)["rows"][0]["status"] == "compared"


def test_same_day_is_not_a_previous():
    """Le précédent est STRICTEMENT antérieur (Phase 0 §3)."""
    blocks = [
        _row("2026-03-01", "1", 6.0, 120, accession="b"),
        _row("2026-03-01", "1", 5.5, 100, accession="a"),
    ]
    rows = compare_blocks(blocks)["rows"]
    assert [r["status"] for r in rows] == [
        "no_previous_in_window", "no_previous_in_window",
    ]


def test_two_candidates_on_the_previous_day_are_ambiguous():
    blocks = [
        _row("2026-03-01", "1", 6.0, 120, accession="c"),
        _row("2026-01-01", "1", 5.5, 100, accession="b"),
        _row("2026-01-01", "1", 5.4, 99, accession="a"),
    ]
    row = compare_blocks(blocks)["rows"][0]
    assert row["status"] == "previous_ambiguous"
    assert row["previous_accession_number"] is None
    assert row["delta_shares"] is None


def test_previous_is_the_most_recent_earlier_one_whatever_the_served_order():
    blocks = [
        _row("2025-01-01", "1", 5.0, 80, accession="a"),
        _row("2026-03-01", "1", 6.0, 120, accession="c"),
        _row("2025-06-01", "1", 5.5, 100, accession="b"),
    ]
    row = _by_accession(compare_blocks(blocks))["c"]
    assert row["previous_accession_number"] == "b"
    assert row["delta_shares"] == 20


def test_missing_filed_date_is_said():
    blocks = [
        _row(None, "1", 6.0, 120, accession="b"),
        _row("2026-01-01", "1", 5.5, 100, accession="a"),
    ]
    rows = _by_accession(compare_blocks(blocks))
    assert rows["b"]["status"] == "no_filed_date"
    # Et une ligne sans date n'est le précédent de personne.
    assert rows["a"]["status"] == "no_previous_in_window"


def test_schedule_switch_is_served_as_two_facts_without_a_word():
    blocks = [
        _row("2026-03-01", "1", 6.0, 120, accession="b", schedule="13D"),
        _row("2026-01-01", "1", 5.5, 100, accession="a", schedule="13G"),
    ]
    row = compare_blocks(blocks)["rows"][0]
    assert row["schedule_before"] == "13G"
    assert row["schedule_after"] == "13D"


def test_window_says_whether_the_list_was_cut():
    """20 lignes = `MAX_BLOCKS` : un détenteur sans précédent peut en avoir un
    au-delà. La fenêtre le dit, la ligne ne l'invente pas."""
    assert compare_blocks(CVI)["window"] == {"rows": 5, "full": False}
    full = [
        _row(f"2026-01-{i + 1:02d}", str(i), 6.0, 100, accession=str(i))
        for i in range(MAX_BLOCKS)
    ]
    assert compare_blocks(full)["window"] == {"rows": MAX_BLOCKS, "full": True}


def test_rows_keys_are_stable():
    for row in compare_blocks(CVI)["rows"]:
        assert set(row) == {
            "accession_number", "status", "previous_accession_number",
            "previous_filed_date", "previous_degraded_reason",
            "schedule_before", "schedule_after",
            "shares_before", "shares_after", "delta_shares",
            "percent_before", "percent_after", "delta_percent_points",
        }


def test_no_judgement_word_in_the_comparison():
    """Phase 0 §4, règle 3 : un écart daté entre deux dépôts, pas un jugement."""
    text = json.dumps(compare_blocks(CVI)).lower()
    for word in ("activis", "accumulat", "signal", "buy", "sell", "achat", "vente"):
        assert word not in text, word


def test_empty_blocks():
    assert compare_blocks([]) == {
        "basis": "holder_cik",
        "window": {"rows": 0, "full": False},
        "rows": [],
    }


def test_payload_carries_the_comparison_beside_the_blocks():
    payload = build_payload(CVI, [], {})
    assert payload["blocks"] is CVI
    assert payload["block_changes"] == compare_blocks(CVI)
