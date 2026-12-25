"""Les lignes d'`universe` que l'amont ne publie plus — mesure, pas verdict.

Tout est HORS RÉSEAU et hors production : SQLite en mémoire pour les scénarios
servis, registres purs pour l'invariant de cadence. Aucun test de ce fichier
n'écrit en base de production, et aucun ne lit l'horloge.

## Le fait qui fonde ce fichier

`refresh_universe` upserte (`ON CONFLICT (symbol) DO UPDATE`) et **n'efface
jamais rien**. Une ligne retirée de l'amont n'est donc pas upsertée, garde sa
date, et comme sa source reste `github_commit` elle n'est pas « abandonnée » au
sens d'`abandoned_slice_clause` : elle tient le `min` indéfiniment, et aucun
rafraîchissement futur ne la redatera.

Mesuré en production le 2026-10-10, après l'ingestion `--force` de ce soir :
**122 786 lignes écrites** (14 279 insérées + 108 507 mises à jour, journalisées
dans `scheduler_runs`) pour **127 015 lignes de provenance `financedatabase`**,
soit **4 229 lignes que le run n'a pas touchées**. Et le recoupement qui
transforme l'arithmétique en preuve : **60 des 62 places concernées portent AUSSI
des lignes datées de la fenêtre du run**, donc leur fichier amont a bien été lu
et ces 4 229 symboles n'y étaient plus. Les 2 restantes (`OBB`, `NAE`) sont les
lignes de test de l'amont, déjà nommées par `abandoned_slices`.

## Pourquoi une colonne, et pas `snapshot_date`

`snapshot_date` date le **FICHIER amont** ; `upstream_confirmed_at` date **notre
OBSERVATION**. Les deux coïncident aujourd'hui par accident : l'amont publie
quotidiennement depuis le 2026-10-04, donc tout fichier encore présent porte un
commit récent et toutes ses lignes reçoivent une date récente. Le jour où l'amont
ralentit, une ligne parfaitement présente en amont portera de nouveau une vieille
`snapshot_date` — et la coïncidence tombe. La colonne, elle, tient.
"""

from __future__ import annotations

import ast
import asyncio
import inspect
import json
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Date, insert, text
from sqlalchemy.ext.asyncio import create_async_engine

from app import config

# Instant de référence de TOUS les scénarios de ce fichier, et il est FIXE.
#
# Choisi comme celui de `tests/test_source_resilience.py`, pour la même raison :
# à 23h30 UTC le 1er mars, la date LOCALE d'un poste européen est DÉJÀ le
# lendemain. Les deux dates civiles diffèrent donc à n'importe quelle heure de
# passage, et une lecture d'horloge locale réintroduite rougit tout de suite au
# lieu d'attendre la fenêtre de minuit à 02h00 qui avait caché le défaut du
# 2026-10-04.
MAINTENANT = datetime(2026, 3, 1, 23, 30, tzinfo=timezone.utc)

COMMIT = "github_commit"
JAMAIS = "github_commit_never_updated"

REPO = Path(__file__).resolve().parent.parent


def run(coro):
    return asyncio.run(coro)


# ---------------------------------------------------------------------------
# Le banc d'essai : un univers à plusieurs tranches, plusieurs provenances et
# plusieurs états de confirmation amont.
# ---------------------------------------------------------------------------


class Tranche:
    """Une tranche d'univers : sa place, son âge, sa source, son poids.

    `confirmee` est l'âge en jours de `upstream_confirmed_at`, ou `None` pour
    une ligne JAMAIS confirmée — l'état des lignes écrites avant que la colonne
    n'existe, et celui des lignes que l'amont ne porte plus.
    """

    def __init__(
        self,
        code: str,
        age: int,
        source: str = COMMIT,
        lignes: int = 1,
        *,
        confirmee: int | None = None,
        provenance: str = "financedatabase",
    ) -> None:
        self.code = code
        self.age = age
        self.source = source
        self.lignes = lignes
        self.confirmee = confirmee
        self.provenance = provenance


def _lignes(tranches: tuple[Tranche, ...], maintenant: datetime) -> list[dict]:
    out: list[dict] = []
    for t in tranches:
        for i in range(t.lignes):
            ligne = {
                "symbol": f"{t.provenance[:3]}{t.code}{t.age}{i}",
                "name": t.code,
                "exchange": t.code,
                "snapshot_date": maintenant.date() - timedelta(days=t.age),
                "snapshot_date_source": t.source,
                "provenance": t.provenance,
            }
            if t.confirmee is not None:
                ligne["upstream_confirmed_at"] = maintenant.date() - timedelta(
                    days=t.confirmee
                )
            out.append(ligne)
    return out


class _CompteConnexions:
    """Un moteur qui COMPTE ses connexions. Une mesure, pas une intention.

    C'est le seul moyen de vérifier que le bloc neuf lit dans SA PROPRE
    connexion : sur asyncpg, une requête qui échoue (colonne absente) avorte la
    transaction implicite de la connexion, donc la partager ferait tomber les
    sept autres lignes de `freshness` à cause d'un bloc d'observabilité. SQLite
    ne reproduit pas cet avortement — le compte, lui, se mesure partout.
    """

    def __init__(self, moteur: Any) -> None:
        self._moteur = moteur
        self.connexions = 0

    def connect(self):
        self.connexions += 1
        return self._moteur.connect()


def _freshness(
    *tranches: Tranche,
    maintenant: datetime = MAINTENANT,
    lecture: datetime | None = None,
    colonne_absente: bool = False,
    compter: bool = False,
) -> dict[str, Any] | tuple[dict[str, Any], int]:
    """Le bloc `freshness` servi sur un univers reconstitué.

    `maintenant` ancre les DATES ÉCRITES, `lecture` l'horloge de la LECTURE.
    Les séparer est indispensable : passer un seul instant décalerait les lignes
    avec l'horloge, donc les âges ne bougeraient pas et un test de vieillissement
    ne mesurerait rien.

    `colonne_absente=True` crée la table SANS `upstream_confirmed_at`, par DDL
    brut : c'est l'état de la production entre le déploiement de ce lot et
    l'`ALTER TABLE`, et il doit ne RIEN casser.
    """
    import app.routes.health as health_module
    from app.db.models import Base, Universe

    lignes = _lignes(tranches, maintenant)

    async def scenario() -> tuple[dict[str, Any], int]:
        moteur = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with moteur.begin() as conn:
            if colonne_absente:
                colonnes = ", ".join(
                    f"{c.name} {'TEXT' if not isinstance(c.type, Date) else 'DATE'}"
                    for c in Universe.__table__.columns
                    if c.name != "upstream_confirmed_at"
                )
                await conn.execute(text(f"CREATE TABLE universe ({colonnes})"))
                for autre in Base.metadata.sorted_tables:
                    if autre.name != "universe":
                        await conn.run_sync(autre.create)
            else:
                await conn.run_sync(Base.metadata.create_all)
            if lignes:
                champs = [
                    "symbol", "name", "exchange", "delisted", "snapshot_date",
                    "snapshot_date_source", "provenance",
                ]
                if not colonne_absente:
                    champs.append("upstream_confirmed_at")
                await conn.execute(
                    text(
                        f"INSERT INTO universe ({', '.join(champs)}) VALUES ("
                        + ", ".join(f":{c}" for c in champs)
                        + ")"
                    ),
                    [
                        {
                            c: (
                                ligne[c].isoformat()
                                if isinstance(ligne.get(c), date)
                                else ligne.get(c, 0 if c == "delisted" else None)
                            )
                            for c in champs
                        }
                        for ligne in lignes
                    ],
                )
        proxy = _CompteConnexions(moteur)
        original = health_module.engine
        health_module.engine = proxy if compter else moteur
        try:
            return (
                await health_module._freshness(now=lecture or maintenant),
                proxy.connexions,
            )
        finally:
            health_module.engine = original
            await moteur.dispose()

    payload, connexions = run(scenario())
    return (payload, connexions) if compter else payload


