"""Seaux d'intervalle, agrégation, bougie incomplète — du mois à l'HORAIRE.

Ce titre disait « Bougies hebdomadaires et mensuelles » jusqu'au 2026-10-17, et
il était devenu faux deux fois : la bougie QUOTIDIENNE y est nommée depuis
#166, et l'INTRADAY horaire l'est depuis ce lot (§3).

Mesures : `docs/phase0/ohlcv-weekly-monthly.md` (hebdo, mensuel),
`docs/phase0/ohlcv-bougie-quotidienne.md` (quotidien) et
`docs/phase0/ohlcv-intraday-hourly.md` (horaire). Décision :
`docs/ohlcv-weekly-monthly.md`. Sondes :
`scripts/measure_ohlcv_intervals.py`, `scripts/measure_ohlcv_hourly.py`.

Ce module existe pour TROIS raisons mesurées, et aucune autre.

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
passée, ce dernier jour compris (D122). Un samedi ou un dimanche, la semaine n'a plus de séance à recevoir mais son seau n'est
pas clos — la bougie est alors signalée incomplète **par excès**. C'est le sens
du refus dans ce dépôt : un faux rouge se vérifie, un faux vert se propage.

## 3. L'INTRADAY horaire, et le faux vert que son arrivée a refermé

Mesures : `docs/phase0/ohlcv-intraday-hourly.md`.

**La colonne d'horodatage change de nom.** En quotidien, hebdomadaire et
mensuel la source sert `Date` ; aux neuf intervalles intraday mesurés elle sert
`Datetime`. `_row_day`, `_row_offset` et `_offset_suffix` ne lisaient que
`Date`/`date` : sur une vraie ligne horaire, `partial_candles("1h")` **ne levait
pas** et rendait silencieusement un bloc portant le texte de la règle
CALENDAIRE, `bucket: null` et deux nuls SANS RAISON. Un bloc qui annonce une
règle qui ne s'applique pas est indiscernable d'un bloc correct — c'est
pourquoi le refus porte désormais sur l'INTERVALLE et jamais sur le nom de la
colonne.

**La règle intraday est celle d'`INTRADAY_BUCKET_RULE`**, et le renversement
par rapport au quotidien est mesuré : appliquée à un seau d'UN JOUR, une règle
de fin de seau déclare la barre complète à chaque instant de la séance ; sur un
seau d'UNE HEURE elle fonctionne, parce que la fin du seau tombe DANS la
journée et que la série porte l'instant. La conclusion de #166 ne se
transportait pas d'une granularité.

**On n'agrège RIEN en intraday, on nomme.** `4h` est l'agrégation EXACTE de son
propre `1h` chez la source — 0 écart OHLC sur 40 champs comparés, 0 écart de
volume sur 10 seaux — et son ancrage est l'OUVERTURE de séance, celui qu'aurait
pris l'agrégation. `bucket_start`, `bucket_end` et `aggregate_records`
continuent donc de lever sur `1h` et `4h` : elles rendent des `date`, qui ne
peuvent pas exprimer un seau intra-journée.

**`1h` et `4h` restent HORS de `REBUILT_INTERVALS`, et c'est une DÉCISION
mesurée, pas une omission.** Sur RIO.L, cotée en GBp, la série horaire porte
**6 538 barres dont 6 avec un dividende non nul**, et `auto_adjust=True` contre
`False` rend **0 clôture différente**, écart maximal **0,000000 %** : la source
n'ajuste rien à cet intervalle, donc il n'y a aucun défaut ×100 à corriger.

Le TÉMOIN qui rend la mesure concluante est le `1day` SERVI, qui est lui bel et
bien ajusté : c'est l'écart mesuré juste en dessous. Un second témoin — le
nombre de clôtures que `auto_adjust` déplace sur la même fenêtre de RIO.L en
QUOTIDIEN — a été cité au cadrage de ce lot ; **il n'est dans aucun document de
mesure du dépôt, donc son chiffre n'est pas servi ici.**

La réserve que cela ouvre est la plus importante du lot : **l'horaire est un
PRIX, le `1day` servi est un rendement total reconstruit.** Écart MÉDIAN mesuré
entre la barre horaire et la séance du même jour : 0,73 % (MPWR), 1,13 %
(6525.T), **4,22 % (BHP.AX)**, jusqu'à 8,93 % au pire. Ce ne sont pas deux
granularités d'une même grandeur, et les textes servis le disent.

Deux effets de bord sortent de la source INCHANGÉS, et sont NOMMÉS dans les
textes servis plutôt que transformés :

- **le volume nul de la première barre de séance, hors places américaines** :
  AIXA.DE 680 séances sur 730 (**93,2 %**), BHP.AX 91,2 %, 6525.T 82,0 %,
  RIO.L 62,5 %, **0 %** sur MPWR et AAPL. La même barre change de volume selon
  la profondeur demandée (`BHP.AX 2026-09-16T15:00+10:00` vaut 0 en tête de
  fenêtre `1mo` et 477 782 au milieu de `730d`). On ne réécrit PAS en `null` :
  rien ne distingue ce zéro d'un vrai zéro, et le réécrire serait sa propre
  décision avec sa propre mesure ;
- **la dernière barre d'une séance est TRONQUÉE** et la ligne ne le dit pas :
  New York ouvre à 09:30 et sa dernière barre horaire est datée 15:30, donc
  elle ne couvre que 30 minutes. En `4h`, une séance de 6 h 30 rend une barre
  pleine de 4 h et une tronquée de 2 h 30.
"""

