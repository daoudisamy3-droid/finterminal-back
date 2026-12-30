"""R121-2 — le journal des verdicts (`decision_log`) : la garde et la ligne à écrire.

Logique pure : ni base, ni réseau. `scripts/record_proposal.py` est son seul
écrivain ; il lui donne la proposition validée, le verdict de la porte de
limites et la prévision éventuelle, et écrit la ligne rendue.

## Ce que le journal ajoute aux registres qui existaient

Mesuré avant la première ligne (`docs/phase0/r121-2-decision-log.md`,
`python -m scripts.measure_r121_2_decision_log`) : la proposition gardait
déjà la date, le titre, l'horizon, la conviction et la thèse. La porte de
limites, elle, calculait son verdict, ses raisons et les poids du fonds… et
les AFFICHAIT seulement. Un achat passé en REVIEW ne laissait aucune trace de
pourquoi ; un achat BLOQUÉ n'en laissait aucune du tout. Ce journal garde :

- le verdict de la porte et les règles déclenchées, mot pour mot ;
- l'instantané qui les a produites (état, poids, trésorerie, limites) ;
- la version des règles, empreinte des règles elles-mêmes ;
- la prévision, quand il y en a une : probabilité de battre l'indice de
  référence à l'horizon, fourchette 10-50-90, version du prompt et modèle.
  Aucune n'est produite aujourd'hui : ces colonnes restent `NULL`, jamais
  remplies d'un défaut.

## Pourquoi un BLOCK s'écrit aussi

« Chaque verdict » (fiche P29, phase 0). Un journal qui ne garderait que les
décisions passées ne dirait pas combien ont été tentées : c'est le défaut que
le protocole anti-surapprentissage de P29 existe pour éviter. Comme le refus
de conformité (`fund_refusal`), le blocage s'écrit SANS proposition.

## Ce qui n'y entre pas

Le refus de conformité (il a déjà `fund_refusal`), et les erreurs de saisie
d'une dérogation (`--override-id` sur un EXIT, dérogation inconnue ou qui ne
lève rien) : ce sont des refus de l'outil, pas des verdicts sur le titre.

L'ajout seul est garanti PAR LA BASE (`audit_trail.APPEND_ONLY_TABLES`,
triggers rendus par `python -m scripts.audit_trail_ddl`) ; la table reste hors
de la chaîne d'empreintes pour la raison de `fund_refusal` : une ligne écrite
avant le DDL resterait hors chaîne pour toujours.
"""

from __future__ import annotations

import json
import math
from typing import Any, Mapping, Sequence

from app.services.canonical_json import canonical_sha256
from app.services.fund_compliance import MOTIFS
from app.services.fund_journal import ACTION_EXIT
from app.services.fund_limits import BLOCK, LIMITS

__all__ = [
    "OUTCOMES",
    "OUTCOME_BLOCKED",
    "OUTCOME_WRITTEN",
    "RULES",
    "RULES_VERSION",
    "DecisionLogError",
    "decision_row",
    "validate_forecast",
]


class DecisionLogError(ValueError):
    """Saisie que la garde refuse. Rien n'est écrit, jamais une valeur de repli."""


OUTCOME_WRITTEN = "written"
OUTCOME_BLOCKED = "blocked"
OUTCOMES: tuple[str, ...] = (OUTCOME_WRITTEN, OUTCOME_BLOCKED)

#: Les règles qui jugent une proposition. Leur version est leur EMPREINTE
#: (RFC 8785, `canonical_json`) : un seuil changé par un commit change la
#: version sans que personne ait à penser à l'incrémenter.
RULES: dict[str, Any] = {"limits": dict(LIMITS), "compliance_motifs": list(MOTIFS)}
RULES_VERSION: str = canonical_sha256(RULES)

#: Une proposition qui a passé la porte de conformité (un BUY écrit ou bloqué
#: par les limites l'a forcément passée : `record_proposal` la juge d'abord).
_COMPLIANCE_PASSED = "passed"

_CASH_KEPT = ("capital_eur", "cash_flows_total_eur", "cash_eur", "reconciles")