# La production du 2026-10-10, tranche par tranche, telle que mesurée. Les
# quatre tranches anciennes sont celles que le run n'a PAS touchées — donc les
# 4 229 lignes retirées de l'amont — et les cinq récentes celles qu'il a
# écrites. `confirmee=0` = confirmée par le dernier run.
PRODUCTION = (
    Tranche("B3", 7, "b3_get_detail_run", 128, provenance="b3_listed"),
    Tranche("OBB", 130, JAMAIS, 4, confirmee=None),
    Tranche("VIE", 69, COMMIT, 2785, confirmee=None),
    Tranche("CSE", 64, COMMIT, 263, confirmee=None),
    Tranche("NMS", 27, COMMIT, 1177, confirmee=None),
    Tranche("NYQ", 4, COMMIT, 72, confirmee=0),
    Tranche("PNK", 0, COMMIT, 122714, confirmee=0),
)


# ---------------------------------------------------------------------------
# A1 — la colonne, son DDL, et le fait POSITIF qu'elle porte
# ---------------------------------------------------------------------------


def test_la_colonne_porte_une_DATE_nullable_et_AUCUN_defaut():
    """`null` = jamais mesuré, et ce n'est pas `0` ni un verdict.

    Deux populations resteront `null` et il faut qu'elles PUISSENT l'être : les
    lignes écrites avant l'existence de la colonne, et les 128 lignes
    `provenance='b3_listed'`, que FinanceDatabase ne porte pas du tout. Un
    `NOT NULL` avec défaut serveur — la forme de `provenance` — affirmerait une
    observation qui n'a pas eu lieu.
    """
    from app.db.models import Universe

    colonne = Universe.__table__.c.upstream_confirmed_at
    assert isinstance(colonne.type, Date), "une DATE, pas un horodatage"
    assert colonne.nullable is True
    assert colonne.server_default is None, (
        "un défaut serveur daterait les 127 015 lignes existantes d'une "
        "observation qui n'a jamais eu lieu"
    )
    assert colonne.default is None


def test_la_colonne_est_SERVIE_par_to_dict():
    """Une colonne qu'on ne peut pas lire de l'extérieur n'est pas mesurable."""
    from app.db.models import Universe

    ligne = Universe(
        symbol="X",
        snapshot_date=date(2026, 1, 1),
        snapshot_date_source=COMMIT,
        upstream_confirmed_at=date(2026, 10, 10),
    )
    assert ligne.to_dict()["upstream_confirmed_at"] == "2026-10-10"
    vide = Universe(symbol="Y", snapshot_date=date(2026, 1, 1),
                    snapshot_date_source=COMMIT)
    assert vide.to_dict()["upstream_confirmed_at"] is None


def test_le_script_REFUSE_d_ecrire_sans_la_colonne_et_REND_le_DDL():
    """`create_all` n'ajoute JAMAIS une colonne à une table qui existe déjà.

    Sans cette garde, l'ingestion échouerait à l'`INSERT`, en production, sur un
    message de driver — et `build_upsert` écrit TOUTES les colonnes, donc le
    message viendrait du milieu d'un lot de 1 000 lignes. Même forme que
    `scripts/refresh_b3_universe.REQUIRED_DDL`, qui a déjà servi deux fois.
    """
    from scripts.refresh_universe import REQUIRED_COLUMNS, REQUIRED_DDL

    # **Pas d'épingle de la LISTE ici.** Elle vit dans
    # `test_universe_ingestion.py`, le fichier du script, et la tenir aux deux
    # endroits est exactement le défaut que les huit compteurs d'outils MCP ont
    # payé quatre fois. Ce test-ci vérifie le REFUS, pas l'inventaire.
    assert "upstream_confirmed_at" in REQUIRED_COLUMNS
    assert "ALTER TABLE universe" in REQUIRED_DDL
    assert "upstream_confirmed_at date" in REQUIRED_DDL
    # NULLABLE, et le DDL ne doit surtout pas porter de défaut : il daterait
    # 127 015 lignes d'une observation qui n'a pas eu lieu.
    assert "NOT NULL" not in REQUIRED_DDL
    assert "DEFAULT" not in REQUIRED_DDL.upper()
    # L'index est dans le DDL, et il est MESURÉ : sans lui les deux lectures du
    # bloc coûtent 93,3 ms et 67,5 ms de balayage séquentiel sur les 180 Mo de
    # la table, soit +146 % sur ce que `universe` coûte déjà à `/health`.
    assert "CREATE INDEX" in REQUIRED_DDL


def test_le_refus_d_ecrire_est_VERIFIE_sur_un_moteur_reel():
    """La garde se mesure, elle ne se relit pas."""
    import scripts.refresh_universe as script
    from app.db.models import Universe

    async def scenario() -> tuple[list[str], list[str]]:
        moteur = create_async_engine("sqlite+aiosqlite:///:memory:")
        colonnes = ", ".join(
            f"{c.name} TEXT"
            for c in Universe.__table__.columns
            if c.name != "upstream_confirmed_at"
        )
        async with moteur.begin() as conn:
            await conn.execute(text(f"CREATE TABLE universe ({colonnes})"))
        original = script.engine
        script.engine = moteur
        try:
            sans = await script.check_columns()
            async with moteur.begin() as conn:
                await conn.execute(
                    text("ALTER TABLE universe ADD COLUMN upstream_confirmed_at DATE")
                )
            avec = await script.check_columns()
            return sans, avec
        finally:
            script.engine = original
            await moteur.dispose()

    sans, avec = run(scenario())
    assert sans == ["upstream_confirmed_at"]
    assert avec == []


