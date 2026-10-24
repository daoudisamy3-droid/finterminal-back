"""Dépôts de propriété SEC : blocs >5 % (13D/13G) et préavis de vente (Form 144).

Logique PURE stdlib : classification des formulaires, coercition des valeurs,
choix du détenteur, assemblage des lignes. Aucun réseau, aucun edgartools ici —
le bloc synchrone qui touche la SEC vit dans `app/services/edgar.py`.

Aucun signal, aucun verdict. Cette couche sert de la donnée structurée et datée,
telle que déposée.

Deux ères, deux qualités — le point structurant
-----------------------------------------------
La SEC a renommé ces formulaires fin 2024 : `SC 13D`/`SC 13G` sont devenus
`SCHEDULE 13D`/`SCHEDULE 13G`, avec passage à un XML structuré. Filtrer sur
`SC 13` — le réflexe naturel — ne renvoie plus rien après novembre 2024. Les
deux jeux de noms sont donc interrogés.

Mesuré sur un panel de 15 émetteurs (120 dépôts, 100 % parsés) :

| ère                        | percent_of_class | aggregate | parse p90 |
|----------------------------|------------------|-----------|-----------|
| SCHEDULE 13* (XML, ~7 Ko)  | 88 %             | 88 %      |  0,28 s   |
| SC 13* (legacy, HTML)      | **0 %**          | **0 %**   | **10,3 s**|

D'où la règle : **jamais de `.obj()` sur un dépôt legacy.** Le parse coûte
jusqu'à 13 s (documents de 600 Ko à 2,5 Mo) et ne rapporte aucun chiffre —
uniquement le nom du déposant, que l'en-tête donne en 0,02 s.

Piège du zéro menteur
---------------------
Sur un dépôt legacy, edgartools renvoie `percent_of_class=0.0` et
`aggregate_amount=0`, pas `None`. Berkshire Hathaway ne détient pas 0 %
d'Apple : ces zéros sont l'absence de donnée, et doivent devenir `None`
(doctrine `null ≠ 0` du projet).
"""

from __future__ import annotations

import logging
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Iterable

logger = logging.getLogger(__name__)

# Nouveaux noms (post-novembre 2024, XML structuré) et noms légataires.
BLOCK_FORMS_STRUCTURED = (
    "SCHEDULE 13D",
    "SCHEDULE 13D/A",
    "SCHEDULE 13G",
    "SCHEDULE 13G/A",
)
BLOCK_FORMS_LEGACY = ("SC 13D", "SC 13D/A", "SC 13G", "SC 13G/A")
BLOCK_FORMS = BLOCK_FORMS_STRUCTURED + BLOCK_FORMS_LEGACY
FORM_144 = "144"

# Nombre de dépôts servis. 20 blocs couvrent 1 à 2 ans pour un titre largement
# détenu (les 13G sont trimestriels depuis 2025). 10 préavis : la médiane de
# parse est de 0,17 s mais le p90 monte à 6,7 s, ce qui plafonne le raisonnable.
MAX_BLOCKS = 20
MAX_PLANNED_SALES = 10

# Plafond de temps mural sur la boucle de parsing, attentes du limiteur
# incluses. Au-delà, les dépôts restants sortent en lignes dégradées et
# `parse_skipped_budget` est incrémenté. C'est ce qui borne le pire cas par
# construction sur les ~7 700 émetteurs vivants qu'on ne peut pas tester un
# par un.
PARSE_BUDGET_SECONDS = 10.0

ERA_STRUCTURED = "structured"
ERA_LEGACY = "legacy"

INTENT_ACTIVE = "active"
INTENT_PASSIVE = "passive"

PLANNED_SALES_DISCLAIMER = (
    "Form 144 = PRÉAVIS de vente déposé avant exécution. Ne pas confondre "
    "avec les transactions exécutées du signal insiders (Form 4)."
)

# TODO : rapprocher les Form 144 des Form 4 pour afficher « annoncé vs
# exécuté » — le préavis EOG/Crisp du 2026-05-28 (1 887 actions à 136,17 $)
# correspond exactement à la transaction Form 4 déjà servie par /insiders.
# Celui-là demande bien la jointure des deux endpoints, et elle reste chère.
#
# La seconde moitié de ce TODO est TRANCHÉE (2026-10-24, `docs/smart-money-10b5-1.md`)
# et ce n'est PAS dans le sens qu'il proposait. Elle disait « exploiter
# `is_10b5_1_plan` dans le signal insiders v2, une vente programmée étant le
# bruit que l'asymétrie cherche à écarter ». Deux mesures l'ont retournée :
#
# 1. le drapeau n'a jamais eu besoin de venir d'ici. Le Form 4 porte sa propre
#    case `<aff10b5One>`, renseignée sur 276 dépôts sur 276 et lue en 0,0003 s
#    cumulées, sans aucun appel réseau. `/insiders` la sert déjà ;
# 2. la faire entrer dans le VERDICT déplace 8 verdicts sur 16, et fabrique un
#    `no_market_trades` sur trois émetteurs dont 100 % des ventes sont
#    programmées — alors que leurs initiés ont vendu des centaines de millions.
#
# Le signal sert donc la RÉPARTITION (`signal.rule_10b5_1`) et laisse le
# verdict intact. Ne pas rouvrir sans recalibrer d'abord les seuils.


