"""Défauts de livraison (fails-to-deliver) de la SEC : lire la page et un fichier (R40-1a).

Module pur : aucune lecture réseau ici, le job `scripts/refresh_fails_to_deliver.py`
apporte les octets. Ce qui se décide ici, c'est ce qu'un fichier doit montrer
pour être cru, mesuré à R40-0 (`docs/phase0/fails-to-deliver.md`) :

- **l'adresse d'un fichier se lit sur la page, elle ne se construit pas** :
  416 liens sous quatre préfixes de chemin différents ;
- **l'en-tête porte les six champs de la page**, sinon le format a changé ;
- **la queue du fichier compte ses lignes** (« Trailer record count 63157 ») :
  un fichier dont le compte ne tient pas est tronqué, il est refusé entier au
  lieu d'être cru complet ;
- **le prix « . » est une absence** (page : prix indisponible ou sous le
  centime), servi `None`, jamais `0`.
"""

from __future__ import annotations

import io
import re
import zipfile
from dataclasses import dataclass, field

PAGE = "https://www.sec.gov/data-research/sec-markets-data/fails-deliver-data"
HOST = "https://www.sec.gov"
HEADER = ["SETTLEMENT DATE", "CUSIP", "SYMBOL", "QUANTITY (FAILS)", "DESCRIPTION", "PRICE"]

_LINK = re.compile(r'href="([^"]*cnsfails(\d{6}[ab])[^"]*\.zip)"')
_DATE = re.compile(r"\d{8}")
_TRAILER_COUNT = re.compile(r"trailer record count\s+(\d+)", re.IGNORECASE)
_TRAILER_TOTAL = re.compile(r"trailer total quantity of shares\s+(\d+)", re.IGNORECASE)


class UnreadableFile(ValueError):
    """Un fichier qui ne se croit pas : format changé ou contenu tronqué."""


@dataclass
class FailsFile:
    """Un fichier bimensuel lu, contrôlé, filtré sur les symboles demandés."""

    period: str
    rows_total: int
    trailer_count: int
    trailer_quantity: int
    quantity_sum: int
    settlement_dates: list[str]
    rows: list[dict] = field(default_factory=list)


def list_files(html: str) -> dict[str, str]:
    """Période (`202610b`) → adresse, lue sur la page, par période croissante.

    Une période listée deux fois garde le dernier lien de la page : il n'y en
    avait aucune sur les 416 liens relevés à R40-0.
    """
    found: dict[str, str] = {}
    for url, period in _LINK.findall(html):
        found[period] = url if url.startswith("http") else HOST + url
    return {p: found[p] for p in sorted(found)}


def _iso(d: str) -> str:
    return f"{d[:4]}-{d[4:6]}-{d[6:]}"


def parse_file(period: str, blob: bytes, symbols: set[str]) -> FailsFile:
    """Lit un zip bimensuel ; ne garde que les lignes des `symbols`.

    Les dates de règlement couvertes sont celles de TOUT le fichier, pas des
    seules lignes gardées : c'est ce qui fait d'une absence un zéro cité (page :
    « no record will be present in the file for that date »). Le calendrier est
    celui des règlements, pas de la Bourse — le 2026-10-12, Bourse ouverte,
    manquait (R40-0, C4) : il se lit dans le fichier, jamais dans un calendrier.
    """
    try:
        with zipfile.ZipFile(io.BytesIO(blob)) as z:
            names = z.namelist()
            if len(names) != 1:
                raise UnreadableFile(f"{period} : {len(names)} fichiers dans le zip")
            # latin-1 : lu sans erreur sur les six fichiers de R40-0.
            text = z.read(names[0]).decode("latin-1")
    except zipfile.BadZipFile as exc:
        raise UnreadableFile(f"{period} : zip illisible") from exc

    lines = [line for line in text.splitlines() if line.strip()]
    header = [c.strip() for c in lines[0].split("|")] if lines else None
    if header != HEADER:
        raise UnreadableFile(f"{period} : en-tête {header!r}")

    trailer_count = trailer_quantity = None
    dates: set[str] = set()
    kept: list[dict] = []
    total = quantity_sum = 0
    for line in lines[1:]:
        cells = [c.strip() for c in line.split("|")]
        if len(cells) == 6 and _DATE.fullmatch(cells[0]):
            total += 1
            quantity_sum += int(cells[3])
            dates.add(cells[0])
            if cells[2] in symbols:
                kept.append({
                    "settlement_date": _iso(cells[0]),
                    "cusip": cells[1],
                    "symbol": cells[2],
                    "quantity": int(cells[3]),
                    "description": cells[4] or None,
                    "price": None if cells[5] in (".", "") else float(cells[5]),
                })
        elif m := _TRAILER_COUNT.search(line):
            trailer_count = int(m.group(1))
        elif m := _TRAILER_TOTAL.search(line):
            trailer_quantity = int(m.group(1))
        else:
            raise UnreadableFile(f"{period} : ligne inattendue {line[:60]!r}")

    # Les deux contrôles tiennent sur les 24 fichiers de 202511a à 202610b
    # (R40-1a, lu le 2026-11-23) : un écart est un fichier tronqué ou changé.
    if trailer_count is None or trailer_quantity is None:
        raise UnreadableFile(f"{period} : pas de contrôle en queue")
    if trailer_count != total:
        raise UnreadableFile(f"{period} : {total} lignes lues, la queue en annonce {trailer_count}")
    if trailer_quantity != quantity_sum:
        raise UnreadableFile(f"{period} : {quantity_sum} titres lus, la queue en annonce {trailer_quantity}")
    return FailsFile(
        period=period,
        rows_total=total,
        trailer_count=trailer_count,
        trailer_quantity=trailer_quantity,
        quantity_sum=quantity_sum,
        settlement_dates=[_iso(d) for d in sorted(dates)],
        rows=kept,
    )
