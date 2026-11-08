"""Ingestion de l'univers d'actions FinanceDatabase dans la table `universe`.

Source : https://github.com/JerBouma/FinanceDatabase (licence MIT), dossier
`database/equities/` de la branche `main`, lu via raw.githubusercontent.com.
Le package pip `financedatabase` n'est PAS une dépendance : on lit les CSV bruts.

`database/equities` n'est pas un fichier mais un DOSSIER de 85 CSV, un par code
de place de cotation (NYQ.csv, NMS.csv, FRA.csv…), ~93 Mo au total. La liste
est résolue dynamiquement via l'API GitHub, jamais codée en dur.

EXÉCUTION MANUELLE UNIQUEMENT :

    python -m scripts.refresh_universe

Jamais au démarrage de l'app, jamais en cron à ce stade.

Coût mesuré (run du 2026-09-07, 85 fichiers, 112 671 lignes) : **1 min 47 s**
au total, dont 59 s de téléchargement et de parse des 85 CSV et 43 s d'écriture.
Les deux phases sont séquentielles par construction — rien n'est écrit avant que
le dernier fichier ne soit validé — donc la durée est la somme, pas le maximum.

**Chaque ligne porte la date du commit de SON fichier amont, pas celle du
dossier** (`resolve_file_snapshots`, mesures : `docs/phase0/bresil-b3-univers-capitalisation.md`).
Les 85 fichiers s'étalent de 7 à 110 jours d'âge au 2026-09-20 : une date de
dossier appliquée uniformément annonçait la tranche brésilienne `SAO.csv`
42 jours trop jeune. Surcoût mesuré : **+19 appels à l'API GitHub par run**
(2 → 21), loin sous le quota anonyme de 60 req/h, et une seule fois par
trimestre.

Garanties :
- le schéma est validé AVANT toute insertion ; une colonne attendue manquante
  fait échouer le run sans écrire une seule ligne ;
- l'upsert est idempotent (relançable sans doublon) ;
- les valeurs manquantes deviennent NULL, jamais "" ni 0 ;
- toute ligne rejetée est comptée ET nommée dans les logs.
"""

from __future__ import annotations

import asyncio
import io
import logging
import sys
from datetime import date, datetime, timezone
from typing import Any, NamedTuple

import httpx
import pandas as pd

# Charge .env avant l'import de app.db.database, qui lit DATABASE_URL à l'import.
from app import config
from app.db.database import engine
from app.db.models import Universe
from app.models.universe import (
    EXPECTED_COLUMNS,
    PROVENANCE_FINANCEDATABASE,
    SNAPSHOT_SOURCE_COMMIT,
    SNAPSHOT_SOURCE_NEVER_UPDATED,
    SNAPSHOT_SOURCE_RUN,
)

logger = logging.getLogger("refresh_universe")

GITHUB_CONTENTS_URL = (
    "https://api.github.com/repos/JerBouma/FinanceDatabase/contents/"
    "database/equities?ref=main"
)
GITHUB_COMMITS_URL = (
    "https://api.github.com/repos/JerBouma/FinanceDatabase/commits"
    "?path=database/equities&per_page=1&sha=main"
)
# Journal du DOSSIER, une page de 100 commits : la matière première de la marche
# descendante de `resolve_file_snapshots`.
GITHUB_DIR_LOG_URL = (
    "https://api.github.com/repos/JerBouma/FinanceDatabase/commits"
    "?path=database/equities&per_page=100&sha=main"
)
GITHUB_COMMIT_DETAIL_URL = (
    "https://api.github.com/repos/JerBouma/FinanceDatabase/commits/{sha}"
)
# `per_page=2` et non 1 : **deux commits suffisent à trancher, et le second est
# GRATUIT**. Un fichier dont cette réponse ne rend qu'une seule ligne n'a qu'un
# commit dans tout son historique — l'amont l'a écrit une fois et n'y est jamais
# revenu. C'est le fait que `SNAPSHOT_SOURCE_NEVER_UPDATED` enregistre, et il
# ne coûte pas un appel de plus : la page est simplement moins petite.
GITHUB_FILE_COMMITS_URL = (
    "https://api.github.com/repos/JerBouma/FinanceDatabase/commits"
    "?path=database/equities/{name}&per_page=2&sha=main"
)
HTTP_TIMEOUT = httpx.Timeout(60.0, connect=15.0)
UPSERT_BATCH = 1000

