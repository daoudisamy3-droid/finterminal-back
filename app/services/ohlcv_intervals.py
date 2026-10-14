"""Bougies hebdomadaires et mensuelles : seaux, agrégation, bougie incomplète.

Mesures : `docs/phase0/ohlcv-weekly-monthly.md`. Décision :
`docs/ohlcv-weekly-monthly.md`. Sonde : `scripts/measure_ohlcv_intervals.py`.

Ce module existe pour DEUX raisons mesurées, et aucune autre.

## 1. Le défaut « sous-unité » ne traverse pas l'intervalle

`app/services/total_return.py` est le module UNIQUE du correctif des lignes
cotées en sous-unité (GBp, GBX, ZAc, ILA) : Yahoo y applique le coupon cent
fois trop faiblement. Jusqu'au 2026-10-04 ce correctif ne s'appliquait QU'À
l'intervalle `1d`, et sa docstring disait pourquoi — « un facteur reconstruit
sur des clôtures hebdomadaires ne serait pas celui de la veille ». **C'est
vrai, et c'est mesuré** : reconstruire directement sur les bougies hebdo rend
+836,88 % au lieu de +825,22 % sur RIO.L en mensuel sur 10 ans, soit 1,2 %
d'écart relatif maximum par bougie.

Trois corrections ont été mesurées sur RIO.L, 10 ans, 562 bougies
hebdomadaires et 130 mensuelles (`docs/phase0/ohlcv-weekly-monthly.md` §5) :

- **(a) l'`auto_adjust` de Yahoo à cet intervalle** : +298,55 % contre
  +788,67 % attendus en hebdomadaire. C'est le défaut ×100, intact.
- **(b) la bougie brute multipliée par le facteur de fin de seau** : exacte sur
  la clôture (écart nul sur 562 et 130 bougies) mais fausse de **7,68 %** sur
  l'ouverture des bougies qui contiennent un détachement — l'ouverture a été
  cotée AVANT le détachement, pas après.
- **(c) la reconstruction appliquée aux bougies hebdo** : fausse de 1,2 %.

Aucune des trois ne tient. Celle qui tient est **l'agrégation de la série
quotidienne DÉJÀ corrigée** : chaque bougie n'y porte que des prix réellement
cotés, chacun multiplié par le facteur de SA séance. C'est ce que fait
`aggregate_records`, et c'est le seul chemin que les lignes en sous-unité
empruntent en hebdomadaire et en mensuel.

**`yfinance` dit la même chose, dans sa propre source, et c'est la
corroboration la plus forte de ce lot.** `scrapers/history.py`, dans la
branche que l'option `repair` ouvre pour `5d`/`1wk`/`1mo`/`3mo`, commente :

    # Yahoo's way of adjusting mutiday intervals is fundamentally broken.
    # Have to fetch 1d, adjust, then resample.

« Fetch 1d, adjust, then resample » est mot pour mot le chemin retenu ici. Et
cette correction amont n'est accessible **que derrière l'option `repair`**,
qui est INTERDITE dans ce dépôt — 10 échecs sur 10 sous pandas 3, et
`tests/test_yfinance_pin.py` vérifie qu'elle n'est passée nulle part. Ce
module livre donc ce que cette option aurait livré, sans elle.

Son `_resample` emploie `W-MON` et `MS` avec `label='left'` et
`closed='left'` : exactement les seaux de `bucket_start`. L'ancrage n'est pas
une convention choisie ici, c'est celle de la source.

**Ce n'est pas une reconstruction de la source, c'est sa reproduction.** Mesuré
sur les fixtures : la même agrégation appliquée à la série quotidienne BRUTE
redonne les bougies hebdomadaires et mensuelles brutes de Yahoo, ouverture,
plus haut, plus bas, clôture et volume — à la précision du flottant sur les
seaux complets. Le volume hebdomadaire de Yahoo est la somme EXACTE des
volumes quotidiens (écart nul sur 562 seaux sur 562), et les dividendes comme
les splits y sont conservés au centième près.

Les lignes qui ne sont PAS en sous-unité continuent de sortir de la source
INCHANGÉES au bit près, exactement comme en quotidien. La règle du dépôt ne
bouge pas : on ne corrige que ce qui est mesuré fautif.

## 2. La bougie incomplète doit être NOMMÉE

Yahoo sert le seau calendaire EN COURS comme une période pleine. Mesuré le
2026-10-04 sur AAPL : la bougie `1mo` datée `2026-10-01` porte O=330.0,
H=334.54, L=325.81, C=333.69 — l'agrégat des **2 seules séances** d'octobre,
sur 21 attendues. Rien, dans l'enregistrement servi, ne l'en distingue.

Et le bord GAUCHE est atteint aussi : une fenêtre ouverte en milieu de semaine
fait servir la première bougie TRONQUÉE mais DATÉE du lundi de son seau. La
même bougie `2026-08-31` sort avec Open=316.98 sur une fenêtre ouverte le lundi
et Open=326.87 sur une fenêtre ouverte le mercredi suivant.

`partial_candles` nomme les deux bords. La règle est CALENDAIRE et non
boursière : un seau est déclaré incomplet tant que sa date de fin n'est pas
passée. Un samedi, la semaine n'a plus de séance à recevoir mais son seau n'est
pas clos — la bougie est alors signalée incomplète **par excès**. C'est le sens
du refus dans ce dépôt : un faux rouge se vérifie, un faux vert se propage.
"""

