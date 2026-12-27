"""D268 — l'unite d'une DIFFERENCE n'est pas celle de ses termes.

Deux familles de defauts, et elles ne se corrigent pas de la meme facon.

**Etiquettes fausses, valeurs justes.** Un ecart de deux taux est en POINTS de
pourcentage. Mesure du 2026-12-25 sur le payload de `/macro/us/curve` au
2026-12-22, VERIFIABLE DEPUIS CE PAYLOAD SEUL :

    nominal : 10Y = 5,02   2Y = 4,85   3M = 4,45
    spreads : 10Y_2Y = 0,17 = 5,02 - 4,85
              10Y_3M = 0,57 = 5,02 - 4,45

Un seul champ `unit: "percent"` couvrait les deux blocs.

**Valeurs fausses.** `refinery_utilization` est DEJA en pourcent, et sa
variation etait servie en pourcent : un « pourcentage d'un pourcentage ».
"""

import pytest

from app.services import eia_energy as E
from app.services import unit_labels as U

#: Releve REEL de `/macro/us/curve` au 2026-12-22 (production, 2026-12-25).
COURBE_10Y, COURBE_2Y, COURBE_3M = 5.02, 4.85, 4.45
SPREAD_10Y_2Y, SPREAD_10Y_3M = 0.17, 0.57

#: Releve REEL enregistre en §7 de `docs/phase0/eia-energy.md`.
RAFF_VALEUR, RAFF_PRECEDENT, RAFF_AN = 96.8, 97.8, 93.3


# ---------------------------------------------------------------------------
# La mesure, verifiable depuis le payload servi
# ---------------------------------------------------------------------------

def test_les_ecarts_servis_SONT_des_differences_de_la_courbe_servie():
    """La preuve tient dans le payload : rien d'autre n'est necessaire.

    C'est le seul type de constat que la doctrine du depot autorise a trancher
    — une contradiction entre deux champs servis.
    """
    assert COURBE_10Y - COURBE_2Y == pytest.approx(SPREAD_10Y_2Y, abs=1e-9)
    assert COURBE_10Y - COURBE_3M == pytest.approx(SPREAD_10Y_3M, abs=1e-9)


# ---------------------------------------------------------------------------
# Le module d'unites
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "unite, attendu",
    [
        ("percent", "percentage_points"),
        ("percent_per_annum", "percentage_points"),
        ("PERCENT", "percentage_points"),
        ("  percent  ", "percentage_points"),
        ("percentage_points", "percentage_points"),
        ("millions_usd", "millions_usd"),
        ("index", "index"),
        ("million_barrels", "million_barrels"),
        (None, "unknown"),
        ("", "unknown"),
        ("   ", "unknown"),
    ],
    ids=["pct", "pct_an", "majuscules", "espaces", "deja_pp", "usd", "index",
         "barils", "none", "vide", "blanc"],
)
def test_l_unite_d_une_difference(unite, attendu):
    assert U.difference_unit(unite) == attendu


def test_la_regle_est_STABLE_par_composition():
    """Des points moins des points font encore des points.

    C'est ce qui permet de l'appliquer sans savoir combien de soustractions
    ont deja eu lieu — un ecart d'ecarts reste en points.
    """
    u = "percent"
    for _ in range(4):
        u = U.difference_unit(u)
    assert u == U.PERCENTAGE_POINTS


def test_percentage_points_n_est_PAS_un_pourcentage():
    """La distinction qui interdit le test sur la sous-chaine « percent ».

    `percentage_points` contient le mot, et serait pris pour un pourcentage par
    un `in` — donc une difference de points serait re-convertie en points une
    fois de trop, ou pire, traitee comme une base de variation relative.
    """
    assert "percent" in "percentage_points"
    assert U.is_percent_like("percentage_points") is False
    assert U.is_percent_like("percent") is True
    assert U.is_percent_like(None) is False


