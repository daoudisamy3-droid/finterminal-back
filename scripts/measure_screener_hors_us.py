"""Phase 0 — mesure la faisabilité d'un screener financier hors US.

**LECTURE SEULE.** Aucun `create_all`, aucun `INSERT`, aucun `UPDATE`. Le script
ouvre son propre moteur SQLAlchemy plutôt que d'appeler `app.db.init_db`, dont
le `create_all` toucherait le schéma de production.

Trois sous-commandes, parce que les trois mesures n'ont ni la même source ni le
même budget :

    python -m scripts.measure_screener_hors_us denominator    --out <fichier>
    python -m scripts.measure_screener_hors_us unit-cost      --out <fichier> [--symbols A,B]
    python -m scripts.measure_screener_hors_us random-success --out <fichier> [--n 25 --seed 0.77]

`denominator` compte les LIGNES et les ÉMETTEURS hors US dans `universe`, et
croise avec `financial_metrics` / `discovery_metrics` — les deux tables que les
huit bornes financières du screener interrogent. Un chantier dimensionné sur les
lignes serait dimensionné faux : une société occupe jusqu'à 17 lignes. Aucun
appel sortant, donc aucun budget à surveiller.

`unit-cost` mesure le coût du chemin de la PR #117 (`get_fundamentals_long` de
`YFinanceService`) sur un échantillon MODESTE, en COMPTANT les requêtes
sortantes plutôt qu'en les supposant : le compteur est posé sur la session
`curl_cffi` que le service passe à yfinance, donc il voit exactement ce qui part
sur le réseau. Yahoo n'a pas de limiteur dans ce dépôt — l'échantillon est
volontairement petit et le nombre d'appels émis est écrit dans la sortie.

`random-success` mesure le taux de réussite RÉEL sur un tirage ALÉATOIRE de
l'univers, par strates. C'est la mesure qui décide, et elle n'existait pas : le
« 31 sur 31 » de la PR #117 porte sur un panel CHOISI de grandes
capitalisations, là où un screener d'univers rencontre en masse des
nano-capitalisations, des lignes de gré à gré et des symboles en forme d'ISIN.

**Budget à connaître AVANT de lancer, faute de limiteur** : `random-success`
émet `3 strates x --n x 6` appels — 450 à `--n 25`. `unit-cost` en émet 72 sur
son panel par défaut (plus un de bootstrap sur le premier symbole).

**Toutes les sorties vont dans un fichier UTF-8**, jamais dans un `print` :
la console Windows est en cp1252 et un nom d'émetteur hors cp1252 lèverait
`UnicodeEncodeError` au milieu d'un run, c'est-à-dire entre la mesure et sa
lecture.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import time
from pathlib import Path
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, create_async_engine

# Places principales retenues pour la piste « liste de places principales » du
# §4. Une place PRINCIPALE au sens de ce document : la place où l'émetteur a son
# cours de référence. La liste est explicite et non déduite, parce qu'aucun
# champ de `universe` ne porte « principale » — et elle est mesurée telle quelle
# dans le rapport, pour qu'un lecteur puisse la contester ligne à ligne.
PRIMARY_VENUE_MICS: tuple[str, ...] = (
    "XLON",  # Londres
    "XPAR",  # Paris
    "XETR",  # Xetra
    "XAMS",  # Amsterdam
    "XBRU",  # Bruxelles
    "XLIS",  # Lisbonne
    "XMIL",  # Milan
    "XMAD",  # Madrid
    "XSWX",  # Suisse
    "XVTX",  # Suisse (blue chips)
    "XSTO",  # Stockholm
    "XCSE",  # Copenhague
    "XOSL",  # Oslo
    "XHEL",  # Helsinki
    "XICE",  # Reykjavik
    "XWBO",  # Vienne
    "XDUB",  # Dublin
    "XWAR",  # Varsovie
    "XPRA",  # Prague
    "XBUD",  # Budapest
    "XIST",  # Istanbul
    "XATH",  # Athènes
    "XJPX",  # Tokyo
    "XHKG",  # Hong Kong
    "XSHG",  # Shanghai
    "XSHE",  # Shenzhen
    "XTAI",  # Taipei
    "XKRX",  # Séoul
    "XNSE",  # Inde (NSE)
    "XBOM",  # Inde (BSE)
    "XSES",  # Singapour
    "XBKK",  # Bangkok
    "XIDX",  # Jakarta
    "XKLS",  # Kuala Lumpur
    "XPHS",  # Manille
    "XASX",  # Australie
    "XNZE",  # Nouvelle-Zélande
    "XTSE",  # Toronto
    "XTSX",  # Toronto Venture
    "BVMF",  # São Paulo
    "XBUE",  # Buenos Aires
    "XSGO",  # Santiago
    "XMEX",  # Mexico
    "XJSE",  # Johannesburg
    "XTAE",  # Tel-Aviv
    "XSAU",  # Riyad
    "XDFM",  # Dubaï
    "XADS",  # Abu Dhabi
    "XCAI",  # Le Caire
)

# Places US retenues par le défaut du screener (`WHITELIST_MIC_US`), recopiées
# ici pour que le script ne dépende pas d'un import applicatif : il doit pouvoir
# tourner sans que `app` soit importable.
US_VENUE_MICS: tuple[str, ...] = ("XNYS", "XNAS", "XASE", "ARCX", "BATS")

ENV_FILE = Path(r"C:\Users\daoud\dev\finterminal-back\.env")


# ---------------------------------------------------------------------------
# Environnement
# ---------------------------------------------------------------------------


def load_env_file(path: Path = ENV_FILE) -> None:
    """Charge `.env` sans écraser l'environnement déjà posé (`railway run`)."""
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def async_database_url() -> str:
    """`DATABASE_URL` ramenée au driver asyncpg. Lève si elle manque."""
    url = os.environ.get("DATABASE_URL", "")
    if not url:
        raise SystemExit("DATABASE_URL absente : impossible de mesurer.")
    if url.startswith("postgres://"):
        return url.replace("postgres://", "postgresql+asyncpg://", 1)
    if url.startswith("postgresql://"):
        return url.replace("postgresql://", "postgresql+asyncpg://", 1)
    return url


