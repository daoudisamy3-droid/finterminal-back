"""Phase 0 du lot 11c-2c — combien pèse une ligne servie de la lecture du comité.

    python -m scripts.measure_comite_lecture

La question qu'elle tranche : quel `limit` par défaut, et à quelle longueur
d'argument il cesse de tenir sous le plafond MCP (`PAYLOAD_LIMIT_BYTES`).
L'argument est un texte libre que la garde du lot 11b ne borne pas : c'est
lui, et lui seul, qui fait varier la taille d'une ligne.

Mesuré au format SERVI (doctrine) : JSON compact, `ensure_ascii=False` comme
Starlette, sur l'enveloppe `{"source", "data", "family"}` puis celle du relais
MCP `{"http_status", "body"}`. Les lignes sont construites par
`committee_reading.build_entry` lui-même, sur le cas RIO de la Phase 0 du lot
11a, et les champs texte courts sont portés à des longueurs plausibles hautes
(agent de 40 caractères, notes de 200).

Aucun réseau, aucune base. Écrit `docs/phase0/comite-lecture.json`.
"""

from __future__ import annotations

import json
from pathlib import Path

from app.mcp_server import PAYLOAD_LIMIT_BYTES
from app.services.committee_reading import STATES, build_entry

OUT = Path("docs/phase0/comite-lecture.json")

CLAIM = {
    "id": 123456,
    "recorded_at": "2026-07-31T13:00:00.123456+00:00",
    "symbol": "RIO.L",
    "agent": "comité · baissier · matières premières ·",  # 40 caractères
    "side": "BEAR",
    "variable": "total_return",
    "comparator": "<=",
    "threshold": -15.0,
    "unit": "percent",
    "return_basis": "total",
    "horizon_days": 1826,
    "resolution_tool": "ticker_ohlcv:1day",
    "argument": "",
    "notes": "n" * 200,
}
VERDICT = {
    "id": 123456,
    "claim_id": 123456,
    "frozen_at": "2026-10-30T23:31:02.123456+00:00",
    "rule": "committee_resolution.resolve_total_return",
    "evaluated_at": "maturity_session",
    "base_session": "2026-07-31",
    "base_close": 94.76900482177734,
    "maturity_date": "2026-10-30",
    "end_session": "2026-10-30",
    "end_close": 81.88999938964844,
    "total_return_pct": -13.589887,
    "claim_holds": False,
    "series_source": "yfinance",
    "adjustment_rule": "rebuilt_from_close_and_dividends",
}


def _compact(obj: object) -> int:
    return len(json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def _payload(entries: list[dict]) -> dict:
    data = {
        "entries": entries,
        "counts": {s: 0 for s in STATES},
        "window": {"limit": 500, "rows_returned": len(entries), "rows_available": 99999,
                   "truncated": True},
        "filters": {"symbol": "RIO.L", "agent": CLAIM["agent"], "side": "BEAR"},
        "write_path": {
            "claims": "python -m scripts.record_claim",
            "verdicts": "python -m scripts.resolve_claims (job fund_valuation, 23:30 UTC)",
            "api_or_mcp_write": None,
        },
    }
    return {"http_status": 200, "body": {"source": "committee_claim", "data": data,
                                         "family": "fund"}}


def main() -> int:
    frozen = build_entry(dict(CLAIM), VERDICT)
    waiting = build_entry(dict(CLAIM), None, {"status": "pending",
                                              "reason": "maturity_not_reached",
                                              "base_session": "2026-07-31",
                                              "maturity_date": "2031-07-31"})
    per_entry = {"frozen": _compact(frozen), "pending": _compact(waiting)}
    heaviest = max(per_entry.values())
    envelope = _compact(_payload([]))

    # Un caractère accentué pèse deux octets en UTF-8 : le budget se donne en
    # OCTETS, puis en caractères pour un texte français, au rapport mesuré sur
    # l'argument type ci-dessous.
    sample = ("Le minerai de fer recule depuis trois trimestres ; la demande chinoise "
              "de l'acier ne se redresse pas et le coût de production du concurrent "
              "brésilien baisse. Le dividende ne compense pas une baisse de 15 %.")
    bytes_per_char = len(sample.encode("utf-8")) / len(sample)

    budget = {}
    for limit in (50, 100, 200, 500):
        room = PAYLOAD_LIMIT_BYTES - envelope - limit * (heaviest + 1)  # +1 : la virgule
        budget[str(limit)] = {
            "argument_bytes_per_entry": room // limit,
            "argument_chars_per_entry_fr": int(room / limit / bytes_per_char),
        }

    # Contrôle : à 100 lignes, l'argument au budget tient ; un octet de plus par
    # ligne déborde.
    arg100 = budget["100"]["argument_bytes_per_entry"]
    fits = _compact(_payload([build_entry(dict(CLAIM, argument="a" * arg100), VERDICT)] * 100))
    over = _compact(_payload([build_entry(dict(CLAIM, argument="a" * (arg100 + 1)), VERDICT)] * 100))

    out = {
        "payload_limit_bytes": PAYLOAD_LIMIT_BYTES,
        "envelope_bytes": envelope,
        "entry_bytes_without_argument": per_entry,
        "utf8_bytes_per_char_fr_sample": round(bytes_per_char, 4),
        "argument_budget_by_limit": budget,
        "check_100_at_budget_bytes": fits,
        "check_100_over_budget_bytes": over,
        "check_holds": fits <= PAYLOAD_LIMIT_BYTES < over,
    }
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(out, ensure_ascii=True, indent=2))
    return 0 if out["check_holds"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