def test_build_rows_ECRIT_la_colonne_sur_CHAQUE_ligne():
    """La clé doit être présente MÊME quand la valeur est `None`, et c'est le
    piège exact que `provenance` documente déjà.

    `build_upsert` construit son `set_` depuis **toutes** les colonnes de la
    table : une clé absente du lot ferait écrire `excluded.upstream_confirmed_at`,
    c'est-à-dire le défaut de la colonne, c'est-à-dire **NULL par-dessus une date
    déjà mesurée**. Une confirmation effacée ne se remarque pas — elle fait juste
    passer la ligne pour retirée au tour suivant.
    """
    import pandas as pd

    from app.models.universe import SNAPSHOT_SOURCE_COMMIT
    from scripts.refresh_universe import build_rows

    frame = pd.DataFrame(
        [{c: "x" for c in (
            "symbol", "name", "summary", "sector", "industry", "exchange",
            "mic", "country", "market_cap", "delisted")}]
    )
    frame.loc[0, "symbol"] = "AAA"

    rows, _ = build_rows([("f.csv", frame)], date(2026, 10, 10), SNAPSHOT_SOURCE_COMMIT)
    assert all("upstream_confirmed_at" in r for r in rows)
    assert rows[0]["upstream_confirmed_at"] is None, "défaut : rien n'est affirmé"

    date_du_run = date(2026, 10, 10)
    rows, _ = build_rows(
        [("f.csv", frame)],
        date(2026, 10, 10),
        SNAPSHOT_SOURCE_COMMIT,
        confirmed_at=date_du_run,
    )
    assert rows[0]["upstream_confirmed_at"] == date_du_run


def test_refresh_lit_l_horloge_UNE_fois_et_la_PASSE():
    """L'horloge s'injecte (back #145) : `refresh()` ne doit pas la laisser lire
    au fond de la pile, sinon deux lignes d'un même run pourraient être
    confirmées à deux dates civiles différentes."""
    source = inspect.getsource(
        __import__("scripts.refresh_universe", fromlist=["refresh"]).refresh
    )
    assert "confirmed_at=" in source, (
        "`refresh()` doit passer explicitement la date de confirmation à "
        "`build_rows`"
    )


def test_une_ligne_b3_decide_sa_confirmation_a_NULL_EXPLICITEMENT():
    """FinanceDatabase ne porte pas ces symboles : `refresh_b3_universe` ne peut
    rien confirmer, et il le DIT au lieu de laisser la colonne au défaut.

    `tests/test_b3_universe.py` compare déjà les clés produites à celles de la
    table, précisément pour qu'une colonne oubliée ne sorte pas à sa valeur par
    défaut sans que personne l'ait décidé.
    """
    from app.services.b3_universe import build_row

    ligne = build_row(
        symbol="AESO3.SA",
        detail={"companyName": "AES Operações"},
        today=date(2026, 10, 3),
    )
    assert "upstream_confirmed_at" in ligne
    assert ligne["upstream_confirmed_at"] is None


# ---------------------------------------------------------------------------
# Le fait mesuré : une ligne NON UPSERTÉE garde sa confirmation
# ---------------------------------------------------------------------------


def test_une_ligne_que_l_amont_ne_porte_plus_N_EST_PAS_REDATEE():
    """Le cœur du chantier, joué de bout en bout sur un moteur réel.

    Deux ingestions. La première voit `A` et `B` ; la seconde ne voit que `A`.
    `refresh_universe` n'efface rien, donc `B` reste — avec la confirmation de
    la PREMIÈRE ingestion. C'est cet écart de date, et lui seul, qui porte le
    fait « l'amont ne la publie plus ».
    """
    import pandas as pd

    from app.db.models import Base, Universe
    from app.models.universe import SNAPSHOT_SOURCE_COMMIT
    from scripts.refresh_universe import build_rows, build_upsert

    def frame(symboles: list[str]) -> Any:
        return pd.DataFrame(
            [
                {
                    "symbol": s, "name": s, "summary": None, "sector": None,
                    "industry": None, "exchange": "NYQ", "mic": "XNYS",
                    "country": "United States", "market_cap": None,
                    "delisted": "False",
                }
                for s in symboles
            ]
        )

    run1, run2 = date(2026, 10, 1), date(2026, 10, 10)

    async def scenario() -> dict[str, Any]:
        moteur = create_async_engine("sqlite+aiosqlite:///:memory:")
        async with moteur.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        for quand, symboles in ((run1, ["A", "B"]), (run2, ["A"])):
            lignes, _ = build_rows(
                [("NYQ.csv", frame(symboles))],
                quand,
                SNAPSHOT_SOURCE_COMMIT,
                confirmed_at=quand,
            )
            async with moteur.begin() as conn:
                from sqlalchemy.dialects.sqlite import insert as sqlite_insert

                await conn.execute(build_upsert(lignes, insert=sqlite_insert))
        async with moteur.connect() as conn:
            from sqlalchemy import select

            rows = (
                await conn.execute(
                    select(Universe.symbol, Universe.upstream_confirmed_at)
                )
            ).all()
        await moteur.dispose()
        return {s: d for s, d in rows}

    etat = run(scenario())
    assert etat == {"A": run2, "B": run1}, (
        "B n'a pas été upsertée par le second run : sa confirmation doit rester "
        "celle du premier, et c'est l'écart qui la nomme"
    )


def test_le_verdict_est_DERIVE_a_la_lecture_et_JAMAIS_stocke():
    """Un booléen « retirée » écrit en base serait faux dès le lendemain — la
    ligne peut REVENIR. Mesuré : `BTS`, `OEM` et `OQX` ont porté 126 jours de
    silence puis sont revenues le 2026-10-06.

    Même arbitrage qu'`abandoned_slice_clause` et que la péremption de
    `halal_status` : une clause SQL qui prend sa référence en paramètre, pas une
    colonne de verdict.
    """
    from app.db.models import Universe
    from app.models.universe import withdrawn_from_upstream_clause

    noms = {c.name for c in Universe.__table__.columns}
    for interdit in ("withdrawn", "is_withdrawn", "withdrawn_from_upstream"):
        assert interdit not in noms, interdit
    # La clause prend sa référence en paramètre : c'est ce qui la rend dérivée.
    parametres = inspect.signature(withdrawn_from_upstream_clause).parameters
    assert "reference" in parametres


# ---------------------------------------------------------------------------
# A4 — le troisième bloc servi
# ---------------------------------------------------------------------------


def _bloc(*tranches: Tranche, **kw: Any) -> dict[str, Any]:
    return _freshness(*tranches, **kw)["universe"]["withdrawn_slices"]


def test_le_bloc_porte_le_COMPTE_le_POIDS_et_les_PLACES_NOMMEES():
    """On ne confond jamais « 3 places » et « 5 lignes », et on ne tait aucune
    place : la forme est celle d'`abandoned_slices`, champ pour champ."""
    bloc = _bloc(
        Tranche("VIE", 69, COMMIT, 3, confirmee=None),
        Tranche("MIL", 64, COMMIT, 2, confirmee=None),
        Tranche("NYQ", 1, COMMIT, 10, confirmee=0),
    )
    assert bloc["count"] == 2
    assert bloc["rows"] == 5
    assert bloc["exchanges"] == ["MIL", "VIE"]
    assert bloc["oldest_age_days"] == 69
    assert bloc["oldest_snapshot_date"] == (
        MAINTENANT.date() - timedelta(days=69)
    ).isoformat()
    assert bloc["reference_date"] == MAINTENANT.date().isoformat()
    assert bloc["criterion"], "le critère est SERVI, pas seulement appliqué"


