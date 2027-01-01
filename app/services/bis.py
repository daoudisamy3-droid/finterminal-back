"""Client Banque des règlements internationaux (BRI / BIS) — fichiers complets.

Trois jeux, lus par le job `bis` (`scripts/refresh_bis.py`) et jamais à la
requête (`docs/parallele/vague1/mesure-bis.md`) :

- `WS_CBPOL` : taux directeurs de 49 zones, quotidiens depuis 1945 ;
- `WS_TC` : crédit total — ici SEULEMENT le secteur privé non financier en %
  du PIB, deux prêteurs (tous secteurs, banques), et les administrations
  publiques en % du PIB, valeur nominale et valeur de marché (R149-4a) ;
- `WS_CREDIT_GAP` : ratio crédit/PIB, sa tendance HP et l'écart, 44 zones.

**Par les fichiers complets, pas par l'API SDMX.** Mesuré le 2026-12-28 :
`stats.bis.org/api/*` répondait 503 (« all pods are down ») pendant toute la
mesure, et encore à la construction de ce client. Aucune tentative d'API n'est
codée : bâtir sur un service qu'on n'a jamais vu répondre serait coder une
forme supposée.

**Le format `csv_col` (une ligne par série, une colonne par date), jamais
`csv_flat`** : le plat de `WS_CBPOL` pèse 482 Mo décompressé, parce que chaque
ligne répète les notes de méthode ; le `csv_col` du même jeu pèse 285 Ko zippé,
5,5 Mo décompressé. Le CSV est lu EN FLUX dans l'archive (`ZipFile.open` +
`csv.reader`), ligne par ligne : seule l'archive (≤ 700 Ko) tient en mémoire.

**Taux directeurs : seulement les changements.** 666 037 valeurs quotidiennes
(week-ends reportés) pour 33 173 changements : on stocke la première valeur et
chaque changement ; la DERNIÈRE observation (sa date, sa période) va sur la
série (`bis_series.last_value_date`), pour que la date de fin se lise —
l'Argentine est figée au 2025-07-10. Entre deux points, la valeur est celle du
point précédent, jusqu'à `last_value_date` et pas au-delà. Les cases `NaN` (70 216 sur le quotidien) et vides sont des
jours sans observation publiée : rien n'est écrit, jamais un 0. La série
MENSUELLE de chaque zone n'est pas lue : elle se déduit de la quotidienne.

Pas de cache Redis : le fichier est lu une fois par jour par un job, et les
routes lisent Postgres (même arbitrage que `/presented-statements`). Limiteur
propre (`BIS_LIMITER`), comme chaque fournisseur du dépôt.

Conditions (data.bis.org/help/legal) : reproduction permise à condition de
citer la BRI comme source — d'où `ATTRIBUTION`, servie avec chaque réponse.
"""

from __future__ import annotations

import csv
import io
import logging
import re
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from email.utils import parsedate_to_datetime

import httpx

from app.config import BIS_RATE_BURST, BIS_RATE_LIMIT_PER_SEC
from app.services.rate_limiter import RateLimiter
from app.services.source_calls import count_calls

logger = logging.getLogger(__name__)

SOURCE = "bis"
ATTRIBUTION = "Source : BRI (Banque des règlements internationaux)"
BULK_URL = "https://data.bis.org/static/bulk/{dataset}_csv_col.zip"
USER_AGENT = "FinTerminal/1.0 (+data.bis.org bulk reader)"
TIMEOUT_SECONDS = 60.0

BIS_LIMITER = RateLimiter(BIS_RATE_LIMIT_PER_SEC, capacity=BIS_RATE_BURST)

DATASET_POLICY = "WS_CBPOL"
DATASET_CREDIT = "WS_TC"
DATASET_GAP = "WS_CREDIT_GAP"
DATASETS: tuple[str, ...] = (DATASET_POLICY, DATASET_CREDIT, DATASET_GAP)

#: Agrégats de `WS_TC` (pas des pays) : à marquer dans toute liste de zones.
AGGREGATES = frozenset({"G2", "4T", "5A", "5R"})

