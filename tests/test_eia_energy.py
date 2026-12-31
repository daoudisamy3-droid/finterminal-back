"""Énergie EIA : parsing des rapports publics, client, API v2, routes, MCP.

DEUX NATURES DE FIXTURE, ET LE NOM DE FICHIER LES SÉPARE
--------------------------------------------------------
- `tests/fixtures/eia/reports.json` — les OCTETS RÉELS de
  `ir.eia.gov/wpsr/table{1,2,4}.csv` et `ir.eia.gov/ngs/wngsr.csv`, figés le
  2026-09-17 par `python -m scripts.extract_eia_fixtures`. Aucune clé n'a été
  nécessaire ; leurs `Last-Modified` sont figés avec eux.
- `tests/fixtures/eia/api_v2_weekly_stocks_FROM_DOCS.json` — une réponse de
  l'API v2 **CONSTRUITE DEPUIS LA DOCUMENTATION**, parce qu'`api.eia.gov` rend
  403 `API_KEY_MISSING` sur tout chemin sans clé : aucune réponse v2 réelle
  n'existe dans ce dépôt. Le suffixe `_FROM_DOCS` est là pour qu'on ne
  confonde jamais les deux, et les tests qui s'appuient dessus le disent dans
  leur nom.

Hors réseau : tout passe par `httpx.MockTransport`.
"""

from __future__ import annotations

import asyncio
import csv
import io
import json
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.config import CACHE_TTL
from app.routes.macro import router
from app.services import eia_energy as energy
from app.services.eia import (
    EIA_LIMITER,
    NGSR_CACHE_VERSION,
    SEASONAL_CACHE_VERSION,
    WPSR_CACHE_VERSION,
    EiaClient,
)
from app.services.rate_limiter import RateLimiter
from tests.conftest import FakeCache, attach_mock

FIXTURE_DIR = Path(__file__).parent / "fixtures" / "eia"
REPORTS = json.loads((FIXTURE_DIR / "reports.json").read_text(encoding="utf-8"))
V2_FROM_DOCS = json.loads(
    (FIXTURE_DIR / "api_v2_weekly_stocks_FROM_DOCS.json").read_text(encoding="utf-8")
)

# La semaine du rapport figé, et le jour où il a été relevé.
PERIOD_END = date(2026, 9, 11)
EXTRACTED_ON = date.fromisoformat(REPORTS["extracted_on"])


def run(coro):
    return asyncio.run(coro)


class MemoryCache(FakeCache):
    enabled = True

    def __init__(self) -> None:
        self.store: dict[str, Any] = {}
        self.ttls: dict[str, int] = {}

    async def get(self, key):
        return self.store.get(key)

    async def set(self, key, value, ttl):
        self.store[key] = json.loads(json.dumps(value))
        self.ttls[key] = ttl


class EiaReplay:
    """Rejoue les octets figés, et l'API v2 depuis la fixture documentaire."""

    def __init__(
        self,
        down: set[str] | None = None,
        status: int = 503,
        v2_status: int = 200,
    ) -> None:
        self.requests: list[httpx.Request] = []
        self.down = down or set()
        self.status = status
        self.v2_status = v2_status

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        path = request.url.path
        if request.url.host == "api.eia.gov":
            if self.v2_status != 200:
                return httpx.Response(
                    self.v2_status,
                    json={
                        "error": {
                            "code": "API_KEY_INVALID",
                            "message": "An invalid api_key was supplied.",
                        }
                    },
                )
            return httpx.Response(200, json=V2_FROM_DOCS)
        if path in self.down:
            return httpx.Response(self.status, text="nope")
        if path.startswith("/wpsr/table"):
            number = path.removeprefix("/wpsr/table").removesuffix(".csv")
            entry = REPORTS["wpsr"].get(number)
            if entry is None:
                return httpx.Response(403, text="forbidden")
            return httpx.Response(
                200,
                content=entry["text"].encode(energy.CSV_ENCODING),
                headers={
                    "content-type": "text/plain",
                    "last-modified": entry["last_modified"],
                },
            )
        if path == "/ngs/wngsr.csv":
            entry = REPORTS["ngs"]
            return httpx.Response(
                200,
                content=entry["text"].encode(energy.CSV_ENCODING),
                headers={
                    "content-type": "text/plain",
                    "last-modified": entry["last_modified"],
                },
            )
        return httpx.Response(404, text="not found")


def make_client(
    replay: EiaReplay, cache=None, api_key: str | None = None
) -> EiaClient:
    client = EiaClient(
        cache=cache or FakeCache(),
        api_key=api_key,
        limiter=RateLimiter(1000.0, capacity=1000),
    )
    attach_mock(client, replay)
    return client


@pytest.fixture
def app_client(monkeypatch) -> TestClient:
    def _build(api_key: str | None = None, replay: EiaReplay | None = None):
        app = FastAPI()
        app.include_router(router)
        app.state.cache = FakeCache()
        app.state.eia = make_client(replay or EiaReplay(), api_key=api_key)
        return TestClient(app)

    return _build


# --- Ce que la mesure sans clé a réellement établi ---------------------------


def test_the_frozen_reports_were_fetched_WITHOUT_ANY_KEY():
    """La provenance est dans la fixture, pas seulement dans un commentaire.

    C'est la pièce centrale du chantier : tout ce qui est servi par défaut
    vient d'une source publique, mesurée à 200 sans clé.
    """
    assert REPORTS["provenance"] == "ir.eia.gov, HTTP 200 sans aucune clé"
    assert set(REPORTS["wpsr"]) == {"1", "2", "4"}
    assert REPORTS["ngs"]["path"] == "ngs/wngsr.csv"


def test_the_v2_fixture_says_out_loud_that_it_is_NOT_a_measurement():
    """Le seul garde-fou contre la confusion des deux natures de preuve."""
    assert "CONSTRUITE DEPUIS LA DOCUMENTATION" in V2_FROM_DOCS["_provenance"]
    assert "API_KEY_MISSING" in V2_FROM_DOCS["_provenance"]
    # Et le nom du fichier le dit aussi, pour qui ne l'ouvre pas.
    assert "FROM_DOCS" in "api_v2_weekly_stocks_FROM_DOCS.json"


