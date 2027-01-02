"""Discipline DCA — cible, versé par mois, écart.

Les fixtures sont les CINQ VERSEMENTS RÉELS de la base au 2026-09-07, relevés
tels quels (montants, devises, taux du jour). Le test ne vérifie donc pas qu'un
calcul est cohérent avec lui-même : il vérifie qu'il tombe sur les chiffres que
la base porte vraiment.

Les valeurs de cible, elles, sont des valeurs de FIXTURE et rien d'autre. La
cible de Daoudi se saisit par le PUT après déploiement ; l'écrire ici en dur
ferait de ce fichier une seconde source de vérité pour une donnée qui n'a qu'un
seul endroit légitime, la table `portfolio_settings`.
"""

from __future__ import annotations

from datetime import date

import pytest
from fastapi import FastAPI
from pydantic import ValidationError
from starlette.testclient import TestClient

from app.routes.portfolio import DcaTargetIn
from app.services.portfolio_dca import (
    COMPLETENESS_COMPLETE,
    COMPLETENESS_INCOMPLETE,
    DEGRADED_FX_UNKNOWN,
    REASON_NO_DEPOSIT_RECORDED,
    REASON_NO_TARGET,
    STATUS_ABOVE,
    STATUS_BELOW,
    STATUS_IN_PROGRESS,
    STATUS_NO_DEPOSIT,
    STATUS_WITHIN,
    compute_dca,
    gap_to_target,
    month_status,
)

# --- Les cinq versements RÉELS, relevés en base le 2026-09-07 ----------------
# Deux devises, quatre taux distincts, et un mois (août) qui en agrège trois.
DEPOSITS = [
    {
        "id": 23, "date": "2026-05-07", "transaction_type": "DEPOSIT",
        "ticker": "CASH", "currency": "USD", "net_cash_flow": 39.72,
        "fx_rate_to_eur": 0.8512499772945425,
    },
    {
        "id": 24, "date": "2026-07-16", "transaction_type": "DEPOSIT",
        "ticker": "CASH", "currency": "EUR", "net_cash_flow": 18.72,
        "fx_rate_to_eur": 1.0,
    },
    {
        "id": 25, "date": "2026-08-03", "transaction_type": "DEPOSIT",
        "ticker": "CASH", "currency": "USD", "net_cash_flow": 38.78,
        "fx_rate_to_eur": 0.866249978443422,
    },
    {
        "id": 26, "date": "2026-08-03", "transaction_type": "DEPOSIT",
        "ticker": "CASH", "currency": "EUR", "net_cash_flow": 59.51,
        "fx_rate_to_eur": 1.0,
    },
    {
        "id": 27, "date": "2026-08-05", "transaction_type": "DEPOSIT",
        "ticker": "CASH", "currency": "USD", "net_cash_flow": 40.0,
        "fx_rate_to_eur": 0.8671200696457407,
    },
]

# Deux achats RÉELS antérieurs au premier versement — l'échantillon qui prouve
# que le registre des versements ne couvre pas le début du portefeuille.
PURCHASES_BEFORE = [
    {
        "id": 1, "date": "2026-03-03", "transaction_type": "BUY",
        "ticker": "CRWD", "currency": "USD", "quantity": 0.06466465,
        "unit_price": 386.61, "fees": 0.0, "fx_rate_to_eur": 0.8549,
    },
    {
        "id": 7, "date": "2026-03-10", "transaction_type": "BUY",
        "ticker": "AIXA", "currency": "EUR", "quantity": 0.52875082,
        "unit_price": 30.26, "fees": 1.0, "fx_rate_to_eur": None,
    },
]

TODAY = date(2026, 9, 7)
TARGET = {"min_eur": 150.0, "max_eur": None, "currency": "EUR", "set_at": None}


def _months(payload):
    return {m["month"]: m for m in payload["months"]}


# --- 1. Les cinq mois réels --------------------------------------------------


