"""Phase 0 du lot 11c-3b — combien pèse un agent dans les taux servis du comité.

    python -m scripts.measure_comite_taux

La question qu'elle tranche : la route des taux peut-elle servir TOUS les
agents sans `limit`, sous le plafond MCP (`PAYLOAD_LIMIT_BYTES`) ? Le nombre
d'agents n'est pas borné (l'agent est un texte libre, `committee_claims._text`),
et la longueur de son nom non plus : ce sont les deux seules grandeurs qui font
varier la réponse, puisque `hit_rates` ne sert que des comptes et des taux.

Mesuré au format SERVI (doctrine) : JSON compact, `ensure_ascii=False` comme
Starlette, sur l'enveloppe `{"source", "data", "family"}` puis celle du relais
MCP `{"http_status", "body"}`. Les taux sont calculés par
`committee_scoring.hit_rates` lui-même, au-dessus du seuil de 25 partout (des
`value` flottantes, la forme la plus lourde), sur des verdicts construits pour
la mesure : aucun n'est servi, aucun n'est écrit.

Critère fixé d'avance : une réponse sans `limit` est retenue si 1 000 agents de
40 caractères tiennent sous le plafond. Sinon, une borne.

Aucun réseau, aucune base. Écrit `docs/phase0/comite-taux.json`.
Code de sortie : 0 critère tenu, 2 critère non tenu.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from app.mcp_server import PAYLOAD_LIMIT_BYTES
from app.services.committee_scoring import hit_rates

OUT = Path("docs/phase0/comite-taux.json")
_PER_SIDE = 26  # au-dessus de 25 de chaque côté : chaque niveau sert un flottant
_CRITERION_AGENTS = 1000
_CRITERION_NAME = 40


def _compact(obj: object) -> int:
    return len(json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def _settled(agents: int, name_len: int) -> list[dict]:
    rows = []
    for i in range(agents):
        # Nom porté à `name_len` caractères, l'indice EN TÊTE (sinon la coupe
        # fond des agents distincts en un seul), un accent pour compter l'UTF-8.
        agent = (f"{i:05d}" + "é" * name_len)[:name_len]
        for side in ("BULL", "BEAR"):
            for k in range(_PER_SIDE):
                rows.append({"agent": agent, "side": side, "claim_holds": k % 3 == 0})
    return rows


def _served(agents: int, name_len: int) -> int:
    data = hit_rates(_settled(agents, name_len))
    body = {"source": "committee_verdict", "data": data, "family": "fund"}
    return _compact({"http_status": 200, "body": body})


def main() -> int:
    empty = _served(0, _CRITERION_NAME)
    one = _served(1, _CRITERION_NAME) - empty
    cases = {}
    for agents in (10, 100, 1000):
        for name_len in (10, 40, 200):
            cases[f"{agents}x{name_len}"] = _served(agents, name_len)
    per_agent_40 = (cases["1000x40"] - empty) / 1000
    fits = cases[f"{_CRITERION_AGENTS}x{_CRITERION_NAME}"] <= PAYLOAD_LIMIT_BYTES
    result = {
        "payload_limit_bytes": PAYLOAD_LIMIT_BYTES,
        "envelope_bytes_no_agent": empty,
        "first_agent_bytes_name40": one,
        "mean_bytes_per_agent_name40": round(per_agent_40, 1),
        "agents_that_fit_name40": int((PAYLOAD_LIMIT_BYTES - empty) // per_agent_40),
        "served_bytes": cases,
        "criterion": f"{_CRITERION_AGENTS} agents de {_CRITERION_NAME} car. <= plafond",
        "criterion_holds": fits,
    }
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps(result, ensure_ascii=True, indent=2) + "\n")
    return 0 if fits else 2


if __name__ == "__main__":
    raise SystemExit(main())
