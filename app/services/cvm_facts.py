"""Séries annuelles de fondamentaux brésiliens, depuis les CSV DFP de la CVM.

Logique PURE stdlib : correspondance des postes, lecture de l'échelle,
déduplication par date de réception, choix du périmètre de consolidation.
Aucun réseau, aucun `zipfile` — la lecture de l'archive vit dans
`scripts/refresh_cvm_bresil.py`, exactement comme `xbrl_facts` est pur et
`edgar.py` va chercher les companyfacts.

La sortie est **la forme de `xbrl_facts.extract_fundamentals`** :
`{taxonomy, currency, concepts: {nom: {unit, period_type, series: [...]}}, coverage}`.
Ce n'est pas une coquetterie de symétrie — c'est ce qui permet de passer le
payload à `financial_metrics.compute_metrics` **sans le modifier**, donc d'avoir
la garantie que le ROE d'un brésilien est calculé par le même code, avec les
mêmes gardes de signe et le même CAGR, que celui d'un déposant SEC. Un second
calculateur aurait divergé sur le cas limite sans qu'aucun test ne casse.

Mesures : `docs/phase0/cvm-bresil.md`. Décision : `docs/cvm-bresil.md`.

Ce que la source donne, et ce qu'elle ne donne pas
--------------------------------------------------
**21 des 37 concepts de `xbrl_facts.CONCEPTS`**, et les seize absences sont
nommées une par une dans `NO_STANDARD_ACCOUNT`. Les neuf colonnes de ratio du
screener sont toutes calculables, sur 95 à 100 % des 709 déposants du millésime
2024. Ce qui tombe : le passif total (la CVM n'en publie pas la ligne), la
charge d'intérêts (seul un agrégat plus large existe), tous les postes du
tableau de flux hors flux d'exploitation (lignes LIBRES), le BPA, et les SG&A
(le plan brésilien sépare commercial et administratif) — donc **Beneish reste
incalculable** sur ce périmètre.

LA CLÉ EST LE COUPLE `(CD_CONTA, DS_CONTA)`, JAMAIS LE CODE SEUL
----------------------------------------------------------------
C'est le piège central de cette source, et il est silencieux. La CVM publie
**quatre plans de comptes standardisés sous la même numérotation** —
industriel/commercial, deux plans bancaires, un plan d'assurance — et le même
`CD_CONTA` y désigne des postes sans rapport. Mesuré sur le millésime 2024,
comptes `ST_CONTA_FIXA = 'S'` seulement :

| code | plan industriel | autre plan | émetteurs |
|---|---|---|---|
| `3.08` | impôt sur le résultat | Resultado Líquido das Operações Descontinuadas | 677 / 25 |
| `3.05` | résultat avant résultat financier (EBIT) | résultat avant impôt | 677 / 25 |
| `2.03` | capitaux propres | Provisões | 450 / 17 |
| `1.01` | actif courant | trésorerie et équivalents | 684 / 25 |
| `1.02.04.02` | Goodwill | Aplicações no Mercado Aberto | 450 / 18 |
| `3.11` (ind.) | résultat net du période | Reversão dos Juros sobre Capital Próprio | 673 / 11 |

Un mapping par code seul aurait donc servi, sans lever, les **provisions** d'une
banque sous le nom « capitaux propres » — et un ROE calculé dessus est un nombre
plausible. Le couple, lui, est une égalité EXACTE sur un vocabulaire CONTRÔLÉ :
les libellés `ST_CONTA_FIXA = 'S'` sont ceux du plan standardisé de la CVM, pas
des intitulés rédigés par l'émetteur. C'est la même nature de clé que
`(taxonomie, tag)` côté XBRL, où le tag seul ne suffit pas non plus.

**Tout couple non énuméré ici est REFUSÉ.** Une variante de libellé apparue dans
un millésime futur fait baisser la couverture ; elle ne fabrique pas un chiffre
faux. Liste BLANCHE, et le dépôt a déjà tranché cette opposition
(`SECURITY_TYPES`, module portefeuille) : « une liste noire devient fausse toute
seule ; une liste blanche exige qu'on vienne l'ouvrir ».

L'échelle est un FAIT à lire, jamais à supposer
-----------------------------------------------
Chaque ligne porte `ESCALA_MOEDA` — `UNIDADE` ou `MIL`. Le facteur est lu **par
ligne**, jamais déduit de l'en-tête du fichier : les deux valeurs cohabitent
légitimement dans un même document (mesuré : 1 014 lignes `UNIDADE` contre
61 666 `MIL` sur le seul `BPA_con` 2024). Une valeur d'échelle inconnue fait
**écarter la ligne**, jamais supposer l'unité — c'est la leçon du reverse repo
en milliards contre millions (+38 % silencieux) et des cotations en sous-unité
(x100).

Le contrôle qui l'a validé : contre les companyfacts SEC des deux banques qui
déposent un 20-F **en réaux**, `assets` et `operating_cash_flow` tombent à
**x1,0000 exactement** sur quatre exercices. Les écarts de 2 à 5 % sur les
capitaux propres et le résultat net sont la différence de BASE (la CVM sert le
consolidé minoritaires compris, la chaîne SEC préfère la part du groupe) et pas
un défaut d'échelle — ils sont du même signe et du même ordre chez les deux
banques, ce qu'un défaut d'échelle ne ferait pas.

Le nombre d'actions est ÉCARTÉ, et c'est le résultat contre-intuitif
--------------------------------------------------------------------
`composicao_capital` porte le capital souscrit et les actions en trésorerie pour
**709 émetteurs sur 709** — et c'est le seul des dix-neuf CSV **sans colonne
d'échelle**. Il avait été retenu comme le poste « sans question d'unité ». La
mesure dit l'inverse : contrôlé contre le BPA que la CVM publie elle-même,
**183 émetteurs sur 611 déclarent leur capital en MILLIERS** et 404 à l'unité,
dans le même fichier, sans rien qui les distingue (Vale y figure à 4 268 720
pour 4,27 **milliards** d'actions).

`shares_outstanding_end` est donc absent. Le rattraper demanderait une règle
d'ordre de grandeur — l'**heuristique d'absurdité** que le dépôt proscrit de
`/governance` au screener — et le rattraper par le BPA serait pire : dériver
l'unité d'un poste depuis un autre dont l'unité n'est pas garantie non plus, sur
une ligne LIBRE.

Deux déduplications, à ne pas confondre — même leçon que `xbrl_facts`
--------------------------------------------------------------------
1. **INTRA-millésime, par VERSAO la plus haute.** 139 des 709 déposants de 2024
   ont déposé plusieurs versions. Une version rectifiée republie les mêmes
   comptes avec d'autres valeurs.
2. **INTER-millésimes, par DATE DE RÉCEPTION la plus récente.** Chaque millésime
   porte DEUX exercices (`ÚLTIMO` et son comparatif `PENÚLTIMO`), donc un même
   exercice apparaît dans deux millésimes au moins, et un retraitement change la
   valeur. On tranche par `DT_RECEB`, l'analogue exact du `filed` XBRL — **pas**
   par l'année du millésime : la queue d'amendements du millésime 2024 court
   jusqu'en avril 2026, donc un amendement de 2024 peut être plus récent qu'un
   original de 2025.

Le périmètre : CONSOLIDÉ d'abord, INDIVIDUEL en repli, jamais mélangés
---------------------------------------------------------------------
Par (émetteur, état, millésime). Mélanger les deux dans une même ligne
associerait un actif consolidé à un résultat social. Un émetteur qui publie un
`con` n'a donc aucune de ses lignes `ind` retenues **pour cet état**. Mesuré sur
2024 : 463 émetteurs entièrement consolidés, 242 entièrement individuels, et
**4 mixtes selon l'état** — ceux-là sont comptés et nommés, pas lissés.
"""

