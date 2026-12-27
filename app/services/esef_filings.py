"""R91 — servir ce que `filings.xbrl.org` couvre, et NOMMER les trous.

Logique pure : aucun appel réseau ici. Le client vit dans
`app/services/esef_client.py`, la route dans `app/routes/discovery.py`.

Protocole et mesures : `docs/phase0/r91-esef-filings.md`. Phase 0 de la source :
`docs/phase0/filings-xbrl.md` (R80, `#1083`), gel `filings-xbrl.json`.

CE QUE LA SOURCE DÉCLARE D'ELLE-MÊME, et qui gouverne tout ce module :

    « Although we aim to include as many filings as possible, the repository is
    not complete. These countries include: Germany Ireland »

Un dépôt qui s'annonce incomplet interdit de lire une liste vide comme « il n'y
a rien ». C'est la raison d'être de `CoverageState` : **un émetteur absent de
l'index l'est pour quatre raisons différentes, et aucune ne se devine.**

ET LA MÊME ABSENCE SE LIT DIFFÉREMMENT SELON LE POINT D'ENTRÉE, mesuré le
2026-12-27 sur AIXTRON SE (`5299004UJ4D51M25LD67`) :

    GET /api/entities/{lei}                       -> 404, 145 octets
    GET /api/filings?filter[entity.identifier]=…   -> 200, 175 octets, data: []

R80 avait lu le premier et noté « AIXA 404 » ; ce lot lit le second et obtient un
200 qui ressemble à un succès. Les deux ont raison sur leur point d'entrée, et
**ni l'un ni l'autre ne dit POURQUOI**. C'est la source elle-même qui démontre
qu'un compte sans son état de couverture ne veut rien dire.
"""

from __future__ import annotations

from typing import Any, Literal

#: Les pays que la source déclare NE PAS collecter, sur sa propre page.
#: Ce n'est pas une propriété des émetteurs allemands et irlandais : c'est une
#: propriété du dépôt. Servir « aucun dépôt » pour AIXTRON serait exact et
#: trompeur à la fois.
NOT_COLLECTED: tuple[str, ...] = ("DE", "IE")

#: La phrase exacte, pour que le payload cite la source au lieu de la résumer.
NOT_COLLECTED_QUOTE = (
    "Although we aim to include as many filings as possible, the repository is "
    "not complete. These countries include: Germany Ireland"
)

#: Années de l'index, dans l'ordre des comptes ci-dessous.
COVERAGE_YEARS: tuple[int, ...] = (2020, 2021, 2022, 2023, 2024, 2025, 2026)

#: Dépôts indexés par pays et par année de clôture, relevés par R80 le
#: 2026-12-13. C'est une MESURE DATÉE, pas une lecture en direct : relire les
#: sept index coûterait 14 Mo par appel. `measured_on` le dit dans le payload.
COVERAGE_MEASURED_ON = "2026-12-13"
FILINGS_BY_COUNTRY: dict[str, tuple[int, ...]] = {
    "AT": (65, 80, 80, 78, 76, 74, 7),
    "BE": (11, 104, 83, 85, 76, 38, 1),
    "CY": (0, 33, 1, 0, 0, 0, 0),
    "CZ": (26, 0, 0, 0, 0, 0, 0),
    "DK": (42, 224, 390, 446, 432, 478, 179),
    "EE": (7, 9, 6, 5, 3, 0, 0),
    "ES": (60, 121, 125, 123, 119, 121, 7),
    "FI": (77, 141, 143, 123, 134, 125, 2),
    "FR": (67, 211, 237, 215, 219, 181, 24),
    "GB": (28, 336, 647, 633, 582, 548, 167),
    "GR": (4, 102, 101, 104, 107, 111, 2),
    "HR": (2, 40, 89, 13, 21, 0, 0),
    "HU": (2, 26, 32, 36, 32, 37, 2),
    "IS": (0, 20, 23, 25, 27, 18, 2),
    "IT": (0, 153, 151, 142, 165, 110, 4),
    "LT": (1, 18, 22, 23, 22, 19, 1),
    "LU": (0, 61, 62, 58, 56, 3, 0),
    "LV": (1, 8, 8, 6, 0, 0, 0),
    "MT": (0, 38, 49, 55, 55, 54, 8),
    "NL": (18, 130, 132, 124, 126, 111, 4),
    "NO": (0, 231, 240, 229, 231, 212, 2),
    "PL": (129, 262, 297, 158, 6, 0, 0),
    "PT": (3, 41, 45, 44, 42, 42, 3),
    "RO": (0, 30, 35, 0, 0, 0, 0),
    "SE": (6, 337, 362, 355, 349, 348, 17),
    "SI": (20, 22, 21, 19, 12, 5, 0),
    "SK": (0, 13, 12, 14, 15, 12, 0),
    "UA": (2624, 1982, 1713, 1685, 1171, 5, 0),}

