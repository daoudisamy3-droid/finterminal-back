"""Statut halal saisi à la main — les trois états, la péremption, la garde de saisie.

CE QUI EST RÉEL ICI, ET CE QUI NE L'EST PAS. Il faut le dire, parce que ce
fichier ressemble à un fichier de fixtures de marché et n'en est pas un.

- **Réels, mesurés en prod le 2026-09-07** (`docs/phase0/halal_status_manuel.md`
  §3.1) : les quatre symboles ouverts, leurs ISIN et leurs raisons sociales.
  Ce sont les identités que la base porte vraiment, avec la forme portefeuille
  du symbole — `AIXA`, jamais `AIXA.DE`.
- **Fixtures et rien d'autre** : les verdicts et les dates de vérification.
  Aucune vérification n'a encore eu lieu ; en inventer une ici ferait de ce
  fichier une seconde source de vérité pour une donnée qui n'a qu'un seul
  endroit légitime, la table `halal_status`, et un seul chemin d'écriture,
  `python -m scripts.set_halal_status`. Même règle que la cible DCA dans
  `test_portfolio_dca.py`.

Les tests de logique n'ouvrent aucune base et ne montent aucun mock : le
service est de la logique pure stdlib, et c'est tout l'intérêt. Le seul test
qui monte une app injecte une fabrique de session factice — jamais la prod.
"""

from __future__ import annotations

import argparse
from datetime import date
from typing import Any

import pytest
from starlette.testclient import TestClient

from app.services.halal_status import (
    DEFAULT_VALID_FOR_DAYS,
    REASON_STORE_UNREACHABLE,
    SOURCE_MANUAL_ENTRY,
    STATE_EXPIRED,
    STATE_NEVER_VERIFIED,
    STATE_VERIFIED,
    VERDICT_COMPLIANT,
    VERDICT_NON_COMPLIANT,
    VERDICT_QUESTIONABLE,
    VERDICTS,
    HalalStatusError,
    build_payload,
    derive_state,
    effective_valid_for_days,
    expiry_date,
    never_verified_payload,
    validate_entry,
)
from scripts.set_halal_status import validate_args

# --- Les identités RÉELLES des quatre positions ouvertes ---------------------
# Relevées en prod le 2026-09-07 par `portfolio_summary`. Le symbole est celui
# du portefeuille : c'est la clé canonique de `halal_status`.
OPEN_POSITIONS = {
    "RIO": {"isin": "US7672041008", "company": "Rio Tinto"},
    "AIXA": {"isin": "DE000A0WMPJ6", "company": "Aixtron SE"},
    "EOG": {"isin": "US26875P1012", "company": "EOG Resources, Inc."},
    "TMDX": {"isin": "US89377M1099", "company": "TransMedics Group, Inc."},
}

# Le jour de référence de toutes les mesures de Phase 0. Figé : un test qui
# lirait `date.today()` changerait de résultat chaque nuit.
TODAY = date(2026, 9, 7)


def row(
    symbol: str,
    verdict: str = VERDICT_COMPLIANT,
    verified_at: date = TODAY,
    valid_for_days: int | None = DEFAULT_VALID_FOR_DAYS,
    notes: str | None = None,
) -> dict[str, Any]:
    """Une ligne telle que `HalalStatus.to_dict()` la rend.

    `verified_at` reste un `date` — c'est le contrat du modèle, et le service
    fait de l'arithmétique dessus.
    """
    identity = OPEN_POSITIONS[symbol]
    return {
        "symbol": symbol,
        "verdict": verdict,
        "verified_source": "fixture de test — aucune vérification réelle",
        "verified_at": verified_at,
        "valid_for_days": valid_for_days,
        "isin": identity["isin"],
        "company": identity["company"],
        "notes": notes,
        "created_at": None,
        "updated_at": None,
    }


# --- 1. Les trois états, distinctement ---------------------------------------