from __future__ import annotations

import calendar
import math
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

#: Seaux INTRADAY servis, et la DURÉE de chacun en minutes. Les clés sont le
#: vocabulaire yfinance ; la route sert `1hour` / `4hour`.
#:
#: **`240m` n'y est PAS, et ce n'est pas un oubli** : mesuré, la source rend
#: 0 ligne sur `240m` SANS LEVER, quand `4h` rend ses 10 barres sur 5 jours.
#: Seule cette orthographe-là marche, et aucun chemin ne doit atteindre l'autre.
#:
#: La durée est ce que la RÈGLE lit — jamais une heure de clôture. Elle est
#: mesurée : le pas intra-séance vaut 60 minutes sur **27 582 intervalles
#: intra-journée** (6 titres, 5 places), **sans aucune exception**, et le `4h`
#: avance de 240 minutes exactement (5 écarts sur 5 séances, MPWR).
INTRADAY_BUCKET_MINUTES: dict[str, int] = {"1h": 60, "4h": 240}

#: Période, en minutes, à laquelle tourne la clé de cache de la série intraday
#: (`YFinanceService.history_namespace`, empreinte `_bucket_<AAAA-MM-JJTHH>`).
#:
#: **Elle vit ICI et non dans le service, parce que c'est le VERDICT qui en
#: dépend.** Une entrée rangée sous l'empreinte `…THH` a forcément été cherchée
#: dans `[HH:00, HH+1:00)` : elle est donc au moins aussi fraîche que `HH:00`,
#: et JAMAIS plus. Ce plancher est la seule chose que ce module sache de la
#: fraîcheur de la donnée qu'on lui passe, et `_rotation_floor` le calcule.
#:
#: Le format de l'empreinte, côté service, DOIT rester à cette granularité.
#: `tests/test_ohlcv_intraday_hourly.py` le vérifie sur la clé réellement
#: construite, pas sur cette constante : une constante qui décrirait autre chose
#: que le code serait pire que pas de constante.
INTRADAY_KEY_ROTATION_MINUTES = 60

#: Règle de la bougie INTRADAY en cours. Comme `DAILY_SESSION_RULE`, elle ne lit
#: AUCUNE heure de clôture : le début du seau ET le décalage de la place sont
#: lus sur la ligne servie (`_row_instant`, `_row_offset`), recopiés de la
#: source et jamais déduits d'un suffixe de symbole.
#:
#: **L'argument qui la justifie est STRUCTUREL, et sa prémisse est mesurée.** Le
#: pas intra-séance ne dépasse JAMAIS la durée du seau — 27 582 intervalles
#: intra-journée au pas de 60 minutes, 0 dépassement. Donc la dernière barre
#: d'une séance commence forcément moins d'une durée de seau avant la cloche :
#: sinon la grille aurait émis une barre de plus DANS la séance. Le faux négatif
#: est par conséquent **structurellement impossible**, et l'excès est **borné
#: par la durée du seau** — 60 min en `1h`, 240 min en `4h`, contre 8 à 9 h par
#: séance pour la règle de séance du quotidien.
#:
#: Une séance ÉCOURTÉE raccourcit sa dernière barre : elle produit donc un
#: EXCÈS, jamais un silence. C'est l'inverse du risque qu'on pouvait craindre.
#:
#: Mesuré sur 435 instants injectés, 1 785 couples (barre, instant) et trois
#: places : **0 faux négatif et 0 excès**, et 0/0 encore au pas d'une minute.
INTRADAY_BUCKET_RULE = (
    "la derniere barre est nommee EN COURS tant que la fin de son seau n'est "
    "pas PROUVABLEMENT passee : le debut de la barre PLUS la duree du seau "
    "(60 min en `1h`, 240 min en `4h`) compare non pas a l'instant de LECTURE "
    "mais au PLANCHER DE FRAICHEUR de la donnee, c'est-a-dire l'instant present "
    "tronque a la periode de rotation de la cle de cache de la serie (60 min). "
    "Le debut et le DECALAGE de la place sont lus sur la ligne servie, donc "
    "aucune heure de cloture n'est supposee. Ce bloc ne peut pas prouver qu'une "
    "barre est finale plus finement que la GRILLE par laquelle sa donnee lui "
    "parvient : sur une place dont le seau se ferme entre deux rotations (New "
    "York ouvre a 09:30, donc ses seaux finissent a la demie), la barre reste "
    "nommee en cours jusqu'a 30 min de plus — un EXCES prudent, jamais une "
    "barre declaree finale qui porterait un chiffre capture avant sa "
    "fermeture. L'exces est donc borne par la duree du seau PLUS la periode de "
    "rotation : au pire 90 min en `1h` et 270 min en `4h` sur New York, "
    "60 min et 240 min sur une place qui ouvre a l'heure pleine. Le faux "
    "negatif est STRUCTURELLEMENT IMPOSSIBLE : le pas intra-seance ne depasse "
    "jamais la duree du seau (27 582 intervalles intra-journee mesures, pas de "
    "60 min, zero depassement), donc la derniere barre d'une seance commence "
    "moins d'une duree de seau avant la cloche — une seance ECOURTEE la "
    "raccourcit, ce qui produit un EXCES et jamais un silence"
)

