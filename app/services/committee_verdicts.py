"""Comité noté — la garde qui décide quel verdict se FIGE (lot 11c-2a).

Logique pure : ce module n'ouvre aucune base et n'émet aucun appel réseau. Il
reçoit une affirmation inscrite (`committee_claim`), la résolution que rend
`committee_resolution.resolve_total_return`, et le nom de la série qui l'a
nourrie ; il rend la ligne à écrire dans `committee_verdict`, ou `None`.

## Pourquoi figer un verdict qui se relit

`total_return` se relit exactement (Phase 0 §1) : un verdict calculé demain
vaut celui d'aujourd'hui **tant que la source ne révise pas sa série**. Le
figer rend le verdict OPPOSABLE à l'agent qui a écrit l'affirmation : ce qu'on
lui a compté ne change plus sous lui. Une ligne par affirmation, en ajout seul
— une affirmation tranchée ne se re-tranche pas, et c'est la contrainte
d'unicité de la table qui le garantit, pas le code qui écrit.

## Ce qui se fige, et ce qui ne se fige pas

- **`resolved`** se fige, avec ses deux séances, ses deux clôtures et son
  rendement : de quoi refaire le calcul à la main sans relire la source.
- **`pending`** attend : rien à figer.
- **`unresolved`** (série coupée après l'échéance, 11c-1) **ne se fige PAS.**
  Ce n'est pas une réponse : le figer interdirait de trancher le jour où la
  série revient, et la notation de 11c-3 ne le compte ni pour ni contre. Il
  reste calculé à la lecture, avec sa raison.

## Ce que la garde refuse

Un verdict figé ne se corrige plus, donc la garde refuse tout ce qui ne
correspond pas à SA ligne : une autre variable, un autre comparateur, un autre
seuil, un verdict incohérent avec le rendement qu'il porte. Et la série doit
être nommée — sa source et sa règle d'ajustement, écrites dans la ligne — et
seule la jambe yfinance de `ticker_ohlcv` est acceptée : c'est la seule dont
l'ajustement soit mesuré (`total_return.adjustment_rule_block`).

**Deux règles d'ajustement sont acceptées, et pas trois.** `source_adj_close`
(la série de la source) et `rebuilt_from_close_and_dividends` (les lignes
cotées en sous-unité, pence). La seconde a été MESURÉE au lot 11c-2b
(`docs/phase0/comite-pence.md`) sur RIO.L : mêmes niveaux au bit près entre
les fenêtres `6mo` et `1y` — un coupon antérieur ne touche aucune des deux
séances —, rapport inchangé sous un coupon fictif postérieur à la fin, et
coupon appliqué en pence (clôture brute impliquée 7 525,0000 p la veille du
détachement, là où le défaut de la source donnerait 7 369,8725). L'intraday
(`dividend_unadjusted_close`) n'ajuste aucun dividende, donc n'est pas un
rendement total : il reste refusé.
"""

from __future__ import annotations

import math
from typing import Any, Mapping

from app.services.committee_resolution import RESOLVABLE_VARIABLES
from app.services.total_return import SOURCE_ADJUSTED_RULE, TOTAL_RETURN_RULE

__all__ = [
    "ACCEPTED_ADJUSTMENT_RULES",
    "ACCEPTED_SERIES_SOURCES",
    "RULE",
    "CommitteeVerdictError",
    "verdict_row",
]


class CommitteeVerdictError(ValueError):
    """Résolution que la garde refuse de figer. Jamais un verdict de repli."""


#: La règle qui a tranché, écrite dans chaque ligne : une règle changée plus
#: tard ne réécrit pas le passé, et la ligne dit sous laquelle elle a été jugée.
RULE = "committee_resolution.resolve_total_return"

#: Les séries dont un verdict peut se figer. Cf. la docstring du module.
ACCEPTED_ADJUSTMENT_RULES: tuple[str, ...] = (SOURCE_ADJUSTED_RULE, TOTAL_RETURN_RULE)

#: Les sources dont la série `1day` est un rendement total MESURÉ. La route
#: `ticker_ohlcv` a trois jambes (yfinance, FMP, TwelveData) et elles ne servent
#: pas la même grandeur : TwelveData n'ajuste aucun dividende (mesuré le
#: 2026-09-18), l'ajustement de FMP n'a jamais été mesuré — c'est ce que dit
#: `total_return.adjustment_rule_block`, qui rend `applied: None` hors yfinance.
#: Un verdict tranché sur une jambe de repli serait tranché sur une autre
#: grandeur que celle que l'affirmation vise.
ACCEPTED_SERIES_SOURCES: tuple[str, ...] = ("yfinance",)

