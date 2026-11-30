"""Lot 16-2a — la dérogation à la porte de limites : la demande et l'approbation.

Logique pure : ni base, ni réseau. Les scripts `scripts.request_override` et
`scripts.approve_override` lisent l'horloge de la BASE et lui demandent un
verdict ; ce module ne lit jamais l'heure du poste.

## La décision qui fixe tout (Daoudi, `#716`, 2026-11-29)

1. « Une dérogation lève uniquement un refus de la porte de limites (lot 15).
   Liste d'exclusion et statut halal (absent, non conforme ou périmé) ne sont
   jamais dérogeables. »
2. « L'agent peut demander, jamais approuver. Si la demande vient de Samy,
   l'approbation n'est possible qu'après un délai de réflexion de 24 h
   [À CALIBRER] avec reconfirmation explicite. Toute dérogation est limitée à
   un ticker et un montant max, porte une justification obligatoire et une
   date d'expiration, et est inscrite dans le registre infalsifiable. »

## Deux registres, pas une ligne qu'on complète

Les colonnes listées sur `#716` tiennent toutes, mais sur deux tables : la
demande (`compliance_override`) et son approbation
(`compliance_override_approval`). Une seule ligne dont `approved_by` et
`approved_at` se rempliraient plus tard exigerait un UPDATE — que la piste
d'audit refuse sur un registre (16-1b), et qui n'entrerait pas dans la chaîne
(le trigger ne chaîne que les INSERT). Deux insertions, deux maillons : la
demande et l'approbation sont datées par la base et chaînées chacune.

## La consommation (lot 16-2b)

Une dérogation approuvée lève un BLOCK de la porte de limites, et rien
d'autre : `check_use` refuse quand la porte ne bloque pas (rien à lever),
quand elle bloque aussi pour une raison qui n'est pas une limite, quand le
symbole n'est pas celui de la demande, quand la dérogation n'est pas
approuvée ou a expiré, et quand le cumul des montants déjà levés plus celui-ci
dépasse `max_amount_eur`. Le montant compté est le `notional_eur` de la
proposition, frais hors : c'est la grandeur que la demande nomme (« RIO
1500.00 ») et celle que la porte pèse.

`insufficient_cash` n'est PAS une limite : c'est l'arithmétique du fonds
fictif (on n'achète pas avec de l'argent qu'il n'a pas). Le lever ferait
naître des liquidités négatives, donc une valeur du fonds fausse pour toutes
les propositions suivantes. Il reste non dérogeable.

## Ce que ce module ne garantit pas

Le script d'approbation tourne sur le poste : il ne sait pas QUI le lance.
« L'agent n'approuve jamais » tient par trois choses vérifiables — seul
`samy` est un approbateur admis (CHECK dans la base), la reconfirmation est
retapée à la main, et l'approbation est chaînée avec son instant — pas par une
authentification que le dépôt n'a pas.
"""

from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone
from typing import Any, Mapping

__all__ = [
    "APPROVED_BY",
    "COOLING_OFF",
    "GATES",
    "LIFTABLE_CODES",
    "REQUESTED_BY",
    "STATE_APPROVED",
    "STATE_AWAITING_APPROVAL",
    "STATE_COOLING_OFF",
    "STATE_EXPIRED",
    "ComplianceOverrideError",
    "check_approval",
    "check_use",
    "confirmation_text",
    "override_state",
    "validate_request",
]

REQUESTED_BY: tuple[str, ...] = ("agent", "samy")
# `#716` : « l'agent peut demander, jamais approuver ».
APPROVED_BY: tuple[str, ...] = ("samy",)
# `#716` : la porte de limites seule. L'exclusion publiée et le statut halal
# n'ont pas de valeur ici : ils ne sont pas dérogeables, pas « pas encore ».
GATES: tuple[str, ...] = ("limits",)
# `#716` : 24 h [À CALIBRER], pour une demande de Samy seulement.
COOLING_OFF = timedelta(hours=24)
# Les raisons de BLOCK de `fund_limits.check_proposal` qui sont des LIMITES
# (#714 : 20 % par ligne, 40 % par secteur, dépassées à l'achat ou par la
# hausse des cours). `insufficient_cash` n'y est pas : voir l'en-tête.
LIFTABLE_CODES: tuple[str, ...] = (
    "line_limit",
    "line_over_limit_by_drift",
    "sector_limit",
    "sector_over_limit_by_drift",
)
# Un montant au centime près : 1 500 € levés en 1 000 + 500 ne doivent pas
# échouer sur un reste flottant.
_AMOUNT_TOLERANCE_EUR = 0.005

