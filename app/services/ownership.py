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
# Un dépôt listé sous l'émetteur n'est pas toujours un dépôt SUR l'émetteur (D16)
# ---------------------------------------------------------------------------

# `Company(symbol).get_filings` rend les dépôts où la société est VISÉE autant
# que ceux où elle DÉCLARE. Mesuré au MCP le 2026-11-17 sur RIO : deux
# `SCHEDULE 13D/A` servis avec `holder` `Rio Tinto plc` et le CIK même de
# l'émetteur (19 004 925 actions, 9,5 puis 8,42 %) — une participation de Rio
# Tinto dans une autre société, comparée à elle-même par `block_changes`.
# L'émetteur visé est écrit dans le dépôt (`issuerCIK` du XML, `SUBJECT
# COMPANY` de l'en-tête) : on le lit, on ne juge rien.
EXCLUDED_SUBJECT_IS_OTHER = "subject_is_other_company"
EXCLUDED_ISSUER_IS_DECLARANT = "issuer_is_declarant"


def exclusion_reason(
    subject_ciks: Iterable[Any], holder_cik: Any, issuer_cik: Any
) -> str | None:
    """Raison d'écarter un bloc qui ne porte pas sur l'émetteur, ou None.

    - une société visée LISIBLE et aucune n'est l'émetteur → l'émetteur est le
      déclarant d'un dépôt sur une autre société ;
    - sinon, un déclarant dont le CIK est celui de l'émetteur : une société ne
      dépose pas de 13D/G sur ses propres actions.

    Une société visée illisible et un déclarant inconnu ne décident rien : la
    ligne reste servie, comme toute ligne dégradée. Un émetteur sans CIK non
    plus : sans lui, toute société visée serait « une autre ».
    """
    if not str(issuer_cik or "").lstrip("0"):
        return None
    readable = [c for c in subject_ciks or () if str(c or "").lstrip("0")]
    if readable and not any(_same_cik(c, issuer_cik) for c in readable):
        return EXCLUDED_SUBJECT_IS_OTHER
    if _same_cik(holder_cik, issuer_cik):
        return EXCLUDED_ISSUER_IS_DECLARANT
    return None


def subject_ciks_from_header(header: Any) -> list[str]:
    """CIK des sociétés visées (`SUBJECT COMPANY`) de l'en-tête SGML."""
    ciks: list[str] = []
    for subject in getattr(header, "subject_companies", None) or ():
        info = getattr(subject, "company_information", None)
        cik = coerce_text(getattr(info, "cik", None)) if info is not None else None
        if cik:
            ciks.append(cik)
    return ciks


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
        "percent_of_outstanding": None,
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
    # Sous son nom d'edgartools `percent_of_holdings`, c'est titres à vendre /
    # actions en CIRCULATION × 100 : la part du capital, pas de la ligne du
    # vendeur (mesuré le 2026-11-28 sur EOG : 9 039 titres -> 0,001723).
    row["percent_of_outstanding"] = coerce_disclosed(
        getattr(notice, "percent_of_holdings", None)
    )

    if degraded_reason is None and row["seller"] and row["shares_to_be_sold"]:
        row["degraded"] = False
        row["degraded_reason"] = None
    elif degraded_reason is None:
        row["degraded"] = True
        row["degraded_reason"] = "partial_disclosure"
    return row


# ---------------------------------------------------------------------------
# Comparaison au dépôt précédent du même détenteur (R16-1b)
# ---------------------------------------------------------------------------

# La clé est le CIK, jamais le nom : sur le panel de la Phase 0
# (`docs/phase0/blocs-13dg.md` §5.1), le nom aurait apparié `BlackRock, Inc.`
# et `BlackRock Inc.` (deux CIK) et deux entités Vanguard. Une ligne sans CIK
# n'est donc comparée à rien, et le dit.
CHANGES_BASIS = "holder_cik"


def _is_readable(row: dict[str, Any]) -> bool:
    # Les deux chiffres ou aucun : sur CVI, 71 201 875 actions les deux fois et
    # 70,8 % → 64,1 % (§5.2). Un Δ seul, de l'un ou de l'autre, ment.
    return row.get("percent_of_class") is not None and row.get("aggregate_shares") is not None


def _empty_change(accession: Any, status: str) -> dict[str, Any]:
    return {
        "accession_number": accession,
        "status": status,
        "previous_accession_number": None,
        "previous_filed_date": None,
        "previous_degraded_reason": None,
        "schedule_before": None,
        "schedule_after": None,
        "shares_before": None,
        "shares_after": None,
        "delta_shares": None,
        "percent_before": None,
        "percent_after": None,
        "delta_percent_points": None,
    }


