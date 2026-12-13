"""La sonde de D163 : ses règles, hors réseau."""

from __future__ import annotations

import pytest

from scripts import measure_ecart_capitalisation as m


def _row(symbol: str, o: float, q: float, g: float | None = None, groups=("A",)) -> dict:
    row = {"symbol": symbol, "groups": list(groups), "O": o, "Q": q}
    return row | ({"G": g, "cover_source": "archive"} if g else {})


def test_gap_is_symmetric():
    assert m.gap(28.9, 14.4) == m.gap(14.4, 28.9) == pytest.approx(1.0069, abs=1e-3)


def test_an_alert_is_founded_only_when_the_cover_page_sides_with_the_quote():
    assert m.founded(_row("EG", 28.9, 14.4, 14.3))
    # La cotation ne compte qu'une classe : la page de garde nous donne raison.
    assert not m.founded(_row("DEUX", 30.0, 15.0, 30.5))


def test_known_cases_and_unjudged_alerts_never_enter_k1():
    rows = [_row("EG", 2, 1, 1), _row("SANS", 2, 1), _row("BON", 2, 1, 1), _row("PRES", 1.01, 1)]
    out = m.judge(rows, 0.5)
    assert (out["alerts"], out["judged"], out["founded"]) == (3, 1, 1)
    assert out["unjudged"] == ["SANS"]
    assert out["held"] is False  # trente alertes jugées au moins


def test_page_cover_sums_the_classes_and_applies_the_scale():
    cell = "onclick=\"Show.showAR( this, 'defref_dei_EntityCommonStockSharesOutstanding', window )\""
    page = (f"<th>Cover - shares<br> shares in Millions</th><tr><td class=\"pl\"><a {cell}>x</a></td>"
            '<td class="text">&#160;</td><td class="nump">5,817</td><td class="nump">844.5</td></tr>'
            '<tr><td class="nump">99</td></tr>')
    assert m.page_cover(page) == pytest.approx(6_661.5e6)
    assert m.page_cover("<tr></tr>") is None


def test_last_split_reads_a_reverse_split_and_refuses_the_unreadable():
    assert m.last_split({"lastSplitFactor": "1:20", "lastSplitDate": 1_765_411_200}) == [("2025-12-11", 0.05)]
    assert m.last_split({"lastSplitFactor": "2:1", "lastSplitDate": -86_400}) == [("1969-12-31", 2.0)]
    assert m.last_split({"lastSplitFactor": None, "lastSplitDate": None}) == []