STATE_COOLING_OFF = "cooling_off"
STATE_AWAITING_APPROVAL = "awaiting_approval"
STATE_APPROVED = "approved"
STATE_EXPIRED = "expired"


class ComplianceOverrideError(ValueError):
    """Une demande ou une approbation refusée ; le message dit pourquoi."""


def _utc(moment: datetime) -> datetime:
    # SQLite rend `CURRENT_TIMESTAMP` sans fuseau, en UTC ; Postgres avec.
    return moment.replace(tzinfo=timezone.utc) if moment.tzinfo is None else moment


def _text(raw: Mapping[str, Any], key: str) -> str:
    value = raw.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ComplianceOverrideError(f"{key} obligatoire et non vide")
    return value.strip()


def validate_request(raw: Mapping[str, Any], now: datetime) -> dict[str, Any]:
    """Les colonnes d'une demande, ou un refus nommé.

    `now` : l'horloge de la base, celle qui posera `requested_at` dans la même
    transaction. Une demande de Samy qui expire avant la fin de son délai de
    réflexion ne pourrait jamais être approuvée : elle est refusée tout de
    suite plutôt que de dormir au registre.
    """
    now = _utc(now)
    requested_by = raw.get("requested_by")
    if requested_by not in REQUESTED_BY:
        raise ComplianceOverrideError(
            f"requested_by doit valoir {' ou '.join(REQUESTED_BY)}, pas {requested_by!r}"
        )
    gate = raw.get("gate_overridden")
    if gate not in GATES:
        raise ComplianceOverrideError(
            f"seule la porte de limites se déroge (#716), pas {gate!r} : une "
            "exclusion publiée se corrige à la source, un statut halal se revalide"
        )
    ticker = _text(raw, "scope_ticker").upper()
    if any(c.isspace() for c in ticker):
        raise ComplianceOverrideError(f"scope_ticker est UN symbole, pas {ticker!r}")
    amount = raw.get("max_amount_eur")
    if (
        isinstance(amount, bool)
        or not isinstance(amount, (int, float))
        or not math.isfinite(amount)
        or amount <= 0
    ):
        raise ComplianceOverrideError(f"max_amount_eur doit être un montant positif, pas {amount!r}")
    reason = _text(raw, "reason")
    expires_at = raw.get("expires_at")
    if not isinstance(expires_at, datetime) or expires_at.tzinfo is None:
        raise ComplianceOverrideError(
            "expires_at obligatoire, avec son fuseau (ex. 2026-12-15T18:00:00+01:00)"
        )
    earliest = now + COOLING_OFF if requested_by == "samy" else now
    if expires_at <= earliest:
        raise ComplianceOverrideError(
            f"expires_at {expires_at.isoformat()} tombe avant "
            + (
                f"la fin du délai de réflexion ({earliest.isoformat()}) : "
                "elle ne pourrait jamais être approuvée"
                if requested_by == "samy"
                else f"l'instant de la demande ({now.isoformat()})"
            )
        )
    return {
        "requested_by": requested_by,
        "scope_ticker": ticker,
        "max_amount_eur": float(amount),
        "gate_overridden": gate,
        "reason": reason,
        "expires_at": expires_at,
    }


def confirmation_text(request: Mapping[str, Any]) -> str:
    """Ce que l'approbateur retape : le symbole et le montant, deux décimales."""
    return f"{request['scope_ticker']} {float(request['max_amount_eur']):.2f}"


def _approvable_from(request: Mapping[str, Any]) -> datetime:
    requested_at = _utc(request["requested_at"])
    return requested_at + COOLING_OFF if request["requested_by"] == "samy" else requested_at


def override_state(
    request: Mapping[str, Any], approval: Mapping[str, Any] | None, now: datetime
) -> str:
    """L'état d'une dérogation à l'instant `now` (horloge de la base).

    L'expiration passe avant tout : une dérogation approuvée puis expirée ne
    lève plus rien.
    """
    now = _utc(now)
    if now >= _utc(request["expires_at"]):
        return STATE_EXPIRED
    if approval is not None:
        return STATE_APPROVED
    if now < _approvable_from(request):
        return STATE_COOLING_OFF
    return STATE_AWAITING_APPROVAL