# La colonne que ce chantier ajoute à une table PEUPLÉE. `create_all` n'émet
# que du `CREATE` conditionnel : il ne l'ajoutera JAMAIS, et le défaut ne se
# verrait qu'à l'`INSERT`, en production, au milieu d'un lot de 1 000 lignes.
# D'où la vérification explicite, qui refuse d'écrire et rend le DDL exact — un
# `ALTER TABLE` sur une table peuplée est une décision du product owner et pas
# un effet de bord d'un script (`docs/no-nominal-ddl.md`). Même forme que
# `scripts/refresh_b3_universe.py`, qui a déjà servi deux fois.
REQUIRED_COLUMNS = ("upstream_confirmed_at", "isin")

# Le DDL exact, rendu dans le refus.
#
# **AUCUN défaut, et c'est l'inverse de `provenance`.** Là-bas le défaut
# serveur portait la migration — toutes les lignes existantes recevaient une
# valeur juste. Ici il n'y a aucune valeur juste à écrire : personne n'a observé
# l'amont pour ces 127 015 lignes, et `null` est la seule réponse honnête. Un
# défaut daterait une observation qui n'a pas eu lieu.
#
# **L'index est MESURÉ, pas supposé.** Sans lui, les deux lectures du bloc
# coûtent **93,3 ms** (`max` sur la provenance) et **67,5 ms** (les groupes sous
# la référence) de balayage séquentiel sur les 180 Mo de la table — mesuré par
# `EXPLAIN (ANALYZE)` en production le 2026-10-10 — soit **+146 %** sur les
# 110,4 ms que les trois requêtes `universe` coûtent déjà à `/health`, un
# endpoint que Railway interroge en boucle. Avec l'index, `max()` devient un
# parcours ordonné et le filtre `< référence` sélectionne 4 229 lignes sur
# 127 143, soit 3,3 % — sous le seuil où Postgres préfère un index.
#
# **`isin` n'a PAS d'index, et l'asymétrie avec la colonne au-dessus est
# mesurée.** Son unique lecteur balaie la table entière pour bâtir un index
# en mémoire (`ExclusionIngestService._universe_index`) et aucune route ne
# filtre par ISIN : un index coûterait 94 772 entrées à chaque upsert pour
# zéro requête. Le jour où une route filtrera par ISIN, il se créera à la
# main, exactement comme l'index trigram de `name` que le screener attend.
#
# Le `varchar` est nu, sans contrainte de longueur : un ISIN fait douze
# caractères, mais c'est `app/utils/isin.py` qui le vérifie au moment de la
# jointure. Une contrainte en base ferait échouer une ingestion de 127 143
# lignes sur une seule ligne amont malformée.
REQUIRED_DDL = (
    "ALTER TABLE universe\n"
    "  ADD COLUMN upstream_confirmed_at date;\n"
    "CREATE INDEX ix_universe_upstream_confirmed_at\n"
    "  ON universe (upstream_confirmed_at);\n"
    "ALTER TABLE universe\n"
    "  ADD COLUMN isin varchar;"
)

# Budget d'appels à l'API GitHub pour dater les 85 fichiers, un par run.
#
# **60 req/h, c'est la limite ANONYME mesurée le 2026-09-20** (`/rate_limit` :
# `"limit": 60`). Ce seul nombre condamne la forme naïve : un appel
# `/commits?path=<fichier>` par fichier coûterait **85 appels**, soit au-dessus
# du quota, donc un run qui devrait attendre la remise à zéro horaire au milieu
# de son ingestion. D'où la marche descendante ci-dessous, mesurée à **21
# appels** pour les mêmes 85 dates.
#
# 50 laisse 10 appels de marge sous le quota. Le dépassement n'échoue pas le
# run : les fichiers non datés retombent sur la date du dossier, exactement le
# comportement d'avant ce chantier, et le compte est journalisé.
GITHUB_API_BUDGET = 50
# Au-delà, on arrête la marche et on interroge les fichiers restants un par un :
# mesuré, la marche date 79 fichiers sur 85 en 13 appels puis ne rend plus
# qu'un fichier tous les neuf commits, là où un appel par fichier en rend un.
WALK_MAX_COMMITS = 20
# L'API GitHub plafonne `files` à 300 entrées par commit. Au-delà, la liste est
# TRONQUÉE sans le dire. La troncature ne peut pas produire une date trop
# jeune — un fichier absent de la liste n'est pas daté par ce commit-là et sera
# daté par un commit PLUS ANCIEN, ou par un appel nominatif en phase 2. Elle
# dégrade donc vers le trop vieux et vers le coût, jamais vers le mensonge.
GITHUB_COMMIT_FILES_CAP = 300
EQUITIES_PREFIX = "database/equities/"


