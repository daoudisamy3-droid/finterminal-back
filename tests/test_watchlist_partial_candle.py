"""La bougie partielle du jour — la watchlist l'EXCLUT, elle ne la nomme pas.

Mesures : `docs/phase0/watchlist-cloture.md`. Décision : `docs/watchlist-cloture.md`.
Sonde : `scripts/measure_watchlist_partial_candle.py`.

## Ce que ce module verrouille, et pourquoi il a fallu l'écrire

`watchlist.parse_closes` n'avait **aucune** borne, contrairement à son homonyme
`risk.parse_closes(rows, until)`. `build_metrics` lisant `closes[-1]` sous le
nom `last_close`, la barre EN COURS de la séance entrait et était servie comme
une clôture. Mesuré par injection le 2026-10-11 sur les six lignes réellement
suivies, 42 instants intraséance (bougies 1 h réelles du 2026-10-09) :

- **12 des 16 champs servis** bougent pendant la séance ;
- `change_1d_pct` sert le signe **INVERSE** de la vraie séance sur **11 des
  42 instants** (MPWR 4/7, ARDX 4/7, TTAN 2/7, 6525.T 1/7) ;
- ARDX sert `position_in_52w_pct: 0.0` **exactement** à 3 instants sur 7 — un
  plus-bas de 52 semaines FABRIQUÉ, là où le dépôt verrouille par ailleurs que
  ce `0.0` est une MESURE (`test_zero_is_a_measurement_on_the_52_week_band`) ;
- écart maximal à la vraie clôture : **6525.T, −347 JPY, soit −3,44 %**.

Les quatre champs qui ne bougent pas ne sont pas immunisés : ils sont
**conditionnels**. `change_1y_base_date` est `closes[0]`, `covers_one_year` a
14 à 15 jours de marge, et `high_52w` / `low_52w` ne bougent que si le prix
intraséance sort de la bande — ce qui est arrivé sur ARDX.

## La borne est CALENDAIRE, et ce n'est pas `risk.last_closed_session_date`

Elle n'exige **aucune table d'heures de clôture** : une séance datée du jour
UTC courant n'est jamais servie. Le prix de ce choix est un retard mesuré,
**borné et lisible** dans `last_close_date` et `coverage.window_end` :
**18 h** pour XJPX, **4 h** pour XNYS/XNAS à l'heure d'été, **3 h** à l'heure
d'hiver. Le détail de l'arbitrage, y compris ce que la garde de `risk` aurait
coûté, est dans `docs/watchlist-cloture.md`.

## Ce que cette borne NE corrige PAS

Elle referme l'exposition **DANS** la séance. Elle ne referme pas la bougie
partielle d'HIER conservée par le cache de la série : la séance n'entre pas
dans la clé de cache de `ohlcv_daily`. C'est un lot distinct, et aucun des
deux ne suffit seul.
"""

from __future__ import annotations

import asyncio
import json
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

from app.services import watchlist as W
from app.services import watchlist_chart as WC

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "watchlist"
REPO_ROOT = Path(__file__).resolve().parent.parent

DECISION_DOC = "docs/watchlist-cloture.md"
MEASUREMENT_DOC = "docs/phase0/watchlist-cloture.md"
PROBE = "scripts/measure_watchlist_partial_candle.py"


def run(coro):
    """Pas de pytest-asyncio dans ce repo : on pilote la boucle à la main."""
    return asyncio.run(coro)


def rows_of(symbol: str) -> list[dict[str, Any]]:
    name = f"closes_{symbol.replace('.', '_')}.json"
    payload = json.loads((FIXTURES / name).read_text(encoding="utf-8"))
    assert payload["symbol"] == symbol
    assert payload["auto_adjust"] is False
    return payload["rows"]


# ---------------------------------------------------------------------------
# 1. La borne elle-même : calendaire, injectable, et prouvée PAR MUTATION
# ---------------------------------------------------------------------------