def test_the_five_real_months_land_on_the_measured_amounts():
    """33,81 / 0 / 18,72 / 127,79 / 0 — les chiffres de la base, au centime."""
    months = _months(compute_dca(DEPOSITS, TARGET, TODAY))

    assert [m["month"] for m in compute_dca(DEPOSITS, TARGET, TODAY)["months"]] == [
        "2026-05", "2026-06", "2026-07", "2026-08", "2026-09",
    ]
    assert months["2026-05"]["deposited_eur"] == 33.81
    assert months["2026-06"]["deposited_eur"] == 0.0
    assert months["2026-07"]["deposited_eur"] == 18.72
    assert months["2026-08"]["deposited_eur"] == 127.79
    assert months["2026-09"]["deposited_eur"] == 0.0


def test_a_month_without_a_deposit_is_a_measured_zero_not_a_hole():
    """Juin n'est pas absent de la série : il y est, à zéro.

    Un mois absent se lirait comme un mois non observé. Il l'a été.
    """
    months = _months(compute_dca(DEPOSITS, TARGET, TODAY))
    assert months["2026-06"]["deposited_eur"] == 0.0
    assert months["2026-06"]["deposits_count"] == 0
    assert months["2026-06"]["deposits"] == []


# --- 2. Le mois d'août et ses trois taux -------------------------------------


def test_august_aggregates_three_distinct_rates():
    """127,79 € vient de trois versements à trois taux, et le détail le prouve."""
    august = _months(compute_dca(DEPOSITS, TARGET, TODAY))["2026-08"]

    assert august["deposits_count"] == 3
    assert [d["fx_rate_to_eur"] for d in august["deposits"]] == [
        0.866249978443422, 1.0, 0.8671200696457407,
    ]
    assert [d["amount_eur"] for d in august["deposits"]] == [33.59, 59.51, 34.68]
    assert [d["currency"] for d in august["deposits"]] == ["USD", "EUR", "USD"]


def test_the_month_total_is_not_the_sum_of_rounded_lines():
    """Le piège d'arrondi, verrouillé : 127,79 et non 127,78.

    Les trois lignes affichées valent 33,59 + 59,51 + 34,68 = 127,78. Le vrai
    total est 33,5932 + 59,51 + 34,6848 = 127,788, soit 127,79. Sommer des
    valeurs déjà arrondies décale le total d'un centime dès trois lignes — c'est
    exactement ce que la première version faisait.
    """
    august = _months(compute_dca(DEPOSITS, TARGET, TODAY))["2026-08"]

    assert round(sum(d["amount_eur"] for d in august["deposits"]), 2) == 127.78
    assert august["deposited_eur"] == 127.79


def test_the_working_key_never_reaches_the_payload():
    """`_amount_eur_exact` sert au total et sort du payload : servi, il se lirait."""
    payload = compute_dca(DEPOSITS, TARGET, TODAY)
    for month in payload["months"]:
        for deposit in month["deposits"]:
            assert "_amount_eur_exact" not in deposit


# --- 3. Les cinq statuts, chacun son cas -------------------------------------


def test_status_below_target():
    """Versé, mais sous la borne basse. Mai, août et juillet le sont."""
    months = _months(compute_dca(DEPOSITS, TARGET, TODAY))
    assert months["2026-05"]["status"] == STATUS_BELOW
    assert months["2026-07"]["status"] == STATUS_BELOW
    assert months["2026-08"]["status"] == STATUS_BELOW


def test_status_no_deposit_is_distinct_from_below_target():
    """Juin : rien versé, mois révolu. « Rien » n'est pas « pas assez »."""
    months = _months(compute_dca(DEPOSITS, TARGET, TODAY))
    assert months["2026-06"]["status"] == STATUS_NO_DEPOSIT
    assert months["2026-06"]["status"] != STATUS_BELOW


