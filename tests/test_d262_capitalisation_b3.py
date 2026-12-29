"""D262 — la grandeur de la capitalisation est NOMMÉE, et la mesure est figée.

La moitié lisible du lot. La moitié qui corrige le tri attend un `ALTER TABLE`
sur une table peuplée, donc le go du product owner
(`docs/phase0/d262-capitalisation-b3.md` §5).
"""

import pathlib

import pytest

from app.routes import screener as route
from app.services.market_cap_basis import (
    AUCUNE,
    CLASSE,
    EMETTEUR,
    GRANDEUR_PAR_BASE,
    INCONNUE,
    SENS,
    capitalisation_basis,
    comparable_entre_elles,
)

RACINE = pathlib.Path(__file__).resolve().parents[1]

#: Le relevé de production du 2026-12-25, au dollar près.
#: `screener(mic="BVMF", country="Brazil", sort="market_cap_usd", limit=50)`.
RACINES_A_DEUX_CLASSES = {
    "PETR": (61_031_092_228.05, 39_552_000_000.0),
    "ITUB": (43_922_201_837.52, 37_540_000_000.0),
    "BBDC": (14_060_000_000.0, 12_970_000_000.0),
    "ITSA": (16_690_000_000.0, 8_966_000_000.0),
    "BPAC": (24_820_000_000.0, 13_910_000_000.0),
    "GGBR": (5_520_000_000.0, 2_665_000_000.0),
    "CMIG": (3_664_000_000.0, 2_891_000_000.0),
    "SANB": (9_175_000_000.0, 8_627_000_000.0),
}


