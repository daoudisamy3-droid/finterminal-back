"""D270 — un tri de montants dont chaque ligne a sa propre devise.

MESURE DU 2026-12-25, en production, `exchange=LSE`, `sort=price`, decroissant,
10 lignes sur 3 352. **Quatre unites dans la colonne triee**, declarees par le
payload lui-meme (`price_unit`) :

    0HN0.L  Berkshire Hathaway    882 940,5   USD
    0QKN.L  Lindt & Spruengli      86 700     CHF
    KNM.L   Konami Group           32 020     JPY
    GLDW.L  WisdomTree Gold        28 251     GBp   <- SOUS-UNITE
    NXT.L   NEXT plc               14 980     GBp

Et l'ORDRE est faux, pas seulement l'etiquette : dans ce meme payload, la
capitalisation de Konami (4 340 513 767 424 JPY) vaut **3,39 fois en NOMBRE**
celle de Berkshire (1 280 678 690 816 USD), donc le tri par defaut
(`market_cap`, decroissant) met Konami devant l'une des plus grosses
capitalisations du monde.

La route REFUSAIT deja toute borne monetaire pour cette raison exacte, et sa
notice le dit. Elle servait quand meme le tri.
"""

from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import app.routes.screener_global as route
import app.services.yahoo_global_screener as svc
from app.services import sort_comparability as SC

#: Relevé RÉEL du 2026-12-25 (`exchange=LSE`, `sort=price`, production).
LSE_UNITES_DE_PRIX = ["CHF", "GBp", "JPY", "USD"]
KONAMI_CAP_JPY = 4_340_513_767_424
BERKSHIRE_CAP_USD = 1_280_678_690_816


# ---------------------------------------------------------------------------
# La mesure, verifiable depuis le payload servi
# ---------------------------------------------------------------------------

def test_le_tri_par_capitalisation_met_la_PLUS_PETITE_devant():
    """Arithmetique sur DEUX champs du meme payload, sans aucune source
    externe : c'est le seul type de constat que la doctrine autorise."""
    assert KONAMI_CAP_JPY > BERKSHIRE_CAP_USD
    assert KONAMI_CAP_JPY / BERKSHIRE_CAP_USD == pytest.approx(3.39, abs=0.01)
    # Donc un tri numerique decroissant inverse les deux.
    classement = sorted(
        [("KNM.L", KONAMI_CAP_JPY), ("0HN0.L", BERKSHIRE_CAP_USD)],
        key=lambda c: -c[1],
    )
    assert classement[0][0] == "KNM.L"


def test_une_seule_place_melangeait_QUATRE_unites():
    """Le perimetre le plus etroit que la route accepte, et il en melange
    quatre. Le defaut n'a donc pas besoin d'un perimetre large."""
    assert len(LSE_UNITES_DE_PRIX) == 4
    assert "GBp" in LSE_UNITES_DE_PRIX, "une SOUS-UNITE parmi des unites majeures"
    assert "GBP" not in LSE_UNITES_DE_PRIX


# ---------------------------------------------------------------------------
# Le module
# ---------------------------------------------------------------------------

def _page(unites: list[str], cle: str = "price_unit") -> list[dict[str, Any]]:
    return [{cle: u} for u in unites]


def test_la_page_REELLE_de_LSE_est_declaree_non_comparable():
    r = SC.sort_comparability("price", _page(LSE_UNITES_DE_PRIX))
    assert r["status"] == SC.NOT_COMPARABLE
    assert r["distinct_units"] == 4
    assert r["units_in_page"] == LSE_UNITES_DE_PRIX
    assert r["sort_is_currency_dependent"] is True
    assert r["unit_key"] == "price_unit"


def test_une_page_MONO_devise_est_comparable():
    """La moitie du controle : un avertissement qui crie partout ne s'entend
    nulle part."""
    r = SC.sort_comparability("price", _page(["EUR", "EUR", "EUR"]))
    assert r["status"] == SC.COMPARABLE
    assert r["distinct_units"] == 1
    assert r["reason"] is None


@pytest.mark.parametrize(
    "sort", ["volume", "roe", "pe", "net_debt_to_ebitda", "dividend_yield", "symbol"]
)
def test_les_tris_SANS_devise_ne_portent_aucun_avertissement(sort):
    """`volume` compte des ACTIONS — une action est une action partout. Les
    quatre autres sont des RAPPORTS, donc sans unite. `symbol` est une chaine.
    """
    r = SC.sort_comparability(sort, _page(LSE_UNITES_DE_PRIX))
    assert r["sort_is_currency_dependent"] is False
    assert r["status"] == SC.COMPARABLE
    assert r["reason"] == SC.SORT_IS_UNITLESS
    assert r["unit_key"] is None