class FileSnapshot(NamedTuple):
    """La date d'un fichier amont, et ce qu'on a pu constater de son historique.

    `source` vaut `SNAPSHOT_SOURCE_NEVER_UPDATED` quand on a VÉRIFIÉ que
    l'historique entier du fichier tient en un commit, et `github_commit`
    sinon — y compris quand on ne l'a pas vérifié. **Le doute va vers
    `github_commit`**, donc vers « entretenu », donc vers un jeu qui peut
    rougir `stale` : on ne déclare jamais une tranche abandonnée par défaut de
    mesure, parce que ce serait éteindre une alerte sans l'avoir méritée.
    """

    date: date
    source: str


class SchemaError(RuntimeError):
    """Le schéma du dataset amont a changé : on refuse d'insérer quoi que ce soit."""


def list_equity_files(client: httpx.Client) -> list[dict[str, Any]]:
    """Liste les CSV de `database/equities` via l'API GitHub."""
    resp = client.get(GITHUB_CONTENTS_URL)
    resp.raise_for_status()
    files = [
        f
        for f in resp.json()
        if f.get("type") == "file" and str(f.get("name", "")).endswith(".csv")
    ]
    if not files:
        raise SchemaError(
            "Aucun CSV trouvé dans database/equities : la structure du repo amont a changé"
        )
    return sorted(files, key=lambda f: f["name"])


def resolve_snapshot(client: httpx.Client) -> tuple[date, str]:
    """Date du dernier commit touchant `database/equities`.

    C'est l'âge réel de la donnée, pas l'heure du run. En cas d'échec de l'API,
    on retombe sur la date d'exécution, et `snapshot_date_source` le dit.
    """
    try:
        resp = client.get(GITHUB_COMMITS_URL)
        resp.raise_for_status()
        payload = resp.json()
        raw = payload[0]["commit"]["committer"]["date"]
        return datetime.fromisoformat(raw.replace("Z", "+00:00")).date(), (
            SNAPSHOT_SOURCE_COMMIT
        )
    except Exception as exc:  # noqa: BLE001 - fallback volontairement large
        logger.warning(
            "Date de commit indisponible (%s) : repli sur la date d'exécution", exc
        )
        return datetime.now(timezone.utc).date(), SNAPSHOT_SOURCE_RUN


def _commit_date(raw: str) -> date:
    """`2026-08-02T17:21:02Z` -> `date(2026, 8, 2)`."""
    return datetime.fromisoformat(raw.replace("Z", "+00:00")).date()


def _equities_csv_touched(detail: dict[str, Any]) -> tuple[list[str], bool]:
    """Les CSV de `database/equities` qu'un commit touche, et s'il est tronqué."""
    files = detail.get("files") or []
    names = [
        str(f.get("filename", "")).split("/")[-1]
        for f in files
        if str(f.get("filename", "")).startswith(EQUITIES_PREFIX)
        and str(f.get("filename", "")).endswith(".csv")
    ]
    return names, len(files) >= GITHUB_COMMIT_FILES_CAP