def _code_nu(source: str) -> list[str]:
    """Les lignes de code, sans commentaires ni docstrings.

    `ast` les retire proprement : un `# ALTER TABLE` ou une citation dans une
    docstring n'est pas une migration.
    """
    import ast

    arbre = ast.parse(source)
    for noeud in ast.walk(arbre):
        if isinstance(noeud, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            noeud.body = [
                n
                for n in noeud.body
                if not (
                    isinstance(n, ast.Expr)
                    and isinstance(n.value, ast.Constant)
                    and isinstance(n.value.value, str)
                )
            ] or [ast.Pass()]
    return ast.unparse(ast.fix_missing_locations(arbre)).splitlines()


def test_les_deux_voies_n_ecrivent_PAS_la_meme_grandeur():
    """Le coeur du lot, et il tient en deux lignes de table."""
    assert GRANDEUR_PAR_BASE["b3_common_shares_undated"] == CLASSE
    assert GRANDEUR_PAR_BASE["b3_preferred_shares_undated"] == CLASSE
    assert GRANDEUR_PAR_BASE["dei_cover_page"] == EMETTEUR
    assert GRANDEUR_PAR_BASE["xbrl_period_end"] == EMETTEUR
    assert GRANDEUR_PAR_BASE["xbrl_diluted_average"] == EMETTEUR


def test_la_table_couvre_TOUTES_les_bases_que_le_code_ecrit():
    """Une base servie sans grandeur déclarée est le défaut lui-même.

    Les constantes sont relues dans les deux modules d'ingestion, pas
    recopiées : une sixième base ajoutée là-bas fait tomber ce test ici.
    """
    from app.services import b3_market_cap as b3
    from app.services import discovery_metrics as dm

    posees = {
        b3.SHARES_BASIS_B3_COMMON,
        b3.SHARES_BASIS_B3_PREFERRED,
        dm.SHARES_BASIS_COVER_PAGE,
        dm.SHARES_BASIS_PERIOD_END,
        dm.SHARES_BASIS_DILUTED_AVERAGE,
    }
    assert posees == set(GRANDEUR_PAR_BASE), posees ^ set(GRANDEUR_PAR_BASE)


@pytest.mark.parametrize("racine", sorted(RACINES_A_DEUX_CLASSES), ids=sorted(RACINES_A_DEUX_CLASSES))
def test_la_plus_grosse_classe_ne_fait_PAS_l_emetteur(racine):
    """Figé sur la mesure : entre 52 % et 67 % du total, jamais 100 %."""
    grosse, petite = RACINES_A_DEUX_CLASSES[racine]
    part = grosse / (grosse + petite)
    assert 0.50 < part < 0.70, (racine, part)


def test_petrobras_est_amputee_de_pres_de_quarante_pour_cent():
    """La ligne qui a ouvert la dette, au chiffre près."""
    servie, autre = RACINES_A_DEUX_CLASSES["PETR"]
    emetteur = servie + autre
    manque = 1 - servie / emetteur
    assert emetteur == pytest.approx(100_583_092_228.05, rel=1e-9)
    assert manque == pytest.approx(0.393, abs=0.005)


def test_une_base_inconnue_n_est_JAMAIS_rangee_en_emetteur():
    """Le défaut par défaut serait exactement la lecture fausse."""
    assert capitalisation_basis("une_base_inventee", 1.0) == INCONNUE
    assert capitalisation_basis(None, 1.0) == INCONNUE


def test_sans_capitalisation_il_n_y_a_aucune_grandeur_a_nommer():
    assert capitalisation_basis("b3_common_shares_undated", None) == AUCUNE
    assert capitalisation_basis(None, None) == AUCUNE


def test_une_seule_ligne_de_classe_rend_le_classement_faux():
    """Le tri est global : une ligne suffit."""
    assert comparable_entre_elles([EMETTEUR, EMETTEUR, AUCUNE]) is True
    assert comparable_entre_elles([EMETTEUR, CLASSE]) is False
    assert comparable_entre_elles([EMETTEUR, INCONNUE]) is False
    assert comparable_entre_elles([]) is True


def test_chaque_grandeur_porte_son_sens():
    assert set(SENS) == {EMETTEUR, CLASSE, AUCUNE, INCONNUE}
    assert "52" in SENS[CLASSE], "la mesure doit rester dans le sens servi"


def test_le_screener_sert_la_grandeur_sur_chaque_ligne():
    ligne = route._with_ff48(
        {"symbol": "PETR3.SA", "sic": None, "market_cap_usd": 6.1e10,
         "shares_basis": "b3_common_shares_undated"}
    )
    assert ligne["market_cap_basis"] == CLASSE
    us = route._with_ff48(
        {"symbol": "AAPL", "sic": 3571, "market_cap_usd": 3.5e12,
         "shares_basis": "dei_cover_page"}
    )
    assert us["market_cap_basis"] == EMETTEUR


def test_la_grandeur_est_DERIVEE_et_ne_coute_aucune_colonne():
    """Elle se lit sur `shares_basis`, déjà servi : rien n'est ajouté en base."""
    src = (RACINE / "app" / "services" / "market_cap_basis.py").read_text("utf-8")
    # Sur le CODE, commentaires et docstrings retirés : le module NOMME la
    # règle qu'il refuse d'appliquer (« un `ALTER TABLE` sur une table peuplée
    # est une décision du product owner »), et un grep sur le texte brut
    # trébucherait sur cette citation. Même leçon que les checks du front :
    # dire ce qu'on interdit sans que le grep le prenne pour une infraction.
    code = "\n".join(_code_nu(src))
    assert "ALTER" not in code
    assert "Column(" not in code
    assert "session" not in code and "select(" not in code


def test_le_tri_et_la_bande_de_pairs_ne_sont_PAS_corriges_par_ce_lot():
    """Ce que le lot NE fait pas, figé pour que personne ne le croie fait.

    Servir la capitalisation de l'émetteur demande une colonne de plus sur
    `discovery_metrics`. `refresh_b3_market_cap.py` porte la règle : un `ALTER
    TABLE` sur une table peuplée est une décision du product owner.

    **Retourné à moitié par D262-a** (go de Daoudi le 2026-12-27) : la somme
    des classes est calculée et comptée par `refresh_b3_market_cap`, son DDL
    rendu par `scripts/discovery_metrics_issuer_ddl.py` — mais la colonne
    n'est pas mappée avant l'`ALTER` de production, donc le tri, le filtre et
    la bande de pairs lisent TOUJOURS `market_cap`. D262-b retourne la suite.
    """
    script = (RACINE / "scripts" / "refresh_b3_market_cap.py").read_text("utf-8")
    assert "décision du product owner" in script
    assert route.DISCOVERY_SORTABLE["market_cap_usd"] is route.DiscoveryMetrics.market_cap
    assert "issuer_market_cap" not in [c.name for c in route.DiscoveryMetrics.__table__.columns]
