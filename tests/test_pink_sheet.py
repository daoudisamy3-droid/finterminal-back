"""Prix mensuels des matières premières, Banque mondiale (Parallèle P14).

Fixtures RÉELLES : `tests/fixtures/pink_sheet/`, millésime du 2 décembre 2026.
Mesures : `docs/phase0/parallele-pink-sheet.md`.

Ce fichier verrouille les six constats qui ont dessiné le service, et chacun
est capable de produire un chiffre faux et plausible :

1. l'URL fige le millésime — trois identifiants répondent 200, deux sont
   périmés de 12 et 24 mois ;
2. 71 séries et non 89 colonnes ;
3. trois marqueurs d'absence, dont un qui est une erreur de formule, et quatre
   vrais zéros ;
4. neuf unités dont deux qui ne sont pas des prix en dollars ;
5. les notes de définition ne sont PAS jointes aux séries (18,3 % en exact) ;
6. l'appelant est borné, parce que les 71 séries pèsent 958 % du plafond.
"""

from __future__ import annotations

import asyncio
import gzip
import json
import re
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.cache import Cache
from app.config import CACHE_TTL
from app.services import pink_sheet as ps
from app.services.worldbank import WorldBankClient

FIX = Path(__file__).parent / "fixtures" / "pink_sheet"
CLASSEUR = FIX / "CMO-Monthly-2026-12-02.xlsx"
PAGE = FIX / "commodity-markets-page.html.gz"

# L'URL que la page RÉELLE portait au 11/12/2026. Deux autres identifiants
# répondaient 200 le même jour avec un classeur valide et périmé.
URL_COURANTE = (
    "https://thedocs.worldbank.org/en/doc/"
    "74e8be41ceb20fa0da750cda2f6b9e4e-0050012026/related/CMO-Historical-Data-Monthly.xlsx"
)
URL_PERIMEE_2025 = (
    "https://thedocs.worldbank.org/en/doc/"
    "18675f1d1639c7a34d463f59263ba0a2-0050012025/related/CMO-Historical-Data-Monthly.xlsx"
)


@pytest.fixture(scope="module")
def octets() -> bytes:
    return CLASSEUR.read_bytes()


@pytest.fixture(scope="module")
def parsed(octets: bytes) -> dict[str, Any]:
    p = ps.parse_workbook(octets)
    assert p is not None, "le classeur réel doit se lire"
    return p


@pytest.fixture(scope="module")
def page_html() -> str:
    with gzip.open(PAGE, "rt", encoding="utf-8", errors="replace") as fh:
        return fh.read()


# --- 1. L'URL fige le millésime ---------------------------------------------


def test_the_landing_page_carries_exactly_one_monthly_workbook_url(page_html: str):
    """La découverte doit être déterministe : un seul lien mensuel dans la page.

    S'il y en avait plusieurs, « prendre le premier » serait un arbitrage caché.
    Le client le journalise alors, et ce test dit que le cas ne se présente pas
    sur la page mesurée.
    """
    from app.services.worldbank import _LINK

    liens = sorted(set(_LINK.findall(page_html)))
    assert liens == [URL_COURANTE], liens


def test_the_regex_refuses_the_ANNUAL_workbook(page_html: str):
    """La page porte AUSSI le classeur annuel : le motif exige le nom de fichier.

    Un motif sur le seul domaine ramènerait les deux, et le classeur annuel a
    une autre profondeur et une autre forme de période.
    """
    from app.services.worldbank import _LINK

    assert "CMO-Historical-Data-Annual.xlsx" in page_html
    assert not any("Annual" in u for u in _LINK.findall(page_html))


def test_a_stale_vintage_is_INDISTINGUISHABLE_from_the_current_one_by_its_url():
    """Le constat central du lot, énoncé comme garantie.

    Les deux URL ne diffèrent que par un identifiant opaque. Rien dans l'URL,
    le type MIME ou la taille ne dit laquelle est à jour — il faut ouvrir le
    classeur et lire sa dernière période. C'est pourquoi `source_url` est SERVI
    et pourquoi l'URL n'est jamais écrite en dur.
    """
    assert URL_COURANTE != URL_PERIMEE_2025
    forme = re.compile(
        r"^https://thedocs\.worldbank\.org/en/doc/[0-9a-f]{32}-\d{10}"
        r"/related/CMO-Historical-Data-Monthly\.xlsx$"
    )
    assert forme.match(URL_COURANTE), URL_COURANTE
    assert forme.match(URL_PERIMEE_2025), "les deux ont EXACTEMENT la même forme"


