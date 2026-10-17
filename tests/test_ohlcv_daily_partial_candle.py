"""`/ohlcv` sur le timeframe PAR DÉFAUT ne nommait pas sa bougie en cours.

Mesuré le 2026-10-14 (mercredi, 17:02 à New York, séance fermée depuis 62 min) :

- `BUCKET_RULES` ne contient que `1wk` et `1mo`, et `partial_candles(rows, "1d")`
  **lève** `ValueError: intervalle sans seau : 1d`. L'absence du bloc sur `1day`
  n'était donc pas un oubli, c'était un REFUS — et il était justifié : la règle
  calendaire (« un seau est incomplet tant que sa date de fin n'est pas passée »)
  appliquée à un seau d'UN JOUR déclare la barre **complète à chaque instant de la
  séance**. Le `ValueError` tenait lieu de garde.
- Pendant ce temps le texte SERVI promettait le contraire. Dans l'OpenAPI réel, la
  description du paramètre `timeframe` — celui qui énumère les cinq intervalles —
  portait : « la dernière bougie est la période EN COURS […] le bloc
  `partial_candles` la nomme », sans aucune restriction.
- Trois intervalles sur cinq ne portaient aucun bloc : `1day`, `1hour`, `4hour`.
- Ampleur mesurée sur les vraies barres du 14/10 : l'amplitude intra-séance de la
  bougie du jour vaut de **1,80 %** (KEX) à **5,83 %** (ARDX) de sa clôture, et
  **66,40 points** sur MPWR. Un consommateur qui lit `data[-1]["Close"]` en séance
  obtient un nombre qui bougera dans cette bande avant la cloche.
- Et il y a de vrais consommateurs : le front lit cette route sur le timeframe par
  défaut en quatre endroits, dont `calculatePeriodPerformance`, qui prend
  `data[data.length - 1].close` comme **prix de fin** de chaque période affichée.

## La règle retenue, et pourquoi elle ne lit AUCUNE heure de clôture

`_MARKET_CLOSE_LOCAL` ne tabule que New York et Berlin, et le dépôt refuse
d'approximer l'heure de clôture d'une place qu'il ne connaît pas. Une règle de
séance pour `1day` semblait donc hors de portée — c'est le mur du chantier
précédent.

Elle ne l'est pas : la ligne servie porte DÉJÀ le décalage de sa place
(`2026-10-14T00:00:00-04:00`, `+09:00` sur `6525.T`, vérifié sur le payload réel),
et `_offset_suffix` dit que ce décalage est RECOPIÉ de la source, jamais recalculé.
D'où :

    date locale de la place = (maintenant UTC + décalage de la ligne).date()
    si la date de la dernière ligne == cette date  ->  bougie NOMMÉE en cours

Mesuré sur 48 instants et deux places : **ZÉRO faux négatif** — la règle ne déclare
jamais complète une barre qui bouge encore. Son coût est un excès PRUDENT de 8 h/jour
(New York) et 9 h/jour (Tokyo), entre la cloche et minuit local, c'est-à-dire la
direction que le dépôt documente déjà pour l'hebdomadaire (« un samedi la bougie de
la semaine est signalée incomplète par excès »).

Décision : `docs/ohlcv-bougie-quotidienne.md`.
Mesures : `docs/phase0/ohlcv-bougie-quotidienne.md`.
Sonde : `scripts/measure_ohlcv_daily_partial_candle.py`.
"""

from __future__ import annotations

import asyncio
from datetime import date, datetime, time, timedelta, timezone
from typing import Any

import pytest

from app.exceptions import TickerNotFoundError
from app.services.ohlcv_intervals import (
    BUCKET_RULES,
    DAILY_SESSION_RULE,
    aggregate_records,
    bucket_start,
    partial_candles,
)

UTC = timezone.utc


