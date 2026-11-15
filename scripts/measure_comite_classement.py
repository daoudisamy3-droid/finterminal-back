"""Phase 0 du lot 11c-3c-1c — ce que coûte le classement servi du comité.

    python -m scripts.measure_comite_classement

Deux questions, protocole fixé avant la mesure (`docs/phase0/comite-classement.md`) :

1. la TAILLE servie : 1 000 agents au nom de 40 caractères tiennent-ils sous
   le plafond MCP (`PAYLOAD_LIMIT_BYTES`) ? Sinon, une borne sur `by_agent` ;
2. le TEMPS de `committee_ranking.rank` : tient-il en 1 s à K = 100 agents ?
   Une `limit` ne coupe pas ce calcul : l'échelle commune exige tous les agents.

Monde simulé, graine fixe : forces régulières sur [-0,4 ; +0,4], terme de côté
+0,4, 100 parties par agent (50·K parties), nul une fois sur trois indépendant
de la force, chaîne 0-1-…-(K-1) jouée d'abord pour que le graphe soit connexe.
Rien n'est servi ni écrit en base.

Aucun réseau, aucune base. Écrit `docs/phase0/comite-classement.json`.
Code de sortie : 0 les deux critères tenus, 2 sinon.
"""

from __future__ import annotations

import json
import math
import random
import statistics
import sys
import time
from pathlib import Path

from app.mcp_server import PAYLOAD_LIMIT_BYTES
from app.services.committee_ranking import MIN_GAMES_PER_AGENT, rank

OUT = Path("docs/phase0/comite-classement.json")
_SEED = 20261115
_SIDE = 0.4
_SPREAD = 0.4
_DRAW_RATE = 1 / 3
_CRITERION_AGENTS = 1000
_CRITERION_NAME = 40
_TIME_AGENTS = 100
_TIME_LIMIT_S = 1.0
_REPEATS = 5


def _compact(obj: object) -> int:
    return len(json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def _name(i: int, name_len: int) -> str:
    # L'indice EN TÊTE (sinon la coupe fond des agents distincts), un accent
    # pour compter l'UTF-8 — la construction de `measure_comite_taux`.
    return (f"{i:05d}" + "é" * name_len)[:name_len]


def _games(k: int, name_len: int, seed: int = _SEED) -> list[dict]:
    rng = random.Random(seed)
    theta = [(-_SPREAD + 2 * _SPREAD * i / (k - 1)) if k > 1 else 0.0 for i in range(k)]
    names = [_name(i, name_len) for i in range(k)]
    pairs = [(i, i + 1) for i in range(k - 1)]
    while len(pairs) < MIN_GAMES_PER_AGENT * k // 2:
        a, b = rng.sample(range(k), 2)
        pairs.append((a, b))
    games = []
    for n, (a, b) in enumerate(pairs):
        bull, bear = (a, b) if rng.random() < 0.5 else (b, a)
        if rng.random() < _DRAW_RATE:
            winner = None
        else:
            p = 1 / (1 + math.exp(-(_SIDE + theta[bull] - theta[bear])))
            winner = "BULL" if rng.random() < p else "BEAR"
        games.append({"draw_id": n, "bull": names[bull], "bear": names[bear], "winner": winner})
    return games


def _served(data: dict) -> int:
    body = {"source": "committee_verdict", "data": data, "family": "fund"}
    return _compact({"http_status": 200, "body": body})


def _timed(games: list[dict]) -> tuple[float, dict]:
    times, data = [], {}
    for _ in range(_REPEATS):
        t0 = time.perf_counter()
        data = rank(games)
        times.append(time.perf_counter() - t0)
    return statistics.median(times), data


def main() -> int:
    timing = {}
    for k in (2, 10, 25, 50, 100, 200, 500):
        seconds, data = _timed(_games(k, _CRITERION_NAME))
        timing[str(k)] = {
            "games": data["games"]["played"],
            "decisive": data["games"]["decisive"],
            "seconds_median": round(seconds, 4),
            "fit_reason": data["fit"]["unavailable_reason"],
            "side_advantage": None if data["fit"]["side_advantage"] is None
            else round(data["fit"]["side_advantage"], 3),
        }

    # Taille : `rank` sur 1 000 agents prendrait trop longtemps ici si le temps
    # est cubique ; la taille d'un agent servi ne dépend pas du nombre d'agents,
    # elle se mesure donc par différence sur de petits K et s'extrapole.
    sizes = {}
    for name_len in (10, 40, 200):
        small = _served(rank(_games(10, name_len)))
        large = _served(rank(_games(20, name_len)))
        per_agent = (large - small) / 10
        envelope = small - 10 * per_agent
        sizes[str(name_len)] = {
            "served_bytes_10_agents": small,
            "served_bytes_20_agents": large,
            "bytes_per_agent": round(per_agent, 1),
            "envelope_bytes": round(envelope, 1),
            "bytes_1000_agents": round(envelope + 1000 * per_agent),
            "agents_that_fit": int((PAYLOAD_LIMIT_BYTES - envelope) // per_agent),
        }
    size_holds = sizes[str(_CRITERION_NAME)]["bytes_1000_agents"] <= PAYLOAD_LIMIT_BYTES
    time_holds = timing[str(_TIME_AGENTS)]["seconds_median"] <= _TIME_LIMIT_S
    result = {
        "seed": _SEED,
        "payload_limit_bytes": PAYLOAD_LIMIT_BYTES,
        "timing": timing,
        "sizes_by_name_length": sizes,
        "size_criterion": f"{_CRITERION_AGENTS} agents de {_CRITERION_NAME} car. <= plafond",
        "size_criterion_holds": size_holds,
        "time_criterion": f"rank() a K = {_TIME_AGENTS} <= {_TIME_LIMIT_S} s",
        "time_criterion_holds": time_holds,
    }
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    sys.stdout.write(json.dumps(result, ensure_ascii=True, indent=2) + "\n")
    return 0 if size_holds and time_holds else 2


if __name__ == "__main__":
    raise SystemExit(main())