#: Vocabulaire de la route → vocabulaire yfinance. `timeframe` est l'axe
#: d'intervalle que `/ohlcv` sert DÉJÀ (`1day`, `1hour`, `4hour`) ; `1week` et
#: `1month` s'y ajoutent plutôt que d'ouvrir un second axe qui nommerait la
#: même chose deux fois.
#:
#: **Attention en touchant les deux entrées intraday** : `FMPService.
#: get_historical_chart` attend le vocabulaire de la ROUTE (`1hour`/`4hour`) et
#: refuse tout le reste. Lui passer la valeur de ce dictionnaire casserait la
#: jambe FMP en silence.
TIMEFRAME_TO_INTERVAL: dict[str, str] = {
    "1day": "1d",
    "1hour": "1h",
    "4hour": "4h",
    "1week": "1wk",
    "1month": "1mo",
}

#: Intervalles pour lesquels le correctif « sous-unité » est appliqué. `1d` par
#: le chemin historique (`rebuild_adjusted_records` seul), `1wk` et `1mo` par
#: l'agrégation de ce même quotidien corrigé.
#:
#: **`1h` et `4h` en sont ABSENTS par DÉCISION, pas par omission** (cf. §3 de la
#: docstring de module) : la source n'ajuste RIEN à l'intervalle horaire —
#: 6 538 barres de RIO.L dont 6 portent un dividende, `auto_adjust=True` contre
#: `False` rend 0 clôture différente, écart maximal 0,000000 %. Il n'y a donc
#: aucun défaut GBp ×100 à corriger ici, et reconstruire reviendrait à fabriquer
#: une série que la source ne sert pas.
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


_WEEKDAYS = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")


def _candle_span(day: date, interval: str) -> tuple[date, date]:
    """Premier et dernier jour que couvre la bougie DATÉE `day` par la source.

    D128 (`docs/phase0/semaines-ancrage.md`) : en `max`, Yahoo peut ouvrir ses
    semaines un autre jour que le lundi. Hors lundi, les séances de [date, date + 6]
    redonnent la bougie 205 fois sur 205, celles de la semaine ISO jamais.
    """
    if interval == "1wk":
        return day, day + timedelta(days=6)
    return bucket_start(day, interval), bucket_end(day, interval)


#: Clés sous lesquelles la source porte son horodatage, dans l'ordre de lecture.
#:
#: `Date` en quotidien, hebdomadaire et mensuel ; **`Datetime` aux neuf
#: intervalles intraday mesurés**, dont `1h` et `4h`. Les variantes minuscules
#: sont celles des chemins FMP et TwelveData. C'était la cause MÉCANIQUE du faux
#: vert refermé par ce lot : ne lire que `Date` rendait tout ce module aveugle à
#: une vraie ligne horaire, sans lever.
_STAMP_KEYS = ("Date", "date", "Datetime", "datetime")


def _row_stamp(row: Mapping[str, Any]) -> Any:
    """La valeur d'horodatage d'une ligne, quelle que soit la clé qui la porte."""
    for key in _STAMP_KEYS:
        if key in row and row[key] is not None:
            return row[key]
    return None


def _row_day(row: Mapping[str, Any]) -> date | None:
    raw = _row_stamp(row)
    if raw is None:
        return None
    try:
        return date.fromisoformat(str(raw)[:10])
    except ValueError:
        return None