def test_no_hardcoded_workbook_url_anywhere_in_the_app():
    """Aucune URL de classeur en dur : la garde qui empêche la régression.

    Écrire l'URL en configuration est le réflexe naturel, et c'est exactement
    ce qui servirait des prix d'il y a un an. La config ne porte que la PAGE.
    """
    from app import config

    assert config.WORLDBANK_CMO_PAGE_URL.endswith("/research/commodity-markets")
    for fichier in ("app/config.py", "app/services/worldbank.py", "app/routes/macro.py"):
        texte = Path(fichier).read_text(encoding="utf-8")
        assert "CMO-Historical-Data-Monthly.xlsx" not in texte or fichier.endswith(
            "worldbank.py"
        ), fichier
    # Dans `worldbank.py` le nom de fichier n'apparaît QUE dans le motif de
    # découverte, jamais dans une URL complète prête à appeler.
    src = Path("app/services/worldbank.py").read_text(encoding="utf-8")
    assert "thedocs.worldbank.org/en/doc/" not in src


# --- 2. Soixante-et-onze séries, pas quatre-vingt-neuf colonnes --------------


def test_seventy_one_named_series_for_eighty_nine_columns(parsed: dict):
    c = parsed["coverage"]
    assert c["series_named"] == 71
    assert c["columns_in_sheet"] == 89
    assert len(parsed["series"]) == 71
    # Le relevé initial du chantier annonçait « 89 séries » : il comptait des
    # colonnes. Dix-sept sont entièrement vides.
    assert c["columns_in_sheet"] - c["series_named"] == 18  # 17 vides + la colonne des périodes


def test_the_depth_is_eight_hundred_and_three_months_since_1960(parsed: dict):
    c = parsed["coverage"]
    assert (c["first_period"], c["last_period"]) == ("1960M01", "2026M11")
    assert c["periods"] == 803


def test_the_sheet_is_found_by_NAME_never_by_position(parsed: dict):
    """La première feuille a changé de nom entre deux millésimes.

    `AFOSHEET` au millésime de janvier 2026, `Mismatch Details` à celui de
    décembre. Un accès par position aurait lu la mauvaise feuille sans rien
    dire — et `Mismatch Details` contient le diff entre millésimes, qui a la
    même allure tabulaire que des prix.
    """
    assert parsed["sheets"][0] == "Mismatch Details"
    assert ps.SHEET_PRICES in parsed["sheets"]
    assert parsed["sheets"].index(ps.SHEET_PRICES) == 1


def test_a_workbook_without_the_prices_sheet_is_a_NAMED_failure():
    """Forme inattendue → `None`, donc une panne nommée, jamais une réponse vide.

    Un classeur dont la feuille a été renommée doit faire sortir
    `workbook_unexpected_shape`, pas un catalogue de zéro série qui se lirait
    comme « la Banque mondiale ne publie plus rien ».
    """
    import io as _io

    import openpyxl

    wb = openpyxl.Workbook()
    wb.active.title = "Autre chose"
    buf = _io.BytesIO()
    wb.save(buf)
    assert ps.parse_workbook(buf.getvalue()) is None


def test_garbage_bytes_do_not_raise():
    assert ps.parse_workbook(b"ceci n'est pas un classeur") is None
    assert ps.parse_workbook(b"") is None


# --- 3. Trois marqueurs d'absence, et quatre vrais zéros --------------------


