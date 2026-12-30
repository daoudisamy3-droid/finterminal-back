"""Volatilité implicite et chaîne d'options — les gardes de ce lot.

Chaque test d'ici garde une exigence qui, cassée, rendrait une réponse
PLAUSIBLE et FAUSSE. Trois familles, et la première est la raison d'être du
fichier :

1. **Aucun verdict.** Les textes réellement servis — OpenAPI réelle et
   `list_tools()`, jamais une relecture du source — sont grepés contre une
   liste de mots interdits, sur le modèle de `scripts/check-benchmark.mjs`
   côté front. Et l'inverse est exigé aussi : la phrase qui dit que l'IV est
   un PRIX doit être là.
2. **Aucun chiffre servi sans sa mesure commitée.** Même forme que
   `tests/test_dcf.py::test_every_working_capital_figure_SERVED_has_its
   _MEASUREMENT` : aucune liste de nombres à maintenir, un balayage par regex.
3. **Les trois absences ne se confondent pas** — la sentinelle (une valeur qui
   n'est pas une volatilité), l'âge (une valeur réelle mal datée), et les deux
   vides de la source (cotation sans options listées contre symbole inconnu).

Fixtures RÉELLES, figées par `python -m scripts.extract_option_chain_fixtures`.
Les ré-extraire fait bouger les nombres attendus — c'est voulu.
"""

from __future__ import annotations

import asyncio
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI

from app.config import CACHE_TTL
from app.routes.ticker import router
from app.services import option_chain as oc
from app.services.risk import build_implied_volatility_cache_key

REPO_ROOT = Path(__file__).resolve().parent.parent
FIXTURES = REPO_ROOT / "tests" / "fixtures" / "option_chain"

DECISION_DOC = "docs/implied-volatility-options.md"
MEASUREMENT_DOC = "docs/phase0/implied-volatility-options.md"
PROBE = "scripts/measure_option_chain.py"
FIXTURE_SCRIPT = "scripts/extract_option_chain_fixtures.py"

# Un pourcentage à la française : « 43,73 % ». Même regex que le lot ΔBFR.
FR_PERCENT = re.compile(r"\d+(?:[   ]\d{3})*,\d+[   ]?%")


def run(coro: Any) -> Any:
    return asyncio.run(coro)


def fixture(symbol: str) -> dict[str, Any]:
    return json.loads(
        (FIXTURES / f"{symbol.replace('.', '_')}.json").read_text(encoding="utf-8")
    )


def _served_route_texts() -> dict[str, str]:
    """Les textes que l'appelant HTTP reçoit, via l'OpenAPI RÉELLE.

    Pas une relecture du source : c'est l'objet que FastAPI construit, parce
    que c'est lui que le consommateur lit.
    """
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")
    schema = app.openapi()
    out: dict[str, str] = {}
    for path, methods in schema["paths"].items():
        if not path.endswith("/implied-volatility"):
            continue
        for operation in methods.values():
            out["description de la route"] = operation.get("description", "")
            out["résumé de la route"] = operation.get("summary", "")
            for parameter in operation.get("parameters", []):
                if parameter["name"] == "expiration":
                    out["Query `expiration`"] = parameter.get("description", "")
    assert out, "la route /implied-volatility n'est plus dans l'OpenAPI"
    return out


def _served_mcp_description() -> str:
    """La description de l'outil MCP, telle que `list_tools()` la rend."""
    from mcp.server.fastmcp import FastMCP

    from app.mcp_tools_ticker import register

    server = FastMCP("test")
    register(server)
    tools = {t.name: t for t in run(server.list_tools())}
    assert "ticker_implied_volatility" in tools, sorted(tools)
    return tools["ticker_implied_volatility"].description or ""


def _all_served_texts() -> dict[str, str]:
    """TOUT ce que ce lot sert comme texte, en un dict nommé.

    Les notes du payload en font partie : elles sont dans la réponse JSON, donc
    sous les yeux du lecteur autant que la description de la route.
    """
    texts = dict(_served_route_texts())
    texts["description de l'outil MCP"] = _served_mcp_description()
    texts["note « l'IV est un prix »"] = oc.IMPLIED_VOLATILITY_NOTE
    texts["note d'âge"] = oc.AGE_NOTE
    texts["note de sentinelle"] = oc.SENTINEL_NOTE
    for field, reason in oc.REFUSED_FIELDS.items():
        texts[f"refus de `{field}`"] = reason
    payload = _built_payload("AAPL")
    texts["note « aucune option listée »"] = _built_payload("RIO.L")["notes"][
        "no_listed_options"
    ]
    texts["note d'unité de la confrontation"] = payload["comparison"]["implied"][
        "unit_note"
    ]
    texts["note de non-comparabilité"] = payload["comparison"]["mismatch_note"]
    texts["note d'interprétation"] = payload["comparison"]["interpretation_note"]
    return texts


# ---------------------------------------------------------------------------
# Construction d'un payload depuis les fixtures — aucun réseau, aucun mock.
# ---------------------------------------------------------------------------

# L'instant de référence des tests : celui de l'extraction des fixtures. Le
# figer est indispensable — les âges et les `stale` sont calculés CONTRE lui, et
# un `datetime.now()` ferait vieillir les fixtures d'un jour par jour et
# basculerait des points dans `stale` sans qu'aucune donnée n'ait changé.
NOW = datetime.fromisoformat(
    fixture("AAPL")["extracted_at"].replace("Z", "+00:00")
).astimezone(timezone.utc)