def _rows(dates: list[str], decalage: str = "-04:00") -> list[dict[str, Any]]:
    """Lignes à la forme que la source sert : `Date` ISO avec son décalage."""
    return [{"Date": f"{d}T00:00:00{decalage}", "Close": 1.0} for d in dates]


def _utc(moment: str) -> datetime:
    return datetime.fromisoformat(moment).astimezone(UTC)


# --- 1. le refus devient une réponse, et le refus de l'AGRÉGATION reste -------


def test_the_default_timeframe_no_longer_raises_and_gets_a_block():
    """`partial_candles(rows, "1d")` levait. Elle répond, et nomme sa règle."""
    bloc = partial_candles(
        _rows(["2026-10-13", "2026-10-14"]),
        "1d",
        window_start=None,
        now=_utc("2026-10-14T18:00:00+00:00"),
    )
    assert bloc["interval"] == "1d"
    assert bloc["unit"] == "date ISO 8601"
    assert bloc["rule"] == DAILY_SESSION_RULE
    # La forme du bloc est la MÊME que celle du chemin calendaire : un
    # consommateur lit une seule forme sous une seule clé de payload.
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


def test_the_aggregation_still_refuses_the_daily_interval_by_name():
    """Le quotidien n'a toujours AUCUN seau à agréger : ce refus-là reste.

    Nommer la bougie quotidienne en cours et agréger des bougies quotidiennes
    sont deux questions. `bucket_start` et `aggregate_records` continuent de
    lever — seule `partial_candles` a gagné une réponse.
    """
    for interval in ("1d", "1h", "3mo", ""):
        with pytest.raises(ValueError, match="intervalle sans seau"):
            aggregate_records([], interval)
        with pytest.raises(ValueError, match="intervalle sans seau"):
            bucket_start(date(2026, 10, 4), interval)


# --- 2. la règle, et le cas GRAVE qu'on cherche explicitement -----------------


def test_the_daily_bar_is_NAMED_while_the_session_runs():
    """14/10, 11:00 à New York : la barre du jour bouge, elle est nommée."""
    bloc = partial_candles(
        _rows(["2026-10-13", "2026-10-14"]),
        "1d",
        window_start=None,
        now=_utc("2026-10-14T15:00:00+00:00"),
    )
    assert bloc["last"] == {
        "date": "2026-10-14T00:00:00-04:00",
        "bucket_start": "2026-10-14",
        "bucket_end": "2026-10-14",
        "reason": "seance_de_la_place_en_cours",
    }
    assert bloc["last_unavailable_reason"] is None


def test_a_bar_from_a_previous_session_is_NOT_named():
    """Avant l'ouverture, la source sert la barre d'hier : elle est close."""
    bloc = partial_candles(
        _rows(["2026-10-12", "2026-10-13"]),
        "1d",
        window_start=None,
        now=_utc("2026-10-14T12:00:00+00:00"),  # 08:00 New York, avant la cloche
    )
    assert bloc["last"] is None
    assert bloc["last_unavailable_reason"] is None


#: Place, décalage servi, ouverture et clôture LOCALES. Ces deux heures servent
#: uniquement à JUGER la règle dans ce test ; la règle elle-même ne les lit
#: jamais, et c'est tout son intérêt.
#:
#: **SYDNEY N'EST PAS DÉCORATIVE, et sa présence est une leçon de méthode.**
#: Avec New York et Tokyo seuls, la mutation qui vide la règle de son sens —
#: comparer la date de la ligne à la date UTC au lieu de la date locale — rend
#: **ZÉRO faux négatif** : les deux séances tiennent dans une même journée UTC,
#: donc les deux dates coïncident tout du long. Ce test serait resté VERT sous
#: une mutation qui supprime exactement ce qu'il prétend protéger.
#: L'ASX ouvre à 10:00 AEDT (+11), soit 23:00 UTC la VEILLE : sa séance traverse
#: minuit UTC, et la mutation y produit **2 faux négatifs**. C'est elle qui fait
#: de ce test une garde.
PLACES = (
    ("New York", "-04:00", timedelta(hours=-4), time(9, 30), time(16, 0)),
    ("Tokyo", "+09:00", timedelta(hours=9), time(9, 0), time(15, 0)),
    ("Sydney", "+11:00", timedelta(hours=11), time(10, 0), time(16, 0)),
)


