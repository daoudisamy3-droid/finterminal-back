"""Positions vendeuses nettes AGRÉGÉES par émetteur, hors États-Unis.

Deux registres, et ils ont été retenus parce qu'ils partagent une **nature** et
une **unité** : une position nette agrégée par émetteur, en pourcentage du
capital, clé par ISIN. Mesures : `docs/phase0/parallele-positions-vendeuses-hors-us.md`
(Royaume-Uni) et `docs/phase0/parallele-positions-vendeuses-asie.md` (Danemark).
Décision : `docs/short-positions-intl.md`.

| Registre | Autorité | Seuil de l'agrégat | Fraîcheur mesurée |
| --- | --- | --- | --- |
| `uk` | Financial Conduct Authority | 0,20 % observé | date du jour, sans heure |
| `dk` | Finanstilsynet | **0,10 %** | **horodatée à la seconde** |

## CE QUI N'EST PAS SERVI ICI, ET POURQUOI — la règle est l'unité, pas le pays

Trois autres registres ont été mesurés et sont **délibérément absents** :

- **Japon (JPX)** — nominatif, et son ratio est une **fraction** (0,0174 pour
  1,74 %), pas un pourcentage. Deux conventions d'unité dans une même liste
  fabriqueraient un facteur 100 silencieux. Son fichier est en outre du BIFF
  `.xls`, qu'`openpyxl` ne lit pas : il demanderait `xlrd`, une dépendance de
  plus, donc un arbitrage à rendre et non à glisser.
- **Hong Kong (SFC)** — agrégé, mais en **actions et en dollars de Hong Kong** :
  aucun pourcentage. Servir un nombre d'actions sous un champ nommé
  `position_pct` serait faux ; servir une colonne vide serait du bruit.
- **Allemagne (Bundesanzeiger)** — nominatif, et son export demande le cookie
  de session de la page publique. Fragile, et surtout : une somme de positions
  nominatives **n'est pas** un agrégat (voir la non-additivité ci-dessous).

C'est la doctrine des vocabulaires appliquée telle quelle : on ne mélange pas
deux natures sous un même nom. Et la frontière la plus importante est avec ce
que le dépôt sert déjà : **FINRA Reg SHO est un VOLUME échangé dans la séance,
jamais une position ouverte.** Les deux se ressemblent de loin et ne se
comparent pas.

## TROIS PIÈGES MESURÉS, chacun verrouillé par un test

1. **« Courant » ne veut pas dire « récent ».** Les 429 lignes du fichier
   britannique portent des dates qui remontent au **2021-04-26** : une position
   reste courante tant qu'elle n'a pas changé. Mesuré le 2026-12-12, **7 lignes
   sur 429** seulement portent la date la plus récente du fichier. Servir ce
   fichier comme « les positions du jour » serait faux pour 98 % de ses lignes.
   D'où `position_date` sur CHAQUE ligne, et `rows_at_latest_position_date` dans
   le résumé — le chiffre qui empêche la lecture fausse.

2. **L'agrégat n'est PAS la somme des positions publiées.** Le seuil de
   publication individuelle est de 0,5 % ; **102 sociétés britanniques sur 429**
   affichent un agrégat inférieur à ce seuil. Le cas danois est le plus net et
   il porte sur une ligne réellement détenue : **Novo Nordisk est agrégé à
   0,40 % alors qu'aucune position nominative vivante n'existe sur le titre.**
   Un terminal qui ne lirait que les registres nominatifs conclurait que
   personne n'est vendeur. `aggregate_is_not_a_sum` le dit dans le payload.

3. **Un registre ne couvre que son marché.** AIXTRON et Novo Nordisk sont
   absents du registre britannique ; Rio Tinto est absent du danois. Une absence
   n'est donc PAS une position nulle — `null ≠ 0`, appliqué au cas le plus
   discret : l'absence de ligne.

## Formats — trois détails qui cassent un parseur naïf

- Le CSV britannique commence par un **BOM UTF-8** (`ef bb bf`) : décodé en
  `utf-8` simple, le premier nom de colonne porte un caractère invisible et la
  lecture par en-tête échoue. D'où `utf-8-sig`.
- Ses dates sont **jour d'abord** (`26/11/2026`). Lues mois d'abord, une ligne
  sur deux reste plausible et fausse.
- Le tableau danois écrit ses nombres **à la virgule** (`9,73`) et ses dates
  en `JJ-MM-AAAA HH:MM:SS`.

Comme les autres clients hors SEC, celui-ci **ne lève jamais** : il rend `None`
et journalise un avertissement.
"""

