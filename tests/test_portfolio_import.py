"""Tests de `POST /portfolio/import` — le seul chemin qui peut tout détruire.

Le défaut corrigé ici n'était pas un mauvais calcul : c'était un **succès
apparent sur une table vidée**. Un classeur dont la feuille s'appelle bien
`Transactions` mais dont les en-têtes ne correspondent pas à `_COLUMN_MAP`
faisait sauter chaque ligne sans alimenter `errors`, et le `commit` final
validait la purge en rendant `200 {"imported": 0, "skipped": 0, "errors": []}`.
`transactions` est la seule table non reconstructible du dépôt, sans migration
ni sauvegarde automatique : le portefeuille disparaissait derrière un 200.

Ce que ces tests verrouillent, et ce qu'ils ne verrouillent pas. Ils portent sur
**notre** logique : sérialiser avant de purger, annuler plutôt que valider,
compter ce qu'on saute. Que `rollback` restitue effectivement les lignes est une
garantie de SQLAlchemy, pas du dépôt — elle a été mesurée séparément
(`docs/phase0/phase0_portefeuille.md` §11.1 : 15 lignes purgées, 15 retrouvées
après rollback, 0 avec le `commit` inconditionnel d'avant). D'où une session
factice qui journalise l'ORDRE des opérations : c'est l'ordre qui est notre
responsabilité.
"""

from __future__ import annotations

import asyncio
from datetime import date, datetime, timezone
from io import BytesIO
from typing import Any

import pandas as pd
import pytest
from sqlalchemy.sql import Delete, Select

from app.exceptions import ImportAbortedError
from app.services.portfolio_import import _MAX_REPORTED_ERRORS, import_from_excel


def run(coro: Any) -> Any:
    """Même pattern que le reste de la suite : pas de pytest-asyncio."""
    return asyncio.run(coro)


# --- doublures ---------------------------------------------------------------


class _Row:
    """Une ligne de `transactions` telle que `to_dict()` la sérialise."""

    def __init__(self, tx_id: int, ticker: str) -> None:
        self.id = tx_id
        self.ticker = ticker

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "date": "2026-03-05",
            "transaction_type": "BUY",
            "ticker": self.ticker,
            "company": "Rio Tinto",
            "isin": "US7672041008",
            "quantity": 0.265625,
            "unit_price": 93.44,
            "currency": "USD",
            "fees": 1.16,
            "net_cash_flow": -25.98,
            "fx_rate_to_eur": 0.8594300551683779,
            "fx_rate_source": "auto",
            "dividend_amount": None,
            "notes": None,
            "created_at": datetime(2026, 5, 28, tzinfo=timezone.utc).isoformat(),
        }


class _Result:
    def __init__(self, rows: list[_Row]) -> None:
        self._rows = rows

    def scalars(self) -> "_Result":
        return self

    def all(self) -> list[_Row]:
        return self._rows


class _FakeSession:
    """Session factice qui journalise l'ordre exact des opérations.

    C'est le journal qui est testé : « SELECT avant DELETE » et « rollback au
    lieu de commit » sont des propriétés d'ORDRE, pas de valeur, et un test qui
    ne regarderait que le dict rendu les laisserait toutes deux passer.
    """

    def __init__(self, existing: int) -> None:
        self.existing = existing
        self.rows = [_Row(i + 1, f"TCK{i}") for i in range(existing)]
        self.journal: list[str] = []
        self.added: list[Any] = []

    async def scalar(self, _stmt: Any) -> int:
        self.journal.append("count")
        return self.existing

    async def execute(self, stmt: Any) -> _Result:
        if isinstance(stmt, Delete):
            self.journal.append("delete")
            return _Result([])
        if isinstance(stmt, Select):
            self.journal.append("select")
            return _Result(self.rows)
        self.journal.append("execute")
        return _Result([])

    def add(self, obj: Any) -> None:
        self.journal.append("add")
        self.added.append(obj)

    async def commit(self) -> None:
        self.journal.append("commit")

    async def rollback(self) -> None:
        self.journal.append("rollback")