def _built_payload(
    symbol: str,
    volatility_payload: dict[str, Any] | None = None,
    volatility_unavailable_reason: str | None = None,
) -> dict[str, Any]:
    data = fixture(symbol)
    chains = {
        iso: (chain["calls"], chain["puts"])
        for iso, chain in data["chains"].items()
    }
    if not data["expirations"]:
        return oc.empty_payload(
            requested_symbol=symbol,
            resolved_symbol=symbol,
            underlying=data["underlying"],
            volatility_payload=volatility_payload,
            volatility_unavailable_reason=volatility_unavailable_reason,
            now=NOW,
        )
    frozen = data["expirations_frozen"]
    return oc.build_payload(
        requested_symbol=symbol,
        resolved_symbol=symbol,
        classification=oc.CLASS_SERVED,
        underlying=data["underlying"],
        expirations_available=frozen,
        chains=chains,
        skew_expiration=frozen[0],
        volatility_payload=volatility_payload,
        volatility_unavailable_reason=volatility_unavailable_reason,
        now=NOW,
    )


# ---------------------------------------------------------------------------
# 1. AUCUN VERDICT — la garde centrale du lot
# ---------------------------------------------------------------------------

# Les mots interdits dans tout texte SERVI. Même esprit que les 21 mots de
# `scripts/check-benchmark.mjs` côté front, et le périmètre est le même : ce
# que le lecteur voit, pas ce que le code contient.
#
# Chaque entrée est un motif, pas un mot nu : « couverture » est légitime
# (« couverture autour du cours », « couverture US ») alors que « couverture
# recommandée » ne l'est pas, et bannir le mot seul rendrait le test inécrivable
# sans rendre la réponse plus honnête.
FORBIDDEN_PATTERNS: tuple[tuple[str, str], ...] = (
    (r"\bachet(?:er|ez|é|ée|és|ées)\b", "un ordre d'achat"),
    (r"\bvend(?:re|ez|u|ue|us|ues)\b", "un ordre de vente"),
    (r"\bstratégie", "une stratégie de position"),
    (r"couverture\s+recommandée", "une couverture recommandée"),
    (r"\bse\s+couvrir\b", "une consigne de couverture"),
    (r"\bopportunité", "une opportunité"),
    (r"\brecommand(?:e|é|ée|er|ation|ations|ons)\b", "une recommandation"),
    (r"\bconseill", "un conseil"),
    (r"(?:IV|volatilité)\s+(?:implicite\s+)?(?:élevée|faible|basse|forte)",
     "un qualificatif de niveau"),
    (r"bon\s+marché", "un jugement de prix"),
    (r"\bchère?s?\b", "un jugement de prix"),
    (r"sous-évalué", "un jugement de valeur"),
    (r"surévalué", "un jugement de valeur"),
    (r"prime\s+attray", "un jugement de prime"),
    (r"\battrayant", "un jugement d'attractivité"),
    (r"\bclassement\b", "un classement"),
    (r"\bpalmarès\b", "un classement"),
    (r"\bmeilleur", "un classement"),
    # Les flèches de tendance et les signes de direction : interdits comme
    # côté front, parce qu'une flèche EST un verdict sans mot.
    (r"[↑↓▲▼⬆⬇]", "une flèche de tendance"),
)


def test_no_served_text_carries_a_VERDICT():
    """Le lot est une MESURE DE RISQUE. Aucun verdict, et c'est absolu.

    Le test grep les textes RÉELLEMENT servis — OpenAPI réelle, `list_tools()`
    et les notes du payload — et non une relecture du source. Un mot de verdict
    dans une docstring interne ne se voit pas ; dans une description d'outil
    MCP, il devient une consigne pour un agent.
    """
    offenses: list[str] = []
    for where, text in _all_served_texts().items():
        for pattern, label in FORBIDDEN_PATTERNS:
            found = re.search(pattern, text, flags=re.IGNORECASE)
            if found:
                offenses.append(f"{where} : « {found.group(0)} » ({label})")
    assert not offenses, (
        "Des textes servis portent un verdict :\n  "
        + "\n  ".join(offenses)
        + "\nAucune option n'est détenue et aucune ne le sera : ce lot mesure, "
        "il ne conseille pas."
    )


def test_the_whole_payload_SERIALIZED_carries_no_verdict():
    """La deuxième moitié : pas seulement les notes, le payload ENTIER.

    Un champ ajouté plus tard — une étiquette de niveau, un libellé de
    classement — n'entrerait pas dans `_all_served_texts` mais partirait bien
    dans la réponse. Le test sérialise les quatre payloads construits sur
    fixtures et grep le JSON.
    """
    for symbol in ("AAPL", "RIO.L", "SAP"):
        blob = json.dumps(_built_payload(symbol), ensure_ascii=False, default=str)
        for pattern, label in FORBIDDEN_PATTERNS:
            found = re.search(pattern, blob, flags=re.IGNORECASE)
            assert not found, (symbol, found and found.group(0), label)


def test_the_served_text_says_the_implied_volatility_is_a_PRICE():
    """L'inverse du test précédent, et il compte autant.

    Interdire les verdicts ne suffit pas : il faut DIRE la chose qu'un lecteur
    ne peut pas inférer du payload. Une IV et un GARCH annualisés se
    ressemblent trait pour trait ; sans cette phrase, les ranger sous un seul
    nom est le réflexe normal — exactement le défaut « deux grandeurs sous un
    seul nom » que le dépôt démonte partout.
    """
    note = oc.IMPLIED_VOLATILITY_NOTE
    assert "est un PRIX, pas une mesure du passé" in note
    assert "/api/v1/ticker/{symbol}/volatility" in note
    assert "ne mesurent pas la même chose" in note
    # Et la phrase doit être SERVIE par les deux portes d'entrée, pas seulement
    # vivre dans une constante.
    assert note == _built_payload("AAPL")["notes"]["implied_volatility_is_a_price"]
    assert note == _built_payload("RIO.L")["notes"]["implied_volatility_is_a_price"]
    for where, text in (
        ("route", _served_route_texts()["description de la route"]),
        ("MCP", _served_mcp_description()),
    ):
        assert "PRIX, PAS UNE MESURE DU PASSÉ" in text.upper(), where


