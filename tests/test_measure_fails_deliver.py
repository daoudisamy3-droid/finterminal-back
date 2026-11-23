"""Sonde de la Phase 0 de R40 (`docs/phase0/fails-to-deliver.md`).

Hors réseau : la lecture des liens de la page, l'analyse des fichiers (en-tête,
queue de contrôle écartée), et le refus franc (code 3) quand la SEC ne peut
pas être lue ou que le gel manque.
"""

from scripts import measure_fails_deliver as m

HEADER_LINE = "SETTLEMENT DATE|CUSIP|SYMBOL|QUANTITY (FAILS)|DESCRIPTION|PRICE"


def test_list_files_reads_every_prefix_and_keeps_one_link_per_period():
    # Relevé le 2026-11-23 : quatre préfixes de chemin, dont un « _0 ».
    html = (
        '<a href="/files/data/frequently-requested-foia-document-fails-deliver-data/cnsfails201705a.zip">'
        '<a href="/files/data/other/fails-deliver-data/cnsfails202308b_0.zip">'
        '<a href="/files/data/fails-deliver-data/cnsfails202610b.zip">'
        '<a href="/files/data/fails-deliver-data/cnsfails202610a.zip">'
        '<a href="/files/data/fails-deliver-data/cnsfails202610a.zip">'
    )
    assert m.list_files(html) == [
        "https://www.sec.gov/files/data/frequently-requested-foia-document-fails-deliver-data/cnsfails201705a.zip",
        "https://www.sec.gov/files/data/other/fails-deliver-data/cnsfails202308b_0.zip",
        "https://www.sec.gov/files/data/fails-deliver-data/cnsfails202610a.zip",
        "https://www.sec.gov/files/data/fails-deliver-data/cnsfails202610b.zip",
    ]


def test_parse_drops_the_trailer_and_keeps_the_dot_price():
    text = "\n".join([
        HEADER_LINE,
        "20261015|037833100|AAPL|231|APPLE INC;COM NPV|342.96",
        "20261016|00000X000|ZZZ|50|NO PRICE CORP|.",
        "Trailer record count 2",
        "Trailer total quantity of shares 281",
    ])
    header, rows, other = m.parse(text)
    assert header == m.HEADER
    assert len(rows) == 2 and other == 2
    # Un prix « . » est une absence citée par la page, jamais un zéro.
    assert m._row_json(rows[1])["price"] is None
    assert m._row_json(rows[0]) == {"settlement_date": "2026-10-15", "quantity": 231, "price": 342.96}


def _file(period, dates, panel):
    return {"period": period, "url": "u", "status": 200, "zip_bytes": 1, "txt_bytes": 1,
            "rows": 10, "other_lines": 2, "symbols": 5, "members": ["x.txt"], "header": m.HEADER,
            "dates": dates, "panel": panel, "out_of_scope_by_symbol": [], "out_of_scope_by_name": []}


def test_analyse_flags_a_cusip_that_disagrees_with_the_isin_and_counts_missing_weekdays():
    files = [_file("202610a", ["20261009", "20261013"],
                   [["20261009", "767204100", "RIO", "100", "RIO TINTO", "70.0"],
                    ["20261013", "999999999", "EOG", "5", "EOG", "."]])]
    files += [_file(f"x{i}", ["20261013"], []) for i in range(5)]
    res = m.analyse({"read_at": "2026-11-23T22:30:00+00:00", "page_files": 6, "files": files})
    assert res["C1_pass"] is True
    assert res["C3_pass"] is False
    assert res["C3_disagreements"] == [{"symbol": "EOG", "cusips": ["999999999"], "from_isin": "26875P101"}]
    # Le lundi 12 octobre manque : jour férié bancaire, pas de règlement.
    assert res["C4_weekdays_missing"] == ["20261012"]
    assert res["C7_price_dot"] == "1/2"
    assert res["C9_lag_days"] == 41


def test_refuses_without_contact_and_without_freeze(monkeypatch, tmp_path):
    monkeypatch.delenv("EDGAR_IDENTITY", raising=False)
    monkeypatch.delenv("SEC_EDGAR_USER_AGENT", raising=False)
    monkeypatch.setattr(m, "RAW", tmp_path / "brut.json")
    monkeypatch.setattr(m, "OUT", tmp_path / "out.json")
    assert m.main(["--fetch"]) == 3
    assert m.main([]) == 3
    assert not (tmp_path / "out.json").exists()