def resolve_file_snapshots(
    client: httpx.Client,
    filenames: list[str],
    folder_date: date,
    budget: int = GITHUB_API_BUDGET,
    abandon_after_days: int | None = None,
) -> tuple[dict[str, FileSnapshot], dict[str, Any]]:
    """Date du dernier commit de CHAQUE fichier amont, pas du dossier.

    **Le défaut que cette fonction supprime, mesuré le 2026-09-20.**
    `resolve_snapshot` rend la date du dernier commit touchant *le dossier*
    `database/equities`, et `build_rows` l'appliquait uniformément aux 85
    fichiers. Or les 85 fichiers n'ont pas le même âge : mesuré ce jour, ils
    s'étalent de **7 jours** (`NYQ`/`NMS`, commit du 2026-09-13) à **110 jours**
    (`BTS`, `NAE`, `OBB`, `OEM`, `OQX`, commit du 2026-06-02). `SAO.csv` — la
    tranche brésilienne que le screener sert depuis la PR #136 — date du
    2026-08-02, soit **49 jours**, et était annoncée à **7**. Une tranche datée
    **42 jours trop jeune**, sous un champ que l'API sert et que le front
    affiche.

    **La forme est dictée par le quota, qui est mesuré et pas supposé.** L'API
    GitHub anonyme plafonne à **60 requêtes par heure** (`/rate_limit`, mesuré
    le 2026-09-20). La forme évidente — un appel `?path=<fichier>` par
    fichier — en coûte **85**, donc ne tient pas dans le quota. Deux phases :

    1. **Marche descendante dans le journal du DOSSIER.** Un commit porte la
       liste des fichiers qu'il touche ; on remonte les commits du plus récent
       au plus ancien et on attribue la date du commit à tout fichier pas
       encore daté. Mesuré : **13 appels datent 79 fichiers sur 85**, `SAO.csv`
       compris, parce que les commits de FinanceDatabase sont des lots (un seul
       commit du 2026-08-02 touche 79 CSV).
    2. **Un appel nominatif par fichier restant.** Mesuré : **6 fichiers**, donc
       6 appels. La marche s'essouffle (un fichier tous les neuf commits après
       le 13e appel) là où l'appel nominatif en rend un par appel — d'où la
       bascule plutôt qu'une marche poursuivie.

    **Coût total mesuré : 21 appels pour 85 dates exactes**, contre 85 pour la
    forme naïve et 2 pour l'ancienne. Une fois par run trimestriel, jamais par
    requête HTTP servie.

    Ce qui reste sur la date du DOSSIER (budget épuisé, API en panne) est
    compté et rendu dans le second membre : c'est exactement le comportement
    d'avant ce chantier, donc aucune régression, et le run ne meurt pas pour un
    champ d'observabilité.

    **On constate en passant si l'amont a JAMAIS mis un fichier à jour**, et ce
    constat ne coûte aucun appel de plus. La phase 2 vise déjà exactement les
    fichiers candidats — ceux que la marche n'a pas atteints, donc les plus
    vieux — et `per_page=2` au lieu de `per_page=1` suffit à distinguer « un
    seul commit dans tout l'historique » de « au moins deux ». Un fichier daté
    par la marche à une date plus récente que `abandon_after_days` ne peut pas
    être abandonné, donc on ne dépense rien pour lui ; s'il est plus ancien, il
    reçoit sa confirmation nominative.

    Le fait enregistré est « jamais mis à jour », pas « abandonné » : le
    verdict croise ce fait avec l'âge et se dérive à la lecture, dans
    `app/models/universe.abandoned_slice_clause`.
    """
    remaining = set(filenames)
    dated: dict[str, FileSnapshot] = {}
    calls = 0
    truncated = 0
    walked = 0
    confirmed = 0
    today = datetime.now(timezone.utc).date()

    def _get(url: str) -> Any:
        nonlocal calls
        calls += 1
        resp = client.get(url, headers={"Accept": "application/vnd.github+json"})
        resp.raise_for_status()
        return resp.json()

    # Phase 1 — la marche descendante.
    try:
        log = _get(GITHUB_DIR_LOG_URL)
        for commit in log:
            if not remaining or walked >= WALK_MAX_COMMITS or calls >= budget:
                break
            detail = _get(GITHUB_COMMIT_DETAIL_URL.format(sha=commit["sha"]))
            walked += 1
            touched, was_truncated = _equities_csv_touched(detail)
            truncated += int(was_truncated)
            when = _commit_date(commit["commit"]["committer"]["date"])
            for name in touched:
                if name in remaining:
                    remaining.discard(name)
                    # La marche prouve qu'un commit existe, jamais qu'il est le
                    # seul : le doute va donc vers « entretenu ».
                    dated[name] = FileSnapshot(when, SNAPSHOT_SOURCE_COMMIT)
    except Exception as exc:  # noqa: BLE001 - l'observabilité ne tue pas le run
        logger.warning("Marche des commits interrompue (%s)", exc)

    def _too_old(when: date) -> bool:
        """Assez vieux pour que la question de l'abandon se pose."""
        return (
            abandon_after_days is not None
            and (today - when).days > abandon_after_days
        )

    # Phase 2 — un appel nominatif par fichier que la marche n'a pas atteint,
    # plus les rares que la marche a datés AU-DELÀ du seuil d'abandon : eux
    # seuls peuvent encore basculer, et il faut alors savoir combien de commits
    # ils portent.
    to_confirm = sorted(remaining) + sorted(
        name for name, snap in dated.items() if _too_old(snap.date)
    )
    for name in to_confirm:
        if calls >= budget:
            break
        try:
            commits = _get(GITHUB_FILE_COMMITS_URL.format(name=name))
        except Exception as exc:  # noqa: BLE001
            logger.warning("Date de %s indisponible (%s)", name, exc)
            continue
        if not commits:
            continue
        when = _commit_date(commits[0]["commit"]["committer"]["date"])
        # `per_page=2` : une seule ligne rendue ⇒ l'historique ENTIER du
        # fichier tient en un commit, l'amont ne l'a jamais mis à jour.
        source = (
            SNAPSHOT_SOURCE_NEVER_UPDATED
            if len(commits) == 1
            else SNAPSHOT_SOURCE_COMMIT
        )
        confirmed += int(source == SNAPSHOT_SOURCE_NEVER_UPDATED)
        dated[name] = FileSnapshot(when, source)

    fell_back = sorted(set(filenames) - set(dated))
    never_updated = sorted(
        name
        for name, snap in dated.items()
        if snap.source == SNAPSHOT_SOURCE_NEVER_UPDATED
    )
    stats = {
        "api_calls": calls,
        "budget": budget,
        "commits_walked": walked,
        "commits_truncated": truncated,
        "resolved": len(dated),
        "never_updated_upstream": never_updated,
        "fell_back_to_folder_date": fell_back,
    }
    if never_updated:
        logger.info(
            "%d fichier(s) dont l'amont n'a JAMAIS publié de mise à jour "
            "(un seul commit dans tout l'historique) : %s. Au-delà de %s jours "
            "d'âge, /health les nommera comme tranches abandonnées plutôt que "
            "de rougir `stale`.",
            len(never_updated),
            ", ".join(never_updated),
            abandon_after_days,
        )
    if fell_back:
        logger.warning(
            "%d fichier(s) non datés individuellement (%d appels sur un budget "
            "de %d) : repli sur la date du dossier %s — %s",
            len(fell_back),
            calls,
            budget,
            folder_date,
            ", ".join(fell_back[:10]),
        )
    return dated, stats