def test_the_comparison_serves_NO_interpretation_at_all():
    """L'écart est une soustraction, et le payload le dit à la place du lecteur.

    `interpretation` est `null` et le restera : un champ d'interprétation
    rempli serait un verdict, et un champ absent laisserait croire qu'on a
    oublié de le remplir. `null` plus la phrase qui l'explique est la seule
    sortie honnête — même forme que `skew_measure`.
    """
    comparison = _built_payload("AAPL")["comparison"]
    assert comparison["interpretation"] is None
    assert "Aucune lecture n'est servie" in comparison["interpretation_note"]
    assert comparison["comparable"] is False


# ---------------------------------------------------------------------------
# 2. AUCUN CHIFFRE SERVI SANS SA MESURE COMMITÉE
# ---------------------------------------------------------------------------


def test_every_implied_volatility_figure_SERVED_has_its_MEASUREMENT():
    """Tout pourcentage servi se retrouve LITTÉRALEMENT dans le document de mesure.

    Aucune liste de nombres à maintenir ici : un balayage par regex sur les
    textes réellement servis. Ajouter un chiffre quelque part sans le mesurer
    casse ce test — c'est la forme de
    `test_every_working_capital_figure_SERVED_has_its_MEASUREMENT`, et
    l'intention est la même : empêcher le retour d'un chiffre sans source.
    """
    assert (REPO_ROOT / MEASUREMENT_DOC).exists(), MEASUREMENT_DOC
    assert (REPO_ROOT / DECISION_DOC).exists(), DECISION_DOC
    assert (REPO_ROOT / PROBE).exists(), PROBE
    assert (REPO_ROOT / FIXTURE_SCRIPT).exists(), FIXTURE_SCRIPT
    measurement = (REPO_ROOT / MEASUREMENT_DOC).read_text(encoding="utf-8")

    served = _all_served_texts()
    carrying_figures = 0
    for where, text in served.items():
        figures = set(FR_PERCENT.findall(text))
        if not figures:
            continue
        carrying_figures += 1
        for figure in sorted(figures):
            assert figure in measurement, (
                f"{figure} est servi dans {where} mais absent de "
                f"{MEASUREMENT_DOC} : un chiffre servi sans mesure est "
                "exactement ce que ce dépôt interdit."
            )
        # Un texte qui sert un chiffre doit NOMMER le document qui le mesure.
        # Un chiffre juste dont la source est introuvable est un chiffre qu'on
        # ne peut pas refaire, donc qu'on ne peut pas défendre.
        assert MEASUREMENT_DOC in text, (
            f"{where} sert des chiffres sans nommer le document qui les mesure"
        )
    assert carrying_figures >= 4, (
        "moins de quatre textes servis portent un chiffre — vérifier ce test "
        "avant de le croire vert"
    )


def test_the_probe_is_POSITIONAL_and_names_its_two_submeasures():
    """La sonde s'appelle en mode POSITIONNEL, pas par un drapeau.

    Convention du dépôt (`measure_roic_wacc_spread`, `measure_ttm_non_us`…) :
    le mode est un argument positionnel contraint, pas un `--mesure` libre. Un
    drapeau accepte silencieusement une valeur qu'il ne connaît pas.
    """
    source = (REPO_ROOT / PROBE).read_text(encoding="utf-8")
    assert 'parser.add_argument("mode", choices=("source", "order", "all"))' in source
    assert "--mesure" not in source
    # Les deux sous-mesures ne mesurent pas la même chose, et le dire dans la
    # docstring est ce qui empêche de les fusionner un jour « pour simplifier ».
    assert "`source`" in (source[: source.index('"""', 3)])
    assert "`order`" in (source[: source.index('"""', 3)])


# ---------------------------------------------------------------------------
# 3. LA SENTINELLE — une valeur qui n'est PAS une volatilité
# ---------------------------------------------------------------------------


def test_the_sentinel_is_NOT_zero_and_the_difference_is_the_whole_point():
    """`0.0` n'a jamais été servi par la source ; la sentinelle vaut 1e-05.

    C'est le point où un lot écrit « contre le zéro » aurait vérifié la mauvaise
    valeur et laissé passer 288 lignes sur 4 907. La garde porte sur un PLAFOND
    nommé, pas sur une égalité de flottant : le dernier bit de
    `1.0000000000000003e-05` est un détail du solveur de Yahoo, et une égalité
    exacte redeviendrait fausse en silence le jour où il change.
    """
    assert oc.IV_SENTINEL_MEASURED == 1.0000000000000003e-05
    assert oc.IV_SENTINEL_MEASURED != 0.0
    assert oc.IV_SENTINEL_CEILING > oc.IV_SENTINEL_MEASURED
    # La sentinelle mesurée est refusée…
    value, reason = oc.implied_volatility_of(
        {"impliedVolatility": oc.IV_SENTINEL_MEASURED}
    )
    assert value is None and reason == oc.IV_SENTINEL_REASON
    # …et un zéro aussi, s'il arrivait un jour : un zéro de volatilité
    # implicite serait une option sans incertitude, ce qui n'existe pas.
    value, reason = oc.implied_volatility_of({"impliedVolatility": 0.0})
    assert value is None and reason == oc.IV_SENTINEL_REASON
    # Une absence franche n'est PAS une sentinelle : deux raisons distinctes,
    # parce que les confondre enverrait chercher la panne au mauvais endroit.
    assert oc.IV_SENTINEL_REASON != oc.IV_MISSING_REASON
    for absent in ({}, {"impliedVolatility": None}, {"impliedVolatility": float("nan")}):
        value, reason = oc.implied_volatility_of(absent)
        assert value is None and reason == oc.IV_MISSING_REASON, absent
    # Et une vraie volatilité passe intacte, au bit près.
    assert oc.implied_volatility_of({"impliedVolatility": 0.2345}) == (0.2345, None)


