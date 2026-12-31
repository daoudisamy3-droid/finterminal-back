"""multpl.com — la valorisation du marché américain dans SON histoire (1871→).

Pourquoi cette source, et ce qu'elle apporte que rien d'autre n'apporte
----------------------------------------------------------------------
Tout le reste du dépôt situe un titre dans SA propre histoire
(`/valuation-bands`) ou dans SON secteur (`/relative-valuation`). Aucune route
ne dit où se situe le MARCHÉ lui-même. Un P/E de 26 n'a pas le même sens selon
qu'on est en 1982 ou en 1999, et c'est précisément le contexte qui manque pour
juger un point d'entrée sur un titre qu'on ne détient pas encore.

**Ce n'est PAS une source officielle.** Robert Shiller publie ses données sur
`econ.yale.edu` ; multpl.com les reformate en HTML et y ajoute ses propres
séries. Rien n'est contractuel : ni schéma, ni versionnage, ni en-tête de
fraîcheur. La fragilité est donc structurelle et **elle est dite dans le
payload** (`source_kind: "unofficial_html_scrape"`), pas seulement ici.

Ce qui a été MESURÉ le 2026-09-18, avant d'écrire une ligne de parseur
---------------------------------------------------------------------
| page (`/table/by-month`) | HTTP | poids | temps | lignes | départ |
|---|---|---|---|---|---|
| `shiller-pe` | 200 | 149 319 o | 0,23 s | 1 869 | 1871-02 |
| `s-p-500-pe-ratio` | 200 | 149 486 o | 0,06 s | 1 870 | 1871-01 |
| `s-p-500-dividend-yield` | 200 | 151 720 o | 0,06 s | 1 870 | 1871-01 |
| `s-p-500-earnings-yield` | 200 | 149 846 o | 0,07 s | 1 870 | 1871-01 |

`robots.txt` ne porte qu'une ligne `Sitemap:` — aucune interdiction, aucun
`Crawl-delay`. Aucun en-tête `Last-Modified` n'est servi : **la fraîcheur ne
peut pas être lue dans la réponse**, seulement dans la dernière date de la
série, et c'est elle qu'on sert.

Contrôles de plausibilité sur les extrêmes, qui valident le parseur bien mieux
qu'une valeur attendue en dur : CAPE maximum **44,19 en décembre 1999** (pic
de la bulle internet) et minimum **4,78 en décembre 1920** ; P/E maximum
**123,73 en mai 2009** (les bénéfices effondrés, pas les prix envolés) ;
rendement du dividende maximum **13,84 % en juin 1932**.

CINQ PIÈGES, tous mesurés, aucun deviné
---------------------------------------
1. **`&#x2002;` contient le nombre `2002`.** La cellule d'une valeur NON
   estimée s'écrit `<td>\\n&#x2002;\\n40.99\\n</td>`. Une expression régulière
   qui cherche un nombre après avoir simplement retiré les balises lit
   **2002** — le `x2002` de l'entité — et pas 40,99. Mesuré : sur les quatre
   séries, la première valeur servie sortait à `2002.0`, un nombre plausible
   pour un P/E qui ne l'est pas pour un rendement. **`html.unescape` AVANT
   toute lecture de nombre**, jamais après.
2. **La première ligne n'est pas un point de la série.** Elle porte la date du
   JOUR (`Sep 17, 2026`) et duplique le mois courant, déjà présent à la ligne
   suivante. La servir dans la série donne deux points de septembre. Elle est
   donc extraite à part, sous `current`, et **retirée** de `series`.
3. **Deux conventions de date sur la MÊME page « by-month ».** `shiller-pe`,
   `s-p-500-pe-ratio` et `s-p-500-earnings-yield` datent au PREMIER du mois
   (`Sep 1, 2026`, `Jan 1, 1871`) ; `s-p-500-dividend-yield` date au DERNIER
   (`Sep 30, 2026`, `Jan 31, 1871`). Comparer deux séries sur l'égalité des
   dates échouerait sur un mois entier. On sert la date telle qu'elle est
   publiée **et** le mois normalisé (`month`, `YYYY-MM`) : c'est `month` qui
   se joint, jamais `date`.
4. **Certaines valeurs sont des ESTIMATIONS, et la page le dit.** Le marqueur
   est `<abbr title="Estimate">`. Mesuré : **0 estimation** sur le CAPE, **4**
   sur chacune des trois autres — les mois dont les bénéfices trimestriels ne
   sont pas tous publiés. Chaque point porte `is_estimate`, et `estimates` en
   tête compte combien la série en contient. Ce n'est pas la PRÉVISION que la
   doctrine écarte (cf. `GDPNOW`) : c'est une valeur courante provisoire,
   servie avec son étiquette plutôt que supprimée ou tue.
5. **Le pourcentage est dans la CELLULE, pas dans un en-tête.** Les rendements
   portent `%` après le nombre, les ratios non. L'unité est donc lue par
   point puis **vérifiée homogène** sur toute la série ; une série mixte est
   refusée plutôt que servie sous une unité choisie au hasard.

Budget de débit
---------------
`MULTPL_LIMITER`, propre à cette source — **jamais** `SEC_LIMITER`,
`FRED_LIMITER`, `FINRA_LIMITER`, `CFTC_LIMITER` ni `EIA_LIMITER`. La règle du
dépôt (« un limiteur par fournisseur ») n'a pas d'exception de commodité, et
elle vaut d'autant plus ici : multpl est un site personnel sans contrat
d'usage, donc le seul comportement défendable est de se caler bas.

Contrat d'erreur
----------------
Ce client **ne lève jamais** : `None` + `logger.warning`, comme FRED, la BCE,
Finnhub, la CFTC et l'EIA.
"""