# ---------------------------------------------------------------------------
# Classification
# ---------------------------------------------------------------------------


def classify_form(form: str) -> dict[str, Any]:
    """Décompose un nom de formulaire en (schedule, intent, amendement, ère).

    `13D` = prise de participation avec intention active (activisme) ;
    `13G` = détention passive. C'est la distinction porteuse de sens.
    """
    raw = (form or "").strip().upper()
    schedule = "13D" if "13D" in raw else ("13G" if "13G" in raw else None)
    return {
        "form": form,
        "schedule": schedule,
        "intent": INTENT_ACTIVE if schedule == "13D" else (
            INTENT_PASSIVE if schedule == "13G" else None
        ),
        "is_amendment": raw.endswith("/A"),
        "era": ERA_STRUCTURED if raw.startswith("SCHEDULE") else ERA_LEGACY,
    }


# ---------------------------------------------------------------------------
# Coercitions
# ---------------------------------------------------------------------------


def coerce_disclosed(value: Any) -> float | None:
    """Valeur déclarée → float, ou None si absente OU nulle.

    Le zéro est traité comme une absence : sur les dépôts legacy, edgartools
    renvoie systématiquement `0.0` faute d'avoir su lire le document. Un
    détenteur qui dépose un 13D/13G détient par construction plus de 5 % du
    capital — un `0` n'est jamais une mesure, c'est un trou.
    """
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number:  # NaN
        return None
    return number or None


def coerce_shares(value: Any) -> int | None:
    """Nombre d'actions → int, None si absent ou nul (même raisonnement)."""
    if value is None:
        return None
    try:
        number = int(float(value))
    except (TypeError, ValueError, OverflowError):
        return None
    return number or None


def coerce_money(value: Any) -> float | None:
    """Montant monétaire : Decimal en interne, float en sortie JSON.

    Contrairement aux champs déclarés ci-dessus, un montant de 0 est ici une
    valeur possible ; seule l'absence donne None.
    """
    if value is None:
        return None
    try:
        return float(Decimal(str(value)))
    except (InvalidOperation, ValueError, TypeError):
        return None


