"""Statut halal d'un titre — SAISIE MANUELLE du product owner, relayée telle quelle.

Logique **pure stdlib** : aucun import SQLAlchemy, aucune source externe, aucun
appel réseau, aucun LLM. Elle se teste offline, sans base et sans mock — même
règle que `short_interest` et `thirteenf`. La lecture de la table vit dans
`app/routes/halal.py`, l'écriture dans `scripts/set_halal_status.py`, et ni
l'une ni l'autre ne réimplémente ce qui est ici.

Mesures et arbitrages : `docs/phase0/halal_status_manuel.md`.

Ce que ce module NE fait PAS, et ne doit jamais faire
----------------------------------------------------
**Aucun verdict maison.** Nous ne disposons ni des ratios AAOIFI ni de la
méthodologie complète du certificateur — le rapport détaillé est derrière un
abonnement. Le verdict est saisi par un humain qui l'a lu, et relayé mot pour
mot. Calculer, corriger ou réinterpréter un statut ici transformerait une
saisie en donnée financière, et un chiffre calculé ressemble à un chiffre
mesuré.

Les trois états, et pourquoi ils ne se confondent jamais
--------------------------------------------------------
- `never_verified` — **aucune ligne** en base. On n'a pas regardé.
- `verified`      — une ligne, et sa péremption n'est pas atteinte.
- `expired`       — une ligne, péremption dépassée. **Le verdict est CONSERVÉ.**

Le nuller en péremption détruirait une information que le product owner a
réellement produite, et rendrait `expired` indiscernable de `never_verified`
pour tout consommateur qui teste `verdict is None` en premier. C'est la
doctrine `null ≠ 0` prise dans le bon sens : « je savais il y a 8 mois » n'est
pas « je n'ai jamais su ».

L'état est DÉRIVÉ à la lecture, jamais stocké. Un booléen de péremption écrit
en base serait faux dès le lendemain et demanderait un cron pour le retourner —
un mécanisme de plus, qui tombe en panne en silence, sur la seule donnée dont
tout l'intérêt est de ne pas mentir sur son âge.

Pourquoi aucun `Decimal` ici
----------------------------
La seule arithmétique du module est un comptage de jours. `date - date` rend un
`timedelta` dont `.days` est un entier **exact** : il n'y a ni division, ni
flottant, ni arrondi où un `Decimal` protégerait quoi que ce soit. Aucun ratio
n'est calculé, et aucun ne doit l'être — le seul ratio pertinent (dette sur
capitalisation) appartient au certificateur, pas à nous.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

# --- Le vocabulaire de verdict ----------------------------------------------
#
# TROIS valeurs, et pas quatre. Ce sont exactement les trois OBSERVÉES chez le
# certificateur (cf. `brief_shariah_musaffa.md` §1.2), aucune inventée.
#
# Employer son vocabulaire est une décision de conception, pas de la paresse :
# le jour où l'ingestion automatique s'ouvre, elle remplit la même table sans
# couche de traduction, et on garantit qu'on relaie sans réinterpréter.
VERDICT_COMPLIANT = "COMPLIANT"
VERDICT_NON_COMPLIANT = "NON_COMPLIANT"
VERDICT_QUESTIONABLE = "QUESTIONABLE"

# `QUESTIONABLE` est un verdict à part entière, pas une absence : le
# certificateur a regardé et n'a pas tranché. L'écraser en `NON_COMPLIANT`
# ferait dire au système ce que la source ne dit pas ; l'écraser en
# `COMPLIANT` serait pire.
VERDICTS: tuple[str, ...] = (
    VERDICT_COMPLIANT,
    VERDICT_NON_COMPLIANT,
    VERDICT_QUESTIONABLE,
)

# PAS de valeur `UNKNOWN` / `NOT_RATED` / `PENDING`. Elle rangerait une absence
# à côté de trois faits, et un lecteur qui écrit `verdict != 'COMPLIANT'`
# ramasserait alors des titres dont on ne sait rien — une ignorance transformée
# en accusation. L'absence se représente par l'ABSENCE DE LIGNE, et par rien
# d'autre.

# --- Les trois états ---------------------------------------------------------
STATE_NEVER_VERIFIED = "never_verified"
STATE_VERIFIED = "verified"
STATE_EXPIRED = "expired"

STATES: tuple[str, ...] = (STATE_NEVER_VERIFIED, STATE_VERIFIED, STATE_EXPIRED)

# --- Péremption --------------------------------------------------------------
#
# 90 jours, et la justification est MESURÉE (Phase 0 §5.2), pas conventionnelle.
#
# Le réflexe est de caler la péremption sur les publications de résultats, donc
# sur le trimestre. C'est incomplet : le ratio de dette AAOIFI a la
# CAPITALISATION au dénominateur, donc il bouge à chaque séance, à bilan
# strictement inchangé. Mesuré le 2026-09-07 sur les quatre positions ouvertes,
# `dette / capitalisation` recalculée aux deux extrêmes de prix des 52 dernières
# semaines :
#
#     TMDX  27,85 % aujourd'hui  —  16,06 % au plus haut, 41,69 % au plus bas
#     AIXA   8,78 %              —   4,98 %              , 26,74 %
#     RIO   12,43 %              —  11,40 %              , 20,79 %
#     EOG   10,81 %              —  10,22 %              , 15,45 %
#
# TMDX est donc à 7,7 % de baisse de cours du seuil AAOIFI de 30 %, et a
# parcouru ce seuil dans les deux sens sur douze mois sans qu'une ligne de son
# bilan ait bougé.
#
# 90 jours reste le défaut parce que c'est la cadence à laquelle le NUMÉRATEUR
# est réellement rafraîchi : en dessous, la moitié des re-vérifications
# reliraient le même bilan. Et parce que c'est un coût de 16 vérifications par
# an sur quatre lignes, là où 30 jours en coûterait 48 — sur une tâche
# entièrement manuelle, une cadence que personne ne tient produit un
# portefeuille intégralement périmé, ce qui est pire que 90 jours tenus.
DEFAULT_VALID_FOR_DAYS = 90

# La durée est SURCHARGEABLE PAR LIGNE, et c'est le tableau ci-dessus qui
# l'impose : une ligne à 7,7 % de marge et une ligne à 177 % ne méritent pas la
# même durée. Une constante unique servirait mal les deux extrêmes, et la
# changer demanderait un déploiement pour un arbitrage personnel.
MIN_VALID_FOR_DAYS = 1

# --- Le nom de source --------------------------------------------------------
#
# « Aucune source ne ment sur son nom. » Cette donnée n'est ni FMP, ni yfinance,
# ni un certificateur interrogé en direct : c'est une SAISIE, et le nom doit le
# dire au premier coup d'œil. Un `musaffa` ici laisserait croire à un appel
# sortant qui n'existe pas.
SOURCE_MANUAL_ENTRY = "manual_entry"
FAMILY = "halal_status"

# Servi quand la base elle-même n'a pas pu être lue. Ce n'est PAS un quatrième
# état : les trois états décrivent ce qu'on SAIT, celui-ci dit qu'on n'a pas pu
# REGARDER. Les confondre avec `never_verified` serait exactement la faute que
# ce module existe pour empêcher — « je n'ai pas regardé » n'est pas « j'ai
# regardé et il n'y a rien ».
REASON_STORE_UNREACHABLE = "store_unreachable"


class HalalStatusError(Exception):
    """Saisie refusée : un champ manque, est vide, ou porte une valeur inconnue.

    Levée à la frontière du service, jamais dans une route — la traduction en
    HTTP n'a pas lieu d'être ici, puisque le seul écrivain est un script local.
    """

    def __init__(self, field: str, detail: str) -> None:
        self.field = field
        self.detail = detail
        super().__init__(f"{field} : {detail}")


# --- Dérivation de l'état ----------------------------------------------------


def effective_valid_for_days(raw: int | None) -> int:
    """Durée de péremption réellement appliquée à une ligne.

    `None` retombe sur le défaut. Ce n'est PAS un `null ≠ 0` violé : une ligne
    écrite avant l'existence de la colonne, ou par un chemin qui l'omet, n'a
    pas « une péremption nulle » — elle n'en a pas déclaré, et le défaut du
    dépôt s'applique. La valeur retenue est toujours SERVIE dans le payload,
    donc un lecteur voit laquelle a été appliquée plutôt que de la deviner.
    """
    if raw is None:
        return DEFAULT_VALID_FOR_DAYS
    return raw


def expiry_date(verified_at: date, valid_for_days: int) -> date:
    """Dernier jour où la vérification est encore considérée fraîche, INCLUS.

    Inclus et non exclu : une vérification faite le 1er avec 90 jours de
    validité couvre 90 jours, dont celui de la saisie. Un décalage d'un jour ne
    change rien à la mesure du §5.2, mais il changerait le résultat d'un test
    de bord — donc la borne est nommée plutôt que subie.
    """
    return verified_at + timedelta(days=valid_for_days - 1)


def age_in_days(verified_at: date, today: date) -> int:
    """Nombre de jours écoulés depuis la vérification. Entier exact, jamais un float.

    Peut être négatif si `verified_at` est dans le futur — cas qu'aucune saisie
    valide ne produit (le script le refuse), mais qu'on ne masque pas ici : un
    âge négatif servi tel quel se voit, un âge écrêté à 0 se confond avec une
    vérification du jour.
    """
    return (today - verified_at).days


def derive_state(verified_at: date, valid_for_days: int, today: date) -> str:
    """`verified` tant que la date de péremption n'est pas dépassée, `expired` après.

    Jamais `never_verified` : cet état n'est pas dérivable d'une ligne, il EST
    l'absence de ligne. Le rendre atteignable ici rouvrirait la confusion que
    le module ferme.
    """
    return STATE_VERIFIED if today <= expiry_date(verified_at, valid_for_days) else STATE_EXPIRED


# --- Le payload servi --------------------------------------------------------


def never_verified_payload(symbol: str) -> dict[str, Any]:
    """L'état A : aucune ligne. Tous les champs de vérification à `null`.

    `verdict: null` n'apparaît QUE ici. C'est ce qui rend le test
    `verdict is None` équivalent à `state == "never_verified"` — une propriété
    que la conservation du verdict en péremption garantit, et qu'il ne faut pas
    casser en ajoutant un chemin où le verdict s'efface.
    """
    return {
        "symbol": symbol,
        "state": STATE_NEVER_VERIFIED,
        "verdict": None,
        "verified_source": None,
        "verified_at": None,
        "valid_for_days": None,
        "expires_at": None,
        "age_days": None,
        "expired_since_days": None,
        "isin": None,
        "company": None,
        "notes": None,
    }


def build_payload(symbol: str, row: dict[str, Any] | None, today: date) -> dict[str, Any]:
    """Le payload des trois états, depuis la ligne (ou son absence).

    `row` est le `to_dict()` du modèle, pas l'objet ORM : ce module reste pur, et
    un dict se fabrique dans un test sans base.

    `age_days` est servi dès qu'une ligne existe, périmée ou non — l'âge de la
    donnée est visible par construction, pas seulement quand il devient gênant.
    `expired_since_days` n'apparaît QUE dans l'état `expired`, où il vaut au
    moins 1 : à 0 il se confondrait avec le dernier jour de fraîcheur.
    """
    if row is None:
        return never_verified_payload(symbol)

    verified_at = row["verified_at"]
    valid_for_days = effective_valid_for_days(row.get("valid_for_days"))
    expires_at = expiry_date(verified_at, valid_for_days)
    state = derive_state(verified_at, valid_for_days, today)

    return {
        "symbol": symbol,
        "state": state,
        # CONSERVÉ dans les deux états. Un verdict périmé reste le meilleur
        # fait disponible ; le seul mensonge possible serait de le présenter
        # comme frais, et c'est `state` + `age_days` qui l'en empêchent.
        "verdict": row["verdict"],
        "verified_source": row["verified_source"],
        "verified_at": verified_at.isoformat(),
        "valid_for_days": valid_for_days,
        "expires_at": expires_at.isoformat(),
        "age_days": age_in_days(verified_at, today),
        "expired_since_days": (
            (today - expires_at).days if state == STATE_EXPIRED else None
        ),
        "isin": row.get("isin"),
        "company": row.get("company"),
        "notes": row.get("notes"),
    }


def store_unreachable_payload(symbol: str) -> dict[str, Any]:
    """La base n'a pas répondu : `state` à `null`, et la raison nommée.

    `state: null` n'est pas un quatrième état, c'est l'ABSENCE d'état. Servir
    `never_verified` ici affirmerait qu'on a regardé et que la table est vide
    pour ce symbole, alors qu'on n'a pas pu ouvrir la table du tout.
    """
    payload = never_verified_payload(symbol)
    payload["state"] = None
    payload["unavailable_reason"] = REASON_STORE_UNREACHABLE
    return payload


# --- Validation d'une saisie -------------------------------------------------


def _required_text(value: str | None, field: str) -> str:
    """Texte obligatoire, non vide une fois les espaces retirés.

    Le `strip()` compte : `--source "   "` satisfait un `required=True`
    d'argparse tout en produisant une source vide en base, c'est-à-dire une
    ligne qui affirme un verdict sans dire d'où il vient.
    """
    if value is None:
        raise HalalStatusError(field, "champ obligatoire manquant")
    cleaned = value.strip()
    if not cleaned:
        raise HalalStatusError(field, "champ obligatoire vide")
    return cleaned


def validate_entry(
    symbol: str | None,
    verdict: str | None,
    verified_source: str | None,
    verified_at: date | None,
    valid_for_days: int | None = None,
    isin: str | None = None,
    company: str | None = None,
    notes: str | None = None,
    today: date | None = None,
) -> dict[str, Any]:
    """Valide une saisie et rend les colonnes prêtes à écrire. Lève sinon.

    Aucune écriture, aucun accès base : c'est la garde, pas le geste. Elle est
    testable seule, ce qui est tout l'intérêt — le chemin d'écriture est un
    script local, et un chemin d'écriture sans test est un chemin qui se
    vérifie en production.

    Quatre champs obligatoires : symbole, verdict, source de vérification et
    date. Aucun n'a de défaut raisonnable — un verdict sans source ne dit pas
    d'où il vient, et une date posée d'office ferait de la fraîcheur une
    supposition.
    """
    today = today or date.today()

    clean_symbol = _required_text(symbol, "symbol").upper()

    clean_verdict = _required_text(verdict, "verdict").upper()
    if clean_verdict not in VERDICTS:
        raise HalalStatusError(
            "verdict",
            f"valeur inconnue {clean_verdict!r} — attendu l'un de {', '.join(VERDICTS)}",
        )

    clean_source = _required_text(verified_source, "verified_source")

    if verified_at is None:
        raise HalalStatusError("verified_at", "champ obligatoire manquant")
    if verified_at > today:
        # Une vérification datée du futur rendrait un `age_days` négatif et une
        # fraîcheur imméritée. C'est une faute de frappe, pas une intention.
        raise HalalStatusError(
            "verified_at", f"date dans le futur ({verified_at.isoformat()})"
        )

    days = DEFAULT_VALID_FOR_DAYS if valid_for_days is None else valid_for_days
    if days < MIN_VALID_FOR_DAYS:
        raise HalalStatusError(
            "valid_for_days", f"durée non positive ({days}) — minimum {MIN_VALID_FOR_DAYS}"
        )

    clean_isin: str | None = None
    if isin is not None and isin.strip():
        # Import local : `app.utils.isin` est stdlib pur lui aussi, mais le
        # garder hors des imports de tête maintient ce module autonome pour
        # tout ce qui ne concerne pas l'ISIN.
        from app.utils.isin import is_valid_isin

        candidate = isin.strip().upper()
        if not is_valid_isin(candidate):
            # La clé de contrôle, pas la forme : deux chiffres intervertis
            # passent toutes les autres gardes et n'échouent que là.
            raise HalalStatusError("isin", f"clé de contrôle invalide ({candidate})")
        clean_isin = candidate

    return {
        "symbol": clean_symbol,
        "verdict": clean_verdict,
        "verified_source": clean_source,
        "verified_at": verified_at,
        "valid_for_days": days,
        "isin": clean_isin,
        "company": company.strip() if company and company.strip() else None,
        "notes": notes.strip() if notes and notes.strip() else None,
    }
