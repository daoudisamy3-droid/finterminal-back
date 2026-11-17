"""`/ohlcv?timeframe=1hour|4hour` ne servait RIEN, et le module mentait en silence.

Vérifié en production le 2026-10-17 : `/ticker/MPWR/ohlcv?timeframe=1hour` et
`/ticker/AAPL/ohlcv?timeframe=4hour` rendent tous deux
`{"symbol":…,"family":"ohlcv","source":"none","data":[]}`. La branche intraday
appelle `fmp.get_historical_chart` en direct et FMP ne couvre plus cette
famille.

Mesures : `docs/phase0/ohlcv-intraday-hourly.md`.
Sonde : `scripts/measure_ohlcv_hourly.py`.

## LE FAUX VERT QUE CE LOT REFERME D'ABORD

`partial_candles(bars, "1h", …)` faisait TROIS choses selon la clé qui portait
l'horodatage, et c'est un accident, pas une règle :

- sur une ligne à clé `Date` → **LÈVE** `ValueError: intervalle sans seau : 1h` ;
- sur une **vraie** ligne intraday (clé `Datetime`, celle que la source sert aux
  9 intervalles intraday mesurés) → **NE LÈVE PAS**. Elle rend un bloc portant
  `bucket: null`, le TEXTE de la règle CALENDAIRE (« …donc un samedi la bougie de
  la semaine est signalee incomplete par exces », une phrase sur l'HEBDO servie
  sous un intervalle horaire) et, sur une profondeur relative, `first: null` ET
  `last: null` **avec leurs deux raisons à `null`** — deux nuls sans raison, ce
  que la règle du dépôt interdit.

Cause mécanique : `_row_day` / `_row_offset` / `_offset_suffix` ne cherchaient
que `Date`/`date`, donc `last_day is None` et la branche de nommage était sautée
en silence. Le refus dépendait du NOM DE LA COLONNE.

## LA RÈGLE INTRADAY, ET LE RENVERSEMENT DU 14/10

`en cours ⟺ maintenant < début_du_seau + durée_du_seau`, le début ET le décalage
de la place étant lus sur la ligne servie, **sans aucune table d'heures de
clôture**.

Le 2026-10-14, la règle calendaire appliquée à un seau d'UN JOUR déclarait la
barre complète à chaque instant de la séance (0 instant nommé sur 48), d'où son
refus — et le remède retenu alors fut une règle de SÉANCE. Sur un seau d'UNE
HEURE la même famille de règle fonctionne, **parce que la fin du seau tombe DANS
la journée et que la série porte l'instant**. La conclusion de #166 ne se
transportait pas d'une granularité, et c'est la mesure qui l'a dit.

L'argument est STRUCTUREL et sa prémisse est mesurée : le pas intra-séance ne
dépasse JAMAIS la durée du seau (27 582 intervalles intra-journée, 6 titres,
5 places, pas de 60 min sans AUCUNE exception — `docs/phase0/…` M1.e). Donc la
dernière barre d'une séance commence forcément moins d'une durée de seau avant la
cloche, sinon la grille aurait émis une barre de plus DANS la séance.
**Le faux négatif est structurellement impossible, et l'excès est borné par la
durée du seau** — 60 min en `1h`, 240 min en `4h`, contre 8-9 h/jour pour la
règle de séance du quotidien. Une séance ÉCOURTÉE raccourcit sa dernière barre,
donc elle produit un EXCÈS et jamais un silence : c'est l'inverse du risque qu'on
pouvait craindre.

## LA LEÇON DE MÉTHODE, ET LES DEUX MOITIÉS S'EMPILENT

Mutations sur le seau d'UNE HEURE — 435 instants, 1 785 couples, 3 places
(M4.d) :

    règle retenue                        0 faux négatif /    0 excès
    `<=` au lieu de `<`                  0              /   21
    date UTC au lieu de l'instant        0              / 1 424
    décalage de la ligne IGNORÉ         84              / 1 021
    `now.hour` naïf                     96              / 1 021

Les mêmes sur le seau de QUATRE HEURES — 363 instants, 438 couples, 3 places,
mesurées par ce fichier (le document de mesure ne porte pas de panel `4h`) :

    règle retenue                        0 faux négatif /    0 excès
    `<=` au lieu de `<`                  0              /    6
    date UTC au lieu de l'instant       36 (SYDNEY SEULE) / 101
    décalage de la ligne IGNORÉ         96              /  100
    `now.hour` naïf                    108              /  100

**Première moitié de la leçon : un COMPTEUR trop étroit rend un test aveugle.**
À 1 h, 2 mutations sur 4 rendent ZÉRO faux négatif ; un test qui n'épinglerait
que ce compteur — comme celui du 2026-10-14 — laisserait passer la moitié des
mutations.

**Seconde moitié, et elle ne se remplace pas par la première : le PANEL
compte toujours.** À 1 h, la mutation « date UTC » est vue par les trois places
en excès, donc on pouvait croire la dépendance au panel disparue. À 4 h elle
devient rouge en **faux négatifs, et sur SYDNEY UNIQUEMENT** (36, contre 0 à
New York et 0 à Tokyo) : la séance de l'ASX traverse minuit UTC, et un seau de
4 h y fait déborder la date. Retirer Sydney reperdrait exactement ce que le
2026-10-14 avait appris à ne pas perdre.

**Les tests de mutation de ce fichier tournent donc sur LES DEUX durées de seau,
gardent les TROIS places, et rapportent LES DEUX compteurs.**

## LE FAUX VERT DE 30 MINUTES, ET LE PLANCHER QUI LE FERME

La première écriture de ce lot comparait la fin du seau à l'instant de LECTURE.
La clé de cache de la série tournant à l'heure PLEINE en UTC et New York ouvrant
à 13:30 UTC, ses seaux ferment à la DEMIE : une entrée écrite à 14:15 contenait
la barre 13:30 **en cours**, rangée sous `…T14` ; lue à 14:35 elle était
déclarée **FINALE**. Pendant 30 minutes, le payload servait **une barre dite
finale portant une valeur non finale** — la direction interdite, et la classe
exacte que #163 a fermée.

La cause n'était ni le TTL ni la granularité de la clé : le verdict raisonnait
sur l'instant de LECTURE quand la fraîcheur de la donnée est celle du FETCH. Une
grille plus fine ne l'aurait pas fermé (une place ouvrant à :15 la raterait
encore, et un grid plus fin reste un grid).

Remède à coût réseau NUL : le verdict compare la fin du seau au **PLANCHER DE
FRAÎCHEUR**, c'est-à-dire l'instant présent tronqué à
`INTRADAY_KEY_ROTATION_MINUTES`. Une entrée sous `…THH` ne peut pas être plus
fraîche que `HH:00`, donc une barre n'est finale que si son seau ferme avant ce
plancher. Les 30 minutes de faux vert deviennent 30 minutes d'EXCÈS prudent.

Remesure complète : **ZÉRO faux négatif** sur les deux seaux (inchangé), excès
qui monte de 0 à **42 couples à 60 min** et **7 à 240 min**, **tous sur New York**
(0 à Tokyo, 0 à Sydney). Pire excès en minutes : **90 min en `1h` et 270 min en
`4h` sur New York**, 60 et 240 ailleurs.

**ET LA LEÇON DU PANEL REVIENT UNE TROISIÈME FOIS, par l'arrondi.** Une fois le
plancher en place, la mutation `<=` au lieu de `<` devient **invisible sur New
York** : `floor(now) <= fin` y est rigoureusement équivalent à
`floor(now) < fin`, le plancher ne tombant jamais sur la demie. Elle n'est vue
que par Tokyo et Sydney. Symétriquement, la mutation du plancher lui-même — la
comparaison remise sur `now` — n'est vue que par **New York**. Chaque moitié du
panel garde une mutation que l'autre ne voit pas. Trois pièges de la même
famille — panel trop étroit, compteur trop étroit, arrondi qui avale — et aucun
ne remplace les autres.
"""

from __future__ import annotations

import asyncio
import json
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

from app.config import CACHE_TTL
from app.exceptions import RateLimitError, SourceUnavailableError, TickerNotFoundError
from app.services import ohlcv_intervals as oi
from app.services.ohlcv_intervals import (
    BUCKET_RULES,
    INTRADAY_BUCKET_MINUTES,
    INTRADAY_BUCKET_RULE,
    REBUILT_INTERVALS,
    TIMEFRAME_TO_INTERVAL,
    aggregate_records,
    bucket_end,
    bucket_start,
    partial_candles,
)
from app.services.yfinance_service import YFinanceService

UTC = timezone.utc

REPO_ROOT = Path(__file__).resolve().parent.parent
MEASUREMENT_DOC = "docs/phase0/ohlcv-intraday-hourly.md"
PROBE = "scripts/measure_ohlcv_hourly.py"

#: Le plafond du relais MCP, lu et non recopié.
from app.mcp_server import PAYLOAD_LIMIT_BYTES  # noqa: E402

#: Octets servis par AIXA.DE sur 5 mois d'horaire, **bloc `partial_candles`
#: COMPRIS** (M2.d, tableau « Octets avec le bloc »). C'est la ligne qui fixe la
#: borne commune du panel, et 5 mois est la dernière profondeur qui passe.
AIXA_5MO_AVEC_BLOC = 188_099
#: Le bloc mesuré par la sonde dans ce même tableau. Le texte de la règle a
#: changé depuis, donc ce chiffre NE SERT QU'À RETRANCHER l'ancien bloc.
BLOC_DE_LA_SONDE = 610


def _intraday_rows(
    stamps: list[str], decalage: str = "-04:00", cle: str = "Datetime"
) -> list[dict[str, Any]]:
    """Lignes à la forme EXACTE que la source sert en intraday.

    `Datetime` et non `Date` : mesuré sur les 9 intervalles intraday servis
    (M1.a), le jeu de colonnes est `['Close', 'Datetime', 'Dividends', 'High',
    'Low', 'Open', 'Stock Splits', 'Volume']`.
    """
    return [{cle: f"{s}{decalage}", "Close": 1.0, "Volume": 0} for s in stamps]


def _utc(moment: str) -> datetime:
    return datetime.fromisoformat(moment).astimezone(UTC)


# --- 1. le faux vert : le refus ne dépend plus du NOM DE LA COLONNE ----------


@pytest.mark.parametrize("cle", ["Date", "date", "Datetime", "datetime"])
@pytest.mark.parametrize("interval", ["1h", "4h"])
def test_a_real_intraday_row_is_no_longer_judged_by_the_CALENDAR_rule(
    cle: str, interval: str
):
    """Le cas du milieu, le plus grave : aucune levée, et un texte de règle FAUX.

    Avant ce lot, une ligne à clé `Datetime` rendait un bloc annonçant la règle
    hebdomadaire/mensuelle. Un bloc qui nomme une règle qui ne s'applique pas est
    indiscernable d'un bloc correct dont la série n'aurait rien à signaler.
    """
    bloc = partial_candles(
        _intraday_rows(["2026-10-16T14:30:00"], cle=cle),
        interval,
        window_start=None,
        now=_utc("2026-10-16T18:45:00+00:00"),
    )
    assert bloc["rule"] == INTRADAY_BUCKET_RULE
    assert "calendaire" not in bloc["rule"]
    assert bloc["bucket"] is not None
    assert str(INTRADAY_BUCKET_MINUTES[interval]) in bloc["bucket"]


