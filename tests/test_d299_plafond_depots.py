"""D299-0 — la sonde du plafond de dépôts d'initiés, hors réseau.

Le chemin réseau se teste sur le poste (doctrine) ; ici : la sortie 3 sans
identité, et le rejeu d'un plafond sur des dépôts déjà lus.
"""

from datetime import date, timedelta

from scripts import measure_d299_plafond_depots as sonde


def _filing(days_ago: int, rows: list[dict], seconds: float = 0.2) -> dict:
    return {
        "filing_date": (date.today() - timedelta(days=days_ago)).isoformat(),
        "accession": f"acc-{days_ago}",
        "rows": rows,
        "seconds": seconds,
    }


def _row(kind: str, insider: str, day: int) -> dict:
    return {
        "date": (date.today() - timedelta(days=day)).isoformat(),
        "insider": insider,
        "type": kind,
        "shares": 10,
        "price": 100.0,
        "value": 1000.0,
    }


def _read() -> dict:
    # Trois dépôts récents sans ligne de marché, puis un achat ancien.
    return {
        "symbol": "TEST",
        "status": "lu",
        "selection_seconds": 1.0,
        "filings": [
            _filing(10, []),
            _filing(20, [_row("sale", "A", 20)]),
            _filing(30, []),
            _filing(400, [_row("purchase", "B", 400)]),
        ],
    }


def test_without_identity_exits_3_and_writes_nothing(monkeypatch, tmp_path):
    monkeypatch.delenv("EDGAR_IDENTITY", raising=False)
    out = tmp_path / "gel.json"
    monkeypatch.setattr("sys.argv", ["sonde", "--json", str(out)])
    assert sonde.main() == 3
    assert not out.exists()


def test_a_cap_below_the_window_hides_the_old_purchase():
    capped = sonde.simulate(_read(), 730, 3)
    assert capped["truncated"] is True
    assert capped["window_days_effective"] == 30
    assert capped["purchases"] == 0
    assert capped["n_buyers"] == 0
    assert capped["seconds"] == round(1.0 + 3 * 0.2, 2)


def test_the_whole_window_finds_it():
    whole = sonde.simulate(_read(), 730, None)
    assert whole["truncated"] is False
    assert whole["window_days_effective"] == 730
    assert whole["purchases"] == 1
    assert whole["n_buyers"] == 1


def test_the_default_window_ignores_older_filings():
    short = sonde.simulate(_read(), 180, None)
    assert short["filings_read"] == 3
    assert short["purchases"] == 0


def test_useful_reach_counts_reads_until_the_target(monkeypatch):
    monkeypatch.setattr(sonde, "USEFUL_TARGET", 2)
    assert sonde.useful_reach(_read()) == 4
    monkeypatch.setattr(sonde, "USEFUL_TARGET", 3)
    assert sonde.useful_reach(_read()) is None
