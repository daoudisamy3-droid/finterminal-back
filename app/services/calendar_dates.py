"""Les dates de `yfinance.Ticker.calendar` — et ce qu'elles ne peuvent pas prouver.

Décision : `docs/yahoo-calendar-dates.md`. Mesures :
`docs/phase0/yahoo-calendar-dates.md`.

Module **pur, sans réseau** : il reçoit le dictionnaire brut que
`YFinanceService.get_calendar` a rendu et une date du jour, et rend le payload
servi. Toute la fragilité de la source est dans le service ; toute la règle de
lecture est ici, donc testable sur des captures figées.

## Les six propriétés mesurées, et ce que chacune impose

1. **`calendar` peut LEVER** (ISDW.L, VOXR.DE, VUSA.L, CSWI mesurés), avec
   `AttributeError: 'NoneType' object has no attribute 'text'` et le vrai motif
   dans `__context__` (`HTTP Error 404`). Classé par
   `YFinanceService._classify_error`, qui sait déjà remonter cette chaîne —
   rien n'est réécrit ici.
2. **`calendar` peut rendre `None`.** Non reproduit le 2026-10-04, garde
   conservée : `build_dates(None)` rend la forme complète.
3. **LA DATE DE PAIEMENT N'EXISTE PAS PARTOUT** — absente sur 13 titres de 21.
   Elle reste `null` avec `unavailable_reason`, et n'est **JAMAIS dérivée** :
   les décalages réellement mesurés sur le portefeuille vont de +5 jours (AIXA)
   à +41 jours (RIO), soit un facteur 8. Une date fausse de trois semaines ne se
   remarque pas ; une date absente, si.
4. **LES DATES SONT SOUVENT DANS LE PASSÉ** — deux tiers des valeurs mesurées,
   jusqu'à `1989-08-08` sur KEX. D'où `is_upcoming` et `days_until`
   **calculés** à côté de chaque date : on sert la donnée telle qu'elle est,
   jamais une promesse.
5. **`Earnings Date` est une LISTE, parfois vide** (`[]` sur PETR4.SA et
   NESN.SW). Servie comme une liste ; `[]` est une réponse, pas une absence.
6. **LE COUPLE PEUT ÊTRE INCOHÉRENT** — NESN.SW : paiement 2025-04-24 pour un
   détachement 2026-04-20, soit 361 jours à l'envers. Les deux champs ne
   décrivent pas le même cycle. D'où `pair_consistent`, et aucune présentation
   des deux dates comme un couple.

## Pourquoi la date de résultats n'est PAS servie comme une 3e source

C'est l'arbitrage central du chantier, et il va contre l'intention annoncée.

Mesuré sur 32 titres : `calendar["Earnings Date"]` et `earnings_dates` — que
`/earnings-surprises` sert déjà par sa jambe yfinance — donnent la **même date
26 fois sur 26 comparables, et diffèrent 0 fois**. Ce sont deux lectures du même
fournisseur par deux points d'entrée.

Un troisième témoin qui ne contredit jamais le deuxième *est* le deuxième. Le
compter comme un avis distinct produirait un `confirmed` sur les désaccords où la
route 2 répond par yfinance — exactement le faux vert que `watchlist_calendar`
interdit déjà sous `same_underlying_source`. Le panneau calendrier de la
watchlist n'est donc pas touché, et le défaut d'indépendance est **servi dans le
payload** (`earnings_date_independence`) plutôt que laissé à deviner.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Mapping

FAMILY = "calendar_dates"
SHAPE_VERSION = "v1"

# Les clés de la source, telles que yfinance 0.2.66 les écrit. Aucune autre clé
# n'a été observée sur le panel de la Phase 0.
KEY_EX_DIVIDEND = "Ex-Dividend Date"
KEY_PAYMENT = "Dividend Date"  # = date de PAIEMENT, malgré le nom
KEY_EARNINGS = "Earnings Date"

EARNINGS_ESTIMATE_KEYS = {
    "high": "Earnings High",
    "low": "Earnings Low",
    "average": "Earnings Average",
}
REVENUE_ESTIMATE_KEYS = {
    "high": "Revenue High",
    "low": "Revenue Low",
    "average": "Revenue Average",
}

# Le seul motif d'absence que ce module puisse affirmer : la source a répondu et
# n'a pas servi ce champ. Une source MUETTE (qui lève) ne passe jamais ici —
# elle est classée par `YFinanceService` et traitée par l'appelant.
REASON_NOT_SERVED = "not_served_by_source"

# L'avertissement d'indépendance, servi tel quel dans chaque payload. Ce ne sont
# pas des commentaires : les chiffres sont la mesure du 2026-10-04 et des tests
# les épinglent, parce que c'est sur eux que repose le refus de compter cette
# date comme un 3e avis.
EARNINGS_DATE_INDEPENDENCE: dict[str, Any] = {
    "provider": "yahoo",
    "shares_provider_with": "earnings_surprises:yfinance",
    "counts_as_third_source": False,
    "measured_identical": 26,
    "measured_different": 0,
    "measured_on": "2026-10-04",
    "note": (
        "CETTE DATE N'EST PAS UN TROISIÈME AVIS. Elle vient de Yahoo, le même "
        "fournisseur que la jambe yfinance de /earnings-surprises, par un autre "
        "point d'entrée : mesuré sur 32 titres, 26 dates identiques sur 26 "
        "comparables et AUCUNE différente. La compter comme une source "
        "indépendante fabriquerait un accord là où une seule source a parlé. "
        "Le recoupement des dates de résultats reste celui de "
        "/portfolio/watchlist/calendar, qui confronte deux routes et ne tient "
        "pas celle-ci pour un témoin."
    ),
}


def parse_calendar_date(value: Any) -> date | None:
    """La date calendaire d'une valeur source, ou `None`. Ne devine JAMAIS.

    Accepte ce que la source et le cache produisent : un `date`/`datetime`
    Python (appel direct) et une chaîne ISO (après un aller-retour JSON). Les
    dix premiers caractères d'une chaîne sont la date **dans le décalage que la
    source a écrit** — on ne la reconvertit pas, même règle et même raison que
    `watchlist_calendar.parse_publication_date` : un changement de fuseau ferait
    d'un détachement du 31 à 20:00 à New York un détachement du 1er à Paris.

    Aucune valeur de repli : une valeur illisible rend `None`, jamais
    `date.today()`. C'est la différence entre « je ne sais pas » et une donnée
    inventée.
    """
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if not isinstance(value, str) or len(value) < 10:
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def describe_date(value: Any, *, today: date) -> dict[str, Any]:
    """Une date, et son caractère passé ou à venir **CALCULÉ**.

    Trois clés, toujours les mêmes, `null` comprises : la forme d'un payload ne
    doit pas dépendre de son contenu, sinon chaque consommateur réinvente la
    distinction entre « absent » et « zéro ».

    `is_upcoming` est vrai à partir d'AUJOURD'HUI inclus — un détachement du
    jour est encore à venir pour qui ouvre l'écran le matin. C'est le seuil de
    `watchlist_calendar.next_publication`, reprise délibérée : deux définitions
    de « à venir » sur deux écrans de dates feraient diverger le vocabulaire du
    terminal.

    `days_until` est **signé** : négatif pour une date passée. Il n'est pas
    borné à zéro, parce que c'est l'écart qui rend visibles les valeurs
    aberrantes de la source — KEX à −13 572 jours se voit, « 0 » se serait lu
    comme « aujourd'hui ».
    """
    parsed = parse_calendar_date(value)
    if parsed is None:
        return {"date": None, "is_upcoming": None, "days_until": None}
    return {
        "date": parsed.isoformat(),
        "is_upcoming": parsed >= today,
        "days_until": (parsed - today).days,
    }


def _estimates(raw: Mapping[str, Any], keys: Mapping[str, str]) -> dict[str, Any]:
    """`{high, low, average}`, `null` quand la source ne sert pas le champ.

    Les deux blocs sont lus séparément et c'est une mesure, pas une précaution :
    PETR4.SA sert `Revenue *` renseignés avec `Earnings *` à `None`. Un bloc
    présent ne garantit pas l'autre.
    """
    out: dict[str, Any] = {}
    for name, source_key in keys.items():
        value = raw.get(source_key)
        # `float('nan')` n'est pas une estimation. `_native` du service le
        # convertit déjà en `None`, mais ce module est appelé aussi sur des
        # captures écrites à la main dans les tests.
        if isinstance(value, float) and value != value:
            value = None
        out[name] = value
    return out


def build_dates(raw: Mapping[str, Any] | None, *, today: date) -> dict[str, Any]:
    """Le payload servi, depuis le `calendar` brut. Même forme quel que soit le contenu.

    `raw` à `None` ou vide n'est pas une erreur : la source a pu répondre sans
    rien porter. `unavailable_reason` le dit, et les champs restent `null` —
    aucune valeur par défaut nulle part.
    """
    served = dict(raw) if isinstance(raw, Mapping) else {}

    ex_dividend = describe_date(served.get(KEY_EX_DIVIDEND), today=today)
    payment = describe_date(served.get(KEY_PAYMENT), today=today)
    payment["unavailable_reason"] = None if payment["date"] else REASON_NOT_SERVED

    # `pair_consistent` reste `null` dès qu'une des deux dates manque : on
    # n'affirme rien sur un couple qu'on n'a pas. `False` est réservé au cas
    # MESURÉ où les deux existent et sont à l'envers (NESN.SW).
    pair_consistent: bool | None = None
    if ex_dividend["date"] and payment["date"]:
        pair_consistent = payment["date"] >= ex_dividend["date"]

    # `Earnings Date` est une liste (parfois vide). Une valeur scalaire est
    # acceptée par tolérance — la source n'en a jamais servi sur le panel, mais
    # la traiter comme un non-itérable éviterait d'épeler une chaîne.
    raw_earnings = served.get(KEY_EARNINGS)
    if isinstance(raw_earnings, (list, tuple)):
        candidates = list(raw_earnings)
    elif raw_earnings is None:
        candidates = []
    else:
        candidates = [raw_earnings]
    earnings = [describe_date(v, today=today) for v in candidates]
    earnings = [e for e in earnings if e["date"]]
    earnings.sort(key=lambda e: e["date"])
    next_earnings = next((e["date"] for e in earnings if e["is_upcoming"]), None)

    return {
        "shape_version": SHAPE_VERSION,
        "as_of": today.isoformat(),
        "ex_dividend": ex_dividend,
        "dividend_payment": payment,
        "pair_consistent": pair_consistent,
        "earnings_dates": earnings,
        "next_earnings_date": next_earnings,
        "earnings_estimates": _estimates(served, EARNINGS_ESTIMATE_KEYS),
        "revenue_estimates": _estimates(served, REVENUE_ESTIMATE_KEYS),
        "earnings_date_independence": dict(EARNINGS_DATE_INDEPENDENCE),
        "unavailable_reason": None if served else REASON_NOT_SERVED,
        "note": (
            "Dates servies telles que la source les écrit, avec leur caractère "
            "passé ou à venir CALCULÉ (`is_upcoming`, `days_until` signé) : "
            "deux tiers des dates mesurées sont dans le passé, jusqu'à 1989 sur "
            "un titre. `dividend_payment` est absent sur la MAJORITÉ des titres "
            "(13 sur 21 mesurés) et reste alors `null` — il n'est jamais dérivé "
            "du détachement, les décalages réels mesurés allant de +5 à "
            "+41 jours. `pair_consistent: false` signale un paiement antérieur "
            "au détachement, mesuré sur un titre : les deux champs ne décrivent "
            "pas toujours le même cycle. La date de résultats n'est PAS une "
            "troisième source — voir `earnings_date_independence`."
        ),
    }