@pytest.mark.parametrize("cle", ["Date", "date", "Datetime", "datetime"])
@pytest.mark.parametrize("interval", ["240m", "60m", "90m", "5m", "3mo", "5d", ""])
def test_ANY_other_interval_RAISES_whatever_key_carries_the_timestamp(
    cle: str, interval: str
):
    """C'est ÇA qui ferme le faux vert, et c'est l'énoncé du lot.

    Aujourd'hui le refus dépendait du nom de la colonne : `Date` levait, `Datetime`
    servait silencieusement. Le refus doit porter sur l'INTERVALLE, qui est la
    seule chose dont dépend la règle. `240m` est dans la liste exprès : il est
    MUET chez la source (0 ligne, aucune levée, M3.a) et ne doit être atteignable
    par aucun chemin.
    """
    with pytest.raises(ValueError, match="intervalle sans seau"):
        partial_candles(
            _intraday_rows(["2026-10-16T14:30:00"], cle=cle),
            interval,
            window_start=None,
            now=_utc("2026-10-16T18:45:00+00:00"),
        )


@pytest.mark.parametrize("interval", ["240m", "90m", "3mo"])
def test_an_unknown_interval_raises_even_on_an_EMPTY_series(interval: str):
    """Le refus précède la lecture des lignes : `[]` ne doit pas l'esquiver.

    Sinon `serie_vide` rendrait un bloc complet sous un intervalle que ce module
    ne sait pas juger — le faux vert, déplacé d'un cran.
    """
    with pytest.raises(ValueError, match="intervalle sans seau"):
        partial_candles([], interval, window_start=None, now=_utc("2026-10-16T18:45:00+00:00"))


@pytest.mark.parametrize("interval", ["1h", "4h"])
def test_the_aggregation_and_the_buckets_STILL_refuse_the_intraday(interval: str):
    """On n'agrège pas l'intraday, on le NOMME — et ce refus-là reste.

    `4h` est l'agrégation EXACTE de son propre `1h` chez la source (0 écart OHLC
    sur 40 champs, 10/10 volumes identiques, M3.c) : il n'y a RIEN à agréger ici,
    et `bucket_start`/`bucket_end` rendent des `date`, qui ne peuvent pas
    exprimer un seau intra-journée.
    """
    with pytest.raises(ValueError, match="intervalle sans seau"):
        aggregate_records([], interval)
    with pytest.raises(ValueError, match="intervalle sans seau"):
        bucket_start(date(2026, 10, 16), interval)
    with pytest.raises(ValueError, match="intervalle sans seau"):
        bucket_end(date(2026, 10, 16), interval)


# --- 2. AUCUN NUL SANS SA RAISON, sur les quatre intervalles ------------------


@pytest.mark.parametrize("interval", ["1d", "1h", "4h", "1wk", "1mo"])
def test_no_null_field_of_the_block_is_EVER_without_its_reason(interval: str):
    """La règle du dépôt, vérifiée sur les cinq intervalles qui portent un bloc.

    Le défaut mesuré : sur une profondeur relative, l'ancien chemin rendait
    `first: null` ET `last: null` avec leurs DEUX raisons à `null`.
    """
    rows = (
        _intraday_rows(["2026-10-16T14:30:00"])
        if interval in INTRADAY_BUCKET_MINUTES
        else [{"Date": "2026-10-16T00:00:00-04:00", "Close": 1.0}]
    )
    for window_start in (None, date(2026, 9, 16)):
        for now in (
            _utc("2026-10-16T18:45:00+00:00"),  # dans le seau de 14:30 à New York
            _utc("2026-11-20T18:45:00+00:00"),  # un mois plus tard : tout est clos
        ):
            bloc = partial_candles(rows, interval, window_start=window_start, now=now)
            assert set(bloc) == {
                "interval",
                "bucket",
                "rule",
                "as_of",
                "unit",
                "first",
                "last",
                "first_unavailable_reason",
                "last_unavailable_reason",
            }
            # **La règle exacte, et elle n'est pas « jamais de nul nu ».** Un nul
            # sans raison est honnête quand le verdict a été ATTEINT et qu'il n'y
            # a rien à signaler : `last: null` veut dire « barre close », et
            # `first: null` sur le chemin calendaire à fenêtre connue veut dire
            # « premier seau non tronqué ». Il est MALHONNÊTE quand le verdict
            # était IMPOSSIBLE — et c'était précisément le défaut mesuré : sur
            # une vraie ligne horaire à profondeur relative, l'ancien chemin
            # rendait `first: null` ET `last: null` avec LEURS DEUX RAISONS à
            # `null`, donc deux verdicts impossibles présentés comme atteints.
            verdict_de_gauche_possible = (
                interval in BUCKET_RULES and window_start is not None
            )
            if not verdict_de_gauche_possible:
                assert bloc["first_unavailable_reason"] is not None, (interval, bloc)
            assert bloc["first"] is None or bloc["first_unavailable_reason"] is None


@pytest.mark.parametrize("interval", ["1h", "4h"])
def test_the_LEFT_edge_of_an_intraday_series_says_why_it_has_nothing_to_cut(
    interval: str,
):
    """La grille intraday est ancrée sur l'OUVERTURE de séance, la fenêtre est une DATE.

    Une bougie hebdomadaire est un AGRÉGAT que la fenêtre peut couper en deux.
    Une barre horaire ne l'est pas : la fenêtre la garde ou ne la garde pas.
    Mesuré : la première barre porte l'heure d'ouverture de la place sur 730/730
    séances à New York et 729/729 à Sydney (M4.a).

    Ce que le bord gauche a tout de même à dire — le `Volume: 0` de la première
    barre de la fenêtre, 93,2 % des séances sur AIXA.DE — est NOMMÉ dans les deux
    textes servis et nulle part ailleurs : inventer un champ pour le porter
    serait décider à la place de l'appelant.
    """
    bloc = partial_candles(
        _intraday_rows(["2026-10-16T13:30:00", "2026-10-16T14:30:00"]),
        interval,
        window_start=date(2026, 9, 16),
        now=_utc("2026-10-16T18:45:00+00:00"),
    )
    assert bloc["first"] is None
    assert bloc["first_unavailable_reason"] == "intraday_sans_seau_a_tronquer"


def test_a_row_without_its_venue_offset_says_so_and_NEVER_falls_back_on_UTC():
    """Le chemin FMP sert `"2026-08-20 15:30:00"` — une date NUE.

    On ne retombe pas sur UTC : ce serait inventer un fuseau, et c'est
    exactement ce que `_offset_suffix` refuse déjà.
    """
    bloc = partial_candles(
        [{"date": "2026-08-20 15:30:00", "close": 316.8}],
        "1h",
        window_start=None,
        now=_utc("2026-08-20T19:45:00+00:00"),
    )
    assert bloc["last"] is None
    assert bloc["last_unavailable_reason"] == "decalage_de_place_absent_de_la_ligne"


def test_an_unreadable_timestamp_says_so():
    bloc = partial_candles(
        [{"Datetime": "pas un instant", "Close": 1.0}],
        "1h",
        window_start=None,
        now=_utc("2026-10-16T18:45:00+00:00"),
    )
    assert bloc["last"] is None
    assert bloc["last_unavailable_reason"] == "horodatage_de_ligne_illisible"


def test_an_empty_intraday_series_says_so_rather_than_claiming_completeness():
    bloc = partial_candles([], "1h", window_start=None, now=_utc("2026-10-16T18:45:00+00:00"))
    assert bloc["last"] is None
    assert bloc["first_unavailable_reason"] == "serie_vide"


# --- 3. le verdict, et la PREUVE PAR MUTATION sur LES DEUX COMPTEURS ---------


#: Place, suffixe de décalage servi, décalage, heure d'OUVERTURE locale. Les
#: trois places du panel de mesure (M4.b) : New York, Tokyo, Sydney.
#:
#: **Sydney n'est pas décorative, et la raison a CHANGÉ depuis le 14/10.** Là-bas
#: elle était la seule à faire rougir la mutation « date UTC » parce que sa séance
#: traverse minuit UTC. Ici, la règle compare des INSTANTS et non des dates, donc
#: cette mutation déplace 1 424 excès sur les trois places à la fois (M4.e).
#: Sydney reste nécessaire pour une AUTRE raison, mesurée : elle est la seule à
#: faire rougir `now.hour` naïf en FAUX NÉGATIF (12) en plus de New York.
PLACES = (
    ("New York", "-04:00", timedelta(hours=-4), 9, 30),
    ("Tokyo", "+09:00", timedelta(hours=9), 9, 0),
    ("Sydney", "+11:00", timedelta(hours=11), 10, 0),
)

#: Le panel de M4.b, reconstruit : 7 barres par séance, pas de 5 minutes, de 2 h
#: avant la première barre à 4 h après la dernière. 145 instants par place, et
#: les couples (barre, instant) dont la barre a DÉJÀ commencé : 595 par place,
#: **1 785 au total** — exactement le compte du document de mesure.
BARRES_PAR_SEANCE = 7
PAS_MINUTES = 5


