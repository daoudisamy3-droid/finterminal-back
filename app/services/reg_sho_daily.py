"""Logique pure du volume short QUOTIDIEN déclaré à FINRA (Reg SHO).

Transforme les lignes du jeu `otcMarket/regShoDaily` en la forme servie par
`/ticker/{symbol}/short-volume`. Aucun réseau, aucune I/O.

Mesures : `docs/phase0/parallele-regsho-daily.md` (chantier Parallèle, P7).
Décision : `docs/regsho-daily.md`.

Ce que ce module sert, et ce qu'il refuse de servir :

- **Une ligne par SÉANCE, somme des places de déclaration.** FINRA publie une
  ligne par `reportingFacilityCode` — mesuré : exactement trois pour un titre
  listé (`NCTRF`, `NQTRF`, `NYTRF`), 252 séances chacune sur un an. La somme
  des trois égale **au centième de centième** le fichier consolidé que FINRA
  publie à côté sur son CDN : 0 écart sur 12 324 symboles de la séance du
  2026-12-09, et 0,0 sur AAPL, RIO et EOG champ par champ. Les places sont
  **nommées** dans chaque point (`facilities`), donc la somme se vérifie sans
  refaire l'appel.

- **Les volumes sont FRACTIONNAIRES, la cause est MESURÉE, et rien ne les
  arrondit.** 61,8 % des lignes du consolidé portent un `short_volume` non
  entier (AAPL : 5 853 520,655614). **R101 a daté la cause au jour** : les
  fichiers consolidés du CDN de FINRA sont entiers à **0,0 %** le vendredi
  2026-02-20 et fractionnaires à **62,8 %** le lundi **2026-02-23**, et le
  guide utilisateur de FINRA confirme cette date, ces trois champs et ces six
  décimales. **Ce n'est donc pas une dérive du courtage fractionné** — les
  fichiers de 2019 et de 2024 sont à 0,0 % — **mais un changement de
  déclaration**, dont la notice de FINRA impose de porter la quantité
  « exactly as calculated up to six digits after the decimal, without rounding
  up ». Arrondir contredirait le régulateur sur le champ même qu'il publie.
  Mesuré sur 19 524 valeurs : **toujours exactement six décimales**, partie
  décimale **uniforme** sur [0, 1) à 1,73 point près, **0 incohérence**
  `short > total`. `Decimal` en interne, `float` en sortie — même convention
  que les montants de `edgar_smart_money`.

- **La fenêtre d'un an a CHEVAUCHÉ cette frontière**, de février 2026 à
  février 2027 : une série qui l'enjambe mêle des entiers arrondis et des
  quantités fractionnaires. `coverage.crosses_fractional_boundary` et
  `coverage.sessions_before_fractional` le disent, et rien ne les réconcilie —
  arrondir la partie récente détruirait de la donnée réelle, et les fractions
  du passé ont été perdues à la déclaration.

- **`short_ratio` est de l'ARITHMÉTIQUE, jamais un verdict.** C'est
  `short_volume / total_volume`, servi à six décimales. Aucun mot de jugement
  n'entre dans ce module : le volume short d'un teneur de marché n'est pas un
  pari baissier, et cette famille serait de toute façon un **cinquième
  vocabulaire** après le flux des initiés, la largeur 13F, la position courte
  bimensuelle et le positionnement CFTC. Un `total_volume` nul ou absent sort
  `null`, jamais zéro ni une division protégée.

- **Une séance absente est ABSENTE, pas nulle.** Mesuré : 0 ligne à zéro sur
  les 12 325 du consolidé. Les séances manquantes de la fenêtre demandée sont
  listées dans `coverage.gaps` pour que le front interrompe la courbe —
  jamais d'interpolation, jamais de report, exactement le contrat des trous du
  short interest et de la liquidité nette.

- **La profondeur est SERVIE, parce qu'elle est tronquée.** L'API ne garde
  qu'une **année glissante** : 252 séances du 2025-12-10 au 2026-12-10,
  mesuré, et une requête sans aucune borne de date rend les mêmes 252 séances.
  Demander trois ans rend donc un an **sans rien dire** — le pire cas, celui
  de la licence ICE sur les séries de spread. `coverage.oldest_available` et
  `coverage.window_truncated` le disent dans le payload.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any, Iterable, Mapping

from app.routing import is_sec_class_ticker

__all__ = [
    "DEFAULT_SESSIONS",
    "LABEL",
    "MAX_SESSIONS",
    "MEASURED_API_WINDOW_DAYS",
    "MEASURED_PUBLICATION_HOUR_UTC",
    "build_short_volume",
    "sessions_from_rows",
    "to_finra_symbol",
]

LABEL = "Volume short quotidien déclaré à FINRA (Reg SHO)"

# 30 séances par défaut : un mois de bourse, 4,2 Ko servis (mesuré sur AAPL),
# et la fenêtre que la question « comment ça a bougé cette semaine » demande.
DEFAULT_SESSIONS = 30
# 252 séances = l'année glissante entière que l'API garde. Mesuré à 47,1 Ko
# servis, donc sous le plafond MCP de 200 Ko par construction : aucun refus
# possible sur cette route, quelle que soit la fenêtre demandée.
MAX_SESSIONS = 252

# Fenêtre réellement conservée par l'API, mesurée le 11/12/2026 : 252 séances
# du 2025-12-10 au 2026-12-10, soit 365 jours civils glissants. Ce n'est PAS
# une limite que nous posons : une requête sans borne de date rend exactement
# les mêmes 252 séances.
MEASURED_API_WINDOW_DAYS = 365

# R101 : la date EXACTE à partir de laquelle FINRA publie des quantités
# fractionnaires. Trouvée par dichotomie sur les fichiers consolidés de son CDN
# — 0,0 % de lignes fractionnaires le vendredi 2026-02-20, **62,8 % le lundi
# 2026-02-23** — puis confirmée par le guide utilisateur de FINRA : les trois
# champs de volume peuvent porter des décimales à partir de cette date, à six
# décimales pour les titres NMS. Ce n'est donc PAS une dérive progressive du
# courtage fractionné : les fichiers de 2019 et de 2024 sont à 0,0 %.
FRACTIONAL_FROM = date(2026, 2, 23)

# Heure de publication mesurée sur trois séances consécutives, à la date de
# séance elle-même : 22:17:52, 22:18:04 et 22:18:16 UTC les 8, 9 et 10/12/2026.
# Soit ~17 h 18 à New York, le jour même. C'est ce qui distingue cette famille
# de tout le reste du hors bourse du dépôt : l'ATS est hebdomadaire et publié
# 17 à 31 jours après, le short interest bimensuel et vieux de 11 à 25 jours.
MEASURED_PUBLICATION_HOUR_UTC = 22

# Les trois places de déclaration mesurées pour un titre listé. `ORF` apparaît
# sur les titres de gré à gré ; la liste n'est donc pas une garde, seulement la
# trace de ce qui a été vu — un code inconnu est relayé tel quel.
_MEASURED_FACILITIES = ("NCTRF", "NQTRF", "NYTRF")

_FIELD_DATE = "tradeReportDate"
_FIELD_SYMBOL = "securitiesInformationProcessorSymbolIdentifier"
_FIELD_FACILITY = "reportingFacilityCode"
_FIELD_SHORT = "shortParQuantity"
_FIELD_EXEMPT = "shortExemptParQuantity"
_FIELD_TOTAL = "totalParQuantity"
_FIELD_MARKET = "marketCode"


def to_finra_symbol(symbol: str) -> str:
    """Notre symbole vers celui de ce jeu-là, en majuscules.

    **Une classe d'actions s'écrit avec une barre** : `BRK-B` -> `BRK/B`,
    `BF-B` -> `BF/B`, mesuré les 9, 10 et 11/12/2026 égal au fichier consolidé
    (`scripts/measure_regsho_classes.py`, D155). `BRKB` rend 204 ici, alors que
    le short interest bimensuel le sert sous `BRKB` : deux jeux du même
    régulateur, deux écritures.

    Le reste perd ses séparateurs, à sens unique comme pour le short interest.
    """
    if is_sec_class_ticker(symbol):
        return symbol.upper().replace("-", "/")
    return symbol.upper().replace(".", "").replace("-", "").replace(" ", "").strip()


def _dec(value: Any) -> Decimal | None:
    """Nombre en `Decimal`, ou `None`. Le zéro est conservé : il est licite."""
    if value is None or isinstance(value, bool):
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        return None


def _out(value: Decimal | None) -> float | None:
    return None if value is None else float(value)


def _iso(value: Any) -> str | None:
    """Date de séance en ISO. FINRA sert déjà `YYYY-MM-DD` sur ce jeu."""
    if not value:
        return None
    text = str(value).strip()
    for forme in ("%Y-%m-%d", "%Y%m%d", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(text[: len(forme) + 4], forme).date().isoformat()
        except ValueError:
            continue
    return None


def sessions_from_rows(rows: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Une ligne par séance, places sommées, la plus ancienne d'abord.

    L'API refuse tout tri tant que les clés de partition ne sont pas figées en
    `EQUAL` — elle répond 400 « Sorting is allowed only if all partitions keys
    are specified in EQUAL CompareFilter », `tradeReportDate` étant l'une
    d'elles. Le tri se fait donc ici, exactement comme pour le short interest.
    """
    par_date: dict[str, dict[str, Any]] = {}
    for row in rows:
        jour = _iso(row.get(_FIELD_DATE))
        if jour is None:
            continue
        bloc = par_date.setdefault(
            jour,
            {
                "date": jour,
                "short_volume": None,
                "short_exempt_volume": None,
                "total_volume": None,
                "facilities": [],
                "markets": [],
            },
        )
        for champ, cle in (
            (_FIELD_SHORT, "short_volume"),
            (_FIELD_EXEMPT, "short_exempt_volume"),
            (_FIELD_TOTAL, "total_volume"),
        ):
            valeur = _dec(row.get(champ))
            if valeur is None:
                continue
            courant = bloc[cle]
            bloc[cle] = valeur if courant is None else courant + valeur

        facility = row.get(_FIELD_FACILITY)
        if facility and facility not in bloc["facilities"]:
            bloc["facilities"].append(str(facility))
        marche = row.get(_FIELD_MARKET)
        if marche and marche not in bloc["markets"]:
            bloc["markets"].append(str(marche))

    sorties: list[dict[str, Any]] = []
    for jour in sorted(par_date):
        bloc = par_date[jour]
        short = bloc["short_volume"]
        total = bloc["total_volume"]
        # `null ≠ 0` dans les deux sens : un total nul n'est pas un diviseur,
        # et un short nul sur un total connu est un vrai 0,0.
        ratio: float | None = None
        if short is not None and total is not None and total > 0:
            ratio = float(round(short / total, 6))
        sorties.append(
            {
                "date": jour,
                "short_volume": _out(short),
                "short_exempt_volume": _out(bloc["short_exempt_volume"]),
                "total_volume": _out(total),
                "short_ratio": ratio,
                "facilities": sorted(bloc["facilities"]),
                "markets": sorted(bloc["markets"]),
            }
        )
    return sorties


