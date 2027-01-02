"""La SÉANCE dans la clé de cache de la série historique yfinance.

Le défaut que ces tests verrouillent n'est pas une garde absente, c'est une
clé de cache INCOMPLÈTE. La clé servie valait
`yfinance:HISTORY_1Y_1D_RAW:RS` — ni date de séance, ni horloge — sous un TTL
de 86 400 s. Un défaut de cache survenu en séance y figeait donc une bougie
PARTIELLE et la servait 1 440 minutes, soit la séance du jour ET la quasi
totalité de la suivante.

Le motif correctif existe déjà quatre fois dans le dépôt — `risk.py`
(`portfolio:risk:…:{cutoff}:…`), ses deux clés de cônes et de volatilité, et
`valuation.py` via `current_session()`. Il manquait exactement là où la bougie
partielle ENTRE : au point unique où la série est mise en cache.

Décision : `docs/bougie-partielle-cache.md`.
Mesures   : `docs/phase0/bougie-partielle-cache.md`.
Sonde     : `python -m scripts.measure_history_cache_session all --out …`.

## Ce que ces tests NE prétendent pas

La clé n'empêche pas qu'une bougie partielle soit servie PENDANT sa propre
séance — une série lue à 11:00 contient la barre de 11:00, et c'est honnête.
Ce qu'elle referme est la CONTAMINATION INTER-SÉANCE : une bougie partielle
d'hier servie aujourd'hui. Mesuré sur 65 couples (profil de lecture, symbole) :
128 lectures contaminées avant, 0 après.
"""

from __future__ import annotations

import asyncio
from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pandas as pd
import pytest

from app.cache import Cache
from app.services import yfinance_service as yfs
from app.services.risk import (
    _DEFAULT_TIMEZONE,
    _MARKET_CLOSE_LOCAL,
    last_closed_session_date,
)
from app.services.yfinance_service import YFinanceService


def run(coro):
    return asyncio.run(coro)


# --- 1. La forme de la clé ---------------------------------------------------


def test_the_history_namespace_carries_the_session():
    """Sans la séance dans le namespace, rien ne peut invalider la série."""
    session = date(2026, 10, 9)
    brut = YFinanceService.history_namespace(
        "1y", "1d", auto_adjust=False, session=session
    )
    ajuste = YFinanceService.history_namespace(
        "1y", "1d", auto_adjust=True, session=session
    )
    assert "2026-10-09" in brut
    assert "2026-10-09" in ajuste
    # La clé complète, telle que Redis la verra.
    cle = Cache.build_key("yfinance", brut, "RS")
    assert "2026-10-09" in cle.split(":")[1]
    assert cle.startswith("yfinance:HISTORY_1Y_1D_RAW")
    assert cle.endswith(":RS")


def test_the_history_key_rotates_on_a_new_closed_session():
    """Même forme que `test_cache_key_rotates_on_a_new_session_and_on_a_new_position`."""
    jour = date(2026, 10, 9)

    def cle(session: date, symbole: str = "RS") -> str:
        return Cache.build_key(
            "yfinance",
            YFinanceService.history_namespace(
                "1y", "1d", auto_adjust=False, session=session
            ),
            symbole,
        )

    assert cle(jour) == cle(jour)
    assert cle(jour) != cle(jour + timedelta(days=1))
    assert cle(jour) != cle(jour, "MPWR")


def test_the_session_does_not_erase_what_the_key_already_separated():
    """`auto_adjust`, `period` et `interval` restent distinguants.

    Deux séries de contenus opposés sous une même clé se serviraient l'une pour
    l'autre selon qui a chauffé le cache en premier — c'est la raison pour
    laquelle `auto_adjust` est entré dans le namespace, et elle ne change pas.
    """
    session = date(2026, 10, 9)

    def ns(period: str, interval: str, *, auto_adjust: bool) -> str:
        return YFinanceService.history_namespace(
            period, interval, auto_adjust=auto_adjust, session=session
        )

    toutes = {
        ns("1y", "1d", auto_adjust=False),
        ns("1y", "1d", auto_adjust=True),
        ns("1y", "1wk", auto_adjust=True),
        ns("1y", "1mo", auto_adjust=True),
        ns("max", "1d", auto_adjust=True),
        ns("10y", "1d", auto_adjust=False),
    }
    assert len(toutes) == 6
    # La version de forme reste dans la seule branche ajustée.
    version = YFinanceService._ADJUSTED_HISTORY_CACHE_VERSION
    assert version in ns("1y", "1d", auto_adjust=True)
    assert version not in ns("1y", "1d", auto_adjust=False)
    assert ns("1y", "1d", auto_adjust=False).startswith("history_1y_1d_raw")