#: Délai médian entre la clôture d'exercice et l'indexation, par année (R80).
#: 2020 est un rattrapage de masse, pas une cadence.
MEDIAN_INDEXING_DELAY_DAYS: dict[int, int] = {
    2020: 1043, 2021: 190, 2022: 137, 2023: 129, 2024: 128, 2025: 119, 2026: 86,
}

#: LA DERNIÈRE ANNÉE NE SE JUGE PAS, et c'est le piège central de ce module.
#: Avec 86 jours de délai médian, 2026 est à zéro ou presque POUR TOUS LES PAYS
#: — le Royaume-Uni y compte 167 dépôts contre 548 en 2025, sans que rien n'ait
#: changé. Lire « 2026 = 0 » comme un arrêt de couverture classerait les vingt-
#: huit pays comme arrêtés. On juge donc sur la dernière année CLOSE.
LAST_JUDGED_YEAR = 2025

#: Seuil d'effondrement : un pays encore présent mais sous ce ratio de son
#: propre pic. L'Ukraine passe de 2 624 dépôts à 5, le Luxembourg de 62 à 3 :
#: les deux sont « collectés » et aucun n'est exploitable. Les ranger avec les
#: pays sains serait aussi faux que les déclarer arrêtés.
COLLAPSE_RATIO = 0.10

CoverageState = Literal[
    "collected",
    "country_not_collected",
    "country_coverage_stopped",
    "country_coverage_collapsing",
    "country_unknown",
]


def is_valid_lei(code: str) -> bool:
    """La CLÉ du LEI, pas seulement sa forme (ISO 17442).

    Vingt caractères alphanumériques ne suffisent pas : un défi a montré que
    `XXXXXXXXXXXXXXXXXXXX` passait la garde de forme. Les deux derniers
    chiffres sont une clé mod-97, celle des IBAN : l'expansion alphabétique
    (A=10 … Z=35) du code entier doit valoir 1 modulo 97.

    Même doctrine que `app/utils/isin.py`, qui vérifie la clé de Luhn et non
    la longueur : deux chiffres intervertis passent toutes les gardes de forme
    et n'échouent que là.
    """
    if len(code) != 20 or not code.isalnum() or not code.isupper():
        return False
    if not code[-2:].isdigit():
        return False
    etendu = "".join(str(int(c, 36)) if c.isalpha() else c for c in code)
    return int(etendu) % 97 == 1


def country_coverage(code: str | None) -> dict[str, Any]:
    """L'état de couverture d'un pays, avec de quoi le vérifier.

    QUATRE états et non trois : le protocole en prévoyait trois et exigeait de
    NOMMER une quatrième situation plutôt que de la ranger dans la plus proche.
    Elle est apparue — l'effondrement — et elle est nommée.
    """
    if not code:
        return {"state": "country_unknown", "reason": "issuer_jurisdiction_unknown"}
    code = code.upper()
    if code in NOT_COLLECTED:
        return {
            "state": "country_not_collected",
            "reason": "declared_not_collected_by_source",
            "source_statement": NOT_COLLECTED_QUOTE,
        }
    counts = FILINGS_BY_COUNTRY.get(code)
    if counts is None:
        return {"state": "country_unknown", "reason": "country_absent_from_measured_index"}

    par_annee = dict(zip(COVERAGE_YEARS, counts, strict=True))
    juges = {a: n for a, n in par_annee.items() if a <= LAST_JUDGED_YEAR}
    pic = max(juges.values())
    dernier = max((a for a, n in juges.items() if n > 0), default=None)
    detail = {
        "filings_by_year": par_annee,
        "peak_filings": pic,
        "last_year_with_filings": dernier,
        "measured_on": COVERAGE_MEASURED_ON,
        # Pourquoi la dernière année ne compte pas : écrit là où on le relira.
        "last_year_not_judged": COVERAGE_YEARS[-1],
        "last_year_not_judged_reason": "within_median_indexing_delay",
        "median_indexing_delay_days": MEDIAN_INDEXING_DELAY_DAYS,
    }
    recent = juges[LAST_JUDGED_YEAR]
    if recent == 0:
        return {"state": "country_coverage_stopped",
                "reason": "no_filing_indexed_in_last_closed_year", **detail}
    if pic and recent <= pic * COLLAPSE_RATIO:
        return {"state": "country_coverage_collapsing",
                "reason": "last_closed_year_below_tenth_of_peak", **detail}
    return {"state": "collected", "reason": None, **detail}


