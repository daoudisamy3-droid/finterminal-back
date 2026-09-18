"""Relit la prime de risque actions officielle et imprime le bloc à recopier.

    python -m scripts.measure_equity_risk_premium

C'est la PROCÉDURE DE MISE À JOUR de `dcf.EQUITY_RISK_PREMIUM`, et elle est un
script plutôt qu'une phrase de documentation pour la raison qui vaut partout
dans ce dépôt : une consigne qu'on doit exécuter à la main se fait mal, une
commande se fait juste.

La prime est une **hypothèse**, jamais une mesure — c'est la première des trois
règles du chantier (`docs/reverse-dcf-wacc.md`). Ce script ne la calcule donc
pas : il va lire celle qu'un tiers nommé publie, avec sa date, et imprime de
quoi la figer dans le code. Il n'écrit AUCUN fichier : recopier à la main est
exactement le geste qui met un humain devant le chiffre avant qu'il ne parte
en production.

Le fichier lu est le classeur mensuel d'Aswath Damodaran (NYU Stern), gratuit
et public. Deux feuilles sont exploitées et recoupées :

- `Last 12 months data` : `Date | S&P 500 | 10-year US Treasury | ERP`, douze
  lignes, la dernière étant le mois courant ;
- `Historical ERP` : la série longue depuis 2008, dont on relit le niveau de
  l'indice et le taux 10 ans du même mois.

Le recoupement n'est pas décoratif : **la mise en page de ce classeur n'est pas
un contrat.** Si les deux feuilles ne s'accordent pas sur le mois ou sur le
niveau de l'indice, le script refuse d'imprimer une valeur plutôt que de sortir
un nombre plausible lu dans la mauvaise colonne.
"""

from __future__ import annotations

import argparse
import io
import sys
from datetime import date, datetime
from typing import Any

import httpx
import openpyxl

ERP_URL = "https://pages.stern.nyu.edu/~adamodar/pc/implprem/ERPbymonth.xlsx"
SHEET_RECENT = "Last 12 months data"
SHEET_HISTORY = "Historical ERP"

# Bornes de vraisemblance. Elles ne corrigent rien et ne choisissent rien :
# elles refusent d'imprimer une valeur qui ne peut PAS être une prime de risque
# actions annuelle (une cellule de date lue comme un nombre, une colonne
# décalée). Hors bornes, le script sort en erreur — jamais un chiffre écrêté.
ERP_PLAUSIBLE = (0.005, 0.20)


def _rows(sheet: Any) -> list[tuple[Any, ...]]:
    return [r for r in sheet.iter_rows(values_only=True) if r and r[0] is not None]


def _as_date(value: Any) -> date | None:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return None


def fetch(path: str | None) -> bytes:
    if path:
        with open(path, "rb") as handle:
            return handle.read()
    response = httpx.get(ERP_URL, timeout=60.0, follow_redirects=True)
    response.raise_for_status()
    return response.content


def read_premium(blob: bytes) -> dict[str, Any]:
    """(valeur, mois, niveau de l'indice, taux 10 ans), recoupés sur deux feuilles."""
    book = openpyxl.load_workbook(io.BytesIO(blob), data_only=True)
    for name in (SHEET_RECENT, SHEET_HISTORY):
        if name not in book.sheetnames:
            raise SystemExit(
                f"feuille « {name} » absente : la mise en page du classeur a changé, "
                "relire le fichier avant de toucher à la constante"
            )

    recent = _rows(book[SHEET_RECENT])
    header = recent[0]
    if [str(h or "").strip() for h in header[:4]] != [
        "Date", "S&P 500", "10-year US Treasury", "ERP"
    ]:
        raise SystemExit(f"en-têtes inattendus dans « {SHEET_RECENT} » : {header[:4]}")
    last = None
    for row in recent[1:]:
        when = _as_date(row[0])
        if when is not None and row[3] is not None:
            last = (when, row[1], row[2], row[3])
    if last is None:
        raise SystemExit(f"aucune ligne exploitable dans « {SHEET_RECENT} »")
    month, index_level, treasury, premium = last

    history = _rows(book[SHEET_HISTORY])
    same_month = [r for r in history[1:] if _as_date(r[0]) == month]
    if not same_month:
        raise SystemExit(
            f"mois {month} absent de « {SHEET_HISTORY} » : les deux feuilles ne "
            "s'accordent pas, aucune valeur imprimée"
        )
    hist_index, hist_treasury = same_month[0][1], same_month[0][2]
    if hist_index is None or abs(float(hist_index) - float(index_level)) > 1.0:
        raise SystemExit(
            f"niveau du S&P 500 discordant entre les deux feuilles : "
            f"{index_level} contre {hist_index}"
        )

    value = float(premium)
    low, high = ERP_PLAUSIBLE
    if not low <= value <= high:
        raise SystemExit(
            f"prime lue hors bornes de vraisemblance ({value}) : colonne probablement "
            "décalée, aucune valeur imprimée"
        )
    return {
        "value": round(value, 4),
        "as_of": month.isoformat(),
        "sp500_level": round(float(index_level), 2),
        "us_treasury_10y": round(float(treasury), 4),
        "history_treasury_10y": None if hist_treasury is None else round(float(hist_treasury), 4),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--file",
        help="classeur local déjà téléchargé (sans réseau) au lieu de l'URL officielle",
    )
    args = parser.parse_args()

    measured = read_premium(fetch(args.file))
    print(f"Source   : {ERP_URL}")
    print(f"Lu le    : {date.today().isoformat()}")
    print(f"Mois     : {measured['as_of']}")
    print(f"Prime    : {measured['value']:.4f}  ({measured['value']:.2%})")
    print(f"S&P 500  : {measured['sp500_level']}")
    print(f"UST 10 a : {measured['us_treasury_10y']:.2%}")
    print()
    print("À recopier dans `EQUITY_RISK_PREMIUM` (app/services/dcf.py) :")
    print(f'    "value": {measured["value"]},')
    print(f'    "as_of": "{measured["as_of"]}",')
    print(f'    "measured_on": "{date.today().isoformat()}",')
    print('    "context": {'
          f'"sp500_level": {measured["sp500_level"]}, '
          f'"us_treasury_10y": {measured["us_treasury_10y"]}}},')
    return 0


if __name__ == "__main__":
    sys.exit(main())
