"""`Close` porte TROIS sens selon le `timeframe`, et un seul les nommait.

Mesures : `docs/phase0/ohlcv-close-trois-sens.md`. Décision :
`docs/ohlcv-close-trois-sens.md`.

## Le défaut

`GET /api/v1/ticker/{symbol}/ohlcv` sert le champ `Close` avec trois
significations, et le bloc `adjustment_rule` qui l'explique n'était servi que
sur l'une des trois :

| `timeframe` | ce que `Close` contient | bloc |
|---|---|---|
| `1day` — **le DÉFAUT de la route** | `Adj Close` de la source, RECONSTRUIT sur une ligne cotée en sous-unité | **ABSENT** |
| `1hour` / `4hour` | cours **BRUT** : `auto_adjust` est sans effet en horaire | **ABSENT** |
| `1week` / `1month` | `Adj Close` de la source, agrégé | présent |

## Pourquoi le bloc servi en hebdomadaire ne suffisait pas

Il affirme UNE règle (`default` + l'exception sous-unité). Cette affirmation est
JUSTE sur `1day`, `1week` et `1month` — elle est **FAUSSE en intraday**, où
aucun ajustement n'a lieu, pour aucune devise. Le servir tel quel sur les cinq
granularités aurait donc remplacé une absence par un mensonge.

## Ce que ce lot ne fait PAS, et c'est mesuré

Il n'ALIGNE pas les trois séries. Aligner `1day` sur le prix brut changerait
**488 des 501 points** servis sur MPWR, **474 sur 487** sur 6525.T et **476 sur
508** sur BHP.AX, d'une médiane de 0,6666 %, 0,7014 % et 3,9597 % et jusqu'à
7,9267 % sur le point le plus ancien — et dans le mauvais sens, le prix brut
étant plus haut dans le passé. Le refus est écrit avec ses chiffres dans
`docs/ohlcv-close-trois-sens.md`. **Zéro chiffre servi ne change ici : on nomme
ce qui est déjà servi.**
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent

from app.exceptions import TickerNotFoundError
from app.services import ohlcv_intervals as oi
from app.services.ohlcv_intervals import REBUILT_INTERVALS, TIMEFRAME_TO_INTERVAL
from app.services.total_return import (
    MINOR_UNIT_CURRENCIES,
    SOURCE_ADJUSTED_RULE,
    TOTAL_RETURN_RULE,
    UNADJUSTED_RULE,
    adjustment_rule_block,
)

# --- 1. le CONTRAT des trois appelants déjà en place -------------------------
#
# `adjustment_rule_block()` est partagé par `/ticker/{s}/volatility`,
# `/portfolio/risk` et `/ticker/{s}/volatility-cones`, qui l'étalent par
# `**splat` dans leur propre bloc. Un paramètre AJOUTÉ ne doit rien changer à
# ce qu'ils servent, sinon ce lot bougerait trois payloads qu'il ne touche pas.

#: Le bloc historique, à la clé près. Épinglé ICI pour que l'ajout du paramètre
#: `interval` ne puisse pas déplacer en silence ce que servent les trois autres.
BLOC_HISTORIQUE = {
    "default": SOURCE_ADJUSTED_RULE,
    "minor_unit_currencies": sorted(MINOR_UNIT_CURRENCIES),
    "minor_unit_rule": TOTAL_RETURN_RULE,
}


def test_the_block_called_WITHOUT_an_interval_is_UNCHANGED():
    """Les trois appelants partagés ne passent pas d'intervalle : rien ne bouge."""
    bloc = adjustment_rule_block()

    for cle, valeur in BLOC_HISTORIQUE.items():
        assert bloc[cle] == valeur, cle
    assert "sous-unité" in bloc["reason"]
    # Aucune clé d'intervalle quand aucun intervalle n'est donné : un `applied`
    # surgissant ici ÉCRASERAIT celui que `risk` et `volatility_cones` posent
    # AVANT le splat.
    assert "interval" not in bloc
    assert "applied" not in bloc
    assert set(bloc) == set(BLOC_HISTORIQUE) | {"reason"}