# --- 2. Le service écrit bien cette clé --------------------------------------


_COLONNES = ("Open", "High", "Low", "Close", "Adj Close", "Volume",
             "Dividends", "Stock Splits")


class _FakeTicker:
    """`yf.Ticker` rejoué : une clôture par jour, la DERNIÈRE pilotable."""

    def __init__(self, jours: list[date], clotures: list[float], calls: list) -> None:
        self._jours = jours
        self._clotures = clotures
        self._calls = calls
        self.history_metadata: dict[str, Any] = {"currency": "USD"}

    def history(self, period, interval, auto_adjust):
        self._calls.append((period, interval, auto_adjust))
        index = pd.DatetimeIndex(
            pd.to_datetime([f"{j.isoformat()}T00:00:00Z" for j in self._jours])
        ).tz_convert("America/New_York")
        index.name = "Date"
        data = {}
        for colonne in _COLONNES:
            if colonne in ("Close", "Adj Close", "Open", "High", "Low"):
                data[colonne] = list(self._clotures)
            elif colonne == "Volume":
                data[colonne] = [1000] * len(self._jours)
            else:
                data[colonne] = [0.0] * len(self._jours)
        return pd.DataFrame(data, index=index)


class _CacheMemoire:
    """Cache en mémoire qui enregistre chaque clé lue et chaque clé écrite."""

    enabled = True

    def __init__(self) -> None:
        self.store: dict[str, Any] = {}
        self.lues: list[str] = []
        self.ecrites: list[str] = []

    async def get(self, key):
        self.lues.append(key)
        return self.store.get(key)

    async def set(self, key, value, ttl):
        self.ecrites.append(key)
        self.store[key] = value


def _service(monkeypatch, cache, jours, clotures):
    calls: list = []
    monkeypatch.setattr(
        yfs.yf,
        "Ticker",
        lambda symbol, session=None: _FakeTicker(jours, clotures, calls),
    )
    # D134 : deux lignes pour un an, et les mêmes en mensuel, se liraient comme un
    # historique amputé. Ce fichier juge le CACHE ; la règle a ses propres tests
    # (`test_truncated_history.py`).
    monkeypatch.setattr(YFinanceService, "_refuse_truncated", staticmethod(lambda *a: None))
    return YFinanceService(cache=cache), calls


def _ferme(service):
    close = getattr(service, "close", None)
    if close is not None:
        run(close())


def test_get_history_keys_on_the_last_closed_session_not_on_the_wall_clock(
    monkeypatch,
):
    """La clé écrite est EXACTEMENT celle que `last_closed_session_date` dicte.

    L'horloge s'injecte : un comportement daté qui lit l'heure du système n'est
    pas testable, et ce dépôt a déjà payé ce piège (PR #145).
    """
    instant = datetime(2026, 10, 9, 10, 0, tzinfo=ZoneInfo("America/New_York"))
    monkeypatch.setattr(
        yfs, "last_closed_session_date", lambda: last_closed_session_date(instant)
    )
    attendue = last_closed_session_date(instant)
    assert attendue == date(2026, 10, 8), "10:00 ET : la séance du jour n'est pas close"

    cache = _CacheMemoire()
    service, calls = _service(
        monkeypatch, cache, [date(2026, 10, 8), date(2026, 10, 9)], [10.0, 11.0]
    )
    try:
        run(service.get_history("RS", period="1y", interval="1d", auto_adjust=False))
    finally:
        _ferme(service)

    assert cache.ecrites == [
        Cache.build_key(
            "yfinance",
            YFinanceService.history_namespace(
                "1y", "1d", auto_adjust=False, session=attendue
            ),
            "RS",
        )
    ]
    assert len(calls) == 1