def _business_days(start: date, end: date) -> list[str]:
    """Les jours du lundi au vendredi de la fenêtre, bornes incluses.

    Sert **uniquement** à nommer les trous. Les jours fériés de marché en font
    partie : mesuré, Thanksgiving 2026 (26/11) n'a pas de fichier et le
    lendemain, demi-séance, en a un. On ne tabule donc aucun calendrier de
    fêtes ici — un trou nommé est honnête, un calendrier à entretenir tombe en
    panne en silence l'année où personne ne le prolonge.
    """
    jours: list[str] = []
    courant = start
    while courant <= end:
        if courant.weekday() < 5:
            jours.append(courant.isoformat())
        courant += timedelta(days=1)
    return jours


def _traverse_la_frontiere(series: list[Mapping[str, Any]]) -> bool:
    """La série demandée chevauche-t-elle le 2026-02-23 ?

    **La fenêtre de l'API est une année glissante, donc elle a chevauché cette
    frontière de février 2026 à février 2027.** Une série qui l'enjambe mêle
    deux régimes de déclaration : des entiers arrondis avant, des quantités
    fractionnaires après. Le guide de FINRA avertit lui-même qu'il faut en
    tenir compte pour comparer de part et d'autre.

    On le DIT plutôt que de le corriger : arrondir la partie récente pour
    l'aligner sur la partie ancienne détruirait de la donnée réelle, et
    reconstituer les fractions du passé est impossible — elles ont été perdues
    à la déclaration. C'est le même contrat que les ruptures de série du short
    interest, où le signal est nommé et le lecteur décide.
    """
    if not series:
        return False
    premier = date.fromisoformat(series[0]["date"])
    dernier = date.fromisoformat(series[-1]["date"])
    return premier < FRACTIONAL_FROM <= dernier