def check_approval(
    request: Mapping[str, Any],
    approval: Mapping[str, Any] | None,
    approved_by: str,
    confirmation: str,
    now: datetime,
) -> dict[str, Any]:
    """Les colonnes de l'approbation, ou un refus nommé.

    `request` : la ligne de `compliance_override` (avec `id` et `requested_at`
    posé par la base) ; `approval` : son approbation déjà inscrite, ou `None`.
    """
    if approved_by not in APPROVED_BY:
        raise ComplianceOverrideError(
            f"seul {' ou '.join(APPROVED_BY)} approuve (#716), pas {approved_by!r}"
        )
    state = override_state(request, approval, now)
    if state == STATE_EXPIRED:
        raise ComplianceOverrideError(
            f"dérogation #{request['id']} expirée le {_utc(request['expires_at']).isoformat()}"
        )
    if state == STATE_APPROVED:
        raise ComplianceOverrideError(f"dérogation #{request['id']} déjà approuvée")
    if state == STATE_COOLING_OFF:
        remaining = _approvable_from(request) - _utc(now)
        hours = remaining.total_seconds() / 3600
        raise ComplianceOverrideError(
            f"délai de réflexion de {COOLING_OFF.total_seconds() / 3600:.0f} h non écoulé : "
            f"approbation possible à partir du {_approvable_from(request).isoformat()} "
            f"(encore {hours:.1f} h)"
        )
    expected = confirmation_text(request)
    if (confirmation or "").strip() != expected:
        raise ComplianceOverrideError(
            "reconfirmation refusée : retaper le symbole et le montant maximal, "
            "deux décimales (ex. « RIO 1500.00 »)"
        )
    return {
        "override_id": request["id"],
        "approved_by": approved_by,
        "confirmation": expected,
    }


# `fund_limits.BLOCK`, recopié et épinglé par un test : importer `fund_limits`
# ici tirerait `app.services.risk` dans `app.db.models`, qui importe ce module.
_GATE_BLOCK = "BLOCK"


def check_use(
    request: Mapping[str, Any],
    approval: Mapping[str, Any] | None,
    used_eur: float,
    fields: Mapping[str, Any],
    gate: Mapping[str, Any],
    now: datetime,
) -> dict[str, Any]:
    """La dérogation lève-t-elle le BLOCK de cette proposition ? Sinon, pourquoi.

    `used_eur` : la somme des `notional_eur` des propositions déjà inscrites
    sous cette dérogation ; `fields` : la proposition validée ; `gate` : le
    verdict de `fund_limits.check_proposal` sur elle ; `now` : l'horloge de la
    base. Rend les codes levés et le reste disponible après cet achat.
    """
    override_id = request["id"]
    if fields.get("action") != "BUY":
        raise ComplianceOverrideError(
            f"une dérogation lève un achat bloqué, pas un {fields.get('action')!r}"
        )
    if fields["symbol"] != request["scope_ticker"]:
        raise ComplianceOverrideError(
            f"dérogation #{override_id} limitée à {request['scope_ticker']}, "
            f"pas {fields['symbol']}"
        )
    state = override_state(request, approval, now)
    if state != STATE_APPROVED:
        raise ComplianceOverrideError(f"dérogation #{override_id} non utilisable : {state}")
    if gate["verdict"] != _GATE_BLOCK:
        raise ComplianceOverrideError(
            f"la porte rend {gate['verdict']} : rien à lever, relancer sans --override-id"
        )
    blocking = [r["code"] for r in gate["reasons"] if r["verdict"] == _GATE_BLOCK]
    refused = [code for code in blocking if code not in LIFTABLE_CODES]
    if refused:
        raise ComplianceOverrideError(
            f"non dérogeable : {', '.join(refused)} (seules les limites se lèvent, #716)"
        )
    amount = float(fields["notional_eur"])
    ceiling = float(request["max_amount_eur"])
    used_after = float(used_eur) + amount
    if used_after > ceiling + _AMOUNT_TOLERANCE_EUR:
        raise ComplianceOverrideError(
            f"dérogation #{override_id} : {used_eur:.2f} EUR déjà levés + {amount:.2f} "
            f"= {used_after:.2f} EUR, au-delà de son plafond de {ceiling:.2f} EUR"
        )
    return {
        "override_id": override_id,
        "lifted": blocking,
        "used_after_eur": used_after,
        "remaining_eur": max(ceiling - used_after, 0.0),
    }