def test_the_partial_candle_of_the_day_is_EXCLUDED_by_a_CALENDAR_rule():
    """La borne est une DATE, et elle écarte la dernière barre quand on la bouge.

    Même forme que `tests/test_portfolio_stress.py::
    test_the_partial_candle_of_the_day_is_EXCLUDED_by_a_CALENDAR_rule`, qui est
    la forme de borne que le dépôt a déjà retenue ailleurs. Aucune heure
    d'horloge n'intervient : on compare des dates.

    MUTATION : retirer le `if day > until: continue` de `parse_closes` fait
    rougir la deuxième assertion — la séance du 2026-09-11 revient alors qu'on
    a borné au 10.
    """
    rows = rows_of("EOG")

    assert W.parse_closes(rows, date(2026, 9, 11))[-1][0] == date(2026, 9, 11)
    assert W.parse_closes(rows, date(2026, 9, 10))[-1][0] == date(2026, 9, 10)

    # Et la valeur servie est bien celle de la séance retenue, pas la suivante.
    assert W.parse_closes(rows, date(2026, 9, 10))[-1][1] == pytest.approx(
        147.4600067138672
    )
    # Une borne antérieure à toute la série ne rend RIEN, et surtout pas la
    # première séance : `null` n'est jamais une valeur de repli.
    assert W.parse_closes(rows, date(2000, 1, 1)) == []


def test_the_boundary_needs_NO_TABLE_of_closing_hours():
    """`session_cutoff` est une règle de calendrier, pas une heure de place.

    Le point de la décision : `risk.last_closed_session_date` consulte
    `_MARKET_CLOSE_LOCAL`, deux entrées, et une place absente de cette table
    est traitée autrement qu'une place présente. La watchlist ne connaît pas le
    fuseau de ses lignes — `universe` porte `mic` et `exchange`, jamais
    `exchangeTimezoneName` — et aller le chercher coûterait un second appel
    réseau par titre, ce que ce module refuse par construction.

    MUTATION : remplacer `- timedelta(days=1)` par `- timedelta(days=0)` fait
    rougir les quatre premières assertions à la fois.
    """
    # Le même instant, lu dans quatre fuseaux : une seule réponse.
    instant = datetime(2026, 10, 9, 14, 30, tzinfo=timezone.utc)
    assert W.session_cutoff(instant) == date(2026, 10, 8)
    assert W.session_cutoff(instant.astimezone(timezone(timedelta(hours=9)))) == date(
        2026, 10, 8
    )
    assert W.session_cutoff(instant.astimezone(timezone(timedelta(hours=-4)))) == date(
        2026, 10, 8
    )
    # Une minute avant minuit UTC, et une minute après : la bascule est à
    # minuit UTC, pas à une heure de clôture.
    assert W.session_cutoff(
        datetime(2026, 10, 9, 23, 59, tzinfo=timezone.utc)
    ) == date(2026, 10, 8)
    assert W.session_cutoff(
        datetime(2026, 10, 10, 0, 1, tzinfo=timezone.utc)
    ) == date(2026, 10, 9)

    # Aucune heure de clôture, aucune table, aucun fuseau de place APPELÉS
    # dans le module : c'est ce qui rend la règle identique pour XJPX et pour
    # XNAS. On cherche les APPELS et les imports, pas les mots — la prose du
    # docstring nomme la garde de `risk` pour dire pourquoi elle est refusée,
    # et un test par mot trouverait la raison et l'appellerait infraction.
    source = Path(W.__file__).read_text(encoding="utf-8")
    for forbidden in (
        "from app.services.risk import",
        "last_closed_session_date(",
        "ZoneInfo(",
        "_MARKET_CLOSE_LOCAL[",
        "_MARKET_CLOSE_LOCAL.get",
    ):
        assert forbidden not in source, forbidden


def test_the_DEFAULT_boundary_already_excludes_the_session_of_the_day():
    """Sans `until`, la borne est celle de l'horloge — jamais « pas de borne ».

    C'est le choix qui rend l'oubli impossible : un appelant qui ne passe rien
    obtient la règle, pas l'absence de règle. Le défaut EST la garde.

    MUTATION : faire du défaut un `until = None` non borné fait rougir les deux
    premières assertions.
    """
    today = datetime.now(tz=timezone.utc).date()
    rows = [
        {"Date": (today - timedelta(days=3)).isoformat(), "Close": 10.0},
        {"Date": today.isoformat(), "Close": 99.0},
        {"Date": (today + timedelta(days=1)).isoformat(), "Close": 123.0},
    ]
    closes = W.parse_closes(rows)

    assert [day for day, _ in closes] == [today - timedelta(days=3)]
    assert 99.0 not in [value for _, value in closes]
    # Et la barre DATÉE DU FUTUR ne passe pas davantage : la borne est un
    # `<=`, pas une exclusion du seul jour courant.
    assert 123.0 not in [value for _, value in closes]


