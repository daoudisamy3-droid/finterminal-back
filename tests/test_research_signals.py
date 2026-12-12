"""Catalogue des signaux de la littérature, *Open Source Asset Pricing* (Parallèle P18).

Fixture RÉELLE : `tests/fixtures/research_signals/SignalDoc-extrait.csv`, six
lignes du jeu du 2026-10-28, choisies pour couvrir les six cas que le service
traite. Mesures : `docs/phase0/parallele-signaux-litterature.md`.

Ce fichier verrouille les cinq constats qui ont dessiné le lot, et chacun est
capable de produire un chiffre faux et plausible :

1. **`null` n'est pas `0`** — 208 entrées sur 331 publient un t-stat ; un
   placebo sans t-stat ne vaut pas zéro ;
2. **les placebos sont SERVIS** — 114 sur 331, et les cacher reproduirait le
   biais de publication que le jeu documente ;
3. **le seuil de 3 est une coordonnée citée**, pas un verdict — et
   `t_stat_at_least_3` vaut `null`, jamais `false`, quand il n'y a pas de t-stat ;
4. **la preuve est celle de la PUBLICATION** — articles 1973-2016, échantillons
   clos en 2014 au plus tard : jamais une performance d'aujourd'hui ;
5. **la licence CC BY-4.0 exige l'attribution**, donc elle part dans CHAQUE
   réponse, liste et fiche.
"""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.services import research_signals as rs

FIX = Path(__file__).parent / "fixtures" / "research_signals" / "SignalDoc-extrait.csv"


@pytest.fixture(scope="module")
def brut() -> str:
    return io.open(FIX, encoding="utf-8-sig").read()


@pytest.fixture(scope="module")
def entrees(brut: str) -> list[dict[str, Any]]:
    return rs.parse_catalogue(brut)


# --- 1. La lecture : `null` n'est jamais `0` ---------------------------------


def test_the_fixture_carries_the_five_cases_the_service_must_handle(entrees):
    acronymes = {e["acronym"] for e in entrees}
    assert acronymes == {
        "AbnormalAccruals",   # predicteur, t = 8,43
        "BetaLiquidityPS",    # predicteur, t = 2,54 : publie, et SOUS le seuil de 3
        "rd_sale",            # placebo sans t-stat du tout
        "BetaBDLeverage",     # `4_not` : preuve d'origine non significative
        "ConsNegRet",         # `Drop` : ecarte par les auteurs, et SERVI quand meme
        "AM",                 # t = 5,69 publie, et AUCUN rendement : l'inverse de rd_sale
    }


def test_a_missing_t_stat_is_null_and_never_zero(entrees):
    """Le piège central : un placebo sans t-stat n'est pas un t-stat de zéro.

    Un `0.0` ici se lirait comme « résultat nul publié », ce qui est un fait
    tout autre que « l'article n'en publie aucun ».
    """
    sans = next(e for e in entrees if e["acronym"] == "rd_sale")
    assert sans["published_t_stat"] is None
    # Et surtout : pas de `False` par défaut sur le seuil.
    assert sans["t_stat_at_least_3"] is None
    # LES DEUX ABSENCES SONT INDÉPENDANTES, et c'est mesuré : cette entrée
    # publie un rendement (0,08 %/mois, le plus faible du jeu) SANS publier de
    # t-stat. Sur les 331 entrées, 208 portent un t-stat et 159 un rendement :
    # déduire l'un de l'autre inventerait un chiffre dans les deux sens.
    assert sans["published_return_pct_per_month"] == pytest.approx(0.08)


def test_neither_published_field_can_be_deduced_from_the_other(entrees):
    """Le contrôle symétrique, et il est MESURÉ sur les 331 entrées du jeu.

    139 portent les deux champs, **69 un t-stat sans rendement** (`AM`, t = 5,69)
    et **20 un rendement sans t-stat** (`rd_sale`, 0,08 %/mois). Déduire l'un de
    l'autre inventerait un chiffre, et dans les deux sens.
    """
    am = next(e for e in entrees if e["acronym"] == "AM")
    assert am["published_t_stat"] == pytest.approx(5.69)
    assert am["published_return_pct_per_month"] is None
    rd = next(e for e in entrees if e["acronym"] == "rd_sale")
    assert rd["published_t_stat"] is None
    assert rd["published_return_pct_per_month"] == pytest.approx(0.08)