def test_a_refused_sentinel_is_never_served_as_a_NUMBER_but_stays_AUDITABLE():
    """Deux moitiés, et il faut les deux.

    Le champ servi est `null` — jamais `0.0`, jamais `0.00001`, qui entreraient
    dans une moyenne. Et la valeur brute reste lisible à côté : un écrêtage muet
    serait un chiffre fabriqué, c'est la règle de `tax_rate_bounded` et de
    `days_to_cover_finra`.
    """
    seen = 0
    for symbol in ("AAPL", "SAP"):
        payload = _built_payload(symbol)
        for point in payload["skew"]["points"]:
            assert point["implied_volatility"] is not None
        for refused in _refused_rows(symbol):
            seen += 1
            value, reason = oc.implied_volatility_of(refused)
            assert value is None
            assert reason == oc.IV_SENTINEL_REASON
            point = oc.contract_point(refused, 100.0, "call", NOW)
            assert point["implied_volatility"] is None
            assert point["implied_volatility_unavailable_reason"] == reason
            assert point["implied_volatility_source"] == refused["impliedVolatility"]
            assert point["implied_volatility_source"] != 0.0
    assert seen > 0, (
        "aucune sentinelle dans les fixtures : le script d'extraction est "
        "censé échouer dans ce cas, le relancer"
    )


def _refused_rows(symbol: str) -> list[dict[str, Any]]:
    data = fixture(symbol)
    rows: list[dict[str, Any]] = []
    for chain in data["chains"].values():
        for row in chain["calls"] + chain["puts"]:
            if oc.implied_volatility_of(row)[1] == oc.IV_SENTINEL_REASON:
                rows.append(row)
    return rows


def test_the_sentinel_cause_is_IN_THE_MONEY_on_every_frozen_line():
    """La cause mesurée est nommée, et les fixtures la confirment.

    288 lignes sur 288 (100,0 %) du panel sont `inTheMoney` : le solveur de
    Yahoo ne sait pas inverser une option dans la monnaie cotée sous sa valeur
    intrinsèque. Si une sentinelle HORS de la monnaie apparaissait, la cause
    écrite dans `SENTINEL_NOTE` serait fausse et ce test doit le dire.
    """
    for symbol in ("AAPL", "SAP"):
        for row in _refused_rows(symbol):
            assert row["inTheMoney"] is True, (symbol, row["contractSymbol"])


def test_the_at_the_money_point_SKIPS_the_sentinel_rather_than_serving_null():
    """Un ATM à `null` serait indiscernable d'une échéance sans ATM.

    Les lignes sentinelles sont ÉCARTÉES de la recherche du strike le plus
    proche du cours, jamais servies avec un `null` : il existe presque toujours
    un strike voisin qui porte une vraie IV, et le compte des écartées reste
    dans `coverage`.
    """
    data = fixture("AAPL")
    iso = data["expirations_frozen"][0]
    calls = data["chains"][iso]["calls"]
    spot = data["underlying"]["regularMarketPrice"]
    point = oc.at_the_money_point(calls, spot, "call", NOW)
    assert point is not None
    assert point["implied_volatility"] is not None
    assert point["implied_volatility"] > oc.IV_SENTINEL_CEILING
    # Un jeu composé UNIQUEMENT de sentinelles n'a pas d'ATM, et c'est la
    # bonne réponse : il n'y a aucune IV à servir.
    only = [{"strike": 100.0, "impliedVolatility": oc.IV_SENTINEL_MEASURED}]
    assert oc.at_the_money_point(only, 100.0, "call", NOW) is None


# ---------------------------------------------------------------------------
# 4. L'ÂGE — une valeur RÉELLE, mal datée. Jamais nullée.
# ---------------------------------------------------------------------------


def test_a_STALE_point_keeps_its_value_and_carries_its_age():
    """Le défaut dominant de cette source est l'âge, pas le zéro.

    43,73 % des lignes mesurées n'avaient pas traité depuis plus de 7 jours.
    Elles ne sont pourtant PAS nullées : un échange qui a eu lieu est un fait,
    et fabriquer une absence là où il y a une donnée datée serait l'erreur
    symétrique de servir un `0.0` pour un `null`. Le payload porte l'âge.
    """
    stale_seen = 0
    for symbol in ("AAPL", "SAP"):
        payload = _built_payload(symbol)
        for point in payload["skew"]["points"]:
            assert point["age_days"] is not None
            assert point["as_of"] is not None
            assert point["stale"] is (point["age_days"] > oc.STALE_AFTER_DAYS)
            if point["stale"]:
                stale_seen += 1
                # LA garde : une valeur présente, pas un `null`.
                assert point["implied_volatility"] is not None
    assert stale_seen > 0, (
        "aucune ligne périmée dans les fixtures : le script d'extraction est "
        "censé échouer dans ce cas, le relancer"
    )


def test_an_ABSENT_trade_date_gives_null_and_NOT_a_zero_age():
    """`age_days: 0.0` dirait « a traité à l'instant ». C'est l'inverse du sens.

    Une date de dernier échange absente est une absence, et la doctrine du
    dépôt l'interdit de valoir zéro. `stale` reste `null` lui aussi — on ne
    peut pas juger de la fraîcheur d'une date qu'on n'a pas.
    """
    for absent in ({}, {"lastTradeDate": None}, {"lastTradeDate": float("nan")}):
        assert oc.age_days(absent.get("lastTradeDate"), NOW) is None, absent
        point = oc.contract_point({**absent, "strike": 1.0}, 1.0, "call", NOW)
        assert point["age_days"] is None
        assert point["stale"] is None


