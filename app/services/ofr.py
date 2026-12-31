"""Client OFR — Office of Financial Research (Trésor américain), noyau ciblé (R128, P14).

Mesure : `docs/parallele/vague1/mesure-ofr.md` (28/12/2026). Sans clé, sans
inscription ; licence : œuvre fédérale sans copyright, **citer l'OFR**
(`ATTRIBUTION`).

Trois accès, et seulement les séries de `SERIES` :

- l'**indice de stress quotidien OFR FSI** (`fsi.csv`, fichier unique, tout
  l'historique depuis 2000) : l'indice, ses 5 catégories et ses 3 régions. Il
  n'est PAS dans l'API (aucun mnémonique FSI parmi les 939) ;
- le **Short-term Funding Monitor** (`/v1`) : un taux moyen et un volume par
  segment du repo (tri-party, DVP, GCF), en version **préliminaire**, et le
  repo détenu par les fonds monétaires (mensuel) ;
- le **Hedge Fund Monitor** (`/hf/v1`) : le levier des dix plus gros hedge
  funds et l'actif brut des hedge funds qualifiés (Form PF, trimestriel).

Écartés à la mesure : `nypd` (doublon de `nyfed.py`), `tyld` (doublon FRED),
`tff` (recoupe `cftc_positioning`), `fnyr` (conditions NY Fed : l'OFR renvoie à
la source). `NFCI` reste le socle de `macro_regime_stress` ; ce module n'y
touche pas.

Piège mesuré : `/series/dataset` répond en gzip même sans `Accept-Encoding`.
httpx décompresse seul ; `urllib` nu lirait des octets binaires.

Contrat d'erreur : ce client **ne lève jamais** — panne → `None` +
`logger.warning`. Un 200 vide n'est pas mis en cache.

Trous : une valeur `null` de l'API reste une ABSENCE, jamais un zéro. La
métadonnée la dit « pas d'échange ou masquage de confidentialité » ; la date
listée dans `disclosure_edits` est un masquage (`disclosure_edit`), les autres
restent `no_value_published` (on ne sait pas lequel des deux).
"""

from __future__ import annotations

import csv
import io
import logging
from dataclasses import dataclass
from datetime import date
from typing import Any

import httpx

from app.cache import Cache
from app.config import (
    CACHE_TTL,
    OFR_API_BASE_URL,
    OFR_FSI_URL,
    OFR_RATE_BURST,
    OFR_RATE_LIMIT_PER_SEC,
)
from app.services.rate_limiter import RateLimiter
from app.services.source_calls import count_calls

logger = logging.getLogger(__name__)

OFR_LIMITER = RateLimiter(OFR_RATE_LIMIT_PER_SEC, capacity=OFR_RATE_BURST)

#: Version du payload caché. Entre dans la clé.
OFR_CACHE_VERSION = "v1"

SOURCE = "ofr"
ATTRIBUTION = (
    "Office of Financial Research (U.S. Department of the Treasury) — "
    "œuvre fédérale sans copyright, citation demandée. Données informatives, "
    "pas un conseil d'investissement."
)
USER_AGENT = "FinTerminal-data"

MISSING_DISCLOSURE_EDIT = "disclosure_edit"
MISSING_NOT_PUBLISHED = "no_value_published"


@dataclass(frozen=True)
class OfrSeries:
    series_id: str
    access: str  # "fsi" | "v1" | "hf/v1"
    dataset: str  # "fsi" | "repo" | "mmf" | "fpf"
    label: str
    unit: str
    frequency: str
    preliminary: bool = False
    note: str | None = None


_FSI_UNIT = "points d'indice (0 = stress moyen, positif = au-dessus)"
_FSI_NOTE = (
    "Contribution à l'OFR FSI : les 5 catégories somment à l'indice, les 3 "
    "régions aussi. Publié avec environ deux jours ouvrés de retard."
)
_REPO_NOTE = (
    "Préliminaire : non conforme IOSCO, « not intended to be referenced in "
    "contracts ». Les trous sont des jours sans échange ou masqués."
)

# Colonne du CSV → série. L'ordre est celui du fichier mesuré.
FSI_COLUMNS: dict[str, str] = {
    "OFR FSI": "OFR_FSI",
    "Credit": "OFR_FSI_CREDIT",
    "Equity valuation": "OFR_FSI_EQUITY_VALUATION",
    "Safe assets": "OFR_FSI_SAFE_ASSETS",
    "Funding": "OFR_FSI_FUNDING",
    "Volatility": "OFR_FSI_VOLATILITY",
    "United States": "OFR_FSI_UNITED_STATES",
    "Other advanced economies": "OFR_FSI_OTHER_ADVANCED",
    "Emerging markets": "OFR_FSI_EMERGING",
}