from __future__ import annotations

import calendar
from collections.abc import Mapping, Sequence
from datetime import date, datetime, timedelta, timezone
from typing import Any

#: Intervalles servis par ce module, et le nom du seau de chacun. Les clés sont
#: le vocabulaire yfinance ; la route, elle, sert `1week` / `1month` (cf.
#: `TIMEFRAME_TO_INTERVAL`).
BUCKET_RULES: dict[str, str] = {
    "1wk": "semaine ISO, ouverte le lundi",
    "1mo": "mois civil",
}

#: Seau du QUOTIDIEN. Il n'entre pas dans `BUCKET_RULES` : il n'y a rien à
#: agréger dans une séance, et `bucket_start` doit continuer de lever sur `1d`.
DAILY_BUCKET = "séance de la place"

#: Règle de la bougie quotidienne EN COURS. Elle ne lit AUCUNE heure de clôture.
#:
#: `_MARKET_CLOSE_LOCAL` (`app/services/risk.py`) ne tabule que New York et
#: Berlin, et le dépôt refuse d'approximer la clôture d'une place qu'il ne
#: connaît pas. Mais la ligne servie porte DÉJÀ le décalage de sa place, et
#: `_offset_suffix` dit qu'il est RECOPIÉ de la source : comparer la date de la
#: ligne à la date locale de la place suffit, sans table et sans appel réseau.
#:
#: Mesuré le 2026-10-14 sur 48 instants et deux places (New York −04:00, Tokyo
#: +09:00) : **zéro faux négatif** — la règle ne déclare jamais complète une
#: barre qui bouge encore. Son coût est un excès PRUDENT de 8 h/jour à New York
#: et 9 h/jour à Tokyo, entre la cloche et minuit local, soit la même direction
#: que l'excès déjà assumé du seau calendaire.
DAILY_SESSION_RULE = (
    "la derniere ligne est nommee EN COURS tant que sa date egale la date "
    "locale de sa place, lue sur le DECALAGE que la source attache a la ligne ; "
    "aucune heure de cloture n'est supposee, donc la bougie reste signalee en "
    "cours de la cloche a minuit local — un exces PRUDENT et jamais un silence"
)

#: Vocabulaire de la route → vocabulaire yfinance. `timeframe` est l'axe
#: d'intervalle que `/ohlcv` sert DÉJÀ (`1day`, `1hour`, `4hour`) ; `1week` et
#: `1month` s'y ajoutent plutôt que d'ouvrir un second axe qui nommerait la
#: même chose deux fois.
TIMEFRAME_TO_INTERVAL: dict[str, str] = {
    "1day": "1d",
    "1week": "1wk",
    "1month": "1mo",
}

