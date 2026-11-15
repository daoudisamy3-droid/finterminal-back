"""Tirage du comité noté — la garde de saisie et la pièce (lot 11c-3d-1).

Logique pure, sauf `toss` : ce module n'ouvre aucune base, n'émet aucun appel
réseau et ne connaît aucun prix. Il porte la règle de l'inversion des rôles :
**qui, des deux agents d'une paire, est haussier sur ce titre — et c'est une
pièce qui le dit, pas l'opérateur.**

## Pourquoi un tirage par PAIRE, à ½

Mesuré en Phase 0 (`docs/phase0/comite-tirage.md`) :

- à rôles fixes, la force d'un agent n'est PAS identifiable (2 000 cas sur
  2 000), et à forces égales l'agent haussier marque 63,8 % des points — le
  classement mesurerait la direction du marché sous le nom d'un agent ;
- deux tirages indépendants, un par agent, ne forment une partie (un haussier
  ET un baissier) qu'une fois sur deux (49,8 %) ; une pièce par paire, toujours ;
- p = ½ est le tirage le plus précis à chaque taille mesurée (écart-type de δ̂
  0,237 à 50 tirages, contre 0,285 à ¾).

## Pourquoi la paire est RANGÉE

`agent_a` est le plus petit des deux noms, `agent_b` l'autre : la paire
(Jupiter, Saturne) est la même saisie dans un sens ou dans l'autre, et le
classement (11c-3c-1) la retrouvera sans normaliser. La pièce désigne
`agent_a` sur 0 et `agent_b` sur 1 ; ranger ne change rien à p = ½.

## Pourquoi `secrets`

`random` se rejoue depuis une graine : un tirage qu'on peut prévoir est un
côté qu'on peut choisir. `secrets.randbelow(2)` lit l'aléa du système, et la
méthode s'écrit dans chaque ligne (`method`).
"""

from __future__ import annotations

import secrets
from typing import Any, Mapping

from app.services.committee_claims import SIDE_BEAR, SIDE_BULL
from app.services.fund_journal import MAX_HORIZON_DAYS, MIN_HORIZON_DAYS

__all__ = [
    "MAX_HORIZON_DAYS",
    "METHOD",
    "MIN_HORIZON_DAYS",
    "REQUIRED_FIELDS",
    "SIDE_BEAR",
    "SIDE_BULL",
    "CommitteeDrawError",
    "check_claim_against_draw",
    "draw_row",
    "toss",
    "validate_draw",
]


class CommitteeDrawError(ValueError):
    """Saisie refusée. Jamais une dégradation."""


#: Écrit tel quel dans chaque ligne : la méthode d'une ligne ne change pas si
#: le code change plus tard.
METHOD = "secrets.randbelow(2)"

#: Ce qu'un tirage doit porter. L'horizon est celui que les deux affirmations
#: devront porter (vérifié par `record_claim --draw-id`, lot 11c-3d-2).
REQUIRED_FIELDS: tuple[str, ...] = ("symbol", "agents", "horizon_days")

#: Refusés NOMMÉMENT : l'horodatage et l'identifiant viennent de la base, la
#: pièce et son issue de `toss`. Un opérateur qui fournirait le haussier
#: choisirait son tirage.
_FORBIDDEN_FIELDS: tuple[str, ...] = ("drawn_at", "id", "bull_agent", "method", "coin")


def _text(raw: Any, name: str) -> str:
    if not isinstance(raw, str):
        raise CommitteeDrawError(f"{name} : texte attendu, reçu {type(raw).__name__}")
    value = raw.strip()
    if not value:
        raise CommitteeDrawError(f"{name} : vide une fois les espaces retirés")
    return value