def _offset_suffix(row: Mapping[str, Any]) -> str:
    """Le décalage horaire de l'horodatage d'une ligne, tel que la source le sert.

    Il est RECOPIÉ et non recalculé : le dépôt ne porte pas de table de fuseaux,
    et reconstruire `+01:00` à partir du nom de place serait une donnée
    déduite. Le décalage retenu est celui de la PREMIÈRE ligne du seau — pour
    un seau qui chevauche un changement d'heure, la partie DATE reste juste et
    c'est elle que tout le dépôt lit.
    """
    raw = str(_row_stamp(row) or "")
    return raw[19:] if len(raw) > 19 else ""


def _row_instant(row: Mapping[str, Any]) -> datetime | None:
    """L'INSTANT d'une ligne, décalage compris. `None` s'il est illisible.

    C'est ce que la règle intraday lit, et c'est ce qui la distingue de la règle
    quotidienne : une barre horaire n'a pas de DATE pour seau, elle a un début
    et une durée. `fromisoformat` accepte aussi bien `2026-10-16T09:30:00-04:00`
    (yfinance) que `2026-08-20 15:30:00` (FMP, date NUE) — la seconde rend un
    instant naïf, et c'est `_row_offset` qui dit alors que le décalage manque.
    """
    raw = _row_stamp(row)
    if raw is None:
        return None
    try:
        return datetime.fromisoformat(str(raw))
    except ValueError:
        return None


def _row_offset(row: Mapping[str, Any]) -> timedelta | None:
    """Décalage UTC de la place, lu sur l'horodatage de la ligne. `None` si absent.

    Même doctrine que `_offset_suffix` : le décalage est RECOPIÉ de la source,
    jamais déduit d'un suffixe de symbole ni d'un nom de place. Les chemins FMP
    et TwelveData de `/ohlcv` peuvent servir une date nue — on rend alors `None`
    plutôt que de retomber sur UTC, qui serait un fuseau inventé.
    """
    moment = _row_instant(row)
    return None if moment is None else moment.utcoffset()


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


def _rotation_floor(moment: datetime) -> datetime:
    """`moment` tronqué à la période de rotation de la clé de cache.

    **C'est le PLANCHER DE FRAÎCHEUR de la donnée servie**, et c'est tout ce que
    ce module sache d'elle. Une série rangée sous l'empreinte `…THH` a été
    cherchée dans `[HH:00, HH+1:00)` : elle vaut donc au mieux ce que la source
    disait à `HH:00`.

    Le flottement est fait sur l'UTC, parce que c'est en UTC que la clé est
    construite (`history_namespace`) : flotter sur le fuseau de la place
    donnerait un plancher que le cache ne réalise pas.
    """
    minutes = INTRADAY_KEY_ROTATION_MINUTES
    depuis_minuit = (moment.hour * 60 + moment.minute) // minutes * minutes
    return moment.replace(
        hour=depuis_minuit // 60,
        minute=depuis_minuit % 60,
        second=0,
        microsecond=0,
    )