class _FakeFX:
    """Change toujours résolu : ces tests ne portent pas sur le FX."""

    async def get_eurusd_rate_at_date(self, _d: date) -> tuple[float, str]:
        return 1.17, "auto_cours"

    @staticmethod
    def usd_to_eur_rate(eurusd: float | None) -> float | None:
        return 1.0 / eurusd if eurusd else None


# --- fabriques de classeurs --------------------------------------------------


def _xlsx(frame: pd.DataFrame, sheet: str = "Transactions") -> bytes:
    buffer = BytesIO()
    frame.to_excel(buffer, sheet_name=sheet, index=False)
    return buffer.getvalue()


def _valid_frame(n: int = 3) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "Date": ["05/03/2026"] * n,
            "Sens": ["Achat"] * n,
            "Ticker": [f"TCK{i}" for i in range(n)],
            "Quantité": [1.5] * n,
            "Prix unitaire": [93.44] * n,
            "Devise": ["USD"] * n,
            "Frais": [1.16] * n,
            "Flux net": [-141.32] * n,
        }
    )


def _broken_headers_frame(n: int = 3) -> pd.DataFrame:
    """Le cas réel : bonne feuille, colonnes qu'aucune clé ne reconnaît.

    Export d'un autre courtier, accents perdus, colonnes renommées — rien
    d'exotique, et c'est exactement ce qui vidait la table en silence.
    """
    return pd.DataFrame(
        {
            "Datum": ["05/03/2026"] * n,
            "Richtung": ["Kauf"] * n,
            "Symbol": [f"TCK{i}" for i in range(n)],
            "Menge": [1.5] * n,
        }
    )


# --- 1. le cas qui détruisait tout ------------------------------------------


def test_broken_headers_abort_the_purge_instead_of_committing_it() -> None:
    """En-têtes non reconnus + `replace=true` : rollback, et rien n'est validé."""
    db = _FakeSession(existing=15)

    with pytest.raises(ImportAbortedError) as caught:
        run(import_from_excel(_xlsx(_broken_headers_frame()), db, _FakeFX(), replace=True))

    assert "rollback" in db.journal
    assert "commit" not in db.journal, "la purge ne doit JAMAIS être validée ici"
    assert db.journal.index("rollback") > db.journal.index("delete")
    assert caught.value.existing == 15
    assert caught.value.unreadable_rows == 3


def test_the_abort_says_what_the_old_success_kept_quiet() -> None:
    """Le corps du 400 porte ce que `200 {"errors": []}` taisait.

    Témoin de régression : c'est l'absence de ces trois informations qui rendait
    la destruction invisible, bien plus que le code HTTP.
    """
    db = _FakeSession(existing=15)

    with pytest.raises(ImportAbortedError) as caught:
        run(import_from_excel(_xlsx(_broken_headers_frame()), db, _FakeFX(), replace=True))

    error = caught.value
    assert error.errors, "l'ancien comportement rendait une liste d'erreurs VIDE"
    assert error.unreadable_rows == 3
    assert "15" in str(error) and "0 importée" in str(error)
    assert "n'a pas été modifiée" in str(error)


# --- 2. le chemin nominal ----------------------------------------------------


def test_a_valid_import_commits_and_hands_back_what_it_replaced() -> None:
    db = _FakeSession(existing=15)

    report = run(import_from_excel(_xlsx(_valid_frame(3)), db, _FakeFX(), replace=True))

    assert "commit" in db.journal
    assert "rollback" not in db.journal
    assert report["imported"] == 3
    assert report["replaced_count"] == 15
    assert len(report["replaced"]) == 15


def test_an_imported_line_keeps_the_provenance_of_its_rate() -> None:
    db = _FakeSession(existing=0)

    run(import_from_excel(_xlsx(_valid_frame(2)), db, _FakeFX()))

    assert [(t.fx_rate_to_eur, t.fx_rate_source) for t in db.added] == [
        (1.0 / 1.17, "auto_cours")
    ] * 2


