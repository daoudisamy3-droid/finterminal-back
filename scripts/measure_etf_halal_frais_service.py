"""R52-1 — le service livré, rejoué contre la SEC et recoupé au tableau de R52-0.

    python -m scripts.measure_etf_halal_frais_service --fetch   # réseau SEC, fige
    python -m scripts.measure_etf_halal_frais_service           # relit le figé

`--fetch` lance `app.services.halal_etf_costs.read_snapshot` avec le vrai
client EDGAR (sans cache Redis), chronomètre la lecture à froid, et fige le
résultat réduit dans `docs/phase0/etf-halal-frais-service.json`. Il exige
`SEC_EDGAR_USER_AGENT` et sort en 3 sans rien écrire si la variable manque ou
si la SEC refuse : une panne ne se lit jamais « frais absents ».

Le recoupement compare, classe par classe, ce que sert le service à ce que la
Phase 0 a lu (`docs/phase0/etf-halal-frais.json`) : frais constatés, frais pour
10 000 $, 1 an publié, et le 1 an de l'indice large rattaché. Sortie 0 si les
onze classes concordent, 1 sinon (les écarts sont nommés).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

DOCS = Path(__file__).resolve().parents[1] / "docs" / "phase0"
PHASE0 = DOCS / "etf-halal-frais.json"
OUT = DOCS / "etf-halal-frais-service.json"


async def _fetch(agent: str) -> dict[str, Any]:
    from app.cache import Cache
    from app.services import halal_etf_costs
    from app.services.edgar import EDGARService

    edgar = EDGARService(user_agent=agent, cache=Cache())  # Cache non connecté : aucun cache
    t0 = time.perf_counter()
    try:
        snapshot = await halal_etf_costs.read_snapshot(edgar)
    finally:
        await edgar.close()
    return {"seconds_cold": round(time.perf_counter() - t0, 2), "snapshot": snapshot}


def _phase0_classes() -> dict[str, dict[str, Any]]:
    out = {}
    for fam in json.loads(PHASE0.read_text(encoding="utf-8"))["families"].values():
        for row in fam["series"]:
            for cls in row["classes"].values():
                out[cls["symbol"]] = cls
    return out


def compare(snapshot: dict[str, Any], phase0: dict[str, dict[str, Any]]) -> list[str]:
    """Les écarts entre le service et la Phase 0, nommés ; vide si tout concorde."""
    gaps = []
    served = {c["symbol"]: c for c in snapshot["classes"]}
    for sym, ref in phase0.items():
        got = served.get(sym)
        if got is None or got["unavailable_reason"]:
            gaps.append(f"{sym}: non servi ({None if got is None else got['unavailable_reason']})")
            continue
        want_ratio = round(float(ref["expense_ratio"]["values"][0]) * 100, 4)
        if got["expense_ratio_pct"] != want_ratio:
            gaps.append(f"{sym}: frais {got['expense_ratio_pct']} contre {want_ratio}")
        if got["expenses_paid_per_10k_usd"] != float(ref["expenses_paid_per_10k"][0]):
            gaps.append(f"{sym}: 10 000 $ {got['expenses_paid_per_10k_usd']} contre {ref['expenses_paid_per_10k'][0]}")
        one = [r for r in got["returns"] if r["horizon"] == "1y"]
        want_one = round(ref["one_year"]["value"] * 100, 4)
        if [r["return_pct"] for r in one] != [want_one]:
            gaps.append(f"{sym}: 1 an {[r['return_pct'] for r in one]} contre {want_one}")
        want_idx = [i for i in ref["index_returns_by_order"] if i["kind"] == "broad" and i["horizon"] == "1y"]
        got_idx = [r for b in got["broad_indexes"] for r in b["returns"] if r["horizon"] == "1y"]
        if [r["return_pct"] for r in got_idx] != [round(i["value"] * 100, 4) for i in want_idx]:
            gaps.append(f"{sym}: indice 1 an {[r['return_pct'] for r in got_idx]} contre "
                        f"{[round(i['value'] * 100, 4) for i in want_idx]}")
    return gaps


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fetch", action="store_true", help="lit la SEC et fige (exige SEC_EDGAR_USER_AGENT)")
    args = ap.parse_args(argv)
    if args.fetch:
        agent = os.environ.get("SEC_EDGAR_USER_AGENT")
        if not agent:
            sys.stdout.write("SEC_EDGAR_USER_AGENT absent : la SEC refuse un client sans contact\n")
            return 3
        try:
            frozen = asyncio.run(_fetch(agent))
        except Exception as exc:  # noqa: BLE001 — tout refus sort en 3, nommé, rien n'est écrit
            sys.stdout.write(f"lecture SEC interrompue ({type(exc).__name__}: {exc}) : rien n'est ecrit\n")
            return 3
        frozen["read_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        OUT.write_text(json.dumps(frozen, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    if not OUT.exists():
        sys.stdout.write("aucun gel : lancer --fetch sur le poste qui porte SEC_EDGAR_USER_AGENT\n")
        return 3
    frozen = json.loads(OUT.read_text(encoding="utf-8"))
    gaps = compare(frozen["snapshot"], _phase0_classes())
    payload = json.dumps(frozen["snapshot"], ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    sys.stdout.write(f"lecture a froid {frozen['seconds_cold']} s ; reduit {len(payload)} octets ; "
                     f"ecarts {len(gaps)}\n")
    for g in gaps:
        sys.stdout.write(f"  {g}\n")
    return 0 if not gaps else 1


if __name__ == "__main__":
    raise SystemExit(main())
