"""USGS — production et réserves des métaux par pays, « Mineral Commodity Summaries » (R162, lot P22).

Lu par la troisième étape du job hebdomadaire `worldbank_wdi`
(`scripts/refresh_usgs_minerals.py`), jamais à la requête. Mesure :
`docs/phase0/p22-usgs.md` (R156, `python -m scripts.measure_p22_usgs`).

- **L'adresse se relève au catalogue** ScienceBase à chaque passage, jamais
  mémorisée : le nom du fichier porte l'année de l'édition
  (`MCS2026_Commodities_Data.csv`), donc une édition neuve est une adresse
  neuve. L'hôte a mis **38 s** à répondre à la recherche (R156) : délai de 170 s.
- **Un instantané, pas une série** : deux années de production (2024, 2025
  estimée) et une de réserves par édition. Chaque ligne porte son édition.
- **Neuf produits** : les huit métaux des badges de S20, plus la bauxite, sous
  son nom de minerai — l'USGS y range les réserves de l'aluminium, qui n'a que
  sa production de fonderie (R156).
- **Une case non numérique n'est jamais 0** : `W` (retenu par l'USGS, 2 cases
  du lithium et 2 de la bauxite), `NA`, le tiret (9 du cuivre, 16 de la
  bauxite), et `>9,100,000` (nickel, deux réserves données en borne basse,
  vues à R162 et non à R156) : `value` à `null` avec sa raison, la borne basse
  à part.
- Les agrégats (`World total`, `Other countries`) sont servis tels que publiés,
  marqués, jamais comptés comme des pays.

Licence : domaine public, « This work is marked with the Creative Commons Zero
v1.0 Universal (CC0-1.0) public domain dedication », lu sur la fiche de
l'édition 2026 (DOI 10.5066/P1WKQ63T) le 2027-01-02.
"""

from __future__ import annotations

import csv
import hashlib
import io
import re
from dataclasses import dataclass
from datetime import date

import httpx

from app.services.source_calls import count_calls

SOURCE = "usgs"
ATTRIBUTION = "Source : USGS (U.S. Geological Survey), Mineral Commodity Summaries, domaine public (CC0)"
CATALOGUE_URL = "https://www.sciencebase.gov/catalog/items"
ITEM_URL = "https://www.sciencebase.gov/catalog/item/"
SEARCH = "Mineral Commodity Summaries data release"
TITLE_RE = re.compile(r"^Mineral Commodity Summaries (\d{4}) Data Release$")
FILE_NAME = "MCS{edition}_Commodities_Data.csv"
USER_AGENT = "FinTerminal/1.0"
#: 38 s mesurées à la recherche du catalogue (R156), un premier essai à 25 s a expiré.
TIMEOUT_SECONDS = 170.0
#: 3 189 010 octets mesurés le 2027-01-02 ; au-delà de 20 Mo ce n'est pas le fichier mesuré.
MAX_BYTES = 20 * 1024 * 1024
#: Le fichier est en cp1252 (le tiret cadratin y est l'octet 0x97), mesuré à R156.
ENCODING = "cp1252"

#: Clé servie → nom de produit de l'USGS. Les huit de S20, plus la bauxite.
PANEL: dict[str, str] = {
    "cuivre": "Copper",
    "aluminium": "Aluminum",
    "bauxite": "Bauxite",
    "nickel": "Nickel",
    "zinc": "Zinc",
    "minerai_de_fer": "Iron Ore",
    "lithium": "Lithium",
    "or": "Gold",
    "argent": "Silver",
}
AGGREGATE_RE = re.compile(r"^(world total|other countries|rest of world)", re.I)
REQUIRED_COLUMNS = ("Section", "Commodity", "Country", "Statistics", "Statistics_detail", "Unit", "Year", "Value", "Notes")

#: Raison de l'absence d'une valeur, par case de la source.
WITHHELD = "withheld_by_usgs"          # `W`
NOT_AVAILABLE = "not_available"        # `NA`
NONE_REPORTED = "none_reported"        # tiret
LOWER_BOUND = "lower_bound_only"       # `>9,100,000`
BLANK = "blank_at_source"
TEXT = "text_at_source"
DASHES = ("\u2014", "\u2013", "--", "-")


class UsgsFormatError(ValueError):
    """Le catalogue ou le fichier ne porte pas ce que la mesure a vu."""


@dataclass(frozen=True)
class Cell:
    value: float | None
    absent_reason: str | None
    lower_bound: float | None = None


@dataclass(frozen=True)
class Row:
    commodity: str  # clé de PANEL
    country: str
    statistic: str
    detail: str
    unit: str
    year: int
    raw: str
    cell: Cell
    notes: str | None
    is_aggregate: bool


@dataclass(frozen=True)
class Edition:
    edition: int
    item_id: str
    doi: str | None
    published_on: date | None
    rights: str
    file_name: str
    file_url: str


def _number(text: str) -> float | None:
    try:
        return float(text.replace(",", ""))
    except ValueError:
        return None


