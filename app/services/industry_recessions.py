"""Douze industries pendant les récessions américaines (R82-3).

Méthode et mesures : `docs/phase0/recessions-par-industrie.md`. Décision :
`docs/recessions-par-industrie.md`.

Deux archives de la bibliothèque de Kenneth French, lues à la requête (1,8 s à
froid, mesuré) et cachées 24 h ; les récessions viennent de `USREC` (FRED), lue
par la route. Aucun rendement mensuel de French n'est servi : des écarts cumulés
calculés ici, avec la source et son copyright.

Ce que la Phase 0 a tranché, et que ce module applique :

- mois 0 = premier mois de récession ; deux fenêtres, **six mois** et **récession
  entière** (la fenêtre « autour » est refusée, 16,1 % de hasard) ;
- **deux calculs côte à côte** : marché retranché tel quel (retenu), et modèle de
  marché, qui retire aussi la sensibilité propre de l'industrie ;
- pas de moyenne sous quatre récessions (R4).

Il décrit le passé : aucune prévision, aucun mot de jugement.
"""

from __future__ import annotations

import asyncio
import io
import logging
import math
import zipfile
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from typing import Any

import httpx
import numpy as np
from scipy import stats

from app.cache import Cache
from app.config import (
    CACHE_TTL,
    FRENCH_FTP_URL,
    FRENCH_PAGE_URL,
    FRENCH_RATE_LIMIT_BURST,
    FRENCH_RATE_LIMIT_PER_SEC,
)
from app.services.rate_limiter import RateLimiter
from app.services.source_calls import count_calls

logger = logging.getLogger(__name__)

SHAPE_VERSION = "v1"
USREC_SERIES = "USREC"
FILES = {
    "industries": "12_Industry_Portfolios_CSV.zip",
    "market": "F-F_Research_Data_Factors_CSV.zip",
}
MISSING = (-99.99, -999.0)
#: Le titre du bloc lu : le fichier en porte huit, dont un équipondéré.
INDUSTRY_BLOCK = "Average Value Weighted Returns -- Monthly"

#: Code de French, libellé, composition (traduite de `Siccodes12.zip`).
INDUSTRIES: tuple[tuple[str, str, str], ...] = (
    ("NoDur", "Consommation courante", "alimentation, tabac, textile, habillement, cuir, jouets"),
    ("Durbl", "Biens durables", "automobile, téléviseurs, meubles, électroménager"),
    ("Manuf", "Industrie manufacturière", "machines, camions, avions, papier, imprimerie"),
    ("Enrgy", "Énergie", "pétrole, gaz et charbon"),
    ("Chems", "Chimie", "chimie et produits voisins"),
    ("BusEq", "Informatique et électronique", "ordinateurs, logiciels, équipement électronique"),
    ("Telcm", "Télécommunications", "téléphone et télévision"),
    ("Utils", "Services aux collectivités", "électricité, gaz, eau"),
    ("Shops", "Commerce", "gros, détail et quelques services"),
    ("Hlth", "Santé", "soins, équipement médical, médicaments"),
    ("Money", "Finance", "banques, assurances, immobilier, gestion"),
    ("Other", "Autres", "mines, construction, transport, hôtels, services, divertissement"),
)

ESTIMATION_MONTHS = 60
#: L'estimation finit sept mois avant : le marché baisse souvent avant la date.
ESTIMATION_END = -7
SIX_MONTHS = 6
MIN_RECESSIONS_FOR_MEAN = 4
WINDOWS = ("six_months", "full")
VARIANTS = ("market_subtracted", "market_model")