#: Zones pour lesquelles la BRI n'est PAS la référence du dépôt : FRED (Fed) et
#: la BCE (DFR) le sont. Mesuré le 2026-12-28 : le fichier BRI, figé au 22/12,
#: n'avait pas la hausse BCE du 23/12 (2,5 servi, 2,75 en vigueur).
REFERENCE_ELSEWHERE: dict[str, str] = {
    "US": (
        "FRED reste la référence pour les États-Unis (fourchette Fed, EFFR : "
        "/api/v1/macro/us/extended). La BRI sert le MILIEU de la fourchette "
        "cible, et son fichier avait 6 jours de retard le 2026-12-28."
    ),
    "XM": (
        "La BCE reste la référence pour la zone euro (DFR : "
        "/api/v1/macro/eu/series/ECB_MAIN_RATE). Le fichier BRI du 22/12/2026 "
        "n'avait pas la hausse du 23/12 (2,5 servi, 2,75 en vigueur)."
    ),
}

#: Depuis le 28/02/2022 la BRI ne reçoit plus de données russes (mesure §2.6).
AREA_NOTES: dict[str, str] = {
    "RU": (
        "Depuis le 28/02/2022, la BRI ne reçoit plus de données de la banque "
        "centrale russe et continue « where possible » depuis des sources "
        "publiques ou commerciales."
    ),
}

_DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_QUARTER = re.compile(r"^(\d{4})-Q([1-4])$")
_QUARTER_END = {1: (3, 31), 2: (6, 30), 3: (9, 30), 4: (12, 31)}


@dataclass
class Series:
    """Une série lue dans un fichier, prête à écrire."""

    dataset: str
    series_key: str
    ref_area: str
    ref_area_name: str
    measure: str
    frequency: str
    unit: str
    title: str | None
    method_note: str | None
    #: (période publiée, date de la valeur, valeur). Jamais de `None` : une case
    #: vide ou `NaN` n'est pas une observation.
    points: list[tuple[str, date, float]] = field(default_factory=list)
    compacted: bool = False
    #: Première et dernière OBSERVATION publiées (avant compactage).
    first_period: str | None = None
    last_period: str | None = None
    last_value_date: date | None = None


@dataclass
class BulkFile:
    """Une archive téléchargée, et ce que l'en-tête HTTP dit d'elle."""

    dataset: str
    url: str
    content: bytes
    last_modified: datetime | None
    etag: str | None


class BisFormatError(ValueError):
    """Le fichier n'a pas la forme mesurée le 2026-12-28 : on refuse, on ne devine pas."""


def quarter_end(period: str) -> date | None:
    m = _QUARTER.match(period)
    if not m:
        return None
    month, day = _QUARTER_END[int(m.group(2))]
    return date(int(m.group(1)), month, day)


def _number(cell: str) -> float | None:
    """Une case → nombre, ou `None` (vide, `NaN`). Jamais 0 par défaut."""
    cell = cell.strip()
    if not cell or cell.lower() == "nan":
        return None
    try:
        return float(cell)
    except ValueError as exc:
        raise BisFormatError(f"case non numérique : {cell!r}") from exc


def _rows(content: bytes) -> Iterator[list[str]]:
    """L'en-tête puis chaque ligne, lus EN FLUX dans l'archive."""
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        members = [i for i in archive.infolist() if i.filename.lower().endswith(".csv")]
        if len(members) != 1:
            raise BisFormatError(f"{len(members)} CSV dans l'archive, 1 attendu")
        with archive.open(members[0]) as raw:
            text = io.TextIOWrapper(raw, encoding="utf-8-sig", newline="")
            yield from csv.reader(text)


def _require(header: list[str], columns: tuple[str, ...], dataset: str) -> None:
    missing = [c for c in columns if c not in header]
    if missing:
        raise BisFormatError(f"{dataset} : colonnes absentes {missing}")


def compact_changes(points: list[tuple[str, date, float]]) -> list[tuple[str, date, float]]:
    """La première valeur et chaque changement ; la fin se lit sur la série."""
    out: list[tuple[str, date, float]] = []
    previous: float | None = None
    for point in points:
        if previous is None or point[2] != previous:
            out.append(point)
        previous = point[2]
    return out


def _bounds(points: list[tuple[str, date, float]]) -> dict[str, object]:
    return {
        "first_period": points[0][0],
        "last_period": points[-1][0],
        "last_value_date": points[-1][1],
    }