_FSI_LABELS = {
    "OFR_FSI": "OFR FSI — indice de stress financier",
    "OFR_FSI_CREDIT": "OFR FSI — contribution crédit",
    "OFR_FSI_EQUITY_VALUATION": "OFR FSI — contribution valorisation actions",
    "OFR_FSI_SAFE_ASSETS": "OFR FSI — contribution actifs sûrs",
    "OFR_FSI_FUNDING": "OFR FSI — contribution financement",
    "OFR_FSI_VOLATILITY": "OFR FSI — contribution volatilité",
    "OFR_FSI_UNITED_STATES": "OFR FSI — contribution États-Unis",
    "OFR_FSI_OTHER_ADVANCED": "OFR FSI — contribution autres économies avancées",
    "OFR_FSI_EMERGING": "OFR FSI — contribution économies émergentes",
}

_SERIES_LIST: tuple[OfrSeries, ...] = (
    *(
        OfrSeries(
            sid,
            "fsi",
            "fsi",
            _FSI_LABELS[sid],
            _FSI_UNIT,
            "daily",
            note=None if sid == "OFR_FSI" else _FSI_NOTE,
        )
        for sid in FSI_COLUMNS.values()
    ),
    # Un taux moyen (total des échéances, pour comparer les segments sur la
    # même base : le taux jour-le-jour GCF est masqué 1 873 jours sur 2 155) et
    # un volume par segment.
    OfrSeries("REPO-TRI_AR_TOT-P", "v1", "repo", "Repo tri-party — taux moyen, total", "%", "daily", True, _REPO_NOTE),
    OfrSeries("REPO-DVP_AR_TOT-P", "v1", "repo", "Repo DVP (FICC) — taux moyen, total", "%", "daily", True, _REPO_NOTE),
    OfrSeries("REPO-GCF_AR_TOT-P", "v1", "repo", "Repo GCF (FICC) — taux moyen, total", "%", "daily", True, _REPO_NOTE),
    OfrSeries("REPO-TRI_TV_TOT-P", "v1", "repo", "Repo tri-party — volume traité, total", "USD", "daily", True, _REPO_NOTE),
    OfrSeries("REPO-DVP_TV_TOT-P", "v1", "repo", "Repo DVP (FICC) — volume traité, total", "USD", "daily", True, _REPO_NOTE),
    OfrSeries("REPO-GCF_TV_TOT-P", "v1", "repo", "Repo GCF (FICC) — volume traité, total", "USD", "daily", True, _REPO_NOTE),
    OfrSeries(
        "MMF-MMF_RP_TOT-M", "v1", "mmf",
        "Fonds monétaires — placements en repo, total", "USD", "monthly",
        note="Fin de mois, publié ~15 jours après.",
    ),
    OfrSeries(
        "FPF-ALLQHF_GAVN10_LEVERAGERATIO_AVERAGE", "hf/v1", "fpf",
        "Hedge funds, 10 plus gros — levier (actif brut / actif net, moyenne équipondérée)",
        "ratio", "quarterly",
        note="Form PF, fin de trimestre, publié ~70 jours après : toile de fond, pas un signal.",
    ),
    OfrSeries(
        "FPF-ALLQHF_GAV_SUM", "hf/v1", "fpf",
        "Hedge funds qualifiés — actif brut", "USD", "quarterly",
        note="Form PF, fin de trimestre, publié ~70 jours après.",
    ),
)

SERIES: dict[str, OfrSeries] = {s.series_id: s for s in _SERIES_LIST}


def api_mnemonics(access: str) -> list[str]:
    return [s.series_id for s in _SERIES_LIST if s.access == access]


# ---------------------------------------------------------------------------
# Parseurs purs — une observation = un dict prêt pour la table
# ---------------------------------------------------------------------------


def _observation(spec: OfrSeries, obs_date: date, value: float | None, reason: str | None) -> dict[str, Any]:
    return {
        "source": SOURCE,
        "dataset": spec.dataset,
        "series_id": spec.series_id,
        "obs_date": obs_date,
        "value": value,
        "missing_reason": None if value is not None else reason,
        "unit": spec.unit,
        "frequency": spec.frequency,
        # Ni le CSV ni l'API ne datent la publication d'une observation.
        "published_on": None,
    }


