"""FMI — budget et dette des États, WEO et GDD, par l'API SDMX (R149-1, lot P25).

Lu par le job hebdomadaire `imf_fiscal` (`scripts/refresh_imf_fiscal.py`) et
jamais à la requête. Mesures : `docs/phase0/etats-budget-dette.md` (R149) et
`docs/phase0/etats-frontiere-estimation.md` (R149-1).

- **WEO** (`IMF.RES,WEO`) : recettes, dépenses, solde total, solde primaire,
  dette brute et dette nette des administrations publiques, en % du PIB, 1980
  → 2031. Les années au-delà de la frontière sont des PRÉVISIONS du FMI.
- **GDD** (`IMF.FAD,GDD`) : dette des administrations publiques et de
  l'administration centrale, en % du PIB, depuis 1950.

**XML SDMX 2.1 « structure-specific » seulement** : le JSON du FMI rend 500
(R113). **Une requête par flux, le panel dans la clé** : le FMI interdit
l'aspiration en masse.

**La frontière observé / estimation est un attribut de GROUPE**, pas de série
(mesuré le 2027-01-01) : `LATEST_ACTUAL_ANNUAL_DATA` vit dans l'élément
`Group` (`GROUP_COUNTRY__INDICATOR`) servi à côté des séries. R149 ne lisait
que les séries et l'a cru absent. Servie sur 228 couples sur 228 du WEO :
« 2025 » pour 34 pays, « FY2024/25 » ou « FY2025/26 » pour six, dont le
rattachement à l'année civile change d'un pays à l'autre (texte libre). D'où
`estimate_status`, qui ne tranche que ce que les deux bornes de l'exercice
tranchent. Le GDD ne porte AUCUN attribut : ses années ne sont pas marquées.

Conditions : données du FMI, citation demandée (`SUGGESTED_CITATION` du jeu),
d'où `ATTRIBUTION`, servie avec chaque réponse.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from xml.etree import ElementTree

import httpx

from app.config import IMF_SDMX_BASE_URL, IMF_SDMX_RATE_BURST, IMF_SDMX_RATE_LIMIT_PER_SEC
from app.services.rate_limiter import RateLimiter
from app.services.source_calls import count_calls

SOURCE = "imf"
ATTRIBUTION = (
    "Source : FMI — World Economic Outlook (WEO) et Global Debt Database (GDD), "
    "data.imf.org"
)
USER_AGENT = "FinTerminal/1.0 (+api.imf.org SDMX reader)"
TIMEOUT_SECONDS = 120.0
#: R113 : seul ce type rend 200 ; le JSON rend 500.
ACCEPT = "application/vnd.sdmx.structurespecificdata+xml;version=2.1"

IMF_SDMX_LIMITER = RateLimiter(IMF_SDMX_RATE_LIMIT_PER_SEC, capacity=IMF_SDMX_RATE_BURST)

DATASET_WEO = "weo"
DATASET_GDD = "gdd"
FLOWS: dict[str, str] = {DATASET_WEO: "IMF.RES,WEO", DATASET_GDD: "IMF.FAD,GDD"}

#: Code FMI → (jeu, libellé). Tous en % du PIB.
INDICATORS: dict[str, tuple[str, str]] = {
    "GGR_NGDP": (DATASET_WEO, "Recettes des administrations publiques"),
    "GGX_NGDP": (DATASET_WEO, "Dépenses des administrations publiques"),
    "GGXCNL_NGDP": (DATASET_WEO, "Solde total (capacité ou besoin de financement)"),
    "GGXONLB_NGDP": (DATASET_WEO, "Solde primaire"),
    "GGXWDG_NGDP": (DATASET_WEO, "Dette brute des administrations publiques"),
    "GGXWDN_NGDP": (DATASET_WEO, "Dette nette des administrations publiques"),
    "FL_S13_POGDP_PT": (DATASET_GDD, "Dette des administrations publiques (GDD)"),
    "FL_S1311MIXED_POGDP_PT": (DATASET_GDD, "Dette de l'administration centrale (GDD)"),
}
UNIT = "percent_of_gdp"
FREQUENCY = "annual"

#: Les 40 premières économies par PIB 2025 (Banque mondiale), fixées par la
#: règle de R149 et recopiées de son gel (`etats-budget-dette.json`,
#: `panel.pays`) ; un test les recoupe. Taïwan n'y est pas : la Banque
#: mondiale ne le publie pas.
PANEL: tuple[str, ...] = (
    "USA", "CHN", "DEU", "JPN", "GBR", "IND", "FRA", "RUS", "ITA", "CAN",
    "BRA", "ESP", "KOR", "MEX", "AUS", "TUR", "IDN", "NLD", "SAU", "CHE",
    "POL", "BEL", "ARG", "IRL", "SWE", "ISR", "ARE", "SGP", "AUT", "THA",
    "NOR", "VNM", "PHL", "MYS", "DNK", "COL", "BGD", "ZAF", "IRN", "ROU",
)

#: Raisons servies quand `estimate` est `null`.
REASON_FY_STRADDLES = "fiscal_year_straddles"
REASON_NOT_MARKED = "not_marked_by_source"
REASON_UNREADABLE = "frontier_unreadable"

_FISCAL_YEAR = re.compile(r"^FY(\d{4})/(\d{2}|\d{4})$")


class ImfFormatError(ValueError):
    """La réponse n'a pas la forme mesurée le 2027-01-01 : on refuse, on ne devine pas."""