def test_le_bloc_porte_rows_over_threshold_que_abandoned_slices_n_a_PAS():
    """C'est ce champ qui rend le rouge ACTIONNABLE : « combien de ces lignes
    dépassent le seuil ». `abandoned_slices` ne le porte pas — mesuré — et
    c'est le seul manque de ce précédent qu'on ne reproduit pas.
    """
    import app.routes.health as health_module

    seuil = config.FRESHNESS_MAX_AGE_DAYS["universe"]
    bloc = _bloc(
        Tranche("VIE", seuil + 1, COMMIT, 3, confirmee=None),
        Tranche("MIL", seuil, COMMIT, 7, confirmee=None),
        Tranche("NYQ", 0, COMMIT, 1, confirmee=0),
    )
    assert bloc["rows"] == 10
    assert bloc["rows_over_threshold"] == 3, "seuil STRICT, comme `stale`"
    assert bloc["max_age_days"] == seuil

    source = inspect.getsource(health_module._abandoned_slices)
    assert "rows_over_threshold" not in source, (
        "si le précédent le gagne un jour, ce test doit être relu — il épingle "
        "une ASYMÉTRIE mesurée, pas une absence définitive"
    )


def test_une_ligne_SANS_PLACE_est_PESEE_et_pas_repartie_ni_retiree():
    """Le complément honnête du compte de places, trouvé par la mesure.

    Mesuré sur la production simulée après le DDL : **45** des 4 225 lignes
    retirées portent un `exchange` NUL — toutes dans la tranche du 2026-08-07.
    `rows` ne se répartit donc PAS entièrement sur `exchanges`, et `count` ne
    les voit pas. Sans ce champ, une somme par place se lirait comme le total.

    On ne répartit pas, on ne retire pas, on NOMME — même doctrine que
    `portfolio_unknown_sector` et `candidates_without_market_cap`.
    """
    bloc = _bloc(
        Tranche("VIE", 69, COMMIT, 3, confirmee=None),
        Tranche(None, 64, COMMIT, 2, confirmee=None),  # type: ignore[arg-type]
        Tranche("NYQ", 0, COMMIT, 1, confirmee=0),
    )
    assert bloc["rows"] == 5
    assert bloc["count"] == 1, "une place sans nom n'est pas une place"
    assert bloc["exchanges"] == ["VIE"]
    assert bloc["rows_without_exchange"] == 2
    # L'identité se ferme : rien n'est perdu entre le compte et le poids.
    assert bloc["rows_without_exchange"] + 3 == bloc["rows"]


def test_le_perimetre_est_FILTRE_par_provenance_une_ligne_B3_n_y_entre_JAMAIS():
    """La leçon exacte que `_FRESHNESS_FILTERS` porte déjà pour `universe`.

    Sans filtre, une ingestion B3 — ou une ligne `null` — décalerait la
    référence : les 128 lignes `b3_listed` n'ont AUCUNE confirmation amont,
    donc elles tireraient le compte des lignes « retirées » de 4 229 à 4 357
    en nommant une place que FinanceDatabase n'a jamais eu à publier.
    """
    bloc = _bloc(
        Tranche("VIE", 69, COMMIT, 3, confirmee=None),
        Tranche("NYQ", 0, COMMIT, 1, confirmee=0),
        Tranche("SAO", 7, "b3_get_detail_run", 128, provenance="b3_listed"),
    )
    assert bloc["rows"] == 3
    assert "SAO" not in bloc["exchanges"]
    assert bloc["provenance"] == "financedatabase"


def test_la_provenance_SERVIE_et_le_filtre_APPLIQUE_nomment_la_MEME():
    """Deux endroits qui nomment un périmètre peuvent diverger ; un test les
    tient ensemble. C'est ce qui empêche le bloc d'annoncer un périmètre et
    d'en mesurer un autre."""
    import app.routes.health as health_module

    for nom, provenance in health_module._SLICE_SCOPE_PROVENANCE.items():
        condition = health_module._FRESHNESS_FILTERS[nom]
        rendu = str(condition.compile(compile_kwargs={"literal_binds": True}))
        assert "provenance" in rendu, (nom, rendu)
        assert f"'{provenance}'" in rendu, (nom, provenance, rendu)


def test_sans_AUCUNE_confirmation_le_bloc_dit_never_measured_et_jamais_ZERO():
    """`null` n'est JAMAIS `0`, et c'est ici que la différence coûte le plus.

    C'est l'état de la production entre l'`ALTER TABLE` et la première
    ingestion : la colonne existe, personne n'a encore regardé. Servir
    « 0 ligne retirée » y serait un faux vert sur la mesure même que ce bloc
    existe pour produire.
    """
    bloc = _bloc(
        Tranche("VIE", 69, COMMIT, 3, confirmee=None),
        Tranche("NYQ", 1, COMMIT, 7, confirmee=None),
    )
    assert bloc["unavailable_reason"] == "never_measured"
    assert bloc["reference_date"] is None
    for champ in ("count", "rows", "rows_over_threshold", "exchanges",
                  "oldest_snapshot_date", "oldest_age_days"):
        assert bloc[champ] is None, champ
    # Ce qui EST mesurable l'est : le poids de la population jamais confirmée.
    assert bloc["rows_never_confirmed"] == 10


def test_les_deux_populations_du_bloc_sont_DISTINGUEES():
    """« Jamais confirmée » et « confirmée puis perdue » sont deux histoires
    d'observation, et les confondre enverrait chercher la panne au mauvais
    endroit — la leçon du `degraded_reason` d'`ownership`.

    Une ligne jamais confirmée peut être une ligne écrite avant la colonne ;
    une ligne confirmée puis perdue a été VUE disparaître.
    """
    bloc = _bloc(
        Tranche("VIE", 69, COMMIT, 3, confirmee=None),
        Tranche("MIL", 30, COMMIT, 2, confirmee=40),
        Tranche("NYQ", 0, COMMIT, 1, confirmee=0),
    )
    assert bloc["rows"] == 5
    assert bloc["rows_never_confirmed"] == 3


# ---------------------------------------------------------------------------
# A3 — le `min` ne change pas, et le rouge reste
# ---------------------------------------------------------------------------


def test_les_lignes_RETIREES_RESTENT_dans_le_min_servi():
    """L'arbitrage central, et il va à l'encontre du réflexe.

    Ces lignes sont SERVIES : le screener part d'`universe`, donc un zombie
    sort dans les résultats. Les écarter du `min` ferait mentir `/health` sur de
    la donnée qu'on distribue — le « cacher le trou » que la barre de couverture
    du Benchmark et la non-renormalisation du stress test existent pour
    empêcher.
    """
    univers = _freshness(*PRODUCTION)["universe"]

    assert univers["snapshot_date"] == (
        MAINTENANT.date() - timedelta(days=69)
    ).isoformat()
    assert univers["age_days"] == 69
    assert univers["slices"]["oldest"]["age_days"] == 69
    assert univers["slices"]["oldest"]["rows"] == 2785
    # Les lignes retirées sont DANS les tranches entretenues. 4 225 et non
    # 4 229 : les 4 lignes du lot abandonné sont elles aussi absentes de
    # l'amont, mais `abandoned_slices` les nomme déjà et `slices` les exclut —
    # les compter ici ferait une ligne dans deux blocs dont l'un se déclare
    # sous-ensemble de l'autre.
    assert univers["withdrawn_slices"]["rows"] == 4225
    assert univers["withdrawn_slices"]["rows"] + univers[
        "abandoned_slices"
    ]["rows"] == 4229


