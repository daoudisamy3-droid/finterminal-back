"""R42-1a : les champs non lus de la circulaire, servis dans `/governance`.

Aucun réseau. Les faits viennent du gel de la Phase 0 R42-0
(`docs/phase0/circulaire-gouvernance-brut.json`, lu à la SEC le 2026-11-23 par
`scripts/measure_circulaire_gouvernance.py`), dans la forme exacte que
`governance.circular_facts` rend depuis l'instance XBRL du DEF 14A.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from types import SimpleNamespace

from app.services import governance
from app.services.edgar import _fetch_governance_sync

GEL = Path(__file__).resolve().parents[1] / "docs" / "phase0" / "circulaire-gouvernance-brut.json"


def _proxy_facts(symbol: str) -> list[dict]:
    raw = json.loads(GEL.read_text(encoding="utf-8"))
    return raw["symbols"][symbol]["proxy"]["facts"]


# ---------------------------------------------------------------------------
# Politique de trading et drapeaux du calendrier : la valeur publiée, ou null
# ---------------------------------------------------------------------------


def test_flags_are_the_published_values_eog():
    block = governance.build_circular_fields(_proxy_facts("EOG"))
    assert block["insider_trading_policy"] == {"adopted": True}
    timing = block["award_timing"]
    assert timing["mnpi_considered"] is False
    assert timing["mnpi_disclosure_timed_for_comp_value"] is False
    # EOG ne balise pas ce drapeau dans sa circulaire : null, jamais « faux ».
    assert timing["dates_predetermined"] is None


def test_flag_tagged_elsewhere_stays_null_mpwr():
    """MPWR balise « l'info privilégiée est prise en compte » au 10-K seulement (R42-0 C2)."""
    timing = governance.build_circular_fields(_proxy_facts("MPWR"))["award_timing"]
    assert timing["mnpi_considered"] is None
    assert timing["dates_predetermined"] is False


def test_unreadable_flag_value_is_null_not_false():
    facts = [{"concept": "ecd:InsiderTrdPoliciesProcAdoptedFlag", "end": "2025-12-31",
              "value": "see page 42", "numeric": None, "dims": {}}]
    assert governance.build_circular_fields(facts)["insider_trading_policy"] == {"adopted": None}


def test_contradictory_flags_on_the_same_period_are_null():
    facts = [
        {"concept": "ecd:InsiderTrdPoliciesProcAdoptedFlag", "end": "2025-12-31",
         "value": "true", "numeric": None, "dims": {}},
        {"concept": "ecd:InsiderTrdPoliciesProcAdoptedFlag", "end": "2025-12-31",
         "value": "false", "numeric": None, "dims": {}},
    ]
    assert governance.build_circular_fields(facts)["insider_trading_policy"] == {"adopted": None}


def test_latest_period_wins():
    facts = [
        {"concept": "ecd:InsiderTrdPoliciesProcAdoptedFlag", "end": "2024-12-31",
         "value": "false", "numeric": None, "dims": {}},
        {"concept": "ecd:InsiderTrdPoliciesProcAdoptedFlag", "end": "2025-12-31",
         "value": "true", "numeric": None, "dims": {}},
    ]
    assert governance.build_circular_fields(facts)["insider_trading_policy"] == {"adopted": True}


# ---------------------------------------------------------------------------
# Tableau 402(x) : tel que balisé, jamais de « date d'attribution »
# ---------------------------------------------------------------------------