def test_the_route_names_of_the_v2_api_are_declared_verified_by_a_measure():
    """Le drapeau valait `False` tant qu'aucune clé n'existait.

    Il passe à `True` sur mesure (R25, 2026-11-28,
    `docs/phase0/eia-saisonnier.md`) : la production sert les sept séries par
    les deux routes, et leurs moyennes égalent celles recalculées sur
    l'historique public. Le gel qui le prouve est relu ici, hors réseau.
    """
    measure = json.loads(
        (Path(__file__).resolve().parent.parent / "docs" / "phase0"
         / "eia-saisonnier.json").read_text(encoding="utf-8")
    )
    assert measure["passed"] is True
    assert {row["key"] for row in measure["series"]} == {
        m.key for m in energy.PETROLEUM_METRICS if m.v2_series
    }
    assert all(row["c1"] and row["c2"] and row["c3"] for row in measure["series"])
    assert energy.V2_ROUTE_VERIFIED is True


def test_every_v2_series_id_is_one_that_was_verified_on_an_eia_page():
    """Liste EXPLICITE et figée : chaque identifiant a été relevé un par un.

    Méthode (2026-09-17, sans clé) : la fiche
    `eia.gov/dnav/pet/hist/LeafHandler.ashx?n=PET&s=<id>&f=W` rend un titre
    qui NOMME la série et son unité ; un identifiant inventé rend « Natural
    Gas and Petroleum Navigator Error Page ». Contrôle négatif compris
    (`WCESTUS1X` et `ZZZZNOTREAL` -> page d'erreur), donc la méthode
    distingue bien.
    """
    verified = {
        "WCESTUS1",                # Weekly U.S. Ending Stocks excluding SPR of Crude Oil
        "W_EPC0_SAX_YCUOK_MBBL",   # Weekly Cushing, OK Ending Stocks excluding SPR
        "WGTSTUS1",                # Weekly U.S. Ending Stocks of Total Gasoline
        "WDISTUS1",                # Weekly U.S. Ending Stocks of Distillate Fuel Oil
        "WCRFPUS2",                # Weekly U.S. Field Production of Crude Oil
        "WCRNTUS2",                # Weekly U.S. Net Imports of Crude Oil
        "WPULEUS3",                # Weekly U.S. Percent Utilization of Refinery Capacity
    }
    used = {m.v2_series for m in energy.PETROLEUM_METRICS if m.v2_series}
    assert used == verified


# --- Encodage : le piège fatal ----------------------------------------------


def test_two_of_the_three_wpsr_tables_are_NOT_utf8():
    """Mesure, pas supposition. Un décodage UTF-8 perd le tableau ENTIER.

    `table4` est du pur ASCII : un test écrit sur lui seul passerait, et le
    défaut n'apparaîtrait que sur les deux autres. C'est la raison d'être de
    ce test.
    """
    not_utf8 = []
    for number, entry in REPORTS["wpsr"].items():
        raw = entry["text"].encode(energy.CSV_ENCODING)
        try:
            raw.decode("utf-8")
        except UnicodeDecodeError:
            not_utf8.append(number)
    assert sorted(not_utf8) == ["1", "2"]
    # L'octet fautif, nommé : tiret demi-cadratin windows-1252.
    assert 0x96 in set(REPORTS["wpsr"]["1"]["text"].encode(energy.CSV_ENCODING))
    assert energy.CSV_ENCODING == "cp1252"


def test_the_client_decodes_in_cp1252_and_not_from_the_content_type_header():
    """`resp.text` retomberait sur utf-8 (`text/plain` sans charset) et
    remplacerait l'octet par U+FFFD — un tableau lisible mais altéré."""
    replay = EiaReplay()
    client = make_client(replay)
    report = run(client.get_petroleum_report())
    assert "�" not in report["raw"]["1"]
    assert "–" in report["raw"]["1"]  # le vrai tiret demi-cadratin
    run(client.close())


# --- Géométrie des en-têtes -------------------------------------------------


def test_the_three_first_dated_columns_are_week_previous_and_year_ago():
    """L'invariant qui remplace un index de colonne en dur.

    Les positions diffèrent d'un tableau à l'autre (1/2/5, 2/3/5, 1/2/4) ;
    c'est l'ORDRE des dates qui est stable. Toutes portent la même semaine.
    """
    positions = {}
    for number, entry in REPORTS["wpsr"].items():
        table = energy.parse_wpsr_table(
            int(number), entry["text"], energy.WPSR_TABLES[int(number)]
        )
        assert table is not None
        cols = table.columns
        assert cols.current_date == PERIOD_END
        assert cols.previous_date == PERIOD_END - timedelta(days=7)
        assert cols.year_ago_date < cols.previous_date
        positions[number] = (cols.current, cols.previous, cols.year_ago)
    assert positions == {"1": (1, 2, 5), "2": (2, 3, 5), "4": (1, 2, 4)}
    # Trois géométries pour trois tableaux : un index en dur serait faux sur
    # deux d'entre eux.
    assert len(set(positions.values())) == 3


def test_a_repeated_current_date_is_refused_as_a_year_ago_column():
    """Plusieurs en-têtes répètent la semaine courante pour ouvrir un bloc de
    moyennes 4 semaines. Sans la garde d'ordre strict, une moyenne de 4
    semaines serait servie sous l'étiquette « il y a un an »."""
    header = ["STUB_1", "9/11/26", "9/4/26", "Difference", "9/11/26"]
    assert energy.read_header_columns(header) is None
    good = ["STUB_1", "9/11/26", "9/4/26", "Difference", "9/12/25"]
    assert energy.read_header_columns(good) is not None


def test_table2_really_does_carry_ambiguous_row_keys_and_names_them():
    """Mesuré : les cinq lignes PADD se répètent sous quatre sections de
    `table2`, donc un couple (section, libellé) ne les distingue pas. Aucune
    métrique servie n'en est une, mais le doublon est NOMMÉ."""
    table = energy.parse_wpsr_table(2, REPORTS["wpsr"]["2"]["text"], 2)
    assert len(table.duplicate_keys) == 10
    assert ("Refiner Inputs and Utilization", "East Coast (PADD 1)") in table.duplicate_keys
    served = {m.stub for m in energy.PETROLEUM_METRICS}
    assert not served & set(table.duplicate_keys)


def test_the_row_number_prefix_is_stripped_because_it_renumbers():
    assert energy._norm_stub("(7)     Net Imports (Including SPR)") == (
        "Net Imports (Including SPR)"
    )
    assert energy._norm_stub("Crude Oil Supply ") == "Crude Oil Supply"
    assert energy._norm_stub("  Nonsalt") == "Nonsalt"


# --- Valeurs pétrole servies ------------------------------------------------


def _tables() -> dict[int, energy.WpsrTable]:
    out = {}
    for number, entry in REPORTS["wpsr"].items():
        n = int(number)
        out[n] = energy.parse_wpsr_table(n, entry["text"], energy.WPSR_TABLES[n])
    return out


