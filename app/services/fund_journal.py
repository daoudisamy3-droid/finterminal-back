"""Journal du portefeuille fictif — la garde de saisie et la séance d'entrée.

Logique pure : ce module n'ouvre aucune base, n'émet aucun appel réseau et ne
connaît aucun prix. Il porte trois choses, et toutes les trois sont des règles
qu'on ne veut pas voir se vérifier en production :

1. **la garde de saisie** (`validate_proposal`) — ce qu'une proposition doit
   porter pour être enregistrable, et ce qu'elle n'a pas le droit de porter ;
2. **la séance d'entrée** (`entry_session`) — la première clôture POSTÉRIEURE à
   la proposition, qui est toute la valeur du journal ;
3. **la taille de la ligne** (`quantity_for`) et **l'état d'une position**
   (`position_status`), dérivé et jamais stocké.

## Pourquoi l'horodatage ne peut pas venir de l'appelant

C'est la décision qui structure tout le lot, mesurée en Phase 0 §6
(`docs/phase0/equipe-fonds.md`) : le serveur MCP n'a **aucun** relais en
écriture sur ses 86 `relay_get`, donc enregistrer une proposition demande soit
une route d'écriture derrière une clé qui part en clair dans le bundle du SPA,
soit une saisie humaine, soit un script local. Les deux premières ruinent la
garantie : une route rendrait le journal falsifiable par quiconque ouvre les
devtools, et une saisie humaine daterait la **transcription** et non la
proposition — « prix d'entrée = première clôture APRÈS la proposition » tombe
avec, et on garderait un journal inattaquable d'une date fausse.

Retenu : un script local, une table en **ajout seul**, et l'horodatage pris sur
le **serveur de base** (`server_default=func.now()`). C'est la seule valeur
qu'un processus qui se juge lui-même ne peut pas choisir — d'où le refus
explicite d'un champ `recorded_at` en entrée, verrouillé par un test.

## Pourquoi `role` est du texte libre et non une énumération

L'équipe du fonds est décrite sur une page qui bouge encore (quatorze postes au
25/10/2026, le quatorzième ajouté le jour même). Figer ses intitulés dans une
`Literal` obligerait à déployer pour renommer un poste, et à migrer une table
peuplée pour en ajouter un. Même raisonnement que `verified_source` dans
`halal_status` : la colonne exige qu'on dise QUI propose, pas qu'on choisisse
dans une liste écrite d'avance. La contrepartie est assumée et visible dans le
scorecard : deux orthographes d'un même poste produisent deux lignes de
notation, ce qui se voit immédiatement plutôt que de se deviner.
"""

from __future__ import annotations

import math
from datetime import date, datetime
from typing import Any, Iterable, Mapping
from zoneinfo import ZoneInfo

from app.services.risk import market_close_local

__all__ = [
    "ACTIONS",
    "ACTION_BUY",
    "ACTION_EXIT",
    "BOOK_CURRENCIES",
    "DEFAULT_NOTIONAL_EUR",
    "MAX_CONVICTION",
    "MAX_HORIZON_DAYS",
    "MIN_CONVICTION",
    "MIN_HORIZON_DAYS",
    "PENDING_REASON_FX_RATE_UNAVAILABLE",
    "PENDING_REASON_FX_UNSUPPORTED",
    "PENDING_REASON_NO_SESSION_YET",
    "PENDING_REASON_PRICE_UNAVAILABLE",
    "REQUIRED_FIELDS",
    "STATUS_CLOSED",
    "STATUS_OPEN",
    "STATUS_PENDING_ENTRY",
    "FundJournalError",
    "entry_session",
    "position_status",
    "quantity_for",
    "validate_proposal",
]


class FundJournalError(ValueError):
    """Saisie refusée, ou état impossible rencontré. Jamais une dégradation."""


# --- Le vocabulaire -------------------------------------------------------------

