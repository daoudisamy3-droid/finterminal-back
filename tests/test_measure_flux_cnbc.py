"""Sonde de R28-0 — flux RSS de CNBC, hors réseau (XML synthétique)."""

from __future__ import annotations

from scripts import measure_flux_cnbc as m

NS = 'xmlns:metadata="http://search.cnbc.com/rss/2.0/modules/siteContentMetadata"'


def _item(guid: str, date: str = "Tue, 17 Nov 2026 01:00 GMT", sponsored: str = "false", title: str = "T") -> str:
    return (
        f"<item><link>https://www.cnbc.com/{guid}.html</link><guid isPermaLink=\"false\">{guid}</guid>"
        f"<metadata:type>cnbcnewsstory</metadata:type><metadata:sponsored>{sponsored}</metadata:sponsored>"
        f"<title>{title}</title><description><![CDATA[texte de CNBC]]></description>"
        f"<pubDate>{date}</pubDate></item>"
    )


def _feed(title: str, items: list[str], ttl: str = "60") -> str:
    return f'<?xml version="1.0"?><rss {NS} version="2.0"><channel><ttl>{ttl}</ttl><title>{title}</title>{"".join(items)}</channel></rss>'


def _frozen(bodies: dict[str, str], self_bodies: dict[str, str] | None = None) -> dict:
    calls = []
    for name, _, _ in m.SECTIONS:
        calls.append({"section": name, "form": "search", "status": 200, "elapsed_s": 0.2, "body": bodies[name]})
        body = (self_bodies or bodies)[name]
        calls.append({"section": name, "form": "self", "status": 200, "elapsed_s": 0.3, "body": body})
    return {"read_at": "2026-11-17T03:00:00Z", "calls": calls}


TITLES = {"top_news": "US Top News and Analysis", "economy": "Economy", "earnings": "Earnings",
          "market_insider": "Market Insider"}


def test_parse_feed_reads_fields_and_namespace():
    feed = m.parse_feed(_feed("Economy", [_item("1", sponsored="true")]))
    assert feed["title"] == "Economy" and feed["ttl"] == 60
    it = feed["items"][0]
    assert (it["guid"], it["type"], it["sponsored"]) == ("1", "cnbcnewsstory", "true")


def test_parse_feed_refuses_non_rss():
    assert m.parse_feed("<html><body>non</body></html>") is None
    assert m.parse_feed("pas du xml") is None


def test_parse_date_without_zone_is_not_guessed():
    assert m.parse_date("Tue, 17 Nov 2026 01:00 GMT").isoformat() == "2026-11-17T01:00:00+00:00"
    assert m.parse_date("Tue, 17 Nov 2026 01:00") is None
    assert m.parse_date("") is None
    assert m.parse_date("hier") is None


def test_served_items_drop_description_and_sponsored():
    feed = m.parse_feed(_feed("Economy", [_item("1"), _item("2", sponsored="true")]))
    out = m.served_items(feed, "economy")
    assert [o["guid"] for o in out] == ["1"]
    assert "description" not in out[0]


def test_measure_all_pass():
    bodies = {n: _feed(TITLES[n], [_item(f"{n}-1"), _item("shared")]) for n, _, _ in m.SECTIONS}
    r = m.measure(_frozen(bodies))
    assert r["C1"] and r["C2"] and r["C3"] and r["C5"] and r["C6"]
    assert all(r["C4"].values())
    assert r["cross_section_guids"] == 1
    assert r["sections"]["economy"]["newest_age_h"] == 2.0
    # Un texte de conditions ne se calcule pas : C7 est la lecture transcrite.
    assert r["C7"] == m.TERMS_VERDICT == "non"


def test_measure_wrong_channel_title_fails_c1():
    bodies = {n: _feed(TITLES[n], [_item("1")]) for n, _, _ in m.SECTIONS}
    bodies["market_insider"] = _feed("Investing", [_item("1")])
    r = m.measure(_frozen(bodies))
    assert r["C1"] is False and r["sections"]["market_insider"]["title_ok"] is False


def test_measure_missing_pubdate_fails_c1_and_counts_in_c2():
    bodies = {n: _feed(TITLES[n], [_item("1")]) for n, _, _ in m.SECTIONS}
    bodies["earnings"] = _feed("Earnings", [_item("1", date="")])
    r = m.measure(_frozen(bodies))
    assert r["C1"] is False
    assert r["C2_share"] == 0.75


def test_measure_stale_sections_fail_c3():
    old = "Fri, 13 Nov 2026 01:00 GMT"
    bodies = {n: _feed(TITLES[n], [_item("1", date=old)]) for n, _, _ in m.SECTIONS}
    bodies["top_news"] = _feed(TITLES["top_news"], [_item("1")])
    r = m.measure(_frozen(bodies))
    assert r["C3_fresh_sections"] == 1 and r["C3"] is False


def test_measure_two_addresses_differ():
    bodies = {n: _feed(TITLES[n], [_item("1")]) for n, _, _ in m.SECTIONS}
    other = dict(bodies)
    other["economy"] = _feed("Economy", [_item("2")])
    r = m.measure(_frozen(bodies, other))
    assert r["C4"]["economy"] is False and r["C4"]["top_news"] is True


def test_main_without_freeze_exits_3(tmp_path, monkeypatch):
    monkeypatch.setattr(m, "FROZEN", tmp_path / "absent.json")
    assert m.main(["--json", str(tmp_path / "out.json")]) == 3
    assert not (tmp_path / "out.json").exists()


def test_fetch_non_200_exits_3_without_writing(monkeypatch):
    class Resp:
        status_code = 403
        content = b""
        text = ""
        headers: dict = {}

    class Session:
        def __init__(self, **_):
            pass

        def get(self, *_a, **_k):
            return Resp()

    import curl_cffi.requests as cr

    monkeypatch.setattr(cr, "Session", Session)
    code, frozen = m.fetch()
    assert code == 3 and frozen is None
