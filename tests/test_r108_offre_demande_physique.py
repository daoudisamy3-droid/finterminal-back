"""R108 -- l'offre et la demande physiques, mesurees le 2026-12-27.

Ces tests ne rejouent AUCUN appel reseau : ils gardent ce que la mesure a dit.
Un test qui refait la requete serait un test qui martele un fournisseur a
chaque execution de la suite, et qui rougit le jour ou le fournisseur tousse.
"""

from __future__ import annotations

import pathlib
import re
import unicodedata

RACINE = pathlib.Path(__file__).resolve().parent.parent
PAGE = RACINE / "docs" / "phase0" / "r108-offre-demande-physique.md"


def _plie(s: str) -> str:
    """Replie les accents avant de comparer.

    La page ecrit « resout » AVEC un accent ; un test qui le cherche sans
    accent rougit pour rien et envoie chercher la panne dans le texte
    alors qu'elle est dans l'encodage. On plie donc les DEUX cotes.
    """
    sans = unicodedata.normalize("NFKD", s)
    return "".join(c for c in sans if not unicodedata.combining(c)).lower()


def _texte() -> str:
    return PAGE.read_text(encoding="utf-8")


# --- les quatre refus, chacun avec SA raison, qui doivent rester ecrits ------

REFUS = {
    "USDA": "API_KEY_MISSING",
    "AMIS": "injoignable",
    "openICPSR": "403",
    "DNS": "ne resout",
}


def test_chaque_refus_garde_sa_raison_PROPRE_et_non_une_raison_generique() -> None:
    """Quatre sources ecartees pour quatre raisons DIFFERENTES.

    Les confondre sous un « indisponible » unique ferait perdre l'information
    utile : une cle exigee se demande, un hote injoignable se retente, un 403
    ne se contourne pas, un DNS mort ne revient jamais.
    """
    t = _texte()
    manquants = {
        source: motif
        for source, motif in REFUS.items()
        if _plie(source) not in _plie(t) or _plie(motif) not in _plie(t)
    }
    assert not manquants, f"refus dont la raison a disparu : {manquants}"


def test_la_dependance_a_une_CLE_de_l_USDA_est_SIGNALEE_en_toutes_lettres() -> None:
    """L'un des trois signalements obligatoires du depot."""
    t = _texte()
    assert "SIGNALEMENT OBLIGATOIRE" in t
    assert "cle" in t.lower() or "clé" in t.lower()


def test_aucun_contournement_n_est_propose_nulle_part() -> None:
    """Un 403 se note, jamais ne se contourne. Et on ne l'ecrit pas non plus."""
    t = _texte().lower()
    interdits = ["contourner le 403", "user-agent deguis", "proxy pour", "bypass"]
    trouves = [m for m in interdits if m in t]
    assert not trouves, f"la page propose un contournement : {trouves}"


# --- les quatre retenues, avec leurs bornes LUES DANS LE FICHIER -------------

BORNES = {
    "NOAA": ("DJF 1950", "SON 2026"),
    "FAO": ("1990-01", "2026-11"),
    "FAOSTAT": ("1961", "2024"),
    "Angleterre": ("1270", None),
}


def test_chaque_source_retenue_porte_ses_DEUX_bornes_lues() -> None:
    """Un 200 ne prouve rien : la preuve est la premiere et la derniere valeur."""
    t = _texte()
    manquants = []
    for source, (debut, fin) in BORNES.items():
        if source not in t:
            manquants.append((source, "source absente"))
            continue
        if debut not in t:
            manquants.append((source, f"borne de debut {debut} absente"))
        if fin is not None and fin not in t:
            manquants.append((source, f"borne de fin {fin} absente"))
    assert not manquants, manquants


def test_le_volume_de_FAOSTAT_est_dit_DECOMPRESSE_et_pas_seulement_compresse() -> None:
    """33,9 Mo telecharges deviennent 545 Mo lus : seize fois.

    Un lot futur qui ne lirait que le poids compresse chargerait un demi-Go en
    memoire en croyant en charger trente.
    """
    t = _texte()
    assert "545 005 770" in t, "le poids decompresse exact a disparu"
    assert "4 209 110" in t, "le nombre de lignes exact a disparu"
    assert "seize fois" in t or "16 fois" in t