def test_two_reads_in_the_same_session_share_one_entry_and_one_fetch(monkeypatch):
    """Le coût réseau ne monte pas DANS une séance : la clé ne bouge pas.

    Depuis D54-1, une entrée dont la dernière ligne est une séance encore
    ouverte vit 600 s et non 24 h (`tests/test_courbe_derniere_seance.py`) ;
    ce cache-ci ignore le TTL, il ne teste que la CLÉ.
    """
    instants = [
        datetime(2026, 10, 9, 10, 0, tzinfo=ZoneInfo("America/New_York")),
        datetime(2026, 10, 9, 15, 59, tzinfo=ZoneInfo("America/New_York")),
    ]
    horloge = {"i": 0}
    monkeypatch.setattr(
        yfs,
        "last_closed_session_date",
        lambda: last_closed_session_date(instants[horloge["i"]]),
    )
    cache = _CacheMemoire()
    service, calls = _service(
        monkeypatch, cache, [date(2026, 10, 8), date(2026, 10, 9)], [10.0, 11.0]
    )
    try:
        for i in range(2):
            horloge["i"] = i
            run(
                service.get_history(
                    "RS", period="1y", interval="1d", auto_adjust=False
                )
            )
    finally:
        _ferme(service)
    assert len(calls) == 1, "deux lectures d'une même séance = un seul fetch"
    assert len(set(cache.ecrites)) == 1


# --- 3. LE TEST QUI PROUVE LA GARDE -----------------------------------------


def test_a_partial_candle_is_never_served_during_the_NEXT_session(monkeypatch):
    """LE cas du 10/10, rejoué : une bougie partielle ne traverse pas la nuit.

    Scénario, horloge injectée de bout en bout :

    1. 09:31 ET le 2026-10-09 — un défaut de cache en pleine séance. La source
       sert la barre du 10-09 ENCORE OUVERTE, à 37,73.
    2. 10:00 ET le 2026-10-12 (lundi) — la source sert maintenant la barre du
       10-09 CLOSE, à 36,41, plus celles du week-end absentes.

    Sans la séance dans la clé, l'étape 2 relit l'entrée de l'étape 1 et sert
    37,73 pour une clôture du 10-09 — l'écart de −3,50 % réellement observé.
    Avec la séance dans la clé, la clé de l'étape 2 est NEUVE et la source est
    réinterrogée.

    Ce test ROUGIT si l'on retire la séance du namespace, et il nomme la bonne
    chose : la clôture servie.
    """
    jours = [date(2026, 10, 8), date(2026, 10, 9)]
    etat = {
        "instant": datetime(2026, 10, 9, 9, 31, tzinfo=ZoneInfo("America/New_York")),
        "derniere_cloture": 37.73,
    }
    monkeypatch.setattr(
        yfs, "last_closed_session_date", lambda: last_closed_session_date(etat["instant"])
    )
    calls: list = []
    monkeypatch.setattr(
        yfs.yf,
        "Ticker",
        lambda symbol, session=None: _FakeTicker(
            jours, [36.00, etat["derniere_cloture"]], calls
        ),
    )
    # D134 : cf. `_service`, ce fichier juge le cache.
    monkeypatch.setattr(YFinanceService, "_refuse_truncated", staticmethod(lambda *a: None))
    cache = _CacheMemoire()
    service = YFinanceService(cache=cache)
    try:
        # 1. lecture EN SÉANCE : la bougie du 10-09 est partielle.
        en_seance = run(
            service.get_history("AIXA.DE", period="1y", interval="1d", auto_adjust=False)
        )
        assert en_seance[-1]["Close"] == pytest.approx(37.73)

        # 2. la source se corrige, et trois séances ont passé.
        etat["instant"] = datetime(
            2026, 10, 12, 10, 0, tzinfo=ZoneInfo("America/New_York")
        )
        etat["derniere_cloture"] = 36.41
        apres = run(
            service.get_history("AIXA.DE", period="1y", interval="1d", auto_adjust=False)
        )
    finally:
        _ferme(service)

    assert apres[-1]["Close"] == pytest.approx(36.41), (
        "la bougie PARTIELLE du 2026-10-09 (37,73) est encore servie après la "
        "clôture de cette séance : la clé de cache ne porte pas la séance"
    )
    assert len(calls) == 2, "la clé n'a pas tourné : aucun second fetch"
    assert len(set(cache.ecrites)) == 2