def test_three_absence_markers_counted_SEPARATELY(parsed: dict):
    """`#VALUE!` n'est pas une absence assumée : c'est un classeur cassé là.

    Les trois sortent en `null`, mais le troisième est compté à part — une
    montée en nombre serait une panne de la source, pas une donnée manquante.
    Les compteurs sont DISJOINTS, comme `unit_mismatched` et
    `currency_mismatched` sur les faits XBRL.
    """
    c = parsed["coverage"]
    assert c["cells_absent"] == 6422  # 6 338 `…` + 84 `...`
    assert c["cells_formula_error"] == 4  # `#VALUE!`
    assert ps._ERROR_CELL == "#VALUE!"
    assert "…" in ps._ABSENT and "..." in ps._ABSENT


def test_four_cells_are_REAL_zeros_and_are_kept(parsed: dict):
    """`null != 0` dans le sens qu'on oublie : il faut CONSERVER ces zéros."""
    assert parsed["coverage"]["cells_real_zero"] == 4
    zeros = [
        (k, p["period"])
        for k, s in parsed["series"].items()
        for p in s["points"]
        if p["value"] == 0.0
    ]
    assert len(zeros) == 4, zeros


def test_no_absence_ever_becomes_a_number(parsed: dict):
    """Aucun point servi ne porte autre chose qu'un nombre."""
    for k, s in parsed["series"].items():
        for p in s["points"]:
            assert isinstance(p["value"], float), (k, p)


def test_the_counters_add_up_to_the_grid(parsed: dict):
    """Rien ne disparaît : nombres + absences + erreurs = 71 x 803 cellules."""
    c = parsed["coverage"]
    nombres = sum(len(s["points"]) for s in parsed["series"].values())
    assert nombres == 50587
    assert nombres + c["cells_absent"] + c["cells_formula_error"] == 71 * 803


# --- 4. Neuf unités, dont deux qui ne sont pas des prix en dollars ----------


def test_nine_units_and_two_are_not_usd_prices(parsed: dict):
    unites = {s["unit"] for s in parsed["series"].values()}
    assert len(unites) == 9, sorted(unites)
    assert "($/bbl)" in unites and "($/mt)" in unites
    non_prix = {
        s["key"] for s in parsed["series"].values() if not s["unit_is_price_in_usd"]
    }
    assert non_prix == {"natural_gas_index", "plywood"}, non_prix


def test_the_index_and_the_cents_series_are_the_ones_flagged(parsed: dict):
    """`(2010=100)` est un INDICE, `(cents/sheet)` est en CENTS.

    Les mélanger à des prix en dollars dans un même graphique est l'erreur
    déjà payée sur la liquidité nette, où une moyenne de semaine côtoyait des
    niveaux du mercredi — 216 Md$ d'écart au pire.
    """
    assert parsed["series"]["natural_gas_index"]["unit"] == "(2010=100)"
    assert parsed["series"]["plywood"]["unit"] == "(cents/sheet)"
    assert set(ps.NON_USD_UNITS) == {"(2010=100)", "(cents/sheet)"}


# --- 5. Les notes ne sont PAS jointes aux séries ----------------------------


def test_the_definition_notes_are_served_as_a_BLOCK_never_per_series(parsed: dict):
    """Mesuré : un rapprochement exact n'apparie que 18,3 % des séries.

    Rattacher à ce taux voudrait dire se tromper quatre fois sur cinq, et
    l'erreur ne serait pas une absence — elle servirait la définition du
    charbon sous le gaz naturel. Aucune série ne porte donc de champ de
    définition.
    """
    assert parsed["coverage"]["definitions_joined_to_series"] is False
    for k, s in parsed["series"].items():
        for interdit in ("definition", "definition_flagged", "definition_changes"):
            assert interdit not in s, (k, interdit)


def test_the_notes_outnumber_the_series_and_that_is_why(parsed: dict):
    """107 notes pour 71 séries : en-têtes, renvois, et produits sans colonne.

    Une première rédaction du document de mesures écrivait « 45 séries sur
    71 » là où il s'agit de 45 NOTES sur 107 — l'erreur de dénominateur que le
    dépôt paie en boucle.
    """
    c = parsed["coverage"]
    assert c["definition_notes"] == 107
    assert c["definition_notes"] > c["series_named"]
    assert c["definition_notes_flagged"] == 45