from __future__ import annotations

import asyncio
import html as html_module
import logging
import re
from datetime import date
from typing import Any

import httpx

from app.cache import Cache
from app.config import (
    CACHE_TTL,
    MULTPL_BASE_URL,
    MULTPL_RATE_BURST,
    MULTPL_RATE_LIMIT_PER_SEC,
)
from app.services.rate_limiter import RateLimiter
from app.services.source_calls import count_calls

logger = logging.getLogger(__name__)

MULTPL_LIMITER = RateLimiter(MULTPL_RATE_LIMIT_PER_SEC, capacity=MULTPL_RATE_BURST)

# Version de FORME du payload caché. À bumper dès que la forme OU le contenu
# servi change — la règle du dépôt, sans exception.
MARKET_VALUATION_CACHE_VERSION = "v1"


class SeriesSpec:
    """Une série multpl : son chemin, son libellé servi, son unité attendue."""

    __slots__ = ("path", "label", "unit", "note")

    def __init__(self, path: str, label: str, unit: str, note: str | None = None):
        self.path = path
        self.label = label
        self.unit = unit
        self.note = note


_CAPE_NOTE = (
    "Ratio cours/bénéfices de Shiller : cours réel du S&P 500 divisé par la "
    "moyenne sur dix ans des bénéfices réels. Le dénominateur lisse un cycle "
    "entier, donc le CAPE et le P/E courant ne se lisent pas l'un pour l'autre."
)

SERIES: dict[str, SeriesSpec] = {
    "SHILLER_CAPE": SeriesSpec(
        "shiller-pe", "CAPE de Shiller (S&P 500, P/E ajusté du cycle sur 10 ans)",
        "ratio", _CAPE_NOTE,
    ),
    "SP500_PE": SeriesSpec(
        "s-p-500-pe-ratio", "P/E du S&P 500 (bénéfices publiés, 12 mois glissants)",
        "ratio",
    ),
    "SP500_DIVIDEND_YIELD": SeriesSpec(
        "s-p-500-dividend-yield", "Rendement du dividende du S&P 500", "percent",
    ),
    "SP500_EARNINGS_YIELD": SeriesSpec(
        "s-p-500-earnings-yield", "Rendement des bénéfices du S&P 500 (inverse du P/E)",
        "percent",
    ),
}

SERIES_KEYS: tuple[str, ...] = tuple(SERIES)

# `<tr>` d'une ligne de données : une cellule date, une cellule valeur. Le
# `<caption>` et l'en-tête `<th>` ne matchent pas — ils n'ont pas de `<td>`.
_ROW_RE = re.compile(
    r"<tr[^>]*>\s*<td[^>]*>\s*([A-Za-z]{3}\s+\d{1,2},\s+\d{4})\s*</td>"
    r"\s*<td[^>]*>(.*?)</td>",
    re.S,
)
_TAG_RE = re.compile(r"<[^>]+>")
_VALUE_RE = re.compile(r"(-?\d+(?:\.\d+)?)\s*(%?)")
_ESTIMATE_MARKER = 'title="Estimate"'

_MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}
_DATE_RE = re.compile(r"([A-Za-z]{3})[a-z]*\s+(\d{1,2}),\s+(\d{4})")


def parse_us_date(raw: str) -> date | None:
    """`Sep 17, 2026` → `date(2026, 9, 17)`. `None` si illisible.

    Écrit à la main plutôt que par `strptime` : `%b` dépend de la LOCALE du
    processus, et un serveur en locale française lirait `Sep` comme invalide.
    Une date qui dépend de l'environnement d'exécution est un piège qui ne se
    voit pas en test local.
    """
    m = _DATE_RE.match(raw.strip())
    if not m:
        return None
    month = _MONTHS.get(m.group(1).lower())
    if month is None:
        return None
    try:
        return date(int(m.group(3)), month, int(m.group(2)))
    except ValueError:
        return None


def parse_table(html: str) -> dict[str, Any]:
    """Un tableau multpl → `{current, series, unit, estimates, rows_seen}`.

    Logique PURE, sans réseau : elle se teste sur un fichier HTML figé.

    Trois décisions portées ici, chacune sur une mesure (cf. le docstring du
    module) : `html.unescape` avant toute lecture de nombre, la première ligne
    sortie de la série, et l'unité vérifiée homogène.
    """
    points: list[dict[str, Any]] = []
    units_seen: set[str] = set()

    for raw_date, cell in _ROW_RE.findall(html):
        d = parse_us_date(raw_date)
        if d is None:
            continue
        is_estimate = _ESTIMATE_MARKER in cell
        # L'ordre compte : on retire les balises, PUIS on désechappe les
        # entités, PUIS on cherche le nombre. Chercher le nombre avant le
        # désechappement lit `2002` dans `&#x2002;`.
        text = html_module.unescape(_TAG_RE.sub(" ", cell))
        m = _VALUE_RE.search(text)
        if not m:
            continue
        unit = "percent" if m.group(2) == "%" else "ratio"
        units_seen.add(unit)
        points.append(
            {
                "date": d.isoformat(),
                "month": f"{d.year:04d}-{d.month:02d}",
                "value": float(m.group(1)),
                "is_estimate": is_estimate,
            }
        )

    if not points:
        return {
            "current": None, "series": [], "unit": None,
            "estimates": 0, "rows_seen": 0, "unavailable_reason": "no_row_parsed",
        }

    if len(units_seen) > 1:
        # Une série qui mélange `%` et sans `%` n'a pas d'unité : la servir
        # sous l'une des deux serait un chiffre juste sous une étiquette
        # fausse une ligne sur deux. Même doctrine que le refus de convertir
        # une devise dans `xbrl_facts`.
        return {
            "current": None, "series": [], "unit": None,
            "estimates": 0, "rows_seen": len(points),
            "unavailable_reason": "mixed_units_in_table",
        }

    current, series = points[0], points[1:]
    return {
        "current": current,
        "series": series,
        "unit": units_seen.pop(),
        "estimates": sum(1 for p in series if p["is_estimate"]),
        "rows_seen": len(points),
    }


def slice_series(points: list[dict[str, Any]], start_year: int | None,
                 end_year: int | None) -> list[dict[str, Any]]:
    """Borne une série par année civile. Les bornes sont INCLUSES."""
    out = points
    if start_year is not None:
        out = [p for p in out if int(p["date"][:4]) >= start_year]
    if end_year is not None:
        out = [p for p in out if int(p["date"][:4]) <= end_year]
    return out