def test_the_term_structure_SAYS_when_its_points_are_not_all_fresh():
    """Une courbe faite de points datés de marchés différents n'est pas une courbe.

    C'est la règle de `/macro/us/curve` (« une courbe est UNE séance ») portée
    ici par un drapeau plutôt que par une exclusion : les points périmés
    restent servis, et `points_all_fresh` dit que la courbe n'est pas homogène.
    Même famille que `pair_consistent` et `gap_sum_closes`.
    """
    payload = _built_payload("AAPL")
    term = payload["term_structure"]
    assert term["points_served"] == len(term["points"])
    computed = sum(1 for p in term["points"] if p["stale"])
    assert term["points_stale"] == computed
    assert term["points_all_fresh"] is (computed == 0)
    # Un point dont une seule jambe est périmée est périmé : deux moitiés de
    # dates différentes ne font pas un point comparable.
    for point in term["points"]:
        ages = [
            leg["age_days"]
            for leg in (point["call_at_the_money"], point["put_at_the_money"])
            if leg is not None and leg["age_days"] is not None
        ]
        expected = None if not ages else max(ages) > oc.STALE_AFTER_DAYS
        assert point["stale"] is expected, point["expiration"]


def test_the_call_and_the_put_at_the_money_are_NEVER_averaged():
    """Deux contrats différents, deux IV, et leur moyenne ne cote nulle part.

    Le payload sert les deux jambes côte à côte. Fusionner les deux produirait
    un nombre qu'aucun contrat ne porte — la même faute que la somme pondérée
    à ρ=1 écartée par le module risque.
    """
    for point in _built_payload("AAPL")["term_structure"]["points"]:
        assert "call_at_the_money" in point and "put_at_the_money" in point
        assert "at_the_money" not in point
        assert "implied_volatility" not in point


# ---------------------------------------------------------------------------
# 5. LES DEUX VIDES DE LA SOURCE — et ils ne se confondent pas
# ---------------------------------------------------------------------------


def test_the_two_EMPTY_responses_of_the_source_are_INDISTINGUISHABLE_by_expirations():
    """Le constat qui justifie tout le reste, verrouillé sur fixtures réelles.

    Une cotation CONNUE sans options listées (`RIO.L`) et un symbole qui
    N'EXISTE PAS (`ZZZZ`) servent le MÊME tuple d'échéances vide. Un code qui
    déciderait sur `options` seul rendrait 200 avec un payload creux sur un
    symbole inexistant — exactement le défaut pour lequel la bascule yfinance
    1.x a été REFUSÉE le 2026-10-04, et il est déjà là en 0.2.66.
    """
    known = fixture("RIO.L")
    unknown = fixture("ZZZZ")
    assert known["expirations"] == []
    assert unknown["expirations"] == []
    assert known["expirations"] == unknown["expirations"]
    assert known["chains"] == {} and unknown["chains"] == {}


def test_only_the_QUOTE_BLOCK_of_the_SAME_READ_tells_them_apart():
    """Le discriminateur, et il est dans la même lecture.

    `0` clé de cotation pour un symbole inconnu, plusieurs dizaines avec un
    cours réel pour une cotation connue. C'est la parade du dépôt contre le faux
    vert ordre-dépendant appliquée d'avance : la sonde et la donnée sont la
    MÊME lecture, donc aucun second appel ne peut la contredire.
    """
    known = fixture("RIO.L")["underlying"]
    unknown = fixture("ZZZZ")["underlying"]
    assert unknown == {} or len(unknown) == 0
    assert len(known) > 20, len(known)
    assert known.get("regularMarketPrice") is not None
    assert known.get("currency")


def test_a_quotation_WITHOUT_listed_options_is_200_and_never_says_no_volatility():
    """200 et pas 404, et le texte ne dit jamais ce qu'il ne sait pas.

    La cotation existe, et ne pas porter d'options listées est un FAIT — même
    arbitrage que `no_proxy_filed` et que le statut halal jamais vérifié. Un 404
    se confondrait avec « symbole inconnu », qui est l'autre sortie de cette
    famille.

    Et le texte servi ne dit PAS « ce titre n'a pas de volatilité implicite » :
    il dit que la source ne liste rien sur CETTE cotation, et nomme le
    contre-exemple mesuré — `SAP` sert des options là où `SAP.DE` n'en sert
    aucune.
    """
    payload = _built_payload("RIO.L")
    assert payload["classification"] == oc.CLASS_NO_LISTED
    assert payload["unavailable_reason"] == oc.NO_LISTED_REASON
    assert payload["term_structure"]["points"] == []
    assert payload["skew"] is None
    assert payload["expirations"]["available"] == []
    note = payload["notes"]["no_listed_options"]
    assert "sur cette cotation" in note
    assert "SAP" in note and "SAP.DE" in note
    assert "pas une absence de volatilité implicite" in note
    # Le contre-exemple est VRAI, et la fixture le prouve plutôt que de le
    # répéter : SAP sert des échéances, RIO.L n'en sert aucune.
    assert fixture("SAP")["expirations"], "le contre-exemple du texte est faux"


def test_the_portfolio_ticker_is_RESOLVED_before_any_read():
    """`AIXA` n'est pas un symbole Yahoo, et c'est une ligne réellement détenue.

    Sans résolution, la fiche d'une position du portefeuille sortirait en 404
    alors que la bonne réponse est « cette cotation ne porte pas d'options
    listées ». Le mapping est celui du dépôt, pas un second.
    """
    from app.services.ticker_mapping import resolve_quote_ticker

    assert resolve_quote_ticker("AIXA") == "AIXA.DE"
    payload = oc.empty_payload(
        requested_symbol="AIXA",
        resolved_symbol="AIXA.DE",
        underlying=fixture("RIO.L")["underlying"],
        volatility_payload=None,
        volatility_unavailable_reason=None,
        now=NOW,
    )
    # Les DEUX sont servis : le ticker demandé et celui réellement lu. Servir
    # le seul résolu ferait répondre « AIXA.DE » à qui a demandé « AIXA ».
    assert payload["symbol"] == "AIXA"
    assert payload["resolved_symbol"] == "AIXA.DE"


# ---------------------------------------------------------------------------
# 6. LA CONFRONTATION — deux bases étiquetées, UNE seule unité
# ---------------------------------------------------------------------------

