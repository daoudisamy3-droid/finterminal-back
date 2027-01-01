"""NOAA — l'indice El Niño, en deux versions : RONI (officiel) et ONI (R151, lot P22).

Lu par la seconde étape du job quotidien `bis` (`scripts/refresh_climat_oni.py`),
jamais à la requête. Mesure : `docs/phase0/climat-oni.md`
(`python -m scripts.measure_r151_oni`), après R108
(`docs/phase0/r108-offre-demande-physique.md`, « C3 »).

- **Deux fichiers texte, sans clé**, liés depuis la page des indices du CPC
  (`/data/indices/`, lue le 2027-01-01) : `oni.ascii.txt` (23 075 octets,
  `SEAS YR TOTAL ANOM`) et `RONI.ascii.txt` (14 768 octets, `SEAS YR ANOM`),
  922 saisons chacun, DJF 1950 → SON 2026.
- **Le RONI est l'indice OFFICIEL depuis le 2026-02-01** (NWS Public
  Information Statement 26-05, du 2026-01-13) ; l'ONI reste publié « pour la
  continuité ». Les deux sont servis, jamais mêlés : 2,15 contre 2,73 en SON 2026.
- **Une saison est une moyenne glissante de trois mois** (`DJF` = décembre,
  janvier, février), datée par l'année de son mois central, comme dans le
  fichier. Une saison non publiée est absente, jamais interpolée.
- **Le seuil se lit sur la valeur ARRONDIE au dixième** (la demie vers le
  haut : −0,45 → −0,4), puis ±0,5 sur au moins cinq saisons consécutives :
  cette règle reproduit les 922 cellules colorées du tableau ONI v6 de la NOAA,
  la valeur brute en manque 42 (mesure du 2027-01-01).

Licence : domaine public (œuvre du gouvernement fédéral des États-Unis). La
source se cite, d'où `ATTRIBUTION`.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_FLOOR, Decimal

import httpx

from app.config import NOAA_RATE_BURST, NOAA_RATE_LIMIT_PER_SEC
from app.services.rate_limiter import RateLimiter
from app.services.source_calls import count_calls

SOURCE = "noaa_cpc"
ATTRIBUTION = "Source : NOAA, Climate Prediction Center (CPC)"
USER_AGENT = "FinTerminal/1.0"
TIMEOUT_SECONDS = 60.0
#: Plafond d'un fichier : 23 075 octets mesurés pour le plus gros, le
#: 2027-01-01. Au-delà, le fichier n'est pas celui qu'on a mesuré.
MAX_BYTES = 1024 * 1024

#: Limiteur PROPRE à la NOAA, jamais celui de la BRI qui la précède dans le job.
NOAA_LIMITER = RateLimiter(NOAA_RATE_LIMIT_PER_SEC, capacity=NOAA_RATE_BURST)

SEASONS: tuple[str, ...] = (
    "DJF", "JFM", "FMA", "MAM", "AMJ", "MJJ", "JJA", "JAS", "ASO", "SON", "OND", "NDJ",
)
THRESHOLD = 0.5
#: « five or more consecutive, overlapping three-month seasons » (PIS 26-05).
EPISODE_MIN_SEASONS = 5

PIS_URL = "https://www.weather.gov/media/notification/pdf_2026/pns26-05_Relative_ONI.pdf"
TABLE_URL = "https://www.cpc.ncep.noaa.gov/products/analysis_monitoring/enso/oni/v6/"


@dataclass(frozen=True)
class EnsoIndex:
    key: str
    url: str
    official: bool
    name: str
    definition: str


INDICES: dict[str, EnsoIndex] = {
    "roni": EnsoIndex(
        key="roni",
        url="https://www.cpc.ncep.noaa.gov/data/indices/RONI.ascii.txt",
        official=True,
        name="Relative Oceanic Niño Index (RONI)",
        definition=(
            "Moyenne glissante de trois mois de l'anomalie de température de "
            "surface de la mer dans la région Niño 3.4 (5°N-5°S, 120°-170°O), "
            "MOINS l'anomalie moyenne des tropiques (20°N-20°S), remise à "
            "l'amplitude de l'indice classique. Indice officiel de la NOAA "
            "depuis le 1er février 2026 (PIS 26-05)."
        ),
    ),
    "oni": EnsoIndex(
        key="oni",
        url="https://www.cpc.ncep.noaa.gov/data/indices/oni.ascii.txt",
        official=False,
        name="Oceanic Niño Index (ONI), ERSST v6",
        definition=(
            "Moyenne glissante de trois mois de l'anomalie de température de "
            "surface de la mer dans la région Niño 3.4 (5°N-5°S, 120°-170°O), "
            "sur des périodes de base centrées de 30 ans mises à jour tous les "
            "5 ans. Indice historique, publié pour la continuité depuis que le "
            "RONI est officiel."
        ),
    ),
}
DEFAULT_INDEX = "roni"


class ClimatOniFormatError(ValueError):
    """Le fichier ne porte pas ce que la mesure a vu."""


@dataclass(frozen=True)
class Season:
    year: int
    season: str
    anomaly: float
    #: Température absolue (°C), servie par le seul fichier ONI.
    total: float | None = None

    @property
    def ordinal(self) -> int:
        return self.year * 12 + SEASONS.index(self.season)


def parse_text(text: str) -> list[Season]:
    """Le fichier tel que servi. Lève `ClimatOniFormatError` s'il a changé de forme."""
    lines = [line.split() for line in text.splitlines() if line.strip()]
    if not lines:
        raise ClimatOniFormatError("fichier vide")
    header = lines[0]
    if header[:2] != ["SEAS", "YR"] or header[-1] != "ANOM":
        raise ClimatOniFormatError(f"en-tête inattendu : {' '.join(header)}")
    total_at = header.index("TOTAL") if "TOTAL" in header else None
    out: list[Season] = []
    seen: set[tuple[int, str]] = set()
    for parts in lines[1:]:
        if len(parts) != len(header):
            raise ClimatOniFormatError(f"ligne de {len(parts)} colonnes : {' '.join(parts)}")
        season, year = parts[0], parts[1]
        if season not in SEASONS:
            raise ClimatOniFormatError(f"saison inconnue : {season}")
        try:
            row = Season(
                year=int(year),
                season=season,
                anomaly=float(parts[-1]),
                total=float(parts[total_at]) if total_at is not None else None,
            )
        except ValueError as exc:
            raise ClimatOniFormatError(f"valeur illisible : {' '.join(parts)}") from exc
        if (row.year, row.season) in seen:
            raise ClimatOniFormatError(f"saison en double : {season} {year}")
        seen.add((row.year, row.season))
        out.append(row)
    return sorted(out, key=lambda r: r.ordinal)