#: Intervalles pour lesquels le correctif « sous-unité » est appliqué. `1d` par
#: le chemin historique (`rebuild_adjusted_records` seul), `1wk` et `1mo` par
#: l'agrégation de ce même quotidien corrigé.
REBUILT_INTERVALS: frozenset[str] = frozenset({"1d", *BUCKET_RULES})

#: Colonnes dont l'agrégat est une SOMME. `Capital Gains` n'apparaît que sur les
#: fonds ; l'omettre la ferait tomber dans le réducteur par défaut (« dernière
#: valeur du seau »), ce qui perdrait les distributions intermédiaires.
_SUMMED = ("Volume", "Dividends", "Capital Gains")

#: Le nom de colonne des splits, servi avec une espace par yfinance.
_SPLITS = "Stock Splits"


def bucket_start(day: date, interval: str) -> date:
    """Premier jour du seau qui contient `day`.

    Lundi de la semaine ISO pour `1wk`, premier du mois civil pour `1mo` —
    **les ancrages de Yahoo, mesurés** : une semaine dont le lundi est férié
    reste datée de ce lundi (AAPL, `2026-09-07`, Labor Day).
    """
    if interval == "1wk":
        return day - timedelta(days=day.weekday())
    if interval == "1mo":
        return day.replace(day=1)
    raise ValueError(f"intervalle sans seau : {interval}")


def bucket_end(day: date, interval: str) -> date:
    """Dernier jour du seau qui contient `day`. Dimanche, ou fin de mois."""
    start = bucket_start(day, interval)
    if interval == "1wk":
        return start + timedelta(days=6)
    return start.replace(day=calendar.monthrange(start.year, start.month)[1])


def _row_day(row: Mapping[str, Any]) -> date | None:
    raw = row.get("Date", row.get("date"))
    if raw is None:
        return None
    try:
        return date.fromisoformat(str(raw)[:10])
    except ValueError:
        return None


def _offset_suffix(row: Mapping[str, Any]) -> str:
    """Le décalage horaire du `Date` d'une ligne, tel que la source le sert.

    Il est RECOPIÉ et non recalculé : le dépôt ne porte pas de table de fuseaux,
    et reconstruire `+01:00` à partir du nom de place serait une donnée
    déduite. Le décalage retenu est celui de la PREMIÈRE ligne du seau — pour
    un seau qui chevauche un changement d'heure, la partie DATE reste juste et
    c'est elle que tout le dépôt lit.
    """
    raw = str(row.get("Date", row.get("date", "")))
    return raw[19:] if len(raw) > 19 else ""


def _row_offset(row: Mapping[str, Any]) -> timedelta | None:
    """Décalage UTC de la place, lu sur le `Date` de la ligne. `None` si absent.

    Même doctrine que `_offset_suffix` : le décalage est RECOPIÉ de la source,
    jamais déduit d'un suffixe de symbole ni d'un nom de place. Les chemins FMP
    et TwelveData de `/ohlcv` peuvent servir une date nue — on rend alors `None`
    plutôt que de retomber sur UTC, qui serait un fuseau inventé.
    """
    raw = row.get("Date", row.get("date"))
    if raw is None:
        return None
    try:
        moment = datetime.fromisoformat(str(raw))
    except ValueError:
        return None
    return moment.utcoffset()


def _daily_partial_candle(
    bars: Sequence[Mapping[str, Any]], block: dict[str, Any], clock_utc: datetime
) -> dict[str, Any]:
    """Nomme la bougie QUOTIDIENNE en cours. Règle : `DAILY_SESSION_RULE`.

    Le bord GAUCHE n'existe pas à cet intervalle : une bougie quotidienne est
    une séance, pas un agrégat, donc la fenêtre demandée la garde ou ne la garde
    pas — elle ne la coupe jamais. `window_start` n'est donc pas lu ici.
    """
    block["first_unavailable_reason"] = "quotidien_sans_seau_a_tronquer"

    last_day = _row_day(bars[-1])
    offset = _row_offset(bars[-1])
    if last_day is None:
        block["last_unavailable_reason"] = "date_de_ligne_illisible"
        return block
    if offset is None:
        block["last_unavailable_reason"] = "decalage_de_place_absent_de_la_ligne"
        return block

    if last_day == (clock_utc + offset).date():
        block["last"] = {
            "date": str(bars[-1].get("Date", bars[-1].get("date"))),
            "bucket_start": last_day.isoformat(),
            "bucket_end": last_day.isoformat(),
            "reason": "seance_de_la_place_en_cours",
        }
    return block