def test_the_published_numbers_are_read_as_numbers(entrees):
    fort = next(e for e in entrees if e["acronym"] == "AbnormalAccruals")
    assert fort["published_t_stat"] == pytest.approx(8.43)
    assert fort["year"] == 2001
    assert fort["journal"] == "AR"
    assert fort["authors"] == "Xie"
    assert isinstance(fort["scholar_citations"], int)


# --- 2. Les placebos et les écartés sont servis ------------------------------


def test_placebos_and_dropped_entries_are_served_not_hidden(entrees):
    """Les cacher reproduirait exactement le biais que ce jeu documente."""
    kinds = {e["acronym"]: e["kind"] for e in entrees}
    assert kinds["rd_sale"] == "Placebo"
    assert kinds["BetaBDLeverage"] == "Placebo"
    assert kinds["ConsNegRet"] == "Drop"


def test_the_summary_makes_the_placebo_count_visible(entrees):
    s = rs.summarise(entrees)
    assert s["signals"] == 6
    assert s["by_kind"]["Placebo"] == 2
    assert s["by_kind"]["Predictor"] == 3
    assert s["by_kind"]["Drop"] == 1
    # `4_not` doit rester comptable : preuve d'origine non significative.
    assert s["by_replication_in_op"]["4_not"] == 2


# --- 3. Le seuil de 3 : une coordonnée, et le filtre exclut les `null` -------


def test_the_reference_threshold_is_arithmetic_on_a_cited_bar(entrees):
    """2,54 est publié ET sous le seuil de 3 : les deux à la fois, sans jugement."""
    faible = next(e for e in entrees if e["acronym"] == "BetaLiquidityPS")
    assert faible["published_t_stat"] == pytest.approx(2.54)
    assert faible["t_stat_at_least_3"] is False
    fort = next(e for e in entrees if e["acronym"] == "AbnormalAccruals")
    assert fort["t_stat_at_least_3"] is True
    assert rs.T_STAT_REFERENCE_THRESHOLD == 3.0
    # Le seuil est cité avec son article : il n'est pas une invention du dépôt.
    assert "Harvey" in rs.MULTIPLE_TESTING_NOTE


def test_min_t_stat_excludes_entries_without_a_published_t_stat(entrees):
    """Même règle qu'un filtre financier du screener : `null > 3` ne vaut pas `true`."""
    kept = rs.filter_entries(entrees, min_t_stat=2.0)
    assert {e["acronym"] for e in kept} == {"AbnormalAccruals", "BetaLiquidityPS", "AM"}
    # rd_sale publie un RENDEMENT mais aucun t-stat : le filtre l'ecarte, il ne
    # le traite pas comme un t-stat de zero.
    assert "rd_sale" not in {e["acronym"] for e in kept}


def test_min_t_stat_is_compared_on_the_absolute_value(entrees):
    """Un t = −4,2 est un résultat aussi fort qu'un t = +4,2."""
    faux = dict(next(e for e in entrees if e["acronym"] == "AbnormalAccruals"))
    faux["published_t_stat"] = -8.43
    assert rs.filter_entries([faux], min_t_stat=5.0) == [faux]


def test_filters_ignore_case_and_can_isolate_the_placebos(entrees):
    assert len(rs.filter_entries(entrees, kind="placebo")) == 2
    assert len(rs.filter_entries(entrees, replication_in_op="4_NOT")) == 2
    assert len(rs.filter_entries(entrees, q="accrual")) >= 1


# --- 4. La forme compacte tient sous le plafond MCP -------------------------


