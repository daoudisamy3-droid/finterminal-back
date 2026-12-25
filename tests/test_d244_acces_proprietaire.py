"""D244, 2e moitié — l'identifiant réservé au propriétaire, étape 1.

Sept des neuf HIGH de l'audit du 2026-12-19. **Ce lot ne refuse rien encore** :
il accepte l'identifiant, journalise les appels personnels qui n'en portent
pas, et rend la bascule vérifiable. Le refus est l'étape 3, après le front.

Le test le plus important de ce fichier est donc celui qui vérifie qu'une route
personnelle est TOUJOURS SERVIE sans identifiant : un correctif qui refuserait
dès maintenant mettrait le terminal hors service jusqu'au déploiement du front.
"""

from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

from app import owner_access


@pytest.fixture(autouse=True)
def _tentatives_propres():
    owner_access.reinitialiser_tentatives()
    yield
    owner_access.reinitialiser_tentatives()


@pytest.fixture
def client():
    from app.main import app

    with TestClient(app) as c:
        yield c


@pytest.fixture
def client_tolerant():
    """Un client qui RÉPOND 500 au lieu de relever l'exception de la route.

    Les routes du portefeuille exigent `DATABASE_URL`, absente de ce poste :
    elles lèvent avant de répondre. Ce n'est pas ce qu'on mesure ici — on
    mesure que le MIDDLEWARE a laissé passer, donc qu'il n'a rendu ni 401 ni
    403. Un 500 de base absente le prouve aussi bien qu'un 200, et ne dépend
    pas d'un environnement que la CI n'a pas non plus.
    """
    from app.main import app

    with TestClient(app, raise_server_exceptions=False) as c:
        yield c


# --- le classement des routes : DÉRIVÉ, pas écrit à la main ------------------


def test_d244_les_routes_personnelles_sont_DERIVEES_du_module() -> None:
    from app.main import app

    motifs = owner_access.motifs_personnels(app)

    # Mesuré le 2026-12-25 : 43 routes personnelles. Le compte n'est pas la
    # garantie — la dérivation l'est — mais un effondrement se verrait ici.
    assert len(motifs) >= 40


@pytest.mark.parametrize(
    "chemin, personnel",
    [
        ("/api/v1/portfolio/summary", True),
        ("/api/v1/portfolio/transactions", True),
        ("/api/v1/portfolio/watchlist", True),
        ("/api/v1/fund/book", True),
        # **Le cas qui condamne un filtre par préfixe**, et c'est F56 : la
        # route halal est sous `/ticker/`, pas sous `/portfolio/`.
        ("/api/v1/ticker/RIO/halal", True),
        # Et ses voisines immédiates ne doivent PAS être prises.
        ("/api/v1/ticker/RIO/quote", False),
        ("/api/v1/ticker/RIO/profile", False),
        ("/api/v1/health", False),
        ("/api/v1/macro/us/dashboard", False),
        ("/api/v1/auth/login", False),
    ],
)
def test_d244_le_classement_par_chemin(chemin: str, personnel: bool) -> None:
    from app.main import app

    motifs = owner_access.motifs_personnels(app)

    assert any(m.match(chemin) for m in motifs) is personnel


def test_d244_la_route_de_connexion_n_est_PAS_personnelle() -> None:
    """Sinon se connecter exigerait d'être déjà connecté."""
    assert "app.routes.auth" not in owner_access.MODULES_PERSONNELS


# --- le jeton de session -----------------------------------------------------


def test_d244_un_jeton_emis_est_valide(monkeypatch) -> None:
    monkeypatch.setenv("FINTERMINAL_SESSION_SECRET", "secret-de-test")

    assert owner_access.jeton_valide(owner_access.emettre_jeton())


def test_d244_un_jeton_FALSIFIE_est_refuse(monkeypatch) -> None:
    monkeypatch.setenv("FINTERMINAL_SESSION_SECRET", "secret-de-test")
    jeton = owner_access.emettre_jeton()
    charge, signature = jeton.split(".", 1)

    # Une expiration repoussée très loin, avec la signature d'origine.
    import base64

    falsifiee = base64.urlsafe_b64encode(b"99999999999").decode().rstrip("=")

    assert owner_access.jeton_valide(f"{falsifiee}.{signature}") is False


def test_d244_un_jeton_EXPIRE_est_refuse(monkeypatch) -> None:
    monkeypatch.setenv("FINTERMINAL_SESSION_SECRET", "secret-de-test")
    passe = time.time() - owner_access.DUREE_SESSION_SECONDES - 10

    assert owner_access.jeton_valide(owner_access.emettre_jeton(maintenant=passe)) is False


