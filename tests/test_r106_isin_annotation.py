"""R106 ter — la pose de l'ISIN sur `/search`, et les quatre raisons d'absence.

Le refus d'hier ne portait pas sur l'ISIN mais sur sa SOURCE. Ces tests gardent
la distinction, et la règle qui va avec : **une absence porte toujours sa
raison, et « je n'ai pas pu regarder » n'est pas « j'ai regardé et il n'y est
pas »**.
"""

import pathlib

from app.services import instrument_reference as ref
from app.services import isin_annotation as ann

RACINE = pathlib.Path(__file__).resolve().parents[1]
ROUTE = RACINE / "app" / "routes" / "discovery.py"

#: Les cas où `yfinance.Ticker.isin` se trompe (mesure R30), relus dans le
#: référentiel le 2026-12-27 : les quatre sont justes, et le PAYS le montre.
CAS_QUE_YFINANCE_RATAIT = {
    "ASML.AS": "NL0010273215",
    "MC.PA": "FR0000121014",
    "AIXA.DE": "DE000A0WMPJ6",
    "RIO.L": "GB0007188757",
}


def _charge(symboles: list[str]) -> dict:
    moitie = len(symboles) // 2
    return {
        "by_name": {
            "matches": [{"listings": [{"symbol": s} for s in symboles[:moitie]]}]
        },
        "by_symbol": [{"symbol": s} for s in symboles[moitie:]],
    }


def _toutes_les_lignes(charge: dict) -> list[dict]:
    lignes = []
    for groupe in charge["by_name"]["matches"]:
        lignes.extend(groupe["listings"])
    lignes.extend(charge["by_symbol"])
    return lignes


def test_les_QUATRE_raisons_sont_distinctes_deux_a_deux() -> None:
    assert len(ann.RAISONS) == 4
    assert len(set(ann.RAISONS)) == 4
    assert ann.REFERENTIEL_ILLISIBLE not in {
        ref.ISIN_CLASSE_SANS_COLONNE,
        ref.ISIN_SYMBOLE_SANS_VALEUR,
        ref.ISIN_HORS_REFERENTIEL,
    }


def test_les_quatre_cas_que_yfinance_ratait_portent_le_BON_pays() -> None:
    """Le préfixe d'un ISIN est son pays : c'est ce qui rendait les faux visibles."""
    attendus = {"ASML.AS": "NL", "MC.PA": "FR", "AIXA.DE": "DE", "RIO.L": "GB"}
    for symbole, isin in CAS_QUE_YFINANCE_RATAIT.items():
        assert isin[:2] == attendus[symbole], symbole


def test_un_referentiel_ILLISIBLE_ne_fait_pas_tomber_la_recherche() -> None:
    charge = _charge(["AAPL", "ASML.AS"])
    bloc = ann.annotate(charge, None)
    assert bloc["source"] is None
    assert bloc["unavailable_reason"] == ann.REFERENTIEL_ILLISIBLE
    assert bloc["isin_served"] == 0
    for ligne in _toutes_les_lignes(charge):
        assert ligne["isin"] is None
        assert ligne["isin_unavailable_reason"] == ann.REFERENTIEL_ILLISIBLE


def test_un_referentiel_LU_mais_sans_le_symbole_dit_autre_chose() -> None:
    """La distinction qui compte : lu et absent, ce n'est pas illisible."""
    charge = _charge(["ZZZZ", "YYYY"])
    bloc = ann.annotate(charge, {})
    assert bloc["unavailable_reason"] is None
    assert bloc["source"] == ann.SOURCE
    for ligne in _toutes_les_lignes(charge):
        assert ligne["isin_unavailable_reason"] == ref.ISIN_HORS_REFERENTIEL


def test_les_trois_autres_raisons_arrivent_bien_jusqu_a_la_ligne() -> None:
    charge = _charge(["ASML.AS", "SANSISIN", "^GSPC", "ZZZZ"])
    index = {
        "ASML.AS": ("NL0010273215", None),
        "SANSISIN": (None, ref.ISIN_SYMBOLE_SANS_VALEUR),
        "^GSPC": (None, ref.ISIN_CLASSE_SANS_COLONNE),
    }
    bloc = ann.annotate(charge, index)
    par_symbole = {l["symbol"]: l for l in _toutes_les_lignes(charge)}
    assert par_symbole["ASML.AS"]["isin"] == "NL0010273215"
    assert par_symbole["ASML.AS"]["isin_unavailable_reason"] is None
    assert par_symbole["SANSISIN"]["isin_unavailable_reason"] == ref.ISIN_SYMBOLE_SANS_VALEUR
    assert par_symbole["^GSPC"]["isin_unavailable_reason"] == ref.ISIN_CLASSE_SANS_COLONNE
    assert par_symbole["ZZZZ"]["isin_unavailable_reason"] == ref.ISIN_HORS_REFERENTIEL
    assert bloc["symbols_requested"] == 4
    assert bloc["isin_served"] == 1