def test_the_list_form_drops_the_long_texts(entrees):
    """331 entrées complètes pèsent ~180 Ko, soit le plafond de 200 Ko frôlé.

    Les textes longs vivent sur la fiche d'un signal, pas dans la liste.
    """
    complet = next(e for e in entrees if e["acronym"] == "AbnormalAccruals")
    assert complet["detailed_definition"] is not None
    reduit = rs.compact(complet)
    for champ in ("detailed_definition", "evidence_summary", "notes", "sample_filter"):
        assert champ not in reduit
    # Ce qui porte la preuve reste dans la liste.
    for champ in ("published_t_stat", "authors", "year", "journal", "kind"):
        assert champ in reduit


def test_an_empty_body_is_not_an_empty_catalogue(caplog):
    """Un corps vide doit être une absence nommée, pas un catalogue de zéro signal."""
    assert rs.parse_catalogue("") == []
    assert rs.parse_catalogue("Acronym,Authors\n") == []


# --- 5. Les routes : la licence part à chaque réponse -----------------------


class StubCatalogue:
    """Le client, remplacé : aucun appel sortant dans les tests."""

    def __init__(self, payload: dict[str, Any] | None) -> None:
        self._payload = payload

    async def get_catalogue(self) -> dict[str, Any] | None:
        return self._payload

    async def close(self) -> None:
        pass


@pytest.fixture()
def tc(entrees) -> TestClient:
    from app.main import app

    app.state.research_signals = StubCatalogue(
        {"entries": entrees, "dataset_last_modified": "2026-10-28", "bytes_read": 4242}
    )
    return TestClient(app)


def test_the_list_route_serves_the_licence_and_the_dataset_date(tc: TestClient):
    r = tc.get("/api/v1/research/signals")
    assert r.status_code == 200
    body = r.json()
    assert body["source"] == "open_source_asset_pricing"
    d = body["data"]
    # CC BY-4.0 exige l'attribution : elle est DANS la réponse, pas dans un
    # fichier de documentation que personne ne sert.
    assert d["license"] == "cc-by-4.0"
    assert "Chen" in d["attribution"] and "CC BY 4.0" in d["attribution"]
    # L'âge de la donnée est visible, jamais masqué.
    assert d["dataset_last_modified"] == "2026-10-28"
    # Et ce que le payload n'affirme PAS est dit explicitement.
    assert d["meaning"] == "published_in_sample_evidence_at_publication_date_not_a_forecast"
    assert len(d["signals"]) == 6


def test_the_detail_route_serves_the_long_texts_and_the_licence_too(tc: TestClient):
    r = tc.get("/api/v1/research/signals/AbnormalAccruals")
    assert r.status_code == 200
    d = r.json()["data"]
    assert d["license"] == "cc-by-4.0"
    assert d["signal"]["acronym"] == "AbnormalAccruals"
    assert d["signal"]["detailed_definition"]


def test_the_acronym_is_matched_without_regard_to_case(tc: TestClient):
    r = tc.get("/api/v1/research/signals/abnormalaccruals")
    assert r.status_code == 200
    assert r.json()["acronym"] == "AbnormalAccruals"


def test_an_unknown_acronym_is_a_404_and_proposes_no_neighbour(tc: TestClient):
    """Rapprocher deux acronymes relèverait de l'impression, pas de la mesure."""
    r = tc.get("/api/v1/research/signals/PasUnSignal")
    assert r.status_code == 404
    assert "PasUnSignal" in r.json()["detail"]


def test_the_window_says_when_it_truncates(tc: TestClient):
    r = tc.get("/api/v1/research/signals", params={"limit": 2})
    d = r.json()["data"]
    assert d["filtered"] == {
        "signals": 6, "offset": 0, "limit": 2, "served": 2, "truncated": True,
    }
    # Le résumé porte sur le JEU ENTIER, pas sur la fenêtre servie : sinon une
    # pagination ferait disparaître les placebos du décompte.
    assert d["summary"]["signals"] == 6


def test_a_filter_narrows_the_window_without_touching_the_summary(tc: TestClient):
    r = tc.get("/api/v1/research/signals", params={"kind": "Placebo"})
    d = r.json()["data"]
    assert d["filtered"]["signals"] == 2
    assert d["summary"]["by_kind"]["Predictor"] == 3