#: Le seul état qui se fige.
_FROZEN_STATUS = "resolved"


def _same_threshold(a: Any, b: Any) -> bool:
    try:
        return math.isclose(float(a), float(b), rel_tol=0.0, abs_tol=1e-9)
    except (TypeError, ValueError):
        return False


def verdict_row(
    claim: Mapping[str, Any],
    resolution: Mapping[str, Any],
    *,
    series_source: str | None,
    adjustment_rule: str | None,
) -> dict[str, Any] | None:
    """La ligne `committee_verdict` à écrire, ou `None` si rien ne se fige.

    `claim` : l'affirmation telle que la table la porte (`id` compris).
    `resolution` : ce que `resolve_total_return` a rendu pour ELLE.
    `series_source` : la source qui a servi la série (le `source` de la route).
    `adjustment_rule` : la règle d'ajustement de cette série
    (`total_return.adjustment_rule`).

    Lève `CommitteeVerdictError` sur tout désaccord : un verdict figé à tort
    ne se rattrape pas, une résolution refusée se refait au passage suivant.
    """
    if resolution.get("status") != _FROZEN_STATUS:
        return None

    claim_id = claim.get("id")
    if not isinstance(claim_id, int) or isinstance(claim_id, bool):
        raise CommitteeVerdictError("claim.id : identifiant de la ligne attendu")

    variable = claim.get("variable")
    if variable not in RESOLVABLE_VARIABLES or resolution.get("variable") != variable:
        raise CommitteeVerdictError(
            f"variable : la résolution porte {resolution.get('variable')!r}, "
            f"l'affirmation {variable!r}"
        )
    if resolution.get("return_basis") != claim.get("return_basis"):
        raise CommitteeVerdictError("return_basis : la résolution ne lit pas la même base")
    if resolution.get("comparator") != claim.get("comparator"):
        raise CommitteeVerdictError(
            f"comparator : la résolution porte {resolution.get('comparator')!r}, "
            f"l'affirmation {claim.get('comparator')!r}"
        )
    if not _same_threshold(resolution.get("threshold_pct"), claim.get("threshold")):
        raise CommitteeVerdictError(
            f"seuil : la résolution porte {resolution.get('threshold_pct')!r}, "
            f"l'affirmation {claim.get('threshold')!r}"
        )

    if adjustment_rule not in ACCEPTED_ADJUSTMENT_RULES:
        raise CommitteeVerdictError(
            f"adjustment_rule {adjustment_rule!r} : seules "
            f"{', '.join(ACCEPTED_ADJUSTMENT_RULES)} sont acceptées. L'intraday "
            "n'ajuste aucun dividende, et une règle inconnue n'est pas mesurée."
        )
    if series_source not in ACCEPTED_SERIES_SOURCES:
        raise CommitteeVerdictError(
            f"series_source {series_source!r} : seule la jambe "
            f"{', '.join(ACCEPTED_SERIES_SOURCES)} sert un rendement total mesuré"
        )

    pct = resolution.get("total_return_pct")
    holds = resolution.get("claim_holds")
    if not isinstance(pct, (int, float)) or isinstance(pct, bool) or not math.isfinite(pct):
        raise CommitteeVerdictError("total_return_pct : un verdict tranché porte son rendement")
    if not isinstance(holds, bool):
        raise CommitteeVerdictError("claim_holds : un verdict tranché vaut True ou False")
    threshold = float(claim["threshold"])
    expected = pct >= threshold if claim["comparator"] == ">=" else pct <= threshold
    if holds is not expected:
        raise CommitteeVerdictError(
            f"claim_holds {holds} contredit {pct} {claim['comparator']} {threshold}"
        )

    fields = (
        "evaluated_at", "base_session", "base_close", "maturity_date", "end_session", "end_close"
    )
    missing = [name for name in fields if resolution.get(name) is None]
    if missing:
        raise CommitteeVerdictError(f"résolution incomplète : {', '.join(missing)}")

    return {
        "claim_id": claim_id,
        "rule": RULE,
        "evaluated_at": resolution.get("evaluated_at"),
        "base_session": resolution["base_session"],
        "base_close": float(resolution["base_close"]),
        "maturity_date": resolution["maturity_date"],
        "end_session": resolution["end_session"],
        "end_close": float(resolution["end_close"]),
        "total_return_pct": float(pct),
        "claim_holds": holds,
        "series_source": series_source,
        "adjustment_rule": adjustment_rule,
    }