from __future__ import annotations

import csv
import io
import logging
import statistics
from datetime import date, datetime
from html.parser import HTMLParser
from typing import Any

import httpx

from app.cache import Cache
from app.config import (
    CACHE_TTL,
    FCA_RATE_BURST,
    FCA_RATE_LIMIT_PER_SEC,
    FCA_SHORT_POSITIONS_URL,
    FINANSTILSYNET_RATE_BURST,
    FINANSTILSYNET_RATE_LIMIT_PER_SEC,
    FINANSTILSYNET_SHORT_POSITIONS_URL,
)
from app.services.rate_limiter import RateLimiter
from app.services.source_calls import count_calls

logger = logging.getLogger(__name__)

FAMILY = "short_positions_intl"

#: Version de forme de ce qui est caché : la liste normalisée et son résumé.
_CACHE_VERSION = "v1"

#: Budgets PROPRES, un par autorité — jamais `SEC_LIMITER`, `FINRA_LIMITER`,
#: `CFTC_LIMITER` ni celui d'un autre fournisseur. Ni la FCA ni le
#: Finanstilsynet ne publient de plafond : même prudence que
#: `BUNDESBANK_LIMITER`, une sanction inconnue se paie plus cher qu'un débit
#: bridé. Un appel par heure derrière le cache : le bridage ne coûte rien.
FCA_LIMITER = RateLimiter(FCA_RATE_LIMIT_PER_SEC, capacity=FCA_RATE_BURST)
FINANSTILSYNET_LIMITER = RateLimiter(
    FINANSTILSYNET_RATE_LIMIT_PER_SEC, capacity=FINANSTILSYNET_RATE_BURST
)

#: Le seuil de publication d'une position NOMINATIVE, commun aux deux régimes
#: européens. Il ne borne pas l'agrégat : il explique pourquoi l'agrégat ne se
#: reconstruit pas en additionnant les lignes nommées.
INDIVIDUAL_DISCLOSURE_THRESHOLD_PCT = 0.5

AGGREGATE_IS_NOT_A_SUM = (
    "Un agrégat n'est pas la somme des positions nominatives publiées : "
    "les positions sous le seuil de publication individuelle (0,5 %) y entrent "
    "sans être visibles une par une. Mesuré : Novo Nordisk est agrégé à 0,40 % "
    "sans aucune position nominative vivante."
)

CURRENT_IS_NOT_RECENT = (
    "« Courante » veut dire « non close », pas « du jour » : une position reste "
    "courante tant qu'elle n'a pas changé. Lire `position_date` ligne par ligne, "
    "et `rows_at_latest_position_date` pour savoir combien de lignes datent "
    "réellement du dernier jour du fichier."
)

NOT_A_VOLUME = (
    "Une position nette déclarée n'est pas un volume échangé : ne jamais "
    "comparer ces chiffres à ceux de FINRA Reg SHO (`ticker_short_volume`), "
    "ni les additionner."
)

REGISTERS: dict[str, dict[str, Any]] = {
    "uk": {
        "register": "uk",
        "country": "GB",
        "authority": "Financial Conduct Authority",
        "source_page": (
            "https://www.fca.org.uk/markets/short-selling/"
            "notification-disclosure-net-short-positions"
        ),
        "file": "aggregated-current-net-short-positions.csv",
        "aggregate_threshold_pct": None,
        "timestamp_granularity": "date",
        "covers": "Titres soumis à déclaration au Royaume-Uni.",
    },
    "dk": {
        "register": "dk",
        "country": "DK",
        "authority": "Finanstilsynet",
        "source_page": (
            "https://www.finanstilsynet.dk/finansielle-temaer/kapitalmarked/"
            "selskabsmeddelelser/aggregerede-korte-nettopositioner"
        ),
        "file": "aggregerede-korte-nettopositioner (tableau HTML)",
        "aggregate_threshold_pct": 0.1,
        "timestamp_granularity": "second",
        "covers": "Actions danoises.",
    },
}


