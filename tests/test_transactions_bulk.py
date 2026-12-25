"""Tests de `POST /transactions/bulk` — la sauvegarde doit revenir intacte.

`CLAUDE.md` promettait que le dump JSON était « la forme exacte que
`POST /transactions` réavale ». Mesuré (`docs/phase0/phase0_portefeuille.md`
§2.7c), la promesse était approximative sur trois points :

```
champs de la sauvegarde   : 16
champs acceptés par POST  : 13
PERDUS à la restauration  : ['created_at', 'fx_rate_source', 'id']
```

plus un quatrième, structurel : le dump est un **tableau**, la création accepte
un **objet** — 500 lignes demandaient 500 appels.

Le plus vicieux des trois était `fx_rate_source`. Comme `fx_rate_to_eur` est
accepté en entrée, `_resolve_fx_rate` classait la ligne restaurée en
`"manual"` : le taux revenait juste, **sa provenance revenait fausse**. Une
provenance fausse ne se remarque pas, contrairement à une provenance absente.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Any

import pytest
from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy.sql import Delete, Select
from sqlalchemy.sql.elements import TextClause

from app.db.models import Transaction
from app.routes.portfolio import (
    MAX_BULK_ROWS,
    MAX_TRANSACTION_ID,
    TransactionRestoreIn,
    restore_transactions,
)


def run(coro: Any) -> Any:
    return asyncio.run(coro)


# Deux lignes RÉELLES du portefeuille, dans la forme exacte que
# `GET /transactions` sert — `id`, `created_at` et `fx_rate_source` compris.
_DUMP: list[dict[str, Any]] = [
    {
        "id": 5,
        "date": "2026-03-05",
        "transaction_type": "BUY",
        "ticker": "RIO",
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
        "created_at": "2026-05-28T15:49:19.511433+00:00",
    },
    {
        "id": 11,
        "date": "2026-04-16",
        "transaction_type": "DIVIDEND",
        "ticker": "RIO",
        "company": "Rio Tinto",
        "isin": "US7672041008",
        "quantity": None,
        "unit_price": None,
        "currency": "USD",
        "fees": 0,
        "net_cash_flow": 0.66,
        "fx_rate_to_eur": 0.8468000586296885,
        "fx_rate_source": "auto",
        "dividend_amount": 0.66,
        "notes": None,
        "created_at": "2026-05-28T15:49:19.511436+00:00",
    },
]


class _Existing:
    def __init__(self, tx_id: int) -> None:
        self.id = tx_id

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "ticker": "ANCIEN"}


class _Result:
    def __init__(self, rows: list[Any]) -> None:
        self._rows = rows

    def scalars(self) -> "_Result":
        return self

    def all(self) -> list[Any]:
        return self._rows


class _FakeSession:
    """Journalise l'ORDRE : c'est lui qui porte les garanties de cette route."""

    def __init__(self, existing: int = 0, sequence_works: bool = True) -> None:
        self.existing = existing
        self.rows = [_Existing(i + 1) for i in range(existing)]
        self.sequence_works = sequence_works
        self.journal: list[str] = []
        self.added: list[Transaction] = []
        self.sequence_value: int | None = None

    async def scalar(self, _stmt: Any) -> int:
        self.journal.append("count")
        return self.existing

    async def execute(self, stmt: Any, params: dict | None = None) -> _Result:
        if isinstance(stmt, TextClause):
            self.journal.append("setval")
            if not self.sequence_works:
                raise RuntimeError("ce moteur ne connaît pas les séquences")
            self.sequence_value = (params or {}).get("value")
            return _Result([])
        if isinstance(stmt, Delete):
            self.journal.append("delete")
            return _Result([])
        if isinstance(stmt, Select):
            self.journal.append("select")
            return _Result(self.rows)
        return _Result([])

    def add(self, obj: Transaction) -> None:
        self.journal.append("add")
        self.added.append(obj)

    async def flush(self) -> None:
        self.journal.append("flush")

    async def commit(self) -> None:
        self.journal.append("commit")

    async def rollback(self) -> None:
        self.journal.append("rollback")


class _FakeFX:
    def __init__(self, eurusd: float | None = 1.1636) -> None:
        self._eurusd = eurusd
        self.calls = 0

    async def get_eurusd_rate_at_date(self, _d: Any) -> tuple[float, str] | None:
        self.calls += 1
        return (self._eurusd, "auto_bce") if self._eurusd else None

    @staticmethod
    def usd_to_eur_rate(eurusd: float | None) -> float | None:
        return 1.0 / eurusd if eurusd else None


def _payload(dump: list[dict[str, Any]] | None = None) -> list[TransactionRestoreIn]:
    return [TransactionRestoreIn(**line) for line in (dump or _DUMP)]


# --- 1. l'aller-retour, champ par champ -------------------------------------


def test_the_dump_comes_back_with_its_id_its_date_and_its_provenance() -> None:
    """Les trois champs que la restauration perdait, sur une ligne réelle."""
    db = _FakeSession()

    report = run(restore_transactions(_payload(), replace=False, db=db, fx=_FakeFX()))

    assert report["restored"] == 2
    assert report["ids"] == [5, 11]
    restored = {tx.id: tx for tx in db.added}
    assert restored[5].fx_rate_source == "auto"
    assert restored[5].created_at == datetime.fromisoformat(
        "2026-05-28T15:49:19.511433+00:00"
    )
    assert restored[5].fx_rate_to_eur == 0.8594300551683779


def test_the_provenance_is_NOT_downgraded_to_manual() -> None:
    """Le défaut mesuré, isolé dans son propre test.

    `fx_rate_to_eur` étant fourni, `_resolve_fx_rate` rend `"manual"`. Sans la
    reprise explicite du champ du dump, une ligne dont le taux avait été
    résolu automatiquement reviendrait marquée comme saisie à la main — un
    chiffre juste sous une provenance fausse.
    """
    db = _FakeSession()

    run(restore_transactions(_payload(), replace=False, db=db, fx=_FakeFX()))

    assert {tx.fx_rate_source for tx in db.added} == {"auto"}


def test_a_hand_written_line_without_the_three_fields_still_restores() -> None:
    """Les trois champs restent OPTIONNELS : un fichier écrit à la main
    retombe sur le comportement de la création, id neuf compris."""
    minimal = {
        "date": "2026-03-05",
        "transaction_type": "BUY",
        "ticker": "RIO",
        "quantity": 1.0,
        "unit_price": 93.44,
        "currency": "USD",
        "fx_rate_to_eur": 0.86,
    }
    db = _FakeSession()

    report = run(restore_transactions(_payload([minimal]), replace=False, db=db, fx=_FakeFX()))

    assert report["ids"] == [None]
    assert report["sequence_reset_to"] is None
    assert db.added[0].fx_rate_source == "manual"


def test_the_restored_columns_are_exactly_the_table_columns() -> None:
    db = _FakeSession()

    run(restore_transactions(_payload(), replace=False, db=db, fx=_FakeFX()))

    written = {k for k, v in vars(db.added[0]).items() if not k.startswith("_")}
    assert written == {c.name for c in Transaction.__table__.columns}


# --- 2. la séquence, piège de la restauration fidèle ------------------------


def test_the_sequence_is_pushed_past_the_highest_restored_id() -> None:
    """Le défaut ne se voit pas à la restauration, mais à la création SUIVANTE.

    Insérer des `id` explicites ne fait pas avancer la séquence Postgres : la
    prochaine création automatique reprendrait à 1 et heurterait une clé déjà
    prise, loin de sa cause.
    """
    db = _FakeSession()

    report = run(restore_transactions(_payload(), replace=False, db=db, fx=_FakeFX()))

    assert report["sequence_reset_to"] == 11
    assert db.sequence_value == 11
    assert db.journal.index("flush") < db.journal.index("setval")


def test_an_engine_without_sequences_still_restores_and_says_so() -> None:
    """La restauration reste bonne ; c'est la création suivante qui est
    exposée, et le champ le dit plutôt que de le taire."""
    db = _FakeSession(sequence_works=False)

    report = run(restore_transactions(_payload(), replace=False, db=db, fx=_FakeFX()))

    assert report["restored"] == 2
    assert report["sequence_reset_to"] is None
    assert "commit" in db.journal


# --- 3. la cible non vide ----------------------------------------------------


def test_restoring_onto_a_populated_table_is_refused_with_409() -> None:
    db = _FakeSession(existing=15)

    with pytest.raises(HTTPException) as caught:
        run(restore_transactions(_payload(), replace=False, db=db, fx=_FakeFX()))

    assert caught.value.status_code == 409
    assert "replace=true" in caught.value.detail
    assert "delete" not in db.journal and "commit" not in db.journal


def test_replace_hands_back_what_it_overwrote() -> None:
    """Même contrat que `/import` : une destruction dont on ne récupère pas la
    matière est irréversible."""
    db = _FakeSession(existing=3)

    report = run(restore_transactions(_payload(), replace=True, db=db, fx=_FakeFX()))

    assert report["replaced_count"] == 3
    assert [r["id"] for r in report["replaced"]] == [1, 2, 3]
    assert db.journal.index("select") < db.journal.index("delete")


# --- 4. tout ou rien ---------------------------------------------------------


def test_one_invalid_line_fails_the_whole_body_before_any_write() -> None:
    """Une restauration à moitié faite serait pire que pas de restauration :
    on ne saurait plus ce qui manque."""
    corrompu = dict(_DUMP[0], currency="XYZ")

    with pytest.raises(ValidationError):
        _payload([_DUMP[0], corrompu, _DUMP[1]])


def test_an_empty_body_is_refused() -> None:
    db = _FakeSession()

    with pytest.raises(HTTPException) as caught:
        run(restore_transactions([], replace=False, db=db, fx=_FakeFX()))

    assert caught.value.status_code == 422
    assert db.journal == []


def test_over_the_ceiling_is_refused_before_building_anything() -> None:
    db = _FakeSession()
    trop = _payload() * (MAX_BULK_ROWS // 2 + 1)

    with pytest.raises(HTTPException) as caught:
        run(restore_transactions(trop, replace=False, db=db, fx=_FakeFX()))

    assert caught.value.status_code == 422
    assert str(MAX_BULK_ROWS) in caught.value.detail
    assert db.journal == []


# --- 5. l'ordre est la garantie ---------------------------------------------


def test_the_fx_is_resolved_BEFORE_the_purge() -> None:
    """Sans cet ordre, un 503 sur la douzième ligne laisserait une table vidée
    et rien pour la remplir. C'est la leçon de `/import` (PR #58), appliquée
    avant d'en avoir eu besoin plutôt qu'après.
    """
    sans_taux = dict(_DUMP[0])
    sans_taux.pop("fx_rate_to_eur")
    db = _FakeSession(existing=15)

    with pytest.raises(HTTPException) as caught:
        run(
            restore_transactions(
                _payload([sans_taux]), replace=True, db=db, fx=_FakeFX(eurusd=None)
            )
        )

    assert caught.value.status_code == 503
    assert "delete" not in db.journal, "la purge ne doit pas avoir eu lieu"
    assert "commit" not in db.journal


def test_a_eur_only_dump_never_touches_the_fx_source() -> None:
    eur = dict(_DUMP[0], currency="EUR", fx_rate_to_eur=1.0, isin="DE000A0WMPJ6")
    fx = _FakeFX()
    db = _FakeSession()

    run(restore_transactions(_payload([eur]), replace=False, db=db, fx=fx))

    assert fx.calls == 0


# --- 6. D253 (F62) : `id` borné par la COLONNE, pas seulement par zéro -------


def test_un_id_au_dela_de_la_colonne_INTEGER_est_refuse() -> None:
    """`id` était borné par le bas et par rien en haut.

    `transactions.id` est un `INTEGER` Postgres — mesuré sur
    `Transaction.__table__.c.id` — donc 2 147 483 647 au maximum. Un `id` plus
    grand passait toutes les gardes du modèle et n'échouait qu'à l'écriture,
    APRÈS la purge de `replace=true`.
    """
    for valeur in (MAX_TRANSACTION_ID + 1, 9_223_372_036_854_775_807):
        with pytest.raises(ValidationError):
            TransactionRestoreIn(**{**_DUMP[0], "id": valeur})


def test_un_id_EGAL_au_maximum_de_la_colonne_est_refuse_lui_aussi() -> None:
    """La borne est STRICTE, et c'est la conséquence qui le décide.

    Un `id` égal au maximum est stockable. Mais la route recale ensuite la
    séquence dessus (`sequence_reset_to`), et le `nextval` suivant dépasse la
    colonne : c'est la transaction d'APRÈS qui échoue, définitivement, loin de
    sa cause. Même piège que le `setval` que la restauration documente déjà,
    poussé d'un cran.
    """
    with pytest.raises(ValidationError):
        TransactionRestoreIn(**{**_DUMP[0], "id": MAX_TRANSACTION_ID})

    # Et la valeur juste en dessous passe : la borne n'est pas un refus large.
    assert TransactionRestoreIn(**{**_DUMP[0], "id": MAX_TRANSACTION_ID - 1}).id == (
        MAX_TRANSACTION_ID - 1
    )


def test_les_deux_lignes_REELLES_du_dump_passent_la_nouvelle_borne() -> None:
    """La première question d'une garde neuve est ce qu'elle casse.

    Une seule ligne réelle rejetée rendrait la sauvegarde irrécupérable, sur la
    seule table non reconstructible du dépôt.
    """
    lignes = _payload()
    assert [l.id for l in lignes] == [5, 11]


def test_SQLite_ne_reproduit_PAS_la_contrainte_que_cette_borne_garde() -> None:
    """Le moteur des tests accepte ce que Postgres refuse — donc aucun test ne
    peut faire échouer la production par ce chemin, et la borne est la SEULE
    garde. Ce test ne vérifie pas un comportement : il épingle la mesure qui
    justifie que la borne soit écrite dans le modèle plutôt que laissée à la
    base.
    """
    colonne = Transaction.__table__.c.id
    assert type(colonne.type).__name__ == "Integer", type(colonne.type).__name__
    # 2^31 - 1 : le maximum d'un INTEGER signé, et la borne en dérive.
    assert MAX_TRANSACTION_ID == 2**31 - 1
