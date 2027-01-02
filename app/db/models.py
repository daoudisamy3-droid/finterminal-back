"""Modèles de données Postgres.

- `transactions` : source de vérité unique du module Portfolio. Positions, PRU,
  P&L, clôturées sont TOUJOURS recalculés, jamais stockés.
- `universe` : univers d'actions FinanceDatabase, couche de DÉCOUVERTE.
- `thirteenf_breadth` : breadth institutionnelle 13F pré-calculée depuis les
  jeux de données structurés SEC.
- `oauth_authorization_codes` / `oauth_tokens` : le flux OAuth du connecteur
  claude.ai. Deux tables et non une : un code d'autorisation et un jeton n'ont
  ni la même durée de vie, ni les mêmes colonnes, ni le même cycle — mélanger
  les deux obligerait à des colonnes nulles la moitié du temps et à un
  discriminant qu'on oublierait un jour de filtrer.
- `halal_status` : statut de conformité SAISI À LA MAIN par le product owner.
  Aucune source externe, aucun calcul. Écrite par `scripts/set_halal_status.py`
  uniquement, jamais par un endpoint ni par un outil MCP.
- `scheduler_runs` : trace des exécutions de `scripts/scheduled_refresh.py`.
  Elle ne porte aucune donnée de marché — elle porte la preuve qu'on a essayé,
  sans laquelle un cron qui échoue tous les jours ressemble à un cron qui
  marche.
- `fund_proposal` / `fund_position` / `fund_valuation` : le portefeuille FICTIF
  de l'équipe du fonds. Trois tables en **ajout seul**, écrites par deux
  scripts locaux (`scripts/record_proposal.py` et `scripts/value_fund_book.py`)
  et par eux seuls — aucune route d'écriture, aucun outil MCP d'écriture. Leur
  horodatage vient du serveur de base, jamais de l'appelant : c'est la seule
  valeur qu'un processus qui se juge lui-même ne peut pas choisir.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

from sqlalchemy import (
    DDL,
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    event,
    func,
)
from sqlalchemy.dialects.postgresql import ExcludeConstraint

from app.db.database import Base

# Import à SENS UNIQUE : `app.services.halal_status` est de la logique pure
# stdlib et n'importe rien de `app.db`, donc pas de cycle. Le défaut de
# péremption vit là-bas parce que c'est là que sa justification mesurée est
# écrite, et le dupliquer ici en ferait deux vérités.
from app.services.halal_status import DEFAULT_VALID_FOR_DAYS

# Même import à sens unique : les valeurs admises vivent dans le module pur
# (`#716`), les CHECK de la base les recopient sans en faire une seconde vérité.
from app.services.compliance_override import APPROVED_BY, GATES, REQUESTED_BY

# Lot 22-1 : les garde-fous de `transactions`, même import à sens unique.
from app.services import transactions_contract as tx_contract


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Transaction(Base):
    """Une transaction : achat, vente ou dividende (devise native)."""

    __tablename__ = "transactions"
    # Lot 22-1 : seize CHECK et une clé naturelle, déclarés ici pour une base
    # NEUVE. La base peuplée ne les reçoit pas de `create_all` (la table existe
    # déjà) : `python -m scripts.transactions_contract_ddl` rend le DDL, et
    # Daoudi le passe. `NULLS NOT DISTINCT` est ignoré par SQLite (tests).
    # Lots 22-1b et 22-2 : les exclusions « un ticker = un ISIN » et « un ISIN
    # = un ticker » n'existent qu'en Postgres
    # (`ddl_if`) ; son extension est créée juste avant la table (événement
    # sous la classe), jamais sur la base peuplée où la table existe déjà.
    # Lot 22-3b : les six règles du brut et de la retenue (22-3a), déclarées
    # une fois leur DDL passé en production (2026-12-27, script → 0).
    __table_args__ = (
        *(
            CheckConstraint(sql, name=tx_contract.check_name(name))
            for name, sql in (*tx_contract.CHECKS, *tx_contract.DIVIDEND_CHECKS)
        ),
        UniqueConstraint(
            *tx_contract.NATURAL_KEY,
            name=tx_contract.UNIQUE_NAME,
            postgresql_nulls_not_distinct=True,
        ),
        *(
            ExcludeConstraint(*elements, name=name, using="gist").ddl_if(dialect="postgresql")
            for name, elements in tx_contract.EXCLUDES
        ),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    date = Column(Date, nullable=False)
    # BUY | SELL | DIVIDEND | DEPOSIT | WITHDRAWAL | FX_CONVERSION_OUT |
    # FX_CONVERSION_IN (D65-2a, sans migration). `String` nu et non `Enum` :
    # l'énumération vit dans `app.routes.portfolio.TRANSACTION_TYPES`, seul
    # endroit qui la fait respecter. Ajouter un type ne coûte donc AUCUNE
    # migration — ce qui est la seule raison pour laquelle `WITHDRAWAL` a pu
    # arriver sans toucher une table peuplée et non reconstructible.
    transaction_type = Column(String, nullable=False)
    ticker = Column(String, nullable=False, index=True)
    company = Column(String, nullable=True)
    isin = Column(String, nullable=True)
    quantity = Column(Float, nullable=True)  # null pour DIVIDEND
    unit_price = Column(Float, nullable=True)  # prix par action (devise native), null pour DIVIDEND
    currency = Column(String, nullable=False)  # USD | EUR
    fees = Column(Float, nullable=False, default=0.0)  # frais (devise native)
    # Flux net : négatif à l'achat, positif à la vente et au dividende.
    # POSITIF aussi sur DEPOSIT **et sur WITHDRAWAL** — sur les mouvements de
    # trésorerie, c'est le type qui porte le sens, pas le signe.
    net_cash_flow = Column(Float, nullable=True)
    fx_rate_to_eur = Column(Float, nullable=True)  # 1 unité native -> EUR (EUR=1.0)
    fx_rate_source = Column(String, default="auto")  # auto | auto_bce | auto_cours | manual
    dividend_amount = Column(Float, nullable=True)  # NET reçu (devise native), mesuré à 22-0
    # Lot 22-3 : brut et retenue à la source, lus sur le relevé (devise native).
    # `NULL` = pas encore saisi ; une retenue de 0 est une mesure (RIO). Le reçu
    # n'est pas brut − retenue : EOG tronque le centime, RIO paie des frais.
    dividend_gross_amount = Column(Float, nullable=True)
    dividend_withholding_tax = Column(Float, nullable=True)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=_utcnow)

    def to_dict(self) -> dict:
        """Sérialise la transaction (dates en ISO) pour le moteur et l'API."""
        return {
            "id": self.id,
            "date": self.date.isoformat() if self.date else None,
            "transaction_type": self.transaction_type,
            "ticker": self.ticker,
            "company": self.company,
            "isin": self.isin,
            "quantity": self.quantity,
            "unit_price": self.unit_price,
            "currency": self.currency,
            "fees": self.fees,
            "net_cash_flow": self.net_cash_flow,
            "fx_rate_to_eur": self.fx_rate_to_eur,
            "fx_rate_source": self.fx_rate_source,
            "dividend_amount": self.dividend_amount,
            "dividend_gross_amount": self.dividend_gross_amount,
            "dividend_withholding_tax": self.dividend_withholding_tax,
            "notes": self.notes,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


# `before_create` ne part que quand `create_all` crée la table : jamais sur la
# base peuplée, dont le DDL rendu porte sa propre ligne `CREATE EXTENSION`.
event.listen(
    Transaction.__table__,
    "before_create",
    DDL(tx_contract.EXTENSION_DDL).execute_if(dialect="postgresql"),
)


class Universe(Base):
    """Une ligne de l'univers d'actions FinanceDatabase.

    Couche de DÉCOUVERTE : aucun champ ne doit alimenter un calcul financier ou
    un signal. Le GICS de FinanceDatabase est approximé par la communauté, et
    `market_cap` est une CATÉGORIE textuelle (« Large Cap »…), pas un montant.

    Alimentée exclusivement par `scripts/refresh_universe.py`, en manuel.
    """

    __tablename__ = "universe"

    symbol = Column(String, primary_key=True)
    name = Column(String, nullable=True)
    sector = Column(String, nullable=True, index=True)
    industry = Column(String, nullable=True, index=True)
    country = Column(String, nullable=True, index=True)
    market_cap = Column(String, nullable=True, index=True)  # catégorie, pas un montant
    exchange = Column(String, nullable=True, index=True)  # code place (NYQ, NMS…)
    mic = Column(String, nullable=True, index=True)  # MIC ISO 10383 (XNYS, XNAS…)
    summary = Column(Text, nullable=True)
    delisted = Column(Boolean, nullable=False, default=False, index=True)
    snapshot_date = Column(Date, nullable=False)
    snapshot_date_source = Column(String, nullable=False)
    # QUI A FOURNI LA LIGNE. `snapshot_date_source` répond à « comment
    # connaît-on la DATE de cette ligne » ; c'est une autre question, et les
    # confondre reviendrait à déduire la source d'un symbole de son suffixe —
    # ce que la PR #136 a refusé en servant `metrics_source` par ligne.
    #
    # **NOT NULL avec un défaut SERVEUR**, et c'est le défaut qui porte la
    # migration : l'`ALTER TABLE` écrit `'financedatabase'` sur les 112 687
    # lignes existantes sans qu'aucun script ait à les parcourir. Les valeurs
    # sont nommées dans `app/models/universe.py`
    # (`PROVENANCE_FINANCEDATABASE`, `PROVENANCE_B3_LISTED`) ; le littéral est
    # recopié ici parce que ce module ne peut pas importer celui-là sans boucle,
    # et un test verrouille l'accord des deux.
    #
    # Indexée : `/health` et le planificateur datent la tranche `b3_listed`
    # seule, soit 177 lignes à retrouver parmi 112 864.
    provenance = Column(
        String,
        nullable=False,
        index=True,
        server_default="financedatabase",
        default="financedatabase",
    )
    # QUAND L'INGESTION A VU L'AMONT PORTER CE SYMBOLE POUR LA DERNIÈRE FOIS.
    #
    # **Un TROISIÈME fait, donc un troisième champ.** `snapshot_date_source`
    # répond à « COMMENT connaît-on la date de cette ligne »,
    # `provenance` à « QUI a fourni la ligne ». « Cette ligne est-elle ENCORE
    # publiée en amont » n'est ni l'un ni l'autre, et le dépôt a déjà tranché
    # deux fois que ces questions ne se mélangent pas.
    #
    # **Et surtout : ce n'est pas `snapshot_date`.** `snapshot_date` date le
    # FICHIER amont ; cette colonne date NOTRE OBSERVATION. Les deux coïncident
    # aujourd'hui par accident — l'amont publie quotidiennement depuis le
    # 2026-10-04, donc tout fichier encore présent porte un commit récent et
    # toutes ses lignes reçoivent une date récente. Le jour où l'amont
    # ralentira, une ligne parfaitement présente portera de nouveau une vieille
    # `snapshot_date`, et la coïncidence tombera.
    #
    # **NULLABLE, sans défaut ni server_default, et c'est l'inverse de
    # `provenance` ci-dessus.** Un défaut daterait les 127 015 lignes
    # existantes d'une observation qui n'a jamais eu lieu. `null` veut dire
    # « jamais mesuré », **jamais `0`, jamais « retirée »** : deux populations
    # restent `null` et elles sont nommées dans
    # `docs/universe-withdrawn-upstream.md` — les lignes écrites avant
    # l'existence de la colonne, et les 128 lignes `provenance='b3_listed'`,
    # que FinanceDatabase ne porte pas du tout.
    #
    # Le verdict « retirée de l'amont » est DÉRIVÉ à la lecture
    # (`withdrawn_from_upstream_clause`), jamais stocké : une ligne peut
    # REVENIR — mesuré, `BTS`, `OEM` et `OQX` après 126 jours de silence.
    upstream_confirmed_at = Column(Date, nullable=True, index=True)
    # L'ISIN PUBLIÉ PAR L'AMONT, et c'est l'AUTRE CÔTÉ d'une jointure qui
    # n'existait pas.
    #
    # **La Phase 0 commune avait tranché « rapprochement par ISIN nul par
    # construction », et la moitié de sa phrase était fausse.** Elle écrivait
    # qu'ingérer l'ISIN demanderait « un appel `/profile` par titre, et FMP
    # seul le sert ». Mesuré le 2026-11-01 (`docs/phase0/universe-isin.md`) :
    # les 88 CSV que `scripts/refresh_universe.py` télécharge DÉJÀ portent
    # cinq identifiants d'instrument — `isin`, `cusip`, `figi`,
    # `composite_figi`, `shareclass_figi` — que l'ingestion lisait et jetait.
    # Le coût n'était ni un fournisseur payant ni un appel réseau : une
    # colonne.
    #
    # Ce qu'elle change, mesuré sur le pivot du lot 2 : AFSC Investigate se
    # rapproche à **56,47 % par ticker contre 97,25 % par ISIN**, et
    # **108 sociétés** ne sont atteintes QUE par lui — des cotations hors US
    # dont AFSC publie le symbole local sans suffixe de place (« ASHO » pour
    # `ASHO.TA`). Elle rend aussi `isin_exact` possible sur les quatre sources
    # de sanctions où `name_clean` est REFUSÉ, OFAC portant un ISIN dans ses
    # remarques sur 52 de ses 67 lignes.
    #
    # **NULLABLE, sans défaut, comme `upstream_confirmed_at` et à l'inverse de
    # `provenance`** : 25 % des lignes n'ont aucun ISIN en amont (74,54 % de
    # couverture mesurée), et `null` est la seule réponse honnête — jamais la
    # chaîne vide, qui deviendrait une clé de jointure partagée par un quart de
    # l'univers.
    #
    # **PAS INDEXÉE, et c'est délibéré.** Son unique lecteur
    # (`ExclusionIngestService._universe_index`) balaie la table entière pour
    # bâtir son index en mémoire : un index Postgres ne lui servirait à rien et
    # coûterait 94 772 entrées à chaque upsert trimestriel. Une seule route
    # filtre par ISIN (lot 22-2b-1, `/portfolio/isin/{isin}`, appelée à la
    # saisie) : si elle traîne, l'index se crée à la main, exactement comme
    # l'index trigram de `name` que le screener attend.
    isin = Column(String, nullable=True)

    def to_dict(self) -> dict:
        """Sérialise la ligne (dates en ISO) pour l'API."""
        return {
            "symbol": self.symbol,
            "name": self.name,
            "sector": self.sector,
            "industry": self.industry,
            "country": self.country,
            "market_cap": self.market_cap,
            "exchange": self.exchange,
            "mic": self.mic,
            "summary": self.summary,
            "delisted": self.delisted,
            "snapshot_date": (
                self.snapshot_date.isoformat() if self.snapshot_date else None
            ),
            "snapshot_date_source": self.snapshot_date_source,
            "provenance": self.provenance,
            # `null` quand l'amont n'a jamais été vu porter ce symbole depuis
            # que la colonne existe. Servi plutôt que tu : une observation
            # manquante qu'on ne peut pas lire de l'extérieur n'est pas
            # mesurable.
            "upstream_confirmed_at": (
                self.upstream_confirmed_at.isoformat()
                if self.upstream_confirmed_at
                else None
            ),
        }


class ThirteenFBreadth(Base):
    """Breadth institutionnelle d'un titre sur un trimestre 13F.

    Une ligne = (symbole, trimestre). Alimentée exclusivement par
    `scripts/refresh_13f.py`, en manuel, depuis les jeux de données structurés
    13F de la SEC. Aucun calcul n'est fait à la lecture : le script écrit le
    signal déjà arbitré (variation, médiane du trimestre, excès), pour que
    l'endpoint tienne en une requête et que le seuil reste auditable.

    `quarter_median_pct_change` est volontairement dupliqué sur chaque ligne du
    trimestre : la ligne doit se suffire à elle-même pour l'affichage
    ExpandableCalc, sans jointure ni second aller-retour.
    """

    __tablename__ = "thirteenf_breadth"

    symbol = Column(String, primary_key=True)
    period = Column(Date, primary_key=True)  # fin du trimestre de rapport

    investors_holding = Column(Integer, nullable=False)
    previous_period = Column(Date, nullable=True)
    previous_investors_holding = Column(Integer, nullable=True)

    # Variation brute, dérive transversale du trimestre, et l'écart entre les
    # deux — c'est `excess_vs_median` qui porte le verdict, pas la variation.
    pct_change = Column(Float, nullable=True)
    quarter_median_pct_change = Column(Float, nullable=True)
    excess_vs_median = Column(Float, nullable=True)

    cusips = Column(String, nullable=True)  # CUSIP agrégés, séparés par virgule
    source_dataset = Column(String, nullable=False)  # fenêtre de dépôt SEC
    snapshot_date = Column(Date, nullable=False)  # date d'ingestion

    def to_dict(self) -> dict:
        """Sérialise la ligne (dates en ISO) pour l'API."""
        return {
            "symbol": self.symbol,
            "period": self.period.isoformat() if self.period else None,
            "investors_holding": self.investors_holding,
            "previous_period": (
                self.previous_period.isoformat() if self.previous_period else None
            ),
            "previous_investors_holding": self.previous_investors_holding,
            "pct_change": self.pct_change,
            "quarter_median_pct_change": self.quarter_median_pct_change,
            "excess_vs_median": self.excess_vs_median,
            "cusips": self.cusips.split(",") if self.cusips else [],
            "source_dataset": self.source_dataset,
            "snapshot_date": (
                self.snapshot_date.isoformat() if self.snapshot_date else None
            ),
        }


class FinancialMetrics(Base):
    """Ratios financiers d'un émetteur, calculés depuis le bulk XBRL SEC.

    Une ligne = un symbole. Alimentée exclusivement par
    `scripts/refresh_bulk_facts.py`, en manuel, depuis `companyfacts.zip`.

    **Ratios pré-calculés plutôt que séries stockées**, arbitrage mesuré en
    Phase 0 : les séries auraient pesé 710 518 lignes et 133 Mo (+65 % de la
    base) et auraient forcé le screener à calculer à la volée sur une
    expression non indexable. Ici chaque ratio est une colonne indexée, donc
    `WHERE roe > 15` est un parcours d'index. Le recalcul complet à chaque
    refresh ne coûte rien : ~5 min pour 6 909 émetteurs, en manuel. Et stocker
    les séries aurait dupliqué ce que `/fundamentals/long` calcule déjà à la
    demande depuis le même module.

    Les quatre entrées brutes du dernier exercice accompagnent les ratios : le
    coût marginal sur la ligne est nul, et un ratio affiché devient justifiable
    sans second appel.

    **La ligne existe même quand tous les ratios sont nuls.** Un émetteur en
    `ffd` ou `cef` n'a aucun concept extrait : sa `taxonomy` est exposée, ses
    ratios sont nuls, et il est compté. Jamais exclu en silence. Les émetteurs
    `ifrs-full` ont leurs ratios depuis la v4 de `xbrl_facts` ; les quatre
    entrées brutes restent nulles hors USD, faute de colonne de devise.
    """

    __tablename__ = "financial_metrics"

    symbol = Column(String, primary_key=True)
    cik = Column(Integer, nullable=False, index=True)
    taxonomy = Column(String, nullable=True, index=True)

    # `fiscal_period_end` n'est pas décoratif : 85,4 % des émetteurs clôturent
    # en décembre, les autres s'étalent sur dix mois. Deux lignes du screener
    # peuvent porter des périodes distantes de 11 mois, et l'année seule le
    # masquerait.
    fiscal_year = Column(Integer, nullable=True, index=True)
    fiscal_period_end = Column(Date, nullable=True)

    # Ratios. Indexés un à un : ce sont les colonnes de filtrage du screener.
    roe = Column(Float, nullable=True, index=True)
    roa = Column(Float, nullable=True, index=True)
    net_margin = Column(Float, nullable=True, index=True)
    operating_margin = Column(Float, nullable=True, index=True)
    lt_debt_to_equity = Column(Float, nullable=True, index=True)
    current_ratio = Column(Float, nullable=True, index=True)
    revenue_cagr_3y = Column(Float, nullable=True, index=True)
    revenue_cagr_5y = Column(Float, nullable=True, index=True)
    net_income_cagr_3y = Column(Float, nullable=True, index=True)

    # Entrées brutes du dernier exercice, pour justifier un ratio affiché.
    revenues = Column(Float, nullable=True)
    net_income = Column(Float, nullable=True)
    stockholders_equity = Column(Float, nullable=True)
    assets = Column(Float, nullable=True)

    source_snapshot = Column(Date, nullable=True)  # Last-Modified du bulk SEC
    snapshot_date = Column(Date, nullable=False)  # date d'ingestion

    def to_dict(self) -> dict:
        """Sérialise la ligne (dates en ISO) pour l'API."""
        return {
            "symbol": self.symbol,
            "cik": self.cik,
            "taxonomy": self.taxonomy,
            "fiscal_year": self.fiscal_year,
            "fiscal_period_end": (
                self.fiscal_period_end.isoformat() if self.fiscal_period_end else None
            ),
            "roe": self.roe,
            "roa": self.roa,
            "net_margin": self.net_margin,
            "operating_margin": self.operating_margin,
            "lt_debt_to_equity": self.lt_debt_to_equity,
            "current_ratio": self.current_ratio,
            "revenue_cagr_3y": self.revenue_cagr_3y,
            "revenue_cagr_5y": self.revenue_cagr_5y,
            "net_income_cagr_3y": self.net_income_cagr_3y,
            "revenues": self.revenues,
            "net_income": self.net_income,
            "stockholders_equity": self.stockholders_equity,
            "assets": self.assets,
            "source_snapshot": (
                self.source_snapshot.isoformat() if self.source_snapshot else None
            ),
            "snapshot_date": (
                self.snapshot_date.isoformat() if self.snapshot_date else None
            ),
        }


class CvmFinancialMetrics(Base):
    """Ratios financiers d'un émetteur BRÉSILIEN, depuis les CSV DFP de la CVM.

    Une ligne = un symbole Yahoo (`PETR4.SA`). Alimentée exclusivement par
    `scripts/refresh_cvm_bresil.py`, en manuel. Logique pure dans
    `app/services/cvm_facts.py`, ratios calculés par
    `app/services/financial_metrics.compute_metrics` — **le même code que le
    bulk SEC**, donc les mêmes gardes de signe et le même CAGR.

    UNE TABLE NEUVE, ET C'EST LA DÉCISION DE FOND
    ---------------------------------------------
    Ces lignes ne peuvent PAS entrer dans `financial_metrics`, et le blocage a
    été vérifié sur le schéma de production, pas déduit du modèle :

        financial_metrics.cik  ->  integer, NOT NULL, 6 989 lignes peuplées

    Un émetteur brésilien n'a pas de CIK. Trois issues, deux inacceptables :

    1. **Y écrire le code CVM** — refusé. Ce serait « un chiffre faux sous un nom
       qui promet », exactement ce que le dépôt refuse pour
       `discovery_metrics.market_cap` dont la clé de tri s'appelle
       `market_cap_usd`. Et ce n'est pas qu'une question de nom : les deux
       espaces d'identifiants SE RECOUVRENT NUMÉRIQUEMENT — les codes CVM font 3
       à 6 chiffres, et **1 471 des 6 989 lignes existantes portent un CIK
       ≤ 999 999**. Une collision sur une colonne indexée rapprocherait deux
       sociétés sans rapport.
    2. **`ALTER TABLE financial_metrics ALTER COLUMN cik DROP NOT NULL`** —
       possible, mais c'est un DDL manuel sur une table peuplée, donc une
       décision du product owner et pas un effet de bord de `create_all`
       (`docs/no-nominal-ddl.md`). Il en faudrait un second pour la devise,
       faute de quoi les quatre entrées brutes resteraient nulles
       (`RAW_INPUTS_CURRENCY`).
    3. **Une table NEUVE** — retenue. `create_all` crée une table absente sans
       toucher aux autres : c'est exactement le chemin qu'a pris `halal_status`,
       et il ne coûte aucune migration. Elle porte sa propre colonne `currency`,
       donc **les montants peuvent y entrer honnêtement**, ce que
       `financial_metrics` ne permet pas.

    Elle n'est **pas** dans `_RECREATED_WHEN_EMPTY` et ne doit pas y entrer : son
    état de régime est d'être peuplée, et une ingestion oubliée se verrait comme
    un âge dans `/health`, pas comme une table neuve.

    Ce que la table NE fait PAS
    ---------------------------
    Elle n'écrit rien dans `universe`, rien dans `financial_metrics`, et
    **surtout rien dans `discovery_metrics.market_cap`** : c'est un `Float` sans
    devise dont la clé de tri s'appelle `market_cap_usd`, et y mettre des réaux
    serait un chiffre faux sous un nom qui promet des dollars. La Phase 0 le
    nomme comme point ouvert ; il le reste.

    Le branchement au screener n'est PAS fait ici — `app/routes/screener.py`
    appartient à un autre chantier. La table est peuplée et surveillée ; sa
    jointure attendra, et c'est dit dans `docs/cvm-bresil.md` plutôt que
    supposé.
    """

    __tablename__ = "cvm_financial_metrics"

    # Symbole Yahoo, appuyé sur le code de négociation que B3 publie à côté du
    # CNPJ. Un émetteur à deux classes (ON et PN) occupe donc DEUX lignes portant
    # les mêmes ratios — ce sont deux titres, et le screener filtre des titres.
    symbol = Column(String, primary_key=True)

    # Les DEUX identifiants qui prouvent l'appariement, stockés tous les deux.
    # Un seul ne permettrait pas de rejouer le contrôle de concordance sans
    # refaire les appels.
    cnpj = Column(String, nullable=False, index=True)
    cvm_code = Column(Integer, nullable=True, index=True)

    # `source` dit d'où vient la ligne (`cvm_facts.SOURCE`). La colonne existe
    # parce qu'une ligne doit se nommer : sans elle, la seule façon de savoir
    # qu'un ratio vient du Brésil serait de reconnaître un suffixe de symbole.
    source = Column(String, nullable=False, index=True)

    # La DEVISE, et c'est ce que `financial_metrics` n'a pas. Elle est ce qui
    # autorise les quatre entrées brutes ci-dessous : un montant sans devise est
    # un montant faux dès qu'il en existe plus d'une.
    currency = Column(String, nullable=False)

    # Périmètre de consolidation effectivement retenu (`con` ou `ind`), et
    # `mixed` quand il diffère d'un état à l'autre — 4 émetteurs sur 709 en 2024.
    # Servi plutôt que lissé : un ratio qui mêle deux périmètres doit pouvoir se
    # repérer.
    consolidation = Column(String, nullable=True)

    fiscal_year = Column(Integer, nullable=True, index=True)
    fiscal_period_end = Column(Date, nullable=True)

    # Ratios, mêmes noms et même arithmétique que `financial_metrics`.
    roe = Column(Float, nullable=True, index=True)
    roa = Column(Float, nullable=True, index=True)
    net_margin = Column(Float, nullable=True, index=True)
    operating_margin = Column(Float, nullable=True, index=True)
    lt_debt_to_equity = Column(Float, nullable=True, index=True)
    current_ratio = Column(Float, nullable=True, index=True)
    revenue_cagr_3y = Column(Float, nullable=True, index=True)
    revenue_cagr_5y = Column(Float, nullable=True, index=True)
    net_income_cagr_3y = Column(Float, nullable=True, index=True)

    # Entrées brutes du dernier exercice, en `currency`.
    revenues = Column(Float, nullable=True)
    net_income = Column(Float, nullable=True)
    stockholders_equity = Column(Float, nullable=True)
    assets = Column(Float, nullable=True)

    # Profondeur réellement servie, par ligne : deux émetteurs du même millésime
    # n'ont pas le même historique, et un CAGR 5 ans absent doit se distinguer
    # d'un CAGR 5 ans nul.
    years_min = Column(Integer, nullable=True)
    years_max = Column(Integer, nullable=True)
    concepts_with_data = Column(Integer, nullable=True)

    source_snapshot = Column(Date, nullable=True)  # millésime le plus récent lu
    snapshot_date = Column(Date, nullable=False)  # date d'ingestion

    def to_dict(self) -> dict:
        """Sérialise la ligne (dates en ISO)."""
        return {
            "symbol": self.symbol,
            "cnpj": self.cnpj,
            "cvm_code": self.cvm_code,
            "source": self.source,
            "currency": self.currency,
            "consolidation": self.consolidation,
            "fiscal_year": self.fiscal_year,
            "fiscal_period_end": (
                self.fiscal_period_end.isoformat() if self.fiscal_period_end else None
            ),
            "roe": self.roe,
            "roa": self.roa,
            "net_margin": self.net_margin,
            "operating_margin": self.operating_margin,
            "lt_debt_to_equity": self.lt_debt_to_equity,
            "current_ratio": self.current_ratio,
            "revenue_cagr_3y": self.revenue_cagr_3y,
            "revenue_cagr_5y": self.revenue_cagr_5y,
            "net_income_cagr_3y": self.net_income_cagr_3y,
            "revenues": self.revenues,
            "net_income": self.net_income,
            "stockholders_equity": self.stockholders_equity,
            "assets": self.assets,
            "years_min": self.years_min,
            "years_max": self.years_max,
            "concepts_with_data": self.concepts_with_data,
            "source_snapshot": (
                self.source_snapshot.isoformat() if self.source_snapshot else None
            ),
            "snapshot_date": (
                self.snapshot_date.isoformat() if self.snapshot_date else None
            ),
        }


# --- OAuth (connecteur claude.ai) -------------------------------------------
#
# POSTGRES ET NON REDIS, et l'arbitrage tient au MODE DE DÉFAILLANCE, pas à la
# durabilité. `load_access_token` est appelé à CHAQUE requête MCP. Avec
# `REDIS_URL` absente — la dégradation gracieuse du dépôt l'autorise
# explicitement — `Cache` devient un no-op SILENCIEUX : le flux émettrait un
# jeton, le perdrait aussitôt, et l'utilisateur verrait une reconnexion en
# boucle sans le moindre message. C'est le « faux vert » que le dépôt proscrit
# partout ailleurs. Sans `DATABASE_URL`, l'engine est `None` et l'échec est net.
#
# L'objection « une table dans une base sans migration » est tombée à la
# mesure : `init_db` appelle `Base.metadata.create_all`, donc une table NEUVE
# est créée au démarrage. Ce que le dépôt ne sait pas faire, c'est ALTÉRER une
# table peuplée — ces deux-là naissent vides.
#
# Étude complète : `docs/phase0/phase0_mcp_oauth.md`.


class OAuthAuthorizationCode(Base):
    """Code d'autorisation, à USAGE UNIQUE et à vie très courte.

    Consommé — c'est-à-dire supprimé — dès l'échange contre un jeton. La
    suppression est ce qui rend l'usage unique : un code rejoué ne se trouve
    plus, donc l'échange échoue, sans qu'aucun compteur n'ait à être juste.

    `code_challenge` est stocké parce que PKCE se vérifie à l'échange, pas à
    l'émission : le SDK compare ici le `code_verifier` présenté au challenge
    reçu à l'autorisation.

    `resource` porte l'audience visée (RFC 8707). Elle est recopiée dans le
    jeton émis, et c'est elle qui permettra de refuser un jeton demandé pour
    une autre ressource.

    La table porte DEUX choses de nature différente, distinguées par rien
    d'autre que leur cycle de vie : une **demande en attente**, rangée par
    `authorize()` et connue du seul navigateur qu'on vient de rediriger, et un
    **code émis**, frappé par l'écran de consentement et rendu au client. La
    même ligne ne peut pas être les deux à la fois — la demande est supprimée
    à l'instant où le code est frappé.
    """

    __tablename__ = "oauth_authorization_codes"

    code = Column(String, primary_key=True)
    client_id = Column(String, nullable=False, index=True)
    scopes = Column(Text, nullable=False, default="")
    redirect_uri = Column(String, nullable=False)
    redirect_uri_provided_explicitly = Column(Boolean, nullable=False, default=False)
    code_challenge = Column(String, nullable=False)
    resource = Column(String, nullable=True)
    # `state` est l'opaque du client, à lui rendre tel quel au rappel — c'est
    # sa protection contre le CSRF, et un client conforme rejette un rappel
    # dont le `state` ne revient pas.
    #
    # Stocké, et pas seulement transporté : mesuré dans `mcp==1.12.4`, le SDK
    # ne le propage QUE sur le chemin d'erreur. Sur le succès il redirige vers
    # l'URL que `authorize()` rend, sans rien y ajouter — donc le `state` doit
    # traverser l'écran de consentement, c'est-à-dire survivre à un aller-
    # retour par le navigateur. Nullable : `state` est optionnel côté client,
    # et on n'en invente pas un quand il est absent.
    state = Column(String, nullable=True)
    expires_at = Column(DateTime(timezone=True), nullable=False, index=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)


class OAuthToken(Base):
    """Jeton d'accès ou de rafraîchissement.

    Une seule table pour les deux, contrairement au code : ils partagent
    exactement les mêmes colonnes et le même cycle, seule la durée change.
    `kind` les distingue, et il est indexé parce que la purge et la rotation
    filtrent dessus.

    Durées arrêtées : **accès 1 h, rafraîchissement 30 jours**, et le
    rafraîchissement est ROTATIF — chaque usage révoque l'ancien et en émet un
    neuf. La spec l'exige pour un client public, donc on est aligné plutôt
    qu'au-delà.
    """

    __tablename__ = "oauth_tokens"

    token = Column(String, primary_key=True)
    kind = Column(String, nullable=False, index=True)  # access | refresh
    client_id = Column(String, nullable=False, index=True)
    scopes = Column(Text, nullable=False, default="")
    resource = Column(String, nullable=True)
    expires_at = Column(DateTime(timezone=True), nullable=False, index=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)


# --- Snapshot des estimations d'analystes -----------------------------------
#
# Deux tables, et la seconde n'est pas un raffinement : mesuré en Phase 0,
# 18 symboles sur 30 sont REFUSÉS par FMP. Sans la table des captures, « on a
# regardé et la source a refusé » serait indiscernable de « on n'a pas
# regardé », et l'ensemble servi par FMP — qui est une LISTE et non un critère
# dérivable — ne pourrait jamais être découvert.
#
# Ces deux tables naissent VIDES, donc `create_all` les crée sans toucher aux
# tables existantes. Elles ne sont volontairement PAS dans
# `_RECREATED_WHEN_EMPTY` : dès le lendemain du premier run elles portent une
# donnée non reconstructible — un consensus d'analystes du 6 septembre ne se
# rattrape pas — exactement comme `transactions`.
#
# Étude complète : `docs/phase0/estimates_snapshot_phase0.md`.


class AnalystEstimatesSnapshot(Base):
    """Une prévision d'analystes, telle qu'une source la servait un jour donné.

    Clé naturelle à CINQ colonnes, `source` comprise. Ce n'est pas une
    étiquette : les deux sources se recouvrent sur l'univers US, ne portent pas
    les mêmes colonnes, et n'ont aucune raison de donner le même chiffre.
    **L'écart entre elles est l'information** ; une clé sans `source` forcerait
    à élire un gagnant, donc à jeter la moitié de la mesure en silence.

    Toutes les valeurs sont nullables, sans exception. Un `null` peut être une
    absence de donnée ou une absence de CONCEPT — l'EBITDA prévisionnel
    n'existe que chez FMP, `num_analysts_opinions` que chez yfinance — et
    `source` est ce qui permet de lire la différence.
    """

    __tablename__ = "analyst_estimates_snapshot"

    source = Column(String, primary_key=True)  # "yfinance" | "fmp"
    symbol = Column(String, primary_key=True)  # NOTRE symbole
    period_type = Column(String, primary_key=True)  # "annual" | "quarter"
    period_end = Column(Date, primary_key=True)  # fin d'exercice ABSOLUE
    snapshot_date = Column(Date, primary_key=True)  # jour logique de capture

    # Traçabilité de la source. `symbol_returned` existe parce qu'une source
    # peut résoudre un symbole autrement que nous : mesuré, Finnhub rend
    # `RIO.L` quand on demande `RIO` — la ligne de Londres et non l'ADR détenu,
    # 35 analystes contre 10. Même classe que la réattribution GORO et la
    # collision BCPC/BC-PC. La ligne est écrite MALGRÉ la divergence : une
    # anomalie se marque, elle ne se jette pas.
    symbol_returned = Column(String, nullable=True)
    symbol_matches = Column(Boolean, nullable=True, index=True)

    # L'étiquette brute de la source quand elle est RELATIVE ("0y", "+1y").
    # yfinance n'indexe pas par date : sans ancrage, empiler des `0y` jour
    # après jour empilerait deux exercices sous une même étiquette au
    # changement d'exercice. On garde le brut pour que la donnée reste
    # RECALABLE si l'ancrage se révélait faux — la règle n'est mesurée que sur
    # quatre émetteurs, qui clôturent tous au 31 décembre.
    period_label = Column(String, nullable=True)
    fiscal_year = Column(Integer, nullable=True, index=True)
    fetched_at = Column(DateTime(timezone=True), nullable=False)

    eps_low = Column(Float, nullable=True)
    eps_avg = Column(Float, nullable=True)
    eps_high = Column(Float, nullable=True)
    revenue_low = Column(Float, nullable=True)
    revenue_avg = Column(Float, nullable=True)
    revenue_high = Column(Float, nullable=True)

    # FMP seul : yfinance ne sert aucune de ces six familles.
    ebitda_low = Column(Float, nullable=True)
    ebitda_avg = Column(Float, nullable=True)
    ebitda_high = Column(Float, nullable=True)
    ebit_low = Column(Float, nullable=True)
    ebit_avg = Column(Float, nullable=True)
    ebit_high = Column(Float, nullable=True)
    net_income_low = Column(Float, nullable=True)
    net_income_avg = Column(Float, nullable=True)
    net_income_high = Column(Float, nullable=True)
    sga_low = Column(Float, nullable=True)
    sga_avg = Column(Float, nullable=True)
    sga_high = Column(Float, nullable=True)

    # TROIS comptes, jamais fondus en un. Mesuré : aucun des quatre titres du
    # portefeuille n'a les trois égaux, et EOG va de 9 à 27. Ce sont trois
    # panels — ceux qui notent le titre, ceux qui prévoient l'EPS, ceux qui
    # prévoient le chiffre d'affaires.
    num_analysts_eps = Column(Integer, nullable=True)
    num_analysts_revenue = Column(Integer, nullable=True)
    num_analysts_opinions = Column(Integer, nullable=True)

    year_ago_eps = Column(Float, nullable=True)
    year_ago_revenue = Column(Float, nullable=True)

    # Contexte yfinance, gratuit à l'écriture : la source porte déjà 90 jours
    # de révision sur l'EPS. Le snapshot ÉTEND cet historique, il ne le crée
    # pas — et ces cinq colonnes le rendent lisible sans second appel.
    eps_current = Column(Float, nullable=True)
    eps_7d = Column(Float, nullable=True)
    eps_30d = Column(Float, nullable=True)
    eps_60d = Column(Float, nullable=True)
    eps_90d = Column(Float, nullable=True)
    eps_up_7d = Column(Integer, nullable=True)
    eps_up_30d = Column(Integer, nullable=True)
    eps_down_7d = Column(Integer, nullable=True)
    eps_down_30d = Column(Integer, nullable=True)

    def to_dict(self) -> dict:
        """Sérialise la ligne (dates en ISO)."""
        payload = {
            column.name: getattr(self, column.name) for column in self.__table__.columns
        }
        for key in ("period_end", "snapshot_date"):
            value = payload.get(key)
            payload[key] = value.isoformat() if value else None
        fetched = payload.get("fetched_at")
        payload["fetched_at"] = fetched.isoformat() if fetched else None
        return payload


class AnalystEstimatesCapture(Base):
    """Une TENTATIVE de capture, qu'elle ait produit des lignes ou non.

    Écrite à chaque appel, succès compris. Elle porte trois choses qu'aucune
    autre table ne porte :

    1. « on a regardé et la source a refusé » — 18 lignes sur 30 dès le premier
       jour, et un trou sans elle serait ambigu ;
    2. la DÉCOUVERTE du périmètre FMP : l'ensemble servi est une liste qu'on ne
       peut que demander et retenir, donc c'est cette table qui la mémorise ;
    3. la preuve qu'une journée n'a pas été sautée.

    `status` distingue `refused` (la source oppose un message) de `empty` (elle
    répond, sans donnée). Les confondre ferait re-sonder tous les jours un
    symbole définitivement hors plan.
    """

    __tablename__ = "analyst_estimates_capture"

    source = Column(String, primary_key=True)
    symbol = Column(String, primary_key=True)
    snapshot_date = Column(Date, primary_key=True)

    status = Column(String, nullable=False, index=True)
    rows_written = Column(Integer, nullable=False, default=0)
    http_status = Column(Integer, nullable=True)
    error_message = Column(Text, nullable=True)
    symbol_returned = Column(String, nullable=True)
    fetched_at = Column(DateTime(timezone=True), nullable=False)

    def to_dict(self) -> dict:
        """Sérialise la ligne (dates en ISO)."""
        return {
            "source": self.source,
            "symbol": self.symbol,
            "snapshot_date": (
                self.snapshot_date.isoformat() if self.snapshot_date else None
            ),
            "status": self.status,
            "rows_written": self.rows_written,
            "http_status": self.http_status,
            "error_message": self.error_message,
            "symbol_returned": self.symbol_returned,
            "fetched_at": self.fetched_at.isoformat() if self.fetched_at else None,
        }


class PortfolioSettings(Base):
    """Réglages du portefeuille saisis par l'utilisateur. UNE seule ligne.

    Table NEUVE, et c'est ce qui rend le chantier bon marché : `init_db` fait
    `create_all`, dont le `checkfirst` par défaut ne crée que ce qui manque.
    Loger la cible dans `transactions` aurait au contraire demandé d'altérer
    une table peuplée — précisément ce que le dépôt ne sait pas faire sans
    Alembic, retiré par décision.

    Pourquoi une table et pas `config_portfolio.py` : la cible est une donnée
    SAISIE, pas une constante de code. En dur, la changer demanderait un
    déploiement pour un chiffre personnel.

    Ligne unique d'identifiant `SETTINGS_ROW_ID`. Un portefeuille, un jeu de
    réglages : il n'y a pas d'authentification et donc pas de second porteur à
    distinguer. Le jour où il y en aurait un, c'est une colonne de plus, pas
    une refonte.
    """

    __tablename__ = "portfolio_settings"

    id = Column(Integer, primary_key=True, autoincrement=False)

    # Fourchette de versement mensuel visée. `max` est NULLABLE à dessein :
    # « 150 €/mois » est une cible à une seule borne, et inventer un plafond
    # ferait apparaître un `above_target` que personne n'a déclaré.
    dca_target_min_eur = Column(Float, nullable=True)
    dca_target_max_eur = Column(Float, nullable=True)
    # Quand la cible a été saisie. Sert à dater la déclaration, pas à la borner :
    # une cible posée en septembre s'applique aussi aux mois antérieurs, faute
    # d'historique de cible — et le payload ne prétend pas le contraire.
    dca_target_set_at = Column(DateTime(timezone=True), nullable=True)

    def dca_target(self) -> dict | None:
        """La cible sous la forme servie, ou `None` si elle n'a jamais été posée.

        `None` et « 0 » ne disent pas la même chose : une cible absente n'est
        pas une cible nulle, et c'est ce qui décide si les écarts sont
        calculables.
        """
        if self.dca_target_min_eur is None:
            return None
        return {
            "min_eur": self.dca_target_min_eur,
            "max_eur": self.dca_target_max_eur,
            "currency": "EUR",
            "set_at": (
                self.dca_target_set_at.isoformat() if self.dca_target_set_at else None
            ),
        }


class HalalStatus(Base):
    """Statut de conformité halal d'un titre, SAISI À LA MAIN par le product owner.

    Une ligne = un symbole vérifié. Aucune source externe n'alimente cette
    table : le verdict est lu par un humain chez son certificateur, puis
    recopié. Aucun calcul, aucun verdict maison, aucun LLM — nous ne disposons
    ni des ratios AAOIFI ni de la méthodologie complète, et un chiffre calculé
    ressemblerait à un chiffre mesuré.

    Écriture par `python -m scripts.set_halal_status`, en manuel, jamais au
    boot, jamais en cron. Il n'existe **aucun endpoint d'écriture et aucun
    outil MCP d'écriture** : c'est l'absence d'outil MCP, et non la clé
    partagée, qui garantit qu'un agent ne pose pas un verdict religieux à la
    place de l'utilisateur — la clé part en clair dans le bundle du front
    (cf. `app/middleware.py`), elle n'est pas une authentification.

    ATTENTION — LE SCHÉMA DOIT ÊTRE COMPLET DU PREMIER COUP.
    `init_db` fait `create_all`, dont le `checkfirst` par défaut ne crée que
    les tables MANQUANTES : **une colonne ajoutée après coup sur une table
    déjà créée n'est jamais émise**, et le défaut ne se voit qu'à la première
    écriture, en production, sous la forme d'une colonne inconnue. Une fois
    cette table peuplée des quelques lignes saisies à la main, l'ajout d'une
    colonne demandera un `ALTER TABLE` manuel — le dépôt n'a pas d'Alembic,
    retiré par décision. C'est la raison d'être de `notes` : du texte libre
    absorbe ce qui n'a pas été prévu sans rouvrir le schéma.

    Corollaire : ne PAS ajouter cette table à `_RECREATED_WHEN_EMPTY`
    (`app/db/database.py`). Une table absente de ce tuple n'est jamais
    inspectée ni supprimée au boot, ce qui est exactement le comportement
    voulu — et l'y mettre ferait perdre les saisies le jour où elle serait
    momentanément vide.

    Clé = le symbole sous sa FORME PORTEFEUILLE, celle que porte
    `transactions.ticker` : `AIXA`, jamais `AIXA.DE`. Mesuré en Phase 0 §3 :
    `ticker_profile("AIXA")` rend 404 et le profil yfinance d'`AIXA.DE` ne
    porte aucune clé `isin`, là où RIO, EOG et TMDX en portent une via FMP.
    L'ISIN ne peut donc pas être la clé — il n'est disponible pour les quatre
    positions que parce qu'il a lui-même été saisi à la main dans
    `transactions`, et `universe` n'a pas de colonne ISIN à joindre.

    Le coût de ce choix est nommé plutôt que masqué : AIXTRON occupe 17 lignes
    de l'univers, et une saisie sur `AIXA` en laisse 16 en « jamais vérifié ».
    Propager par heuristique de ticker serait exactement l'impression que la
    doctrine interdit.
    """

    __tablename__ = "halal_status"

    # Le symbole tel que le portefeuille le porte. Jamais celui rendu par une
    # source tierce : c'est la clé de jointure avec `transactions.ticker`.
    symbol = Column(String, primary_key=True)

    # NOT NULL, et c'est la contrainte qui rend les trois états impossibles à
    # confondre. Une ligne existe PARCE QU'une vérification a eu lieu ; une
    # ligne à verdict nul serait une quatrième chose, indiscernable d'une
    # absence de ligne. Si la vérification n'a pas abouti, on n'écrit rien.
    verdict = Column(String, nullable=False, index=True)  # cf. services.halal_status.VERDICTS

    # Texte libre, NOT NULL : « aucune source ne ment sur son nom » impose de
    # dire d'où vient le verdict. Une énumération de sources figerait
    # aujourd'hui un choix de certificateur que le product owner doit pouvoir
    # changer sans déploiement.
    verified_source = Column(Text, nullable=False)

    # Le jour de la vérification MANUELLE. C'est la seule donnée que ce
    # chantier produit et qu'aucune source externe ne peut produire : un
    # certificateur affiche un statut, il n'affiche pas « tu as vérifié ça il
    # y a huit mois ».
    verified_at = Column(Date, nullable=False)

    # Péremption SURCHARGEABLE PAR LIGNE, défaut 90 jours. Justification
    # mesurée en Phase 0 §5.2 : le dénominateur du ratio de dette AAOIFI est
    # la capitalisation, donc le ratio bouge avec le prix à bilan inchangé —
    # mesuré, TMDX est à 7,7 % de baisse de cours du seuil de 30 %, quand RIO
    # et EOG en sont à 141 % et 177 %. Une durée unique servirait mal les deux
    # extrêmes ; une constante de code demanderait un déploiement pour un
    # arbitrage personnel.
    valid_for_days = Column(
        Integer, nullable=False, default=DEFAULT_VALID_FOR_DAYS
    )

    # Audit, pas clé. Validé par `is_valid_isin` à la saisie.
    isin = Column(String, nullable=True)
    # Audit : la raison sociale AU MOMENT de la saisie. Un émetteur renommé ou
    # un symbole réattribué se repère en comparant ce champ au profil servi.
    company = Column(String, nullable=True)
    # Réserves du vérificateur, rendues verbatim. Vide le plus souvent, et
    # présent dès la v1 pour la raison de schéma expliquée plus haut.
    notes = Column(Text, nullable=True)

    created_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)
    updated_at = Column(
        DateTime(timezone=True), nullable=False, default=_utcnow, onupdate=_utcnow
    )

    def to_dict(self) -> dict:
        """Sérialise la ligne. `verified_at` reste un `date`, pas une chaîne.

        Volontaire : `app/services/halal_status.py` fait de l'arithmétique de
        dates dessus, et lui passer une chaîne l'obligerait à reparser — un
        aller-retour où se perd un fuseau. La conversion ISO a lieu une seule
        fois, dans `build_payload`, au moment de servir.
        """
        return {
            "symbol": self.symbol,
            "verdict": self.verdict,
            "verified_source": self.verified_source,
            "verified_at": self.verified_at,
            "valid_for_days": self.valid_for_days,
            "isin": self.isin,
            "company": self.company,
            "notes": self.notes,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class HalalStatusHistory(Base):
    """Chaque saisie de statut halal, telle qu'écrite (lot 16-1a).

    `halal_status` est écrasée par conception — une ligne par symbole, clé
    primaire — donc une re-vérification efface la précédente. Phase 0
    `docs/phase0/piste-audit.md` §2 : l'historique ne se fait pas en
    verrouillant cette table, il se fait ici, en **ajout seul** : ni
    `updated_at`, ni retrait. Écrite par `scripts.set_halal_status` **dans la
    transaction** de la saisie : une ligne écrasée sans sa trace, ou une trace
    sans sa ligne, ne peut pas exister.

    Production au 2026-11-29 : 0 statut saisi sur 6 lignes détenues (§3),
    donc rien n'a encore été écrasé et l'historique part complet.

    Les colonnes sont celles que `halal_status.validate_entry` rend, recopiées
    telles qu'écrites dans `halal_status` — y compris un `isin` remis à `null`
    par une re-saisie qui ne le donne pas.
    """

    __tablename__ = "halal_status_history"

    id = Column(Integer, primary_key=True, autoincrement=True)
    # L'HORLOGE DE LA BASE : deux saisies d'un même jour restent ordonnées, et
    # le poste qui saisit ne choisit pas l'instant de sa trace.
    recorded_at = Column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), index=True
    )

    symbol = Column(String, nullable=False, index=True)  # forme PORTEFEUILLE
    verdict = Column(String, nullable=False)
    verified_source = Column(Text, nullable=False)
    verified_at = Column(Date, nullable=False)
    valid_for_days = Column(Integer, nullable=False)
    isin = Column(String, nullable=True)
    company = Column(String, nullable=True)
    notes = Column(Text, nullable=True)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "recorded_at": self.recorded_at.isoformat() if self.recorded_at else None,
            "symbol": self.symbol,
            "verdict": self.verdict,
            "verified_source": self.verified_source,
            "verified_at": self.verified_at.isoformat() if self.verified_at else None,
            "valid_for_days": self.valid_for_days,
            "isin": self.isin,
            "company": self.company,
            "notes": self.notes,
        }