# ---------------------------------------------------------------- analyse pure


def _number(value: str | None) -> float | None:
    """Un nombre, virgule ou point décimal. `None` si illisible — jamais `0`."""
    if value is None:
        return None
    text = value.strip().replace("\xa0", "").replace(" ", "").replace(",", ".")
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _uk_date(value: str | None) -> str | None:
    """`JJ/MM/AAAA` → ISO. Jour d'abord : lu autrement, une date sur deux ment."""
    if not value:
        return None
    try:
        return datetime.strptime(value.strip(), "%d/%m/%Y").date().isoformat()
    except ValueError:
        return None


def _dk_datetime(value: str | None) -> tuple[str | None, str | None]:
    """`JJ-MM-AAAA HH:MM:SS` → (date ISO, horodatage ISO).

    Le Danemark est le seul des cinq registres mesurés à dater à la seconde.
    L'horodatage est servi TEL QUEL, sans fuseau : la source n'en déclare pas,
    et en inventer un (UTC ou Europe/Copenhagen) serait une affirmation.
    """
    if not value:
        return None, None
    text = value.strip()
    for fmt in ("%d-%m-%Y %H:%M:%S", "%d-%m-%Y %H:%M", "%d-%m-%Y"):
        try:
            parsed = datetime.strptime(text, fmt)
        except ValueError:
            continue
        stamp = parsed.isoformat() if fmt != "%d-%m-%Y" else None
        return parsed.date().isoformat(), stamp
    return None, None


def _column(headers: list[str], *needles: str) -> int | None:
    """L'index de la première colonne dont l'en-tête porte tous les mots voulus.

    Par mots-clés et non par position : les deux autorités écrivent des en-têtes
    longs (« Aggregated net short position (%) »), qu'un jour elles reformuleront.
    Une lecture positionnelle survivrait à un renommage et **servirait la mauvaise
    colonne en silence** — c'est exactement ce qu'on refuse.
    """
    for index, header in enumerate(headers):
        low = header.lower()
        if all(n.lower() in low for n in needles):
            return index
    return None


def parse_uk(raw: str) -> list[dict[str, Any]]:
    """Le CSV agrégé de la FCA → lignes normalisées.

    `raw` doit déjà être décodé ; le BOM est retiré ici pour que la fonction
    reste juste qu'on lui passe le texte d'un fichier ou celui d'un test.
    """
    text = raw.lstrip("﻿")
    rows = list(csv.reader(io.StringIO(text)))
    if not rows:
        return []
    headers = [h.strip().lstrip("﻿") for h in rows[0]]
    i_name = _column(headers, "name")
    i_isin = _column(headers, "isin")
    i_pct = _column(headers, "net short position")
    i_date = _column(headers, "position date")
    if None in (i_name, i_isin, i_pct, i_date):
        logger.warning("short_positions_intl uk : en-têtes inattendus %s", headers)
        return []
    out: list[dict[str, Any]] = []
    for row in rows[1:]:
        if len(row) <= max(i_name, i_isin, i_pct, i_date):  # type: ignore[type-var]
            continue
        isin = row[i_isin].strip().upper()  # type: ignore[index]
        pct = _number(row[i_pct])  # type: ignore[index]
        if not isin or pct is None:
            continue
        out.append(
            {
                "isin": isin,
                "issuer": row[i_name].strip(),  # type: ignore[index]
                "position_pct": pct,
                "position_date": _uk_date(row[i_date]),  # type: ignore[index]
                "reported_at": None,
                "register": "uk",
            }
        )
    return out