def issuer_state(filings: list[dict[str, Any]], country: dict[str, Any]) -> dict[str, Any]:
    """Pourquoi cet émetteur n'a rien — ou pourquoi on ne sait pas.

    `issuer_not_indexed` est le SEUL cas où « on ne sait pas » est la bonne
    réponse : le pays est collecté, l'émetteur ne l'est pas, et la source
    déclarant elle-même ne pas être complète, on ne peut pas conclure qu'il n'a
    rien publié.
    """
    if filings:
        return {"state": "indexed", "reason": None}
    etat = country["state"]
    if etat == "collected":
        return {"state": "issuer_not_indexed",
                "reason": "country_is_collected_but_this_issuer_is_absent",
                "means_no_filing_published": False}
    return {"state": etat, "reason": country["reason"],
            "means_no_filing_published": False}


def _annee(depot: dict[str, Any]) -> int | None:
    fin = (depot.get("period_end") or "")[:4]
    return int(fin) if fin.isdigit() else None


def serve(
    lei: str,
    jurisdiction: str | None,
    filings: list[dict[str, Any]],
    *,
    years: int | None = None,
) -> dict[str, Any]:
    """Le payload : les dépôts, leurs trous, et JAMAIS le document.

    Le xBRL-JSON d'un rapport pèse jusqu'à 5,4 Mo (RIO 2025, mesuré par R80) :
    il est **lié**, jamais servi, jamais extrait. Un extrait d'un document de
    5,4 Mo ressemble trait pour trait à un document complet — même règle que le
    plafond MCP, qui refuse au lieu de tronquer.
    """
    pays = country_coverage(jurisdiction)
    tries = sorted(filings, key=lambda d: (d.get("period_end") or "", d.get("country") or ""))

    disponibles = len(tries)
    plus_ancien = tries[0].get("period_end") if tries else None
    if years is not None and tries:
        annees = sorted({a for d in tries if (a := _annee(d)) is not None})
        gardees = set(annees[-years:])
        tries = [d for d in tries if _annee(d) in gardees]

    lignes = [
        {
            "period_end": d.get("period_end"),
            "country": d.get("country"),
            "date_added": d.get("date_added"),
            "error_count": d.get("error_count"),
            # Le document n'est pas servi : il est LIÉ, et sa taille est dite
            # quand la source la donne.
            "report_url": d.get("report_url"),
            "json_url": d.get("json_url"),
            "document_served": False,
            "document_withheld_reason": "document_exceeds_payload_limit",
        }
        for d in tries
    ]
    return {
        "lei": lei,
        "jurisdiction": jurisdiction,
        "filings": lignes,
        "country_coverage": pays,
        "issuer_coverage": issuer_state(filings, pays),
        # C4 : une liste vide ne sort JAMAIS sans son compte.
        "window": {
            "rows_served": len(lignes),
            "rows_available": disponibles,
            "oldest_available": plus_ancien,
            "years": years,
            "truncated": len(lignes) < disponibles,
            "empty_means_unknown": not lignes,
        },
        "source_statement": NOT_COLLECTED_QUOTE,
        "licence": "At present, there are no restrictions on the ways that the data can be used.",
    }