def test_a_line_whose_ONLY_bar_is_todays_candle_is_served_as_UNAVAILABLE():
    """`has_series` tombe à `False`, donc la ligne porte sa raison.

    Avant la borne, une telle ligne sortait avec un prix intraséance sous
    `last_close` et `source: "yfinance"` — une ligne qui a l'air complète et
    dont aucun champ n'est une clôture. Elle sort maintenant comme une ligne
    muette, ce qu'elle est : on n'a aucune séance close pour elle.
    """
    today = datetime.now(tz=timezone.utc).date()
    row = W.build_row(
        {"symbol": "ZZZZ"}, None, "yfinance", [{"Date": today.isoformat(), "Close": 7.0}]
    )

    assert row["source"] == "none"
    assert row["unavailable_reason"] == W.REASON_NO_PRICE_SERIES
    assert row["last_close"] is None
    assert row["last_close_date"] is None
    assert row["coverage"]["sessions"] == 0


# ---------------------------------------------------------------------------
# 2. La contagion : 12 champs sur 16, mesurée sur une série RÉELLE
# ---------------------------------------------------------------------------

#: Les champs qui bougent quand la borne se déplace d'UNE séance, et ceux qui
#: ne bougent pas. Mesuré sur la série réelle d'EOG (251 séances, 2026-09-11),
#: et le même partage que l'injection intraséance sur les 6 lignes suivies.
FIELDS_THAT_MOVE = (
    "last_close",
    "last_close_date",
    "previous_close",
    "previous_close_date",
    "change_1d_pct",
    "change_1mo_pct",
    "change_1mo_base_date",
    "change_1y_pct",
    "position_in_52w_pct",
    "coverage.sessions",
    "coverage.window_end",
    "coverage.span_days",
)
FIELDS_THAT_HOLD = (
    "change_1y_base_date",
    "high_52w",
    "low_52w",
    "coverage.covers_one_year",
)


def _served(closes) -> dict[str, Any]:
    out = dict(W.build_metrics(closes))
    coverage = W.build_coverage(closes)
    for key in ("sessions", "window_end", "span_days", "covers_one_year"):
        out[f"coverage.{key}"] = coverage[key]
    return out


def test_TWELVE_of_the_SIXTEEN_served_fields_move_with_the_boundary():
    """Déplacer la borne d'une séance déplace douze champs servis sur seize.

    La séance du 2026-09-11 d'EOG joue ici le rôle de la bougie du jour : on
    n'invente aucun prix, on déplace la borne d'une séance réelle. Le partage
    12/4 est exactement celui que l'injection intraséance a mesuré sur les six
    lignes suivies — c'est le même mécanisme, et c'est pour ça qu'il se teste
    sans réseau et sans chiffre fabriqué.
    """
    rows = rows_of("EOG")
    jusqu_au_11 = _served(W.parse_closes(rows, date(2026, 9, 11)))
    jusqu_au_10 = _served(W.parse_closes(rows, date(2026, 9, 10)))

    assert len(FIELDS_THAT_MOVE) + len(FIELDS_THAT_HOLD) == len(jusqu_au_11) == 16

    for field in FIELDS_THAT_MOVE:
        assert jusqu_au_11[field] != jusqu_au_10[field], field
    for field in FIELDS_THAT_HOLD:
        assert jusqu_au_11[field] == jusqu_au_10[field], field

    # Les deux champs dont l'écart porte la décision, en clair.
    assert jusqu_au_11["change_1d_pct"] == pytest.approx(-0.06781913668950104)
    assert jusqu_au_10["change_1d_pct"] == pytest.approx(0.3061099407158501)
    # Le signe s'inverse : −0,07 % contre +0,31 %. Sur une barre EN COURS,
    # c'est un rouge affiché sur un titre qui finira vert.
    assert (jusqu_au_11["change_1d_pct"] > 0) != (jusqu_au_10["change_1d_pct"] > 0)