def parse_policy_rates(content: bytes) -> list[Series]:
    """`WS_CBPOL` : les séries QUOTIDIENNES, compactées en changements."""
    rows = _rows(content)
    header = list(next(rows))
    _require(header, ("FREQ", "REF_AREA", "Reference area", "COMPILATION", "Series"), DATASET_POLICY)
    idx = {name: i for i, name in enumerate(header)}
    day_cols = [(i, c) for i, c in enumerate(header) if _DAY.match(c)]
    if not day_cols:
        raise BisFormatError("WS_CBPOL : aucune colonne quotidienne")
    days = [(i, c, date.fromisoformat(c)) for i, c in day_cols]
    out: list[Series] = []
    for row in rows:
        if not row or row[idx["FREQ"]] != "D":
            continue
        points = []
        for i, period, day in days:
            value = _number(row[i]) if i < len(row) else None
            if value is not None:
                points.append((period, day, value))
        if not points:
            continue
        out.append(
            Series(
                dataset=DATASET_POLICY,
                series_key=row[idx["Series"]],
                ref_area=row[idx["REF_AREA"]],
                ref_area_name=row[idx["Reference area"]],
                measure="policy_rate",
                frequency="daily",
                # `csv_col` ne porte pas l'unité : celle du `csv_flat` mesuré
                # (« 368: Per cent per year »), la même pour les 98 séries.
                unit="percent_per_year",
                title=(row[idx["TITLE"]].strip() or None) if "TITLE" in idx else None,
                method_note=row[idx["COMPILATION"]].strip() or None,
                points=compact_changes(points),
                compacted=True,
                **_bounds(points),
            )
        )
    return out


def _quarter_cols(header: list[str]) -> list[tuple[int, str, date]]:
    cols = []
    for i, c in enumerate(header):
        end = quarter_end(c)
        if end is not None:
            cols.append((i, c, end))
    if not cols:
        raise BisFormatError("aucune colonne trimestrielle")
    return cols


def _quarter_points(row: list[str], cols: list[tuple[int, str, date]]) -> list[tuple[str, date, float]]:
    points = []
    for i, period, end in cols:
        value = _number(row[i]) if i < len(row) else None
        if value is not None:
            points.append((period, end, value))
    return points


#: `WS_TC` retenu : secteur privé non financier (P), en % du PIB (770), et 799 =
#: % du PIB aux parités de pouvoir d'achat, publié en plus pour les 4 agrégats.
_CREDIT_UNITS = {"770": "percent_of_gdp", "799": "percent_of_gdp_ppp"}
_CREDIT_LENDERS = {"A": "credit_private_all_lenders", "B": "credit_private_banks"}
#: Administrations publiques (G), tous prêteurs, % du PIB (770) : la BRI les
#: publie en valeur NOMINALE (47 zones) et de MARCHÉ (32), deux grandeurs
#: servies côte à côte. Mesuré le 2027-01-01 (R149-4a) : 19,5 pt d'écart au
#: Japon ; le nominal recoupe la dette brute du WEO (France fin 2025 : 115,5
#: contre 115,53). Dollars, monnaie locale et PPA des administrations : écartés.
_GOVERNMENT_VALUATIONS = {"N": "credit_government_nominal", "M": "credit_government_market"}


def _credit_measure(row: list[str], idx: dict[str, int]) -> tuple[str, str] | None:
    """(mesure, unité) d'une ligne retenue, ou `None`."""
    borrower = row[idx["TC_BORROWERS"]]
    if borrower == "P":
        unit = _CREDIT_UNITS.get(row[idx["UNIT_TYPE"]])
        measure = _CREDIT_LENDERS.get(row[idx["TC_LENDERS"]])
        if unit is None or measure is None:
            return None
        # Les agrégats publient les DEUX unités : la PPA garde sa mesure.
        return measure + ("_ppp" if unit == "percent_of_gdp_ppp" else ""), unit
    if borrower == "G" and row[idx["TC_LENDERS"]] == "A" and row[idx["UNIT_TYPE"]] == "770":
        measure = _GOVERNMENT_VALUATIONS.get(row[idx["VALUATION"]])
        return (measure, "percent_of_gdp") if measure else None
    return None


