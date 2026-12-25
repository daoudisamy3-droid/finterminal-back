"""Registre du comité noté — le catalogue des variables et la garde de saisie.

Logique pure : ce module n'ouvre aucune base, n'émet aucun appel réseau et ne
connaît aucun prix. Il porte la règle qu'on ne veut pas voir se vérifier en
production : **ce qu'une affirmation du haussier ou du baissier doit porter
pour être jugeable plus tard, et ce qu'elle n'a pas le droit de porter.**

Le lot 11 (cellule de l'arborescence) veut que chaque argument devienne une
affirmation falsifiable — variable, seuil, horizon, et l'outil FinTerminal qui
la tranchera — inscrite en ajout seul et résolue par le code à l'échéance. La
mécanique est celle du lot 1 (`fund_journal`), appliquée aux arguments : même
horloge de base, même refus d'un horodatage fourni, même script local comme
seul chemin d'écriture.

## Pourquoi le catalogue n'a qu'une variable OUVERTE

La Phase 0 (`docs/phase0/comite-note.md` §3) a passé en revue huit familles de
variables. Une affirmation n'est inscrite que si le code sait, AUJOURD'HUI, la
trancher sans dépendre du jour où il la relit. Une seule le sait :

- **`total_return`** — le rendement total d'un titre, relu sur la série
  `ticker_ohlcv` `1day` ajustée des dividendes. Le facteur d'ajustement se
  simplifie dans le rapport de deux clôtures : le verdict est le même relu
  demain ou dans un an (§1, verrouillé par un test de la sonde).

Les sept autres sont au catalogue, FERMÉES, chacune avec sa raison mesurée.
Une variable fermée n'est pas « inconnue » : la refuser nommément dit à
l'agent POURQUOI, et quelle reformulation passerait. Deux d'entre elles ne
s'ouvriront jamais (le niveau de cours et le rendement de prix dérivent) ; les
autres attendent un travail nommé — le job de résolution à l'échéance du
lot 11c pour celles qui ne se relisent pas, une règle de lecture pour les
autres. Ouvrir une variable trop tôt inscrirait des affirmations que personne
ne saurait trancher, et le registre perdrait sa raison d'être.

## Le seuil est en POINTS DE POURCENTAGE

`-15` veut dire −15 %, pas −1 500 %. C'est la convention du pre-mortem que la
Phase 0 a mesuré (« la ligne a touché −15 % ») et celle des rendements servis
par le dépôt. Un rendement total est borné à −100 % : un seuil à −100 ou
dessous est une affirmation qui ne peut pas être fausse dans un sens, donc
qui n'affirme rien — refusée.
"""

from __future__ import annotations

import math
from typing import Any, Mapping

from app.services.fund_journal import MAX_HORIZON_DAYS, MIN_HORIZON_DAYS
from app.services import fraction_inputs

__all__ = [
    "CATALOGUE",
    "COMPARATORS",
    "MAX_HORIZON_DAYS",
    "MIN_HORIZON_DAYS",
    "REQUIRED_FIELDS",
    "RETURN_BASIS_TOTAL",
    "SIDES",
    "CommitteeClaimError",
    "validate_claim",
]


class CommitteeClaimError(ValueError):
    """Saisie refusée. Jamais une dégradation."""


#: Le haussier et le baissier. La notation (lot 11c) se fait par AGENT et par
#: côté : l'inversion des rôles exige de savoir de quel côté chaque affirmation
#: a été écrite.
SIDE_BULL = "BULL"
SIDE_BEAR = "BEAR"
SIDES: tuple[str, ...] = (SIDE_BULL, SIDE_BEAR)

#: Deux comparateurs, inclusifs. Un `>` strict contre un `>=` ne se distingue
#: pas sur une série arrondie à la sixième décimale : on ne prétend pas le
#: contraire.
COMPARATORS: tuple[str, ...] = (">=", "<=")

#: La seule base de rendement acceptée. Mesuré en Phase 0 §2 : 23 fenêtres sur
#: 192 changent de côté d'un seuil selon qu'on lit le prix ou le total, dont le
#: « −15 % » de RIO juillet → octobre 2026 (−13,59 % total, −15,37 % prix).
#: Une affirmation qui ne dit pas laquelle se tranche au hasard de la lecture.
RETURN_BASIS_TOTAL = "total"