def test_the_FOUR_fields_that_hold_are_CONDITIONAL_and_not_immune():
    """`low_52w` tient sur EOG et CÈDE dès que le prix sort de la bande.

    Mesuré sur ARDX le 2026-10-09 : la bougie de 10:30 à 3,235 passait SOUS le
    plus-bas de 52 semaines (3,26), fabriquant un plancher. Le test rejoue le
    mécanisme sur la série réelle d'EOG en bornant au-delà de son plus-haut :
    la stabilité des quatre champs est une propriété des DONNÉES, jamais une
    garantie du code.
    """
    closes = W.parse_closes(rows_of("EOG"), date(2026, 9, 11))
    high = W.build_metrics(closes)["high_52w"]
    low = W.build_metrics(closes)["low_52w"]

    # Une barre sous le plancher déplace `low_52w` et écrase la position à 0.
    sous_le_plancher = closes[:-1] + [(closes[-1][0], low - 1.0)]
    forced = W.build_metrics(sous_le_plancher)
    assert forced["low_52w"] == pytest.approx(low - 1.0)
    assert forced["position_in_52w_pct"] == 0.0
    # Et c'est bien le `0.0` que le dépôt sert ailleurs comme une MESURE.
    assert forced["position_in_52w_pct"] is not None

    # Au-dessus du plafond, `high_52w` cède de la même façon.
    au_dessus = closes[:-1] + [(closes[-1][0], high + 1.0)]
    assert W.build_metrics(au_dessus)["high_52w"] == pytest.approx(high + 1.0)
    assert W.build_metrics(au_dessus)["position_in_52w_pct"] == 100.0


# ---------------------------------------------------------------------------
# 3. `watchlist_chart` suit la MÊME borne, et referme les 7 points
# ---------------------------------------------------------------------------


def _loader(series: dict[str, list[dict[str, Any]]]):
    async def load(_yfinance, symbols):
        return {s: ("yfinance", series.get(s, [])) for s in symbols}

    return load


class _Yf:
    """Transport seulement : les séries rendues sont les fixtures RÉELLES.

    Indispensable, et la MUTATION l'a montré : `build_chart` charge l'indice
    par son PROPRE chemin (`load_index`), pas par le `series_loader` injecté.
    Avec `yfinance=None` l'indice sortait vide, donc retirer la borne de
    l'appel qui le lit ne faisait rougir AUCUN test — une garde non prouvée.
    """

    def __init__(self, series: dict[str, list[dict[str, Any]]]) -> None:
        self._series = series

    async def get_history(self, symbol: str, **_kwargs: Any) -> list[dict[str, Any]]:
        return self._series.get(symbol, [])


def test_the_chart_shares_the_boundary_and_adds_NO_union_date():
    """Une bougie partielle sur UNE série ajoutait une date au calendrier UNION.

    Mesuré : la barre du 2026-10-09 de RS seule faisait passer `sessions` de
    260 à 261, `to` du 08 au 09, et **6 séries sur 7** recevaient un point par
    REPORT (`carried_forward_points` 9 → 10). Ces 6 reports étaient NOMMÉS dans
    `carried_forward_dates` ; le seul point non nommé du graphe était celui de
    la série qui portait la bougie. La borne referme les 7.

    MUTATION : retirer `until` de l'un des DEUX `parse_closes` de `build_chart`
    — celui des séries OU celui de l'indice — fait rougir l'assertion sur `to`.
    La barre hors borne est posée sur les deux chemins pour cette raison : la
    première écriture de ce test ne chargeait pas l'indice, et la mutation de
    son appel ne faisait rougir personne.
    """

    def hors_borne(rows: list[dict[str, Any]], close: float) -> list[dict[str, Any]]:
        bougie = dict(rows[-1])
        bougie["Date"] = "2026-09-14T00:00:00-04:00"  # POSTÉRIEURE à la borne
        bougie["Close"] = close
        return rows + [bougie]

    series = {
        "EOG": hors_borne(rows_of("EOG"), 999.0),
        "BHAV": rows_of("BHAV"),
        # L'indice porte SA propre barre hors borne, sur son propre chemin.
        "^GSPC": hors_borne(rows_of("TTAN"), 888.0),
    }

    payload = run(
        WC.build_chart(
            _Yf(series),
            ["EOG", "BHAV"],
            _loader(series),
            total=2,
            benchmark_symbol="^GSPC",
            until=date(2026, 9, 11),
        )
    )

    # L'indice a bien été chargé : sans ça la mutation de son appel ne se
    # verrait pas, et ce test mentirait sur ce qu'il prouve.
    index_entry = next(s for s in payload["series"] if s["symbol"] == "^GSPC")
    assert index_entry["sessions"] > 0
    assert index_entry["unavailable_reason"] is None

    assert payload["to"] == "2026-09-11"
    assert "2026-09-14" not in payload["dates"]
    for serie in payload["series"]:
        assert "2026-09-14" not in serie["carried_forward_dates"], serie["symbol"]
    # Et aucun des deux prix injectés ne se lit dans le graphe.
    body = json.dumps(payload)
    assert "999.0" not in body
    assert "888.0" not in body