def describe_position(points: list[dict[str, Any]], value: float | None) -> dict[str, Any]:
    """Où se situe `value` dans la distribution de `points` — une COORDONNÉE.

    `percentile` = part des points historiques dont la valeur est inférieure ou
    égale à `value`, en pourcentage. Les quartiles sont interpolés linéairement
    sur `n−1`, la définition de `numpy.percentile` — la même que celle de
    `relative_valuation`, pour que deux percentiles du dépôt se comparent.

    AUCUN verdict. Un CAPE au 96ᵉ percentile de son histoire est au 96ᵉ
    percentile de son histoire : ce n'est ni « cher », ni un signal, ni une
    recommandation. Le mot « surévalué » n'apparaît nulle part, et un test le
    verrouille.

    Les ESTIMATIONS sont exclues de la distribution : une distribution
    historique faite en partie de valeurs provisoires ne décrirait pas
    l'histoire. `n` dit sur combien de points elle est faite.
    """
    observed = sorted(
        p["value"] for p in points if not p.get("is_estimate")
    )
    n = len(observed)
    if n == 0:
        return {
            "percentile": None, "n": 0, "min": None, "max": None,
            "quartiles": None, "median": None,
            "unavailable_reason": "no_observed_point",
        }

    def q(p: float) -> float:
        pos = (n - 1) * p
        lo = int(pos)
        hi = min(lo + 1, n - 1)
        return observed[lo] + (observed[hi] - observed[lo]) * (pos - lo)

    percentile = None
    if value is not None:
        percentile = round(
            100.0 * sum(1 for v in observed if v <= value) / n, 2
        )
    return {
        "percentile": percentile,
        "n": n,
        "min": observed[0],
        "max": observed[-1],
        "median": q(0.5),
        "quartiles": {"q1": q(0.25), "q2": q(0.5), "q3": q(0.75)},
        "first_date": min(p["date"] for p in points if not p.get("is_estimate")),
        "last_date": max(p["date"] for p in points if not p.get("is_estimate")),
    }


class MultplClient:
    """Client HTTP multpl. Ne lève jamais : `None` + warning."""

    def __init__(self, cache: Cache, limiter: RateLimiter | None = None) -> None:
        self.cache = cache
        self.limiter = limiter or MULTPL_LIMITER
        self._client = count_calls(httpx.AsyncClient(
            timeout=20.0,
            follow_redirects=True,
            headers={
                # Se nommer plutôt que se déguiser : la même politesse que le
                # User-Agent obligatoire de la SEC. Un scrape anonyme d'un site
                # personnel est ce qui fait fermer les portes.
                "User-Agent": "FinTerminal/1.0 (+https://github.com/; contact par e-mail)",
                "Accept": "text/html",
            },
        ), "multpl")

    async def close(self) -> None:
        await self._client.aclose()

    async def fetch_series(self, key: str) -> dict[str, Any] | None:
        """Une série, parsée. `None` si la page est injoignable ou illisible."""
        spec = SERIES.get(key)
        if spec is None:
            return None
        url = f"{MULTPL_BASE_URL}/{spec.path}/table/by-month"
        try:
            await self.limiter.acquire()
            r = await self._client.get(url)
            if r.status_code != 200:
                logger.warning("multpl %s : HTTP %s", key, r.status_code)
                return None
            parsed = await asyncio.to_thread(parse_table, r.text)
        except Exception as e:  # noqa: BLE001 — le client ne lève jamais
            logger.warning("multpl %s injoignable : %s", key, e)
            return None

        if parsed.get("unavailable_reason"):
            logger.warning(
                "multpl %s illisible : %s", key, parsed["unavailable_reason"]
            )
            return None
        if parsed["unit"] != spec.unit:
            # L'unité attendue est celle MESURÉE le 2026-09-18. Un changement
            # silencieux (un ratio qui devient un pourcentage) ferait servir un
            # nombre cent fois trop petit sous le bon nom. On refuse.
            logger.warning(
                "multpl %s : unité %s au lieu de %s — page probablement modifiée",
                key, parsed["unit"], spec.unit,
            )
            return None
        parsed["key"] = key
        parsed["label"] = spec.label
        parsed["source_path"] = spec.path
        if spec.note:
            parsed["note"] = spec.note
        return parsed

    async def fetch_all(self, keys: tuple[str, ...] = SERIES_KEYS) -> dict[str, Any]:
        """Les séries demandées, cachées ENSEMBLE sous une clé unique.

        Une entrée par série aurait multiplié les allers-retours Redis sans
        rien gagner : les quatre pages changent le même jour, au même rythme.
        """
        cache_key = Cache.build_key(
            "market_valuation", MARKET_VALUATION_CACHE_VERSION, ":".join(keys)
        )
        cached = await self.cache.get(cache_key)
        if cached is not None:
            return {"data": cached, "cached": True}

        out: dict[str, Any] = {}
        for key in keys:
            parsed = await self.fetch_series(key)
            if parsed is not None:
                out[key] = parsed

        if not out:
            # Un payload entièrement vide n'est PAS caché : une panne
            # passagère serait sinon resservie pendant tout le TTL. Même règle
            # que les groupes `unavailable` de `/macro/us/extended`.
            return {"data": {}, "cached": False}

        await self.cache.set(cache_key, out, CACHE_TTL["market_valuation"])
        return {"data": out, "cached": False}