#: Le catalogue de la Phase 0 §3, une entrée par famille. `open` dit si une
#: affirmation peut être inscrite AUJOURD'HUI ; une entrée fermée porte sa
#: raison, rendue telle quelle à qui la propose.
CATALOGUE: dict[str, dict[str, Any]] = {
    "total_return": {
        "open": True,
        "tool": "ticker_ohlcv",
        "interval": "1day",
        "unit": "percent",
        "return_basis": RETURN_BASIS_TOTAL,
        "resolution": "on_demand",
        "reason": None,
    },
    "price_level": {
        "open": False,
        "tool": "ticker_ohlcv",
        "reason": (
            "un NIVEAU de cours relu plus tard dérive à chaque dividende "
            "(RIO décembre 2024 servi 52,73 $ pour 58,90 $ brut, 10,47 %, "
            "Phase 0 §1). Reformuler en total_return depuis le cours du jour, "
            "qui est connu à l'inscription."
        ),
    },
    "price_return": {
        "open": False,
        "tool": "ticker_ohlcv",
        "reason": (
            "le rendement de PRIX ne se relit qu'en 1hour, sur 730 jours au "
            "plus, et 23 fenêtres sur 192 changent de côté d'un seuil contre "
            "le rendement total (Phase 0 §2). Reformuler en total_return."
        ),
    },
    "price_target": {
        "open": False,
        "tool": "ticker_price_target",
        "reason": (
            "instantané sans date : ne se relit pas après coup. S'ouvrira avec "
            "le job de résolution à l'échéance (lot 11c), qui figera la valeur."
        ),
    },
    "macro_us_series": {
        "open": False,
        "tool": "macro_us_series",
        "reason": (
            "seule la dernière révision est servie, aucun millésime : ne se "
            "relit pas après coup. S'ouvrira avec le job de résolution à "
            "l'échéance (lot 11c)."
        ),
    },
    "eps_consensus": {
        "open": False,
        "tool": "ticker_estimate_revisions",
        "reason": (
            "relisible depuis le 2026-09-06 mais sur le PÉRIMÈTRE du job de "
            "capture seulement (series: [] ailleurs) : l'inscription devrait "
            "lire la base pour savoir si le titre y est. Hors lot 11b."
        ),
    },
    "earnings_surprise": {
        "open": False,
        "tool": "ticker_earnings_surprises",
        "reason": (
            "deux formes de payload sans clé commune selon la source : le "
            "champ qui tranche n'est pas encore fixé. Hors lot 11b."
        ),
    },
    "short_interest": {
        "open": False,
        "tool": "ticker_short_interest",
        "reason": (
            "datée et relisible, mais US seulement et publiée avec 11 à 25 "
            "jours de retard : la règle de l'échéance n'est pas encore écrite. "
            "Hors lot 11b."
        ),
    },
}

#: Ce qu'une affirmation doit porter. `notes` est le seul champ optionnel.
REQUIRED_FIELDS: tuple[str, ...] = (
    "symbol",
    "agent",
    "side",
    "variable",
    "comparator",
    "threshold",
    "horizon_days",
    "return_basis",
    "argument",
)
_OPTIONAL_FIELDS: tuple[str, ...] = ("notes",)

#: Refusés NOMMÉMENT : l'horodatage et l'identifiant viennent de la base, et
#: l'outil de résolution vient du catalogue — un agent qui choisirait l'outil
#: qui le juge choisirait son verdict.
_FORBIDDEN_FIELDS: tuple[str, ...] = ("recorded_at", "id", "resolution_tool")


def _text(fields: Mapping[str, Any], name: str) -> str:
    raw = fields.get(name)
    if not isinstance(raw, str):
        raise CommitteeClaimError(f"{name} : texte attendu, reçu {type(raw).__name__}")
    value = raw.strip()
    if not value:
        raise CommitteeClaimError(f"{name} : vide une fois les espaces retirés")
    return value