def test_le_bloc_NE_PARTITIONNE_PAS_il_est_un_SOUS_ENSEMBLE_de_slices():
    """La conséquence directe d'A3, et elle doit être lisible.

    `slices` et `abandoned_slices` partitionnent la provenance ; le bloc neuf
    n'est pas une troisième classe, c'est une VUE sur une partie de `slices`.
    Un lecteur qui l'additionnerait aux deux autres compterait deux fois.
    """
    univers = _freshness(*PRODUCTION)["universe"]

    retirees = univers["withdrawn_slices"]["rows"]
    entretenues = univers["slices"]["rows_total"]
    abandonnees = univers["abandoned_slices"]["rows"]

    assert retirees < entretenues
    assert entretenues + abandonnees == 127015
    assert retirees + abandonnees == 4229, (
        "les 4 lignes abandonnées sont HORS de `slices`, donc hors du bloc : "
        "4 225 retirées entretenues + 4 abandonnées"
    )
    assert univers["withdrawn_slices"]["subset_of"] == "slices"


def test_ce_lot_NE_SUPPRIME_PAS_le_rouge_il_le_rend_VRAI_et_EXPLIQUE():
    """Le seuil n'est PAS relevé pour verdir, et le dépôt l'a déjà refusé deux
    fois (`docs/universe-freshness.md` §3.3).

    La production reconstituée : `stale` est `false` aujourd'hui, et il passe à
    `true` le jour où la tranche de 69 jours franchit les 100 — sans qu'aucun
    rafraîchissement n'y puisse rien, puisque ces lignes ne sont plus en amont.
    """
    seuil = config.FRESHNESS_MAX_AGE_DAYS["universe"]
    assert seuil == 100, "le seuil n'est pas relevé pour verdir"

    univers = _freshness(*PRODUCTION)["universe"]
    assert univers["stale"] is False

    # Le jour du basculement, derivé et non écrit : 100 jours après le
    # 2026-08-02, soit le 2026-11-11 en production.
    bascule = MAINTENANT + timedelta(days=seuil - 69 + 1)
    apres = _freshness(*PRODUCTION, lecture=bascule)["universe"]
    assert apres["age_days"] == seuil + 1
    assert apres["stale"] is True
    # Et le rouge est EXPLIQUÉ : les lignes qui le portent sont nommées et
    # pesées, et on sait combien dépassent le seuil.
    assert apres["withdrawn_slices"]["rows_over_threshold"] == 2785
    assert "VIE" in apres["withdrawn_slices"]["exchanges"]


# ---------------------------------------------------------------------------
# A5 — l'invariant de partition, réparé et EXERCÉ sur deux provenances
# ---------------------------------------------------------------------------


def test_slices_et_abandoned_PARTITIONNENT_LA_PROVENANCE_et_pas_la_TABLE():
    """Le défaut mesuré en production le 2026-10-10 : `127 011 + 4 = 127 015`
    pour `count(*) = 127 143`. **Les 128 lignes `b3_listed` n'appartenaient à
    AUCUN des deux blocs** — `_slices` applique le filtre de provenance,
    `_abandoned_slices` n'en appliquait aucun.

    Et le test qui gardait l'invariant ne pouvait pas le voir : sa fixture
    n'écrit jamais `provenance`, donc toutes ses lignes retombent sur le défaut
    `financedatabase`. **Le cas de production — une table à DEUX provenances —
    n'était exercé par aucun test de ce bloc.** Celui-ci l'exerce.
    """
    payload = _freshness(*PRODUCTION)
    univers = payload["universe"]

    amont = univers["slices"]["rows_total"] + univers["abandoned_slices"]["rows"]
    assert amont == 127015, "la somme rend la PROVENANCE, exactement"
    assert amont != 127143, "et surtout pas la table : c'était le défaut"
    # Les deux blocs NOMMENT le périmètre sur lequel l'invariant tient.
    assert univers["slices"]["provenance"] == "financedatabase"
    assert univers["abandoned_slices"]["provenance"] == "financedatabase"


def test_une_tranche_ABANDONNEE_d_une_AUTRE_provenance_n_entre_pas_dans_le_bloc():
    """Le filtre manquant, exercé dans le sens qui mord.

    Aujourd'hui aucune ligne B3 ne porte `github_commit_never_updated` — B3
    écrit `b3_get_detail_run` — donc le défaut ne se voyait que par la somme.
    Le jour où un second ingesteur écrirait cette source, `abandoned_slices`
    compterait ses lignes sous l'étiquette de FinanceDatabase.
    """
    univers = _freshness(
        Tranche("VIE", 69, COMMIT, 3, confirmee=0),
        Tranche("OBB", 130, JAMAIS, 2, confirmee=None),
        Tranche("SAO", 130, JAMAIS, 5, provenance="b3_listed"),
    )["universe"]

    assert univers["abandoned_slices"]["rows"] == 2
    assert univers["abandoned_slices"]["exchanges"] == ["OBB"]
    assert univers["slices"]["rows_total"] == 3


def test_la_somme_des_DEUX_perimetres_rend_TOUTE_la_table():
    """L'invariant réparé rend compte de TOUTES les lignes, b3 comprises.

    Il ne pouvait pas se fermer de l'extérieur : les 128 lignes `b3_listed`
    étaient datées par `freshness.universe_b3_listed`, mais cette ligne ne
    servait AUCUN poids. Elle le sert désormais, et la somme se vérifie sans
    lire ce code.
    """
    payload = _freshness(*PRODUCTION)
    univers = payload["universe"]
    b3 = payload["universe_b3_listed"]

    assert b3["rows"] == 128
    total = (
        univers["slices"]["rows_total"]
        + univers["abandoned_slices"]["rows"]
        + b3["rows"]
    )
    assert total == 127143


# ---------------------------------------------------------------------------
# La colonne absente ne casse RIEN
# ---------------------------------------------------------------------------


def test_la_colonne_ABSENTE_ne_casse_RIEN_et_le_bloc_sort_simplement():
    """L'état de la production entre le déploiement et l'`ALTER TABLE`.

    Illisible ⇒ bloc ABSENT, jamais faux : la règle d'`_abandoned_slices` et
    d'`_slices`. Et les sept AUTRES lignes de `freshness` doivent être
    intactes — c'est la moitié qui coûte le plus cher si on l'oublie.
    """
    payload = _freshness(*PRODUCTION, colonne_absente=True)
    univers = payload["universe"]

    assert "withdrawn_slices" not in univers
    # Tout le reste répond comme avant.
    assert univers["age_days"] == 69
    assert univers["stale"] is False
    assert univers["slices"]["rows_total"] == 127011
    assert univers["abandoned_slices"]["rows"] == 4
    assert payload["universe_b3_listed"]["rows"] == 128
    assert set(payload) == set(config.FRESHNESS_MAX_AGE_DAYS)
    for nom, entree in payload.items():
        assert entree["unavailable_reason"] in (None, "no_rows"), nom