def test_status_month_in_progress_never_accuses_an_unfinished_month():
    """Septembre au 7 du mois : 0 € versé, et pourtant PAS `no_deposit`.

    Le `gap_eur` est servi — il est mesurable — mais le statut interdit de le
    lire comme un manquement. C'est le cinquième statut, celui que le calendrier
    impose et que les quatre premiers ne couvraient pas.
    """
    months = _months(compute_dca(DEPOSITS, TARGET, TODAY))
    september = months["2026-09"]

    assert september["status"] == STATUS_IN_PROGRESS
    assert september["status"] != STATUS_NO_DEPOSIT
    assert september["deposited_eur"] == 0.0
    assert september["gap_eur"] == -150.0


def test_status_within_target_when_the_month_reaches_the_floor():
    """Un versement au moins égal à la borne basse : dans la cible, écart 0."""
    generous = [dict(DEPOSITS[1], net_cash_flow=180.0)]
    months = _months(compute_dca(generous, TARGET, date(2026, 8, 15)))

    assert months["2026-07"]["deposited_eur"] == 180.0
    assert months["2026-07"]["status"] == STATUS_WITHIN
    assert months["2026-07"]["gap_eur"] == 0.0


def test_status_above_target_needs_an_upper_bound():
    """`above_target` n'existe QUE si un plafond a été saisi.

    Avec `max_eur` à `None` — la forme de la cible réelle — 400 € reste
    `within_target` : une cible à une seule borne ne peut pas être dépassée par
    le haut. Le même versement contre une fourchette bornée sort `above_target`.
    """
    huge = [dict(DEPOSITS[1], net_cash_flow=400.0)]
    when = date(2026, 8, 15)

    open_ended = _months(compute_dca(huge, TARGET, when))["2026-07"]
    assert open_ended["status"] == STATUS_WITHIN
    assert open_ended["gap_eur"] == 0.0

    bounded_target = dict(TARGET, max_eur=250.0)
    bounded = _months(compute_dca(huge, bounded_target, when))["2026-07"]
    assert bounded["status"] == STATUS_ABOVE
    assert bounded["gap_eur"] == 150.0


# --- 4. L'écart, distance signée à l'intervalle ------------------------------


@pytest.mark.parametrize(
    "deposited, min_eur, max_eur, expected",
    [
        (33.81, 150.0, None, -116.19),   # sous la borne basse
        (150.0, 150.0, None, 0.0),       # exactement dessus
        (400.0, 150.0, None, 0.0),       # au-dessus, sans plafond : dans la cible
        (200.0, 150.0, 250.0, 0.0),      # à l'intérieur de la fourchette
        (300.0, 150.0, 250.0, 50.0),     # au-dessus du plafond
        (0.0, 150.0, None, -150.0),      # rien versé
    ],
)
def test_gap_is_the_signed_distance_to_the_interval(
    deposited, min_eur, max_eur, expected
):
    assert round(gap_to_target(deposited, min_eur, max_eur), 2) == expected


def test_no_target_means_null_gap_and_null_status_everywhere():
    """Sans cible : les montants restent servis, les écarts et statuts sont nuls.

    Un écart de 0 prétendrait que la cible est atteinte. Et le statut est `null`
    sur TOUS les mois, y compris ceux qui ne dépendraient pas de la cible :
    statuer sur certains ferait passer une absence de cible pour une absence de
    donnée.
    """
    payload = compute_dca(DEPOSITS, None, TODAY)

    assert payload["target"] is None
    assert payload["unavailable_reason"] == REASON_NO_TARGET
    assert all(m["gap_eur"] is None for m in payload["months"])
    assert all(m["status"] is None for m in payload["months"])
    # Les montants, eux, sont des faits indépendants de la cible.
    assert _months(payload)["2026-08"]["deposited_eur"] == 127.79


def test_status_is_null_for_every_month_including_the_current_one():
    """Le corollaire du test précédent, sur le mois courant précisément."""
    payload = compute_dca(DEPOSITS, None, TODAY)
    assert _months(payload)["2026-09"]["status"] is None


# --- 5. La série démarre au premier dépôt ------------------------------------