def test_close_rows_tmdx_name_in_text_and_amounts_matched_by_member():
    timing = governance.build_circular_fields(_proxy_facts("TMDX"))["award_timing"]
    assert timing["awards_close_to_mnpi_status"] == "published"
    rows = timing["awards_close_to_mnpi"]
    assert len(rows) == timing["awards_close_to_mnpi_total"] == 5
    first = rows[0]
    assert set(first) == {
        "executive_member", "award_type_member", "published_text", "fact_date",
        "exercise_price", "grant_date_fair_value", "underlying_securities",
        "market_price_change_as_tagged",
    }
    by_member = {r["executive_member"]: r for r in rows}
    waleed = by_member["tmdx:WaleedHHassaneinMdMember"]
    assert waleed["published_text"] == "Waleed H. Hassanein, M.D."
    assert waleed["fact_date"] == "2025-02-25"
    assert waleed["exercise_price"] == 73.0
    assert waleed["grant_date_fair_value"] == 4360147.0
    assert waleed["underlying_securities"] == 90185.0
    assert waleed["market_price_change_as_tagged"] == 3.47
    # R42-0 C3 : la variation de cours de Nicholas Corcoran n'est pas balisée.
    assert by_member["tmdx:NicholasCorcoranMember"]["market_price_change_as_tagged"] is None


def test_close_rows_jnj_date_in_text_is_not_promoted_to_grant_date():
    timing = governance.build_circular_fields(_proxy_facts("JNJ"))["award_timing"]
    rows = timing["awards_close_to_mnpi"]
    assert len(rows) == 5
    duato = next(r for r in rows if r["executive_member"] == "jnj:DuatoMember")
    assert duato["published_text"] == "2/15/2025"
    # Le fait est daté à la fin d'exercice chez JNJ : servi tel quel, nommé `fact_date`.
    assert duato["fact_date"] == "2025-12-28"
    assert duato["award_type_member"] == "us-gaap:EmployeeStockOptionMember"
    assert duato["market_price_change_as_tagged"] == 0.0057
    for row in rows:
        assert "grant_date" not in row


def test_table_absent_with_a_timing_flag_is_none_declared():
    timing = governance.build_circular_fields(_proxy_facts("EOG"))["award_timing"]
    assert timing["awards_close_to_mnpi_status"] == "none_declared"
    assert timing["awards_close_to_mnpi"] == []
    assert timing["awards_close_to_mnpi_total"] == 0


def test_table_absent_without_any_timing_flag_is_not_tagged_and_null():
    """Règle de C3 : sans drapeau balisé, rien à citer — `null`, pas une liste vide."""
    facts = [{"concept": "ecd:InsiderTrdPoliciesProcAdoptedFlag", "end": "2025-12-31",
              "value": "true", "numeric": None, "dims": {}}]
    timing = governance.build_circular_fields(facts)["award_timing"]
    assert timing["awards_close_to_mnpi_status"] == "not_tagged"
    assert timing["awards_close_to_mnpi"] is None
    assert timing["awards_close_to_mnpi_total"] is None


def test_contradictory_amounts_for_one_member_are_null():
    dims = {"ecd_IndividualAxis": "x:AMember"}
    facts = [
        {"concept": "ecd:AwardTmgPredtrmndFlag", "end": "2025-12-31", "value": "true",
         "numeric": None, "dims": {}},
        {"concept": "ecd:AwardsCloseToMnpiDiscIndName", "end": "2025-03-01", "value": "A",
         "numeric": None, "dims": dims},
        {"concept": "ecd:AwardExrcPrice", "end": "2025-03-01", "value": "10",
         "numeric": "10.0", "dims": dims},
        {"concept": "ecd:AwardExrcPrice", "end": "2025-03-01", "value": "12",
         "numeric": "12.0", "dims": dims},
    ]
    row = governance.build_circular_fields(facts)["award_timing"]["awards_close_to_mnpi"][0]
    assert row["exercise_price"] is None


def test_duplicate_facts_count_once():
    """Un fait rendu une fois par tableau où il paraît (doctrine, R35-0) ne fait pas deux lignes."""
    facts = _proxy_facts("TMDX")
    timing = governance.build_circular_fields(facts + facts)["award_timing"]
    assert timing["awards_close_to_mnpi_total"] == 5


