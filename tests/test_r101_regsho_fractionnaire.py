"""R101 : la cause des volumes Reg SHO fractionnaires, et la frontière qu'elle crée.

Mesuré le 2026-12-27 par dichotomie sur les fichiers consolidés du CDN de FINRA :

| séance | lignes à `short_volume` fractionnaire |
|---|---:|
| 2019-12-16 | **0,0 %** |
| 2024-12-16 | **0,0 %** |
| 2026-02-20 (vendredi) | **0,0 %** |
| **2026-02-23 (lundi)** | **62,8 %** |
| 2026-12-09 | 61,9 % |

La bascule tient en **une séance**, et le guide utilisateur de FINRA confirme la
date, les trois champs et les six décimales. Ce n'est donc **pas** une dérive du
courtage fractionné — qui existait déjà en 2019 — **mais un changement de
déclaration**, dont la notice de FINRA impose de porter la quantité « exactly as
calculated up to six digits after the decimal, **without rounding up** ».

Sur les 19 524 valeurs fractionnaires de la séance du 2026-12-09 : **toujours
exactement six décimales**, partie décimale **uniforme** sur [0, 1) à 1,73 point
près entre dixièmes, et **0 incohérence** `short > total`. Ce sont donc des
quantités réelles au millionième d'action, pas un artefact de calcul.
"""

from __future__ import annotations

import inspect
from datetime import date
from pathlib import Path

from app.services import reg_sho_daily
from app.services.reg_sho_daily import (
    FRACTIONAL_FROM,
    MEASURED_API_WINDOW_DAYS,
    _traverse_la_frontiere,
    build_short_volume,
)

RACINE = Path(__file__).resolve().parent.parent


def test_la_date_de_bascule_est_celle_qui_a_ete_MESUREE() -> None:
    """Trouvée par dichotomie, puis confirmée par le guide de FINRA."""
    assert FRACTIONAL_FROM == date(2026, 2, 23)


def test_la_frontiere_est_detectee_SEULEMENT_quand_la_serie_l_ENJAMBE() -> None:
    avant = [{"date": "2025-12-10"}, {"date": "2026-02-20"}]
    apres = [{"date": "2026-03-02"}, {"date": "2026-12-09"}]
    cheval = [{"date": "2026-02-20"}, {"date": "2026-03-02"}]

    assert _traverse_la_frontiere(avant) is False
    assert _traverse_la_frontiere(apres) is False
    assert _traverse_la_frontiere(cheval) is True
    assert _traverse_la_frontiere([]) is False


def test_le_jour_de_bascule_LUI_MEME_est_du_cote_fractionnaire() -> None:
    """La frontière est INCLUSIVE : le 2026-02-23 est déjà fractionnaire.

    Mesuré : 62,8 % des lignes de cette séance-là le sont. Une borne exclusive
    classerait le jour de bascule avec les séances entières, c'est-à-dire du
    mauvais côté de ce qu'on a compté.
    """
    assert _traverse_la_frontiere(
        [{"date": "2026-02-20"}, {"date": "2026-02-23"}]
    ) is True
    assert _traverse_la_frontiere([{"date": "2026-02-23"}]) is False


def _payload(dates: list[str]) -> dict:
    lignes = [
        {
            "symbol": "AAPL",
            "tradeReportDate": d,
            "shortParQuantity": "10.5",
            "shortExemptParQuantity": "0",
            "totalParQuantity": "100.25",
            "reportingFacilityCode": "NCTRF",
        }
        for d in dates
    ]
    return build_short_volume(
        lignes,
        symbol="AAPL",
        finra_symbol="AAPL",
        sessions=400,
        window_start=date(2025, 12, 10),
        window_end=date(2026, 12, 9),
        today=date(2026, 12, 10),
    )


def test_le_payload_SERT_la_frontiere_et_le_compte_d_avant() -> None:
    """Le lecteur de l'API doit voir la discontinuité sans la deviner."""
    p = _payload(["2026-02-19", "2026-02-20", "2026-02-23", "2026-02-24"])
    c = p["coverage"]

    assert c["fractional_from"] == "2026-02-23"
    assert c["crosses_fractional_boundary"] is True
    assert c["sessions_before_fractional"] == 2, (
        "les 19 et 20 février sont avant la bascule, les 23 et 24 après"
    )