def test_the_methodology_breaks_are_counted_and_named(parsed: dict):
    c = parsed["coverage"]
    assert c["definition_notes_chained"] == 31
    assert c["definition_notes_new_since_2024"] == 15
    assert c["definition_notes_futures"] == 3
    bloc = parsed["definitions"]
    assert bloc["count"] == 107 and len(bloc["notes"]) == 107


def test_coal_australia_switched_from_SPOT_to_FUTURES_under_the_same_name(parsed: dict):
    """Le cas le plus net d'une rupture de définition dans une même colonne.

    À terme depuis février 2022, comptant de 2015 à janvier 2022. Une série
    continue de 1960 à 2026 traverse donc deux natures de prix. C'est la raison
    d'être du bloc de notes.
    """
    textes = [n["text"] for n in parsed["definitions"]["notes"]]
    charbon = [t for t in textes if t.startswith("Coal (Australia)")]
    assert len(charbon) == 1, charbon
    t = charbon[0]
    assert "from February 2022" in t and "futures price" in t
    assert "spot price" in t
    # Et la colonne de prix s'appelle autrement : c'est la preuve qu'aucune
    # jointure par nom n'est possible.
    assert parsed["series"]["coal_australian"]["label"] == "Coal, Australian"


# --- 6. L'appelant est borné -------------------------------------------------


def test_all_seventy_one_series_would_blow_the_transport_ceiling(parsed: dict):
    """1 916 404 octets mesurés, soit 958 % du plafond de 200 Ko.

    C'est la raison du catalogue séparé et de la borne de huit séries : servir
    tout est impossible par construction, et une troncature muette est
    proscrite.
    """
    tout = json.dumps(
        {k: s["points"] for k, s in parsed["series"].items()}, ensure_ascii=False
    ).encode()
    assert len(tout) > 5 * 200_000
    assert ps.MAX_SERIES_PER_CALL == 8


def test_the_catalogue_is_small_and_carries_no_points(parsed: dict):
    cat = ps.catalogue(parsed)
    assert len(cat) == 71
    brut = json.dumps(cat, ensure_ascii=False).encode()
    assert len(brut) < 20_000, len(brut)
    assert all("points" not in s and "history" not in s for s in cat)
    assert [s["key"] for s in cat] == sorted(s["key"] for s in cat)


def test_the_depth_is_cut_AFTER_the_cache_so_a_window_change_reloads_nothing(parsed: dict):
    court = ps.select(parsed, ["crude_oil_brent"], months=12)
    long_ = ps.select(parsed, ["crude_oil_brent"], months=1200)
    a = court["series"]["crude_oil_brent"]
    b = long_["series"]["crude_oil_brent"]
    assert a["window"]["months_served"] == 12 and a["window"]["truncated"] is True
    assert b["window"]["truncated"] is False
    # Le dernier point est le MÊME : la coupe garde la fin, jamais le début.
    assert a["history"][-1] == b["history"][-1]
    assert a["latest"] == b["latest"]


def test_an_unknown_key_is_NAMED_not_fatal(parsed: dict):
    out = ps.select(parsed, ["gold", "zzz_inexistante"], months=6)
    assert set(out["series"]) == {"gold"}
    assert out["unknown_keys"] == ["zzz_inexistante"]


# --- La période et sa date ---------------------------------------------------


def test_the_period_is_served_with_its_iso_date():
    assert ps.period_to_iso("1960M01") == "1960-01-01"
    assert ps.period_to_iso("2026M11") == "2026-11-01"
    assert ps.period_to_iso("2026M13") is None  # mois impossible
    assert ps.period_to_iso("2026-11") is None
    assert ps.period_to_iso("") is None


def test_every_point_carries_a_resolvable_date(parsed: dict):
    out = ps.select(parsed, ["crude_oil_wti"], months=1200)
    for p in out["series"]["crude_oil_wti"]["history"]:
        assert p["date"] == ps.period_to_iso(p["period"]), p


def test_the_slug_is_stable_and_url_safe(parsed: dict):
    for k, s in parsed["series"].items():
        assert re.fullmatch(r"[a-z0-9_]+", k), (k, s["label"])
    assert ps.slug("Crude oil, WTI") == "crude_oil_wti"
    assert ps.slug("Coal, South African **") == "coal_south_african"
    assert ps.slug("Natural gas index") == "natural_gas_index"