def _finite(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number


def aggregate_records(
    rows: Sequence[Mapping[str, Any]], interval: str
) -> list[dict[str, Any]]:
    """Séries quotidiennes → bougies hebdomadaires ou mensuelles.

    Ouverture = première du seau, plus haut = maximum, plus bas = minimum,
    clôture = dernière, volume et dividendes = somme, splits = produit des
    rapports non nuls. L'ORDRE DES CLÉS de la source est conservé, et toute
    colonne inconnue prend la dernière valeur du seau plutôt que d'être
    supprimée : une colonne perdue en silence est une donnée perdue.
    """
    if interval not in BUCKET_RULES:
        raise ValueError(f"intervalle sans seau : {interval}")
    buckets: dict[date, list[Mapping[str, Any]]] = {}
    for row in rows:
        day = _row_day(row)
        if day is None:
            continue
        buckets.setdefault(bucket_start(day, interval), []).append(row)

    out: list[dict[str, Any]] = []
    for start in sorted(buckets):
        group = buckets[start]
        keys = list(group[0].keys())
        record: dict[str, Any] = {}
        for key in keys:
            if key in ("Date", "date"):
                record[key] = f"{start.isoformat()}T00:00:00{_offset_suffix(group[0])}"
            elif key == "Open":
                record[key] = next(
                    (v for v in (_finite(r.get(key)) for r in group) if v is not None),
                    group[0].get(key),
                )
            elif key == "High":
                values = [v for v in (_finite(r.get(key)) for r in group) if v is not None]
                record[key] = max(values) if values else group[-1].get(key)
            elif key == "Low":
                values = [v for v in (_finite(r.get(key)) for r in group) if v is not None]
                record[key] = min(values) if values else group[-1].get(key)
            elif key == "Close":
                record[key] = next(
                    (
                        v
                        for v in (_finite(r.get(key)) for r in reversed(group))
                        if v is not None
                    ),
                    group[-1].get(key),
                )
            elif key in _SUMMED:
                total = 0.0
                for row in group:
                    value = _finite(row.get(key))
                    if value is not None:
                        total += value
                sample = group[0].get(key)
                record[key] = int(total) if isinstance(sample, int) else total
            elif key == _SPLITS:
                product = 1.0
                seen = False
                for row in group:
                    ratio = _finite(row.get(key))
                    if ratio:
                        product *= ratio
                        seen = True
                record[key] = product if seen else 0.0
            else:
                record[key] = group[-1].get(key)
        out.append(record)
    return out


def partial_candles(
    bars: Sequence[Mapping[str, Any]],
    interval: str,
    *,
    window_start: date | None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Nomme les bougies INCOMPLÈTES de la série, aux deux bords.

    `window_start` : premier jour que la fenêtre demandée couvre, quand il est
    connu. Il l'est pour une profondeur relative (`5y`, `3mo`) ; il ne l'est pas
    pour `max` ni `ytd`, et le bloc le dit alors au lieu de le deviner.

    L'horloge s'INJECTE (`now`) : un verdict daté qui lit l'heure du système
    n'est pas testable, et ce dépôt a déjà payé ce piège (PR #145).

    **DEUX RÈGLES, une seule forme de bloc.** `1wk` et `1mo` sont tranchés par
    la règle CALENDAIRE (un seau court tant que sa date de fin n'est pas
    passée) ; `1d` par la règle de SÉANCE (`DAILY_SESSION_RULE`). Ce n'est pas
    un raffinement : appliquée à un seau d'UN JOUR, la règle calendaire déclare
    la barre **complète à chaque instant de la séance** — mesuré, 0 instant sur
    48 où elle la nommerait. C'est pourquoi `1d` LEVAIT ici au lieu de répondre,
    et pourquoi le remède n'est pas d'ajouter `1d` à `BUCKET_RULES` : ce serait
    servir un faux négatif pendant 6 h 30 par séance, soit pire que le silence.
    """
    clock_utc = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    clock = clock_utc.date()
    quotidien = interval == "1d"
    block: dict[str, Any] = {
        "interval": interval,
        "bucket": DAILY_BUCKET if quotidien else BUCKET_RULES.get(interval),
        "rule": (
            DAILY_SESSION_RULE
            if quotidien
            else (
                "un seau est declare incomplet tant que sa date de fin n'est pas "
                "passee ; la regle est calendaire et non boursiere, donc un samedi "
                "la bougie de la semaine est signalee incomplete par exces"
            )
        ),
        "as_of": clock.isoformat(),
        "unit": "date ISO 8601",
        "first": None,
        "last": None,
        "first_unavailable_reason": None,
        "last_unavailable_reason": None,
    }
    if not bars:
        block["first_unavailable_reason"] = "serie_vide"
        return block
    if quotidien:
        return _daily_partial_candle(bars, block, clock_utc)

    last_day = _row_day(bars[-1])
    if last_day is not None:
        end = bucket_end(last_day, interval)
        if end > clock:
            block["last"] = {
                "date": str(bars[-1].get("Date")),
                "bucket_start": bucket_start(last_day, interval).isoformat(),
                "bucket_end": end.isoformat(),
                "reason": "seau_calendaire_en_cours",
            }

    first_day = _row_day(bars[0])
    if window_start is None:
        block["first_unavailable_reason"] = (
            "profondeur absolue (`max`, `ytd`) : la borne de gauche de la "
            "fenetre n'est pas connue de ce chemin, donc la troncature de la "
            "premiere bougie n'est pas mesurable ici"
        )
    elif first_day is not None:
        start = bucket_start(first_day, interval)
        if start < window_start:
            block["first"] = {
                "date": str(bars[0].get("Date")),
                "bucket_start": start.isoformat(),
                "window_start": window_start.isoformat(),
                "reason": "seau_ouvert_avant_la_fenetre_demandee",
            }
    return block


def relative_window_start(period: str, *, now: datetime | None = None) -> date | None:
    """Premier jour couvert par une profondeur RELATIVE. `None` sinon.

    `yfinance` accepte toute profondeur de la forme `<N>d`, `<N>mo` ou `<N>y`
    — mesuré : `3y` rend 753 séances et `4y` 1 004, alors qu'aucune des deux
    n'est dans son propre menu (`is_valid_period_format`). `max` et `ytd`
    n'ont pas de borne de gauche calculable et rendent `None`.

    **L'arithmétique est celle de `yfinance`, relue dans sa source et non
    devinée** : `utils._interval_to_timedelta` rend un `relativedelta`, donc
    des MOIS et des ANNÉES CIVILS, pas 30 ou 365 jours. La première écriture
    de cette fonction comptait `6mo` comme 180 jours et se décalait de 3 jours
    sur `2026-10-04` — assez pour signaler une première bougie tronquée qui ne
    l'est pas, ou l'inverse. Le calcul est reproduit sans dépendre de
    `dateutil` : un mois civil retiré ramène au même numéro de jour, ou au
    dernier jour du mois quand ce numéro n'existe pas.
    """
    clock = (now or datetime.now(timezone.utc)).astimezone(timezone.utc).date()
    text = period.strip().lower()
    for suffix in ("mo", "y", "d"):
        if not text.endswith(suffix):
            continue
        head = text[: -len(suffix)]
        if not head.isdigit():
            return None
        count = int(head)
        if suffix == "d":
            return clock - timedelta(days=count)
        months = count * 12 if suffix == "y" else count
        total = (clock.year * 12 + clock.month - 1) - months
        year, month = divmod(total, 12)
        day = min(clock.day, calendar.monthrange(year, month + 1)[1])
        return date(year, month + 1, day)
    return None