# ---------------------------------------------------------------------------
# Le dénominateur
# ---------------------------------------------------------------------------

# L'identité d'ÉMETTEUR est un PROXY, et il est nommé comme tel dans le rapport.
# `universe` ne porte ni ISIN ni LEI : le seul lien entre deux cotations du même
# émetteur est le nom. On le normalise (minuscules, espaces réduits) et on
# compte les distincts. Une ligne sans nom ne peut pas être regroupée et compte
# donc pour elle-même — la sous-estimation et la sur-estimation sont toutes deux
# mesurées plutôt que supposées.
ISSUER_KEY = "lower(regexp_replace(btrim(name), '\\s+', ' ', 'g'))"

NON_US_VENUE = "(mic is null or mic <> all(:us_mics))"
NON_US_VENUE_U = "(u.mic is null or u.mic <> all(:us_mics))"


async def scalar(conn: AsyncConnection, sql: str, **params: Any) -> Any:
    result = await conn.execute(text(sql), params)
    return result.scalar()


async def rows(conn: AsyncConnection, sql: str, **params: Any) -> list[tuple[Any, ...]]:
    result = await conn.execute(text(sql), params)
    return [tuple(r) for r in result.fetchall()]


async def measure_denominator(conn: AsyncConnection) -> list[str]:
    out: list[str] = []
    us = list(US_VENUE_MICS)
    primary = list(PRIMARY_VENUE_MICS)

    def add(label: str, value: Any) -> None:
        out.append(f"{label}\t{value}")

    out.append("## 1. Le dénominateur — lignes et émetteurs")
    add("universe.lignes", await scalar(conn, "select count(*) from universe"))
    add(
        "universe.lignes_delisted",
        await scalar(conn, "select count(*) from universe where delisted"),
    )
    add(
        "universe.lignes_sans_nom",
        await scalar(conn, "select count(*) from universe where name is null or btrim(name) = ''"),
    )
    add(
        "universe.emetteurs_proxy_nom",
        await scalar(conn, f"select count(distinct {ISSUER_KEY}) from universe where name is not null and btrim(name) <> ''"),
    )

    out.append("")
    out.append("### 1a. Deux définitions de « hors US », mesurées séparément")
    add(
        "lignes_place_US (mic in whitelist)",
        await scalar(conn, "select count(*) from universe where mic = any(:us_mics)", us_mics=us),
    )
    add(
        "lignes_place_hors_US",
        await scalar(conn, f"select count(*) from universe where {NON_US_VENUE}", us_mics=us),
    )
    add(
        "lignes_siege_US (country='United States')",
        await scalar(conn, "select count(*) from universe where country = 'United States'"),
    )
    add(
        "lignes_siege_hors_US",
        await scalar(conn, "select count(*) from universe where country is null or country <> 'United States'"),
    )
    add(
        "lignes_place_hors_US_ET_siege_hors_US",
        await scalar(
            conn,
            f"select count(*) from universe where {NON_US_VENUE} and (country is null or country <> 'United States')",
            us_mics=us,
        ),
    )
    add(
        "lignes_place_hors_US_MAIS_siege_US",
        await scalar(
            conn,
            f"select count(*) from universe where {NON_US_VENUE} and country = 'United States'",
            us_mics=us,
        ),
    )
    add(
        "lignes_mic_null",
        await scalar(conn, "select count(*) from universe where mic is null"),
    )

    out.append("")
    out.append("### 1b. Émetteurs distincts — le chiffre qui dimensionne le chantier")
    add(
        "emetteurs_place_hors_US",
        await scalar(
            conn,
            f"select count(distinct {ISSUER_KEY}) from universe where {NON_US_VENUE} and name is not null and btrim(name) <> ''",
            us_mics=us,
        ),
    )
    add(
        "emetteurs_place_hors_US_non_delisted",
        await scalar(
            conn,
            f"select count(distinct {ISSUER_KEY}) from universe where {NON_US_VENUE} and not delisted and name is not null and btrim(name) <> ''",
            us_mics=us,
        ),
    )
    add(
        "emetteurs_place_hors_US_sans_aucune_ligne_US",
        await scalar(
            conn,
            f"""
            select count(*) from (
                select {ISSUER_KEY} as k
                from universe
                where name is not null and btrim(name) <> ''
                group by 1
                having bool_and(mic is null or mic <> all(:us_mics))
            ) t
            """,
            us_mics=us,
        ),
    )
    add(
        "emetteurs_avec_AU_MOINS_une_ligne_US",
        await scalar(
            conn,
            f"""
            select count(*) from (
                select {ISSUER_KEY} as k
                from universe
                where name is not null and btrim(name) <> ''
                group by 1
                having bool_or(mic = any(:us_mics))
            ) t
            """,
            us_mics=us,
        ),
    )
    add(
        "lignes_par_emetteur_hors_US_max",
        await scalar(
            conn,
            f"""
            select max(n) from (
                select {ISSUER_KEY}, count(*) as n
                from universe
                where {NON_US_VENUE} and name is not null and btrim(name) <> ''
                group by 1
            ) t
            """,
            us_mics=us,
        ),
    )
    add(
        "lignes_par_emetteur_hors_US_mediane",
        await scalar(
            conn,
            f"""
            select percentile_cont(0.5) within group (order by n) from (
                select {ISSUER_KEY}, count(*) as n
                from universe
                where {NON_US_VENUE} and name is not null and btrim(name) <> ''
                group by 1
            ) t
            """,
            us_mics=us,
        ),
    )

    out.append("")
    out.append("### 1c. Contrôles nommés (le brief demande de tout revérifier)")
    add(
        "AIXTRON.lignes",
        await scalar(conn, "select count(*) from universe where name ilike 'AIXTRON%'"),
    )
    out.append(
        "AIXTRON.symboles\t"
        + ", ".join(
            f"{s}/{m}"
            for s, m in await rows(
                conn,
                "select symbol, coalesce(mic,'-') from universe where name ilike 'AIXTRON%' order by symbol",
            )
        )
    )
    add(
        "places_secondaires_DE.lignes (XFRA,XBER,XSTU,XMUN,XDUS,XHAM,XHAN)",
        await scalar(
            conn,
            "select count(*) from universe where mic in ('XFRA','XBER','XSTU','XMUN','XDUS','XHAM','XHAN')",
        ),
    )
    add(
        "places_secondaires_DE.emetteurs",
        await scalar(
            conn,
            f"select count(distinct {ISSUER_KEY}) from universe where mic in ('XFRA','XBER','XSTU','XMUN','XDUS','XHAM','XHAN') and name is not null and btrim(name) <> ''",
        ),
    )
    add("pays_distincts", await scalar(conn, "select count(distinct country) from universe where country is not null"))
    add("mics_distincts", await scalar(conn, "select count(distinct mic) from universe where mic is not null"))

    out.append("")
    out.append("## 2. Ce que les huit bornes financières couvrent réellement")
    add("financial_metrics.lignes", await scalar(conn, "select count(*) from financial_metrics"))
    add("discovery_metrics.lignes", await scalar(conn, "select count(*) from discovery_metrics"))
    add(
        "universe_joint_financial_metrics",
        await scalar(conn, "select count(*) from universe u join financial_metrics f on f.symbol = u.symbol"),
    )
    add(
        "universe_joint_fm_ET_place_hors_US",
        await scalar(
            conn,
            f"select count(*) from universe u join financial_metrics f on f.symbol = u.symbol where {NON_US_VENUE_U}",
            us_mics=us,
        ),
    )
    add(
        "universe_joint_dm_avec_market_cap",
        await scalar(
            conn,
            "select count(*) from universe u join discovery_metrics d on d.symbol = u.symbol where d.market_cap is not null",
        ),
    )
    add(
        "universe_joint_dm_market_cap_ET_place_hors_US",
        await scalar(
            conn,
            f"select count(*) from universe u join discovery_metrics d on d.symbol = u.symbol where d.market_cap is not null and {NON_US_VENUE_U}",
            us_mics=us,
        ),
    )
    for col in ("roe", "roa", "net_margin", "lt_debt_to_equity", "current_ratio", "revenue_cagr_3y", "net_income_cagr_3y"):
        add(
            f"financial_metrics.{col}_non_null",
            await scalar(conn, f"select count(*) from financial_metrics where {col} is not null"),
        )
    for col in ("market_cap", "dividend_yield", "piotroski", "altman_z2", "roic", "total_debt"):
        add(
            f"discovery_metrics.{col}_non_null",
            await scalar(conn, f"select count(*) from discovery_metrics where {col} is not null"),
        )

    out.append("")
    out.append("## 3. Répartition par pays (siège) — lignes et émetteurs, hors place US")
    out.append("pays\tlignes\temetteurs")
    for country, n, k in await rows(
        conn,
        f"""
        select coalesce(country,'(inconnu)'), count(*), count(distinct {ISSUER_KEY})
        from universe
        where {NON_US_VENUE}
        group by 1
        order by 2 desc
        """,
        us_mics=us,
    ):
        out.append(f"{country}\t{n}\t{k}")

    out.append("")
    out.append("## 4. Répartition par place (MIC) — lignes et émetteurs")
    out.append("mic\texchange\tlignes\temetteurs")
    for mic, exch, n, k in await rows(
        conn,
        f"""
        select coalesce(mic,'(null)'), coalesce(max(exchange),'-'), count(*), count(distinct {ISSUER_KEY})
        from universe
        group by 1
        order by 3 desc
        """,
    ):
        out.append(f"{mic}\t{exch}\t{n}\t{k}")

    out.append("")
    out.append("## 5. Les sous-ensembles candidats (§4 du rapport)")
    out.append("piste\tlignes\temetteurs")
    candidates: list[tuple[str, str, dict[str, Any]]] = [
        (
            "A. toute ligne de place hors US",
            f"{NON_US_VENUE}",
            {"us_mics": us},
        ),
        (
            "B. hors US, non delisted",
            f"{NON_US_VENUE} and not delisted",
            {"us_mics": us},
        ),
        (
            "C. hors US, place PRINCIPALE de la liste",
            "mic = any(:primary)",
            {"primary": primary},
        ),
        (
            "D. hors US, place principale, non delisted",
            "mic = any(:primary) and not delisted",
            {"primary": primary},
        ),
        (
            "E. hors US, place principale, non delisted, secteur renseigné",
            "mic = any(:primary) and not delisted and sector is not null and btrim(sector) <> ''",
            {"primary": primary},
        ),
        (
            "F. hors US, place principale, non delisted, categorie de taille Large/Mega",
            "mic = any(:primary) and not delisted and market_cap in ('Large Cap','Mega Cap')",
            {"primary": primary},
        ),
        (
            "G. hors US, place principale, non delisted, taille Mid/Large/Mega",
            "mic = any(:primary) and not delisted and market_cap in ('Mid Cap','Large Cap','Mega Cap')",
            {"primary": primary},
        ),
        (
            "H. hors US, place principale, non delisted, taille Mega seule",
            "mic = any(:primary) and not delisted and market_cap = 'Mega Cap'",
            {"primary": primary},
        ),
    ]
    for label, where, params in candidates:
        n = await scalar(conn, f"select count(*) from universe where {where}", **params)
        k = await scalar(
            conn,
            f"select count(distinct {ISSUER_KEY}) from universe where {where} and name is not null and btrim(name) <> ''",
            **params,
        )
        out.append(f"{label}\t{n}\t{k}")

    out.append("")
    out.append("### 5b. Catégories de taille de `universe` (texte, pas un montant)")
    out.append("categorie\tlignes_hors_US\temetteurs_hors_US")
    for cat, n, k in await rows(
        conn,
        f"""
        select coalesce(market_cap,'(null)'), count(*), count(distinct {ISSUER_KEY})
        from universe
        where {NON_US_VENUE}
        group by 1
        order by 2 desc
        """,
        us_mics=us,
    ):
        out.append(f"{cat}\t{n}\t{k}")

    out.append("")
    out.append("### 5c. La piste « déjà une capitalisation dans discovery_metrics »")
    add(
        "emetteurs_hors_US_avec_market_cap_dm",
        await scalar(
            conn,
            f"""
            select count(distinct {ISSUER_KEY})
            from universe u
            join discovery_metrics d on d.symbol = u.symbol
            where d.market_cap is not null
              and (u.mic is null or u.mic <> all(:us_mics))
              and u.name is not null and btrim(u.name) <> ''
            """,
            us_mics=us,
        ),
    )
    out.append(
        "exemples\t"
        + ", ".join(
            f"{s}({m})"
            for s, m in await rows(
                conn,
                """
                select u.symbol, coalesce(u.mic,'-')
                from universe u
                join discovery_metrics d on d.symbol = u.symbol
                where d.market_cap is not null
                  and (u.mic is null or u.mic <> all(:us_mics))
                order by d.market_cap desc
                limit 15
                """,
                us_mics=us,
            )
        )
    )

    out.append("")
    out.append("### 5e. Le proxy de nom, audité — les émetteurs les plus dupliqués")
    out.append("nom_normalise\tlignes_hors_US")
    for key, n in await rows(
        conn,
        f"""
        select {ISSUER_KEY}, count(*) as n
        from universe
        where {NON_US_VENUE} and name is not null and btrim(name) <> ''
        group by 1
        order by 2 desc
        limit 12
        """,
        us_mics=us,
    ):
        out.append(f"{key}\t{n}")

    out.append("")
    out.append("### 5f. Émetteurs SANS aucune ligne dans `financial_metrics`")
    add(
        "emetteurs_total_sans_fm",
        await scalar(
            conn,
            f"""
            select count(*) from (
                select {ISSUER_KEY} as k
                from universe u
                where u.name is not null and btrim(u.name) <> ''
                group by 1
                having count(*) filter (
                    where exists (select 1 from financial_metrics f where f.symbol = u.symbol)
                ) = 0
            ) t
            """,
        ),
    )
    add(
        "emetteurs_avec_au_moins_une_ligne_fm",
        await scalar(
            conn,
            f"""
            select count(*) from (
                select {ISSUER_KEY} as k
                from universe u
                where u.name is not null and btrim(u.name) <> ''
                group by 1
                having count(*) filter (
                    where exists (select 1 from financial_metrics f where f.symbol = u.symbol)
                ) > 0
            ) t
            """,
        ),
    )

    out.append("")
    out.append("### 5g. Ce que l'univers porte et qui ne répondra JAMAIS")
    # Diagnostic issu du §7 : les échecs du tirage aléatoire ne sont pas des
    # trous de couverture Yahoo, ce sont des lignes qui ne sont pas des actions
    # ou qui n'existent plus. Les compter change le dénominateur utile, donc le
    # coût du chantier — et se fait en SQL, gratuitement.
    add(
        "hors_US_vivant.symbole_en_forme_d_ISIN",
        await scalar(
            conn,
            f"select count(*) from universe where {NON_US_VENUE} and not delisted and symbol ~ '^[A-Z]{{2}}[0-9A-Z]{{9}}[0-9]'",
            us_mics=us,
        ),
    )
    add(
        "hors_US_vivant.symbole_de_10_caracteres_ou_plus_avant_le_suffixe",
        await scalar(
            conn,
            f"select count(*) from universe where {NON_US_VENUE} and not delisted and length(split_part(symbol,'.',1)) >= 10",
            us_mics=us,
        ),
    )
    add(
        "hors_US_vivant.ligne_internationale_de_Londres (0XXX.L / .IL)",
        await scalar(
            conn,
            f"select count(*) from universe where {NON_US_VENUE} and not delisted and symbol ~ '^0[0-9A-Z]{{2,3}}\\.(L|IL)$'",
            us_mics=us,
        ),
    )
    add(
        "hors_US_vivant.places_secondaires_DE",
        await scalar(
            conn,
            "select count(*) from universe where not delisted and mic in ('XFRA','XBER','XSTU','XMUN','XDUS','XHAM','XHAN')",
        ),
    )
    add(
        "hors_US_vivant.OTCM",
        await scalar(conn, "select count(*) from universe where not delisted and mic = 'OTCM'"),
    )
    add(
        "hors_US_vivant.sans_secteur",
        await scalar(
            conn,
            f"select count(*) from universe where {NON_US_VENUE} and not delisted and (sector is null or btrim(sector) = '')",
            us_mics=us,
        ),
    )

    out.append("")
    out.append("### 5d. Instantané des tables de métriques (fraîcheur)")
    add("financial_metrics.snapshot_date_max", await scalar(conn, "select max(snapshot_date) from financial_metrics"))
    add("discovery_metrics.bulk_snapshot_date_max", await scalar(conn, "select max(bulk_snapshot_date) from discovery_metrics"))
    add("universe.snapshot_date_max", await scalar(conn, "select max(snapshot_date) from universe"))
    return out


