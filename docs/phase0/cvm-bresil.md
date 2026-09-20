# Phase 0 — le CONTENU des CSV de la CVM, et l'appariement au symbole Yahoo

**Date des mesures** : 2026-09-19. **Base** : `main` à `1574722` (après la PR
#131). **Branche** : `feat/cvm-bresil`.

> `CLAUDE.md` n'est pas versionné. Ce fichier est une **MESURE** ; la décision
> qu'il justifie vit dans `docs/cvm-bresil.md`.

`docs/phase0/screener-hors-us.md` §7 point 7 pose la question et dit pourquoi
elle décide de tout :

> Le CONTENU des deux dumps nationaux. L'existence, la profondeur, le volume et
> la licence de la CVM et d'OpenDART sont mesurés ; **ce qu'ils contiennent
> réellement ne l'est pas**. Personne n'a encore ouvert un CSV de la CVM pour
> vérifier que `DS_CONTA` se mappe sur les 37 concepts du dépôt […] Le
> rapprochement est en plus impossible par identifiant : la CVM indexe par
> **CNPJ**, `universe` par symbole Yahoo. **C'est le prochain travail.**

Ce document y répond. Les chiffres de `screener-hors-us.md` ne sont **pas**
refaits ; trois sont corrigés parce que la mesure directe les contredit.

---

## Synthèse — pour décider sans lire le reste

| question | réponse mesurée |
|---|---|
| **La correspondance** | **21 concepts sur 37**, et les seize absences sont nommées une par une. Couverture de **94 à 100 %** des 709 déposants du millésime 2024 |
| **Le screener** | **les neuf colonnes de ratio sont calculables**, de 95,5 % (`net_margin`) à 99,0 % (`roe`) des déposants |
| **Le piège central** | **le `CD_CONTA` seul est AMBIGU.** Quatre plans de comptes cohabitent sous la même numérotation : `2.03` vaut « capitaux propres » chez 450 industriels et « Provisões » chez 10 banques. La clé est le COUPLE `(code, libellé)` |
| **L'échelle** | lue par ligne, `MIL` ou `UNIDADE`. **0 valeur inconnue sur 8 587 879 faits.** Recoupée BRL contre BRL aux companyfacts SEC des deux banques qui déposent en réaux : **x1,0000 exactement** sur `assets` et `operating_cash_flow` |
| **Le contre-résultat** | **le nombre d'actions est INEXPLOITABLE.** `composicao_capital` est le seul des 19 CSV sans colonne d'échelle, et **183 émetteurs sur 611 y déclarent leur capital en MILLIERS** |
| **L'appariement** | **PROUVÉ par deux identifiants écrits par deux autorités** : 557 déposants concordants, **1 seul désaccord, écarté**. 315 des 423 lignes d'action vivantes de BVMF (**74,5 %**) |
| **La profondeur** | **2009 → 2025, dix-sept exercices**, 1 218 émetteurs distincts. La liste blanche tient sur les seize millésimes sans décrochage |
| **Le coût** | **1 235 requêtes** (17 CVM + 1 218 B3) pour 344 émetteurs servis, soit **3,6 par émetteur**, contre 11,7 par émetteur Yahoo réellement obtenu |
| **Le verdict** | **FEU VERT**, sur un périmètre nommé : les ratios et les montants, pas le nombre d'actions ni Beneish |

**Appels sortants émis par toute cette Phase 0 : 17 vers `dados.cvm.gov.br`,
~2 000 vers B3, 12 vers Yahoo, 2 vers la SEC.** Aucun HTTP 429.

---

## 0. Ce qui a été corrigé dans les chiffres de `screener-hors-us.md`

Trois affirmations ne survivent pas à la mesure directe. Aucune n'invalide sa
conclusion.

| affirmation (§5.3) | mesuré le 2026-09-19 | verdict |
|---|---|---|
| « 2010 à 2025, seize exercices » | **2010 à 2026** : le millésime de l'année courante EXISTE dès le premier dépôt. Dix-sept archives, et **dix-sept exercices** servis (2009-2025), pas seize | à préciser |
| « 709 sociétés dans l'index 2024 » | **709** | juste |
| « couvre les 1 225 émetteurs vivants de BVMF » | **non.** 1 394 lignes BVMF vivantes, dont **670 BDR** et **271 parts de fonds** qui ne peuvent PAS déposer un DFP. Le dénominateur réel est de **423 lignes d'action** | **corrigé, et c'est la correction qui compte** |

La troisième est la plus importante, et elle joue **en faveur** du chantier : un
taux d'appariement de 327/1 394 (23 %) se lit comme un échec, alors que le même
appariement rend **315/423 (74,5 %)** sur la population qui peut répondre. Un
BDR est le certificat d'un titre étranger ; son émetteur ne dépose rien au
Brésil.

---

## 1. LE CONTENU — ce que l'archive porte vraiment

### 1.1 Le millésime 2024, pesé

| mesure | valeur |
|---|---|
| octets compressés | **13 396 371** |
| octets décompressés | **298 210 578** |
| entrées | **19 CSV** |
| lignes d'index | 873 |
| **CNPJ distincts** | **709** |
| CNPJ portant PLUSIEURS versions | **139** |

Les dix-sept millésimes cumulent **~198 Mo** compressés pour ~4,3 Go de CSV.
Encodage **latin-1**, séparateur **point-virgule** — mesuré, pas supposé : un
`utf-8` lève sur « Demonstração » dès la ligne d'en-tête.

### 1.2 La saison de dépôt — mesurée, et c'est elle qui fixe la cadence

Réceptions du millésime 2024 (`DT_RECEB` de l'index) :

| mois | dépôts | part cumulée |
|---|---:|---:|
| ≤ 2025-01 | 18 | 2,1 % |
| 2025-02 | 196 | **24,5 %** |
| 2025-03 | 538 | **86,1 %** |
| 2025-04 | 63 | **93,4 %** |
| 2025-05 | 17 | 95,3 % |
| 2025-06 → 2026-04 | 41 | 100,0 % |

**Premier dépôt reçu le 2024-05-09, dernier le 2026-04-17** : la queue
d'amendements court sur **deux ans**. Une cadence trimestrielle
retéléchargerait 198 Mo deux fois par an pour réécrire les mêmes lignes — le
défaut que `docs/doctrine-donnee-reconstruite.md` reproche à un refresh 13F
planifié entre deux publications SEC.

---

## 2. LE PIÈGE CENTRAL — quatre plans de comptes sous une seule numérotation

C'est le résultat le plus important de ce document, et il est contre-intuitif.

L'intuition est que `CD_CONTA` identifie et que `DS_CONTA` décore. **C'est
l'inverse qui est vrai.** La CVM publie quatre plans standardisés — industriel /
commercial, deux plans bancaires, un plan d'assurance — et le même code y
désigne des postes sans rapport. Mesuré sur le millésime 2024, lignes
`ST_CONTA_FIXA = 'S'` uniquement :

| code | plan industriel | autre plan | émetteurs |
|---|---|---|---|
| `3.08` | **Imposto de Renda** (impôt) | Resultado Líquido das Operações Descontinuadas | 677 / 25 |
| `3.05` | Resultado Antes do Resultado Financeiro (**EBIT**) | Resultado antes dos Tributos (**avant impôt**) | 677 / 25 |
| `2.03` | **Patrimônio Líquido** (capitaux propres) | **Provisões** | 450 / 17 |
| `1.01` | **Ativo Circulante** (actif courant) | Caixa e Equivalentes (**trésorerie**) | 684 / 25 |
| `1.02.04.02` | **Goodwill** | Aplicações no Mercado Aberto | 450 / 18 |
| `3.11` (ind.) | Lucro/Prejuízo do Período (**résultat net**) | **Reversão dos Juros sobre Capital Próprio** | 673 / 11 |
| `2.02.01` | Empréstimos e Financiamentos (**dette LT**) | **Depósitos** | 673 / 29 |

**Un mapping par code seul aurait servi les PROVISIONS d'Itaú sous le nom
« capitaux propres ».** Le ROE calculé dessus ne lève pas : il rend un nombre
plausible. C'est la classe de défaut que ce chantier existe pour éviter — un
bilan faux ne se remarque pas, contrairement à un bilan absent.

**Et les capitaux propres ne sont pas au même code selon le plan** : `2.03`
(industriel), `2.07`, `2.08` ou `2.05` (bancaires). Un mapping par code seul les
aurait tous manqués sauf le premier.

### 2.1 La clé retenue : le couple `(CD_CONTA, DS_CONTA)`

Ce n'est **pas** le rapprochement par proximité de nom que
`docs/cik-entite-vide.md` refuse. Les libellés `ST_CONTA_FIXA = 'S'` sont ceux
du **plan standardisé de la CVM**, pas des intitulés rédigés par l'émetteur :
l'égalité est exacte, sur un vocabulaire contrôlé. C'est la même nature de clé
que `(taxonomie, tag)` côté XBRL, où le tag seul ne suffit pas non plus.

**Liste BLANCHE : tout couple non énuméré est refusé.** Une variante de libellé
apparue dans un millésime futur fait baisser la **couverture** ; elle ne
fabrique pas un chiffre faux. Le dépôt a déjà tranché cette opposition
(`SECURITY_TYPES`) : « une liste noire devient fausse toute seule ; une liste
blanche exige qu'on vienne l'ouvrir ».

Mesure qui éprouve la liste : les fixtures portent **plus de 100 comptes
standardisés NON mappés**, et un test vérifie qu'aucun n'alimente un concept.

---

## 3. LA CORRESPONDANCE — 21 concepts sur 37, poste par poste

Millésime 2024, 709 déposants, exercice de référence **par émetteur** (jamais un
maximum transversal : 700 clôturent au 31 décembre, **neuf** en février, mars ou
juin).

| concept | état | couples retenus | émetteurs | % |
|---|---|---|---:|---:|
| `assets` | BPA | `1` Ativo Total | **709** | 100,0 % |
| `stockholders_equity` | BPP | `2.03` (679) + `2.07` (18) + `2.08` (7) + `2.05` (5) | **709** | 100,0 % |
| `income_tax` | DRE | `3.08` (677) + `3.06` (25) + `3.08` var. (5) + `3.10` (2) | **709** | 100,0 % |
| `cash_and_equivalents` | BPA | `1.01.01` (679) + `1.01` (25) | 704 | 99,3 % |
| `pretax_income` | DRE | `3.07` (677) + `3.05` ×2 (25) + `3.09` (2) | 704 | 99,3 % |
| `net_income` | DRE | `3.11` ×4 (695) + `3.09` (7) | 702 | 99,0 % |
| `operating_cash_flow` | DFC_MI | `6.01` ×3 | 686 | 96,8 % |
| `assets_current` | BPA | `1.01` Ativo Circulante | 684 | 96,5 % |
| `liabilities_current` | BPP | `2.01` Passivo Circulante | 684 | 96,5 % |
| `gross_profit` | DRE | `3.03` Resultado Bruto | 679 | 95,8 % |
| `ppe_net` | BPA | `1.02.03` Imobilizado | 679 | 95,8 % |
| `revenues` | DRE | `3.01` Receita de Venda | 677 | 95,5 % |
| `operating_income` | DRE | `3.05` Antes do Resultado Financeiro | 677 | 95,5 % |
| `long_term_debt` | BPP | `2.02.01` Empréstimos | 677 | 95,5 % |
| `debt_current` | BPP | `2.01.04` Empréstimos | 677 | 95,5 % |
| `inventory` | BPA | `1.01.04` Estoques | 677 | 95,5 % |
| `accounts_receivable` | BPA | `1.01.03.01` Clientes | 677 | 95,5 % |
| `accounts_payable` | BPP | `2.01.02` Fornecedores | 677 | 95,5 % |
| `retained_earnings` | BPP | `2.03.05` Lucros/Prejuízos Acumulados | 677 | 95,5 % |
| `income_taxes_payable` | BPP | `2.01.03.01.01` IR e CS a Pagar | 677 | 95,5 % |
| `goodwill` | BPA | `1.02.04.02` Goodwill | 450 | **63,5 %** |

`goodwill` décroche parce que le poste n'existe pas dans les plans bancaires.

### 3.1 Les seize absences, chacune nommée

| concept | raison mesurée |
|---|---|
| `liabilities` | **aucun poste « total du passif »**. `2` est « Passivo Total » = total du BILAN (passif **et** capitaux propres) : le mapper servirait `assets` sous le nom `liabilities`. `2.01 + 2.02` serait une reconstruction, que `xbrl_facts` refuse déjà |
| `interest_expense` | `3.06.02 Despesas Financeiras` est la charge financière LARGE — exactement l'IFRS `FinanceCosts` écarté sur mesure (SAP 2025 : 1 377 contre 492 M€) |
| `sga` | le plan CVM **sépare** `3.04.01` (commercial) et `3.04.02` (administratif). Les additionner reconstruirait le poste us-gaap ; servir l'un des deux serait un chiffre voisin et faux. **Beneish reste donc incalculable** |
| `capex` | ligne LIBRE : « aquisição de imobilizado » chez 71 sur 451, « aquisição de intangível » chez 63 |
| `depreciation_amortization` | ligne LIBRE : « depreciação e amortização » (261) et « depreciações e amortizações » (64) — deux graphies |
| `dividends_paid` | ligne LIBRE (119 sur 451). La DMPL a `5.04.06` et `5.04.07` standardisés sur 467 émetteurs, mais c'est un mouvement de CAPITAUX PROPRES, pas un flux de trésorerie. **Arbitrage ouvert** |
| `share_repurchases` | `5.04.04` en DMPL, même objection de base de mesure |
| `share_issuance_proceeds` | `5.04.01` en DMPL, et un apport en nature n'encaisse rien |
| `share_based_compensation` | ligne LIBRE, sans libellé dominant |
| `research_and_development` | aucun poste standardisé, lignes LIBRES sous `3.04` |
| `long_term_debt_current` | les échéances courantes du LT ne sont pas isolées |
| `short_term_borrowings` | `2.01.04` est le total, déjà servi par `debt_current` |
| `eps_diluted` | le bloc `3.99` est entièrement en lignes LIBRES, et ses enfants sont des CLASSES d'actions dont le code n'est pas stable — `3.99.02.01` vaut `ON` sur 676 lignes et `PN` sur 16 |
| `shares_outstanding_basic` / `_diluted` | aucun nombre moyen pondéré dans les CSV |
| `shares_outstanding_end` | **cf. §5 — c'est le contre-résultat du chantier** |

### 3.2 Ce que ça rend calculable : les neuf colonnes du screener

Intersection numérateur ∩ dénominateur, même émetteur, même exercice.

| colonne | émetteurs | % |
|---|---:|---:|
| `roe`, `roa`, `net_income_cagr_3y` | **702** | 99,0 % |
| `current_ratio` | 684 | 96,5 % |
| `net_margin`, `operating_margin`, `lt_debt_to_equity`, `revenue_cagr_3y`, `revenue_cagr_5y` | 677 | 95,5 % |

**Les neuf passent**, y compris le `revenue_cagr_5y` que
`screener-hors-us.md` §3.4 déclare **impossible** sur le chemin Yahoo faute de
profondeur. Dix-sept exercices le rendent calculable.

### 3.3 Le périmètre de consolidation

`con` d'abord, `ind` en repli, **par (émetteur, état, millésime)** — jamais
mélangés dans une même ligne, sous peine d'associer un actif consolidé à un
résultat social.

| périmètre retenu | émetteurs (2024) |
|---|---:|
| `con` partout | 463 |
| `ind` partout | 242 |
| **mixte selon l'état** | **4** |

Les quatre mixtes sont comptés et servis en `consolidation: "mixed"`, pas
lissés.

---

## 4. L'ÉCHELLE — lue, jamais supposée, et recoupée

### 4.1 Ce que la source déclare

Chaque ligne porte `ESCALA_MOEDA` : `UNIDADE` ou `MIL`. Les deux **cohabitent
légitimement dans un même fichier** — `BPA_con` 2024 : 61 666 lignes `MIL` et
1 014 `UNIDADE`. Le facteur est donc lu par ligne, jamais déduit de l'en-tête.

Sur les **8 587 879 faits** des dix-sept millésimes :

| compteur | valeur |
|---|---:|
| échelle INCONNUE | **0** |
| devise ≠ `REAL` | **0** |
| montant illisible | **0** |
| au-delà de la précision exacte du `float64` | **0** |

### 4.2 Le contrôle de vraisemblance — BRL contre BRL

yfinance **n'est pas une source en réaux**, et c'est la mesure qui le dit.

| émetteur | concept | clôture | CVM (BRL) | yfinance | rapport |
|---|---|---|---:|---:|---:|
| PETR4 | `assets` | 2023-12-31 | 1 050 888 000 000 | 217 067 000 000 | x4,8413 |
| VALE3 | `assets` | 2023-12-31 | 455 984 000 000 | 94 186 000 000 | **x4,8413** |
| PETR4 | `assets` | 2024-12-31 | 1 124 797 000 000 | 181 645 000 000 | x6,1923 |
| VALE3 | `assets` | 2024-12-31 | 496 325 000 000 | 80 152 000 000 | **x6,1923** |

**Le rapport est IDENTIQUE à la quatrième décimale chez deux émetteurs sans
rapport** — c'est un taux de change (le BRL/USD de ces deux dates), pas un
facteur d'échelle. Deux sociétés indépendantes ne peuvent pas partager un
facteur d'échelle à quatre décimales ; elles peuvent partager un cours. Yahoo
sert ces états en dollars.

**Le contrôle qui tranche est celui des deux banques**, dont les 20-F sont
déposés **en réaux** : les companyfacts SEC servent donc la même devise, sur le
même exercice, par un chemin entièrement distinct (XBRL `ifrs-full` contre CSV
normalisé).

| émetteur | concept | clôture | CVM (BRL) | SEC (BRL) | rapport |
|---|---|---|---:|---:|---:|
| ITUB4 | `assets` | 2023-12-31 | 2 543 100 000 000 | 2 543 100 000 000 | **x1,0000** |
| ITUB4 | `assets` | 2024-12-31 | 2 854 475 000 000 | 2 854 475 000 000 | **x1,0000** |
| ITUB4 | `operating_cash_flow` | 2023-12-31 | 77 493 000 000 | 77 493 000 000 | **x1,0000** |
| ITUB4 | `operating_cash_flow` | 2024-12-31 | 7 069 000 000 | 7 069 000 000 | **x1,0000** |
| BBDC4 | `assets` | 2023-12-31 | 1 927 523 249 000 | 1 927 523 249 000 | **x1,0000** |
| BBDC4 | `operating_cash_flow` | 2024-12-31 | 50 228 485 000 | 50 228 485 000 | **x1,0000** |
| ITUB4 | `stockholders_equity` | 2024-12-31 | 221 284 000 000 | 211 090 000 000 | x1,0483 |
| ITUB4 | `net_income` | 2024-12-31 | 42 128 000 000 | 41 085 000 000 | x1,0254 |
| BBDC4 | `stockholders_equity` | 2024-12-31 | 168 942 492 000 | 168 409 653 000 | x1,0032 |
| BBDC4 | `net_income` | 2024-12-31 | 17 542 153 000 | 17 252 900 000 | x1,0168 |

**L'échelle est confirmée.** Les écarts de 0,3 à 4,8 % sur les capitaux propres
et le résultat net **ne sont pas un défaut d'échelle** : la CVM sert le
consolidé **minoritaires compris**, là où la chaîne `xbrl_facts` préfère la
**part du groupe** (`ProfitLossAttributableToOwnersOfParent`,
`EquityAttributableToOwnersOfParent`). Deux indices le prouvent : les écarts
sont du **même signe** et du **même ordre** chez les deux banques, et ils
portent exactement sur les deux postes qui ont une part minoritaire — un défaut
d'échelle aurait frappé `assets` aussi.

### 4.3 Le piège de nom, rencontré en direct sur ce chemin même

La première version du contrôle désignait le panel par son **nom** :
`"ITAU" in DENOM_CIA`. Elle a retenu **« COMPANHIA ITAUNENSE ENERGIA E
PARTICIPAÇÕES »** (CNPJ 21.254.073/0001-80), 45 M R$ d'actif, au lieu d'Itaú
Unibanco (2 854 Md R$). Le contrôle rendait alors **x0,0000**.

C'est `docs/cik-entite-vide.md` reproduit en direct, **sur le chemin qui
existait précisément pour attraper les chiffres faux** — et il l'aurait fait
tout aussi silencieusement en tombant sur une société de taille voisine. Le
panel est désormais désigné par CNPJ, pris dans l'annuaire B3.

---

## 5. LE CONTRE-RÉSULTAT — le nombre d'actions est inexploitable

`composicao_capital` porte le capital souscrit et les actions en trésorerie pour
**709 émetteurs sur 709 (100 %)**. Il avait été retenu comme le vingt-deuxième
concept, et comme le seul poste « sans question d'unité » — le témoin qui devait
séparer un défaut d'échelle d'un défaut d'appariement.

**C'est le seul des dix-neuf CSV sans colonne `ESCALA_MOEDA`, et c'est le seul
dont les valeurs ne sont pas homogènes.**

### 5.1 La mesure, INTERNE à l'archive

La CVM publie elle-même le bénéfice par action (`3.99.01.01 ON`). Le quotient
`résultat net ÷ nombre d'actions` doit donc tomber dans l'ordre de grandeur de
ce BPA. Aucune source externe n'intervient, donc on ne peut pas suspecter la
référence plutôt que la donnée.

| émetteurs testés (BPA `ON` **et** résultat **et** capital) | **611** |
|---|---:|
| quotient de l'ordre du BPA → capital **à l'unité** | **404** |
| quotient **mille fois** le BPA → capital **en milliers** | **183** |
| ni l'un ni l'autre (classes, pertes, capital nul) | 24 |

**183 émetteurs sur 611 — 30 % — déclarent leur capital en milliers**, dans le
même fichier, le même millésime, sans rien qui les distingue.

Recoupé sur le panel, contre des sources externes :

| symbole | CVM | valeur réelle | rapport |
|---|---:|---:|---:|
| VALE3 | 4 268 720 | 4 255 762 795 | **x997** |
| ITUB4 | 9 748 073 | 9 776 104 515 | **x1003** |
| PETR4 | 12 888 732 761 | 12,89 Md (ON + PN) | **x1** |
| BBDC4 | 10 596 982 928 | 10,60 Md | **x1** |

### 5.2 Pourquoi on ne le rattrape pas

Le rattraper demanderait une règle d'ordre de grandeur — « si le nombre paraît
trop petit, multiplier par mille » — c'est-à-dire exactement l'**heuristique
d'absurdité** que le dépôt proscrit de `/governance` au screener, et pour la
même raison : elle supprimerait de la vraie donnée chez les émetteurs réellement
petits. Le rattraper **par le BPA** serait pire : dériver l'unité d'un poste
depuis un autre dont l'unité n'est pas garantie non plus, sur une ligne LIBRE.

Et l'enjeu se propage : un facteur 1 000 sur un nombre d'actions est un facteur
1 000 sur **tout BPA et toute capitalisation** qui en dériverait. Un capital de
4,3 millions d'actions ne choque personne — c'est la signature exacte du défaut
plausible.

**`shares_outstanding_end` sort donc de la correspondance : 21 concepts, pas
22.**

---

## 6. L'APPARIEMENT — et ce qui le PROUVE

### 6.1 La voie courte, mesurée FAUSSE

La première version dérivait l'émetteur de la **racine** du symbole Yahoo
(`PETR4.SA` → `PETR`) et la cherchait dans `issuingCompany` de l'annuaire B3.

**C'est faux.** Dans cet annuaire, **`EMBR` est « EMBRAST INDÚSTRIA E
COMÉRCIO »** (`marketIndicator` 99, enregistrée et non cotée) — pas Embraer.
**1 604 des 3 525 entrées de l'annuaire portent une racine sans être cotées** :
la racine n'est pas une clé.

> **Correction de fait, 2026-09-20.** Cette mesure écrivait ici « `EMBR3.SA`
> aurait reçu les comptes d'une autre société », ce qui supposait que `EMBR3`
> était le code de négociation d'Embraer. **Il ne l'est pas : Embraer cote
> `EMBJ3`** (ISIN `BREMBJACNOR1`), mesuré par `GetDetail(codeCVM=20087)`, par
> le portefeuille de l'indice IBRA et par l'échec de yfinance sur `EMBR3.SA`.
> `cvm_financial_metrics` porte d'ailleurs `EMBJ3.SA`, et c'est `universe` —
> donc l'amont FinanceDatabase — qui porte `EMBR3.SA` sous le nom « Embraer
> S.A. », avec l'ISIN de l'ADR. La conclusion du paragraphe ne change pas, son
> exemple est plus fort : la voie courte aurait servi les comptes d'EMBRAST
> sous un symbole qui n'existe pas à B3. Cf. `docs/phase0/b3-api.md` §2.4 et
> `docs/phase0/b3-market-cap.md`.

Second piège, mesuré et refermé : **B3 sert le CNPJ de Banco do Brasil comme
`"191"`**, la CVM comme `"00.000.000/0001-91"`. Sans zéro-remplissage à 14
chiffres, `BBAS3` sortait de l'appariement par le CNPJ — retenu par le seul code
CVM, donc **sans son second témoin**.

### 6.2 La méthode retenue — deux identifiants, deux autorités

Le sens est **inversé** : on part des déposants CVM, pas de l'univers. Une
requête `GetDetail` par déposant rend, **dans la même réponse** : les codes de
négociation (`code`, `otherCodes`, chacun avec son ISIN), le `cnpj` et le
`codeCVM`. La CVM écrit les deux derniers dans son propre index.

Le contrôle est donc que **les deux autorités désignent la même société par
leurs deux identifiants**. Ce n'est pas une comparaison de libellés : c'est un
champ écrit par la place **à côté** de l'identifiant — le seul type de preuve
que `docs/cik-entite-vide.md` accepte.

| mesure | valeur |
|---|---:|
| déposants CVM interrogés | **1 218** |
| réponses B3 exploitables | 558 |
| **couples où `codeCVM` et `cnpj` désignent la MÊME société** | **557** |
| **désaccords, ÉCARTÉS** | **1** (codeCVM 6343, TUPY S.A.) |
| déposants sans aucun code de négociation coté | 211 |

**Un désaccord n'est pas tranché, il est écarté.** Un seul sur 558.

### 6.3 Le taux, par famille de code

Le taux unique cachait trois populations. Suffixe numérique, convention publiée
par la place : `3` ordinaire, `4` à `8` préférentielle, `11` unit ou fonds,
`31` à `39` BDR.

| famille | lignes BVMF vivantes | appariées | % |
|---|---:|---:|---:|
| **action (suffixe 3 à 8)** | **423** | **315** | **74,5 %** |
| unit ou part de fonds (11) | 271 | 9 | 3,3 % |
| BDR (31 à 39) | 670 | 1 | 0,1 % |
| autre | 30 | 2 | 6,7 % |

**74,5 % sur la population qui peut répondre.** Un FII ou un ETF ne dépose pas
de DFP de société ; un BDR a un émetteur étranger.

### 6.4 Et dans l'autre sens — la source, ou NOTRE inventaire ?

| mesure | valeur |
|---|---:|
| déposants cotés que nous atteignons | **251** |
| déposants cotés dont toutes nos lignes sont marquées radiées | 1 |
| **déposants cotés totalement ABSENTS de `universe`** | **96** |

Les 96 sont des sociétés **bien cotées et bien déposantes** que notre univers
ignore : Azul, Americanas, Grupo Casas Bahia, Allos, Auren, Azzas 2154, Brava
Energia, Brisanet… C'est un trou de **notre** inventaire, pas de la CVM —
symétrique du `universe.delisted` non fiable que `screener-hors-us.md` §2.4 a
mesuré (`RPS.L`, racheté en 2023, y est `false`).

~~**Conséquence chiffrée** : un `refresh_universe` à jour ferait passer la
couverture de **251 à ~347 émetteurs**, sans une seule requête de plus côté
CVM.~~

> **Mesurée FAUSSE, 2026-09-20.** La tranche BVMF d'`universe` est
> rigoureusement identique au `SAO.csv` amont (**1 454 = 1 454**, différence
> symétrique vide dans les deux sens) et **les 180 symboles manquants sont
> absents de l'amont, les 180 sans exception**. Un refresh écrirait **0 ligne**,
> et le run forcé du 2026-09-19 l'a confirmé : 92 s de travail réel, 112 688
> lignes réécrites, **zéro ligne brésilienne ajoutée**. La prédiction reposait
> sur une inférence — « ces sociétés sont absentes, donc notre instantané est en
> retard » — jamais testée. Le trou est celui de FinanceDatabase. Mesures :
> `docs/phase0/b3-univers-capitalisation.md` §1.4, décision :
> `docs/cvm-bresil.md` point ouvert n° 3.

---

## 7. LA PROFONDEUR — dix-sept exercices, et la liste blanche tient

Couverture par millésime des neuf concepts qui portent le screener :

| millésime | émetteurs | `revenues` | `net_income` | `assets` | `equity` | `op. cash flow` |
|---|---:|---:|---:|---:|---:|---:|
| 2010 | 663 | 620 | 641 | 660 | 663 | 624 |
| 2013 | 650 | 603 | 625 | 649 | 649 | 626 |
| 2016 | 625 | 583 | 601 | 625 | 625 | 608 |
| 2019 | 670 | 628 | 646 | 670 | 670 | 645 |
| 2021 | **765** | 724 | 753 | 765 | 765 | 740 |
| 2024 | 709 | 677 | 702 | 709 | 709 | 686 |
| 2025 | 666 | 640 | 662 | 666 | 666 | 645 |

**Aucun décrochage sur seize ans.** Un plan de comptes qui aurait changé en 2013
aurait fait tomber la couverture des millésimes anciens sans rien casser, et le
CAGR 5 ans annoncé aurait été faux.

| mesure | valeur |
|---|---:|
| millésimes lus | **17** (2010 → 2026) |
| **années d'exercice couvertes** | **2009 → 2025, soit 17 années** |
| émetteurs distincts, tous millésimes | **1 218** |
| dates de fin d'exercice distinctes | 75 |
| **retraitements détectés entre millésimes** | **17 052** |

Chaque millésime porte **deux** exercices (`ÚLTIMO` et son comparatif
`PENÚLTIMO`) : le recouvrement ne sert pas la profondeur mais le **contrôle**,
et c'est lui qui rend un retraitement visible — exactement les trois ans de
comparatifs d'un 10-K côté SEC.

### 7.1 Le millésime de l'année courante existe, et il est presque vide

Mesuré : `dfp_cia_aberta_2026.zip` est un ZIP valide de l'archive, et il ne
porte que **8 déposants** — la saison de l'exercice 2026 n'aura lieu qu'au
premier trimestre 2027.

**Ce n'est pas anecdotique : c'est un faux vert évité.** La première version de
l'ingestion prenait « le millésime le plus récent » comme référence
d'appariement. Elle réduisait donc le périmètre de 1 218 déposants à **8**,
**sans lever et sans qu'aucun compteur ne crie** — les 1 210 autres sortaient en
`unmatched_issuers`, ce qui ressemble trait pour trait à un problème
d'appariement. « Le plus récent » et « le plus complet » ne sont pas le même
millésime. L'ingestion prend désormais l'**union** des index.

---

## 8. LE COÛT, ET LE RAPPORT AU CHEMIN YAHOO

| | CVM + B3 | Yahoo hors US (§3.1 de `screener-hors-us.md`) |
|---|---|---|
| requêtes | **1 235** (17 + 1 218) | 326 940 |
| émetteurs servis | **344** | ~27 850 |
| **requêtes par émetteur servi** | **3,6** | **11,7** |
| profondeur | **17 exercices** | 4 exercices |
| durée | **622 s** (70 s de parse, 551 s d'appariement) | 4,0 h |
| disque | **0 octet** | 116 Mo en base |
| `revenue_cagr_5y` | **calculable** | **impossible** |

L'appariement domine le temps, et il est borné par sa **pause de politesse**
envers B3 (0,20 s), pas par le calcul. B3 n'est pas un régulateur du dépôt :
elle n'a ni `SEC_LIMITER`, ni `FINRA_LIMITER`, ni `CFTC_LIMITER`, et la règle
« un limiteur par régulateur, sans exception de commodité » interdit d'emprunter
celui d'un autre.

**Aucun octet ne touche le disque** : chaque millésime est téléchargé en
mémoire, digéré, puis libéré. L'empreinte est celle d'un millésime — 13,6 Mo au
pire — et non des 198 Mo cumulés. C'est ce qui permet de planifier le job sur
Railway sans rouvrir la question du disque éphémère qui maintient
`quarterly_bulk` en manuel.

---

## 9. CE QUE JE N'AI PAS MESURÉ

1. **La couverture des exercices anciens par émetteur.** La profondeur
   collective est de 17 ans ; **la profondeur d'un émetteur donné ne l'est
   pas** — une société introduite en 2021 n'a pas de CAGR 5 ans. Les colonnes
   `years_min` / `years_max` la portent par ligne, mais sa distribution n'a pas
   été mesurée.
2. **La qualité des 183 émetteurs en milliers** au-delà du nombre d'actions.
   Rien ne dit que leur seul défaut soit là — les états, eux, portent
   `ESCALA_MOEDA` et sont donc sûrs, mais le recoupement n'a été fait que sur
   quatre émetteurs.
3. **Le coût d'une jointure au screener.** `app/routes/screener.py` appartient à
   un autre chantier et n'a pas été touché. Une colonne indexée de plus dans un
   `LEFT JOIN` ne se suppose pas gratuite — `name` n'est déjà pas indexé et le
   screener fait un parcours séquentiel sur 112 671 lignes.
4. **L'ITR trimestriel de la CVM**, qui existe au même endroit
   (`.../ITR/DADOS/`) et n'a pas été sondé. Il donnerait une fraîcheur
   trimestrielle là où le DFP est annuel.
5. **Les 211 déposants sans code de négociation coté.** Ce sont des sociétés
   enregistrées à la CVM sans être cotées en actions (émetteurs de débentures,
   sociétés fermées) — la nature exacte n'a pas été vérifiée une par une.
6. **La stabilité de l'API B3 dans le temps.** Elle n'est pas documentée
   publiquement, n'annonce aucun quota, et son point d'entrée `GetDetail` rend
   du JSON doublement encodé — trois signes d'une interface interne. Elle peut
   changer sans préavis.

---

## 10. REPRODUIRE LES MESURES

`scripts/measure_cvm_bresil.py`, **lecture seule**, cinq sous-commandes :

```bash
python -m scripts.measure_cvm_bresil inventory --archive dfp_cia_aberta_2024.zip --out inventaire.txt
python -m scripts.measure_cvm_bresil mapping   --archive dfp_cia_aberta_2024.zip --out correspondance.txt
python -m scripts.measure_cvm_bresil scale     --archive dfp_cia_aberta_2024.zip --out echelle.txt
python -m scripts.measure_cvm_bresil match     --archive dfp_cia_aberta_2024.zip --out appariement.txt --b3-cache b3.json
python -m scripts.measure_cvm_bresil depth     --archives dfp_2010.zip,…,dfp_2025.zip --out profondeur.txt
```

Quatre propriétés à ne pas perdre en le modifiant :

- **les archives sont lues en FLUX**, jamais décompressées sur disque ;
- **`scale` désigne son panel par CNPJ**, jamais par nom — c'est le chemin qui
  s'est fait prendre une fois (§4.3) ;
- **`match` écrit son cache B3** (`--b3-cache`) : une relecture n'émet aucun
  appel, et le nombre d'appels émis est dans la sortie ;
- **toute sortie va dans un fichier UTF-8**, jamais dans un `print` : la console
  Windows est en cp1252 et « PETRÓLEO BRASILEIRO » lèverait `UnicodeEncodeError`
  au milieu d'un run — entre la mesure et sa lecture.
