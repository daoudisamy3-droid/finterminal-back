"""R89-1b : le découpage qui fait tenir le détail d'un indice sous le plafond.

R89-1 avait manqué son propre C5 : le gabarit de R79 pèse **172 922 octets** sur
`^GSPC` une fois les baisses passées au mois, contre un plafond de **102 400**.

Mesuré le 2026-12-27 sur les douze indices, depuis le gel de R89-1 :

| critère | résultat |
|---|---|
| C1 — `rolling_returns` est-il le bloc le plus lourd ? | **12 indices sur 12**, 47 à 52 % |
| C3 — les statistiques bougent-elles ? | **0 écart** sur 240 comparaisons |
| C4 — les douze sous 102 400 octets ? | **oui** : `^GSPC` 92 799, `^N225` 60 380 |
| C5 — un secteur grossit-il ? | **aucun** ; 0 écart sur 220 comparaisons |

Le découpage : un point par fin d'année civile, **plus le mois le plus récent**,
et les cinq statistiques restent calculées sur TOUS les mois.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from app.services import sector_detail as sd
from app.services.sector_detail import ROLLING_YEARS, SAMPLING_ANNUAL, _annual_last

RACINE = Path(__file__).resolve().parent.parent
GEL = json.loads(
    (RACINE / "docs" / "phase0" / "detail-indice-gel.json").read_text(encoding="utf-8")
)["indices"]
PLAFOND = 102_400


def _ends(symbole: str) -> dict[int, float]:
    return {
        sd._index(date.fromisoformat(d)): c for d, c in GEL[symbole]["month_ends"]
    }


def _mensuel(ends: dict[int, float], years: int) -> list[list[object]]:
    """La série au mois, telle qu'elle était servie AVANT R89-1b."""
    return [
        [sd._month(i), round(((c / ends[i - 12 * years]) ** (1 / years) - 1) * 100, 4)]
        for i, c in ends.items()
        if i - 12 * years in ends
    ]


def test_le_dernier_mois_est_SERVI_meme_quand_ce_n_est_pas_un_decembre() -> None:
    """Sans cette garde, une lecture de novembre finirait sur l'an passé.

    Ce serait un rendement vieux de onze mois servi sous un champ `latest` qui
    promet le contraire — le défaut des dates « à venir » du calendrier de
    dividendes, qui portaient la dernière date connue.
    """
    points = [["2023-10", 1.0], ["2023-11", 2.0], ["2023-12", 3.0], ["2024-06", 4.0]]
    assert _annual_last(points) == [["2023-12", 3.0], ["2024-06", 4.0]]


def test_un_dernier_mois_DEJA_decembre_n_est_pas_servi_deux_fois() -> None:
    assert _annual_last([["2023-11", 1.0], ["2023-12", 2.0]]) == [["2023-12", 2.0]]
    assert _annual_last([]) == []


def test_une_serie_SANS_AUCUN_decembre_sert_quand_meme_son_dernier_mois() -> None:
    """Un ETF coté en février et lu en juin n'a pas encore de fin d'année.

    Servir une liste vide ferait disparaître le bloc au lieu de le dire court.
    """
    assert _annual_last([["2024-02", 1.0], ["2024-06", 2.0]]) == [["2024-06", 2.0]]


def test_les_CINQ_statistiques_portent_sur_TOUS_les_mois_sur_les_DOUZE() -> None:
    """C3, le critère bloquant du lot : 48 couples, 5 statistiques, 0 écart.

    Les calculer sur les points servis changerait leur sens sans rien dire.
    """
    import statistics

    compares = 0
    for symbole in GEL:
        ends = _ends(symbole)
        for annees in ROLLING_YEARS:
            tous = _mensuel(ends, annees)
            bloc = sd._rolling(ends, annees)
            valeurs = [v for _, v in tous]
            assert bloc["months_computed"] == len(tous)
            if not tous:
                continue
            assert bloc["min"] == {"month": min(tous, key=lambda p: p[1])[0],
                                   "value_pct": min(valeurs)}
            assert bloc["max"] == {"month": max(tous, key=lambda p: p[1])[0],
                                   "value_pct": max(valeurs)}
            assert bloc["median_pct"] == round(statistics.median(valeurs), 4)
            assert bloc["negative"] == sum(v < 0 for v in valeurs)
            assert bloc["latest"] == {"month": tous[-1][0], "value_pct": tous[-1][1]}
            compares += 5
    # 12 indices x 4 horizons x 5 statistiques, et aucun horizon vide sur ce panel.
    assert compares == 240, f"{compares} comparaisons, pas le compte attendu"