# ---------------------------------------------------------------------------
# Le coût unitaire
# ---------------------------------------------------------------------------

# Échantillon par défaut : douze cotations, quatre continents, trois cas de
# devise (`same`, `minor_unit`, `fx_needed`), une banque au bilan non classé, et
# deux petites capitalisations — le cas que le panel de la PR #117 ne portait
# pas et qui est précisément celui qu'un screener d'univers rencontrerait en
# masse. Douze et pas cent : Yahoo n'a pas de limiteur dans ce dépôt.
DEFAULT_SAMPLE: tuple[str, ...] = (
    "ASML.AS",
    "SAP.DE",
    "MC.PA",
    "RIO.L",
    "HSBA.L",
    "7203.T",
    "2330.TW",
    "BHP.AX",
    "NPN.JO",
    "VALE3.SA",
    "AIXA.DE",
    "IPS.PA",
)


class MemoryCache:
    """Cache en MÉMOIRE, strictement l'interface d'`app.cache.Cache`.

    Il existe pour que la phase « caché » mesure ce qu'elle prétend mesurer.
    Avec le `Cache` no-op du dépôt (`REDIS_URL` absente), un second appel refait
    les quatre requêtes : on aurait mesuré deux fois le cas à froid en croyant
    mesurer le cas chaud, **et doublé pour rien le nombre d'appels émis vers
    Yahoo**, que ce script existe justement pour borner. Un cache mémoire est
    plus rapide que Redis — le chiffre servi est donc un PLANCHER du cas caché,
    et c'est dit comme tel dans le rapport.
    """

    def __init__(self) -> None:
        self._store: dict[str, Any] = {}

    async def get(self, key: str) -> Any | None:
        return self._store.get(key)

    async def set(self, key: str, value: Any, ttl: int) -> None:
        self._store[key] = value

    async def delete(self, key: str) -> None:
        self._store.pop(key, None)

    @staticmethod
    def build_key(namespace: str, *parts: Any) -> str:
        from app.cache import Cache

        return Cache.build_key(namespace, *parts)


