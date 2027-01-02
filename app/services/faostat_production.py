"""FAOSTAT — la production des quinze produits des badges, par pays, depuis 1961 (R154, R163, lot P22).

Lu par la quatrième étape du job quotidien `bis`
(`scripts/refresh_faostat_production.py`), jamais à la requête. Mesures :
`docs/phase0/p22-faostat.md` (`python -m scripts.measure_p22_faostat`, R153)
et `docs/phase0/r163-faostat-elargi.md` (`python -m scripts.measure_r163_faostat_elargi`).

- **L'archive entière ne se stocke pas** : 34,5 Mo compressés, 4 288 090
  lignes au 2026-12-31. Elle se lit EN FLUX, ligne à ligne, et seul le panel
  entre en base (10 218 lignes sur quinze produits, 0,24 % du fichier).
- **Le panel suit les règles écrites AVANT les mesures**, recopiées ici
  (`tests/test_faostat_production.py` compare) : les huit cultures de R153
  (culture brute), puis les sept produits de R163 (le produit ÉCHANGÉ : fibre de
  coton égrenée, huiles brutes, viandes ; jamais une culture déjà servie en
  repli) ; élément `Production` en tonnes, les dix premiers pays de la
  DERNIÈRE année DU PRODUIT, plus `World`.
- **La dernière année est celle du produit, pas du fichier** (R163) : la fibre
  de coton et les deux huiles s'arrêtent en 2024 quand le fichier va jusqu'en
  2025 ; classées sur 2025, elles n'avaient aucun pays et le panel entier
  levait. Pour les huit cultures de R153, c'est 2025 : leur panel est inchangé.
- **La Chine (code 351) est écartée** : c'est la SOMME de la Chine
  continentale (41), de Hong Kong, de Macao et de Taïwan, exacte à la tonne
  (blé 2025 : 140 072 000 = 140 070 000 + 2 000). La garder comptait la Chine
  deux fois et faisait tomber le dixième pays (R153, constat 1).
- **Le drapeau de chaque valeur voyage avec elle** (`A` officiel, `E` estimé,
  `I` imputé, `X` organisation externe), et sa légende se LIT dans l'archive
  (`…_Flags.csv`), jamais écrite ici. Le café centrafricain (309 999 t en 2025,
  drapeau `I`) est publié ainsi : on ne le corrige pas.
- **Une valeur vide est absente**, jamais un zéro (1 425 sur les huit
  cultures, drapeau `M`).
- **On ne retélécharge que si l'archive a changé** : un `HEAD` par jour, son
  `ETag` comparé à celui de la base (mesure du 2027-01-02 : `ETag`,
  `Last-Modified` et `Content-Length` servis par CloudFront).

La source se cite, d'où `ATTRIBUTION` ; la licence n'a pas été relue à ce lot,
elle n'est donc pas affirmée ici.
"""

from __future__ import annotations

import csv
import io
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import IO

import httpx

from app.config import FAOSTAT_RATE_BURST, FAOSTAT_RATE_LIMIT_PER_SEC
from app.services.rate_limiter import RateLimiter
from app.services.source_calls import count_calls

SOURCE = "faostat"
DATASET = "QCL"
ATTRIBUTION = "Source : FAO, FAOSTAT, Production : cultures et produits de l'élevage (QCL)"
URL = "https://bulks-faostat.fao.org/production/Production_Crops_Livestock_E_All_Data_(Normalized).zip"
USER_AGENT = "FinTerminal/1.0"
TIMEOUT_SECONDS = 300.0
#: 34 547 548 octets le 2026-12-31 ; au-delà de 80 Mo, ce n'est plus ce qu'on a mesuré.
MAX_BYTES = 80 * 1024 * 1024

TOP = 10
WORLD_CODE = 5000
#: FAOSTAT range ses agrégats (monde, continents, groupes) à partir de 5000.
AGGREGATES_FROM = 5000
#: Zone composite → ses parties. Chine = continent + Hong Kong + Macao + Taïwan.
COMPOSITES: dict[int, tuple[int, ...]] = {351: (41, 96, 128, 214)}