def test_no_row_is_the_never_verified_state():
    """État A : l'absence de ligne, et rien d'autre, produit « jamais vérifié »."""
    payload = build_payload("AIXA", None, TODAY)

    assert payload["state"] == STATE_NEVER_VERIFIED
    assert payload["verdict"] is None
    assert payload["verified_at"] is None
    assert payload["valid_for_days"] is None
    assert payload["expires_at"] is None
    assert payload["age_days"] is None


def test_a_fresh_row_is_the_verified_state():
    """État B : vérifié le jour même, 90 jours de validité."""
    payload = build_payload("AIXA", row("AIXA"), TODAY)

    assert payload["state"] == STATE_VERIFIED
    assert payload["verdict"] == VERDICT_COMPLIANT
    assert payload["age_days"] == 0
    assert payload["valid_for_days"] == 90
    assert payload["expires_at"] == "2026-12-05"
    assert payload["expired_since_days"] is None


def test_an_old_row_is_the_expired_state():
    """État C : vérifié le 2026-01-15, frais jusqu'au 2026-04-14 inclus."""
    payload = build_payload(
        "AIXA", row("AIXA", verified_at=date(2026, 1, 15)), TODAY
    )

    assert payload["state"] == STATE_EXPIRED
    assert payload["age_days"] == 235
    assert payload["expires_at"] == "2026-04-14"
    assert payload["expired_since_days"] == 146


def test_the_three_states_are_three_distinct_values():
    """Le contrôle qui compte : trois entrées, trois `state` différents.

    Un test par état passerait encore si deux d'entre eux rendaient la même
    valeur. Celui-ci ne passe que s'ils sont réellement distincts.
    """
    states = {
        build_payload("EOG", None, TODAY)["state"],
        build_payload("EOG", row("EOG"), TODAY)["state"],
        build_payload("EOG", row("EOG", verified_at=date(2025, 1, 1)), TODAY)["state"],
    }

    assert states == {STATE_NEVER_VERIFIED, STATE_VERIFIED, STATE_EXPIRED}


def test_the_last_day_of_validity_is_still_fresh():
    """La borne est INCLUSE, et c'est nommé plutôt que subi.

    Vérifié le 2026-09-07 avec 90 jours : le 2026-12-05 est encore frais, le
    2026-12-06 ne l'est plus. Un décalage d'un jour ne changerait aucune
    mesure, mais il changerait ce que l'API affirme un jour donné.
    """
    entry = row("RIO", verified_at=TODAY, valid_for_days=90)

    assert expiry_date(TODAY, 90) == date(2026, 12, 5)
    assert build_payload("RIO", entry, date(2026, 12, 5))["state"] == STATE_VERIFIED
    assert build_payload("RIO", entry, date(2026, 12, 6))["state"] == STATE_EXPIRED


def test_derive_state_never_returns_never_verified():
    """`never_verified` n'est PAS dérivable d'une ligne : il EST son absence.

    Le rendre atteignable depuis une ligne rouvrirait la confusion que tout le
    module ferme.
    """
    for age in (0, 1, 89, 90, 91, 5000):
        state = derive_state(date(2020, 1, 1), age or 1, TODAY)
        assert state in (STATE_VERIFIED, STATE_EXPIRED)


# --- 2. Un verdict périmé CONSERVE son verdict -------------------------------


@pytest.mark.parametrize("verdict", VERDICTS)
def test_an_expired_verdict_is_kept_and_never_nulled(verdict: str):
    """La règle centrale : la péremption date le verdict, elle ne l'efface pas.

    Le nuller détruirait une information que le product owner a réellement
    produite, et rendrait `expired` indiscernable de `never_verified` pour tout
    consommateur qui teste `verdict is None` en premier — c'est la doctrine
    `null ≠ 0` prise dans le bon sens.
    """
    payload = build_payload(
        "TMDX", row("TMDX", verdict=verdict, verified_at=date(2025, 1, 1)), TODAY
    )

    assert payload["state"] == STATE_EXPIRED
    assert payload["verdict"] == verdict
    assert payload["verdict"] is not None