class _TableParser(HTMLParser):
    """Le premier tableau d'une page, en lignes de cellules. stdlib seule.

    `lxml` est épinglé mais n'est tiré que par edgartools : une page de 94 Ko
    lue une fois par heure n'a pas besoin d'un arbre complet, et la
    bibliothèque standard rend le parseur testable sans réseau ni dépendance.
    """

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.rows: list[list[str]] = []
        self._row: list[str] | None = None
        self._cell: list[str] | None = None
        self._done = False

    def handle_starttag(self, tag: str, attrs: Any) -> None:
        if self._done:
            return
        if tag == "tr":
            self._row = []
        elif tag in ("td", "th") and self._row is not None:
            self._cell = []

    def handle_endtag(self, tag: str) -> None:
        if self._done:
            return
        if tag in ("td", "th") and self._cell is not None and self._row is not None:
            self._row.append("".join(self._cell).strip())
            self._cell = None
        elif tag == "tr" and self._row is not None:
            if self._row:
                self.rows.append(self._row)
            self._row = None
        elif tag == "table" and self.rows:
            # Le premier tableau suffit : les suivants sont de la mise en page.
            self._done = True

    def handle_data(self, data: str) -> None:
        if self._cell is not None:
            self._cell.append(data)


def parse_dk(html: str) -> list[dict[str, Any]]:
    """Le tableau agrégé du Finanstilsynet → lignes normalisées."""
    parser = _TableParser()
    parser.feed(html)
    rows = parser.rows
    if len(rows) < 2:
        return []
    headers = rows[0]
    i_isin = _column(headers, "isin")
    i_name = _column(headers, "udsteder")
    i_pct = _column(headers, "korte nettopositioner")
    i_when = _column(headers, "senest")
    if None in (i_isin, i_name, i_pct, i_when):
        logger.warning("short_positions_intl dk : en-têtes inattendus %s", headers)
        return []
    out: list[dict[str, Any]] = []
    for row in rows[1:]:
        if len(row) <= max(i_isin, i_name, i_pct, i_when):  # type: ignore[type-var]
            continue
        isin = row[i_isin].strip().upper()  # type: ignore[index]
        pct = _number(row[i_pct])  # type: ignore[index]
        if not isin or pct is None:
            continue
        position_date, reported_at = _dk_datetime(row[i_when])  # type: ignore[index]
        out.append(
            {
                "isin": isin,
                "issuer": row[i_name].strip(),  # type: ignore[index]
                "position_pct": pct,
                "position_date": position_date,
                "reported_at": reported_at,
                "register": "dk",
            }
        )
    return out