def test_replaced_carries_the_exact_shape_that_get_transactions_serves() -> None:
    """La restitution doit être réavalable telle quelle par une restauration.

    Si `replaced` servait une forme abrégée, il faudrait la reconvertir pour
    restaurer — et c'est dans cette conversion qu'on perd une décimale ou un
    fuseau. Même argument que le choix JSON-plutôt-que-CSV de `CLAUDE.md`.
    """
    db = _FakeSession(existing=1)

    report = run(import_from_excel(_xlsx(_valid_frame(1)), db, _FakeFX(), replace=True))

    assert report["replaced"][0] == _Row(1, "TCK0").to_dict()


def test_rows_are_serialised_BEFORE_the_purge() -> None:
    """Après le DELETE il n'y a plus rien à lire : l'ordre est la garantie."""
    db = _FakeSession(existing=15)

    run(import_from_excel(_xlsx(_valid_frame(2)), db, _FakeFX(), replace=True))

    assert db.journal.index("select") < db.journal.index("delete")


# --- 3. ce qui ne doit PAS déclencher le garde-fou ---------------------------

def test_an_import_into_an_empty_table_never_aborts() -> None:
    """Rien à perdre, donc rien à protéger — même avec 0 ligne importée."""
    db = _FakeSession(existing=0)

    report = run(import_from_excel(_xlsx(_broken_headers_frame()), db, _FakeFX(), replace=True))

    assert "delete" not in db.journal
    assert "commit" in db.journal
    assert report["imported"] == 0
    assert report["replaced"] == [] and report["replaced_count"] == 0


def test_replace_false_on_a_populated_table_is_untouched() -> None:
    """Le comportement historique du refus poli ne bouge pas."""
    db = _FakeSession(existing=15)

    report = run(import_from_excel(_xlsx(_valid_frame()), db, _FakeFX(), replace=False))

    assert "delete" not in db.journal and "commit" not in db.journal
    assert report["skipped"] == 15
    assert "replace=true" in report["warning"]


def test_trailing_blank_rows_are_not_counted_as_unreadable() -> None:
    """Excel produit des lignes vides en fin de feuille : ce n'est pas une erreur.

    Les compter ferait du bruit d'alerte sur des fichiers parfaitement valides,
    et un garde-fou qui crie sur le cas normal finit par être ignoré le jour où
    il a raison.
    """
    frame = pd.concat(
        [_valid_frame(2), pd.DataFrame([{c: None for c in _valid_frame().columns}] * 3)],
        ignore_index=True,
    )
    db = _FakeSession(existing=5)

    report = run(import_from_excel(_xlsx(frame), db, _FakeFX(), replace=True))

    assert report["imported"] == 2
    assert report["unreadable_rows"] == 0
    assert report["errors"] == []


# --- 4. le rapport reste lisible --------------------------------------------


def test_the_route_renders_a_FLAT_400_body() -> None:
    """Le corps d'erreur est plat, comme `out_of_coverage` et `data_unavailable`.

    `HTTPException(400, {...})` aurait imbriqué le tout sous `detail`, et le
    front aurait dû savoir de quelle erreur il s'agit avant de savoir où lire.
    Trois familles d'erreurs étiquetées, une seule forme.
    """
    import json

    from starlette.datastructures import UploadFile as StarletteUploadFile

    from app.routes.portfolio import import_excel

    upload = StarletteUploadFile(
        filename="casse.xlsx", file=BytesIO(_xlsx(_broken_headers_frame(4)))
    )
    db = _FakeSession(existing=15)

    response = run(import_excel(file=upload, replace=True, db=db, fx=_FakeFX()))

    assert response.status_code == 400
    body = json.loads(response.body)
    assert set(body) == {"error", "detail", "existing", "unreadable_rows", "errors"}
    assert body["error"] == "import_aborted"
    assert body["existing"] == 15 and body["unreadable_rows"] == 4
    assert "detail" not in body.get("detail", {}), "corps plat, jamais imbriqué"
    assert "rollback" in db.journal and "commit" not in db.journal