@pytest.mark.parametrize(
    "unite, units, attendu",
    [
        ("percent", "lin", "percent"),
        ("percent", None, "percent"),
        ("millions_usd", "lin", "millions_usd"),
        ("millions_usd", "pc1", "percent"),
        ("millions_usd", "pch", "percent"),
        ("millions_usd", "pca", "percent_per_annum"),
        ("millions_usd", "cch", "percent_per_annum"),
        ("millions_usd", "cca", "percent_per_annum"),
        ("millions_usd", "log", "natural_log_of_series_units"),
        ("millions_usd", "chg", "millions_usd"),
        ("percent", "chg", "percentage_points"),
        ("percent", "ch1", "percentage_points"),
        ("percent", "pc1", "percent"),
        (None, "lin", "unknown"),
        ("percent", "inconnue", "unknown"),
    ],
    ids=["lin_pct", "defaut", "lin_usd", "pc1", "pch", "pca", "cch", "cca",
         "log", "chg_usd", "chg_pct", "ch1_pct", "pc1_pct", "sans_unite",
         "transfo_inconnue"],
)
def test_l_unite_apres_transformation_FRED(unite, units, attendu):
    """`routes/macro.py` servait l'unite du REGISTRE quelle que soit la
    transformation — et portait un commentaire qui le reconnaissait."""
    assert U.unit_after_fred_transform(unite, units) == attendu


def test_un_taux_transforme_en_chg_sort_bien_en_POINTS():
    """Le croisement des deux regles : `chg` fait une difference, et une
    difference de taux est en points. C'est le cas que deux regles separees
    auraient manque."""
    assert U.unit_after_fred_transform("percent", "chg") == U.PERCENTAGE_POINTS
    assert U.unit_after_fred_transform("percent", "pc1") == "percent"


def test_toutes_les_transformations_FRED_de_la_route_sont_COUVERTES():
    """Une transformation acceptee par la route et absente de la table rendrait
    `unknown` sur un appel parfaitement valide."""
    from app.routes.macro import FredUnits
    import typing

    acceptees = set(typing.get_args(FredUnits))
    assert acceptees <= set(U.FRED_UNITS_RESULT), (
        acceptees - set(U.FRED_UNITS_RESULT)
    )
    assert "lin" in acceptees


# ---------------------------------------------------------------------------
# Les blocs SERVIS
# ---------------------------------------------------------------------------

def test_la_courbe_US_SERT_une_unite_PAR_BLOC():
    """Le payload, pas le code source : c\'est ce qui sort qui compte.

    On rejoue ici les valeurs REELLES du 2026-12-22, et l\'ecart recalcule par
    le module retombe sur celui que la production sert.
    """
    from datetime import date as _d

    from app.services import macro_extended as mx

    courbe = mx.build_curve(
        {
            "TREASURY_10Y": [(_d(2026, 12, 22), COURBE_10Y)],
            "TREASURY_2Y": [(_d(2026, 12, 22), COURBE_2Y)],
            "TREASURY_3M": [(_d(2026, 12, 22), COURBE_3M)],
        }
    )
    # Le contrat historique ne bouge pas.
    assert courbe["unit"] == "percent"
    # Et chaque bloc porte desormais la sienne.
    assert courbe["curves_unit"] == "percent"
    assert courbe["spreads_unit"] == "percentage_points"
    # Les VALEURS sont celles de la production, inchangees.
    assert courbe["spreads"]["10Y_2Y"] == pytest.approx(SPREAD_10Y_2Y, abs=1e-9)
    assert courbe["spreads"]["10Y_3M"] == pytest.approx(SPREAD_10Y_3M, abs=1e-9)


def test_la_courbe_EURO_aussi():
    """Meme defaut, meme correctif, et ses ecarts sont RECALCULES eux aussi
    (recoupes 38 fois sur 38 contre les series officielles de la BCE)."""
    import inspect

    from app.services import euro_curve

    src = inspect.getsource(euro_curve)
    assert '"curves_unit": "percent_per_annum"' in src
    assert '"spreads_unit": unit_labels.difference_unit("percent_per_annum")' in src
    assert U.difference_unit("percent_per_annum") == "percentage_points"


def test_les_revisions_ALFRED_nomment_l_unite_de_LA_REVISION():
    """`revision = latest - first`, donc une difference.

    Une revision de 0,2 sur un taux de chomage est 0,2 POINT, pas 0,2 %.
    """
    import inspect

    from app.services import alfred_revisions

    src = inspect.getsource(alfred_revisions)
    assert '"revision_unit"' in src
    assert "latest - first" in src or "l - f" in src