METHOD: dict[str, Any] = {
    "month_zero": "premier mois de récession de USREC, le mois qui suit le sommet",
    "windows": {
        "six_months": "du mois 0 au mois +5",
        "full": "du mois 0 au dernier mois de la récession",
    },
    "unit": "points de pourcentage, SOMME des écarts mensuels, pas un rendement composé",
    "market_subtracted": "rendement de l'industrie moins celui du marché",
    "market_model": (
        "rendement de l'industrie moins ce que sa sensibilité au marché explique, "
        "estimée sur 60 mois finissant sept mois avant"
    ),
    "estimation_months": ESTIMATION_MONTHS,
    "estimation_ends_at": ESTIMATION_END,
    "min_recessions_for_mean": MIN_RECESSIONS_FOR_MEAN,
    "market": "Mkt-RF + RF : toutes les actions américaines de CRSP, dividendes compris",
    "industries": "pondérées par la capitalisation, dividendes compris",
}

#: R5 de la Phase 0 : le compte d'industries au-delà du seuil, contre celui de
#: 2 000 jeux de dates ordinaires. Trop lourd pour la requête, donc DATÉ.
CHANCE: dict[str, Any] = {
    "measured_on": "2026-12-13",
    "returns_through": "2026-10",
    "recessions": 14,
    "draws": 2000,
    #: 5 % partagés entre les trois fenêtres mesurées.
    "criterion": 0.017,
    "windows": {
        "six_months": {
            "market_subtracted": {
                "beyond_threshold": 5, "expected_by_chance": 0.77, "chance_at_least_as_many": 0.006},
            "market_model": {
                "beyond_threshold": 3, "expected_by_chance": 0.67, "chance_at_least_as_many": 0.04},
        },
        "full": {
            "market_subtracted": {
                "beyond_threshold": 5, "expected_by_chance": 0.88, "chance_at_least_as_many": 0.006},
            "market_model": {
                "beyond_threshold": 3, "expected_by_chance": 0.86, "chance_at_least_as_many": 0.063},
        },
    },
}

NOTE = (
    "Description du passé, pas une prévision. Le NBER date une récession après "
    "coup : personne ne connaissait ces dates le mois même. Une partie de l'écart "
    "n'est que la moindre sensibilité de l'industrie au marché : le modèle de "
    "marché la retire, et avec lui le compte d'industries qui s'écartent ne se "
    "distingue plus nettement du hasard. Une récession n'est pas un krach : voir "
    "`market_sum_pct`."
)

REASON_TOO_FEW = "fewer_than_four_recessions"

# Budget propre : la bibliothèque ne publie aucun plafond.
FRENCH_LIMITER = RateLimiter(FRENCH_RATE_LIMIT_PER_SEC, capacity=FRENCH_RATE_LIMIT_BURST)


# --- Calcul (pur) --------------------------------------------------------------


def episodes(flags: Sequence[tuple[str, int]]) -> list[dict[str, Any]]:
    """Les récessions ENTRÉES dans la série : premier mois, durée, finie ou non."""
    out = []
    for i in range(1, len(flags)):
        if flags[i][1] == 1 and flags[i - 1][1] == 0:
            stop = i
            while stop < len(flags) and flags[stop][1] == 1:
                stop += 1
            out.append({
                "first_month": flags[i][0],
                "last_month": flags[stop - 1][0],
                "duration_months": stop - i,
                # Le dernier mois connu est encore en récession : sa fin n'est pas datée.
                "over": stop < len(flags),
            })
    return out


def fit(y: np.ndarray, x: np.ndarray, rank: int) -> tuple[float, float] | None:
    """Constante et bêta sur les 60 mois finissant au mois -7."""
    stop = rank + ESTIMATION_END + 1
    start = stop - ESTIMATION_MONTHS
    if start < 0:
        return None
    ye, xe = y[start:stop], x[start:stop]
    if np.isnan(ye).any():
        return None
    centred = xe - xe.mean()
    beta = float(centred @ ye / (centred @ centred))
    return float(ye.mean() - beta * xe.mean()), beta