def test_the_series_starts_at_the_first_deposit_and_never_before():
    """Mars et avril portent des ACHATS mais aucun versement : ils sortent.

    Servir « 0 € versé » pour ces mois serait faux, pas neutre — le registre est
    muet, il n'affirme pas une absence de versement.
    """
    payload = compute_dca(PURCHASES_BEFORE + DEPOSITS, TARGET, TODAY)
    served = [m["month"] for m in payload["months"]]

    assert served[0] == "2026-05"
    assert "2026-03" not in served
    assert "2026-04" not in served
    assert payload["coverage"]["first_deposit_date"] == "2026-05-07"
    assert payload["coverage"]["months_served"] == 5


def test_the_completeness_flag_carries_its_numeric_proof():
    """Une affirmation porte sa preuve : le compte ET le montant.

    Le montant sort à `null` — pas à un total partiel — quand un achat antérieur
    n'a pas de taux : une preuve amputée n'est plus une preuve, alors que le
    compte, lui, reste exact.
    """
    payload = compute_dca(PURCHASES_BEFORE + DEPOSITS, TARGET, TODAY)
    coverage = payload["coverage"]

    assert coverage["record_completeness"] == COMPLETENESS_INCOMPLETE
    assert coverage["purchases_before_first_deposit"] == 2
    # 21,37 € (CRWD, converti) + 17,00 € (AIXA, déjà en euros) = 38,37 €.
    assert coverage["purchases_before_first_deposit_eur"] == 38.37


def test_the_completeness_amount_is_null_when_a_rate_is_missing():
    """Preuve amputée = pas de preuve. Le COMPTE, lui, reste exact.

    Une ligne en euros se convertit toujours — `_fx_for` rend 1,0 sans regarder
    `fx_rate_to_eur`. Seule une devise étrangère sans taux ouvre ce chemin.
    """
    unconvertible = dict(PURCHASES_BEFORE[0], id=92, fx_rate_to_eur=None)
    coverage = compute_dca(
        [unconvertible] + PURCHASES_BEFORE + DEPOSITS, TARGET, TODAY
    )["coverage"]

    assert coverage["purchases_before_first_deposit"] == 3
    assert coverage["purchases_before_first_deposit_eur"] is None


def test_the_completeness_amount_is_served_when_every_rate_is_known():
    convertible = [PURCHASES_BEFORE[0]]
    payload = compute_dca(convertible + DEPOSITS, TARGET, TODAY)
    coverage = payload["coverage"]

    assert coverage["purchases_before_first_deposit"] == 1
    # 0,06466465 x 386,61 x 0,8549 = 21,37 €
    assert coverage["purchases_before_first_deposit_eur"] == 21.37


def test_a_record_with_no_earlier_purchase_is_declared_complete():
    payload = compute_dca(DEPOSITS, TARGET, TODAY)
    assert payload["coverage"]["record_completeness"] == COMPLETENESS_COMPLETE
    assert payload["coverage"]["purchases_before_first_deposit"] == 0


def test_no_deposit_at_all_serves_an_empty_series_with_its_reason():
    """Aucun versement : 200 avec une raison, jamais une série inventée."""
    payload = compute_dca(PURCHASES_BEFORE, TARGET, TODAY)

    assert payload["months"] == []
    assert payload["unavailable_reason"] == REASON_NO_DEPOSIT_RECORDED
    assert payload["coverage"]["first_deposit_date"] is None


# --- 6. Le change ------------------------------------------------------------


def test_only_deposits_enter_the_series():
    """Les achats, ventes et dividendes ne sont PAS des versements.

    Le plan annonçait « mars 185,37 / avril 42,57 / mai 25,61 » : vérifié, ce
    sont les ACHATS par mois. La métrique de cette PR est autre.
    """
    noise = [
        dict(PURCHASES_BEFORE[0], date="2026-06-10", id=90),
        {
            "id": 91, "date": "2026-06-11", "transaction_type": "DIVIDEND",
            "ticker": "EOG", "currency": "USD", "net_cash_flow": 0.32,
            "dividend_amount": 0.32, "fx_rate_to_eur": 0.8669,
        },
    ]
    months = _months(compute_dca(DEPOSITS + noise, TARGET, TODAY))
    assert months["2026-06"]["deposited_eur"] == 0.0
    assert months["2026-06"]["deposits_count"] == 0