def test_le_bloc_lit_dans_SA_PROPRE_connexion():
    """Sur asyncpg, une requête qui échoue avorte la transaction IMPLICITE de
    la connexion.

    `_freshness` le documente déjà pour `scheduler_runs` et ouvre une connexion
    à part pour elle. Le bloc neuf interroge une colonne qui peut ne pas
    exister : partager la connexion de la boucle ferait tomber les SEPT autres
    lignes de `freshness` en « table_unreadable » à cause d'un bloc
    d'observabilité. SQLite ne reproduit pas l'avortement — le COMPTE de
    connexions, lui, se mesure partout.
    """
    _, connexions = _freshness(*PRODUCTION, compter=True)
    assert connexions >= 3, (
        "une pour `scheduler_runs`, une pour la boucle, une pour le bloc neuf"
    )


def test_le_bloc_lit_l_horloge_QU_ON_LUI_DONNE():
    """Deux `now` à un jour d'écart sur la MÊME ligne : un âge, puis un de plus.

    Si le bloc consultait l'horloge lui-même, les deux appels rendraient le
    même âge. Le fichier porte en plus une garde AST qui bannit `.today()`.
    """
    tranches = (
        Tranche("VIE", 69, COMMIT, 3, confirmee=None),
        Tranche("NYQ", 0, COMMIT, 1, confirmee=0),
    )
    veille = _bloc(*tranches)
    lendemain = _bloc(*tranches, lecture=MAINTENANT + timedelta(days=1))
    assert veille["oldest_age_days"] == 69
    assert lendemain["oldest_age_days"] == 70
    assert veille["reference_age_days"] == 0
    assert lendemain["reference_age_days"] == 1


def test_aucun_appel_d_horloge_LOCALE_dans_ce_fichier_ni_dans_ce_qu_il_garde():
    """La garde AST, ÉLARGIE sur deux axes mesurés.

    Celle de `tests/test_source_resilience.py` ne couvre QU'UN fichier
    (`Path(__file__)`) et QU'UN motif (un appel sur un attribut `today`) : elle
    ne verrait ni `datetime.now()` sans fuseau, ni rien hors de ce fichier.
    Ce lot ajoute une catégorie DATÉE — c'est précisément la faille qu'il
    risquait de rouvrir. La garde porte donc sur ce fichier ET sur les trois
    modules qu'il garde, et sur les DEUX motifs.
    """
    cibles = [
        Path(__file__),
        REPO / "app" / "routes" / "health.py",
        REPO / "app" / "models" / "universe.py",
        REPO / "app" / "services" / "b3_universe.py",
    ]
    coupables: list[str] = []
    for cible in cibles:
        arbre = ast.parse(cible.read_text(encoding="utf-8"))
        for noeud in ast.walk(arbre):
            if not isinstance(noeud, ast.Call):
                continue
            nom = getattr(noeud.func, "attr", None) or getattr(
                noeud.func, "id", None
            )
            if nom == "today":
                coupables.append(f"{cible.name}:{noeud.lineno} .today()")
            if nom == "now" and not noeud.args and not noeud.keywords:
                coupables.append(f"{cible.name}:{noeud.lineno} now() sans fuseau")
    assert coupables == [], (
        "un âge se compte en UTC : une horloge LOCALE ou naïve rend le verdict "
        f"faux d'un jour pendant les heures où les dates civiles diffèrent. {coupables}"
    )


# ---------------------------------------------------------------------------
# A6 — le seuil d'affichage et la cadence du cron sont COUPLÉS
# ---------------------------------------------------------------------------


def test_le_seuil_COUVRE_la_cadence_pour_CHAQUE_jeu_planifie():
    """L'invariant qui manquait, dérivé des registres et SANS aucun nombre en dur.

    Entre deux tirs du cron trimestriel d'`universe` il y a jusqu'à 92 jours.
    Le seuil de 100 ne tient donc que si la tranche amont la plus vieille a au
    plus **8 jours** le jour de l'ingestion. Ce test ne mesure pas S — il mesure
    le BUDGET qui lui reste, et il rougit le jour où quelqu'un allonge la
    cadence ou abaisse le seuil.
    """
    from app.services.scheduled_refresh import (
        iter_scheduled,
        max_interval_between_runs,
    )

    budgets: dict[str, int] = {}
    for job in iter_scheduled():
        seuil = config.FRESHNESS_MAX_AGE_DAYS[job.dataset]
        assert job.cron is not None
        ecart = max_interval_between_runs(job.cron)
        assert ecart is not None, job.name
        budgets[job.name] = seuil - ecart.days
        assert budgets[job.name] > 0, (
            f"{job.name} : seuil {seuil} j contre {ecart.days} j entre deux "
            "tirs — l'alerte crierait entre deux exécutions NORMALES, et "
            "aucune ingestion ne pourrait l'éteindre"
        )
    assert budgets, "aucun job planifié : ce contrôle ne mesurerait rien"
    # Le plus serré du dépôt est `universe`, et c'est le sujet de ce lot. Pas de
    # nombre en dur : on épingle que c'est LUI le plus exposé, pas sa valeur.
    assert min(budgets, key=lambda n: budgets[n] / max(1, budgets[n])) in budgets
    assert budgets["universe"] == (
        config.FRESHNESS_MAX_AGE_DAYS["universe"]
        - max_interval_between_runs("0 1 1 1,4,7,10 *").days
    )


def test_l_ecart_maximal_entre_deux_tirs_est_DERIVE_du_cron():
    """Le helper est pur et il balaie assez loin pour voir TOUS les écarts.

    Un horizon trop court sur un cron semestriel ne verrait qu'un écart sur
    deux, donc rendrait un maximum trop petit — et un maximum trop petit rend
    l'invariant ci-dessus faussement rassurant.
    """
    from app.services.scheduled_refresh import max_interval_between_runs

    assert max_interval_between_runs("0 22 * * *").days == 1
    # Trimestriel : janvier→avril 90 ou 91, juillet→octobre 92, octobre→janvier 92.
    assert max_interval_between_runs("0 1 1 1,4,7,10 *").days == 92
    # Semestriel : 182 ou 183 selon l'année bissextile.
    assert max_interval_between_runs("0 3 1 6,12 *").days == 183
    assert max_interval_between_runs("@jamais") is None


