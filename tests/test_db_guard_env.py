"""La suite n'émet AUCUN DDL sur la base que `DATABASE_URL` désignait.

C'est la propriété que la PR `chore/test-db-guard` établit, et ce module est ce
qui l'empêche de se reperdre. Mesures qui l'ont motivée :
`docs/phase0/lifespan-ddl-guard.md`. Décision : `docs/test-db-guard.md`.

## Comment le DDL est capté — un DÉCLENCHEUR SUR ÉVÉNEMENT, pas un inventaire

Postgres sait signaler tout ordre DDL exécuté sur une base, par un *event
trigger*. On fabrique donc une base qui joue le rôle de la production, on y pose
un déclencheur qui **journalise chaque commande DDL réellement exécutée**, et on
lance un vrai `pytest` dessus.

C'est le pendant de `tests/test_no_nominal_ddl.py`, qui capte le SQL côté
client : ici la capture est côté SERVEUR, donc elle attrape aussi ce qu'un autre
processus aurait émis. Comparer des instantanés de catalogue aurait détecté
l'EFFET d'un DDL ; le déclencheur en capte la COMMANDE, y compris celles qui
n'auraient rien changé.

## Aucune production n'est touchée, à aucun moment

La « production » de ce module est une base **jetable et locale**, créée puis
détruite par la fixture, sur le serveur que `TEST_DATABASE_URL` désigne. Le
module se skippe entièrement sans elle.
"""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import pytest

import tests.conftest as suite_conftest
from tests.db_guard import make_engine

REPO = Path(__file__).resolve().parents[1]

# La base qui JOUE la production. Le nom dit ce qu'elle est : si elle traîne sur
# un serveur, on sait d'où elle vient.
PROBE_DB = "ft_guard_probe_prod"

# Les deux modules qui portaient les deux trous, un test rapide dans chacun.
# Des tests RÉELS, pas un fichier fabriqué pour l'occasion : c'est le chemin de
# la vraie suite qu'il faut exercer.
# **CES DEUX CIBLES SONT DES IDENTIFIANTS DE NŒUD, donc un couplage par NOM.**
# Renommer l'un de ces tests fait sortir le `pytest` enfant en **code 4**
# (cible introuvable), et le message ne nomme ni le fichier ni le nom : c'est
# arrivé le 2026-11-09 au lot 7b, où le premier s'appelait encore
# `test_holders_non_us_returns_404_out_of_coverage`.
# `test_the_subprocess_targets_still_exist` ci-dessous transforme ce mystère en
# panne nommée. Avant de renommer un test, chercher son nom :
# `grep -rn "::<nom>" tests/`.
SUBPROCESS_TARGETS = [
    # démarre le lifespan réel, donc `init_db` -> `create_all` (trou n°1)
    "tests/test_holders.py::test_holders_serves_a_NON_US_ticker_and_NAMES_what_the_13F_cannot_say",
    # fait CREATE SCHEMA puis DROP SCHEMA ... CASCADE (trou n°2)
    "tests/test_oauth_provider.py::test_the_configured_client_is_found",
]


def run(coro):
    """Pas de pytest-asyncio dans ce repo : on pilote la boucle à la main."""
    return asyncio.run(coro)


def _server_url() -> str:
    """L'URL du serveur jetable, sans base. Skippe le module s'il n'y en a pas.

    On passe par `make_engine`, donc par le garde-fou partagé : ce module ne
    peut pas, lui non plus, aller fabriquer une base sur un hôte de production.
    """
    engine = make_engine("public")
    url = str(engine.url.render_as_string(hide_password=False))
    run(engine.dispose())
    return url


def _with_database(url: str, database: str) -> str:
    parts = urlsplit(url.replace("postgresql+asyncpg://", "postgresql://", 1))
    return urlunsplit((parts.scheme, parts.netloc, f"/{database}", "", ""))