from __future__ import annotations

import logging
import re
from collections import defaultdict
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any, Iterable

logger = logging.getLogger(__name__)

# Étiquette de provenance, écrite dans la colonne `source` de la table. Elle
# tient la place que `taxonomy` tient côté SEC : une ligne doit dire d'où elle
# vient sans qu'on ait à le déduire de son symbole.
SOURCE = "cvm_dfp"

# `MOEDA` vaut `REAL` sur **100 % des lignes mesurées** des quatre états retenus,
# tous millésimes de 2010 à 2025. La devise est donc constante — mais elle est
# **vérifiée ligne par ligne** quand même (`REJECTED_CURRENCY`), parce qu'une
# constante vérifiée coûte une comparaison et qu'une constante supposée coûte un
# chiffre faux le jour où la source change.
CURRENCY = "BRL"
CVM_CURRENCY_LABEL = "REAL"

# Les CSV sont en latin-1 et séparés par des points-virgules. Mesuré : un
# `utf-8` lève sur « Demonstração » dès la première ligne d'en-tête.
ENCODING = "latin-1"
DELIMITER = ";"

# `ORDEM_EXERC` : « ÚLTIMO » est l'exercice du document, « PENÚLTIMO » son
# comparatif. Les DEUX sont recevables — c'est ce qui donne dix-sept exercices
# pour seize millésimes, et c'est le recouvrement qui rend un retraitement
# visible.
ORDEM_LAST = "ÚLTIMO"
ORDEM_PREVIOUS = "PENÚLTIMO"
ORDEM_ACCEPTED = frozenset({ORDEM_LAST, ORDEM_PREVIOUS})

# L'échelle, lue et jamais supposée. Une valeur absente de cette table fait
# ÉCARTER la ligne.
SCALE_FACTORS: dict[str, int] = {"UNIDADE": 1, "MIL": 1_000}