def test_an_unknown_rate_degrades_its_month_and_says_so():
    """Un versement non convertible ne se compte pas comme zéro.

    Le mois sort `null`, avec sa raison — jamais un total amputé qui aurait
    l'air d'un montant.
    """
    broken = [dict(DEPOSITS[0], fx_rate_to_eur=None)]
    month = _months(compute_dca(broken, TARGET, date(2026, 6, 15)))["2026-05"]

    assert month["deposited_eur"] is None
    assert month["gap_eur"] is None
    assert month["status"] is None
    assert month["degraded_reason"] == DEGRADED_FX_UNKNOWN


def test_the_payload_names_its_conversion_rule():
    """Le lecteur n'a pas à deviner quel taux a servi."""
    payload = compute_dca(DEPOSITS, TARGET, TODAY)
    assert payload["fx"]["rule"] == "transaction_date_rate"
    assert payload["fx"]["source_field"] == "fx_rate_to_eur"


def test_an_eur_deposit_is_converted_at_one():
    """`_fx_for` du moteur est réutilisé : EUR vaut 1,0, sans exception écrite ici."""
    july = _months(compute_dca(DEPOSITS, TARGET, TODAY))["2026-07"]
    assert july["deposits"][0]["fx_rate_to_eur"] == 1.0
    assert july["deposits"][0]["amount_eur"] == 18.72


# --- 7. Le statut mensuel pris isolément -------------------------------------


def test_month_in_progress_wins_over_every_other_status():
    """L'ordre des branches est le fond de `month_status`.

    Un mois courant déjà sous la cible reste `month_in_progress` : il lui reste
    des jours.
    """
    assert (
        month_status(10.0, 150.0, None, is_current_month=True) == STATUS_IN_PROGRESS
    )
    assert (
        month_status(0.0, 150.0, None, is_current_month=True) == STATUS_IN_PROGRESS
    )


def test_no_deposit_wins_over_below_target_on_a_closed_month():
    assert month_status(0.0, 150.0, None, is_current_month=False) == STATUS_NO_DEPOSIT
    assert month_status(0.01, 150.0, None, is_current_month=False) == STATUS_BELOW


# --- 8. Le PUT : validation, et 422 en français ------------------------------


def _put_app() -> TestClient:
    """Une app minimale qui n'expose que le corps du PUT.

    Le contrat testé ici est « corps invalide -> 422 avec un message français »,
    et il se joue ENTIÈREMENT dans le modèle pydantic. Monter la vraie route
    demanderait une base ; elle n'apprendrait rien de plus sur ce contrat-là.

    `DcaTargetIn` est importé au NIVEAU DU MODULE et pas ici : le dépôt met
    `from __future__ import annotations` partout, donc FastAPI résout
    l'annotation `payload: DcaTargetIn` contre les globals de la fonction. Un
    import local la laisse introuvable et fait tomber la construction de la
    route, pas la requête.
    """
    app = FastAPI()

    @app.put("/dca/target")
    async def _put(payload: DcaTargetIn) -> dict:
        return payload.model_dump()

    return TestClient(app)


def test_a_valid_single_bound_target_is_accepted():
    response = _put_app().put("/dca/target", json={"min_eur": 150})
    assert response.status_code == 200
    assert response.json() == {"min_eur": 150.0, "max_eur": None}


def test_a_valid_range_is_accepted():
    response = _put_app().put("/dca/target", json={"min_eur": 150, "max_eur": 250})
    assert response.status_code == 200
    assert response.json() == {"min_eur": 150.0, "max_eur": 250.0}


def test_equal_bounds_are_accepted():
    """`max >= min` : une fourchette dégénérée reste une fourchette valide."""
    response = _put_app().put("/dca/target", json={"min_eur": 150, "max_eur": 150})
    assert response.status_code == 200