def test_the_two_entries_cohabit_rather_than_overwrite_each_other(monkeypatch):
    """L'ancienne entrée survit à sa rotation, et c'est ce qui borne l'empreinte.

    Redis garde l'entrée de la séance précédente jusqu'à expiration de son TTL.
    Le pic d'entrées simultanées vaut donc 2 et jamais plus : la séance ne prend
    qu'une valeur nouvelle par jour civil et le TTL vaut exactement 24 h.
    Mesuré : 577,8 Kio -> 1 155,5 Kio au pic, sur les onze symboles servis.
    """
    etat = {"instant": datetime(2026, 10, 9, 17, 0, tzinfo=ZoneInfo("America/New_York"))}
    monkeypatch.setattr(
        yfs, "last_closed_session_date", lambda: last_closed_session_date(etat["instant"])
    )
    cache = _CacheMemoire()
    service, calls = _service(
        monkeypatch, cache, [date(2026, 10, 8), date(2026, 10, 9)], [10.0, 11.0]
    )
    try:
        run(service.get_history("RS", period="1y", interval="1d", auto_adjust=False))
        etat["instant"] = datetime(
            2026, 10, 12, 17, 0, tzinfo=ZoneInfo("America/New_York")
        )
        run(service.get_history("RS", period="1y", interval="1d", auto_adjust=False))
    finally:
        _ferme(service)
    assert len(cache.store) == 2
    assert len(calls) == 2


# --- 4. L'horloge par défaut, et ce qu'elle coûte ---------------------------


def test_the_key_rotates_exactly_once_per_CALENDAR_day_weekend_included():
    """Le coût réseau, en une ligne : la clé tourne à la cadence du TTL.

    `last_closed_session_date` est une fonction d'HORLOGE — ni calendrier de
    bourse, ni jour férié, ni week-end. Elle prend donc EXACTEMENT une valeur
    nouvelle par jour civil, samedi et dimanche compris, soit la cadence que le
    TTL de 86 400 s imposait déjà. Le nombre de fetchs ne monte pas ; c'est son
    MOMENT qui change.

    Corollaire mesuré, et contraire à l'intuition : la clé TOURNE le week-end,
    alors qu'aucune séance ne s'y clôt. Deux rotations pour zéro séance, et
    aucun surcoût puisque le TTL les faisait déjà.
    """
    tz = ZoneInfo("America/New_York")
    debut, fin = date(2026, 9, 14), date(2026, 10, 11)
    jours = (fin - debut).days + 1
    assert jours == 28 and debut.weekday() == 0 and fin.weekday() == 6

    valeurs = {
        last_closed_session_date(
            datetime.combine(debut + timedelta(days=d), time(h, 0), tzinfo=tz)
        )
        for d in range(jours)
        for h in range(24)
    }
    # Une valeur par jour civil, plus celle de la veille du premier jour.
    assert len(valeurs) == jours + 1

    # Le week-end : la clé tourne bel et bien.
    samedi = date(2026, 10, 10)
    assert samedi.weekday() == 5
    avant = last_closed_session_date(datetime.combine(samedi, time(15, 0), tzinfo=tz))
    apres = last_closed_session_date(datetime.combine(samedi, time(17, 0), tzinfo=tz))
    assert avant != apres
    assert apres == samedi, "la clé porte une date de SAMEDI, qui n'est pas une séance"


_SEANCES_MESUREES: dict[str, tuple[time, time]] = {
    # Bornes de séance, chacune MESURÉE et non supposée — cf. la table
    # `SEANCES` de `scripts/measure_history_cache_session.py` pour la
    # provenance de chaque borne (barres horaires réelles du 05 au 09/10/2026,
    # et les deux derniers prints réguliers déjà mesurés par le dépôt dans
    # `app/services/risk.py:272-276`).
    "America/New_York": (time(9, 30), time(16, 0)),
    "Europe/Berlin": (time(9, 0), time(17, 30)),
    "Asia/Tokyo": (time(9, 0), time(15, 0)),
    "Europe/London": (time(8, 0), time(16, 0)),
}