def build_short_volume(
    rows: Iterable[Mapping[str, Any]],
    *,
    symbol: str,
    finra_symbol: str,
    sessions: int,
    window_start: date,
    window_end: date,
    today: date | None = None,
) -> dict[str, Any]:
    """Payload de `/ticker/{symbol}/short-volume`.

    Aucune ligne sur la fenêtre → `status: "no_rows"` et une série vide,
    jamais un zéro : FINRA répond 204 sans corps aussi bien sur un symbole
    qu'il ne connaît pas (mesuré sur `ZZZZQQ` et sur `BRKB`) que sur un titre
    sans déclaration.
    """
    reference = today or date.today()
    # Le filtre de l'API IGNORE LA CASSE (mesuré : `BCPC` ramène aussi `BCpC`,
    # un autre titre, et les deux s'additionnaient) : on ne garde que le symbole
    # exact.
    series = sessions_from_rows(
        row for row in rows if row.get(_FIELD_SYMBOL, finra_symbol) == finra_symbol
    )
    if len(series) > sessions:
        series = series[-sessions:]

    dernier = series[-1] if series else None
    age = None
    if dernier is not None:
        age = (reference - date.fromisoformat(dernier["date"])).days

    couvert = {point["date"] for point in series}
    trous: list[str] = []
    if series:
        trous = [
            jour
            for jour in _business_days(
                date.fromisoformat(series[0]["date"]),
                date.fromisoformat(series[-1]["date"]),
            )
            if jour not in couvert
        ]

    # La borne de l'API est une TRONCATURE, pas notre choix : on la nomme.
    plancher = reference - timedelta(days=MEASURED_API_WINDOW_DAYS)
    tronquee = window_start < plancher

    return {
        "label": LABEL,
        "status": "ok" if series else "no_rows",
        "symbol": symbol.upper(),
        "finra_symbol": finra_symbol,
        "latest": dernier,
        "series": series,
        "window": {
            "sessions_requested": sessions,
            "start": window_start.isoformat(),
            "end": window_end.isoformat(),
            "sessions_served": len(series),
        },
        "coverage": {
            "oldest_served": series[0]["date"] if series else None,
            "newest_served": dernier["date"] if dernier else None,
            "data_age_days": age,
            "gaps": trous,
            "api_window_days": MEASURED_API_WINDOW_DAYS,
            "oldest_available": plancher.isoformat(),
            "window_truncated": tronquee,
            "facilities_measured": list(_MEASURED_FACILITIES),
            "fractional_from": FRACTIONAL_FROM.isoformat(),
            "crosses_fractional_boundary": _traverse_la_frontiere(series),
            "sessions_before_fractional": sum(
                1
                for point in series
                if date.fromisoformat(point["date"]) < FRACTIONAL_FROM
            ),
            "archive_beyond_api": (
                "Au-delà d'un an, FINRA ne publie plus par titre : seuls les "
                "fichiers quotidiens de son CDN remontent à août 2018, et ils "
                "n'ont aucun filtre par titre (545 Ko par séance, ~136 Mo par "
                "an). Chantier d'ingestion à part, non fait."
            ),
        },
        "notes": {
            "fractional_volumes": (
                "Les volumes sont servis tels que FINRA les publie, virgule "
                "comprise. LA CAUSE EST MESURÉE (R101) : depuis le "
                "2026-02-23, FINRA publie les quantités d'actions "
                "FRACTIONNAIRES, à six décimales, et sa propre notice de "
                "déclaration impose de porter la quantité entière « exactly "
                "as calculated up to six digits after the decimal, without "
                "rounding up ». Arrondir contredirait donc le régulateur sur "
                "le champ même qu'il publie. Avant cette date les mêmes "
                "fichiers sont entiers à 0,0 %."
            ),
            "no_verdict": (
                "Un volume short déclaré n'est ni un pari baissier ni une "
                "vente : aucun verdict n'est servi, et le sens des échanges "
                "n'est pas publié par FINRA."
            ),
            "publication": (
                "Publié le jour de la séance, mesuré à 22:18 UTC sur trois "
                "séances consécutives, soit environ 17 h 18 à New York."
            ),
        },
    }