def test_une_serie_ENTIEREMENT_apres_ne_signale_RIEN() -> None:
    c = _payload(["2026-06-10", "2026-12-09"])["coverage"]
    assert c["crosses_fractional_boundary"] is False
    assert c["sessions_before_fractional"] == 0


def test_la_note_dit_la_CAUSE_et_l_interdiction_d_arrondir() -> None:
    notes = _payload(["2026-12-09"])["notes"]["fractional_volumes"]
    assert "2026-02-23" in notes
    assert "without" in notes and "rounding" in notes, (
        "la notice de FINRA interdit l'arrondi : c'est ce qui rend la décision "
        "non négociable, pas une préférence de ce dépôt"
    )
    assert "0,0 %" in notes, "l'avant doit être chiffré, sinon la bascule ne se voit pas"


def test_RIEN_n_arrondit_le_volume_servi() -> None:
    """La règle de décision du lot, posée avant la mesure, et tenue."""
    p = _payload(["2026-12-09"])
    point = p["series"][0]
    assert point["short_volume"] == 10.5
    assert point["total_volume"] == 100.25

    source = inspect.getsource(reg_sho_daily)
    corps = source[source.index("def sessions_from_rows") :]
    for interdit in ("round(short_", "round(total_", "int(short", "int(total"):
        assert interdit not in corps, (
            f"{interdit!r} arrondirait un volume : FINRA publie la quantité "
            "exacte et interdit de l'arrondir"
        )


def test_la_fenetre_d_un_an_PEUT_enjamber_la_frontiere() -> None:
    """C'est ce qui rend le signal nécessaire plutôt que décoratif.

    Tant que `FRACTIONAL_FROM + 365 j` est dans le futur, toute série longue
    servie aujourd'hui mêle les deux régimes. Le jour où ce test devient faux,
    le signal cesse d'être utile — et il devra alors être retiré par quelqu'un
    qui aura vérifié la date, pas supprimé par confort.
    """
    from datetime import timedelta

    fin_du_chevauchement = FRACTIONAL_FROM + timedelta(days=MEASURED_API_WINDOW_DAYS)
    assert fin_du_chevauchement == date(2027, 2, 23)


def test_le_document_porte_la_DICHOTOMIE_et_pas_seulement_la_conclusion() -> None:
    texte = (
        RACINE / "docs" / "phase0" / "r101-regsho-volumes-fractionnaires.md"
    ).read_text(encoding="utf-8")
    for attendu in (
        "2026-02-20",  # le dernier jour entier
        "2026-02-23",  # le premier jour fractionnaire
        "62,8",  # le saut
        "19 524",  # les valeurs analysées
        "1,73",  # l'uniformité
        "without rounding up",  # l'interdiction, citée
    ):
        assert attendu in texte, f"{attendu!r} absent du document de mesures"

    # **ON CHERCHE LA LIGNE, PAS LE MOT — et c'est la TROISIÈME fois de la
    # même journée.** Deux défis sont tombés à zéro sur la première version de
    # ce test : retirer « 62,8 % » de la LIGNE DU TABLEAU ne le faisait pas
    # échouer, parce que le même chiffre figure dans la prose juste après ; et
    # remplacer le titre « RÉFUTÉE » par « se confirme » passait aussi, parce
    # que le mot « réfutable » du protocole contient « réfut ». Même défaut que
    # les tests de document de D258, D289 et D290 : un test qui balaie toute la
    # page trouve le mot ailleurs et ne garde donc rien.
    assert "| **2026-02-23 (lundi)** | 11 346 | **62,8 %** |" in texte, (
        "la LIGNE du tableau qui porte le saut doit être là : c'est la série "
        "jour par jour qui prouve la bascule, pas le chiffre cité dans la prose"
    )
    assert "l'hypothèse est RÉFUTÉE" in texte, (
        "le document doit DIRE que l'hypothèse de départ est tombée ; "
        "« réfutable », écrit dans le protocole, ne compte pas"
    )