def classify(value: str | None) -> Cell:
    """Une case de valeur : un nombre, ou la RAISON de son absence. `W` n'est jamais 0."""
    t = (value or "").strip()
    if t == "":
        return Cell(None, BLANK)
    if t.upper() == "W":
        return Cell(None, WITHHELD)
    if t in DASHES:
        return Cell(None, NONE_REPORTED)
    if t.upper() in ("NA", "N/A"):
        return Cell(None, NOT_AVAILABLE)
    if t.startswith(">"):
        bound = _number(t[1:].strip())
        if bound is not None:
            return Cell(None, LOWER_BOUND, bound)
    number = _number(t)
    if number is None:
        return Cell(None, TEXT)
    return Cell(number, None)


def parse_csv(content: bytes) -> list[Row]:
    """Les lignes MONDIALES (par pays) des neuf produits du panel.

    Lève `UsgsFormatError` si une colonne manque ou si une année n'est pas un
    entier : on refuse plutôt que de deviner."""
    reader = csv.DictReader(io.StringIO(content.decode(ENCODING), newline=""))
    missing = [c for c in REQUIRED_COLUMNS if c not in (reader.fieldnames or [])]
    if missing:
        raise UsgsFormatError(f"colonnes absentes : {missing}")
    keys = {name: key for key, name in PANEL.items()}
    out: list[Row] = []
    for r in reader:
        key = keys.get(r["Commodity"])
        if key is None or not r["Section"].startswith("World"):
            continue
        try:
            year = int(r["Year"])
        except ValueError as exc:
            raise UsgsFormatError(f"année illisible : {r['Year']!r} ({r['Commodity']})") from exc
        out.append(Row(
            commodity=key,
            country=r["Country"].strip(),
            statistic=r["Statistics"].strip(),
            detail=r["Statistics_detail"].strip(),
            unit=r["Unit"].strip(),
            year=year,
            raw=(r["Value"] or "").strip(),
            cell=classify(r["Value"]),
            notes=(r["Notes"] or "").strip() or None,
            is_aggregate=bool(AGGREGATE_RE.match(r["Country"].strip())),
        ))
    return out


def _date(value: object) -> date | None:
    if not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def pick_edition(items: list[dict]) -> tuple[int, str]:
    """L'édition la plus récente du catalogue : (année, identifiant de la fiche)."""
    editions = {}
    for it in items:
        m = TITLE_RE.match(str(it.get("title", "")))
        if m:
            editions[int(m.group(1))] = str(it["id"])
    if not editions:
        raise UsgsFormatError("aucune édition « Mineral Commodity Summaries AAAA Data Release » au catalogue")
    year = max(editions)
    return year, editions[year]


def read_item(year: int, item_id: str, item: dict) -> Edition:
    """La fiche d'une édition : son fichier, sa licence, sa date, son DOI."""
    name = FILE_NAME.format(edition=year)
    files = [f for f in item.get("files", []) if f.get("name") == name]
    if len(files) != 1:
        raise UsgsFormatError(f"{name} : {len(files)} fichier(s) sur la fiche, 1 attendu")
    dates = {d.get("type"): d.get("dateString") for d in item.get("dates", [])}
    doi = next((i.get("key") for i in item.get("identifiers", []) if i.get("type") == "DOI"), None)
    return Edition(
        edition=year,
        item_id=item_id,
        doi=doi,
        published_on=_date(dates.get("Publication")),
        rights=(item.get("rights") or "").strip(),
        file_name=name,
        file_url=str(files[0]["url"]),
    )


@dataclass(frozen=True)
class Download:
    edition: Edition
    rows: list[Row]
    sha256: str
    size: int


class UsgsMineralsClient:
    """Trois requêtes par passage : la recherche, la fiche, le fichier. Aucune clé."""

    def __init__(self, http: httpx.AsyncClient | None = None) -> None:
        self._own = http is None
        self._http = http or count_calls(httpx.AsyncClient(
            timeout=TIMEOUT_SECONDS,
            headers={"User-Agent": USER_AGENT},
            follow_redirects=True,
        ), "usgs_minerals")

    async def close(self) -> None:
        if self._own:
            await self._http.aclose()

    async def read(self) -> Download:
        """Lève `httpx.HTTPError` (refus compris) ou `UsgsFormatError`."""
        search = await self._http.get(
            CATALOGUE_URL, params={"q": SEARCH, "format": "json", "max": 100, "fields": "title,id"}
        )
        search.raise_for_status()
        year, item_id = pick_edition(search.json().get("items", []))
        item = await self._http.get(ITEM_URL + item_id, params={"format": "json"})
        item.raise_for_status()
        edition = read_item(year, item_id, item.json())
        chunks: list[bytes] = []
        size = 0
        async with self._http.stream("GET", edition.file_url) as response:
            response.raise_for_status()
            async for chunk in response.aiter_bytes():
                size += len(chunk)
                if size > MAX_BYTES:
                    raise UsgsFormatError(f"fichier au-delà de {MAX_BYTES} octets")
                chunks.append(chunk)
        content = b"".join(chunks)
        return Download(edition, parse_csv(content), hashlib.sha256(content).hexdigest(), size)