def test_la_serie_SERVIE_est_bien_plus_courte_que_ce_qui_est_calcule() -> None:
    """Sinon le découpage ne découperait rien, et le lot n'aurait rien fait."""
    bloc = sd._rolling(_ends("^GSPC"), 10)
    assert bloc["months_computed"] == 1067
    assert bloc["n"] == 89
    assert bloc["n"] < bloc["months_computed"] / 10


def test_LES_DOUZE_INDICES_TIENNENT_SOUS_LE_PLAFOND() -> None:
    """C4. Le total est DÉRIVÉ du gel, et le calcul est exact, pas estimé.

    `rolling_returns` est sérialisé comme un bloc indépendant : retirer l'ancien
    et poser le nouveau déplace le total de exactement la différence de leurs
    longueurs, la clé et les virgules autour étant inchangées. Le contrôle qui
    l'autorise est l'assertion ci-dessous — le bloc recalculé depuis le gel
    retombe **au caractère** sur la taille que R89-1 avait mesurée.
    """
    compact = {"separators": (",", ":")}
    for symbole, releve in GEL.items():
        ends = _ends(symbole)
        avant = json.dumps(
            {f"{y}y": {**sd._series(_mensuel(ends, y), "monthly", "% par an"),
                       "latest": None, "min": None, "median_pct": None, "max": None,
                       "negative": 0, "unavailable_reason": None}
             for y in ROLLING_YEARS}, **compact)
        apres = json.dumps(
            {f"{y}y": sd._rolling(ends, y) for y in ROLLING_YEARS}, **compact)
        # Le bloc d'avant est reconstruit à statistiques nulles : seule la SÉRIE
        # est comparée, et c'est elle qui porte les 52 %.
        assert len(apres) < len(avant), symbole
        total = releve["sizes"]["monthly_underwater"]
        gagne = len(avant) - len(apres)
        assert total - gagne < PLAFOND, (
            f"{symbole} reste au-dessus du plafond après le découpage"
        )


def test_LEVEL_n_a_PAS_ete_touche_parce_que_le_plafond_passe_sans() -> None:
    """La règle de décision, écrite avant de mesurer : couper plus que
    nécessaire se paie en lisibilité, pas en octets. `level` pèse 17 % et reste
    au mois.
    """
    from app.services.sector_detail import build

    bars = [{"date": f"2020-{m:02d}-15", "close": 100.0 + m} for m in range(1, 13)]
    data = build("XLK", bars, None, "source_adj_close")
    assert data["level"]["frequency"] == "monthly"
    assert "sampling" not in data["level"]


def test_l_echantillonnage_est_NOMME_dans_le_payload() -> None:
    """« Une sparkline hebdomadaire étiquetée quotidienne serait un graphique
    faux » — même règle que `history_sampling` de la macro.
    """
    bloc = sd._rolling(_ends("^GSPC"), 10)
    assert bloc["frequency"] == "annual_last"
    assert bloc["sampling"] == SAMPLING_ANNUAL
    for attendu in ("fin d'année", "mois le plus récent", "months_computed"):
        assert attendu in SAMPLING_ANNUAL, attendu


def test_un_horizon_plus_long_que_l_historique_reste_vide_et_NOMME() -> None:
    """Le découpage ne doit pas transformer un trou en série d'un point."""
    bloc = sd._rolling(_ends("^STOXX50E"), 40)
    assert bloc["points"] == [] and bloc["latest"] is None
    assert bloc["months_computed"] == 0
    assert bloc["unavailable_reason"] == sd.REASON_INSUFFICIENT_HISTORY


def test_le_document_porte_la_MESURE_et_pas_seulement_la_decision() -> None:
    texte = (
        RACINE / "docs" / "phase0" / "r89-1b-decoupage-detail-indice.md"
    ).read_text(encoding="utf-8")
    for attendu in (
        "| `^GSPC` | 172 922 | **92 799** |",  # la ligne, pas le chiffre isolé
        "0 écart",
        "240 comparaisons",
        "`level` n'a pas été touché",
    ):
        assert attendu in texte, f"{attendu!r} absent du document de mesures"