async def measure_unit_cost(symbols: tuple[str, ...]) -> list[str]:
    """Coût à FROID puis à CHAUD du chemin de la PR #117, appels comptés."""
    from app.services.yfinance_service import YFinanceService

    out: list[str] = []
    out.append("## 6. Le coût unitaire du chemin de la PR #117")
    out.append(
        "Compteur posé sur la session `curl_cffi` que `YFinanceService` passe à "
        "yfinance : il voit exactement ce qui part sur le réseau, méthode par "
        "méthode, plutôt que de supposer un nombre d'appels."
    )
    out.append("")

    service = YFinanceService(MemoryCache())  # type: ignore[arg-type]
    session = service.session
    counter: dict[str, Any] = {"n": 0, "urls": []}

    def wrap(name: str) -> None:
        original = getattr(session, name)

        def counted(*args: Any, **kwargs: Any) -> Any:
            counter["n"] += 1
            url = args[0] if args else kwargs.get("url", "?")
            counter["urls"].append(f"{name.upper()} {str(url).split('?')[0]}")
            return original(*args, **kwargs)

        setattr(session, name, counted)

    for method in ("get", "post", "request"):
        if hasattr(session, method):
            wrap(method)

    out.append("symbole\tphase\tsecondes\tappels\texercices\tconcepts_servis\tdevise_pub")
    total_calls = 0
    cold: list[float] = []
    warm: list[float] = []
    failures: list[str] = []

    for symbol in symbols:
        for phase in ("froid", "cache"):
            counter["n"] = 0
            counter["urls"] = []
            started = time.perf_counter()
            try:
                payload = await service.get_fundamentals_long(symbol)
                elapsed = time.perf_counter() - started
                served = sum(
                    1
                    for v in payload.get("concepts", {}).values()
                    if isinstance(v, dict) and v.get("series")
                )
                years = max(
                    (
                        len(v.get("series", []))
                        for v in payload.get("concepts", {}).values()
                        if isinstance(v, dict)
                    ),
                    default=0,
                )
                currency = payload.get("reporting_currency") or payload.get("currency") or "?"
            except Exception as exc:  # noqa: BLE001
                elapsed = time.perf_counter() - started
                served = -1
                years = -1
                currency = f"ECHEC:{type(exc).__name__}"
                failures.append(f"{symbol}/{phase}: {type(exc).__name__}: {str(exc)[:120]}")
            total_calls += counter["n"]
            out.append(
                f"{symbol}\t{phase}\t{elapsed:.3f}\t{counter['n']}\t{years}\t{served}\t{currency}"
            )
            if phase == "froid":
                cold.append(elapsed)
                out.append("  urls\t" + " | ".join(counter["urls"]))
            else:
                warm.append(elapsed)

    await service.close()

    out.append("")
    out.append(f"appels_sortants_Yahoo_emis_total\t{total_calls}")
    if cold:
        ordered = sorted(cold)
        out.append(f"froid_min\t{ordered[0]:.3f}")
        out.append(f"froid_mediane\t{ordered[len(ordered) // 2]:.3f}")
        out.append(f"froid_max\t{ordered[-1]:.3f}")
        out.append(f"froid_moyenne\t{sum(cold) / len(cold):.3f}")
        out.append(f"froid_somme\t{sum(cold):.3f}")
    if warm:
        out.append(f"cache_moyenne\t{sum(warm) / len(warm):.4f}")
        out.append(f"cache_max\t{max(warm):.4f}")
    if failures:
        out.append("")
        out.append("### Échecs (comptés, jamais masqués)")
        out.extend(failures)
    return out