@pytest.mark.parametrize("nom,suffixe,decalage,ouverture,cloture", PLACES)
def test_ZERO_false_negative_across_a_whole_day_on_three_venues(
    nom: str, suffixe: str, decalage: timedelta, ouverture: time, cloture: time
):
    """Le seul cas GRAVE : une barre qui bouge, déclarée complète.

    On balaye les 24 h de la journée UTC par pas de 30 minutes et on cherche ce
    cas-là. L'excès inverse — une barre finale encore nommée en cours après la
    cloche — est compté et ASSERTÉ comme voulu, pas toléré en silence.
    """
    faux_negatifs: list[str] = []
    exces = 0
    for pas in range(48):
        maintenant = datetime(2026, 10, 14, tzinfo=UTC) + timedelta(minutes=30 * pas)
        local = maintenant + decalage
        # Ce que la source sert à cet instant : avant l'ouverture locale, la
        # barre du jour n'existe pas encore.
        avant_ouverture = local.time() < ouverture
        jour_servi = local.date() - timedelta(days=1) if avant_ouverture else local.date()
        bouge = (not avant_ouverture) and local.time() < cloture

        bloc = partial_candles(
            _rows([jour_servi.isoformat()], suffixe),
            "1d",
            window_start=None,
            now=maintenant,
        )
        nommee = bloc["last"] is not None
        if bouge and not nommee:
            faux_negatifs.append(
                f"{nom} {maintenant.isoformat()} (local {local.isoformat()}), "
                f"ligne {jour_servi}"
            )
        elif nommee and not bouge:
            exces += 1

    assert faux_negatifs == [], faux_negatifs
    # L'excès prudent est MESURÉ, pas subi : de la cloche à minuit local.
    attendu = {"New York": 16, "Tokyo": 18, "Sydney": 16}[nom]
    assert exces == attendu, (nom, exces, attendu)


# --- 3. ce qu'on ne sait pas, on le dit ---------------------------------------


def test_a_row_without_its_venue_offset_says_so_and_NEVER_guesses():
    """Sans décalage, la date locale de la place n'est pas calculable.

    Les chemins FMP et TwelveData de cette route peuvent servir une date nue.
    On ne retombe PAS sur UTC : ce serait inventer un fuseau, et c'est
    exactement ce que `_offset_suffix` refuse déjà de faire.
    """
    bloc = partial_candles(
        [{"Date": "2026-10-14", "Close": 1.0}],
        "1d",
        window_start=None,
        now=_utc("2026-10-14T15:00:00+00:00"),
    )
    assert bloc["last"] is None
    assert bloc["last_unavailable_reason"] == "decalage_de_place_absent_de_la_ligne"


def test_an_empty_daily_series_says_so_rather_than_claiming_completeness():
    bloc = partial_candles(
        [], "1d", window_start=None, now=_utc("2026-10-14T15:00:00+00:00")
    )
    assert bloc["last"] is None
    assert bloc["first_unavailable_reason"] == "serie_vide"


def test_the_daily_block_has_no_first_bucket_to_truncate():
    """Le bord GAUCHE n'existe pas en quotidien, et le bloc le dit.

    Une bougie hebdomadaire ou mensuelle est un AGRÉGAT que la fenêtre peut
    tronquer. Une bougie quotidienne est une séance : la fenêtre la garde ou ne
    la garde pas, elle ne la coupe pas.
    """
    bloc = partial_candles(
        _rows(["2026-10-13", "2026-10-14"]),
        "1d",
        window_start=date(2026, 10, 13),
        now=_utc("2026-10-14T15:00:00+00:00"),
    )
    assert bloc["first"] is None
    assert bloc["first_unavailable_reason"] == "quotidien_sans_seau_a_tronquer"