def compare_blocks(
    blocks: list[dict[str, Any]], listed: int | None = None
) -> dict[str, Any]:
    """Chaque bloc face au dépôt précédent du MÊME CIK, dans l'ordre servi.

    Le précédent est la ligne du même `holder_cik` (zéros de tête ignorés) dont
    `filed_date` est la plus récente STRICTEMENT antérieure ; deux candidates ce
    jour-là → `previous_ambiguous`, sans choisir. Un précédent ou une ligne
    sans les deux chiffres → statut nommé et Δ `null`, jamais un Δ contre 0.

    Le précédent n'est cherché que dans les lignes servies : `window.full` dit
    si la liste a été coupée à `MAX_BLOCKS`, auquel cas un
    `no_previous_in_window` peut avoir un précédent plus ancien. Aucun mot de
    jugement : un écart daté entre deux dépôts, rien de plus.

    `listed` est le nombre de dépôts LISTÉS à la SEC, avant l'écart des blocs
    qui ne portent pas sur l'émetteur (D16) : sur RIO, 20 listés et quelques
    lignes servies, la liste a bien été coupée.
    """
    by_cik: dict[str, list[dict[str, Any]]] = {}
    for row in blocks:
        key = str(row.get("holder_cik") or "").lstrip("0")
        if key and row.get("filed_date"):
            by_cik.setdefault(key, []).append(row)

    rows: list[dict[str, Any]] = []
    for row in blocks:
        accession = row.get("accession_number")
        key = str(row.get("holder_cik") or "").lstrip("0")
        filed = row.get("filed_date")
        if not key:
            rows.append(_empty_change(accession, "no_holder_cik"))
            continue
        if not filed:
            rows.append(_empty_change(accession, "no_filed_date"))
            continue
        earlier = [r for r in by_cik.get(key, ()) if r["filed_date"] < filed]
        if not earlier:
            rows.append(_empty_change(accession, "no_previous_in_window"))
            continue
        last = max(r["filed_date"] for r in earlier)
        candidates = [r for r in earlier if r["filed_date"] == last]
        if len(candidates) > 1:
            change = _empty_change(accession, "previous_ambiguous")
            change["previous_filed_date"] = last
            rows.append(change)
            continue
        previous = candidates[0]
        change = _empty_change(accession, "compared")
        change["previous_accession_number"] = previous.get("accession_number")
        change["previous_filed_date"] = last
        change["schedule_before"] = previous.get("schedule")
        change["schedule_after"] = row.get("schedule")
        if _is_readable(row):
            change["shares_after"] = row["aggregate_shares"]
            change["percent_after"] = row["percent_of_class"]
        if not _is_readable(row):
            change["status"] = "row_unreadable"
        elif not _is_readable(previous):
            change["status"] = "previous_unreadable"
            change["previous_degraded_reason"] = previous.get("degraded_reason")
        else:
            change["shares_before"] = previous["aggregate_shares"]
            change["percent_before"] = previous["percent_of_class"]
            change["delta_shares"] = row["aggregate_shares"] - previous["aggregate_shares"]
            # Arrondi à 4 décimales : 64,1 − 70,8 vaut −6,700000000000003 en
            # flottant ; les dépôts déclarent au plus deux décimales.
            change["delta_percent_points"] = round(
                row["percent_of_class"] - previous["percent_of_class"], 4
            )
        rows.append(change)

    return {
        "basis": CHANGES_BASIS,
        "window": {
            "rows": len(blocks),
            "full": (len(blocks) if listed is None else listed) >= MAX_BLOCKS,
        },
        "rows": rows,
    }


def build_payload(
    blocks: list[dict[str, Any]],
    planned_sales: list[dict[str, Any]],
    counts: dict[str, int],
) -> dict[str, Any]:
    """Corps de la réponse. Fonction pure, testable sans I/O.

    Ne construit PAS l'enveloppe `{source, data, symbol, family}` : elle est
    posée par `_route`, comme pour les autres endpoints EDGAR (`/filings`,
    `/fundamentals/long`). La doubler ici imbriquerait `data.data`.

    `block_changes` est À CÔTÉ de `blocks`, pas dedans : les lignes restent
    les dépôts tels que déposés, la comparaison se joint par `accession_number`.
    """
    return {
        "blocks": blocks,
        "block_changes": compare_blocks(blocks, counts.get("blocks_available")),
        "planned_sales": planned_sales,
        "counts": counts,
        "disclaimer": {"planned_sales": PLANNED_SALES_DISCLAIMER},
    }