class WatchlistItem(Base):
    """Un titre SUIVI. Une ligne = un symbole mis en favori par l'utilisateur.

    Table NEUVE : `init_db` fait `create_all`, dont le `checkfirst` par défaut
    ne crée que ce qui manque, et elle naît donc au démarrage. C'est le
    troisième passage par ce chemin après `portfolio_settings` et
    `halal_status`, tous deux présents en production — le mécanisme est
    vérifié, pas supposé.

    **NE PAS l'ajouter à `_RECREATED_WHEN_EMPTY`** (`app/db/database.py`). Une
    watchlist vide est un état NORMAL — celui du premier jour — et non une
    table à recréer. L'y mettre ferait perdre les favoris au premier boot qui
    suivrait un retrait du dernier titre.

    ATTENTION — LE SCHÉMA DOIT ÊTRE COMPLET DU PREMIER COUP, pour la raison
    déjà écrite sur `HalalStatus` : `create_all` ne touche jamais une table qui
    existe, donc **une colonne ajoutée après coup n'est jamais émise** et le
    défaut ne se voit qu'à la première écriture, en production, sous la forme
    d'une colonne inconnue. C'est la raison d'être de `notes` — du texte libre
    absorbe ce qui n'a pas été prévu sans rouvrir le schéma — et celle de
    `halal_symbol`, posé maintenant alors qu'il ne sert encore à rien.

    **Aucune clé étrangère, aucune jointure vers `transactions`.** Mesuré en
    Phase 0 (`docs/phase0/watchlist.md` §2.4) : `AIXA` — une position réellement
    détenue — n'existe PAS dans `universe`, qui porte `AIXA.DE` et 18 autres
    lignes AIXTRON. Les deux tables ne parlent pas la même langue de symboles,
    et une contrainte les liant figerait une équivalence qui n'existe pas.
    """

    __tablename__ = "watchlist"

    # Le symbole tel que `universe` le porte — c'est de là qu'il vient, la
    # recherche étant servie par `/api/v1/screener`. JAMAIS la forme
    # portefeuille : `AIXA` n'est pas une ligne de l'univers, `AIXA.DE` en est
    # une.
    #
    # `primary_key` EST la contrainte d'unicité demandée : un symbole ne peut
    # être suivi qu'une fois, et l'ajout d'un doublon se refuse sur cette
    # contrainte plutôt que sur un contrôle applicatif qu'une seconde route
    # oublierait un jour. Un portefeuille, un porteur — il n'y a pas
    # d'authentification, donc pas de second utilisateur à distinguer, et c'est
    # le même raisonnement que `PortfolioSettings`. Le jour où il y en aurait
    # un, c'est une colonne de plus dans une clé composite, pas une refonte.
    symbol = Column(String, primary_key=True)

    # Quand le titre a été mis en favori. Sert l'ordre d'affichage par défaut,
    # et rien d'autre : ce n'est pas une date d'entrée en position.
    added_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)

    # Texte libre. La soupape imposée par l'absence d'Alembic, cf. plus haut.
    notes = Column(Text, nullable=True)

    # LE PONT VERS `halal_status`, POSÉ MAINTENANT ET NON SERVI.
    #
    # `halal_status` est clé par la forme PORTEFEUILLE du symbole (`AIXA`),
    # que `universe` ne porte pas — donc aucune jointure directe n'est possible
    # depuis `symbol`. Ce champ est la seule chose qui pourrait la rendre
    # possible : la forme sous laquelle le verdict a été, ou sera, saisi.
    #
    # Il n'est **ni servi ni affiché en PR 1**, et c'est une décision, pas un
    # oubli. Mesuré le 2026-09-13 : `halal_status` contient **0 ligne** en
    # production. Une colonne qui dirait « jamais vérifié » sur 100 % des
    # lignes serait du bruit, et le bruit finit par être lu comme un verdict.
    # Le champ attend d'être remplissable ; la colonne attend qu'il le soit.
    #
    # `null` ici ne veut PAS dire « non halal » ni « inconnu » : il veut dire
    # qu'aucune correspondance n'a été posée. Il n'y a pas de troisième état.
    halal_symbol = Column(String, nullable=True)

    def to_dict(self) -> dict:
        """Sérialise la ligne. `halal_symbol` n'en sort PAS.

        Ce n'est pas une omission : le champ existe pour que le schéma soit
        complet du premier coup, et le servir maintenant l'exposerait à un
        front qui n'a rien à en faire avant la PR où le halal est rendu.
        """
        return {
            "symbol": self.symbol,
            "added_at": self.added_at.isoformat() if self.added_at else None,
            "notes": self.notes,
        }