# ---------------------------------------------------------------------------
# Le taux de RÉUSSITE sur un échantillon ALÉATOIRE de l'univers
# ---------------------------------------------------------------------------


async def draw_random_sample(
    conn: AsyncConnection, where: str, n: int, seed: float, **params: Any
) -> list[tuple[str, str, str]]:
    """Tire `n` symboles au hasard, un par ÉMETTEUR, de façon reproductible.

    `setseed` fixe le tirage : un échantillon non reproductible ne se recoupe
    pas, et un chiffre qu'on ne peut pas refaire n'est pas une mesure.
    """
    await conn.execute(text("select setseed(:s)"), {"s": seed})
    result = await conn.execute(
        text(
            f"""
            select symbol, coalesce(mic, '-'), coalesce(market_cap, '(null)')
            from (
                select symbol, mic, market_cap,
                       row_number() over (
                           partition by {ISSUER_KEY} order by random()
                       ) as rn
                from universe
                where {where} and name is not null and btrim(name) <> ''
            ) t
            where rn = 1
            order by random()
            limit :n
            """
        ),
        {**params, "n": n},
    )
    return [(r[0], r[1], r[2]) for r in result.fetchall()]


async def measure_random_success(
    conn: AsyncConnection, n_per_stratum: int, seed: float
) -> list[str]:
    """Le taux de réussite RÉEL, sur un tirage aléatoire et non sur un panel.

    C'est la mesure qui décide, et elle n'existait pas : le « 31 sur 31 » de la
    PR #117 porte sur un panel CHOISI de grandes capitalisations. Un screener
    d'univers rencontre en masse des nano-capitalisations, et la question est de
    savoir ce que la source en sert.
    """
    from app.services.yfinance_service import YFinanceService

    us = list(US_VENUE_MICS)
    primary = list(PRIMARY_VENUE_MICS)

    strata: list[tuple[str, str, dict[str, Any]]] = [
        (
            "tout_hors_US_vivant",
            f"{NON_US_VENUE} and not delisted",
            {"us_mics": us},
        ),
        (
            "place_principale_vivant",
            "mic = any(:primary) and not delisted",
            {"primary": primary},
        ),
        (
            "place_principale_Large_Mega",
            "mic = any(:primary) and not delisted and market_cap in ('Large Cap','Mega Cap')",
            {"primary": primary},
        ),
    ]

    out: list[str] = []
    out.append("## 7. Taux de réussite sur un tirage ALÉATOIRE de l'univers")
    out.append(
        f"Tirage reproductible (`setseed({seed})`), un symbole par émetteur, "
        f"{n_per_stratum} par strate."
    )
    out.append("")

    service = YFinanceService(MemoryCache())  # type: ignore[arg-type]
    session = service.session
    counter: dict[str, Any] = {"n": 0}

    def wrap(name: str) -> None:
        original = getattr(session, name)

        def counted(*args: Any, **kwargs: Any) -> Any:
            counter["n"] += 1
            return original(*args, **kwargs)

        setattr(session, name, counted)

    for method in ("get", "post", "request"):
        if hasattr(session, method):
            wrap(method)

    total_calls = 0
    for label, where, params in strata:
        sample = await draw_random_sample(conn, where, n_per_stratum, seed, **params)
        out.append(f"### Strate `{label}` — {len(sample)} symboles tirés")
        out.append("symbole\tmic\ttaille\tstatut\tsecondes\tappels\texercices\tconcepts\tdevise\toctets_json")
        served_ok = 0
        concepts_seen: list[int] = []
        years_seen: list[int] = []
        sizes: list[int] = []
        times: list[float] = []
        for symbol, mic, cap in sample:
            counter["n"] = 0
            started = time.perf_counter()
            status = "ok"
            years = 0
            concepts_n = 0
            currency = "-"
            size = 0
            try:
                payload = await service.get_fundamentals_long(symbol)
                concepts = payload.get("concepts") or {}
                concepts_n = sum(
                    1 for v in concepts.values() if isinstance(v, dict) and v.get("series")
                )
                years = max(
                    (
                        len(v.get("series") or [])
                        for v in concepts.values()
                        if isinstance(v, dict)
                    ),
                    default=0,
                )
                currency = (
                    payload.get("reporting_currency") or payload.get("currency") or "?"
                )
                size = len(json.dumps(payload, default=str).encode("utf-8"))
                if concepts_n > 0:
                    served_ok += 1
                    concepts_seen.append(concepts_n)
                    years_seen.append(years)
                    sizes.append(size)
                else:
                    status = "vide"
            except Exception as exc:  # noqa: BLE001
                status = f"ECHEC:{type(exc).__name__}"
            elapsed = time.perf_counter() - started
            times.append(elapsed)
            total_calls += counter["n"]
            out.append(
                f"{symbol}\t{mic}\t{cap}\t{status}\t{elapsed:.3f}\t{counter['n']}\t"
                f"{years}\t{concepts_n}\t{currency}\t{size}"
            )
        out.append("")
        n = len(sample) or 1
        out.append(f"{label}.servis\t{served_ok}/{len(sample)}\t{100.0 * served_ok / n:.1f}%")
        if concepts_seen:
            ordered = sorted(concepts_seen)
            out.append(f"{label}.concepts_mediane\t{ordered[len(ordered) // 2]}")
            out.append(f"{label}.concepts_min\t{ordered[0]}")
        if years_seen:
            ordered_y = sorted(years_seen)
            out.append(f"{label}.exercices_mediane\t{ordered_y[len(ordered_y) // 2]}")
            out.append(f"{label}.exercices_min\t{ordered_y[0]}")
        if sizes:
            out.append(f"{label}.octets_json_mediane\t{sorted(sizes)[len(sizes) // 2]}")
            out.append(f"{label}.octets_json_max\t{max(sizes)}")
        if times:
            ordered_t = sorted(times)
            out.append(f"{label}.secondes_mediane\t{ordered_t[len(ordered_t) // 2]:.3f}")
            out.append(f"{label}.secondes_moyenne\t{sum(times) / len(times):.3f}")
            out.append(f"{label}.secondes_max\t{ordered_t[-1]:.3f}")
        out.append("")

    await service.close()
    out.append(f"appels_sortants_Yahoo_emis_total\t{total_calls}")
    return out


