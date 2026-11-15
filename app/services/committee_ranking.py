"""Comité noté — le classement des agents par Bradley-Terry (lot 11c-3c-1b).

Rien ici n'écrit, et rien ici ne relit une source de cours : le classement ne
compte que des verdicts FIGÉS (`committee_verdict`) dont l'affirmation est liée
à un tirage (`committee_claim_draw`). Décision : `docs/comite-notation.md`
§11c-3c-1 ; mesures : `docs/phase0/comite-nul.md`.

## Ce qu'est une partie

Un tirage dont les DEUX affirmations, la haussière et la baissière, sont
figées sur la même `base_session` et la même `end_session` (§11c-3c, point 1).
Le tirage garantit le titre et l'horizon ; la fenêtre, non — deux affirmations
inscrites à deux jours d'écart n'ont pas la même séance de base, et le marché
qui les départage n'est alors plus le même. Un tel tirage est compté
(`window_mismatch`), jamais joué. Une affirmation sans tirage ne joue pas
(§11c-3d-2, point 5).

**Victoire** si exactement une des deux affirmations tient : son agent gagne.
**Nul** si les deux tiennent ou aucune.

## Le modèle

P(le haussier gagne | partie décisive) = σ(s + θ_haussier − θ_baissier), ajusté
sur TOUTES les décisives à la fois, sans ordre — pas d'Elo séquentiel.

- **Le nul n'entre pas dans la force** : compté ½ il biaise l'écart de −0,16 à
  −0,18 logit pour 0,40, à toute taille ; sur les seules décisives le biais
  s'éteint (+0,009 à 200 tirages) dans les deux mondes simulés. Les nuls sont
  comptés et servis à part, par agent.
- **`s`, le terme de côté**, absorbe la direction du marché sur la fenêtre :
  le haussier gagne 72 % des décisives à 3 mois sur les titres mesurés. Sans
  lui, un agent qui aurait tiré plus souvent le côté haussier passerait pour
  plus fort.
- **Référence : somme nulle** des forces. Une force se lit contre la moyenne
  des agents classés, jamais dans l'absolu.
- **Graphe connexe exigé** : deux groupes d'agents qui n'ont jamais joué l'un
  contre l'autre n'ont pas d'échelle commune ; une somme nulle les y mettrait
  de force. Tout le classement est alors `null`, nommé.
- **Non identifiable → `null` nommé** : séparation complète (un agent qui a
  tout gagné, ou un côté qui a tout gagné) ou matrice singulière. Jamais une
  force bornée à la main, jamais un repli sur le taux brut.

## Le seuil

**100 parties par agent, décisives ou non**, avant toute force servie : c'est
la taille mesurée pour un signe juste quatre fois sur cinq à δ = 0,4 entre deux
agents (91,4 % et 92,1 % dans les deux mondes, 79,0 % seulement à 50). À deux
agents, chacun joue toutes les parties de la paire : le seuil par agent EST le
seuil par paire de la mesure. À K agents, un agent au-dessus du seuil a au
moins autant de parties qu'à la mesure ; la mesure ne dit rien de plus fin, et
le seuil ne prétend pas le dire. En dessous, la force est ajustée (elle sert
l'échelle des autres) mais `value` est `null` avec les deux comptes, sous la
forme de `risk_metrics.metric`.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from typing import Any

from sqlalchemy import select

from app.db.models import CommitteeClaim, CommitteeClaimDraw, CommitteeVerdict
from app.services.committee_claims import SIDE_BEAR, SIDE_BULL
from app.services.risk_metrics import metric

__all__ = [
    "MIN_GAMES_PER_AGENT",
    "NO_DECISIVE_GAME",
    "NOT_CONNECTED",
    "NOT_IDENTIFIED",
    "TOO_FEW_AGENTS",
    "fit_bradley_terry",
    "games_from_links",
    "rank",
    "read_ranking",
]

#: Parties par agent avant toute force servie (`docs/phase0/comite-nul.md` §3).
MIN_GAMES_PER_AGENT = 100

#: Moins de deux agents dans les décisives : aucune force relative n'existe.
TOO_FEW_AGENTS = "too_few_agents"
#: Le graphe des décisives a plusieurs composantes : pas d'échelle commune.
NOT_CONNECTED = "graph_not_connected"
#: Séparation complète ou matrice singulière : l'estimateur n'existe pas.
NOT_IDENTIFIED = "not_identified"
#: L'agent n'a joué que des nuls : la force ne se lit que sur les décisives.
NO_DECISIVE_GAME = "no_decisive_game"

# Newton sur une vraisemblance logistique concave : 50 itérations suffisent
# largement quand l'estimateur existe. Au-delà de 20 logits (un rapport de
# 5·10⁸ contre 1), c'est une séparation complète qui diverge, pas une force —
# le même garde-fou que la Phase 0 (`scripts/measure_comite_nul._fit_logistic`).
_MAX_ITER = 50
_MAX_ABS = 20.0
_TOL = 1e-10


def games_from_links(links: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """Les parties jouées, et ce qui n'en est pas une. Pur.

    `links` : une entrée par affirmation FIGÉE et liée à un tirage — `draw_id`,
    `side` (celui de la liaison, que la pièce a donné), `agent`, `claim_holds`,
    `base_session`, `end_session`. Deux entrées du même côté pour un tirage
    lèvent : le schéma l'interdit (UNIQUE `draw_id`, `side`), donc en recevoir
    deux veut dire que l'appelant a mélangé ses lignes.
    """
    by_draw: dict[Any, dict[str, Mapping[str, Any]]] = {}
    for link in links:
        side = link.get("side")
        if side not in (SIDE_BULL, SIDE_BEAR):
            raise ValueError(f"side {side!r} : BULL ou BEAR")
        if not isinstance(link.get("claim_holds"), bool):
            raise ValueError(f"claim_holds {link.get('claim_holds')!r} : seul un verdict figé joue")
        sides = by_draw.setdefault(link["draw_id"], {})
        if side in sides:
            raise ValueError(f"tirage {link['draw_id']} : deux affirmations {side}")
        sides[side] = link

    games: list[dict[str, Any]] = []
    one_side = mismatch = 0
    for draw_id in sorted(by_draw):
        sides = by_draw[draw_id]
        if len(sides) < 2:
            one_side += 1
            continue
        bull, bear = sides[SIDE_BULL], sides[SIDE_BEAR]
        if (bull["base_session"], bull["end_session"]) != (bear["base_session"], bear["end_session"]):
            mismatch += 1
            continue
        if bull["claim_holds"] == bear["claim_holds"]:
            winner = None
        else:
            winner = SIDE_BULL if bull["claim_holds"] else SIDE_BEAR
        games.append({
            "draw_id": draw_id,
            "bull": str(bull["agent"]),
            "bear": str(bear["agent"]),
            "winner": winner,
        })
    return {
        "games": games,
        "not_played": {"one_side_frozen": one_side, "window_mismatch": mismatch},
    }


def _solve(m: list[list[float]], v: list[float]) -> list[float] | None:
    """Gauss avec pivot partiel ; None si la matrice est singulière."""
    n = len(v)
    a = [row[:] + [v[i]] for i, row in enumerate(m)]
    scale = max((abs(x) for row in m for x in row), default=0.0) or 1.0
    for c in range(n):
        p = max(range(c, n), key=lambda r: abs(a[r][c]))
        if abs(a[p][c]) <= 1e-10 * scale:
            return None
        a[c], a[p] = a[p], a[c]
        for r in range(c + 1, n):
            f = a[r][c] / a[c][c]
            for k in range(c, n + 1):
                a[r][k] -= f * a[c][k]
    out = [0.0] * n
    for r in range(n - 1, -1, -1):
        out[r] = (a[r][n] - sum(a[r][k] * out[k] for k in range(r + 1, n))) / a[r][r]
    return out


def _components(agents: list[str], pairs: Iterable[tuple[str, str]]) -> int:
    parent = {a: a for a in agents}

    def root(a: str) -> str:
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    for x, y in pairs:
        parent[root(x)] = root(y)
    return len({root(a) for a in agents})


def fit_bradley_terry(
    decisive: list[tuple[str, str, bool]], agents: list[str]
) -> dict[str, Any] | None:
    """(s, θ par agent, erreur-type par agent), ou None si non identifiable. Pur.

    `decisive` : (haussier, baissier, le haussier a gagné). θ sous somme nulle :
    on ajuste θ_1 … θ_{K−1}, et θ_K = −Σ. Les erreurs-types viennent de
    l'inverse de l'information de Fisher au point ajusté, transportées sur θ_K
    par la même contrainte.
    """
    k = len(agents)
    index = {a: i for i, a in enumerate(agents)}
    p = k  # s, puis θ_1 … θ_{K−1}

    def row(bull: str, bear: str) -> list[float]:
        x = [0.0] * p
        x[0] = 1.0
        for agent, sign in ((bull, 1.0), (bear, -1.0)):
            i = index[agent]
            if i < k - 1:
                x[1 + i] += sign
            else:  # θ_K = −Σ θ_i
                for j in range(1, p):
                    x[j] -= sign
        return x

    design = [(row(b, a), 1.0 if won else 0.0) for b, a, won in decisive]
    beta = [0.0] * p
    info: list[list[float]] = []
    converged = False
    for _ in range(_MAX_ITER):
        grad = [0.0] * p
        info = [[0.0] * p for _ in range(p)]
        for x, y in design:
            eta = sum(xi * bi for xi, bi in zip(x, beta))
            prob = 1.0 / (1.0 + math.exp(-eta))
            w = prob * (1.0 - prob)
            for i in range(p):
                if x[i]:
                    grad[i] += (y - prob) * x[i]
                    for j in range(p):
                        if x[j]:
                            info[i][j] += w * x[i] * x[j]
        step = _solve(info, grad)
        if step is None:
            return None
        beta = [b + d for b, d in zip(beta, step)]
        if max(abs(b) for b in beta) > _MAX_ABS:
            return None
        if sum(abs(d) for d in step) < _TOL:
            converged = True
            break
    if not converged:
        return None

    # Covariance : colonnes de l'inverse de l'information, une résolution chacune.
    cov_cols = []
    for j in range(p):
        e = [0.0] * p
        e[j] = 1.0
        col = _solve(info, e)
        if col is None:
            return None
        cov_cols.append(col)
    theta = beta[1:] + [-sum(beta[1:])]
    var = [cov_cols[1 + i][1 + i] for i in range(k - 1)]
    var.append(sum(cov_cols[1 + i][1 + j] for i in range(k - 1) for j in range(k - 1)))
    return {
        "side_advantage": beta[0],
        "side_advantage_se": math.sqrt(cov_cols[0][0]),
        "strength": dict(zip(agents, theta)),
        "strength_se": {a: math.sqrt(max(v, 0.0)) for a, v in zip(agents, var)},
    }


def _strength(value: float | None, se: float | None, games: int) -> dict[str, Any]:
    block = metric(value, games, MIN_GAMES_PER_AGENT)
    block["standard_error"] = se if block["value"] is not None else None
    return block


def rank(games: list[Mapping[str, Any]], not_played: Mapping[str, int] | None = None) -> dict[str, Any]:
    """Le classement servi : forces, comptes par agent, et la raison d'un `null`. Pur."""
    agents = sorted({g["bull"] for g in games} | {g["bear"] for g in games})
    tally = {
        a: {"games": 0, "as_bull": 0, "as_bear": 0, "wins": 0, "losses": 0, "draws": 0}
        for a in agents
    }
    decisive: list[tuple[str, str, bool]] = []
    for g in games:
        bull, bear, winner = g["bull"], g["bear"], g["winner"]
        tally[bull]["games"] += 1
        tally[bear]["games"] += 1
        tally[bull]["as_bull"] += 1
        tally[bear]["as_bear"] += 1
        if winner is None:
            tally[bull]["draws"] += 1
            tally[bear]["draws"] += 1
            continue
        won = winner == SIDE_BULL
        decisive.append((bull, bear, won))
        tally[bull]["wins" if won else "losses"] += 1
        tally[bear]["losses" if won else "wins"] += 1

    ranked = sorted({b for b, _, _ in decisive} | {a for _, a, _ in decisive})
    reason: str | None = None
    fit = None
    components = _components(ranked, ((b, a) for b, a, _ in decisive)) if ranked else 0
    if len(ranked) < 2:
        reason = TOO_FEW_AGENTS
    elif components > 1:
        reason = NOT_CONNECTED
    else:
        fit = fit_bradley_terry(decisive, ranked)
        if fit is None:
            reason = NOT_IDENTIFIED

    by_agent = []
    for a in agents:
        t = tally[a]
        if fit is not None and a in fit["strength"]:
            strength = _strength(fit["strength"][a], fit["strength_se"][a], t["games"])
        else:
            strength = {
                "value": None,
                "unavailable_reason": reason if a in ranked else NO_DECISIVE_GAME,
                "observations": t["games"],
                "observations_required": MIN_GAMES_PER_AGENT,
                "standard_error": None,
            }
        by_agent.append({"agent": a, **t, "decisive": t["wins"] + t["losses"], "strength": strength})

    return {
        "fit": {
            "unavailable_reason": reason,
            "agents_fitted": len(ranked) if fit is not None else 0,
            "components": components,
            "side_advantage": fit["side_advantage"] if fit else None,
            "side_advantage_se": fit["side_advantage_se"] if fit else None,
        },
        "games": {
            "played": len(games),
            "decisive": len(decisive),
            "draws": len(games) - len(decisive),
            "not_played": dict(not_played or {"one_side_frozen": 0, "window_mismatch": 0}),
        },
        "by_agent": by_agent,
        "convention": {
            "model": "bradley_terry_decisive_only",
            "side_term": True,
            "reference": "sum_zero",
            "draws": "counted_apart",
            "min_games_per_agent": MIN_GAMES_PER_AGENT,
            "game": "draw_both_sides_frozen_same_window",
            "agent_key": "as_recorded",
        },
    }