def test_the_two_shared_callers_still_pass_NO_interval():
    """Vérifié sur la SOURCE, pas sur un payload : la garde doit survivre.

    `risk` et `volatility_cones` posent `applied` eux-mêmes, puis étalent le
    bloc. Si l'un d'eux se mettait à passer un intervalle, le `applied` du bloc
    écraserait le leur — et aucun test de payload de CE lot ne le verrait.
    """
    import inspect

    from app.services import risk, volatility_cones

    for module in (risk, volatility_cones):
        source = inspect.getsource(module)
        assert "adjustment_rule_block()" in source, module.__name__
        assert "adjustment_rule_block(" in source
        # Aucun appel avec argument dans ces deux modules.
        for fragment in source.split("adjustment_rule_block(")[1:]:
            assert fragment.startswith(")"), module.__name__


# --- 2. la règle NOMMÉE par intervalle, dérivée d'UNE seule table ------------


def test_the_applied_rule_DERIVES_from_REBUILT_INTERVALS():
    """Pas de seconde table du même fait.

    `REBUILT_INTERVALS` est déjà la table qui décide, dans
    `yfinance_service.get_history`, quel intervalle reçoit l'ajustement. Le
    bloc doit en DÉRIVER : deux tables du même fait divergeraient au premier
    ajout, et c'est le piège que `total_return` nomme déjà pour
    `MINOR_UNIT_CURRENCIES`.
    """
    assert REBUILT_INTERVALS == frozenset({"1d", "1wk", "1mo"})

    for interval in sorted(REBUILT_INTERVALS):
        bloc = adjustment_rule_block(interval)
        assert bloc["interval"] == interval
        assert bloc["minor_unit_applies"] is True, interval
        # La règle y DÉPEND de la devise de cotation, qui n'est pas dans la
        # réponse servie : le bloc ne prétend donc PAS à une règle unique.
        assert "applied" not in bloc, interval

    hors = sorted(set(TIMEFRAME_TO_INTERVAL.values()) - REBUILT_INTERVALS)
    assert hors == ["1h", "4h"]
    for interval in hors:
        bloc = adjustment_rule_block(interval)
        assert bloc["interval"] == interval
        assert bloc["applied"] == UNADJUSTED_RULE, interval
        assert bloc["minor_unit_applies"] is False, interval


def test_the_derivation_reads_the_SHARED_table_and_NOT_a_literal_list():
    """TROU DE PANEL MESURÉ, et refermé ici.

    Remplacer `interval in REBUILT_INTERVALS` par la liste littérale
    `("1d", "1wk", "1mo")` laissait **tout le panel vert** : les deux
    expressions sont équivalentes aujourd'hui. Elles cessent de l'être au
    premier intervalle ajouté à `REBUILT_INTERVALS`, et c'est exactement le
    défaut « deux tables du même fait » que la décision D1 prétend éviter.

    La garde porte donc sur la SOURCE de la fonction, comme celle des deux
    appelants partagés : un test de comportement ne peut pas, par construction,
    distinguer une dérivation d'une copie qui lui est égale.
    """
    import inspect

    from app.services import total_return

    source = inspect.getsource(total_return.adjustment_rule_block)
    assert "REBUILT_INTERVALS" in source
    for litteral in ('"1d"', '"1wk"', '"1mo"', '"1h"', '"4h"'):
        assert litteral not in source, (
            f"{litteral} est écrit en dur dans `adjustment_rule_block` : la "
            "règle doit dériver de `REBUILT_INTERVALS`, jamais d'une seconde "
            "liste du même fait."
        )


def test_the_intraday_rule_does_NOT_depend_on_the_CURRENCY_and_says_why():
    """L'exception sous-unité ne PORTE pas en intraday, et ce n'est pas un oubli.

    Mesuré sur RIO.L, cotée en GBp : 6 538 barres horaires dont 6 portent un
    dividende, et `auto_adjust=True` contre `False` rend **0 clôture
    différente** (`docs/phase0/ohlcv-intraday-hourly.md` M6.a). Il n'y a aucun
    ajustement à corriger parce qu'il n'y a aucun ajustement.
    """
    for interval in ("1h", "4h"):
        bloc = adjustment_rule_block(interval)
        assert bloc["minor_unit_applies"] is False
        raison = bloc["applied_reason"]
        assert "auto_adjust" in raison
        assert "6 538" in raison or "aucun ajustement" in raison
        # Les deux autres noms de règle restent LISIBLES : un consommateur qui
        # compare deux granularités doit pouvoir nommer les deux.
        assert bloc["default"] == SOURCE_ADJUSTED_RULE
        assert bloc["minor_unit_rule"] == TOTAL_RETURN_RULE