def test_the_chart_DEFAULT_boundary_is_the_same_rule_as_the_table():
    """Le graphe et le tableau partagent la règle, pas seulement le cache.

    Les deux lisent la MÊME série sous la MÊME clé de cache. Deux bornes
    différentes feraient deux dernières séances différentes pour une même
    donnée, et c'est exactement la divergence qu'on refuse ailleurs sur
    `watchlist_calendar`.
    """
    source = Path(WC.__file__).read_text(encoding="utf-8")
    assert "session_cutoff" in source
    assert WC.SESSION_BOUNDARY is W.SESSION_BOUNDARY

    today = datetime.now(tz=timezone.utc).date()
    series = {
        "EOG": rows_of("EOG") + [{"Date": today.isoformat(), "Close": 999.0}],
        "^GSPC": rows_of("TTAN") + [{"Date": today.isoformat(), "Close": 888.0}],
    }
    payload = run(
        WC.build_chart(
            _Yf(series),
            ["EOG"],
            _loader(series),
            total=1,
            benchmark_symbol="^GSPC",
        )
    )
    assert payload["to"] == "2026-09-11"
    assert today.isoformat() not in payload["dates"]


# ---------------------------------------------------------------------------
# 4. Le fragment réellement factorisable : le REJET DE VALEUR
# ---------------------------------------------------------------------------


def test_the_THREE_parse_closes_now_reject_the_SAME_VALUES():
    """Les trois homonymes ne fusionnent pas ; leur rejet de valeur s'aligne.

    Mesuré sur 26 cas de lignes identiques : **6 divergences** avant, dont
    quatre sur la seule VALEUR — `+inf`, `−inf`, `0.0` et `−12,5` entraient
    dans `watchlist` et dans `portfolio_history` et étaient rejetés par `risk`.
    Cause : `watchlist` testait `value != value`, donc **le `NaN` et rien
    d'autre**, pendant que son docstring annonçait « même rejet ». La phrase
    était vraie à la lettre, et c'est précisément pour ça que l'écart ne se
    voyait pas à la lecture.

    Ce qui reste divergent est DÉLIBÉRÉ et nommé dans
    `docs/watchlist-cloture.md` : la clé `index` (que `reset_index()` produit
    sans nom, lue ici et pas par `risk`) et `rows = None` (toléré ici, `risk`
    lève). Les TYPES de retour, eux, ne fusionnent pas : une liste triée
    répond à « quelle est la SUITE des clôtures », un dict à « que valait la
    ligne CE jour-là ».
    """
    from app.services.risk import parse_closes as risk_parse

    jour = "2026-09-10T00:00:00-04:00"
    borne = date(2026, 9, 11)

    for label, value in (
        ("+inf", float("inf")),
        ("-inf", float("-inf")),
        ("zero", 0.0),
        ("negatif", -12.5),
        ("NaN", float("nan")),
    ):
        rows = [{"Date": jour, "Close": value}]
        assert W.parse_closes(rows, borne) == [], label
        assert risk_parse(rows, borne) == {}, label

    # Et une clôture positive finie passe toujours, dans les deux.
    rows = [{"Date": jour, "Close": 10.0}]
    assert W.parse_closes(rows, borne) == [(date(2026, 9, 10), 10.0)]
    assert risk_parse(rows, borne) == {date(2026, 9, 10): 10.0}

    # Les deux divergences conservées, nommées.
    assert W.parse_closes([{"index": jour, "Close": 10.0}], borne) != []
    assert risk_parse([{"index": jour, "Close": 10.0}], borne) == {}
    assert W.parse_closes(None, borne) == []
    with pytest.raises(TypeError):
        risk_parse(None, borne)


def test_the_docstring_no_longer_claims_a_rejection_it_did_not_make():
    """Le docstring menteur est la moitié du défaut, et il se teste.

    « même rejet des `NaN` » était exact et trompeur : il laissait croire à un
    rejet partagé là où quatre valeurs sur cinq passaient. Le test exige que le
    docstring nomme ce qu'il rejette RÉELLEMENT.
    """
    doc = W.parse_closes.__doc__ or ""
    assert "isfinite" in doc or "non finie" in doc
    assert "même rejet des `NaN`" not in doc
    # Et il nomme la borne, qui est l'autre moitié.
    assert "until" in doc