#: Ouvrir une ligne fictive.
ACTION_BUY = "BUY"
#: Solder une ligne fictive ouverte. **Il n'y a pas de vente à découvert** :
#: l'investisseur est long seulement, et un `SHORT` n'aurait ni sens religieux
#: ni contrepartie dans le reste du dépôt.
ACTION_EXIT = "EXIT"
ACTIONS: tuple[str, ...] = (ACTION_BUY, ACTION_EXIT)

#: Échelle de conviction. Ce n'est pas un agrément : c'est le SIGNAL dont le
#: coefficient d'information mesure le pouvoir de classement, donc il doit
#: vivre sur une échelle bornée et commune à tous les postes.
MIN_CONVICTION = 1.0
MAX_CONVICTION = 5.0

#: Horizon revendiqué, en jours calendaires. Cinq ans de plafond : au-delà,
#: l'horizon dépasse la durée de vie du dispositif qui le juge.
MIN_HORIZON_DAYS = 1
MAX_HORIZON_DAYS = 1826

#: Taille par défaut d'une ligne fictive, en euros. **Une convention du livre,
#: pas une donnée** : elle est écrite dans CHAQUE ligne au moment de la saisie,
#: donc la changer n'altère aucune position déjà prise. Égale pour tous les
#: postes à dessein — un poste qui se noterait sur des lignes deux fois plus
#: grosses aurait un alpha deux fois plus grand sans avoir mieux choisi.
DEFAULT_NOTIONAL_EUR = 1000.0

#: Les devises que le livre fictif sait porter, et c'est exactement
#: `app/routes/portfolio.py::CURRENCIES`. Le dépôt n'a qu'un seul chemin de
#: change (EUR/USD) : accepter une devise de plus reviendrait à appliquer le
#: taux du dollar, en silence, à une monnaie qui n'est pas le dollar. Une
#: proposition sur une ligne en yens ou en pence est donc ENREGISTRÉE — le
#: journal est un journal — et sa position reste en attente d'entrée avec
#: `PENDING_REASON_FX_UNSUPPORTED`. La limite est nommée, pas masquée.
BOOK_CURRENCIES: tuple[str, ...] = ("EUR", "USD")

#: Les trois états d'une position, tous DÉRIVÉS des colonnes.
STATUS_PENDING_ENTRY = "PENDING_ENTRY"
STATUS_OPEN = "OPEN"
STATUS_CLOSED = "CLOSED"

#: Pourquoi une position n'a pas encore d'entrée. Quatre raisons disjointes, et
#: les confondre masquerait un défaut derrière une attente normale.
PENDING_REASON_NO_SESSION_YET = "no_session_after_proposal"
PENDING_REASON_PRICE_UNAVAILABLE = "price_unavailable"
PENDING_REASON_FX_UNSUPPORTED = "fx_unsupported_currency"
#: D240 : devise du livre, mais aucun fixing BCE lu pour la séance d'entrée.
PENDING_REASON_FX_RATE_UNAVAILABLE = "fx_rate_unavailable"

#: Les champs qu'une proposition doit porter. `notional_eur` et `notes` sont
#: optionnels ; tout le reste est obligatoire.
REQUIRED_FIELDS: tuple[str, ...] = (
    "symbol",
    "role",
    "action",
    "conviction",
    "horizon_days",
    "thesis",
)
_OPTIONAL_FIELDS: tuple[str, ...] = ("notional_eur", "notes")

#: Refusé NOMMÉMENT plutôt que simplement inconnu : c'est le champ qu'on
#: ajouterait de bonne foi, et son acceptation viderait le journal de son sens.
_FORBIDDEN_FIELDS: tuple[str, ...] = ("recorded_at", "id")


# --- La garde de saisie ---------------------------------------------------------