def tenth(value: float) -> float:
    """Au dixième, la demie vers le haut : l'arrondi qui sert au SEUIL.

    Mesuré le 2027-01-01 (`scripts/measure_r151_oni.py`) : il reproduit les
    922 couleurs du tableau ONI v6 (−0,45 n'y est pas colorée en MAM 1976,
    1988 et 2006, 0,45 l'est). Trois valeurs ÉCRITES du tableau s'arrondissent
    autrement (0,95 → 0,9 en DJF 1964 et AMJ 2026, −0,85 → −0,9 en JFM 2021),
    aucune près du seuil : seule la valeur brute est servie."""
    d = Decimal(str(value)) * 10
    return float((d + Decimal("0.5")).to_integral_value(rounding=ROUND_FLOOR) / 10)


def side(value: float) -> str:
    """`warm` (≥ +0,5), `cold` (≤ −0,5) ou `neutral`, sur la valeur arrondie."""
    rounded = tenth(value)
    if rounded >= THRESHOLD:
        return "warm"
    if rounded <= -THRESHOLD:
        return "cold"
    return "neutral"


def _runs(rows: list[Season]) -> list[list[Season]]:
    """Suites de saisons CONSÉCUTIVES du même côté du seuil. Un trou les coupe."""
    runs: list[list[Season]] = []
    for row in rows:
        if runs and side(runs[-1][-1].anomaly) == side(row.anomaly) \
                and runs[-1][-1].ordinal + 1 == row.ordinal:
            runs[-1].append(row)
        else:
            runs.append([row])
    return runs


def _label(row: Season) -> dict[str, object]:
    return {"year": row.year, "season": row.season}


def episodes(rows: list[Season]) -> list[dict[str, object]]:
    """Les épisodes de la règle publiée : cinq saisons ou plus au-delà du seuil.

    `ongoing` : l'épisode atteint la dernière saison publiée — il n'est pas
    fini, et rien n'est dit de sa suite."""
    out: list[dict[str, object]] = []
    last = rows[-1].ordinal if rows else None
    for run in _runs(rows):
        kind = side(run[0].anomaly)
        if kind == "neutral" or len(run) < EPISODE_MIN_SEASONS:
            continue
        peak = max(run, key=lambda r: abs(r.anomaly))
        out.append({
            "phase": "el_nino" if kind == "warm" else "la_nina",
            "start": _label(run[0]),
            "end": _label(run[-1]),
            "seasons": len(run),
            "peak": {**_label(peak), "value": peak.anomaly},
            "ongoing": run[-1].ordinal == last,
        })
    return out


def current_run(rows: list[Season]) -> dict[str, object] | None:
    """La suite qui finit à la dernière saison publiée, même sous cinq saisons."""
    if not rows:
        return None
    run = _runs(rows)[-1]
    return {
        "side": side(run[0].anomaly),
        "seasons": len(run),
        "since": _label(run[0]),
        "meets_episode_length": len(run) >= EPISODE_MIN_SEASONS,
    }


def last_month(row: Season) -> tuple[int, int]:
    """Le dernier mois couvert par une saison : janvier suivant pour `NDJ`."""
    month = SEASONS.index(row.season) + 2  # mois central + 1
    return (row.year + 1, month - 12) if month > 12 else (row.year, month)


class ClimatOniClient:
    """Un téléchargement par fichier et par passage. Aucune clé."""

    def __init__(self, http: httpx.AsyncClient | None = None, limiter: RateLimiter | None = None) -> None:
        self._own = http is None
        self._http = http or count_calls(httpx.AsyncClient(
            timeout=TIMEOUT_SECONDS,
            headers={"User-Agent": USER_AGENT},
            follow_redirects=True,
        ), "climat_oni")
        # Injectable pour les tests ; en production tout le monde partage `NOAA_LIMITER`.
        self.limiter = limiter or NOAA_LIMITER

    async def close(self) -> None:
        if self._own:
            await self._http.aclose()

    async def read(self, key: str) -> list[Season]:
        """Lève `httpx.HTTPError` (refus compris) ou `ClimatOniFormatError`."""
        await self.limiter.acquire()
        response = await self._http.get(INDICES[key].url)
        response.raise_for_status()
        if len(response.content) > MAX_BYTES:
            raise ClimatOniFormatError(f"fichier au-delà de {MAX_BYTES} octets")
        return parse_text(response.text)
