"""D277 — le plan des divisions se charge SANS base de prix.

`relative_value._load_market` court-circuitait tout le bloc de marché pour un
déposant NON DOMESTIQUE : faute de ratio d'ADR, aucun multiple n'est possible.
Le court-circuit emportait le plan des divisions avec lui, et **la dilution
n'a besoin d'aucun prix** — elle rapporte deux nombres d'actions datés de leurs
dépôts, le plan servant seulement à les remettre dans la même base.

Coût mesuré en production le 2026-12-25 sur RIO (20-F) : `shares.change_pct` à
`null` avec `split_plan_unavailable` sur les TROIS exercices servis, alors que
les deux nombres d'actions étaient dans le même payload. Après correctif,
3 sur 3, et les trois rendements restent refusés sous la MÊME raison.

Mesures : `docs/phase0/d277-plan-divisions-sans-prix.md`.
"""

from __future__ import annotations

import asyncio
from datetime import date
from decimal import Decimal
from typing import Any

import pytest

from app.services import (
    quality,
    quality_scores,
    relative_valuation,
    relative_value,
)
from app.services.relative_valuation import _Series
from app.exceptions import HistoryTruncatedError

# Le plan réel de RIO, lu chez Yahoo le 2026-12-25 : une seule division.
SPLIT_RIO = ("2010-04-30", 4.0)


def _history(splits: list[tuple[str, float]] | None = None) -> list[dict[str, Any]]:
    plan = dict(splits if splits is not None else [SPLIT_RIO])
    return [
        {"Date": j, "Close": 100.0, "Stock Splits": plan.get(j, 0.0)}
        for j in ("2010-04-29", "2010-04-30", "2024-03-01", "2026-12-24")
    ]


class _Yf:
    """Le minimum que `load_splits_only` touche, et RIEN de plus.

    Pas de `get_info`, pas de `get_quote_snapshot`, pas de `get_split_events` :
    si le correctif se mettait à les appeler, ce double lèverait
    `AttributeError` et le test tomberait. C'est la garde qui dit que le
    chemin ne coûte QU'UN appel sortant.
    """

    def __init__(self, splits: list[tuple[str, float]] | None = None,
                 erreur: Exception | None = None) -> None:
        self.splits = splits
        self.erreur = erreur
        self.appels: list[tuple[str, Any]] = []

    async def get_history(self, symbol: str, period: str = "max", *,
                          auto_adjust: bool = True) -> Any:
        self.appels.append((symbol, auto_adjust))
        if self.erreur is not None:
            raise self.erreur
        return _history(self.splits)


def run(coro: Any) -> Any:
    return asyncio.run(coro)


def _fond(form: str) -> dict[str, Any]:
    """Un payload de fondamentaux réduit à ce que `filer_form` lit VRAIMENT.

    Deux pièges se sont présentés ici, et les deux rendaient un test vert
    pour la MAUVAISE raison :

    1. `filer_form` ne lit AUCUNE clé `annual_report_form`. Elle prend la
       forme la plus fréquente sur l'exercice le plus récent, tous concepts
       confondus, dans `concepts[*].series[*].form`. Un payload qui pose la
       forme à plat la laisse à `None` — et `None` non plus n'est pas dans
       `DOMESTIC_ANNUAL_FORMS`, donc un faux 20-F passait pour un 20-F.
    2. `currency` est la devise de PRÉSENTATION, comparée à celle de la
       cotation. Sans elle, la garde de la FORME serait masquée par une
       garde de devise.
    """
    return {
        "currency": "USD",
        "concepts": {
            "shares_outstanding_diluted": {
                "series": [
                    {"year": 2024, "form": form, "filed": "2025-02-20",
                     "value": 1633400000},
                    {"year": 2025, "form": form, "filed": "2026-02-20",
                     "value": 1638000000},
                ]
            }
        },
    }


# ---------------------------------------------------------------------------
# Le chargeur
# ---------------------------------------------------------------------------


def test_le_double_de_fondamentaux_porte_VRAIMENT_la_forme() -> None:
    """Sans ce contrôle, trois tests de ce fichier étaient verts à tort.

    Un payload dont la forme ne se lit pas rend `filer_form() is None`, et
    `None` n'appartient pas à `DOMESTIC_ANNUAL_FORMS` : le double passait
    pour un déposant étranger quelle que soit la forme écrite dedans. Le
    CONTRE-contrôle est la ligne qui compte — un 10-K doit sortir DOMESTIQUE,
    faute de quoi le double ne distingue rien.
    """
    assert relative_valuation.filer_form(_fond("20-F")) == "20-F"
    assert relative_valuation.filer_form(_fond("40-F")) == "40-F"
    assert relative_valuation.filer_form(_fond("10-K")) == "10-K"
    assert relative_valuation.is_domestic_filer(_fond("20-F")) is False
    assert relative_valuation.is_domestic_filer(_fond("10-K")) is True