def test_verdict_is_null_in_exactly_one_state():
    """`verdict is None` doit être ÉQUIVALENT à `state == never_verified`.

    C'est la propriété que la conservation du verdict garantit, et le test qui
    casse si quelqu'un ajoute un jour un chemin où le verdict s'efface.
    """
    cases = [
        build_payload("EOG", None, TODAY),
        build_payload("EOG", row("EOG"), TODAY),
        build_payload("EOG", row("EOG", verified_at=date(2024, 6, 1)), TODAY),
        build_payload("EOG", row("EOG", verdict=VERDICT_NON_COMPLIANT), TODAY),
    ]

    for payload in cases:
        assert (payload["verdict"] is None) == (
            payload["state"] == STATE_NEVER_VERIFIED
        ), payload


def test_non_compliant_is_not_the_same_thing_as_never_verified():
    """« je sais que non » n'est pas « je ne sais pas ».

    Confondre les deux transformerait une ignorance en accusation dans un sens,
    et blanchirait un titre non conforme dans l'autre.
    """
    known_no = build_payload("RIO", row("RIO", verdict=VERDICT_NON_COMPLIANT), TODAY)
    unknown = build_payload("RIO", None, TODAY)

    assert known_no["verdict"] == VERDICT_NON_COMPLIANT
    assert unknown["verdict"] is None
    assert known_no["state"] != unknown["state"]


def test_questionable_is_a_verdict_not_an_absence():
    """Le certificateur a regardé et n'a pas tranché. C'est un fait, pas un trou."""
    payload = build_payload("TMDX", row("TMDX", verdict=VERDICT_QUESTIONABLE), TODAY)

    assert payload["state"] == STATE_VERIFIED
    assert payload["verdict"] == VERDICT_QUESTIONABLE


def test_the_enumeration_has_exactly_three_values_and_no_unknown():
    """Pas de quatrième valeur d'absence rangée à côté des trois faits.

    Un lecteur qui écrit `verdict != 'COMPLIANT'` ramasserait sinon des titres
    dont on ne sait rien.
    """
    assert VERDICTS == (VERDICT_COMPLIANT, VERDICT_NON_COMPLIANT, VERDICT_QUESTIONABLE)
    assert not {v for v in VERDICTS if v in ("UNKNOWN", "NOT_RATED", "PENDING")}


# --- 3. La surcharge de péremption, ligne par ligne --------------------------


def test_the_per_row_override_changes_the_state_on_the_same_day():
    """La même date de vérification, deux durées, deux états. Le cœur du §5.3.

    TMDX est mesuré à 7,7 % de baisse de cours du seuil AAOIFI de 30 %, RIO à
    141 %. Une durée unique servirait mal les deux — d'où la colonne.
    """
    verified_at = date(2026, 7, 1)  # 68 jours avant TODAY

    short = build_payload("TMDX", row("TMDX", verified_at=verified_at, valid_for_days=30), TODAY)
    default = build_payload("RIO", row("RIO", verified_at=verified_at, valid_for_days=90), TODAY)

    assert short["state"] == STATE_EXPIRED
    assert short["valid_for_days"] == 30
    assert default["state"] == STATE_VERIFIED
    assert default["valid_for_days"] == 90


def test_the_applied_duration_is_always_served():
    """Un lecteur doit VOIR la durée appliquée, pas la deviner depuis le défaut."""
    payload = build_payload("AIXA", row("AIXA", valid_for_days=7), TODAY)

    assert payload["valid_for_days"] == 7


def test_a_null_duration_falls_back_on_the_default_never_on_zero():
    """`None` n'est pas « péremption nulle » : c'est « aucune durée déclarée ».

    Retomber sur 0 ferait périmer instantanément toute ligne écrite par un
    chemin qui omettrait la colonne — l'inverse exact de l'intention.
    """
    assert effective_valid_for_days(None) == DEFAULT_VALID_FOR_DAYS
    assert effective_valid_for_days(30) == 30

    payload = build_payload("EOG", row("EOG", valid_for_days=None), TODAY)

    assert payload["valid_for_days"] == DEFAULT_VALID_FOR_DAYS
    assert payload["state"] == STATE_VERIFIED