def test_close_rows_are_bounded():
    facts = [{"concept": "ecd:AwardTmgPredtrmndFlag", "end": "2025-12-31", "value": "true",
              "numeric": None, "dims": {}}]
    for i in range(governance.MAX_CLOSE_TO_MNPI_ROWS + 5):
        facts.append({"concept": "ecd:AwardsCloseToMnpiDiscIndName", "end": "2025-03-01",
                      "value": f"P{i}", "numeric": None,
                      "dims": {"ecd_IndividualAxis": f"x:P{i:03d}Member"}})
    timing = governance.build_circular_fields(facts)["award_timing"]
    assert len(timing["awards_close_to_mnpi"]) == governance.MAX_CLOSE_TO_MNPI_ROWS
    assert timing["awards_close_to_mnpi_total"] == governance.MAX_CLOSE_TO_MNPI_ROWS + 5


# ---------------------------------------------------------------------------
# Composition des pairs : texte nettoyé, tronqué et dit tronqué
# ---------------------------------------------------------------------------


def test_peer_group_html_is_stripped_eog():
    peers = governance.build_circular_fields(_proxy_facts("EOG"))["peer_group_composition"]
    assert peers["text"].startswith("(g) Value represents the TSR of the Standard & Poor's 500")
    assert "<" not in peers["text"]
    assert peers["truncated"] is False
    assert peers["chars"] == len(peers["text"])


def test_peer_group_long_text_is_truncated_and_says_so():
    long_text = "<p>" + "Peer Co. " * 400 + "</p>"
    facts = [{"concept": "ecd:PeerGroupIssuersFnTextBlock", "end": "2025-12-31",
              "value": long_text, "numeric": None, "dims": {}}]
    peers = governance.build_circular_fields(facts)["peer_group_composition"]
    assert peers["truncated"] is True
    assert len(peers["text"]) <= governance.PEER_TEXT_MAX_CHARS
    assert peers["chars"] > governance.PEER_TEXT_MAX_CHARS


def test_peer_group_absent_is_null():
    block = governance.build_circular_fields([])
    assert block["peer_group_composition"] is None


# ---------------------------------------------------------------------------
# Lecture de l'instance : la forme du DataFrame d'edgartools → les faits
# ---------------------------------------------------------------------------


def test_circular_facts_keeps_only_the_concepts_used_and_reads_dims():
    nan = math.nan
    records = [
        {"concept": "ecd:AwardsCloseToMnpiDiscIndName", "value": "Gerardo Hernandez",
         "numeric_value": nan, "period_start": nan, "period_end": nan,
         "period_instant": "2025-02-24", "dim_ecd_IndividualAxis": "tmdx:GerardoHernandezMember",
         "dim_us-gaap_AwardTypeAxis": nan},
        {"concept": "ecd:AwardExrcPrice", "value": "77.12", "numeric_value": 77.12,
         "period_start": nan, "period_end": nan, "period_instant": "2025-02-24",
         "dim_ecd_IndividualAxis": "tmdx:GerardoHernandezMember", "dim_us-gaap_AwardTypeAxis": nan},
        {"concept": "us-gaap:Revenues", "value": "1", "numeric_value": 1.0,
         "period_start": "2025-01-01", "period_end": "2025-12-31", "period_instant": nan},
        {"concept": "ecd:PeoTotalCompAmt", "value": "1", "numeric_value": 1.0,
         "period_start": "2025-01-01", "period_end": "2025-12-31", "period_instant": nan},
    ]
    facts = governance.circular_facts(records)
    assert [f["concept"] for f in facts] == ["ecd:AwardsCloseToMnpiDiscIndName", "ecd:AwardExrcPrice"]
    assert facts[0]["end"] == "2025-02-24"
    assert facts[0]["dims"] == {"ecd_IndividualAxis": "tmdx:GerardoHernandezMember"}
    assert facts[1]["numeric"] == 77.12
    row = governance.build_circular_fields(
        facts + [{"concept": "ecd:AwardTmgPredtrmndFlag", "end": "2025-12-31",
                  "value": "true", "numeric": None, "dims": {}}]
    )["award_timing"]["awards_close_to_mnpi"][0]
    assert row["exercise_price"] == 77.12


def test_circular_facts_none_stays_none():
    assert governance.circular_facts(None) is None


# ---------------------------------------------------------------------------
# Payload et bloc synchrone
# ---------------------------------------------------------------------------