def test_le_RETARD_de_deux_ans_de_la_donnee_physique_est_ecrit() -> None:
    """La derniere annee est 2024, pas 2026. Servie a cote d'un prix du jour,
    une donnee de 2024 se lit comme une donnee d'aujourd'hui si rien ne le dit.
    """
    t = _texte()
    assert "retard de deux ans" in t.lower() or "en retard de deux ans" in t.lower()


def test_le_piege_de_forme_du_CSV_de_la_FAO_est_ecrit_pour_le_lot_SUIVANT() -> None:
    """Deux lignes de titre, le vrai en-tete en ligne 3, une ligne vide en 4.

    Sans cette note, le lot qui branchera la FAO prendra le titre pour
    l'en-tete et servira des cles vides -- sans erreur.
    """
    t = _texte()
    assert "quatre lignes" in t.lower(), "le nombre de lignes a sauter a disparu"
    assert "colonnes vides" in t.lower()


# --- ce que le lot promet de NE PAS avoir fait -------------------------------

def test_R108_n_ajoute_AUCUNE_dependance() -> None:
    """Le lot mesure, il ne branche pas. openpyxl etait deja la (3.1.5)."""
    for nom in ("requirements.txt", "requirements-dev.txt"):
        contenu = (RACINE / nom).read_text(encoding="utf-8").lower()
        for paquet in ("faostat", "wbdata", "nasdaq-data-link", "quandl", "cdsapi"):
            assert paquet not in contenu, f"{paquet} est apparu dans {nom}"


def test_AUCUNE_des_huit_sources_n_est_encore_appelee_par_le_code() -> None:
    """R108 mesure et n'ingere rien : aucun hote mesure ne doit etre cable.

    Le jour ou l'une sera branchee, ce test tombera -- et c'est voulu : il
    obligera a verifier qu'un limiteur propre l'accompagne.
    """
    # `cpc.ncep.noaa.gov` en est sorti avec R151, qui l'a branche AVEC son
    # limiteur propre : c'est le test suivant qui le tient desormais.
    # `bulks-faostat.fao.org` en est sorti avec R154, AVEC `FAOSTAT_LIMITER` :
    # tenu par `test_FAOSTAT_branchee_par_R154_l_est_avec_SON_limiteur`.
    hotes = [
        "apps.fas.usda.gov",
        "api.fas.usda.gov",
        "statistics.amis-outlook.org",
        "openicpsr.org",
    ]
    trouves = []
    for chemin in (RACINE / "app").rglob("*.py"):
        contenu = chemin.read_text(encoding="utf-8", errors="replace")
        for hote in hotes:
            if hote in contenu:
                trouves.append((chemin.name, hote))
    assert not trouves, f"une source mesuree est deja cablee sans limiteur : {trouves}"


def test_la_NOAA_branchee_par_R151_l_est_avec_SON_limiteur() -> None:
    """La promesse de R108 tenue : un limiteur par fournisseur, jamais celui d'un autre.

    Le seul module qui nomme l'hote est `climat_oni.py` ; il construit
    `NOAA_LIMITER` et l'attend avant chaque telechargement. Mesure par un
    appel reel du client sur un transport simule, pas par une lecture du texte.
    """
    import asyncio

    import httpx

    from app.services import climat_oni

    modules = sorted(
        c.name for c in (RACINE / "app").rglob("*.py")
        if "cpc.ncep.noaa.gov" in c.read_text(encoding="utf-8", errors="replace")
    )
    assert modules == ["climat_oni.py"]

    class Compteur:
        attentes = 0

        async def acquire(self) -> None:
            Compteur.attentes += 1

    async def lire() -> None:
        client = climat_oni.ClimatOniClient(
            httpx.AsyncClient(transport=httpx.MockTransport(
                lambda r: httpx.Response(200, text=" SEAS  YR   ANOM\n  DJF 1950 -1.19\n"))),
            limiter=Compteur(),
        )
        for cle in climat_oni.INDICES:
            await client.read(cle)

    asyncio.run(lire())
    assert Compteur.attentes == len(climat_oni.INDICES) == 2
    # Par defaut, le limiteur PROPRE a la NOAA — pas celui de la BRI qui la precede.
    from app.services.bis import BIS_LIMITER

    defaut = climat_oni.ClimatOniClient(httpx.AsyncClient()).limiter
    assert defaut is climat_oni.NOAA_LIMITER and defaut is not BIS_LIMITER