def _intraday_partial_candle(
    bars: Sequence[Mapping[str, Any]],
    block: dict[str, Any],
    clock_utc: datetime,
    interval: str,
) -> dict[str, Any]:
    """Nomme la bougie INTRADAY en cours. Règle : `INTRADAY_BUCKET_RULE`.

    ## Le verdict se prend sur le PLANCHER, pas sur l'instant de LECTURE

    **C'était un FAUX VERT, pas un retard, et c'est la direction interdite.**
    La première écriture de ce lot comparait la fin du seau à `clock_utc`. Or la
    clé de cache de la série tourne à l'heure PLEINE en UTC, tandis que New York
    ouvre à 13:30 UTC : ses seaux se ferment à la DEMIE. Une entrée écrite à
    14:15 contient donc la barre 13:30 **en cours**, rangée sous `…T14` ; lue à
    14:35, elle était déclarée **FINALE** — 14:35 > 14:30 — alors que le chiffre
    servi était celui capturé à 14:15. Pendant 30 minutes le payload servait
    **une barre dite finale portant une valeur non finale**, soit la classe que
    #163 a fermée : un chiffre faux sous une étiquette fausse.

    La cause n'est ni le TTL ni la granularité de la clé : c'est que le verdict
    raisonnait sur l'instant de LECTURE quand la fraîcheur de la donnée est
    celle du FETCH. **Une grille plus fine ne fermerait pas le défaut** — elle
    resterait une grille, et elle ne peut pas coïncider avec une heure
    d'ouverture qu'on ne connaît pas sans appeler le réseau AVANT le cache (une
    place ouvrant à :15 la raterait encore).

    Remède à coût réseau NUL : une barre n'est déclarée finale que si sa fin de
    seau est antérieure ou égale au plancher de fraîcheur
    (`_rotation_floor`). Sur New York, fin de seau 14:30 et plancher 14:00 : non
    prouvablement finale, donc **nommée en cours jusqu'à 15:00**. Les 30 minutes
    de faux vert deviennent 30 minutes d'EXCÈS prudent, et c'est le sens que ce
    dépôt a déjà assumé à l'échelle de la journée en #166.

    ## Le bord GAUCHE

    Il n'existe pas à cet intervalle, et la raison n'est pas celle du quotidien :
    la grille intraday est ancrée sur l'OUVERTURE de la séance (mesuré — la
    première barre porte l'heure d'ouverture sur 730/730 séances à New York et
    729/729 à Sydney) tandis que la fenêtre demandée est une DATE. Une fenêtre
    ne peut donc pas couper un seau en deux ; elle garde la barre ou ne la garde
    pas. `window_start` n'est pas lu ici.

    Ce que le bord gauche a tout de même à dire — le `Volume: 0` de la première
    barre de la fenêtre — est NOMMÉ dans les textes servis et nulle part
    ailleurs : inventer un champ pour le porter serait décider à la place de
    l'appelant, et réécrire ce zéro en `null` serait une seconde décision avec
    sa propre mesure.
    """

    block["first_unavailable_reason"] = "intraday_sans_seau_a_tronquer"

    moment = _row_instant(bars[-1])
    if moment is None:
        block["last_unavailable_reason"] = "horodatage_de_ligne_illisible"
        return block
    if moment.utcoffset() is None:
        block["last_unavailable_reason"] = "decalage_de_place_absent_de_la_ligne"
        return block

    fin = moment + timedelta(minutes=INTRADAY_BUCKET_MINUTES[interval])
    # Le PLANCHER, jamais l'instant de lecture : cf. la docstring. Une barre
    # n'est déclarée finale que si la donnée servie ne PEUT PAS venir d'un fetch
    # antérieur à la fermeture de son seau.
    if _rotation_floor(clock_utc) < fin:
        block["last"] = {
            "date": str(_row_stamp(bars[-1])),
            "bucket_start": moment.isoformat(),
            "bucket_end": fin.isoformat(),
            "reason": "seau_intraday_en_cours",
        }
    return block