def parse_csv(text: str, filename: str) -> pd.DataFrame:
    """Parse un CSV du dataset.

    `keep_default_na=False` est OBLIGATOIRE : sans lui, pandas convertit le
    ticker « NA » (Nano Labs Ltd, NASDAQ) en NaN et la ligne est perdue
    silencieusement. Seule la chaîne vide vaut valeur manquante.
    """
    df = pd.read_csv(
        io.StringIO(text),
        dtype=str,
        keep_default_na=False,
        na_values=[""],
    )
    validate_columns(df, filename)
    return df


def validate_columns(df: pd.DataFrame, filename: str) -> None:
    """Échoue explicitement si une colonne attendue manque."""
    missing = [c for c in EXPECTED_COLUMNS if c not in df.columns]
    if missing:
        raise SchemaError(
            f"{filename} : colonnes attendues absentes {missing}. "
            f"Colonnes présentes : {list(df.columns)}. "
            "Le schéma amont a changé — aucune ligne n'a été insérée."
        )


def _clean(value: Any) -> str | None:
    """Normalise une cellule : valeur manquante -> None, jamais "" ni 0."""
    if value is None or pd.isna(value):
        return None
    text = str(value).strip()
    return text or None


def _as_bool(value: Any) -> bool:
    """Convertit la colonne texte `delisted` en booléen (défaut : non délisté)."""
    return str(value).strip().lower() == "true"


# Symboles de l'amont attribués au MAUVAIS ÉMETTEUR, écartés par leur nom.
#
# Ce registre ne corrige rien et n'invente rien : il REFUSE une ligne dont on a
# mesuré qu'elle nomme une société qui ne cote pas sous ce code. Une ligne
# absente est un trou ; une ligne présente sous un faux nom est une affirmation
# fausse, et elle est cherchable — c'est pire.
#
# Pourquoi ici et pas en base : `universe` est RÉGÉNÉRÉE par ce script, donc une
# correction écrite en base serait effacée au rafraîchissement suivant. Le refus
# doit vivre dans le code qui ingère, et il réutilise le mécanisme de rejet
# nominatif déjà en place pour les symboles absents et les doublons.
#
# N'y entre qu'un symbole dont la fausseté est MESURÉE et datée, jamais une
# intuition de ressemblance. Un test épingle chaque entrée : la retirer est un
# geste délibéré.
QUARANTINED_SYMBOLS: dict[str, str] = {
    # Mesuré le 2026-10-03 en production : `universe` portait cette ligne sous
    # le nom « Embraer S.A. », mais ce code appartient à EMBRAST — Embraer cote
    # EMBJ3. `cvm_financial_metrics` porte bien `EMBJ3.SA` (CNPJ
    # 07689002000189, code CVM 20087) et ne connaît `EMBR3.SA` sur AUCUNE ligne.
    # La garde à deux témoins de B3 refusait déjà sa capitalisation
    # (`b3_issuer_not_corroborated`), donc aucun CHIFFRE faux n'était servi ;
    # c'est le NOM qui l'était.
    "EMBR3.SA": "code attribué à EMBRAST, Embraer cote EMBJ3",
}