# ---------------------------------------------------------------------------
# Le « pourcentage d'un pourcentage » de l'EIA — le defaut de VALEUR
# ---------------------------------------------------------------------------

def test_le_taux_d_utilisation_est_declare_EN_POURCENT():
    """La prémisse : si la métrique n'était pas en pourcent, il n'y aurait
    aucun défaut. Et elle est la SEULE du module à l'être."""
    pct = [m for m in E.PETROLEUM_METRICS if m.unit == E.UNIT_PERCENT]
    assert [m.key for m in pct] == ["refinery_utilization"]


def test_la_variation_servie_etait_un_POURCENTAGE_D_UN_POURCENTAGE():
    """La mesure, sur le relevé réel enregistré au dépôt."""
    pct_semaine = 100.0 * (RAFF_VALEUR - RAFF_PRECEDENT) / RAFF_PRECEDENT
    pct_annee = 100.0 * (RAFF_VALEUR - RAFF_AN) / RAFF_AN
    assert pct_semaine == pytest.approx(-1.02, abs=0.005)
    assert pct_annee == pytest.approx(3.75, abs=0.005)
    # Les vraies variations, en POINTS :
    assert RAFF_VALEUR - RAFF_PRECEDENT == pytest.approx(-1.0, abs=1e-9)
    assert RAFF_VALEUR - RAFF_AN == pytest.approx(3.5, abs=1e-9)
    # Le piège de la semaine : les deux nombres se RESSEMBLENT.
    assert abs(pct_semaine - (RAFF_VALEUR - RAFF_PRECEDENT)) < 0.03
    # Sur l'année, 0,25 point d'écart.
    assert abs(pct_annee - (RAFF_VALEUR - RAFF_AN)) == pytest.approx(0.2513, abs=1e-4)


@pytest.mark.parametrize("base", [60.0, 80.0, 96.8])
def test_un_pourcentage_d_un_pourcentage_DEPEND_DU_NIVEAU(base):
    """Le défaut de fond, pire que l'écart : la même hausse de 1,0 point sort
    sous trois chiffres différents selon le niveau, donc le chiffre servi
    n'était pas comparable avec lui-même dans le temps."""
    relatif = 100.0 * 1.0 / base
    attendu = {60.0: 1.67, 80.0: 1.25, 96.8: 1.03}[base]
    assert relatif == pytest.approx(attendu, abs=0.005)
    # La variation en POINTS, elle, ne dépend pas du niveau.
    assert (base + 1.0) - base == pytest.approx(1.0, abs=1e-9)


# ---------------------------------------------------------------------------
# Le payload SERVI, sur le rapport REEL du 2026-09-16. Les trois tests ci-dessus
# qui lisent le CODE SOURCE ne prouvent pas ce qui sort ; ceux-ci le prouvent.
# ---------------------------------------------------------------------------

import json
from pathlib import Path


def _tables_du_rapport_reel():
    """Le meme rapport que `tests/test_eia_energy.py`, celui du 2026-09-16."""
    rapports = json.loads(
        (Path(__file__).parent / "fixtures" / "eia" / "reports.json").read_text(
            encoding="utf-8"
        )
    )
    return {
        int(n): E.parse_wpsr_table(int(n), e["text"], E.WPSR_TABLES[int(n)])
        for n, e in rapports["wpsr"].items()
    }


def test_la_variation_relative_du_taux_d_utilisation_est_SERVIE_A_NULL():
    """Le coeur du correctif, sur le chemin reel et le rapport reel."""
    serie = E.build_petroleum_series(_tables_du_rapport_reel())["refinery_utilization"]
    assert serie["status"] == "ok"
    assert serie["unit"] == "percent"
    assert serie["change_1w_pct"] is None
    assert serie["change_1y_pct"] is None
    assert serie["change_1w_pct_unavailable_reason"] == "rate_like_change_is_in_points"
    assert serie["change_1y_pct_unavailable_reason"] == "rate_like_change_is_in_points"