def summarise(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Le résumé d'un registre, et `rows_at_latest_position_date` est le chiffre clé.

    C'est lui qui interdit de lire le fichier comme « les positions du jour » :
    mesuré au Royaume-Uni, 7 lignes sur 429 seulement portent la dernière date.
    """
    if not rows:
        return {
            "issuers": 0,
            "distinct_isins": 0,
            "position_pct": {"min": None, "median": None, "max": None},
            "below_individual_threshold": 0,
            "position_date": {"min": None, "max": None, "distinct": 0},
            "rows_at_latest_position_date": 0,
        }
    pct = [r["position_pct"] for r in rows]
    dates = sorted({r["position_date"] for r in rows if r["position_date"]})
    latest = dates[-1] if dates else None
    return {
        "issuers": len(rows),
        "distinct_isins": len({r["isin"] for r in rows}),
        "position_pct": {
            "min": min(pct),
            "median": statistics.median(pct),
            "max": max(pct),
        },
        "below_individual_threshold": sum(
            1 for p in pct if p < INDIVIDUAL_DISCLOSURE_THRESHOLD_PCT
        ),
        "position_date": {
            "min": dates[0] if dates else None,
            "max": latest,
            "distinct": len(dates),
        },
        "rows_at_latest_position_date": (
            sum(1 for r in rows if r["position_date"] == latest) if latest else 0
        ),
    }


def filter_rows(
    rows: list[dict[str, Any]],
    *,
    isin: list[str] | None = None,
    register: str | None = None,
    min_position_pct: float | None = None,
    q: str | None = None,
) -> list[dict[str, Any]]:
    """Filtre, puis tri décroissant par position. `isin` accepte plusieurs codes."""
    kept = rows
    if register:
        kept = [r for r in kept if r["register"] == register]
    if isin:
        wanted = {code.strip().upper() for code in isin if code and code.strip()}
        kept = [r for r in kept if r["isin"] in wanted]
    if min_position_pct is not None:
        kept = [r for r in kept if r["position_pct"] >= min_position_pct]
    if q:
        needle = q.strip().lower()
        kept = [r for r in kept if needle in r["issuer"].lower()]
    return sorted(kept, key=lambda r: (-r["position_pct"], r["isin"]))


# ------------------------------------------------------------------- transport


class ShortPositionsIntlClient:
    """Lecture des deux registres, puis cache. Ne lève jamais.

    **À la demande + cache, PAS d'ingestion**, pour la raison du short interest
    FINRA : les deux fichiers pèsent ensemble ~116 Ko, un appel chacun, et le
    danois est révisé plusieurs fois par jour — une table ingérée se périmerait
    en silence entre deux passages de cron.

    **TTL d'une heure, calé sur la fréquence de CHANGEMENT et non de
    publication** : le registre danois a bougé quatre fois dans la journée du
    2026-12-11 (09:16, 10:24, 12:48, 18:31). Un TTL quotidien servirait la
    position de la veille un jour sur deux.

    Un registre muet n'emporte pas l'autre : il sort en `unavailable` nommé.
    """

    def __init__(
        self,
        cache: Cache,
        fca_limiter: RateLimiter | None = None,
        dk_limiter: RateLimiter | None = None,
    ) -> None:
        self.cache = cache
        self.limiters = {
            "uk": fca_limiter or FCA_LIMITER,
            "dk": dk_limiter or FINANSTILSYNET_LIMITER,
        }
        self.client = count_calls(httpx.AsyncClient(
            timeout=httpx.Timeout(30.0, connect=10.0),
            follow_redirects=True,
            # `User-Agent` générique : jamais de donnée personnelle vers un tiers.
            headers={"User-Agent": "FinTerminal/1.0", "Accept": "*/*"},
        ), "short_positions_intl")

    async def close(self) -> None:
        await self.client.aclose()

    async def _fetch(self, register: str, url: str) -> tuple[str | None, str | None]:
        """(texte, `Last-Modified`) ou (`None`, `None`). Ne lève jamais."""
        try:
            await self.limiters[register].acquire()
            resp = await self.client.get(url)
        except Exception as e:  # noqa: BLE001 — le client ne lève jamais
            logger.warning(
                "short_positions_intl %s : injoignable (%s)", register, type(e).__name__
            )
            return None, None
        if resp.status_code != 200:
            logger.warning(
                "short_positions_intl %s : HTTP %s", register, resp.status_code
            )
            return None, None
        # Le CSV britannique porte un BOM : `utf-8-sig` le retire, et le parseur
        # le retire aussi — deux filets, parce qu'un BOM ne se voit pas à l'œil.
        resp.encoding = resp.encoding or "utf-8-sig"
        return resp.text, resp.headers.get("last-modified")

    async def get_registers(self) -> dict[str, Any] | None:
        """Les deux registres, normalisés, résumés et cachés.

        `None` seulement si les DEUX sont muets : un registre vivant se sert.
        """
        key = Cache.build_key(FAMILY, "aggregated", _CACHE_VERSION)
        cached = await self.cache.get(key)
        if cached is not None:
            return cached

        sources: dict[str, Any] = {}
        rows: list[dict[str, Any]] = []
        for register, url, parse in (
            ("uk", FCA_SHORT_POSITIONS_URL, parse_uk),
            ("dk", FINANSTILSYNET_SHORT_POSITIONS_URL, parse_dk),
        ):
            raw, last_modified = await self._fetch(register, url)
            spec = dict(REGISTERS[register])
            if raw is None:
                spec |= {"status": "unavailable", "reason": "register_unreachable"}
                sources[register] = spec
                continue
            parsed = parse(raw)
            if not parsed:
                spec |= {"status": "unavailable", "reason": "register_unparsable"}
                sources[register] = spec
                continue
            rows.extend(parsed)
            spec |= {
                "status": "ok",
                "reason": None,
                "source_last_modified": last_modified,
                "bytes_read": len(raw.encode("utf-8")),
                "summary": summarise(parsed),
            }
            sources[register] = spec

        if not rows:
            return None
        payload = {"rows": rows, "registers": sources}
        await self.cache.set(key, payload, CACHE_TTL[FAMILY])
        return payload