@pytest.fixture(scope="module")
def probe_database():
    """Une base jetable qui journalise TOUT DDL exécuté sur elle.

    `CREATE DATABASE` ne peut pas tourner dans une transaction, d'où les
    connexions autocommit d'asyncpg plutôt qu'un engine SQLAlchemy.
    """
    import asyncpg

    server = _server_url()
    admin_dsn = _with_database(server, "postgres")
    probe_dsn = _with_database(server, PROBE_DB)

    async def _setup() -> None:
        admin = await asyncpg.connect(admin_dsn)
        try:
            await admin.execute(
                f'DROP DATABASE IF EXISTS "{PROBE_DB}" WITH (FORCE)'
            )
            await admin.execute(f'CREATE DATABASE "{PROBE_DB}"')
        finally:
            await admin.close()

        probe = await asyncpg.connect(probe_dsn)
        try:
            await probe.execute(
                "CREATE TABLE ddl_log (id serial PRIMARY KEY, tag text, "
                "command text, at timestamptz DEFAULT now())"
            )
            await probe.execute(
                "CREATE FUNCTION record_ddl() RETURNS event_trigger "
                "LANGUAGE plpgsql AS $$ BEGIN "
                "INSERT INTO ddl_log(tag, command) "
                "VALUES (tg_tag, current_query()); END $$"
            )
            # Deux déclencheurs : `ddl_command_start` couvre CREATE/ALTER,
            # `sql_drop` couvre DROP — un seul des deux laisserait passer la
            # moitié de ce qu'on cherche.
            await probe.execute(
                "CREATE EVENT TRIGGER guard_probe_ddl ON ddl_command_start "
                "EXECUTE FUNCTION record_ddl()"
            )
            await probe.execute(
                "CREATE EVENT TRIGGER guard_probe_drop ON sql_drop "
                "EXECUTE FUNCTION record_ddl()"
            )
            # Le journal repart de zéro : la pose des déclencheurs s'est
            # journalisée elle-même.
            await probe.execute("DELETE FROM ddl_log")
        finally:
            await probe.close()

    async def _teardown() -> None:
        admin = await asyncpg.connect(admin_dsn)
        try:
            await admin.execute(
                f'DROP DATABASE IF EXISTS "{PROBE_DB}" WITH (FORCE)'
            )
        finally:
            await admin.close()

    run(_setup())
    try:
        yield probe_dsn, server
    finally:
        run(_teardown())


def ddl_seen(probe_dsn: str) -> list[str]:
    """Les commandes DDL réellement exécutées sur la base sonde."""
    import asyncpg

    async def _read() -> list[str]:
        conn = await asyncpg.connect(probe_dsn)
        try:
            rows = await conn.fetch("SELECT tag, command FROM ddl_log ORDER BY id")
        finally:
            await conn.close()
        return [f"{r['tag']} :: {' '.join((r['command'] or '').split())[:120]}" for r in rows]

    return run(_read())


def clear_ddl_log(probe_dsn: str) -> None:
    import asyncpg

    async def _clear() -> None:
        conn = await asyncpg.connect(probe_dsn)
        try:
            await conn.execute("DELETE FROM ddl_log")
        finally:
            await conn.close()

    run(_clear())


def child_env(probe_dsn: str, server: str) -> dict[str, str]:
    """L'environnement du sous-processus : `DATABASE_URL` sur la base SONDE.

    C'est exactement la situation du poste branché sur la production —
    `DATABASE_URL` désigne une base qu'il ne faut pas toucher, et
    `TEST_DATABASE_URL` en désigne une jetable.
    """
    env = dict(os.environ)
    env["DATABASE_URL"] = probe_dsn
    env["TEST_DATABASE_URL"] = _with_database(server, "postgres")
    # `.env` du dépôt porte la vraie `DATABASE_URL` ; `load_dotenv` n'écrase pas
    # une variable déjà posée, donc celle du dessus gagne. On le vérifie quand
    # même par le test `test_the_dotenv_file_cannot_win_over_the_guard`.
    return env


def run_pytest_child(env: dict[str, str], targets: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *targets],
        cwd=REPO,
        env=env,
        capture_output=True,
        text=True,
        timeout=600,
    )


# ---------------------------------------------------------------------------
# LA PROPRIÉTÉ
# ---------------------------------------------------------------------------


def test_a_pytest_run_emits_no_ddl_on_the_database_url_target(probe_database):
    """Le test qui compte.

    `DATABASE_URL` désigne la base sonde. On lance un VRAI `pytest` sur deux
    tests réels — l'un démarre le lifespan, l'autre crée et détruit un schéma —
    et le journal DDL de la base sonde doit rester **vide**.

    **Quand exactement il échoue, mesuré le 2026-09-13.** Les deux verrous sont
    redondants par construction, donc aucun test de bout en bout ne peut tomber
    sur le retrait d'un SEUL : l'autre rattrape. Le contrôle négatif a été fait
    verrou par verrou :

    | parade retirée | tests en échec |
    |---|---|
    | verrou 1 seul (réécriture de `DATABASE_URL`) | 1 — `test_the_dotenv_file_cannot_win_over_the_guard` |
    | verrou 2 seul (`init_db` neutralisé) | 1 — `test_init_db_is_neutralised_for_the_whole_session` |
    | **les deux** | **4**, dont celui-ci et `test_the_probe_database_keeps_exactly_what_it_had` |

    Chaque verrou a donc son détecteur propre, et la propriété de bout en bout
    a le sien. Aucun retrait ne passe inaperçu.
    """
    probe_dsn, server = probe_database
    clear_ddl_log(probe_dsn)

    result = run_pytest_child(child_env(probe_dsn, server), SUBPROCESS_TARGETS)

    seen = ddl_seen(probe_dsn)
    assert seen == [], (
        f"DDL reçu par la base que DATABASE_URL désignait : {seen}\n"
        f"sortie du sous-processus :\n{result.stdout[-2000:]}"
    )
    # Et les tests enfants ont bien tourné — un run qui n'exerce rien ne
    # prouverait rien.
    assert result.returncode == 0, result.stdout[-2000:]
    assert " passed" in result.stdout