@dataclass
class ImfSeries:
    """Une série (pays, indicateur) lue, prête à écrire."""

    dataset: str
    indicator: str
    country: str
    latest_actual: str | None = None
    reporting_year: str | None = None
    methodology_notes: str | None = None
    basis_of_projections: str | None = None
    government_composition: str | None = None
    debt_valuation: str | None = None
    #: {année: valeur}. Jamais de `None` : une observation vide n'est pas écrite.
    values: dict[int, float] = field(default_factory=dict)


@dataclass
class ImfRead:
    """Un flux lu : ses séries et l'édition que le FMI annonce."""

    dataset: str
    url: str
    edition: datetime | None
    series: list[ImfSeries]


def estimate_status(year: int, latest_actual: str | None) -> tuple[bool | None, str | None]:
    """L'année est-elle une estimation du FMI ? `(réponse, raison si null)`.

    - frontière « 2025 » : au-delà, estimation ; jusqu'à elle, publiée ;
    - frontière « FY2024/25 » : avant 2024, publiée ; après 2025, estimation ;
      2024 et 2025 restent `null` — le FMI rattache l'exercice à l'année civile
      différemment selon le pays (Bangladesh FY(t-1/t) = CY(t), Iran
      FY(t/t+1) = CY(t), Afrique du Sud une moyenne pondérée), et seules ces
      deux bornes sont vraies pour toutes les conventions ;
    - aucune frontière (GDD) : `null`, jamais `false` par défaut.
    """
    if latest_actual is None:
        return None, REASON_NOT_MARKED
    text = latest_actual.strip()
    if len(text) == 4 and text.isdigit():
        return year > int(text), None
    m = _FISCAL_YEAR.match(text)
    if not m:
        return None, REASON_UNREADABLE
    start = int(m.group(1))
    end_raw = m.group(2)
    end = int(end_raw) if len(end_raw) == 4 else (start // 100) * 100 + int(end_raw)
    if end < start:  # « FY1999/00 »
        end += 100
    if year < start:
        return False, None
    if year > end:
        return True, None
    return None, REASON_FY_STRADDLES


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _edition(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def parse(content: bytes, dataset: str) -> tuple[datetime | None, list[ImfSeries]]:
    """XML structure-specific → (édition, séries du panel avec au moins une valeur).

    Les groupes (pays, indicateur) portent la frontière et les notes ; les
    séries portent les observations. Un indicateur hors de `INDICATORS`, ou
    une observation sans `OBS_VALUE`, n'est pas lu."""
    try:
        root = ElementTree.fromstring(content)
    except ElementTree.ParseError as exc:
        raise ImfFormatError(f"{dataset} : XML illisible") from exc
    edition: datetime | None = None
    groups: dict[tuple[str, str], dict[str, str]] = {}
    series: dict[tuple[str, str], ImfSeries] = {}
    for el in root.iter():
        name = _local(el.tag)
        if name == "DataSet":
            edition = _edition(el.get("PUBLICATION_DATE"))
        elif name == "Group":
            a = el.attrib
            if "COUNTRY" in a and "INDICATOR" in a:
                groups[(a["COUNTRY"], a["INDICATOR"])] = dict(a)
        elif name == "Series":
            key = (el.get("COUNTRY", ""), el.get("INDICATOR", ""))
            if key[1] not in INDICATORS or INDICATORS[key[1]][0] != dataset:
                continue
            values: dict[int, float] = {}
            for obs in el:
                if _local(obs.tag) != "Obs":
                    continue
                raw, period = obs.get("OBS_VALUE"), obs.get("TIME_PERIOD") or ""
                if raw in (None, "", "NaN") or not (len(period) >= 4 and period[:4].isdigit()):
                    continue
                try:
                    values[int(period[:4])] = float(raw)
                except ValueError as exc:
                    raise ImfFormatError(f"{dataset} : valeur non numérique {raw!r}") from exc
            if values:
                series[key] = ImfSeries(dataset=dataset, indicator=key[1], country=key[0], values=values)
    for key, s in series.items():
        g = groups.get(key, {})
        s.latest_actual = g.get("LATEST_ACTUAL_ANNUAL_DATA") or None
        s.reporting_year = g.get("START_END_MONTHS_OF_REPORTING_YEAR") or None
        s.methodology_notes = g.get("METHODOLOGY_NOTES") or None
        s.basis_of_projections = g.get("BASIS_OF_PROJECTIONS") or None
        s.government_composition = g.get("FISCAL_SECTOR_GENERAL_GOVERNMENT_COMPOSITION") or None
        s.debt_valuation = g.get("FISCAL_SECTOR_VALUATION_OF_DEBT") or None
    return edition, sorted(series.values(), key=lambda s: (s.indicator, s.country))


def flow_url(dataset: str) -> str:
    codes = "+".join(c for c, (d, _) in INDICATORS.items() if d == dataset)
    return f"{IMF_SDMX_BASE_URL}/data/{FLOWS[dataset]}/{'+'.join(PANEL)}.{codes}.A"


class ImfFiscalClient:
    """Une requête par flux. Aucune clé, User-Agent générique."""

    def __init__(self, http: httpx.AsyncClient | None = None) -> None:
        self._own = http is None
        self._http = http or count_calls(httpx.AsyncClient(
            timeout=TIMEOUT_SECONDS,
            headers={"User-Agent": USER_AGENT, "Accept": ACCEPT},
        ), "imf_fiscal")

    async def close(self) -> None:
        if self._own:
            await self._http.aclose()

    async def read(self, dataset: str) -> ImfRead:
        """Le flux lu et parsé. Lève `httpx.HTTPError` ou `ImfFormatError`."""
        if dataset not in FLOWS:
            raise ValueError(f"jeu FMI inconnu : {dataset}")
        url = flow_url(dataset)
        await IMF_SDMX_LIMITER.acquire()
        response = await self._http.get(url)
        response.raise_for_status()
        if "xml" not in response.headers.get("content-type", ""):
            raise ImfFormatError(f"{dataset} : réponse non XML")
        edition, series = parse(response.content, dataset)
        return ImfRead(dataset=dataset, url=url, edition=edition, series=series)