def _grille(duree_minutes: int, barres: int = BARRES_PAR_SEANCE):
    """Par place : (nom, suffixe, débuts de barre, instants balayés).

    La fenêtre va de 2 h avant la première barre à 4 h après la dernière, au pas
    de 5 minutes — 145 instants par place à 60 min, 121 à 240 min.
    """
    for nom, suffixe, decalage, heure, minute in PLACES:
        premiere = datetime(2026, 10, 16, heure, minute, tzinfo=timezone(decalage))
        debuts = [
            premiere + timedelta(minutes=duree_minutes * i) for i in range(barres)
        ]
        depart = debuts[0] - timedelta(hours=2)
        fin = debuts[-1] + timedelta(hours=4)
        pas = int((fin - depart).total_seconds() // 60 // PAS_MINUTES) + 1
        instants = [
            (depart + timedelta(minutes=PAS_MINUTES * i)).astimezone(UTC)
            for i in range(pas)
        ]
        yield nom, suffixe, debuts, instants


def _panel(duree_minutes: int, barres: int = BARRES_PAR_SEANCE):
    """Rend la liste des couples (nom, suffixe, début de barre UTC, instant UTC).

    Un couple n'existe que si la barre a DÉJÀ commencé à cet instant — c'est ce
    que la source sert, et c'est ce qui donne 595 couples par place à 60 min
    pour 145 instants balayés.

    La VÉRITÉ est la série servie elle-même : la fin d'un seau est l'horodatage
    de la barre SUIVANTE. Pour la DERNIÈRE barre d'une séance, elle n'est pas
    connue sans table d'heures de clôture — on la compte à `début + durée`,
    exactement la colonne « dern. 60 min » de M4.b, et
    `_compte(borne_derniere=…)` la fait varier.
    """
    couples = []
    for nom, suffixe, debuts, instants in _grille(duree_minutes, barres):
        for instant in instants:
            for debut in debuts:
                if debut <= instant:
                    couples.append((nom, suffixe, debut, instant))
    return couples


def _compte(
    verdict,
    duree_minutes: int,
    barres: int = BARRES_PAR_SEANCE,
    *,
    borne_derniere: int | None = None,
):
    """(faux négatifs, excès) par place, pour une fonction de verdict donnée.

    **LES DEUX COMPTEURS, et c'est la première moitié de l'énoncé du lot.** Un
    faux négatif est une barre qui bouge encore et qu'on déclare complète — le
    cas GRAVE. Un excès est une barre close encore nommée en cours — prudent,
    mais une mutation peut n'être visible QUE là, et deux des quatre le sont au
    seau d'une heure.

    `borne_derniere` fait VARIER la vérité sur la DERNIÈRE barre, la seule dont
    la fin ne soit pas connue sans table d'heures de clôture. C'est ce qui
    permet de chiffrer la séance ÉCOURTÉE (borne plus courte → excès) et de
    montrer que le faux négatif exigerait une dernière barre PLUS LONGUE qu'un
    seau, ce que le pas intra-séance mesuré interdit.
    """
    faux_negatifs = {nom: 0 for nom, *_ in PLACES}
    exces = {nom: 0 for nom, *_ in PLACES}
    duree = timedelta(minutes=duree_minutes)
    couples = _panel(duree_minutes, barres)
    derniers = {(nom, max(d for n, _, d, _ in couples if n == nom)) for nom, *_ in PLACES}
    for nom, suffixe, debut, instant in couples:
        borne = duree
        if borne_derniere is not None and (nom, debut) in derniers:
            borne = timedelta(minutes=borne_derniere)
        bouge = instant < debut + borne
        nommee = verdict(suffixe, debut, instant, duree_minutes)
        if bouge and not nommee:
            faux_negatifs[nom] += 1
        elif nommee and not bouge:
            exces[nom] += 1
    return faux_negatifs, exces


def _verdict_reel(suffixe: str, debut: datetime, instant: datetime, minutes: int) -> bool:
    """La règle RETENUE, lue à travers `partial_candles` — pas une copie."""
    interval = {60: "1h", 240: "4h"}[minutes]
    bloc = partial_candles(
        [{"Datetime": debut.isoformat(), "Close": 1.0}],
        interval,
        window_start=None,
        now=instant,
    )
    return bloc["last"] is not None


def _verdict_sur_now(suffixe: str, debut: datetime, instant: datetime, minutes: int) -> bool:
    """La règle AVANT le correctif du plancher : comparaison sur l'instant de LECTURE.

    Gardée comme MUTATION, pas comme variante : c'est elle qui produisait le
    faux vert de 30 minutes sur New York (cf.
    `test_a_bar_is_NEVER_declared_final_on_data_that_could_predate_its_close`).
    """
    return instant < debut + timedelta(minutes=minutes)


def _m_inferieur_ou_egal(suffixe, debut, instant, minutes):
    return instant <= debut + timedelta(minutes=minutes)


def _m_date_utc(suffixe, debut, instant, minutes):
    """La règle du 14/10 : comparer des DATES au lieu de l'INSTANT."""
    return debut.astimezone(UTC).date() == instant.astimezone(UTC).date()


def _m_decalage_ignore(suffixe, debut, instant, minutes):
    """Le décalage que la source attache à la ligne, jeté."""
    return instant.replace(tzinfo=None) < debut.replace(tzinfo=None) + timedelta(
        minutes=minutes
    )


def _m_heure_naive(suffixe, debut, instant, minutes):
    """`now.hour` naïf : l'heure murale, sans sa date ni son décalage (piège #145)."""
    return instant.replace(tzinfo=None).hour < debut.replace(tzinfo=None).hour + (
        minutes // 60
    )


def _au_plancher(mutation):
    """La mutation `mutation`, mais lisant le PLANCHER au lieu de l'instant.

    **C'est la forme FIDÈLE d'une mutation de la règle NOUVELLE**, et il fallait
    la mesurer séparément : muter une règle en lui retirant son plancher
    mesurerait deux choses à la fois.
    """

    def mutee(suffixe, debut, instant, minutes):
        return mutation(suffixe, debut, oi._rotation_floor(instant), minutes)

    return mutee


def _m_inferieur_ou_egal_au_plancher(suffixe, debut, instant, minutes):
    return oi._rotation_floor(instant) <= debut + timedelta(minutes=minutes)


def test_the_panel_is_the_one_the_MEASUREMENT_describes():
    """1 785 couples à 60 min, 438 à 240 min — reconstruits, jamais recopiés.

    Si ce compte bouge, les huit couples de chiffres de `MUTATIONS` ne sont plus
    comparables à ceux du document de mesure : le panel est la moitié de la
    preuve, et un panel silencieusement élargi la rendrait incomparable.
    """
    # Instants comptés PAR PLACE puis additionnés, et non en instants UTC
    # distincts : les trois fenêtres se chevauchent, donc le pool n'en rendrait
    # que 254 à 60 min. C'est bien 145 par place que le document injecte.
    def instants(duree: int, barres: int) -> int:
        return sum(len(i) for *_, i in _grille(duree, barres))

    assert len(_panel(60)) == 1785
    assert instants(60, 7) == 435
    assert len(_panel(240, 2)) == 438
    assert instants(240, 2) == 363
    # 595 couples par place à 60 min, pour 145 instants : la différence est le
    # nombre de barres déjà commencées, et c'est elle qui fait le compte de M4.b.
    assert len({(n, i) for n, _, _, i in _panel(60)}) == 363


#: Les quatre mutations, **sur LES DEUX durées de seau**, avec LEURS DEUX
#: COMPTEURS. Les chiffres `1h` sont ceux de M4.d ; ceux de `4h` sont produits
#: par ce fichier, le document de mesure n'en portant pas.
#:
#: **Lire la colonne des faux négatifs des deux côtés, c'est voir les DEUX
#: moitiés de la leçon.** À 60 min, `<=` et « date UTC » rendent 0 faux
#: négatif — un test qui n'épinglerait que ce compteur les laisserait passer. À
#: 240 min, « date UTC » devient rouge en faux négatifs, et sur SYDNEY SEULE :
#: un test qui perdrait Sydney le laisserait passer aussi. Les deux pièges
#: s'empilent, aucun ne remplace l'autre.
MUTATIONS = (
    pytest.param(_m_inferieur_ou_egal, 60, 7, 0, 21, id="1h-inferieur-ou-egal"),
    pytest.param(_m_date_utc, 60, 7, 0, 1424, id="1h-date-utc"),
    pytest.param(_m_decalage_ignore, 60, 7, 84, 1021, id="1h-decalage-ignore"),
    pytest.param(_m_heure_naive, 60, 7, 96, 1021, id="1h-now-hour-naif"),
    pytest.param(_m_inferieur_ou_egal, 240, 2, 0, 6, id="4h-inferieur-ou-egal"),
    pytest.param(_m_date_utc, 240, 2, 36, 101, id="4h-date-utc"),
    pytest.param(_m_decalage_ignore, 240, 2, 96, 100, id="4h-decalage-ignore"),
    pytest.param(_m_heure_naive, 240, 2, 108, 100, id="4h-now-hour-naif"),
)


#: Les mêmes quatre mutations, mais appliquées FIDÈLEMENT à la règle NOUVELLE :
#: elles lisent le plancher, comme elle. C'est la question que le correctif
#: posait — **un plancher qui ARRONDIT peut-il rendre une mutation invisible ?**
#: Mesuré : non, aucune des quatre ne devient muette sur le panel complet… mais
#: `<=` le devient sur NEW YORK SEULE (cf. le test dédié).
MUTATIONS_AU_PLANCHER = (
    pytest.param(_m_inferieur_ou_egal_au_plancher, 60, 7, 0, 210, id="pl-1h-inf-egal"),
    pytest.param(_au_plancher(_m_date_utc), 60, 7, 0, 1424, id="pl-1h-date-utc"),
    pytest.param(_au_plancher(_m_decalage_ignore), 60, 7, 84, 1021, id="pl-1h-decalage"),
    pytest.param(_au_plancher(_m_heure_naive), 60, 7, 96, 1021, id="pl-1h-now-hour"),
    pytest.param(_m_inferieur_ou_egal_au_plancher, 240, 2, 0, 33, id="pl-4h-inf-egal"),
    pytest.param(_au_plancher(_m_date_utc), 240, 2, 36, 101, id="pl-4h-date-utc"),
    pytest.param(_au_plancher(_m_decalage_ignore), 240, 2, 84, 100, id="pl-4h-decalage"),
    pytest.param(_au_plancher(_m_heure_naive), 240, 2, 108, 100, id="pl-4h-now-hour"),
)

#: Les compteurs de la règle RETENUE. **Ils ne valent plus (0, 0)**, et c'est le
#: prix MESURÉ du correctif du plancher : la règle nomme une barre de New York
#: en cours jusqu'à 30 min après la fermeture de son seau, parce qu'elle ne peut
#: pas prouver plus tôt que la donnée servie est finale.
#:
#: **Conséquence pour les tests de mutation, et elle n'est pas cosmétique** :
#: « différent de (0, 0) » n'est plus le bon critère de rougeur. Une mutation
#: est rouge si elle diffère des compteurs de la RÈGLE, pas de zéro.
RETENUE = {60: (0, 42), 240: (0, 7)}


@pytest.mark.parametrize("duree,barres", [(60, 7), (240, 2)])
def test_the_RETAINED_rule_keeps_ZERO_false_negative_and_PAYS_in_excess(
    duree: int, barres: int
):
    """**ZÉRO faux négatif sur les deux seaux — l'invariant qui compte est tenu.**

    L'excès, lui, est monté, et il est payé À NEW YORK SEULE : 42 couples à
    60 min et 7 à 240 min, contre 0 à Tokyo et 0 à Sydney. C'est exactement la
    fenêtre de 30 minutes que le plancher reclasse — elle était un FAUX VERT,
    elle est devenue un excès prudent.

    Le pas intra-séance ne dépassant jamais la durée du seau, la règle n'a
    toujours aucun faux négatif ; c'est la seule direction d'erreur que ce dépôt
    refuse.
    """
    faux_negatifs, exces = _compte(_verdict_reel, duree, barres=barres)
    assert sum(faux_negatifs.values()) == 0, faux_negatifs
    assert (sum(faux_negatifs.values()), sum(exces.values())) == RETENUE[duree]
    attendu = {"New York": RETENUE[duree][1], "Tokyo": 0, "Sydney": 0}
    assert exces == attendu, exces


@pytest.mark.parametrize(
    "mutation,duree,barres,fn_attendus,exces_attendus",
    MUTATIONS + MUTATIONS_AU_PLANCHER,
)
def test_every_mutation_is_RED_on_at_least_one_of_the_two_counters(
    mutation, duree: int, barres: int, fn_attendus: int, exces_attendus: int
):
    """Chaque mutation déplace au moins un compteur, sur chacune des deux durées.

    Seize couples de chiffres, tous reproduits par ce panel sans recopie : les
    huit mutations « sèches » (comparables à M4.d, qui ne connaît pas le
    plancher) et les huit mêmes mutations lisant le plancher, qui sont la forme
    FIDÈLE d'une mutation de la règle servie.

    **Le critère de rougeur est la différence avec la RÈGLE, pas avec zéro** —
    la règle elle-même ne vaut plus (0, 0) depuis le correctif du plancher.
    """
    faux_negatifs, exces = _compte(mutation, duree, barres=barres)
    assert sum(faux_negatifs.values()) == fn_attendus, faux_negatifs
    assert sum(exces.values()) == exces_attendus, exces
    assert (fn_attendus, exces_attendus) != RETENUE[duree], (
        "cette mutation rend les MÊMES compteurs que la règle : elle est VERTE, "
        "et une mutation verte ne prouve rien"
    )


def test_a_bar_is_NEVER_declared_final_on_data_that_could_predate_its_close():
    """**L'INVARIANT DU LOT, et c'est celui-ci — pas « 0 barre jamais périmée ».**

    Énoncé : *aucune barre n'est jamais déclarée FINALE si la donnée servie peut
    provenir d'un fetch antérieur à la fermeture de son seau.*

    La clé de cache de la série tourne à `INTRADAY_KEY_ROTATION_MINUTES`, donc
    une entrée rangée sous `…THH` vaut au mieux ce que la source disait à
    `HH:00` : c'est le plancher. Une barre dont le seau se ferme APRÈS ce
    plancher n'est pas prouvablement finale, et le bloc doit la nommer en cours.

    Ce que ça fermait, mesuré : sur New York (ouverture 13:30 UTC, seaux
    fermant à la demie), la règle d'avant déclarait FINALE une barre dont la
    valeur servie avait été capturée jusqu'à **30 minutes** plus tôt, pendant
    qu'elle bougeait encore. **42 couples à 60 min et 7 à 240 min**, 0 sur
    Tokyo et 0 sur Sydney — un chiffre non final sous une étiquette « final »,
    la classe que #163 a fermée.

    La formule est bâtie sur les CONSTANTES, jamais sur un littéral : changer la
    période de rotation ou la durée d'un seau fait bouger ce test avec le code.
    """
    rotation = timedelta(minutes=oi.INTRADAY_KEY_ROTATION_MINUTES)
    viole = []
    faux_verts_de_la_mutation = {nom: 0 for nom, *_ in PLACES}
    fenetre_max = {nom: 0 for nom, *_ in PLACES}

    for interval, minutes in oi.INTRADAY_BUCKET_MINUTES.items():
        duree = timedelta(minutes=minutes)
        barres = {60: 7, 240: 2}[minutes]
        for nom, suffixe, debut, instant in _panel(minutes, barres):
            fin_de_seau = debut + duree
            plancher = oi._rotation_floor(instant)
            prouvablement_finale = plancher >= fin_de_seau
            nommee = _verdict_reel(suffixe, debut, instant, minutes)
            if not nommee and not prouvablement_finale:
                viole.append((interval, nom, instant.isoformat(), debut.isoformat()))
            # Et le même compte pour la MUTATION : la comparaison remise sur
            # l'instant de lecture.
            if (
                not _verdict_sur_now(suffixe, debut, instant, minutes)
                and not prouvablement_finale
            ):
                faux_verts_de_la_mutation[nom] += 1
                fenetre_max[nom] = max(
                    fenetre_max[nom],
                    int((fin_de_seau - plancher).total_seconds() // 60),
                )

    assert viole == [], viole[:5]
    # La MUTATION doit rougir, et elle NOMME la place et la fenêtre.
    assert sum(faux_verts_de_la_mutation.values()) == 49, faux_verts_de_la_mutation
    assert faux_verts_de_la_mutation == {"New York": 49, "Tokyo": 0, "Sydney": 0}
    assert fenetre_max["New York"] == oi.INTRADAY_KEY_ROTATION_MINUTES // 2
    assert fenetre_max["Tokyo"] == 0 and fenetre_max["Sydney"] == 0
    assert rotation == timedelta(minutes=60)


def test_NEW_YORK_is_necessary_for_the_FLOOR_and_TOKYO_SYDNEY_for_the_STRICTNESS():
    """**Troisième occurrence de la leçon du panel, et elle se retourne.**

    Les deux moitiés du panel gardent deux mutations DIFFÉRENTES, et aucune ne
    couvre l'autre :

    1. **New York seule** voit la mutation du PLANCHER (comparaison remise sur
       l'instant de lecture) : 49 faux verts, 0 à Tokyo, 0 à Sydney. C'est la
       seule place du panel dont les seaux se ferment entre deux rotations de
       clé, parce qu'elle ouvre à la demie.
    2. **Tokyo et Sydney seules** voient la mutation `<=` une fois le plancher
       en place. Mesuré : sur le panel complet elle rend 210 excès à 60 min,
       dont **42 à New York — exactement ceux de la règle non mutée**. Sur New
       York, `floor(now) <= fin` est RIGOUREUSEMENT ÉQUIVALENT à
       `floor(now) < fin`, puisque le plancher ne tombe jamais sur la demie :
       l'arrondi AVALE la mutation. Elle n'est vue que par les places dont le
       seau ferme sur une rotation.

    **C'est ce que le correctif du plancher a introduit, et il fallait le
    mesurer** : un arrondi peut rendre une mutation invisible, exactement comme
    un panel trop étroit ou un compteur trop étroit. Trois pièges de la même
    famille, aucun ne remplace les autres.
    """
    _, exces_mute = _compte(_m_inferieur_ou_egal_au_plancher, 60)
    _, exces_regle = _compte(_verdict_reel, 60)
    assert exces_mute["New York"] == exces_regle["New York"] == 42, (
        exces_mute,
        exces_regle,
    )
    assert exces_mute["Tokyo"] == 84 and exces_mute["Sydney"] == 84
    assert sum(exces_mute.values()) == 210
    # Sans Tokyo ni Sydney, cette mutation serait INVISIBLE sur les deux
    # compteurs — et c'est la démonstration qu'on ne peut pas réduire le panel.
    assert (0, exces_mute["New York"]) == RETENUE[60]


def test_SYDNEY_is_necessary_TWICE_and_for_two_DIFFERENT_mutations():
    """**Le panel reste à trois places, et la raison a doublé depuis le 14/10.**

    1. À 60 min, `now.hour` naïf rend 84 faux négatifs à New York, **12 à
       Sydney** et 0 à Tokyo : sans Sydney le compteur passerait de 96 à 84 — la
       mutation resterait vue, mais la place qui la voit deux fois sortirait.
    2. À 240 min, « date UTC au lieu de l'instant » rend **36 faux négatifs, TOUS
       sur Sydney** (0 à New York, 0 à Tokyo). Sans Sydney, cette mutation ne
       serait vue QU'EN EXCÈS — exactement la situation du 2026-10-14, revenue
       par la porte de la durée de seau.

    Ce second point interdit de conclure « la règle horaire compare des instants,
    donc le panel n'importe plus ». Il importe dès que le seau s'élargit, parce
    qu'un seau plus large fait déborder la date UTC de la séance de l'ASX.
    """
    fn_1h, exces_1h = _compte(_m_heure_naive, 60)
    assert fn_1h == {"New York": 84, "Tokyo": 0, "Sydney": 12}
    assert exces_1h == {"New York": 0, "Tokyo": 510, "Sydney": 511}

    fn_4h, exces_4h = _compte(_m_date_utc, 240, barres=2)
    assert fn_4h == {"New York": 0, "Tokyo": 0, "Sydney": 36}
    assert exces_4h == {"New York": 50, "Tokyo": 50, "Sydney": 1}
    assert sum(v for k, v in fn_4h.items() if k != "Sydney") == 0, (
        "sans Sydney, « date UTC » serait INVISIBLE en faux négatifs à 4 h"
    )


@pytest.mark.parametrize(
    "borne,fn_attendus,exces_attendus,fn_par_place",
    [
        pytest.param(240, 0, 7, None, id="derniere-barre-nominale"),
        pytest.param(150, 0, 61, None, id="derniere-barre-ECOURTEE"),
        pytest.param(
            360,
            2,
            6,
            {"New York": 0, "Tokyo": 1, "Sydney": 1},
            id="derniere-barre-PLUS-LONGUE-qu-un-seau",
        ),
    ],
)
def test_the_DIRECTION_of_the_error_on_the_last_bar_of_a_session(
    borne: int, fn_attendus: int, exces_attendus: int, fn_par_place
):
    """La seule barre dont la fin ne soit pas connue, et le SENS de l'erreur.

    On fait VARIER la vérité sur la dernière barre du seau de 4 h, puisque sa
    fin réelle demanderait une heure de clôture. Chiffres REMESURÉS après le
    correctif du plancher :

    - **240 min** (nominal) : 0 faux négatif, 7 excès — les 7 du plancher sur
      New York ;
    - **150 min** — une séance ÉCOURTÉE, cas réel de New York dont la dernière
      barre de 4 h ne couvre que 2 h 30 : **0 faux négatif, 61 excès** (25 à
      New York, 18 à Tokyo, 18 à Sydney). La règle nomme la barre en cours un
      peu trop longtemps, jamais trop peu ;
    - **360 min** — une dernière barre PLUS LONGUE qu'un seau : **2 faux
      négatifs**, et c'est le SEUL cas qui en produit. Il contredirait la
      prémisse mesurée du pas intra-séance (27 582 intervalles, 0 dépassement),
      et c'est pourquoi le faux négatif est dit structurellement impossible —
      pas pourquoi il serait inimaginable.

      **Et le plancher en a RACHETÉ un**, ce qui n'était pas cherché : avant le
      correctif ce cas rendait 3 faux négatifs, un par place ; les 30 minutes
      de prudence supplémentaire sur New York en absorbent exactement un. La
      protection contre le faux vert protège aussi, par accident, contre le
      faux négatif de la séance la plus longue.
    """
    faux_negatifs, exces = _compte(
        _verdict_reel, 240, barres=2, borne_derniere=borne
    )
    assert sum(faux_negatifs.values()) == fn_attendus, faux_negatifs
    assert sum(exces.values()) == exces_attendus, exces
    if fn_par_place is not None:
        assert faux_negatifs == fn_par_place, faux_negatifs


def test_a_SHORTENED_session_produces_an_EXCESS_and_NEVER_a_silence():
    """La seule famille de cas où la vérité et la règle divergent, et son SENS.

    Une séance écourtée raccourcit sa DERNIÈRE barre : la règle, qui lit 60 min,
    la nomme encore en cours après sa vraie fin. C'est un EXCÈS. Le faux négatif
    demanderait une dernière barre PLUS LONGUE qu'un seau, ce que le pas
    intra-séance mesuré interdit (27 582 intervalles, 0 dépassement).

    Comptes du document : 7/730 séances écourtées à New York, 11/729 à Sydney,
    14/484 à Tokyo (M4.c).

    **Et la BORNE de l'excès a bougé avec le correctif du plancher** : elle vaut
    la durée du seau PLUS la période de rotation de la clé sur une place dont le
    seau ne ferme pas sur une rotation. Cette barre de New York commence à 11:30
    locales (15:30 UTC) et ferme à 16:30 UTC, mais le plancher ne passe 16:30
    qu'à 17:00 UTC — soit **90 minutes** après le début de la barre, et non 60.
    """
    debut = datetime(2026, 11, 27, 11, 30, tzinfo=timezone(timedelta(hours=-4)))

    def nommee(minutes_apres_le_debut: int):
        return partial_candles(
            [{"Datetime": debut.isoformat(), "Close": 1.0}],
            "1h",
            window_start=None,
            now=(debut + timedelta(minutes=minutes_apres_le_debut)).astimezone(UTC),
        )["last"]

    # Thanksgiving : la cloche tombe 30 min après le début de la dernière barre.
    # La barre est close dans les faits, la règle la nomme encore — un EXCÈS.
    bloc = nommee(40)
    assert bloc is not None, "un silence sur une barre close serait un FAUX VERT"
    assert bloc["reason"] == "seau_intraday_en_cours"

    # À la fin du seau NOMINAL, elle est encore nommée : le plancher n'a pas
    # encore franchi 16:30 UTC, donc la donnée servie peut venir d'un fetch
    # d'avant la fermeture. C'est exactement ce que le correctif protège.
    assert nommee(60) is not None
    assert nommee(89) is not None
    # Et l'excès s'arrête là : seau (60) + rotation (30 restantes) = 90 min.
    assert nommee(90) is None
    borne = oi.INTRADAY_BUCKET_MINUTES["1h"] + oi.INTRADAY_KEY_ROTATION_MINUTES // 2
    assert borne == 90


def test_the_block_names_the_bucket_in_the_venue_s_OWN_offset():
    """Les bornes du seau sont recopiées de la ligne, décalage compris."""
    bloc = partial_candles(
        _intraday_rows(["2026-10-16T09:00:00"], decalage="+09:00"),
        "1h",
        window_start=None,
        now=_utc("2026-10-16T00:30:00+00:00"),
    )
    assert bloc["last"]["bucket_start"] == "2026-10-16T09:00:00+09:00"
    assert bloc["last"]["bucket_end"] == "2026-10-16T10:00:00+09:00"
    assert bloc["unit"] != "date ISO 8601", "un seau horaire n'est pas une date"
    assert bloc["as_of"] == "2026-10-16T00:30:00+00:00"


def test_the_clock_is_INJECTED_and_never_read_from_the_system():
    """Piège PR #145 : un verdict daté qui lit l'heure du système n'est pas testable."""
    import inspect

    source = inspect.getsource(oi)
    assert "now: datetime | None = None" in source
    # Deux appels à `now(timezone.utc)` subsistent, dans les deux fonctions
    # publiques, et UNIQUEMENT comme repli d'un `now=` absent.
    assert source.count("datetime.now(timezone.utc)") == 2


# --- 4. le SEAU entre dans la CLÉ (c'est #163 transposé d'une granularité) ----


def test_the_intraday_namespace_carries_the_BUCKET_and_the_daily_one_the_SESSION():
    """Mesuré : la clé à la SÉANCE ne tourne qu'UNE FOIS en 36 h, à 16:00 New York.

    Une série horaire fetchée à 10:00 est donc servie jusqu'à 16:00 ; une fetchée
    à 16:01 pendant **24 heures**, sur une barre d'une heure. Contagion chiffrée
    sur la séance MPWR du 2026-10-16 : jusqu'à **6 barres manquantes** et une
    dernière barre servie qui diverge de **+1,17 % à +2,26 %** de la vraie
    (M5.c — borne INFÉRIEURE : le mouvement intra-barre n'est pas mesurable un
    samedi).
    """
    session = date(2026, 10, 13)
    moment = _utc("2026-10-14T14:00:00+00:00")

    horaire = YFinanceService.history_namespace(
        "730d", "1h", auto_adjust=True, session=session, now=moment
    )
    quatre = YFinanceService.history_namespace(
        "730d", "4h", auto_adjust=True, session=session, now=moment
    )
    quotidien = YFinanceService.history_namespace(
        "730d", "1d", auto_adjust=True, session=session, now=moment
    )
    hebdo = YFinanceService.history_namespace(
        "730d", "1wk", auto_adjust=True, session=session, now=moment
    )

    assert horaire.endswith("_bucket_2026-10-14T14")
    assert quatre.endswith("_bucket_2026-10-14T14")
    # Le chemin quotidien est INCHANGÉ : il vient d'être livré et vérifié (#163).
    assert quotidien == "history_v2_730d_1d_session_2026-10-13"
    assert hebdo == "history_v2_730d_1wk_session_2026-10-13"
    assert "_bucket_" not in quotidien and "_bucket_" not in hebdo
    assert "_session_" not in horaire and "_session_" not in quatre


def test_the_intraday_key_ROTATES_every_hour_and_the_daily_one_does_not():
    """36 heures d'horloge, pas de 2 h : 1 rotation pour la séance, 18 pour le seau."""
    session = date(2026, 10, 13)
    depart = _utc("2026-10-14T00:00:00+00:00")

    def cles(interval: str) -> set[str]:
        return {
            YFinanceService.history_namespace(
                "730d",
                interval,
                auto_adjust=True,
                session=session,
                now=depart + timedelta(hours=2 * i),
            )
            for i in range(18)
        }

    assert len(cles("1d")) == 1
    assert len(cles("1h")) == 18
    assert len(cles("4h")) == 18


def test_the_KEY_alone_leaves_a_30_MINUTE_staleness_window_on_NEW_YORK():
    """**Ce que la clé ne peut PAS garantir seule — la raison d'être du plancher.**

    Le cadrage disait « seau en clé → 0 barre finale jamais périmée ». C'est
    vrai sur quatre places du panel et FAUX sur New York, et la raison est
    arithmétique : la clé tourne à l'heure PLEINE en UTC, tandis que New York
    ouvre à 09:30, donc ses seaux se terminent à la DEMIE. Une entrée écrite
    entre 14:00 et 14:29 UTC est servie jusqu'à 15:00, alors que la barre de
    13:30 est devenue finale à 14:30. **Fenêtre de péremption maximale : 30
    minutes, sur `1h` comme sur `4h`, sur New York seule** ; 0 minute sur Tokyo
    (`+09:00`), Londres (`+00:00`), Francfort (`+01:00`) et Sydney (`+11:00`),
    qui ouvrent à l'heure pleine.

    **Ce test mesure la clé, pas le verdict, et la distinction est tout
    l'arbitrage.** La donnée PEUT être périmée de 30 minutes — ça, aucune clé
    plus fine ne le ferme vraiment (une place ouvrant à :15 la raterait
    encore, et un grid plus fin reste un grid). Ce qui est fermé, c'est que le
    bloc la déclare FINALE dans cette fenêtre : le verdict se prend sur le
    PLANCHER de fraîcheur, pas sur l'instant de lecture
    (`test_a_bar_is_NEVER_declared_final_on_data_that_could_predate_its_close`).
    Une donnée en retard de 30 min NOMMÉE en cours est un excès prudent ; la
    même donnée nommée finale était un faux vert.

    Coût du choix, pour mémoire : une clé à la demi-heure réduirait cette
    fenêtre à 0 sur New York, pour 14 fetchs par séance au lieu de 7 — et ne
    servirait plus à rien pour le verdict, que le plancher protège déjà.
    """
    #: Place, décalage, heure et minute d'OUVERTURE locale — mesurés (M1.e).
    ouvertures = (
        ("New York", timedelta(hours=-4), 9, 30, 30),
        ("Tokyo", timedelta(hours=9), 9, 0, 0),
        ("Londres", timedelta(hours=0), 8, 0, 0),
        ("Francfort", timedelta(hours=1), 9, 0, 0),
        ("Sydney", timedelta(hours=11), 10, 0, 0),
    )
    for interval, duree in (("1h", 60), ("4h", 240)):
        for nom, decalage, heure, minute, attendu in ouvertures:
            premiere = datetime(2026, 10, 16, heure, minute, tzinfo=timezone(decalage))
            barres = [premiere + timedelta(minutes=duree * i) for i in range(7)]
            pire = 0
            for pas in range(12 * 60):
                instant = (
                    barres[0] - timedelta(hours=1) + timedelta(minutes=pas)
                ).astimezone(UTC)
                # Début de la fenêtre de validité de la clé courante : c'est
                # l'instant le plus ANCIEN auquel l'entrée servie a pu être
                # écrite.
                debut_cle = instant.replace(minute=0, second=0, microsecond=0)
                closes = [
                    b for b in barres if b + timedelta(minutes=duree) <= instant
                ]
                if not closes:
                    continue
                fin_seau = closes[-1] + timedelta(minutes=duree)
                if debut_cle < fin_seau:
                    pire = max(pire, int((fin_seau - debut_cle).total_seconds() // 60))
            assert pire == attendu, (interval, nom, pire, attendu)


def test_the_bucket_does_not_erase_what_the_key_already_separated():
    """`period`, `interval` et `auto_adjust` restent distinguants."""
    moment = _utc("2026-10-14T14:00:00+00:00")

    def ns(period: str, interval: str, *, auto_adjust: bool) -> str:
        return YFinanceService.history_namespace(
            period,
            interval,
            auto_adjust=auto_adjust,
            session=date(2026, 10, 13),
            now=moment,
        )

    toutes = {
        ns("730d", "1h", auto_adjust=True),
        ns("730d", "1h", auto_adjust=False),
        ns("730d", "4h", auto_adjust=True),
        ns("1mo", "1h", auto_adjust=True),
        ns("730d", "1d", auto_adjust=True),
    }
    assert len(toutes) == 5


def test_a_SINGLE_intraday_TTL_and_it_matches_the_KEY_ROTATION_not_the_bucket():
    """**LE RÉGLAGE MORT QUE CE TEST EXISTE POUR INTERDIRE.**

    La première écriture de ce lot posait DEUX TTL — 3 600 s pour `1h`,
    14 400 s pour `4h`, « la durée du seau » — et le second ne mordait JAMAIS :
    la clé porte `_bucket_<AAAA-MM-JJTHH>`, donc elle tourne toutes les HEURES
    pour les deux intervalles, et une entrée `4h` devient inatteignable au bout
    de 60 minutes au plus. Un nombre qui se lit comme une garantie et qui ne
    fait rien est exactement ce que ce dépôt démonte ailleurs.

    Le seau de `4h` ne peut pas être sa propre clé : il est ancré sur
    l'OUVERTURE de séance (09:30 et 13:30 à New York), pas sur une grille UTC de
    4 h, et cette ouverture demanderait un appel réseau AVANT le cache.

    **Ce test épingle donc une RELATION, pas un nombre** : le TTL ne doit jamais
    dépasser la période de rotation de la clé. Remettre 14 400 s le fait
    rougir ; remonter la rotation à la demi-heure sans toucher au TTL le fait
    rougir aussi. Et il épingle la constante par son SYMBOLE, jamais par un
    littéral (leçon de #165).
    """
    from app.services.yfinance_service import _HISTORY_TTL_KEY, _INTRADAY_TTL_KEY

    # La constante vit dans `ohlcv_intervals` : c'est le VERDICT de la bougie en
    # cours qui en dépend, pas seulement la clé. Le service en RÉALISE la
    # période, et l'assertion du bas le vérifie sur la clé construite.
    rotation = oi.INTRADAY_KEY_ROTATION_MINUTES * 60
    ttl = CACHE_TTL[_INTRADAY_TTL_KEY]
    assert ttl <= rotation, (
        "un TTL au-dessus de la période de rotation de la clé est un réglage "
        f"MORT : {ttl} s contre une clé qui tourne toutes les {rotation} s"
    )
    assert ttl == rotation, (ttl, rotation)
    # Un SEUL TTL pour les deux intervalles — pas un par durée de seau.
    assert set(_HISTORY_TTL_KEY) == set(INTRADAY_BUCKET_MINUTES)
    assert set(_HISTORY_TTL_KEY.values()) == {_INTRADAY_TTL_KEY}
    assert "ohlcv_intraday_4h" not in CACHE_TTL
    # Et la rotation est bien celle que la clé réalise, pas une constante qui
    # décrirait autre chose que le code : vérifié sur deux instants du même seau
    # de 4 h, qui doivent rendre DEUX clés.
    def ns(moment: str) -> str:
        return YFinanceService.history_namespace(
            "1mo", "4h", auto_adjust=True, session=date(2026, 10, 13), now=_utc(moment)
        )

    assert ns("2026-10-16T13:45:00+00:00") != ns("2026-10-16T14:05:00+00:00")
    assert ns("2026-10-16T13:05:00+00:00") == ns("2026-10-16T13:55:00+00:00")
    # Les TTL voisins ne bougent PAS : `ohlcv_intraday` est le chemin FMP.
    assert CACHE_TTL["ohlcv_intraday"] == 300
    assert CACHE_TTL["ohlcv_daily"] == 86400
    assert CACHE_TTL["ohlcv_periodic"] == 86400


def test_the_service_writes_the_bucket_key_and_picks_the_bucket_TTL(monkeypatch):
    """Et il le fait pour de vrai : clé écrite, TTL appliqué."""
    import app.services.yfinance_service as module

    class _Cache:
        def __init__(self) -> None:
            self.sets: list[tuple[str, int]] = []

        async def get(self, key: str):
            return None

        async def set(self, key: str, value, ttl: int) -> None:
            self.sets.append((key, ttl))

    class _Df:
        empty = False

        def reset_index(self):
            return self

        def to_dict(self, orient):
            return [{"Datetime": "2026-10-16T09:30:00-04:00", "Close": 1.0}]

        @property
        def columns(self):
            return ["Datetime", "Close"]

    class _Ticker:
        history_metadata = {"currency": "USD"}

        def __init__(self, *a, **k) -> None:
            pass

        def history(self, period, interval, auto_adjust):
            return _Df()

    monkeypatch.setattr(module.yf, "Ticker", _Ticker)
    monkeypatch.setattr(module, "_df_to_records", lambda df: df.to_dict("records"))

    cache = _Cache()
    service = YFinanceService.__new__(YFinanceService)
    service.cache = cache
    service.session = None

    from app.services.yfinance_service import _INTRADAY_TTL_KEY

    for interval in INTRADAY_BUCKET_MINUTES:
        cache.sets.clear()
        asyncio.run(service.get_history("MPWR", period="1mo", interval=interval))
        assert len(cache.sets) == 1
        cle, ttl = cache.sets[0]
        assert "_BUCKET_" in cle.upper(), (interval, cle)
        assert ttl == CACHE_TTL[_INTRADAY_TTL_KEY], (interval, ttl)


def test_the_hourly_interval_stays_OUT_of_REBUILT_INTERVALS_with_its_REASON():
    """La source n'ajuste RIEN en horaire — ce n'est pas une omission.

    Mesuré sur RIO.L, cotée en GBp : **6 538 barres horaires dont 6 portent un
    dividende non nul**, et `auto_adjust=True` contre `False` rend **0 clôture
    différente**, écart maximal **0,000000 %** (M6.a). Il n'y a donc AUCUN défaut
    GBp ×100 à corriger en horaire, parce qu'il n'y a aucun ajustement.

    La réserve que cela ouvre est NOMMÉE dans les textes servis : l'horaire est
    un PRIX, le `1day` servi est un rendement total reconstruit, et l'écart
    MÉDIAN entre les deux monte à **4,22 %** sur BHP.AX, jusqu'à **8,93 %**
    (M4.a). Ce ne sont pas deux granularités d'une même grandeur.
    """
    assert REBUILT_INTERVALS == frozenset({"1d", "1wk", "1mo"})
    for interval in INTRADAY_BUCKET_MINUTES:
        assert interval not in REBUILT_INTERVALS
    raison = oi.__doc__ or ""
    assert "6 538" in raison
    assert "0,000000" in raison


# --- 5. la route : `_route_chain`, et `source` ne peut pas mentir -------------


class _FMP:
    def __init__(self, intraday: Any = None) -> None:
        self.intraday = intraday
        self.calls: list[tuple[str, str]] = []

    async def get_historical_chart(self, symbol: str, interval: str) -> Any:
        self.calls.append((symbol, interval))
        if isinstance(self.intraday, Exception):
            raise self.intraday
        return self.intraday

    async def get_historical_prices(self, symbol: str) -> Any:
        raise TickerNotFoundError()


class _YF:
    def __init__(self, rows: Any = None) -> None:
        self.rows = rows
        self.calls: list[tuple[str, str, str]] = []

    async def get_history(self, symbol, period="max", interval="1d", **kwargs):
        self.calls.append((symbol, period, interval))
        if isinstance(self.rows, Exception):
            raise self.rows
        return self.rows


def _client(fmp: Any, yfsvc: Any):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.exceptions import OutOfCoverageError
    from app.main import out_of_coverage_handler
    from app.routes.ticker import router

    app = FastAPI()
    app.include_router(router)
    app.add_exception_handler(OutOfCoverageError, out_of_coverage_handler)
    app.state.fmp = fmp
    app.state.edgar = None
    app.state.yfinance = yfsvc
    app.state.twelvedata = None
    return TestClient(app)


_RANGEE = [
    {"Datetime": "2026-10-16T14:30:00-04:00", "Open": 1.0, "Close": 1.5, "Volume": 10}
]


@pytest.mark.parametrize("timeframe,interval", [("1hour", "1h"), ("4hour", "4h")])
def test_the_intraday_route_now_serves_YFINANCE_and_carries_its_BLOCK(
    timeframe: str, interval: str
):
    """Le défaut du lot : ces deux timeframes ne servaient RIEN en production."""
    fmp = _FMP(intraday=TickerNotFoundError())
    yfsvc = _YF(rows=_RANGEE)
    body = _client(fmp, yfsvc).get(
        f"/api/v1/ticker/mpwr/ohlcv?timeframe={timeframe}&period=1mo"
    ).json()

    assert body["source"] == "yfinance"
    assert body["data"] == _RANGEE
    assert body["symbol"] == "MPWR"
    assert body["family"] == "ohlcv"
    assert body["partial_candles"]["interval"] == interval
    assert body["partial_candles"]["rule"] == INTRADAY_BUCKET_RULE
    # yfinance est appelé EN TÊTE, et FMP n'est pas appelé du tout.
    assert yfsvc.calls == [("MPWR", "1mo", interval)]
    assert fmp.calls == []


@pytest.mark.parametrize("timeframe,interval", [("1hour", "1h"), ("4hour", "4h")])
def test_the_chain_falls_back_on_FMP_with_the_ROUTE_vocabulary(
    timeframe: str, interval: str
):
    """FMP reste en second : c'est le seul 4 h COTÉ du dépôt.

    `FMPService.get_historical_chart` refuse tout intervalle hors
    `1hour`/`4hour` : il attend le vocabulaire de la ROUTE, pas celui de
    yfinance. Lui passer `1h` casserait la jambe en silence.
    """
    bougies = [{"date": "2026-10-16 15:30:00", "open": 310.1, "close": 316.8}]
    fmp = _FMP(intraday=bougies)
    yfsvc = _YF(rows=SourceUnavailableError("yfinance", "HTTP 503"))
    body = _client(fmp, yfsvc).get(
        f"/api/v1/ticker/AAPL/ohlcv?timeframe={timeframe}"
    ).json()

    assert body["source"] == "fmp"
    assert body["data"] == bougies
    assert fmp.calls == [("AAPL", timeframe)]
    assert "partial_candles" in body


@pytest.mark.parametrize("timeframe", ["1hour", "4hour"])
def test_an_EMPTY_list_is_NEVER_served_under_a_source_name(timeframe: str):
    """`try_sources_chain` tient `result is not None` pour un succès.

    Une liste VIDE serait donc servie sous un nom de source — le défaut exact que
    `tests/test_source_never_lies.py` verrouille. Chaque jambe lève
    `DataIncompleteError` sur une liste vide, sur le modèle de `_td_series`.
    """
    body = _client(_FMP(intraday=[]), _YF(rows=[])).get(
        f"/api/v1/ticker/AAPL/ohlcv?timeframe={timeframe}"
    ).json()

    assert body["source"] == "none"
    assert body["data"] == []
    # Le contrat servi aujourd'hui est INCHANGÉ : 200, data vide, source "none".
    assert body["family"] == "ohlcv"


@pytest.mark.parametrize("timeframe", ["1hour", "4hour"])
def test_both_legs_down_keeps_the_200_and_the_EMPTY_contract(timeframe: str):
    """`_route_chain` ne lève jamais : c'est ce qui conserve le contrat d'erreur."""
    reponse = _client(
        _FMP(intraday=RateLimitError("fmp")),
        _YF(rows=SourceUnavailableError("yfinance", "HTTP 503")),
    ).get(f"/api/v1/ticker/ZZZZ/ohlcv?timeframe={timeframe}")

    assert reponse.status_code == 200
    body = reponse.json()
    assert body == {
        "source": "none",
        "data": [],
        "symbol": "ZZZZ",
        "family": "ohlcv",
        "partial_candles": body["partial_candles"],
        # Ajouté par le lot « `Close` porte trois sens », sur le modèle exact de
        # `partial_candles` : un bloc DESCRIPTIF entre dans le contrat vide, le
        # contrat d'ERREUR restant 200 + `data: []` + `source: "none"`.
        "adjustment_rule": body["adjustment_rule"],
    }
    assert body["partial_candles"]["first_unavailable_reason"] == "serie_vide"
    # Aucune série n'a été servie, donc AUCUNE règle ne s'y applique — et le
    # bloc le dit au lieu d'affirmer celle de la jambe de tête.
    assert body["adjustment_rule"]["applied"] is None
    assert "aucune source" in body["adjustment_rule"]["applied_unavailable_reason"]


def test_the_intraday_timeframes_are_NOT_declared_in_ROUTING_POLICY():
    """Une politique que la route ne suit pas est le défaut d'`AUDIT_DATA.md` §4.6.

    `_route_chain` prend une liste EXPLICITE : déclarer une famille intraday que
    `try_sources_chain` ne lirait pas reproduirait exactement ce défaut. La
    famille `ohlcv` existante, elle, reste déclarée et reste suivie par `_route`
    sur `1day`.
    """
    from app.config_routing import ROUTING_POLICY
    from app.routing import _INTL_ROUTING, _US_ROUTING

    for famille in ROUTING_POLICY:
        assert "hour" not in famille, famille
        assert "intraday" not in famille, famille
    # L'ordre servi par la chaîne intraday est celui que la famille `ohlcv`
    # déclare DÉJÀ dans les plans statiques : yfinance en tête, cohérent avec
    # l'élément livré « FMP sorti de la tête des chaînes ».
    assert _US_ROUTING["ohlcv"][0] == "yfinance"
    assert _INTL_ROUTING["ohlcv"][0] == "yfinance"
    assert "fmp" in _US_ROUTING["ohlcv"]


def test_the_yfinance_vocabulary_240m_is_reachable_by_NO_path():
    """`240m` est MUET chez la source : 0 ligne, aucune levée (M3.a).

    Seule l'orthographe `4h` marche. Un chemin qui l'atteindrait servirait une
    série vide sans que rien ne le dise.
    """
    assert "240m" not in TIMEFRAME_TO_INTERVAL.values()
    assert set(TIMEFRAME_TO_INTERVAL) == {"1day", "1hour", "4hour", "1week", "1month"}
    assert TIMEFRAME_TO_INTERVAL["1hour"] == "1h"
    assert TIMEFRAME_TO_INTERVAL["4hour"] == "4h"
    assert "240m" not in INTRADAY_BUCKET_MINUTES


def test_an_unsupported_timeframe_is_still_a_400():
    assert (
        _client(_FMP(), _YF()).get("/api/v1/ticker/AAPL/ohlcv?timeframe=240m").status_code
        == 400
    )


# --- 6. les textes SERVIS, et le couplage sémantique déjà payé ---------------


def _route_timeframe_description() -> str:
    from fastapi import FastAPI

    from app.routes.ticker import router

    app = FastAPI()
    app.include_router(router)
    schema = app.openapi()
    for path, methods in schema["paths"].items():
        if not path.endswith("/ohlcv"):
            continue
        for operation in methods.values():
            for parameter in operation.get("parameters", []):
                if parameter["name"] == "timeframe":
                    return parameter.get("description", "")
    raise AssertionError("le paramètre `timeframe` n'est plus servi")


def _mcp_ohlcv() -> Any:
    from app.mcp_server import build_server

    outils = asyncio.run(build_server().list_tools())
    return [o for o in outils if o.name == "ticker_ohlcv"][0]


def test_the_two_FALSE_texts_are_corrected_IN_THIS_LOT():
    """C'est le défaut exact des deux derniers chantiers : ne pas le repayer.

    Les deux phrases devenues fausses, vérifiées dans les textes RÉELLEMENT
    servis : « `1hour` et `4hour` ne portent aucun bloc » (OpenAPI) et
    « `1hour` et `4hour` sont FMP-seul, sans repli » (MCP). La seconde devient
    fausse du SEUL fait de la jambe yfinance, bloc ou pas.
    """
    openapi = _route_timeframe_description()
    mcp = _mcp_ohlcv().description or ""

    # On épingle la forme ASSERTIVE, pas la chaîne : les deux textes CITENT la
    # phrase retirée pour dire qu'elle était fausse, et c'est la pratique du
    # dépôt (une dette qu'on ne nomme pas est une dette qu'on redécouvre). Ce
    # qui doit disparaître est l'AFFIRMATION, pas sa trace.
    assert "ne portent aucun bloc" not in openapi
    assert "NE PORTENT AUCUN BLOC" not in mcp
    assert "sont FMP-seul" not in mcp
    assert "FMP `/stable/historical-chart/...` uniquement" not in mcp
    # Et la correction est POSITIVE, pas seulement une suppression.
    assert "yfinance EN TÊTE" in mcp
    assert "portent eux aussi un bloc" in openapi
    for texte in (openapi, mcp):
        assert "1hour" in texte and "4hour" in texte


def test_the_new_texts_carry_the_FIVE_measures_the_lot_owes():
    """Un texte servi qui ne porte pas sa réserve mesurée est une promesse fausse."""
    openapi = _route_timeframe_description()
    mcp = _mcp_ohlcv().description or ""
    for texte in (openapi, mcp):
        # 1. la règle intraday et son excès BORNÉ par la durée du seau…
        assert "60 min" in texte and "240 min" in texte
        # …et par la PÉRIODE DE ROTATION en plus, sur une place dont le seau ne
        # ferme pas sur une rotation. Un texte qui s'arrêterait à « borné par la
        # durée du seau » promettrait 60 min là où la règle en nomme 90.
        assert "90 min" in texte and "270 min" in texte
        assert "PROUVABLEMENT" in texte
        for mot in ("plancher", "rotation", "09:30"):
            assert mot in texte.lower() or mot in texte, mot
        # 2. la borne de 5 mois et son pire cas en octets
        assert "5 mois" in texte and "188 099" in texte
        # 3. `max` rend MOINS que `730d` — contre-intuitif, donc écrit
        assert "730d" in texte and "3 487" in texte
        # 4. le volume nul de bord gauche, hors US, avec son taux
        assert "93,2" in texte
        # 5. l'horaire est un PRIX, le `1day` servi un rendement total
        assert "4,22" in texte
        assert MEASUREMENT_DOC in texte


def test_the_MCP_description_KEEPS_the_four_fragments_another_file_pins():
    """Couplage sémantique DÉJÀ PAYÉ (#163 / #162), vérifié ici AUSSI.

    `tests/test_mcp_ticker_tools.py` épingle quatre fragments de CETTE
    description. Les perdre en la réécrivant casserait deux tests d'un autre
    fichier — zéro fichier commun ne veut pas dire zéro couplage.
    """
    description = _mcp_ohlcv().description or ""
    for epingle in ("DÉPASSE LE PLAFOND", "period=1y", "IGNORÉ", "206 099"):
        assert epingle in description, epingle


def test_the_MCP_refusal_says_HOW_to_narrow_an_HOURLY_request():
    """Le refus doit dire COMMENT réduire, sinon l'agent ne peut que renoncer.

    L'horaire est la granularité la PLUS COURTE du catalogue : 5 mois, contre
    `1day` 3 ans, `1week` 18 ans, `1month` toute la profondeur publiée.
    """
    import inspect

    from app import mcp_tools_ticker

    source = inspect.getsource(mcp_tools_ticker)
    debut = source.index("async def ticker_ohlcv")
    corps = source[debut : source.index("@server.tool()", debut)]
    narrow = corps[corps.index("narrow_with=") :]
    assert "1hour" in narrow or "intraday" in narrow
    assert "5mo" in narrow or "5 mois" in narrow


def test_the_module_docstring_no_longer_claims_to_be_WEEKLY_AND_MONTHLY_ONLY():
    """Elle s'intitulait « Bougies hebdomadaires et mensuelles » : devenu faux."""
    titre = (oi.__doc__ or "").splitlines()[0]
    assert titre != "Bougies hebdomadaires et mensuelles : seaux, agrégation, bougie incomplète."
    for mot in ("intraday", "horaire"):
        assert mot in (oi.__doc__ or "").lower(), mot


def test_NO_shape_version_bump_is_due_and_the_absence_is_WRITTEN():
    """`/ohlcv` n'écrit dans AUCUN cache de payload — vérifié par `getsource`.

    Ce qui est caché est la SÉRIE, et son invalidation est STRUCTURELLE : la clé
    change. Personne ne doit « réparer » l'absence de bump.
    """
    import ast
    import inspect
    import textwrap

    from app.routes import ticker as route_module

    def _sans_prose(fonction) -> str:
        """Le CODE de la fonction, docstring et commentaires retirés.

        Nécessaire, et c'est une leçon d'outillage : la docstring de `get_ohlcv`
        NOMME ces quatre motifs pour dire qu'ils sont absents, donc un
        `getsource` nu les y trouverait et ce test rougirait sur son propre
        énoncé. Un compteur de motif qui attrape son propre en-tête, encore.
        """
        arbre = ast.parse(textwrap.dedent(inspect.getsource(fonction)))
        corps = arbre.body[0].body  # type: ignore[attr-defined]
        if corps and isinstance(corps[0], ast.Expr) and isinstance(
            corps[0].value, ast.Constant
        ):
            corps = corps[1:]
        return "\n".join(ast.unparse(noeud) for noeud in corps)

    for fonction in (route_module.get_ohlcv, route_module._route, route_module._route_chain):
        source = _sans_prose(fonction)
        for motif in ("cache.get", "cache.set", "build_key", "SHAPE_VERSION"):
            assert motif not in source, (fonction.__name__, motif)
    assert YFinanceService._ADJUSTED_HISTORY_CACHE_VERSION == "v2"


def test_this_lot_adds_NO_MCP_tool():
    """Et aucun compteur GLOBAL n'est épinglé ici : il mesure les autres chantiers."""
    from mcp.server.fastmcp import FastMCP

    from app.mcp_tools_ticker import register

    serveur = FastMCP("test")
    register(serveur)
    noms = {t.name for t in asyncio.run(serveur.list_tools())}
    assert "ticker_ohlcv" in noms
    intraday = sorted(n for n in noms if "hour" in n.lower() or "intraday" in n.lower())
    # `ticker_intraday_volatility` (R48-1) ne sert AUCUNE barre : un profil
    # d'une dizaine de cases calculé SUR la série que `ticker_ohlcv` sert déjà.
    # La garde vise un second outil de SÉRIE horaire, et elle le vise toujours.
    assert intraday == ["ticker_intraday_volatility"], intraday


# --- 7. la BORNE DE 5 MOIS, revérifiée AVEC le bloc de CE lot ----------------


def _octets(payload: Any) -> int:
    """Octets du corps `JSONResponse`, comme `relay_get` les compte.

    `ensure_ascii=False`, `separators=(",", ":")`, UTF-8 — la forme que
    l'encodeur de FastAPI emploie, contrôlée par la sonde contre les octets
    RÉELLEMENT servis par la route (M2.a : 2/2 identiques).
    """
    return len(
        json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    )


def _cout_du_bloc(interval: str, decalage: str, *, en_cours: bool) -> int:
    """Octets que le bloc ajoute au payload, à état de barre CHOISI.

    L'horloge est calculée DEPUIS la ligne et non posée en absolu : à un même
    instant UTC, un décalage `+09:00` et un décalage `-04:00` ne mettent pas la
    même barre en cours, et comparer leurs tailles mesurerait alors l'état de la
    barre au lieu du décalage. Le piège a été payé : la première écriture de ce
    test comparait 1 040 et 1 190 octets en croyant comparer deux fuseaux.
    """
    enveloppe = {
        "source": "yfinance",
        "data": [],
        "symbol": "AIXA.DE",
        "family": "ohlcv",
    }
    lignes = _intraday_rows(["2026-10-16T14:30:00"], decalage=decalage)
    debut = datetime.fromisoformat(str(lignes[-1]["Datetime"]))
    decalage_horloge = timedelta(minutes=10 if en_cours else 600)
    bloc = partial_candles(
        lignes,
        interval,
        window_start=None,
        now=(debut + decalage_horloge).astimezone(UTC),
    )
    return _octets({**enveloppe, "partial_candles": bloc}) - _octets(enveloppe)


#: Le coût du bloc de CE lot, pire cas mesuré sur 12 combinaisons (2
#: intervalles × 3 décalages × barre en cours / close). Le bloc de la sonde en
#: faisait 610 ; celui-ci est plus LOURD parce que sa règle porte sa prémisse
#: chiffrée, et ce surcoût est une donnée du lot, pas un détail.
COUT_DU_BLOC_PIRE_CAS = 1918


def test_the_FIVE_MONTH_bound_still_holds_WITH_the_block_OF_THIS_LOT():
    """Mesuré, pas déduit — et la mesure corrige une LECTURE du cadrage.

    Le cadrage demandait de vérifier « 188 099 + 610 = 188 709 ? ». Les
    **188 099 octets** d'AIXA.DE sur 5 mois sont déjà les octets **AVEC** le
    bloc : le tableau de M2.d s'intitule « Octets avec le bloc », et
    188 099 / 204 800 = 91,8 %, le pourcentage que le document annonce. Ajouter
    610 une seconde fois serait un double comptage.

    Ce qu'il FALLAIT revérifier est autre chose, et la mesure est moins
    confortable : le bloc de CE lot ne porte plus le texte de la sonde. Sa règle
    est plus longue — elle porte sa prémisse chiffrée ET, depuis le correctif du
    plancher, la raison pour laquelle le verdict ne se prend pas sur l'instant
    de lecture — donc il pèse **1 918 octets au pire** et non 610, soit
    **3,1 fois** le bloc de la sonde. La revérification retranche l'ancien bloc
    et ajoute le nouveau.
    """
    pire_bloc = max(
        _cout_du_bloc(interval, decalage, en_cours=en_cours)
        for interval in ("1h", "4h")
        for decalage in ("-04:00", "+09:00", "+01:00")
        for en_cours in (True, False)
    )
    assert pire_bloc == COUT_DU_BLOC_PIRE_CAS, pire_bloc

    serie_seule = AIXA_5MO_AVEC_BLOC - BLOC_DE_LA_SONDE
    pire_cas = serie_seule + pire_bloc
    assert pire_cas == 189_407, pire_cas
    assert pire_cas < PAYLOAD_LIMIT_BYTES, (pire_cas, PAYLOAD_LIMIT_BYTES)
    # La marge est MESURÉE et rapportée, pas supposée confortable : 16 120
    # octets, soit 7,9 % du plafond. 5 mois reste la borne.
    assert PAYLOAD_LIMIT_BYTES - pire_cas == 15_393
    # Et `6mo` échoue TOUJOURS — le bloc plus lourd ne déplace pas la borne dans
    # l'autre sens non plus.
    assert 220_243 - BLOC_DE_LA_SONDE + pire_bloc > PAYLOAD_LIMIT_BYTES


def test_the_block_cost_does_not_depend_on_the_SERIES():
    """La sonde mesurait 610 octets, CONSTANTS sur ses 18 lignes.

    Cette constance est ce qui rend la borne en octets calculable : si le bloc
    grossissait avec la série, la borne dépendrait du contenu. Elle doit tenir
    pour un intervalle et un état donnés — pas ENTRE intervalles, qui ont deux
    libellés de seau, ni entre « en cours » et « close », le second ne portant
    pas de sous-objet `last`.
    """
    for interval in ("1h", "4h"):
        for en_cours in (True, False):
            couts = {
                _cout_du_bloc(interval, decalage, en_cours=en_cours)
                for decalage in ("-04:00", "+09:00", "+01:00")
            }
            assert len(couts) == 1, (interval, en_cours, couts)
    # Et le bloc reste LOURD mais borné : 1 918 octets au pire, contre 610 pour
    # la sonde et 659 pour celui de #166. **C'est le poste le plus coûteux du
    # lot en octets**, et il ne doit pas continuer de grossir : à ce rythme il
    # mangerait la marge de 15 393 octets qui reste sous le plafond.
    assert COUT_DU_BLOC_PIRE_CAS < 2500


# --- 8. le document de mesure et la sonde existent et se nomment -------------


def test_the_measurement_document_and_its_probe_exist_and_name_each_other():
    """Aucun chiffre servi par ce lot ne vit sans sa mesure commitée."""
    doc = REPO_ROOT / MEASUREMENT_DOC
    assert doc.exists(), MEASUREMENT_DOC
    assert (REPO_ROOT / PROBE).exists(), PROBE
    texte = doc.read_text(encoding="utf-8")
    assert PROBE in texte
    # Les chiffres que ce lot SERT, un par un, LITTÉRALEMENT dans le document.
    for figure in ("188 099", "220 243", "3 487", "5 082", "27 582", "93,2", "4,22", "6 538"):
        normalise = figure.replace(" ", " ").replace(" ", " ")
        assert figure in texte or normalise in texte.replace(" ", " ").replace(
            " ", " "
        ), figure


def test_no_figure_of_the_served_intraday_text_escapes_the_document():
    """Même intention que `test_every_bound_SERVED_has_its_MEASUREMENT`.

    Les nombres sont EXTRAITS par expression régulière des textes réellement
    servis, et aucun n'est listé ici : ajouter « jusqu'à 9 mois » sans l'avoir
    mesuré casse ce test.
    """
    octets = re.compile(r"\d+(?:[   ]\d{3})*[   ]?octets")
    mesure = (REPO_ROOT / MEASUREMENT_DOC).read_text(encoding="utf-8")
    hebdo = (REPO_ROOT / "docs/phase0/ohlcv-weekly-monthly.md").read_text(
        encoding="utf-8"
    )
    # Les espaces de TOUTE nature sont ramenées à une espace simple : les deux
    # documents coupent leurs lignes au milieu d'un nombre (« pire cas 188 099\n
    # octets »), et une normalisation qui ne traiterait que l'insécable
    # laisserait croire que le chiffre est absent.
    def _plat(texte: str) -> str:
        return re.sub(r"\s+", " ", texte.replace(" ", " ").replace(" ", " "))

    corpus = _plat(mesure + hebdo)

    # Le PÉRIMÈTRE est celui du lot, et il est borné par des marqueurs, comme
    # celui de `test_every_bound_SERVED_has_its_MEASUREMENT`. Prendre la
    # description MCP entière y ferait entrer « 206 099 octets », un chiffre du
    # 2026-08-20 qu'un autre test épingle et dont la mesure vit dans sa PR :
    # un test qui exige la mesure des chiffres d'un AUTRE chantier mesure le
    # travail des autres, exactement comme un compteur global d'outils.
    mcp = _mcp_ohlcv().description or ""
    debut = mcp.index("LES BOUGIES INTRADAY")
    docstring = oi.__doc__ or ""
    textes = {
        "OpenAPI": _route_timeframe_description(),
        "MCP": mcp[debut : mcp.index("FIN DU BLOC INTRADAY")],
        # Le §3 seul, pour la même raison : les §1 et §2 servent des
        # pourcentages d'autres chantiers, et l'un d'eux (« 298,55 % »,
        # `auto_adjust` hebdomadaire) est ABSENT de son propre document de
        # mesure. C'est un échappement RÉEL de la règle du dépôt, antérieur à ce
        # lot, et il est signalé plutôt que corrigé ici : le fermer demanderait
        # de toucher le document hebdomadaire, hors périmètre.
        "docstring du module": docstring[docstring.index("## 3. L'INTRADAY") :],
    }
    #: Un pourcentage à la française, tel que ces textes le servent : « 4,22 % »,
    #: « 0,000000 % », « 0 % ». C'est la forme la plus servie par ce lot — les
    #: octets, eux, ne concernent que les deux textes d'API.
    pourcents = re.compile(r"\d+(?:,\d+)? %")

    #: Un GRAND NOMBRE à la française : « 27 582 », « 6 538 », « 477 782 ».
    #:
    #: Troisième forme, ajoutée après une vraie faute de ce lot : la docstring a
    #: servi un témoin quotidien venu du cadrage (« N clôtures sur M déplacées »)
    #: qui n'est dans AUCUN document de mesure du dépôt, et ni le motif
    #: « octets » ni le motif « % » ne le voyaient.
    #:
    #: **ET CETTE FORME-LÀ NE L'AURAIT PAS VU NON PLUS — contre-vérifié.** Les
    #: deux nombres en cause tiennent sur trois chiffres, donc sans séparateur
    #: de milliers. Un entier NU n'est pas gardable par un motif : relevé sur
    #: les trois textes servis, il y en a 28 (`0`, `1`, `30`, `166`…) et ils se
    #: trouvent TOUS par hasard dans `docs/phase0/`, ce qui rendrait la garde
    #: verte sans rien prouver. Ce qui a attrapé la faute est la RELECTURE, pas
    #: un motif, et la seule garde réelle reste la revue des chiffres servis.
    #: Ce test couvre donc les trois formes gardables et **pas davantage** —
    #: c'est dit ici pour que personne ne lui prête une portée qu'il n'a pas.
    grands_nombres = re.compile(r"\d+ \d{3}(?![\d\-/])")

    for ou, texte in textes.items():
        plat = _plat(texte)
        trouves = set(pourcents.findall(plat)) | set(grands_nombres.findall(plat))
        if ou != "docstring du module":
            # Les bornes en octets sont une affaire de TRANSPORT : elles vivent
            # dans les deux textes d'API, pas dans la docstring d'un module de
            # logique pure, qui n'en sert aucune et n'a pas à en inventer.
            en_octets = set(octets.findall(plat))
            assert en_octets, f"{ou} ne sert plus aucune borne en octets"
            trouves |= en_octets
        assert trouves, f"{ou} ne sert plus aucun chiffre mesuré"
        for figure in sorted(trouves):
            assert _plat(figure) in corpus, (ou, figure)