async def read_ranking(session_factory: Any) -> dict[str, Any]:
    """Le classement sur TOUS les verdicts figés liés à un tirage. Lève si la base est muette.

    Pas de fenêtre : une force ajustée sur les dernières parties seulement ne
    serait pas celle de l'agent. La jointure ne lit que six colonnes par
    affirmation liée et figée.
    """
    if session_factory is None:
        raise RuntimeError("DATABASE_URL absente")
    async with session_factory() as session:
        rows = (
            await session.execute(
                select(
                    CommitteeClaimDraw.draw_id,
                    CommitteeClaimDraw.side,
                    CommitteeClaim.agent,
                    CommitteeVerdict.claim_holds,
                    CommitteeVerdict.base_session,
                    CommitteeVerdict.end_session,
                )
                .join(CommitteeClaim, CommitteeClaim.id == CommitteeClaimDraw.claim_id)
                .join(CommitteeVerdict, CommitteeVerdict.claim_id == CommitteeClaimDraw.claim_id)
                .order_by(CommitteeClaimDraw.draw_id, CommitteeClaimDraw.side)
            )
        ).all()
    played = games_from_links(
        {
            "draw_id": draw_id,
            "side": side,
            "agent": agent,
            "claim_holds": holds,
            "base_session": base,
            "end_session": end,
        }
        for draw_id, side, agent, holds, base, end in rows
    )
    return rank(played["games"], played["not_played"])
