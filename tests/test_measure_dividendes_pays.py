"""Lot 28-0 : la sonde des dividendes par pays pour la 2047, hors réseau."""

import json

import pytest

from scripts import measure_dividendes_pays as m


@pytest.fixture(scope="module")
def result():
    spec = json.loads(m.SERVED.read_text(encoding="utf-8"))
    profiles = json.loads(m.PROFILES.read_text(encoding="utf-8"))
    return m.measure(spec, profiles)


def test_deposited_sources_are_unchanged():
    assert m.check_deposited() == []


def test_a_changed_source_is_named(tmp_path):
    (tmp_path / "impots-notice-2047-2026.pdf").write_bytes(b"autre")
    assert set(m.check_deposited(tmp_path)) == set(m.DEPOSITED)


def test_every_rate_names_an_existing_source_file():
    for rate in m.NET_RATES.values():
        assert (m.SOURCES / rate["source"].split()[0]).is_file()


def test_only_the_us_gross_rate_is_cited():
    # Un taux brut absent des documents déposés n'est pas déduit de 17,6 %.
    assert {c for c, r in m.GROSS_RATES.items() if r is not None} == {"US"}


def test_the_isin_gives_the_depositary_country_for_both_adrs(result):
    assert sorted(result["countries"]["isin_wrong"]) == ["NVO", "RIO"]
    origin = {r["symbol"]: r["origin"] for r in result["countries"]["rows"]}
    assert origin["RIO"] == "GB" and origin["NVO"] == "DK"


def test_the_profile_country_is_wrong_for_voxr(result):
    assert result["countries"]["profile_wrong"] == ["VOXR"]
    voxr = next(r for r in result["countries"]["rows"] if r["symbol"] == "VOXR")
    assert voxr["origin"] == "CA" and voxr["isin_agrees"]


def test_the_adr_rule_proposed_for_28_1_gives_every_origin(result):
    for r in result["countries"]["rows"]:
        proposed = r["by_profile"] if r["is_adr"] else r["by_isin"]
        assert proposed == r["origin"], r["symbol"]


def test_the_form_keeps_the_smaller_of_line_205_and_the_withholding(result):
    for c in result["credits"]:
        assert c["form_credit_min_205_206"] == min(
            c["line_205_net_times_rate"], c["implied_withholding"]
        )


def test_a_withholding_above_15_percent_loses_credit_on_the_net_basis(result):
    ratio = {c["isin"][:2] + c["origin_country"]: c["form_credit_over_15pct_gross"] for c in result["credits"]}
    assert ratio["DEDE"] < 0.87 and ratio["CACA"] < 0.86


def test_rio_turns_a_non_tax_difference_into_a_credit(result):
    rio = next(c for c in result["credits"] if c["isin"] == "US7672041008")
    assert rio["implied_withholding_over_gross"] < 0.03
    assert rio["form_credit_min_205_206"] == rio["implied_withholding"] > 0


def test_the_served_results_match_the_probe(result):
    served = json.loads(m.RESULTS.read_text(encoding="utf-8"))
    assert served == json.loads(json.dumps(result, ensure_ascii=False))