@pytest.mark.parametrize(
    "body, fragment",
    [
        ({"min_eur": 0}, "strictement positif"),
        ({"min_eur": -1}, "strictement positif"),
        ({"min_eur": 150, "max_eur": 100}, "supérieur ou égal"),
        ({"min_eur": 150, "max_eur": 0}, "strictement positif"),
        ({}, "min_eur"),
    ],
)
def test_an_invalid_target_is_refused_in_422_and_in_french(body, fragment):
    response = _put_app().put("/dca/target", json=body)

    assert response.status_code == 422
    assert fragment in str(response.json()["detail"])


def test_a_zero_target_is_refused_because_nothing_could_miss_it():
    """0 € n'est pas une cible basse, c'est une absence de cible.

    Acceptée, elle rendrait TOUS les mois `within_target`, y compris ceux sans
    le moindre versement.
    """
    with pytest.raises(ValidationError):
        DcaTargetIn(min_eur=0)


# --- 9. Contrôle négatif : rien d'existant n'a bougé -------------------------


def test_the_dca_version_is_INDEPENDENT_of_the_summary_one():
    """La PR DCA n'entre pas dans `/summary` : deux versions, jamais liées.

    Ce test épinglait `SUMMARY_SHAPE_VERSION == "v9"`, et l'épingle a fait
    exactement ce qu'une épingle littérale finit toujours par faire : elle est
    tombée sur un bump de `/summary` qui n'avait rien à voir avec le DCA
    (`cash_eur` servi, v10). Elle mesurait le NUMÉRO au lieu de l'intention.

    L'intention est que les deux payloads portent des constantes distinctes :
    `/dca` peut bouger sans relire `/summary`, et l'inverse. C'est ça qui est
    vérifié ici, et c'est vrai à tous les numéros.
    """
    from app.services.portfolio_dca import SHAPE_VERSION
    from app.services.portfolio_service import SUMMARY_SHAPE_VERSION

    assert SHAPE_VERSION is not SUMMARY_SHAPE_VERSION
    assert compute_dca(DEPOSITS, TARGET, TODAY)["shape_version"] == SHAPE_VERSION
    # Et le payload DCA ne sert PAS la version de l'autre endpoint.
    assert compute_dca(DEPOSITS, TARGET, TODAY)["shape_version"] != (
        SUMMARY_SHAPE_VERSION
    )


def test_the_dca_payload_carries_its_own_shape_version():
    """Deux payloads de formes différentes ne partagent pas une constante."""
    from app.services.portfolio_dca import SHAPE_VERSION

    assert compute_dca(DEPOSITS, TARGET, TODAY)["shape_version"] == SHAPE_VERSION
    assert SHAPE_VERSION == "v2"  # D65-1 : retraits et apport net


def test_the_two_routes_are_mounted_and_the_put_is_not_a_get():
    from app.main import app

    routes = {
        r.path: sorted(r.methods)
        for r in app.routes
        if getattr(r, "path", "").startswith("/api/v1/portfolio/dca")
    }

    assert routes["/api/v1/portfolio/dca"] == ["GET"]
    assert routes["/api/v1/portfolio/dca/target"] == ["PUT"]