def test_le_plan_se_lit_sans_aucune_cloture() -> None:
    yf = _Yf()
    out = run(quality.load_splits_only("RIO", yf))
    assert out["status"] == quality.SPLITS_ONLY_STATUS == "splits_only"
    assert out["splits"] == [SPLIT_RIO]
    # Le bloc ne porte RIEN de ce qui est un prix.
    for interdit in ("closes", "quote", "quote_currency", "price_series",
                     "history_start", "history_end"):
        assert interdit not in out, interdit


def test_le_chemin_ne_coute_QU_UN_appel_sortant() -> None:
    """Le plan vient de la MÊME lecture que les clôtures, pas d'une seconde.

    `load_prices` en fait trois (historique, cotation, plan des divisions) ;
    celui-ci n'en fait qu'un, et c'est ce qui rend le correctif payable sur
    les 20 déposants étrangers du panel.
    """
    yf = _Yf()
    run(quality.load_splits_only("RIO", yf))
    assert yf.appels == [("RIO", False)], "un seul appel, et NON ajusté"


def test_le_statut_n_est_JAMAIS_loaded() -> None:
    """Tout ce qui lit un prix teste `status == "loaded"`.

    C'est la propriété qu'on cherche : un statut neuf ne peut pas être pris
    pour une base de prix, donc aucun des sites qui refusent aujourd'hui n'a
    eu à changer.
    """
    assert quality.SPLITS_ONLY_STATUS != "loaded"
    assert relative_valuation.SPLITS_ONLY == quality.SPLITS_ONLY_STATUS


def test_un_historique_TRONQUE_refuse_le_plan() -> None:
    """Un plan amputé est faux sur des ANNÉES PASSÉES, pas seulement aujourd'hui."""
    out = run(quality.load_splits_only(
        "RIO", _Yf(erreur=HistoryTruncatedError("RIO", 1, date(2016, 12, 27)))))
    assert out["status"] == "unavailable"
    assert out["reason"] == "split_plan_truncated"
    assert "splits" not in out


def test_une_panne_de_source_refuse_aussi() -> None:
    out = run(quality.load_splits_only("RIO", _Yf(erreur=RuntimeError("502"))))
    assert out["status"] == "unavailable"
    assert out["reason"] == "price_source_unavailable"
    assert run(quality.load_splits_only("RIO", None))["reason"] == \
        "price_source_not_configured"


# ---------------------------------------------------------------------------
# Le câblage
# ---------------------------------------------------------------------------


def test_un_deposant_20F_charge_son_plan_et_GARDE_sa_raison() -> None:
    """Le refus des multiples ne doit pas changer de nom au passage."""
    yf = _Yf()
    out = run(relative_value._load_market("RIO", _fond("20-F"), yf))
    assert out["status"] == "splits_only"
    assert out["reason"] == relative_valuation.ADR_BASIS_UNKNOWN
    assert out["splits"] == [SPLIT_RIO]


def test_un_deposant_40F_aussi() -> None:
    out = run(relative_value._load_market("CNQ", _fond("40-F"), _Yf()))
    assert out["status"] == "splits_only"
    assert out["splits"] == [SPLIT_RIO]


def test_normalise_market_PARSE_le_plan_sans_inventer_de_clotures() -> None:
    """Le même `_parse_splits`, pas une seconde écriture de la conversion."""
    out = relative_valuation.normalise_market(
        {"status": "splits_only", "reason": relative_valuation.ADR_BASIS_UNKNOWN,
         "splits": [SPLIT_RIO]})
    assert out["splits"] == [(date(2010, 4, 30), Decimal("4.0"))]
    assert "closes" not in out, "aucune clôture ne doit apparaître"
    assert out["reason"] == relative_valuation.ADR_BASIS_UNKNOWN


def test_un_bloc_refuse_ne_gagne_PAS_de_plan() -> None:
    for statut in ("not_requested", "unavailable"):
        out = relative_valuation.normalise_market({"status": statut, "reason": "x"})
        assert "splits" not in out or out["splits"] is None, statut


# ---------------------------------------------------------------------------
# Ce que le correctif ne doit PAS ouvrir
# ---------------------------------------------------------------------------