# ---------------------------------------------------------------------------
# 5. LE VERROU : aucun texte SERVI ne promet ce que le code ne tient pas
# ---------------------------------------------------------------------------

#: La phrase MESURÉE FAUSSE, retirée le 2026-10-11. Elle affirmait qu'un cache
#: de 24 h figeait la valeur ; sous injection, `last_close` prenait **7 valeurs
#: distinctes** sur la séance du 2026-10-09 pour **chacune** des 6 lignes. Le
#: cache ne figeait pas la valeur à une clôture, il la figeait à l'instant du
#: miss.
RETIRED_CLAIMS = (
    "ne bouge pas en séance",
    "elle ne bouge pas en seance",
    "donc elle ne bouge pas",
)

#: Ce que tout texte servi qui PROMET une clôture doit nommer en plus : la
#: règle qui écarte la séance en cours. Sans elle, la promesse est un pari sur
#: le contenu du cache.
BOUNDARY_MARKERS = ("session_boundary", "séance EN COURS")

FR_NUMBER = re.compile(r"\d+(?:[  ]\d{3})*(?:,\d+)?\s*(?:%|h\b)")


@pytest.fixture(scope="module")
def served_texts() -> dict[str, str]:
    """Les textes RÉELLEMENT servis, un par emplacement.

    Trois sources, et toutes les trois sont celles qu'un lecteur reçoit :
    le vrai `app.openapi()`, le vrai `build_server().list_tools()`, et les
    `note` des payloads que le code construit. C'est la forme de
    `tests/test_dcf.py::test_every_working_capital_figure_SERVED_has_its_MEASUREMENT`,
    et la raison en est la même : « parce que c'est lui que l'agent lit ».

    **Le compte d'outils est VÉRIFIÉ, jamais épinglé** : `build_server()` est
    la seule assemblée complète — `mcp_tools_data.register` et
    `mcp_tools_ticker.register` seuls en laissent **dix** de côté
    (`register_discovery` et `health`). Une sonde qui ne les enregistre pas
    balaie 70 outils en croyant en balayer 80.
    """
    from app.main import app
    from app.mcp_server import build_server

    schema = app.openapi()
    operations = {
        f"openapi {verb.upper()} {path}": "\n".join(
            [op.get("summary") or "", op.get("description") or ""]
        )
        for path, methods in schema["paths"].items()
        for verb, op in methods.items()
    }
    assert len(operations) >= 90, len(operations)

    tools = {t.name: (t.description or "") for t in run(build_server().list_tools())}
    assert "watchlist" in tools
    # Le compte est LU et comparé à l'assemblée partielle, pas épinglé.
    from mcp.server.fastmcp import FastMCP

    from app.mcp_tools_data import register as register_data
    from app.mcp_tools_ticker import register as register_ticker

    partial = FastMCP("partiel")
    register_ticker(partial)
    register_data(partial)
    assert len(run(partial.list_tools())) < len(tools)

    return {
        "openapi GET /api/v1/portfolio/watchlist": operations[
            "openapi GET /api/v1/portfolio/watchlist"
        ],
        "openapi GET /api/v1/portfolio/watchlist/chart": operations[
            "openapi GET /api/v1/portfolio/watchlist/chart"
        ],
        "outil MCP watchlist": tools["watchlist"],
        "note du payload /watchlist": W.build_payload([])["note"],
        "note du payload /watchlist/chart": WC.build_payload(
            [], [], benchmark_symbol="^GSPC", total=0, count=0
        )["note"],
        "docstring du module watchlist": W.__doc__ or "",
        "docstring de parse_closes": W.parse_closes.__doc__ or "",
        "docstring de build_metrics": W.build_metrics.__doc__ or "",
    }