def test_the_error_list_is_capped_but_the_COUNT_never_is() -> None:
    """50 lignes cassées : la liste est bornée, le compte est exact.

    « Ce qui tronque ne doit jamais se trouver entre la mesure et sa lecture »
    (`CLAUDE.md`). Ici la liste est tronquée à dessein, donc elle doit dire
    combien elle cache — sinon le rapport ment par omission sur sa propre
    troncature.
    """
    db = _FakeSession(existing=15)

    with pytest.raises(ImportAbortedError) as caught:
        run(import_from_excel(_xlsx(_broken_headers_frame(50)), db, _FakeFX(), replace=True))

    error = caught.value
    assert error.unreadable_rows == 50
    assert len(error.errors) == _MAX_REPORTED_ERRORS + 1
    assert "50 au total" in error.errors[-1]


# --- D63 : une ligne en dollars sans taux de change -------------------------


class _MuteFX(_FakeFX):
    """Source de change muette : `get_eurusd_rate_at_date` rend `None`."""

    async def get_eurusd_rate_at_date(self, _d: date) -> None:
        return None


def _mixed_currency_frame() -> pd.DataFrame:
    frame = _valid_frame(3)
    frame.loc[0, "Devise"] = "EUR"
    return frame


def test_a_dollar_row_without_a_rate_is_unreadable_and_named() -> None:
    """Écrite avec `fx_rate_to_eur=None`, elle sortait des totaux en euros sans
    rien dire (la saisie manuelle refuse en 503 depuis N5)."""
    db = _FakeSession(existing=0)

    report = run(import_from_excel(_xlsx(_mixed_currency_frame()), db, _MuteFX()))

    assert [t.currency for t in db.added] == ["EUR"]
    assert report["imported"] == 1
    assert report["unreadable_rows"] == 2
    assert all("taux EUR/USD indisponible au 2026-03-05" in e for e in report["errors"])


def test_replace_is_cancelled_when_a_rate_is_missing() -> None:
    """Une panne de la source ne doit pas effacer les lignes qu'elle empêche de
    réécrire, même quand le reste du classeur passe."""
    db = _FakeSession(existing=15)

    with pytest.raises(ImportAbortedError) as caught:
        run(
            import_from_excel(
                _xlsx(_mixed_currency_frame()), db, _MuteFX(), replace=True
            )
        )

    assert "rollback" in db.journal and "commit" not in db.journal
    assert caught.value.unreadable_rows == 2
    assert "2 sans taux de change" in str(caught.value)
    assert "n'a pas été modifiée" in str(caught.value)
    assert "0 importée" not in str(caught.value), "une ligne en euros passait"


# --- D64 : une devise sans taux câblé ---------------------------------------


class _NoCallFX(_FakeFX):
    """Une devise non gérée ne doit jamais demander le taux du dollar."""

    async def get_eurusd_rate_at_date(self, _d: date) -> None:
        raise AssertionError("taux EUR/USD demandé pour une ligne non gérée")


def _pound_frame() -> pd.DataFrame:
    frame = _valid_frame(3)
    frame["Devise"] = ["EUR", "gbp", "EUR"]
    return frame


def test_a_row_in_an_unsupported_currency_is_unreadable_and_named() -> None:
    """Toute devise hors EUR recevait le taux du dollar : une ligne en livres
    entrait dans les totaux avec un change faux."""
    db = _FakeSession(existing=0)

    report = run(import_from_excel(_xlsx(_pound_frame()), db, _NoCallFX()))

    assert [t.currency for t in db.added] == ["EUR", "EUR"]
    assert report["unreadable_rows"] == 1
    assert report["errors"] == ["Ligne 1: devise non gérée 'GBP' (EUR ou USD)"]