def test_the_three_rule_names_are_DISTINCT():
    """Trois sens, trois noms. Deux noms égaux rendraient le bloc muet."""
    assert len({SOURCE_ADJUSTED_RULE, TOTAL_RETURN_RULE, UNADJUSTED_RULE}) == 3


def test_the_intraday_rule_name_claims_ONLY_what_is_MEASURED():
    """Un nom servi est une affirmation, exactement comme un chiffre servi.

    Ce qui est mesuré est l'absence d'ajustement de **DIVIDENDE** : M6.a, 6 538
    barres horaires de RIO.L dont 6 portent un dividende, 0 clôture déplacée.
    Les SPLITS sont un AUTRE mécanisme, et M4 les a mesurés séparément : la
    série horaire EST ajustée des splits — rapport horaire / quotidien de
    1,0000 sur les 426 séances antérieures au 4:1 de CRWD, 0,9999 sur ANET, et
    aucun saut au passage du split (0,9974 et 0,9822 pour un ratio de 4).

    Un nom qui dit « non ajusté » tout court affirmerait donc le CONTRAIRE de
    la mesure sur cet axe, dans le champ même qui existe pour empêcher ça.
    Cette garde épingle la VALEUR servie, et pas la constante : c'est la chaîne
    qu'un consommateur lit, donc c'est elle qui est la garantie.
    """
    assert UNADJUSTED_RULE == "dividend_unadjusted_close"
    # L'INTENTION, au-delà de la chaîne exacte : le nom doit NOMMER ce qui
    # n'est pas ajusté. Un futur renommage qui garde le sens reste vert ; un
    # renommage qui reprend la prétention générale redevient rouge.
    assert "dividend" in UNADJUSTED_RULE


# --- 3. la ROUTE : les CINQ granularités portent le bloc ---------------------


class _FMP:
    """FMP muet : la chaîne doit retomber sur yfinance, comme en production."""

    async def get_historical_chart(self, symbol: str, interval: str) -> Any:
        raise TickerNotFoundError()

    async def get_historical_prices(self, symbol: str) -> Any:
        raise TickerNotFoundError()


class _YF:
    def __init__(self, rows: Any) -> None:
        self.rows = rows
        self.calls: list[tuple[str, str, str]] = []

    async def get_history(self, symbol, period="max", interval="1d", **kwargs):
        self.calls.append((symbol, period, interval))
        return self.rows


_QUOTIDIEN = [{"Date": "2026-10-16T00:00:00", "Open": 1.0, "Close": 1.5, "Volume": 10}]
_INTRADAY = [
    {"Datetime": "2026-10-16T14:30:00-04:00", "Open": 1.0, "Close": 1.5, "Volume": 10}
]


def _client(rows: Any):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.exceptions import OutOfCoverageError
    from app.main import out_of_coverage_handler
    from app.routes.ticker import router

    app = FastAPI()
    app.include_router(router)
    app.add_exception_handler(OutOfCoverageError, out_of_coverage_handler)
    app.state.fmp = _FMP()
    app.state.edgar = None
    app.state.yfinance = _YF(rows)
    app.state.twelvedata = None
    return TestClient(app)