# Les quatre états dont les 21 concepts sont tirés. `DRA`, `DMPL` et `DVA` sont
# lus par la mesure et n'alimentent aucun concept (cf. `NO_STANDARD_ACCOUNT`).
STATEMENTS: tuple[str, ...] = ("BPA", "BPP", "DRE", "DFC_MI")
SCOPES: tuple[str, ...] = ("con", "ind")

# Un entier au-delà de 2**53 n'est plus exactement représentable en float64, et
# la colonne de la table est un `Float`. Le plus grand montant mesuré sur les
# seize millésimes est l'actif de Bradesco, 2,07e12 réaux — quatre ordres de
# grandeur sous la borne. Une valeur qui la dépasserait est donc une anomalie de
# source : elle est écartée et COMPTÉE, jamais arrondie en silence.
MAX_EXACT_INTEGER = 2**53

Pair = tuple[str, str]

DURATION = "duration"
INSTANT = "instant"
MONETARY = "monetary"


@dataclass(frozen=True)
class Account:
    """Un concept servi : son type de période, et ses couples recevables.

    Les couples sont ordonnés par PRIORITÉ SÉMANTIQUE, comme les chaînes de
    `xbrl_facts.CONCEPTS` : le premier qui couvre un exercice gagne, quelle que
    soit la date de réception. Trancher entre couples par la date ferait dépendre
    le chiffre servi de l'ordre d'itération d'un dict.
    """

    statement: str
    period_type: str
    pairs: tuple[Pair, ...]
    #: D274 — la CVM et le XBRL n'écrivent pas une charge dans le même sens.
    #:
    #: `True` retourne le signe à l'écriture. Déclaré PAR CONCEPT plutôt que
    #: testé sur le nom de la clé dans l'ingestion : un second poste à
    #: retourner se déclarerait ici, là où un `if concept == "income_tax"`
    #: perdu dans la boucle serait à retrouver.
    negate: bool = False