def test_every_declared_metric_is_actually_found_in_the_real_report():
    """Dix métriques déclarées, dix servies. Un libellé mal orthographié
    sortirait en `row_not_found` et personne ne le verrait sans ce test."""
    series = energy.build_petroleum_series(_tables())
    assert set(series) == set(energy.PETROLEUM_METRIC_KEYS)
    assert len(series) == 10
    missing = {k: v["unavailable_reason"] for k, v in series.items() if v["status"] != "ok"}
    assert missing == {}


def test_the_values_are_those_of_the_report_of_2026_09_16():
    series = energy.build_petroleum_series(_tables())
    assert series["crude_commercial"]["value"] == 423.429
    assert series["crude_cushing"]["value"] == 21.482
    assert series["gasoline"]["value"] == 207.732
    assert series["distillate"]["value"] == 107.859
    assert series["crude_spr"]["value"] == 284.957
    assert series["total_ex_spr"]["value"] == 1251.248
    assert series["domestic_production"]["value"] == 13944.0
    assert series["crude_net_imports"]["value"] == 2227.0
    assert series["net_imports_total"]["value"] == -3740.0
    assert series["refinery_utilization"]["value"] == 96.8


def test_our_computed_changes_agree_with_the_columns_the_EIA_publishes():
    """LA VÉRIFICATION CROISÉE DU CHANTIER, et elle est faite AVANT de servir.

    On calcule les variations au lieu de recopier les colonnes du rapport,
    parce que `Percent Change` ne mesure pas la même chose d'un tableau à
    l'autre. Ce test confronte nos chiffres à ceux de l'EIA là où sa colonne
    est sans ambiguïté :

    - `table1`, bloc des stocks : `Difference` et `Percent Change` en
      positions 3 et 4 portent bien l'écart à la SEMAINE précédente ;
    - `table4` : la `Percent Change` de la position 5 porte l'écart à l'AN
      dernier, pas à la semaine.

    Écart maximal MESURÉ : **0,05 point**, et c'est exactement la demi-unité
    du dernier chiffre que l'EIA publie — elle arrondit à 0,1, nous à 0,01.
    Le brut commercial en est le cas limite : -0,640 / 424,069 = -0,1509 %,
    servi -0,15 chez nous et -0,2 chez l'EIA. La tolérance est donc 0,051 et
    pas « environ » : au-delà, ce ne serait plus un arrondi.
    """
    rows = {}
    reader = csv.reader(io.StringIO(REPORTS["wpsr"]["1"]["text"]))
    for row in reader:
        if row and row[0].strip().upper() == "STUB_1":
            if len(row) > 4 and row[4].strip() == "Percent Change":
                continue
            break
        if row:
            rows[energy._norm_stub(row[0])] = row
    weekly = {
        "Commercial (Excluding SPR)": "crude_commercial",
        "Total Motor Gasoline": "gasoline",
        "Distillate Fuel Oil": "distillate",
    }
    series = energy.build_petroleum_series(_tables())
    checked = 0
    for label, key in weekly.items():
        row = rows[label]
        reported_delta = energy.parse_number(row[3])
        reported_pct = energy.parse_number(row[4])
        assert abs(series[key]["change_1w"] - reported_delta) < 1e-6
        assert abs(series[key]["change_1w_pct"] - reported_pct) <= 0.051
        checked += 1
    assert checked == 3

    # Écart à l'an dernier, contre `table4`.
    t4 = {}
    for row in csv.reader(io.StringIO(REPORTS["wpsr"]["4"]["text"])):
        if row and row[0].strip().upper() != "STUB_1":
            t4[energy._norm_stub(row[0])] = row
    for label, key in (
        ("Commercial (Excluding SPR)", "crude_commercial"),
        ("Cushing", "crude_cushing"),
        ("Distillate Fuel Oil", "distillate"),
    ):
        reported = energy.parse_number(t4[label][5])
        assert abs(series[key]["change_1y_pct"] - reported) <= 0.051


def test_a_negative_base_yields_a_null_percentage_with_its_reason():
    """Les importations nettes valent -3 740 kb/j : le quotient est défini et
    sa LECTURE est inversée. Même garde que les fonds propres négatifs."""
    series = energy.build_petroleum_series(_tables())
    entry = series["net_imports_total"]
    assert entry["value"] < 0
    assert entry["change_1w"] == 19.0  # la variation absolue reste servie
    assert entry["change_1w_pct"] is None
    assert entry["change_1w_pct_unavailable_reason"] == "negative_base"
    assert entry["change_1y_pct"] is None
    # Les bases positives, elles, sortent un pourcentage.
    assert series["crude_commercial"]["change_1w_pct_unavailable_reason"] is None


def test_an_en_dash_is_not_zero():
    """L'EIA met un tiret là où un pourcentage n'a pas d'objet. `null != 0`."""
    assert energy.parse_number("–") is None
    assert energy.parse_number("") is None
    assert energy.parse_number("0") == 0.0
    assert energy.parse_number("1,536.205") == 1536.205
    assert energy.parse_number("-1,180") == -1180.0


def test_the_spr_is_served_apart_and_never_summed_into_the_commercial():
    """La réserve stratégique est une décision publique, pas un flux de
    marché. Les deux vivent côte à côte, jamais additionnés."""
    series = energy.build_petroleum_series(_tables())
    assert "réserve stratégique" in series["crude_spr"]["label"].lower()
    assert "hors réserve" in series["crude_commercial"]["label"].lower()
    assert series["crude_spr"]["value"] != series["crude_commercial"]["value"]


# --- Gaz : la moyenne 5 ans est GRATUITE ------------------------------------


def test_the_gas_report_publishes_its_own_five_year_average_without_a_key():
    """C'est l'asymétrie structurante du chantier : côté gaz, l'écart à la
    normale saisonnière ne coûte ni clé, ni historique, ni calcul."""
    gas = energy.parse_gas_storage(REPORTS["ngs"]["text"])
    total = next(r for r in gas["regions"] if r["key"] == "lower_48")
    assert total["stocks"] == 3298.0
    assert total["five_year_average"] == 3180.0
    assert total["deviation_vs_five_year"] == 118.0
    assert total["deviation_vs_five_year_pct"] == 3.7
    assert gas["five_year_window"] == "2021-25"


def test_no_petroleum_table_carries_a_five_year_average():
    """La contrepartie mesurée : aucun des trois tableaux lus n'a de colonne
    de moyenne pluriannuelle, d'où le besoin de l'API v2 côté pétrole."""
    for entry in REPORTS["wpsr"].values():
        low = entry["text"].lower()
        assert "5-year" not in low
        assert "five-year" not in low
        assert "average" not in low


