"""Comité noté — le taux de réussite par agent et par côté (lot 11c-3a).

Rien ici n'écrit, et rien ici ne relit une source de cours : la notation ne
compte que ce que le passage du soir a FIGÉ dans `committee_verdict`.
Décision : `docs/comite-notation.md`.

## Ce qui compte, et ce qui ne compte pas

- **Seule une ligne figée est un solde.** `pending`, `awaiting_pass` et
  `unknown` n'ont pas de verdict ; `unresolved` (série coupée après
  l'échéance) n'est pas un échec de l'agent et ne se fige jamais
  (`committee_verdicts.verdict_row`). Les compter, ce serait noter l'agent
  sur la santé de la source.
- **Une réussite est `claim_holds`, quel que soit le côté.** Le verdict porte
  sur l'AFFIRMATION : le « ≤ −15 % » d'un baissier qui se vérifie est une
  réussite du baissier. Le côté se lit sur la ligne de l'affirmation, jamais
  en réinterprétant le comparateur.
- **25 soldes avant tout chiffre**, le seuil du lot 1
  (`fund_scorecard.MIN_CLOSED_FOR_HIT_RATE`), importé et non recopié : même
  critère (erreur-type d'une proportion ≤ 10 points), même dépôt. En dessous,
  `value` est `null` avec les deux comptes — c'est le « poids nul avant 25
  soldes » de la cellule, sous la forme de `risk_metrics.metric`.
- **L'agent est la chaîne inscrite, telle quelle.** Le registre la prend en
  texte libre (`committee_claims._text`, espaces retirés) ; la regrouper par
  casse ou par synonyme serait décider à la place du registre qui est qui.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from sqlalchemy import select

from app.db.models import CommitteeClaim, CommitteeVerdict
from app.services.committee_claims import SIDES
from app.services.fund_scorecard import MIN_CLOSED_FOR_HIT_RATE
from app.services.risk_metrics import metric

__all__ = [
    "COUNTED_STATE",
    "hit_rate",
    "hit_rates",
    "read_hit_rates",
    "serve_hit_rates",
]

#: Le seul état qui entre dans un taux. Servi dans le payload : un lecteur doit
#: savoir que les lignes `unresolved` n'ont été comptées ni pour ni contre.
COUNTED_STATE = "frozen"

#: La limite que la convention ne lève pas, servie avec chaque taux (11c-3b).
INDEPENDENCE = {
    "assumed": False,
    "note": (
        "Les soldes ne sont pas indépendants : plusieurs affirmations du même "
        "agent sur le même titre et la même échéance se tranchent sur une seule "
        "série. Le seuil de 25 soldes est un plancher, pas une garantie."
    ),
}


def hit_rate(holds: Iterable[bool]) -> dict[str, Any]:
    """Part des affirmations figées qui se sont vérifiées, sous le seuil de 25."""
    verdicts = list(holds)
    n = len(verdicts)
    value = sum(1 for h in verdicts if h is True) / n if n else None
    return metric(value, n, MIN_CLOSED_FOR_HIT_RATE)


def _by_side(rows: list[tuple[str, bool]]) -> dict[str, dict[str, Any]]:
    return {side: hit_rate(h for s, h in rows if s == side) for side in SIDES}


def hit_rates(settled: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """Les taux, pour l'ensemble, par côté, et par agent et par côté. Pur.

    `settled` : une entrée par verdict FIGÉ, avec `agent`, `side` (lus sur
    l'affirmation) et `claim_holds` (lu sur le verdict). Une entrée sans
    verdict booléen ou d'un côté hors `SIDES` lève : le schéma les interdit,
    donc en recevoir une veut dire que l'appelant a mélangé des lignes non
    figées, et un taux calculé dessus serait faux sans le dire.
    """
    rows: list[tuple[str, str, bool]] = []
    for entry in settled:
        holds = entry.get("claim_holds")
        side = entry.get("side")
        if not isinstance(holds, bool):
            raise ValueError(f"claim_holds {holds!r} : seul un verdict figé se compte")
        if side not in SIDES:
            raise ValueError(f"side {side!r} : BULL ou BEAR")
        rows.append((str(entry.get("agent")), side, holds))

    agents = sorted({agent for agent, _, _ in rows})
    by_agent = []
    for agent in agents:
        mine = [(s, h) for a, s, h in rows if a == agent]
        by_agent.append({
            "agent": agent,
            "all": hit_rate(h for _, h in mine),
            "by_side": _by_side(mine),
        })
    return {
        "overall": hit_rate(h for _, _, h in rows),
        "by_side": _by_side([(s, h) for _, s, h in rows]),
        "by_agent": by_agent,
        "convention": {
            "counted_state": COUNTED_STATE,
            "success": "claim_holds",
            "min_settled": MIN_CLOSED_FOR_HIT_RATE,
            "agent_key": "as_recorded",
        },
    }


async def read_hit_rates(session_factory: Any) -> dict[str, Any]:
    """Les taux sur TOUS les verdicts figés. Lève si la base est muette.

    Pas de fenêtre ni de `limit` : un taux sur les 50 dernières lignes ne serait
    pas le taux de l'agent, et la jointure ne lit que deux colonnes de texte et
    un booléen par verdict.
    """
    if session_factory is None:
        raise RuntimeError("DATABASE_URL absente")
    async with session_factory() as session:
        rows = (
            await session.execute(
                select(CommitteeClaim.agent, CommitteeClaim.side, CommitteeVerdict.claim_holds)
                .join(CommitteeVerdict, CommitteeVerdict.claim_id == CommitteeClaim.id)
                .order_by(CommitteeClaim.id)
            )
        ).all()
    return hit_rates(
        {"agent": agent, "side": side, "claim_holds": holds} for agent, side, holds in rows
    )


def serve_hit_rates(
    rates: Mapping[str, Any], *, agent: str | None, limit: int
) -> dict[str, Any]:
    """La forme servie par la route : `by_agent` filtré puis coupé, le reste intact. Pur.

    `overall` et `by_side` restent ceux de TOUS les verdicts figés : ce sont la
    base de comparaison d'un agent, et un filtre qui les changerait servirait
    deux « ensembles » différents sous le même nom. Le filtre `agent` est une
    égalité exacte, comme la clé (`agent_key: as_recorded`).

    La coupe garde d'abord les agents les PLUS soldés (puis l'ordre du nom) :
    couper dans l'ordre alphabétique cacherait l'agent sur lequel il y a le
    plus à dire. Le nombre d'agents n'est pas borné, d'où la coupe — mesuré en
    Phase 0 (`docs/phase0/comite-taux.md`) : ~423 octets par agent au nom de
    40 caractères, 482 agents sous le plafond MCP.
    """
    agents = [a for a in rates["by_agent"] if agent is None or a["agent"] == agent]
    agents.sort(key=lambda a: (-a["all"]["observations"], a["agent"]))
    served = agents[:limit]
    return {
        "overall": rates["overall"],
        "by_side": rates["by_side"],
        "by_agent": served,
        "convention": rates["convention"],
        "independence": INDEPENDENCE,
        "filters": {"agent": agent},
        "window": {
            "limit": limit,
            "agents_returned": len(served),
            "agents_available": len(agents),
            "truncated": len(agents) > len(served),
        },
    }