def test_the_read_tool_is_exposed_in_mcp_and_the_put_is_not():
    """45 outils, et le PUT n'en fait pas partie.

    Le périmètre MCP est en lecture seule : un agent ne fixe pas l'objectif
    d'épargne de l'utilisateur.

    Le compteur est passé à 43 avec `ticker_halal_status`, puis à **45** avec
    `watchlist` et `watchlist_metrics`, puis à **46** avec `watchlist_calendar`, puis à **49** avec les trois
    outils analystes.
    Les deux routes d'ÉCRITURE de la
    watchlist — `POST` et `DELETE` — n'y entrent pas, exactement comme le PUT
    que ce test surveille.

    Ce fichier est le QUATRIÈME à épingler le compteur, alors que le
    `CLAUDE.md` en annonçait trois — la liste s'est allongée sans que la
    doctrine suive. **Et l'avertissement a resservi** : la PR watchlist-MCP est
    partie sur la consigne de mettre à jour « les trois fichiers », et c'est ce
    test qui a rattrapé le quatrième. Les quatre : `test_mcp_socle.py`,
    `test_mcp_ticker_tools.py`, `test_mcp_data_tools.py` et celui-ci. Les
    retrouver se fait par `grep -rn "== [45][0-9]" tests/`, jamais de mémoire.
    """
    import asyncio

    from app.mcp_server import build_server

    names = [t.name for t in asyncio.run(build_server().list_tools())]

    assert "portfolio_dca" in names
    assert len(names) == 175  # + `markets_commodity_curve` (R171, lecture : relit la table de la courbe des echeances, n'ecrit rien), puis + `commodities_usgs_minerals` (R162, lecture : relit les tables des metaux de l'USGS, n'ecrit rien), puis + `commodities_faostat_production` (R154, lecture : relit le panel FAOSTAT de production, n'ecrit rien), puis + `commodities_fao_food_prices` (R152, lecture : relit les tables de l'indice FAO des prix alimentaires, n'ecrit rien), puis + `macro_climate_oni` (R151, lecture : relit les tables des indices El Nino de la NOAA, n'ecrit rien), puis + `macro_states_petroleum_gas` (R149-5d, lecture : relit un fichier versionne, la photo de 2021 du Factbook de la CIA, n'ecrit rien), puis + `macro_states_coal` (R149-5b, lecture : relit les tables des reserves de charbon de l'EIA, n'ecrit rien), puis + `macro_states_spending` (R149-3, lecture : relit les tables FMI des dépenses par fonction des États, n'écrit rien), puis + `macro_states_reserves` (R149-2, lecture : relit les tables FMI des réserves et de l'or des États, n'écrit rien), puis + `macro_states_fiscal` (R149-1, lecture : relit les tables FMI du budget et de la dette des États, n'écrit rien), puis `ticker_fundamentals_as_of` (R121-1, lecture : filtre les companyfacts deja lus a une date, n'ecrit rien), puis `universe_returns` (R119-2, lecture : relit l'entrepôt de prix, n'écrit rien), puis `macro_eu_curve_detail` (R89-5c, lecture : calcule sur les séries BCE, n'écrit rien), puis `macro_us_series_detail` (R89-4b, lecture : calcule sur les séries FRED, n'écrit rien), puis `markets_offexchange_short_share` (R72-2b, lecture : relit le jeu du soir, n'écrit rien), puis `markets_commodity_detail` (R89-3b, lecture : calcule sur les contrats Yahoo et le classeur de la Banque mondiale, n'écrit rien), puis `markets_forex_detail` (R89-2d, lecture : calcule sur les fixings BCE, n'écrit rien), puis `ticker_industry_reference` (R87, lecture : relit un jeu figé, n'écrit rien), puis `markets_industry_recessions` (R82-3, lecture : calcule sur les fichiers de French et USREC, n'écrit rien), puis `ticker_event_study` (R82-1, lecture : calcule sur des séries déjà servies, n'écrit rien), puis `markets_sector_detail` (R79), `portfolio_capital_gains` (29-1, lecture : calcule sur le carnet et les fixings BCE, n'écrit rien), puis `portfolio_dividends_by_country` (28-1, lecture : relit le carnet et les profils, n'écrit rien), puis `ticker_technicals` (R32-1, lecture), puis `ticker_tear_sheet` (R31-1, lecture), puis `ticker_equity_valuation` (R36-1, lecture : calcule sur des données déjà servies, n'écrit rien), puis `ticker_also_viewed` (R37-1, lecture : relaie l'ordre de Yahoo, n'écrit rien), puis `ticker_comment_letters` (R39-1, lecture : relit l'index déjà caché, n'écrit rien), puis `ticker_off_exchange_volume` (R41-1, lecture : relaie FINRA, n'écrit rien), puis `ticker_intraday_volatility` (R48-1, lecture : calcule sur la série horaire déjà servie, n'écrit rien), puis `macro_primary_dealers` (R55-1, lecture : relaie la NY Fed, n'écrit rien), puis `markets_splits_calendar` (R57-1, lecture : relaie le calendrier de Yahoo, n'écrit rien), puis `macro_chokepoints` et `macro_port_traffic` (R60-1, lecture : relaient le FMI PortWatch, n'écrivent rien), puis `macro_us_revisions` (R61-1, lecture : relaie les millésimes FRED, n'écrit rien), puis `macro_fed_holdings` (R59-1, lecture : relaie la NY Fed, n'écrit rien), puis `macro_fomc_meetings` et `macro_fomc_documents` (R63-1, lecture : relaient le site de la Fed, n'écrivent rien), puis `goal_simulator` (R64-1, lecture : calcul pur sur des montants saisis, n'écrit rien), puis `markets_sessions` (F11-1, lecture : calcul local sur un calendrier publié, n'écrit rien), puis `markets_sector_performance` (F12-1, lecture : relaie les séries Yahoo déjà servies, n'écrit rien), puis `portfolio_dca_projection` (R50-2, lecture : calcule sur la série déjà servie par portfolio_risk, n'écrit rien), puis `ticker_earnings_documents` (13-2b, lecture : relaie le texte d'un dépôt SEC, n'écrit rien), puis `ticker_islamic_funds` (R14-1, lecture : relaie les N-PORT de la SEC, n'écrit rien), puis `ticker_presented_statements` (R34-1b, lecture : relit le jeu reconstruit, n'écrit rien), puis `ticker_fails_to_deliver` (R40-1b, lecture : relit le jeu reconstruit, n'écrit rien), puis `ticker_revenue_segments` (R35-1b, lecture : relit le jeu reconstruit, n'écrit rien), puis `ticker_tenk_sections` (R47-1b, lecture : relit le jeu reconstruit, n'écrit rien), puis `portfolio_halal_etf_costs` (R52-1, lecture : relaie les N-CSR de la SEC, n'écrit rien), puis `portfolio_missing_dividends` (26-3, lecture : relit le carnet et Yahoo, n'écrit rien), puis `portfolio_tax_sheet` (27-1, lecture : cite des textes et date des échéances, n'écrit rien), puis `macro_us_search` (R27-1, lecture : relaie la recherche FRED, n'écrit rien), puis `ticker_short_volume` (Parallèle P7, lecture : relaie le volume short quotidien de FINRA, n'écrit rien), puis `commodities_pink_sheet`, `commodities_pink_sheet_definitions` et `commodities_pink_sheet_series` (Parallele P14, lecture : relaient le classeur public de la Banque mondiale, n'ecrivent rien), puis `research_signals` et `research_signal` (Parallele P18, lecture : relaient le catalogue CC BY-4.0 des signaux de la litterature, n'ecrivent rien), puis `short_positions_intl` (Parallele, veille des positions vendeuses hors US, lecture : relaie les registres de la FCA et du Finanstilsynet, n'ecrit rien), puis `macro_geopolitical_risk` (R69-1, lecture : relaie les fichiers publics des auteurs, n'ecrit rien), puis `agenda` (R71, lecture : compose six calendriers déjà servis, n'écrit rien), puis `markets_french_industries` (R92, lecture : relaie une archive mensuelle de la bibliotheque de Kenneth French, n'ecrit rien), puis `markets_esef_filings`, `markets_esef_coverage` et `ticker_esef_filings` (R91, lecture : relaient l'index public de filings.xbrl.org et une couverture mesuree, n'ecrivent rien), puis `ticker_shariah_ratios` (3-1b, lecture : relaie les ratios MSCI et S&P calcules sur les etats Yahoo, n'ecrit rien), puis `portfolio_close_check` (20-2, lecture : confronte les clôtures servies à TwelveData, n'écrit rien)
    # Nommer l'outil absent, et pas chercher « target » dans les noms :
    # `ticker_price_target` existe et n'a rien à voir avec l'écriture.
    assert "portfolio_dca_target" not in names