def test_les_multiples_restent_REFUSES_sur_un_bloc_sans_prix() -> None:
    """Un plan chargé ne rend aucun multiple calculable.

    Et le refus tenait DÉJÀ à deux gardes, pas une : `market_value_for_year`
    refuse sur le statut ET, une seconde fois, sur la FORME du dépôt. C'est
    pour cela que le court-circuit pouvait partir sans rien ouvrir.
    """
    marche = relative_valuation.normalise_market(
        {"status": "splits_only", "reason": relative_valuation.ADR_BASIS_UNKNOWN,
         "splits": [SPLIT_RIO]})
    base = relative_valuation.price_basis(_fond("20-F"), marche)
    assert base["usable"] is False
    assert base["reason"] == relative_valuation.ADR_BASIS_UNKNOWN
    valeur, raison = relative_valuation.capitalisation(
        _Series({}), 2025, "shares_outstanding_diluted", marche, "USD")
    assert valeur is None
    assert raison == relative_valuation.ADR_BASIS_UNKNOWN


def test_la_FORME_refuse_meme_si_le_statut_passait() -> None:
    """La seconde garde, prise seule : un bloc `loaded` sur un 20-F refuse."""
    marche = {"status": "loaded", "reason": None, "quote_currency": "USD",
              "closes": [(date(2026, 12, 24), Decimal("60"))], "splits": []}
    base = relative_valuation.price_basis(_fond("20-F"), marche)
    assert base["usable"] is False
    assert base["reason"] == relative_valuation.ADR_BASIS_UNKNOWN
    # Et le contrôle qui prouve que la garde est bien la FORME : le même
    # bloc avec un 10-K, lui, passe.
    assert relative_valuation.price_basis(_fond("10-K"), marche)["usable"] is True


# ---------------------------------------------------------------------------
# La règle D144, et pourquoi elle ne s'applique pas ici
# ---------------------------------------------------------------------------


def test_une_division_du_JOUR_ne_peut_pas_tomber_entre_DEUX_DEPOTS() -> None:
    """Pourquoi le refus D144 n'est pas appliqué au plan, et c'est MESURABLE.

    Les deux règles de `split_series.refusal` ne mordent que sur une division
    POSTÉRIEURE à la dernière clôture de la série ou au dernier jour échangé.
    Le facteur de dilution, lui, se calcule entre deux dates de DÉPÔT, toutes
    deux passées. Une division que la série ne porte pas encore est donc hors
    de l'intervalle par construction — ici, un split daté d'après la dernière
    clôture laisse le facteur à 1 exactement.
    """
    plan = [(date(2026, 12, 26), Decimal("2"))]  # demain
    facteur = quality_scores._split_factor(plan, "2025-02-20", "2026-02-20")
    assert facteur == Decimal(1)
    # Et une division qui tombe VRAIMENT entre les deux dépôts, elle, compte.
    dedans = quality_scores._split_factor(
        [(date(2025, 6, 1), Decimal("2"))], "2025-02-20", "2026-02-20")
    assert dedans == Decimal(2)


# ---------------------------------------------------------------------------
# Le cache
# ---------------------------------------------------------------------------


def test_la_version_de_cache_a_BOUGE() -> None:
    """Sans le bump, un 20-F déjà en cache servirait `null` tout le TTL.

    **Épinglé par une INÉGALITÉ, pas par une valeur.** D277 a posé `v18` ;
    D278, empilée dessus, a posé `v19` pour sa propre forme — et le test
    épinglé à `== "v18"` est tombé alors que rien n'était cassé. Ce qu'il
    doit garantir, c'est que la version a bougé DEPUIS `v17`, pas qu'elle
    vaut un nombre précis que le lot suivant invalidera. Même forme que
    `test_benefice_hors_exploitation`.
    """
    version = relative_value.RELATIVE_VALUATION_CACHE_VERSION
    assert version.startswith("v")
    assert int(version[1:]) > 17, "la forme du payload a changé en D277"


# ---------------------------------------------------------------------------
# Les chiffres servis, relevés en production puis recalculés ici
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "annee, actions, precedent, attendu",
    [(2025, 1638000000, 1633400000, 0.2816),
     (2024, 1633400000, 1631500000, 0.1165),
     (2023, 1631500000, 1629600000, 0.1166)],
)
def test_la_dilution_de_RIO_etait_lisible_depuis_le_debut(
    annee: int, actions: int, precedent: int, attendu: float
) -> None:
    """Les deux nombres étaient dans le MÊME payload que le `null` servi.

    Relevé en production le 2026-12-25 : `shares.value` et `shares.previous`
    renseignés, `change_pct` à `null` sous `split_plan_unavailable`. Aucune
    donnée ne manquait — seul un bloc de marché volontairement non chargé.
    """
    assert (actions / precedent - 1) * 100 == pytest.approx(attendu, abs=5e-5)
    assert annee in (2023, 2024, 2025)