def _finite(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise DecisionLogError(f"{name} : nombre attendu, reçu {value!r}")
    if not math.isfinite(value):
        raise DecisionLogError(f"{name} : nombre fini attendu, reçu {value!r}")
    return float(value)


def _text(value: Any, name: str) -> str | None:
    if value is None:
        return None
    cleaned = str(value).strip()
    if not cleaned:
        raise DecisionLogError(f"{name} : vide une fois les espaces retirés")
    return cleaned


def validate_forecast(
    *,
    probability: Any = None,
    fan: Sequence[Any] | None = None,
    prompt_version: Any = None,
    model: Any = None,
) -> dict[str, Any]:
    """La prévision qui accompagne un verdict, validée, ou ses six champs à `None`.

    `probability` : probabilité de battre l'indice de référence à l'horizon,
    entre 0 et 1. `fan` : fourchette 10-50-90 du rendement total à l'horizon,
    en POINTS DE POURCENTAGE comme les seuils du comité (-12.0 = -12 %), dans
    l'ordre et complète, ou absente.
    """
    out: dict[str, Any] = {
        "probability": None,
        "p10": None,
        "p50": None,
        "p90": None,
        "prompt_version": _text(prompt_version, "prompt_version"),
        "model": _text(model, "model"),
    }
    if probability is not None:
        p = _finite(probability, "probability")
        if not 0.0 <= p <= 1.0:
            raise DecisionLogError(f"probability {p} : entre 0 et 1")
        out["probability"] = p
    if fan is not None:
        if len(fan) != 3:
            raise DecisionLogError("fourchette : trois valeurs, P10 P50 P90")
        p10, p50, p90 = (_finite(v, n) for v, n in zip(fan, ("p10", "p50", "p90")))
        if not p10 <= p50 <= p90:
            raise DecisionLogError(f"fourchette {p10} {p50} {p90} : P10 ≤ P50 ≤ P90")
        out.update(p10=p10, p50=p50, p90=p90)
    return out


def _snapshot(gate: Mapping[str, Any]) -> dict[str, Any]:
    """Ce qui a produit le verdict. Les flux de trésorerie ne sont PAS recopiés :
    ils se refont depuis les registres du livre (ajout seul ou écrits une fois),
    et les recopier ferait grossir chaque ligne avec le livre."""
    cash = gate.get("cash") or {}
    return {
        "state": gate.get("state"),
        "weights": gate.get("weights"),
        "cash": {name: cash.get(name) for name in _CASH_KEPT},
        "compliance_gate": _COMPLIANCE_PASSED,
        "limits": RULES["limits"],
    }


def _json(value: Any) -> str:
    # Compact et UTF-8 lisible : c'est ce texte que la route resert.
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def decision_row(
    fields: Mapping[str, Any],
    gate: Mapping[str, Any] | None,
    *,
    outcome: str,
    proposal_id: int | None,
    forecast: Mapping[str, Any],
    override_id: int | None = None,
) -> dict[str, Any]:
    """La ligne `decision_log` à écrire. Lève sur toute incohérence.

    `fields` : la proposition validée (`fund_journal.validate_proposal`).
    `gate` : ce que `fund_limits.check_proposal` a rendu, ou `None` quand la
    porte n'a pas été passée (un EXIT). `forecast` : `validate_forecast(...)`.
    """
    if outcome not in OUTCOMES:
        raise DecisionLogError(f"outcome {outcome!r} : {', '.join(OUTCOMES)}")
    if (outcome == OUTCOME_WRITTEN) != (proposal_id is not None):
        raise DecisionLogError(
            "une décision inscrite porte sa proposition, une décision bloquée n'en a pas"
        )
    if gate is None and fields.get("action") != ACTION_EXIT:
        raise DecisionLogError("un BUY passe toujours la porte de limites")
    verdict = gate.get("verdict") if gate is not None else None
    if outcome == OUTCOME_BLOCKED and verdict != BLOCK:
        raise DecisionLogError(f"bloquée par une porte qui rend {verdict!r}")

    return {
        "proposal_id": proposal_id,
        "symbol": fields["symbol"],
        "role": fields["role"],
        "action": fields["action"],
        "horizon_days": fields["horizon_days"],
        "notional_eur": fields["notional_eur"],
        "outcome": outcome,
        "gate_verdict": verdict,
        "rules_triggered": _json(list(gate.get("reasons") or [])) if gate is not None else None,
        "snapshot": _json(_snapshot(gate)) if gate is not None else None,
        "rules_version": RULES_VERSION,
        "override_id": override_id,
        **forecast,
    }