# --- Découverte : ce que le screener ne savait pas filtrer -------------------
#
# TABLE NEUVE, et c'est le cœur de l'arbitrage de schéma. `create_all` crée une
# table manquante au démarrage ; ce qu'il ne sait pas faire, c'est ALTÉRER une
# table peuplée. Ajouter la capitalisation en montant à `financial_metrics`
# (6 985 lignes en production) aurait donc exigé un `ALTER TABLE` manuel sur la
# table qui porte tous les ratios du screener — et un ALTER manqué ne se voit
# qu'à la première écriture, en production, sous la forme d'une colonne
# inconnue. Une table neuve naît vide : elle n'a rien à migrer.
#
# **Elle n'a PAS sa place dans `_RECREATED_WHEN_EMPTY`**, exactement pour la
# raison qui en écarte `financial_metrics` : son `refresh_*` la régénère, et
# une recréation au boot masquerait une ingestion oubliée derrière une table
# vide mais neuve.
#
# QUATRE GROUPES DE COLONNES, QUATRE CADENCES, QUATRE DATES DE SNAPSHOT. Les
# confondre serait la même faute que confondre `snapshot_date` (univers) et
# `metrics_snapshot_date` (bulk) dans la réponse du screener : un cours du jour
# et un jeu d'initiés vieux de cinq mois ne se lisent pas pareil, et une seule
# date les ferait passer pour aussi frais l'un que l'autre.
class DiscoveryMetrics(Base):
    """Ce qu'il faut pour DÉCOUVRIR un titre qu'on ne détient pas.

    Une ligne = un symbole, alimentée par `scripts/refresh_discovery_metrics.py`
    en manuel, par étapes indépendantes (`--stage`). Chaque étape écrit ses
    colonnes et SA date de snapshot ; aucune n'a besoin des autres.

    `financial_metrics` n'est pas modifiée. Les deux tables se joignent au
    screener par `symbol`, en LEFT JOIN, comme elle : sans borne active, la
    présence de la jointure ne retire aucune ligne de l'univers.
    """

    __tablename__ = "discovery_metrics"

    symbol = Column(String, primary_key=True)
    cik = Column(Integer, nullable=True, index=True)

    # --- Étape `market` : la capitalisation devient un MONTANT ---------------
    #
    # La chaîne est `capitalisation = cours x actions x facteur de splits`, et
    # le troisième terme n'est pas une précaution : mesuré sur 600 émetteurs du
    # périmètre, **6,7 % ont subi un split sur douze mois**, presque tous des
    # regroupements de micro-capitalisations (ALCE 1:2500, ADTX trois fois).
    # Un nombre d'actions daté d'un dépôt multiplié par un cours d'aujourd'hui
    # sans ce facteur est faux du ratio — c'est le piège des splits du module
    # portefeuille, rencontré ici une quatrième fois.
    price = Column(Float, nullable=True)
    price_date = Column(Date, nullable=True)
    price_currency = Column(String, nullable=True)
    shares_outstanding = Column(Float, nullable=True)
    shares_as_of = Column(Date, nullable=True)
    # `dei_cover_page` | `xbrl_period_end` | `xbrl_diluted_average`. La base est
    # SERVIE et jamais substituée en silence : trois bases différentes ne
    # mesurent pas la même chose, et un écart de rachats se lit dans l'écart.
    shares_basis = Column(String, nullable=True)
    split_factor_since_shares = Column(Float, nullable=True)
    market_cap = Column(Float, nullable=True, index=True)
    # POURQUOI la capitalisation est absente, quand elle l'est. Quatre refus
    # mesurés, chacun corrigeant un chiffre faux ET plausible : préférentielle
    # héritant du compte d'actions ordinaires (BAC-PL à 8 741 Md$), ADR d'un
    # déposant étranger (VIK à 37 561 Md$), second ticker du même CIK (GOOG et
    # GOOGL comptés deux fois), base d'actions non vérifiée. Une absence sans
    # raison enverrait chercher la panne au mauvais endroit.
    market_cap_status = Column(String, nullable=True, index=True)
    dividend_ttm_per_share = Column(Float, nullable=True)
    dividend_yield = Column(Float, nullable=True, index=True)  # en %
    market_snapshot_date = Column(Date, nullable=True)

    # --- Le change d'une capitalisation CONVERTIE ---------------------------
    #
    # `market_cap` est servi sous la clé `market_cap_usd`, et le front épingle
    # le symbole `$` sur le NOM du champ (`peersSelection.js`). Une ligne cotée
    # en réaux est donc convertie **à l'écriture**, et les trois colonnes
    # ci-dessous sont ce qui distingue une mesure d'un chiffre : sans le taux
    # et sa date, le montant n'est pas rejouable et personne ne peut dire de
    # quel jour il date. **Un taux ne se sert jamais sans sa date** — même
    # règle que `fx_as_of` de `/portfolio/summary` et que `fx.approximation`
    # du bloc risque.
    #
    # Elles restent `null` sur les 6 989 lignes américaines, qui cotent en
    # dollars et ne convertissent rien : un `1.0` y affirmerait une conversion
    # qui n'a pas eu lieu.
    #
    # `market_cap_fx_rate` est le nombre de dollars pour UNE unité de la devise
    # de cotation (`price_currency`), dans ce sens et pas l'autre : c'est celui
    # qui multiplie, donc celui qui se vérifie à la main depuis `price`,
    # `shares_outstanding` et `market_cap`.
    market_cap_fx_rate = Column(Float, nullable=True)
    market_cap_fx_rate_date = Column(Date, nullable=True)
    market_cap_fx_source = Column(String, nullable=True)

    # --- Étape `bulk` : les scores de qualité, pré-calculés ------------------
    #
    # Mesuré : `compute_quality` coûte **0,54 ms par émetteur**, soit +4 s sur
    # les 236 s de parse des 6 985 émetteurs du périmètre (+1,6 %). Le calcul à
    # la demande de `/quality` reste la référence par titre ; ces colonnes
    # existent pour que l'univers soit FILTRABLE, ce qu'un calcul par titre ne
    # permet pas.
    #
    # Le Z d'origine (1968) n'est PAS ici : il exige un cours, un code SIC
    # 2000-3999 et un déposant domestique, donc il croiserait trois étapes. Le
    # Z" (1995) n'exige aucun prix — c'est lui qui se filtre.
    quality_fiscal_year = Column(Integer, nullable=True)
    piotroski = Column(Float, nullable=True, index=True)
    # 6 sur 7 n'est pas 6 sur 9 : le nombre de critères ÉVALUÉS accompagne
    # toujours le score, sans quoi un trou de données se lirait comme un
    # jugement défavorable.
    piotroski_criteria_evaluated = Column(Integer, nullable=True)
    altman_z2 = Column(Float, nullable=True, index=True)
    roic = Column(Float, nullable=True, index=True)  # en %
    dupont_roe = Column(Float, nullable=True)  # en %
    beneish_m = Column(Float, nullable=True)
    # Dette totale du dernier exercice, en USD UNIQUEMENT — même règle que les
    # entrées brutes de `financial_metrics` : un montant sans colonne de devise
    # ferait lire des euros comme des dollars. Les scores, eux, sont sans unité
    # et restent calculés dans toutes les devises.
    total_debt = Column(Float, nullable=True)
    total_debt_currency = Column(String, nullable=True)
    bulk_snapshot_date = Column(Date, nullable=True)

    # --- Étape `classification` : le SIC de la SEC, à côté du GICS approximé -
    #
    # `universe.sector` vient de FinanceDatabase : un GICS APPROXIMÉ par la
    # communauté. Le SIC est le classement que la SEC applique elle-même au
    # déposant. Les deux sont servis côte à côte et aucun ne remplace l'autre :
    # le GICS parle le vocabulaire de l'investisseur, le SIC celui du
    # régulateur, et c'est le SIC qui décide si l'Altman Z d'origine s'applique.
    sic = Column(Integer, nullable=True, index=True)
    sic_description = Column(String, nullable=True)
    sic_division = Column(String, nullable=True, index=True)  # lettre A à J
    country_incorporation = Column(String, nullable=True, index=True)
    classification_snapshot_date = Column(Date, nullable=True)

    # --- Étape `insiders` : les achats groupés, sur tout le marché -----------
    #
    # UNE MESURE, JAMAIS UN SIGNAL D'ACHAT — même règle que `/insiders`. Le
    # compte d'initiés distincts ayant acheté sur le marché (code `P`) pendant
    # la fenêtre du jeu trimestriel, rien d'autre.
    #
    # La fenêtre est stockée PAR LIGNE parce qu'elle n'est pas « récemment » :
    # le jeu le plus récent au 2026-09-18 est `2026q1`, donc des dépôts de
    # janvier à mars 2026. Servir « plusieurs initiés ont acheté récemment »
    # sans dater la fenêtre serait la seule vraie façon de mentir ici.
    insider_buyers = Column(Integer, nullable=True, index=True)
    insider_buy_transactions = Column(Integer, nullable=True)
    insider_buy_value = Column(Float, nullable=True)
    insider_window_start = Column(Date, nullable=True)
    insider_window_end = Column(Date, nullable=True)
    insider_dataset = Column(String, nullable=True)  # « 2026q1 »
    insider_snapshot_date = Column(Date, nullable=True)

    def to_dict(self) -> dict:
        """Sérialise la ligne (dates en ISO) pour l'API."""
        return {
            "symbol": self.symbol,
            "cik": self.cik,
            "price": self.price,
            "price_date": self.price_date.isoformat() if self.price_date else None,
            "price_currency": self.price_currency,
            "shares_outstanding": self.shares_outstanding,
            "shares_as_of": (
                self.shares_as_of.isoformat() if self.shares_as_of else None
            ),
            "shares_basis": self.shares_basis,
            "split_factor_since_shares": self.split_factor_since_shares,
            "market_cap": self.market_cap,
            "market_cap_status": self.market_cap_status,
            "dividend_ttm_per_share": self.dividend_ttm_per_share,
            "dividend_yield": self.dividend_yield,
            "market_snapshot_date": (
                self.market_snapshot_date.isoformat()
                if self.market_snapshot_date
                else None
            ),
            "market_cap_fx_rate": self.market_cap_fx_rate,
            "market_cap_fx_rate_date": (
                self.market_cap_fx_rate_date.isoformat()
                if self.market_cap_fx_rate_date
                else None
            ),
            "market_cap_fx_source": self.market_cap_fx_source,
            "quality_fiscal_year": self.quality_fiscal_year,
            "piotroski": self.piotroski,
            "piotroski_criteria_evaluated": self.piotroski_criteria_evaluated,
            "altman_z2": self.altman_z2,
            "roic": self.roic,
            "dupont_roe": self.dupont_roe,
            "beneish_m": self.beneish_m,
            "total_debt": self.total_debt,
            "total_debt_currency": self.total_debt_currency,
            "bulk_snapshot_date": (
                self.bulk_snapshot_date.isoformat() if self.bulk_snapshot_date else None
            ),
            "sic": self.sic,
            "sic_description": self.sic_description,
            "sic_division": self.sic_division,
            "country_incorporation": self.country_incorporation,
            "classification_snapshot_date": (
                self.classification_snapshot_date.isoformat()
                if self.classification_snapshot_date
                else None
            ),
            "insider_buyers": self.insider_buyers,
            "insider_buy_transactions": self.insider_buy_transactions,
            "insider_buy_value": self.insider_buy_value,
            "insider_window_start": (
                self.insider_window_start.isoformat()
                if self.insider_window_start
                else None
            ),
            "insider_window_end": (
                self.insider_window_end.isoformat() if self.insider_window_end else None
            ),
            "insider_dataset": self.insider_dataset,
            "insider_snapshot_date": (
                self.insider_snapshot_date.isoformat()
                if self.insider_snapshot_date
                else None
            ),
        }


class SchedulerRun(Base):
    """Une exécution du planificateur : ce qu'elle a fait, ou pas fait, et pourquoi.

    **Cette table existe pour une raison précise : un cron qui échoue tous les
    jours ressemble à un cron qui marche.** Le code de sortie non nul part dans
    les journaux Railway, que personne ne lit sans raison de les ouvrir ; le
    bloc `freshness` de `/api/v1/health`, lui, ne voit que l'âge du jeu — et un
    jeu quotidien qui n'a pas bougé depuis deux jours ressemble à un jeu qui
    n'a pas encore bougé aujourd'hui. Ces lignes rendent la troisième
    information : **on a essayé, et voilà ce que ça a donné.**

    Elle n'est PAS dans `_RECREATED_WHEN_EMPTY` : son état de régime est
    peuplé, pas vide, et la règle de `docs/no-nominal-ddl.md` écarte de cette
    liste toute table dont le vide n'est pas exceptionnel.

    `outcome` distingue quatre issues, et les quatre sont utiles :

    | valeur | ce qui s'est passé | code de sortie |
    |---|---|---|
    | `ok` | le travail a été fait | 0 |
    | `skipped` | le jeu était frais, ou la source n'a rien publié de neuf | 0 |
    | `locked` | une autre exécution tenait le verrou | 0 |
    | `failed` | au moins une étape a échoué | **non nul** |

    Confondre `skipped` et `ok` effacerait la seule donnée qui dit si la
    cadence est BIEN CALÉE : un job qui sort toujours `skipped` tourne trop
    souvent, un job qui sort toujours `ok` tourne peut-être trop peu.
    """

    __tablename__ = "scheduler_runs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    job = Column(String, nullable=False, index=True)
    dataset = Column(String, nullable=False, index=True)
    started_at = Column(DateTime(timezone=True), nullable=False, index=True)
    finished_at = Column(DateTime(timezone=True), nullable=True)
    duration_seconds = Column(Float, nullable=True)
    outcome = Column(String, nullable=False, index=True)
    # La raison lisible de l'issue — « frais : 0 j < 1 j », « périmé : 4 j >= 1 j »,
    # « étape 2/4 en échec (code 1) ». C'est la ligne de journal, conservée.
    reason = Column(Text, nullable=True)
    exit_code = Column(Integer, nullable=True)
    # L'âge du jeu AU MOMENT DE LA DÉCISION, pas après le travail : c'est lui
    # qui justifie l'issue, et le relire après coup donnerait toujours 0.
    age_days_before = Column(Integer, nullable=True)

    def to_dict(self) -> dict:
        """Sérialise la ligne (dates en ISO)."""
        return {
            "id": self.id,
            "job": self.job,
            "dataset": self.dataset,
            "started_at": self.started_at.isoformat() if self.started_at else None,
            "finished_at": self.finished_at.isoformat() if self.finished_at else None,
            "duration_seconds": self.duration_seconds,
            "outcome": self.outcome,
            "reason": self.reason,
            "exit_code": self.exit_code,
            "age_days_before": self.age_days_before,
        }