def parse_fsi_csv(text: str) -> list[dict[str, Any]]:
    """Le CSV entier → observations. Colonne attendue absente → ValueError.

    Une cellule vide reste une absence (`no_value_published`), jamais 0.
    """
    reader = csv.DictReader(io.StringIO(text))
    header = reader.fieldnames or []
    missing = [c for c in ["Date", *FSI_COLUMNS] if c not in header]
    if missing:
        raise ValueError(f"fsi.csv : colonnes absentes {missing}")
    out: list[dict[str, Any]] = []
    for row in reader:
        raw_date = (row.get("Date") or "").strip()
        if not raw_date:
            continue
        obs_date = date.fromisoformat(raw_date)
        for column, sid in FSI_COLUMNS.items():
            cell = (row.get(column) or "").strip()
            value = float(cell) if cell else None
            out.append(_observation(SERIES[sid], obs_date, value, MISSING_NOT_PUBLISHED))
    return out


def parse_multifull(payload: dict[str, Any]) -> tuple[list[dict[str, Any]], list[str]]:
    """Réponse `/series/multifull` → (observations, séries absentes de la réponse).

    Seules les séries de `SERIES` sont lues. Un `null` listé dans
    `disclosure_edits` est un masquage ; les autres sont `no_value_published`.
    """
    out: list[dict[str, Any]] = []
    absent: list[str] = []
    for sid, block in payload.items():
        spec = SERIES.get(sid)
        if spec is None:
            continue
        ts = (block or {}).get("timeseries") or {}
        points = ts.get("aggregation")
        if not isinstance(points, list):
            absent.append(sid)
            continue
        masked = {p[0] for p in (ts.get("disclosure_edits") or []) if p and p[1] is None}
        for raw_date, value in points:
            reason = MISSING_DISCLOSURE_EDIT if raw_date in masked else MISSING_NOT_PUBLISHED
            out.append(
                _observation(
                    spec,
                    date.fromisoformat(raw_date),
                    float(value) if value is not None else None,
                    reason,
                )
            )
    return out, absent


# ---------------------------------------------------------------------------
# Le client
# ---------------------------------------------------------------------------


class OfrClient:
    """Client async OFR. `limiter` injectable pour les tests seulement."""

    def __init__(self, cache: Cache, limiter: RateLimiter | None = None) -> None:
        self.cache = cache
        self.limiter = limiter or OFR_LIMITER
        self.client = count_calls(httpx.AsyncClient(
            timeout=httpx.Timeout(60.0, connect=10.0),
            headers={"User-Agent": USER_AGENT},
            follow_redirects=True,
        ), "ofr")

    async def close(self) -> None:
        await self.client.aclose()

    async def _get(self, url: str, params: dict[str, str] | None, what: str) -> httpx.Response | None:
        await self.limiter.acquire()
        try:
            resp = await self.client.get(url, params=params)
        except httpx.TimeoutException as e:
            logger.warning("ofr %s timeout: %s", what, type(e).__name__)
            return None
        except httpx.RequestError as e:
            logger.warning("ofr %s erreur réseau: %s", what, type(e).__name__)
            return None
        if resp.status_code != 200:
            logger.warning("ofr %s HTTP %s", what, resp.status_code)
            return None
        return resp

    async def fetch_fsi_csv(self) -> str | None:
        """Le CSV FSI entier (~520 Ko), ou `None`."""
        key = Cache.build_key("ofr", "fsi", OFR_CACHE_VERSION)
        cached = await self.cache.get(key)
        if cached is not None:
            return cached
        resp = await self._get(OFR_FSI_URL, None, "fsi.csv")
        if resp is None:
            return None
        text = resp.text
        first_line = text.splitlines()[0] if text else ""
        if "OFR FSI" not in first_line:
            logger.warning("ofr fsi.csv forme inattendue")
            return None
        await self.cache.set(key, text, CACHE_TTL["ofr"])
        return text

    async def fetch_multifull(self, access: str, mnemonics: list[str]) -> dict[str, Any] | None:
        """`/{access}/series/multifull` pour ces mnémoniques, ou `None`."""
        key = Cache.build_key("ofr", "multifull", OFR_CACHE_VERSION, access, ",".join(mnemonics))
        cached = await self.cache.get(key)
        if cached is not None:
            return cached
        url = f"{OFR_API_BASE_URL}/{access}/series/multifull"
        resp = await self._get(url, {"mnemonics": ",".join(mnemonics)}, f"{access} multifull")
        if resp is None:
            return None
        try:
            payload = resp.json()
        except ValueError:
            logger.warning("ofr %s multifull : JSON illisible", access)
            return None
        if not isinstance(payload, dict) or not payload:
            logger.warning("ofr %s multifull : réponse vide", access)
            return None
        await self.cache.set(key, payload, CACHE_TTL["ofr"])
        return payload