def test_our_deviation_matches_the_percentage_the_EIA_publishes():
    """Recoupement : notre soustraction et le pourcentage de l'EIA disent la
    même chose sur les huit lignes."""
    gas = energy.parse_gas_storage(REPORTS["ngs"]["text"])
    for region in gas["regions"]:
        average = region["five_year_average"]
        ours = 100.0 * region["deviation_vs_five_year"] / average
        assert abs(ours - region["deviation_vs_five_year_pct"]) <= 0.05


def test_the_release_dates_are_READ_from_the_file_not_reconstructed():
    """Le WNGSR écrit sa propre date de publication ET la suivante. C'est ce
    qui VÉRIFIE la règle « jeudi 10:30 ET » au lieu de la supposer."""
    gas = energy.parse_gas_storage(REPORTS["ngs"]["text"])
    assert gas["period_end"] == "2026-09-11"
    assert gas["released_date"] == "2026-09-17"
    assert date.fromisoformat(gas["released_date"]).weekday() == 3  # jeudi
    assert "10:30" in gas["released_time_et"]
    assert gas["next_release_date"] == "2026-09-24"
    # Sept jours plus tard, donc hebdomadaire : vérifié, pas déduit.
    assert (
        date.fromisoformat(gas["next_release_date"])
        - date.fromisoformat(gas["released_date"])
    ).days == 7
    assert energy.GAS_RELEASE["weekday"] == "thursday"
    assert energy.GAS_RELEASE["time_et"] == "10:30"


def test_the_petroleum_report_is_published_on_a_WEDNESDAY():
    """Le WPSR n'écrit pas sa date : c'est son `Last-Modified` qui la porte,
    et il tombe bien un mercredi. Relayé tel quel, jamais converti en
    « 10:30 ET », qui serait une heure reconstruite."""
    for entry in REPORTS["wpsr"].values():
        iso = energy.http_date_to_iso(entry["last_modified"])
        assert iso is not None
        assert date.fromisoformat(iso[:10]).weekday() == 2  # mercredi
    assert energy.PETROLEUM_RELEASE["weekday"] == "wednesday"
    assert energy.http_date_to_iso("pas une date") is None
    assert energy.http_date_to_iso(None) is None


def test_the_salt_and_nonsalt_lines_are_components_never_addends():
    """Additionner les composantes AVEC leur total compterait deux fois."""
    gas = energy.parse_gas_storage(REPORTS["ngs"]["text"])
    by_key = {r["key"]: r for r in gas["regions"]}
    assert (
        by_key["south_central_salt"]["stocks"]
        + by_key["south_central_nonsalt"]["stocks"]
        == by_key["south_central"]["stocks"]
    )
    regions = ("east", "midwest", "mountain", "pacific", "south_central")
    assert sum(by_key[k]["stocks"] for k in regions) == by_key["lower_48"]["stocks"]


def test_an_unexpected_column_layout_degrades_that_region_only():
    text = (
        "Energy Information Administration\n"
        '"Working Gas in Underground Storage, Lower 48"\n'
        '"Released: September 17, 2026 at 10:30 a.m. (eastern time) for the '
        'Week Ending September 11, 2026"\n'
        '"Next Release: September 24, 2026"\n'
        'Region,Stocks\n'
        ',,,,,,,,,,,,,Year Ago (09/11/25),,,,,,5-Year (2021-25) Average\n'
        'East,"795","773","22","22","778","2.2","752","5.7"\n'
        'Total,"3,298"\n'
    )
    gas = energy.parse_gas_storage(text)
    by_key = {r["key"]: r for r in gas["regions"]}
    assert by_key["east"]["status"] == "ok"
    assert by_key["lower_48"]["status"] == "unavailable"
    assert by_key["lower_48"]["unavailable_reason"] == "unexpected_column_layout"


def test_an_unreadable_gas_file_returns_none_rather_than_an_empty_report():
    assert energy.parse_gas_storage("") is None
    assert energy.parse_gas_storage("rien du tout\npas de date\n") is None


# --- Moyenne saisonnière (logique pure) -------------------------------------


def test_the_seasonal_window_takes_ONE_observation_per_year():
    """Les semaines du WPSR glissent d'une année à l'autre : exiger la date
    exacte rendrait la moyenne vide. +/- 7 jours attrape exactement un relevé
    par année."""
    target = date(2026, 9, 11)
    obs = [(target.replace(year=y) + timedelta(days=d), 100.0 + y)
           for y in range(2021, 2026) for d in (0,)]
    out = energy.seasonal_average(obs, target)
    assert out["status"] == "ok"
    assert out["years_used"] == 5
    assert out["window"] == "2021-2025"
    assert out["average"] == pytest.approx(2123.0)


def test_a_seasonal_average_on_two_years_is_NOT_served():
    """« Moyenne 5 ans » sur deux années est un chiffre qui ne dit pas ce que
    son nom promet."""
    target = date(2026, 9, 11)
    obs = [(target.replace(year=y), 100.0) for y in (2024, 2025)]
    out = energy.seasonal_average(obs, target)
    assert out["status"] == "unavailable"
    assert out["unavailable_reason"] == "insufficient_history"
    assert out["years_used"] == 2
    assert out["years_required"] == energy.SEASONAL_MIN_YEARS == 4


def test_an_observation_outside_the_window_is_not_counted():
    target = date(2026, 9, 11)
    obs = [(target.replace(year=y) + timedelta(days=40), 100.0)
           for y in range(2021, 2026)]
    assert energy.seasonal_average(obs, target)["status"] == "unavailable"


def test_a_leap_day_target_does_not_raise():
    """29 février : `date.replace(year=...)` lève sur une année non bissextile."""
    out = energy.seasonal_average([], date(2024, 2, 29))
    assert out["status"] == "unavailable"


# --- API v2 : conversion d'unité, le piège du facteur 1 000 -----------------