def summary(values: Sequence[float], months: Sequence[str]) -> dict[str, Any]:
    """Moyenne, erreur-type et solidité d'une colonne d'écarts."""
    cars = np.array(values)
    n = len(cars)
    if n < MIN_RECESSIONS_FOR_MEAN:
        return {
            "recessions": n, "mean_pct": None, "standard_error_pct": None,
            "same_sign_as_mean": None, "beyond_threshold": None,
            "falls_below_without": None, "unavailable_reason": REASON_TOO_FEW,
        }

    def beyond(sample: np.ndarray) -> bool:
        t = sample.mean() / (sample.std(ddof=1) / math.sqrt(len(sample)))
        return bool(abs(t) > stats.t.ppf(0.975, len(sample) - 1))

    kept = beyond(cars)
    return {
        "recessions": n,
        "mean_pct": round(float(cars.mean()), 2),
        "standard_error_pct": round(float(cars.std(ddof=1)) / math.sqrt(n), 2),
        "same_sign_as_mean": int((np.sign(cars) == np.sign(cars.mean())).sum()),
        "beyond_threshold": kept,
        # R6 : les récessions dont le retrait suffit à repasser sous le seuil.
        "falls_below_without": (
            [months[k] for k in range(n) if not beyond(np.delete(cars, k))] if kept else None
        ),
        "unavailable_reason": None,
    }


def build(
    months: Sequence[str],
    industries: Mapping[str, Sequence[float | None]],
    market: Sequence[float],
    flags: Sequence[tuple[str, int]],
) -> dict[str, Any]:
    """Le bloc de calcul : `months` est continu et aligné sur toutes les colonnes."""
    x = np.array(market, dtype=float)
    columns = {name: np.array(v, dtype=float) for name, v in industries.items()}
    position = {m: i for i, m in enumerate(months)}

    recessions, not_measured = [], []
    spans: dict[str, list[tuple[str, int, int]]] = {w: [] for w in WINDOWS}
    for episode in episodes(flags):
        first = episode["first_month"]
        rank = position.get(first)
        if rank is None:
            if first > months[-1]:
                not_measured.append({"first_month": first, "windows": list(WINDOWS),
                                     "reason": "after_last_return"})
            continue  # avant 1926 : hors de la série, dit par `coverage`
        if rank + ESTIMATION_END + 1 < ESTIMATION_MONTHS:
            not_measured.append({"first_month": first, "windows": list(WINDOWS),
                                 "reason": "insufficient_estimation_window"})
            continue
        row = {**episode, "market_sum_pct": dict.fromkeys(WINDOWS)}
        for window in WINDOWS:
            length = SIX_MONTHS if window == "six_months" else episode["duration_months"]
            if window == "full" and not episode["over"]:
                reason = "recession_not_over"
            elif rank + length > len(months):
                reason = "window_not_complete"
            else:
                spans[window].append((first, rank, rank + length))
                row["market_sum_pct"][window] = round(float(x[rank:rank + length].sum()), 2)
                continue
            not_measured.append({"first_month": first, "windows": [window], "reason": reason})
        recessions.append(row)

    rows = []
    beyond = {w: dict.fromkeys(VARIANTS, 0) for w in WINDOWS}
    for code, label, content in INDUSTRIES:
        y = columns[code]
        windows: dict[str, Any] = {}
        for window in WINDOWS:
            lines, raw = [], []
            for first, start, stop in spans[window]:
                model = fit(y, x, start)
                gap = y[start:stop] - x[start:stop]
                if model is None or np.isnan(gap).any():
                    lines.append({"first_month": first, **dict.fromkeys(
                        [f"{v}_pct" for v in VARIANTS]), "reason": "missing_return"})
                    continue
                alpha, beta = model
                pair = (float(gap.sum()),
                        float((y[start:stop] - alpha - beta * x[start:stop]).sum()))
                raw.append((first, *pair))
                lines.append({"first_month": first, "market_subtracted_pct": round(pair[0], 2),
                              "market_model_pct": round(pair[1], 2), "beta": round(beta, 2)})
            kept = [r[0] for r in raw]
            block = {v: summary([r[i + 1] for r in raw], kept) for i, v in enumerate(VARIANTS)}
            for variant in VARIANTS:
                beyond[window][variant] += bool(block[variant]["beyond_threshold"])
            windows[window] = {**block, "recessions": lines}
        rows.append({"code": code, "label": label, "content": content, "windows": windows})

    return {
        "method": METHOD,
        "coverage": {"first_month": months[0], "last_month": months[-1],
                     "recessions_known_through": flags[-1][0]},
        "recessions": recessions,
        "not_measured": not_measured,
        "industries": rows,
        "beyond_threshold_count": beyond,
        "chance": CHANCE,
        "note": NOTE,
    }