def test_les_variations_en_POINTS_sont_servies_a_la_place():
    """Null seul aurait laisse la ligne SANS variation : le vide a la place
    d\'un chiffre faux, quand le chiffre juste etait deja calcule."""
    serie = E.build_petroleum_series(_tables_du_rapport_reel())["refinery_utilization"]
    assert serie["change_1w"] == pytest.approx(-1.0, abs=1e-9)
    # `change_1y` etait CALCULE puis JETE (`_, change_1y_pct, ...`).
    assert "change_1y" in serie, "la variation annuelle absolue doit etre servie"
    assert serie["change_1y"] == pytest.approx(3.5, abs=1e-9)


def test_les_autres_metriques_GARDENT_leur_variation_relative():
    """La moitie du controle : un correctif qui toucherait les lignes justes
    ne serait pas un correctif. Neuf metriques sur dix ne sont pas en pourcent.
    """
    series = E.build_petroleum_series(_tables_du_rapport_reel())
    for cle, serie in series.items():
        if cle == "refinery_utilization":
            continue
        assert serie["unit"] != E.UNIT_PERCENT
        if serie.get("previous") not in (None, 0) and serie.get("previous", 0) > 0:
            assert serie["change_1w_pct"] is not None, cle
    # Et les valeurs du rapport n\'ont pas bouge.
    assert series["crude_commercial"]["value"] == 423.429
    assert series["refinery_utilization"]["value"] == 96.8


# ---------------------------------------------------------------------------
# La ROUTE `/macro/us/series`. Ajoute apres qu\'un defi eut retire `unit_served`
# sans faire tomber un seul test : la fonction pure etait verrouillee, son
# cablage non. Meme lecon qu\'en D275, sur un autre lot du meme jour.
# ---------------------------------------------------------------------------

from tests.test_macro_extended import FredReplay, make_app


def _serie(cle: str, **params):
    tc = make_app(FredReplay())
    q = "&".join(f"{k}={v}" for k, v in params.items())
    return tc.get(f"/api/v1/macro/us/series/{cle}" + (f"?{q}" if q else "")).json()


def test_la_route_sert_unit_served_A_COTE_de_unit():
    """Sans transformation, les deux coincident : le contrat ne bouge pas."""
    body = _serie("TREASURY_10Y")
    assert body["unit"] == "percent"
    assert body["unit_served"] == "percent"
    # D300 : et la coincidence vaut aussi quand l'unite EST deja des points.
    ecart = _serie("HIGH_YIELD_SPREAD")
    assert ecart["unit"] == "percentage_points"
    assert ecart["unit_served"] == "percentage_points"


def test_une_transformation_pc1_CHANGE_l_unite_servie():
    """`pc1` rend des pourcents quelle que soit l\'unite de la serie.

    C\'est exactement ce que le commentaire du code reconnaissait sans que le
    champ en tienne compte.
    """
    body = _serie("rrp_on", units="pc1")
    assert body["unit"] == "billions_usd", "l\'unite de la SERIE ne change pas"
    assert body["unit_served"] == "percent", "celle des VALEURS, si"
    assert body["params"]["units"] == "pc1"


def test_une_transformation_chg_sur_un_TAUX_rend_des_POINTS():
    """Le croisement des deux regles, servi par la route."""
    # D300 : `HIGH_YIELD_SPREAD` servait d'exemple de TAUX ici -- c'est un
    # ECART, et il porte desormais des points des l'origine. L'exemple devient
    # un vrai rendement, et le cas de l'ecart est verifie juste apres : la
    # regle est STABLE, des points moins des points en font encore.
    body = _serie("TREASURY_10Y", units="chg")
    assert body["unit"] == "percent"
    assert body["unit_served"] == "percentage_points"
    ecart = _serie("HIGH_YIELD_SPREAD", units="chg")
    assert ecart["unit"] == "percentage_points"
    assert ecart["unit_served"] == "percentage_points"


def test_une_serie_sans_unite_declaree_ne_fait_pas_AFFIRMER_une_unite():
    """`CPI` n\'a pas d\'unite au registre : on le DIT."""
    body = _serie("CPI")
    assert body["unit"] is None
    assert body["unit_served"] == "unknown"