# ---------------------------------------------------------------------------
# Portefeuille FICTIF de l'équipe du fonds — trois tables en AJOUT SEUL
# ---------------------------------------------------------------------------
#
# Ces trois tables servent à JUGER un dispositif qui produit lui-même les
# lignes qu'on y lit. Tout leur contrat vient de là, et il tient en trois
# points :
#
# 1. **Ajout seul.** Aucun script n'expose de chemin de modification ni de
#    suppression. Un journal qu'on peut réécrire ne mesure rien.
# 2. **L'horodatage vient du SERVEUR DE BASE** (`server_default=func.now()`),
#    jamais de l'appelant. Mesuré en Phase 0 §6 : il n'existe aucun relais en
#    écriture dans les 81 outils MCP, donc la seule alternative crédible était
#    une saisie humaine — qui daterait la TRANSCRIPTION et non la proposition,
#    et ferait tomber « prix d'entrée = première clôture APRÈS la proposition »
#    sans qu'aucun test ne casse.
# 3. **Aucun outil MCP d'écriture n'est ajouté.** La surface de lecture reste
#    en lecture seule, donc un modèle qui consulte le portefeuille fictif ne
#    peut pas récrire son propre historique.
#
# AUCUNE des trois n'entre dans `_RECREATED_WHEN_EMPTY` : leur état de régime
# est peuplé, et le vide y est l'état du premier jour. Elles sont NEUVES, donc
# `create_all` les crée d'un seul tenant et aucun `ALTER TABLE` n'est en jeu —
# mais la contrepartie est la même que pour `halal_status` : **le schéma doit
# être complet du premier coup**, une colonne ajoutée après coup sur une table
# déjà créée n'étant jamais émise. D'où un `notes` partout.
#
# PREMIÈRES CLÉS ÉTRANGÈRES DU DÉPÔT, et c'est délibéré. Les neuf autres tables
# n'en portent aucune parce qu'aucune ne dépend d'une autre pour avoir du sens.
# Ici la chaîne proposition → position → valorisation EST la mesure : une
# valorisation orpheline ne casserait rien visiblement, elle ferait juste
# disparaître une ligne du scorecard. À savoir : SQLite ne les applique pas
# sans `PRAGMA foreign_keys=ON`, donc c'est Postgres qui les tient, et aucun
# test ne prétend le contraire.


class FundProposal(Base):
    """Une proposition de l'équipe du fonds : la revendication, horodatée.

    Une ligne = un acte de proposition, **immuable**. Ni `updated_at`, ni
    colonne d'état : solder une position n'altère pas la proposition qui l'a
    ouverte, c'est une proposition `EXIT` de plus. L'absence d'`updated_at` est
    donc un fait de conception et non un oubli — une ligne d'ajout seul n'a pas
    de date de modification.

    `role` est du TEXTE LIBRE non vide, et pas une énumération : l'équipe est
    décrite sur une page qui bouge encore, et figer ses intitulés ici
    obligerait à déployer pour renommer un poste. Même arbitrage que
    `verified_source` dans `halal_status`. Contrepartie assumée : deux
    orthographes d'un même poste produisent deux lignes de notation, ce qui se
    VOIT au lieu de se deviner.

    `conviction` est le signal dont le coefficient d'information mesure le
    pouvoir de classement — une échelle bornée, commune à tous les postes
    (`app/services/fund_journal.py`), et pas un agrément.
    """

    __tablename__ = "fund_proposal"

    id = Column(Integer, primary_key=True, autoincrement=True)

    # L'HORLOGE DE LA BASE. `server_default` et non `default` : un `default`
    # côté Python ferait de l'horodatage une valeur que le processus jugé
    # choisit, ce qui est exactement ce que ce lot interdit.
    recorded_at = Column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), index=True
    )

    # Le symbole sous sa forme PORTEFEUILLE (`AIXA`, jamais `AIXA.DE`), comme
    # `transactions.ticker` et `halal_status.symbol` : c'est la clé de
    # jointure avec le reste du dépôt. Le symbole de COTATION est résolu plus
    # tard par `resolve_quote_ticker` et vit sur la position.
    symbol = Column(String, nullable=False, index=True)
    role = Column(String, nullable=False, index=True)
    action = Column(String, nullable=False, index=True)  # cf. fund_journal.ACTIONS
    conviction = Column(Float, nullable=False)
    horizon_days = Column(Integer, nullable=False)

    # La taille retenue AU MOMENT de la saisie. Écrite par ligne et non lue
    # dans une constante : changer la convention du livre ne doit pas réécrire
    # le passé.
    notional_eur = Column(Float, nullable=False)

    # La thèse, verbatim, NOT NULL. Une proposition sans raison n'est pas
    # jugeable après coup : on saurait qu'elle a eu tort, pas pourquoi.
    thesis = Column(Text, nullable=False)
    notes = Column(Text, nullable=True)

    def to_dict(self) -> dict:
        """Sérialise la ligne. `recorded_at` en ISO, jamais en epoch."""
        return {
            "id": self.id,
            "recorded_at": self.recorded_at.isoformat() if self.recorded_at else None,
            "symbol": self.symbol,
            "role": self.role,
            "action": self.action,
            "conviction": self.conviction,
            "horizon_days": self.horizon_days,
            "notional_eur": self.notional_eur,
            "thesis": self.thesis,
            "notes": self.notes,
        }


class FundRefusal(Base):
    """Un achat REFUSÉ par la porte de conformité, daté (R90, `#1091`).

    « Logue chaque refus avec le motif et la date. » Une table à part et non
    une proposition marquée refusée : `fund_proposal` est ce qui a été inscrit,
    et tout ce qui la lit (livre, notation) compterait un refus comme un achat.

    En ajout seul par son unique écrivain, `scripts.record_proposal`, et HORS
    de la piste d'audit : l'y chaîner redemanderait un DDL à la main, et une
    ligne écrite avant ce DDL resterait hors chaîne pour toujours, donc
    `audit_trail_verify` en échec. Table neuve : `create_all` suffit.
    """

    __tablename__ = "fund_refusal"

    id = Column(Integer, primary_key=True, autoincrement=True)
    # L'HORLOGE DE LA BASE, comme la proposition.
    refused_at = Column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), index=True
    )
    symbol = Column(String, nullable=False, index=True)  # forme PORTEFEUILLE
    role = Column(String, nullable=False)
    notional_eur = Column(Float, nullable=False)
    # Un ou plusieurs motifs de `fund_compliance.MOTIFS`, séparés par une virgule.
    motifs = Column(String, nullable=False)
    # La preuve au moment du refus : la liste, son motif publié, sa date.
    detail = Column(Text, nullable=False)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "refused_at": self.refused_at.isoformat() if self.refused_at else None,
            "symbol": self.symbol,
            "role": self.role,
            "notional_eur": self.notional_eur,
            "motifs": self.motifs.split(",") if self.motifs else [],
            "detail": self.detail,
        }


class DecisionLog(Base):
    """Le journal des verdicts (R121-2, lot P29) : chaque passage des portes, tel quel.

    Une ligne par proposition INSCRITE (`proposal_id` UNIQUE) et une par achat
    BLOQUÉ par la porte de limites (`proposal_id` NULL) : le verdict, les règles
    déclenchées, l'instantané qui les a produites, la version des règles, et la
    prévision quand il y en a une. Mesuré avant (`docs/phase0/r121-2-decision-log.md`) :
    la porte calculait tout cela et ne faisait que l'afficher.

    Écrite par `scripts.record_proposal` seul, dans la transaction de la
    proposition ; jamais par un outil MCP (règle n° 6), le MCP la LIT. Ajout
    seul garanti par la base (`audit_trail.APPEND_ONLY_TABLES`), hors de la
    chaîne pour la raison de `fund_refusal`. Les colonnes sont celles que
    `decision_log.decision_row` rend, et rien d'autre. Table neuve :
    `create_all` suffit.

    `rules_triggered` et `snapshot` sont du `text` (JSON compact) et non du
    `jsonb`, qui réordonnerait les clés : la ligne se relit comme elle a été
    écrite.
    """

    __tablename__ = "decision_log"
    __table_args__ = (
        CheckConstraint("outcome IN ('written', 'blocked')", name="ck_decision_log_outcome"),
        CheckConstraint(
            "(outcome = 'written') = (proposal_id IS NOT NULL)",
            name="ck_decision_log_outcome_proposal",
        ),
        CheckConstraint(
            "probability IS NULL OR (probability >= 0 AND probability <= 1)",
            name="ck_decision_log_probability",
        ),
        CheckConstraint(
            "(p10 IS NULL AND p50 IS NULL AND p90 IS NULL) "
            "OR (p10 IS NOT NULL AND p50 IS NOT NULL AND p90 IS NOT NULL "
            "AND p10 <= p50 AND p50 <= p90)",
            name="ck_decision_log_fan",
        ),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    # L'HORLOGE DE LA BASE, comme la proposition.
    recorded_at = Column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), index=True
    )
    proposal_id = Column(
        Integer, ForeignKey("fund_proposal.id"), nullable=True, unique=True, index=True
    )

    symbol = Column(String, nullable=False, index=True)  # forme PORTEFEUILLE
    role = Column(String, nullable=False)
    action = Column(String, nullable=False)
    horizon_days = Column(Integer, nullable=False)
    notional_eur = Column(Float, nullable=False)

    outcome = Column(String, nullable=False)  # `decision_log.OUTCOMES`
    # NULL : la porte n'a pas été passée (un EXIT), pas « rien de déclenché ».
    gate_verdict = Column(String, nullable=True)
    rules_triggered = Column(Text, nullable=True)
    snapshot = Column(Text, nullable=True)
    # L'empreinte des règles elles-mêmes (`decision_log.RULES_VERSION`).
    rules_version = Column(String(64), nullable=False, index=True)
    override_id = Column(Integer, ForeignKey("compliance_override.id"), nullable=True)

    # La prévision, NULL tant qu'aucune n'est produite — jamais un défaut.
    probability = Column(Float, nullable=True)
    p10 = Column(Float, nullable=True)  # points de pourcentage à l'horizon
    p50 = Column(Float, nullable=True)
    p90 = Column(Float, nullable=True)
    prompt_version = Column(String, nullable=True)
    model = Column(String, nullable=True)

    def to_dict(self) -> dict:
        """Sérialise la ligne ; les deux colonnes JSON sont resservies décodées."""
        return {
            "id": self.id,
            "recorded_at": self.recorded_at.isoformat() if self.recorded_at else None,
            "proposal_id": self.proposal_id,
            "symbol": self.symbol,
            "role": self.role,
            "action": self.action,
            "horizon_days": self.horizon_days,
            "notional_eur": self.notional_eur,
            "outcome": self.outcome,
            "gate_verdict": self.gate_verdict,
            "rules_triggered": (
                json.loads(self.rules_triggered) if self.rules_triggered is not None else None
            ),
            "snapshot": json.loads(self.snapshot) if self.snapshot is not None else None,
            "rules_version": self.rules_version,
            "override_id": self.override_id,
            "probability": self.probability,
            "p10": self.p10,
            "p50": self.p50,
            "p90": self.p90,
            "prompt_version": self.prompt_version,
            "model": self.model,
        }


class FundPosition(Base):
    """Une ligne du livre fictif. L'entrée et la sortie sont GELÉES À L'ÉCRITURE.

    Une position par proposition `BUY` (`proposal_id` unique). Les champs
    d'entrée sont résolus APRÈS la proposition, par le job du soir, et
    **écrits une seule fois** : `scripts/value_fund_book.py` refuse d'écraser
    une entrée déjà posée, et il en va de même de la sortie.

    POURQUOI GELER UN PRIX QU'ON SAURAIT RECALCULER. « La première clôture
    après telle date » est déterministe, donc l'entrée pourrait se dériver à
    chaque lecture. Deux raisons de la figer : une clôture déjà servie **peut
    être révisée** chez la source entre deux lectures (−0,44 % mesuré sur la
    valeur du portefeuille du 2026-09-16), et le prix d'entrée est la pièce
    qu'on veut pouvoir opposer plus tard. Ce qui porte la garantie de
    non-connaissance du futur, en revanche, c'est la DATE et non le nombre.

    `entry_price` est la clôture **ajustée des splits seulement** — ce que la
    ligne a COÛTÉ, même convention que `/portfolio/history`, pas le niveau de
    rendement total qui se réécrit à chaque détachement.
    """

    __tablename__ = "fund_position"

    id = Column(Integer, primary_key=True, autoincrement=True)
    proposal_id = Column(
        Integer, ForeignKey("fund_proposal.id"), nullable=False, unique=True, index=True
    )

    symbol = Column(String, nullable=False, index=True)
    # Le symbole réellement coté (`AIXA` → `AIXA.DE`), résolu une fois et
    # conservé : c'est lui qu'on redemande à la source chaque soir, et le
    # mapping peut changer sans que la ligne déjà prise doive changer de série.
    quote_symbol = Column(String, nullable=False)
    # Résolue à l'entrée, depuis la MÊME réponse que la série de prix — jamais
    # déduite du suffixe du symbole (règle `history_metadata` du dépôt).
    currency = Column(String, nullable=True)

    entry_date = Column(Date, nullable=True, index=True)
    entry_price = Column(Float, nullable=True)
    # Nombre d'euros que vaut UNE unité de la devise de cotation, même
    # convention que `transactions.fx_rate_to_eur`. 1,0 sur une ligne en euros.
    entry_fx_rate_to_eur = Column(Float, nullable=True)
    entry_fx_source = Column(String, nullable=True)
    quantity = Column(Float, nullable=True)
    entry_resolved_at = Column(DateTime(timezone=True), nullable=True)

    # Pourquoi l'entrée n'est pas encore posée : trois raisons disjointes
    # (`fund_journal.PENDING_REASON_*`). Une attente normale et un défaut de
    # données ne se lisent pas de la même façon.
    pending_reason = Column(String, nullable=True)

    # La proposition `EXIT` qui a soldé la ligne. Nullable : une position
    # ouverte n'a pas de sortie, et c'est la moitié de la définition de son
    # état.
    exit_proposal_id = Column(Integer, ForeignKey("fund_proposal.id"), nullable=True)
    exit_date = Column(Date, nullable=True)
    exit_price = Column(Float, nullable=True)
    exit_fx_rate_to_eur = Column(Float, nullable=True)
    exit_resolved_at = Column(DateTime(timezone=True), nullable=True)

    notes = Column(Text, nullable=True)

    def to_dict(self) -> dict:
        """Sérialise la ligne. **Aucun `status` ici** : il se DÉRIVE.

        `fund_journal.position_status` le calcule à la lecture. Le stocker
        serait faux dès l'écriture suivante et demanderait un travail pour le
        retourner — même raison que l'état de péremption de `halal_status`.
        """
        return {
            "id": self.id,
            "proposal_id": self.proposal_id,
            "symbol": self.symbol,
            "quote_symbol": self.quote_symbol,
            "currency": self.currency,
            "entry_date": self.entry_date.isoformat() if self.entry_date else None,
            "entry_price": self.entry_price,
            "entry_fx_rate_to_eur": self.entry_fx_rate_to_eur,
            "entry_fx_source": self.entry_fx_source,
            "quantity": self.quantity,
            "entry_resolved_at": (
                self.entry_resolved_at.isoformat() if self.entry_resolved_at else None
            ),
            "pending_reason": self.pending_reason,
            "exit_proposal_id": self.exit_proposal_id,
            "exit_date": self.exit_date.isoformat() if self.exit_date else None,
            "exit_price": self.exit_price,
            "exit_fx_rate_to_eur": self.exit_fx_rate_to_eur,
            "exit_resolved_at": (
                self.exit_resolved_at.isoformat() if self.exit_resolved_at else None
            ),
            "notes": self.notes,
        }


class FundValuation(Base):
    """La valorisation d'une ligne fictive à une séance. Une ligne par soir.

    C'est la série dont le scorecard tire les rendements quotidiens du livre,
    donc elle est **la seule donnée du lot qu'on ne peut pas reconstruire** :
    une séance non valorisée le soir ne se rattrape pas, la clôture servie
    aujourd'hui pour hier n'étant plus celle qu'on aurait lue hier.

    `UniqueConstraint(position_id, session_date)` porte l'idempotence du job :
    une seconde exécution le même soir ne crée pas de doublon, et le job n'a
    pas à savoir s'il a déjà tourné.

    Les TROIS termes du calcul sont stockés à côté du résultat (`close_native`,
    `fx_rate_to_eur`, `cost_eur`) : la soustraction se vérifie sans refaire les
    appels, exactement comme les trois composantes de la liquidité nette.
    """

    __tablename__ = "fund_valuation"
    __table_args__ = (
        UniqueConstraint(
            "position_id", "session_date", name="uq_fund_valuation_position_session"
        ),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    position_id = Column(
        Integer, ForeignKey("fund_position.id"), nullable=False, index=True
    )

    # La séance valorisée, et la colonne que lit le bloc `freshness` de
    # `/api/v1/health`. C'est elle qui rend un job du soir mort VISIBLE.
    session_date = Column(Date, nullable=False, index=True)

    close_native = Column(Float, nullable=False)
    currency = Column(String, nullable=False)
    fx_rate_to_eur = Column(Float, nullable=True)
    value_eur = Column(Float, nullable=True)
    # Le coût GELÉ de la ligne, recopié de la position : `pnl_eur` se relit
    # sans joindre, et un changement de convention du notionnel ne déplace pas
    # les valorisations déjà écrites.
    cost_eur = Column(Float, nullable=True)
    pnl_eur = Column(Float, nullable=True)

    recorded_at = Column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    def to_dict(self) -> dict:
        """Sérialise la ligne (dates en ISO)."""
        return {
            "id": self.id,
            "position_id": self.position_id,
            "session_date": self.session_date.isoformat() if self.session_date else None,
            "close_native": self.close_native,
            "currency": self.currency,
            "fx_rate_to_eur": self.fx_rate_to_eur,
            "value_eur": self.value_eur,
            "cost_eur": self.cost_eur,
            "pnl_eur": self.pnl_eur,
            "recorded_at": self.recorded_at.isoformat() if self.recorded_at else None,
        }


# ---------------------------------------------------------------------------
# Lot 2 du bloc « équipe du fonds » — la liste d'exclusion éthique.
#
# TROIS TABLES, et la ligne de partage est celle de la PREUVE :
#
#   `exclusion_entry`        ce qu'une liste PUBLIÉE dit, mot pour mot ;
#   `exclusion_match`        ce que NOUS en déduisons sur notre univers ;
#   `exclusion_source_state` ce qu'on sait du dernier passage, par source.
#
# Les mélanger ferait disparaître la seule chose qui rend une exclusion
# défendable : une exclusion n'est pas un jugement, c'est **l'appartenance
# littérale d'un nom à une liste datée**, et le rapprochement de ce nom avec un
# titre de notre univers est une opération SÉPARÉE, faillible, dont la méthode
# doit rester lisible ligne par ligne.
#
# `exclusion_entry` est un jeu RECONSTRUIT (il se retélécharge), pas un
# journal : il porte donc `snapshot_date` comme `universe` et
# `discovery_metrics`, et c'est cette colonne que lit le bloc `freshness` de
# `/api/v1/health`.
#
# Mesures qui ont dicté ces colonnes : `docs/phase0/liste-exclusion-ethique.md`
# et `docs/phase0/equipe-fonds.md` §4.
# ---------------------------------------------------------------------------


class CommitteeClaim(Base):
    """Une affirmation du comité noté (lot 11b) : falsifiable, horodatée, immuable.

    Le haussier et le baissier écrivent chaque argument sous une forme que le
    code tranchera à l'échéance — variable, comparateur, seuil, horizon, et
    l'outil qui la résoudra. Une ligne = une affirmation, en **ajout seul** :
    ni `updated_at`, ni colonne d'état. La résolution (lot 11c) écrira dans une
    table à elle, jamais ici — une affirmation dont on pourrait réécrire le
    verdict sur la même ligne n'est plus opposable à qui l'a écrite.

    Les colonnes sont celles que `committee_claims.validate_claim` rend, et
    rien d'autre : la garde vit dans le module pur, testée sans base.
    """

    __tablename__ = "committee_claim"

    id = Column(Integer, primary_key=True, autoincrement=True)

    # L'HORLOGE DE LA BASE, comme `fund_proposal.recorded_at` : le point de
    # départ du rendement est la première clôture POSTÉRIEURE à cet instant,
    # donc un processus qui le choisirait choisirait son verdict.
    recorded_at = Column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), index=True
    )

    symbol = Column(String, nullable=False, index=True)  # forme PORTEFEUILLE
    agent = Column(String, nullable=False, index=True)  # texte libre, comme `role`
    side = Column(String, nullable=False, index=True)  # BULL ou BEAR
    variable = Column(String, nullable=False, index=True)  # clé du CATALOGUE
    comparator = Column(String, nullable=False)  # ">=" ou "<="
    # En POINTS DE POURCENTAGE : -15.0 veut dire -15 %.
    threshold = Column(Float, nullable=False)
    unit = Column(String, nullable=False)
    # NOT NULL : 23 fenêtres sur 192 changent de côté d'un seuil selon prix ou
    # total (Phase 0 §2). La base de rendement s'écrit dans la ligne.
    return_basis = Column(String, nullable=False)
    horizon_days = Column(Integer, nullable=False)
    # Posé par le CATALOGUE à l'inscription, jamais par l'agent. Écrit par
    # ligne : ouvrir une variable ou changer d'outil ne réécrit pas le passé.
    resolution_tool = Column(String, nullable=False)

    # L'argument, verbatim. Une affirmation sans son argument se note sans
    # qu'on sache ce qu'elle soutenait.
    argument = Column(Text, nullable=False)
    notes = Column(Text, nullable=True)

    def to_dict(self) -> dict:
        """Sérialise la ligne. `recorded_at` en ISO, jamais en epoch."""
        return {
            "id": self.id,
            "recorded_at": self.recorded_at.isoformat() if self.recorded_at else None,
            "symbol": self.symbol,
            "agent": self.agent,
            "side": self.side,
            "variable": self.variable,
            "comparator": self.comparator,
            "threshold": self.threshold,
            "unit": self.unit,
            "return_basis": self.return_basis,
            "horizon_days": self.horizon_days,
            "resolution_tool": self.resolution_tool,
            "argument": self.argument,
            "notes": self.notes,
        }


class CommitteeDraw(Base):
    """Un tirage du comité noté (lot 11c-3d-1) : qui est haussier, désigné par une pièce.

    Une ligne par tirage, en **ajout seul**, inscrite AVANT l'argument : un
    agent qui connaîtrait son côté avant le tirage pourrait choisir le titre
    (Phase 0 `docs/phase0/comite-tirage.md` §3). Ni `updated_at`, ni colonne
    d'état ; aucune unicité sur la paire et le titre — 50 tirages par paire
    sont l'ordre de grandeur que le classement demande.

    Le prix assumé de l'ajout seul : un opérateur qui relancerait le script
    jusqu'à obtenir le côté voulu laisse ses tirages précédents dans la table.
    C'est la seule trace possible, et elle est complète.

    Les colonnes sont celles que `committee_draws.draw_row` rend, et rien
    d'autre : la garde vit dans le module pur, testée sans base.
    """

    __tablename__ = "committee_draw"

    id = Column(Integer, primary_key=True, autoincrement=True)
    # L'HORLOGE DE LA BASE, comme `committee_claim.recorded_at`.
    drawn_at = Column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), index=True
    )

    symbol = Column(String, nullable=False, index=True)  # forme PORTEFEUILLE
    # La paire RANGÉE : `agent_a` < `agent_b`, la même dans les deux sens.
    agent_a = Column(String, nullable=False, index=True)
    agent_b = Column(String, nullable=False, index=True)
    bull_agent = Column(String, nullable=False)  # l'un des deux, désigné par la pièce
    horizon_days = Column(Integer, nullable=False)
    method = Column(String, nullable=False)  # `committee_draws.METHOD`

    def to_dict(self) -> dict:
        """Sérialise la ligne. `drawn_at` en ISO, jamais en epoch."""
        return {
            "id": self.id,
            "drawn_at": self.drawn_at.isoformat() if self.drawn_at else None,
            "symbol": self.symbol,
            "agent_a": self.agent_a,
            "agent_b": self.agent_b,
            "bull_agent": self.bull_agent,
            "horizon_days": self.horizon_days,
            "method": self.method,
        }