# --- 4. le chemin calendaire ne bouge pas ------------------------------------


@pytest.mark.parametrize("interval", ("1wk", "1mo"))
def test_the_calendar_path_is_unchanged_for_the_long_intervals(interval: str):
    """Seule une clé ADDITIVE à `null` s'ajoute ; le verdict est identique."""
    bars = _rows(["2026-10-05", "2026-10-12"])
    bloc = partial_candles(
        bars, interval, window_start=None, now=_utc("2026-10-14T12:00:00+00:00")
    )
    assert bloc["bucket"] == BUCKET_RULES[interval]
    assert "calendaire" in bloc["rule"]
    assert bloc["last"]["reason"] == "seau_calendaire_en_cours"
    assert bloc["last_unavailable_reason"] is None


# --- 5. le texte SERVI dit ce que le code fait -------------------------------


def _ohlcv_timeframe_description() -> str:
    from app.main import app

    spec = app.openapi()
    chemin = spec["paths"]["/api/v1/ticker/{symbol}/ohlcv"]["get"]
    for params in chemin["parameters"]:
        if params["name"] == "timeframe":
            return params["schema"].get("description") or params.get("description", "")
    raise AssertionError("le paramètre `timeframe` a disparu de l'OpenAPI servi")


def test_the_served_OpenAPI_names_the_daily_rule_and_ITS_OWN_scope():
    """Le texte était FAUX dans l'OpenAPI réellement servi, pas dans un commentaire.

    **Ce test épinglait en plus « ne portent aucun bloc », et cette phrase est
    tombée le 2026-10-17** : le lot intraday a mesuré la règle de seau et sert
    désormais un bloc sur `1hour` et `4hour`. Le refus d'alors était JUSTE —
    « on ne promet pas ce qu'on ne sert pas » — et l'épingler par sa phrase
    plutôt que par son intention a fait de ce test un verrou sur une absence
    temporaire. Ce qui appartient vraiment à CE chantier est la règle de SÉANCE
    du quotidien et son chiffrage : c'est cela qui reste épinglé ici, et le
    périmètre intraday est épinglé par son propre fichier.
    """
    description = _ohlcv_timeframe_description()
    assert "partial_candles" in description
    # Les cinq intervalles portent maintenant un bloc, chacun sous SA règle.
    for timeframe in ("1day", "1week", "1month", "1hour", "4hour"):
        assert timeframe in description, timeframe
    # Et ce que ce chantier-ci a mesuré est nommé, lui, par ce qu'il dit.
    assert "règle de SÉANCE" in description
    assert "minuit local" in description
    assert "8 h/jour" in description


def _mcp_ohlcv_description() -> str:
    from app.mcp_server import build_server

    outils = asyncio.run(build_server().list_tools())
    return [o for o in outils if o.name == "ticker_ohlcv"][0].description or ""


def test_the_MCP_description_names_the_daily_rule_and_KEEPS_its_pinned_measures():
    """Et elle garde les quatre mesures que d'autres tests épinglent déjà.

    `tests/test_mcp_ticker_tools.py` épingle `DÉPASSE LE PLAFOND`, `period=1y`,
    `IGNORÉ` et `206 099` dans cette même description. Réécrire le texte sans
    les garder casserait deux tests d'un autre fichier — c'est le couplage
    sémantique que ce dépôt a déjà payé une fois (#163 / #162).
    """
    description = _mcp_ohlcv_description()
    assert "partial_candles" in description
    # Ces deux-là seraient vraies AVANT le lot : elles ne testent rien seules.
    assert "1hour" in description and "4hour" in description
    # Celles-ci nomment ce que le lot ajoute, et elles seules échouent avant.
    assert "LA BOUGIE DU JOUR" in description
    assert "ZÉRO faux négatif" in description
    # `NE PORTENT AUCUN BLOC` était épinglé ici jusqu'au 2026-10-17. Le lot
    # intraday a mesuré la règle que ce texte disait non mesurée, donc la
    # phrase est tombée avec son objet. On épingle à sa place ce que ce
    # chantier-ci a réellement produit — la règle de séance et son excès —
    # parce que c'est ça qui doit survivre aux lots suivants.
    assert "règle de SÉANCE" in description or "la SÉANCE" in description
    assert "8 h/jour" in description
    for epingle in ("DÉPASSE LE PLAFOND", "period=1y", "IGNORÉ", "206 099"):
        assert epingle in description, epingle


