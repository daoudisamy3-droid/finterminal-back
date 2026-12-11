"""D143-0 : la sonde sépare une veille non divisée d'une veille divisée, hors réseau."""

from datetime import datetime, timezone

from scripts import measure_division_veille as m

AT = int(datetime(2026, 12, 9, 2, 0, tzinfo=timezone.utc).timestamp())
DAY = 86400


def _row(price, previous, traded, *, close=None):
    return {
        "read_at": "2026-12-09T02:30:00Z",
        "quote": {
            "regularMarketPrice": price,
            "regularMarketPreviousClose": previous,
            "regularMarketTime": traded,
            "exchangeTimezoneName": "Asia/Ho_Chi_Minh",
        },
        "events": [[AT, 2, 1]],
        "daily": [[AT - DAY, close], [AT, price]],
    }


BEFORE = _row(40000, 39800, AT - DAY // 2, close=39800)


def test_undivided_previous_is_seen_by_the_truth_and_both_rules():
    _, after = m.judge([BEFORE, _row(19700, 40000, AT + 900, close=20000)])
    assert (after["truth"], after["R1"], after["R2"]) == (m.UNDIVIDED, True, True)
    assert after["gap"] == 0


def test_divided_previous_raises_no_rule():
    _, after = m.judge([BEFORE, _row(19700, 20000, AT + 900, close=20000)])
    assert (after["truth"], after["R1"], after["R2"]) == (m.DIVIDED, False, False)


def test_a_real_fall_fools_the_quote_rule_only():
    _, after = m.judge([BEFORE, _row(12000, 20000, AT + 900, close=20000)])
    assert (after["truth"], after["R1"], after["R2"]) == (m.DIVIDED, False, True)


def test_missing_daily_close_is_no_answer_not_a_no():
    _, after = m.judge([BEFORE, _row(19700, 40000, AT + 900)])
    assert after["R1"] is None


def test_price_rewritten_before_the_instant_does_not_move_the_reference():
    rewritten = _row(20000, 39800, AT - DAY // 2, close=39800)
    entries = m.judge([BEFORE, rewritten, _row(19700, 40000, AT + 900, close=20000)])
    assert [e["truth"] for e in entries] == [m.BEFORE, m.BEFORE, m.UNDIVIDED]


def test_without_a_price_from_before_nothing_is_judged():
    (after,) = m.judge([_row(19700, 40000, AT + 900, close=20000)])
    assert after["truth"] == m.UNJUDGED


def test_a_witness_gets_a_fictive_division_and_a_fair_previous_stays_silent():
    calm, fall = _row(100, 101, AT, close=101), _row(88, 101, AT, close=101)
    for row in (calm, fall):
        row["events"] = []
    entries = m.judge([calm, fall], witness=True)
    assert [(e["truth"], e["R1"], e["R2"]) for e in entries] == [
        (m.WITNESS, False, False),
        (m.WITNESS, False, True),
    ]
