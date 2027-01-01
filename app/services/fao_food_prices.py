"""FAO — l'indice des prix alimentaires et ses cinq sous-indices (R152, lot P22).

Lu par la troisième étape du job quotidien `bis`
(`scripts/refresh_fao_food_prices.py`), jamais à la requête. Mesure :
`docs/phase0/fao-food-prices.md` (`python -m scripts.measure_r152_fao`), après
R108 (`docs/phase0/r108-offre-demande-physique.md`, § 2).

- **Un CSV sans clé, lié depuis la page de l'indice** : son adresse a déjà
  changé une fois (R108 : `default-document-library` → `wfs-library`), donc
  elle se relève sur la page à chaque passage, jamais écrite en dur.
- **La forme du fichier est vérifiée, pas devinée** (R108, § 2) : titre, base
  `2014-2016=100`, l'en-tête en troisième ligne, une ligne vide, puis les mois.
  Sept colonnes nommées ; au-delà, **deux colonnes SANS en-tête portent 298
  valeurs** (297 de 1999-11 à 2024-07, une en 2021-11 ; mesure du
  2027-01-01), restes du classeur : jamais servies.
- **Une cellule vide est un mois absent**, jamais un zéro ; `0` serait une
  mesure.

La source se cite, d'où `ATTRIBUTION` ; la licence du fichier n'est pas écrite
sur la page lue le 2027-01-01, elle n'est donc pas affirmée ici.
"""

from __future__ import annotations

import csv
import html
import io
import re
from dataclasses import dataclass

import httpx

from app.config import FAO_RATE_BURST, FAO_RATE_LIMIT_PER_SEC
from app.services.rate_limiter import RateLimiter
from app.services.source_calls import count_calls

SOURCE = "fao"
ATTRIBUTION = "Source : FAO, Indice FAO des prix des produits alimentaires"
USER_AGENT = "FinTerminal/1.0"
TIMEOUT_SECONDS = 60.0
PAGE_URL = "https://www.fao.org/worldfoodsituation/foodpricesindex/en/"
#: Plafond d'une réponse : 65 178 octets pour la page, 48 318 pour le CSV, le
#: 2027-01-01. Au-delà, ce n'est pas ce qu'on a mesuré.
MAX_BYTES = 2 * 1024 * 1024
BASE = "2014-2016=100"
TITLE = "FAO Food Price Index"
DEFINITION = (
    "Mesure de la variation mensuelle des prix internationaux d'un panier de "
    "produits alimentaires : moyenne des cinq indices de groupe (viande, "
    "produits laitiers, céréales, huiles végétales, sucre), pondérés par la "
    "part moyenne de chaque groupe dans les exportations sur 2014-2016. "
    "Prix nominaux, base 100 en 2014-2016."
)

#: Clé servie → (colonne du fichier, libellé). L'ordre est celui du fichier.
SERIES: dict[str, tuple[str, str]] = {
    "food": ("Food Price Index", "Indice général"),
    "meat": ("Meat", "Viande"),
    "dairy": ("Dairy", "Produits laitiers"),
    "cereals": ("Cereals", "Céréales"),
    "oils": ("Oils", "Huiles végétales"),
    "sugar": ("Sugar", "Sucre"),
}
HEADER = ["Date", *(column for column, _ in SERIES.values())]

#: Limiteur PROPRE à la FAO (garde de R108 : un limiteur par fournisseur).
FAO_LIMITER = RateLimiter(FAO_RATE_LIMIT_PER_SEC, capacity=FAO_RATE_BURST)

_MONTH = re.compile(r"(\d{4})-(0[1-9]|1[0-2])")
_CSV_LINK = re.compile(r"""href=["']([^"']*/food_price_indices_data\.csv[^"']*)["']""")


class FaoFormatError(ValueError):
    """Le fichier ou la page ne portent pas ce que la mesure a vu."""


@dataclass(frozen=True)
class Observation:
    series: str
    month: str  # `AAAA-MM`
    value: float


@dataclass(frozen=True)
class Download:
    url: str
    observations: list[Observation]


def _trim(row: list[str]) -> list[str]:
    while row and not row[-1].strip():
        row = row[:-1]
    return row


def parse_csv(text: str) -> list[Observation]:
    """Le CSV tel que servi. Lève `FaoFormatError` s'il a changé de forme."""
    rows = list(csv.reader(io.StringIO(text)))
    if len(rows) < 5:
        raise FaoFormatError(f"{len(rows)} lignes : ni titre, ni en-tête, ni données")
    if _trim(rows[0]) != [TITLE]:
        raise FaoFormatError(f"titre inattendu : {_trim(rows[0])}")
    if _trim(rows[1]) != [BASE]:
        raise FaoFormatError(f"base inattendue : {_trim(rows[1])}")
    if _trim(rows[2]) != HEADER:
        raise FaoFormatError(f"en-tête inattendu : {_trim(rows[2])}")
    if _trim(rows[3]):
        raise FaoFormatError(f"la ligne 4 devait être vide : {_trim(rows[3])}")
    out: list[Observation] = []
    previous = ""
    for row in rows[4:]:
        # Seules les sept colonnes NOMMÉES sont lues : au-delà, des valeurs
        # sans en-tête (mesure du 2027-01-01), qui ne sont pas une série.
        cells = row[: len(HEADER)]
        if not any(c.strip() for c in cells):
            continue
        month = cells[0].strip()
        if not _MONTH.fullmatch(month):
            raise FaoFormatError(f"mois illisible : {month!r}")
        if month <= previous:
            raise FaoFormatError(f"mois hors d'ordre ou en double : {month}")
        previous = month
        for key, cell in zip(SERIES, cells[1:] + [""] * (len(HEADER) - len(cells))):
            if not cell.strip():
                continue  # mois absent pour ce groupe, jamais un zéro
            try:
                out.append(Observation(key, month, float(cell)))
            except ValueError as exc:
                raise FaoFormatError(f"valeur illisible en {month} ({key}) : {cell!r}") from exc
    if not out:
        raise FaoFormatError("aucun mois dans le fichier")
    return out


def csv_link(page: str) -> str:
    """L'adresse du CSV, relevée sur la page de l'indice."""
    found = _CSV_LINK.search(page)
    if not found:
        raise FaoFormatError("lien du CSV absent de la page de l'indice")
    return html.unescape(found.group(1))


class FaoClient:
    """La page, puis le CSV qu'elle lie. Deux requêtes par passage, aucune clé."""

    def __init__(self, http: httpx.AsyncClient | None = None, limiter: RateLimiter | None = None) -> None:
        self._own = http is None
        self._http = http or count_calls(httpx.AsyncClient(
            timeout=TIMEOUT_SECONDS,
            headers={"User-Agent": USER_AGENT},
            follow_redirects=True,
        ), "fao_food_prices")
        # Injectable pour les tests ; en production tout le monde partage `FAO_LIMITER`.
        self.limiter = limiter or FAO_LIMITER

    async def close(self) -> None:
        if self._own:
            await self._http.aclose()

    async def _get(self, url: str) -> httpx.Response:
        await self.limiter.acquire()
        response = await self._http.get(url)
        response.raise_for_status()
        if len(response.content) > MAX_BYTES:
            raise FaoFormatError(f"réponse au-delà de {MAX_BYTES} octets : {url}")
        return response

    async def read(self) -> Download:
        """Lève `httpx.HTTPError` (refus compris) ou `FaoFormatError`."""
        url = csv_link((await self._get(PAGE_URL)).text)
        return Download(url, parse_csv((await self._get(url)).text))