# --- Fraîcheur : trois formes indépendantes ---------------------------------


def test_freshness_is_served_three_INDEPENDENT_ways(parsed: dict):
    """Une seule forme suffit à se tromper, et le millésime 2025 le prouve.

    Le `Last-Modified` d'un CDN ne dit rien du contenu. `updated_on` est lu
    DANS le classeur, et la dernière période est la donnée elle-même.
    """
    assert parsed["updated_on"] == "December 02, 2026"
    assert parsed["coverage"]["last_period"] == "2026M11"
    # `last_modified` est ajouté par le client, depuis l'en-tête HTTP.
    assert "last_modified" not in parsed  # la logique pure ne l'invente pas


# --- Le client : TTL, cache, et il ne lève jamais ---------------------------


class StubCache:
    def __init__(self) -> None:
        self.store: dict[str, Any] = {}
        self.ttls: dict[str, int] = {}

    async def get(self, key: str) -> Any:
        return self.store.get(key)

    async def set(self, key: str, value: Any, ttl: int) -> None:
        self.store[key] = value
        self.ttls[key] = ttl


def test_the_ttl_is_twenty_four_hours_and_says_why():
    """24 h et non un mois : la source RÉVISE le passé.

    152 cellules ont changé entre deux millésimes, dont 142 vidées, et une
    révision peut tomber n'importe quel jour. Un TTL mensuel servirait la
    version d'avant la révision pendant des semaines. Même raisonnement que
    `governance` (7 j sur un document annuel) et que `short_interest`.
    """
    assert CACHE_TTL["worldbank_pink_sheet"] == 86400
    assert CACHE_TTL["worldbank_pink_sheet"] < 30 * 86400


def test_the_cache_key_carries_both_versions():
    attendue = Cache.build_key("worldbank", "pink_sheet", "v1", ps.SHAPE_VERSION)
    assert "V1" in attendue.upper()
    assert ps.SHAPE_VERSION.upper() in attendue.upper()


def run(coro):
    """Convention du dépôt : `asyncio.run`, pas de plugin asynchrone."""
    return asyncio.run(coro)


def test_the_client_never_raises_when_the_url_is_not_discovered(monkeypatch):
    """Panne NOMMÉE, jamais levée, et surtout pas d'URL de repli en dur.

    Une page qui change de forme doit sortir `url_not_discovered`. Retomber sur
    une URL écrite en dur servirait des prix d'il y a un an sans que rien ne le
    dise : c'est précisément ce que ce lot refuse.
    """
    client = WorldBankClient(cache=StubCache())  # type: ignore[arg-type]

    async def pas_trouvee() -> None:
        return None

    monkeypatch.setattr(client, "_discover_url", pas_trouvee)
    data, reason = run(client.get_pink_sheet())
    assert data is None and reason == "url_not_discovered"


def test_a_network_error_on_the_page_is_swallowed_and_named(monkeypatch, caplog):
    client = WorldBankClient(cache=StubCache())  # type: ignore[arg-type]

    class Boom:
        async def get(self, *a, **k):
            raise RuntimeError("réseau coupé")

    monkeypatch.setattr(client, "_http", lambda: Boom())
    with caplog.at_level("WARNING"):
        assert run(client._discover_url()) is None
    assert any("worldbank" in r.message for r in caplog.records)


def test_the_client_serves_the_real_workbook_and_caches_it(monkeypatch, octets: bytes):
    cache = StubCache()
    client = WorldBankClient(cache=cache)  # type: ignore[arg-type]
    appels = {"url": 0, "dl": 0}

    async def faux_url() -> str:
        appels["url"] += 1
        return URL_COURANTE

    async def faux_dl(url: str):
        assert url == URL_COURANTE
        appels["dl"] += 1
        return 200, octets, "Wed, 02 Dec 2026 20:08:47 GMT"

    monkeypatch.setattr(client, "_discover_url", faux_url)
    monkeypatch.setattr(client, "_download", faux_dl)

    p1, r1 = run(client.get_pink_sheet())
    assert r1 is None and p1 is not None
    assert p1["source_url"] == URL_COURANTE
    assert p1["last_modified"] == "Wed, 02 Dec 2026 20:08:47 GMT"
    assert p1["bytes"] == len(octets)
    assert p1["coverage"]["series_named"] == 71
    assert cache.ttls[next(iter(cache.ttls))] == 86400

    p2, r2 = run(client.get_pink_sheet())
    assert r2 is None and p2 is not None
    # Deuxième appel : AUCUNE requête de plus, ni la page ni le classeur.
    assert appels == {"url": 1, "dl": 1}