def test_d244_un_jeton_signe_d_UN_AUTRE_secret_est_refuse(monkeypatch) -> None:
    monkeypatch.setenv("FINTERMINAL_SESSION_SECRET", "premier")
    jeton = owner_access.emettre_jeton()
    monkeypatch.setenv("FINTERMINAL_SESSION_SECRET", "second")

    assert owner_access.jeton_valide(jeton) is False


@pytest.mark.parametrize("brut", ["", "sans-point", "a.b.c", "....", "x.", ".y"])
def test_d244_un_jeton_MAL_FORME_est_un_refus_pas_une_panne(brut: str) -> None:
    assert owner_access.jeton_valide(brut) is False


def test_d244_la_SIGNATURE_est_verifiee_AVANT_l_expiration() -> None:
    """Lire l'expiration d'un jeton non vérifié, c'est croire l'appelant."""
    import inspect

    src = inspect.getsource(owner_access.jeton_valide)

    assert src.index("compare_digest") < src.index("int(charge.decode")


# --- la connexion ------------------------------------------------------------


def test_d244_un_mauvais_mot_de_passe_sort_en_401(client, monkeypatch) -> None:
    monkeypatch.setenv("FINTERMINAL_OWNER_PASSWORD", "le-bon")

    r = client.post("/api/v1/auth/login", json={"password": "le-mauvais"})

    assert r.status_code == 401
    assert owner_access.NOM_COOKIE not in r.cookies


def test_d244_le_bon_mot_de_passe_pose_un_cookie_HTTPONLY_ET_STRICT(
    client, monkeypatch
) -> None:
    monkeypatch.setenv("FINTERMINAL_OWNER_PASSWORD", "le-bon")
    monkeypatch.setenv("FINTERMINAL_SESSION_SECRET", "secret-de-test")

    r = client.post("/api/v1/auth/login", json={"password": "le-bon"})

    assert r.status_code == 200
    entete = r.headers["set-cookie"].lower()
    # `HttpOnly` est ce qui distingue ce cookie de la clé partagée : un script
    # de page lit le bundle, il ne lit pas ce cookie.
    assert "httponly" in entete
    assert "samesite=strict" in entete


def test_d244_le_cookie_pose_AUTHENTIFIE_la_requete_suivante(client, monkeypatch) -> None:
    monkeypatch.setenv("FINTERMINAL_OWNER_PASSWORD", "le-bon")
    monkeypatch.setenv("FINTERMINAL_SESSION_SECRET", "secret-de-test")
    client.post("/api/v1/auth/login", json={"password": "le-bon"})

    etat = client.get("/api/v1/health").json()

    assert etat["access_control"]["owner_authenticated"] is True


def test_d244_le_debit_des_essais_est_BORNE_et_sort_en_429(client, monkeypatch) -> None:
    monkeypatch.setenv("FINTERMINAL_OWNER_PASSWORD", "le-bon")

    codes = [
        client.post("/api/v1/auth/login", json={"password": "faux"}).status_code
        for _ in range(owner_access.MAX_TENTATIVES + 2)
    ]

    assert codes[: owner_access.MAX_TENTATIVES] == [401] * owner_access.MAX_TENTATIVES
    assert codes[owner_access.MAX_TENTATIVES :] == [429, 429]


def test_d244_le_429_tombe_AVANT_la_comparaison_du_mot_de_passe() -> None:
    """Sinon la limite ne limiterait rien : le bon mot de passe passerait encore."""
    import inspect

    from app.routes import auth

    src = inspect.getsource(auth.login)

    assert src.index("tentative_acceptable") < src.index("mot_de_passe_correct")


def test_d244_un_verrou_DEFINITIF_serait_un_deni_de_service(monkeypatch) -> None:
    """La fenêtre glisse : dix échecs ne ferment pas le compte pour toujours.

    Sans glissement, n'importe qui fermerait l'accès du propriétaire en
    échouant dix fois.
    """
    for _ in range(owner_access.MAX_TENTATIVES + 5):
        owner_access.tentative_acceptable()
    assert owner_access.tentative_acceptable() is False

    plus_tard = time.time() + owner_access.FENETRE_TENTATIVES_SECONDES + 1

    assert owner_access.tentative_acceptable(maintenant=plus_tard) is True


def test_d244_la_deconnexion_est_toujours_200(client) -> None:
    """Un 401 dirait à l'appelant s'il était connecté, sans rien fermer de plus."""
    assert client.post("/api/v1/auth/logout").status_code == 200


# --- l'en-tête, pour le MCP et les scripts ------------------------------------