# Le bloc `garch` tel que `/volatility` le sert : la volatilité annualisée est
# un POURCENTAGE. Copié de la forme réelle, pas inventé — cf. `_null_garch`.
GARCH_OK = {
    "as_of": "2026-10-09",
    "garch": {"volatility": {"daily_pct": 1.40, "annualized_pct": 22.16}},
}
GARCH_NULL = {
    "as_of": "2026-10-09",
    "garch": {"volatility": {"daily_pct": None, "annualized_pct": None},
              "degraded_reason": "fit_not_converged"},
}


def test_the_two_legs_of_the_comparison_SHARE_ONE_unit_label():
    """LE piège le plus coûteux du bloc, et il est mesuré ailleurs dans le dépôt.

    La source sert l'IV en FRACTION (0,2345) ; `/volatility` sert son GARCH en
    POURCENTAGE (22,16). C'est trait pour trait le ratio de frais d'ISDW
    (`0.006` contre `0.6`) et le facteur 100 des cotations en pence : deux fois
    le même nombre dans deux unités, donc une soustraction plausible et fausse
    d'un facteur 100.

    Le test ne relit pas une étiquette, il recalcule la conversion ET compare
    les deux étiquettes : une seule constante les porte, donc en changer une
    sans l'autre est impossible.
    """
    payload = _built_payload("AAPL", volatility_payload=GARCH_OK)
    comparison = payload["comparison"]
    implied = comparison["implied"]
    model = comparison["realized_model"]
    assert implied["unit"] == model["unit"] == oc.UNIT_ANNUALIZED_PCT
    assert implied["value"] == pytest.approx(
        implied["value_source_fraction"] * 100.0
    )
    # L'ordre de grandeur, pour que le facteur 100 se voie si la conversion
    # disparaissait : une IV annualisée servie en fraction serait sous 5.
    assert implied["value"] > 5.0
    assert comparison["difference_points"] == pytest.approx(
        implied["value"] - model["value"]
    )
    assert comparison["difference_unit"] == "points de volatilité annualisée"


def test_the_two_BASES_are_LABELLED_and_the_horizons_DISAGREE():
    """Deux grandeurs sous deux noms, et le désaccord d'horizon est SERVI.

    Même forme que les deux bases de l'écart ROIC − WACC. `comparable` est
    toujours faux sur `horizon_mismatch` : la jambe implicite court jusqu'à
    l'échéance, la jambe modèle prévoit la séance suivante. Les deux sont
    annualisées, donc la soustraction a un sens d'unité — pas de fenêtre.
    """
    comparison = _built_payload("AAPL", volatility_payload=GARCH_OK)["comparison"]
    assert "anticipation de prix" in comparison["implied"]["basis"]
    assert "historique observé" in comparison["realized_model"]["basis"]
    assert comparison["implied"]["basis"] != comparison["realized_model"]["basis"]
    assert comparison["implied"]["horizon"] == "jusqu'à l'échéance"
    assert comparison["realized_model"]["horizon"] == "H+1"
    assert comparison["comparable"] is False
    assert "horizon_mismatch" in comparison["mismatches"]
    # La règle de sélection de la jambe implicite est SERVIE : c'est l'échéance
    # la plus proche, et rien d'autre. Choisir « la plus liquide » serait un
    # arbitrage financier que ce module ne prend pas.
    assert comparison["implied"]["leg_selection"].startswith("échéance la plus proche")
    assert comparison["implied"]["days_to_expiry"] is not None


def test_one_REFUSED_leg_never_erases_the_OTHER():
    """Un refus d'une moitié ne doit pas effacer l'autre.

    Mesuré : TTAN ne totalise 457 séances contre les 1 000 exigées par
    `min_sessions_garch`, donc la jambe historique sort à `null` avec sa raison
    — et la jambe implicite, elle, vit. Symétriquement, une cotation sans
    options listées garde son GARCH.
    """
    # Jambe modèle refusée, jambe implicite vivante.
    comparison = _built_payload(
        "AAPL", volatility_unavailable_reason="insufficient_history_for_garch"
    )["comparison"]
    assert comparison["implied"]["value"] is not None
    assert comparison["realized_model"]["value"] is None
    assert (
        comparison["realized_model"]["unavailable_reason"]
        == "insufficient_history_for_garch"
    )
    assert comparison["difference_points"] is None

    # Garde du modèle qui tombe : la raison vient du bloc `garch` lui-même,
    # pas d'une raison inventée ici.
    comparison = _built_payload("AAPL", volatility_payload=GARCH_NULL)["comparison"]
    assert comparison["realized_model"]["unavailable_reason"] == "fit_not_converged"

    # Jambe implicite refusée, jambe modèle vivante.
    comparison = _built_payload("RIO.L", volatility_payload=GARCH_OK)["comparison"]
    assert comparison["implied"]["value"] is None
    assert comparison["realized_model"]["value"] == 22.16
    assert comparison["difference_points"] is None


def test_a_STALE_implied_leg_is_NAMED_in_the_mismatches():
    """Un écart dont une jambe est périmée se lit avec cette information.

    L'écart reste servi — la valeur est réelle — mais `implied_leg_stale`
    rejoint `mismatches`. Nommer le défaut d'une mesure servie est la règle de
    `currency_mismatch` et de `close_time_mismatch` du bloc risque.
    """
    fresh = oc.comparison_block(
        {"implied_volatility": 0.25, "stale": False, "as_of": "x", "age_days": 1.0},
        "2026-10-16", 6, GARCH_OK, None,
    )
    stale = oc.comparison_block(
        {"implied_volatility": 0.25, "stale": True, "as_of": "x", "age_days": 90.0},
        "2026-10-16", 6, GARCH_OK, None,
    )
    assert "implied_leg_stale" not in fresh["mismatches"]
    assert "implied_leg_stale" in stale["mismatches"]
    # L'écart lui-même ne change pas : c'est la même soustraction, documentée
    # autrement. Nuller sur l'âge fabriquerait une absence.
    assert stale["difference_points"] == fresh["difference_points"]


