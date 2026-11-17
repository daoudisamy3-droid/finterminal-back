"""D20-1 : la règle par émetteur et le classement de ses retraits (protocole §1, §3)."""

import json

from scripts import measure_actions_fin_exercice_regle as m
from scripts.measure_actions_fin_exercice import FROZEN as FROZEN_D20_0


def _entry(symbol, rows):
    return {
        "symbol": symbol,
        "http_status": 200,
        "years": [
            {"year": y, "shares_outstanding_end": end, "shares_outstanding_diluted": dil}
            for y, end, dil in rows
        ],
    }


def test_un_seul_exercice_hors_bande_retire_toute_la_serie():
    e = _entry("X.L", [(2023, 100, 100), (2024, 100, 85)])
    assert m.withdrawn(e)
    assert not m.withdrawn(_entry("Y.L", [(2023, 100, 109), (2024, 100, 91)]))


def test_exercice_sans_moyenne_ne_retire_rien():
    e = _entry("X.L", [(2024, 100, None), (2025, 100, 100)])
    assert not m.withdrawn(e)


def test_emission_rattrapee_par_la_moyenne_suivante_est_un_evenement():
    # 100 -> 150 actions en fin d'année : moyenne 110, puis 150 l'année suivante.
    c = m.classify(_entry("X.L", [(2023, 150, 110), (2024, 150, 150)]))
    assert c["verdict"] == "faux_positif"
    assert c["points"] == [{"year": 2023, "r": 0.7333, "s": 1.0, "kind": "evenement"}]


def test_base_qui_ne_rejoint_jamais_la_moyenne_est_un_defaut():
    c = m.classify(_entry("X-B", [(2023, 1, 1500), (2024, 1, 1500)]))
    assert c["verdict"] == "defaut"
    assert [p["kind"] for p in c["points"]] == ["base", "indetermine"]


def test_dernier_exercice_seul_hors_bande_est_indetermine():
    c = m.classify(_entry("X.L", [(2024, 100, 100), (2025, 150, 110)]))
    assert c["verdict"] == "indetermine"


def test_rejeu_sur_le_gel_de_d20_0_retire_exactement_les_huit_symboles():
    r = m.apply_rule(json.loads(FROZEN_D20_0.read_text(encoding="utf-8")))
    assert set(r["withdrawn"]) == m.EXPECTED_D20_0
    assert {c["verdict"] for c in r["withdrawn"].values()} == {"defaut"}


def test_gel_absent_sort_en_3_sans_rien_ecrire(tmp_path, monkeypatch):
    monkeypatch.setattr(m, "FROZEN", tmp_path / "absent.json")
    out = tmp_path / "out.json"
    assert m.main(["--json", str(out)]) == 3
    assert not out.exists()
