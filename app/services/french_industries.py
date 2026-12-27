"""Portefeuilles sectoriels de Kenneth French, servis un par un (R92).

Protocole et mesures : `docs/phase0/r92-french-industries.md`. Décision :
`docs/french-industries.md`. R78 (`#1081`) avait mesuré les seize archives et
laissé la transcription à faire ; ce module la fait, et **ne remesure rien de
ce qu'il a tranché** :

- la bibliothèque **ne publie aucune condition d'utilisation, seulement un
  copyright** — il est servi dans `copyright`, un champ qui ne s'appelle pas
  `license`, et le mot « licence » n'apparaît nulle part dans la réponse ;
- **aucun raccordement aux ETF sectoriels**, même en champ dérivé : ce sont des
  rendements de portefeuilles définis par code SIC, pas des cours, et le
  découpage diffère du GICS ;
- **le passé se réécrit à chaque millésime CRSP**, donc le millésime est servi
  avec la série, jamais en commentaire.

**La forme est dictée par une mesure, pas par le confort.** R78 a pesé les
payloads : un portefeuille mensuel tient en 21 194 octets, mais 10 industries
ensemble en pèsent 209 338 et 12 en pèsent 251 249, contre un plafond de
204 800. Un découpage entier ne peut donc pas être servi avec ses valeurs — et
c'est pourquoi une demande sans portefeuille nommé rend l'**index** du
découpage, qui ne porte que des dates et des comptes.

Le lecteur d'archive n'est pas réécrit : `parse_archive` d'`industry_recessions`
est déjà juste (marqueurs d'absence, millésime, copyright, continuité des mois),
et deux lecteurs du même fichier divergeraient un jour sur un cas limite sans
qu'aucun test ne casse.
"""

from __future__ import annotations

from typing import Any

#: Les huit découpages publiés en mensuel, et leur archive.
DIVISIONS: dict[str, str] = {
    "5": "5_Industry_Portfolios_CSV.zip",
    "10": "10_Industry_Portfolios_CSV.zip",
    "12": "12_Industry_Portfolios_CSV.zip",
    "17": "17_Industry_Portfolios_CSV.zip",
    "30": "30_Industry_Portfolios_CSV.zip",
    "38": "38_Industry_Portfolios_CSV.zip",
    "48": "48_Industry_Portfolios_CSV.zip",
    "49": "49_Industry_Portfolios_CSV.zip",
}

#: Le bloc lu dans chaque fichier : il en porte huit, dont un équipondéré.
BLOCK = "Average Value Weighted Returns -- Monthly"

#: Mesuré par R78, et c'est la borne qui a dicté la forme de cette famille.
MEASURED_WHOLE_DIVISION_BYTES = {"10": 209338, "12": 251249}
MCP_PAYLOAD_LIMIT_BYTES = 204800

UNIT = "% par mois"
SAMPLING = "monthly"


def _first_present(values: list[Any]) -> int | None:
    return next((i for i, v in enumerate(values) if v is not None), None)


def index_of(parsed: dict[str, Any]) -> dict[str, Any]:
    """Les portefeuilles du découpage : **des dates et des comptes, aucune valeur**.

    C'est la réponse à « donne-moi ce découpage » : R78 ayant mesuré qu'un
    découpage entier dépasse le plafond, le servir avec ses valeurs n'est pas
    possible, et le tronquer serait pire — un extrait ressemble trait pour trait
    à une série complète.
    """
    mois = parsed["months"]
    portefeuilles = []
    for code, valeurs in parsed["columns"].items():
        debut = _first_present(valeurs)
        portefeuilles.append({
            "code": code,
            "file_start": mois[0],
            # Le début REEL de la colonne, et non celui du fichier : R78 a
            # mesuré que les deux diffèrent dans les découpages 38, 48 et 49.
            "start": mois[debut] if debut is not None else None,
            "end": mois[_last_present(valeurs)] if debut is not None else None,
            "months_present": sum(v is not None for v in valeurs),
            "months_missing_after_start": (
                sum(v is None for v in valeurs[debut:]) if debut is not None else None
            ),
            "unavailable_reason": None if debut is not None else "no_observation",
        })
    tardifs = [p["code"] for p in portefeuilles if p["start"] != mois[0]]
    return {
        "portfolios": portefeuilles,
        "count": len(portefeuilles),
        "file_start": mois[0],
        "file_end": mois[-1],
        "months_in_file": len(mois),
        "starting_after_file_start": tardifs,
        "values_served": False,
        "values_withheld_reason": "whole_division_exceeds_payload_limit",
    }


def _last_present(values: list[Any]) -> int:
    return len(values) - 1 - _first_present(list(reversed(values)))


def serve(parsed: dict[str, Any], code: str) -> dict[str, Any] | None:
    """Un portefeuille, de son début réel à sa fin, absences en `null`.

    `None` si le code n'est pas une colonne du fichier — l'appelant répond 404
    avec la liste, jamais une série vide qui se lirait comme « pas d'historique ».
    """
    if code not in parsed["columns"]:
        return None
    mois, valeurs = parsed["months"], parsed["columns"][code]
    debut = _first_present(valeurs)
    if debut is None:
        return {
            "portfolio": code, "series": [], "unit": UNIT, "sampling": SAMPLING,
            "coverage": {"months_served": 0, "unavailable_reason": "no_observation"},
        }
    fin = _last_present(valeurs)
    serie = [[mois[i], valeurs[i]] for i in range(debut, fin + 1)]
    absents = [mois[i] for i in range(debut, fin + 1) if valeurs[i] is None]
    return {
        "portfolio": code,
        "series": serie,
        "unit": UNIT,
        "sampling": SAMPLING,
        "coverage": {
            "start": mois[debut],
            "end": mois[fin],
            "file_start": mois[0],
            # Le début du FICHIER n'est pas celui de la colonne, et le confondre
            # ferait lire un siècle là où R78 a mesuré soixante ans.
            "starts_after_file_start": mois[debut] != mois[0],
            "months_served": len(serie),
            "months_present": len(serie) - len(absents),
            # Les marqueurs -99.99 et -999 de la bibliothèque sont des `null`,
            # jamais des rendements : servis tels quels ils se liraient comme
            # -99,99 %, chiffre plausible pour un secteur en 1929 ou en 2008.
            "months_missing": len(absents),
            "missing_months": absents[:120],
            "missing_months_truncated": len(absents) > 120,
            "unavailable_reason": None,
        },
    }