def test_the_v2_values_are_CONVERTED_into_the_units_of_the_report():
    """LE PIÈGE LE PLUS COÛTEUX DU CHANTIER, et il est plausible.

    La fiche EIA de `WCESTUS1` dit « Thousand Barrels » ; le tableau 4 du même
    rapport sert `423.429`, soit des MILLIONS. Un écart à la moyenne calculé
    sans conversion serait faux d'un facteur 1 000 — et 423 429 barils d'écart
    a l'air d'un chiffre.

    Le dernier point de la fixture documentaire porte `423429` milliers, c'est
    à dire exactement les 423,429 millions du rapport RÉEL : c'est ce couple
    qui verrouille le facteur.
    """
    metric = next(
        m for m in energy.PETROLEUM_METRICS if m.v2_series == "WCESTUS1"
    )
    assert metric.v2_scale == energy.V2_SCALE_TO_REPORT == 0.001
    client = make_client(EiaReplay(), api_key="clé-de-test")
    history = run(client.get_seasonal_history(metric, EXTRACTED_ON))
    run(client.close())
    assert history is not None
    latest = dict(history)[PERIOD_END]
    assert latest == 423.429

    series = energy.build_petroleum_series(_tables())
    assert series["crude_commercial"]["value"] == latest
    # Le bloc saisonnier est donc dans la même unité que le rapport.
    block = energy.build_seasonal_block(
        series, {"crude_commercial": history}, PERIOD_END
    )
    entry = block["crude_commercial"]
    assert entry["status"] == "ok"
    assert entry["unit"] == energy.UNIT_MILLION_BARRELS
    assert 300 < entry["five_year_average"] < 500
    assert entry["deviation"] == pytest.approx(
        latest - entry["five_year_average"], abs=1e-3
    )


def test_the_v2_request_carries_the_documented_parameter_names():
    """Les noms viennent de la documentation ; un test les épingle pour qu'un
    « nettoyage » ne les réécrive pas en `series_id` ou `limit`."""
    replay = EiaReplay()
    client = make_client(replay, api_key="clé-de-test")
    metric = next(m for m in energy.PETROLEUM_METRICS if m.v2_series == "WCESTUS1")
    run(client.get_seasonal_history(metric, EXTRACTED_ON))
    run(client.close())
    request = replay.requests[-1]
    params = request.url.params
    assert params["frequency"] == "weekly"
    assert params["data[0]"] == "value"
    assert params["facets[series][]"] == "WCESTUS1"
    assert params["sort[0][column]"] == "period"
    assert params["sort[0][direction]"] == "desc"
    assert params["length"] == "5000"
    assert "offset" in params
    # La clé passe dans l'URL, comme la doc l'exige, et le chemin est celui
    # du registre (non vérifiable sans clé).
    assert params["api_key"] == "clé-de-test"
    assert request.url.path == "/v2/petroleum/stoc/wstk/data/"


def test_without_a_key_no_v2_call_is_ever_attempted():
    """Clé absente = source désactivée, pas une requête qui part chercher un
    403. Même règle que `_fred_usable`."""
    replay = EiaReplay()
    client = make_client(replay, api_key=None)
    assert client.api_v2_enabled is False
    assert run(client.get_seasonal_histories()) == {}
    metric = next(m for m in energy.PETROLEUM_METRICS if m.v2_series)
    assert run(client.get_seasonal_history(metric)) is None
    run(client.close())
    assert [r for r in replay.requests if r.url.host == "api.eia.gov"] == []


def test_a_403_on_the_v2_api_never_raises_and_never_kills_the_report():
    replay = EiaReplay(v2_status=403)
    client = make_client(replay, api_key="mauvaise-clé")
    metric = next(m for m in energy.PETROLEUM_METRICS if m.v2_series)
    assert run(client.get_seasonal_history(metric, EXTRACTED_ON)) is None
    # Et le rapport public, lui, répond.
    assert run(client.get_petroleum_report()) is not None
    run(client.close())


def test_a_series_without_a_v2_id_is_absent_from_the_seasonal_block():
    """`crude_spr` et `net_imports_total` n'ont pas d'identifiant vérifié :
    ils sont ABSENTS du bloc, pas présents avec une valeur inventée."""
    series = energy.build_petroleum_series(_tables())
    block = energy.build_seasonal_block(series, {}, PERIOD_END)
    assert "crude_spr" not in block
    assert "net_imports_total" not in block
    assert block["crude_commercial"]["unavailable_reason"] == "series_unreachable"


# --- Client : dégradation ---------------------------------------------------


def test_one_unreachable_table_degrades_its_metrics_only():
    """Un tableau sur trois en panne ne referme pas la réponse."""
    replay = EiaReplay(down={"/wpsr/table2.csv"})
    client = make_client(replay)
    report = run(client.get_petroleum_report())
    run(client.close())
    assert set(report["raw"]) == {"1", "4"}
    tables = {
        int(n): energy.parse_wpsr_table(int(n), t, energy.WPSR_TABLES[int(n)])
        for n, t in report["raw"].items()
    }
    series = energy.build_petroleum_series(tables)
    assert series["refinery_utilization"]["status"] == "unavailable"
    assert series["refinery_utilization"]["unavailable_reason"] == "table_unreachable"
    assert series["crude_cushing"]["status"] == "ok"


def test_all_tables_down_returns_none_not_an_empty_report():
    replay = EiaReplay(down={f"/wpsr/table{n}.csv" for n in (1, 2, 4)})
    client = make_client(replay)
    assert run(client.get_petroleum_report()) is None
    run(client.close())