# ---------------------------------------------------------------------------
# La source en MASSE hors US — filings.xbrl.org, mesuré de première main
# ---------------------------------------------------------------------------

# Pays sondés : les 27 de l'UE plus l'EEE, le Royaume-Uni et l'Ukraine. La liste
# est explicite parce que l'API ne publie pas d'agrégat par pays : le compte se
# lit dans `meta.count` d'une requête filtrée par pays, une par pays.
ESEF_COUNTRIES: tuple[str, ...] = (
    "FR", "DE", "IT", "ES", "NL", "BE", "SE", "DK", "FI", "NO", "PL", "AT",
    "PT", "IE", "GR", "LU", "CZ", "HU", "UA", "GB", "IS", "LT", "EE", "LV",
    "RO", "BG", "HR", "SI", "SK", "CY", "MT", "LI",
)


def measure_mass_source() -> list[str]:
    """Ce que `filings.xbrl.org` sert vraiment, mesuré et non lu sur une page.

    C'est le seul candidat sérieux au rôle de `companyfacts.zip` hors US : l'index
    des dépôts **ESEF** (iXBRL, obligatoire depuis 2021 pour tout émetteur d'un
    marché réglementé de l'UE), tenu par XBRL International. Ce qu'il faut savoir
    avant de conclure : combien de dépôts, combien d'entités, quelle répartition,
    et **la taille d'un rapport** — parce que c'est elle qui dit s'il existe un
    téléchargement en masse ou seulement 25 000 téléchargements unitaires.

    Aucune clé, aucun quota annoncé. Le nombre d'appels émis est écrit en sortie.
    """
    import json as _json
    import urllib.error
    import urllib.request

    base = "https://filings.xbrl.org/api"

    def fetch(url: str) -> tuple[Any, int, int]:
        request = urllib.request.Request(
            url, headers={"User-Agent": "finterminal-phase0-measure"}
        )
        with urllib.request.urlopen(request, timeout=60) as response:
            raw = response.read()
            return _json.loads(raw.decode("utf-8")), response.status, len(raw)

    def api(path: str) -> str:
        return f"{base}/{path}".replace("[", "%5B").replace("]", "%5D")

    out: list[str] = []
    out.append("## 5. La source en masse hors US — `filings.xbrl.org`, mesuré")
    out.append("")
    calls = 0

    for label, path in (
        ("filings.meta.count", "filings?page[size]=1"),
        ("entities.meta.count", "entities?page[size]=1"),
    ):
        try:
            payload, status, size = fetch(api(path))
            calls += 1
            out.append(f"{label}\t{payload.get('meta', {}).get('count')}\tHTTP {status}\t{size} o")
        except Exception as exc:  # noqa: BLE001
            out.append(f"{label}\tECHEC\t{type(exc).__name__}: {str(exc)[:120]}")

    out.append("")
    out.append("pays\tdepots_indexes")
    total = 0
    for country in ESEF_COUNTRIES:
        try:
            payload, _status, _size = fetch(
                api(f"filings?page[size]=1&filter[country]={country}")
            )
            calls += 1
            count = payload.get("meta", {}).get("count", 0)
        except Exception as exc:  # noqa: BLE001
            count = f"ECHEC:{type(exc).__name__}"
        out.append(f"{country}\t{count}")
        if isinstance(count, int):
            total += count
        time.sleep(0.15)
    out.append(f"TOTAL_pays_sondes\t{total}")

    out.append("")
    out.append("### Un rapport, pesé — c'est ce qui dit s'il y a un accès en MASSE")
    try:
        payload, _status, _size = fetch(api("filings?page[size]=5"))
        calls += 1
        for item in payload.get("data", []):
            attrs = item.get("attributes", {})
            json_url = attrs.get("json_url")
            out.append(
                f"depot\t{attrs.get('country')}\t{attrs.get('period_end')}\t"
                f"json_url={json_url}\tpackage_url={attrs.get('package_url')}"
            )
            if not json_url:
                continue
            started = time.perf_counter()
            try:
                request = urllib.request.Request(
                    f"https://filings.xbrl.org{json_url}",
                    headers={"User-Agent": "finterminal-phase0-measure"},
                )
                with urllib.request.urlopen(request, timeout=60) as response:
                    body = response.read()
                calls += 1
                out.append(
                    f"  rapport_xbrl_json\t{len(body)} octets\t"
                    f"{time.perf_counter() - started:.3f} s"
                )
            except Exception as exc:  # noqa: BLE001
                out.append(f"  rapport_xbrl_json\tECHEC\t{type(exc).__name__}")
            time.sleep(0.2)
    except Exception as exc:  # noqa: BLE001
        out.append(f"echantillon\tECHEC\t{type(exc).__name__}: {str(exc)[:120]}")

    out.append("")
    out.append(f"appels_emis_vers_filings.xbrl.org\t{calls}")
    return out


# ---------------------------------------------------------------------------


async def amain() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "mode", choices=("denominator", "unit-cost", "random-success", "mass-source")
    )
    parser.add_argument("--out", required=True, help="fichier de sortie UTF-8")
    parser.add_argument("--symbols", default="", help="échantillon, séparé par des virgules")
    parser.add_argument("--n", type=int, default=20, help="taille de strate (random-success)")
    parser.add_argument("--seed", type=float, default=0.42, help="graine du tirage")
    args = parser.parse_args()

    load_env_file()

    if args.mode == "mass-source":
        lines = measure_mass_source()
    elif args.mode in ("denominator", "random-success"):
        engine = create_async_engine(async_database_url(), pool_pre_ping=True)
        try:
            async with engine.connect() as conn:
                if args.mode == "denominator":
                    lines = await measure_denominator(conn)
                else:
                    lines = await measure_random_success(conn, args.n, args.seed)
        finally:
            await engine.dispose()
    else:
        sample = tuple(s.strip() for s in args.symbols.split(",") if s.strip()) or DEFAULT_SAMPLE
        lines = await measure_unit_cost(sample)

    Path(args.out).write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    asyncio.run(amain())
