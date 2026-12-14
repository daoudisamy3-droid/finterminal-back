"""Lot P15-2 (R90) — la porte de conformité avant chaque achat du fonds fictif.

Décision de Daoudi (`#1091`, 2026-12-14) : « Refuse tout achat sur un titre
exclu ou sans statut charia saisi, et logue chaque refus avec le motif (exclu
ou statut_absent) et la date. » Et `#716` (2026-11-29) : exclusion publiée et
statut halal « absent, non conforme ou périmé » ne sont **jamais dérogeables**.
Cette porte passe donc AVANT la porte de limites, et aucune dérogation ne
l'atteint.

Logique pure. Elle ne juge rien : une exclusion est une ligne d'une liste
publiée (`/exclusions/check`), un statut est une saisie humaine
(`/ticker/{s}/halal`). Elle ne lit pas non plus la NATURE du produit : un
contrat à terme ou un indice s'arrête parce qu'aucun statut n'a été saisi pour
lui, pas parce qu'on l'a reconnu comme tel.
"""

from __future__ import annotations

from typing import Any, Mapping

from app.services.halal_status import (
    STATE_EXPIRED,
    STATE_NEVER_VERIFIED,
    VERDICT_COMPLIANT,
    VERDICT_NON_COMPLIANT,
)

#: Les deux motifs nommés par `#1091`.
EXCLU = "exclu"
STATUT_ABSENT = "statut_absent"
#: Les deux autres états de `#716`.
STATUT_NON_CONFORME = "statut_non_conforme"
STATUT_PERIME = "statut_perime"
#: `QUESTIONABLE` : le certificateur n'a pas tranché. Ni conforme ni non
#: conforme, donc refusé sous SON nom — ni `#716` ni `#1091` ne le citent.
STATUT_DOUTEUX = "statut_douteux"
#: On n'a pas pu regarder. Refusé sous un nom à part : « je ne sais pas » ne
#: vaut ni feu vert, ni accusation.
EXCLUSION_NON_VERIFIABLE = "exclusion_non_verifiable"
STATUT_ILLISIBLE = "statut_illisible"

MOTIFS: tuple[str, ...] = (
    EXCLU,
    EXCLUSION_NON_VERIFIABLE,
    STATUT_ABSENT,
    STATUT_NON_CONFORME,
    STATUT_PERIME,
    STATUT_DOUTEUX,
    STATUT_ILLISIBLE,
)


def _exclusion_reasons(
    quote_symbol: str, exclusions: Mapping[str, Any], in_universe: bool
) -> list[dict[str, str]]:
    coverage = exclusions.get("coverage")
    if coverage is None:
        why = exclusions.get("unavailable_reason")
        return [{"motif": EXCLUSION_NON_VERIFIABLE, "detail": f"listes illisibles ({why})"}]

    hits = [line for entry in exclusions["symbols"] for line in entry["memberships"]]
    if hits:
        listed = " ; ".join(
            f"{line['source']} : {line['company_name']} ({line['reason'] or 'motif non publié'}"
            f"{', liste du ' + line['list_date'] if line['list_date'] else ''})"
            for line in hits
        )
        return [{"motif": EXCLU, "detail": listed}]

    if coverage["sources_missing"]:
        missing = ", ".join(coverage["sources_missing"])
        return [{"motif": EXCLUSION_NON_VERIFIABLE, "detail": f"listes jamais lues : {missing}"}]
    if not in_universe:
        # Les listes sont rapprochées DE l'univers : hors de lui, « non exclu »
        # est vrai par construction et ne dit rien.
        return [
            {
                "motif": EXCLUSION_NON_VERIFIABLE,
                "detail": f"{quote_symbol} absent de l'univers, jamais rapproché des listes",
            }
        ]
    return []


def _status_reasons(status: Mapping[str, Any]) -> list[dict[str, str]]:
    state = status["state"]
    if state is None:
        return [
            {
                "motif": STATUT_ILLISIBLE,
                "detail": f"statut charia illisible ({status.get('unavailable_reason')})",
            }
        ]
    if state == STATE_NEVER_VERIFIED:
        return [
            {"motif": STATUT_ABSENT, "detail": f"aucun statut charia saisi pour {status['symbol']}"}
        ]
    reasons = []
    verdict, day = status["verdict"], status["verified_at"]
    if verdict != VERDICT_COMPLIANT:
        motif = STATUT_NON_CONFORME if verdict == VERDICT_NON_COMPLIANT else STATUT_DOUTEUX
        reasons.append({"motif": motif, "detail": f"statut saisi {verdict}, vérifié le {day}"})
    if state == STATE_EXPIRED:
        reasons.append(
            {
                "motif": STATUT_PERIME,
                "detail": f"statut vérifié le {day}, périmé depuis {status['expired_since_days']} j",
            }
        )
    return reasons


def refusal_reasons(
    quote_symbol: str,
    exclusions: Mapping[str, Any],
    status: Mapping[str, Any],
    in_universe: bool,
) -> list[dict[str, str]]:
    """Les raisons de refuser un achat, `[]` quand rien ne s'y oppose.

    `exclusions` : le `data` de `/exclusions/check` sur le symbole de COTATION —
    les listes sont rapprochées de l'univers, qui porte `AIXA.DE` et pas
    `AIXA`. `status` : le `data` de `/ticker/{s}/halal` sur la forme
    portefeuille, celle de la saisie.

    TOUTES les raisons sortent : corriger la première pour découvrir la
    seconde à l'essai suivant serait un refus qui se raconte en deux fois.
    """
    return _exclusion_reasons(quote_symbol, exclusions, in_universe) + _status_reasons(status)