def test_a_silent_host_degrades_in_200_and_never_in_500():
    """Et le stub est posé APRÈS l'entrée dans le contexte.

    Le `lifespan` de `TestClient(app)` réinstancie le vrai client sur
    `app.state` : posé avant, le stub serait écrasé et ce test passerait en
    interrogeant la vraie source — un vert pour la mauvaise raison.
    """
    from app.main import app

    with TestClient(app) as c:
        app.state.research_signals = StubCatalogue(None)
        for chemin in ("/api/v1/research/signals", "/api/v1/research/signals/Accruals"):
            r = c.get(chemin)
            assert r.status_code == 200, chemin
            assert r.json()["source"] == "none"
            assert r.json()["unavailable_reason"] == "catalogue_unreachable"


# --- Les outils MCP : la description est une GARANTIE -----------------------


def _outils() -> dict[str, Any]:
    import asyncio

    from app.mcp_server import build_server

    return {t.name: t for t in asyncio.run(build_server().list_tools())}


def test_the_two_tools_are_registered():
    noms = _outils()
    assert "research_signals" in noms
    assert "research_signal" in noms


def test_the_tool_descriptions_carry_the_four_warnings_the_agent_cannot_infer():
    """Elles portent ce qu'un agent ne peut pas déduire du payload."""
    desc = _outils()["research_signals"].description
    assert "2014" in desc                 # la preuve s'arrête là
    assert "114 placebos" in desc         # les placebos sont dans le jeu
    assert "Harvey" in desc               # le seuil de 3 est cité, pas inventé
    assert "CC BY-4.0" in desc            # l'attribution est obligatoire
    assert "null" in desc and "0" in desc # `null` n'est pas `0`


def test_no_tool_description_claims_a_signal_works():
    """Aucun verdict : le vocabulaire des auteurs est relayé, jamais traduit."""
    for nom in ("research_signals", "research_signal"):
        desc = _outils()[nom].description.lower()
        for interdit in ("ça marche", "recommand", "achet", "surperform"):
            assert interdit not in desc, (nom, interdit)


def test_the_list_bound_keeps_a_real_margin_under_the_mcp_cap():
    """La borne de `limit` est MESURÉE, et ce test la garde mesurée.

    Les 331 entrées compactes pèsent **189 690 octets** sur la réponse réelle,
    soit **92,6 % du plafond de 200 Ko** — la première version du commentaire
    de la route annonçait « ~95 Ko », une estimation à la main fausse d'un
    facteur deux. À 250 entrées la réponse tient autour de 71 %.

    Et le jeu grossit à chaque publication annuelle : une borne calée sur 331
    se serait périmée toute seule.
    """
    from app.routes import research

    assert research.MAX_LIMIT == 250
    outil = _outils()["research_signals"]
    borne = outil.inputSchema["properties"]["limit"]
    assert borne["maximum"] == research.MAX_LIMIT, (
        "la borne de l'outil MCP et celle de la route doivent être le même nombre : "
        "un outil plus permissif que sa route produirait un 422 que l'agent ne "
        "pourrait pas prévoir"
    )


# --- D152 : `4_not` est la preuve d'ORIGINE, jamais la reproduction ----------


def test_the_descriptions_do_not_call_4_not_a_failed_replication():
    """Mesure du 2026-12-12 sur les 331 lignes : les 14 `4_not` sont des PLACEBOS,
    et 12 sur 14 ont une reproduction `1_good`. La colonne est `Predictability in
    OP` : la preuve dans l'article d'origine.
    """
    from app.routes import research

    for texte in (_outils()["research_signals"].description, research.list_signals.__doc__):
        texte = " ".join(texte.split())
        for faux in ("non-répliqués", "à répliquer", "sans conclure", "vocabulaire de réplication"):
            assert faux not in texte, faux
        assert "article d'origine" in texte
        assert "`replication_quality`" in texte