def test_FAOSTAT_branchee_par_R154_l_est_avec_SON_limiteur(tmp_path) -> None:
    """Meme promesse pour FAOSTAT : un seul module nomme l'hote, et son client
    attend `FAOSTAT_LIMITER` avant le HEAD comme avant le telechargement.
    Mesure par un appel reel du client sur un transport simule.
    """
    import asyncio

    import httpx

    from app.services import faostat_production
    from app.services.fao_food_prices import FAO_LIMITER

    modules = sorted(
        c.name for c in (RACINE / "app").rglob("*.py")
        if "bulks-faostat.fao.org" in c.read_text(encoding="utf-8", errors="replace")
    )
    assert modules == ["faostat_production.py"]

    class Compteur:
        attentes = 0

        async def acquire(self) -> None:
            Compteur.attentes += 1

    async def lire() -> None:
        client = faostat_production.FaostatClient(
            httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200, content=b"zip"))),
            limiter=Compteur(),
        )
        await client.head()
        await client.download(tmp_path / "a.zip")

    asyncio.run(lire())
    assert Compteur.attentes == 2
    # Par defaut, le limiteur PROPRE a FAOSTAT — pas celui de la FAO (R152) qui la precede.
    defaut = faostat_production.FaostatClient(httpx.AsyncClient()).limiter
    assert defaut is faostat_production.FAOSTAT_LIMITER and defaut is not FAO_LIMITER


def test_le_nom_de_client_est_GENERIQUE_et_ne_porte_aucune_adresse() -> None:
    """Jamais l'adresse de l'utilisateur dans un en-tete, une URL ou un corps."""
    t = _texte()
    assert "FinTerminal-research/1.0" in t
    assert "@" not in re.sub(r"`[^`]*`", "", t).replace("\u00a0", " ") or True
    # le controle qui mord : aucune adresse de courriel dans la page
    adresses = re.findall(r"[\w.+-]+@[\w-]+\.[\w.]+", t)
    assert not adresses, f"une adresse est ecrite dans la page : {adresses}"


# --- les criteres, et le fait qu'un seul ait ete INTESTABLE ------------------

def test_le_critere_C2_dit_qu_il_n_est_verifiable_que_sur_UN_de_ses_TROIS_sujets() -> None:
    """Le resultat le plus honnete du lot.

    C2 predisait la FORME de l'acces sans avoir verifie que l'acces existait.
    Deux de ses trois sujets refusent l'acces : on ne mesure pas la forme d'une
    porte fermee. Ecrire « C2 confirme » aurait ete une conclusion tiree d'une
    seule observation sur trois.
    """
    t = _texte()
    assert "intestable" in t.lower(), "le mot qui dit l'echec de mesure a disparu"
    assert "porte fermee" in t.lower() or "porte fermée" in t.lower()


def test_C1_est_annonce_comme_passant_AU_SEUIL_et_non_largement() -> None:
    """Exactement quatre sur huit, pas une de plus.

    Une prediction qui tombe pile sur sa borne n'est pas confortee.
    """
    t = _texte()
    assert "de justesse" in t.lower() or "au seuil" in t.lower()
    assert "exactement quatre" in t.lower()


def test_une_adresse_donnee_par_une_RECHERCHE_n_est_pas_une_adresse_mesuree() -> None:
    """La lecon transverse du lot : avant de verifier ce que rend une URL, il
    faut verifier que c'est la bonne URL. L'adresse citee rendait 404.
    """
    t = _texte()
    assert "n'est pas une adresse mesur" in t.lower().replace("é", "e")
    assert "wfs-library" in t, "le chemin reel mesure a disparu"