# --- Lecture de la bibliothèque de French -----------------------------------------


def parse_archive(body: bytes, block: str | None = None) -> dict[str, Any] | None:
    """Premier bloc mensuel d'une archive. `None` si la forme est inattendue.

    `block` : le titre attendu juste avant l'en-tête, quand le fichier en porte
    plusieurs (un bloc équipondéré lu à la place ne se verrait pas).
    """
    try:
        with zipfile.ZipFile(io.BytesIO(body)) as content:
            lines = content.read(content.namelist()[0]).decode("latin-1").splitlines()
        head = next(i for i, l in enumerate(lines) if l.startswith(","))
        if block is not None and lines[head - 1].strip() != block:
            raise ValueError("bloc inattendu")
        columns = [c.strip() for c in lines[head].split(",")][1:]
        months, rows = [], []
        for line in lines[head + 1:]:
            cells = [c.strip() for c in line.split(",")]
            if not (cells[0].isdigit() and len(cells[0]) == 6):
                break
            months.append(f"{cells[0][:4]}-{cells[0][4:]}")
            values = [float(c) for c in cells[1:]]
            if len(values) != len(columns):
                raise ValueError("ligne incomplète")
            rows.append([None if v in MISSING else v for v in values])
        ranks = [int(m[:4]) * 12 + int(m[5:]) for m in months]
        if not ranks or any(b - a != 1 for a, b in zip(ranks, ranks[1:])):
            raise ValueError("mois absents ou discontinus")
    except Exception as e:  # noqa: BLE001 - un fichier déformé est une panne nommée
        logger.warning("french illisible: %s: %s", type(e).__name__, e)
        return None
    return {
        "months": months,
        "columns": {c: [r[i] for r in rows] for i, c in enumerate(columns)},
        "vintage": lines[0].strip(),
        "copyright": next((l.strip() for l in lines if "opyright" in l), None),
    }


def join(industries: Mapping[str, Any], factors: Mapping[str, Any]) -> dict[str, Any] | None:
    """Les deux fichiers sur leurs mois communs ; `None` si une colonne manque."""
    wanted = [code for code, _, _ in INDUSTRIES]
    if sorted(industries["columns"]) != sorted(wanted):
        return None
    if not {"Mkt-RF", "RF"} <= set(factors["columns"]):
        return None
    common = sorted(set(industries["months"]) & set(factors["months"]))
    if not common:
        return None
    first, second = (source["months"].index(common[0]) for source in (industries, factors))
    n = len(common)
    excess, free = (factors["columns"][c][second:second + n] for c in ("Mkt-RF", "RF"))
    if any(v is None for v in (*excess, *free)):
        return None
    return {
        "months": common,
        "industries": {c: industries["columns"][c][first:first + n] for c in wanted},
        "market": [a + b for a, b in zip(excess, free)],
    }