def build_rows(
    frames: list[tuple[str, pd.DataFrame]],
    snapshot_date: date,
    snapshot_date_source: str,
    file_snapshots: dict[str, FileSnapshot] | None = None,
    *,
    confirmed_at: date | None = None,
) -> tuple[list[dict[str, Any]], list[str]]:
    """Aplatit les CSV en lignes prêtes pour l'upsert.

    Retourne les lignes retenues et la liste NOMINATIVE des rejets. Une ligne
    est rejetée pour TROIS raisons, chacune nommée dans le journal : son symbole
    est absent/vide ; il figure dans `QUARANTINED_SYMBOLS` (attribué au mauvais
    émetteur) ; ou il double un symbole déjà vu (la première occurrence gagne)
    — `symbol` est la clé primaire. La quarantaine est testée AVANT le doublon,
    sinon la seconde occurrence d'un symbole faux sortirait sous l'étiquette
    « doublon » et sa vraie raison quitterait le journal.

    **`snapshot_date` date la DONNÉE, et la donnée d'une ligne est le FICHIER
    d'où elle vient.** `file_snapshots` porte, par fichier amont, la date du
    dernier commit de CE fichier (cf. `resolve_file_snapshots`) ; une ligne
    reçoit la date de son propre fichier. Un fichier absent de la table
    retombe sur `snapshot_date`, la date du dossier — le comportement d'avant
    ce chantier, conservé comme repli et jamais comme règle.

    **`snapshot_date_source` garde `github_commit` pour tout ce qui est
    entretenu**, et c'est ce qui protège le front. `ScreenerFooter.jsx` teste
    `snapshotDateSource !== 'github_commit'` pour afficher « la date du dataset
    amont n'a pas pu être lue » : lui servir une autre valeur sur une tranche
    normale lui ferait annoncer un échec de lecture là où la lecture a été plus
    FINE qu'avant. `github_commit` reste donc exact et majoritaire — c'est
    toujours la date d'un commit GitHub, simplement celui du fichier plutôt que
    celui du dossier. C'est la règle `ECB_MAIN_RATE` appliquée à une colonne.

    La seule autre valeur écrite ici, `github_commit_never_updated`, porte un
    fait mesuré sur **5 fichiers de 85** — l'amont ne les a jamais mis à jour.
    Elle n'atteint pas le front : `read_snapshot` écarte les tranches
    abandonnées, donc la source qu'il rend est toujours `github_commit`.

    **`confirmed_at` est la date de CE RUN, et elle est INJECTÉE.** C'est un
    fait positif et mesuré : *l'ingestion a réellement trouvé ce symbole dans
    les données amont*. L'horloge se lit UNE fois, chez `refresh()` — deux
    lectures, même toutes deux en UTC, pourraient dater deux lignes d'un même
    run de deux jours civils différents (back #145).

    **La clé est écrite MÊME quand la valeur est `None`**, et c'est le piège
    exact que `provenance` documente juste au-dessus : `build_upsert` construit
    son `set_` depuis TOUTES les colonnes de la table, donc une clé absente du
    lot ferait écrire `excluded.upstream_confirmed_at`, c'est-à-dire le défaut
    de la colonne, c'est-à-dire **`null` par-dessus une date déjà mesurée**. Une
    confirmation effacée ne se remarque pas — elle fait juste passer la ligne
    pour retirée au tour suivant.
    """
    rows: list[dict[str, Any]] = []
    rejected: list[str] = []
    seen: dict[str, str] = {}
    per_file = file_snapshots or {}

    for filename, df in frames:
        snap = per_file.get(filename)
        file_date = snap.date if snap else snapshot_date
        file_source = snap.source if snap else snapshot_date_source
        for record in df.to_dict("records"):
            symbol = _clean(record.get("symbol"))
            name = _clean(record.get("name"))
            if symbol is None:
                rejected.append(
                    f"{filename} : symbole absent (name={name!r}) — ligne ignorée"
                )
                continue
            # AVANT la déduplication, délibérément : si le doublon passait
            # d'abord, la seconde occurrence sortirait en « doublon ignoré » et
            # la vraie raison du refus disparaîtrait du journal.
            if symbol in QUARANTINED_SYMBOLS:
                rejected.append(
                    f"{filename} : symbole {symbol!r} en quarantaine "
                    f"({QUARANTINED_SYMBOLS[symbol]}, name={name!r}) — ligne ignorée"
                )
                continue
            if symbol in seen:
                rejected.append(
                    f"{filename} : symbole {symbol!r} déjà vu dans {seen[symbol]} "
                    f"(name={name!r}) — doublon ignoré"
                )
                continue
            seen[symbol] = filename
            rows.append(
                {
                    "symbol": symbol,
                    "name": name,
                    "sector": _clean(record.get("sector")),
                    "industry": _clean(record.get("industry")),
                    "country": _clean(record.get("country")),
                    "market_cap": _clean(record.get("market_cap")),
                    "exchange": _clean(record.get("exchange")),
                    "mic": _clean(record.get("mic")),
                    "summary": _clean(record.get("summary")),
                    "delisted": _as_bool(record.get("delisted")),
                    "snapshot_date": file_date,
                    "snapshot_date_source": file_source,
                    # **ÉCRITE EXPLICITEMENT, et pas laissée au défaut
                    # serveur.** Ce script est `ON CONFLICT DO UPDATE` : sans
                    # cette clé, `provenance` sortirait du `set_` et une ligne
                    # posée par `refresh_b3_universe` que FinanceDatabase
                    # rattraperait un jour garderait `b3_listed`, c'est-à-dire
                    # une provenance devenue FAUSSE. Et une provenance fausse
                    # ne se remarque pas, contrairement à une absente.
                    #
                    # Le cas arrivera : `docs/cvm-bresil.md` §6.3 dit que le
                    # trou est celui de l'amont, et un amont se répare.
                    "provenance": PROVENANCE_FINANCEDATABASE,
                    # L'INGESTION A VU L'AMONT PORTER CE SYMBOLE. Écrite
                    # explicitement, et pour la même raison que `provenance`
                    # juste au-dessus : omise, elle sortirait du `set_` de
                    # l'upsert et écraserait une date déjà mesurée par `null`.
                    "upstream_confirmed_at": confirmed_at,
                    # L'ISIN DE L'AMONT, lu dans le MÊME fichier que le
                    # secteur et le pays — aucun appel de plus. Écrit
                    # explicitement, et pour la TROISIÈME fois la même
                    # raison : omis du lot, il sortirait du `set_` de
                    # l'upsert et `excluded.isin` écraserait un ISIN déjà
                    # écrit par `null`.
                    #
                    # Une ligne amont sans ISIN reste à `null` — 25 % de
                    # l'univers est dans ce cas (74,54 % de couverture
                    # mesurée) — et jamais à la chaîne vide, qui
                    # deviendrait une clé de jointure partagée par un
                    # quart des symboles. `_clean` le garantit déjà.
                    "isin": _clean(record.get("isin")),
                }
            )
    return rows, rejected


