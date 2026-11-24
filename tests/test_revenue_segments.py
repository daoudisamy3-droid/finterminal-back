"""R35-1a — le rangement du chiffre d'affaires par segment et par zone.

Hors réseau : rejoué sur les deux gels de la Phase 0
(`docs/phase0/segments-revenus-brut.json`, R35-0, et
`docs/phase0/segments-croises-brut.json`, R35-0b). Ce qui se vérifie ici, c'est
que le module applique la règle mesurée, pas une règle voisine.
"""

import json
from functools import lru_cache
from pathlib import Path

from app.services import revenue_segments as rs

PHASE0 = Path(__file__).resolve().parents[1] / "docs" / "phase0"


@lru_cache(maxsize=None)
def _gel(name: str) -> dict:
    return json.loads((PHASE0 / name).read_text(encoding="utf-8"))["symbols"]


def _r0(sym: str) -> dict:
    return _gel("segments-revenus-brut.json")[sym]


def _r0b(sym: str) -> dict:
    return _gel("segments-croises-brut.json")[sym]


def test_coverage_replays_the_measured_rule_on_both_panels():
    """K0 et K1 de R35-0b : 12/13 (VOXR seul non découpé) et 13/15 (NEE, TTAN)."""
    old = {s: rs.assemble(r)["covered"] for s, r in _gel("segments-revenus-brut.json").items()}
    new = {s: rs.assemble(r)["covered"] for s, r in _gel("segments-croises-brut.json").items()}
    assert sorted(s for s, c in old.items() if not c) == ["VOXR"]
    assert sorted(s for s, c in new.items() if not c) == ["NEE", "TTAN"]


def test_crossed_only_issuers_are_covered():
    """L'option B de `#519` : PG, NUE, PLD, VZ ne sont découpés que croisés (K2)."""
    for sym in ("PG", "NUE", "PLD", "VZ"):
        a = rs.assemble(_r0b(sym))
        assert a["covered"], sym
        assert all(len(f["dimensions"]) >= 2 for y in a["fiscal_years"] for f in y["facts"]), sym


def test_a_fact_repeated_by_the_instance_counts_once():
    """edgartools rend un fait par tableau où il paraît : RS, un seul segment
    rendu deux fois, ne doit pas passer pour deux membres (§5.1)."""
    row = _r0("RS")
    doubled = {**row, "facts": row["facts"] + row["facts"]}
    assert rs.assemble(doubled) == rs.assemble(row)


def test_nothing_is_summed_and_nested_zones_stay_as_published():
    """NVO publie International ET ses quatre composantes : sommées, +44 % (C2).
    Les valeurs servies sont celles du dépôt, une à une, sans total ajouté."""
    a = rs.assemble(_r0("NVO"))
    served = sorted(f["value"] for y in a["fiscal_years"] for f in y["facts"])
    raw = sorted(f["value"] for f in rs.served_facts(_r0("NVO")["facts"]))
    assert served == raw
    assert set(a) == {"covered", "axes", "fiscal_years"}
    for y in a["fiscal_years"]:
        assert set(y) == {"end", "by_dimensions", "facts"}
        for f in y["facts"]:
            assert set(f) == {"concept", "start", "end", "value", "currency", "dimensions"}


def test_every_fact_is_kept_whatever_its_dimensions():
    """La borne « quatre dimensions » du §6.5 ne tient pas (NVO, §6.6) : le jeu
    ne jette rien, il compte. JNJ : 4, 20, 59 et 79 faits à 1, 2, 3 et 4
    dimensions sur l'exercice clos (gel R35-0b)."""
    year = rs.assemble(_r0b("JNJ"))["fiscal_years"][0]
    assert year["end"] == "2025-12-28"
    assert year["by_dimensions"] == {"1": 4, "2": 20, "3": 59, "4": 79}
    assert len(year["facts"]) == 162
    nvo = rs.assemble(_r0("NVO"))["fiscal_years"][0]
    assert nvo["by_dimensions"] == {"1": 8, "2": 42, "3": 168}


def test_years_are_ordered_most_recent_first_and_annual_only():
    a = rs.assemble(_r0("EOG"))
    assert [y["end"] for y in a["fiscal_years"]] == ["2025-12-31", "2024-12-31", "2023-12-31"]
    for y in a["fiscal_years"]:
        for f in y["facts"]:
            assert f["end"] == y["end"]


def test_axis_class_comes_from_our_table_never_from_the_label():
    """PLD nomme son axe géographique « Europe [Member] » dans chaque libellé
    (K5) : la classe vient du dictionnaire du protocole, et le nom d'axe que
    porte le libellé est jeté."""
    a = rs.assemble(_r0b("PLD"))
    assert a["axes"]["srt:StatementGeographicalAxis"] == "zone"
    assert a["axes"]["us-gaap:StatementBusinessSegmentsAxis"] == "segment"
    for y in a["fiscal_years"]:
        for f in y["facts"]:
            for d in f["dimensions"]:
                assert d["member_label"] is None or "[Member]" not in d["member_label"]


def test_the_technical_member_is_always_served_beside_its_label():
    """Un libellé peut être stable et faux : JNJ libelle `country:US`
    « U.S. Plans ». Le membre technique reste à côté, toujours."""
    a = rs.assemble(_r0b("JNJ"))
    us = [d for y in a["fiscal_years"] for f in y["facts"] for d in f["dimensions"]
          if d["member"] == "country:US"]
    assert us and all(d["axis"] == "srt:StatementGeographicalAxis" for d in us)
    assert {d["member_label"] for d in us} == {"U.S. Plans"}


def test_a_filing_without_breakdown_is_a_read_zero():
    """VOXR (40-F) ne porte que le consolidé : `covered` faux, aucun exercice —
    un zéro lu, que la route dira, pas une absence."""
    a = rs.assemble(_r0("VOXR"))
    assert a == {"covered": False, "axes": {}, "fiscal_years": []}


def test_own_axes_on_crossed_facts_are_kept_with_their_name():
    """XOM : segments publiés seulement croisés avec ses propres axes ; l'axe
    propre est servi tel quel, classé `propre`, jamais rangé de force."""
    a = rs.assemble(_r0("XOM"))
    assert a["covered"]
    own = [ax for ax, c in a["axes"].items() if c == rs.OWN_CLASS]
    assert own
    assert all(ax in rs.AXIS_CLASS or a["axes"][ax] == "propre" for ax in a["axes"])
