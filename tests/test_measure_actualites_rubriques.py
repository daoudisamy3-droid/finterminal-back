"""La sonde du lot 12-2 : reconnaître une rubrique du 8-K dans un titre de presse.

Hors réseau, hors base, sans aléa : relit les deux gels et retrouve les nombres
de `docs/phase0/actualites-rubriques.md` §7 à l'identique.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from scripts import measure_actualites_rubriques as m

SOURCE = Path(__file__).resolve().parents[1] / "docs" / "sources" / "sec-form-8-k.md"


def _result():
    return m.measure(json.loads(m.FROZEN_NEWS.read_text(encoding="utf-8")),
                     json.loads(m.FROZEN_8K.read_text(encoding="utf-8")))


def test_item_titles_are_those_of_the_deposited_form():
    rows = re.findall(r"^\| (\d\.\d\d) \| (.+?) \| \d+ \| événement \|$",
                      SOURCE.read_text(encoding="utf-8"), re.MULTILINE)
    assert dict(rows) == m.ITEMS
    assert len(m.ITEMS) == 24


def test_words_come_from_the_titles_and_shared_ones_are_dropped():
    lex, shared = m.lexicon()
    assert shared == ["arrangement", "change", "financial", "material", "registrant"]
    assert lex["2.02"] == {"result", "operation", "condition"}
    assert lex["5.01"] == {"control"}
    assert m.tokens("Directors and Officers; Results") == ["director", "officer", "result"]
    # « ss » garde son s ; un mot de 4 lettres aussi.
    assert m.tokens("Business Plans news") == ["business", "plan", "news"]


def test_issuer_name_words_never_classify_its_own_headline():
    lex, _ = m.lexicon()
    # « reliance » est un mot de 4.02 (« Non-Reliance on… ») et le nom court de RS.
    assert "4.02" not in m.classify("Reliance stock climbs", "reliance", lex, 1)
    assert "4.02" in m.classify("Reliance stock climbs", "kirby", lex, 1)


def test_v2_needs_two_distinct_words_of_the_same_item():
    lex, _ = m.lexicon()
    title = "Royal Gold Strengthens Board of Directors with Appointment of Experienced Mining Executive"
    assert "5.02" in m.classify(title, "royal gold", lex, 2)
    assert m.classify("Kirby Q3 results", "kirby", lex, 2) == []


def test_panel_and_verdict_match_the_page():
    r = _result()
    excluded = {s: v["excluded"] for s, v in r["per_symbol"].items() if "excluded" in v}
    assert excluded == {
        "RIO": "aucun_8k_sur_365_jours", "BGL": "aucun_8k_sur_365_jours",
        "AIXA": "absent_de_company_tickers", "AIXA.DE": "suffixe_de_place",
        "6525.T": "suffixe_de_place", "ELG.DE": "suffixe_de_place", "285A.T": "suffixe_de_place",
    }
    assert r["attached_total"] == 216
    v1, v2 = r["variants"]["V1"], r["variants"]["V2"]
    assert (v1["pairs"], v1["correct"], v1["precision"], v1["chance"], v1["lift"]) == (
        72, 20, 0.2778, 0.2421, 0.0357)
    assert v1["criteria"] == {"C1_pairs": True, "C2_precision": False, "C3_lift": False}
    assert (v2["pairs"], v2["correct"]) == (2, 1)
    assert v2["criteria"]["C1_pairs"] is False
    assert r["verdict"]["servable_variant"] is None
    assert v1["by_item"]["2.02"] == {"pairs": 20, "correct": 18}
    assert v1["by_item"]["5.02"] == {"pairs": 2, "correct": 2}
    others = [b for item, b in v1["by_item"].items() if item not in ("2.02", "5.02")]
    assert sum(b["pairs"] for b in others) == 50 and sum(b["correct"] for b in others) == 0
    assert (r["recall_v1"]["filed_items"], r["recall_v1"]["found"]) == (11, 9)


def test_fetch_refuses_without_a_declared_contact(monkeypatch, tmp_path):
    monkeypatch.delenv("EDGAR_IDENTITY", raising=False)
    monkeypatch.delenv("SEC_EDGAR_USER_AGENT", raising=False)
    target = tmp_path / "gel.json"
    monkeypatch.setattr(m, "FROZEN_8K", target)
    assert m.main(["--fetch"]) == 3
    assert not target.exists()