def test_replace_is_cancelled_when_a_currency_is_unsupported() -> None:
    db = _FakeSession(existing=15)

    with pytest.raises(ImportAbortedError) as caught:
        run(import_from_excel(_xlsx(_pound_frame()), db, _NoCallFX(), replace=True))

    assert "rollback" in db.journal and "commit" not in db.journal
    message = str(caught.value)
    assert "1 en devise non gérée" in message
    assert "réessayer plus tard" not in message, "réessayer n'y changerait rien"
    assert "n'a pas été modifiée" in message


def test_the_abort_names_both_causes_when_both_are_present() -> None:
    frame = _valid_frame(2)
    frame["Devise"] = ["USD", "GBP"]
    db = _FakeSession(existing=15)

    with pytest.raises(ImportAbortedError) as caught:
        run(import_from_excel(_xlsx(frame), db, _MuteFX(), replace=True))

    message = str(caught.value)
    assert "1 sans taux de change" in message
    assert "1 en devise non gérée" in message


# --- 3. D24 : les retraits du portefeuille réel ------------------------------


def _withdrawal_frame(sens: str) -> pd.DataFrame:
    """Un retrait tel que `GET /transactions` le sert : ticker `CASH`, montant
    POSITIF (le sens est porté par le type, jamais par le signe)."""
    return pd.DataFrame(
        {
            "Date": ["05/03/2026"],
            "Sens": [sens],
            "Ticker": ["CASH"],
            "Devise": ["EUR"],
            "Flux net": [18.83],
        }
    )


def test_every_served_transaction_type_has_an_import_label() -> None:
    """Mesuré le 2026-11-22 au MCP : 46 transactions servies dont 8
    `WITHDRAWAL`, alors que `_SENS_MAP` ne connaissait que quatre types — un
    aller-retour export puis import aurait perdu les 8 retraits."""
    from app.routes.portfolio import TRANSACTION_TYPES
    from app.services.portfolio_import import _SENS_MAP

    assert set(TRANSACTION_TYPES) <= set(_SENS_MAP.values())


@pytest.mark.parametrize(
    ("sens", "attendu"),
    [
        ("Change sortie", "FX_CONVERSION_OUT"),
        ("FX_CONVERSION_OUT", "FX_CONVERSION_OUT"),
        ("Change entrée", "FX_CONVERSION_IN"),
        ("fx_conversion_in", "FX_CONVERSION_IN"),
    ],
)
def test_a_fx_leg_row_is_imported_with_its_own_type(sens: str, attendu: str) -> None:
    """D65-2a : une jambe de change requalifiée survit à un réimport."""
    db = _FakeSession(existing=0)

    report = run(import_from_excel(_xlsx(_withdrawal_frame(sens)), db, _FakeFX()))

    assert report["imported"] == 1
    assert report["unreadable_rows"] == 0
    assert db.added[0].transaction_type == attendu
    assert db.added[0].net_cash_flow == 18.83


@pytest.mark.parametrize("sens", ["Retrait", "retrait", "Withdrawal"])
def test_a_withdrawal_row_is_imported_not_reported_unreadable(sens: str) -> None:
    db = _FakeSession(existing=0)

    report = run(import_from_excel(_xlsx(_withdrawal_frame(sens)), db, _FakeFX()))

    assert report["imported"] == 1
    assert report["unreadable_rows"] == 0
    assert report["errors"] == []
    assert db.added[0].transaction_type == "WITHDRAWAL"
    assert db.added[0].net_cash_flow == 18.83


# --- D253 (F40) : le change AVANT la purge, et le plafond de lignes ----------


class _FXJournalisant:
    """Change qui écrit dans le MÊME journal que la session.

    C'est tout l'intérêt : « le change est résolu avant la purge » est une
    propriété d'ORDRE entre deux acteurs, et deux journaux séparés ne
    pourraient pas la prouver.
    """

    def __init__(self, journal: list[str]) -> None:
        self.journal = journal
        self.dates: list[date] = []

    async def get_eurusd_rate_at_date(self, d: date) -> tuple[float, str]:
        self.journal.append("fx")
        self.dates.append(d)
        return 1.17, "auto_cours"

    @staticmethod
    def usd_to_eur_rate(eurusd: float | None) -> float | None:
        return 1.0 / eurusd if eurusd else None