def _text(fields: Mapping[str, Any], name: str) -> str:
    raw = fields.get(name)
    if not isinstance(raw, str):
        raise FundJournalError(f"{name} : texte attendu, reçu {type(raw).__name__}")
    value = raw.strip()
    if not value:
        raise FundJournalError(f"{name} : vide une fois les espaces retirés")
    return value


def _number(fields: Mapping[str, Any], name: str) -> float:
    raw = fields.get(name)
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        raise FundJournalError(f"{name} : nombre attendu, reçu {raw!r}")
    value = float(raw)
    if not math.isfinite(value):
        raise FundJournalError(f"{name} : valeur non finie ({raw!r})")
    return value


def validate_proposal(fields: Mapping[str, Any]) -> dict[str, Any]:
    """Les champs d'une proposition enregistrable, ou `FundJournalError`.

    Ne mute jamais son entrée et ne complète jamais un champ obligatoire :
    seuls `notional_eur` (convention du livre) et `notes` (texte libre) ont un
    défaut. Un champ inconnu est REFUSÉ et non ignoré — un champ ignoré en
    silence se lit, du côté de l'appelant, comme un champ pris en compte.
    """
    for name in _FORBIDDEN_FIELDS:
        if name in fields:
            raise FundJournalError(
                f"{name} : interdit en entrée. L'horodatage et l'identifiant "
                "d'une proposition viennent de la base, jamais de l'appelant — "
                "c'est ce qui rend le journal opposable à qui l'écrit."
            )
    unknown = set(fields) - set(REQUIRED_FIELDS) - set(_OPTIONAL_FIELDS)
    if unknown:
        raise FundJournalError(f"champs inconnus : {', '.join(sorted(unknown))}")
    for name in REQUIRED_FIELDS:
        if name not in fields:
            raise FundJournalError(f"{name} : champ obligatoire absent")

    action = _text(fields, "action").upper()
    if action not in ACTIONS:
        raise FundJournalError(
            f"action inconnue {action!r} — attendu {' ou '.join(ACTIONS)}"
        )

    conviction = _number(fields, "conviction")
    if not MIN_CONVICTION <= conviction <= MAX_CONVICTION:
        raise FundJournalError(
            f"conviction {conviction} hors de l'échelle "
            f"[{MIN_CONVICTION}, {MAX_CONVICTION}]"
        )

    horizon_raw = fields.get("horizon_days")
    if isinstance(horizon_raw, bool) or not isinstance(horizon_raw, int):
        raise FundJournalError(f"horizon_days : entier attendu, reçu {horizon_raw!r}")
    if not MIN_HORIZON_DAYS <= horizon_raw <= MAX_HORIZON_DAYS:
        raise FundJournalError(
            f"horizon_days {horizon_raw} hors bornes "
            f"[{MIN_HORIZON_DAYS}, {MAX_HORIZON_DAYS}]"
        )

    notional = (
        DEFAULT_NOTIONAL_EUR
        if fields.get("notional_eur") is None
        else _number(fields, "notional_eur")
    )
    if notional <= 0:
        raise FundJournalError(
            f"notional_eur {notional} : une ligne de zéro euro est invisible et "
            "indiscernable d'une ligne jamais saisie"
        )

    notes_raw = fields.get("notes")
    notes = notes_raw.strip() if isinstance(notes_raw, str) and notes_raw.strip() else None

    return {
        "symbol": _text(fields, "symbol").upper(),
        "role": _text(fields, "role"),
        "action": action,
        "conviction": conviction,
        "horizon_days": horizon_raw,
        "notional_eur": notional,
        "thesis": _text(fields, "thesis"),
        "notes": notes,
    }


# --- La séance d'entrée : la première clôture APRÈS la proposition --------------


