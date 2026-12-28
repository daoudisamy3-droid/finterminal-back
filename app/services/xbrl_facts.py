"""Extraction de séries annuelles depuis les companyfacts XBRL de la SEC.

Logique PURE stdlib : chaînage de tags, déduplication, filtre de période,
garde-fou d'unités et de devise. Aucun réseau — le fetch vit dans
`app/services/edgar.py`.

Remplace le XBRL brut que `/fundamentals/long` servait tel quel (3,5 Mo sur
EOG) par des séries exploitables (~30 Ko).

Profondeur réelle
-----------------
XBRL n'est obligatoire que depuis 2009 ; les premières années n'existent que
comme comparatifs dans les premiers dépôts. Le plafond mesuré est **2006-2025**,
soit une vingtaine d'exercices. Jamais 30 ans.

Le champ `fy` est un piège
--------------------------
Il porte l'exercice **du dépôt**, pas de la donnée : la première ligne d'Apple
couvre 2006-10-01 → 2007-09-29 et porte `"fy": 2009`, parce qu'elle figurait en
comparatif dans le 10-K FY2009. L'année est donc dérivée de `end`.

Filtrer sur `form == "10-K"` ne suffit pas non plus : un 10-K contient aussi
des faits trimestriels (208 lignes ~90 j chez Apple). Pour un flux, c'est la
DURÉE qui tranche (350-400 j) ; pour un instantané, l'absence de `start`.

Deux niveaux de choix, à ne pas confondre
----------------------------------------
1. **Dédup INTRA-tag, par `filed` le plus récent.** Chaque 10-K republie trois
   ans de comparatifs, et les valeurs changent en cas de retraitement : le
   résultat net Apple FY2009 est passé de 5 704 M$ (déposé 2009-10-27) à
   8 235 M$ (déposé 2010-01-25), soit **+44 %**. Prendre la première valeur, ou
   un `max`, sert un chiffre faux.

2. **Coalesce INTER-tags, par PRIORITÉ SÉMANTIQUE.** Mesuré sur un panel de 12
   émetteurs : 676 cas où deux tags d'une même chaîne déclarent la même année
   dans le même dépôt avec des valeurs différentes. Ce ne sont pas des
   retraitements mais des concepts distincts —
   `LongTermDebtNoncurrent` 85,75 Md$ contre `LongTermDebt` 96,66 Md$ chez Apple
   en 2024 (+12,7 %), ou les 80,6 M$ de `PaymentsForCapitalImprovements` contre
   254,4 M$ de `PaymentsToAcquireRealEstate` chez Prologis (×3,2). Trancher par
   `filed` ferait dépendre le chiffre servi de l'ordre d'itération d'un dict.
   L'ordre des chaînes ci-dessous est donc une hiérarchie de sens — le total
   explicite avant ses composantes — et le premier tag qui couvre une année
   gagne.

`tag_used` et `taxonomy` sont exposés par point : le chaînage doit rester
auditable, on voit à quelle année la SEC — ou l'émetteur — a changé de tag.

Deux taxonomies : `us-gaap` et `ifrs-full`
------------------------------------------
Les émetteurs privés étrangers (20-F, 40-F) déposent en `ifrs-full`. Chaque
concept porte donc DEUX chaînes, une par taxonomie, mesurées séparément
(`docs/phase0/xbrl-ifrs-concepts.md`).

- **La taxonomie principale** est celle qui porte le plus de faits dans le
  DERNIER rapport annuel, pas la simple présence d'une clé. BHP dépose 56 tags
  `us-gaap` (des annexes pétrolières) à côté de 326 tags `ifrs-full` : le test
  de présence la classait `us-gaap` et servait quatorze séries vides.
- **Les émetteurs qui ont changé de référentiel** (Toyota 2007-2020 en us-gaap
  puis IFRS, Sony, Honda, Vale, Itaú) gardent leur profondeur : la chaîne de la
  taxonomie principale passe d'abord, celle de l'autre complète les années
  qu'elle ne couvre pas. Sur une année déclarée dans les deux (l'exercice de
  transition), la principale gagne — même règle de priorité qu'entre tags.

Une devise par réponse, jamais deux
-----------------------------------
Les faits IFRS sont en USD, EUR, GBP, JPY, DKK, CAD… et un même dépôt peut
porter la même ligne dans deux devises : Toyota déclare ses chiffres en JPY
**et** une traduction de commodité en USD, TSMC en TWD et en USD. L'ancien
filtre `USD` aurait servi ces traductions — un seul taux de change appliqué à
toute la colonne d'un exercice.

La devise servie est la **devise de présentation** : la plus fréquente dans le
dernier rapport annuel original. Tout fait monétaire dans une autre devise est
écarté et compté dans `coverage.currency_mismatched`, les devises rencontrées
sont nommées dans `coverage.other_currencies`. Un émetteur qui a changé de
devise de présentation (Diageo GBP → USD, argenx EUR → USD) ne garde donc que
les exercices publiés — ou retraités — dans la devise actuelle.
"""

from __future__ import annotations

import logging
import math
import re
from collections import Counter
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from functools import lru_cache
from typing import Any

logger = logging.getLogger(__name__)

DURATION = "duration"
INSTANT = "instant"

USGAAP = "us-gaap"
IFRS = "ifrs-full"

# Taxonomies dont on sait extraire les concepts, dans l'ordre de départage
# quand la taxonomie principale est indécidable.
SUPPORTED_TAXONOMIES: tuple[str, ...] = (USGAAP, IFRS)

# Natures d'un concept : l'unité attendue en découle, une fois la devise connue.
MONETARY = "monetary"      # → la devise de présentation ("USD", "EUR"…)
SHARES = "shares"          # → "shares"
PER_SHARE = "per_share"    # → "{devise}/shares"

_CURRENCY_RE = re.compile(r"^[A-Z]{3}$")
_PER_SHARE_RE = re.compile(r"^([A-Z]{3})/shares$")

# Bornes de durée d'un exercice annuel. Les exercices décalés (52/53 semaines
# chez Apple) tombent dedans, les semestres et trimestres non.
_ANNUAL_MIN_DAYS = 350
_ANNUAL_MAX_DAYS = 400


@dataclass(frozen=True)
class Concept:
    """Un concept servi : sa nature, son type de période, une chaîne par taxonomie.

    Chaque chaîne est ordonnée par PRIORITÉ SÉMANTIQUE. Une chaîne vide dit
    que le concept n'a pas d'équivalent retenu dans cette taxonomie.
    """

    kind: str
    period_type: str
    usgaap: tuple[str, ...]
    ifrs: tuple[str, ...] = ()

    def chain(self, taxonomy: str) -> tuple[str, ...]:
        if taxonomy == USGAAP:
            return self.usgaap
        if taxonomy == IFRS:
            return self.ifrs
        return ()


