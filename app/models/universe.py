"""Constantes et modèles Pydantic de la couche UNIVERSE (découverte).

L'univers vient de FinanceDatabase (JerBouma, MIT). C'est une couche de
DÉCOUVERTE uniquement : aucun champ de ce dataset n'entre dans un calcul
financier ni dans un signal. La classification GICS y est approximée par la
communauté, et `market_cap` est une catégorie textuelle, jamais un montant.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Universe

# Nom de source remonté dans toutes les réponses de la couche universe.
UNIVERSE_SOURCE = "financedatabase"

# Taxonomie de `universe.sector`, NOMMÉE dans les payloads plutôt que devinée.
# GICS niveau 1, onze valeurs, toutes présentes dans l'univers — mesuré sur
# 112 671 lignes, 91,8 % couvertes (`docs/sector-exposure.md` §1). Un lecteur
# qui l'ignore croirait lire un GICS sous licence ; c'est une classification
# approximée par la communauté, datée par `snapshot_date`, et qui n'entre dans
# AUCUN calcul financier ni dans aucun signal — la ligne que le docstring de
# `Universe` trace déjà.
SECTOR_TAXONOMY = "gics_sector_level_1"


def clean_sector(raw: Any) -> str | None:
    """Le secteur d'une ligne d'univers, ou `None` — jamais une chaîne vide.

    `null` ≠ `""` dans les deux sens. L'univers du 2026-09-06 n'en porte AUCUNE
    (vérifié : `sector IS NOT NULL AND btrim(sector) = ''` rend 0), et c'est
    justement pourquoi la règle s'écrit maintenant : le jour où un
    rafraîchissement en produirait une, elle tomberait dans « inconnu » au lieu
    de fonder un douzième secteur sans nom, qui ne se filtre pas, ne se traduit
    pas, et ne se corrige pas.
    """
    if not isinstance(raw, str):
        return None
    return raw.strip() or None


# Origines possibles de snapshot_date, remontées telles quelles dans les réponses.
SNAPSHOT_SOURCE_COMMIT = "github_commit"
SNAPSHOT_SOURCE_RUN = "ingestion_run"

# Défaut du screener : cohérence avec le gate US-only des endpoints d'analyse.
DEFAULT_COUNTRY = "United States"

# Places de cotation US retenues par défaut, identifiées par leur MIC.
# `country` du dataset est le domicile de la société, pas le pays de cotation :
# 13 344 sociétés US actives cotent à Francfort, Stuttgart, Berlin, Mexico…
# Filtrer sur le MIC est le seul moyen d'obtenir « des actions US cotées aux US ».
# OTCM (OTC Bulletin Board) est volontairement exclu du défaut — trop bruité pour
# de la découverte long terme — mais reste en base, atteignable via `mic=OTCM`.
WHITELIST_MIC_US: frozenset[str] = frozenset(
    {"XNYS", "XNAS", "XASE", "ARCX", "BATS"}
)

# Places SECONDAIRES allemandes. Elles ne sont pas exclues — elles sont
# DÉPRIORISÉES au classement de la recherche par symbole.
#
# Mesuré dans `docs/phase0/brief_shariah_musaffa.md` §1.3 : les suffixes `.F`,
# `.SG`, `.BE`, `.MU`, `.DU` pèsent **35 466 lignes** de l'univers, soit près
# d'un tiers des 112 611, et ce sont « les mêmes émetteurs, cotés ailleurs ».
# AIXTRON à lui seul y occupe 9 lignes sur ses 17.
#
# Pourquoi déprioriser plutôt qu'exclure : un porteur d'une ligne de Francfort
# doit pouvoir la trouver. L'exclure la rendrait introuvable sans recours autre
# que de désactiver TOUT filtre de place. Le classement suffit à la faire
# passer sous les lignes principales, et ne perd rien.
SECONDARY_VENUE_MICS: frozenset[str] = frozenset(
    {"XFRA", "XBER", "XSTU", "XMUN", "XDUS", "XHAM", "XHAN"}
)

# Longueur maximale d'un terme de recherche. Un symbole de l'univers fait au
# plus 24 caractères ; au-delà, la requête ne peut rien matcher et n'a pas à
# atteindre la base.
SEARCH_MAX_LENGTH = 64

# Catégories de capitalisation, de la plus grande à la plus petite.
# Sert l'ordre d'affichage des options ; le dataset ne fournit aucun montant.
MARKET_CAP_ORDER: tuple[str, ...] = (
    "Mega Cap",
    "Large Cap",
    "Mid Cap",
    "Small Cap",
    "Micro Cap",
    "Nano Cap",
)

# Valeur littérale qui neutralise un filtre à défaut non nul (`country`, `mic`).
ALL_SENTINEL = "all"

PEERS_MAX = 10
SCREENER_DEFAULT_LIMIT = 50
SCREENER_MAX_LIMIT = 200

# Colonnes exigées dans chaque CSV source. Toute absence = échec d'ingestion.
EXPECTED_COLUMNS: tuple[str, ...] = (
    "symbol",
    "name",
    "summary",
    "sector",
    "industry",
    "exchange",
    "mic",
    "country",
    "market_cap",
    "delisted",
)


# Tri de référence de toute la couche universe.
#
# `COLLATE "C"` n'est pas cosmétique : la collation par défaut de la base
# (en_US.utf8 sur Railway) classe `NGL^B, NGL^C, NGL-PB, NGL-PC`, là où l'ordre
# binaire donne `NGL-PB, NGL-PC, NGL^B, NGL^C`. Un ordre qui dépend de la locale
# du serveur n'est pas un contrat d'API : il changerait si la base était recréée
# ailleurs, et la pagination reposerait sur une comparaison qui peut déclarer
# deux symboles distincts égaux. L'ordre binaire est total et reproductible.
SYMBOL_ORDER = Universe.symbol.collate("C").asc()


# Colonnes remontées en vue liste, partagées par le screener et les peers.
# `summary` (705 caractères en moyenne, 5 251 au maximum) est stocké en base
# mais exclu des listes : 200 résumés pèseraient ~140 Ko de réponse.
LIST_COLUMNS = (
    Universe.symbol,
    Universe.name,
    Universe.sector,
    Universe.industry,
    Universe.country,
    Universe.market_cap,
    Universe.exchange,
    Universe.mic,
)


async def read_snapshot(session: AsyncSession) -> tuple[Any, Any]:
    """Date du snapshot en base et son origine (None si l'univers est vide)."""
    row = (
        await session.execute(
            select(Universe.snapshot_date, Universe.snapshot_date_source).limit(1)
        )
    ).first()
    return (row[0], row[1]) if row else (None, None)


class UniverseItem(BaseModel):
    """Une ligne de l'univers en vue liste (le résumé long est exclu).

    Les champs financiers viennent de `financial_metrics`, jointe en LEFT :
    un émetteur sans métrique reste dans la liste avec des `null`, il n'est
    jamais écarté par la simple présence de la jointure.
    """

    symbol: str
    name: str | None = None
    sector: str | None = None
    industry: str | None = None
    country: str | None = None
    market_cap: str | None = None
    exchange: str | None = None
    mic: str | None = None

    fiscal_year: int | None = None
    fiscal_period_end: date | None = None
    roe: float | None = None
    roa: float | None = None
    net_margin: float | None = None
    operating_margin: float | None = None
    lt_debt_to_equity: float | None = None
    current_ratio: float | None = None
    revenue_cagr_3y: float | None = None
    revenue_cagr_5y: float | None = None
    net_income_cagr_3y: float | None = None


class ScreenerResponse(BaseModel):
    """Réponse de /api/v1/screener.

    `metrics_snapshot_date` date l'ingestion du bulk XBRL, distincte du
    `snapshot_date` de l'univers : les deux jeux se rafraîchissent
    indépendamment, en manuel, et confondre leurs dates masquerait un bulk
    périmé derrière un univers frais.
    """

    items: list[UniverseItem]
    total: int
    limit: int
    offset: int
    source: str = UNIVERSE_SOURCE
    snapshot_date: date | None = None
    snapshot_date_source: str | None = None
    metrics_snapshot_date: date | None = None
    metrics_source_snapshot: date | None = None


class MetricBounds(BaseModel):
    """Bornes observées d'une métrique, pour que le front calibre ses champs.

    `count` est le nombre d'émetteurs qui portent la métrique — un curseur
    calibré sur des bornes issues de 300 lignes ne se présente pas comme un
    curseur calibré sur 5 000.
    """

    min: float | None = None
    max: float | None = None
    count: int = 0


class ScreenerOptions(BaseModel):
    """Valeurs distinctes disponibles pour alimenter les dropdowns du front."""

    sector: list[str]
    industry: list[str]
    country: list[str]
    market_cap: list[str]
    exchange: list[str]
    mic: list[str]
    metrics: dict[str, MetricBounds] = {}
    source: str = UNIVERSE_SOURCE
    snapshot_date: date | None = None
    snapshot_date_source: str | None = None
    metrics_snapshot_date: date | None = None


class PeersResponse(BaseModel):
    """Réponse de /api/v1/ticker/{symbol}/peers (enveloppe ticker standard)."""

    symbol: str
    family: str = "peers"
    source: str = UNIVERSE_SOURCE
    data: list[UniverseItem]
    snapshot_date: date | None = None
    snapshot_date_source: str | None = None
    # Renseigné uniquement quand aucun pair n'est calculable (industrie ou pays
    # absent du dataset) : une liste vide n'est jamais rendue sans explication.
    reason: str | None = None