class CommitteeClaimDraw(Base):
    """Le lien d'une affirmation au tirage qu'elle joue (lot 11c-3d).

    Une table de liaison plutôt qu'une colonne sur `committee_claim` : une
    colonne sur une table peuplée exige un `ALTER TABLE` à la main
    (`docs/no-nominal-ddl.md`), une table neuve naît de `create_all`.

    Les DEUX unicités sont la garantie, pas le code qui écrit : `claim_id`
    UNIQUE (une affirmation ne joue qu'un tirage), et (`draw_id`, `side`)
    UNIQUE (un tirage n'a qu'un haussier et qu'un baissier). Écrite par
    `record_claim --draw-id` (11c-3d-2), dans la transaction de l'affirmation.
    """

    __tablename__ = "committee_claim_draw"
    __table_args__ = (
        UniqueConstraint("draw_id", "side", name="uq_committee_claim_draw_draw_side"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    claim_id = Column(
        Integer, ForeignKey("committee_claim.id"), nullable=False, unique=True, index=True
    )
    draw_id = Column(Integer, ForeignKey("committee_draw.id"), nullable=False, index=True)
    side = Column(String, nullable=False)  # BULL ou BEAR, celui de l'affirmation

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "claim_id": self.claim_id,
            "draw_id": self.draw_id,
            "side": self.side,
        }


class CommitteeVerdict(Base):
    """Le verdict FIGÉ d'une affirmation du comité noté (lot 11c-2a).

    Une ligne par affirmation tranchée, en **ajout seul** : `claim_id` est
    UNIQUE, donc une affirmation tranchée ne se re-tranche pas, et c'est le
    schéma qui le garantit plutôt que le code qui écrit. Ni `updated_at`, ni
    colonne d'état : seul un verdict `resolved` entre ici
    (`committee_verdicts.verdict_row`) ; `pending` et `unresolved` restent
    calculés à la lecture.

    Les deux séances et les deux clôtures sont écrites avec le rendement : le
    verdict se refait à la main sans relire la source, et une source qui
    réviserait sa série plus tard ne déplace pas ce qui a été compté à
    l'agent. La source et la règle d'ajustement de la série sont écrites par
    ligne pour la même raison.

    Les colonnes sont celles que `committee_verdicts.verdict_row` rend, et rien
    d'autre : la garde vit dans le module pur, testée sans base.
    """

    __tablename__ = "committee_verdict"

    id = Column(Integer, primary_key=True, autoincrement=True)
    claim_id = Column(
        Integer, ForeignKey("committee_claim.id"), nullable=False, unique=True, index=True
    )
    # L'HORLOGE DE LA BASE, comme `committee_claim.recorded_at`.
    frozen_at = Column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), index=True
    )

    rule = Column(String, nullable=False)  # `committee_verdicts.RULE`
    evaluated_at = Column(String, nullable=False)  # "maturity_session"
    base_session = Column(Date, nullable=False)
    base_close = Column(Float, nullable=False)
    maturity_date = Column(Date, nullable=False)
    end_session = Column(Date, nullable=False)
    end_close = Column(Float, nullable=False)
    # En POINTS DE POURCENTAGE, arrondi à six décimales comme la règle le
    # compare (`committee_resolution._DECIMALS`).
    total_return_pct = Column(Float, nullable=False)
    # Le verdict de l'AFFIRMATION, pas du côté : la notation lit `side` sur
    # la ligne de l'affirmation.
    claim_holds = Column(Boolean, nullable=False)
    series_source = Column(String, nullable=False)  # yfinance seule, cf. la garde
    adjustment_rule = Column(String, nullable=False)  # source_adj_close ou rebuilt_from_close_and_dividends

    def to_dict(self) -> dict:
        """Sérialise la ligne. Dates et instants en ISO, jamais en epoch."""
        return {
            "id": self.id,
            "claim_id": self.claim_id,
            "frozen_at": self.frozen_at.isoformat() if self.frozen_at else None,
            "rule": self.rule,
            "evaluated_at": self.evaluated_at,
            "base_session": self.base_session.isoformat() if self.base_session else None,
            "base_close": self.base_close,
            "maturity_date": self.maturity_date.isoformat() if self.maturity_date else None,
            "end_session": self.end_session.isoformat() if self.end_session else None,
            "end_close": self.end_close,
            "total_return_pct": self.total_return_pct,
            "claim_holds": self.claim_holds,
            "series_source": self.series_source,
            "adjustment_rule": self.adjustment_rule,
        }


class CommitteeRisk(Base):
    """Une inscription au dossier des risques d'un titre (lot 11d-1).

    Une ligne par risque, en **ajout seul** : ni `updated_at`, ni colonne
    d'état, ni retrait. La liste qui juge le baissier d'un tirage est celle des
    lignes du titre STRICTEMENT antérieures à son `drawn_at`
    (`committee_risks.frozen_risks`, Phase 0 `docs/phase0/comite-risques.md`
    §4.1) : une ligne qu'on pourrait retirer après coup changerait un verdict
    déjà rendu.

    L'étiquette telle que saisie et sa clé côte à côte, avec le nom du
    comparateur : changer de comparateur plus tard ne réécrit pas le passé.
    `UNIQUE(symbol, label_key)` est la garantie qu'une retape n'entre pas deux
    fois au dossier — le schéma, pas le code qui écrit.

    Les colonnes sont celles que `committee_risks.validate_risk` rend, et rien
    d'autre : la garde vit dans le module pur, testée sans base.
    """

    __tablename__ = "committee_risk"
    __table_args__ = (
        UniqueConstraint("symbol", "label_key", name="uq_committee_risk_symbol_label_key"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    # L'HORLOGE DE LA BASE, la même que `committee_draw.drawn_at` : la liste
    # figée compare ces deux instants.
    recorded_at = Column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), index=True
    )

    symbol = Column(String, nullable=False, index=True)  # forme PORTEFEUILLE
    label = Column(Text, nullable=False)  # telle que saisie, espaces de bord retirés
    label_key = Column(Text, nullable=False)  # `committee_risks.label_key(label)`
    comparator = Column(String, nullable=False)  # `committee_risks.COMPARATOR`

    def to_dict(self) -> dict:
        """Sérialise la ligne. `recorded_at` en ISO, jamais en epoch."""
        return {
            "id": self.id,
            "recorded_at": self.recorded_at.isoformat() if self.recorded_at else None,
            "symbol": self.symbol,
            "label": self.label,
            "label_key": self.label_key,
            "comparator": self.comparator,
        }


class CommitteeClaimRisk(Base):
    """Le risque neuf qu'une affirmation BAISSIÈRE d'un tirage apporte (lot 11d-2).

    Une table de liaison plutôt qu'une colonne sur `committee_claim`, pour la
    raison de `committee_claim_draw` : une table neuve naît de `create_all`.
    `claim_id` UNIQUE : une affirmation n'apporte qu'un risque.

    **La liaison porte elle-même l'étiquette, sa clé et le comparateur**, pas
    un `risk_id` vers le dossier : une clé inscrite au dossier APRÈS le tirage
    n'est pas dans la liste figée, donc le baissier qui l'apporte est en règle
    — mais `UNIQUE(symbol, label_key)` du dossier refuserait une seconde ligne
    pour lui (`docs/comite-notation.md` §11d-1). Aucune unicité sur la clé ici,
    pour la même raison. Écrite par `record_claim --new-risk`, dans la
    transaction de l'affirmation.
    """

    __tablename__ = "committee_claim_risk"

    id = Column(Integer, primary_key=True, autoincrement=True)
    claim_id = Column(
        Integer, ForeignKey("committee_claim.id"), nullable=False, unique=True, index=True
    )
    label = Column(Text, nullable=False)  # telle que saisie, espaces de bord retirés
    label_key = Column(Text, nullable=False)  # `committee_risks.label_key(label)`
    comparator = Column(String, nullable=False)  # `committee_risks.COMPARATOR`

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "claim_id": self.claim_id,
            "label": self.label,
            "label_key": self.label_key,
            "comparator": self.comparator,
        }


class AuditChain(Base):
    """La chaîne d'empreintes des registres du fonds (lot 16-1b).

    Une ligne par ligne INSÉRÉE dans l'un des douze registres chaînés
    (`app/services/audit_trail.CHAINED_TABLES`), écrite par le trigger
    `audit_chain_append` — **jamais par le code Python** : un processus qui
    calculerait sa propre chaîne pourrait la recalculer (Phase 0
    `docs/phase0/piste-audit.md` §4). Le hachage est fait par Postgres,
    `sha256` natif depuis la version 11.

    Une table à part plutôt qu'une colonne `hash` sur chaque registre : une
    colonne sur une table existante exige un `ALTER TABLE` à la main
    (`docs/no-nominal-ddl.md`), cette table naît de `create_all`. Seuls les
    triggers et leurs fonctions sont du DDL à passer à la main
    (`python -m scripts.audit_trail_ddl`).

    `row_json` est le texte EXACT que le trigger a haché, pas une
    resérialisation : le vérificateur (16-1c) recalcule l'empreinte sur ce
    texte, puis compare ce texte à la ligne du registre.

    `prev_hash` UNIQUE : deux maillons ne peuvent pas suivre le même, donc la
    chaîne ne fourche pas — le schéma le garantit, pas le verrou du trigger.
    """

    __tablename__ = "audit_chain"

    id = Column(Integer, primary_key=True, autoincrement=True)
    # L'HORLOGE DE LA BASE, comme partout dans le fonds. Hors de l'empreinte :
    # c'est l'ordre des `id` qui fait la chaîne.
    recorded_at = Column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    table_name = Column(String, nullable=False, index=True)
    row_id = Column(Integer, nullable=False)
    row_json = Column(Text, nullable=False)
    prev_hash = Column(String(64), nullable=False, unique=True)
    hash = Column(String(64), nullable=False, unique=True)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "recorded_at": self.recorded_at.isoformat() if self.recorded_at else None,
            "table_name": self.table_name,
            "row_id": self.row_id,
            "row_json": self.row_json,
            "prev_hash": self.prev_hash,
            "hash": self.hash,
        }


class McpCallLog(Base):
    """Le journal des appels MCP (lot 23-1, nommé D4-MCP) : une ligne par `relay_get`.

    Écrite par `app.services.mcp_call_log.record`, après chaque réponse de
    l'API à un outil MCP — un `tickers_batch` en écrit une par symbole, chacun
    passant par son propre `relay_get`. Décisions de la Phase 0
    (`docs/phase0/journal-mcp.md` §2) :

    - `sha256` se prend sur les OCTETS SERVIS (`response.content`), la règle
      même du plafond de transport ;
    - `body` est du `text`, pas du `jsonb` : `jsonb` réordonne les clés, et
      l'empreinte ne se recalculerait plus depuis la ligne
      (`sha256(convert_to(body, 'UTF8'))` la redonne en SQL). `NULL` quand la
      réponse est refusée au-dessus du plafond : on garde taille et empreinte,
      pas les octets qu'on n'a pas transportés ;
    - en ajout seul (triggers `audit_append_only`, rendus par
      `scripts.audit_trail_ddl`), mais HORS de `audit_chain` : le trigger de
      chaîne recopierait le corps et verrouillerait la chaîne à chaque appel.

    Une table neuve : `create_all` la crée, aucun `ALTER`.
    """

    __tablename__ = "mcp_call_log"

    id = Column(Integer, primary_key=True, autoincrement=True)
    # L'HORLOGE DE LA BASE, comme la piste d'audit du fonds.
    called_at = Column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), index=True
    )
    path = Column(String, nullable=False, index=True)
    # Les paramètres tels qu'envoyés, en JSON compact ; `NULL` sans paramètre.
    params = Column(Text, nullable=True)
    http_status = Column(Integer, nullable=False)
    bytes = Column(Integer, nullable=False)
    sha256 = Column(String(64), nullable=False)
    body = Column(Text, nullable=True)

    __table_args__ = (
        CheckConstraint("bytes >= 0", name="ck_mcp_call_log_bytes"),
        CheckConstraint("length(sha256) = 64", name="ck_mcp_call_log_sha256"),
    )


class ComplianceOverride(Base):
    """Une DEMANDE de dérogation à la porte de limites (lot 16-2a, `#716`).

    En ajout seul et chaînée (16-1b) : ni `updated_at`, ni colonne d'état.
    L'approbation n'est PAS une colonne qu'on remplit après coup — ce serait un
    UPDATE, refusé par la piste et hors de la chaîne — mais une ligne de
    `compliance_override_approval`. L'état (en réflexion, à approuver,
    approuvée, expirée) se calcule à la lecture
    (`compliance_override.override_state`).

    Les CHECK portent la décision de `#716` dans le schéma : la porte de
    limites seule, un demandeur `agent` ou `samy`, un montant positif. Une
    table neuve : `create_all` suffit, aucun `ALTER`.
    """

    __tablename__ = "compliance_override"
    __table_args__ = (
        CheckConstraint(_in("requested_by", REQUESTED_BY), name="ck_compliance_override_requested_by"),
        CheckConstraint(_in("gate_overridden", GATES), name="ck_compliance_override_gate"),
        CheckConstraint("max_amount_eur > 0", name="ck_compliance_override_amount"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    # L'HORLOGE DE LA BASE : le délai de réflexion court depuis elle, et le
    # poste qui demande ne la choisit pas.
    requested_at = Column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), index=True
    )
    requested_by = Column(String, nullable=False)
    scope_ticker = Column(String, nullable=False, index=True)  # forme PORTEFEUILLE
    max_amount_eur = Column(Float, nullable=False)
    gate_overridden = Column(String, nullable=False)
    reason = Column(Text, nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "requested_at": self.requested_at,
            "requested_by": self.requested_by,
            "scope_ticker": self.scope_ticker,
            "max_amount_eur": self.max_amount_eur,
            "gate_overridden": self.gate_overridden,
            "reason": self.reason,
            "expires_at": self.expires_at,
        }


class ComplianceOverrideApproval(Base):
    """L'APPROBATION d'une demande de dérogation (lot 16-2a, `#716`).

    `override_id` UNIQUE : une demande ne s'approuve qu'une fois, et c'est le
    schéma qui le garantit. `approved_by` borné par CHECK à `samy` : l'agent
    n'approuve jamais. `confirmation` est le texte retapé (symbole et montant),
    gardé tel qu'admis. Écrite par `scripts.approve_override` seulement.
    """

    __tablename__ = "compliance_override_approval"
    __table_args__ = (
        CheckConstraint(_in("approved_by", APPROVED_BY), name="ck_compliance_override_approved_by"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    override_id = Column(
        Integer, ForeignKey("compliance_override.id"), nullable=False, unique=True, index=True
    )
    approved_at = Column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    approved_by = Column(String, nullable=False)
    confirmation = Column(Text, nullable=False)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "override_id": self.override_id,
            "approved_at": self.approved_at,
            "approved_by": self.approved_by,
            "confirmation": self.confirmation,
        }


class ComplianceOverrideUse(Base):
    """Une proposition inscrite SOUS une dérogation approuvée (lot 16-2b).

    Une table de liaison plutôt qu'une colonne `override_id` sur
    `fund_proposal` : une colonne ajoutée à une table existante exige un
    `ALTER` à la main (`docs/no-nominal-ddl.md`), une table neuve naît du
    `create_all`. `proposal_id` UNIQUE : une proposition consomme au plus une
    dérogation. Le montant levé n'est pas recopié ici : c'est le
    `notional_eur` de la proposition liée, une seule vérité. En ajout seul et
    chaînée (16-1b) ; écrite par `scripts.record_proposal`, dans la
    transaction de la proposition.
    """

    __tablename__ = "compliance_override_use"

    id = Column(Integer, primary_key=True, autoincrement=True)
    proposal_id = Column(
        Integer, ForeignKey("fund_proposal.id"), nullable=False, unique=True, index=True
    )
    override_id = Column(
        Integer, ForeignKey("compliance_override.id"), nullable=False, index=True
    )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "proposal_id": self.proposal_id,
            "override_id": self.override_id,
        }


class ExclusionEntry(Base):
    """Une ligne d'une liste d'exclusion publiée, telle qu'elle est publiée.

    Rien n'est normalisé ici SAUF `name_clean`, et il est stocké À CÔTÉ du nom
    d'origine plutôt qu'à sa place : le nom publié est la preuve, la forme
    nettoyée n'est qu'une clé de jointure. Les voir tous les deux est ce qui
    permet de contester un rapprochement sans retélécharger la source.

    **`list_date` et `snapshot_date` ne sont pas la même date, et c'est la
    distinction la plus importante de cette table.** `list_date` est la date que
    la SOURCE donne à sa liste ; `snapshot_date` est le jour où NOUS l'avons
    lue. La Phase 0 a mesuré que **quatre sources sur huit ne datent pas leur
    fichier** (AFSC figé au 31/07/2025, GLEIF, NBIM, KLP) : confondre les deux
    ferait passer notre fraîcheur pour la leur, soit exactement le faux vert que
    le dépôt démonte partout ailleurs. `list_date` est donc **nullable**, et son
    absence est servie comme telle.

    `UniqueConstraint(source, snapshot_date, name_clean)` porte l'idempotence de
    l'ingestion : deux exécutions le même jour ne créent pas de doublon, et le
    script n'a pas à savoir s'il a déjà tourné.

    **Le prix est réel et il est mesuré : 20 lignes sur 5 040 n'entrent pas**,
    parce que deux noms d'une même liste se nettoient en la même chaîne. Les
    regarder une à une était nécessaire avant d'accepter la contrainte, et
    elles disent toutes la même chose — c'est **le même groupe sous deux
    formes** : `Rolls-Royce Holdings PLC` / `Rolls-Royce PLC`, `BAE Systems
    PLC` / `BAE Systems Holdings Inc`, `Diageo Capital PLC` / `Diageo Capital
    BV`, `Heineken Holding NV` / `Heineken NV`, `Leidos Holdings Inc` /
    `Leidos Inc`, `China Communications Construction Company Limited` /
    `… Group (Limited)`, plus deux doublons verbatim côté UE. Aucune exclusion
    n'est donc perdue : le groupe reste exclu, et le rapprochement se fait de
    toute façon sur le nom nettoyé. Le compte est servi par l'ingestion
    (`doublons_de_nom_nettoye`) plutôt que tu.
    """

    __tablename__ = "exclusion_entry"
    __table_args__ = (
        UniqueConstraint(
            "source", "snapshot_date", "name_clean", name="uq_exclusion_entry_source_day_name"
        ),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)

    # Clé de source, jamais un libellé d'affichage : `afsc`, `ohchr`, `klp`,
    # `ofac_ns_cmic`, `un_sc`, `eu_fsf`, `uk_fcdo`. Le registre vit dans
    # `app/services/exclusion_sources.py` et un test épingle que les deux
    # ensembles coïncident.
    source = Column(String, nullable=False, index=True)

    # Le jour de NOTRE lecture. Colonne lue par `freshness` dans `/health`.
    snapshot_date = Column(Date, nullable=False, index=True)
    # La date que la source donne à SA liste. `None` quand elle n'en donne pas.
    list_date = Column(Date, nullable=True)

    # Le nom tel que publié, et la forme nettoyée qui sert de clé de jointure.
    company_name = Column(String, nullable=False)
    name_clean = Column(String, nullable=False, index=True)

    # Identifiants quand la source en sert. L'ISIN est stocké même si
    # `universe` n'a aucune colonne où le joindre (Phase 0 : rapprochement par
    # ISIN nul par construction) : le jour où `refresh_universe` l'ingérera, la
    # jointure devient possible sans retélécharger dix listes.
    isin = Column(String, nullable=True, index=True)
    lei = Column(String, nullable=True)
    ticker = Column(String, nullable=True, index=True)
    country = Column(String, nullable=True)

    # Le motif PUBLIÉ par la source, mot pour mot — « Gambling »,
    # « Controversial weapons », « Contribution », « CMIC-EO13959 ». Jamais un
    # motif traduit ni regroupé : deux sources qui nomment différemment la même
    # chose ne mesurent pas forcément la même chose.
    reason = Column(Text, nullable=True)

    # L'URL effectivement lue, pas l'adresse de la page d'accueil de la source.
    # C'est la pièce qu'on produit quand on dit « cette société est exclue ».
    evidence_url = Column(String, nullable=False)

    fetched_at = Column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    def to_dict(self) -> dict:
        """Sérialise la ligne (dates en ISO)."""
        return {
            "id": self.id,
            "source": self.source,
            "snapshot_date": self.snapshot_date.isoformat() if self.snapshot_date else None,
            "list_date": self.list_date.isoformat() if self.list_date else None,
            "company_name": self.company_name,
            "name_clean": self.name_clean,
            "isin": self.isin,
            "lei": self.lei,
            "ticker": self.ticker,
            "country": self.country,
            "reason": self.reason,
            "evidence_url": self.evidence_url,
            "fetched_at": self.fetched_at.isoformat() if self.fetched_at else None,
        }