@pytest.mark.parametrize("fuseau", sorted(_SEANCES_MESUREES))
def test_every_served_market_has_its_session_inside_ONE_key_window(fuseau: str):
    """Pourquoi le défaut New York est acceptable, par la mesure.

    `get_history` ne reçoit aucun fuseau : l'exiger coûterait un `get_info`
    AVANT de regarder le cache, exactement le raccourci que
    `valuation.current_session` refuse déjà en prose. La clé prend donc
    l'horloge par défaut.

    Ce qu'il faut alors vérifier, et c'est vérifiable : chaque séance locale
    tient ENTIÈREMENT dans une seule fenêtre de validité de clé. Sans quoi un
    fetch mid-séance gèlerait une bougie partielle jusqu'à la séance SUIVANTE
    — le défaut que la clé existe pour fermer.
    """
    tz_place = ZoneInfo(fuseau)
    ouverture, cloture = _SEANCES_MESUREES[fuseau]
    for decalage in range(14):  # deux semaines, pour prendre les deux bords du WE
        jour = date(2026, 10, 5) + timedelta(days=decalage)
        rotation = _rotation(jour)
        rotation_suivante = _rotation(jour + timedelta(days=1))
        # La séance locale qui suit la rotation.
        ouvre = None
        for pas in range(3):
            candidat = datetime.combine(
                (rotation.astimezone(tz_place).date() + timedelta(days=pas)),
                ouverture,
                tzinfo=tz_place,
            )
            if candidat > rotation:
                ouvre = candidat
                break
        assert ouvre is not None
        ferme = datetime.combine(ouvre.date(), cloture, tzinfo=tz_place)
        assert rotation < ouvre, (fuseau, jour, "la rotation tombe en séance")
        assert ferme <= rotation_suivante, (
            fuseau, jour, "la séance déborde sur la fenêtre de clé suivante"
        )


def _rotation(jour: date) -> datetime:
    """L'instant où la clé prend la valeur `jour`, par BALAYAGE de la fonction."""
    tz = ZoneInfo(_DEFAULT_TIMEZONE)
    curseur = datetime.combine(jour, time(0, 0), tzinfo=tz)
    for _ in range(24 * 60 + 1):
        if last_closed_session_date(curseur) == jour:
            return curseur
        curseur += timedelta(minutes=1)
    raise AssertionError(jour)


def test_the_clock_table_is_NOT_widened_by_this_change():
    """`_MARKET_CLOSE_LOCAL` garde ses deux entrées, et l'asymétrie est nommée.

    Une place non tabulée retombe sur « hier » — plus tard, jamais faux. Et
    employée en CLÉ DE CACHE, cette prudence ne coûte aucune donnée : elle
    déplace seulement l'heure du re-téléchargement. C'est ce qui autorise cette
    PR à réutiliser la fonction là où une PR de bordure ne pourrait pas.
    """
    assert set(_MARKET_CLOSE_LOCAL) == {"America/New_York", "Europe/Berlin"}
    assert _MARKET_CLOSE_LOCAL["America/New_York"] == time(16, 0)
    assert _MARKET_CLOSE_LOCAL["Europe/Berlin"] == time(18, 0)
    assert _DEFAULT_TIMEZONE == "America/New_York"

    # Un fuseau VALIDE mais non tabulé retombe sur la veille ; un fuseau
    # INVALIDE retombe sur New York, donc sur le seuil 16:00. Le nom cassé est
    # traité MOINS prudemment que le nom correct inconnu — constaté, pas
    # corrigé : ce n'est pas le lot de cette PR.
    minuit_et_demi = datetime(
        2026, 10, 8, 23, 0, tzinfo=ZoneInfo("America/New_York")
    )
    assert last_closed_session_date(minuit_et_demi, "Asia/Tokyo") == date(2026, 10, 8)
    assert last_closed_session_date(minuit_et_demi, "Pas/Un/Fuseau") == date(2026, 10, 8)


# --- 5. Ce que la PR ne touche PAS ------------------------------------------