def coerce_text(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def coerce_date(value: Any) -> str | None:
    """Date → ISO `YYYY-MM-DD`. Accepte date/datetime et `MM/DD/YYYY`.

    Le Form 144 expose `approx_sale_date` au format américain `05/28/2026`.
    """
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    text = str(value).strip()
    if not text:
        return None
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%d-%b-%Y"):
        try:
            return datetime.strptime(text[:10], fmt).date().isoformat()
        except ValueError:
            continue
    return text[:10] or None


# ---------------------------------------------------------------------------
# Choix du détenteur
# ---------------------------------------------------------------------------


def _same_cik(a: Any, b: Any) -> bool:
    left = str(a or "").lstrip("0")
    right = str(b or "").lstrip("0")
    return bool(left) and left == right


def pick_holder(
    filers: Iterable[Any], issuer_cik: Any
) -> tuple[str | None, str | None]:
    """Détenteur d'un dépôt, depuis les filers de l'en-tête.

    L'émetteur co-dépose fréquemment sur les 13D/A (opérations le concernant) et
    se retrouve alors en tête de liste : sans exclusion, le 13D de GameStop
    remonterait « GameStop Corp. » au lieu de RC Ventures. On écarte donc tout
    filer dont le CIK est celui de l'émetteur.

    Quand l'émetteur est le seul filer — environ 30 % des 13D/A — il n'y a pas
    de détenteur lisible depuis l'en-tête : on renvoie (None, None) et la ligne
    sortira dégradée, avec son lien EDGAR.
    """
    for filer in filers or ():
        info = getattr(filer, "company_information", None)
        if info is None:
            continue
        cik = getattr(info, "cik", None)
        if _same_cik(cik, issuer_cik):
            continue
        name = coerce_text(getattr(info, "name", None))
        if name:
            return name, coerce_text(cik)
    return None, None


# ---------------------------------------------------------------------------
# Assemblage des lignes
# ---------------------------------------------------------------------------


def build_block_row(
    *,
    form: str,
    filed_date: Any,
    accession_number: str | None,
    edgar_url: str | None,
    holder: str | None = None,
    holder_cik: str | None = None,
    person: Any = None,
    degraded_reason: str | None = None,
) -> dict[str, Any]:
    """Une ligne du bloc >5 %.

    `person` est un `ReportingPerson` edgartools quand le dépôt a pu être parsé.
    Sans lui, la ligne reste servie avec ce qu'on sait — identifiants et lien
    EDGAR toujours présents, jamais d'omission silencieuse.
    """
    meta = classify_form(form)
    row: dict[str, Any] = {
        "filed_date": coerce_date(filed_date),
        "form": meta["form"],
        "schedule": meta["schedule"],
        "intent": meta["intent"],
        "is_amendment": meta["is_amendment"],
        "era": meta["era"],
        "holder": holder,
        "holder_cik": holder_cik,
        "percent_of_class": None,
        "aggregate_shares": None,
        "sole_voting_power": None,
        "shared_voting_power": None,
        "sole_dispositive_power": None,
        "shared_dispositive_power": None,
        "citizenship": None,
        "accession_number": accession_number,
        "edgar_url": edgar_url,
        "degraded": True,
        "degraded_reason": degraded_reason,
    }

    if person is not None:
        row["holder"] = coerce_text(getattr(person, "name", None)) or holder
        row["holder_cik"] = coerce_text(getattr(person, "cik", None)) or holder_cik
        row["percent_of_class"] = coerce_disclosed(
            getattr(person, "percent_of_class", None)
        )
        row["aggregate_shares"] = coerce_shares(
            getattr(person, "aggregate_amount", None)
        )
        row["sole_voting_power"] = coerce_shares(
            getattr(person, "sole_voting_power", None)
        )
        row["shared_voting_power"] = coerce_shares(
            getattr(person, "shared_voting_power", None)
        )
        row["sole_dispositive_power"] = coerce_shares(
            getattr(person, "sole_dispositive_power", None)
        )
        row["shared_dispositive_power"] = coerce_shares(
            getattr(person, "shared_dispositive_power", None)
        )
        row["citizenship"] = coerce_text(getattr(person, "citizenship", None))

    if degraded_reason is None and row["holder"] and row["percent_of_class"] is not None:
        row["degraded"] = False
        row["degraded_reason"] = None
    elif degraded_reason is None:
        row["degraded"] = True
        row["degraded_reason"] = (
            "legacy_unstructured" if meta["era"] == ERA_LEGACY else "partial_disclosure"
        )
    return row


def build_planned_sale_row(
    *,
    notice_date: Any,
    accession_number: str | None,
    edgar_url: str | None,
    notice: Any = None,
    degraded_reason: str | None = None,
) -> dict[str, Any]:
    """Une ligne de préavis de vente (Form 144).

    Le vocabulaire est délibérément distinct du signal insiders : `notice_date`,
    `shares_to_be_sold`, `approx_sale_date`. Rien ici n'est une transaction
    exécutée.
    """
    row: dict[str, Any] = {
        "notice_date": coerce_date(notice_date),
        "approx_sale_date": None,
        "seller": None,
        "relationships": [],
        "shares_to_be_sold": None,
        "market_value_usd": None,
        "avg_price_per_unit": None,
        "security_class": None,
        "broker": None,
        "exchange": None,
        "is_10b5_1_plan": None,
        "holding_period_days": None,
        "percent_of_holdings": None,
        "accession_number": accession_number,
        "edgar_url": edgar_url,
        "degraded": True,
        "degraded_reason": degraded_reason,
    }
    if notice is None:
        return row

    rel = getattr(notice, "relationships", None)
    row["approx_sale_date"] = coerce_date(getattr(notice, "approx_sale_date", None))
    row["seller"] = coerce_text(getattr(notice, "person_selling", None))
    row["relationships"] = [
        coerce_text(r) for r in (rel or ()) if coerce_text(r)
    ]
    row["shares_to_be_sold"] = coerce_shares(
        getattr(notice, "units_to_be_sold", None)
    )
    row["market_value_usd"] = coerce_money(
        getattr(notice, "total_market_value", None)
    )
    row["avg_price_per_unit"] = coerce_money(
        getattr(notice, "avg_price_per_unit", None)
    )
    row["security_class"] = coerce_text(getattr(notice, "security_class", None))
    row["broker"] = coerce_text(getattr(notice, "broker_name", None))
    row["exchange"] = coerce_text(getattr(notice, "exchange_name", None))
    plan = getattr(notice, "is_10b5_1_plan", None)
    row["is_10b5_1_plan"] = bool(plan) if plan is not None else None
    hold = getattr(notice, "holding_period_days", None)
    row["holding_period_days"] = int(hold) if hold is not None else None
    row["percent_of_holdings"] = coerce_disclosed(
        getattr(notice, "percent_of_holdings", None)
    )

    if degraded_reason is None and row["seller"] and row["shares_to_be_sold"]:
        row["degraded"] = False
        row["degraded_reason"] = None
    elif degraded_reason is None:
        row["degraded"] = True
        row["degraded_reason"] = "partial_disclosure"
    return row


def build_payload(
    blocks: list[dict[str, Any]],
    planned_sales: list[dict[str, Any]],
    counts: dict[str, int],
) -> dict[str, Any]:
    """Corps de la réponse. Fonction pure, testable sans I/O.

    Ne construit PAS l'enveloppe `{source, data, symbol, family}` : elle est
    posée par `_route`, comme pour les autres endpoints EDGAR (`/filings`,
    `/fundamentals/long`). La doubler ici imbriquerait `data.data`.
    """
    return {
        "blocks": blocks,
        "planned_sales": planned_sales,
        "counts": counts,
        "disclaimer": {"planned_sales": PLANNED_SALES_DISCLAIMER},
    }