def parse_credit(content: bytes) -> list[Series]:
    """`WS_TC` : crédit au secteur privé non financier (deux prêteurs) et aux
    administrations publiques (deux valorisations), en % du PIB."""
    rows = _rows(content)
    header = list(next(rows))
    need = ("FREQ", "BORROWERS_CTY", "Borrowers' country", "TC_BORROWERS", "TC_LENDERS",
            "VALUATION", "UNIT_TYPE", "TC_ADJUST", "Series")
    _require(header, need, DATASET_CREDIT)
    idx = {name: i for i, name in enumerate(header)}
    cols = _quarter_cols(header)
    out: list[Series] = []
    for row in rows:
        if not row:
            continue
        kept = _credit_measure(row, idx)
        if kept is None:
            continue
        measure, unit = kept
        points = _quarter_points(row, cols)
        if not points:
            continue
        out.append(
            Series(
                dataset=DATASET_CREDIT,
                series_key=row[idx["Series"]],
                ref_area=row[idx["BORROWERS_CTY"]],
                ref_area_name=row[idx["Borrowers' country"]],
                measure=measure,
                frequency="quarterly",
                unit=unit,
                title=(row[idx["TITLE_TS"]].strip() or None) if "TITLE_TS" in idx else None,
                method_note=(
                    "Adjusted for breaks" if row[idx["TC_ADJUST"]] == "A" else None
                ),
                points=points,
                **_bounds(points),
            )
        )
    return out


_GAP_TYPES = {
    "A": ("credit_to_gdp_ratio", "percent_of_gdp"),
    "B": ("credit_to_gdp_trend_hp", "percent_of_gdp"),
    "C": ("credit_to_gdp_gap", "percentage_points_of_gdp"),
}


def parse_credit_gap(content: bytes) -> list[Series]:
    """`WS_CREDIT_GAP` : ratio, tendance (filtre HP) et écart, tels que publiés."""
    rows = _rows(content)
    header = list(next(rows))
    _require(header, ("FREQ", "BORROWERS_CTY", "Borrowers' country", "CG_DTYPE", "Series"), DATASET_GAP)
    idx = {name: i for i, name in enumerate(header)}
    cols = _quarter_cols(header)
    out: list[Series] = []
    for row in rows:
        if not row:
            continue
        kind = _GAP_TYPES.get(row[idx["CG_DTYPE"]])
        if kind is None:
            continue
        points = _quarter_points(row, cols)
        if not points:
            continue
        out.append(
            Series(
                dataset=DATASET_GAP,
                series_key=row[idx["Series"]],
                ref_area=row[idx["BORROWERS_CTY"]],
                ref_area_name=row[idx["Borrowers' country"]],
                measure=kind[0],
                frequency="quarterly",
                unit=kind[1],
                title=None,
                method_note=(
                    row[idx["Credit gap data type"]].strip() or None
                    if "Credit gap data type" in idx else None
                ),
                points=points,
                **_bounds(points),
            )
        )
    return out


PARSERS = {
    DATASET_POLICY: parse_policy_rates,
    DATASET_CREDIT: parse_credit,
    DATASET_GAP: parse_credit_gap,
}


def _http_date(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)


class BisClient:
    """Télécharge les archives `csv_col`. Aucune clé, User-Agent générique."""

    def __init__(self, http: httpx.AsyncClient | None = None) -> None:
        self._own = http is None
        self._http = http or count_calls(httpx.AsyncClient(
            timeout=TIMEOUT_SECONDS,
            headers={"User-Agent": USER_AGENT},
            follow_redirects=True,
        ), "bis")

    async def close(self) -> None:
        if self._own:
            await self._http.aclose()

    async def fetch_bulk(self, dataset: str) -> BulkFile:
        """L'archive d'un jeu. Lève `httpx.HTTPError` si le serveur refuse."""
        if dataset not in PARSERS:
            raise ValueError(f"jeu BRI inconnu : {dataset}")
        url = BULK_URL.format(dataset=dataset)
        await BIS_LIMITER.acquire()
        response = await self._http.get(url)
        response.raise_for_status()
        content_type = response.headers.get("content-type", "")
        if "zip" not in content_type and not response.content.startswith(b"PK"):
            raise BisFormatError(f"{dataset} : réponse non zip ({content_type})")
        return BulkFile(
            dataset=dataset,
            url=url,
            content=response.content,
            last_modified=_http_date(response.headers.get("last-modified")),
            etag=response.headers.get("etag"),
        )


def parse_bulk(bulk: BulkFile) -> list[Series]:
    return PARSERS[bulk.dataset](bulk.content)
