"""Le moteur partagé des vues détaillées, et la garantie qui a autorisé son extraction.

R89-1c devait livrer la vue détaillée d'un indice. Le calcul de R79 étant
générique, il a été EXTRAIT dans `app/services/market_detail.py` au lieu d'être
recopié — deux copies du même calcul divergeraient un jour sur un cas limite
sans qu'aucun test ne casse, ce que le dépôt interdit déjà pour la
reconstruction du rendement total.

La condition posée d'avance : **le payload des secteurs ne bouge pas d'un bit,
ordre des clés compris.** Un refactor qui « améliore » au passage ce qu'il
déplace n'est pas un refactor, et c'est ce fichier qui le vérifie.
"""

from __future__ import annotations

import json
from typing import Any

from app.services import index_detail, market_detail, sector_detail
from scripts import measure_detail_indice as m

GEL = json.loads(m.FROZEN.read_text(encoding="utf-8"))["indices"]


def _bars() -> list[dict[str, Any]]:
    """Une série longue et RÉELLE : les 1 187 fins de mois de `^GSPC` depuis 1928."""
    return [{"Date": d, "Close": c} for d, c in GEL["^GSPC"]["month_ends"]]


def test_the_sector_payload_keeps_its_exact_key_order() -> None:
    """L'ordre des clés est servi tel quel dans le JSON : le changer change la réponse."""
    data = sector_detail.build("XLK", _bars(), None, "source_adj_close")
    assert list(data) == [
        "symbol", "gics_sector", "first_session", "as_of", "sessions",
        "excluded_partial", "dropped_rows", "basis", "basis_unavailable_reason",
        "month_definition", "level", "monthly_returns", "running_month",
        "rolling_returns", "drawdown", "seasonality", "distribution", "related",
    ]


def test_the_two_families_share_one_engine_and_differ_only_where_decided() -> None:
    """Les blocs CALCULÉS sont identiques ; seuls les champs décidés diffèrent.

    C'est la preuve que l'extraction n'a pas dupliqué le calcul : sur la MÊME
    série, un secteur et un indice rendent le même `level`, les mêmes
    `monthly_returns`, les mêmes `rolling_returns`, la même `distribution` et
    le même `drawdown`. Ce qui diffère est exactement ce que chaque module
    décide — la taxonomie, la base, la note de saisonnalité, les voisins.
    """
    bars = _bars()
    s = sector_detail.build("XLK", bars, None, "source_adj_close")
    i = index_detail.build("^GSPC", bars, None)
    for bloc in ("level", "monthly_returns", "running_month", "rolling_returns",
                 "drawdown", "distribution"):
        assert s[bloc] == i[bloc], bloc
    assert s["seasonality"]["months"] == i["seasonality"]["months"]
    assert s["seasonality"]["note"] != i["seasonality"]["note"]
    assert s["basis"] != i["basis"]
    assert "gics_sector" in s and "index_name" in i


def test_the_engine_carries_the_computation_and_the_modules_only_assemble() -> None:
    """Aucun des deux modules ne recalcule : ils appellent `compute` et assemblent.

    Vérifié par la source plutôt que par le résultat, parce que c'est la
    DUPLICATION qu'on interdit, pas une valeur : un jour où quelqu'un recopierait
    la boucle des mois dans l'un des deux, ce test doit tomber.
    """
    from pathlib import Path

    for module in ("sector_detail", "index_detail"):
        source = Path(f"app/services/{module}.py").read_text(encoding="utf-8")
        assert "compute(" in source, module
        for interdit in ("for day, close in rows", "statistics.median", "drawdown_block("):
            assert interdit not in source, f"{module} recopie le calcul : {interdit}"


def test_the_sampling_rule_lives_in_one_place_only() -> None:
    """`SAMPLING_ANNUAL` est réexporté par `sector_detail`, jamais réécrit."""
    assert sector_detail.SAMPLING_ANNUAL is market_detail.SAMPLING_ANNUAL
    assert sector_detail._annual_last is market_detail.annual_last


def test_the_private_names_of_R79_are_re_exported_not_rewritten() -> None:
    """Aucun test n'a été réécrit pour accommoder le déplacement : la condition tenait.

    `tests/test_r89_1b_decoupage_indice.py` lit encore `sd._month`, `sd._index`,
    `sd._rolling` et `sd._series`. Les casser aurait obligé à réécrire un test
    pour accommoder un refactor, ce que le critère C4 du dépôt interdit.
    """
    assert sector_detail._month is market_detail.month_label
    assert sector_detail._index is market_detail.month_index
    assert sector_detail._rolling is market_detail.rolling
    assert sector_detail._series is market_detail.series


def test_an_empty_series_gives_none_in_the_engine_itself() -> None:
    assert market_detail.compute("^GSPC", [], None, "note") is None


def test_the_engine_names_its_month_definition_once_for_both() -> None:
    bars = _bars()
    s = sector_detail.build("XLK", bars, None, "source_adj_close")
    i = index_detail.build("^GSPC", bars, None)
    assert s["month_definition"] == i["month_definition"] == market_detail.MONTH_DEFINITION