ACCOUNT_MAP: dict[str, Account] = {
    # ------------------------------------------------------------------
    # Bilan, actif (BPA)
    # ------------------------------------------------------------------
    # Le SEUL poste dont le couple est identique dans les quatre plans.
    "assets": Account("BPA", INSTANT, (("1", "Ativo Total"),)),
    # Réservé aux plans à bilan CLASSÉ. Banques et assureurs n'ont pas d'actif
    # courant : c'est l'absence SÉMANTIQUE que `xbrl_facts` documente déjà pour
    # `AssetsCurrent`, et pour la même raison. Aucun repli — additionner des
    # sous-postes reconstruirait un total que l'émetteur a choisi de ne pas
    # publier.
    "assets_current": Account("BPA", INSTANT, (("1.01", "Ativo Circulante"),)),
    "cash_and_equivalents": Account("BPA", INSTANT, (
        ("1.01.01", "Caixa e Equivalentes de Caixa"),  # plan industriel
        ("1.01", "Caixa e Equivalentes de Caixa"),     # plans bancaires
    )),
    # Créances CLIENTS, et pas « Contas a Receber » (`1.01.03`) qui est plus
    # large (clients + autres créances). Miroir exact de l'arbitrage us-gaap, où
    # `ReceivablesNetCurrent` est écarté au profit
    # d'`AccountsReceivableNetCurrent`.
    "accounts_receivable": Account("BPA", INSTANT, (("1.01.03.01", "Clientes"),)),
    "inventory": Account("BPA", INSTANT, (("1.01.04", "Estoques"),)),
    "ppe_net": Account("BPA", INSTANT, (("1.02.03", "Imobilizado"),)),
    "goodwill": Account("BPA", INSTANT, (("1.02.04.02", "Goodwill"),)),
    # ------------------------------------------------------------------
    # Bilan, passif (BPP)
    # ------------------------------------------------------------------
    "liabilities_current": Account("BPP", INSTANT, (("2.01", "Passivo Circulante"),)),
    # QUATRE codes pour un seul poste : le plan industriel le met en `2.03`, les
    # plans bancaires en `2.07`, `2.08` ou `2.05`. Le libellé, lui, ne varie que
    # par le mot « Consolidado » selon le périmètre.
    "stockholders_equity": Account("BPP", INSTANT, (
        ("2.03", "Patrimônio Líquido Consolidado"),
        ("2.03", "Patrimônio Líquido"),
        ("2.07", "Patrimônio Líquido Consolidado"),
        ("2.07", "Patrimônio Líquido"),
        ("2.08", "Patrimônio Líquido Consolidado"),
        ("2.08", "Patrimônio Líquido"),
        ("2.05", "Patrimônio Líquido Consolidado"),
        ("2.05", "Patrimônio Líquido"),
    )),
    "retained_earnings": Account("BPP", INSTANT, (
        ("2.03.05", "Lucros/Prejuízos Acumulados"),
    )),
    "accounts_payable": Account("BPP", INSTANT, (("2.01.02", "Fornecedores"),)),
    "income_taxes_payable": Account("BPP", INSTANT, (
        ("2.01.03.01.01", "Imposto de Renda e Contribuição Social a Pagar"),
    )),
    # `2.01.04` est le TOTAL des emprunts courants — ses enfants sont les
    # emprunts, les débentures et le financement par crédit-bail. C'est donc
    # l'analogue de `DebtCurrent`, pas de `ShortTermBorrowings`.
    "debt_current": Account("BPP", INSTANT, (
        ("2.01.04", "Empréstimos e Financiamentos"),
    )),
    "long_term_debt": Account("BPP", INSTANT, (
        ("2.02.01", "Empréstimos e Financiamentos"),
    )),
    # ------------------------------------------------------------------
    # Résultat (DRE)
    # ------------------------------------------------------------------
    # Le chiffre d'affaires du plan industriel SEUL. Les plans bancaires mettent
    # en `3.01` des « Receitas de Intermediação Financeira », c'est-à-dire un
    # produit d'intérêts et de services BRUT, quand le poste us-gaap des banques
    # (`RevenuesNetOfInterestExpense`) est NET de la charge d'intérêts. Deux
    # bases de mesure : servir l'un sous le nom de l'autre serait le repli
    # « résultat avant impôt » que `xbrl_facts` a retiré pour `operating_income`.
    "revenues": Account("DRE", DURATION, (
        ("3.01", "Receita de Venda de Bens e/ou Serviços"),
    )),
    "gross_profit": Account("DRE", DURATION, (("3.03", "Resultado Bruto"),)),
    # EBIT : avant résultat financier ET avant impôt. Plan industriel seulement —
    # une banque n'a pas de résultat opérationnel au sens GAAP, ce que
    # `xbrl_facts` documente déjà.
    "operating_income": Account("DRE", DURATION, (
        ("3.05", "Resultado Antes do Resultado Financeiro e dos Tributos"),
    )),
    # La casse du deuxième couple n'est pas une coquille : les deux plans
    # bancaires écrivent « antes » et « Antes ». Un `.lower()` global serait plus
    # court et effacerait la seule chose qui distingue deux plans quand leurs
    # libellés ne diffèrent que par là.
    "pretax_income": Account("DRE", DURATION, (
        ("3.07", "Resultado Antes dos Tributos sobre o Lucro"),
        ("3.05", "Resultado antes dos Tributos sobre o Lucro"),
        ("3.05", "Resultado Antes dos Tributos sobre o Lucro"),
        ("3.09", "Resultado Antes dos Tributos sobre o Lucro"),
    )),
    # D274 — LE SIGNE EST RETOURNÉ, et la mesure est dans la fixture du dépôt.
    #
    # La CVM écrit une CHARGE en NÉGATIF ; `us-gaap`/`ifrs-full` et Yahoo
    # l'écrivent en POSITIF. Mesuré le 2026-12-25 sur
    # `tests/fixtures/cvm/dfp_2024.json`, couples (avant-impôt, impôt) :
    #
    #   Petrobras N    177 481 000  /  −52 315 000  ->  taux JUSTE 29,48 %
    #   Petrobras N−1   54 730 000  /  −17 721 000  ->  taux JUSTE 32,38 %
    #
    # Sans retournement, le taux sort NÉGATIF, et la borne [0 ; 0,5] que
    # `/quality` et `/dcf` appliquent tous deux le ramène à **zéro** : le NOPAT
    # devient l'EBIT entier, donc un ROIC surévalué de **+41,80 %** et
    # **+47,88 %** sur ces deux exercices. Un taux d'impôt nul sur un émetteur
    # brésilien bénéficiaire est exactement le genre de chiffre plausible et
    # faux que ce dépôt refuse.
    #
    # LA NÉGATION N'APLATIT RIEN, et c'est ce qui la valide. La même fixture
    # porte des valeurs POSITIVES — 3.08 à +217 383 en face d'un avant-impôt de
    # **−2 084 867**, donc une PERTE : c'est un CRÉDIT d'impôt. Dans la
    # convention XBRL un crédit s'écrit négatif, et `-value` le rend bien à
    # −217 383. La règle respecte les deux conventions parce qu'elle retourne
    # le sens, elle ne force pas un signe.
    "income_tax": Account("DRE", DURATION, (
        ("3.08", "Imposto de Renda e Contribuição Social sobre o Lucro"),
        ("3.06", "Imposto de Renda e Contribuição Social sobre o Lucro"),
        ("3.08", "Provisão para IR e Contribuição Social"),
        ("3.10", "Imposto de Renda e Contribuição Social sobre o Lucro"),
    ), negate=True),
    # Résultat consolidé, minoritaires COMPRIS — l'équivalent de `ProfitLoss` et
    # non de `ProfitLossAttributableToOwnersOfParent`. La part du groupe vit en
    # `3.11.01` et pourrait passer devant, comme côté XBRL ; elle ne le fait pas
    # ici parce que le TOTAL est le seul poste présent dans les quatre plans, et
    # qu'un concept qui changerait de base selon le plan de l'émetteur serait la
    # même faute que le code seul. C'est aussi ce qui explique les 2 à 5 %
    # d'écart mesurés contre la SEC sur les deux banques.
    "net_income": Account("DRE", DURATION, (
        ("3.11", "Lucro/Prejuízo Consolidado do Período"),
        ("3.11", "Lucro ou Prejuízo Líquido Consolidado do Período"),
        ("3.11", "Lucro/Prejuízo do Período"),
        ("3.11", "Lucro ou Prejuízo Líquido do Período"),
        ("3.09", "Lucro/Prejuízo Consolidado do Período"),
    )),
    # ------------------------------------------------------------------
    # Flux de trésorerie (DFC_MI)
    # ------------------------------------------------------------------
    # `6.01` est le seul poste de la DFC dont les trois libellés désignent la
    # MÊME grandeur — le flux net d'exploitation — dans les trois plans. Les 21
    # comptes standardisés de cet état ne couvrent ni le capex, ni les
    # amortissements, ni les dividendes : tout cela vit en lignes LIBRES.
    "operating_cash_flow": Account("DFC_MI", DURATION, (
        ("6.01", "Caixa Líquido Atividades Operacionais"),
        ("6.01", "Caixa Líquido das Atividades Operacionais"),
        ("6.01", "Caixa Líquido Atividades Seguradora/Resseguradora"),
    )),
}