def test_les_deux_tris_monetaires_LISENT_DES_CLES_DIFFERENTES():
    """`price_unit` et `market_cap_unit` ne sont PAS interchangeables : sur une
    ligne en pence le premier vaut `GBp` et le second `GBP`. Lire la mauvaise
    cle declarerait comparable une page qui ne l'est pas."""
    page = [
        {"price_unit": "GBp", "market_cap_unit": "GBP"},
        {"price_unit": "GBp", "market_cap_unit": "GBP"},
    ]
    assert SC.sort_comparability("price", page)["units_in_page"] == ["GBp"]
    assert SC.sort_comparability("market_cap", page)["units_in_page"] == ["GBP"]
    assert SC.UNIT_KEY_BY_SORT["price"] != SC.UNIT_KEY_BY_SORT["market_cap"]


def test_une_page_VIDE_ne_fait_pas_AFFIRMER_la_comparabilite():
    r = SC.sort_comparability("price", [])
    assert r["reason"] == SC.UNITS_UNKNOWN
    assert r["distinct_units"] == 0


def test_la_liste_des_tris_monetaires_est_ETROITE_et_couvre_le_vrai_perimetre():
    """Elle doit contenir exactement les champs de tri qui sont des MONTANTS,
    ni plus ni moins — un sur-ensemble ferait crier des tris justes."""
    assert SC.CURRENCY_DEPENDENT_SORTS == {"market_cap", "price"}
    assert set(SC.UNIT_KEY_BY_SORT) == SC.CURRENCY_DEPENDENT_SORTS
    # Et chaque champ de tri de la route est soit monetaire, soit pas.
    assert SC.CURRENCY_DEPENDENT_SORTS <= set(route.SORT_FIELDS)


def test_le_module_lit_un_MODELE_autant_qu_un_dict():
    """Les lignes sont des modeles Pydantic sur le chemin de la route."""

    class Ligne:
        price_unit = "JPY"

    r = SC.sort_comparability("price", [Ligne(), {"price_unit": "USD"}])
    assert r["units_in_page"] == ["JPY", "USD"]
    assert r["status"] == SC.NOT_COMPARABLE


# ---------------------------------------------------------------------------
# La ROUTE — le chemin reel
# ---------------------------------------------------------------------------

@pytest.fixture()
def client() -> TestClient:
    from tests.test_global_screener import leverage_service

    _, replayer = leverage_service()
    app = FastAPI()
    app.state.yahoo_global_screener = svc.YahooGlobalScreener(
        cache=_NullCache(), fetcher=replayer
    )
    app.include_router(route.router)
    return TestClient(app)


class _NullCache:
    async def get(self, *a: Any, **k: Any) -> None:
        return None

    async def set(self, *a: Any, **k: Any) -> None:
        return None

    @staticmethod
    def build_key(*parts: Any) -> str:
        return ":".join(str(p) for p in parts)


def test_la_route_SERT_le_bloc_de_comparabilite(client):
    """Le coeur du correctif, sur le chemin reel."""
    body = client.get(
        "/api/v1/screener/global?exchange=PAR&net_debt_to_ebitda_max=3&roe_min=10"
    ).json()
    bloc = body["sort_comparability"]
    assert bloc is not None
    # Le defaut de la route est `market_cap`, qui EST monetaire.
    assert bloc["sort"] == "market_cap"
    assert bloc["sort_is_currency_dependent"] is True
    assert bloc["unit_key"] == "market_cap_unit"
    assert "status" in bloc and "units_in_page" in bloc


def test_un_tri_SANS_devise_le_dit_aussi_dans_la_reponse(client):
    body = client.get(
        "/api/v1/screener/global?exchange=PAR&sort=roe"
        "&net_debt_to_ebitda_max=3&roe_min=10"
    ).json()
    bloc = body["sort_comparability"]
    assert bloc["sort"] == "roe"
    assert bloc["sort_is_currency_dependent"] is False
    assert bloc["reason"] == SC.SORT_IS_UNITLESS


def test_la_description_du_tri_AVERTIT_et_renvoie_au_bloc():
    import inspect

    params = inspect.signature(route.screen_global).parameters
    d = params["sort"].default.description or ""
    assert "market_cap" in d and "price" in d
    assert "sort_comparability" in d
    assert "devise" in d


# ---------------------------------------------------------------------------
# Les bornes dette / fonds propres, et la collision avec /screener
# ---------------------------------------------------------------------------