# ---------------------------------------------------------------------------
# 7. LES REFUS, PAR CHAMP — chacun atteignable et nommé
# ---------------------------------------------------------------------------


def test_every_REFUSED_field_is_SERVED_with_its_reason_and_none_is_dead_code():
    """Un refus inatteignable est du code mort qui se lit comme une garantie.

    Les cinq refus sont servis dans le payload, chacun avec une raison NOMMÉE,
    et aucun n'est approché par un chiffre voisin : une approximation ressemble
    trait pour trait à une mesure.
    """
    expected = {
        "greeks",
        "implied_volatility_rank",
        "skew_measure",
        "constant_maturity_implied_volatility",
        "put_call_ratio",
    }
    assert set(oc.REFUSED_FIELDS) == expected
    for symbol in ("AAPL", "RIO.L"):
        refused = _built_payload(symbol)["refused"]
        assert set(refused) == expected, symbol
        for field, reason in refused.items():
            assert reason and len(reason) > 80, (symbol, field)
            # La raison doit dire POURQUOI, pas seulement que c'est refusé.
            assert any(
                marker in reason.lower()
                for marker in ("ne sert", "exige", "demanderait", "n'archive", "lu partout")
            ), (symbol, field)
    # Le refus du scalaire de skew est répété À CÔTÉ de la courbe : c'est là
    # qu'un lecteur cherchera le nombre, pas dans un bloc `refused` global.
    skew = _built_payload("AAPL")["skew"]
    assert skew["skew_measure"] is None
    assert skew["skew_measure_unavailable_reason"] == oc.REFUSED_FIELDS["skew_measure"]


def test_the_skew_is_BOUNDED_to_the_moneyness_band_and_SAYS_so():
    """Servir la chaîne entière noierait les points vivants ; la tronquer sans
    le dire serait pire.

    La bande 80-120 % est servie dans le payload, avec le compte de points et
    le taux de points périmés — mesuré, elle concentre la fraîcheur (23,30 % de
    lignes au-delà de 7 jours contre 43,73 % sur toute la chaîne).
    """
    data = fixture("AAPL")
    payload = _built_payload("AAPL")
    skew = payload["skew"]
    spot = data["underlying"]["regularMarketPrice"]
    assert skew["moneyness_band"] == [oc.MONEYNESS_BAND_LOW, oc.MONEYNESS_BAND_HIGH]
    assert skew["points_served"] == len(skew["points"])
    assert skew["points_served"] > 0
    for point in skew["points"]:
        assert oc.MONEYNESS_BAND_LOW <= point["moneyness"] <= oc.MONEYNESS_BAND_HIGH
        assert point["moneyness"] == pytest.approx(point["strike"] / spot)
    # La chaîne complète est strictement plus large : la borne retire
    # réellement quelque chose, donc elle doit être dite.
    total = sum(
        len(c["calls"]) + len(c["puts"]) for c in data["chains"].values()
    )
    assert skew["points_served"] < total
    assert payload["coverage"]["contracts"] == total


def test_no_rate_is_ever_computed_on_ZERO_lines():
    """Un taux calculé sur zéro ligne n'est pas un taux de zéro.

    C'est la règle `null ≠ 0` appliquée aux compteurs eux-mêmes : sur une
    cotation sans options listées, les taux sont `null` et les comptes sont
    `0` — un `0,0 %` de sentinelles sur une chaîne vide se lirait comme une
    chaîne parfaitement propre.
    """
    coverage = _built_payload("RIO.L")["coverage"]
    assert coverage["contracts"] == 0
    assert coverage["implied_volatility_sentinel"] == 0
    assert coverage["implied_volatility_sentinel_rate"] is None
    assert coverage["stale_rate"] is None
    assert coverage["age_days_max"] is None


# ---------------------------------------------------------------------------
# 8. PLOMBERIE — cache, TTL, MCP, enveloppe
# ---------------------------------------------------------------------------


def test_the_cache_key_carries_a_SHAPE_VERSION_and_the_requested_expiration():
    """Deux exigences, et la seconde est moins évidente.

    La version de forme empêche un correctif de n'atteindre que les entrées
    écrites après le déploiement — invariant du dépôt. Et l'échéance demandée
    entre dans la clé parce qu'elle CHOISIT le skew servi, donc qu'elle change
    le payload : deux échéances ne peuvent pas partager une entrée, c'est la
    règle d'`auto_adjust` dans le namespace des séries de prix.
    """
    nearest = build_implied_volatility_cache_key("AAPL", None)
    dated = build_implied_volatility_cache_key("AAPL", "2026-12-18")
    other = build_implied_volatility_cache_key("AAPL", "2027-01-15")
    assert oc.SHAPE_VERSION.upper() in nearest
    assert nearest != dated != other
    assert "NEAREST" in nearest
    assert "2026-12-18" in dated
    # Aucune date de séance dans la clé : c'est le TTL qui invalide ici, la
    # réponse étant fonction de l'INSTANT et non de la dernière séance close.
    assert datetime.now(tz=timezone.utc).date().isoformat() not in nearest


def test_the_TTL_exists_under_its_OWN_key_and_is_SHORT_because_the_payload_is_PRICES():
    """Nouvelle famille, nouvelle clé — et une durée qui a une raison.

    15 minutes, comme `valuation`, et pour la même raison : le payload est fait
    de prix, donc il vieillit à la vitesse du marché. Pas de TTL en dur, et pas
    rangé sous `risk` (7 jours) qui ferait vivre la chaîne d'une séance entière.
    """
    assert "option_chain" in CACHE_TTL
    assert CACHE_TTL["option_chain"] == 900
    assert CACHE_TTL["option_chain"] == CACHE_TTL["valuation"]
    assert CACHE_TTL["option_chain"] < CACHE_TTL["risk"]
    # La justification est en commentaire DANS `config.py`, pas seulement ici.
    config = (REPO_ROOT / "app" / "config.py").read_text(encoding="utf-8")
    block = config[config.index('"fundamentals_ttm"'): config.index('"option_chain"')]
    assert "15 minutes" in block or "15 min" in block