def test_the_probe_database_keeps_exactly_what_it_had(probe_database):
    """Aucune table, aucun schéma nouveau : le DDL absent n'a rien laissé.

    Contrôle de l'effet, en complément du contrôle de la commande. Les deux
    peuvent diverger — un DDL annulé par un `rollback` serait journalisé sans
    rien changer — et c'est justement pour ça qu'on regarde les deux.
    """
    import asyncpg

    probe_dsn, server = probe_database

    async def _inventory() -> tuple[list[str], list[str]]:
        conn = await asyncpg.connect(probe_dsn)
        try:
            tables = [
                r[0]
                for r in await conn.fetch(
                    "select tablename from pg_tables where schemaname = 'public' "
                    "order by 1"
                )
            ]
            schemas = [
                r[0]
                for r in await conn.fetch(
                    "select nspname from pg_namespace where nspname not like 'pg\\_%' "
                    "and nspname <> 'information_schema' order by 1"
                )
            ]
        finally:
            await conn.close()
        return tables, schemas

    before = run(_inventory())
    run_pytest_child(child_env(probe_dsn, server), SUBPROCESS_TARGETS)
    after = run(_inventory())

    assert after == before
    # La seule table est celle du journal, posée par la fixture.
    assert after[0] == ["ddl_log"]
    assert after[1] == ["public"]


# ---------------------------------------------------------------------------
# CONTRÔLE NÉGATIF — la sonde attrape-t-elle vraiment quelque chose ?
# ---------------------------------------------------------------------------


def test_without_the_guard_the_same_database_receives_ddl(probe_database):
    """Preuve que les deux tests ci-dessus MESURENT quelque chose.

    On appelle `init_db()` directement, dans un sous-processus qui n'importe
    PAS `tests/conftest.py` — donc sans la parade. Le journal se remplit.

    Sans ce contrôle, un déclencheur mal posé, une base sonde jamais jointe ou
    un sous-processus qui échoue au démarrage rendraient un journal vide, et
    les tests précédents passeraient au vert en ne vérifiant rien.
    """
    probe_dsn, _ = probe_database
    clear_ddl_log(probe_dsn)

    env = dict(os.environ)
    env["DATABASE_URL"] = probe_dsn
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "import asyncio; from app.db.database import init_db; asyncio.run(init_db())",
        ],
        cwd=REPO,
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
    )

    assert result.returncode == 0, result.stderr[-2000:]
    seen = ddl_seen(probe_dsn)
    assert seen, "le contrôle négatif n'a rien capté : la sonde ne mesure rien"
    assert any("CREATE TABLE" in s for s in seen), seen


# ---------------------------------------------------------------------------
# LE POINT D'ACCROCHE — la preuve qu'il est assez amont
# ---------------------------------------------------------------------------


def test_the_conftest_runs_before_any_engine_is_built():
    """Personne n'avait importé `app.db.database` avant la parade.

    C'est LA preuve que le point d'accroche est assez amont, et elle est
    enregistrée au moment où elle est vraie plutôt que raisonnée après coup.
    `app/db/database.py` lit `DATABASE_URL` **à l'import** et en construit un
    engine ; si le module avait déjà été importé, la réécriture arriverait trop
    tard et ne servirait à rien.

    Ce test tombe le jour où un plugin ou un `conftest.py` de rang supérieur
    importerait l'application plus tôt — c'est-à-dire le jour où le garde-fou
    deviendrait silencieusement faux.
    """
    assert suite_conftest._APP_DB_WAS_ALREADY_IMPORTED is False


def test_the_running_suite_never_points_at_a_remote_host():
    """L'engine réellement construit ne désigne aucun hôte distant.

    Vérification de l'état COURANT, pas d'une constante : on lit l'URL que
    `app.db.database` a retenue, telle qu'elle est dans le processus qui exécute
    ce test.
    """
    from app.db import database as db_module

    if db_module.engine is None:
        # Cas du poste branché sur la prod : la parade a neutralisé la variable,
        # et il n'y a tout simplement pas de moteur. C'est le résultat voulu.
        assert suite_conftest.TEST_DATABASE_URL == ""
        return

    host = (db_module.engine.url.host or "").lower()
    assert host in suite_conftest._LOCAL_HOSTS, host