def test_no_TTL_and_no_SHAPE_VERSION_moves_with_this_change():
    """Aucun TTL baissé, aucune version de forme bumpée, et les deux ont une raison.

    Le TTL : il n'est PAS redondant avec la clé, il est ce qui fait vivre
    l'entrée écrite à l'heure calme jusqu'à la rotation suivante. Un TTL plus
    court la laisserait expirer EN SÉANCE, la relecture rechargerait la série
    sous la MÊME clé et y figerait la bougie partielle du jour — donc un TTL
    court réintroduirait le défaut que la clé referme.

    La version de forme : aucun payload ne change de forme. L'invalidation est
    STRUCTURELLE — toutes les anciennes entrées deviennent inatteignables dès
    le déploiement, par construction, sans attendre un TTL. C'est l'inverse du
    cas #158 -> #159, où un TEXTE avait changé sans bump et était resté sept
    jours en cache.
    """
    import re

    from app.config import CACHE_TTL
    from app.services.portfolio_service import SUMMARY_SHAPE_VERSION
    from app.services.risk import (
        PORTFOLIO_SHAPE_VERSION,
        TICKER_VOLATILITY_SHAPE_VERSION,
    )
    from app.services.watchlist import WATCHLIST_SHAPE_VERSION

    # Ce qui appartient VRAIMENT a ce chantier, et qui s'epingle donc par valeur :
    # les deux TTL que la cle protege, et la version de forme du module touche.
    assert CACHE_TTL["ohlcv_daily"] == 86400
    assert CACHE_TTL["ohlcv_periodic"] == 86400
    assert YFinanceService._ADJUSTED_HISTORY_CACHE_VERSION == "v2"

    # Les versions de forme des payloads DERIVES ne s'epinglent PAS par valeur.
    # Elles mesureraient le travail des AUTRES chantiers — exactement le defaut
    # du compteur GLOBAL d'outils MCP, et celui de `test_portfolio_dca.py:490`
    # (« elle mesurait le NUMERO au lieu de l'intention »). Cette version-ci a
    # d'ailleurs rougi le jour meme : elle epinglait `WATCHLIST_SHAPE_VERSION`
    # a « v2 », et la PR voisine du meme lot l'a portee a « v3 » — deux PR sans
    # AUCUN fichier commun, donc sans conflit git, et pourtant couplees par
    # cette assertion. Zero fichier commun ne veut pas dire zero couplage.
    derivees = {
        "PORTFOLIO_SHAPE_VERSION": PORTFOLIO_SHAPE_VERSION,
        "TICKER_VOLATILITY_SHAPE_VERSION": TICKER_VOLATILITY_SHAPE_VERSION,
        "SUMMARY_SHAPE_VERSION": SUMMARY_SHAPE_VERSION,
        "WATCHLIST_SHAPE_VERSION": WATCHLIST_SHAPE_VERSION,
    }
    for nom, valeur in derivees.items():
        assert re.fullmatch(r"v\d+", valeur), (nom, valeur)

    # L'INVARIANT qui tient a tous les numeros, et la vraie raison pour laquelle
    # ce chantier n'a bumpe aucune de ces quatre versions : le namespace de la
    # serie ne depend d'AUCUNE d'elles. Si l'une y entrait, la bumper
    # invaliderait la serie brute de tous les consommateurs sans qu'aucun
    # contenu de serie n'ait change.
    namespace = YFinanceService.history_namespace(
        "1y", "1d", auto_adjust=False, session=date(2026, 10, 9)
    )
    for nom, valeur in derivees.items():
        assert valeur not in namespace, (nom, valeur, namespace)