def validate_draw(fields: Mapping[str, Any]) -> dict[str, Any]:
    """La paire rangée d'un tirage inscriptible, ou `CommitteeDrawError`.

    Ne mute jamais son entrée et ne complète jamais un champ. Un champ inconnu
    est REFUSÉ et non ignoré. Ne lance PAS la pièce : une saisie refusée ou un
    `--dry-run` ne doit pas avoir vu tomber un côté.
    """
    for name in _FORBIDDEN_FIELDS:
        if name in fields:
            raise CommitteeDrawError(
                f"{name} : interdit en entrée. L'horodatage et l'identifiant "
                "viennent de la base, le haussier vient de la pièce — jamais de "
                "l'opérateur."
            )
    unknown = set(fields) - set(REQUIRED_FIELDS)
    if unknown:
        raise CommitteeDrawError(f"champs inconnus : {', '.join(sorted(unknown))}")
    for name in REQUIRED_FIELDS:
        if name not in fields:
            raise CommitteeDrawError(f"{name} : champ obligatoire absent")

    raw_agents = fields["agents"]
    if not isinstance(raw_agents, (list, tuple)) or len(raw_agents) != 2:
        raise CommitteeDrawError(
            f"agents : exactement deux agents attendus, reçu {raw_agents!r}"
        )
    # L'agent est la chaîne inscrite, telle quelle (11c-3a §5) : aucune
    # casse repliée, seuls les espaces de bord retirés, comme `validate_claim`.
    first, second = (_text(agent, "agent") for agent in raw_agents)
    if first == second:
        raise CommitteeDrawError(
            f"agents : deux agents distincts attendus, reçu deux fois {first!r} — "
            "un agent contre lui-même n'est pas une partie"
        )

    raw_horizon = fields["horizon_days"]
    if isinstance(raw_horizon, bool) or not isinstance(raw_horizon, int):
        raise CommitteeDrawError(f"horizon_days : entier attendu, reçu {raw_horizon!r}")
    if not MIN_HORIZON_DAYS <= raw_horizon <= MAX_HORIZON_DAYS:
        raise CommitteeDrawError(
            f"horizon_days {raw_horizon} hors bornes "
            f"[{MIN_HORIZON_DAYS}, {MAX_HORIZON_DAYS}]"
        )

    agent_a, agent_b = sorted((first, second))
    return {
        # Forme PORTEFEUILLE, comme `committee_claim.symbol` : la clé que
        # l'affirmation devra porter.
        "symbol": _text(fields["symbol"], "symbol").upper(),
        "agent_a": agent_a,
        "agent_b": agent_b,
        "horizon_days": raw_horizon,
    }


def toss() -> int:
    """La pièce : 0 ou 1, à ½. Le seul appel non pur du module."""
    return secrets.randbelow(2)


def draw_row(pair: Mapping[str, Any], coin: int) -> dict[str, Any]:
    """Les colonnes d'un tirage : la paire rangée, le haussier que `coin` désigne.

    0 désigne `agent_a`, 1 `agent_b` ; toute autre valeur est refusée plutôt
    que lue comme un côté.
    """
    if isinstance(coin, bool) or coin not in (0, 1) or not isinstance(coin, int):
        raise CommitteeDrawError(f"coin : 0 ou 1 attendu, reçu {coin!r}")
    return {
        **pair,
        "bull_agent": pair["agent_a"] if coin == 0 else pair["agent_b"],
        "method": METHOD,
    }


def check_claim_against_draw(claim: Mapping[str, Any], draw: Mapping[str, Any]) -> str:
    """Le côté que le tirage impose à cette affirmation, ou `CommitteeDrawError`.

    `claim` est la sortie de `validate_claim`, `draw` une ligne de
    `committee_draw`. Pur : aucune base. Correspondances exigées (lot 11c-3d-2),
    aucune tolérée à peu près :

    - même titre et même horizon que le tirage — sinon la partie ne se joue pas
      sur la fenêtre que la pièce a désignée ;
    - l'agent est l'un des DEUX de la paire, chaîne inscrite, casse comprise ;
    - le côté est CELUI que la pièce donne à cet agent : `BULL` s'il est
      `bull_agent`, `BEAR` sinon. Une affirmation du mauvais côté serait le
      choix de l'opérateur, pas celui de la pièce.

    Rend le côté attendu, pour que l'appelant écrive la liaison avec lui.
    """
    if claim["symbol"] != draw["symbol"]:
        raise CommitteeDrawError(
            f"symbol {claim['symbol']!r} : le tirage porte {draw['symbol']!r}"
        )
    if claim["horizon_days"] != draw["horizon_days"]:
        raise CommitteeDrawError(
            f"horizon_days {claim['horizon_days']} : le tirage porte {draw['horizon_days']}"
        )
    agent = claim["agent"]
    if agent not in (draw["agent_a"], draw["agent_b"]):
        raise CommitteeDrawError(
            f"agent {agent!r} : n'est pas dans la paire du tirage "
            f"({draw['agent_a']!r}, {draw['agent_b']!r})"
        )
    expected = SIDE_BULL if agent == draw["bull_agent"] else SIDE_BEAR
    if claim["side"] != expected:
        raise CommitteeDrawError(
            f"side {claim['side']} : la pièce a fait de {agent!r} le {expected}"
        )
    return expected