def entry_session(
    recorded_at: datetime,
    sessions: Iterable[date],
    timezone_name: str | None = None,
) -> date | None:
    """La première séance de `sessions` dont la clôture suit `recorded_at`.

    `None` quand aucune séance servie ne la suit : la position reste en attente
    d'entrée. **Jamais la dernière séance connue** — une entrée datée AVANT sa
    propre proposition est exactement la connaissance du futur que ce lot
    existe pour interdire, et elle produirait des chiffres flatteurs sans
    qu'aucune garde ne s'en aperçoive.

    Les séances viennent de la SÉRIE DE PRIX, jamais d'un calendrier écrit
    ici : un jour férié se comporte alors comme un week-end sans qu'on ait eu
    à le connaître, et aucune table de fêtes n'est à prolonger chaque année.

    L'heure de clôture vient de `risk.market_close_local`, donc de la table
    mesurée du module risque. Place non tabulée : on saute le jour local de la
    proposition **en entier**, parce qu'on ne sait pas si sa clôture est passée
    — plus tard d'une séance, jamais faux d'un sens.
    """
    if recorded_at.tzinfo is None or recorded_at.utcoffset() is None:
        raise FundJournalError(
            "recorded_at sans fuseau : un instant naïf se lirait en heure locale "
            "de la machine qui valorise, donc la règle de non-connaissance du "
            "futur dépendrait du poste qui la calcule"
        )

    name = timezone_name or "America/New_York"
    try:
        tz = ZoneInfo(name)
    except (KeyError, ValueError) as exc:
        raise FundJournalError(f"fuseau de place inconnu : {name!r}") from exc

    close = market_close_local(name)
    ordered = sorted(sessions)

    if close is None:
        # Clôture non tabulée : la seule borne sûre est le jour local lui-même.
        local_day = recorded_at.astimezone(tz).date()
        for day in ordered:
            if day > local_day:
                return day
        return None

    for day in ordered:
        if datetime.combine(day, close, tzinfo=tz) > recorded_at:
            return day
    return None


# --- Taille de la ligne et état de la position ----------------------------------


def quantity_for(
    notional_eur: float, entry_price: float | None, fx_rate_to_eur: float | None
) -> float | None:
    """Le nombre d'actions fictives : notionnel converti, divisé par le prix.

    `fx_rate_to_eur` est le nombre d'euros que vaut UNE unité de la devise de
    cotation — même convention que `transactions.fx_rate_to_eur`, et 1,0 sur
    une ligne en euros. Un terme manquant ou non strictement positif rend
    `None` et jamais une quantité infinie, nulle ou négative : doctrine
    `null ≠ 0`.

    La quantité est **fractionnaire et ne s'arrondit pas**. Le courtier réel
    exécute des fractions (0,007 action en base), et arrondir ferait du livre
    fictif un livre d'une autre taille que celle annoncée, d'autant plus
    éloignée que le titre est cher.
    """
    if entry_price is None or fx_rate_to_eur is None:
        return None
    if entry_price <= 0 or fx_rate_to_eur <= 0 or notional_eur <= 0:
        return None
    return notional_eur / (entry_price * fx_rate_to_eur)


def position_status(row: Mapping[str, Any]) -> str:
    """L'état d'une position, DÉRIVÉ de ses colonnes et jamais stocké.

    Un `status` écrit en base serait faux dès l'écriture suivante et
    demanderait un travail pour le retourner — même raison que l'état de
    péremption de `halal_status`, dérivé lui aussi.

    Une sortie sans entrée LÈVE au lieu de rendre `CLOSED` : il n'existe pas de
    position soldée qui n'a jamais été ouverte, donc la seule façon d'obtenir
    cette ligne est un défaut de code, et le servir comme un état normal le
    noierait dans le payload.
    """
    entry = row.get("entry_price")
    exit_ = row.get("exit_price")
    if entry is None:
        if exit_ is not None:
            raise FundJournalError(
                "position avec sortie et sans entrée : état impossible, "
                "la ligne a été écrite par un chemin qui n'existe pas"
            )
        return STATUS_PENDING_ENTRY
    return STATUS_OPEN if exit_ is None else STATUS_CLOSED