# --- 6. la route sert le bloc, et seulement où il a du sens ------------------


class _FMPMuet:
    """FMP ne sert plus cette famille — mesuré, et c'est l'état de la prod."""

    async def get_historical_prices(self, symbol: str) -> Any:
        raise TickerNotFoundError()

    async def get_historical_chart(self, symbol: str, timeframe: str) -> Any:
        # Le chemin `1hour`/`4hour` est FMP-SEUL : muet, il rend 200 + `data: []`.
        raise TickerNotFoundError()


class _YFQuotidien:
    def __init__(self, rows: list[dict[str, Any]]) -> None:
        self._rows = rows
        self.calls: list[tuple[str, str, str]] = []

    async def get_history(self, symbol, period="max", interval="1d", **kwargs):
        self.calls.append((symbol, period, interval))
        return self._rows


def _client(yfsvc: Any):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.exceptions import OutOfCoverageError
    from app.main import out_of_coverage_handler
    from app.routes.ticker import router

    app = FastAPI()
    app.include_router(router)
    app.add_exception_handler(OutOfCoverageError, out_of_coverage_handler)
    app.state.fmp = _FMPMuet()
    app.state.edgar = None
    app.state.yfinance = yfsvc
    app.state.twelvedata = None
    return TestClient(app)


def test_the_default_timeframe_payload_CARRIES_the_block():
    """Le défaut du chantier : ce payload-là n'en portait aucun."""
    yfsvc = _YFQuotidien(_rows(["2026-10-13", "2026-10-14"]))
    body = _client(yfsvc).get("/api/v1/ticker/MPWR/ohlcv?period=1mo").json()
    assert body["family"] == "ohlcv"
    assert "partial_candles" in body
    assert body["partial_candles"]["interval"] == "1d"
    assert body["partial_candles"]["rule"] == DAILY_SESSION_RULE


def test_the_intraday_timeframes_carry_their_OWN_rule_not_the_daily_one():
    """Ce test vérifiait l'ABSENCE de bloc sur `1hour`. Elle a été comblée.

    À sa date, l'absence était un refus justifié : la règle de seau n'était pas
    mesurée. Elle l'est depuis le 2026-10-17, donc ce qui reste à protéger ici
    n'est plus l'absence mais la SÉPARATION — la règle de SÉANCE du quotidien
    ne doit jamais être servie sur un seau intraday, ni l'inverse. C'est la
    même erreur de catégorie que celle que ce chantier a fermée pour `1d`, vue
    de l'autre côté.
    """
    body = _client(_YFQuotidien(
        [{"Datetime": "2026-10-16T14:30:00-04:00", "Close": 1.0}]
    )).get("/api/v1/ticker/MPWR/ohlcv?timeframe=1hour").json()

    assert body["partial_candles"]["interval"] == "1h"
    assert body["partial_candles"]["rule"] != DAILY_SESSION_RULE
    assert body["partial_candles"]["bucket"] != BUCKET_RULES.get("1h")
    # Et réciproquement, le quotidien ne porte pas la règle de seau.
    quotidien = _client(_YFQuotidien(_rows(["2026-10-13", "2026-10-14"]))).get(
        "/api/v1/ticker/MPWR/ohlcv?period=1mo"
    ).json()
    assert quotidien["partial_candles"]["rule"] == DAILY_SESSION_RULE