def test_d244_l_en_tete_authentifie_le_MCP_et_les_scripts(client, monkeypatch) -> None:
    monkeypatch.setenv("FINTERMINAL_OWNER_KEY", "jeton-de-test")

    etat = client.get(
        "/api/v1/health", headers={owner_access.EN_TETE_PROPRIETAIRE: "jeton-de-test"}
    ).json()

    assert etat["access_control"]["owner_authenticated"] is True


def test_d244_un_MAUVAIS_en_tete_n_authentifie_pas(client, monkeypatch) -> None:
    monkeypatch.setenv("FINTERMINAL_OWNER_KEY", "jeton-de-test")

    etat = client.get(
        "/api/v1/health", headers={owner_access.EN_TETE_PROPRIETAIRE: "autre-chose"}
    ).json()

    assert etat["access_control"]["owner_authenticated"] is False


# --- l'étape 1 ne refuse RIEN, et c'est le point le plus important ------------


def test_d244_ETAPE_1_une_route_personnelle_reste_SERVIE_sans_identifiant(
    client_tolerant, monkeypatch
) -> None:
    """Refuser dès maintenant couperait le terminal jusqu'au front.

    `CLAUDE.md` : le lecteur devient tolérant avant que l'écrivain ne change, et
    strict seulement après. On vérifie donc ici que la route répond encore —
    pas 401, pas 403.
    """
    monkeypatch.setenv("FINTERMINAL_OWNER_PASSWORD", "le-bon")

    r = client_tolerant.get("/api/v1/portfolio/watchlist")

    assert r.status_code not in (401, 403)


def test_d244_mais_l_appel_est_JOURNALISE(client_tolerant, monkeypatch, caplog) -> None:
    """La trace est le seul livrable de l'étape 1, et elle a un usage précis :
    après le déploiement du front, un journal SILENCIEUX autorise l'étape 3."""
    monkeypatch.setenv("FINTERMINAL_OWNER_PASSWORD", "le-bon")

    with caplog.at_level("WARNING"):
        client_tolerant.get("/api/v1/portfolio/watchlist")

    # Le middleware journalise AVANT `call_next`, donc la trace existe même
    # quand la route échoue ensuite faute de base.
    assert any("D244" in m and "watchlist" in m for m in caplog.messages)


def test_d244_une_route_NON_personnelle_n_est_pas_journalisee(
    client, monkeypatch, caplog
) -> None:
    monkeypatch.setenv("FINTERMINAL_OWNER_PASSWORD", "le-bon")

    with caplog.at_level("WARNING"):
        client.get("/api/v1/health")

    assert not any("D244" in m for m in caplog.messages)


# --- aucune fuite -------------------------------------------------------------


def test_d244_aucune_reponse_ne_porte_le_mot_de_passe_ni_le_jeton(
    client, monkeypatch
) -> None:
    monkeypatch.setenv("FINTERMINAL_OWNER_PASSWORD", "mot-de-passe-tres-reconnaissable")
    monkeypatch.setenv("FINTERMINAL_OWNER_KEY", "jeton-tres-reconnaissable")

    corps = [
        client.get("/api/v1/health").text,
        client.post("/api/v1/auth/login", json={"password": "faux"}).text,
        client.post("/api/v1/auth/login", json={"password": "mot-de-passe-tres-reconnaissable"}).text,
        client.post("/api/v1/auth/logout").text,
    ]

    for texte in corps:
        assert "mot-de-passe-tres-reconnaissable" not in texte
        assert "jeton-tres-reconnaissable" not in texte


def test_d244_health_sert_DEUX_BOOLEENS_jamais_une_valeur(client, monkeypatch) -> None:
    monkeypatch.setenv("FINTERMINAL_OWNER_PASSWORD", "le-bon")

    bloc = client.get("/api/v1/health").json()["access_control"]

    assert bloc["owner_configured"] is True
    assert isinstance(bloc["owner_authenticated"], bool)


def test_d244_sans_rien_de_configure_le_bloc_le_DIT(client, monkeypatch) -> None:
    monkeypatch.delenv("FINTERMINAL_OWNER_PASSWORD", raising=False)
    monkeypatch.delenv("FINTERMINAL_OWNER_KEY", raising=False)

    bloc = client.get("/api/v1/health").json()["access_control"]

    assert bloc["owner_configured"] is False