def test_a_non_200_workbook_is_a_named_reason(monkeypatch):
    client = WorldBankClient(cache=StubCache())  # type: ignore[arg-type]

    async def url() -> str:
        return URL_COURANTE

    async def dl403(u: str):
        return 403, b"", None

    monkeypatch.setattr(client, "_discover_url", url)
    monkeypatch.setattr(client, "_download", dl403)
    assert run(client.get_pink_sheet()) == (None, "http_403")


def test_an_empty_body_is_not_an_empty_catalogue(monkeypatch):
    """Un corps vide est une panne, pas « zéro série ». Le distinguer compte."""
    client = WorldBankClient(cache=StubCache())  # type: ignore[arg-type]

    async def url() -> str:
        return URL_COURANTE

    async def vide(u: str):
        return 200, b"", None

    monkeypatch.setattr(client, "_discover_url", url)
    monkeypatch.setattr(client, "_download", vide)
    assert run(client.get_pink_sheet()) == (None, "empty_body")


def test_an_unreadable_workbook_is_named_too(monkeypatch):
    client = WorldBankClient(cache=StubCache())  # type: ignore[arg-type]

    async def url() -> str:
        return URL_COURANTE

    async def pourri(u: str):
        return 200, b"pas un classeur", None

    monkeypatch.setattr(client, "_discover_url", url)
    monkeypatch.setattr(client, "_download", pourri)
    assert run(client.get_pink_sheet()) == (None, "workbook_unexpected_shape")


# --- Les routes servies ------------------------------------------------------


class StubWorldBank:
    def __init__(self, parsed: dict | None, reason: str | None = None) -> None:
        self._parsed = (
            None
            if parsed is None
            else {
                **parsed,
                "source_url": URL_COURANTE,
                "last_modified": "Wed, 02 Dec 2026 20:08:47 GMT",
                "bytes": 588632,
                "read_at": "2026-12-11T01:00:00+00:00",
            }
        )
        self._reason = reason

    async def get_pink_sheet(self) -> tuple[dict | None, str | None]:
        return self._parsed, self._reason

    async def close(self) -> None:
        """Nécessaire, et c'est une PREUVE plutôt qu'une concession.

        `lifespan` appelle `close()` sur ce service à l'arrêt. Un stub sans
        cette méthode fait échouer la sortie du contexte — ce qui a été
        constaté, et qui démontre que le service est bien branché aux DEUX
        moitiés du cycle de vie. Un service ajouté à l'init sans l'être au
        shutdown fuirait un client httpx sans qu'aucun test ne casse.
        """
        self.closed = True


@pytest.fixture
def tc(parsed: dict) -> TestClient:
    from app.main import app

    app.state.worldbank = StubWorldBank(parsed)
    return TestClient(app)


def test_the_catalogue_route_serves_the_url_that_answered(tc: TestClient):
    r = tc.get("/api/v1/macro/commodities/pink-sheet")
    assert r.status_code == 200
    d = r.json()["data"]
    assert r.json()["source"] == "world_bank"
    assert d["source_url"] == URL_COURANTE
    assert d["updated_on"] == "December 02, 2026"
    assert len(d["catalogue"]) == 71
    assert d["coverage"]["definitions_joined_to_series"] is False


def test_the_series_route_refuses_more_than_eight(tc: TestClient):
    r = tc.get(
        "/api/v1/macro/commodities/pink-sheet/series",
        params={"keys": "a,b,c,d,e,f,g,h,i"},
    )
    assert r.status_code == 422
    assert "958" in r.json()["detail"]