def build_upsert(batch: list[dict[str, Any]], *, insert: Any = None):
    """Construit l'upsert idempotent : ON CONFLICT (symbol) DO UPDATE.

    `insert` est injectable **pour les tests seulement** — même seam que
    `scripts/refresh_b3_universe.build_upsert` et que le `limiter`
    d'`EDGARService` — pour que la sémantique de l'upsert se vérifie sur un
    moteur RÉEL et pas sur une chaîne SQL compilée. C'est ce qui permet de
    jouer deux ingestions de suite et de constater qu'une ligne non upsertée
    **garde** sa confirmation. En production, c'est toujours le dialecte
    Postgres.
    """
    if insert is None:
        from sqlalchemy.dialects.postgresql import insert as pg_insert

        insert = pg_insert
    stmt = insert(Universe).values(batch)
    updatable = {
        column.name: stmt.excluded[column.name]
        for column in Universe.__table__.columns
        if column.name != "symbol"
    }
    return stmt.on_conflict_do_update(index_elements=["symbol"], set_=updatable)


async def check_columns() -> list[str]:
    """Les colonnes manquantes d'`universe`. Vide si tout est là.

    Ne lève pas : l'appelant décide quoi en faire. Table absente ⇒ liste vide,
    parce que `create_all` la créera complète.
    """
    from sqlalchemy import inspect as sa_inspect

    if engine is None:
        raise RuntimeError("DATABASE_URL absente : ingestion impossible")

    def _columns(connection: Any) -> set[str]:
        inspector = sa_inspect(connection)
        if not inspector.has_table(Universe.__tablename__):
            return set()
        return {c["name"] for c in inspector.get_columns(Universe.__tablename__)}

    async with engine.connect() as conn:
        present = await conn.run_sync(_columns)
    if not present:
        return []
    return [name for name in REQUIRED_COLUMNS if name not in present]


