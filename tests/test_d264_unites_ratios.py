"""D264 — les unités de `/ratios` sont NOMMÉES, et la garde de devise vaut pour les deux chemins.

Deux défauts mesurés le 2026-12-25 et corrigés ici, plus deux FAUX POSITIFS de
l'audit vérifiés et laissés intacts (`docs/phase0/d264-unites-ratios.md`).
"""

import json
import pathlib

import pytest

from app.services import watchlist_metrics as M
from app.services.ratio_units import (
    FRACTION,
    POUR_CENT,
    SANS_UNITE,
    UNITES_YFINANCE,
    ratio_units,
)

RACINE = pathlib.Path(__file__).resolve().parents[1]

#: Les 18 clés que `_yf_ratios` sert, relues dans la route.
def _cles_de_la_route() -> list[str]:
    src = (RACINE / "app" / "routes" / "ticker.py").read_text("utf-8")
    debut = src.index('        keys = [\n')
    fin = src.index("        ]", debut)
    return [
        ligne.strip().strip(',').strip('"')
        for ligne in src[debut:fin].splitlines()[1:]
        if ligne.strip().startswith('"')
    ]


def test_chaque_cle_servie_par_la_route_a_son_unite_mesuree():
    """Une clé servie sans unité déclarée est exactement le défaut du lot."""
    cles = _cles_de_la_route()
    assert len(cles) == 18, cles
    manquantes = [c for c in cles if c not in UNITES_YFINANCE]
    assert manquantes == [], manquantes


def test_la_table_ne_declare_aucune_cle_que_la_route_ne_sert_pas():
    """Annoncer l'unité d'une clé absente promettrait un chiffre qui n'est pas là."""
    en_trop = sorted(set(UNITES_YFINANCE) - set(_cles_de_la_route()))
    assert en_trop == [], en_trop


@pytest.mark.parametrize(
    ("cle", "unite"),
    [
        ("profitMargins", FRACTION),
        ("payoutRatio", FRACTION),
        ("returnOnEquity", FRACTION),
        ("dividendYield", POUR_CENT),
        ("debtToEquity", POUR_CENT),
        ("trailingPE", SANS_UNITE),
        ("beta", SANS_UNITE),
    ],
    ids=lambda v: str(v),
)
def test_les_unites_mesurees_sur_KO_sont_celles_de_la_table(cle, unite):
    """Relevé de production du 2026-12-25 : KO, source `yfinance`.

        profitMargins  0.28654   fraction
        dividendYield  2.25      pourcentage
        debtToEquity   107.449   pourcentage
        trailingPE     27.58651  sans unité
    """
    assert UNITES_YFINANCE[cle] == unite


def test_deux_cles_au_suffixe_TROMPEUR_ne_partagent_PAS_leur_unite():
    """Le coeur du lot : le nom ne dit rien.

    `payoutRatio` est une fraction, `dividendYield` est déjà un pourcentage, et
    aucun des deux ne porte de marque. Si ce test tombe parce que les deux se
    rejoignent, c'est la MESURE qui a changé — relire la source, pas le test.
    """
    assert UNITES_YFINANCE["payoutRatio"] != UNITES_YFINANCE["dividendYield"]
    assert UNITES_YFINANCE["returnOnEquity"] != UNITES_YFINANCE["debtToEquity"]


def test_une_cle_inconnue_est_NOMMEE_et_jamais_rangee_par_defaut():
    """Un défaut silencieux ici serait le facteur 100 que le bloc empêche."""
    bloc = ratio_units({"trailingPE": 1.0, "ratioTotalementNeuf": 2.0})
    assert bloc["keys_without_measured_unit"] == ["ratioTotalementNeuf"]
    assert "ratioTotalementNeuf" not in bloc["by_key"]


def test_le_bloc_ne_crie_pas_sur_les_cles_voisines_de_la_route():
    """`amounts` et `currency_check` ne sont pas des ratios."""
    bloc = ratio_units({"beta": 0.26, "amounts": {}, "currency_check": {}, "units": {}})
    assert bloc["keys_without_measured_unit"] == []


def test_le_bloc_dit_qu_il_ne_convertit_rien():
    bloc = ratio_units({"profitMargins": 0.28})
    assert bloc["converted"] is False
    assert bloc["source_measured"] == "yfinance"


def test_chaque_unite_servie_porte_son_sens():
    """Un code nu obligerait chaque consommateur à deviner s'il multiplie."""
    bloc = ratio_units({"trailingPE": 1.0, "profitMargins": 0.2, "dividendYield": 2.0})
    assert sorted(bloc["meanings"]) == [FRACTION, POUR_CENT, SANS_UNITE]
    assert "jamais" in bloc["meanings"][POUR_CENT].lower()


