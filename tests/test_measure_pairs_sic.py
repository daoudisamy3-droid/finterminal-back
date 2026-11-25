"""D30-0 : la relecture du gel rend les verdicts écrits dans `docs/phase0/pairs-sic.md` §5."""

from __future__ import annotations

import json

from scripts import measure_pairs_sic as m


def _frozen() -> dict:
    return json.loads(m.FROZEN.read_text(encoding="utf-8"))


def test_gel_absent_sort_en_3_sans_ecrire(tmp_path, monkeypatch):
    monkeypatch.setattr(m, "FROZEN", tmp_path / "absent.json")
    out = tmp_path / "out.json"
    assert m.main(["--json", str(out)]) == 3
    assert not out.exists()


def test_verdicts_du_gel():
    result = m.measure(_frozen())
    assert result["n_sujets_avec_taille"] == 6
    assert result["K1"]["passe"] is True
    assert round(result["K1"]["mediane_part_I_partageant_S4"], 3) == 0.499
    assert result["K2"]["sujets_S4_au_moins_3"] == 5
    assert result["K3"]["garde_S3"] is True
    assert result["K3"]["garde_F48"] is False
    assert result["K4"]["passe"] is False
    assert result["cascade"] == ["sic4", "sic3", "industry"]
    levels = {r["symbol"]: r["cascade_level"] for r in result["sujets"]}
    assert levels["RS"] == "industry"
    assert levels["EOG"] == "sic4"


def test_la_deduplication_du_screener_rejoint_ticker_peers():
    # Un effectif du screener compte deux classes d'actions deux fois ; sur ce
    # panel il est égal à celui, dédupliqué, de `ticker_peers`.
    for row in m.measure(_frozen())["sujets"]:
        check = row["dedup_check_I"]
        assert check["screener"] == check["ticker_peers"], row["symbol"]


def test_releve_eog_les_quatre_primes_changent_de_signe():
    releve = m.measure(_frozen())["releve_eog_primes"]
    assert releve["ev_ebitda"]["prime_s4_pct"] == 23.0
    for block in releve.values():
        assert block["prime_servie_pct"] < 0 < block["prime_s4_pct"]