# Les seize concepts de `xbrl_facts.CONCEPTS` que cette source ne rend pas, et
# la raison MESURÉE de chacun. Un « 21 sur 37 » est un résultat ; il ne vaut que
# chiffré poste par poste, et une absence se nomme.
NO_STANDARD_ACCOUNT: dict[str, str] = {
    "liabilities": (
        "aucun poste « total du passif ». `2` est « Passivo Total », c'est-à-dire "
        "le total du BILAN — passif ET capitaux propres : le mapper servirait "
        "`assets` sous le nom `liabilities`. La somme `2.01 + 2.02` serait une "
        "reconstruction, et `xbrl_facts` refuse déjà de reconstruire le passif "
        "par actif − fonds propres (EOG, KO et INTC sortent à null pour ça)"
    ),
    "interest_expense": (
        "`3.06.02 Despesas Financeiras` est la charge financière LARGE (intérêts, "
        "désactualisation, pertes de change) — exactement l'IFRS `FinanceCosts` "
        "que `xbrl_facts` a écarté sur mesure (SAP 2025 : 1 377 M€ contre "
        "492 M€ d'intérêts)"
    ),
    "long_term_debt_current": (
        "aucun poste standardisé : les échéances courantes du long terme ne sont "
        "pas isolées du total des emprunts courants"
    ),
    "short_term_borrowings": (
        "`2.01.04` est le TOTAL des emprunts courants, déjà servi par "
        "`debt_current` ; la composante « hors échéances du long terme » n'existe "
        "pas dans le plan"
    ),
    "capex": (
        "ligne LIBRE de la DFC (`ST_CONTA_FIXA = 'N'`) : « aquisição de "
        "imobilizado » chez 71 émetteurs sur 451, « aquisição de intangível » "
        "chez 63, et une longue queue d'orthographes"
    ),
    "depreciation_amortization": (
        "ligne LIBRE : « depreciação e amortização » (261) et « depreciações e "
        "amortizações » (64) sur 451 — deux graphies pour un même poste, donc une "
        "heuristique de libellé"
    ),
    "share_based_compensation": "ligne LIBRE de la DFC, sans libellé dominant",
    "dividends_paid": (
        "la DFC ne le porte qu'en ligne LIBRE (« dividendos pagos », 119 sur 451). "
        "La DMPL a bien `5.04.06 Dividendos` et `5.04.07 Juros sobre Capital "
        "Próprio` standardisés sur 467 émetteurs — mais c'est un mouvement de "
        "CAPITAUX PROPRES et non un flux de trésorerie, et les deux formes "
        "brésiliennes de distribution devraient être additionnées. Arbitrage "
        "OUVERT, pas une absence de donnée"
    ),
    "share_repurchases": (
        "même cas : `5.04.04 Ações em Tesouraria Adquiridas` existe en DMPL, "
        "mouvement de capitaux propres et non flux de trésorerie"
    ),
    "share_issuance_proceeds": (
        "même cas : `5.04.01 Aumentos de Capital` en DMPL — et une action remise "
        "en paiement d'une acquisition y figure sans rien encaisser"
    ),
    "research_and_development": (
        "aucun poste standardisé : la R&D vit dans les lignes LIBRES sous `3.04`"
    ),
    "sga": (
        "le plan CVM SÉPARE `3.04.01 Despesas com Vendas` (commercial) et "
        "`3.04.02 Despesas Gerais e Administrativas` (structure). Les additionner "
        "reconstruirait le `SellingGeneralAndAdministrative` us-gaap ; servir la "
        "seule composante administrative sous ce nom serait un chiffre voisin et "
        "faux. Conséquence directe : **Beneish reste incalculable** sur ce "
        "périmètre"
    ),
    "shares_outstanding_basic": (
        "aucun nombre MOYEN PONDÉRÉ d'actions dans les CSV ; `composicao_capital` "
        "donne un encours à date, pas une moyenne"
    ),
    "shares_outstanding_diluted": (
        "aucun nombre moyen pondéré DILUÉ non plus. Le dénominateur dilué "
        "n'apparaît que sous le bloc `3.99` du BPA, en lignes LIBRES et par "
        "classe d'actions — et un nombre d'actions y serait soumis au même "
        "défaut d'échelle que `composicao_capital`"
    ),
    "shares_outstanding_end": (
        "`composicao_capital` le porte sur 709 émetteurs sur 709 — et il est "
        "écarté quand même. C'est le seul des dix-neuf CSV **sans colonne "
        "d'échelle**, et ses valeurs ne sont pas homogènes : contrôlé contre le "
        "BPA que la CVM publie elle-même, **183 émetteurs sur 611 déclarent leur "
        "capital en MILLIERS** et 404 à l'unité (Vale : 4 268 720 pour 4,27 "
        "milliards d'actions). Le rattraper demanderait une heuristique d'ordre "
        "de grandeur"
    ),
    "eps_diluted": (
        "le bloc `3.99` existe (« Lucro Diluído por Ação ») mais il est "
        "entièrement en lignes LIBRES, et ses enfants sont des CLASSES d'actions "
        "(`ON`, `PN`, `PNA`…) dont le code n'est pas stable — `3.99.02.01` vaut "
        "`ON` sur 676 lignes et `PN` sur 16"
    ),
}