def _finite(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    # Un prix absent arrive ici en `NaN` : le `null` ne se fait qu'au JSON (D127).
    return number if math.isfinite(number) else None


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
    return [_aggregate_bucket(buckets[start], start) for start in sorted(buckets)]


def _aggregate_bucket(group: Sequence[Mapping[str, Any]], start: date) -> dict[str, Any]:
    """Une bougie, datée de `start`, à partir des séances `group` dans l'ordre."""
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
    return record


def _series_anchor(rows: Sequence[Mapping[str, Any]]) -> date | None:
    """La date de la première bougie lisible : le jour où la série ouvre ses semaines."""
    return next((d for d in map(_row_day, rows) if d is not None), None)


def _anchored_start(day: date, interval: str, anchor: date | None) -> date:
    """Premier jour du seau de `day`, les semaines ouvrant le jour de `anchor`.

    D128-0 (`docs/phase0/semaines-ancrage.md`) : en `max`, Yahoo peut ancrer ses
    semaines ailleurs que le lundi (`^GSPC` le dimanche, `^DJI` le mercredi), et
    une bougie couvre alors sa date et les six jours suivants, 205 fois sur 205.
    Une série du lundi retombe sur la semaine ISO.
    """
    if interval == "1wk" and anchor is not None:
        return day - timedelta(days=(day - anchor).days % 7)
    return bucket_start(day, interval)


def _sessions_by_bucket(
    daily: Sequence[Mapping[str, Any]], interval: str, anchor: date | None = None
) -> dict[date, list[Mapping[str, Any]]]:
    """Les séances par premier jour de seau, à lire par la DATE de la bougie.

    Sans `anchor`, la semaine ISO ; avec, la semaine qui ouvre le jour de `anchor`
    (D129). Une bougie datée hors de cet ancrage n'a pas de séances ici, plutôt que
    celles de la semaine d'à côté.
    """
    buckets: dict[date, list[Mapping[str, Any]]] = {}
    for row in daily:
        day = _row_day(row)
        if day is not None:
            buckets.setdefault(_anchored_start(day, interval, anchor), []).append(row)
    return buckets


def _candle_factor(sessions: Sequence[Mapping[str, Any]], adjusted: bool) -> float | None:
    """Ce qui porte les prix COTÉS des séances à ceux de leur bougie.

    D124-0 (`docs/phase0/bougies-feries-dividende.md`) : la bougie ajustée de Yahoo
    porte le facteur de sa DERNIÈRE séance, 1 452 seaux à dividende sur 1 452.
    `None` si cette séance n'a pas de clôture ajustée.
    """
    if not adjusted:
        return 1.0
    close, adj = (_finite(sessions[-1].get(k)) for k in ("Close", "Adj Close"))
    return adj / close if close and adj else None


_PRICES = ("Open", "High", "Low", "Close")


def missing_price_fields(row: Mapping[str, Any]) -> list[str]:
    """Les prix absents, ou servis à 0 par la source : jamais une cotation.

    Rien d'autre n'est jugé. Un prix négatif se sert (pétrole, avril 2020), et
    une clôture au-dessus du plus haut aussi : `ISDW.L`, semaine du 2025-01-13,
    la porte à l'identique dans sa séance du 17.
    """
    return [k for k in _PRICES if not _finite(row.get(k))]


def add_missing_last_candle(
    rows: Sequence[Mapping[str, Any]], daily: Sequence[Mapping[str, Any]], interval: str
) -> list[dict[str, Any]]:
    """Rend à la série sa bougie EN COURS, sans prix, quand yfinance l'a retirée.

    D127 (`docs/phase0/bougies-sans-prix.md`) : la première ligne de la bougie en
    cours arrive sans clôture ; à volume nul (`^N225`, `^HSI`, `^AXJO`), yfinance la
    prend pour une ligne vide. `correct_missing_prices` lui donne ensuite ses prix.

    D129 : sur une série ancrée hors du lundi, la bougie rendue porte la date de
    son ancrage.
    """
    out = [dict(row) for row in rows]
    last = _row_day(rows[-1]) if rows else None
    anchor = _series_anchor(rows)
    buckets = _sessions_by_bucket(daily, interval, anchor)
    if (
        last is None
        or last != _anchored_start(last, interval, anchor)
        or not buckets
        or max(buckets) <= last
    ):
        return out
    candle = _aggregate_bucket(buckets[max(buckets)], max(buckets))
    return [*out, {k: None if k in _PRICES else candle.get(k) for k in rows[-1]}]


def correct_missing_prices(
    rows: Sequence[Mapping[str, Any]],
    daily: Sequence[Mapping[str, Any]],
    interval: str,
    *,
    adjusted: bool = False,
) -> list[dict[str, Any]]:
    """Bougies `1wk` / `1mo` dont un prix absent ou à 0 est repris des séances, ou `null`.

    D121 (`docs/phase0/bougies-aberrantes.md`) : marché fermé, Yahoo peut ajouter
    une ligne « en direct » à 0, et yfinance en prend le minimum ; `^KS11`
    sortait avec un plus bas de 0.

    D127 (`docs/phase0/bougies-sans-prix.md`) : le lundi, Yahoo envoie deux lignes au
    même horodatage, la première sans clôture, et yfinance garde celle-là ; ajustée,
    elle perd ses quatre prix. Les séances redonnent chacun des quatre sur plus de
    99 % des bougies closes, dividende dans le seau compris. Une division dans le
    seau, ou une séance sans prix, rend `null`. Le champ touché est nommé dans
    `corrected_fields`, sur la seule bougie concernée.

    D129 : une semaine ancrée hors du lundi lit les séances de [date, date + 6]
    (D128-0, 205 bougies closes sur 205), plus aucune.

    `daily` est en prix COTÉS ; `adjusted` dit si les bougies sont ajustées.
    """
    buckets = _sessions_by_bucket(daily, interval, _series_anchor(rows))
    out: list[dict[str, Any]] = []
    for row in rows:
        record = dict(row)
        out.append(record)
        missing = missing_price_fields(row)
        if not missing:
            continue
        day = _row_day(row)
        sessions = buckets.get(day, [])
        factor = _candle_factor(sessions, adjusted) if sessions else None
        usable = factor is not None and not any(
            missing_price_fields(s) or _finite(s.get(_SPLITS)) for s in sessions
        )
        candle = _aggregate_bucket(sessions, day) if usable else {}
        for key in missing:
            record[key] = candle[key] * factor if usable else None
        record["corrected_fields"] = dict.fromkeys(
            missing, "daily_sessions" if usable else "unavailable"
        )
    return out


#: Seuils de D123-0, fixés avant lecture : deux prix « égaux » malgré l'arrondi de
#: l'ajustement, deux prix qui s'écartent, deux volumes égaux.
_SAME_PRICE, _PRICE_GAP, _SAME_VOLUME = 1e-5, 1e-4, 1e-3


def _apart(a: Any, b: Any, tolerance: float) -> bool:
    """Vrai si `a` s'écarte de `b`. Un prix absent ou nul ne s'égale à rien."""
    x, y = _finite(a), _finite(b)
    return not x or not y or abs(x / y - 1) > tolerance


def sessions_window_start(rows: Sequence[Mapping[str, Any]]) -> str | None:
    """Depuis quand lire le quotidien : un mois avant la première bougie.

    Sans la clôture d'avant, la première bougie ne se juge pas : `6525.T`, janvier
    2026, première bougie mensuelle d'une fenêtre d'un an, gardait un plus bas faux.
    """
    day = _row_day(rows[0]) if rows else None
    return (day - timedelta(days=31)).isoformat() if day else None


def correct_holiday_opens(
    rows: Sequence[Mapping[str, Any]],
    daily: Sequence[Mapping[str, Any]],
    interval: str,
    *,
    adjusted: bool = False,
) -> list[dict[str, Any]]:
    """Bougies `1wk` / `1mo` ouvertes à la veille parce que le seau commence férié.

    D123 (`docs/phase0/bougies-feries.md`) : hors des États-Unis, la bougie
    de Yahoo compte le férié comme une ligne plate au cours de la veille. `6525.T`,
    semaine du 2026-05-04, sortait avec un plus bas de 6 477 quand ses séances ne passent pas sous 6 727.

    Le cas : premier jour ouvré sans séance, `Open` égal à la dernière clôture
    d'avant, et différent de l'ouverture de la première séance. Sont fictifs
    `Open`, et l'extrême qui sort des séances EN VALANT cette ouverture. Ils sont
    repris des séances si leur volume fait celui de la bougie ; sinon une séance
    manque au quotidien et ils sortent `null`.

    `daily` est en prix COTÉS, et `adjusted` dit si les bougies sont ajustées : dans
    un seau à dividende, la veille ajustée n'a pas le facteur de la bougie (D124).
    Seau à division : aucun cas mesuré, servi tel quel.
    """
    buckets = _sessions_by_bucket(daily, interval)
    starts = sorted(buckets)
    previous = {start: buckets[before][-1] for before, start in zip(starts, starts[1:])}

    out: list[dict[str, Any]] = []
    for row in rows:
        record = dict(row)
        out.append(record)
        start = _row_day(row)
        if start not in previous:
            continue
        sessions = buckets[start]
        factor = _candle_factor(sessions, adjusted)
        # Un mois peut commencer un samedi ou un dimanche : ce n'est pas un férié.
        first_weekday = start + timedelta(days=(0, 0, 0, 0, 0, 2, 1)[start.weekday()])
        if (
            factor is None
            or _row_day(sessions[0]) <= first_weekday
            or _apart(
                row.get("Open"), (_finite(previous[start].get("Close")) or 0.0) * factor, _SAME_PRICE
            )
            or any(_finite(r.get(_SPLITS)) for r in (row, *sessions))
            or not all(_finite(s.get(k)) for s in sessions for k in ("Open", "High", "Low"))
        ):
            continue
        real = {
            "Open": float(sessions[0]["Open"]) * factor,
            "High": max(float(s["High"]) for s in sessions) * factor,
            "Low": min(float(s["Low"]) for s in sessions) * factor,
        }
        fictitious = [
            key for key, value in real.items()
            if not _apart(row.get(key), row["Open"], _SAME_PRICE)
            and _apart(row[key], value, _PRICE_GAP)
        ]
        if "Open" not in fictitious:
            continue
        volume = _finite(row.get("Volume")) or 0.0
        traded = sum(_finite(s.get("Volume")) or 0.0 for s in sessions)
        complete = abs(volume - traded) <= _SAME_VOLUME * traded
        for key in fictitious:
            record[key] = real[key] if complete else None
        record["corrected_fields"] = {
            **(row.get("corrected_fields") or {}),
            **dict.fromkeys(fictitious, "daily_sessions" if complete else "unavailable"),
        }
    return out


#: Ce qu'est `Close` sur une paire de change, par intervalle : (base, raison).
#: D105-0 (`docs/phase0/devises-cloture.md`) : la « clôture » quotidienne est
#: proche de l'ouverture du jour, 10 paires sur 10. D106-0
#: (`docs/phase0/devises-bougies.md`) : la mensuelle est loin de la dernière
#: heure du mois sur 10 sur 10 ; l'hebdomadaire sur 7 seulement, donc rien
#: n'en est affirmé.
_FX_CLOSES: dict[str, tuple[str | None, str | None]] = {
    "1d": ("fx_daily_bar_near_open", None),
    "1wk": (None, "fx_weekly_close_not_established"),
    "1mo": ("fx_month_bar_not_period_close", None),
}


def fx_closes_block(symbol: str, interval: str, source: str | None) -> dict[str, Any]:
    """Champs à étaler sur la réponse d'une paire de change ; `{}` sinon.

    Le suffixe `=X` vaut `instrumentType: CURRENCY` sur 10 paires et six
    témoins (D106-0) : aucune requête de plus. Les mesures portent sur yfinance
    seul. Les barres intrajournalières ne sont pas visées.
    """
    if not symbol.upper().endswith("=X") or interval not in _FX_CLOSES:
        return {}
    basis, reason = (
        _FX_CLOSES[interval]
        if source == "yfinance"
        else (None, "fx_close_unmeasured_for_source")
    )
    return {"closes_basis": basis, "closes_basis_unavailable_reason": reason}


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

    **TROIS RÈGLES, une seule forme de bloc.** `1wk` et `1mo` sont tranchés par
    la règle CALENDAIRE (un seau court tant que sa date de fin n'est pas
    passée) ; `1d` par la règle de SÉANCE (`DAILY_SESSION_RULE`) ; `1h` et `4h`
    par la règle de SEAU (`INTRADAY_BUCKET_RULE`). Ce n'est pas un raffinement :
    appliquée à un seau d'UN JOUR, la règle calendaire déclare la barre
    **complète à chaque instant de la séance** — mesuré, 0 instant sur 48 où
    elle la nommerait. C'est pourquoi `1d` LEVAIT ici au lieu de répondre, et
    pourquoi le remède n'est pas d'ajouter `1d` à `BUCKET_RULES` : ce serait
    servir un faux négatif pendant 6 h 30 par séance, soit pire que le silence.
    Sur un seau d'UNE HEURE, en revanche, la même famille de règle fonctionne —
    la fin du seau tombe DANS la journée et la série porte l'instant. La
    conclusion de #166 ne se transportait pas, et c'est la mesure qui l'a dit.

    **TOUT AUTRE INTERVALLE LÈVE, et le refus ne dépend plus de la COLONNE.**
    Jusqu'au 2026-10-17 il en dépendait : une ligne à clé `Date` faisait lever
    `bucket_end`, tandis qu'une vraie ligne intraday (clé `Datetime`) rendait
    silencieusement un bloc annonçant la règle calendaire avec deux nuls sans
    raison. Un refus qui dépend du nom d'une colonne est un accident ; celui-ci
    porte sur l'intervalle, la seule chose dont dépend la règle. Le contrôle
    précède la lecture des lignes : sur une série VIDE aussi, un intervalle
    inconnu lève au lieu de rendre `serie_vide`.
    """
    quotidien = interval == "1d"
    intraday = interval in INTRADAY_BUCKET_MINUTES
    if not (quotidien or intraday or interval in BUCKET_RULES):
        raise ValueError(f"intervalle sans seau : {interval}")

    clock_utc = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    clock = clock_utc.date()
    minutes = INTRADAY_BUCKET_MINUTES.get(interval)
    if quotidien:
        bucket: str | None = DAILY_BUCKET
        rule = DAILY_SESSION_RULE
    elif intraday:
        bucket = (
            f"seau de {minutes} minutes, ancre sur l'ouverture de la seance "
            "(ancrage de la SOURCE, mesure)"
        )
        rule = INTRADAY_BUCKET_RULE
    else:
        bucket = BUCKET_RULES[interval]
        rule = (
            "un seau est declare incomplet tant que sa date de fin n'est pas "
            "passee, ce dernier jour compris ; la regle est calendaire et non "
            "boursiere, donc un samedi ou un dimanche la bougie de la semaine "
            "est signalee incomplete par exces"
        )
    block: dict[str, Any] = {
        "interval": interval,
        "bucket": bucket,
        "rule": rule,
        # L'intraday date son verdict à l'INSTANT : une date seule ne dirait pas
        # quel seau était en cours, et `unit` dit laquelle des deux on lit.
        "as_of": clock_utc.isoformat() if intraday else clock.isoformat(),
        "unit": (
            "instant ISO 8601, decalage recopie de la ligne"
            if intraday
            else "date ISO 8601"
        ),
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
    if intraday:
        return _intraday_partial_candle(bars, block, clock_utc, interval)

    last_day = _row_day(bars[-1])
    if last_day is not None:
        start, end = _candle_span(last_day, interval)
        if interval == "1wk" and last_day.weekday():
            block["bucket"] = (
                f"semaine de sept jours, ouverte le {_WEEKDAYS[last_day.weekday()]} "
                "(ancrage de la SOURCE, lu sur la derniere bougie)"
            )
        # `>=` (D122) : `end` est le DERNIER jour du seau, pas le lendemain.
        # Par `>`, le 31/12 à New York la bougie de décembre était dite close
        # de l'ouverture à la clôture.
        if end >= clock:
            block["last"] = {
                "date": str(bars[-1].get("Date")),
                "bucket_start": start.isoformat(),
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
        start, _ = _candle_span(first_day, interval)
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