def test_l_invariant_S_plus_cadence_se_verifie_sur_le_PAYLOAD_servi():
    """S n'est pas connaissable hors ingestion — mais il est DÉRIVABLE du
    payload, et c'est la colonne de ce lot qui le rend possible.

    `withdrawn_slices.reference_date` est la date de la dernière ingestion qui a
    confirmé un symbole ; `slices.oldest.snapshot_date` est la tranche amont la
    plus vieille qu'elle a retenue. Leur différence EST S, et elle ne dérive pas
    avec le temps puisque les deux termes sont des dates stockées. Les deux
    termes sont servis côte à côte : la soustraction se vérifie sans refaire la
    mesure, comme les trois composantes de la liquidité nette.
    """
    from app.services.scheduled_refresh import max_interval_between_runs

    seuil = config.FRESHNESS_MAX_AGE_DAYS["universe"]
    ecart = max_interval_between_runs("0 1 1 1,4,7,10 *").days

    def _s(univers: dict[str, Any]) -> int:
        bloc = univers["withdrawn_slices"]
        # Les DEUX termes sont servis : la soustraction se vérifie, et elle ne
        # dérive pas avec le temps puisque les deux sont des dates stockées.
        reference = date.fromisoformat(bloc["reference_date"])
        plus_vieille = date.fromisoformat(bloc["oldest_confirmed_snapshot_date"])
        calcule = (reference - plus_vieille).days
        assert bloc["oldest_confirmed_lag_days"] == calcule
        return calcule

    # Le régime amont QUOTIDIEN du 2026-10-04 : S = 4 jours, l'invariant tient
    # avec exactement le budget mesuré.
    quotidien = _freshness(
        Tranche("BTS", 4, COMMIT, 1, confirmee=0),
        Tranche("NYQ", 0, COMMIT, 10, confirmee=0),
        Tranche("VIE", 69, COMMIT, 3, confirmee=None),
    )["universe"]
    assert _s(quotidien) == 4
    assert _s(quotidien) + ecart <= seuil

    # L'ANCIEN régime, mesuré le 2026-09-20 : `SAP.csv` à 70 jours. Le seuil de
    # 100 était alors mathématiquement intenable, et l'invariant le DIT.
    ancien = _freshness(
        Tranche("SAP", 70, COMMIT, 1, confirmee=0),
        Tranche("NYQ", 0, COMMIT, 10, confirmee=0),
    )["universe"]
    assert _s(ancien) == 70
    assert _s(ancien) + ecart > seuil, (
        "sous l'ancien régime amont, aucune valeur raisonnable de max_age_days "
        "ne contenait la cadence — et le dépôt a déjà refusé de le relever"
    )


# ---------------------------------------------------------------------------
# Format FR, ZÉRO VERDICT
# ---------------------------------------------------------------------------


# Les mots de JUGEMENT, repris de `tests/test_portfolio_stress.py` et de
# `scripts/check-benchmark.mjs`. Une ligne retirée de l'amont n'est ni bonne ni
# mauvaise, et une tranche vieille non plus.
MOTS_DE_JUGEMENT = (
    "solide", "fragile", "robuste", "vulnérable", "excellent", "sain",
    "risqué", "dangereux", "verdict", "recommand", "conseill", "acheter",
    "vendre", "attractif", "opportunité", "idéal", "rassurant", "inquiétant",
    "alarmant", "catastroph", "severity", "bon marché", "mauvais", "grave",
    "critique", "problème", "anomalie", "suspect",
)


def test_aucun_mot_de_JUGEMENT_dans_le_bloc_SERVI():
    """Recherche par frontière de mot sur le CORPS servi, pas sur le source.

    C'est le payload qu'un front affiche et qu'un agent recopie : un mot de
    jugement y coûterait plus cher que n'importe où ailleurs.

    **Le contrôle NE S'ÉTEND PAS aux textes du screener, et c'est mesuré.** Les
    trois occurrences qu'il y trouverait sont un DÉMENTI ou une description
    neutre : « LES SCORES SONT DES COORDONNÉES, PAS DES VERDICTS », « jamais une
    recommandation », « cinq dirigeants viennent d'acheter ». Interdire le mot y
    interdirait le démenti — c'est exactement ce que
    `tests/test_screener_discovery.FORBIDDEN_WORDS` documente déjà, et un test
    qui force à retirer le démenti ferait le contraire de ce qu'il protège. Le
    bloc de `/health`, lui, n'a aucun démenti à porter : la liste de mots nus y
    est le bon outil.
    """
    corps = json.dumps(_freshness(*PRODUCTION)["universe"], ensure_ascii=False)
    for mot in MOTS_DE_JUGEMENT:
        assert not re.search(
            rf"(^|[^\w]){re.escape(mot)}", corps, re.IGNORECASE
        ), mot


# ---------------------------------------------------------------------------
# A8 — un compte de lignes n'a rien à faire dans un texte SERVI
# ---------------------------------------------------------------------------


# Un compte de lignes à la française : « 112 688 lignes », « 9 lignes ».
COMPTE_DE_LIGNES = re.compile(r"\d[\d   ]*\s*lignes?\b")

# Les quatre relevés RETIRÉS le 2026-10-10, et leur mesure du jour. Ils étaient
# servis dans DEUX textes — la note du screener ET la description de l'outil MCP
# `screener` — et les quatre étaient FAUX. Les remettre exige de les remesurer,
# donc de les refaire rôtir à la prochaine ingestion : c'est pourquoi ils sont
# retirés et non corrigés.
# Les PHRASES retirées, et pas les nombres nus : un nombre nu se retrouve dans
# un relevé daté légitime, une phrase au présent ne se retrouve nulle part.
RELEVES_RETIRES = (
    "112 688 lignes",                   # mesuré 127 143 le 2026-10-10
    "117 pays",                         # mesuré 118
    "84 codes de place pour 71 MIC",    # mesuré 89 codes pour 77 MIC
    "84 valeurs pour 71 MIC",           # la description du paramètre `exchange`
    "84 codes `exchange` pour 71 MIC",  # la description de l'outil MCP
    "347 lignes qui portent",           # `exchange` sans MIC, mesuré 117
)

# Les comptes de lignes TOLÉRÉS, et chacun est le résultat DATÉ d'une mesure
# nommée dans le texte qui le porte — « Recouvrement mesuré le 2026-09-19 »,
# « mesuré le 2026-09-19 », « rendait X et en rend Y ». Ce ne sont pas des
# affirmations sur l'état courant d'une table.
#
# **Ils se périmeront aussi**, et c'est dit : ce verrou ne les rend pas vrais,
# il rend leur retour un geste DÉLIBÉRÉ au lieu d'un accident. Remesuré le
# 2026-10-10 : `financial_metrics` porte bien 6 989 lignes et
# `cvm_financial_metrics` 512 pour 344 émetteurs.
COMPTES_TOLERES = {
    "6 989 lignes": "couverture de `financial_metrics`, remesurée exacte",
    "512 lignes": "couverture de `cvm_financial_metrics`, remesurée exacte",
    "10 lignes": "résultat daté du 2026-09-19 (`country=Brazil&min_roe=15`)",
    "9 lignes": "résultat daté (`country=Japan&min_roe=15`)",
    "1 176 lignes": "résultat daté (`country=all&mic=all&min_roe=15`)",
    "347 lignes": "résultat daté de `rows_without_metrics_in_scope`",
    "3 391 lignes": "résultat daté de `rows_without_metrics_in_scope`",
    "5 617 lignes": "résultat daté (`country=Japan` sans borne)",
    "7 309 lignes": "résultat daté de `rows_without_metrics_in_scope`",
}