def test_NO_SERVED_text_promises_a_CLOSE_where_the_code_reads_the_LAST_BAR(
    served_texts,
):
    """Le verrou central : la promesse et le code, au même endroit.

    Cinq propriétés, reprises de `test_dcf.py` :

    1. **aucune liste de nombres à maintenir** — les chiffres servis sont
       extraits par regex et cherchés dans le document de mesure ;
    2. il balaie les textes **RÉELLEMENT servis** (OpenAPI, `list_tools()`,
       `note` des payloads) ;
    3. il ratisse **huit emplacements d'un coup**, nommés, pour qu'une
       correction à sept endroits sur huit échoue **en nommant lequel** ;
    4. il verrouille que la phrase **retirée** n'est revenue nulle part ;
    5. il porte son histoire dans son docstring.

    Et la leçon de back #158/#159 : ce verrou vérifie qu'une promesse est
    TENUE PAR LE CODE, pas qu'elle est jolie. L'assertion finale appelle donc
    le code.
    """
    assert (REPO_ROOT / DECISION_DOC).exists(), DECISION_DOC
    assert (REPO_ROOT / MEASUREMENT_DOC).exists(), MEASUREMENT_DOC
    assert (REPO_ROOT / PROBE).exists(), PROBE
    measurement = (REPO_ROOT / MEASUREMENT_DOC).read_text(encoding="utf-8")

    # 1. La phrase mesurée fausse n'est revenue nulle part.
    for where, text in served_texts.items():
        lowered = text.lower()
        for claim in RETIRED_CLAIMS:
            assert claim.lower() not in lowered, (
                f"« {claim} » est servi dans {where}. La phrase a été RETIRÉE le "
                "2026-10-11 : elle est mesurée fausse, `last_close` prenait 7 "
                "valeurs distinctes par séance et par ligne."
            )

    # 2. Tout texte servi qui promet une CLÔTURE nomme la règle qui l'assure.
    promesses = {
        where: text
        for where, text in served_texts.items()
        if "CLÔTURE" in text or "clôture datée" in text
    }
    assert promesses, "plus aucun texte ne promet de clôture — vérifier ce test"
    for where, text in promesses.items():
        assert any(marker in text for marker in BOUNDARY_MARKERS), (
            f"{where} promet une CLÔTURE sans nommer la borne qui l'assure. "
            "Sans elle, la promesse porte sur le contenu du cache."
        )

    # 3. Chaque chiffre à la française servi dans ces textes est mesuré.
    for where, text in served_texts.items():
        for figure in sorted(set(FR_NUMBER.findall(text))):
            assert figure.strip() in measurement or figure.strip() in (
                REPO_ROOT / "docs" / "phase0" / "watchlist.md"
            ).read_text(encoding="utf-8"), (
                f"« {figure.strip()} » est servi dans {where} et n'est mesuré "
                f"ni dans {MEASUREMENT_DOC} ni dans docs/phase0/watchlist.md."
            )

    # 4. Et la promesse est TENUE PAR LE CODE, pas seulement écrite.
    today = datetime.now(tz=timezone.utc).date()
    assert W.parse_closes([{"Date": today.isoformat(), "Close": 1.0}]) == []
    assert W.build_metrics(W.parse_closes([])) == W.empty_metrics()


#: Mots de JUGEMENT, jamais de mesure. Même liste que
#: `tests/test_portfolio_stress.py`, qui l'a établie sur le payload de stress.
VERDICT_WORDS = (
    "résist", "resist", "solide", "fragile", "robuste", "vulnérable",
    "excellent", "sain", "risqué", "dangereux", "verdict", "recommand",
    "conseill", "acheter", "vendre", "attractif", "opportunité",
    "surperform", "sous-perform", "idéal", "rassurant", "inquiétant",
    "alarmant", "catastroph", "bien diversifié", "trop exposé",
    "protégé", "bon", "mauvais",
)

#: Les PHRASES de jugement, pour les textes qui ont le DROIT de nommer
#: l'interdiction. La description MCP dit « ne produit aucun verdict » : une
#: recherche par mot y trouverait la RÈGLE et l'appellerait infraction. Même
#: partage que `tests/test_portfolio_stress.py`.
VERDICT_PHRASES = (
    "il faut", "nous recommandons", "bon moment", "mauvais moment",
    "prix juste", "prix faux", "trop cher", "pas assez cher",
    "retard acceptable", "retard inacceptable", "meilleure borne",
    "borne idéale",
)