# Ces chaînes vivent ici en constantes plutôt que de s'appuyer sur la
# standardisation d'edgartools : son mapping `Revenue` exclut délibérément
# `RevenueFromContractWithCustomer*`, rangés sous une clé séparée. C'est correct
# pour rendre un état financier, mais ça coupe la série d'Apple en 2019. Il n'a
# par ailleurs aucune entrée pour le flux de trésorerie, le capex ni les fonds
# propres.
#
# Les chaînes IFRS et les 16 postes ajoutés en v4 sont MESURÉS : panel de 42
# émetteurs US et 43 émetteurs IFRS, conflits inter-tags recomptés sur les
# 7 007 émetteurs du bulk — `docs/phase0/xbrl-ifrs-concepts.md`.
CONCEPTS: dict[str, Concept] = {
    # ------------------------------------------------------------------
    # Les 14 concepts historiques
    # ------------------------------------------------------------------
    "revenues": Concept(MONETARY, DURATION, (
        "Revenues",
        "SalesRevenueNet",
        "OperatingRevenue",
        # D237 : AVANT les deux tags de contrats clients, et c'est mesure.
        # `RevenuesNetOfInterestExpense` est le total des revenus NET des
        # charges d'interets, donc un SUR-ENSEMBLE du revenu des contrats
        # chez un emetteur a interets : sur 21 exercices ou les deux tags
        # coexistent, NIR >= contrats **21 fois sur 21, zero exception**.
        # En queue de chaine, AXP sortait a 41,3 Md$ en 2025 pour 72,2 Md$
        # publies (+74,9 %) et SOFI a 619 M$ pour 3 613 M$ (+483,4 %).
        # Rejoue sur 260 points : **17 changent, tous AXP et SOFI** ; COF,
        # ALLY, BFH, JPM, BAC, C, WFC, GS, MS et les non-financiers sont
        # IDENTIQUES. `docs/phase0/revenus-interets.md`.
        "RevenuesNetOfInterestExpense",
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        "RevenueFromContractWithCustomerIncludingAssessedTax",
    ), (
        # Le total du compte de résultat avant le sous-total IFRS 15 : RIO
        # 2024, 53 658 M$ contre 54 202 M$.
        "Revenue",
        "RevenueFromContractsWithCustomers",
    )),
    # Part du groupe d'abord, résultat consolidé (minoritaires compris) en
    # repli — même hiérarchie dans les deux taxonomies. RIO 2021 : 21 115 M$
    # contre 22 597 M$.
    # D226-2 : en dernier rang, le résultat revenant aux actionnaires ordinaires.
    # Booking ne dépose plus NetIncomeLoss depuis 2015 (5 404 M$ en 2025 sous
    # cette balise), Trupanion depuis 2014, Wisconsin Electric depuis 2018 :
    # 143 déposants sur 20 609 (bulk SEC du 23/11/2026), 4 encore vivants
    # (`docs/phase0/resultat-net-repli.json`). Cette balise est NETTE des
    # dividendes préférentiels : elle ne vient qu'en repli, jamais devant, et
    # `tag_used` la nomme.
    "net_income": Concept(MONETARY, DURATION,
        ("NetIncomeLoss", "ProfitLoss", "NetIncomeLossAvailableToCommonStockholdersBasic"),
        ("ProfitLossAttributableToOwnersOfParent", "ProfitLoss"),
    ),
    "assets": Concept(MONETARY, INSTANT, ("Assets",), ("Assets",)),
    # Absent chez EOG et KO : tous les émetteurs ne taguent pas le total des
    # passifs (ni TTE, SNY, BUD, VOD, BTI, SU en IFRS). Série vide +
    # missing_concepts, jamais un total reconstitué ICI : le reconstruit (D33)
    # est servi à part, dans `liabilities_reconstructed`.
    "liabilities": Concept(MONETARY, INSTANT, ("Liabilities",), ("Liabilities",)),
    "stockholders_equity": Concept(MONETARY, INSTANT, (
        "StockholdersEquity",
        "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest",
    ), (
        "EquityAttributableToOwnersOfParent",
        "Equity",
    )),
    "cash_and_equivalents": Concept(MONETARY, INSTANT, (
        "CashAndCashEquivalentsAtCarryingValue",
        "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents",
        "CashAndDueFromBanks",  # banques
    ), ("CashAndCashEquivalents",)),
    "shares_outstanding_basic": Concept(SHARES, DURATION, (
        "WeightedAverageNumberOfSharesOutstandingBasic",
        "WeightedAverageNumberOfShareOutstandingBasicAndDiluted",
    ), ("WeightedAverageShares",)),
    # Pas de repli sur le résultat AVANT IMPÔT : il donnerait 12/12 de
    # couverture au prix d'un chiffre voisin mais faux (Apple 2012 : 55 241 M$
    # d'opérationnel contre 55 763 M$ d'avant-impôt). Les banques n'ont pas de
    # résultat opérationnel au sens GAAP — null honnête.
    "operating_income": Concept(MONETARY, DURATION,
        ("OperatingIncomeLoss",),
        ("ProfitLossFromOperatingActivities",),
    ),
    # 4 émetteurs sur 12 seulement : financières, REIT et énergie ne publient
    # pas de marge brute (21 sur 43 en IFRS). Conservé là où il existe.
    "gross_profit": Concept(MONETARY, DURATION, ("GrossProfit",), ("GrossProfit",)),
    "operating_cash_flow": Concept(MONETARY, DURATION, (
        "NetCashProvidedByUsedInOperatingActivities",
        "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations",
    ), (
        "CashFlowsFromUsedInOperatingActivities",
        "CashFlowsFromUsedInOperatingActivitiesContinuingOperations",
    )),
    # Pas de tags REIT (`PaymentsForCapitalImprovements`,
    # `PaymentsToAcquireRealEstate`) : entretien et acquisitions sont deux
    # notions différentes, les mélanger donnait un facteur 3,2 sur Prologis.
    #
    # `PaymentsToAcquireOilAndGasPropertyAndEquipment` passe DEVANT
    # `PaymentsToAcquireOilAndGasProperty` : « property AND equipment » est
    # l'englobant, « property » sa composante d'acquisition de gisements. Le
    # défaut mesuré sur EOG : 269 M$ d'acquisitions servis en 2025 au lieu de
    # 6 115 M$ d'investissement, un flux de trésorerie libre **2,7 fois trop
    # haut**. Le sens de l'inclusion est mesuré sur le bulk et pas supposé :
    # sur les 15 émetteurs qui taguent les deux, l'englobant est plus grand 29
    # fois, plus petit 17 fois, égal 10 fois — un rapport médian de 1,00, soit
    # la signature d'un total et de sa composante confondus la plupart du temps
    # et disjoints quand l'émetteur achète des gisements. Il reste DERRIÈRE
    # `PaymentsToAcquireProductiveAssets`, mesuré plus large (62 contre 8).
    #
    # Les autres variantes sectorielles sont recensées sur le bulk et
    # ÉCARTÉES, chacune parce qu'elle est une composante ou une autre notion —
    # `docs/phase0/xbrl-concepts-v7.md` §2 porte le classement complet :
    # `PaymentsToExploreAndDevelopOilAndGasProperties` (exploration et
    # développement, disjoint de l'acquisition, 3,56× le tag d'acquisition),
    # `PaymentsToAcquireOilAndGasEquipment`, `PaymentsToAcquireMiningAssets`
    # et `PaymentsToAcquireMineralRights` (minier, 0,25× et 0,56× le tag
    # corporel), `PaymentsToAcquireMachineryAndEquipment` et
    # `…OtherPropertyPlantAndEquipment` (composantes nommées),
    # `PaymentsToAcquireWaterAndWasteWaterSystems` (services publics, 0,13×),
    # `PaymentsForFlightEquipment` (transport, 0,78×),
    # `PaymentsToAcquireEquipmentOnLease` (flotte louée à des tiers),
    # `PaymentsToDevelopSoftware` / `PaymentsForSoftware` (incorporels).
    #
    # IFRS : le tag large (corporelles + incorporelles + immeubles de
    # placement) est l'analogue exact de `PaymentsToAcquireProductiveAssets`,
    # déjà en repli côté us-gaap — et c'est l'UNIQUE ligne de capex de RIO,
    # SAP, BP, Nokia. Il reste derrière le tag corporel : Equinor 2019,
    # 10 204 M$ contre 14 782 M$.
    "capex": Concept(MONETARY, DURATION, (
        "PaymentsToAcquirePropertyPlantAndEquipment",
        "PaymentsToAcquireProductiveAssets",
        "PaymentsToAcquireOilAndGasPropertyAndEquipment",  # énergie, englobant
        "PaymentsToAcquireOilAndGasProperty",  # énergie, acquisitions seules
    ), (
        "PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities",
        "PurchaseOfPropertyPlantAndEquipmentIntangibleAssetsOtherThanGoodwillInvestmentPropertyAndOtherNoncurrentAssets",
    )),
    # IFRS : `LongtermBorrowings` est, chez les déposants, la part NON
    # COURANTE — mesuré, LT + emprunts courants = `Borrowings` sur la
    # majorité des exercices chez 18 émetteurs sur les 24 qui portent les
    # deux (RIO 2023 : 12 177 + 824 = 13 001 M$). `Borrowings` n'est PAS en repli : c'est le total, courant
    # compris, emprunts à court terme compris — plus large que
    # `LongTermDebt`.
    # `LongTermDebt` cède ensuite la place à la balise avec locations quand
    # celle-ci est la ligne du bilan : `_check_long_term_debt` (D224).
    "long_term_debt": Concept(MONETARY, INSTANT, (
        "LongTermDebtNoncurrent",
        "LongTermDebt",
        "LongTermDebtAndCapitalLeaseObligations",
        "LongTermBorrowings",
    ), (
        "NoncurrentPortionOfNoncurrentBorrowings",
        "LongtermBorrowings",
    )),
    # Actif et passif courants : ajoutés pour le `current_ratio` du screener
    # bulk, et servis du même coup par `/fundamentals/long`.
    #
    # Couverture mesurée sur 200 émetteurs du bulk : **60,5 % chacun, et
    # exactement le même ensemble d'émetteurs**. L'absence est SÉMANTIQUE, pas
    # accidentelle : banques, assureurs et sociétés d'investissement publient
    # un bilan NON CLASSÉ, où la distinction courant / non courant n'existe
    # pas (en IFRS : HSBC, Barclays, TD, RY, Santander, ING, BBVA, BMO, Itaú).
    # Il n'y a donc rien à reconstituer — série vide, `missing_concepts`, et
    # `current_ratio` à null chez eux. Ne pas chaîner de tags de repli ici :
    # additionner des sous-postes donnerait un total qui n'est pas celui que
    # l'émetteur a choisi de ne pas publier.
    "assets_current": Concept(MONETARY, INSTANT, ("AssetsCurrent",), ("CurrentAssets",)),
    "liabilities_current": Concept(
        MONETARY, INSTANT, ("LiabilitiesCurrent",), ("CurrentLiabilities",)
    ),
    # ------------------------------------------------------------------
    # v4 — les postes du DCF et des ratios de solidité
    # ------------------------------------------------------------------
    # Charge d'intérêts TOTALE. `InterestExpenseNonoperating` est son
    # successeur dans la taxonomie 2023+. Écartés :
    # - `InterestExpenseDebt`, composante — et pas toujours plus petite : EOG
    #   2010, 205,9 M$ bruts contre 129,6 M$ nets des intérêts capitalisés ;
    #   WMT, PGR, CVX n'ont qu'elle et sortent donc à null ;
    # - IFRS `FinanceCosts`, plus large (intérêts locatifs, désactualisation,
    #   pertes de change) : SAP 2025, 1 377 M€ contre 492 M€ d'intérêts.
    #   C'est la seule ligne de RIO, qui sort donc à null — assumé.
    # Chez une banque, le chiffre est la charge d'intérêts sur DÉPÔTS : le
    # tag est le même, le sens économique ne l'est pas.
    "interest_expense": Concept(MONETARY, DURATION, (
        "InterestExpense",
        "InterestExpenseNonoperating",
        "InterestAndDebtExpense",
    ), ("InterestExpense",)),
    "income_tax": Concept(MONETARY, DURATION, (
        "IncomeTaxExpenseBenefit",
        "IncomeTaxExpenseBenefitContinuingOperations",
    ), ("IncomeTaxExpenseContinuingOperations",)),
    # Nécessaire au taux d'impôt effectif. Le premier tag inclut les
    # sociétés mises en équivalence, le second les exclut : BRK 2017,
    # 23 838 M$ contre 20 824 M$ — priorité au total.
    "pretax_income": Concept(MONETARY, DURATION, (
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments",
    ), ("ProfitLossBeforeTax",)),
    # Le concept le plus piégé du lot. Les trois tags retenus incluent, par
    # définition, l'amortissement des incorporels ; `Depreciation` seul non
    # (37 657 conflits sur le bulk où il est plus petit que DDA) — écarté.
    # Mais l'USAGE varie : Apple 2015-2017 tague la ligne du tableau de flux
    # (11 257 M$) en `…AccretionNet` et une annexe corporelle (9 200 M$) en
    # `DepreciationDepletionAndAmortization`. Aucun ordre n'a raison partout
    # (bulk : DAAN > DDA 1 452 fois, < 586 fois) ; DDA passe en tête parce
    # qu'il est le plus adopté (3 574 émetteurs contre 480) et que Apple
    # l'utilise pour la ligne de flux depuis 2018. `tag_used` dit lequel.
    # IFRS : les variantes « et dépréciations » sont écartées — RIO 2016,
    # −5 466 M$ contre 4 794 M$ d'amortissements.
    "depreciation_amortization": Concept(MONETARY, DURATION, (
        "DepreciationDepletionAndAmortization",
        "DepreciationAmortizationAndAccretionNet",
        "DepreciationAndAmortization",
    ), (
        "DepreciationAndAmortisationExpense",
        "AdjustmentsForDepreciationAndAmortisationExpense",
    )),
    # La réintégration du tableau de flux d'abord, la charge ensuite : la
    # seconde peut être nette de la part capitalisée (EOG 2010, 107,4 M$
    # contre 41 M$). WMT, CAT, T, GE, AIG n'ont que la charge.
    "share_based_compensation": Concept(MONETARY, DURATION, (
        "ShareBasedCompensation",
        "AllocatedShareBasedCompensationExpense",
    ), (
        "AdjustmentsForSharebasedPayments",
        "ExpenseFromSharebasedPaymentTransactionsWithEmployees",
    )),
    # Dette courante : TROIS concepts, jamais additionnés ici. Le total
    # (`debt_current`) n'est publié que par 15 émetteurs US sur 42 ; ses deux
    # composantes vivent à part. Un consommateur qui veut une dette nette
    # prend le total s'il existe, sinon la somme des composantes présentes —
    # en lisant `tag_used`.
    "debt_current": Concept(MONETARY, INSTANT,
        ("DebtCurrent",),
        ("CurrentBorrowingsAndCurrentPortionOfNoncurrentBorrowings",),
    ),
    "long_term_debt_current": Concept(MONETARY, INSTANT, (
        "LongTermDebtCurrent",
        "LongTermDebtAndCapitalLeaseObligationsCurrent",
    ), ("CurrentPortionOfLongtermBorrowings",)),
    # `CommercialPaper` n'est PAS en repli : c'est une composante (GS 2010,
    # 1,3 Md$ contre 72,4 Md$ d'emprunts courts), partielle chez PFE qui
    # tague aussi `OtherShortTermBorrowings`. Apple, HD et Realty Income, dont
    # c'est l'unique ligne, sortent à null.
    # IFRS : `ShorttermBorrowings` est ambigu selon l'émetteur — RIO y met
    # TOUS ses emprunts courants (LT + ST = total), Eni seulement la part hors
    # échéances du long terme (LT + ST + CP = total).
    "short_term_borrowings": Concept(MONETARY, INSTANT,
        ("ShortTermBorrowings",),
        ("ShorttermBorrowings",),
    ),
    "shares_outstanding_diluted": Concept(SHARES, DURATION, (
        "WeightedAverageNumberOfDilutedSharesOutstanding",
        "WeightedAverageNumberOfShareOutstandingBasicAndDiluted",
    ), ("AdjustedWeightedAverageShares",)),
    # Unité `{devise}/shares`. En IFRS, le BPA est par ACTION ORDINAIRE,
    # jamais par ADR : un ADR de BP vaut six actions.
    "eps_diluted": Concept(PER_SHARE, DURATION, (
        "EarningsPerShareDiluted",
        "EarningsPerShareBasicAndDiluted",
    ), (
        "DilutedEarningsLossPerShare",
        "BasicAndDilutedEarningsLossPerShare",
    )),
    # Total avant composantes. Aucun conflit mesuré côté us-gaap : les trois
    # tags ne cohabitent pas dans un même dépôt. IFRS : Equinor tague sous
    # « part du groupe » un montant (269 M$) sans rapport avec ses
    # dividendes versés (4 791 M$) — le total passe devant.
    "dividends_paid": Concept(MONETARY, DURATION, (
        "PaymentsOfDividends",
        "PaymentsOfDividendsCommonStock",
        "PaymentsOfOrdinaryDividends",
    ), (
        "DividendsPaidClassifiedAsFinancingActivities",
        "DividendsPaid",
        "DividendsPaidToEquityHoldersOfParentClassifiedAsFinancingActivities",
    )),
    # IFRS : le total rachats + remboursements avant les seules actions
    # propres — BHP 2019, 5 220 M$ (rachat hors marché) contre 188 M$.
    "share_repurchases": Concept(MONETARY, DURATION, (
        "PaymentsForRepurchaseOfEquity",
        "PaymentsForRepurchaseOfCommonStock",
    ), (
        "PaymentsToAcquireOrRedeemEntitysShares",
        "PurchaseOfTreasuryShares",
    )),
    # Produit de l'ÉMISSION d'actions, côté TRÉSORERIE. Ajouté pour le
    # rachat NET de `/shareholder-returns` : rachats bruts − émissions est le
    # flux de trésorerie réellement rendu aux actionnaires, et les deux
    # termes viennent de la même section du tableau de flux.
    #
    # Mesuré sur un panel de 50 émetteurs (30 US, 20 déposants 20-F) —
    # `docs/phase0/relative-valuation.md`. Trois voisins ÉCARTÉS, chacun sur
    # une mesure, et aucun n'est un repli acceptable :
    #
    # - `ProceedsFromStockOptionsExercised` (17/50, plus répandu que le
    #   total !) est une COMPOSANTE : les seules levées d'options, sans les
    #   plans d'achat salariés ni les émissions de marché. Même famille que
    #   `CommercialPaper` sous la dette courante.
    # - `StockIssuedDuringPeriodValueNewIssues` (11/50) n'est pas un flux de
    #   trésorerie mais une valeur de l'état de variation des capitaux
    #   propres : une action remise en paiement d'une acquisition y figure
    #   pour sa valeur et n'encaisse rien. Deux bases de mesure.
    # - `ProceedsFromIssuanceOfCommonStockNetOfIssuanceCosts` : net des
    #   frais, donc pas la même grandeur que le brut.
    #
    # Couverture du total : 16/50 en us-gaap, 3/50 en ifrs-full — soit
    # 19/50 (38 %). Absence de tag ≠ émission nulle : le consommateur sert
    # alors le rachat BRUT et le dit (`net_buybacks.basis`).
    "share_issuance_proceeds": Concept(MONETARY, DURATION,
        ("ProceedsFromIssuanceOfCommonStock",),
        ("ProceedsFromIssuingShares",),
    ),
    # Hors R&D en cours ACQUISE d'abord, quand l'émetteur la distingue. JNJ
    # tague sa R&D courante (14 665 M$ en 2025) sous `…Excluding…` et met
    # sous `ResearchAndDevelopmentExpense` des montants de 0 à 1,8 Md$ qui
    # n'en sont qu'une fraction. Sur le bulk, 48 émetteurs portent les deux
    # en conflit ; l'ordre inverse aurait servi le chiffre de JNJ faux d'un
    # facteur 10 à 100. La variante « logiciels » est un sous-ensemble,
    # écartée.
    "research_and_development": Concept(MONETARY, DURATION, (
        "ResearchAndDevelopmentExpenseExcludingAcquiredInProcessCost",
        "ResearchAndDevelopmentExpense",
    ), ("ResearchAndDevelopmentExpense",)),
    "goodwill": Concept(MONETARY, INSTANT, ("Goodwill",), ("Goodwill",)),
    # `InventoryGross` écarté : avant provisions (LLY 2012, 2 826 M$ contre
    # 2 644 M$ nets).
    "inventory": Concept(MONETARY, INSTANT, ("InventoryNet",), ("Inventories",)),
    # Créances CLIENTS. Écartés parce que plus larges : `ReceivablesNetCurrent`
    # (GE 2016, 42,3 Md$ contre 24,1 Md$ de créances clients) — WMT, DIS et
    # COST sortent donc à null — et IFRS `TradeAndOtherCurrentReceivables`
    # (RIO 2016, 3 460 M$ contre 2 283 M$). Et
    # `AccountsNotesAndLoansReceivableNetCurrent`, seule ligne de BSX : égal au
    # tag servi dans 18,8 % des 575 couples communs, et dans 55,8 % même quand
    # il vaut brut moins provision (`docs/phase0/creances-actions-bsx.md`).
    "accounts_receivable": Concept(MONETARY, INSTANT,
        ("AccountsReceivableNetCurrent",),
        ("CurrentTradeReceivables", "TradeReceivables"),
    ),
    # Dettes FOURNISSEURS — la ressource du besoin en fonds de roulement, en
    # face des deux emplois déjà servis (`accounts_receivable`, `inventory`).
    # Son absence était la cause NOMMÉE du ΔBFR nul de `/dcf`.
    #
    # Les deux chaînes sont le MIROIR EXACT de celle des créances, et ce n'est
    # pas une coquetterie : un ΔBFR qui soustrairait des « dettes fournisseurs
    # et autres » à des « créances clients » mélangerait deux bases de mesure
    # dans une même différence, et le résultat ressemblerait trait pour trait à
    # un ΔBFR juste. Mesuré sur les 5 739 émetteurs us-gaap et 585 ifrs-full du
    # bulk qui portent une devise de présentation :
    #
    # - `AccountsPayableCurrent` (3 929 émetteurs) puis, en repli, sa variante
    #   explicitement commerciale `AccountsPayableTradeCurrent` (525), mesurée
    #   plus étroite (526 exercices contre 85, rapport médian 0,790) — total
    #   avant composante, comme partout.
    # - `TradeAndOtherCurrentPayablesToTradeSuppliers` (312) puis
    #   `TradeAndOtherPayablesToTradeSuppliers` (161, rapport médian 1,000),
    #   exactement `CurrentTradeReceivables` puis `TradeReceivables`.
    #
    # ÉCARTÉS, chacun sur une mesure, et tous plus larges :
    # - `AccountsPayableAndAccruedLiabilitiesCurrent` (1 359 émetteurs, et 388
    #   n'ont QUE lui) : il agrège les charges à payer — rapport médian 0,463
    #   entre les dettes fournisseurs seules et lui, soit un poste **2,2 fois
    #   trop grand**. Même famille que `ReceivablesNetCurrent`, écarté côté
    #   créances. Ces 388 émetteurs sortent à null, honnêtement.
    # - `AccountsPayableAndOtherAccruedLiabilitiesCurrent` (604), même motif ;
    #   `AccountsPayableCurrentAndNoncurrent` (390) et
    #   `AccountsPayableRelatedPartiesCurrent` (510), autre périmètre.
    # - IFRS `TradeAndOtherCurrentPayables` (422, la couverture la plus large)
    #   inclut les « autres » : rapport médian 0,543 contre la variante
    #   fournisseurs, sur 1 313 exercices communs. Le prendre gagnerait 110
    #   émetteurs et casserait la symétrie avec les créances, où son homologue
    #   `TradeAndOtherCurrentReceivables` est déjà écarté (1,262× sur 1 159
    #   exercices). `TradeAndOtherPayables` : non courant compris.
    "accounts_payable": Concept(MONETARY, INSTANT,
        ("AccountsPayableCurrent", "AccountsPayableTradeCurrent"),
        (
            "TradeAndOtherCurrentPayablesToTradeSuppliers",
            "TradeAndOtherPayablesToTradeSuppliers",
        ),
    ),
    # ------------------------------------------------------------------
    # v5 — les postes des scores de qualité (`quality_scores`)
    # ------------------------------------------------------------------
    # Mesurés sur le bulk du 2026-09-16, à l'exercice de référence des
    # émetteurs à bilan classé (4 703 us-gaap, 525 ifrs-full) —
    # `docs/phase0/quality-scores.md`. UN tag par chaîne, aucun repli : chacun
    # a un voisin plus large qu'on ne veut pas servir à sa place.
    #
    # Bénéfices non distribués (Altman X2). 98,2 % / 82,1 %. Peut être
    # NÉGATIF (déficit accumulé) : c'est une valeur, pas une anomalie.
    "retained_earnings": Concept(MONETARY, INSTANT,
        ("RetainedEarningsAccumulatedDeficit",),
        ("RetainedEarnings",),
    ),
    # Immobilisations corporelles NETTES (Beneish AQI et DEPI). 77,7 % /
    # 81,3 %. Écarté : la variante qui inclut les droits d'utilisation des
    # contrats de location-financement, plus large (12,5 % des émetteurs,
    # qui sortent donc à null).
    "ppe_net": Concept(MONETARY, INSTANT,
        ("PropertyPlantAndEquipmentNet",),
        ("PropertyPlantAndEquipment",),
    ),
    # Frais commerciaux, généraux et administratifs (Beneish SGAI). 37,2 % /
    # 31,0 % : faible, mais sans lui l'indice de Beneish n'existe pas du tout.
    # `GeneralAndAdministrativeExpense` (56,8 %) n'est PAS un repli : c'est une
    # composante, sans les frais commerciaux.
    "sga": Concept(MONETARY, DURATION,
        ("SellingGeneralAndAdministrativeExpense",),
        ("SellingGeneralAndAdministrativeExpense",),
    ),
    # Impôt sur le résultat à payer (accruals de Sloan, méthode bilan).
    # 21,0 % / 46,5 %. Écartés, plus larges : `TaxesPayableCurrent` (toutes
    # taxes) et IFRS `CurrentTaxLiabilities`. Un émetteur qui ne le présente
    # pas à part n'a pas un impôt à payer NUL : null, jamais 0.
    "income_taxes_payable": Concept(MONETARY, INSTANT,
        ("AccruedIncomeTaxesCurrent",),
        ("CurrentTaxLiabilitiesCurrent",),
    ),
    # Actions en circulation à la CLÔTURE (capitalisation de l'Altman Z
    # d'origine), et non la moyenne pondérée de l'exercice. 74,0 % des
    # us-gaap, 30,1 % des ifrs-full. En IFRS ce sont des actions ORDINAIRES
    # (RIO, SAP, AZN ne le taguent pas hors dimension) : un émetteur 20-F
    # cote en ADR, dont le ratio n'est pas dans les companyfacts — le Z
    # d'origine ne lui est donc jamais servi (cf. `quality_scores`).
    # Actions émises moins actions propres n'est PAS un repli : égal au tag dans
    # 75,8 % des 20 300 couples communs, et un tiers des émetteurs exacts au
    # départ décrochent ensuite — BSX s'arrête donc à 2019, et la page de garde
    # ne suffit pas à la valider (94,5 % pour 95 % requis). Le tag lui-même peut
    # porter les actions ÉMISES : `_check_issued_shares` (D160).
    "shares_outstanding_end": Concept(SHARES, INSTANT,
        ("CommonStockSharesOutstanding",),
        ("NumberOfSharesOutstanding",),
    ),
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _to_float(value: Any) -> float | None:
    """Decimal en interne, float en sortie JSON."""
    if value is None:
        return None
    try:
        return float(Decimal(str(value)))
    except (InvalidOperation, ValueError, TypeError):
        return None


def _is_annual_duration(row: dict[str, Any]) -> bool:
    start = row.get("start")
    end = row.get("end")
    if not start or not end:
        return False
    try:
        span = (date.fromisoformat(end) - date.fromisoformat(start)).days
    except (ValueError, TypeError):
        return False
    return _ANNUAL_MIN_DAYS <= span <= _ANNUAL_MAX_DAYS


def _is_annual_instant(row: dict[str, Any]) -> bool:
    # Un instantané n'a pas de `start` : c'est le seul critère qui reste ici.
    #
    # Cette fonction portait aussi un `form.startswith("10-K")`, destiné à
    # écarter les quatre points trimestriels d'un 10-Q. `_is_annual_report`
    # s'en charge désormais, en amont et pour TOUS les concepts — et il le fait
    # mieux : le `startswith` excluait aussi les 20-F et 40-F, si bien que les
    # émetteurs privés étrangers et canadiens n'avaient aucune donnée de bilan
    # (actif, capitaux propres, dette, trésorerie) alors que leur compte de
    # résultat passait. Le doublon n'était pas seulement redondant, il était
    # plus restrictif que voulu.
    return not row.get("start")


def fiscal_year_ends(facts: dict[str, Any] | None) -> frozenset[str]:
    """Clôtures de l'émetteur : la fin de chacun de ses faits de DURÉE annuelle
    déposés dans un rapport annuel, toutes taxonomies supportées confondues.

    Un 10-K peut porter des bilans trimestriels : mesuré sur `MPWR`, le 10-K
    déposé le 2026-02-27 date quatre instants de 2025 (31/03, 30/06, 30/09,
    31/12) sous le même dépôt, et le premier rencontré devenait le bilan de
    l'exercice. Seule la fin d'un exercice dit quel instant en est la clôture
    (`docs/phase0/fin-exercice.md`).
    """
    ends: set[str] = set()
    all_facts = _facts_of(facts)
    for taxonomy in SUPPORTED_TAXONOMIES:
        for node in (all_facts.get(taxonomy) or {}).values():
            for rows in ((node or {}).get("units") or {}).values():
                for row in rows or ():
                    if _is_annual_report(row) and _is_annual_duration(row):
                        ends.add(str(row["end"]))
    return frozenset(ends)


# Une clôture « au samedi le plus proche du 31 décembre » tombe tantôt fin
# décembre, tantôt du 1er au 7 janvier : rangés par année civile, deux exercices
# partagent alors une année, le plus récent dépôt efface l'autre et l'année
# voisine reste vide (Snap-on 2025, Johnson & Johnson 2022). Mesuré sur toute
# l'archive de la SEC : `docs/phase0/exercice-53-semaines.md` (D226).
JANUARY_SPILL_DAYS = 7


def fiscal_year_of(end: Any) -> int | None:
    """Exercice d'une clôture : son année civile, sauf du 1er au 7 janvier, où
    c'est l'année qui vient de finir. Seule règle d'exercice des comptes : le
    chemin Yahoo et les prévisions comparées à un exercice la partagent."""
    text = str(end)
    try:
        year = int(text[:4])
    except ValueError:
        return None
    spills = text[4:8] == "-01-" and text[8:10] <= f"{JANUARY_SPILL_DAYS:02d}"
    return year - 1 if spills else year


def _off_closing(
    row: dict[str, Any], closings: frozenset[str] | None, years: set[int | None]
) -> bool:
    """Vrai si l'instant est daté hors clôture d'une année qui EN A une connue.
    Une année sans clôture connue (exercice transitoire, comparatif ancien)
    garde l'ancien choix."""
    if not closings:
        return False
    end = str(row.get("end"))
    return end not in closings and _year_of(row, closings) in years


@lru_cache(maxsize=64)
def _closes_in_early_january(closings: frozenset[str]) -> bool:
    return any(fiscal_year_of(c) != int(c[:4]) for c in closings)


def _year_of(row: dict[str, Any], closings: frozenset[str] | None) -> int | None:
    """La règle ne vaut que chez un émetteur qui clôt parfois début janvier :
    ailleurs, un instant du 1er janvier est un bilan d'ouverture et garde son
    année civile. Sans cette condition, 118 déposants bougeaient à tort ;
    exiger que l'instant soit lui-même une clôture connue perdait les bilans
    d'avant le XBRL (2009-01-03)."""
    end = str(row.get("end"))
    if not end[:4].isdigit():
        return None
    year = fiscal_year_of(end)
    if year != int(end[:4]) and not _closes_in_early_january(closings or frozenset()):
        return int(end[:4])
    return year


# Formulaires dont un fait annuel est recevable : les RAPPORTS FINANCIERS
# annuels, et eux seuls.
#
# Un fait XBRL peut venir de n'importe quel dépôt — proxy, 8-K, S-1, 10-Q — et
# la déduplication par `filed` le plus récent faisait gagner le dernier déposé,
# quelle qu'en soit la nature. C'est faux : un DEF 14A tague `NetIncomeLoss`
# dans sa table pay-vs-performance, avec ses propres conventions d'échelle.
#
# Cas mesuré, Black Diamond Therapeutics (CIK 1701541), exercice 2025 :
#
#   10-K     déposé 2026-03-16 → NetIncomeLoss =     22 367 000
#   DEF 14A  déposé 2026-04-29 → NetIncomeLoss = 22 367 000 000   (×1000)
#
# Le proxy, plus récent, l'emportait — et le ROE sortait à 19 933 % au lieu de
# 19,9 %. Mesuré sur 400 émetteurs : **1,04 % des points de série venaient d'un
# DEF 14A, touchant 100 émetteurs sur 400.**
#
# Le filtre coûte 0,15 % des couples année-concept (69 sur 46 561, 20 émetteurs
# sur 400) — des années dont un 8-K ou un S-1 était l'unique source. Perdre
# 0,15 % de données honnêtes pour supprimer des valeurs fausses chez un quart
# des émetteurs est le bon échange.
#
# Ne PAS élargir cet ensemble sans mesurer : chaque forme ajoutée rouvre la
# porte à une convention d'échelle différente. Les 6-K des émetteurs IFRS
# (jusqu'à 8 400 faits chez BMO) restent dehors pour la même raison.
ANNUAL_REPORT_FORMS: frozenset[str] = frozenset(
    {
        "10-K", "10-K/A", "10-KT", "10-KT/A",  # émetteurs domestiques
        "20-F", "20-F/A",                       # émetteurs privés étrangers
        "40-F", "40-F/A",                       # régime canadien (MJDS)
    }
)


def _is_annual_report(row: dict[str, Any]) -> bool:
    """Vrai si le fait provient d'un rapport financier annuel."""
    return str(row.get("form") or "").strip().upper() in ANNUAL_REPORT_FORMS


def _form_of(row: dict[str, Any]) -> str:
    return str(row.get("form") or "").strip().upper()


def unit_for(kind: str, currency: str | None) -> str | None:
    """Unité attendue d'un concept, une fois la devise de présentation connue."""
    if kind == SHARES:
        return "shares"
    if currency is None:
        return None
    if kind == PER_SHARE:
        return f"{currency}/shares"
    return currency


def _currency_of_unit(unit: str) -> str | None:
    """Devise portée par une unité (`EUR`, `EUR/shares`), sinon None."""
    if _CURRENCY_RE.match(unit):
        return unit
    match = _PER_SHARE_RE.match(unit)
    return match.group(1) if match else None


def _shape_of_unit(unit: str) -> str | None:
    """Nature d'une unité : montant (`EUR`), par action (`EUR/shares`), ou autre."""
    if _CURRENCY_RE.match(unit):
        return MONETARY
    if _PER_SHARE_RE.match(unit):
        return PER_SHARE
    return None


def _facts_of(facts: dict[str, Any] | None) -> dict[str, Any]:
    return ((facts or {}).get("facts") or {}) if isinstance(facts, dict) else {}


def _scan_annual_reports(
    facts: dict[str, Any] | None,
) -> tuple[tuple[str, str] | None, dict[tuple[str, str], tuple[Counter[str], Counter[str]]]]:
    """Un seul passage sur les faits des rapports annuels.

    Retourne le dernier rapport annuel ORIGINAL — sinon le dernier annuel — sous
    la forme `(filed, accn)`, et pour chaque rapport les faits comptés par
    taxonomie et les faits monétaires comptés par devise. L'original d'abord :
    un 20-F/A peut ne porter qu'une poignée de faits, et trancher devise ou
    taxonomie sur lui serait trancher sur un échantillon.

    Un seul passage parce que ce parcours s'ajoute à chaque émetteur du bulk :
    deux passages en coûtaient le double sur ~7 000 émetteurs.
    """
    counts: dict[tuple[str, str], tuple[Counter[str], Counter[str]]] = {}
    best_original: tuple[str, str] | None = None
    best_any: tuple[str, str] | None = None
    all_facts = _facts_of(facts)
    for taxonomy in SUPPORTED_TAXONOMIES:
        for node in (all_facts.get(taxonomy) or {}).values():
            for unit, rows in ((node or {}).get("units") or {}).items():
                currency = unit if _CURRENCY_RE.match(unit) else None
                for row in rows or ():
                    form = row.get("form")
                    if form not in ANNUAL_REPORT_FORMS:
                        form = _form_of(row)
                        if form not in ANNUAL_REPORT_FORMS:
                            continue
                    key = (str(row.get("filed") or ""), str(row.get("accn") or ""))
                    entry = counts.get(key)
                    if entry is None:
                        entry = counts[key] = (Counter(), Counter())
                        if best_any is None or key > best_any:
                            best_any = key
                        if not form.endswith("/A") and (
                            best_original is None or key > best_original
                        ):
                            best_original = key
                    entry[0][taxonomy] += 1
                    if currency:
                        entry[1][currency] += 1
    return best_original or best_any, counts


def forms_present(facts: dict[str, Any] | None, limit: int = 6) -> list[str]:
    """Formes de dépôt qui portent les faits us-gaap / ifrs-full, les plus
    nombreuses d'abord.

    Sert UNIQUEMENT à justifier un refus : quand aucune série n'a pu être
    bâtie, dire « aucun fait de rapport annuel » laisse le lecteur deviner ce
    qu'il y avait à la place. Les trois causes mesurées sur l'univers sont
    différentes et se lisent d'un coup d'œil ici — `XOM` ne porte que des 10-Q
    et un POSASR (mauvais CIK), `CNI` 7 028 faits tous en 6-K (déposant MJDS
    dont l'annuel n'est pas sous ce CIK), `TY` des N-CSRS (fonds fermé).

    Parcours complet des faits, donc réservé au chemin d'erreur : sur un
    émetteur servi, personne ne l'appelle.
    """
    counts: Counter[str] = Counter()
    all_facts = _facts_of(facts)
    for taxonomy in SUPPORTED_TAXONOMIES:
        for node in (all_facts.get(taxonomy) or {}).values():
            for rows in ((node or {}).get("units") or {}).values():
                for row in rows or ():
                    form = _form_of(row)
                    if form:
                        counts[form] += 1
    return [form for form, _ in counts.most_common(limit)]


def _most_common(counter: Counter[str], order: tuple[str, ...] = ()) -> str | None:
    """Clé la plus fréquente ; égalité départagée par `order` puis l'alphabet."""
    if not counter:
        return None
    rank = {name: i for i, name in enumerate(order)}
    return sorted(
        counter.items(),
        key=lambda kv: (-kv[1], rank.get(kv[0], len(rank)), kv[0]),
    )[0][0]


def profile(facts: dict[str, Any] | None) -> tuple[str | None, str | None]:
    """(taxonomie principale, devise de présentation) d'un payload companyfacts.

    Les deux se lisent sur le DERNIER rapport annuel : c'est lui qui dit en
    quel référentiel et en quelle devise l'émetteur publie aujourd'hui.
    Sans rapport annuel exploitable, la taxonomie retombe sur la simple
    présence (us-gaap avant ifrs-full, puis toute autre clé que `dei`) et la
    devise est inconnue.
    """
    available = set(_facts_of(facts))
    report, counts = _scan_annual_reports(facts)
    taxonomy: str | None = None
    currency: str | None = None
    if report is not None:
        by_taxonomy, by_currency = counts[report]
        taxonomy = _most_common(by_taxonomy, SUPPORTED_TAXONOMIES)
        currency = _most_common(by_currency, ("USD",))
    if taxonomy is None:
        for candidate in SUPPORTED_TAXONOMIES:
            if candidate in available:
                taxonomy = candidate
                break
    if taxonomy is None:
        taxonomy = next(iter(sorted(available - {"dei"})), None)
    return taxonomy, currency


def detect_taxonomy(facts: dict[str, Any] | None) -> str | None:
    """Taxonomie principale du dépôt, ou None si indéterminable."""
    return profile(facts)[0]


def taxonomy_order(primary: str | None) -> tuple[str, ...]:
    """Taxonomies à parcourir, la principale d'abord."""
    if primary not in SUPPORTED_TAXONOMIES:
        return SUPPORTED_TAXONOMIES
    return (primary,) + tuple(t for t in SUPPORTED_TAXONOMIES if t != primary)


# ---------------------------------------------------------------------------
# Extraction
# ---------------------------------------------------------------------------


@dataclass
class Skipped:
    """Points écartés par le garde-fou d'unités, en deux comptes disjoints."""

    unit: int = 0            # une autre unité (ex. `USD/shares` sous un montant)
    currency: int = 0        # la bonne nature, une autre devise
    currencies: set[str] | None = None
    off_closing: int = 0     # un instant d'un rapport annuel daté hors clôture (D73)

    def add(self, other: Skipped) -> None:
        self.unit += other.unit
        self.currency += other.currency
        self.off_closing += other.off_closing
        if other.currencies:
            self.currencies = (self.currencies or set()) | other.currencies


def series_for_tag(
    tax_facts: dict[str, Any],
    tag: str,
    period_type: str,
    expected_unit: str | None,
    taxonomy: str = USGAAP,
    kind: str | None = None,
    closings: frozenset[str] | None = None,
) -> tuple[dict[int, dict[str, Any]], Skipped]:
    """Série annuelle d'UN tag, dédupliquée par `filed` le plus récent.

    Deux filtres AVANT la déduplication, et l'ordre compte : on restreint
    d'abord aux rapports financiers annuels (`ANNUAL_REPORT_FORMS`), puis on
    garde le dépôt le plus récent PARMI EUX. Dédupliquer d'abord laisserait un
    proxy plus récent écraser le 10-K qu'il commente.

    Retourne (série par année, points écartés). Un point dans une autre DEVISE
    que celle attendue est compté à part d'un point dans une autre UNITÉ : le
    premier est une traduction de commodité ou un changement de devise de
    présentation, le second une erreur de tag. Un écart silencieux serait une
    omission silencieuse, d'où les compteurs.

    `closings` (`fiscal_year_ends`) écarte un instant daté hors clôture d'une
    année qui en a une connue, compté dans `off_closing` ; sans lui, rien ne
    change.
    """
    skipped = Skipped()
    node = tax_facts.get(tag)
    if not node:
        return {}, skipped
    closing_years = {fiscal_year_of(c) for c in closings or ()}

    expected_currency = _currency_of_unit(expected_unit) if expected_unit else None
    if kind is None:
        kind = _shape_of_unit(expected_unit) if expected_unit else MONETARY
        kind = kind or SHARES
    best: dict[int, dict[str, Any]] = {}
    for unit, rows in (node.get("units") or {}).items():
        if unit != expected_unit:
            annual = sum(1 for row in rows or () if _is_annual_report(row))
            other = _currency_of_unit(unit)
            if (
                kind in (MONETARY, PER_SHARE)
                and _shape_of_unit(unit) == kind
                and other != expected_currency
            ):
                skipped.currency += annual
                if annual:
                    skipped.currencies = (skipped.currencies or set()) | {other}
            else:
                skipped.unit += annual
            continue
        for row in rows or ():
            if not _is_annual_report(row):
                continue
            keep = (
                _is_annual_duration(row)
                if period_type == DURATION
                else _is_annual_instant(row)
            )
            if not keep:
                continue
            if period_type == INSTANT and _off_closing(row, closings, closing_years):
                skipped.off_closing += 1
                continue
            year = _year_of(row, closings)
            value = _to_float(row.get("val"))
            filed = row.get("filed")
            if year is None or value is None or not filed:
                continue
            previous = best.get(year)
            if previous is None or filed > previous["filed"]:
                best[year] = {
                    "year": year,
                    "value": value,
                    "end": row.get("end"),
                    "filed": filed,
                    "form": row.get("form"),
                    "tag_used": tag,
                    "taxonomy": taxonomy,
                }
    return best, skipped


def build_concept(
    facts: dict[str, Any] | None,
    concept: Concept,
    currency: str | None,
    taxonomies: tuple[str, ...] = SUPPORTED_TAXONOMIES,
    closings: frozenset[str] | None = None,
) -> tuple[list[dict[str, Any]], Skipped]:
    """Série d'un concept, coalescée par priorité sémantique.

    Les taxonomies sont parcourues dans l'ordre donné (la principale d'abord),
    et dans chacune la chaîne du concept. Le premier tag qui couvre une année
    la garde : un tag moins prioritaire ne remplace JAMAIS un tag plus
    prioritaire, quelle que soit sa date de dépôt.
    """
    expected_unit = unit_for(concept.kind, currency)
    all_facts = _facts_of(facts)
    merged: dict[int, dict[str, Any]] = {}
    skipped = Skipped()
    for taxonomy in taxonomies:
        tax_facts = all_facts.get(taxonomy) or {}
        if not tax_facts:
            continue
        for tag in concept.chain(taxonomy):
            rows, tag_skipped = series_for_tag(
                tax_facts, tag, concept.period_type, expected_unit, taxonomy,
                concept.kind, closings,
            )
            skipped.add(tag_skipped)
            for year, row in rows.items():
                merged.setdefault(year, row)
    ordered = [merged[y] for y in sorted(merged, reverse=True)]
    return ordered, skipped


# `LongTermDebt` n'a pas un sens mais trois (D224, `docs/phase0/dette-postes.md`) :
# total part courante comprise (Boeing, 53 848 M$ pour 45 637 non courants),
# part non courante (Xerox), ou reste d'annexe (Marriott, 23 M$ pour 14 995). La
# balise avec locations, quand elle existe à côté, est la part non courante du
# bilan ; mais elle est parfois le reste elle-même (Vivid Seats, 16 M$ pour 383).
# Aucune des trois lectures ne dépasse la dette totale : la balise avec locations
# n'est donc servie que si, part courante ajoutée, elle couvre `LongTermDebt`.
# Panel neuf de 30 déposants contre Yahoo : 22 sur 23 plus justes, un total
# dégradé. La mettre simplement en tête de chaîne en dégradait 4 sur 29.
_LTD_TAG = "LongTermDebt"
_LTD_LEASES_TAG = "LongTermDebtAndCapitalLeaseObligations"
_LTD_LEASES_CURRENT_TAG = "LongTermDebtAndCapitalLeaseObligationsCurrent"
LTD_COVERS = 0.95

# `LongTermDebt` seul à côté d'une part courante (D224-2,
# `docs/phase0/dette-echeancier.md`) : la part courante y est retranchée quand
# l'exercice prouve qu'elle y est comprise. Jugé sur 956 déposants qui publient
# aussi leur part non courante : égalité 57 sur 58, échéancier 418 sur 421,
# plafond 220 sur 220. `DebtCurrent` n'est pas la part courante de la ligne
# (Magyar Bancorp 2023 : égale, et la ligne est non courante).
LTD_NEAR = 0.01


def _check_long_term_debt(
    facts: dict[str, Any] | None, concepts: dict[str, Any], currency: str | None,
    closings: frozenset[str] | None = None,
) -> dict[str, Any]:
    """Sert la ligne de bilan avec locations à la place de `LongTermDebt` là où
    elle le couvre, et nomme le chiffre écarté. La part courante suit le même
    périmètre : Domino's 2024 porte 0,1 M$ sous `LongTermDebtCurrent` et 1 149,7
    au bilan. `LongTermDebt` seul perd sa part courante si une preuve dit qu'il
    la contient ; sans preuve il reste, et l'exercice est dans `undetermined`."""
    gaap = _facts_of(facts).get(USGAAP) or {}

    def leases(tag: str) -> dict[int, dict[str, Any]]:
        return series_for_tag(gaap, tag, INSTANT, currency, closings=closings)[0]

    def put(name: str, row: dict[str, Any]) -> None:
        kept = [r for r in concepts[name]["series"] if r["year"] != row["year"]]
        concepts[name]["series"] = sorted([*kept, row], key=lambda r: r["year"], reverse=True)

    def at(name: str, year: int, end: str) -> dict[str, Any] | None:
        return next((r for r in concepts[name]["series"] if r["year"] == year and r["end"] == end), None)

    replaced: list[dict[str, Any]] = []
    suspects = [r for r in concepts["long_term_debt"]["series"] if r["tag_used"] == _LTD_TAG]
    lines = leases(_LTD_LEASES_TAG) if suspects else {}
    currents = leases(_LTD_LEASES_CURRENT_TAG) if lines else {}
    plans = _maturity_rows(gaap, currency, closings or frozenset()) if suspects else {}
    removed: list[dict[str, Any]] = []
    undetermined: list[dict[str, Any]] = []

    def proof(total: float, part: float, year: int, end: str) -> str | None:
        if part == total:
            return "equals_current_portion"
        current, liabilities, assets, equity = (
            row["value"] if (row := at(name, year, end)) else None
            for name in ("liabilities_current", "liabilities", "assets", "stockholders_equity"))
        # Sans total des passifs, actif moins capitaux propres le majore : les
        # minoritaires y restent. Un plafond trop haut ne prouve rien de faux.
        if liabilities is None and assets is not None and equity is not None:
            liabilities = assets - equity
        if (liabilities is not None and current is not None
                and total > (1 + LTD_NEAR) * (liabilities - current)):
            return "exceeds_noncurrent_liabilities"
        for family in _MATURITY_FAMILIES:
            plan = plans.get((family, end), {})
            if MATURITY_TRANCHES[0] in plan:
                gap = sum(float(r["val"]) for r in plan.values()) - total
                near = abs(gap) <= LTD_NEAR * total and abs(gap) < abs(gap - part)
                return "schedule_sums_to_line" if near else None
        return None

    def check_alone(row: dict[str, Any]) -> None:
        year, end, total = row["year"], row["end"], row["value"]
        part, debt = at("long_term_debt_current", year, end), at("debt_current", year, end)
        if not total or not any(r and r["value"] for r in (part, debt)):
            return
        amount = part["value"] if part else 0.0
        # La ligne avec locations à côté : hors des cas jugés, jamais retranché.
        beside = year in lines and lines[year]["end"] == end
        why = None if beside or not 0 < amount <= total else proof(total, amount, year, end)
        if why is None:
            undetermined.append({"year": year, "end": end})
            return
        put("long_term_debt", {**row, "value": total - amount})
        removed.append({"year": year, "end": end, "value_filed": total, "current_portion": amount,
                        "value_served": total - amount, "proof": why})

    for row in suspects:
        year, end = row["year"], row["end"]
        line = lines.get(year)
        if line is None or line["end"] != end:
            check_alone(row)
            continue
        if line["value"] == row["value"]:
            continue
        part = at("long_term_debt_current", year, end)
        wider = currents.get(year)
        if wider and wider["end"] == end and part and wider["value"] > part["value"]:
            part = wider
        total, short = at("debt_current", year, end), at("short_term_borrowings", year, end)
        # L'arbitrage de `quality_scores.resolve_current_debt` : le total, sinon
        # la composante publiée seule, jamais leur somme.
        current = total or (None if part and short else part or short)
        amount = current["value"] if current else None
        if line["value"] + (amount or 0.0) < LTD_COVERS * row["value"]:
            check_alone(row)
            continue
        put("long_term_debt", line)
        if part is not None:
            put("long_term_debt_current", part)
        replaced.append({"year": year, "end": end, "value_filed": row["value"],
                         "value_served": line["value"], "current_debt": amount})
    return {"rule": "lease_inclusive_line_covers_long_term_debt", "covers": LTD_COVERS,
            "replaced": replaced, "current_portion_removed": removed, "undetermined": undetermined}


# Rapport BPA servi / (résultat net / actions diluées) qui signe un BPA déposé
# en CENTS sous une unité en dollars. Mesuré sur 14 companyfacts figés
# (`docs/phase0/bpa-echelle.md`) : 74 exercices sains de 0,20 à 1,02, et RIO
# 2015-2017 de 100,00 à 100,08 — rien entre les deux. Le facteur 5 de TM 2020
# (fractionnement 1:5 de 2021) est un autre défaut et reste hors de la bande.
PER_SHARE_SCALE_BAND = (95.0, 105.0)


def _check_per_share_scale(concepts: dict[str, Any]) -> dict[str, Any]:
    """Retire de `eps_diluted` les exercices déposés à 100 fois leur valeur.

    Le point est RETIRÉ et nommé, jamais divisé : aucun dépôt ne porte la
    bonne valeur (RIO n'a redéposé en dollars que 2018), et une valeur
    reconstruite ressemblerait trait pour trait à une valeur déposée. Le BPA
    implicite est servi à côté comme preuve. Un exercice sans résultat net ou
    sans actions diluées n'est pas contrôlé : il reste servi et son année est
    listée dans `unchecked_years`.
    """
    def by_year(name: str) -> dict[int, dict[str, Any]]:
        return {row["year"]: row for row in concepts[name]["series"]}

    eps = concepts["eps_diluted"]
    net_income = by_year("net_income")
    shares = by_year("shares_outstanding_diluted")
    low, high = PER_SHARE_SCALE_BAND
    kept: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    unchecked: list[int] = []
    for row in eps["series"]:
        year = row["year"]
        ni = net_income.get(year)
        sh = shares.get(year)
        implied = ni["value"] / sh["value"] if ni and sh and sh["value"] else None
        if not implied:
            unchecked.append(year)
            kept.append(row)
            continue
        ratio = row["value"] / implied
        if low <= ratio <= high:
            rejected.append({
                "concept": "eps_diluted",
                "year": year,
                "value_filed": row["value"],
                "implied": round(implied, 6),
                "ratio": round(ratio, 4),
                "form": row["form"],
                "filed": row["filed"],
            })
        else:
            kept.append(row)
    eps["series"] = kept
    return {
        "rule": "eps_over_net_income_per_diluted_share",
        "rejected_band": list(PER_SHARE_SCALE_BAND),
        "rejected": rejected,
        "unchecked_years": sorted(unchecked, reverse=True),
    }


# Facteur au-delà duquel un nombre d'actions est hors d'échelle face au témoin
# du même exercice (résultat net / BPA dilué). Mesuré sur 21 titres
# (`docs/phase0/actions-echelle.md`) : 424 points dans un facteur 3, trois entre
# 3 et 3,4, et cinq à 0,00097-0,0010 — un 10-K plus récent qui redépose
# l'exercice comparatif en milliers sous l'unité `shares`. Le facteur 100 laisse
# passer un fractionnement non retraité.
SHARE_SCALE_FACTOR = 100.0
SHARE_CONCEPTS = ("shares_outstanding_diluted", "shares_outstanding_end")
# Hors d'échelle ne suffit pas : seule une ERREUR D'UNITÉ est corrigée, et une
# erreur d'unité tombe sur une puissance de 1 000 (milliers, millions). Mesuré
# sur les 20 609 émetteurs de `companyfacts.zip` (2026-11-28,
# `docs/phase0/actions-echelle.md` §D72-1) : au facteur 100 seul, la garde
# retirait aussi des actions JUSTES — regroupements d'actions dont le BPA a été
# retraité et pas le nombre d'actions (`BIOLASE` 2021 à 108, Expand Energy 2019
# à 116), BPA arrondi qui fausse le témoin (Fannie Mae 2016 à 0,0048,
# Centerspace 2021 à 224). Un rapport à moins d'un quart de décade (facteur
# 1,78) d'une puissance de 1 000 est une erreur d'unité ; les autres sont
# nommés, pas touchés. Sur l'archive, 704 corrections sur 870 tombent à moins
# de 0,05 décade ; entre 0,25 et 0,5 on trouvait surtout des témoins faux
# (Fannie Mae 2021, Freddie Mac 2016).
UNIT_SLIP_TOLERANCE = 0.25
# Un BPA arrondi au cent ne fait un témoin qu'au-delà de 0,10 (erreur
# d'arrondi ≤ 5 %). En dessous, Zion Oil 2021 (364 M d'actions, justes)
# sortait à 1 359 fois son témoin.
WITNESS_MIN_EPS = 0.10


def _unit_slip(ratio: float) -> bool:
    """Vrai si le rapport au témoin signe un dépôt en milliers ou en millions
    (ou un zéro, qui n'est jamais un nombre d'actions)."""
    if ratio == 0:
        return True
    exponent = math.log10(ratio)
    return abs(exponent - 3 * round(exponent / 3)) <= UNIT_SLIP_TOLERANCE


def _share_witness(concepts: dict[str, Any]) -> dict[int, float]:
    """|résultat net / BPA dilué| par exercice, là où les deux sont servis, de
    même signe, et le BPA d'au moins `WITNESS_MIN_EPS` en valeur absolue. Un témoin qui se contredit n'en est pas un : mesuré sur
    l'archive SEC, Dominari 2011 sert un résultat net de +19 585 $ pour un BPA
    de −5,14 $, et sortait des actions de l'échelle sur ce seul désaccord."""
    eps = {r["year"]: r["value"] for r in concepts["eps_diluted"]["series"]}
    witness: dict[int, float] = {}
    for row in concepts["net_income"]["series"]:
        e = eps.get(row["year"])
        if (
            e and abs(e) >= WITNESS_MIN_EPS
            and row["value"] and (e > 0) == (row["value"] > 0)
        ):
            witness[row["year"]] = row["value"] / e
    return witness


def _earlier_filings(
    facts: dict[str, Any] | None, point: dict[str, Any], unit: str, period_type: str,
    closings: frozenset[str] | None = None,
) -> list[dict[str, Any]]:
    """Dépôts annuels du même tag et du même exercice, antérieurs à `point`,
    le plus récent d'abord — les filtres de `series_for_tag`, sans la
    déduplication."""
    node = (_facts_of(facts).get(point["taxonomy"]) or {}).get(point["tag_used"]) or {}
    keep = _is_annual_duration if period_type == DURATION else _is_annual_instant
    closing_years = {fiscal_year_of(c) for c in closings or ()}
    out = []
    for row in (node.get("units") or {}).get(unit) or ():
        value = _to_float(row.get("val"))
        filed = row.get("filed")
        if (
            value is None or not filed or filed >= point["filed"]
            or not _is_annual_report(row) or not keep(row)
            or _year_of(row, closings) != point["year"]
            or (period_type == INSTANT and _off_closing(row, closings, closing_years))
        ):
            continue
        out.append({**point, "value": value, "end": row.get("end"),
                    "filed": filed, "form": row.get("form")})
    return sorted(out, key=lambda r: r["filed"], reverse=True)


def _check_share_scale(
    facts: dict[str, Any] | None, concepts: dict[str, Any],
    closings: frozenset[str] | None = None,
) -> dict[str, Any]:
    """Remplace un nombre d'actions déposé dans la mauvaise unité (milliers,
    millions) par le dernier dépôt antérieur à l'échelle ; le retire s'il n'y
    en a aucun. Un écart hors d'échelle qui n'est pas une erreur d'unité est
    nommé dans `not_judged` et servi tel quel.

    Jamais multiplié : la valeur juste est DÉPOSÉE sur les cinq cas mesurés, et
    une valeur reconstruite ressemblerait trait pour trait à une valeur déposée.
    Le chiffre écarté est nommé. Sans témoin, rien n'est touché et l'exercice
    est listé.

    Appelée APRÈS `_check_per_share_scale` : le BPA en cents de RIO 2015-2017
    ferait un témoin cent fois trop petit (rapport 100,00 à 100,08) et sortirait
    des actions justes de l'échelle.
    """
    witness = _share_witness(concepts)
    low, high = 1 / SHARE_SCALE_FACTOR, SHARE_SCALE_FACTOR
    replaced: list[dict[str, Any]] = []
    removed: list[dict[str, Any]] = []
    not_judged: list[dict[str, Any]] = []
    unchecked: dict[str, list[int]] = {}
    for name in SHARE_CONCEPTS:
        block = concepts[name]
        kept: list[dict[str, Any]] = []
        for row in block["series"]:
            w = witness.get(row["year"])
            if not w:
                unchecked.setdefault(name, []).append(row["year"])
                kept.append(row)
                continue
            ratio = abs(row["value"]) / w
            if low <= ratio <= high:
                kept.append(row)
                continue
            named = {
                "concept": name,
                "year": row["year"],
                "value_filed": row["value"],
                "form": row["form"],
                "filed": row["filed"],
                "witness": round(w, 2),
                "ratio": round(ratio, 6),
            }
            if not _unit_slip(ratio):
                not_judged.append(named)
                kept.append(row)
                continue
            good = next(
                (c for c in _earlier_filings(
                    facts, row, block["unit"], block["period_type"], closings)
                 if low <= abs(c["value"]) / w <= high),
                None,
            )
            if good is None:
                removed.append(named)
                continue
            replaced.append({**named, "value_served": good["value"],
                             "form_served": good["form"], "filed_served": good["filed"]})
            kept.append(good)
        block["series"] = kept
    return {
        "rule": "shares_over_net_income_per_diluted_eps",
        "factor": SHARE_SCALE_FACTOR,
        "replaced": replaced,
        "removed": removed,
        "not_judged": not_judged,
        "unchecked_years": unchecked,
    }


# Actions ÉMISES déposées sous le tag des actions en circulation (D160,
# `docs/phase0/actions-emises.md`). Boeing : 1 012,3 M servis fin 2025, 785,3 M
# en page de garde du même 10-K. Le tag n'est soupçonné que s'il égale
# `CommonStockSharesIssued` alors que des actions propres sont déposées ; la
# page de garde tranche, jamais seule : elle doit s'écarter du tag de plus de
# 5 % ET tomber à 2 % près sur émises moins propres. Sur l'archive de la SEC,
# 243 exercices chez 76 émetteurs (Citrix, Badger Meter, Globe Life, Disney).
#
# RETIRÉE, pas remplacée par la soustraction : le juge indépendant (moyenne
# pondérée de base) lui donne raison à 95,6 %, mais ne reconnaît le tag juste
# qu'à 87,3 % pour 95 % requis, donc il ne prouve pas assez.
_ISSUED_TAG = "CommonStockSharesIssued"
_TREASURY_TAGS = (
    "TreasuryStockCommonShares", "TreasuryStockShares", "TreasuryStockNumberOfSharesHeld",
)
_COVER_TAG = "EntityCommonStockSharesOutstanding"
COVER_NEAR = 0.02
COVER_FAR = 0.05
COVER_MAX_DAYS = 150


def _share_rows(facts: dict[str, Any] | None, taxonomy: str, tag: str) -> list[dict[str, Any]]:
    node = (_facts_of(facts).get(taxonomy) or {}).get(tag) or {}
    return [
        row for row in (node.get("units") or {}).get("shares") or ()
        if _is_annual_report(row) and _is_annual_instant(row)
        and row.get("accn") and row.get("end") and _to_float(row.get("val")) is not None
    ]


def _cover_pages(facts: dict[str, Any] | None) -> dict[str, tuple[str, float] | None]:
    """{dépôt: (date, nombre)} ; `None` si le dépôt en porte plusieurs (classes)."""
    out: dict[str, tuple[str, float] | None] = {}
    for row in _share_rows(facts, "dei", _COVER_TAG):
        point = (str(row["end"]), _to_float(row["val"]))
        out[row["accn"]] = point if out.get(row["accn"], point) == point else None
    return out


def _cover_verdict(issued: float, treasury: float, cover: float) -> str:
    """Le tag vaut `issued` : la page de garde le contredit, le confirme, ou ne
    tranche pas (division entre la clôture et elle, peu d'actions propres)."""
    net = issued - treasury
    from_tag = abs(cover / issued - 1)
    from_net = abs(cover / net - 1) if net > 0 else math.inf
    if from_tag > COVER_FAR and from_net <= COVER_NEAR:
        return "contradicted"
    if from_tag <= COVER_NEAR and from_net > COVER_FAR:
        return "confirmed"
    return "unsettled"


def _check_issued_shares(
    facts: dict[str, Any] | None, concepts: dict[str, Any],
    closings: frozenset[str] | None = None,
) -> dict[str, Any]:
    """Retire un nombre d'actions de clôture que la page de garde du même
    rapport dénonce comme étant les actions émises, et le nomme.

    Chez un émetteur contredit, les autres exercices partent aussi : laissés à
    côté d'un trou, ils porteraient les mêmes actions émises (Boeing 2008 et
    2009, International Paper de 2008 à 2023 : 448,9 M servis, 346 M en page de
    garde), sans actions émises déposées pour le prouver exercice par exercice.
    Restent ceux que la page de garde confirme, et ceux dont la valeur diffère
    des actions émises déposées pour la même clôture.
    """
    block = concepts["shares_outstanding_end"]
    tagged = {(r["accn"], r["end"]): _to_float(r["val"])
              for r in _share_rows(facts, USGAAP, CONCEPTS["shares_outstanding_end"].usgaap[0])}
    treasury: dict[tuple[str, str], float] = {}
    for tag in _TREASURY_TAGS:
        for row in _share_rows(facts, USGAAP, tag):
            treasury.setdefault((row["accn"], row["end"]), abs(_to_float(row["val"])))
    covers = _cover_pages(facts)

    # Par clôture : le soupçon et ce qu'en dit la page de garde DE CE rapport.
    # Un comparatif repris dans un rapport suivant n'a pas de page de garde à lui.
    suspects: dict[str, dict[str, Any]] = {}
    issued_at: dict[str, set[float]] = {}
    for row in _share_rows(facts, USGAAP, _ISSUED_TAG):
        key, end = (row["accn"], row["end"]), row["end"]
        issued, held = _to_float(row["val"]), treasury.get(key)
        issued_at.setdefault(end, set()).add(issued)
        tag_value = tagged.get(key)
        if (closings and end not in closings) or not held or not issued or tag_value is None:
            continue
        if abs(tag_value - issued) >= 0.5:
            continue
        entry = suspects.setdefault(
            end, {"values": set(), "verdict": "unsettled", "issued": issued,
                  "treasury": held, "cover": None})
        entry["values"].add(tag_value)
        cover = covers.get(row["accn"])
        if cover is None or not cover[1]:
            continue
        if not 0 < (date.fromisoformat(cover[0]) - date.fromisoformat(end)).days <= COVER_MAX_DAYS:
            continue
        verdict = _cover_verdict(issued, held, cover[1])
        if entry["cover"] is None or verdict != "unsettled":
            entry.update(verdict=verdict, issued=issued, treasury=held, cover=cover)

    def suspect(row: dict[str, Any]) -> dict[str, Any] | None:
        # Une valeur corrigée par un dépôt suivant n'est plus soupçonnée.
        entry = suspects.get(str(row["end"]))
        return entry if entry and row["value"] in entry["values"] else None

    contradicted = any(
        (suspect(row) or {}).get("verdict") == "contradicted" for row in block["series"])
    withheld: list[dict[str, Any]] = []
    kept: list[dict[str, Any]] = []
    for row in block["series"]:
        entry = suspect(row)
        known = issued_at.get(str(row["end"]))
        if entry is None:
            keep = bool(known) and all(abs(row["value"] - v) >= 0.5 for v in known)
        else:
            keep = entry["verdict"] == "confirmed"
        if not contradicted or keep:
            kept.append(row)
            continue
        cover = entry["cover"] if entry else None
        withheld.append({
            "year": row["year"],
            "end": row["end"],
            "basis": ("cover_page_contradicts"
                      if entry and entry["verdict"] == "contradicted"
                      else "unsettled_beside_contradicted"),
            "value_filed": row["value"],
            "treasury_shares": entry["treasury"] if entry else None,
            "cover_page": cover[1] if cover else None,
            "cover_page_date": cover[0] if cover else None,
            "form": row["form"],
            "filed": row["filed"],
        })
    block["series"] = kept
    return {"rule": "tag_equals_issued_shares_and_cover_page_contradicts", "withheld": withheld}


# Nombre d'actions de clôture arrêté avant le dernier exercice (D166,
# `docs/phase0/actions-cloture-arretees-passe.md`). `BSX` n'en dépose plus
# depuis 2019. La moyenne diluée peut le relayer si DEUX témoins la confirment :
# la page de garde du dernier rapport annuel, et l'histoire commune de
# l'émetteur. Jugée sur 137 émetteurs à leurs exercices passés : juste chez
# 95,8 %, contre 87,2 % pour le nombre de clôture aux mêmes années. Sans le
# second témoin, l'histoire ne concorde qu'à 83,7 % pour 90 % requis.
STOPPED_NEAR = 0.10
STOPPED_MIN_COMMON = 3
STOPPED_COMMON_SHARE = 0.90


def _near(a: float, b: float) -> bool:
    return b > 0 and abs(a / b - 1) <= STOPPED_NEAR


def _check_stopped_shares(
    facts: dict[str, Any] | None, concepts: dict[str, Any]
) -> dict[str, Any]:
    """Dit si la moyenne diluée du dernier exercice est confirmée là où le nombre
    de clôture manque. Ne touche aucune série : la page de garde est un témoin,
    jamais un nombre d'actions servi."""
    out: dict[str, Any] = {
        "rule": "cover_page_and_common_years_confirm_diluted_count", "confirmed": None}
    ends = {r["year"]: r["value"] for r in concepts["shares_outstanding_end"]["series"]}
    diluted = {r["year"]: r for r in concepts["shares_outstanding_diluted"]["series"]}
    years = [r["year"] for name in ("net_income", "stockholders_equity")
             for r in concepts[name]["series"]]
    latest = max(years, default=None)
    point = diluted.get(latest)
    # Un déposant étranger cote en ADR : sa page de garde compte d'autres titres.
    if not ends or latest in ends or point is None or not str(point["form"]).startswith("10-K"):
        return out
    common = [_near(diluted[y]["value"], ends[y]) for y in ends if y in diluted]
    if len(common) < STOPPED_MIN_COMMON or sum(common) < STOPPED_COMMON_SHARE * len(common):
        return out
    closing = date.fromisoformat(point["end"])
    covers = {
        _to_float(row["val"]): str(row["end"])
        for row in _share_rows(facts, "dei", _COVER_TAG)
        if 0 < (date.fromisoformat(row["end"]) - closing).days <= COVER_MAX_DAYS
        and _to_float(row["val"])
    }
    # Deux nombres : plusieurs classes d'actions, donc aucun témoin.
    if len(covers) != 1:
        return out
    (cover, cover_date), = covers.items()
    if _near(point["value"], cover):
        out["confirmed"] = {
            "year": latest,
            "last_period_end_year": max(ends),
            "diluted": point["value"],
            "cover_page": cover,
            "cover_page_date": cover_date,
            "common_years": len(common),
            "common_years_near": sum(common),
        }
    return out


# ---------------------------------------------------------------------------
# Échéancier de la dette (R65) — `docs/phase0/parallele-echeancier-dette.md`
# ---------------------------------------------------------------------------

_MATURITY_PREFIX = "LongTermDebtMaturitiesRepaymentsOfPrincipal"
MATURITY_TRANCHES = ("next_12_months", "year_2", "year_3", "year_4", "year_5", "after_year_5")

# Deux familles que rien ne mélange : sur JPM la même année 3 vaut 34,3 Md$ au
# fixe (exercice 2022) et 105,4 Md$ au roulant (exercice 2025). Noms relevés
# dans les companyfacts (`scripts/measure_echeancier_dette.py`), dans l'ordre de
# `MATURITY_TRANCHES`. La famille fixe d'abord : elle gagne à date égale.
_MATURITY_FAMILIES = {
    "fixed": ("InNextTwelveMonths", "InYearTwo", "InYearThree", "InYearFour",
              "InYearFive", "AfterYearFive"),
    "rolling": ("InNextRollingTwelveMonths", "InRollingYearTwo", "InRollingYearThree",
                "InRollingYearFour", "InRollingYearFive", "InRollingAfterYearFive"),
}

# À cinq ans les cinq tranches annuelles sont toutes échues : le panel porte des
# échéanciers abandonnés en 2011 (RGLD), 2012 (AXGN), 2015 (ADI) et 2019 (COLL),
# contre 2023 pour le plus ancien des autres (ARDX).
_MATURITY_ELAPSED_YEARS = 5


def debt_maturity_block(reason: str | None, **served: Any) -> dict[str, Any]:
    """La forme du bloc, servie entière même vide : un `null` porte sa raison."""
    return {
        "fiscal_period_end": None,
        "latest_fiscal_year_end": None,
        "last_schedule_end": None,
        "family": None,
        "taxonomy": None,
        "unit": None,
        "tranches": dict.fromkeys(MATURITY_TRANCHES),
        "form": None,
        "filed": None,
        "reason": reason,
        **served,
    }


def _no_debt_left(concepts: dict[str, Any], end: str) -> bool:
    """R66 : 0 PUBLIÉ de dette à long terme à `end`, et aucune part courante.

    TTAN, 31/01/2026 : 0 $, quand l'échéancier du 31/01/2025 porte encore
    105 M$ en 3e année. Une dette absente des comptes n'est pas un zéro.
    """
    at = {
        name: next((p["value"] for p in concepts[name]["series"] if p["end"] == end), None)
        for name in ("long_term_debt", "long_term_debt_current", "debt_current")
    }
    return at.pop("long_term_debt") == 0 and not any(at.values())


def _maturity_rows(
    gaap: dict[str, Any], currency: str | None, closings: frozenset[str]
) -> dict[tuple[str, str], dict[str, dict[str, Any]]]:
    """Par (famille, clôture), la dernière version déposée de chaque tranche."""
    years = {fiscal_year_of(end) for end in closings}
    found: dict[tuple[str, str], dict[str, dict[str, Any]]] = {}
    for family, suffixes in _MATURITY_FAMILIES.items():
        for tranche, suffix in zip(MATURITY_TRANCHES, suffixes):
            units = (gaap.get(_MATURITY_PREFIX + suffix) or {}).get("units") or {}
            for row in units.get(currency) or ():
                if (
                    not _is_annual_report(row)
                    or row.get("val") is None
                    or not row.get("end")
                    or _off_closing(row, closings, years)
                ):
                    continue
                rows = found.setdefault((family, str(row["end"])), {})
                if tranche not in rows or str(row.get("filed") or "") >= str(rows[tranche].get("filed") or ""):
                    rows[tranche] = row
    return found


def debt_maturities(
    facts: dict[str, Any] | None,
    taxonomy: str | None,
    currency: str | None,
    closings: frozenset[str],
    concepts: dict[str, Any],
) -> dict[str, Any]:
    """Les six tranches d'UN SEUL exercice, le plus récent qui en porte une.

    Une tranche que cet exercice ne porte pas reste `None`, jamais reprise d'un
    autre : « la dernière valeur de chaque tag » rendait sur EOG un échéancier
    à trois exercices, qui n'existe dans aucun bilan. Aucune somme.
    """
    found = _maturity_rows(_facts_of(facts).get(USGAAP) or {}, currency, closings)
    latest = max(closings) if closings else None
    if not found:
        reason = "ifrs_schedule_not_read" if taxonomy == IFRS else "no_schedule_filed"
        return debt_maturity_block(reason, latest_fiscal_year_end=latest)
    # À date égale, la famille qui porte la première année, puis la fixe
    # (`max` garde le premier à égalité).
    family, end = max(found, key=lambda key: (key[1], MATURITY_TRANCHES[0] in found[key]))
    if latest and (date.fromisoformat(latest) - date.fromisoformat(end)).days / 365.25 > _MATURITY_ELAPSED_YEARS - 0.5:
        return debt_maturity_block(
            "schedule_elapsed", latest_fiscal_year_end=latest, last_schedule_end=end
        )
    rows = found[(family, end)]
    # Sans première année, rien dans les companyfacts ne dit si les années sont
    # à leur place. Relu dans le texte des deux rapports ainsi faits : XOM liste
    # bien 2027-2030, EOG a décalé ses balises d'un an (640 M$ dus en 2028 sous
    # `YearFour`, 750 M$ de 2030 sous un tag maison).
    if MATURITY_TRANCHES[0] not in rows:
        return debt_maturity_block(
            "first_year_not_filed", latest_fiscal_year_end=latest, last_schedule_end=end
        )
    if latest and end < latest and _no_debt_left(concepts, latest):
        return debt_maturity_block(
            "long_term_debt_zero_at_latest_close",
            latest_fiscal_year_end=latest,
            last_schedule_end=end,
        )
    newest = max(rows.values(), key=lambda row: str(row.get("filed") or ""))
    return debt_maturity_block(
        None,
        fiscal_period_end=end,
        latest_fiscal_year_end=latest,
        last_schedule_end=end,
        family=family,
        taxonomy=USGAAP,
        unit=currency,
        tranches={tranche: (rows[tranche]["val"] if tranche in rows else None)
                  for tranche in MATURITY_TRANCHES},
        form=newest.get("form"),
        filed=newest.get("filed"),
    )


# D33 : le total du passif RECONSTRUIT, servi à part de `concepts.liabilities`
# qui reste le seul total publié. Décision de Daoudi du 2026-12-27 (option A,
# `#1421`) : servir le chiffre nommé comme reconstruit, `null` là où la
# reconstruction échoue. La règle est celle de la Phase 0, écrite avant la
# lecture et inchangée (`docs/phase0/passif-reconstruit.md`) : sur 6 296 bilans
# où le total est aussi publié, elle tombe à 1 % près 6 004 fois (95,36 %),
# au millième près 94,62 % ; les écarts viennent de postes que la
# règle ne lit pas (actions remboursables des SPAC, minoritaires remboursables
# des gestionnaires d'actifs et des foncières). Mesurée en us-gaap seulement :
# un émetteur IFRS n'en reçoit pas.
_LSE_TAG = "LiabilitiesAndStockholdersEquity"
_EQUITY_TOTAL_TAG = "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"
_EQUITY_PARENT_TAG = "StockholdersEquity"
_MINORITY_TAG = "MinorityInterest"
_TEMPORARY_TOTAL_TAG = "TemporaryEquityCarryingAmountIncludingPortionAttributableToNoncontrollingInterest"
_TEMPORARY_PART_TAGS = (
    "TemporaryEquityCarryingAmountAttributableToParent",
    "RedeemableNoncontrollingInterestEquityCarryingAmount",
)
_RECONSTRUCTION_TAGS = (
    _LSE_TAG, _EQUITY_TOTAL_TAG, _EQUITY_PARENT_TAG, _MINORITY_TAG,
    _TEMPORARY_TOTAL_TAG, *_TEMPORARY_PART_TAGS, "LiabilitiesCurrent",
)
LIABILITIES_RECONSTRUCTION = {
    "formula": "passif et fonds propres − fonds propres (minoritaires compris) − fonds propres temporaires",
    "doc": "docs/phase0/passif-reconstruit.md",
    # La règle SERVIE rejouée sur le bulk le 2026-12-28 (6 296 bilans), et non
    # la formule seule de la Phase 0 (94,88 % sur 5 628).
    "measured_on": "6 296 bilans us-gaap de rapports annuels déposés depuis 2024 qui publient aussi le total (bulk SEC du 2026-11-23)",
    "within_1_percent": 0.9536,
    "within_0_1_percent": 0.9462,
}


def _instants_by_filing(
    gaap: dict[str, Any], tag: str, unit: str | None
) -> dict[tuple[str, str], float | None]:
    """Les instants d'un tag par (date, jour de dépôt) ; deux valeurs → `None`."""
    out: dict[tuple[str, str], float | None] = {}
    for row in ((gaap.get(tag) or {}).get("units") or {}).get(unit) or ():
        value = _to_float(row.get("val"))
        if (not _is_annual_report(row) or not _is_annual_instant(row) or value is None
                or not row.get("end") or not row.get("filed")):
            continue
        key = (str(row["end"]), str(row["filed"]))
        out[key] = value if out.get(key, value) == value else None
    return out


def _reconstruct_year(points: dict[str, dict[str, Any]]) -> tuple[dict[str, Any] | None, str | None]:
    """`L* = LSE − E − T` sur UN bilan : toutes les valeurs du même dépôt."""
    lse = points.get(_LSE_TAG)
    if lse is None:
        return None, "total_liabilities_and_equity_not_filed"
    if _EQUITY_TOTAL_TAG in points:
        equity_tags = (_EQUITY_TOTAL_TAG,)
    elif _EQUITY_PARENT_TAG in points:
        equity_tags = tuple(t for t in (_EQUITY_PARENT_TAG, _MINORITY_TAG) if t in points)
    else:
        return None, "equity_not_filed"
    if _TEMPORARY_TOTAL_TAG in points:
        temporary_tags: tuple[str, ...] = (_TEMPORARY_TOTAL_TAG,)
    else:
        temporary_tags = tuple(t for t in _TEMPORARY_PART_TAGS if t in points)
    used = (_LSE_TAG, *equity_tags, *temporary_tags)
    if any(points[t]["value"] is None for t in used):
        return None, "component_filed_twice_with_two_values"
    value = (lse["value"]
             - sum(points[t]["value"] for t in equity_tags)
             - sum(points[t]["value"] for t in temporary_tags))
    if value <= 0:
        return None, "non_positive"
    current = points.get("LiabilitiesCurrent")
    if current is not None and current["value"] is not None and value < current["value"]:
        return None, "below_current_liabilities"
    return {
        "value": value,
        "end": lse["end"],
        "filed": lse["filed"],
        "form": lse["form"],
        "components": {t: points[t]["value"] for t in used},
        # La règle compte un minoritaire non déposé pour 0 : deux tiers des
        # écarts de la Phase 0 (196 sur 288) sont dans ce cas. Dit, pas caché.
        "minority_interest_filed": _EQUITY_TOTAL_TAG in equity_tags or _MINORITY_TAG in equity_tags,
    }, None


def liabilities_reconstructed(
    facts: dict[str, Any] | None,
    taxonomy: str | None,
    currency: str | None,
    closings: frozenset[str],
    concepts: dict[str, Any],
) -> dict[str, Any]:
    """Le passif reconstruit des seuls exercices où le total n'est pas publié."""
    block: dict[str, Any] = {**LIABILITIES_RECONSTRUCTION, "taxonomy": USGAAP,
                             "unit": unit_for(MONETARY, currency),
                             "reason": None, "series": [], "withheld": []}
    if taxonomy != USGAAP:
        return {**block, "reason": "measured_on_us_gaap_only"}
    gaap = _facts_of(facts).get(USGAAP) or {}
    unit = unit_for(MONETARY, currency)
    totals = series_for_tag(gaap, _LSE_TAG, INSTANT, unit, USGAAP, MONETARY, closings)[0]
    # Chaque poste lu DANS LE DÉPÔT du total retenu, à sa date — jamais la
    # dernière version d'un autre rapport. Mesuré au bulk du 2026-11-23 : lus
    # chacun à leur dernier dépôt, les fonds propres d'un exercice venaient du
    # tableau de variation d'un 10-K plus récent que le bilan, et EOG perdait
    # tous ses exercices avant 2024.
    by_filing = {tag: _instants_by_filing(gaap, tag, unit) for tag in _RECONSTRUCTION_TAGS}
    published = {p["year"] for p in concepts["liabilities"]["series"]}
    for year in sorted(set(totals) - published, reverse=True):
        key = (totals[year]["end"], totals[year]["filed"])
        points = {tag: {"value": rows[key], "end": key[0], "filed": key[1],
                        "form": totals[year]["form"]}
                  for tag, rows in by_filing.items() if key in rows}
        row, reason = _reconstruct_year(points)
        if row is None:
            block["withheld"].append({"year": year, "reason": reason})
        else:
            block["series"].append({"year": year, **row})
    return block


def extract_fundamentals(facts: dict[str, Any] | None) -> dict[str, Any]:
    """Corps de la réponse `/fundamentals/long`, depuis un payload companyfacts.

    Ne construit pas l'enveloppe `{source, data, symbol, family}` : elle est
    posée par `_route`, comme pour les autres endpoints EDGAR.
    """
    taxonomy, currency = profile(facts)
    order = taxonomy_order(taxonomy)
    closings = fiscal_year_ends(facts)

    concepts: dict[str, Any] = {}
    missing: list[str] = []
    skipped_total = Skipped()
    years: list[int] = []
    used: set[str] = set()

    for name, concept in CONCEPTS.items():
        series, skipped = build_concept(facts, concept, currency, order, closings)
        skipped_total.add(skipped)
        concepts[name] = {
            "unit": unit_for(concept.kind, currency),
            "period_type": concept.period_type,
            "series": series,
        }
    # Avant le décompte : un BPA retiré ne doit compter ni dans les années
    # couvertes ni dans `concepts_with_data`.
    debt_check = _check_long_term_debt(facts, concepts, currency, closings)
    scale_check = _check_per_share_scale(concepts)
    share_check = _check_share_scale(facts, concepts, closings)
    issued_check = _check_issued_shares(facts, concepts, closings)
    stopped_check = _check_stopped_shares(facts, concepts)
    for name, block in concepts.items():
        series = block["series"]
        if series:
            years.extend(row["year"] for row in series)
            used.update(row["taxonomy"] for row in series)
        else:
            missing.append(name)

    payload = facts if isinstance(facts, dict) else {}
    return {
        "entity_name": payload.get("entityName"),
        "cik": str(payload.get("cik") or "").zfill(10) or None,
        "taxonomy": taxonomy,
        "taxonomies_used": [t for t in SUPPORTED_TAXONOMIES if t in used],
        "currency": currency,
        "concepts": concepts,
        "debt_maturities": debt_maturities(facts, taxonomy, currency, closings, concepts),
        "liabilities_reconstructed": liabilities_reconstructed(
            facts, taxonomy, currency, closings, concepts),
        "coverage": {
            "concepts_requested": len(CONCEPTS),
            "concepts_with_data": len(CONCEPTS) - len(missing),
            "missing_concepts": missing,
            "years_min": min(years) if years else None,
            "years_max": max(years) if years else None,
            "unit_mismatched": skipped_total.unit,
            "currency_mismatched": skipped_total.currency,
            "other_currencies": sorted(skipped_total.currencies or ()),
            # D73 : instants de rapports annuels datés hors clôture, écartés
            # (bilans trimestriels d'un 10-K). Des lignes déposées, pas des
            # exercices perdus.
            "instants_off_fiscal_year_end": skipped_total.off_closing,
            "per_share_scale_check": scale_check,
            "share_scale_check": share_check,
            "issued_shares_check": issued_check,
            "stopped_shares_check": stopped_check,
            "long_term_debt_check": debt_check,
        },
    }
