"""La sonde du lot 11d-0 : l'instant de gel et le comparateur de la liste des risques.

Hors réseau, hors base, sans aléa : les nombres de
`docs/phase0/comite-risques.md` §4 se retrouvent à l'identique.
"""

from __future__ import annotations

import json
import unicodedata

from scripts import measure_comite_risques as m


def test_only_the_draw_freeze_keeps_out_every_informed_inscription():
    rules = m.freeze_table()["rules"]
    assert {r: (v["listed"], v["informed_listed"]) for r, v in rules.items()} == {
        "gel_au_tirage": (2, 0),
        "gel_au_premier_argument": (4, 2),
        "gel_a_l_argument_baissier": (5, 3),
    }
    assert all(v["orders"] == 8 for v in rules.values())
    assert m.freeze_table()["chosen"] == "gel_au_tirage"


def test_the_retained_comparator_catches_every_variant_and_merges_no_pair():
    rows = m.comparator_table()["comparators"]
    assert {n: (r["caught"], r["minimal_pairs_merged"]) for n, r in rows.items()} == {
        "exact": (3, 0),
        "strip": (11, 0),
        "casefold": (27, 0),
        "nfkc_casefold_espaces": (48, 0),
        "sans_accents": (48, 6),
    }
    assert m.comparator_table()["chosen"] == "nfkc_casefold_espaces"


def test_the_nfd_variant_is_really_decomposed():
    # Sans quoi la variante NFD ne testerait rien sur les étiquettes accentuées.
    v = m.variants("dépendance à un client")["nfd"]
    assert v != "dépendance à un client"
    assert unicodedata.normalize("NFC", v) == "dépendance à un client"


def test_main_writes_the_json(tmp_path):
    out = tmp_path / "r.json"
    assert m.main(["--json", str(out)]) == 0
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["freeze"]["chosen"] == "gel_au_tirage"
    assert data["compare"]["chosen"] == "nfkc_casefold_espaces"