def validate_claim(fields: Mapping[str, Any]) -> dict[str, Any]:
    """Les colonnes d'une affirmation inscriptible, ou `CommitteeClaimError`.

    Ne mute jamais son entrée et ne complète jamais un champ obligatoire. Un
    champ inconnu est REFUSÉ et non ignoré. `resolution_tool` est ajouté ici,
    depuis le catalogue, et jamais lu en entrée.
    """
    for name in _FORBIDDEN_FIELDS:
        if name in fields:
            raise CommitteeClaimError(
                f"{name} : interdit en entrée. L'horodatage et l'identifiant "
                "viennent de la base, l'outil qui tranche vient du catalogue — "
                "jamais de l'agent qui affirme."
            )
    unknown = set(fields) - set(REQUIRED_FIELDS) - set(_OPTIONAL_FIELDS)
    if unknown:
        raise CommitteeClaimError(f"champs inconnus : {', '.join(sorted(unknown))}")
    for name in REQUIRED_FIELDS:
        if name not in fields:
            raise CommitteeClaimError(f"{name} : champ obligatoire absent")

    variable = _text(fields, "variable").lower()
    entry = CATALOGUE.get(variable)
    if entry is None:
        raise CommitteeClaimError(
            f"variable hors catalogue {variable!r} — catalogue : "
            f"{', '.join(sorted(CATALOGUE))}"
        )
    if not entry["open"]:
        raise CommitteeClaimError(f"variable {variable!r} fermée : {entry['reason']}")

    basis = _text(fields, "return_basis").lower()
    if basis != entry["return_basis"]:
        raise CommitteeClaimError(
            f"return_basis {basis!r} refusé pour {variable} : seul "
            f"{entry['return_basis']!r} se relit sans dépendre du jour de la "
            "relecture (Phase 0 §2)"
        )

    side = _text(fields, "side").upper()
    if side not in SIDES:
        raise CommitteeClaimError(f"side inconnu {side!r} — attendu {' ou '.join(SIDES)}")

    comparator = _text(fields, "comparator")
    if comparator not in COMPARATORS:
        raise CommitteeClaimError(
            f"comparator inconnu {comparator!r} — attendu {' ou '.join(COMPARATORS)}"
        )

    raw_threshold = fields.get("threshold")
    if isinstance(raw_threshold, bool) or not isinstance(raw_threshold, (int, float)):
        raise CommitteeClaimError(f"threshold : nombre attendu, reçu {raw_threshold!r}")
    threshold = float(raw_threshold)
    if not math.isfinite(threshold):
        raise CommitteeClaimError(f"threshold : valeur non finie ({raw_threshold!r})")
    if threshold <= -100.0:
        raise CommitteeClaimError(
            f"threshold {threshold} : un rendement total ne descend pas sous "
            "-100 %, l'affirmation serait décidée d'avance"
        )
    # D269 : ce seuil est EN POURCENT — 15 vaut 15 %. « 0.15 » s'y lit 0,15 %,
    # un seuil qu'un rendement total franchit presque sûrement, donc une
    # affirmation décidée d'avance EXACTEMENT comme celle que la garde du
    # dessus refuse pour l'autre borne — même motif, autre bout de l'échelle.
    # La faute est SYMÉTRIQUE de celle de /dcf, où « 1 » pour 1 % devient
    # 100 % : deux conventions cohabitent dans le dépôt, et c'est ce qui rend
    # l'ambiguïté réelle plutôt que théorique. Zéro échappe au doute par
    # arithmétique — 0 % et 0,00 sont le même nombre.
    if fraction_inputs.check_percent(threshold) == fraction_inputs.AMBIGUOUS:
        raise CommitteeClaimError(
            fraction_inputs.percent_message("threshold", threshold)
        )

    raw_horizon = fields.get("horizon_days")
    if isinstance(raw_horizon, bool) or not isinstance(raw_horizon, int):
        raise CommitteeClaimError(f"horizon_days : entier attendu, reçu {raw_horizon!r}")
    if not MIN_HORIZON_DAYS <= raw_horizon <= MAX_HORIZON_DAYS:
        raise CommitteeClaimError(
            f"horizon_days {raw_horizon} hors bornes "
            f"[{MIN_HORIZON_DAYS}, {MAX_HORIZON_DAYS}]"
        )

    notes_raw = fields.get("notes")
    notes = notes_raw.strip() if isinstance(notes_raw, str) and notes_raw.strip() else None

    return {
        # Forme PORTEFEUILLE, comme `fund_proposal.symbol` : la clé de jointure
        # du dépôt. La cotation se résout à la résolution, pas ici.
        "symbol": _text(fields, "symbol").upper(),
        "agent": _text(fields, "agent"),
        "side": side,
        "variable": variable,
        "comparator": comparator,
        "threshold": threshold,
        "unit": entry["unit"],
        "return_basis": basis,
        "horizon_days": raw_horizon,
        "resolution_tool": f"{entry['tool']}:{entry['interval']}",
        "argument": _text(fields, "argument"),
        "notes": notes,
    }