async def upsert_rows(rows: list[dict[str, Any]]) -> tuple[int, int]:
    """Écrit les lignes en base. Retourne (insérées, mises à jour).

    **Refuse d'écrire tant qu'`upstream_confirmed_at` manque**, et rend le DDL.
    `build_upsert` nomme toutes les colonnes de la table : sans la garde,
    l'échec viendrait du driver, au milieu d'un lot de 1 000 lignes, en
    production.
    """
    from sqlalchemy import select

    from app.db.database import Base

    if engine is None:
        raise RuntimeError("DATABASE_URL absente : ingestion impossible")

    missing = await check_columns()
    if missing:
        raise SchemaError(
            "colonnes absentes de `universe` : "
            + ", ".join(missing)
            + ". `create_all` n'ajoute jamais une colonne à une table qui "
            "existe (docs/no-nominal-ddl.md). Le DDL à passer À LA MAIN, une "
            "fois, est une décision du product owner :\n\n"
            + REQUIRED_DDL
        )

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async with engine.begin() as conn:
        existing = set(
            (await conn.execute(select(Universe.symbol))).scalars().all()
        )
        inserted = sum(1 for row in rows if row["symbol"] not in existing)
        updated = len(rows) - inserted
        for start in range(0, len(rows), UPSERT_BATCH):
            await conn.execute(build_upsert(rows[start : start + UPSERT_BATCH]))
    return inserted, updated


async def refresh() -> int:
    """Exécute l'ingestion complète. Retourne le code de sortie du process.

    **L'horloge se lit ICI, une seule fois, en UTC.** C'est la date que chaque
    ligne retenue reçoit dans `upstream_confirmed_at` : deux lectures d'horloge
    pourraient dater deux lignes d'un même run de deux jours civils différents,
    et la référence du bloc servi est un `max()` sur cette colonne — donc un run
    à cheval sur minuit ferait passer la première moitié de l'univers pour
    retirée (back #145).
    """
    confirmed_at = datetime.now(timezone.utc).date()
    with httpx.Client(
        timeout=HTTP_TIMEOUT,
        follow_redirects=True,
        headers={"User-Agent": "FinTerminal/refresh_universe"},
    ) as client:
        files = list_equity_files(client)
        snapshot_date, snapshot_source = resolve_snapshot(client)
        file_snapshots, api_stats = resolve_file_snapshots(
            client,
            [meta["name"] for meta in files],
            snapshot_date,
            abandon_after_days=config.FRESHNESS_MAX_AGE_DAYS["universe"],
        )
        logger.info(
            "%d fichiers à ingérer, date du dossier=%s (%s) ; "
            "%d datés individuellement en %d appels API (budget %d, "
            "%d commits parcourus)",
            len(files),
            snapshot_date,
            snapshot_source,
            api_stats["resolved"],
            api_stats["api_calls"],
            api_stats["budget"],
            api_stats["commits_walked"],
        )
        if file_snapshots:
            logger.info(
                "Étalement des dates amont : la plus ancienne %s, la plus "
                "récente %s, %d dates distinctes",
                min(s.date for s in file_snapshots.values()),
                max(s.date for s in file_snapshots.values()),
                len({s.date for s in file_snapshots.values()}),
            )

        # Tout est téléchargé et validé AVANT la moindre écriture : une colonne
        # manquante dans le 84e fichier ne doit pas laisser 84 fichiers insérés.
        frames: list[tuple[str, pd.DataFrame]] = []
        for index, meta in enumerate(files, start=1):
            resp = client.get(meta["download_url"])
            resp.raise_for_status()
            frames.append((meta["name"], parse_csv(resp.text, meta["name"])))
            logger.info(
                "[%d/%d] %s : %d lignes",
                index,
                len(files),
                meta["name"],
                len(frames[-1][1]),
            )

    rows, rejected = build_rows(
        frames,
        snapshot_date,
        snapshot_source,
        file_snapshots,
        confirmed_at=confirmed_at,
    )
    try:
        inserted, updated = await upsert_rows(rows)
    finally:
        if engine is not None:
            await engine.dispose()

    for reason in rejected:
        logger.warning("REJET %s", reason)
    dates_written = {row["snapshot_date"] for row in rows}
    logger.info(
        "Ingestion terminée : %d insérées, %d mises à jour, %d rejetées, "
        "%d symbole(s) confirmé(s) en amont au %s "
        "(dates amont : %d distinctes, de %s à %s ; date du dossier=%s, "
        "source=%s, %d fichier(s) sur la date du dossier)",
        inserted,
        updated,
        len(rejected),
        len(rows),
        confirmed_at,
        len(dates_written),
        min(dates_written) if dates_written else None,
        max(dates_written) if dates_written else None,
        snapshot_date,
        snapshot_source,
        len(api_stats["fell_back_to_folder_date"]),
    )
    return 0


def main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    try:
        return asyncio.run(refresh())
    except SchemaError as exc:
        logger.error("ÉCHEC schéma : %s", exc)
        return 2
    except Exception as exc:  # noqa: BLE001 - le script doit échouer bruyamment
        logger.exception("ÉCHEC ingestion : %s", exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