class ExclusionMatch(Base):
    """Le rapprochement d'un NOM de liste avec un SYMBOLE de notre univers.

    Séparée de `exclusion_entry` pour une raison de durée de vie : une entrée
    appartient à un instantané, un rapprochement vaut pour toutes les reprises
    suivantes de la même liste. Les fusionner obligerait à revalider à la main,
    chaque semaine, les mêmes candidats approchés.

    `method` dit COMMENT le lien a été établi, et les quatre valeurs ne se
    valent pas :

      `ticker_exact`  le ticker publié par la source existe dans l'univers
                      (mesuré : 56,47 % sur AFSC) ;
      `name_exact`    le nom publié est le nom de l'univers, à la casse près ;
      `name_clean`    les deux noms nettoyés de leur forme juridique coïncident
                      (mesuré sur KLP : 14,39 % → 53,25 %, soit ×3,7) ;
      `approx_human`  `token_sort_ratio` a PROPOSÉ, un humain a CONFIRMÉ.

    **Les trois premières sont dérivables, la quatrième est gravée.** Un
    rapprochement `approx_human` porte `validated_at` non nul et ne doit jamais
    être écrasé par un recalcul : c'est la seule information de cette table
    qu'aucune exécution ne peut reproduire. La contrainte d'unicité porte sur
    `(source, name_clean, symbol)` et non sur l'entrée, pour qu'elle survive à
    l'instantané suivant.

    **`approx_auto` n'existe pas, et c'est délibéré.** La Phase 0 a mesuré
    `WRatio` à 184 candidats de bruit contre 26 pour `token_sort_ratio` sur un
    échantillon de 200 noms, et « Agrifood Marketing Ltd. » rapproché de
    « d m ». Un rapprochement approché non confirmé n'entre pas en base : il est
    PROPOSÉ dans la sortie du script, et nulle part ailleurs.
    """

    __tablename__ = "exclusion_match"
    __table_args__ = (
        UniqueConstraint(
            "source", "name_clean", "symbol", name="uq_exclusion_match_source_name_symbol"
        ),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)

    source = Column(String, nullable=False, index=True)
    # La clé de jointure côté liste : la forme nettoyée, pas l'identifiant d'une
    # entrée, pour survivre au prochain instantané.
    name_clean = Column(String, nullable=False, index=True)
    # Le nom publié au moment du rapprochement, conservé pour qu'un lien gravé
    # reste lisible même si la liste change de libellé.
    company_name = Column(String, nullable=False)

    # Le symbole de `universe`. Volontairement SANS clé étrangère : `universe`
    # est régénérée par son `refresh_*`, et un symbole peut en disparaître sans
    # que le rapprochement cesse d'être vrai.
    symbol = Column(String, nullable=False, index=True)

    method = Column(String, nullable=False)
    # Le score du scoreur pour `approx_human`, `None` pour les trois méthodes
    # déterministes — un score de 100 sur un nom exact serait un chiffre
    # fabriqué.
    score = Column(Float, nullable=True)

    # Non nul UNIQUEMENT pour `approx_human`. C'est la marque qui interdit le
    # recalcul.
    validated_at = Column(DateTime(timezone=True), nullable=True)
    notes = Column(Text, nullable=True)

    created_at = Column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    def to_dict(self) -> dict:
        """Sérialise la ligne (dates en ISO)."""
        return {
            "id": self.id,
            "source": self.source,
            "name_clean": self.name_clean,
            "company_name": self.company_name,
            "symbol": self.symbol,
            "method": self.method,
            "score": self.score,
            "validated_at": self.validated_at.isoformat() if self.validated_at else None,
            "notes": self.notes,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class ExclusionSourceState(Base):
    """Ce qu'on sait du dernier passage sur une source, qu'il ait écrit ou non.

    Cette table existe pour une phrase du plan qui, sans elle, serait
    impossible à tenir : **« une source muette garde sa dernière liste et le
    dit, jamais une liste vide ».** `exclusion_entry` ne peut pas la tenir — une
    source injoignable n'y écrit rien, et « rien » y est indiscernable de
    « jamais ingérée ».

    Une ligne par source, mise à jour EN PLACE. C'est la seule table du lot qui
    ne soit pas en ajout seul, et la raison est qu'elle ne porte aucune preuve :
    elle porte un état d'exploitation. L'historique des exécutions existe déjà
    ailleurs, dans `scheduler_runs`.

    `content_sha256` est ce qui évite de réécrire 5 400 lignes par jour pour des
    listes qui n'ont pas bougé : l'ingestion compare l'empreinte du fichier
    téléchargé à la dernière connue et n'écrit un instantané que si elle a
    changé. `last_written_snapshot_date` dit alors de quand date la liste qu'on
    sert réellement.
    """

    __tablename__ = "exclusion_source_state"

    source = Column(String, primary_key=True)

    # Le dernier téléchargement RÉUSSI, et ce qu'il portait.
    last_fetch_at = Column(DateTime(timezone=True), nullable=True)
    last_http_status = Column(Integer, nullable=True)
    last_bytes = Column(Integer, nullable=True)
    content_sha256 = Column(String, nullable=True)
    # L'URL réellement lue : pour les trois sources dont l'adresse change à
    # chaque version (KLP, GLEIF, UE), c'est la trace de celle qui a servi.
    url_used = Column(String, nullable=True)

    # LE JOUR OÙ ON A VÉRIFIÉ, et c'est la colonne que lit le bloc `freshness`
    # de `/api/v1/health`. Elle ne peut PAS être `exclusion_entry.snapshot_date`
    # : on n'écrit un instantané que si le fichier a changé, donc la liste AFSC
    # — figée depuis 16 mois — garderait éternellement la date de sa première
    # ingestion et ferait crier une alerte alors que rien n'est en panne. Deux
    # questions, deux colonnes : « quand a-t-on regardé » vit ici, « de quand
    # date la liste » vit dans `last_list_date`, et `/exclusions/sources` sert
    # les deux côte à côte.
    last_checked_on = Column(Date, nullable=True, index=True)

    # La date publiée par la source, quand elle en publie une.
    last_list_date = Column(Date, nullable=True)
    # L'instantané réellement écrit, et son volume.
    last_written_snapshot_date = Column(Date, nullable=True)
    last_rows = Column(Integer, nullable=True)

    # `written` | `unchanged` | `unreachable` | `refused`. Jamais un booléen :
    # « rien écrit parce que rien n'a changé » et « rien écrit parce que la
    # source est muette » sont deux faits opposés qu'un booléen confondrait.
    last_outcome = Column(String, nullable=True)
    last_error = Column(Text, nullable=True)

    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    def to_dict(self) -> dict:
        """Sérialise la ligne (dates en ISO)."""
        return {
            "source": self.source,
            "last_fetch_at": self.last_fetch_at.isoformat() if self.last_fetch_at else None,
            "last_http_status": self.last_http_status,
            "last_bytes": self.last_bytes,
            "content_sha256": self.content_sha256,
            "url_used": self.url_used,
            "last_checked_on": (
                self.last_checked_on.isoformat() if self.last_checked_on else None
            ),
            "last_list_date": self.last_list_date.isoformat() if self.last_list_date else None,
            "last_written_snapshot_date": (
                self.last_written_snapshot_date.isoformat()
                if self.last_written_snapshot_date
                else None
            ),
            "last_rows": self.last_rows,
            "last_outcome": self.last_outcome,
            "last_error": self.last_error,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class MacroRegimeStress(Base):
    """L'axe stress du régime macro, recalculé au rafraîchissement (lot 10a-2).

    La règle vit dans `app/services/macro_regime.py` (lot 10a-1) ; cette table
    en garde le RÉSULTAT, parce que la Phase 0 a mesuré qu'il ne change qu'à
    chaque publication de `NFCI` — une par semaine — et qu'un ajustement à la
    requête paierait 0,62 s par appel pour un résultat identique toute la
    semaine (`docs/phase0/regime-macro.md` §5).

    Une ligne par série et par JOUR DE CALCUL, réécrite en place si le job est
    relancé le même jour. Un ajustement qui ne converge pas s'écrit AUSSI, avec
    `stress_probability` à `null` et sa raison : « on a regardé et l'estimateur
    a renoncé » n'est pas « on n'a pas regardé », et seule une ligne écrite les
    distingue.
    """

    __tablename__ = "macro_regime_stress"
    __table_args__ = (
        UniqueConstraint(
            "series_id", "computed_on", name="uq_macro_regime_stress_series_day"
        ),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    series_id = Column(String, nullable=False)
    # LE JOUR DU CALCUL, et c'est la colonne que lit le bloc `freshness` de
    # `/api/v1/health` — pas `last_observation`. `NFCI` est livrée par FRED le
    # jeudi pour la semaine close le vendredi d'avant : la dernière observation
    # a donc 7 à 13 jours quand tout va bien, et un seuil posé sur elle
    # mesurerait le calendrier de la Fed de Chicago, pas notre cron. Même
    # décision que `exclusion_source_state.last_checked_on`. L'âge de la DONNÉE
    # reste servi, par `last_observation`.
    computed_on = Column(Date, nullable=False, index=True)
    computed_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)
    last_observation = Column(Date, nullable=True)
    first_observation = Column(Date, nullable=True)
    observations = Column(Integer, nullable=False)
    probability_basis = Column(String, nullable=False)
    threshold = Column(Float, nullable=False)
    stress_probability = Column(Float, nullable=True)
    regime = Column(String, nullable=True)
    stressed_regime_index = Column(Integer, nullable=True)
    # JSON sérialisé en texte : `[var0, var1]` et la série filtrée entière
    # (2 913 points en Phase 0, ~151 Ko mesurés). Texte plutôt qu'un type JSON pour que la même
    # table vive sous Postgres et sous le SQLite des tests.
    variances = Column(Text, nullable=True)
    converged = Column(Boolean, nullable=True)
    unavailable_reason = Column(String, nullable=True)
    fit_error = Column(Text, nullable=True)
    series = Column(Text, nullable=False, default="[]")


class PresentedStatements(Base):
    """Les trois états d'un titre tels que l'émetteur les présente (R34-1a).

    Assemblés par `app/services/presented_statements.py` depuis les cinq
    derniers dépôts annuels (10-K, 20-F ou 40-F) et écrits par le job
    hebdomadaire `presented_statements`. Jamais lus à la demande : un 20-F de
    RIO se lit en 16 à 40 s, cinq en 135 s (R34-0, C6).

    Une ligne par titre, réécrite en place quand un dépôt annuel neuf arrive.
    Un titre dont le dernier dépôt n'a pas changé n'est pas relu : seul
    `checked_on` avance. Un titre que la SEC n'a pas servi garde sa ligne
    d'avant, `checked_on` compris — c'est ainsi que son âge se voit.

    Table NEUVE : elle naît au `create_all` du démarrage, aucun `ALTER TABLE`.
    """

    __tablename__ = "presented_statements"

    symbol = Column(String, primary_key=True)
    # LE JOUR DE LA VÉRIFICATION, et c'est la colonne que lit le bloc
    # `freshness` de `/api/v1/health`. Un 10-K arrive une fois par an : la
    # donnée a jusqu'à douze mois quand tout va bien, et un seuil sur elle
    # mesurerait le calendrier de l'émetteur, pas notre cron. Même décision
    # que `exclusion_source_state.last_checked_on`.
    checked_on = Column(Date, nullable=False, index=True)
    # Le jour où les états ont été assemblés (dernier dépôt neuf lu).
    computed_on = Column(Date, nullable=False)
    computed_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)
    form = Column(String, nullable=False)
    latest_accession = Column(String, nullable=False)
    # JSON sérialisé en texte, comme `macro_regime_stress.series` : la même
    # table vit sous Postgres et sous le SQLite des tests. `filings` : les
    # dépôts lus (accession, date, exercice clos, secondes de lecture) ;
    # `statements` : la sortie de `assemble`, 35 à 60 Ko mesurés sur le panel.
    filings = Column(Text, nullable=False, default="[]")
    statements = Column(Text, nullable=False, default="{}")


class FailsToDeliverFile(Base):
    """Un fichier bimensuel de défauts de livraison de la SEC, lu par le job (R40-1a).

    Écrit par `scripts/refresh_fails_to_deliver.py`, qui remplace le jeu ENTIER
    en une transaction : les fichiers de la fenêtre (un an) et leurs lignes,
    tous lus le même jour pour les mêmes symboles. C'est ce qui permet à la
    route de R40-1b de servir un `0` : un symbole de `symbols`, une date de
    `settlement_dates`, et aucune ligne = « no record will be present in the
    file for that date » (page de la SEC). Hors de ces deux listes, l'absence
    n'est PAS un zéro.

    Table NEUVE : elle naît au `create_all` du démarrage, aucun `ALTER TABLE`.
    """

    __tablename__ = "fails_to_deliver_files"

    period = Column(String, primary_key=True)  # « 202610b » : octobre, seconde quinzaine
    url = Column(String, nullable=False)  # lue sur la page, jamais construite
    # LE JOUR DE LA VÉRIFICATION, et c'est la colonne que lit `/health` : la
    # SEC publie deux fois par mois sans date garantie (« about the 15th ») ;
    # un seuil sur la date de règlement mesurerait son calendrier, pas notre
    # cron. Même décision que `presented_statements.checked_on`.
    checked_on = Column(Date, nullable=False, index=True)
    read_on = Column(Date, nullable=False)  # le jour où le fichier a été téléchargé
    rows_total = Column(Integer, nullable=False)  # tout le marché, égal au compte de la queue
    trailer_quantity = Column(BigInteger, nullable=False)  # égale à la somme lue, contrôlé
    # JSON sérialisé en texte (même table sous Postgres et sous SQLite) : les
    # dates de règlement que le fichier couvre, et les symboles pour lesquels
    # il a été filtré.
    settlement_dates = Column(Text, nullable=False, default="[]")
    symbols = Column(Text, nullable=False, default="[]")


class FailsToDeliver(Base):
    """Une ligne publiée par la SEC, pour un symbole suivi (R40-1a).

    On cherche par le symbole (R40-0, C3 : 0 désaccord de CUSIP sur trois
    mois), mais le CUSIP est dans la clé. Mesuré sur un an (R40-1a, 24
    fichiers, tout le marché) : **4 couples (symbole, date) portent deux
    lignes** (TTE le 2025-12-08, AZN le 2026-02-02, PSQH, HCWC), et XOM change
    de CUSIP au 2026-07-06 (`30231G102` jusqu'au 2026-07-02, puis `30233Q108`,
    « EXXONMOBIL HLDGS CORPORATION »). Une clé sans CUSIP aurait refusé le jeu
    entier dès qu'un titre suivi tombe dans ce cas.
    """

    __tablename__ = "fails_to_deliver"

    symbol = Column(String, primary_key=True)
    settlement_date = Column(Date, primary_key=True)
    cusip = Column(String, primary_key=True)
    # Ni un flux ni un âge : « not a daily amount of fails » (page de la SEC).
    quantity = Column(BigInteger, nullable=False)
    # Clôture de la veille ; « . » dans le fichier = `NULL`, jamais 0.
    price = Column(Float, nullable=True)
    description = Column(String, nullable=True)
    period = Column(String, nullable=False, index=True)


class ProxyContestCheck(Base):
    """Un titre suivi dont l'index SEC a été relu pour les courses aux procurations (R42-1b).

    Écrit par `scripts/refresh_proxy_contests.py`, avec les lignes du titre
    dans `proxy_contest_filings`, en une transaction. C'est ce qui permet de
    servir un ZÉRO CITÉ : une ligne ici et aucun dépôt = « aucun formulaire de
    contestation visant l'émetteur depuis `window_start` ». Un titre absent de
    cette table (non suivi, ou qui ne dépose pas à la SEC) n'a PAS zéro course :
    il n'a pas été lu.

    Table NEUVE : elle naît au `create_all` du démarrage, aucun `ALTER TABLE`.
    """

    __tablename__ = "proxy_contest_checks"

    symbol = Column(String, primary_key=True)
    cik = Column(Integer, nullable=False)
    # LE JOUR DE LA VÉRIFICATION, et c'est la colonne que lit `/health` : une
    # course est un événement rare (aucun titre suivi touché sur trois ans,
    # R42-0 C4), une date de dépôt mesurerait les dissidents, pas notre cron.
    checked_on = Column(Date, nullable=False, index=True)
    read_on = Column(Date, nullable=False)  # le jour où les en-têtes ont été lus
    window_start = Column(Date, nullable=False)  # trois ans glissants, comme R42-0
    # JSON sérialisé en texte (même table sous Postgres et sous SQLite) : les
    # numéros d'accès de TOUS les formulaires de contestation de l'index, y
    # compris ceux qui visent une autre société. Le même ensemble au passage
    # suivant = aucun en-tête relu (84 s pour les 122 de DIS, R42-0).
    listed = Column(Text, nullable=False, default="[]")
    # Ceux de l'index qui visent une AUTRE société (JNJ : 9 `DFAN14A` sur
    # trois autres sociétés, R42-0 §5.1-2) : comptés, jamais servis.
    about_other_company = Column(Integer, nullable=False)


class ProxyContestFiling(Base):
    """Un formulaire de contestation qui VISE un titre suivi (R42-1b).

    La société visée se lit dans l'en-tête du dépôt ; sans société visée, le
    dépôt ne compte que si l'émetteur est son seul déposant (R42-0 §5.1-2).
    Aucune issue, aucun jugement : le formulaire, sa date et ses déposants tels
    que l'en-tête les écrit.
    """

    __tablename__ = "proxy_contest_filings"

    symbol = Column(String, primary_key=True)
    accession_no = Column(String, primary_key=True)
    form = Column(String, nullable=False)  # `DEFC14A`, `DFAN14A`… amendements compris
    filing_date = Column(Date, nullable=False)
    # JSON : `[{"cik": 1345471, "name": "…"}]`, l'ordre de l'en-tête. CIK en
    # ENTIER : comparé en chaîne, `0001534701` et `1534701` étaient deux
    # sociétés et PSX passait pour son propre opposant (R42-0 §5.1-1).
    filers = Column(Text, nullable=False, default="[]")
    # L'émetteur est le seul déposant (sa propre circulaire de contestation).
    by_issuer = Column(Boolean, nullable=False)


class ForeignReportCheck(Base):
    """Un titre suivi dont l'index SEC des 6-K a été relu (R45-1a).

    Écrit par `scripts/refresh_foreign_reports.py`, avec les 6-K du titre dans
    `foreign_reports`, en une transaction. Une ligne ici et aucun 6-K = « aucun
    6-K déposé depuis `window_start` » (un émetteur américain n'en dépose
    pas) ; un titre absent de cette table n'a pas été lu.

    Table NEUVE : elle naît au `create_all` du démarrage, aucun `ALTER TABLE`.
    """

    __tablename__ = "foreign_report_checks"

    symbol = Column(String, primary_key=True)
    cik = Column(Integer, nullable=False)
    # LE JOUR DE LA VÉRIFICATION, colonne lue par `/health` : un titre sans 6-K
    # n'écrit aucune ligne de dépôt et ne doit pas paraître périmé.
    checked_on = Column(Date, nullable=False, index=True)
    read_on = Column(Date, nullable=False)  # le dernier jour où une page d'index a été lue
    # 365 jours, la fenêtre de R45-0 (C1, C4). Plus tard si `filings.recent`
    # ne remonte pas jusque-là et que les pages d'archive manquent : la fenêtre
    # servie est celle qui a été LUE, jamais celle qu'on aurait voulue.
    window_start = Column(Date, nullable=False)


class ForeignReport(Base):
    """Un 6-K (ou 6-K/A) d'un titre suivi, tel que l'index SEC le publie (R45-1a).

    **Aucun sujet** : la Phase 0 (R45-0c, D2c 17 justes sur 30) a montré
    qu'aucune règle de forme ne retrouve le titre d'un communiqué ; le document
    n'est pas lu. Aucun classement (ni « résultats », ni « gouvernance »).
    """

    __tablename__ = "foreign_reports"

    symbol = Column(String, primary_key=True)
    accession_no = Column(String, primary_key=True)
    form = Column(String, nullable=False)  # `6-K` ou `6-K/A`
    filing_date = Column(Date, nullable=False)
    primary_document = Column(String, nullable=True)
    # Telle que publiée ; ne nomme jamais le sujet (R45-0 C2a : 0 sur 324, elle
    # vaut « 6-K », « FORM 6-K » ou « REPORT OF FOREIGN PRIVATE ISSUER »).
    primary_doc_description = Column(String, nullable=True)
    # JSON : `[{"seq": "2", "description": "EX-99.1", "document": "…", "type": "EX-99.1"}]`,
    # le tableau des documents de la page d'index, dans son ordre, SANS la
    # ligne « Complete submission text file » qu'EDGAR ajoute sans `Seq`, et
    # sans les images : 2 006 lignes `GRAPHIC` sur 2 206 chez RIO (gel R45-0),
    # toutes décrites « GRAPHIC », 194 Ko sur un an avec elles, 18 Ko sans.
    documents = Column(Text, nullable=False, default="[]")
    graphics = Column(Integer, nullable=False)  # leur nombre, compté et non listé


class RevenueSegments(Base):
    """Le chiffre d'affaires d'un titre découpé par segment et par zone, tel que
    publié dans son dernier dépôt annuel (R35-1a).

    Rangé par `app/services/revenue_segments.py`, écrit par le job hebdomadaire
    `revenue_segments`. Jamais lu à la demande : un 20-F se lit en 16 à 40 s
    (RIO, R34-0 C6).

    Une ligne par titre, réécrite en place quand un dépôt annuel neuf arrive.
    Un titre dont le dernier dépôt n'a pas changé n'est pas relu : seul
    `checked_on` avance. Un titre que la SEC n'a pas servi garde sa ligne
    d'avant, `checked_on` compris. Un dépôt lu SANS découpage (VOXR, NEE) a sa
    ligne, `covered` faux et aucun exercice : un zéro lu, pas une absence.

    Table NEUVE : elle naît au `create_all` du démarrage, aucun `ALTER TABLE`.
    """

    __tablename__ = "revenue_segments"

    symbol = Column(String, primary_key=True)
    # LE JOUR DE LA VÉRIFICATION, lu par le bloc `freshness` de `/health` : le
    # dépôt a jusqu'à douze mois quand tout va bien (même décision que
    # `presented_statements.checked_on`).
    checked_on = Column(Date, nullable=False, index=True)
    computed_on = Column(Date, nullable=False)
    computed_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)
    form = Column(String, nullable=False)
    accession_no = Column(String, nullable=False)
    filing_date = Column(Date, nullable=False)
    # L'exercice que le dépôt clôt ; `null` si l'instance ne le dit pas.
    period_of_report = Column(Date, nullable=True)
    # Règle du §6.1 de `docs/phase0/segments-revenus.md` : deux membres d'un
    # même axe segment ou zone sur l'exercice clos, seuls ou croisés.
    covered = Column(Boolean, nullable=False)
    # Secondes de lecture de l'instance XBRL (mesure, pas décor).
    read_seconds = Column(Float, nullable=True)
    # JSON sérialisé en texte (même table sous Postgres et SQLite) : la sortie
    # de `assemble` — `axes` et `fiscal_years`. Tous les faits, quel que soit
    # leur nombre de dimensions : NVO pèse ~64 Ko par exercice avec ses faits
    # à trois dimensions (§6.6) ; ce que la route liste se décide en R35-1b.
    segments = Column(Text, nullable=False, default="{}")


class TenKSectionCheck(Base):
    """Un titre suivi dont l'index SEC des 10-K a été relu (R47-1a).

    Écrit par `scripts/refresh_tenk_sections.py`, avec les 10-K du titre dans
    `tenk_sections`, en une transaction. Une ligne ici et `tenk_count` à 0 =
    « aucun 10-K déposé » (RIO et NVO déposent un 20-F) ; un titre absent de
    cette table n'a pas été lu.

    Table NEUVE : elle naît au `create_all` du démarrage, aucun `ALTER TABLE`.
    """

    __tablename__ = "tenk_section_checks"

    symbol = Column(String, primary_key=True)
    cik = Column(Integer, nullable=False)
    # LE JOUR DE LA VÉRIFICATION, colonne lue par `/health` : un 10-K a jusqu'à
    # douze mois quand tout va bien, et un émetteur à 20-F n'en écrit aucun.
    checked_on = Column(Date, nullable=False, index=True)
    # Les 10-K (sans 10-K/A) que l'index liste ; seuls les deux derniers sont lus.
    tenk_count = Column(Integer, nullable=False)


class TenKSection(Base):
    """Le volume des sections d'un des deux derniers 10-K d'un titre (R47-1a).

    Rangé par `app/services/tenk_sections.py`. Jamais lu à la demande : 6,35 à
    7,37 s par 10-K en médiane, 28,3 s au pire (R47-0 C1, R47-0b B5). Un 10-K
    déposé ne change plus : il n'est lu qu'une fois.

    **Un 10-K illisible est une ligne nommée** — `error` posée, `items` nul —
    relue au passage suivant ; jamais une section absente. Mesuré à R47-0b :
    edgartools rend `None` quand la page d'index ne vient pas, 7 titres sur 15
    au premier passage, le 10-K 2025 de NUE quatre fois de suite.

    Table NEUVE : elle naît au `create_all` du démarrage, aucun `ALTER TABLE`.
    """

    __tablename__ = "tenk_sections"

    symbol = Column(String, primary_key=True)
    accession_no = Column(String, primary_key=True)
    filing_date = Column(Date, nullable=False)
    # L'exercice que le 10-K clôt : TTAN et CRWD clôturent fin janvier, l'année
    # de dépôt ne le dit pas (R47-0 §6). `null` si l'index ne le donne pas.
    period_of_report = Column(Date, nullable=True)
    primary_document = Column(String, nullable=True)  # pour le lien vers le document
    read_on = Column(Date, nullable=False)  # le jour de la lecture, ou de l'échec
    read_seconds = Column(Float, nullable=True)  # téléchargement + analyse (mesure, pas décor)
    # JSON : `{"1A": {"chars": 81066, "cause": null}, "1C": {"chars": null,
    # "cause": "not_found"}, …}`, la sortie de `classify` pour 1, 1A, 1C, 7, 7A.
    # Nul quand le 10-K est illisible.
    items = Column(Text, nullable=True)
    # `TypeError: …` tel que levé, 300 caractères au plus ; nul quand le 10-K est lu.
    error = Column(String, nullable=True)