@pytest.mark.parametrize(
    "timeframe,interval",
    sorted(TIMEFRAME_TO_INTERVAL.items()),
)
def test_EVERY_timeframe_carries_its_adjustment_rule_block(
    timeframe: str, interval: str
):
    """Le défaut du lot : `1day`, `1hour` et `4hour` ne portaient RIEN.

    Le paramétrage vient de `TIMEFRAME_TO_INTERVAL` et non d'une liste écrite à
    la main : un sixième timeframe ajouté à la route entre ici tout seul, et ce
    test échoue tant qu'il ne porte pas son bloc.
    """
    rows = _INTRADAY if interval in ("1h", "4h") else _QUOTIDIEN
    reponse = _client(rows).get(
        f"/api/v1/ticker/mpwr/ohlcv?timeframe={timeframe}&period=1mo"
    )

    assert reponse.status_code == 200, reponse.text
    body = reponse.json()
    bloc = body["adjustment_rule"]
    assert bloc["interval"] == interval
    assert bloc["default"] == SOURCE_ADJUSTED_RULE
    assert bloc["minor_unit_applies"] is (interval in REBUILT_INTERVALS)


def test_the_route_DEFAULT_timeframe_carries_the_block():
    """Sans `timeframe`, la route sert `1day` — c'est là que l'absence coûtait."""
    body = _client(_QUOTIDIEN).get("/api/v1/ticker/mpwr/ohlcv?period=1mo").json()

    assert body["adjustment_rule"]["interval"] == "1d"
    assert body["adjustment_rule"]["minor_unit_applies"] is True


@pytest.mark.parametrize("timeframe", ["1hour", "4hour"])
def test_the_intraday_route_names_the_UNADJUSTED_rule(timeframe: str):
    """La granularité où le bloc hebdo aurait MENTI."""
    body = _client(_INTRADAY).get(
        f"/api/v1/ticker/mpwr/ohlcv?timeframe={timeframe}&period=1mo"
    ).json()

    bloc = body["adjustment_rule"]
    assert bloc["applied"] == UNADJUSTED_RULE
    assert bloc["minor_unit_applies"] is False


def test_the_served_numbers_do_NOT_move():
    """Ce lot est de la JUSTESSE, pas une fonction : `data` est inchangé.

    La garde est faible si elle ne regarde qu'un timeframe : on la passe sur
    les cinq, parce que le lot touche les cinq branches de la route.
    """
    for timeframe, interval in sorted(TIMEFRAME_TO_INTERVAL.items()):
        rows = _INTRADAY if interval in ("1h", "4h") else _QUOTIDIEN
        body = _client(rows).get(
            f"/api/v1/ticker/mpwr/ohlcv?timeframe={timeframe}&period=1mo"
        ).json()
        assert body["data"] == rows, timeframe
        assert body["source"] == "yfinance", timeframe
        assert body["symbol"] == "MPWR", timeframe
        assert body["family"] == "ohlcv", timeframe


# --- 4. les textes SERVIS disent les trois sens ------------------------------


def _mcp_description() -> str:
    import asyncio

    from mcp.server.fastmcp import FastMCP

    from app.mcp_tools_ticker import register

    server = FastMCP("test")
    register(server)
    outils = asyncio.run(server.list_tools())
    return [o for o in outils if o.name == "ticker_ohlcv"][0].description or ""


def test_the_MCP_description_names_the_THREE_meanings():
    """C'est une GARANTIE, pas de la documentation.

    Un agent qui compare une barre horaire à une clôture quotidienne lit deux
    grandeurs différentes. Si la description ne le dit pas, rien ne le dit.
    """
    description = _mcp_description()

    assert "adjustment_rule" in description
    for nom in (SOURCE_ADJUSTED_RULE, TOTAL_RETURN_RULE, UNADJUSTED_RULE):
        assert nom in description, nom
    assert "docs/phase0/ohlcv-close-trois-sens.md" in description


# --- 5. le SECOND axe : la SOURCE qui a répondu ------------------------------


def test_a_FALLBACK_source_does_NOT_get_the_yfinance_rule():
    """Le mensonge que ce lot aurait introduit s'il n'avait vu qu'un axe.

    `1day` a TROIS jambes. Affirmer `source_adj_close` parce que le timeframe
    vaut `1day`, quand c'est TwelveData qui a répondu, serait faux : cette
    source sert les SPLITS sans les dividendes, mesuré le 2026-09-18 et écrit
    dans `normalize.twelvedata_time_series_to_ohlcv`.
    """
    bloc = adjustment_rule_block("1d", "twelvedata")

    assert bloc["applied"] is None
    assert bloc["minor_unit_applies"] is False
    raison = bloc["applied_unavailable_reason"]
    assert "SPLITS" in raison
    assert "dividendes" in raison
    # Aucun quatrième nom de règle n'est inventé au passage.
    assert "applied_reason" not in bloc