class FrenchClient:
    """Lit les deux archives mensuelles de la bibliothèque. Ne lève jamais."""

    def __init__(self, cache: Cache, limiter: RateLimiter | None = None) -> None:
        self.cache = cache
        self.limiter = limiter or FRENCH_LIMITER
        self._client: httpx.AsyncClient | None = None
        self._lock = asyncio.Lock()

    def _http(self) -> httpx.AsyncClient:
        if self._client is None:
            # En-tête générique : ni navigateur imité, ni coordonnées.
            self._client = count_calls(httpx.AsyncClient(
                headers={"User-Agent": "FinTerminal-research/1.0"},
                timeout=60.0,
                follow_redirects=True,
            ), "industry_recessions")
        return self._client

    async def close(self) -> None:
        if self._client is not None:
            try:
                await self._client.aclose()
            except Exception as e:  # noqa: BLE001 - fermeture, rien à servir
                logger.warning("french fermeture: %s", type(e).__name__)
            self._client = None

    async def _download(self, url: str) -> tuple[int, bytes, str | None] | None:
        try:
            await self.limiter.acquire()
            r = await self._http().get(url)
        except Exception as e:  # noqa: BLE001 - nommé, jamais muet
            logger.warning("french erreur réseau: %s", type(e).__name__)
            return None
        return r.status_code, r.content, r.headers.get("Last-Modified")

    async def get_division(self, archive: str, key_part: str, ttl: int,
                           block: str) -> tuple[dict[str, Any] | None, str | None]:
        """UNE archive de découpage sectoriel, lue et cachée (R92).

        Partage le client, le limiteur et l'en-tête générique de `get()` : la
        bibliothèque de Dartmouth n'est ni la SEC, ni FINRA, ni la CFTC, et
        **un limiteur par fournisseur n'admet pas d'exception de commodité** —
        mais deux limiteurs pour le MÊME fournisseur n'en seraient pas un.
        """
        cle = Cache.build_key("french", key_part, SHAPE_VERSION)
        async with self._lock:
            cache = await self.cache.get(cle)
            if cache is not None:
                return cache, None
            url = f"{FRENCH_FTP_URL}/{archive}"
            reponse = await self._download(url)
            if reponse is None:
                return None, "network_error"
            status, body, last_modified = reponse
            if status != 200:
                logger.warning("french %s HTTP %s", archive, status)
                return None, f"http_{status}"
            lu = await asyncio.to_thread(parse_archive, body, block)
            if lu is None:
                return None, "file_unexpected_shape"
            out = {
                **lu,
                "source": {
                    "name": "Kenneth R. French Data Library", "url": url,
                    "vintage": lu["vintage"], "copyright": lu["copyright"],
                    "last_modified": last_modified, "bytes": len(body),
                },
                "source_page": FRENCH_PAGE_URL,
                "read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            }
            await self.cache.set(cle, out, ttl)
            return out, None

    async def get(self) -> tuple[dict[str, Any] | None, str | None]:
        """Rendements des douze industries et du marché, ou `(None, raison)`."""
        key = Cache.build_key("french", "industries12", SHAPE_VERSION)
        async with self._lock:
            cached = await self.cache.get(key)
            if cached is not None:
                return cached, None
            parsed, sources = {}, []
            for role, name in FILES.items():
                url = f"{FRENCH_FTP_URL}/{name}"
                answer = await self._download(url)
                if answer is None:
                    return None, "network_error"
                status, body, last_modified = answer
                if status != 200:
                    logger.warning("french %s HTTP %s", name, status)
                    return None, f"http_{status}"
                one = await asyncio.to_thread(
                    parse_archive, body, INDUSTRY_BLOCK if role == "industries" else None
                )
                if one is None:
                    return None, "file_unexpected_shape"
                parsed[role] = one
                sources.append({
                    "name": "Kenneth R. French Data Library", "url": url,
                    "vintage": one["vintage"], "copyright": one["copyright"],
                    "last_modified": last_modified,
                })
            joined = join(parsed["industries"], parsed["market"])
            if joined is None:
                return None, "file_unexpected_shape"
            out = {
                **joined,
                "sources": sources,
                "source_page": FRENCH_PAGE_URL,
                "read_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            }
            await self.cache.set(key, out, CACHE_TTL["french_industries"])
            return out, None