def test_payload_without_circular_fields_serves_null_blocks():
    payload = governance.build_payload("XOM", proxy=None, unavailable_reason="no_proxy_filed")
    assert payload["insider_trading_policy"] is None
    assert payload["award_timing"] is None
    assert payload["peer_group_composition"] is None
    assert payload["coverage"]["awards_close_to_mnpi_rows"] is None


def test_payload_with_circular_fields_jnj():
    payload = governance.build_payload(
        "jnj", proxy=None, circular=governance.build_circular_fields(_proxy_facts("JNJ"))
    )
    assert payload["insider_trading_policy"]["adopted"] is True
    assert payload["award_timing"]["dates_predetermined"] is True
    assert payload["coverage"]["awards_close_to_mnpi_rows"] == 5


class _Frame:
    def __init__(self, rows):
        self._rows = rows
        self.shape = (len(rows), 0)

    def to_dict(self, orient):
        return list(self._rows)


def _sync_with(monkeypatch, statement):
    import sys

    # D305 : le faux `edgar` n'est pas un paquet, et le code lit ensuite `edgar.proxy`.
    # Le vrai sous-module ne se trouvait que si un test d'avant, dans le même processus,
    # l'avait chargé : seul (ou sous xdist --dist loadfile), ce fichier sortait 3 rouges.
    from edgar.proxy import html_extractor  # noqa: F401 — met le vrai `edgar.proxy` en cache

    module = SimpleNamespace(Company=None, Filing=lambda **kwargs: SimpleNamespace(obj=lambda: statement))
    monkeypatch.setitem(sys.modules, "edgar", module)
    selection = {"form": "DEF 14A", "filed_date": "2026-03-27",
                 "accession_number": "0001104659-26-036125", "cik": 821189,
                 "entity_name": "EOG Resources"}

    class _Limiter:
        def acquire_sync(self):
            pass

    return _fetch_governance_sync("EOG", selection, _Limiter())


def _statement(**fields):
    base = dict(peo_total_comp=None, ceo_pay_ratio=None, pay_vs_performance=None,
                executive_compensation=None, peo_name=None, company_selected_measure=None,
                performance_measures=[], summary_compensation_table=None,
                director_compensation_table=None, voting_proposals=[])
    base.update(fields)
    return SimpleNamespace(**base)


def test_sync_reads_the_circular_from_the_facts_already_loaded(monkeypatch):
    records = [
        {"concept": "ecd:InsiderTrdPoliciesProcAdoptedFlag", "value": "true",
         "numeric_value": None, "period_start": "2025-01-01", "period_end": "2025-12-31",
         "period_instant": None},
        {"concept": "ecd:AwardTmgMnpiCnsdrdFlag", "value": "false", "numeric_value": None,
         "period_start": "2025-01-01", "period_end": "2025-12-31", "period_instant": None},
    ]
    payload = _sync_with(monkeypatch, _statement(_facts_dataframe=_Frame(records)))
    assert payload["insider_trading_policy"] == {"adopted": True}
    assert payload["award_timing"]["mnpi_considered"] is False
    assert payload["award_timing"]["awards_close_to_mnpi_status"] == "none_declared"
    assert "circular_facts" not in payload["counters"]["degraded_fields"]


def test_sync_proxy_without_xbrl_has_nothing_tagged(monkeypatch):
    payload = _sync_with(monkeypatch, _statement(_facts_dataframe=None))
    assert payload["insider_trading_policy"] == {"adopted": None}
    assert payload["award_timing"]["awards_close_to_mnpi_status"] == "not_tagged"


def test_sync_unreadable_facts_degrade_the_block_not_the_response(monkeypatch):
    class _Exploding(SimpleNamespace):
        @property
        def _facts_dataframe(self):
            raise RuntimeError("503 sur une pièce XBRL")

    statement = _Exploding(**_statement().__dict__)
    payload = _sync_with(monkeypatch, statement)
    assert payload["insider_trading_policy"] is None
    assert payload["award_timing"] is None
    assert "circular_facts" in payload["counters"]["degraded_fields"]
    assert payload["proxy"]["accession_number"] == "0001104659-26-036125"