def test_the_series_route_refuses_an_empty_key_list(tc: TestClient):
    r = tc.get("/api/v1/macro/commodities/pink-sheet/series", params={"keys": " , , "})
    assert r.status_code == 422


def test_the_series_route_serves_eight_and_names_the_unknown(tc: TestClient):
    r = tc.get(
        "/api/v1/macro/commodities/pink-sheet/series",
        params={"keys": "gold,silver,copper,crude_oil_brent,zzz", "months": 24},
    )
    assert r.status_code == 200
    d = r.json()["data"]
    assert set(d["series"]) == {"gold", "silver", "copper", "crude_oil_brent"}
    assert d["unknown_keys"] == ["zzz"]
    assert d["definitions_joined_to_series"] is False
    assert len(r.content) < 200_000


def test_the_definitions_route_says_it_is_not_joined(tc: TestClient):
    r = tc.get("/api/v1/macro/commodities/pink-sheet/definitions")
    assert r.status_code == 200
    d = r.json()["data"]
    assert d["joined_to_series"] is False
    assert d["count"] == 107 and d["flagged"] == 45
    assert d["futures"] == 3


def test_a_client_failure_degrades_in_200_with_a_named_reason():
    from app.main import app

    # Le stub est posé APRÈS l'entrée dans le contexte : `lifespan` instancie
    # le vrai client sur `app.state` et écraserait un stub posé avant. Le
    # piège est silencieux — la route répondrait 200 avec de la vraie donnée,
    # et le test de dégradation passerait pour une mauvaise raison.
    with TestClient(app) as c:
        app.state.worldbank = StubWorldBank(None, "url_not_discovered")
        for chemin, params in (
            ("/api/v1/macro/commodities/pink-sheet", {}),
            ("/api/v1/macro/commodities/pink-sheet/definitions", {}),
            ("/api/v1/macro/commodities/pink-sheet/series", {"keys": "gold"}),
        ):
            r = c.get(chemin, params=params)
            assert r.status_code == 200, chemin
            assert r.json()["source"] == "none"
            assert r.json()["unavailable_reason"] == "url_not_discovered"


# --- L'outil MCP : la description est une GARANTIE ---------------------------


def test_the_three_mcp_tools_exist_and_warn_about_the_fred_junction():
    import asyncio

    from app.mcp_server import build_server

    outils = {t.name: t for t in asyncio.run(build_server().list_tools())}
    for nom in (
        "commodities_pink_sheet",
        "commodities_pink_sheet_definitions",
        "commodities_pink_sheet_series",
    ):
        assert nom in outils, nom
    # Le refus d'épisser est la garantie la plus coûteuse à oublier.
    texte = outils["commodities_pink_sheet_series"].description or ""
    for aiguille in ("NE SE RACCORDENT PAS", "+26,78 %", "−4,28 %", "DCOILWTICO", "null"):
        assert aiguille in texte, aiguille
    cat = outils["commodities_pink_sheet"].description or ""
    for aiguille in ("71 SÉRIES, PAS 89 COLONNES", "958 %", "(2010=100)", "TROIS FORMES"):
        assert aiguille in cat, aiguille
    dfn = outils["commodities_pink_sheet_definitions"].description or ""
    for aiguille in ("18,3 %", "Coal (Australia)", "TERME", "COMPTANT"):
        assert aiguille in dfn, aiguille


def test_no_verdict_word_in_the_served_payload(parsed: dict):
    """Un prix de matière première n'est ni un signal ni une prévision.

    Le test porte sur la STRUCTURE — aucun champ de verdict — et non sur des
    sous-chaînes : leçon payée deux fois au lot P19, où « achat » était attrapé
    dans « parité de pouvoir d'achat ».
    """
    out = ps.select(parsed, ["gold", "crude_oil_brent"], months=12)
    interdits = {"signal", "verdict", "score", "zone", "seuil", "threshold",
                 "recommendation", "rating", "position"}
    for s in out["series"].values():
        assert interdits & set(s) == set()
        for p in s["history"]:
            assert set(p) == {"period", "date", "value"}