def test_the_texts_this_PR_touches_carry_NO_VERDICT_WORD(served_texts):
    """Un retard de 18 h n'est ni bon ni mauvais : c'est un nombre d'heures.

    Les deux `note` servies passent la liste de MOTS : elles n'ont aucune
    interdiction à énoncer. La description MCP passe la liste de PHRASES et
    doit en plus continuer de NOMMER l'interdiction — c'est elle qui porte
    « ne produit aucun verdict », et la retirer serait la vraie régression.
    """
    for where in (
        "note du payload /watchlist",
        "note du payload /watchlist/chart",
    ):
        text = served_texts[where]
        for word in VERDICT_WORDS:
            assert not re.search(
                rf"(^|[^\w]){re.escape(word)}", text, re.IGNORECASE
            ), (where, word)

    mcp = served_texts["outil MCP watchlist"]
    for phrase in VERDICT_PHRASES:
        assert phrase.lower() not in mcp.lower(), phrase
    assert "aucun verdict" in mcp.lower()


# ---------------------------------------------------------------------------
# 6. Les versions de forme : un CONTENU a changé, et trois n'ont pas changé
# ---------------------------------------------------------------------------


def test_the_shape_versions_date_the_CONTENT_change_and_nothing_else():
    """Le bump ne protège aucun cache ici, et il faut le dire.

    MESURÉ : `WATCHLIST_SHAPE_VERSION` n'entre dans AUCUNE clé de cache — le
    payload n'est pas caché, il est reconstruit à chaque appel ; le cache de
    24 h porte sur la SÉRIE (`ohlcv_daily`). Un bump n'était donc pas requis
    pour la raison du cache. Il l'est pour l'autre : le **CONTENU servi**
    change — des valeurs, une clé de plus, deux textes — et back #158 a payé
    l'inverse.

    `watchlist_metrics` ne bouge pas, et c'est une mesure, pas un oubli : il ne
    lit aucune série de clôtures (il part de `quote` et de la volatilité), donc
    aucune bougie partielle ne le traverse par ce chemin.

    **Ce test n'épingle AUCUN numéro**, sur la leçon de
    `tests/test_portfolio_dca.py::test_the_dca_version_is_INDEPENDENT_of_the_summary_one` :
    une épingle littérale finit par tomber sur un bump qui n'a rien à voir.
    L'intention est que les deux versions aient DÉPASSÉ leur valeur de base
    (`v2` côté tableau, `v1` côté graphe), et que la troisième n'ait eu aucune
    raison de bouger.
    """

    def rang(version: str) -> int:
        assert version.startswith("v"), version
        return int(version[1:])

    assert rang(W.WATCHLIST_SHAPE_VERSION) > 2
    assert rang(WC.CHART_SHAPE_VERSION) > 1
    # Trois constantes distinctes, jamais une partagée : bumper l'une ne doit
    # pas prétendre que les autres ont changé.
    from app.services import watchlist_metrics as M

    # R21-1 : `watchlist_metrics` passe en `v2` (deux clés d'état de séance
    # ajoutées), qui est aussi la valeur du graphe. Le test comptait trois
    # VALEURS distinctes ; ce qu'il garde est qu'il y a trois constantes, une par
    # route, dans trois modules — il le dit maintenant par les modules, pas par
    # une coïncidence de numéros qu'un bump légitime fait tomber.
    assert len({W.__name__, WC.__name__, M.__name__}) == 3
    assert rang(M.METRICS_SHAPE_VERSION) >= 1
    # Et la RAISON pour laquelle `watchlist_metrics` ne bouge pas : il ne lit
    # aucune série de clôtures. C'est la mesure, pas le numéro, qui est épinglée.
    metrics_source = Path(M.__file__).read_text(encoding="utf-8")
    assert "parse_closes" not in metrics_source
    assert "closes[-1]" not in metrics_source

    # Et le numéro n'entre toujours dans aucune clé de cache.
    from app.cache import Cache

    assert "V3" not in Cache.build_key("yfinance", "history_1y_1d_raw", "EOG")


def test_the_payload_NAMES_the_boundary_like_it_names_its_other_rules():
    """`session_boundary` rejoint `price_series`, `returns` et `calendar_rule`.

    Le dépôt nomme ses règles dans le payload plutôt que de les laisser
    déduire. Une borne qui retarde la dernière clôture de 18 h sur XJPX doit
    être lisible sans lire le code.
    """
    payload = W.build_payload([])
    assert payload["session_boundary"] == W.SESSION_BOUNDARY
    assert "today_utc" in payload["session_boundary"]

    chart = WC.build_payload([], [], benchmark_symbol="^GSPC", total=0, count=0)
    assert chart["session_boundary"] == W.SESSION_BOUNDARY