def test_the_MCP_tool_is_counted_by_MODULE_and_its_name_is_found_by_SWEEP():
    """Compté par MODULE, jamais sur le total global — et aucun nom DEVINÉ.

    Un compteur global mesure le travail des autres chantiers : deux PR du
    2026-10-05 ont rougi sur le total d'outils sans en avoir ajouté un seul.
    Et l'existence de l'outil est vérifiée par BALAYAGE des noms enregistrés,
    pas en interdisant un nom qu'on aurait supposé.
    """
    from mcp.server.fastmcp import FastMCP

    from app.mcp_tools_ticker import register

    server = FastMCP("test")
    register(server)
    tools = run(server.list_tools())
    names = [t.name for t in tools]
    assert len(tools) == 57, (  # + `ticker_fundamentals_as_of` (R121-1, lecture : filtre les companyfacts deja lus a une date, n'ecrit rien), puis `ticker_industry_reference` (R87, lecture : relit un jeu figé, n'écrit rien), puis `ticker_event_study` (R82-1, lecture : calcule sur des séries déjà servies, n'écrit rien), puis `ticker_technicals` (R32-1, lecture), puis `ticker_tear_sheet` (R31-1, lecture), puis `ticker_equity_valuation` (R36-1, lecture : calcule sur des données déjà servies, n'écrit rien), puis `ticker_also_viewed` (R37-1, lecture : relaie l'ordre de Yahoo, n'écrit rien), puis `ticker_comment_letters` (R39-1, lecture : relit l'index déjà caché, n'écrit rien), puis `ticker_off_exchange_volume` (R41-1, lecture : relaie FINRA, n'écrit rien), puis `ticker_intraday_volatility` (R48-1, lecture : calcule sur la série horaire déjà servie, n'écrit rien), puis `ticker_earnings_documents` (13-2b, lecture : relaie le texte d'un dépôt SEC, n'écrit rien), puis `ticker_islamic_funds` (R14-1, lecture : relaie les N-PORT de la SEC, n'écrit rien), puis `ticker_presented_statements` (R34-1b, lecture : relit le jeu reconstruit, n'écrit rien), puis `ticker_fails_to_deliver` (R40-1b, lecture : relit le jeu reconstruit, n'écrit rien), puis `ticker_revenue_segments` (R35-1b, lecture : relit le jeu reconstruit, n'écrit rien), puis `ticker_tenk_sections` (R47-1b, lecture : relit le jeu reconstruit, n'écrit rien) , puis `ticker_short_volume` (Parallèle P7, lecture : relaie le volume short quotidien de FINRA, n'écrit rien), puis `markets_esef_filings`, `markets_esef_coverage` et `ticker_esef_filings` (R91, lecture : relaient l'index public de filings.xbrl.org et une couverture mesuree, n'ecrivent rien), puis `ticker_shariah_ratios` (3-1b, lecture : relaie les ratios MSCI et S&P calcules sur les etats Yahoo, n'ecrit rien)
        "compteur du MODULE `mcp_tools_ticker`, pas le total global"
    )
    assert len(set(names)) == len(names), "deux outils portent le même nom"
    # Le BALAYAGE : un seul outil de cette famille, trouvé par son sujet et non
    # par un nom supposé.
    family = [n for n in names if "implied" in n or "option" in n]
    assert family == ["ticker_implied_volatility"], family


def test_the_route_is_WRAPPED_like_every_other_ticker_endpoint():
    """`{source, data, symbol, family}` — l'invariant d'enveloppe du dépôt.

    `/ticker/{s}/ohlcv` sert `data` comme une liste directe et `/portfolio` est
    plat ; cette route n'est ni l'un ni l'autre. Le test lit le code de la
    route plutôt que d'appeler le réseau.
    """
    import inspect

    from app.routes import ticker as ticker_routes

    source = inspect.getsource(ticker_routes.get_implied_volatility)
    for key in ('"source": "yfinance"', '"data": data', '"symbol"', '"family"'):
        assert key in source, key
    assert '"family": "implied_volatility"' in source
    paths = _served_route_texts()
    assert paths["description de la route"], "la route ne sert aucune description"


def test_the_source_read_uses_the_PRIVATE_underlying_and_says_WHY():
    """L'attribut privé est assumé, documenté, et sa dégradation est prudente.

    `Ticker.options` efface la différence entre les deux vides ; seul
    `_underlying` la porte. La lecture d'un attribut privé est le même
    arbitrage que `Ticker._analysis._earnings_trend`, et le code doit porter sa
    raison — sans quoi la prochaine session le « nettoiera ».
    """
    import inspect

    from app.services.yfinance_service import YFinanceService

    source = inspect.getsource(YFinanceService.get_option_chain)
    assert "_underlying" in source
    # La dégradation va dans le sens PRUDENT : un `_underlying` absent est
    # traité comme un symbole inconnu, donc un 404, jamais un 200 creux.
    assert "or {}" in source
    # Et la méthode n'appelle PAS `.info` : le cours vient du bloc de cotation
    # de la MÊME lecture. C'est la parade du dépôt contre le faux vert
    # ordre-dépendant, et un second appel la détruirait.
    assert ".info" not in source
    # La raison de l'attribut privé est documentée à côté de la méthode, sans
    # quoi la prochaine session le « nettoiera » en toute bonne foi.
    full = inspect.getsource(YFinanceService)
    preamble = full[: full.index("async def get_option_chain")]
    assert "_underlying" in preamble.split("get_funds_data")[-1]