def test_the_default_is_ninety_days():
    """Le chiffre vient de la Phase 0 §5.3, pas d'une habitude."""
    assert DEFAULT_VALID_FOR_DAYS == 90


# --- 4. L'absence de ligne ne rend PAS 404 -----------------------------------


class _FakeResult:
    def __init__(self, row_obj: Any) -> None:
        self._row = row_obj

    def scalar_one_or_none(self) -> Any:
        return self._row


class _FakeSession:
    """Session factice : rend la ligne qu'on lui a donnée, sans base."""

    def __init__(self, row_obj: Any) -> None:
        self._row = row_obj

    async def __aenter__(self) -> "_FakeSession":
        return self

    async def __aexit__(self, *exc: Any) -> bool:
        return False

    async def execute(self, _statement: Any) -> _FakeResult:
        return _FakeResult(self._row)


def _client(row_obj: Any, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    """Monte la vraie route avec une fabrique de session factice.

    On patche `db_module.AsyncSessionLocal` et non une dépendance FastAPI :
    c'est exactement ce que la route lit à la requête, donc le test exerce le
    chemin réel. Aucune base n'est ouverte, et surtout pas celle de prod.
    """
    from fastapi import FastAPI

    from app.db import database as db_module
    from app.routes.halal import router

    monkeypatch.setattr(
        db_module, "AsyncSessionLocal", (lambda: _FakeSession(row_obj))
    )
    app = FastAPI()
    app.include_router(router)
    return TestClient(app)


class _StubRow:
    """Objet ORM factice : seul `to_dict()` est appelé par la route."""

    def __init__(self, payload: dict[str, Any]) -> None:
        self._payload = payload

    def to_dict(self) -> dict[str, Any]:
        return self._payload


def test_a_symbol_with_no_row_answers_200_not_404(monkeypatch: pytest.MonkeyPatch):
    """Ne pas avoir vérifié un titre n'est pas une ressource absente.

    Un 404 se confondrait avec « symbole inconnu », et un titre jamais vérifié
    n'est ni inexistant ni non conforme. Même arbitrage que `no_proxy_filed`.
    """
    response = _client(None, monkeypatch).get("/api/v1/ticker/AIXA/halal")

    assert response.status_code == 200
    body = response.json()
    assert body["data"]["state"] == STATE_NEVER_VERIFIED
    assert body["data"]["verdict"] is None


def test_the_envelope_names_the_manual_entry_honestly(
    monkeypatch: pytest.MonkeyPatch,
):
    """`source` doit dire que c'est une saisie, jamais un nom de fournisseur.

    « Aucune source ne ment sur son nom » : un `musaffa` ici laisserait croire
    à un appel sortant qui n'existe pas.
    """
    response = _client(_StubRow(row("EOG")), monkeypatch).get(
        "/api/v1/ticker/eog/halal"
    )
    body = response.json()

    assert response.status_code == 200
    assert body["source"] == SOURCE_MANUAL_ENTRY
    assert body["family"] == "halal_status"
    assert body["symbol"] == "EOG"
    assert body["data"]["verdict"] == VERDICT_COMPLIANT


def test_an_unreachable_store_is_not_a_never_verified(
    monkeypatch: pytest.MonkeyPatch,
):
    """« je n'ai pas pu regarder » n'est pas « j'ai regardé et il n'y a rien ».

    `state` sort à `null` avec sa raison — ce n'est pas un quatrième état,
    c'est l'absence d'état. Servir `never_verified` ici affirmerait qu'on a lu
    une table qu'on n'a pas pu ouvrir.
    """
    from app.db import database as db_module
    from app.routes.halal import router

    from fastapi import FastAPI

    monkeypatch.setattr(db_module, "AsyncSessionLocal", None)
    app = FastAPI()
    app.include_router(router)
    response = TestClient(app).get("/api/v1/ticker/RIO/halal")
    body = response.json()

    assert response.status_code == 200
    assert body["source"] == "none"
    assert body["data"]["state"] is None
    assert body["data"]["state"] != STATE_NEVER_VERIFIED
    assert body["data"]["unavailable_reason"] == REASON_STORE_UNREACHABLE


def test_the_symbol_is_normalised_to_its_portfolio_form(
    monkeypatch: pytest.MonkeyPatch,
):
    """`aixa` en minuscules doit rendre la ligne de `AIXA`. Jamais `AIXA.DE`."""
    response = _client(None, monkeypatch).get("/api/v1/ticker/aixa/halal")

    assert response.json()["symbol"] == "AIXA"
    assert response.json()["data"]["symbol"] == "AIXA"


# --- 5. La garde de saisie : le script refuse quand un champ manque ----------


def _args(**overrides: Any) -> argparse.Namespace:
    """Les arguments d'une saisie valide, surchargeables champ par champ."""
    base = {
        "symbol": "AIXA",
        "verdict": VERDICT_COMPLIANT,
        "source": "fixture de test — aucune vérification réelle",
        "verified_at": TODAY,
        "valid_for_days": None,
        "isin": None,
        "company": None,
        "notes": None,
        "dry_run": True,
    }
    base.update(overrides)
    return argparse.Namespace(**base)


def test_a_complete_entry_is_accepted():
    """Le contrôle qui prouve que les refus suivants portent sur ce qui manque."""
    fields = validate_args(_args(), TODAY)

    assert fields["symbol"] == "AIXA"
    assert fields["verdict"] == VERDICT_COMPLIANT
    assert fields["valid_for_days"] == DEFAULT_VALID_FOR_DAYS


@pytest.mark.parametrize("missing", ["symbol", "verdict", "source", "verified_at"])
def test_the_script_refuses_when_a_required_field_is_missing(missing: str):
    """Les quatre obligatoires, un par un. Aucun n'a de défaut raisonnable.

    Un verdict sans source ne dit pas d'où il vient ; une date posée d'office
    ferait de la fraîcheur une supposition.
    """
    with pytest.raises(HalalStatusError) as exc:
        validate_args(_args(**{missing: None}), TODAY)

    assert exc.value.field in (missing, "verified_source")


@pytest.mark.parametrize("blank", ["   ", "", "\t\n"])
def test_a_blank_source_is_refused_not_stored(blank: str):
    """`--source "   "` satisfait `required=True` d'argparse et pas la garde.

    C'est le cas exact que la validation existe pour attraper : une ligne qui
    affirme un verdict sans dire d'où il vient.
    """
    with pytest.raises(HalalStatusError) as exc:
        validate_args(_args(source=blank), TODAY)

    assert exc.value.field == "verified_source"


def test_an_unknown_verdict_is_refused():
    """`COMPLAINT` au lieu de `COMPLIANT` — la faute de frappe qui passerait en SQL."""
    with pytest.raises(HalalStatusError) as exc:
        validate_args(_args(verdict="COMPLAINT"), TODAY)

    assert exc.value.field == "verdict"


def test_the_refused_unknown_value_is_refused_too():
    """`UNKNOWN` n'entre pas par la porte de la saisie non plus."""
    with pytest.raises(HalalStatusError):
        validate_args(_args(verdict="UNKNOWN"), TODAY)


def test_a_future_verification_date_is_refused():
    """Une vérification datée du futur produirait une fraîcheur imméritée."""
    with pytest.raises(HalalStatusError) as exc:
        validate_args(_args(verified_at=date(2026, 12, 25)), TODAY)

    assert exc.value.field == "verified_at"


def test_a_non_positive_duration_is_refused():
    """0 jour de validité périmerait la ligne à l'instant même de sa saisie."""
    for days in (0, -1):
        with pytest.raises(HalalStatusError) as exc:
            validate_args(_args(valid_for_days=days), TODAY)
        assert exc.value.field == "valid_for_days"


def test_a_malformed_isin_is_refused_on_its_check_digit():
    """Deux chiffres intervertis passent toutes les gardes de forme.

    `US7672041008` est l'ISIN RÉEL de RIO ; `US7672041080` a les deux derniers
    chiffres échangés, fait bien douze caractères, et n'échoue que sur la clé.
    """
    with pytest.raises(HalalStatusError) as exc:
        validate_args(_args(symbol="RIO", isin="US7672041080"), TODAY)

    assert exc.value.field == "isin"


@pytest.mark.parametrize("symbol", sorted(OPEN_POSITIONS))
def test_the_four_real_isins_are_accepted(symbol: str):
    """Les quatre ISIN relevés en prod passent la clé de contrôle.

    Le contrôle qui prouve que la garde rejette les fautes de frappe sans
    rejeter les vraies valeurs — une garde qui refuse tout est une garde qui
    verrouille l'application.
    """
    identity = OPEN_POSITIONS[symbol]
    fields = validate_args(
        _args(symbol=symbol, isin=identity["isin"], company=identity["company"]),
        TODAY,
    )

    assert fields["isin"] == identity["isin"]
    assert fields["company"] == identity["company"]


def test_the_entry_normalises_the_symbol_and_the_verdict():
    """`aixa` / `compliant` en minuscules entrent sous leur forme canonique."""
    fields = validate_entry(
        symbol=" aixa ",
        verdict="compliant",
        verified_source=" Musaffa ",
        verified_at=TODAY,
        today=TODAY,
    )

    assert fields["symbol"] == "AIXA"
    assert fields["verdict"] == VERDICT_COMPLIANT
    assert fields["verified_source"] == "Musaffa"


# --- 6. L'outil MCP est en LECTURE seule -------------------------------------


def test_the_mcp_tool_says_it_cannot_write_and_names_the_three_states():
    """La description est une GARANTIE, pas de la documentation.

    Un agent qui lit cet outil doit apprendre trois choses qu'il ne peut pas
    inférer : qu'il ne peut pas écrire, que la donnée est une saisie humaine et
    non une mesure, et que « jamais vérifié » n'est pas « non conforme ».
    """
    import asyncio

    from mcp.server.fastmcp import FastMCP

    from app.mcp_tools_ticker import register

    server = FastMCP("test")
    register(server)
    tools = {t.name: t for t in asyncio.run(server.list_tools())}
    description = tools["ticker_halal_status"].description

    assert "NE SAIT QUE LIRE" in description
    assert "SAISIE MANUELLE" in description
    for state in (STATE_NEVER_VERIFIED, STATE_VERIFIED, STATE_EXPIRED):
        assert state in description, state
    assert "CONSERVÉ" in description


def test_no_halal_write_route_exists_anywhere():
    """Décision close : aucun endpoint d'écriture, et ça se vérifie sur l'app.

    Le seul chemin d'écriture est `scripts/set_halal_status.py`. La clé
    partagée part en clair dans le bundle du front : un PUT derrière elle
    serait ouvert à quiconque ouvre les devtools, sur la donnée la plus
    conséquente de l'application pour son utilisateur.
    """
    from app.main import app

    halal_routes = [
        (r.path, sorted(r.methods))
        for r in app.routes
        if "halal" in getattr(r, "path", "")
    ]

    # `/portfolio/halal-etf-costs` (R52-1) : décidé, pas glissé — frais PUBLIÉS des fonds
    # halal US lus sur la SEC, en GET seul ; il ne lit ni n'écrit le statut de l'utilisateur.
    assert sorted(halal_routes) == [("/api/v1/portfolio/halal-etf-costs", ["GET"]),
                                    ("/api/v1/ticker/{symbol}/halal", ["GET"])]


def test_the_never_verified_payload_has_no_stray_field():
    """Les deux payloads d'absence portent les MÊMES clés, à `state` près.

    Sans ce contrôle, un front qui gère l'un planterait sur l'autre — et c'est
    le chemin d'erreur, celui qu'on teste le moins.
    """
    from app.services.halal_status import store_unreachable_payload

    absent = set(never_verified_payload("RIO"))
    unreachable = set(store_unreachable_payload("RIO"))

    assert unreachable - absent == {"unavailable_reason"}
    assert absent - unreachable == set()