def test_un_ISIN_servi_n_a_JAMAIS_de_raison_a_cote_de_lui() -> None:
    """Deux cellules voisines en contradiction : le defaut que ce depot refuse.

    LE PREMIER JET DE CE TEST ETAIT VIDE, et un defi l'a montre : il ne
    passait que des entrees dont la raison etait DEJA nulle, donc supprimer
    la garde `None if isin else raison` ne changeait rien et le test restait
    vert. Un test qui n'eprouve que le cas facile ne garde rien.

    L'entree CONTRADICTOIRE ci-dessous est le vrai cas : un index bati de
    travers porterait un ISIN ET une raison. La pose doit laisser tomber la
    raison, parce qu'un ISIN servi a cote d'un « pas d'ISIN » met la reponse
    en contradiction avec elle-meme.
    """
    charge = _charge(["AAPL", "MSFT"])
    ann.annotate(
        charge,
        {
            "AAPL": ("US0378331005", None),
            # contradictoire a dessein : ISIN present ET raison posee
            "MSFT": ("US5949181045", ref.ISIN_SYMBOLE_SANS_VALEUR),
        },
    )
    for ligne in _toutes_les_lignes(charge):
        assert ligne["isin"], ligne
        assert ligne["isin_unavailable_reason"] is None, ligne


def test_la_casse_du_symbole_ne_fait_pas_perdre_l_ISIN() -> None:
    charge = {"by_name": {"matches": [{"listings": [{"symbol": "asml.as"}]}]}, "by_symbol": []}
    ann.annotate(charge, {"ASML.AS": ("NL0010273215", None)})
    assert charge["by_name"]["matches"][0]["listings"][0]["isin"] == "NL0010273215"


def test_les_symboles_sont_releves_sur_les_DEUX_voies_sans_doublon() -> None:
    charge = _charge(["AAPL", "MSFT", "AAPL", "NVDA"])
    assert ann.symboles(charge) == ["AAPL", "MSFT", "NVDA"]


def test_le_module_de_pose_reste_PUR() -> None:
    """Aucun accès base ni réseau : l'index lui est passé déjà lu."""
    import ast

    source = (RACINE / "app" / "services" / "isin_annotation.py").read_text(
        encoding="utf-8"
    )
    importes: set[str] = set()
    for noeud in ast.walk(ast.parse(source)):
        if isinstance(noeud, ast.Import):
            importes |= {a.name.split(".")[0] for a in noeud.names}
        elif isinstance(noeud, ast.ImportFrom) and noeud.module:
            importes.add(noeud.module.split(".")[0])
    assert importes <= {"typing", "app"}, importes
    for interdit in ("httpx", "session", "select(", "await "):
        assert interdit not in source, interdit


def test_la_route_RENDS_la_connexion_avant_de_travailler_D252() -> None:
    """`/search` attend Yahoo : `Depends(get_db)` tiendrait la connexion tout du long.

    Le controle lit le CODE seul, decoupe par AST et DOCSTRING RETIREE. Un
    filtre sur le debut de ligne ne suffisait pas : la docstring de l'aide
    cite `Depends(get_db)` pour l'ecarter, et la citation tombe au milieu
    d'un paragraphe, donc sur une ligne qui ne commence par aucun guillemet.
    Un controle qui lit les commentaires accuse l'explication d'etre le
    defaut qu'elle decrit.
    """
    import ast

    source = ROUTE.read_text(encoding="utf-8")
    arbre = ast.parse(source)
    aides = [
        n
        for n in arbre.body
        if isinstance(n, (ast.AsyncFunctionDef, ast.FunctionDef))
        and n.name in ("_attach_isin", "search_symbols")
    ]
    assert {n.name for n in aides} == {"_attach_isin", "search_symbols"}
    for noeud in aides:
        if ast.get_docstring(noeud) is not None:
            noeud.body = noeud.body[1:]
    code = {n.name: ast.unparse(n) for n in aides}

    assert "Depends(get_db)" not in code["search_symbols"]
    assert "open_session()" in code["_attach_isin"]
    assert "Depends" not in code["_attach_isin"]


def test_la_politique_servie_ne_dit_plus_qu_aucun_ISIN_n_est_servi() -> None:
    """Le payload affirmait le contraire de ce que la route fait maintenant."""
    source = ROUTE.read_text(encoding="utf-8")
    assert "Aucun ISIN n'est servi" not in source
    assert "ISIN servi depuis NOTRE referentiel hors ligne" in source


def test_les_actions_de_universe_l_emportent_sur_le_referentiel() -> None:
    """Une seule table fait foi par classe ; la garde vise l'homonyme d'une autre."""
    source = ROUTE.read_text(encoding="utf-8")
    aide = source.partition("async def _attach_isin(")[2].partition("\nasync def ")[0]
    assert "if cle not in index:" in aide
    assert aide.index("select(Universe.symbol") < aide.index("InstrumentReference.symbol")
