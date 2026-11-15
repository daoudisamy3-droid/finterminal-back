"""Dossier des risques du comité noté — la clé, la garde, la liste figée (lot 11d-1).

Logique pure : ce module n'ouvre aucune base, n'émet aucun appel réseau et ne
connaît aucun prix. Il porte la règle que la cellule du lot 11 demande au
baissier : **apporter un risque absent du dossier du titre**, et c'est le code
qui le vérifie — l'appartenance d'une clé à une liste, aucun jugement de modèle
sur la nouveauté d'un risque.

## Pourquoi la liste se fige au TIRAGE

Mesuré en Phase 0 (`docs/phase0/comite-risques.md` §4.1) : sur les 8 ordres
admissibles du tirage, des deux arguments et d'une inscription, seul le gel au
tirage n'admet **aucune** inscription faite en connaissant le baissier (2 et 3
pour les gels au premier argument et à l'argument baissier). Prix nommé : une
inscription faite entre le tirage et l'argument du baissier ne compte pas pour
ce tirage ; elle compte pour les suivants.

## Pourquoi cette clé

`nfkc_casefold_espaces` (§4.2) : NFKC, `casefold`, espaces internes réduits à
un. 48 retapes sur 48 reconnues, 0 paire minimale fusionnée — `exact` n'en
reconnaît que 3, retirer les accents fusionne `marché` et `marche`. Limite
nommée : l'apostrophe typographique reste distincte de l'apostrophe droite.

La clé s'écrit **par ligne**, à côté de l'étiquette et du nom du comparateur :
changer de comparateur plus tard ne réécrit pas le passé, et une clé d'un autre
comparateur est refusée plutôt que comparée.
"""

from __future__ import annotations

import unicodedata
from datetime import datetime
from typing import Any, Iterable, Mapping

__all__ = [
    "COMPARATOR",
    "REQUIRED_FIELDS",
    "CommitteeRiskError",
    "check_new_risk",
    "claim_risk",
    "frozen_risks",
    "label_key",
    "validate_risk",
]


class CommitteeRiskError(ValueError):
    """Saisie refusée. Jamais une dégradation."""


#: Écrit tel quel dans chaque ligne, comme `committee_draws.METHOD`.
COMPARATOR = "nfkc_casefold_espaces"

REQUIRED_FIELDS: tuple[str, ...] = ("symbol", "label")

#: Refusés NOMMÉMENT : l'horodatage et l'identifiant viennent de la base, la
#: clé et son comparateur de `label_key`. Une clé fournie par l'opérateur
#: pourrait ne pas être celle de l'étiquette qu'elle accompagne.
_FORBIDDEN_FIELDS: tuple[str, ...] = ("recorded_at", "id", "label_key", "comparator")


def label_key(label: str) -> str:
    """La clé de comparaison d'une étiquette : NFKC, `casefold`, espaces réduits."""
    return " ".join(unicodedata.normalize("NFKC", label).casefold().split())


def _text(raw: Any, name: str) -> str:
    if not isinstance(raw, str):
        raise CommitteeRiskError(f"{name} : texte attendu, reçu {type(raw).__name__}")
    value = raw.strip()
    if not value:
        raise CommitteeRiskError(f"{name} : vide une fois les espaces retirés")
    return value


def _keyed(label: Any) -> dict[str, str]:
    text = _text(label, "label")
    return {"label": text, "label_key": label_key(text), "comparator": COMPARATOR}


