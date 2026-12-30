"""R136 : la matrice des routes ne se lit juste que si l'extraction des chemins d'outil l'est.

Ces tests ne lisent aucun gel : ils vérifient, sur l'application montée, que
chaque outil MCP (sauf le méta-outil `tickers_batch`) cite un chemin, et que
chaque chemin cité apparie une route GET. Les défauts attrapés ici sont ceux
que la première version du script a rendus sans lever d'erreur : les morceaux
constants d'une f-chaîne pris pour des chemins (69 faux « sans route »), et la
chaîne de requête collée à `implied-volatility` prise pour un segment.
"""

import asyncio

from fastapi.routing import APIRoute

from app.main import app
from app.mcp_server import build_server
from scripts.measure_matrice_routes import _segments_apparient, chemins_par_outil


def test_un_parametre_n_apparie_qu_un_segment():
    assert _segments_apparient("/api/v1/macro/us/series/{}", "/api/v1/macro/us/series/{series_key}")
    assert _segments_apparient("/api/v1/x/{}/profile", "/api/v1/x/{symbol}/profile")
    assert not _segments_apparient("/api/v1/x/{}", "/api/v1/x/{a}/{b}")
    assert not _segments_apparient("/api/v1/x/profile", "/api/v1/x/quote")


def test_une_fchaine_ne_laisse_pas_ses_morceaux_pour_des_chemins():
    chemins = chemins_par_outil()
    assert chemins["macro_us_series"] == {"/api/v1/macro/us/series/{}"}
    assert not any(c.endswith("/") for cs in chemins.values() for c in cs)


def test_une_chaine_de_requete_collee_n_est_pas_un_segment():
    assert chemins_par_outil()["ticker_implied_volatility"] == {
        "/api/v1/ticker/{}/implied-volatility"
    }


def test_chaque_outil_cite_un_chemin_qui_apparie_une_route():
    routes = [
        r.path
        for r in app.routes
        if isinstance(r, APIRoute) and "GET" in r.methods and r.path.startswith("/api/v1")
    ]
    chemins = chemins_par_outil()
    outils = {t.name for t in asyncio.run(build_server().list_tools())}
    # `tickers_batch` relaie d'autres outils : il n'a pas de chemin à lui.
    sans_chemin = sorted(n for n in outils if not chemins.get(n))
    assert sans_chemin == ["tickers_batch"]
    orphelins = [
        (n, c)
        for n in sorted(outils)
        for c in chemins.get(n, ())
        if not any(_segments_apparient(c, r) for r in routes)
    ]
    assert orphelins == []