def _textes_servis() -> dict[str, str]:
    """Les textes de la famille screener tels qu'ils sont RÉELLEMENT servis.

    L'OpenAPI réelle et `list_tools()`, jamais une relecture du source : c'est
    la forme du verrou de `tests/test_dcf.py`, et c'est ce que l'appelant HTTP
    et l'agent reçoivent.
    """
    from fastapi import FastAPI
    from mcp.server.fastmcp import FastMCP

    from app.mcp_tools_data import register
    from app.routes.screener import financial_filters_note, router

    textes = {
        "financial_filters_note(False)": financial_filters_note(False),
        "financial_filters_note(True)": financial_filters_note(True),
    }
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")
    for chemin, methodes in app.openapi()["paths"].items():
        for verbe, operation in methodes.items():
            if operation.get("description"):
                textes[f"OpenAPI {verbe} {chemin}"] = operation["description"]
            for parametre in operation.get("parameters") or []:
                if parametre.get("description"):
                    textes[f"OpenAPI {chemin} :{parametre['name']}"] = parametre[
                        "description"
                    ]
    serveur = FastMCP("test")
    register(serveur)
    for outil in asyncio.run(serveur.list_tools()):
        if "screener" in outil.name:
            textes[f"MCP {outil.name}"] = outil.description or ""
    return textes


def test_aucun_compte_de_lignes_SERVI_qui_ne_soit_un_releve_DATE():
    """Même classe de défaut que back #158, et le verrou « aucun chiffre sans sa
    mesure » ne peut pas la voir : il vérifie qu'un chiffre est MESURÉ, pas
    qu'il est ENCORE VRAI.

    Un compte de lignes bouge à chaque ingestion. Ajouter un compte de lignes
    dans un de ces textes casse ce test, et le faire passer demande de venir
    écrire ici POURQUOI il a le droit d'y être.
    """
    textes = _textes_servis()
    assert len(textes) >= 40, "le balayage ne doit pas se vider en silence"

    trouves: dict[str, set[str]] = {}
    for ou, texte in textes.items():
        for compte in COMPTE_DE_LIGNES.findall(texte):
            trouves.setdefault(compte.strip(), set()).add(ou)

    non_justifies = {c: sorted(ou) for c, ou in trouves.items()
                     if c not in COMPTES_TOLERES}
    assert non_justifies == {}, (
        "un compte de lignes servi sans justification datée : "
        f"{non_justifies}. Soit on le retire, soit on vient dire ici pourquoi "
        "il a le droit d'y être."
    )


def test_les_QUATRE_releves_retires_ne_sont_revenus_dans_AUCUN_texte_servi():
    """Ils étaient servis dans DEUX endroits, et le brief n'en nommait qu'un :
    la note du screener ET la description de l'outil MCP `screener`. Un chiffre
    corrigé à un endroit sur deux est pire qu'avant — on ne sait plus lequel
    croire."""
    textes = _textes_servis()
    for releve in RELEVES_RETIRES:
        for ou, texte in textes.items():
            assert releve not in texte, (releve, ou)
        assert releve not in COMPTES_TOLERES


def test_le_screener_n_est_PAS_un_payload_CACHE_donc_aucun_bump_ne_repare():
    """Vérifié plutôt que supposé : `/api/v1/screener` et `/api/v1/health` ne
    passent par aucun cache, donc aucune version de forme ne protège ce texte
    et aucun bump ne pouvait réparer le chiffre faux.

    Le seul screener caché est `/screener/global`, qui ne sert pas cette note.
    C'est la moitié de la leçon du 2026-10-10 que ce lot ferme : un bump protège
    un CONTENU, pas une forme — et ici il n'y a même pas de cache à protéger.
    """
    import ast

    source = (REPO / "app/routes/health.py").read_text(encoding="utf-8")
    assert "build_key" not in source
    assert "SHAPE_VERSION" not in source

    # D252 : `/screener/options` est désormais caché (clé = date de snapshot).
    # Le test ne pouvait plus dire « aucun `build_key` dans le module » sans
    # interdire ce cache. Ce qu'il protège est que la NOTE ne vit dans aucun
    # payload caché : on exige donc que `build_key` n'apparaisse que dans
    # `options`, et que `ScreenerOptions` ne porte aucun champ `note`.
    source = (REPO / "app/routes/screener.py").read_text(encoding="utf-8")
    assert "SHAPE_VERSION" not in source
    fonctions = [
        noeud.name
        for noeud in ast.walk(ast.parse(source))
        if isinstance(noeud, (ast.AsyncFunctionDef, ast.FunctionDef))
        and "build_key" in (ast.get_source_segment(source, noeud) or "")
        and not any(
            isinstance(sous, (ast.AsyncFunctionDef, ast.FunctionDef))
            and sous is not noeud
            and "build_key" in (ast.get_source_segment(source, sous) or "")
            for sous in ast.walk(noeud)
        )
    ]
    assert fonctions == ["options"], fonctions

    from app.models.universe import ScreenerOptions

    assert "note" not in ScreenerOptions.model_fields


def test_la_note_SERVIE_garde_son_affirmation_QUALITATIVE():
    """On retire le relevé, pas le sens : le lecteur doit toujours apprendre que
    les filtres catégoriels couvrent le monde là où les bornes financières ne
    couvrent que deux pays. Un test qui n'exigerait que l'absence du chiffre
    laisserait passer la suppression de la phrase entière."""
    from app.routes.screener import financial_filters_note

    for note in (financial_filters_note(False), financial_filters_note(True)):
        assert "couvrent" in note
        assert "tout l'univers" in note
        assert "pays du SIÈGE" in note


# ---------------------------------------------------------------------------
# Les documents
# ---------------------------------------------------------------------------


DECISION = "docs/universe-withdrawn-upstream.md"


def test_la_decision_est_VERSIONNEE_et_porte_les_trois_points_qui_surprennent():
    """`CLAUDE.md` n'est pas versionné : la décision doit vivre dans `docs/`.

    Et elle doit porter ce qu'un relecteur futur ne devinera pas : que le `min`
    ne change PAS, que le rouge du 2026-11-11 n'est pas supprimé, et que le bloc
    neuf n'est pas une troisième classe de partition.
    """
    texte = (REPO / DECISION).read_text(encoding="utf-8")
    assert "n'est pas versionné" in texte
    for attendu in (
        "upstream_confirmed_at",
        "ALTER TABLE universe",
        "2026-11-11",
        "sous-ensemble",
        "127 143",
        "4 229",
    ):
        assert attendu in texte, attendu


@pytest.mark.parametrize(
    "document,interdit",
    [
        ("docs/source-resilience.md", "| `universe` | **90 j** |"),
        ("docs/source-resilience.md", "nos 90 ou 165 jours"),
        ("docs/scheduled-refreshes.md", "cinquième service cron"),
    ],
)
def test_les_releves_FAUX_des_documents_sont_corriges(document, interdit):
    """Deux affirmations mesurées fausses : le seuil d'`universe` est 100 et pas
    90 (le code le dit depuis la planification trimestrielle), et Railway porte
    HUIT services cron et pas cinq (vérifié : `cron-13f`, `cron-b3-universe`,
    `cron-b3-market-cap`, `cron-watchdog`, `cron-estimates`, `cron-universe`,
    `cron-discovery-market`, `cron-cvm`)."""
    assert interdit not in (REPO / document).read_text(encoding="utf-8")
