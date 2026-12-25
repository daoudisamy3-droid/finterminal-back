"""D260 — la dilution comparait deux exercices dans deux bases de split.

**Ce défaut était SERVI en production.** Mesuré au MCP le 2026-12-25 : AAPL
exercice 2018 rendait `change_pct` **+280,84 %** et `direction: dilution` — la
division 4:1 du 2020-08-31, lue comme une émission, alors qu'Apple rachetait ses
actions.

Les chiffres de ces tests ne sont pas inventés : ils sont **la série réelle**,
lue à la SEC par `EDGARService.get_fundamentals_long("AAPL")` le 2026-12-25.

    exercice   valeur          déposé       base
    2016       5 500 281 000   2018-11-05   avant le split
    2017       5 251 692 000   2019-10-31   avant
    2018      20 000 435 000   2020-10-30   APRÈS
    2019      18 595 651 000   2021-10-29   après
    2020      17 528 214 000   2022-10-28   après

C'est la **seule** frontière du panel dont les deux dépôts encadrent un split :
c'est pourquoi un seul exercice change, et un test l'exige.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from app.services.relative_valuation import shareholder_year
from app.services.quality_scores import _Series

# Le split 4:1 d'Apple, et le 7:1 de 2014 pour que la fenêtre compte.
SPLITS: list[tuple[date, Decimal]] = [
    (date(2014, 6, 9), Decimal(7)),
    (date(2020, 8, 31), Decimal(4)),
]

SERIE_REELLE = {
    2016: ("5500281000", "2018-11-05"),
    2017: ("5251692000", "2019-10-31"),
    2018: ("20000435000", "2020-10-30"),
    2019: ("18595651000", "2021-10-29"),
    2020: ("17528214000", "2022-10-28"),
}


def fondamentaux(serie: dict[int, tuple[str, str | None]]) -> dict:
    return {
        "concepts": {
            "shares_outstanding_diluted": {
                "series": [
                    {
                        "year": an,
                        "value": float(valeur),
                        "end": f"{an}-09-30",
                        "filed": depot,
                        "form": "10-K",
                        "tag_used": "WeightedAverageNumberOfDilutedSharesOutstanding",
                    }
                    for an, (valeur, depot) in sorted(serie.items())
                ]
            }
        }
    }


def bloc(an: int, serie=None, splits=SPLITS) -> dict:
    series = _Series(fondamentaux(serie or SERIE_REELLE))
    rendu = shareholder_year(
        series, an, "shares_outstanding_diluted", None, None, splits=splits
    )
    return rendu["shares"]


# --- 1. Le défaut mesuré, et sa correction ---------------------------------


def test_AAPL_2018_ne_dit_PLUS_dilution_de_280_pourcent():
    """Le chiffre servi en production. Apple rachetait, il annonçait une émission."""
    actions = bloc(2018)
    assert actions["change_pct"] is not None
    assert actions["change_pct"] < 0, actions["change_pct"]
    assert actions["direction"] == "accretion"
    # 20 000 435 000 / (5 251 692 000 × 4) − 1
    assert abs(actions["change_pct"] - (-4.7898)) < 0.01, actions["change_pct"]


def test_le_facteur_de_split_entre_les_deux_DEPOTS_vaut_bien_quatre():
    actions = bloc(2018)
    assert actions["split_factor_between_filings"] == 4.0


def test_previous_reste_LE_NOMBRE_DEPOSE_et_le_redresse_est_servi_a_cote():
    """Remplacer `previous` cacherait le redressement ; ne servir que lui
    laisserait le lecteur refaire la division et retomber sur le défaut."""
    actions = bloc(2018)
    assert actions["previous"] == 5251692000.0
    assert actions["previous_adjusted"] == 21006768000.0


# --- 2. UN SEUL exercice change, et c'est la propriété qui compte -----------


def test_les_exercices_VOISINS_ne_bougent_PAS():
    """2017 et 2019 ont leurs deux dépôts du même côté du split."""
    a2017 = bloc(2017)
    assert abs(a2017["change_pct"] - (-4.5196)) < 0.01, a2017["change_pct"]
    assert a2017["split_factor_between_filings"] == 1.0
    a2019 = bloc(2019)
    assert abs(a2019["change_pct"] - (-7.0238)) < 0.01, a2019["change_pct"]
    assert a2019["split_factor_between_filings"] == 1.0


def test_un_seul_exercice_du_panel_porte_un_facteur_different_de_un():
    """La frontière 2017→2018 est la seule dont les dépôts encadrent un split."""
    facteurs = {
        an: bloc(an)["split_factor_between_filings"]
        for an in (2017, 2018, 2019, 2020)
    }
    assert [an for an, f in facteurs.items() if f != 1.0] == [2018], facteurs


# --- 3. Sans plan de splits : PAS de variation, jamais la fausse ------------


def test_sans_plan_de_splits_la_variation_est_NULLE_avec_sa_raison():
    """Un `null` nommé est honnête ; +280 points ne l'est pas.

    Même choix que `quality_scores.c_shares`, pour la même raison.
    """
    actions = bloc(2018, splits=None)
    assert actions["change_pct"] is None
    assert actions["direction"] is None
    assert actions["change_unavailable_reason"] == "split_plan_unavailable"
    assert actions["previous"] == 5251692000.0
    assert actions["previous_adjusted"] is None


def test_un_plan_VIDE_n_est_pas_un_plan_ABSENT():
    """Aucune division connue ⇒ facteur 1, et la variation est servie."""
    actions = bloc(2018, splits=[])
    assert actions["split_factor_between_filings"] == 1.0
    assert actions["change_unavailable_reason"] is None
    assert actions["change_pct"] is not None


# --- 4. Le chemin yfinance : une seule base, rien à raccorder ---------------


def test_sans_date_de_depot_on_compare_TEL_QUEL_et_sans_raison():
    """Hors US, `filed` est `null` partout et la source ne sert qu'UNE base.

    Il n'y a pas deux dépôts à raccorder : refuser la variation priverait toutes
    les cotations hors US d'un chiffre juste.
    """
    serie = {an: (v, None) for an, (v, _) in SERIE_REELLE.items()}
    actions = bloc(2018, serie=serie, splits=None)
    assert actions["change_unavailable_reason"] is None
    assert actions["split_factor_between_filings"] is None
    assert actions["change_pct"] is not None
    assert actions["previous_adjusted"] == 5251692000.0


# --- 5. L'ajustement n'est écrit qu'UNE FOIS --------------------------------


def test_l_ajustement_vient_du_helper_PARTAGE_et_n_est_pas_recopie():
    """Deux écritures du même ajustement divergeraient sur le cas limite."""
    import ast
    import pathlib

    source = pathlib.Path("app/services/relative_valuation.py").read_text(
        encoding="utf-8"
    )
    arbre = ast.parse(source)
    fonction = next(
        n
        for n in arbre.body
        if isinstance(n, ast.FunctionDef) and n.name == "_previous_in_one_split_basis"
    )
    appels = {
        n.func.id
        for n in ast.walk(fonction)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
    }
    assert "_split_factor" in appels
    # Et le module ne définit pas sa propre version.
    assert not any(
        isinstance(n, ast.FunctionDef) and n.name == "_split_factor" for n in arbre.body
    )


def test_la_comparaison_passe_par_la_garde_et_pas_par_previous_nu():
    """Garde de non-régression : c'est la ligne exacte qui portait le défaut."""
    import pathlib

    source = pathlib.Path("app/services/relative_valuation.py").read_text(
        encoding="utf-8"
    )
    assert "_div(shares - previous, previous)" not in source, (
        "la comparaison est revenue sur le nombre NON redressé"
    )
    assert "_previous_in_one_split_basis" in source
