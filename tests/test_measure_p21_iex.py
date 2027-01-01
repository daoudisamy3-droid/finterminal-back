"""R150 — la sonde IEX : lecture du listing, verdict, sortie 3 hors réseau."""

from __future__ import annotations

import httpx
import pytest

from scripts import measure_p21_iex as m

LIGNE = (
    '<tr><td class="date">2026-12-30</td><td><a href="./2026/12/20261230_IEXTP1_TOPS1.6.pcap.gz">x</a>'
    '<small>equities/pcaps/2026/12/20261230_IEXTP1_TOPS1.6.pcap.gz</small></td>'
    '<td class="size" title="8,065,445,839 bytes">7.5 GiB</td></tr>'
)


def test_listing_row_is_parsed_with_its_exact_byte_count():
    [(date, chemin, octets)] = m.ROW.findall(LIGNE)
    assert date == "2026-12-30"
    assert chemin.endswith("TOPS1.6.pcap.gz")
    assert int(octets.replace(",", "")) == 8_065_445_839


def _cond(interdit=()):
    return {"clauses_interdisant_copie_ou_usage": list(interdit)}


def test_verdict_heavy_file_is_too_heavy():
    v, _ = m.verdict([{"fichier": "a", "octets_listing": m.PLAFOND_FICHIER + 1}], _cond())
    assert v == "trop lourde pour Railway"


def test_verdict_small_file_is_usable():
    v, _ = m.verdict([{"fichier": "a", "octets_listing": 10}], _cond())
    assert v == "donnée utilisable"


def test_verdict_terms_take_priority_over_size():
    v, _ = m.verdict([{"fichier": "a", "octets_listing": m.PLAFOND_FICHIER + 1}], _cond(["x"]))
    assert v == "conditions d'usage incompatibles"


def test_unreachable_listing_exits_3_and_writes_nothing(monkeypatch, tmp_path):
    def boom(*a, **k):
        raise httpx.ConnectError("hors réseau")

    monkeypatch.setattr(httpx.Client, "get", boom)
    monkeypatch.setattr(m, "GEL", tmp_path / "gel.json")
    assert m.main() == 3
    assert not (tmp_path / "gel.json").exists()