def test_d244_la_trace_est_EN_TETE_avant_toute_sortie_anticipee() -> None:
    """La leçon la plus chère de ce lot, figée.

    Placée en fin de `dispatch`, la trace ne s'écrivait pas quand
    `FINTERMINAL_API_KEY` est absente : le `return` de « not configured »
    passe avant. Rien n'était donc journalisé **précisément dans le cas où
    tout est ouvert** — l'inverse de ce qu'on veut voir. C'est un test qui l'a
    trouvé, pas une relecture.
    """
    import inspect

    from app.middleware import SharedKeyMiddleware

    src = inspect.getsource(SharedKeyMiddleware.dispatch)

    assert src.index("est_chemin_personnel") < src.index("if not configured")


def test_d244_la_trace_s_ecrit_meme_SANS_cle_partagee_configuree(
    client_tolerant, monkeypatch, caplog
) -> None:
    """Le cas de la leçon ci-dessus, vérifié par le comportement et pas par le texte."""
    monkeypatch.delenv("FINTERMINAL_API_KEY", raising=False)
    monkeypatch.delenv("FINTERMINAL_OWNER_PASSWORD", raising=False)
    monkeypatch.delenv("FINTERMINAL_OWNER_KEY", raising=False)

    with caplog.at_level("WARNING"):
        client_tolerant.get("/api/v1/portfolio/summary")

    assert any("D244" in m and "configuré=False" in m for m in caplog.messages)


# --- la mesure qui a corrigé la conception du cookie -------------------------


def test_d244_la_connexion_rend_le_JETON_dans_le_corps(client, monkeypatch) -> None:
    """Sans quoi le front ne pourrait pas s'authentifier en production.

    Mesuré le 2026-12-25 : `up.railway.app` est sur la Public Suffix List
    (ligne 16045 d'un fichier de 17 290 lignes, téléchargé et vérifié), donc
    `finterminal-front-production.up.railway.app` et son homologue `-back-`
    sont **deux sites distincts**. Aucun cookie `SameSite` ne les traverse. Et
    `app/main.py` pose `allow_credentials=False`, ce qui l'interdirait de
    toute façon.
    """
    monkeypatch.setenv("FINTERMINAL_OWNER_PASSWORD", "le-bon")
    monkeypatch.setenv("FINTERMINAL_SESSION_SECRET", "secret-de-test")

    corps = client.post("/api/v1/auth/login", json={"password": "le-bon"}).json()

    assert corps["header"] == owner_access.EN_TETE_PROPRIETAIRE
    assert owner_access.jeton_valide(corps["token"])


def test_d244_le_jeton_de_session_authentifie_PAR_L_EN_TETE(client, monkeypatch) -> None:
    """Le défaut qui aurait rendu tout l'édifice inerte.

    L'en-tête n'acceptait d'abord que la clé statique. Le front se serait
    connecté, aurait reçu un jeton, et se serait vu refuser à chaque appel —
    et le défaut n'aurait éclaté qu'à l'étape 3, c'est-à-dire au pire moment.
    """
    monkeypatch.setenv("FINTERMINAL_OWNER_PASSWORD", "le-bon")
    monkeypatch.setenv("FINTERMINAL_SESSION_SECRET", "secret-de-test")
    monkeypatch.delenv("FINTERMINAL_OWNER_KEY", raising=False)

    jeton = client.post("/api/v1/auth/login", json={"password": "le-bon"}).json()["token"]
    # Un client NEUF, sans le cookie : on isole bien le chemin de l'en-tête.
    from app.main import app

    with TestClient(app) as sans_cookie:
        bloc = sans_cookie.get(
            "/api/v1/health", headers={owner_access.EN_TETE_PROPRIETAIRE: jeton}
        ).json()["access_control"]

    assert bloc["owner_authenticated"] is True


def test_d244_un_jeton_de_session_FALSIFIE_en_en_tete_est_refuse(
    client, monkeypatch
) -> None:
    monkeypatch.setenv("FINTERMINAL_SESSION_SECRET", "secret-de-test")
    monkeypatch.delenv("FINTERMINAL_OWNER_KEY", raising=False)

    bloc = client.get(
        "/api/v1/health",
        headers={owner_access.EN_TETE_PROPRIETAIRE: "charge.signature-inventee"},
    ).json()["access_control"]

    assert bloc["owner_authenticated"] is False


def test_d244_la_cle_statique_marche_TOUJOURS_pour_le_MCP(client, monkeypatch) -> None:
    """Les deux formes d'en-tête coexistent : le pilote ne se connecte pas."""
    monkeypatch.setenv("FINTERMINAL_OWNER_KEY", "cle-du-pilote")
    monkeypatch.setenv("FINTERMINAL_SESSION_SECRET", "secret-de-test")

    bloc = client.get(
        "/api/v1/health", headers={owner_access.EN_TETE_PROPRIETAIRE: "cle-du-pilote"}
    ).json()["access_control"]

    assert bloc["owner_authenticated"] is True