class FundCloseCheck(Base):
    """Une clôture du fonds confrontée à un SECOND fournisseur — S10-1 (R116).

    Le livre valorise ses lignes avec yfinance SEUL. Le test qui portait le nom
    de S10 recalculait l'arithmétique du fonds hors base : il contrôlait le
    CALCUL, pas la SOURCE. Cette table porte le second avis.

    **La clôture du fonds n'est JAMAIS corrigée.** L'écart est une mesure, pas
    un arbitrage : `fund_valuation.close_native` reste ce qu'il est, et c'est
    ici que le désaccord se lit. Choisir la « bonne » des deux demanderait un
    troisième avis que le dépôt n'a pas.

    `UniqueConstraint(session_date, symbol)` porte l'idempotence, comme
    `fund_valuation` : une seconde exécution le même soir ne double pas la
    ligne. Par SYMBOLE et non par position — deux positions sur le même titre
    partagent la même clôture, donc le même contrôle.

    `ecart_bps` est `null` et non `0` quand une des deux clôtures manque : un
    zéro dirait que les deux concordent là où l'on n'a pas pu comparer.
    """

    __tablename__ = "fund_close_check"
    __table_args__ = (
        UniqueConstraint(
            "session_date", "symbol", name="uq_fund_close_check_session_symbol"
        ),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)

    # La séance contrôlée, et la colonne que lit le bloc `freshness` de
    # `/api/v1/health`. Pas la date du contrôle : ce qu'on surveille est qu'une
    # séance valorisée ait bien reçu son second avis.
    session_date = Column(Date, nullable=False, index=True)
    symbol = Column(String, nullable=False)
    quote_symbol = Column(String, nullable=False)

    # Les DEUX clôtures sont stockées à côté du verdict : l'écart se recalcule
    # sans refaire les appels, comme les trois composantes de la liquidité
    # nette et les trois termes de `fund_valuation`.
    reference_close = Column(Float, nullable=True)
    second_close = Column(Float, nullable=True)
    second_source = Column(String, nullable=False)
    ecart_bps = Column(Float, nullable=True)
    verdict = Column(String, nullable=False)
    unavailable_reason = Column(String, nullable=True)

    checked_at = Column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class YahooLineWatch(Base):
    """Les lignes que Yahoo sert, ou ne sert plus, chez tous les titres (D236-5).

    Écrite chaque soir par `scripts/watch_yahoo_lines.py`, seconde étape du job
    `estimates` — même panel, même cadence, **aucun service Railway neuf**. La
    règle vit dans `app/services/yahoo_line_watch.py` et a été mesurée avant
    d'être écrite (`docs/phase0/surveillance-lignes-yahoo.md`, quatre critères,
    tous passés).

    Une ligne par (jour, état, fréquence, libellé), réécrite en place si le job
    est relancé le même jour. 69 lignes par passage, soit ~25 000 par an : la
    table est un journal, pas un instantané, parce que c'est la COMPARAISON de
    deux passages qui dit qu'une ligne a disparu. Sans l'historique, la
    surveillance ne saurait dire que « c'est absent », jamais « ça vient de
    disparaître » — et c'est la seconde qui réveille.

    **`symbols_read` est par CADRE, jamais global.** `RIO` n'a pas de compte de
    résultat trimestriel chez Yahoo (Rio Tinto publie par semestre) : il est lu
    en annuel et absent du trimestriel sans avoir levé. Un compte global aurait
    mis 11 là où la lecture en a vu 10.

    **`absent_everywhere` peut être nul, et ce n'est pas un défaut** : sous
    `MIN_SYMBOLS_READ` titres lus, aucun verdict n'est rendu
    (`unavailable_reason = "panel_insuffisant"`). `null` et non `false` — « on
    n'a pas pu juger » n'est pas « tout va bien ».
    """

    __tablename__ = "yahoo_line_watch"
    __table_args__ = (
        UniqueConstraint(
            "checked_on",
            "statement",
            "frequency",
            "label",
            name="uq_yahoo_line_watch_day_line",
        ),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    # LE JOUR DE LA LECTURE, et c'est la colonne que lisent le bloc `freshness`
    # de `/api/v1/health` et le planificateur. Même décision que
    # `macro_regime_stress.computed_on` : ce qui vieillit est notre passage, pas
    # une date publiée par Yahoo — les états n'en portent aucune.
    checked_on = Column(Date, nullable=False, index=True)
    checked_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)
    statement = Column(String, nullable=False)
    frequency = Column(String, nullable=False)
    label = Column(String, nullable=False)
    symbols_read = Column(Integer, nullable=False)
    symbols_serving = Column(Integer, nullable=False)
    absent_everywhere = Column(Boolean, nullable=True)
    unavailable_reason = Column(String, nullable=True)
    # JSON sérialisé en texte, comme `macro_regime_stress.variances` : la même
    # table doit vivre sous Postgres et sous le SQLite des tests. Les symboles
    # dont la lecture a LEVÉ, nommés — sans eux, une panne de réseau sur trois
    # titres se relirait plus tard comme trois lignes perdues chez Yahoo.
    read_errors = Column(Text, nullable=False, default="[]")


class InstrumentReference(Base):
    """Référentiel d'instruments hors ligne : LES SIX CLASSES QUE `universe` N'A PAS.

    R106 (P15-3). Source : `JerBouma/FinanceDatabase`, fichiers
    `compression/<classe>.bz2`, lus avec `bz2` et `csv` de la bibliothèque
    standard — **zéro paquet ajouté**, mesuré. Lecture :
    `app/services/instrument_reference.py`. Ingestion :
    `scripts/refresh_instrument_reference.py`, **manuelle**, jamais au boot.

    **LES ACTIONS NE SONT PAS ICI, ET C'EST LA DÉCISION D'ARCHITECTURE.** La
    table `universe` porte déjà les 123 555 actions de la même source, avec leur
    ISIN (74,54 % de couverture mesurée au 2026-11-01). Les redoubler ici
    donnerait **deux sources de vérité pour les mêmes lignes**, ce que ce dépôt
    refuse partout ailleurs — et les deux divergeraient au premier
    rafraîchissement décalé, sans qu'aucun test ne le dise. D'où le périmètre :

    | classe | lignes mesurées le 2026-12-27 | ISIN |
    | --- | ---: | --- |
    | `indices` | 82 455 | **pas de colonne** |
    | `funds` | 57 761 | **pas de colonne** |
    | `etfs` | 32 534 | 79,2 % des vivants |
    | `cryptos` | 6 177 | **pas de colonne** |
    | `currencies` | 2 516 | **pas de colonne** |
    | `moneymarkets` | 1 225 | **pas de colonne** |
    | **total** | **182 668** | |

    Donc **une seule des six classes porte un ISIN**, et c'est celle qui compte :
    les ETF. Les cinq autres n'ont pas la colonne, et un indice ou une paire de
    devises n'a pas d'ISIN par nature — `isin_unavailable_reason` le dit par
    ligne plutôt que de laisser lire un trou.

    **`delisted` est NULLABLE, contrairement à `universe`.** Seules les deux
    classes `equities` et `etfs` portent l'information en amont : déclarer les
    quatre autres vivantes serait une affirmation que la source ne fait pas.
    C'est la doctrine `null ≠ 0` appliquée à un booléen.

    Ce que la source **n'a pas** : ni contrats à terme, ni obligations. Deux des
    six classes de R12 restent donc ouvertes après ce lot, et c'est écrit
    (`CLASSES_ABSENTES_DE_LA_SOURCE`) plutôt que tu.
    """

    __tablename__ = "instrument_reference"
    __table_args__ = (
        UniqueConstraint("symbol", "asset_class", name="uq_instrument_reference_line"),
    )

    # Clé composite : un même symbole peut exister dans deux classes (mesuré sur
    # les suffixes de place), donc `symbol` seul ne peut pas être la clé comme
    # dans `universe`, qui ne porte qu'une classe.
    symbol = Column(String, primary_key=True)
    asset_class = Column(String, primary_key=True, index=True)

    name = Column(String, nullable=True)
    currency = Column(String, nullable=True, index=True)
    exchange = Column(String, nullable=True, index=True)
    mic = Column(String, nullable=True, index=True)

    # Indexé : c'est la question que ce référentiel existe pour répondre —
    # `/search` cherche l'ISIN d'une cotation, pas l'inverse, mais l'index sert
    # aussi la recherche par ISIN que la table `universe` rend déjà possible.
    isin = Column(String, nullable=True, index=True)
    # JAMAIS une chaîne vide : trois raisons distinctes, nommées dans
    # `app/services/instrument_reference.py`. Une classe sans colonne, un
    # symbole sans valeur, et — côté appelant — un symbole hors référentiel.
    isin_unavailable_reason = Column(String, nullable=True)

    delisted = Column(Boolean, nullable=True, index=True)

    # Quand la source a été LUE, et ce qu'elle portait à ce moment-là. Les deux,
    # parce qu'ils répondent à deux questions : `snapshot_date` date NOTRE
    # lecture, `source_commit` date LA SOURCE. Les confondre ferait passer un
    # référentiel relu hier sur des données de la semaine dernière pour un
    # référentiel frais.
    snapshot_date = Column(Date, nullable=False)
    source_commit = Column(String, nullable=True)


class ValuationMultiplesCapture(Base):
    """Capture quotidienne des multiples et de la volatilite implicite (P26, R132).

    Une ligne par VALEUR : (jour de capture, symbole, champ, echeance). Ajout ou
    remplacement idempotent du meme jour, jamais de suppression. Table NEUVE,
    aucune table existante touchee ; les positions et la watchlist ne sont lues
    qu'en LECTURE pour fixer le perimetre.

    `expiration` vaut `""` hors volatilite implicite, et pas NULL : une colonne
    NULL dans une cle primaire ne declenche jamais le conflit de l'upsert sous
    Postgres. `value` NULL porte toujours `unavailable_reason` ; jamais de 0
    de remplissage. `value_as_of` date la VALEUR (cotation, dernier echange du
    contrat), `fetched_at` date la LECTURE.
    """

    __tablename__ = "valuation_multiples_capture"

    capture_date = Column(Date, primary_key=True)
    symbol = Column(String, primary_key=True)
    field = Column(String, primary_key=True)
    expiration = Column(String, primary_key=True, default="")

    quote_symbol = Column(String, nullable=False)
    value = Column(Float, nullable=True)
    unit = Column(String, nullable=True)
    value_as_of = Column(DateTime(timezone=True), nullable=True)
    unavailable_reason = Column(String, nullable=True)
    frequency = Column(String, nullable=False)
    source = Column(String, nullable=False)
    fetched_at = Column(DateTime(timezone=True), nullable=False)


class EurostatObservation(Base):
    """Une valeur publiée par Eurostat : un indicateur, une zone, une période (P24, R130).

    Inflation (`prc_hicp_minr`), chômage (`une_rt_m`), PIB (`namq_10_gdp`) et
    production industrielle (`sts_inpr_m`), toutes zones publiées. Écrite par
    `scripts/refresh_eurostat.py` seul, en ajout ou mise à jour IDEMPOTENTE sur
    la clé `(dataset, geo, period)` : jamais de suppression. Une valeur révisée
    par Eurostat remplace l'ancienne, `captured_on` dit quand elle a été lue.

    `geo` est le code D'ORIGINE du jeu : `EA20` et `EA21` sont deux lignes,
    jamais fusionnées (inflation 2026-11 : 3,6 contre 3,7). Une période absente
    de la réponse n'a PAS de ligne : jamais de 0 ni de `null` inventé.
    Format plat, une ligne par valeur, exportable tel quel en Parquet.
    """

    __tablename__ = "eurostat_observations"

    dataset = Column(String, primary_key=True)
    geo = Column(String, primary_key=True)
    # La période telle qu'Eurostat l'écrit (`2026-11`, `2026-Q3`), et son
    # premier jour pour trier et borner sans reparser.
    period = Column(String, primary_key=True)
    period_start = Column(Date, nullable=False, index=True)
    indicator = Column(String, nullable=False, index=True)
    geo_label = Column(String, nullable=True)
    value = Column(Float, nullable=False)
    unit = Column(String, nullable=False)
    unit_label = Column(String, nullable=True)
    frequency = Column(String, nullable=False)
    # Drapeau de la valeur (`p`, `b`, `d`, `e`, `i`), `null` sans drapeau.
    status = Column(String, nullable=True)
    # Date de mise à jour du JEU (`updated` de la réponse) : Eurostat ne publie
    # pas de date par valeur. C'est la date de publication disponible.
    dataset_updated = Column(DateTime(timezone=True), nullable=True)
    # Premier et dernier jour où la valeur a été lue. `captured_on` est la
    # colonne que lit `/health` : le jour du dernier passage du job.
    first_captured_on = Column(Date, nullable=False)
    captured_on = Column(Date, nullable=False, index=True)
    source = Column(String, nullable=False, default="eurostat")


