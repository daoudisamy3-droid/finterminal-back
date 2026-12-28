"""Constantes et modèles Pydantic de la couche UNIVERSE (découverte).

L'univers vient de FinanceDatabase (JerBouma, MIT). C'est une couche de
DÉCOUVERTE uniquement : aucun champ de ce dataset n'entre dans un calcul
financier ni dans un signal. La classification GICS y est approximée par la
communauté, et `market_cap` est une catégorie textuelle, jamais un montant.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any

from pydantic import BaseModel
from sqlalchemy import and_, func, not_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app import config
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

# Un fichier amont dont l'historique ENTIER tient en un seul commit : l'amont
# l'a écrit une fois et n'y est jamais revenu.
#
# **C'est un FAIT MESURÉ, pas un verdict.** Le nom dit ce qu'on a constaté —
# l'amont n'a jamais mis ce fichier à jour — et pas ce qu'on en conclut. Le
# verdict « tranche abandonnée » croise ce fait avec l'âge, et il est DÉRIVÉ à
# la lecture dans `/health`, jamais stocké : c'est l'arbitrage de `halal_status`
# et du bloc `freshness` lui-même, où un booléen de péremption stocké serait
# faux dès le lendemain.
#
# Mesuré le 2026-09-20, ce fait sépare exactement ce qu'il doit séparer. Les
# six fichiers créés par le lot du 2026-06-02 : `SAP.csv` a reçu un second
# commit le 2026-07-12, les cinq autres (`BTS`, `NAE`, `OBB`, `OEM`, `OQX`)
# jamais. Et la TAILLE ne sépare rien — `SAT.csv` pèse 258 octets, moins que
# `NAE.csv` (260), et porte deux commits : une petite place entretenue reste
# entretenue.
SNAPSHOT_SOURCE_NEVER_UPDATED = "github_commit_never_updated"

# La date d'une ligne venue de l'annuaire B3 est celle de SON INGESTION, et ce
# n'est pas un échec de lecture : c'est la nature de la source.
#
# **B3 ne date pas son annuaire**, et c'est mesuré (`docs/b3-universe.md` §3).
# Des 23 clés que `GetDetail` sert, deux portent une date et aucune ne date le
# jeu : `lastDate` horodate la FICHE — 131 valeurs distinctes sur 134 fiches,
# toutes du jour de la mesure — et `dateQuotation` est la date de PREMIÈRE
# cotation de la ligne (`07/09/1971` sur certaines). Aucune ne peut jouer le
# rôle de `snapshot_date`.
#
# **Valeur NEUVE, et surtout pas `SNAPSHOT_SOURCE_RUN`.** Celle-là signifie
# « l'API GitHub était indisponible, on s'est rabattu sur la date du jour » —
# un incident. La réutiliser ferait lire un fonctionnement normal comme une
# panne, et c'est exactement ce que le front faisait en testant l'inégalité au
# chemin heureux plutôt que la valeur d'échec.
SNAPSHOT_SOURCE_B3 = "b3_get_detail_run"

# QUI A FOURNI LA LIGNE — une question différente de « comment connaît-on sa
# DATE », à laquelle `snapshot_date_source` répond.
#
# Les confondre est exactement ce que la PR #136 a refusé en servant
# `metrics_source` par ligne plutôt qu'en déduisant la source du suffixe du
# symbole. `universe` porte 1 453 lignes `.SA` venues de FinanceDatabase, dont
# 659 BDR : le suffixe de cotation ne dit rien de l'origine de la ligne.
PROVENANCE_FINANCEDATABASE = "financedatabase"
PROVENANCE_B3_LISTED = "b3_listed"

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
#
# **`isin` est exigée depuis le 2026-11-01, et l'exigence est le point.**
# L'amont la publie sur 95 192 de ses 121 559 lignes, et c'est elle qui porte
# `isin_exact`, la méthode de rapprochement la plus forte de la liste
# d'exclusion. Si l'amont cessait de la servir, `build_rows` écrirait `null`
# partout et le prochain recalcul ferait disparaître 1 459 rapprochements
# **sans aucune erreur** — un titre exclu redeviendrait proposable en silence.
# Exigée, elle fait échouer l'ingestion avant la première insertion, ce qui est
# exactement ce que cette liste existe pour faire.
#
# Les quatre autres identifiants du même fichier (`cusip`, `figi`,
# `composite_figi`, `shareclass_figi`) ne sont PAS exigés : personne ne les lit,
# et exiger une colonne qu'on jette ferait échouer l'ingestion pour rien.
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
    "isin",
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


def abandoned_slice_clause(today: date):
    """La clause SQL qui isole les tranches amont ABANDONNÉES.

    **Deux faits différents méritaient deux champs.** `stale` veut dire « notre
    rafraîchissement est en retard » — c'est ce que `scripts/check_schedules.py`
    lit et ce sur quoi on agit. Une tranche dont l'historique amont tient en un
    seul commit ne dit pas ça : elle dit que **l'amont a abandonné cette
    place**, et aucun `refresh_universe` n'y changera jamais rien. Les fondre
    sous un seul mot donnerait une alerte perpétuelle et inagissable, qui
    détruirait la seule qui marche.

    Le critère croise donc **deux mesures** :

    1. l'amont n'a jamais mis ce fichier à jour (`SNAPSHOT_SOURCE_NEVER_UPDATED`,
       constaté à l'ingestion) ;
    2. son âge dépasse le seuil de péremption du jeu — **le même seuil, 100
       jours, pas un second seuil de complaisance**.

    Les deux sont nécessaires : un fichier jamais mis à jour mais RÉCENT n'est
    pas abandonné, il vient d'être créé. Mesuré le 2026-09-20, le croisement
    retient exactement 5 fichiers sur 85 — `BTS`, `NAE`, `OBB`, `OEM`, `OQX`,
    soit **7 lignes sur 112 688** — et laisse dehors `SAP.csv`, né dans le même
    lot du 2026-06-02 mais revu le 2026-07-12.

    **Le verdict est dérivé à la lecture**, d'où le `today` en paramètre : une
    tranche entretenue qui franchit le seuil doit rougir `stale` le jour même,
    sans attendre une réingestion.
    """
    floor = today - timedelta(days=config.FRESHNESS_MAX_AGE_DAYS["universe"])
    return and_(
        Universe.snapshot_date_source == SNAPSHOT_SOURCE_NEVER_UPDATED,
        Universe.snapshot_date < floor,
    )


# Le bloc `withdrawn_slices` de `/health` n'a RIEN pu mesurer : la colonne
# existe mais aucune ingestion ne l'a encore écrite sur ce périmètre. C'est
# l'état de la production entre l'`ALTER TABLE` et le premier
# `refresh_universe`, et il ne doit surtout pas se lire « 0 ligne retirée ».
UPSTREAM_NEVER_MEASURED = "never_measured"


def upstream_reference_select(scope: Any = None):
    """`max(upstream_confirmed_at)` sur un périmètre : la date de la dernière
    ingestion qui a réellement confirmé au moins un symbole.

    **Le périmètre DOIT être filtré par provenance**, et c'est la leçon exacte
    que `_FRESHNESS_FILTERS` et `_SNAPSHOT_FILTERS` portent déjà pour
    `universe` : les 128 lignes `provenance='b3_listed'` n'ont aucune
    confirmation amont — `refresh_b3_universe` est un autre ingesteur et
    FinanceDatabase ne porte pas ces symboles — donc les laisser entrer ne
    décalerait pas la référence (elles sont `null`) mais les ferait compter
    parmi les lignes retirées, en nommant une place que l'amont n'a jamais eu à
    publier.

    `None` quand rien n'a jamais été confirmé : pas de référence, donc **pas de
    verdict**, et le bloc le dit sous `UPSTREAM_NEVER_MEASURED`.
    """
    query = select(func.max(Universe.upstream_confirmed_at))
    if scope is not None:
        query = query.where(scope)
    return query


def withdrawn_from_upstream_clause(reference: date):
    """La clause SQL qui isole les lignes que la dernière ingestion n'a pas vues.

    **Le fait, et il est positif de l'autre côté.** `refresh_universe` upserte
    (`ON CONFLICT (symbol) DO UPDATE`) et **n'efface jamais rien** : une ligne
    que l'amont ne porte plus n'est pas upsertée, donc sa confirmation reste
    celle d'un run antérieur — ou reste `null` si elle n'a jamais été confirmée.
    L'écart avec `reference`, la dernière confirmation observée sur le même
    périmètre, EST l'absence.

    **Pourquoi `null` entre dans la clause alors que `null` veut dire « jamais
    mesuré ».** Parce que les deux ne sont pas en contradiction ici, et c'est
    mesuré : `build_rows` bâtit une ligne pour CHAQUE enregistrement de CHAQUE
    fichier amont, quelle que soit la date de commit du fichier. Donc après une
    ingestion aboutie, tout symbole présent en amont porte la date du run, et
    une confirmation `null` sur ce périmètre signifie « pas vu par ce run ».
    Recoupement sur la production du 2026-10-10 : le run a écrit **122 786**
    lignes (14 279 + 108 507, journalisées) pour **127 015** lignes de la
    provenance, soit **4 229** lignes non confirmées — et **60 des 62 places**
    concernées portent AUSSI des lignes datées de la fenêtre du run, donc leur
    fichier a bien été lu.

    Le bloc servi distingue malgré tout les deux populations
    (`rows_never_confirmed`) : « jamais confirmée » et « confirmée puis perdue »
    sont deux histoires d'observation, et seule la seconde a été VUE disparaître.

    **Le verdict est dérivé à la lecture**, d'où la `reference` en paramètre :
    un booléen écrit en base serait faux dès le lendemain, puisqu'une ligne peut
    REVENIR — mesuré, `BTS`, `OEM` et `OQX` sont revenues le 2026-10-06 après
    126 jours de silence. Même arbitrage qu'`abandoned_slice_clause` et que la
    péremption de `halal_status`.

    **Connu et non traité** : un symbole présent en amont mais REFUSÉ par
    `QUARANTINED_SYMBOLS` n'est pas upserté, donc pas confirmé, donc compté ici.
    Mesuré le 2026-10-10 : **aucune ligne dans ce cas** — `EMBR3.SA`, seul
    symbole en quarantaine, n'a aucune ligne dans `universe`. Le cas ne mordrait
    que sur un symbole DÉJÀ présent qu'on mettrait en quarantaine ensuite.
    **Une seule implémentation, et elle est ÉVALUÉE PAR LA BASE.** Le bloc
    servi de `/health` ne reclasse rien en Python : il sélectionne cette clause
    comme un DRAPEAU dans sa requête groupée et lit le résultat. Recopier la
    règle côté Python pour économiser une colonne aurait produit deux
    implémentations divergeant sur le cas limite — le `null`, c'est-à-dire
    exactement celui que l'arbitrage a dû trancher — sans qu'aucun test ne
    casse. C'est l'interdiction de recopier la reconstruction du rendement
    total, appliquée à un verdict.
    """
    return or_(
        Universe.upstream_confirmed_at.is_(None),
        Universe.upstream_confirmed_at < reference,
    )



async def read_snapshot(
    session: AsyncSession, *, today: date | None = None
) -> tuple[Any, Any]:
    """Date du snapshot en base et son origine (None si l'univers est vide).

    **`today` est injectable, et il se compte en UTC.** Cette fonction passait
    `date.today()` — la date LOCALE — à `abandoned_slice_clause`, quand le bloc
    `freshness` de `/health` lui passe la date UTC. Or le verdict d'abandon est
    DÉRIVÉ de ce `today` (c'est précisément pourquoi la fonction le prend en
    paramètre) et il décide quelles tranches sont écartées de la date servie au
    screener sous « Univers arrêté au… ».

    La même règle s'évaluait donc sur deux horloges : pendant les heures où les
    deux dates civiles diffèrent, une tranche pile sur le seuil pouvait être
    abandonnée pour `/health` et entretenue pour le screener. Deux réponses
    pour une même ligne, et aucune des deux ne se contredisant à l'écran.
    Trouvé le 2026-10-04 en corrigeant sept tests qui ne pouvaient rougir
    qu'entre minuit et 02h00 locales.

    **La ligne la plus ANCIENNE, pas une ligne au hasard.** Ce `limit(1)` était
    sans `order_by` : il rendait la date d'une ligne arbitraire, ce qui ne se
    voyait pas tant que les 112 688 lignes partageaient la même date. Depuis
    que `refresh_universe` date chaque ligne par son fichier amont
    (`resolve_file_snapshots`), elles ne la partagent plus — mesuré au
    2026-09-20, **5 dates distinctes de 7 à 110 jours d'âge**. Sans tri, le
    screener aurait servi une date qui change d'un appel à l'autre selon le
    plan choisi par Postgres : un défaut non déterministe, donc le plus cher à
    diagnostiquer.

    **La plus ancienne, pour la même raison qu'au bloc `freshness` de
    `/health`** : une date servie sous le libellé « Univers arrêté au… » ne doit
    annoncer aucune tranche plus jeune qu'elle n'est. `max` aurait daté la
    tranche brésilienne du screener au 2026-09-13 quand `SAO.csv` n'a pas bougé
    depuis le 2026-08-02.

    **Les tranches ABANDONNÉES par l'amont sont écartées** (cf.
    `abandoned_slice_clause`), pour la même raison qu'au bloc `freshness` :
    dater tout l'univers du 2026-06-02 à cause de 7 lignes venues de places que
    FinanceDatabase n'écrit plus vieillirait de 61 jours une donnée entretenue.
    Effet de bord voulu : la source rendue reste `github_commit`, donc le front
    n'affiche jamais « la date du dataset amont n'a pas pu être lue » pour une
    valeur qu'il ne connaît pas.

    Le raffinement laissé ouvert : dater le jeu de résultats RÉELLEMENT servi
    plutôt que l'univers entier. Il demande de toucher la requête du screener,
    hors du périmètre de ce chantier.
    """
    today = today or datetime.now(timezone.utc).date()
    row = (
        await session.execute(
            select(Universe.snapshot_date, Universe.snapshot_date_source)
            .where(not_(abandoned_slice_clause(today)))
            # `symbol` ne départage que les ex æquo de date, pour que la
            # SOURCE rendue soit stable elle aussi. Pas `SYMBOL_ORDER` ici :
            # son `COLLATE "C"` existe pour rendre un curseur de pagination
            # reproductible d'une base à l'autre, et SQLite — sur lequel
            # tournent les tests — ne connaît pas cette collation.
            .order_by(Universe.snapshot_date.asc(), Universe.symbol.asc())
            .limit(1)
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

    # QUELLE SOURCE A REMPLI CES NEUF RATIOS — `sec_xbrl` ou `cvm_dfp`, et
    # `null` quand la ligne n'en a aucun. La provenance est SERVIE parce que les
    # deux référentiels n'ont pas les mêmes conventions : la CVM ne publie aucun
    # « total du passif », son `sga` est scindé, son `goodwill` manque chez les
    # banques. Un `roe` de 21,3 % ne veut pas dire la même chose selon le
    # référentiel qui l'a produit, et rien d'autre dans la ligne ne permettrait
    # de le savoir — un suffixe `.SA` est une place de cotation, pas une source
    # comptable.
    #
    # LA PROVENANCE EST AU NIVEAU DE LA LIGNE : les neuf ratios ET les deux
    # dates d'exercice viennent tous de la source nommée ici, `null` compris.
    # Jamais un `roe` SEC à côté d'un `current_ratio` brésilien.
    #
    # `null` sur `/peers`, qui ne sert aucun ratio : la provenance y est absente
    # avec ce qu'elle qualifie, pas à sa place.
    metrics_source: str | None = None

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

    # Colonnes de DÉCOUVERTE (`discovery_metrics`), jointes en LEFT elles
    # aussi. `market_cap` ci-dessus reste la CATÉGORIE textuelle de
    # FinanceDatabase ; `market_cap_usd` est le montant. Les deux cohabitent à
    # dessein : la catégorie existe sur des lignes que le montant ne couvre pas
    # (un émetteur sans dépôt XBRL n'a pas de nombre d'actions), et la
    # remplacer silencieusement aurait vidé un filtre que le front utilise
    # déjà. Le nom porte l'unité pour qu'aucun lecteur n'ait à la deviner.
    market_cap_usd: float | None = None
    # POURQUOI le montant est absent, quand il l'est. `computed` ou une raison
    # nommée : `non_common_share_ticker`, `foreign_private_issuer_adr_ratio_unknown`,
    # `secondary_ticker_of_the_same_cik`, `primary_ticker_undetermined`,
    # `share_basis_unverified`, `price_unavailable`, `share_count_unavailable`.
    # `price_stale` et `share_count_stale` (D110 : cours de plus de 7 jours,
    # actions de plus de 200 jours).
    # Une absence muette
    # enverrait chercher la panne au mauvais endroit.
    market_cap_status: str | None = None
    price: float | None = None
    # D261 : la devise de COTATION du cours. Elle n'est pas celle de
    # `market_cap_usd`, et la colonne porte des BRL sur les lignes B3 — mesuré
    # sur EQPA3.SA, 4,52 BRL le titre pour une capitalisation en dollars. Rien
    # n'est converti : la devise est NOMMÉE, jamais appliquée.
    price_currency: str | None = None
    price_date: date | None = None
    shares_outstanding: float | None = None
    shares_basis: str | None = None
    # D262 : la GRANDEUR de `market_cap_usd` — `issuer` ou `share_class`. Les
    # deux voies d'ingestion n'écrivent pas la même chose dans cette colonne :
    # une ligne B3 porte UNE classe d'actions (PETR3 à 61,0 Md $ pour un
    # émetteur à 100,6), une ligne US porte l'émetteur. Jamais devinée : une
    # base d'actions inconnue sort `unknown_share_basis`.
    market_cap_basis: str | None = None
    shares_as_of: date | None = None
    # D261 : le facteur de splits entre la base du nombre d'actions et celle du
    # cours. `price × shares_outstanding` ne vaut `market_cap_usd` qu'une fois
    # ce facteur appliqué — et il vaut 1 sur la plupart des lignes, ce qui est
    # exactement pourquoi son absence ne se voyait pas.
    split_factor_since_shares: float | None = None
    # D261 : de quoi REFAIRE le calcul plutôt que le croire. `market_cap_fx_rate`
    # est le nombre de dollars pour UNE unité de `price_currency` — le sens qui
    # multiplie. `null` sur les lignes américaines, qui ne convertissent rien.
    market_cap_fx_rate: float | None = None
    market_cap_fx_rate_date: date | None = None
    market_cap_fx_source: str | None = None
    dividend_yield: float | None = None
    debt_to_market_cap: float | None = None
    piotroski: float | None = None
    piotroski_criteria_evaluated: int | None = None
    altman_z2: float | None = None
    roic: float | None = None
    sic: int | None = None
    sic_description: str | None = None
    sic_division: str | None = None
    # Industrie Fama-French à 48 dérivée de `sic` par la table publiée
    # (`app/services/fama_french.py`) : code court et numéro, `null` si le code
    # n'est rangé dans aucune industrie nommée. Le libellé est dans `/options`.
    ff48: str | None = None
    ff48_number: int | None = None
    insider_buyers: int | None = None
    insider_window_start: date | None = None
    insider_window_end: date | None = None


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
    # DEUX dates pour la CVM, distinctes des deux précédentes. Les deux
    # ingestions n'ont pas la même cadence — le bulk SEC est trimestriel et
    # manuel, la CVM semestrielle et planifiée (`0 3 1 6,12 *`) — donc les
    # fondre ferait passer une CVM vieille de huit mois pour aussi fraîche qu'un
    # bulk du trimestre. `cvm_source_snapshot` est la date de RÉCEPTION du
    # millésime le plus récent lu chez la CVM, jamais une fin d'exercice : un
    # émetteur à clôture décalée en sert légitimement une qui est dans le futur.
    cvm_snapshot_date: date | None = None
    cvm_source_snapshot: date | None = None
    # QUATRE dates de plus, une par étape d'ingestion de `discovery_metrics`.
    # Les fondre en une seule ferait passer un jeu d'initiés vieux de cinq mois
    # pour aussi frais que le cours du jour — c'est exactement la faute que
    # `metrics_snapshot_date` a été créée pour éviter, au niveau au-dessus.
    market_snapshot_date: date | None = None
    quality_snapshot_date: date | None = None
    classification_snapshot_date: date | None = None
    insider_snapshot_date: date | None = None
    # L'UNIVERS DES BORNES FINANCIÈRES N'EST PAS CELUI DES FILTRES
    # CATÉGORIELS, et sans ce bloc la différence est invisible. Mesuré le
    # 2026-09-18 : `country=all&mic=all` rend 102 268 lignes, la même requête
    # avec `min_roe=15` en rend 1 064 — toutes américaines, parce que les
    # métriques viennent des companyfacts SEC. Détail et raison :
    # `app/routes/screener.financial_filters_coverage`.
    financial_filters: dict[str, Any] | None = None
    # Lot 3-3b : présent seulement avec `exclude_activities`. Ce que la clause a
    # retiré, et ce qu'elle a GARDÉ sans pouvoir trancher (industries mixtes,
    # sans industrie, libellé inconnu) — `app/routes/screener.activity_exclusion_block`.
    activity_exclusion: dict[str, Any] | None = None


class MetricBounds(BaseModel):
    """Bornes observées d'une métrique, pour que le front calibre ses champs.

    `count` est le nombre de lignes de métrique qui portent la valeur — un
    curseur calibré sur des bornes issues de 300 lignes ne se présente pas comme
    un curseur calibré sur 5 000.

    `min` et `max` sont l'UNION des tables qui portent la métrique, et `count`
    leur somme : depuis que le screener rend des ratios brésiliens, s'arrêter
    aux bornes SEC ferait de « bornes réellement observées » une promesse
    fausse. Mesuré le 2026-09-19, le `roa` minimal vaut −27 816 côté SEC et
    −2 114 023 côté CVM.

    `count_by_source` garde le DÉTAIL que la somme efface, par code d'univers
    (`sec_xbrl_filers_us`, `cvm_dfp_filers_br`). Une somme seule dirait
    « 5 648 lignes » sans dire de quoi elles sont faites, et un front ne pourrait
    plus annoncer la couverture par source. Les sept métriques de découverte
    n'ont qu'une clé, et c'est l'information : elles ne couvrent que la SEC.
    """

    min: float | None = None
    max: float | None = None
    count: int = 0
    count_by_source: dict[str, int] | None = None


class ScreenerOptions(BaseModel):
    """Valeurs distinctes disponibles pour alimenter les dropdowns du front."""

    sector: list[str]
    industry: list[str]
    country: list[str]
    market_cap: list[str]
    exchange: list[str]
    mic: list[str]
    metrics: dict[str, MetricBounds] = {}
    # Divisions SIC RÉELLEMENT présentes dans la base, pas les dix du manuel :
    # proposer une division que l'univers ne porte pas ferait cliquer sur un
    # filtre qui rend zéro ligne. Chaque entrée porte sa lettre, son libellé et
    # son compte — `{"letter": "D", "label": "…", "count": 1234}`.
    sic_divisions: list[dict[str, Any]] = []
    # Industries Fama-French 48 RÉELLEMENT peuplées, dans l'ordre de la source :
    # numéro, code court, libellé publié et compte de lignes. Le fourre-tout
    # « Other » n'y est jamais. `ff48_source` porte l'URL et le copyright de la
    # table (arbitrage #385).
    ff48_industries: list[dict[str, Any]] = []
    ff48_source: dict[str, str] | None = None
    source: str = UNIVERSE_SOURCE
    snapshot_date: date | None = None
    snapshot_date_source: str | None = None
    metrics_snapshot_date: date | None = None
    cvm_snapshot_date: date | None = None
    market_snapshot_date: date | None = None
    quality_snapshot_date: date | None = None
    classification_snapshot_date: date | None = None
    insider_snapshot_date: date | None = None


class PeerItem(UniverseItem):
    """Une ligne de pair : une ligne d'univers PLUS sa distance de taille.

    `market_cap_ratio` est le rapport `capitalisation du pair / capitalisation
    du sujet`. Il est SERVI parce qu'une liste ordonnée par taille sans le
    rapport obligerait le lecteur à refaire la division pour savoir à quelle
    distance il regarde — et c'est exactement ce que l'ancienne liste
    alphabétique ne disait pas (`ATER` valait 2,6e-06 fois AAPL).

    `null` quand la capitalisation du sujet est inconnue : le rapport n'existe
    pas, il ne vaut pas zéro. Le champ n'est ajouté qu'ici et pas sur
    `UniverseItem` : au screener il serait nul sur chaque ligne, faute de sujet.
    """

    market_cap_ratio: float | None = None


class PeerAxisTry(BaseModel):
    """Un niveau de la cascade des pairs, et ce qu'il gardait."""

    axis: str
    candidates: int
    candidates_within_band: int | None = None


class PeerSelection(BaseModel):
    """COMMENT la liste de pairs a été bâtie — critère, effectifs, écartés.

    Servi parce qu'un comparable dont on ne sait pas d'où il vient est
    inutilisable, et parce que le défaut corrigé était précisément un tri par
    défaut qui passait pour un choix. Logique et mesures :
    `app/services/peer_selection.py`, `docs/peers-taille.md`.

    `candidates` est l'effectif AVANT filtrage (le pool dédupliqué par raison
    sociale), `candidates_within_band` celui d'après, et
    `candidates_without_market_cap` dit combien ont été écartés faute de
    capitalisation connue — trois nombres, parce qu'une liste de deux pairs ne
    veut pas dire la même chose selon qu'elle sort de 4 candidats ou de 1 006.
    """

    criterion: str
    band_factor: float
    subject_market_cap_usd: float | None = None
    subject_market_cap_status: str | None = None
    candidates: int
    candidates_with_market_cap: int
    candidates_without_market_cap: int
    # `null` (et non `0`) quand le critère est le repli alphabétique : aucune
    # bande n'a été appliquée, donc son effectif n'existe pas.
    candidates_within_band: int | None = None
    served: int
    # Le plus proche en taille, dans la bande ou non. C'est ce qui transforme
    # une liste vide en mesure : sur AAPL, le candidat le plus proche vaut
    # 0,053 fois le sujet, et rien dans son industrie n'approche sa taille.
    nearest_candidate_symbol: str | None = None
    nearest_candidate_ratio: float | None = None
    reason: str | None = None
    # D30-1 : l'axe du pool servi (`sic4`, `sic3`, `industry`), le SIC du sujet,
    # chaque niveau essayé avec ses effectifs, et pourquoi la cascade a été
    # sautée (sujet sans SIC ou sans taille). Les effectifs ci-dessus sont ceux
    # du niveau SERVI. `docs/phase0/pairs-sic.md`.
    peer_axis: str = "industry"
    subject_sic: int | None = None
    axes_tried: list[PeerAxisTry] = []
    peer_axis_reason: str | None = None
    notice: str


class PeersResponse(BaseModel):
    """Réponse de /api/v1/ticker/{symbol}/peers (enveloppe ticker standard).

    `data` reste une LISTE — le front la consomme comme telle. `selection` est
    un bloc ADDITIF au niveau de l'enveloppe : changer `data` en objet aurait
    cassé les consommateurs pour ranger deux nombres.
    """

    symbol: str
    family: str = "peers"
    source: str = UNIVERSE_SOURCE
    data: list[PeerItem]
    snapshot_date: date | None = None
    snapshot_date_source: str | None = None
    # Renseigné uniquement quand aucun pair n'est calculable (industrie ou pays
    # absent du dataset) : une liste vide n'est jamais rendue sans explication.
    reason: str | None = None
    # Absent seulement quand il n'y a pas de sélection à décrire (industrie ou
    # pays absent du dataset) : il n'y a alors aucun candidat, donc aucun
    # critère appliqué.
    selection: PeerSelection | None = None


# Libellé servi avec chaque réponse d'achats groupés. UNE MESURE, PAS UN SIGNAL.
#
# Même doctrine que `/insiders`, `/ownership-filings` et `/quality` : on sert
# une coordonnée, l'appelant décide. Le compte d'initiés acheteurs est un fait
# public déposé à la SEC ; « plusieurs dirigeants ont acheté » n'est pas « il
# faut acheter », et la distance entre les deux est exactement ce que cette
# phrase protège. Un test verrouille l'absence de vocabulaire de jugement dans
# le payload.
INSIDER_CLUSTER_NOTICE = (
    "Nombre d'initiés distincts ayant déclaré un achat sur le marché "
    "(code de transaction « P » des Form 3/4/5) pendant la fenêtre de dépôt "
    "du jeu trimestriel nommé. C'est une mesure de dépôts publics, pas une "
    "recommandation : aucune conclusion n'en est tirée ici."
)


class InsiderClusterItem(BaseModel):
    """Un titre où plusieurs initiés ont déclaré un achat sur la fenêtre.

    `insider_buyers` compte des PERSONNES distinctes, pas des transactions :
    un dirigeant qui achète trois fois dépose trois Form 4, et le compter
    trois fois ferait passer une conviction individuelle pour un mouvement
    collectif — ce que la famille prétend justement mesurer.
    """

    symbol: str
    name: str | None = None
    sector: str | None = None
    industry: str | None = None
    country: str | None = None
    mic: str | None = None

    insider_buyers: int | None = None
    insider_buy_transactions: int | None = None
    insider_buy_value: float | None = None
    insider_window_start: date | None = None
    insider_window_end: date | None = None
    insider_dataset: str | None = None

    market_cap_usd: float | None = None
    # POURQUOI le montant est absent, quand il l'est. `computed` ou une raison
    # nommée : `non_common_share_ticker`, `foreign_private_issuer_adr_ratio_unknown`,
    # `secondary_ticker_of_the_same_cik`, `primary_ticker_undetermined`,
    # `share_basis_unverified`, `price_unavailable`, `share_count_unavailable`.
    # `price_stale` et `share_count_stale` (D110 : cours de plus de 7 jours,
    # actions de plus de 200 jours).
    # Une absence muette
    # enverrait chercher la panne au mauvais endroit.
    market_cap_status: str | None = None
    price: float | None = None
    roe: float | None = None
    piotroski: float | None = None


class InsiderClusterResponse(BaseModel):
    """Réponse de `/api/v1/screener/insider-cluster-buys`.

    `window_start` / `window_end` bornent les DÉPÔTS du jeu, et ils sont en
    tête du payload pour une raison : le jeu trimestriel le plus récent au
    2026-09-18 est `2026q1`, donc « récemment » veut dire janvier-mars 2026.
    Servir cette famille sans dater sa fenêtre serait la seule vraie façon de
    mentir ici.
    """

    items: list[InsiderClusterItem]
    total: int
    limit: int
    offset: int
    min_buyers: int
    dataset: str | None = None
    window_start: date | None = None
    window_end: date | None = None
    notice: str = INSIDER_CLUSTER_NOTICE
    source: str = "sec_insider_transactions_data_sets"
    snapshot_date: date | None = None