def _app_qui_enregistre() -> tuple[TestClient, list[dict[str, Any]]]:
    """Un service dont le fetcher ENREGISTRE la requete sortante.

    Le rejoueur de fixtures n\'a volontairement aucune reponse figee pour ces
    deux bornes, et c\'est bien ainsi : une fixture fabriquee pour l\'occasion
    prouverait seulement qu\'un faux service est coherent avec lui-meme. Ce qui
    compte est la requete que les deux noms produisent CHEZ YAHOO.
    """
    envoyees: list[dict[str, Any]] = []

    def fetcher(query, size, offset, sort_field, sort_desc):
        envoyees.append(query)
        return {"kind": "ok", "items": [], "total": 0}

    app = FastAPI()
    app.state.yahoo_global_screener = svc.YahooGlobalScreener(
        cache=_NullCache(), fetcher=fetcher
    )
    app.include_router(route.router)
    return TestClient(app), envoyees


ALIAS_PAIRS = [
    ("lt_debt_to_equity_max", "lt_debt_to_equity_pct_max"),
    ("total_debt_to_equity_max", "total_debt_to_equity_pct_max"),
]


def test_les_deux_bornes_ont_un_alias_qui_DIT_son_unite():
    import inspect

    params = inspect.signature(route.screen_global).parameters
    for nu, pct in ALIAS_PAIRS:
        assert nu in params and pct in params, (nu, pct)
        for nom in (nu, pct):
            d = params[nom].default.description or ""
            assert "POURCENTAGE" in d, nom
        assert pct in (params[nu].default.description or ""), nu


@pytest.mark.parametrize("nu, pct", ALIAS_PAIRS)
def test_l_alias_et_le_nom_nu_envoient_LA_MEME_REQUETE(nu, pct):
    c, envoyees = _app_qui_enregistre()
    base = "/api/v1/screener/global?exchange=PAR"
    assert c.get(f"{base}&{nu}=50").status_code == 200
    assert c.get(f"{base}&{pct}=50").status_code == 200
    # La route emet TROIS requetes par appel : la presélection, le compte du
    # perimetre et la couverture du critere. L\'equivalence porte donc sur le
    # triplet entier — comparer la seule premiere laisserait passer un alias
    # qui ne se propagerait pas aux deux autres.
    assert len(envoyees) == 6, len(envoyees)
    assert envoyees[:3] == envoyees[3:], (envoyees[:3], envoyees[3:])


@pytest.mark.parametrize("nu, pct", ALIAS_PAIRS)
def test_deux_valeurs_DIFFERENTES_sortent_en_422(nu, pct):
    """Un alias qui choisit en silence est pire que pas d\'alias du tout.

    Et le 422 tombe AVANT tout appel sortant : le compteur de requetes le
    prouve, ce qui evite de gaspiller un appel pour une faute de saisie.
    """
    c, envoyees = _app_qui_enregistre()
    r = c.get(f"/api/v1/screener/global?exchange=PAR&{nu}=50&{pct}=80")
    assert r.status_code == 422, r.text
    detail = r.json()["detail"]
    assert nu in detail and pct in detail and "POURCENTAGE" in detail
    assert envoyees == [], "aucun appel sortant ne doit partir sur un refus"


@pytest.mark.parametrize("nu, pct", ALIAS_PAIRS)
def test_la_meme_valeur_deux_fois_PASSE(nu, pct):
    """Refuser la redondance inoffensive punirait un appelant qui migre."""
    c, _ = _app_qui_enregistre()
    r = c.get(f"/api/v1/screener/global?exchange=PAR&{nu}=50&{pct}=50")
    assert r.status_code == 200, r.text


def test_l_alias_n_est_PAS_un_critere_mais_EST_accepte():
    """Les deux moitiés, et la seconde a mordu au premier essai : la garde
    anti-parametre-inconnu de la route refusait l\'alias en 422, et elle avait
    raison de le faire tant qu\'il n\'etait pas declare."""
    assert route.PCT_ALIASES <= route.ACCEPTED_QUERY_NAMES
    assert not (route.PCT_ALIASES & set(route.CRITERIA)), (
        "un alias ne doit pas partir chez Yahoo sous son propre nom"
    )


def test_les_AUTRES_bornes_en_pourcentage_gardent_leur_nom():
    """C\'est la COLLISION avec un homonyme de /screener qui rend le nom
    dangereux, pas le fait d\'etre un pourcentage. Renommer les neuf autres
    serait un changement d\'API sans defaut mesure derriere.
    """
    import inspect

    params = inspect.signature(route.screen_global).parameters
    for nom in ("roe_min", "roe_max", "roa_min", "roic_min",
                "dividend_yield_min", "gross_margin_min", "net_margin_min",
                "ebitda_margin_min", "revenue_growth_1y_min"):
        assert nom in params, nom
    assert len(route.PCT_ALIASES) == 2