# Index inverse : `(état, code, libellé)` → nom du concept. Construit une fois,
# à l'import. Un couple ne peut alimenter QU'UN concept — deux concepts qui se
# disputeraient le même couple seraient une faute de conception, pas un
# arbitrage, et l'assertion la rend impossible à introduire par distraction.
PAIR_INDEX: dict[tuple[str, str, str], str] = {}
for _name, _account in ACCOUNT_MAP.items():
    for _code, _label in _account.pairs:
        _key = (_account.statement, _code, _label)
        if _key in PAIR_INDEX:  # pragma: no cover - verrouillé par un test
            raise AssertionError(
                f"couple {_key} réclamé par {PAIR_INDEX[_key]} et par {_name}"
            )
        PAIR_INDEX[_key] = _name


def concept_names() -> tuple[str, ...]:
    return tuple(ACCOUNT_MAP)


def consolidation_of_year(fundamentals: dict[str, Any], year: int) -> str | None:
    """`con`, `ind`, ou `mixed` — pour CET exercice, jamais pour toute l'histoire.

    Les ratios ne viennent que d'un exercice : c'est de celui-là que le drapeau
    doit parler. Calculé sur les dix-sept millésimes, il rendait `mixed` pour
    tout le monde (un émetteur qui ne consolidait pas en 2010 et consolide depuis
    2015), donc il criait toujours et ne disait plus rien.
    """
    scopes = {
        point.get("consolidation")
        for block in (fundamentals.get("concepts") or {}).values()
        for point in block.get("series") or []
        if point.get("year") == year and point.get("consolidation")
    }
    if not scopes:
        return None
    return scopes.pop() if len(scopes) == 1 else "mixed"


def normalize_cnpj(raw: str) -> str:
    """CNPJ sur 14 chiffres, zéros de tête COMPRIS.

    Piège mesuré, et il est silencieux : B3 sert le CNPJ de Banco do Brasil
    comme `"191"`, la CVM comme `"00.000.000/0001-91"`. Un simple retrait des
    non-chiffres donne `191` contre `00000000000191` — deux chaînes pour le même
    numéro, donc un appariement manqué sans le moindre signal.
    """
    kept = re.sub(r"\D", "", raw or "")
    return kept.rjust(14, "0") if kept else ""


def scale_factor(raw: str | None) -> int | None:
    """Le facteur d'échelle de la ligne, ou `None` si la source en dit autre chose."""
    return SCALE_FACTORS.get((raw or "").strip().upper())


def parse_amount(raw: str | None) -> Decimal | None:
    text = (raw or "").strip()
    if not text:
        return None
    try:
        value = Decimal(text)
    except InvalidOperation:
        return None
    return value if value.is_finite() else None


def fiscal_year_of(end: str) -> int | None:
    """L'exercice, DÉRIVÉ de la date de clôture.

    Jamais de l'année du millésime : un millésime porte deux exercices, et
    `DT_REFER` est la date de référence du DOCUMENT. Même piège que le champ
    `fy` des companyfacts, qui porte l'exercice du dépôt et pas celui de la
    donnée.
    """
    try:
        return int(str(end)[:4])
    except (TypeError, ValueError):
        return None