def test_the_dotenv_file_cannot_win_over_the_guard():
    """`load_dotenv()` n'écrase pas une variable déjà posée.

    C'est le mécanisme sur lequel repose toute la parade : `app/config.py`
    appelle `load_dotenv()`, et le `.env` du dépôt porte la vraie
    `DATABASE_URL`. Si `override=True` y était ajouté un jour, la parade
    sauterait sans bruit — d'où ce test, qui exerce la bibliothèque plutôt que
    de faire confiance à son défaut documenté.
    """
    from dotenv import load_dotenv

    marker = "FINTERMINAL_DOTENV_OVERRIDE_PROBE"
    os.environ[marker] = "pose-a-la-main"
    try:
        load_dotenv()
        assert os.environ[marker] == "pose-a-la-main"
    finally:
        os.environ.pop(marker, None)

    # Et la variable de la suite porte bien ce que la parade a décidé.
    assert os.environ["DATABASE_URL"] == suite_conftest.TEST_DATABASE_URL


def test_init_db_is_neutralised_for_the_whole_session():
    """SECOND VERROU : le lifespan ne peut pas émettre de DDL, même détourné.

    C'est `app.main.init_db` qui compte — `app/main.py` importe le nom, donc le
    remplacer dans `app.db.database` ne changerait rien au lifespan.
    """
    import app.main as main_module

    assert main_module.init_db.__name__ == "_noop"


def test_a_remote_test_database_url_is_refused_outright():
    """Poser `TEST_DATABASE_URL` sur un hôte distant LÈVE, ne skippe pas.

    Une variable remplie à la main est une intention ; l'erreur la plus
    fréquente y est un copier-coller de l'URL Railway, et ce cas a déjà coûté
    deux tables en production. Le message nomme l'hôte et jamais l'URL, qui
    porte un mot de passe.
    """
    original = os.environ.get("TEST_DATABASE_URL")
    os.environ["TEST_DATABASE_URL"] = (
        "postgresql://user:s3cr3t@switchyard.proxy.rlwy.net:28575/railway"
    )
    try:
        with pytest.raises(RuntimeError) as excinfo:
            suite_conftest._resolve_test_database_url()
    finally:
        if original is None:
            os.environ.pop("TEST_DATABASE_URL", None)
        else:
            os.environ["TEST_DATABASE_URL"] = original

    message = str(excinfo.value)
    assert "switchyard.proxy.rlwy.net" in message
    assert "s3cr3t" not in message
    assert "user" not in message


def test_a_remote_database_url_is_neutralised_not_kept():
    """`DATABASE_URL` sur un hôte distant devient la chaîne VIDE.

    Plus fort qu'un refus de DDL : sans URL, `app/db/database.py` ne construit
    aucun moteur, donc la suite ne peut pas même OUVRIR une connexion vers la
    production. On ne protège pas ce qu'on ne touche pas.
    """
    saved = {k: os.environ.get(k) for k in ("TEST_DATABASE_URL", "DATABASE_URL")}
    os.environ.pop("TEST_DATABASE_URL", None)
    os.environ["DATABASE_URL"] = (
        "postgresql://user:s3cr3t@switchyard.proxy.rlwy.net:28575/railway"
    )
    try:
        url, reason = suite_conftest._resolve_test_database_url()
    finally:
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    assert url == ""
    assert "switchyard.proxy.rlwy.net" in reason


def test_a_local_database_url_is_kept_as_is():
    """Un poste qui a déjà un Postgres local n'a pas à en configurer un second."""
    saved = {k: os.environ.get(k) for k in ("TEST_DATABASE_URL", "DATABASE_URL")}
    os.environ.pop("TEST_DATABASE_URL", None)
    os.environ["DATABASE_URL"] = "postgresql://postgres:test@localhost:5433/postgres"
    try:
        url, reason = suite_conftest._resolve_test_database_url()
    finally:
        for key, value in saved.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    assert url == "postgresql://postgres:test@localhost:5433/postgres"
    assert "hôte local" in reason


def test_the_subprocess_targets_still_exist():
    """Le garde-fou du couplage par NOM, et il ne coûte aucune base.

    Les cibles de `SUBPROCESS_TARGETS` sont des identifiants de nœud. Quand
    l'une est renommée, le `pytest` enfant sort en code 4 et le test de la
    propriété échoue sur `assert 4 == 0` — sans dire quel nom a bougé. Ici, la
    collecte seule suffit à le dire, et elle tourne partout.
    """
    import subprocess
    import sys

    result = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q", *SUBPROCESS_TARGETS],
        capture_output=True,
        text=True,
        timeout=300,
    )
    assert result.returncode == 0, (
        "cible de SUBPROCESS_TARGETS introuvable — un test a été renommé : "
        + result.stdout[-1500:]
    )
