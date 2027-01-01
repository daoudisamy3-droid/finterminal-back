"""EIA — réserves de charbon des États, fichier complet `INTL` (R149-5b, lot P25).

Lu par la seconde étape du job hebdomadaire `worldbank_wdi`
(`scripts/refresh_eia_coal.py`), jamais à la requête. Mesure :
`docs/phase0/etats-charbon-eia.md` (`python -m scripts.measure_r149_5b_charbon_eia`).

- **Sans clé** : le fichier complet (`opendata/bulk/INTL.zip`, 16,7 Mo, 99,6 Mo
  décompressés) se télécharge librement, l'API v2 exige un compte. Une seule
  famille de réserves y figure, le charbon (`INTL.7-6-<entité>-MST.A`, 230
  séries, une seule unité : millions de tonnes courtes). Ni pétrole ni gaz.
- **Des valeurs RECONDUITES** : les 40 pays du panel ont la même valeur au
  moins trois ans de suite ; l'EIA la remet à jour par paliers (2008, 2009,
  2010, 2014, 2018, 2022 sur le panel). D'où `unchanged_since`, servi avec
  chaque série : une réserve « 2025 » peut être le chiffre de 2008.
- **`0` est une valeur, un marqueur n'en est pas une** : sept pays du panel
  publient 0 (Arabie saoudite, Suisse, Singapour…), et le fichier porte
  169 marqueurs non numériques (`--` 126, `NA` 23, `ie` 20), jamais écrits.
- **Cinq entités ne sont pas des pays ISO3** (`WORL`, `DEUW`, `NLDA`, `USIQ`,
  `HITZ`) : servies telles que publiées, marquées `is_country: false`.

Licence : domaine public (« U.S. government publications are in the public
domain and are not subject to copyright protection », page Copyrights and
Reuse de l'EIA lue le 2027-01-01 ; champ `copyright` : « None » sur les 230
séries). La source se cite, d'où `ATTRIBUTION`.

À R149 `curl` a reçu un 403 d'Akamai là où httpx a reçu un 200 : un refus
lève `httpx.HTTPStatusError`, nommé par le script, jamais avalé.
"""

from __future__ import annotations

import io
import json
import re
import zipfile
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime

import httpx

from app.services.source_calls import count_calls

SOURCE = "eia"
ATTRIBUTION = "Source : EIA (U.S. Energy Information Administration), International Energy Data"
BULK_URL = "https://www.eia.gov/opendata/bulk/INTL.zip"
USER_AGENT = "FinTerminal/1.0"
TIMEOUT_SECONDS = 180.0
#: Plafond du téléchargement : 16,7 Mo mesurés le 2027-01-01, trois fois moins
#: que ce plafond. Au-delà, le fichier n'est pas celui qu'on a mesuré.
MAX_BYTES = 50 * 1024 * 1024
UNIT = "million short tons"
#: `INTL.7-6-<entité>-<unité>.A` : activité 6 (réserves) du produit 7 (charbon).
SERIES_RE = re.compile(r"^INTL\.7-6-([A-Z0-9]+)-([A-Z]+)\.A$")


class EiaCoalFormatError(ValueError):
    """Le fichier ne porte pas ce que la mesure a vu."""


@dataclass
class CoalSeries:
    entity: str
    name: str | None
    units: str | None
    source_updated: datetime | None
    values: dict[int, float] = field(default_factory=dict)
    #: Marqueurs non numériques par année (`--`, `NA`, `ie`) : jamais des valeurs.
    markers: dict[int, str] = field(default_factory=dict)


def unchanged_since(values: dict[int, float]) -> int | None:
    """Première année de la dernière suite de valeurs identiques.

    Les années sans valeur numérique ne sont pas dans `values` : elles ne
    comptent pas comme un changement (règle fixée avant la mesure, R149-5b)."""
    years = sorted(values)
    if not years:
        return None
    last = values[years[-1]]
    since = years[-1]
    for year in reversed(years[:-1]):
        if values[year] != last:
            break
        since = year
    return since


def is_country(entity: str) -> bool:
    """Un code ISO3. `WORL`, `DEUW`, `NLDA`, `USIQ`, `HITZ` n'en sont pas."""
    return len(entity) == 3


def _updated(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def parse_lines(lines: Iterable[str]) -> list[CoalSeries]:
    """Les séries de réserves de charbon d'un fichier `INTL` décompressé."""
    out: list[CoalSeries] = []
    for line in lines:
        # Filtre textuel avant `json.loads` : 230 lignes utiles sur des
        # dizaines de milliers, le fichier décompressé pèse ~100 Mo.
        if '"INTL.7-6-' not in line:
            continue
        row = json.loads(line)
        match = SERIES_RE.match(row.get("series_id", ""))
        if not match:
            continue
        series = CoalSeries(
            entity=match.group(1),
            name=row.get("name"),
            units=row.get("units"),
            source_updated=_updated(row.get("last_updated")),
        )
        for period, value in row.get("data") or []:
            year = int(str(period)[:4])
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                series.values[year] = float(value)
            else:
                series.markers[year] = str(value)
        out.append(series)
    return out


def parse_zip(content: bytes) -> list[CoalSeries]:
    """Le zip tel que servi. Lève `EiaCoalFormatError` s'il n'est pas lisible."""
    try:
        archive = zipfile.ZipFile(io.BytesIO(content))
    except zipfile.BadZipFile as exc:
        raise EiaCoalFormatError("le fichier n'est pas un zip") from exc
    with archive:
        names = archive.namelist()
        if len(names) != 1:
            raise EiaCoalFormatError(f"{len(names)} fichiers dans le zip, 1 attendu")
        with archive.open(names[0]) as raw:
            series = parse_lines(io.TextIOWrapper(raw, encoding="utf-8"))
    units = {s.units for s in series}
    if units - {UNIT}:
        raise EiaCoalFormatError(f"unités inattendues : {sorted(map(str, units))}")
    return series


class EiaCoalClient:
    """Un téléchargement par passage. Aucune clé."""

    def __init__(self, http: httpx.AsyncClient | None = None) -> None:
        self._own = http is None
        self._http = http or count_calls(httpx.AsyncClient(
            timeout=TIMEOUT_SECONDS,
            headers={"User-Agent": USER_AGENT},
            follow_redirects=True,
        ), "eia_coal")

    async def close(self) -> None:
        if self._own:
            await self._http.aclose()

    async def read(self) -> list[CoalSeries]:
        """Lève `httpx.HTTPError` (refus compris) ou `EiaCoalFormatError`."""
        chunks: list[bytes] = []
        size = 0
        async with self._http.stream("GET", BULK_URL) as response:
            response.raise_for_status()
            async for chunk in response.aiter_bytes():
                size += len(chunk)
                if size > MAX_BYTES:
                    raise EiaCoalFormatError(f"fichier au-delà de {MAX_BYTES} octets")
                chunks.append(chunk)
        return parse_zip(b"".join(chunks))