def test_the_client_never_raises_on_a_network_error():
    def boom(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("réseau coupé")

    client = EiaClient(
        cache=FakeCache(), api_key="k", limiter=RateLimiter(1000.0, capacity=1000)
    )
    attach_mock(client, boom)
    assert run(client.get_petroleum_report()) is None
    assert run(client.get_gas_storage_report()) is None
    run(client.close())


def test_redirects_are_followed_because_ir_eia_gov_signs_its_urls():
    """Mesuré : `ir.eia.gov` rend un 302 vers une URL CloudFront SIGNÉE. Sans
    suivi, la réponse est un 302 à corps vide — un tableau vide servi comme
    une panne."""
    # Le vrai client, pas celui d'`attach_mock` : c'est le constructeur qui
    # porte le réglage, et un mock de transport le remplacerait.
    client = EiaClient(cache=FakeCache())
    try:
        assert client.client.follow_redirects is True
    finally:
        run(client.close())


def test_the_limiter_is_the_EIA_one_and_never_another_regulators():
    from app.services.cftc import CFTC_LIMITER
    from app.services.finra import FINRA_LIMITER
    from app.services.edgar import SEC_LIMITER

    client = EiaClient(cache=FakeCache())
    try:
        assert client.limiter is EIA_LIMITER
        assert client.limiter is not SEC_LIMITER
        assert client.limiter is not FINRA_LIMITER
        assert client.limiter is not CFTC_LIMITER
    finally:
        run(client.close())


# --- Cache ------------------------------------------------------------------


def test_each_cached_payload_carries_its_own_shape_version_and_ttl():
    cache = MemoryCache()
    replay = EiaReplay()
    client = make_client(replay, cache=cache, api_key="k")
    run(client.get_petroleum_report())
    run(client.get_gas_storage_report())
    metric = next(m for m in energy.PETROLEUM_METRICS if m.v2_series)
    run(client.get_seasonal_history(metric, EXTRACTED_ON))
    run(client.close())

    keys = sorted(cache.store)
    assert any(k.startswith(f"eia:WPSR:{WPSR_CACHE_VERSION.upper()}") for k in keys)
    assert any(k.startswith(f"eia:NGSR:{NGSR_CACHE_VERSION.upper()}") for k in keys)
    assert any(
        k.startswith(f"eia:SEASONAL:{SEASONAL_CACHE_VERSION.upper()}") for k in keys
    )
    # Trois familles, trois TTL nommés dans `CACHE_TTL`, aucun en dur.
    assert set(cache.ttls.values()) == {
        CACHE_TTL["eia_petroleum"],
        CACHE_TTL["eia_gas_storage"],
        CACHE_TTL["eia_seasonal"],
    }


def test_a_second_call_is_served_from_the_cache_without_any_request():
    cache = MemoryCache()
    replay = EiaReplay()
    client = make_client(replay, cache=cache)
    run(client.get_petroleum_report())
    first = len(replay.requests)
    run(client.get_petroleum_report())
    run(client.close())
    assert len(replay.requests) == first == 3


def test_the_ttl_is_six_hours_and_not_a_week():
    """Le TTL se cale sur la fréquence de CHANGEMENT, et le coût d'un TTL
    hebdomadaire se paierait le jour de publication."""
    assert CACHE_TTL["eia_petroleum"] == 21600
    assert CACHE_TTL["eia_gas_storage"] == 21600
    assert CACHE_TTL["eia_seasonal"] == 21600


# --- Routes -----------------------------------------------------------------


def test_the_petroleum_route_serves_source_and_data_with_freshness(app_client):
    client = app_client()
    body = client.get("/api/v1/macro/energy/petroleum").json()
    assert body["source"] == "eia"
    data = body["data"]
    assert data["period_end"] == "2026-09-11"
    assert data["previous_period_end"] == "2026-09-04"
    assert data["year_ago_period_end"] == "2025-09-12"
    assert data["tables_read"] == [1, 2, 4]
    assert data["tables_aligned"] is True
    assert data["published_at"].startswith("2026-09-16T13:36:")
    assert data["data_age_days"] >= 0
    assert data["release"]["weekday"] == "wednesday"
    assert set(data["blocks"]) == {"stocks", "supply", "refining", "seasonal"}
    assert data["blocks"]["stocks"]["status"] == "ok"
    assert data["blocks"]["refining"]["series"]["refinery_utilization"]["value"] == 96.8


def test_without_a_key_only_the_seasonal_block_degrades_and_it_NAMES_the_variable(
    app_client,
):
    """LA DÉGRADATION HONNÊTE : une configuration manquante n'est pas une
    panne, et la raison doit pouvoir être corrigée sans ouvrir le dépôt."""
    client = app_client(api_key=None)
    data = client.get("/api/v1/macro/energy/petroleum").json()["data"]
    seasonal = data["blocks"]["seasonal"]
    assert seasonal["status"] == "unavailable"
    assert seasonal["unavailable_reason"] == "eia_key_missing"
    assert "EIA_API_KEY" in seasonal["detail"]
    assert "eia.gov/opendata/register.php" in seasonal["detail"]
    assert seasonal["series"] == {}
    # Et les trois blocs mesurés sont servis normalement.
    for block in ("stocks", "supply", "refining"):
        assert data["blocks"][block]["status"] == "ok"


def test_with_a_key_the_seasonal_block_serves_a_deviation(app_client):
    client = app_client(api_key="clé-de-test")
    data = client.get("/api/v1/macro/energy/petroleum").json()["data"]
    seasonal = data["blocks"]["seasonal"]
    assert seasonal["status"] == "ok"
    assert seasonal["source"] == "eia_api_v2"
    assert seasonal["route_names_verified"] is True
    entry = seasonal["series"]["crude_commercial"]
    assert entry["status"] == "ok"
    assert entry["eia_series_id"] == "WCESTUS1"
    assert entry["unit"] == energy.UNIT_MILLION_BARRELS
    assert entry["years_used"] >= energy.SEASONAL_MIN_YEARS
    assert isinstance(entry["deviation"], float)


def test_the_gas_route_serves_the_five_year_deviation_without_a_key(app_client):
    client = app_client(api_key=None)
    body = client.get("/api/v1/macro/energy/gas-storage").json()
    assert body["source"] == "eia"
    data = body["data"]
    total = next(r for r in data["regions"] if r["key"] == "lower_48")
    assert total["deviation_vs_five_year"] == 118.0
    assert data["five_year_window"] == "2021-25"
    assert data["next_release_date"] == "2026-09-24"
    assert data["published_at"].startswith("2026-09-17T13:41:")
    assert data["release"]["weekday"] == "thursday"


def test_an_unreachable_source_degrades_in_200_and_never_500(app_client):
    down = {f"/wpsr/table{n}.csv" for n in (1, 2, 4)} | {"/ngs/wngsr.csv"}
    for path, reason in (
        ("/api/v1/macro/energy/petroleum", "eia_unreachable"),
        ("/api/v1/macro/energy/gas-storage", "eia_unreachable"),
    ):
        client = app_client(replay=EiaReplay(down=down))
        response = client.get(path)
        assert response.status_code == 200
        assert response.json() == {
            "source": "none",
            "data": None,
            "unavailable_reason": reason,
        }


def test_a_missing_client_degrades_in_200():
    app = FastAPI()
    app.include_router(router)
    app.state.cache = FakeCache()
    client = TestClient(app)
    for path in ("/api/v1/macro/energy/petroleum", "/api/v1/macro/energy/gas-storage"):
        body = client.get(path).json()
        assert body == {
            "source": "none",
            "data": None,
            "unavailable_reason": "client_missing",
        }


# --- Rattachement au portefeuille -------------------------------------------


def test_the_portfolio_link_comes_from_the_mapping_and_carries_no_signal(app_client):
    """Même contrat que `yahoo_symbol` du positionnement CFTC : on nomme le
    lien déclaré, on n'infère rien."""
    client = app_client()
    for path, symbol in (
        ("/api/v1/macro/energy/petroleum", "CL=F"),
        ("/api/v1/macro/energy/gas-storage", "NG=F"),
    ):
        data = client.get(path).json()["data"]
        links = data["portfolio_links"]
        assert [link["portfolio_ticker"] for link in links] == ["EOG"]
        assert symbol in [c["yahoo_symbol"] for c in links[0]["commodities"]]
        assert "Aucun signal" in data["no_signal"]


def test_the_link_is_the_one_the_portfolio_already_declares():
    """Aucune seconde table à tenir à jour : le lien EST
    `PORTFOLIO_COMMODITY_MAPPING`."""
    from app.config_portfolio import PORTFOLIO_COMMODITY_MAPPING

    for link in energy.portfolio_links(energy.PETROLEUM_YAHOO_SYMBOLS):
        declared = PORTFOLIO_COMMODITY_MAPPING[link["portfolio_ticker"]]
        for commodity in link["commodities"]:
            assert commodity["yahoo_symbol"] in declared
    # Une ligne sans matière liée n'apparaît pas.
    assert energy.portfolio_links(["ZZ=F"]) == []
    # RIO est adossée aux métaux, pas au pétrole : elle ne doit pas sortir.
    assert "RIO" not in [
        link["portfolio_ticker"]
        for link in energy.portfolio_links(energy.PETROLEUM_YAHOO_SYMBOLS)
    ]


# --- Payload : plafond MCP --------------------------------------------------


def test_both_payloads_stay_far_under_the_200kb_mcp_ceiling(app_client):
    client = app_client(api_key="clé-de-test")
    for path in ("/api/v1/macro/energy/petroleum", "/api/v1/macro/energy/gas-storage"):
        size = len(client.get(path).content)
        assert size < 200_000, path
        # Marge réelle, pas une borne théorique : la forme est bornée par des
        # listes EXPLICITES (10 métriques, 8 régions), pas par un historique.
        assert size < 20_000, (path, size)


# --- Doctrine : aucune prévision dans ce payload ----------------------------


def test_no_forecast_is_served_anywhere_in_these_payloads(app_client):
    """Le STEO est écarté, comme `GDPNOW`. Un test verrouille l'absence de son
    vocabulaire : servir une prévision à côté de stocks mesurés mettrait deux
    natures de chiffre dans le même payload."""
    client = app_client(api_key="clé-de-test")
    for path in ("/api/v1/macro/energy/petroleum", "/api/v1/macro/energy/gas-storage"):
        body = client.get(path).text.lower()
        for word in ("forecast", "steo", "projection", "prévision", "outlook"):
            assert word not in body, (path, word)


# --- Outils MCP -------------------------------------------------------------


def test_the_two_energy_tools_exist_and_their_descriptions_carry_the_warnings():
    from app.mcp_server import build_server

    tools = {t.name: t for t in asyncio.run(build_server().list_tools())}
    assert "energy_petroleum_status" in tools
    assert "energy_gas_storage" in tools

    petroleum = tools["energy_petroleum_status"].description
    # Les avertissements que le MCP ne peut pas déduire seul.
    assert "EIA_API_KEY" in petroleum
    assert "eia_key_missing" in petroleum
    assert "Cushing" in petroleum
    assert "mercredi 10:30 ET" in petroleum
    assert "AUCUN SIGNAL" in petroleum

    gas = tools["energy_gas_storage"].description
    assert "Aucune clé requise" in gas
    assert "jeudi\n        10:30 ET" in gas or "jeudi" in gas
    assert "Ne jamais additionner" in gas
    assert "GLISSANTE" in gas


# --- D302 : le rapport pétrole passe par l'API v2, le CSV en repli ----------
#
# Mesuré le 2026-12-28 : `ir.eia.gov/wpsr/table1.csv` rend 403 avec une page de
# blocage de 12 194 octets, quand `ngs/wngsr.csv` — le même hôte — rend 200.
# `api.eia.gov/v2` sert la même semaine (WCESTUS1 au 2026-12-18 en
# production). Les séries ci-dessous sont SYNTHÉTIQUES, et le disent : chacune
# porte des valeurs distinctes pour qu'une série servie sous le nom d'une
# autre se voie, ce que la fixture documentaire (une seule série pour toutes)
# ne permettrait pas.

D302_WEEK = date(2026, 9, 11)
D302_SERIES: dict[str, list[tuple[str, float]]] = {
    # milliers de barils côté API, millions côté rapport (V2_SCALE_TO_REPORT)
    "WCESTUS1": [("2026-09-11", 423429), ("2026-09-04", 403952), ("2025-09-12", 416451)],
    "W_EPC0_SAX_YCUOK_MBBL": [("2026-09-11", 24100), ("2026-09-04", 23500), ("2025-09-12", 22900)],
    "WGTSTUS1": [("2026-09-11", 218000), ("2026-09-04", 220500), ("2025-09-12", 221000)],
    # La semaine courante MANQUE : la série ne doit pas glisser d'une semaine.
    "WDISTUS1": [("2026-09-04", 120000), ("2025-09-12", 125000)],
    "WCRFPUS2": [("2026-09-11", 13500), ("2026-09-04", 13450), ("2025-09-12", 13300)],
    # L'an dernier MANQUE : `year_ago` à null, jamais une autre semaine.
    "WCRNTUS2": [("2026-09-11", 2100), ("2026-09-04", 2400)],
    "WPULEUS3": [("2026-09-11", 96.8), ("2026-09-04", 97.8), ("2025-09-12", 93.3)],
}


class D302Replay(EiaReplay):
    """API v2 par série ; les CSV du WPSR refusés en 403, comme en production."""

    def __init__(self, v2_status: int = 200, csv_status: int = 403, **kw) -> None:
        super().__init__(v2_status=v2_status, **kw)
        self.csv_status = csv_status

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.eia.gov" and self.v2_status == 200:
            self.requests.append(request)
            series = request.url.params["facets[series][]"]
            rows = [
                {"period": p, "series": series, "value": str(v)}
                for p, v in D302_SERIES.get(series, [])
            ]
            return httpx.Response(200, json={"response": {"data": rows}})
        if request.url.path.startswith("/wpsr/") and self.csv_status != 200:
            self.requests.append(request)
            # La page de blocage mesurée fait 12 194 octets ; sa taille n'a
            # aucune importance ici, seul le code compte.
            return httpx.Response(self.csv_status, text="blocked")
        return super().__call__(request)


def _petroleum(app_client, replay, api_key="clé-de-test") -> dict:
    return app_client(api_key=api_key, replay=replay).get(
        "/api/v1/macro/energy/petroleum"
    ).json()


def test_d302_with_a_key_the_report_comes_from_v2_and_no_csv_is_requested(app_client):
    replay = D302Replay()
    body = _petroleum(app_client, replay)
    assert body["source"] == "eia"
    data = body["data"]
    assert data["origin"] == "eia_api_v2"
    assert data["period_end"] == "2026-09-11"
    assert data["previous_period_end"] == "2026-09-04"
    # 364 jours, la semaine d'il y a un an du rapport lui-même (cf. le test
    # de la route CSV : 2026-09-11 -> 2025-09-12).
    assert data["year_ago_period_end"] == "2025-09-12"
    crude = data["blocks"]["stocks"]["series"]["crude_commercial"]
    assert crude["status"] == "ok"
    # Le facteur 1 000 : la même conversion que la moyenne 5 ans.
    assert crude["value"] == 423.429
    assert crude["previous"] == 403.952
    assert crude["year_ago"] == 416.451
    assert crude["change_1w"] == pytest.approx(19.477, abs=1e-6)
    assert crude["eia_series_id"] == "WCESTUS1"
    assert crude["wpsr_table"] is None
    # Aucun fichier du rapport n'a été demandé : la v2 a suffi.
    assert [r for r in replay.requests if r.url.host != "api.eia.gov"] == []
    # La règle des points tient sur ce chemin aussi.
    util = data["blocks"]["refining"]["series"]["refinery_utilization"]
    assert util["change_1w"] == pytest.approx(-1.0)
    assert util["change_1w_pct"] is None


def test_d302_v2_serves_no_release_time_and_the_payload_SAYS_so(app_client):
    """L'heure de parution venait du `Last-Modified` des CSV ; la v2 n'en sert
    pas. On ne la reconstruit pas depuis le calendrier annoncé."""
    data = _petroleum(app_client, D302Replay())["data"]
    assert data["published_at"] is None
    assert data["published_at_unavailable_reason"] == "api_v2_serves_no_release_time"
    assert data["published_at_by_table"] == {}
    assert data["tables_read"] == []
    assert data["release"]["weekday"] == "wednesday"
    assert data["data_age_days"] >= 0


def test_d302_the_three_metrics_without_a_v2_id_are_named_never_filled(app_client):
    """Aucune reconstitution par addition (doctrine énergie)."""
    blocks = _petroleum(app_client, D302Replay())["data"]["blocks"]
    for block, key in (
        ("stocks", "crude_spr"),
        ("stocks", "total_ex_spr"),
        ("supply", "net_imports_total"),
    ):
        entry = blocks[block]["series"][key]
        assert entry["status"] == "unavailable"
        assert entry["unavailable_reason"] == "no_v2_series"
        assert "value" not in entry


def test_d302_a_series_missing_the_week_is_unavailable_not_shifted(app_client):
    blocks = _petroleum(app_client, D302Replay())["data"]["blocks"]
    entry = blocks["stocks"]["series"]["distillate"]
    assert entry["status"] == "unavailable"
    assert entry["unavailable_reason"] == "week_missing"
    imports = blocks["supply"]["series"]["crude_net_imports"]
    assert imports["status"] == "ok"
    assert imports["year_ago"] is None
    assert imports["change_1y"] is None
    assert imports["change_1y_pct_unavailable_reason"] == "missing_term"


def test_d302_v2_down_falls_back_to_the_csv(app_client):
    replay = D302Replay(v2_status=403, csv_status=200)
    data = _petroleum(app_client, replay)["data"]
    assert data["origin"] == "wpsr_csv"
    assert data["tables_read"] == [1, 2, 4]
    assert data["published_at"].startswith("2026-09-16T13:36:")
    assert data["blocks"]["stocks"]["series"]["crude_commercial"]["value"] == 423.429


def test_d302_without_a_key_the_csv_path_is_unchanged(app_client):
    data = _petroleum(app_client, EiaReplay(), api_key=None)["data"]
    assert data["origin"] == "wpsr_csv"
    assert data["tables_read"] == [1, 2, 4]


def test_d302_a_403_on_every_csv_is_named_REFUSED_not_unreachable(app_client):
    """Un 403 ne se lève pas en retentant ; un hôte injoignable, si. La raison
    servie ne doit pas les confondre."""
    body = _petroleum(app_client, D302Replay(), api_key=None)
    assert body == {"source": "none", "data": None, "unavailable_reason": "eia_refused"}
    # Clé posée mais v2 en panne : même refus, et la v2 est nommée.
    body = _petroleum(app_client, D302Replay(v2_status=503))
    assert body["unavailable_reason"] == "eia_refused"
    assert body["api_v2"] == "no_observation"


def test_d302_a_refusal_mixed_with_an_outage_stays_unreachable(app_client):
    replay = EiaReplay(down={"/wpsr/table1.csv", "/wpsr/table2.csv"}, status=503)
    replay_403 = {"/wpsr/table4.csv"}

    class Mixed(EiaReplay):
        def __call__(self, request):
            if request.url.path in replay_403:
                self.requests.append(request)
                return httpx.Response(403, text="blocked")
            return replay(request)

    body = _petroleum(app_client, Mixed(), api_key=None)
    assert body["unavailable_reason"] == "eia_unreachable"


def test_d302_2_probe_without_a_key_exits_3_and_writes_nothing(monkeypatch, tmp_path):
    """La sonde des trois séries restantes se lance avec la clé, sur le poste.
    Sans clé : sortie 3, aucun fichier — jamais une conclusion « refusé »."""
    from scripts import measure_d302_2_series_v2 as probe

    monkeypatch.delenv("EIA_API_KEY", raising=False)
    out = tmp_path / "gel.json"
    monkeypatch.setattr(probe, "OUT", out)
    assert probe.main() == probe.EXIT_NO_SOURCE == 3
    assert not out.exists()
    # Les candidats couvrent exactement les métriques sans identifiant v2.
    assert {c[0] for c in probe.CANDIDATES} == {
        m.key for m in energy.PETROLEUM_METRICS if m.v2_series is None
    }


def test_d302_health_lists_the_eia_and_never_its_key(monkeypatch):
    import app.routes.health as health_module
    from app import config
    from app.routes.health import router as health_router

    monkeypatch.setattr(health_module, "engine", None)
    monkeypatch.setattr(config, "EIA_API_KEY", "valeur-secrete-de-test")
    app = FastAPI()
    app.include_router(health_router)
    response = TestClient(app).get("/api/v1/health")
    assert response.json()["sources"]["eia"] == {
        "configured": True,
        "key_present": True,
    }
    assert "valeur-secrete-de-test" not in response.text