def test_this_change_adds_no_MCP_tool():
    """Aucun outil ajouté, donc aucun compteur ne doit bouger.

    Les compteurs épinglés mesurent le travail des AUTRES chantiers ; les
    trouver tous : `grep -rn "len(noms) ==\\|len(tools) ==\\|len(names) ==\\|
    len(set(names))" tests/`. Si l'un d'eux rougit après cette PR, c'est le
    signe qu'on a touché autre chose.
    """
    from mcp.server.fastmcp import FastMCP

    from app.mcp_tools_data import register as register_data
    from app.mcp_tools_data import register_discovery
    from app.mcp_tools_ticker import register as register_ticker

    serveur = FastMCP("test")
    register_ticker(serveur)
    noms_ticker = {t.name for t in asyncio.run(serveur.list_tools())}
    # Le module `data` porte DEUX fonctions d'enregistrement : en oublier une
    # rendrait ce test vert avec sept outils manquants, c'est-à-dire exactement
    # le faux vert qu'il existe pour attraper.
    serveur_data = FastMCP("test")
    register_data(serveur_data)
    register_discovery(serveur_data)
    noms_data = {t.name for t in asyncio.run(serveur_data.list_tools())}
    assert len(noms_ticker) == 57  # + `ticker_fundamentals_as_of` (R121-1, lecture : filtre les companyfacts deja lus a une date, n'ecrit rien), puis `ticker_industry_reference` (R87, lecture : relit un jeu figé, n'écrit rien), puis `ticker_event_study` (R82-1, lecture : calcule sur des séries déjà servies, n'écrit rien), puis `ticker_technicals` (R32-1, lecture), puis `ticker_tear_sheet` (R31-1, lecture), puis `ticker_equity_valuation` (R36-1, lecture : calcule sur des données déjà servies, n'écrit rien), puis `ticker_also_viewed` (R37-1, lecture : relaie l'ordre de Yahoo, n'écrit rien), décidé, pas glissé, puis `ticker_comment_letters` (R39-1, lecture : relit l'index déjà caché, n'écrit rien), puis `ticker_off_exchange_volume` (R41-1, lecture : relaie FINRA, n'écrit rien), puis `ticker_intraday_volatility` (R48-1, lecture : calcule sur la série horaire déjà servie, n'écrit rien), puis `ticker_earnings_documents` (13-2b, lecture : relaie le texte d'un dépôt SEC, n'écrit rien), puis `ticker_islamic_funds` (R14-1, lecture : relaie les N-PORT de la SEC, n'écrit rien), puis `ticker_presented_statements` (R34-1b, lecture : relit le jeu reconstruit, n'écrit rien), puis `ticker_fails_to_deliver` (R40-1b, lecture : relit le jeu reconstruit, n'écrit rien), puis `ticker_revenue_segments` (R35-1b, lecture : relit le jeu reconstruit, n'écrit rien), puis `ticker_tenk_sections` (R47-1b, lecture : relit le jeu reconstruit, n'écrit rien) , puis `ticker_short_volume` (Parallèle P7, lecture : relaie le volume short quotidien de FINRA, n'écrit rien), puis `markets_esef_filings`, `markets_esef_coverage` et `ticker_esef_filings` (R91, lecture : relaient l'index public de filings.xbrl.org et une couverture mesuree, n'ecrivent rien), puis `ticker_shariah_ratios` (3-1b, lecture : relaie les ratios MSCI et S&P calcules sur les etats Yahoo, n'ecrit rien)
    assert len(noms_data) == 116  # + `markets_commodity_curve` (R171, lecture : relit la table de la courbe des echeances, n'ecrit rien), puis + `commodities_usgs_minerals` (R162, lecture : relit les tables des metaux de l'USGS, n'ecrit rien), puis + `commodities_faostat_production` (R154, lecture : relit le panel FAOSTAT de production, n'ecrit rien), puis + `commodities_fao_food_prices` (R152, lecture : relit les tables de l'indice FAO des prix alimentaires, n'ecrit rien), puis + `macro_climate_oni` (R151, lecture : relit les tables des indices El Nino de la NOAA, n'ecrit rien), puis + `macro_states_petroleum_gas` (R149-5d, lecture : relit un fichier versionne, la photo de 2021 du Factbook de la CIA, n'ecrit rien), puis + `macro_states_coal` (R149-5b, lecture : relit les tables des reserves de charbon de l'EIA, n'ecrit rien), puis + `macro_states_spending` (R149-3, lecture : relit les tables FMI des dépenses par fonction des États, n'écrit rien), puis + `macro_states_reserves` (R149-2, lecture : relit les tables FMI des réserves et de l'or des États, n'écrit rien), puis + `macro_states_fiscal` (R149-1, lecture : relit les tables FMI du budget et de la dette des États, n'écrit rien), puis `universe_returns` (R119-2, lecture : relit l'entrepôt de prix, n'écrit rien), puis `macro_eu_curve_detail` (R89-5c, lecture : calcule sur les séries BCE, n'écrit rien), puis `macro_us_series_detail` (R89-4b, lecture : calcule sur les séries FRED, n'écrit rien), puis `markets_offexchange_short_share` (R72-2b, lecture : relit le jeu du soir, n'écrit rien), puis `markets_commodity_detail` (R89-3b, lecture : calcule sur les contrats Yahoo et le classeur de la Banque mondiale, n'écrit rien), puis `markets_forex_detail` (R89-2d, lecture : calcule sur les fixings BCE, n'écrit rien), puis `markets_industry_recessions` (R82-3, lecture : calcule sur les fichiers de French et USREC, n'écrit rien), puis `markets_sector_detail` (R79), `portfolio_capital_gains` (29-1, lecture), + `portfolio_dividends_by_country` (28-1, lecture : relit le carnet et les profils, n'écrit rien), puis `macro_us_gdpnow` (R24-1b, lecture), décidé, pas glissé, puis `macro_primary_dealers` (R55-1, lecture : relaie la NY Fed, n'écrit rien), puis `markets_splits_calendar` (R57-1, lecture : relaie le calendrier de Yahoo, n'écrit rien), puis `macro_chokepoints` et `macro_port_traffic` (R60-1, lecture : relaient le FMI PortWatch, n'écrivent rien), puis `macro_us_revisions` (R61-1, lecture : relaie les millésimes FRED, n'écrit rien), puis `macro_fed_holdings` (R59-1, lecture : relaie la NY Fed, n'écrit rien), puis `macro_fomc_meetings` et `macro_fomc_documents` (R63-1, lecture : relaient le site de la Fed, n'écrivent rien), puis `goal_simulator` (R64-1, lecture : calcul pur sur des montants saisis, n'écrit rien), puis `markets_sessions` (F11-1, lecture : calcul local sur un calendrier publié, n'écrit rien), puis `markets_sector_performance` (F12-1, lecture : relaie les séries Yahoo déjà servies, n'écrit rien), puis `portfolio_dca_projection` (R50-2, lecture : calcule sur la série déjà servie par portfolio_risk, n'écrit rien), puis `portfolio_halal_etf_costs` (R52-1, lecture : relaie les N-CSR de la SEC, n'écrit rien), puis `portfolio_missing_dividends` (26-3, lecture : relit le carnet et Yahoo, n'écrit rien), puis `portfolio_tax_sheet` (27-1, lecture : cite des textes et date des échéances, n'écrit rien), puis `macro_us_search` (R27-1, lecture : relaie la recherche FRED, n'écrit rien), puis `commodities_pink_sheet`, `commodities_pink_sheet_definitions` et `commodities_pink_sheet_series` (Parallele P14, lecture : relaient le classeur public de la Banque mondiale, n'ecrivent rien), puis `research_signals` et `research_signal` (Parallele P18, lecture : relaient le catalogue CC BY-4.0 des signaux de la litterature, n'ecrivent rien), puis `short_positions_intl` (Parallele, veille des positions vendeuses hors US, lecture : relaie les registres de la FCA et du Finanstilsynet, n'ecrit rien), puis `macro_geopolitical_risk` (R69-1, lecture : relaie les fichiers publics des auteurs, n'ecrit rien), puis `agenda` (R71, lecture : compose six calendriers déjà servis, n'écrit rien), puis `markets_french_industries` (R92, lecture : relaie une archive mensuelle de la bibliotheque de Kenneth French, n'ecrit rien), puis `markets_esef_filings`, `markets_esef_coverage` et `ticker_esef_filings` (R91, lecture : relaient l'index public de filings.xbrl.org et une couverture mesuree, n'ecrivent rien), puis `markets_index_detail` (R89-1c, lecture : calcule sur la serie quotidienne deja servie par markets_indices, n'ecrit rien), puis `portfolio_close_check` (20-2, lecture : confronte les clôtures servies à TwelveData, n'écrit rien)