#: Clé servie → (noms FAOSTAT acceptés, libellé). « Rice, paddy » est l'ancien
#: nom du riz, « Rice » celui de l'archive du 2026-12-31 : les deux acceptés.
#: Les sept de R163 n'ont qu'UN nom, celui que la règle ordonnée a retenu : un
#: second nom ferait mêler deux produits (fibre et graine de coton) sous une clé.
PANEL: dict[str, tuple[tuple[str, ...], str]] = {
    "riz": (("Rice", "Rice, paddy"), "Riz (paddy)"),
    "ble": (("Wheat",), "Blé"),
    "mais": (("Maize (corn)",), "Maïs"),
    "soja": (("Soya beans",), "Soja"),
    "cafe": (("Coffee, green",), "Café vert"),
    "cacao": (("Cocoa beans",), "Fèves de cacao"),
    "sucre": (("Sugar cane",), "Canne à sucre"),
    "huile_de_palme": (("Oil palm fruit",), "Fruit du palmier à huile"),
    "orge": (("Barley",), "Orge"),
    "coton": (("Cotton lint, ginned",), "Coton (fibre égrenée)"),
    "huile_de_soja": (("Soya bean oil",), "Huile de soja"),
    "huile_de_colza": (("Rapeseed or canola oil, crude",), "Huile de colza (brute)"),
    "boeuf": (("Meat of cattle with the bone, fresh or chilled",), "Viande bovine (carcasse)"),
    "porc": (("Meat of pig with the bone, fresh or chilled",), "Viande porcine (carcasse)"),
    "volaille": (("Meat of chickens, fresh or chilled",), "Viande de poulet"),
}
_ITEMS = {name: crop for crop, (names, _) in PANEL.items() for name in names}
ELEMENT = "Production"
UNIT = "t"
COLUMNS = ("Area Code", "Area", "Item", "Element", "Year", "Unit", "Value", "Flag")

#: Limiteur PROPRE à FAOSTAT (garde de R108 : un limiteur par fournisseur).
FAOSTAT_LIMITER = RateLimiter(FAOSTAT_RATE_LIMIT_PER_SEC, capacity=FAOSTAT_RATE_BURST)


class FaostatFormatError(ValueError):
    """L'archive ne porte pas ce que la mesure a vu."""


@dataclass(frozen=True)
class Row:
    crop: str
    area_code: int
    area: str
    year: int
    tonnes: float
    flag: str


@dataclass(frozen=True)
class Panel:
    rows: list[Row]
    rows_read: int
    first_year: int
    last_year: int
    flags: dict[str, str]
    items: dict[str, str]  # clé servie → nom FAOSTAT lu


@dataclass(frozen=True)
class Head:
    etag: str | None
    last_modified: str | None
    content_length: int | None


def _members(z: zipfile.ZipFile) -> tuple[str, str]:
    names = z.namelist()
    data = [n for n in names if n.endswith("(Normalized).csv")]
    flags = [n for n in names if n.endswith("_Flags.csv")]
    if len(data) != 1 or len(flags) != 1:
        raise FaostatFormatError(f"membres inattendus : {names}")
    return data[0], flags[0]


def _flags(raw: IO[bytes]) -> dict[str, str]:
    reader = csv.reader(io.TextIOWrapper(raw, encoding="utf-8-sig", newline=""))
    header = [c.strip() for c in next(reader, [])]
    if header != ["Flag", "Description"]:
        raise FaostatFormatError(f"légende des drapeaux inattendue : {header}")
    return {r[0].strip(): r[1].strip() for r in reader if r and r[0].strip()}