def test_le_change_est_resolu_AVANT_la_purge():
    """La règle que le dépôt écrit depuis `/transactions/bulk`, appliquée ici.

    `/transactions/bulk` la présente comme « la leçon de `/import`, appliquée
    avant d'en avoir eu besoin ». Elle n'avait jamais été appliquée à `/import`
    lui-même : la BCE était appelée ligne par ligne APRÈS le `delete`, donc
    avec la table déjà vide pendant tout le temps du réseau.
    """
    session = _FakeSession(existing=4)
    fx = _FXJournalisant(session.journal)
    frame = _valid_frame(3)
    frame["Date"] = ["05/03/2026", "06/03/2026", "09/03/2026"]

    run(import_from_excel(_xlsx(frame), session, fx, replace=True))

    assert "delete" in session.journal, session.journal
    premier_delete = session.journal.index("delete")
    appels_fx = [i for i, op in enumerate(session.journal) if op == "fx"]
    assert appels_fx, "aucun change demandé : le test ne prouverait rien"
    assert all(i < premier_delete for i in appels_fx), (
        "un appel au change après la purge : la table reste vide pendant le "
        f"réseau — {session.journal}"
    )


def test_le_change_est_demande_une_fois_par_DATE_et_pas_par_ligne():
    """La déduplication est la seule borne qui compte sur le nombre d'appels."""
    session = _FakeSession(existing=0)
    fx = _FXJournalisant(session.journal)
    frame = _valid_frame(6)
    # Six lignes, trois dates distinctes.
    frame["Date"] = ["05/03/2026", "05/03/2026", "06/03/2026",
                     "06/03/2026", "09/03/2026", "09/03/2026"]

    run(import_from_excel(_xlsx(frame), session, fx, replace=False))

    assert len(fx.dates) == 3, fx.dates
    assert sorted(fx.dates) == [date(2026, 3, 5), date(2026, 3, 6), date(2026, 3, 9)]


def test_une_ligne_en_euros_ne_demande_aucun_change():
    session = _FakeSession(existing=0)
    fx = _FXJournalisant(session.journal)
    frame = _valid_frame(3)
    frame["Devise"] = ["EUR"] * 3

    run(import_from_excel(_xlsx(frame), session, fx, replace=False))

    assert fx.dates == []
    assert "fx" not in session.journal


def test_un_classeur_au_dessus_du_plafond_est_refuse_SANS_toucher_la_base():
    """Refus avant le comptage, donc avant toute purge possible."""
    from app.services.portfolio_import import MAX_IMPORT_ROWS

    session = _FakeSession(existing=9)
    frame = _valid_frame(MAX_IMPORT_ROWS + 1)

    with pytest.raises(ImportAbortedError) as leve:
        run(import_from_excel(_xlsx(frame), session, _FakeFX(), replace=True))

    assert leve.value.unreadable_rows == MAX_IMPORT_ROWS + 1
    assert str(MAX_IMPORT_ROWS) in " ".join(leve.value.errors)
    # Ni comptage, ni sélection, ni purge : la base n'a pas été touchée.
    assert session.journal == [], session.journal


def test_le_plafond_de_l_import_est_EGAL_a_celui_de_la_restauration():
    """Deux chemins d'écriture vers la même table, une seule borne.

    Les deux constantes sont écrites séparément pour ne pas faire dépendre un
    service d'une route ; c'est ce test qui est la garantie, là où un import ne
    serait qu'un raccourci.
    """
    from app.routes.portfolio import MAX_BULK_ROWS
    from app.services.portfolio_import import MAX_IMPORT_ROWS

    assert MAX_IMPORT_ROWS == MAX_BULK_ROWS == 10_000