# --- La garde de devise sur la watchlist -----------------------------------

def _info(quote, financial, pe=20.0, rendement=2.0):
    return {
        "currency": quote,
        "financialCurrency": financial,
        "trailingPE": pe,
        "dividendYield": rendement,
        "trailingEps": 5.0,
        "marketState": "CLOSED",
    }


def test_deux_devises_SERVIES_et_differentes_retirent_les_deux_colonnes():
    """Le cas SONY et NVO, mesuré faux de −26 % et −6,5 %."""
    m = M.build_quote_metrics(_info("USD", "JPY"), "yfinance")
    assert m["pe_ratio"] is None
    assert m["pe_ratio_unavailable_reason"] == M.REASON_MIXED_CURRENCY
    assert m["dividend_yield_pct"] is None
    assert m["dividend_yield_unavailable_reason"] == M.REASON_MIXED_CURRENCY


def test_une_devise_INCONNUE_garde_la_valeur_et_ne_porte_aucune_raison():
    """Mesuré : 7 blobs gelés servent la cotation sans `financialCurrency`.

    Retirer sur une ABSENCE effacerait un PER juste — la doctrine du dépôt ne
    signale que les contradictions vérifiables ENTRE CHAMPS.
    """
    m = M.build_quote_metrics(_info("USD", None), "yfinance")
    assert m["pe_ratio"] == pytest.approx(20.0)
    assert m["pe_ratio_unavailable_reason"] is None
    assert m["dividend_yield_pct"] == pytest.approx(2.0)


def test_la_sous_unite_de_cotation_n_est_PAS_une_autre_devise():
    """RIO.L cote en pence et publie en livres : même devise, autre unité."""
    m = M.build_quote_metrics(_info("GBp", "GBP"), "yfinance")
    assert m["pe_ratio"] == pytest.approx(20.0)
    assert m["pe_ratio_unavailable_reason"] is None


def test_le_controle_de_devise_est_servi_MEME_sur_une_ligne_muette():
    """Sinon une clé absente se lirait comme un accord de devises."""
    assert "currency_check" in M.empty_metrics()
    assert M.empty_metrics()["currency_check"] is None


def test_la_garde_vient_du_MEME_module_que_celle_de_la_fiche():
    """Deux implémentations diraient deux choses du même titre.

    Le panneau ne compare aucune devise lui-même : il appelle la fonction que
    `/ticker/{symbole}/ratios` appelle, et ne recopie ni la table des
    sous-unités ni le test d'égalité.
    """
    src = (RACINE / "app" / "services" / "watchlist_metrics.py").read_text("utf-8")
    assert "from app.services.ratio_currency import withhold_mixed_currency_ratios" in src
    assert "withhold_mixed_currency_ratios(" in src
    # Aucune table de sous-unités recopiée, aucune comparaison de devises faite
    # sur place : ce sont les deux façons de faire diverger les deux lectures.
    assert "_SUBUNITS" not in src
    assert "GBp" not in src
    assert 'info.get("financialCurrency")' not in src


# --- Les deux FAUX POSITIFS, vérifiés et laissés intacts --------------------

def test_le_tear_sheet_APPLIQUE_deja_la_garde_de_devise():
    """Point (3) de la file : vérifié, rien à corriger."""
    src = (RACINE / "app" / "services" / "tear_sheet.py").read_text("utf-8")
    assert 'data.get("currency_check")' in src
    assert 'check.get("withheld")' in src


def test_le_rendement_du_screener_mondial_est_BIEN_un_pourcentage():
    """Point (4) de la file : le nom `_pct` dit juste, et c'est mesuré.

    Les pages amont gelées servent `dividendYield` de 3,31 à 6,08. Une
    fraction de 6,08 vaudrait 608 % : impossible sur BTI.JO. Le champ est donc
    correctement nommé, et rien n'a été touché.
    """
    vus = []
    for f in (RACINE / "tests").rglob("*_page.json"):
        texte = f.read_text("utf-8", errors="ignore")
        if "dividendYield" not in texte:
            continue
        pile = [json.loads(texte)]
        while pile:
            o = pile.pop()
            if isinstance(o, dict):
                v = o.get("dividendYield")
                if isinstance(v, (int, float)) and v:
                    vus.append(v)
                pile.extend(o.values())
            elif isinstance(o, list):
                pile.extend(o)
    assert vus, "aucune page amont gelée ne porte de rendement"
    assert max(vus) > 1.0, max(vus)