def test_an_UNMEASURED_source_says_so_rather_than_guessing():
    """`null` nommé plutôt qu'une règle supposée — doctrine du dépôt."""
    bloc = adjustment_rule_block("1d", "fmp")

    assert bloc["applied"] is None
    assert bloc["minor_unit_applies"] is False
    assert "jamais été mesuré" in bloc["applied_unavailable_reason"]


def test_when_NO_source_answered_there_is_no_rule_to_apply():
    """`source: "none"` + `data: []` : pas de série, donc pas de règle."""
    bloc = adjustment_rule_block("1hour", "none")

    assert bloc["applied"] is None
    assert "aucune source" in bloc["applied_unavailable_reason"]


class _TwelveData:
    """Troisième jambe du `1day`, qui répond quand les deux autres tombent."""

    async def get_time_series(self, symbol: str, interval: str = "1day") -> Any:
        return {
            "values": [
                {
                    "datetime": "2026-10-16",
                    "open": "1",
                    "high": "2",
                    "low": "0.5",
                    "close": "1.5",
                    "volume": "10",
                }
            ]
        }


def test_the_ROUTE_passes_the_answering_source_to_the_block():
    """Vérifié sur la ROUTE, pas sur la fonction : c'est elle qui lit `source`."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.exceptions import OutOfCoverageError
    from app.main import out_of_coverage_handler
    from app.routes.ticker import router

    app = FastAPI()
    app.include_router(router)
    app.add_exception_handler(OutOfCoverageError, out_of_coverage_handler)
    app.state.fmp = _FMP()
    app.state.edgar = None

    class _YFMuet:
        async def get_history(self, symbol, period="max", interval="1d", **kwargs):
            raise TickerNotFoundError()

    app.state.yfinance = _YFMuet()
    app.state.twelvedata = _TwelveData()

    body = TestClient(app).get("/api/v1/ticker/mpwr/ohlcv?period=1mo").json()

    assert body["source"] == "twelvedata"
    bloc = body["adjustment_rule"]
    assert bloc["interval"] == "1d"
    assert bloc["applied"] is None
    assert bloc["minor_unit_applies"] is False
    assert "SPLITS" in bloc["applied_unavailable_reason"]


# --- 6. tout chiffre SERVI est dans sa MESURE, littéralement -----------------

MEASUREMENT_DOC = "docs/phase0/ohlcv-close-trois-sens.md"
DECISION_DOC = "docs/ohlcv-close-trois-sens.md"
PROBE = "scripts/measure_ohlcv_close_meanings.py"

#: Un pourcentage au format FR (« 0,6666 % »), ou tout entier de deux chiffres
#: ou plus. Les entiers d'un chiffre sont ignorés : `1day`, `4hour` et `1week`
#: en portent, et ce ne sont pas des mesures.
FIGURES = re.compile(r"\d+,\d+ %|\b\d{2,}\b")


def _bloc_servi() -> str:
    """Le paragraphe du texte MCP que CE lot ajoute, et lui seul."""
    description = _mcp_description()
    debut = description.index("CE QUE `Close` CONTIENT DÉPEND DU TIMEFRAME")
    fin = description.index("PIÈGE CONNU")
    return description[debut:fin]


def test_every_figure_SERVED_by_this_lot_has_its_MEASUREMENT():
    """Même forme et même intention que le test du lot hebdomadaire.

    Les chiffres sont EXTRAITS du texte réellement servi, puis cherchés
    littéralement dans le document de mesure. Un chiffre servi sans mesure est
    exactement ce que ce dépôt interdit — et un document qui coupe une ligne au
    milieu d'un nombre ferait conclure à tort qu'il est absent, d'où
    l'aplatissement des espaces.
    """
    for chemin in (MEASUREMENT_DOC, DECISION_DOC, PROBE):
        assert (REPO_ROOT / chemin).exists(), chemin

    def flatten(texte: str) -> str:
        return re.sub(r"\s+", " ", texte.replace(" ", " ").replace(" ", " "))

    mesure = flatten((REPO_ROOT / MEASUREMENT_DOC).read_text(encoding="utf-8"))
    servi = _bloc_servi()

    assert MEASUREMENT_DOC in servi, "le texte servi doit NOMMER son document"
    chiffres = set(FIGURES.findall(servi))
    assert chiffres, "ce bloc ne sert plus aucun chiffre — vérifier ce test"
    for chiffre in sorted(chiffres):
        assert flatten(chiffre) in mesure, (
            f"« {chiffre} » est servi par la description MCP mais absent de "
            f"{MEASUREMENT_DOC} : un chiffre servi sans sa mesure est "
            "exactement ce que ce dépôt interdit."
        )


def test_the_MCP_description_WARNS_that_the_hourly_series_is_ALREADY_split_adjusted():
    """MESURÉ : sans cette garde, supprimer l'avertissement laisse tout VERT.

    Une description d'outil MCP est une GARANTIE, pas de la documentation. Un
    agent qui compare une barre horaire à une clôture quotidienne peut
    légitimement vouloir ramener l'une dans la base de l'autre ; M4 a mesuré
    qu'elles y sont DÉJÀ (rapport 1,0000 à la quotidienne sur les 426 séances
    précédant le 4:1 de CRWD). Perdre cette phrase ferait corriger deux fois,
    donc servirait un prix faux du ratio du split — le mode de panne exact du
    défaut `Adj Close` ×100, sur un autre axe.

    Les trois assertions sont la garantie, sa MESURE, et sa RÉSERVE : la
    mesure ne porte que sur New York, et une garantie servie sans sa limite
    est la faute que M6.e a payée.
    """
    servi = _bloc_servi()
    bas = servi.lower()

    assert "split" in bas, "la garantie elle-même"
    assert "1,0000" in servi, "la mesure qui l'autorise"
    assert "new york" in bas, "la réserve, servie AVEC la garantie"


def test_the_measurement_document_names_the_probe_that_produces_it():
    mesure = (REPO_ROOT / MEASUREMENT_DOC).read_text(encoding="utf-8")
    assert PROBE in mesure
    assert "python -m scripts.measure_ohlcv_close_meanings" in mesure


def test_the_module_docstring_of_total_return_names_the_THIRD_rule():
    """Le module qui porte les trois noms doit nommer les trois règles.

    Cette garde épinglait le mot « BRUT », c'est-à-dire **la prétention
    elle-même** : M4 a mesuré que la série horaire est ajustée des SPLITS, donc
    « le cours brut » y était faux. Un test qui verrouille le vocabulaire d'un
    défaut le rend plus coûteux à corriger que si personne ne l'avait écrit.
    Elle porte désormais sur ce qui est mesuré — la distinction des deux axes.
    """
    from app.services import total_return

    doc = total_return.__doc__ or ""
    # Aplati, pour la même raison que le test des chiffres servis : une phrase
    # coupée en fin de ligne ferait conclure à tort qu'elle est absente.
    plat = re.sub(r"\s+", " ", doc)
    assert "intraday" in doc or "horaire" in doc
    assert "DIVIDENDE" in doc or "dividende" in doc

    # MESURÉ : exiger le MOT « splits » laisse la mutation « retirer l'axe des
    # splits » entièrement VERTE, parce que ce mot est DÉJÀ dans la docstring,
    # pour une autre raison — la section pence dit « les splits ne sont pas en
    # cause ». Un test qui cherche un mot présent par ailleurs ne teste rien.
    # C'est la garde qui porte la CLAIM, donc, et pas son vocabulaire.
    assert "ajustée des SPLITS" in plat or "ajustée des splits" in plat

    # Et l'ancienne prétention ne doit jamais revenir : « le cours BRUT »
    # affirmait l'absence d'ajustement en général, ce que M4 dément.
    assert "cours BRUT" not in doc