def parse_archive(path: Path) -> Panel:
    """Lit l'archive EN FLUX et rend le panel. Lève `FaostatFormatError`."""
    try:
        z = zipfile.ZipFile(path)
    except zipfile.BadZipFile as exc:
        raise FaostatFormatError(f"archive illisible : {exc}") from exc
    with z:
        data, flags_member = _members(z)
        with z.open(flags_member) as raw:
            flags = _flags(raw)
        kept: dict[str, dict[int, dict[int, tuple[float, str]]]] = {}
        areas: dict[int, str] = {}
        items: dict[str, str] = {}
        years: set[int] = set()
        rows_read = 0
        with z.open(data) as raw:
            reader = csv.DictReader(io.TextIOWrapper(raw, encoding="utf-8-sig", newline=""))
            missing = [c for c in COLUMNS if c not in (reader.fieldnames or [])]
            if missing:
                raise FaostatFormatError(f"colonnes absentes : {missing}")
            for line in reader:
                rows_read += 1
                try:
                    year = int(line["Year"])
                except ValueError as exc:
                    raise FaostatFormatError(f"année illisible : {line['Year']!r}") from exc
                years.add(year)
                crop = _ITEMS.get(line["Item"])
                if crop is None or line["Element"] != ELEMENT:
                    continue
                if line["Unit"] != UNIT:
                    raise FaostatFormatError(f"{line['Item']} en {line['Unit']!r}, pas en tonnes")
                items[crop] = line["Item"]
                code = int(line["Area Code"])
                areas[code] = line["Area"]
                value = line["Value"].strip()
                if not value:
                    continue  # valeur absente à la source, jamais un zéro
                try:
                    tonnes = float(value)
                except ValueError as exc:
                    raise FaostatFormatError(f"valeur illisible : {value!r}") from exc
                kept.setdefault(crop, {}).setdefault(code, {})[year] = (tonnes, line["Flag"].strip())
    if not years:
        raise FaostatFormatError("aucune ligne dans l'archive")
    last = max(years)
    absent = [c for c in PANEL if c not in kept]
    if absent:
        raise FaostatFormatError(f"cultures absentes : {absent}")
    rows: list[Row] = []
    for crop in PANEL:
        zones = kept[crop]
        # L'année du PRODUIT (R163) : 2024 pour la fibre de coton et les huiles.
        crop_last = max(year for series in zones.values() for year in series)
        countries = sorted(
            (code for code, series in zones.items()
             if code < AGGREGATES_FROM and code not in COMPOSITES and crop_last in series),
            key=lambda code: -zones[code][crop_last][0],
        )[:TOP]
        if len(countries) < TOP or WORLD_CODE not in zones:
            raise FaostatFormatError(f"{crop} : {len(countries)} pays en {crop_last}, monde "
                                     f"{'présent' if WORLD_CODE in zones else 'absent'}")
        for code in [*countries, WORLD_CODE]:
            rows.extend(Row(crop, code, areas[code], year, tonnes, flag)
                        for year, (tonnes, flag) in sorted(zones[code].items()))
    return Panel(rows, rows_read, min(years), last, flags, items)


class FaostatClient:
    """Un `HEAD` sur l'archive, et son téléchargement en flux. Aucune clé."""

    def __init__(self, http: httpx.AsyncClient | None = None, limiter: RateLimiter | None = None) -> None:
        self._own = http is None
        self._http = http or count_calls(httpx.AsyncClient(
            timeout=TIMEOUT_SECONDS,
            headers={"User-Agent": USER_AGENT},
            follow_redirects=True,
        ), "faostat_production")
        # Injectable pour les tests ; en production tout le monde partage `FAOSTAT_LIMITER`.
        self.limiter = limiter or FAOSTAT_LIMITER

    async def close(self) -> None:
        if self._own:
            await self._http.aclose()

    async def head(self) -> Head:
        """Lève `httpx.HTTPError` (refus compris)."""
        await self.limiter.acquire()
        r = await self._http.head(URL)
        r.raise_for_status()
        length = r.headers.get("content-length")
        return Head(r.headers.get("etag"), r.headers.get("last-modified"),
                    int(length) if length and length.isdigit() else None)

    async def download(self, dest: Path) -> int:
        """Écrit l'archive dans `dest`, en flux. Lève `httpx.HTTPError` ou `FaostatFormatError`."""
        await self.limiter.acquire()
        written = 0
        async with self._http.stream("GET", URL) as r:
            r.raise_for_status()
            with dest.open("wb") as f:
                async for chunk in r.aiter_bytes(1 << 20):
                    written += len(chunk)
                    if written > MAX_BYTES:
                        raise FaostatFormatError(f"archive au-delà de {MAX_BYTES} octets")
                    f.write(chunk)
        return written