@dataclass
class Counters:
    """Ce que la collecte a écarté, et pourquoi. Aucun écart n'est silencieux."""

    facts_seen: int = 0
    kept: int = 0
    wrong_version: int = 0
    free_form: int = 0
    unmapped_pair: int = 0
    unknown_scale: int = 0
    unreadable_amount: int = 0
    rejected_currency: int = 0
    rejected_ordem: int = 0
    above_float_exactness: int = 0
    scope_ind_skipped: int = 0
    restated: int = 0

    def as_dict(self) -> dict[str, int]:
        return dict(vars(self))


@dataclass
class Collector:
    """Accumule les faits recevables de plusieurs millésimes.

    Usage, et **l'ordre est un invariant vérifié** : pour chaque millésime, on
    déclare d'abord les documents retenus (`note_documents`), puis on pousse les
    faits état par état, périmètre `con` avant `ind` (`begin` puis `feed`). Un
    appel hors séquence lève : le repli `ind` ne peut se décider qu'une fois tout
    le `con` de ce (millésime, état) connu, et un mélange silencieux des deux
    périmètres est exactement le défaut que cette classe existe pour rendre
    impossible.
    """

    # (cnpj, concept) → {exercice: (valeur à l'unité, réception, clôture, périmètre)}
    #
    # La CLÔTURE est stockée et non recalculée depuis l'exercice : 700 des 709
    # déposants de 2024 clôturent au 31 décembre, les **neuf autres** en février,
    # mars ou juin. Fabriquer un `{année}-12-31` aurait daté ces neuf lignes d'un
    # exercice qui n'est pas le leur, et `fiscal_period_end` existe précisément
    # pour que deux lignes du screener distantes de onze mois ne se confondent pas.
    #
    # Le PÉRIMÈTRE est stocké par valeur, et pas seulement par (émetteur, état,
    # millésime). Sans ça, le drapeau de consolidation était calculé sur les
    # dix-sept millésimes à la fois et rendait `mixed` pour **10 émetteurs sur
    # 10** — un émetteur qui ne consolidait pas en 2010 et consolide depuis 2015
    # est « mixte » dans l'histoire sans l'être dans l'exercice servi. Or les
    # ratios ne viennent que d'UN exercice : c'est de celui-là que le drapeau doit
    # parler, sinon il crie toujours et ne dit plus rien.
    values: dict[tuple[str, str], dict[int, tuple[Decimal, str, str, str]]] = field(
        default_factory=lambda: defaultdict(dict)
    )
    # La date de réception la plus récente vue, toutes lignes confondues. C'est
    # l'« as of » RÉEL de la source, et la seule qui ne puisse pas être dans le
    # futur — contrairement à l'année du millésime ou à la clôture servie.
    latest_received: str = ""
    # (cnpj, millésime) → (VERSAO retenue, DT_RECEB de cette version)
    documents: dict[tuple[str, int], tuple[str, str]] = field(default_factory=dict)
    # (cnpj, millésime, état) → périmètre effectivement retenu
    scope_used: dict[tuple[str, int, str], str] = field(default_factory=dict)
    counters: Counters = field(default_factory=Counters)
    _phase: tuple[int, str, str] | None = None
    _con_seen: set[tuple[str, int, str]] = field(default_factory=set)

    # -- l'index du millésime -------------------------------------------
    def note_documents(self, vintage: int, rows: Iterable[dict[str, str]]) -> None:
        """Retient, par émetteur, la VERSAO la plus haute et sa date de réception.

        139 des 709 déposants de 2024 en ont plusieurs. C'est la déduplication
        INTRA-millésime, l'analogue du « dernier `filed` » de `xbrl_facts`.
        """
        best: dict[str, tuple[int, str]] = {}
        for row in rows:
            cnpj = normalize_cnpj(row.get("CNPJ_CIA", ""))
            if not cnpj:
                continue
            try:
                version = int(row.get("VERSAO", ""))
            except (TypeError, ValueError):
                continue
            received = str(row.get("DT_RECEB") or "")[:10]
            current = best.get(cnpj)
            if current is None or version > current[0]:
                best[cnpj] = (version, received)
        for cnpj, (version, received) in best.items():
            self.documents[(cnpj, vintage)] = (str(version), received)

    # -- les faits ------------------------------------------------------
    def begin(self, vintage: int, statement: str, scope: str) -> None:
        if scope not in SCOPES:
            raise ValueError(f"périmètre inconnu : {scope!r}")
        if scope == "ind" and (vintage, statement, "con") != (self._phase or (None,) * 3):
            raise ValueError(
                f"`ind` poussé avant que tout le `con` de ({vintage}, {statement}) "
                "ne soit connu : le repli ne peut pas se décider à l'aveugle"
            )
        self._phase = (vintage, statement, scope)

    def feed(self, row: dict[str, str]) -> None:
        if self._phase is None:
            raise ValueError("`feed` appelé avant `begin`")
        vintage, statement, scope = self._phase
        self.counters.facts_seen += 1

        cnpj = normalize_cnpj(row.get("CNPJ_CIA", ""))
        document = self.documents.get((cnpj, vintage))
        if document is None or row.get("VERSAO") != document[0]:
            self.counters.wrong_version += 1
            return
        received = document[1]

        key = (cnpj, vintage, statement)
        if scope == "con":
            self._con_seen.add(key)
        elif key in self._con_seen:
            # Périmètre consolidé déjà retenu pour cet état : on n'y mêle pas le
            # social. Compté, jamais tu.
            self.counters.scope_ind_skipped += 1
            return

        if row.get("ST_CONTA_FIXA") != "S":
            self.counters.free_form += 1
            return
        if (row.get("ORDEM_EXERC") or "") not in ORDEM_ACCEPTED:
            self.counters.rejected_ordem += 1
            return
        if (row.get("MOEDA") or "").strip().upper() != CVM_CURRENCY_LABEL:
            self.counters.rejected_currency += 1
            return

        concept = PAIR_INDEX.get(
            (statement, row.get("CD_CONTA", ""), row.get("DS_CONTA", ""))
        )
        if concept is None:
            self.counters.unmapped_pair += 1
            return

        factor = scale_factor(row.get("ESCALA_MOEDA"))
        if factor is None:
            # Échelle inconnue → on n'écrit RIEN. Supposer « unité » est
            # exactement le défaut du reverse repo.
            self.counters.unknown_scale += 1
            return
        amount = parse_amount(row.get("VL_CONTA"))
        if amount is None:
            self.counters.unreadable_amount += 1
            return
        value = amount * factor
        # D274 : la convention de signe du concept, DÉCLARÉE dans `ACCOUNT_MAP`.
        # Appliquée ici, donc une seule fois, sur le seul chemin d'écriture.
        if ACCOUNT_MAP[concept].negate:
            value = -value
        if abs(value) >= MAX_EXACT_INTEGER:
            self.counters.above_float_exactness += 1
            return

        end = str(row.get("DT_FIM_EXERC") or "")[:10]
        year = fiscal_year_of(end)
        if year is None:
            self.counters.unreadable_amount += 1
            return

        self.scope_used.setdefault(key, scope)
        if received > self.latest_received:
            self.latest_received = received
        series = self.values[(cnpj, concept)]
        previous = series.get(year)
        if previous is None:
            series[year] = (value, received, end, scope)
            self.counters.kept += 1
            return
        # Déduplication INTER-millésimes : la réception la plus récente gagne.
        # À date égale, la première vue reste — l'ordre des couples de
        # `ACCOUNT_MAP` a déjà tranché par priorité sémantique, et le rouvrir ici
        # ferait dépendre le chiffre de l'ordre de lecture des fichiers.
        if received > previous[1]:
            if previous[0] != value:
                self.counters.restated += 1
            series[year] = (value, received, end, scope)
        self.counters.kept += 1

    # -- la sortie ------------------------------------------------------
    def issuers(self) -> set[str]:
        return {cnpj for cnpj, _concept in self.values}

    def fundamentals(self, cnpj: str) -> dict[str, Any]:
        """La forme de `xbrl_facts.extract_fundamentals`, pour ce seul émetteur.

        `taxonomy` porte `SOURCE` et pas un nom de taxonomie XBRL : il n'y en a
        pas ici, et écrire « ifrs-full » parce que le Brésil applique les IFRS
        laisserait croire que la ligne vient d'un dépôt XBRL. La colonne dit d'où
        vient la donnée, pas quel référentiel comptable l'a produite.
        """
        concepts: dict[str, Any] = {}
        missing: list[str] = []
        years: list[int] = []
        for name, account in ACCOUNT_MAP.items():
            series = self.values.get((cnpj, name)) or {}
            points = [
                {
                    "year": year,
                    "value": float(value),
                    "end": end,
                    "received": received,
                    "consolidation": scope,
                }
                for year, (value, received, end, scope) in sorted(
                    series.items(), reverse=True
                )
            ]
            concepts[name] = {
                "unit": CURRENCY,
                "period_type": account.period_type,
                "series": points,
            }
            if points:
                years.extend(p["year"] for p in points)
            else:
                missing.append(name)
        return {
            "entity_name": None,
            "cnpj": cnpj,
            "taxonomy": SOURCE,
            "currency": CURRENCY,
            "concepts": concepts,
            "coverage": {
                "concepts_requested": len(ACCOUNT_MAP),
                "concepts_with_data": len(ACCOUNT_MAP) - len(missing),
                "missing_concepts": missing,
                "years_min": min(years) if years else None,
                "years_max": max(years) if years else None,
            },
        }