def validate_risk(fields: Mapping[str, Any]) -> dict[str, Any]:
    """Les colonnes d'une inscription au dossier, ou `CommitteeRiskError`.

    Ne mute jamais son entrée et ne complète jamais un champ. Un champ inconnu
    est REFUSÉ et non ignoré. L'étiquette est gardée telle que saisie, espaces
    de bord retirés comme l'argument d'une affirmation ; la clé la replie.
    """
    for name in _FORBIDDEN_FIELDS:
        if name in fields:
            raise CommitteeRiskError(
                f"{name} : interdit en entrée. L'horodatage et l'identifiant "
                "viennent de la base, la clé est calculée depuis l'étiquette."
            )
    unknown = set(fields) - set(REQUIRED_FIELDS)
    if unknown:
        raise CommitteeRiskError(f"champs inconnus : {', '.join(sorted(unknown))}")
    for name in REQUIRED_FIELDS:
        if name not in fields:
            raise CommitteeRiskError(f"{name} : champ obligatoire absent")
    return {
        # Forme PORTEFEUILLE, comme `committee_draw.symbol` : le dossier est
        # celui du titre que le tirage porte (Phase 0 §5.1).
        "symbol": _text(fields["symbol"], "symbol").upper(),
        **_keyed(fields["label"]),
    }


def frozen_risks(
    rows: Iterable[Mapping[str, Any]], *, symbol: str, drawn_at: datetime
) -> list[Mapping[str, Any]]:
    """La liste qui juge le baissier d'un tirage : les inscriptions du titre
    STRICTEMENT antérieures à `drawn_at`, rangées par inscription.

    `rows` sont des lignes de `committee_risk` (`recorded_at`, `symbol`, …).
    Deux horloges de la même base (Phase 0 §5.2). Un dossier vide rend `[]`,
    jamais `None` : tout risque y est neuf (§5.4).
    """
    frozen = []
    for row in rows:
        if row["symbol"] != symbol:
            continue
        recorded_at = row["recorded_at"]
        if (recorded_at.tzinfo is None) != (drawn_at.tzinfo is None):
            raise CommitteeRiskError(
                f"recorded_at {recorded_at.isoformat()} et drawn_at "
                f"{drawn_at.isoformat()} : l'un porte un fuseau, l'autre non"
            )
        if recorded_at < drawn_at:
            frozen.append(row)
    return sorted(frozen, key=lambda r: (r["recorded_at"], r.get("id") or 0))


def check_new_risk(label: Any, frozen: Iterable[Mapping[str, Any]]) -> dict[str, str]:
    """L'étiquette, sa clé et son comparateur si le risque est NEUF, sinon
    `CommitteeRiskError` qui nomme la ligne du dossier qui le porte déjà.

    `frozen` est la sortie de `frozen_risks`. Pur : aucune base.
    """
    candidate = _keyed(label)
    for row in frozen:
        if row["comparator"] != COMPARATOR:
            raise CommitteeRiskError(
                f"risque #{row.get('id')} : clé écrite par le comparateur "
                f"{row['comparator']!r}, pas {COMPARATOR!r} — aucune règle ne "
                "les compare"
            )
        if row["label_key"] == candidate["label_key"]:
            raise CommitteeRiskError(
                f"label {candidate['label']!r} : déjà au dossier du titre avant "
                f"le tirage (risque #{row.get('id')}, {row['label']!r})"
            )
    return candidate


def claim_risk(
    side: str, label: Any, frozen: Iterable[Mapping[str, Any]]
) -> dict[str, str] | None:
    """La règle du baissier d'un tirage (lot 11d-2) : les colonnes de sa liaison
    `committee_claim_risk`, `None` pour le haussier, ou `CommitteeRiskError`.

    `side` est celui que la PIÈCE a donné (`check_claim_against_draw`), `frozen`
    la sortie de `frozen_risks` au `drawn_at` du tirage. Le baissier APPORTE un
    risque — la cellule du lot 11 l'exige, un baissier sans risque jouerait la
    partie sans la règle ; le haussier n'en apporte pas, un risque de sa part
    serait compté à un côté qui n'en a pas la charge.
    """
    if side == "BULL":
        if label is not None:
            raise CommitteeRiskError(
                "new-risk : seul le baissier d'un tirage apporte un risque, "
                "la pièce a fait de cet agent le haussier"
            )
        return None
    if side != "BEAR":
        raise CommitteeRiskError(f"side {side!r} : BULL ou BEAR attendu")
    if label is None:
        raise CommitteeRiskError(
            "new-risk : le baissier d'un tirage apporte un risque absent du "
            "dossier du titre, et ici aucun n'est donné"
        )
    return check_new_risk(label, frozen)