class TreasuryFiscalValue(Base):
    """Une valeur publiée par le Trésor américain, Fiscal Data (P25/R127).

    Écrite par `scripts/refresh_treasury.py` (job quotidien `treasury_fiscal`),
    lue par `GET /api/v1/macro/us/treasury/{dataset}`. Deux jeux :
    `debt_to_penny` (séries `debt_total`, `debt_held_public`, `debt_intragov`)
    et `interest_expense` (une série par ligne publiée).

    Une ligne par (série, date de la valeur). Ajout ou mise à jour en place,
    jamais de suppression. Une valeur que la source publie `"null"` n'est PAS
    écrite : l'absence se lit par la route, jamais comme un zéro.

    Table NEUVE : elle naît au `create_all` du démarrage, aucun `ALTER TABLE`.
    Forme étroite, exportable telle quelle en Parquet.
    """

    __tablename__ = "treasury_fiscal_values"
    __table_args__ = (
        UniqueConstraint(
            "series_id", "value_date", name="uq_treasury_fiscal_series_date"
        ),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    dataset = Column(String, nullable=False, index=True)
    series_id = Column(String, nullable=False)
    value_date = Column(Date, nullable=False, index=True)
    # Fiscal Data ne publie AUCUNE date de publication par ligne : `null`
    # tant que ce n'est pas le cas, jamais recopié de `captured_on`.
    published_on = Column(Date, nullable=True)
    # LE JOUR OÙ LA VALEUR EST ARRIVÉE OU A CHANGÉ, et c'est la colonne que lit
    # le bloc `freshness` de `/api/v1/health`. Une relecture qui retrouve la
    # même valeur ne la touche pas : son âge mesure donc la SOURCE (rien de
    # neuf depuis N jours), pas seulement le passage du cron.
    captured_on = Column(Date, nullable=False, index=True)
    # Montants au cent près : la dette dépasse 4e13 $, au-delà de ce qu'un
    # flottant garde exactement à deux décimales.
    value = Column(Numeric(24, 2), nullable=False)
    unit = Column(String, nullable=False)
    frequency = Column(String, nullable=False)
    source = Column(String, nullable=False)


class BisSeries(Base):
    """Une série de la BRI lue par le job `bis` : sa description et sa vérification.

    Écrite par `scripts/refresh_bis.py` (R129, lots P24 et P25). `checked_on`
    est la colonne que lit `/health` : le JOUR DE LA VÉRIFICATION, jamais la
    dernière valeur — le crédit trimestriel a ~6 mois de retard publié, et un
    seuil sur la valeur mesurerait le calendrier de la BRI, pas notre cron.

    Table NEUVE : elle naît au `create_all` du démarrage, aucun `ALTER TABLE`.
    """

    __tablename__ = "bis_series"

    dataset = Column(String, primary_key=True)  # WS_CBPOL, WS_TC, WS_CREDIT_GAP
    series_key = Column(String, primary_key=True)  # clé BRI telle quelle, « D:US »
    ref_area = Column(String, nullable=False, index=True)
    ref_area_name = Column(String, nullable=False)
    measure = Column(String, nullable=False, index=True)
    frequency = Column(String, nullable=False)
    unit = Column(String, nullable=False)
    title = Column(Text, nullable=True)
    method_note = Column(Text, nullable=True)  # colonne COMPILATION, citée
    # `true` : seuls la première valeur, les changements et la dernière
    # observation sont écrits (taux directeurs quotidiens).
    compacted = Column(Boolean, nullable=False, default=False)
    first_period = Column(String, nullable=True)
    last_period = Column(String, nullable=True)
    last_value_date = Column(Date, nullable=True)
    file_url = Column(String, nullable=False)
    file_last_modified = Column(DateTime(timezone=True), nullable=True)
    checked_on = Column(Date, nullable=False, index=True)
    checked_at = Column(DateTime(timezone=True), nullable=False)


class BisObservation(Base):
    """Une valeur publiée par la BRI. Ajout ou mise à jour, jamais de suppression.

    Une ligne par (jeu, série, date de la valeur). `published_at` est le
    `Last-Modified` du fichier qui a apporté (ou révisé) la valeur ; la BRI ne
    date pas ses valeurs une à une. `captured_at` est l'heure de NOTRE lecture,
    mise à jour seulement quand la valeur change : relire le même fichier ne
    réécrit rien. Format plat, exportable tel quel en Parquet.
    """

    __tablename__ = "bis_observations"

    dataset = Column(String, primary_key=True)
    series_key = Column(String, primary_key=True)
    value_date = Column(Date, primary_key=True)  # jour, ou fin de trimestre
    period = Column(String, nullable=False)  # tel que publié : « 2026-Q2 », « 2026-12-21 »
    ref_area = Column(String, nullable=False, index=True)
    measure = Column(String, nullable=False)
    value = Column(Float, nullable=False)  # jamais écrite pour une case vide ou NaN
    unit = Column(String, nullable=False)
    frequency = Column(String, nullable=False)
    published_at = Column(DateTime(timezone=True), nullable=True)
    captured_at = Column(DateTime(timezone=True), nullable=False)
    source = Column(String, nullable=False, default="bis")


class WorldBankIndicatorValue(Base):
    """Banque mondiale, API Indicators v2 (WDI) : une ligne par VALEUR publiée.

    R131, lot P24. Logique : `app/services/wdi.py` ; client :
    `app/services/worldbank.py` ; ingestion : `scripts/refresh_worldbank.py`.
    Trois indicateurs (croissance du PIB, inflation, population), toutes les
    entités de `/v2/country` (217 pays et 79 agrégats), 1960 → dernière année.
    Mesuré : 52 668 lignes au premier chargement, environ 4 Mo.

    **Une case vide de la source est une ligne**, `value` à `null` et
    `unavailable_reason = "null_in_source"` : « la Banque mondiale publie une
    case vide » n'est pas « on n'a pas lu », et seule une ligne écrite les
    distingue. Ajout ou mise à jour en place sur la clé (indicateur, entité,
    année), **jamais de suppression** : une année que la source retirerait
    resterait servie avec sa date de capture, qui cesse alors d'avancer.

    Format plat, une colonne par champ, exportable tel quel en Parquet.
    """

    __tablename__ = "worldbank_indicator_values"
    __table_args__ = (
        UniqueConstraint(
            "indicator_code", "entity_code", "period", name="uq_worldbank_indicator_value"
        ),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    # Le code WDI (`NY.GDP.MKTP.KD.ZG`), la série au sens de la source.
    indicator_code = Column(String, nullable=False, index=True)
    # L'identifiant à trois lettres de `/v2/country` (`FRA`, `HIC`) — jamais
    # `countryiso3code`, VIDE sur cinq agrégats (mesuré).
    entity_code = Column(String, nullable=False, index=True)
    entity_name = Column(String, nullable=False)
    # `country` ou `aggregate`, lu sur `region.value == "Aggregates"`.
    entity_kind = Column(String, nullable=False)
    # L'année telle que publiée (`"2025"`), et la date de la valeur : le
    # dernier jour de l'année couverte.
    period = Column(String, nullable=False)
    value_date = Column(Date, nullable=False)
    value = Column(Float, nullable=True)
    unavailable_reason = Column(String, nullable=True)
    unit = Column(String, nullable=False)
    frequency = Column(String, nullable=False)
    source = Column(String, nullable=False)
    # La date de publication : `lastupdated` de la réponse, commune à toute la
    # base WDI (2026-12-16 à la mesure). Pas de date par valeur à la source.
    source_last_updated = Column(Date, nullable=True)
    # La date de CAPTURE, réécrite à chaque relecture de la ligne : c'est la
    # colonne que lit le bloc `freshness` de `/api/v1/health`.
    captured_on = Column(Date, nullable=False, index=True)
    captured_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)


class OfrObservation(Base):
    """Une valeur d'une série OFR (R128, P14) : FSI, repo par segment, fonds
    monétaires, Form PF. Table longue, une ligne par (série, date de valeur),
    exportable telle quelle en Parquet.

    Écrite par `scripts/refresh_ofr.py` : ajout ou mise à jour en place,
    **jamais de suppression**. Une valeur absente chez la source reste `value`
    `null` avec `missing_reason` — jamais 0.

    Trois dates, trois questions :

    - `obs_date` : la date de la valeur, telle que la source la donne ;
    - `published_on` : la date de publication, `null` — ni le CSV ni l'API ne
      la donnent par observation ;
    - `first_captured_at` / `captured_at` : première capture, et dernière
      capture où la valeur a CHANGÉ (révision d'un préliminaire) ;
    - `checked_on` : le dernier jour où le job a relu la valeur. C'est la
      colonne de `/api/v1/health` : un FSI à deux jours ouvrés ou un Form PF à
      70 jours ne disent pas si le JOB tourne.
    """

    __tablename__ = "ofr_observations"
    __table_args__ = (
        UniqueConstraint("series_id", "obs_date", name="uq_ofr_observations_series_date"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    source = Column(String, nullable=False, default="ofr")
    dataset = Column(String, nullable=False)
    series_id = Column(String, nullable=False, index=True)
    obs_date = Column(Date, nullable=False)
    value = Column(Float, nullable=True)
    missing_reason = Column(String, nullable=True)
    unit = Column(String, nullable=False)
    frequency = Column(String, nullable=False)
    published_on = Column(Date, nullable=True)
    first_captured_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)
    captured_at = Column(DateTime(timezone=True), nullable=False, default=_utcnow)
    checked_on = Column(Date, nullable=False, index=True)


class SectorConstituentSnapshot(Base):
    """La capture quotidienne des sociétés d'une place par secteur (P30 étape 2).

    Une ligne par (séance, place, symbole) : la liste de l'écran Yahoo de la
    place, secteur par secteur, avec cours et capitalisation au soir de la
    séance. C'est la seule matière de la performance sectorielle par pays :
    aucun ETF sectoriel France gratuit n'existe, donc la performance est un
    CALCUL pondéré par la capitalisation de début de période, fait sur ces
    captures et sur rien d'autre (aucun historique reconstruit).

    **Les lignes ÉCARTÉES sont écrites aussi**, avec `excluded_reason` : une
    cotation étrangère, une ligne inconnue de `universe` ou un doublon d'ISIN
    est compté dans la réponse, pas tu. `excluded_reason` NULL = société
    retenue pour la place.

    Écrite par `scripts/refresh_sector_markets.py` : ajout ou remplacement
    idempotent de la même séance, **jamais de suppression**. Table NEUVE,
    aucune table existante touchée ; `universe` n'est lue qu'en lecture.
    `price` et `market_cap` NULL restent NULL, jamais 0 ; `price_unit` peut
    être une sous-unité (GBp à Londres), `market_cap_unit` est l'unité majeure
    (règle de `yahoo_global_screener.market_cap_unit`).
    """

    __tablename__ = "sector_constituent_snapshot"

    session_date = Column(Date, primary_key=True)
    venue = Column(String, primary_key=True)  # code place Yahoo (PAR)
    symbol = Column(String, primary_key=True)

    isin = Column(String, nullable=True)
    name = Column(String, nullable=True)
    yahoo_sector = Column(String, nullable=False)
    sector_key = Column(String, nullable=False)  # clé GICS (sector_markets.GICS_SECTORS)
    industry = Column(String, nullable=True)  # universe.industry (FinanceDatabase)
    domicile = Column(String, nullable=True)  # universe.country
    excluded_reason = Column(String, nullable=True)
    market_cap = Column(Float, nullable=True)
    market_cap_unit = Column(String, nullable=True)
    currency = Column(String, nullable=True)  # devise de cotation servie par Yahoo
    price = Column(Float, nullable=True)
    price_unit = Column(String, nullable=True)
    quote_time = Column(DateTime(timezone=True), nullable=True)  # regularMarketTime
    split_events = Column(Text, nullable=True)  # JSON des divisions annoncées par Yahoo
    source = Column(String, nullable=False)
    captured_at = Column(DateTime(timezone=True), nullable=False)


class InsiderForm345Line(Base):
    """Les achats et ventes d'initiés de tout le marché US, lus dans les jeux SEC (D299-2a).

    Une ligne par ligne `NONDERIV_TRANS` au code `P` ou `S` des « Insider
    Transactions Data Sets » trimestriels, sur les neuf derniers trimestres
    civils : la matière de la partie ancienne de la fenêtre de 730 jours de
    `/insiders`, que le plafond de 50 Form 4 lus en direct ne couvre pas
    (D299-0 : 12 transactions sur 17 hors de portée sur EOG, dont le seul achat).
    D299-1 a mesuré que ces jeux portent les 57 achats hors de portée du panel,
    **au prix arrondi au centime** : `price` est celui du jeu, jamais celui du
    XML, et une ligne d'ici ne se mêle jamais à une ligne du XML pour un même
    dépôt.

    **Tout le marché** (228 801 lignes, 52,8 Mo en JSON sur huit trimestres,
    D299-1 C4) et non les seuls titres suivis : `/insiders` accepte n'importe
    quel titre US.

    Les colonnes sont celles dont `form345_declaration` a besoin pour rejouer
    les filtres de la route (quantité nulle, plan, doublons entre dépôts) ; rien
    n'est filtré à l'écriture. `shares` et `price` NULL restent NULL, `0`
    déclaré reste `0`. `notes` et `trade_notes` sont des listes JSON en texte
    (même table sous Postgres et sous le SQLite des tests).

    Écrite par `scripts/refresh_insider_lines.py` : chaque jeu lu se remplace
    entier, dans une transaction ; un jeu sorti de la fenêtre est effacé.
    `snapshot_date` date NOTRE passage, c'est ce que `/health` vieillit.
    """

    __tablename__ = "insider_form345_lines"

    dataset = Column(String, primary_key=True)  # « 2026q3 »
    accession_number = Column(String, primary_key=True)
    line_key = Column(String, primary_key=True)  # `NONDERIV_TRANS_SK`

    document_type = Column(String, nullable=True)  # « 4 », « 4/A », « 5 »
    filing_date = Column(Date, nullable=True)
    issuer_cik = Column(Integer, nullable=True, index=True)
    issuer_symbol = Column(String, nullable=True)
    filing_10b5_1_plan = Column(Boolean, nullable=True)  # `AFF10B5ONE`, vide = NULL
    owner_ciks = Column(Text, nullable=False)  # JSON
    owner_names = Column(Text, nullable=False)  # JSON
    security_title = Column(String, nullable=True)
    trans_date = Column(Date, nullable=True)
    trans_code = Column(String, nullable=False)  # P ou S
    acquired_disposed = Column(String, nullable=True)  # A ou D
    shares = Column(Float, nullable=True)
    price = Column(Float, nullable=True)
    direct_indirect = Column(String, nullable=True)  # D ou I
    nature_of_ownership = Column(String, nullable=True)
    notes = Column(Text, nullable=False)  # JSON : toutes les notes de la ligne
    trade_notes = Column(Text, nullable=False)  # JSON : hors détention
    snapshot_date = Column(Date, nullable=False)


class OffExchangeShortShare(Base):
    """La part du volume hors bourse déclarée vendue à découvert, S&P 500 (R72-2a).

    Une ligne par séance : Σ(ShortVolume × clôture) / Σ(TotalVolume × clôture)
    sur la composition du jour, depuis le fichier consolidé FINRA
    `CNMSshvol` et les clôtures non ajustées de Yahoo. Formule et seuils :
    `app/services/offexchange_short_share.py`, mesure :
    `docs/phase0/indice-achats-hors-bourse.md` (R72, R72-1).

    `value` NULL porte TOUJOURS `null_reason` (couverture sous 98 %, ou aucun
    volume en dollars) ; les titres manquants sont nommés, séparément selon
    qu'il manque la ligne FINRA ou la clôture (listes JSON en texte, même table
    sous Postgres et sous le SQLite des tests).

    Écrite par `scripts/refresh_offexchange_short_share.py`, seconde étape du
    job `discovery_market` : une séance tenue n'est jamais réécrite, une séance
    `null` est recalculée au passage suivant. `session_date` est ce que
    `/health` vieillit — la donnée, pas son écriture, comme `fund_close_check`.
    """

    __tablename__ = "offexchange_short_share"

    session_date = Column(Date, primary_key=True)
    value = Column(Float, nullable=True)
    null_reason = Column(String, nullable=True)
    members = Column(Integer, nullable=False)
    covered = Column(Integer, nullable=False)
    coverage = Column(Float, nullable=False)
    missing_finra = Column(Text, nullable=False)  # JSON
    missing_close = Column(Text, nullable=False)  # JSON
    short_dollar_volume = Column(Float, nullable=True)
    total_dollar_volume = Column(Float, nullable=True)
    computed_at = Column(DateTime(timezone=True), nullable=False)


class SourceCallHour(Base):
    """Ce que le compteur des sources a vu pendant une fenêtre, module par module (D310-2a).

    Le compteur de D310-1 (`app/services/source_calls.py`) vit en mémoire et
    repart de zéro à chaque fusion : à 06:00 UTC il ne couvre en médiane que
    **0,79 h** (C4 de `docs/phase0/d310-echecs-sources.md`). Le service API
    écrit donc lui-même, à chaque heure pleine, la DIFFÉRENCE depuis
    l'écriture précédente (`app/services/source_call_hours.py`), et une
    dernière fois à l'arrêt.

    **Une ligne pour CHACUN des 24 modules comptés, appelé ou non** : `calls`
    à 0 est une mesure (le compteur tournait et n'a rien vu), pas une absence.
    Une fenêtre sans aucune ligne, elle, dit que le service n'écrivait pas.
    `window_start` / `window_end` sont servis tels quels : une écriture
    refusée allonge la fenêtre suivante au lieu de perdre ses appels, donc une
    ligne peut couvrir plus d'une heure, et elle le dit. `process_since`
    distingue deux processus qui se chevauchent sur la même heure.

    ~210 000 lignes par an (24 × 24 × 365), aucune purge dans ce lot.
    `recorded_on` est ce que `/health` vieillit.
    """

    __tablename__ = "source_call_hours"

    id = Column(Integer, primary_key=True, autoincrement=True)
    module = Column(String, nullable=False, index=True)
    window_start = Column(DateTime(timezone=True), nullable=False)
    window_end = Column(DateTime(timezone=True), nullable=False, index=True)
    # Jour UTC de `window_end` : la colonne que lit le bloc `freshness`.
    recorded_on = Column(Date, nullable=False, index=True)
    calls = Column(Integer, nullable=False)
    failures = Column(Integer, nullable=False)
    rate_limited = Column(Integer, nullable=False)
    last_failure_at = Column(DateTime(timezone=True), nullable=True)
    last_failure_kind = Column(String, nullable=True)
    process_since = Column(DateTime(timezone=True), nullable=False)


class ImfFiscalSeries(Base):
    """Une série du FMI (WEO ou GDD) pour un pays : sa frontière et sa vérification.

    Écrite par `scripts/refresh_imf_fiscal.py` (R149-1, lot P25), lue par
    `/api/v1/macro/states/fiscal`. `checked_on` est la colonne que lit
    `/health` : le JOUR DE LA VÉRIFICATION, jamais l'année servie — le WEO
    paraît deux fois l'an, et un seuil sur la donnée mesurerait son calendrier.

    `latest_actual` est l'attribut `LATEST_ACTUAL_ANNUAL_DATA` TEL QUE PUBLIÉ
    (« 2025 », ou « FY2024/25 » pour six pays du panel), attaché par le FMI au
    groupe (pays, indicateur) et non à la série : `null` quand le flux n'en
    porte pas (le GDD n'en porte aucun, mesuré le 2027-01-01).

    Table NEUVE : elle naît au `create_all` du démarrage, aucun `ALTER TABLE`.
    """

    __tablename__ = "imf_fiscal_series"

    dataset = Column(String, primary_key=True)  # weo, gdd
    indicator = Column(String, primary_key=True)  # code FMI tel quel
    country = Column(String, primary_key=True)  # ISO3 du FMI
    latest_actual = Column(String, nullable=True)
    reporting_year = Column(String, nullable=True)  # « April/March », cité
    methodology_notes = Column(Text, nullable=True)
    basis_of_projections = Column(Text, nullable=True)
    government_composition = Column(Text, nullable=True)
    debt_valuation = Column(String, nullable=True)
    first_year = Column(Integer, nullable=True)
    last_year = Column(Integer, nullable=True)
    # `PUBLICATION_DATE` du jeu de données (l'édition du WEO lue).
    edition = Column(DateTime(timezone=True), nullable=True)
    checked_on = Column(Date, nullable=False, index=True)


class ImfFiscalValue(Base):
    """Une valeur annuelle du FMI. Ajout ou mise à jour, jamais de suppression.

    Une ligne par (jeu, indicateur, pays, année). `captured_on` est le jour où
    la valeur est arrivée ou a changé : relire une édition inchangée ne le
    touche pas. Une observation sans valeur n'est jamais écrite. Le caractère
    « estimation du FMI » n'est PAS stocké : il se déduit à la lecture de la
    frontière de la série, qui change à chaque édition.
    """

    __tablename__ = "imf_fiscal_values"

    dataset = Column(String, primary_key=True)
    indicator = Column(String, primary_key=True)
    country = Column(String, primary_key=True)
    year = Column(Integer, primary_key=True)
    value = Column(Float, nullable=False)
    captured_on = Column(Date, nullable=False)
    source = Column(String, nullable=False, default="imf")


class ImfFiscalBreak(Base):
    """Une rupture de série publiée par le FMI (`STATUS="B"`) sur une année.

    Écrite par `scripts/refresh_imf_fiscal.py` (R149-2) : le flux IL en porte
    62 sur le panel, toutes sur les réserves totales (Allemagne, Belgique,
    Italie, Royaume-Uni en 1999…), mesuré le 2027-01-01. Comme la frontière
    d'une série, c'est un ATTRIBUT de la source et non une valeur : les ruptures
    d'une série sont réécrites à chaque lecture réussie de son flux.

    Table NEUVE, et non une colonne de `imf_fiscal_values` : celle-ci existe
    déjà en production (R149-1), une colonne y exigerait un `ALTER TABLE` à la
    main ; une table naît au `create_all`.
    """

    __tablename__ = "imf_fiscal_breaks"

    dataset = Column(String, primary_key=True)
    indicator = Column(String, primary_key=True)
    country = Column(String, primary_key=True)
    year = Column(Integer, primary_key=True)
    checked_on = Column(Date, nullable=False)


class ImfFiscalFlag(Base):
    """Le marquage publié d'une observation COFOG du FMI (R149-3), tel quel.

    `nature_of_data` est l'attribut `NATURE_OF_DATA` (« A », « P »…) : le FMI
    le décrit comme « actual, budget, forecast, provisional, revised » mais ne
    publie AUCUNE liste de codes (mesuré le 2027-01-01 : texte libre dans la
    structure, 204 sur les listes cherchées) — on ne le traduit donc pas. Il
    ne suit pas l'âge de l'année : toutes les années 1995-2024 de l'Autriche
    sont « P ». `recording_basis` est `BASES_OF_RECORDING_CASH_NON_CASH`
    (« AC », « CA ») ; il change au sein d'un même pays (Singapour).
    Réécrit entier à chaque lecture réussie du flux, comme les ruptures.

    Table NEUVE, même raison que `imf_fiscal_breaks` : aucun `ALTER TABLE`.
    """

    __tablename__ = "imf_fiscal_flags"

    dataset = Column(String, primary_key=True)
    indicator = Column(String, primary_key=True)
    country = Column(String, primary_key=True)
    year = Column(Integer, primary_key=True)
    nature_of_data = Column(String, nullable=True)
    recording_basis = Column(String, nullable=True)
    checked_on = Column(Date, nullable=False)


class EiaCoalSeries(Base):
    """Les réserves de charbon d'une entité de l'EIA (R149-5b, lot P25).

    Écrite par `scripts/refresh_eia_coal.py`, seconde étape du job
    `worldbank_wdi`, lue par `/api/v1/macro/states/coal`. `checked_on` est la
    colonne que lit `/health` : le JOUR DE LA VÉRIFICATION, jamais l'année
    servie — l'EIA reconduit la même valeur des années durant.

    `unchanged_since` est la première année de la dernière suite de valeurs
    identiques, réécrite à chaque lecture : médiane 2014 sur le panel de 40
    (2008 pour le Canada et le Brésil), mesuré le 2027-01-01. `source_updated`
    est le `last_updated` que l'EIA donne à la série (2026-11-19 pour les 230).

    Table NEUVE : elle naît au `create_all` du démarrage, aucun `ALTER TABLE`.
    """

    __tablename__ = "eia_coal_series"

    entity = Column(String, primary_key=True)  # code EIA : ISO3, ou WORL…
    name = Column(String, nullable=True)
    units = Column(String, nullable=False)
    is_country = Column(Boolean, nullable=False)
    first_year = Column(Integer, nullable=True)
    last_year = Column(Integer, nullable=True)
    unchanged_since = Column(Integer, nullable=True)
    source_updated = Column(DateTime(timezone=True), nullable=True)
    checked_on = Column(Date, nullable=False)


class EiaCoalValue(Base):
    """Une réserve annuelle de charbon, en millions de tonnes courtes.

    Ajout ou mise à jour, jamais de suppression. `captured_on` est le jour où
    la valeur est arrivée ou a changé. Un marqueur de l'EIA (`--`, `NA`, `ie`)
    n'est jamais écrit ; un `0` l'est (« aucune réserve publiée »).
    """

    __tablename__ = "eia_coal_values"

    entity = Column(String, primary_key=True)
    year = Column(Integer, primary_key=True)
    value = Column(Float, nullable=False)
    captured_on = Column(Date, nullable=False)


class ClimatOniSeries(Base):
    """Un indice El Niño de la NOAA, `roni` (officiel) ou `oni` (R151, lot P22).

    Écrite par `scripts/refresh_climat_oni.py`, seconde étape du job `bis`, lue
    par `/api/v1/macro/climate/oni`. `checked_on` est la colonne que lit
    `/health` : le JOUR DE LA VÉRIFICATION, jamais la dernière saison — la NOAA
    publie une saison par mois, « by the 5th of each month ».

    Table NEUVE : elle naît au `create_all` du démarrage, aucun `ALTER TABLE`.
    """

    __tablename__ = "climat_oni_series"

    index_name = Column(String, primary_key=True)  # `roni` | `oni`
    url = Column(String, nullable=False)
    seasons = Column(Integer, nullable=False)
    first_year = Column(Integer, nullable=True)
    first_season = Column(String, nullable=True)
    last_year = Column(Integer, nullable=True)
    last_season = Column(String, nullable=True)
    checked_on = Column(Date, nullable=False)


class ClimatOni(Base):
    """Une saison d'un indice El Niño : anomalie en °C, moyenne de trois mois.

    Ajout ou mise à jour, jamais de suppression. `captured_on` est le jour où
    la valeur est arrivée ou a changé : la NOAA révise les saisons récentes
    (ERSST), et la série se relit ainsi « telle que connue ». `total` (°C
    absolus) n'est publié que par le fichier ONI.
    """

    __tablename__ = "climat_oni"

    index_name = Column(String, primary_key=True)
    year = Column(Integer, primary_key=True)
    season = Column(String, primary_key=True)  # `DJF` … `NDJ`
    anomaly = Column(Float, nullable=False)
    total = Column(Float, nullable=True)
    captured_on = Column(Date, nullable=False)


class FaoFoodPriceSeries(Base):
    """Une série de l'indice FAO des prix alimentaires : `food` ou un groupe (R152).

    Écrite par `scripts/refresh_fao_food_prices.py`, troisième étape du job
    `bis`, lue par `/api/v1/macro/commodities/fao-food-prices`. `checked_on`
    est la colonne que lit `/health` : le JOUR DE LA VÉRIFICATION, jamais le
    dernier mois — la FAO publie un mois par mois.

    Table NEUVE : elle naît au `create_all` du démarrage, aucun `ALTER TABLE`.
    """

    __tablename__ = "fao_food_price_series"

    series = Column(String, primary_key=True)  # `food` | `meat` | … | `sugar`
    url = Column(String, nullable=False)
    months = Column(Integer, nullable=False)
    first_month = Column(String, nullable=True)  # `AAAA-MM`
    last_month = Column(String, nullable=True)
    checked_on = Column(Date, nullable=False)


class FaoFoodPrice(Base):
    """Un millésime d'un mois d'une série : la valeur telle que connue depuis `captured_on`.

    Ajout seulement, jamais de mise à jour ni de suppression : la FAO révise
    ses mois récents, une valeur changée ENTRE comme une ligne neuve datée du
    jour du chargement, l'ancienne reste. La série se relit ainsi « telle que
    connue à la date X » (le millésime le plus récent dont `captured_on` <= X).
    """

    __tablename__ = "fao_food_price"

    series = Column(String, primary_key=True)
    month = Column(String, primary_key=True)  # `AAAA-MM`
    captured_on = Column(Date, primary_key=True)
    value = Column(Float, nullable=False)


class FaostatProductionFile(Base):
    """L'archive FAOSTAT « Production : cultures et élevage » telle que lue (R154).

    Une ligne, `dataset = "QCL"`. Écrite par `scripts/refresh_faostat_production.py`,
    quatrième étape du job `bis`. `checked_on` est la colonne que lit
    `/health` : le JOUR DE LA VÉRIFICATION (un `HEAD` quotidien), jamais la
    dernière année — la FAO republie l'archive quelques fois par an.
    `etag` décide s'il faut retélécharger les 34,5 Mo (mesure du 2027-01-02).

    Table NEUVE : elle naît au `create_all` du démarrage, aucun `ALTER TABLE`.
    """

    __tablename__ = "faostat_production_file"

    dataset = Column(String, primary_key=True)
    url = Column(String, nullable=False)
    etag = Column(String, nullable=True)
    last_modified = Column(String, nullable=True)  # en-tête HTTP tel que servi
    archive_bytes = Column(BigInteger, nullable=True)
    rows_read = Column(Integer, nullable=False)
    first_year = Column(Integer, nullable=False)
    last_year = Column(Integer, nullable=False)
    # JSON compact en texte : `{"A": "Official value", …}`, lu dans l'archive.
    flags = Column(Text, nullable=False)
    loaded_on = Column(Date, nullable=False)
    checked_on = Column(Date, nullable=False)


class FaostatProduction(Base):
    """Une valeur du panel FAOSTAT : culture, zone, année, tonnes et drapeau (R154).

    Le panel (huit cultures, dix premiers pays de la dernière année et le
    monde) est REMPLACÉ en entier à chaque nouvelle archive : le classement
    change avec elle. Une valeur vide à la source n'a pas de ligne (jamais 0).
    """

    __tablename__ = "faostat_production"

    crop = Column(String, primary_key=True)  # clé servie : `riz`, `ble`, …
    area_code = Column(Integer, primary_key=True)  # code FAOSTAT de la zone
    year = Column(Integer, primary_key=True)
    area = Column(String, nullable=False)
    tonnes = Column(Float, nullable=False)
    flag = Column(String, nullable=False)  # `A` | `E` | `I` | `X` …


class UsgsMcsEdition(Base):
    """Une édition des « Mineral Commodity Summaries » de l'USGS (R162, lot P22).

    Écrite par `scripts/refresh_usgs_minerals.py`, troisième étape du job
    `worldbank_wdi`, lue par `/api/v1/macro/commodities/usgs-minerals`.
    `checked_on` est la colonne que lit `/health` : le JOUR DE LA
    VÉRIFICATION, jamais l'édition (une par an, la 2026 publiée le 2026-02-06).

    Table NEUVE : elle naît au `create_all` du démarrage, aucun `ALTER TABLE`.
    """

    __tablename__ = "usgs_mcs_editions"

    edition = Column(Integer, primary_key=True)  # 2026 pour `MCS2026_…`
    item_id = Column(String, nullable=False)  # fiche ScienceBase
    doi = Column(String, nullable=True)
    published_on = Column(Date, nullable=True)  # date que la fiche se donne
    rights = Column(Text, nullable=False)  # phrase de licence, recopiée
    file_name = Column(String, nullable=False)
    file_url = Column(String, nullable=False)
    sha256 = Column(String, nullable=False)
    file_bytes = Column(BigInteger, nullable=False)
    rows_read = Column(Integer, nullable=False)
    loaded_on = Column(Date, nullable=False)
    checked_on = Column(Date, nullable=False)


class UsgsMcsValue(Base):
    """Une case mondiale d'une édition : produit, pays, statistique, année (R162).

    Une édition ne remplace jamais une autre : la clé porte l'édition, la
    production 2025 « estimée » de 2026 et sa révision de 2027 coexistent.
    `value` est `null` pour une case non numérique, avec `absent_reason`
    (`W` retenu, `NA`, tiret, borne basse `>…` dans `lower_bound`) : jamais 0.
    """

    __tablename__ = "usgs_mcs_values"

    edition = Column(Integer, primary_key=True)
    commodity = Column(String, primary_key=True)  # clé servie : `cuivre`, `or`…
    country = Column(String, primary_key=True)  # nom USGS, agrégats compris
    statistic = Column(String, primary_key=True)  # `Production`, `Reserves`, `Capacity`
    detail = Column(String, primary_key=True)  # `Mine production`, `Reserves`…
    year = Column(Integer, primary_key=True)
    unit = Column(String, nullable=False)
    raw = Column(String, nullable=False)  # la case telle que publiée
    value = Column(Float, nullable=True)
    absent_reason = Column(String, nullable=True)
    lower_bound = Column(Float, nullable=True)
    notes = Column(Text, nullable=True)
    is_aggregate = Column(Boolean, nullable=False)
    captured_on = Column(Date, nullable=False)


class FuturesCurveClose(Base):
    """La clôture d'un contrat à terme DATÉ à une séance (R171, lot P22).

    Écrite par `scripts/refresh_futures_curve.py`, seconde étape du job
    `valuation_multiples`, lue par `/api/v1/markets/commodities/{symbol}/curve`.
    Yahoo ne garde pas les contrats échus (R160) : cette table est la seule
    mémoire de la courbe passée, et ne se reconstruit pas.

    Clé (séance, contrat) : un passage relit les cinq dernières séances et les
    remplace à l'identique, jamais de suppression. Une séance sans clôture n'a
    pas de ligne — aucune valeur reprise de la veille, aucune interpolée.
    `captured_on` est le jour de la dernière LECTURE : la colonne de `/health`.

    Table NEUVE : elle naît au `create_all` du démarrage, aucun `ALTER TABLE`.
    """

    __tablename__ = "futures_curve_closes"

    session_date = Column(Date, primary_key=True)
    contract = Column(String, primary_key=True)  # `CLF27.NYM`
    commodity = Column(String, nullable=False, index=True)  # `CL=F`
    delivery_month = Column(String, nullable=False)  # `2027-01`
    close = Column(Float, nullable=False)
    captured_on = Column(Date, nullable=False)
