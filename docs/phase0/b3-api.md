# Phase 0 — « le Brésil par l'API B3 » : la surface de l'API

> **Provenance.** Ce document a été produit le 2026-09-20 dans le scratchpad de
> la session qui l'a mesuré, hors du dépôt. Il est recopié ici **verbatim** par
> la branche `feat/b3-market-cap` : le scratchpad ne survit pas à la session,
> **cette copie fait foi**. Ses artefacts bruts (`calls.jsonl`, `registry.json`,
> `shares.json`, `crosscheck.json`, `indices.json`, `strata.json`,
> `probe1.json`) n'ont pas été versionnés ; ce que le dépôt rejoue à leur place
> est `python -m scripts.extract_b3_fixtures`, qui refige les fiches réelles
> citées ici dans `tests/fixtures/b3/`.
>
> La décision qui s'appuie dessus est `docs/b3-market-cap.md`, et les mesures du
> chantier lui-même `docs/phase0/b3-market-cap.md`.
>
> **Une seule correction de fait a été portée depuis** : `GetDetail` de la
> racine `EMBR` rend une fiche VIDE, et `GetListedSupplementCompany{EMBR}` passe
> les deux témoins du §4.4. Cf. `docs/phase0/b3-market-cap.md` §2.

> Mesure du 2026-09-20. **Lecture seule** : aucune écriture dans
> `C:\Users\daoud\dev\finterminal-back`, aucun commit, aucune écriture en base.
> Tous les artefacts bruts sont dans le scratchpad de la session,
> `.../scratchpad/b3/` (`calls.jsonl`, `registry.json`, `shares.json`,
> `crosscheck.json`, `indices.json`, `strata.json`, `probe1.json`).
>
> Le point ouvert n°6 de `docs/cvm-bresil.md` qualifiait l'API B3 d'« interface
> interne fragile » — **qualifiée, jamais chiffrée**. Ce document la chiffre, et
> nomme explicitement ce qu'il n'a PAS mesuré.

---

## 0. Le client, et le budget réellement dépensé

Le client est **celui de `scripts/refresh_cvm_bresil.py`**, fonction `b3_detail`,
recopié sans modification de comportement : mêmes en-têtes
(`Accept: application/json`, `User-Agent: finterminal-cvm`), même encodage
base64 du corps JSON dans le CHEMIN d'URL, même lecture du charset dans
l'en-tête, même double `json.loads`, même pause de **0,20 s** entre appels.
Ajouté pour la seule mesure : un compteur d'appels, la latence par appel, les
en-têtes de réponse, un journal JSONL et un **plafond dur à 150 requêtes**.

| | |
|---|---:|
| requêtes émises, toutes destinations B3 confondues | **138** |
| dont HTTP 200 | **114** |
| dont HTTP 404 | **24** — *toutes* des sondes de noms d'endpoints inexistants |
| erreurs réseau (timeout, RST, DNS) | **0** |
| plafond de mission | 150 |

**Aucun HTTP 429, aucun 5xx, aucune coupure.** Aucune requête n'a été émise
sans la pause de 0,20 s.

---

## 1. La surface réelle de l'API — 9 points d'entrée qui répondent, 21 qui n'existent pas

### 1.1 Méthode

21 noms plausibles ont été sondés sur `listedCompaniesProxy/CompanyCall/` avec
un corps générique `{"codeCVM":"9512","issuingCompany":"PETR","language":"pt-br"}`,
puis 11 URL sur d'autres proxys de `sistemaswebb3-listados.b3.com.br`. Un nom
absent rend **HTTP 404 avec 0 octet** — le contrôle est donc net, et une sonde
témoin volontairement absurde (`GetNothingAtAllXyz`) rend bien 404.

### 1.2 Ce qui répond — tableau complet

| # | point d'entrée | clé d'entrée mesurée | double-encodé | forme | octets mesurés |
|---|---|---|:--:|---|---:|
| 1 | `listedCompaniesProxy/CompanyCall/GetInitialCompanies` | `{language, pageNumber, pageSize}` | **non** | `{page, results[]}` | 5 968 (pageSize 20) |
| 2 | `listedCompaniesProxy/CompanyCall/GetDetail` | `{codeCVM, language}` | **OUI** | objet | 1 106 (PETR) |
| 3 | `listedCompaniesProxy/CompanyCall/GetListedSupplementCompany` | **`{issuingCompany, language}`** | **OUI** | **liste** de 1 | 8 284 (PETR) |
| 4 | `listedCompaniesProxy/CompanyCall/GetListedCashDividends` | **`{tradingName, language, pageNumber, pageSize}`** | non | `{page, results[]}` | 6 598 (20 lignes) |
| 5 | `indexProxy/indexCall/GetPortfolioDay` | `{index, segment, language, pageNumber, pageSize}` | non | `{header, page, results[]}` | 10 195 (IBOV, 76 l.) |
| 6 | `indexProxy/indexCall/GetTheoricalPortfolio` | `{index, segment, language}` | non | `{header, page, results[]}` | 8 502 (IBOV, 76 l., **sans pagination**) |
| 7 | `indexProxy/indexCall/GetStockIndex` | `{index, language, pageNumber, pageSize}` | non | `{header, page, results[]}` | 1 982 |
| 8 | `fundsProxy/fundsCall/GetListedFundsSIG` | `{typeFund, pageNumber, pageSize}` | non | `{page, results[]}` | **84 — `totalRecords: 0`** |
| 9 | `fundsProxy/fundsCall/GetDetailFundSIG` | `{typeFund, identifierFund}` | non | corps `""` | **2** |

**Ni clé, ni compte, ni cookie, ni `Referer`, ni `Origin`.** Les 114 réponses
200 ont été obtenues avec les deux seuls en-têtes du client du dépôt.

### 1.3 Les 21 noms qui n'existent pas (404, 0 octet)

`GetListedHeaderQuotation`, `GetListedStockDividends`, `GetListedSubsidiary`,
`GetListedSecurityDocuments`, `GetListedPreviousDocuments`, `GetListedDocuments`,
`GetListedCorporateEvents`, `GetVerifyIfExistsCVMFile`, `GetListedSectors`,
`GetCompaniesBySector`, `GetListedCompaniesBySector`, `GetListedSegments`,
`GetInitialCompaniesBDR`, `GetInitialBDR`, `GetListedBDR`, `GetInitialFunds`,
`GetListedFunds`, `GetListedIndexes`, `GetNothingAtAllXyz`, plus
`BDRProxy/BDRCall/GetInitialBDR`, `listedETFsProxy/…` et `listedFundsProxy/…`
(2 598 octets de page d'erreur Cloudflare).

**Conséquences directes, chacune un « non » chiffré :**

- **Aucun endpoint « sociétés par secteur ».** Le secteur est un CHAMP de
  l'annuaire (`segment`, `segmentEng`, 91 valeurs distinctes mesurées), pas un
  filtre de requête. On filtre côté client, sur l'annuaire entier.
- **Aucun endpoint « événements corporate ».** Les splits/bonus
  (`stockDividends`) et les souscriptions (`subscriptions`) sont des sous-objets
  de `GetListedSupplementCompany` (#3), pas un point d'entrée.
- **Aucun endpoint BDR dédié.** Les BDR sont des LIGNES de l'annuaire (#1),
  marquées par `typeBDR` (cf. §3.3).
- **Aucun endpoint de cotation** (`GetListedHeaderQuotation` → 404). **B3 ne
  sert donc pas de prix par cette voie** : mesuré, pas supposé.

### 1.4 Extrait réel, abrégé — `GetDetail` (codeCVM 9512)

```json
{"issuingCompany":"PETR","companyName":"PETROLEO BRASILEIRO S.A. PETROBRAS",
 "tradingName":"PETROBRAS","cnpj":"33000167000101",
 "industryClassification":"Petróleo. Gás e Biocombustíveis / … / Exploração. Refino e Distribuição",
 "industryClassificationEng":null,"website":"www.petrobras.com.br",
 "hasQuotation":"S","status":"A","marketIndicator":"17","market":"BOVESPA NIVEL 2",
 "code":"PETR4","codeCVM":"9512","lastDate":"18/09/2026 23:35:06",
 "otherCodes":[{"code":"PETR3","isin":"BRPETRACNOR9"},
               {"code":"PETR4","isin":"BRPETRACNPR6"},
               {"code":"PETR-DEB62","isin":"BRPETRDBS092"}],
 "hasEmissions":false,"hasBDR":false,"typeBDR":null,"dateQuotation":"20/07/1977"}
```

**`GetDetail` ne porte AUCUN nombre d'actions.** C'est la raison pour laquelle
le chantier CVM ne l'avait pas trouvé : il n'avait interrogé que ce point
d'entrée.

### 1.5 Extrait réel, abrégé — `GetListedSupplementCompany` (`issuingCompany: "PETR"`)

```json
[{"stockCapital":"205.431.960.490,52","quotedPerSharSince":"23/06/2000",
  "commonSharesForm":"Escritural","preferredSharesForm":"Escritural",
  "hasCommom":"BRADESCO","hasPreferred":"BRADESCO","roundLot":"100",
  "tradingName":"PETROBRAS   ",
  "numberCommonShares":"7.442.231.382",
  "numberPreferredShares":"5.446.501.379",
  "totalNumberShares":"12.888.732.761",
  "code":"PETR","codeCVM":"9512","segment":"N2",
  "cashDividends":[{"assetIssued":"BRPETRACNOR9","paymentDate":"21/12/2026",
     "rate":"0,47156696000","relatedTo":"Anual/2026","approvedOn":"06/08/2026",
     "isinCode":"BRPETRACNOR9","label":"DIVIDENDO","lastDatePrior":"21/08/2026"}, …24],
  "stockDividends":[{"assetIssued":"BRPETRACNOR9","factor":"100,00000000000",
     "approvedOn":"25/04/2008","label":"DESDOBRAMENTO","lastDatePrior":"25/04/2008"}, …6],
  "subscriptions":[…]}]
```

### 1.6 Extrait réel, abrégé — `GetPortfolioDay` (IBOV)

```json
{"header":{"date":"21/09/26","text":"Quantidade Teórica Total","part":"100,000",
           "reductor":"14.030.209,70866077","theoricalQty":"93.803.750.400"},
 "page":{"pageNumber":1,"pageSize":120,"totalRecords":76,"totalPages":1},
 "results":[{"cod":"ABEV3","asset":"AMBEV S/A","type":"ON",
             "part":"2,393","theoricalQty":"4.043.349.180"}, …]}
```

### 1.7 Le double encodage, mesuré endpoint par endpoint

`json.loads` rend une `str` sur **2 des 9** points d'entrée seulement :
`GetDetail` (29/29 réponses non vides) et `GetListedSupplementCompany` (26/26).
Les sept autres rendent un objet du premier coup. **Le double `loads` du dépôt
est donc nécessaire ET non universel** : l'appliquer inconditionnellement est
sans risque (le code du dépôt teste `isinstance(decoded, str)`), mais un client
qui le ferait en dur casserait sur `GetInitialCompanies`.

### 1.8 Le charset : la dissymétrie documentée dans le dépôt NE SE REPRODUIT PAS

`scripts/refresh_cvm_bresil.py` et `scripts/measure_cvm_bresil.py` affirment tous
deux, en commentaire, que « `GetInitialCompanies` annonce `utf-8`,
`GetDetail` sert du `ISO-8859-1` ».

**Mesuré le 2026-09-20 : les 114 réponses 200, `GetDetail` compris (30 appels),
déclarent `charset=utf-8`, et le décodage UTF-8 produit 0 caractère de
remplacement U+FFFD sur l'ensemble.** `"Petróleo"` et `"BRASIL. BOLSA. BALCÃO"`
reviennent intacts.

Ce n'est **pas** une invitation à retirer la lecture du charset : elle ne coûte
rien et elle est la seule chose qui rendrait un basculement de la source
indolore. C'est une mise à jour de fait — la justification écrite dans le dépôt
ne décrit plus le comportement observé.

---

## 2. LE NOMBRE D'ACTIONS ET LE FLOTTANT — le point décisif

### 2.1 Réponse : OUI pour le nombre d'actions, avec une échelle NON ambiguë

`GetListedSupplementCompany` sert **trois** nombres par émetteur —
`numberCommonShares` (ON), `numberPreferredShares` (PN), `totalNumberShares` —
au format brésilien (`.` = milliers, `,` = décimales), **en unités d'actions**.

**10 émetteurs demandés, 10 servis, 0 échec.**

| ticker | racine B3 | ON | PN | total B3 | yfinance `sharesOutstanding` | total / yf | **classe / yf** |
|---|---|---:|---:|---:|---:|---:|---:|
| PETR4 | PETR | 7 442 231 382 | 5 446 501 379 | 12 888 732 761 | 5 446 501 379 | 2,366 | **1,0000** |
| VALE3 | VALE | 4 439 159 752 | 12 | 4 439 159 764 | 4 255 762 795 | 1,043 | 1,0431 |
| ITUB4 | ITUB | 5 617 742 977 | 5 409 126 215 | 11 026 869 192 | 5 404 129 565 | 2,040 | **1,0009** |
| ABEV3 | ABEV | 15 484 664 889 | 0 | 15 484 664 889 | 15 416 486 524 | 1,004 | 1,0044 |
| BBAS3 | BBAS | 5 730 834 040 | 0 | 5 730 834 040 | 5 708 873 364 | 1,004 | 1,0038 |
| B3SA3 | B3SA | 5 046 500 000 | 0 | 5 046 500 000 | 4 980 651 092 | 1,013 | 1,0132 |
| WEGE3 | WEGE | 4 197 317 998 | 0 | 4 197 317 998 | 4 195 829 691 | **1,000** | 1,0004 |
| **EMBJ3** | EMBJ | 740 465 044 | 0 | 740 465 044 | *(yfinance muet, cf. §2.4)* | — | — |
| RENT3 | RENT | 1 082 620 720 | 41 638 625 | 1 124 259 345 | 1 064 036 631 | 1,057 | 1,0175 |
| SUZB3 | SUZB | 1 264 117 615 | 0 | 1 264 117 615 | 1 231 560 722 | 1,026 | 1,0264 |

**Il n'y a pas de facteur 1 000. Il n'y a pas de facteur 10. L'écart maximal
est de 4,3 %** (VALE3), et il est du bon ordre pour deux instantanés pris à
des dates différentes.

Les deux lignes qui tranchent définitivement la question d'échelle sont les
deux tickers à double classe :

- **PETR4 : `numberPreferredShares` = 5 446 501 379 = `sharesOutstanding`
  yfinance, À L'ACTION PRÈS.** Ratio 1,0000000.
- **ITUB4 : 5 409 126 215 contre 5 404 129 565, soit 0,09 % d'écart.**

Un ratio de 1,0000 sur dix chiffres significatifs n'est pas compatible avec une
échelle ambiguë. Le `total / yf` de 2,366 et 2,040 sur ces deux lignes n'est pas
une erreur : **B3 sert ON + PN, yfinance sert la classe cotée.** Ce sont deux
définitions, toutes deux justes, et le payload B3 les sépare explicitement.

### 2.2 Contre-mesure indépendante : la capitalisation

`totalNumberShares × cours de clôture` contre `marketCap` yfinance, même jour :

| ticker | prix | total × prix | `marketCap` yfinance | ratio |
|---|---:|---:|---:|---:|
| PETR4 | 48,50 | 6,251e11 | 6,627e11 | 0,943 |
| VALE3 | 73,37 | 3,257e11 | 3,122e11 | 1,043 |
| ITUB4 | 42,33 | 4,668e11 | 4,666e11 | **1,000** |
| ABEV3 | 15,38 | 2,382e11 | 2,371e11 | 1,004 |
| BBAS3 | 23,20 | 1,330e11 | 1,324e11 | 1,004 |
| B3SA3 | 17,59 | 8,877e10 | 8,761e10 | 1,013 |
| WEGE3 | 51,78 | 2,173e11 | 2,173e11 | **1,000** |
| RENT3 | 36,20 | 4,070e10 | 3,999e10 | 1,018 |
| SUZB3 | 47,99 | 6,067e10 | 5,910e10 | 1,026 |

**Neuf ratios sur neuf dans [0,943 ; 1,043].** Le 0,943 de PETR4 vient de ce que
les deux classes ne cotent pas au même prix ; les deux autres écarts au-dessus
de 2 % (VALE, SUZB) sont des différences de date d'instantané.

**C'est la différence de nature avec la CVM.** `docs/cvm-bresil.md` mesure 183
émetteurs sur 611 déclarant en milliers sans rien qui les distingue : la CVM
publie un nombre dont **l'unité n'est pas dans la donnée**. B3 publie le même
nombre **dans une seule unité, la même pour les 10 émetteurs vérifiés**, et le
recoupement externe le confirme deux fois (par action et par capitalisation).

### 2.3 Le FLOTTANT — non servi directement, mais un substitut MESURÉ existe

**`GetListedSupplementCompany` ne porte AUCUN champ de flottant.** Les 17 clés
servies sont exhaustivement : `stockCapital`, `quotedPerSharSince`,
`commonSharesForm`, `preferredSharesForm`, `hasCommom`, `hasPreferred`,
`roundLot`, `tradingName`, `numberCommonShares`, `numberPreferredShares`,
`totalNumberShares`, `code`, `codeCVM`, `segment`, `cashDividends`,
`stockDividends`, `subscriptions`. Aucune ne s'appelle free float, et aucune
n'en est une.

**Le substitut est `theoricalQty` des portefeuilles d'indice** (`indexProxy`) :
la quantité théorique d'un indice B3 est la quantité **ajustée du flottant**.
Confronté au `floatShares` de yfinance :

| ticker | `theoricalQty` IBRA | yfinance `floatShares` | qty / float |
|---|---:|---:|---:|
| WEGE3 | 1 460 506 056 | 1 460 526 357 | **1,000** |
| B3SA3 | 4 985 893 391 | 4 996 849 041 | 0,998 |
| ABEV3 | 4 043 349 180 | 4 078 765 240 | 0,991 |
| SUZB3 | 608 216 821 | 650 948 213 | 0,934 |
| ITUB4 | 5 337 898 685 | 5 850 079 289 | 0,912 |
| VALE3 | 4 262 140 818 | 3 964 157 917 | 1,075 |
| BBAS3 | 2 842 760 965 | 2 587 375 586 | 1,099 |
| RENT3 | 976 910 862 | 857 777 672 | 1,139 |
| PETR4 | 4 410 957 710 | 8 053 266 891 | 0,548 |

**WEGE3 à 1,000 (20 301 actions d'écart sur 1,46 Md) dit que Yahoo lit la même
source pour au moins un titre.** Les autres s'en écartent de −8,8 % à +13,9 % ;
PETR4 à 0,548 est de nouveau l'écart de PÉRIMÈTRE classe/émetteur, pas une
erreur.

**Ce que ce substitut coûte, et c'est la limite qui tranche : la couverture.**

| indice | requêtes | lignes servies |
|---|---:|---:|
| IBOV (`GetPortfolioDay`, pageSize 120) | 1 | **76** |
| IBRA (`GetPortfolioDay`, 2 pages) | 2 | **148** |
| IBOV (`GetTheoricalPortfolio`, sans pagination) | 1 | 76 |

IBRA **contient les 76 lignes d'IBOV** (0 manquant, vérifié) et couvre
**144 émetteurs distincts**. Face aux ~570 émetteurs `type=1` de l'annuaire
(§3), **le flottant n'est disponible que pour un quart de l'univers au plus**,
et uniquement pour les lignes indicielles.

**NON MESURÉ** : la liste complète des indices servis par `indexProxy`
(`GetListedIndexes` rend 404 ; je n'ai pas cherché d'autre nom) — donc je ne
peux pas dire si un indice plus large qu'IBRA existe. Je n'ai pas non plus
mesuré la méthode de calcul de `reductor` ni ce que `part` vaut exactement.

### 2.4 Trouvaille de bord, qui coûte cher si on l'ignore : **EMBR3 n'existe pas**

Le ticker demandé par la mission, `EMBR3`, **n'est pas le code de négociation
d'Embraer.** Mesuré trois fois, de trois façons indépendantes :

1. `GetDetail(codeCVM=20087)` → `companyName: "EMBRAER S.A."`, `code: "EMBJ3"`,
   `otherCodes: [{"code":"EMBJ3","isin":"BREMBJACNOR1"}]`, `market: "NOVO MERCADO"`.
2. Le portefeuille IBRA porte **`EMBJ3`**, et aucune ligne commençant par `EMBR`.
3. `yfinance.Ticker("EMBR3.SA").info` lève **`AttributeError`** — le seul des
   dix à échouer.

Et la racine `EMBR` de l'annuaire appartient à **« EMBRAST INDÚSTRIA E COMÉRCIO »**
(codeCVM 917848, `marketIndicator: 99`, non cotée) — exactement le piège que
`docs/cvm-bresil.md` §6.1 avait mesuré dans l'autre sens.

**B3 est ici la seule des trois sources à être juste.** C'est un argument pour
elle qu'aucune mesure de couverture n'aurait produit.

---

## 3. L'ANNUAIRE COMME SOURCE D'UNIVERS

### 3.1 Ce que l'annuaire rend, et à quel prix

| | |
|---|---:|
| lignes servies | **3 525** |
| `codeCVM` distincts | **3 525** (clé primaire de fait) |
| CNPJ distincts | 3 199 |
| CNPJ vides | **9** |
| requêtes à `pageSize=120` | **30** |
| pages en échec | **0** |
| latence médiane d'une page | 0,301 s |
| durée totale de l'annuaire (pause comprise) | **~15 s** |

**Le piège de pagination, et il est SILENCIEUX.** `pageSize` ≥ 150 rend
**HTTP 200, 91 octets, `results: []`, `totalRecords: null`, `totalPages: null`**.
Mesuré à 150, 200, 250, 300, 500, 1 000, 2 000 et 5 000 : toutes vides, toutes
en 200. `pageSize=120` (la valeur du dépôt) et `pageSize=20` fonctionnent.
**Un client qui « optimiserait » en montant la page obtiendrait un annuaire vide
sans aucune erreur.** La borne exacte est entre 120 et 150 — **non mesurée plus
finement**, faute de budget.

### 3.2 Ce que porte chaque ligne — 13 champs, aucun code de négociation

`codeCVM`, `issuingCompany` (racine 4 lettres), `companyName`, `tradingName`,
`cnpj`, `marketIndicator`, `typeBDR`, `dateListing`, `status`, `segment`,
`segmentEng`, `type`, `market`.

- **`segment` / `segmentEng` = le secteur**, 91 valeurs distinctes
  (`Electric Utilities` 70, `Real Estate` 42, `Banks` 20, `Toll Roads and
  Highways` 21, `Water Utilities` 18…). `Not Classified` domine (2 969 lignes),
  parce que les non-cotées ne sont pas classées.
- **`market` = le segment de gouvernance**, et il est SERVI : `NM` (Novo
  Mercado) **180**, `N1` **21**, `N2` **21**, `MB` (Bovespa Mais) **20**,
  `CMP` 3, `DRE`/`DR1`/`DR2`/`DR3` 335 (BDR), vide 2 945.
- **`status` ne distingue rien : il vaut `A` sur les 3 525 lignes.** L'annuaire
  est un annuaire d'actifs, pas un historique. **Il ne dit donc pas ce qui est
  radié** — mais il ne LISTE pas les radiés, ce qui est la propriété utile.
- **`dateListing` vaut `31/12/9999` sur 2 494 lignes** : une sentinelle, pas une
  date. Ne jamais la lire comme telle.
- **AUCUN code de négociation.** `PETR4` n'est nulle part dans l'annuaire :
  il faut **un `GetDetail` par société** pour l'obtenir.

### 3.3 Action / BDR / fonds — deux sur trois sont tranchés DANS la donnée

**BDR : oui, sans ambiguïté, et par trois champs concordants.** 335 lignes
portent `typeBDR` ∈ {`DRE` 321, `DR1` 9, `DR3` 3, `DR2` 2}. Sur un échantillon
de 5, les trois signaux concordent 5/5 : `typeBDR` non vide, **`cnpj` VIDE**
(l'émetteur est étranger), et un code de négociation à suffixe `39`
(`BEPU39`, `BLPX39`, `BSDY39`, `BIEI39`, `BEGD39`). Le `BDR_SUFFIX_RE` du dépôt
reste juste, **et l'annuaire permet désormais de trancher AVANT le `GetDetail`**.

**Fonds (FII) : non — ils ne sont PAS dans cet annuaire.** `"FUNDO"` ou `"FII"`
apparaît dans **0 des 3 525** `companyName`. Le point d'entrée dédié existe
(`fundsProxy/fundsCall/GetListedFundsSIG`, HTTP 200) mais rend
**`totalRecords: 0` sur les cinq corps sondés** (`typeFund` 7, 20, 34, en
entier et en chaîne, avec et sans `identifierFund`). **Le vocabulaire d'entrée
de cet endpoint n'a PAS été trouvé : c'est un non-mesuré, pas un zéro.**

**Action : oui, par `hasQuotation` — mais seul `GetDetail` le porte.** L'annuaire
n'a pas ce champ. Échantillon stratifié, 25 `GetDetail` :

| strate | lignes | échantillon coté (`hasQuotation == "S"`) | codes alphanumériques trouvés |
|---|---:|:--:|---|
| `type=1` avec `market` (NM/N1/N2/MB/CMP) | 231 | **5/5** | `BEEF3`+`BEEF11`, `OPCT3`, `RAIZ4`, `DEXP3`+`DEXP4`, `BMKS3` |
| `type=1` sans `market` | 339 | **2/5** | `KLAS3` ; 1 ligne cotée sans code alphanumérique (débenture seule) |
| `type=7`, `marketIndicator=99` | 1 603 | **0/5** | aucun |
| `type=7`, `marketIndicator=1` | 1 002 | **0/5** | aucun |
| `typeBDR` non vide | 335 | **5/5** | `*39` |
| `type=6`/`type=99` | 12 | **non échantillonné** | — |

**Estimation, et son honnêteté statistique.** Point d'estimation :
**231 + ~136 + 0 + 0 + 335 ≈ 702 lignes cotées**, dont **~367 sociétés** et
**335 BDR**. Mais à n=5 par strate, **l'intervalle de Wilson à 95 % va de 360 à
1 959** : il est trop large pour conclure. Les 10 tirages combinés sur les
2 605 lignes `type=7` donnent 0/10, dont la borne haute de Wilson reste à
27,8 %, soit jusqu'à 724 cotées non détectées. **Je n'ai donc PAS mesuré le
nombre exact de sociétés cotées ; je l'ai borné.** Le lever coûte **3 525
`GetDetail`, soit ~12 minutes à 0,20 s** — c'est le seul chiffre exact possible,
et il est bon marché.

### 3.4 Confrontation au trou de `universe` (§6.3 de `docs/cvm-bresil.md`)

| | notre `universe` (mesuré par le chantier CVM) | annuaire B3 (mesuré ici) |
|---|---:|---:|
| lignes BVMF « vivantes » | 1 394 | — |
| lignes d'action | 423 | ~480 estimées (367 sociétés × 1,3 code) |
| BDR | 670 | **335 exactement** |
| parts de fonds | 271 à 283 | **0 — absents de l'annuaire** |
| déposants CVM cotés absents | **96** | sans objet |

**L'annuaire B3 ne comble PAS le trou de 96 tel quel** : il ne se joint à
`universe` que par le code de négociation, qu'il ne porte pas. En revanche il
**contient** ces 96 sociétés (Azul, Americanas, Allos…) avec leur `codeCVM` et
leur CNPJ, et le `GetDetail` de chacune rend les codes. **Le trou est donc
comblable, en une requête par société.**

**Le contre-sens du BDR est le résultat le plus dérangeant** : `universe`
en porte **670**, B3 en déclare **335**. L'un des deux est faux d'un facteur 2.
**NON MESURÉ** : lequel — je n'ai pas interrogé la base de production, la
mission l'interdit.

---

## 4. LA FRAGILITÉ, CHIFFRÉE

### 4.1 Latence — elle n'est PAS le problème

Sur les 114 réponses 200 :

| | |
|---|---:|
| **médiane** | **0,248 s** |
| p90 | 0,365 s |
| minimum | 0,189 s |
| maximum | **2,749 s** (un `GetDetail`) |

Par point d'entrée : `GetInitialCompanies` méd. 0,301 s (n=39, max 1,151),
`GetDetail` méd. 0,224 s (n=30, max 2,749), `GetListedSupplementCompany`
méd. 0,244 s (n=27, max 0,921), `GetPortfolioDay` méd. 0,248 s (n=5), `GetListedCashDividends` méd. 0,231 s (n=3).

**La pause de politesse de 0,20 s est du même ordre que la latence** : le coût
d'un parcours complet est donc d'environ **0,45 s par société**, pas 0,20.
3 525 sociétés ≈ **26 minutes**, une fois par an.

### 4.2 Taux d'échec

| | |
|---|---:|
| erreurs réseau (timeout / RST / DNS) | **0 / 138** |
| HTTP 5xx | **0 / 138** |
| HTTP 429 | **0 / 138** |
| HTTP 404 involontaires | **0** (les 24 sont des sondes de noms inexistants) |
| pages d'annuaire manquées sur 30 | **0** |
| `GetDetail` sans réponse sur 30 | **0** |
| `GetListedSupplementCompany` sans réponse sur 27 | **0** |

**Sur cette session, le taux d'échec de l'API est nul.** C'est une mesure d'un
jour, sur 138 requêtes, à 0,20 s d'intervalle. **NON MESURÉ** : le comportement
en rafale sans pause, la stabilité sur plusieurs jours, et la tolérance à une
ingestion de plusieurs milliers de requêtes d'affilée — le dépôt en a déjà émis
1 218 en 551 s le 2026-09-19 sans incident, c'est le seul point de comparaison.

### 4.3 En-têtes de quota : **AUCUN**

Les 16 en-têtes servis sur les 114 réponses 200 sont, sans exception :
`Date`, `Content-Type`, `Content-Length`, `Connection`, `Set-Cookie` (×2,
`dtCookie`, un cookie Dynatrace), `Strict-Transport-Security`,
`X-XSS-Protection`, `X-Content-Type-Options`, `Content-Security-Policy`,
`Referrer-Policy`, `Server-Timing`, `cf-cache-status` (`DYNAMIC`),
`Server` (`cloudflare`), `CF-RAY`, `alt-svc`.

**Zéro en-tête de débit** : pas de `X-RateLimit-*`, pas de `Retry-After`, pas de
`RateLimit-Remaining`, pas de `X-Quota-*`. **Il n'existe aucun moyen, dans la
réponse, de savoir de combien de budget on dispose.** C'est l'écart exact avec
FINRA, dont `record-max-limit`, `response-payload-max-size` et les 1 200 req/min
par IP sont lus dans les en-têtes. Ici, **un plafond ne se découvrira qu'en le
franchissant** — et Cloudflare est en frontal, donc la sanction probable est un
blocage d'IP, pas un 429 poli.

### 4.4 Comportement sur entrée inconnue — **trois faux verts, dont un GRAVE**

C'est la vraie fragilité, et elle n'est pas la disponibilité.

| appel | HTTP | corps | ce que ça VAUT |
|---|:--:|---|---|
| `GetDetail{codeCVM:"999999"}` | **200** | `"{}"` → `{}` | honnête : objet vide |
| `GetDetail{codeCVM:"ZZZZ"}` | **200** | `"{}"` → `{}` | honnête |
| `GetDetail{}` (corps vide) | **200** | `""` → non-JSON | dégradé mais détectable |
| `GetListedSupplementCompany{codeCVM:"9512"}` | **200** | 2 octets, vide | **la bonne clé est `issuingCompany`, pas `codeCVM`** |
| `GetInitialCompanies{pageSize:5000}` | **200** | `results: []`, `totalRecords: null` | **faux vert silencieux** |
| **`GetListedSupplementCompany{issuingCompany:"ZZZZ"}`** | **200** | **une fiche complète** | **FAUX VERT GRAVE** |
| **`GetListedSupplementCompany{issuingCompany:"QQQQQQ"}`** | **200** | **une autre fiche complète** | **FAUX VERT GRAVE** |

Les deux derniers, en clair :

```json
// issuingCompany = "ZZZZ"
[{"stockCapital":"1,00","tradingName":"ISIN GENERIC","roundLot":"1",
  "numberCommonShares":"1","numberPreferredShares":"1","totalNumberShares":"2",
  "code":"ZZZZ","codeCVM":"0","segment":"BOLSA","cashDividends":[], …}]

// issuingCompany = "QQQQQQ"  (6 lettres, racine inexistante)
[{"stockCapital":"1,00","tradingName":"ETF QQQQ    ","preferredSharesForm":"Escritural",
  "hasPreferred":"VORTX DTVM LTDA.","roundLot":"1",
  "numberCommonShares":"0","numberPreferredShares":"30.000","totalNumberShares":"30.000",
  "code":"QQQQ","codeCVM":"0","segment":"BOLSA", …}]
```

**`GetListedSupplementCompany` ne dit JAMAIS « inconnu ». Il apparie par
PRÉFIXE et rend la fiche d'autre chose.** `QQQQQQ` a été rabattu sur l'ETF
`QQQQ`. Une ingestion qui prendrait `totalNumberShares` sans garde écrirait
**30 000 actions** sur un émetteur qui n'existe pas, en HTTP 200, sans aucun
signal — exactement le faux vert que le dépôt proscrit, et exactement la forme
du défaut qui a coûté « 709 requêtes pour 0 appariement » au chantier CVM.

**La garde est à deux témoins, et elle est dans la donnée** : rejeter toute
fiche dont **`codeCVM == "0"`** ou dont **`code` ≠ la racine demandée**. Les
deux fiches bidon portent `codeCVM: "0"` ; la fiche PETR porte `codeCVM: "9512"`
et `code: "PETR"`, tous deux vérifiables contre l'annuaire. **C'est le même
principe que l'appariement à deux identifiants du §6 de `docs/cvm-bresil.md`.**

### 4.5 Le nombre d'actions n'est PAS daté

Le payload ne porte **aucune date d'arrêté** du nombre d'actions.
`quotedPerSharSince` est la date de première cotation (23/06/2000 pour PETR),
pas celle du décompte ; `lastDate` de `GetDetail` (`18/09/2026 23:35:06`) date la
FICHE, pas les actions.

Conséquence assumée : un nombre d'actions B3 est **un instantané non daté**.
Pour une capitalisation c'est acceptable ; pour un BPA historique par action,
non. **NON MESURÉ** : la fréquence de mise à jour de ce nombre — il faudrait
deux relevés espacés, ce qu'une session ne peut pas faire.

### 4.6 Une valeur aberrante, nommée plutôt que lissée

`issuingCompany = "LIGH"` (Light S.A., codeCVM 8036, `type=1`, coté) rend
`totalNumberShares = 1.435.708.144.124` — **1 435 milliards d'actions**, trois
ordres de grandeur au-dessus de tous les autres. Sa fiche `GetDetail` ne porte
**aucun code alphanumérique** (une seule ligne, une débenture).

**Je n'ai PAS vérifié ce chiffre contre une source externe** (yfinance n'a pas
été interrogé dessus). Il est rapporté parce qu'il existe : toute ingestion doit
prévoir qu'une fiche B3 puisse porter un nombre invraisemblable, et le **servir
tel quel plutôt que l'écrêter**, comme le dépôt le fait pour les ROE de 649 %.

---

## 5. CE QUE ÇA COÛTERAIT — le chiffrage du chemin complet

| étape | requêtes | durée à 0,45 s/req |
|---|---:|---:|
| annuaire complet (`pageSize=120`) | **30** | 15 s |
| `GetDetail` sur les 3 525 lignes → codes + ISIN + `hasQuotation` | **3 525** | **26 min** |
| `GetDetail` sur le seul périmètre plausible (`type=1` ∪ `typeBDR` = 905) | 905 | 7 min |
| `GetListedSupplementCompany` sur les ~570 `type=1` → actions | **570** | 4 min |
| flottant IBRA (2 pages) | **2** | 1 s |
| dividendes d'un émetteur (`GetListedCashDividends`, 343 lignes PETR à 20/page) | 18 | 8 s |

**Univers complet + actions + flottant indiciel : ~4 127 requêtes, ~31 minutes,
une fois par an.** À comparer aux **326 940 appels Yahoo** de
`docs/phase0/screener-hors-us.md` et aux **1 235 requêtes** de l'ingestion CVM
actuelle.

---

## 6. CE QUI N'A PAS ÉTÉ MESURÉ — liste close

1. **La borne exacte de `pageSize`** entre 120 et 150.
2. **Le nombre exact de sociétés cotées** : estimé sur 5 tirages par strate,
   intervalle de Wilson [360 ; 1 959] — trop large pour conclure. Coût du
   chiffre exact : 3 525 `GetDetail`.
3. **Le vocabulaire d'entrée de `fundsProxy/fundsCall/GetListedFundsSIG`** :
   il répond 200 et sert 0 ligne sur les cinq corps sondés. Les FII sont donc
   **non mesurés**, pas absents.
4. **La liste des indices** servis par `indexProxy` : `GetListedIndexes` rend
   404, aucun autre nom n'a été cherché. Donc pas de réponse à « existe-t-il un
   indice plus large qu'IBRA ».
5. **Le comportement en rafale** : aucune requête n'a été émise sans la pause de
   0,20 s. Le plafond de débit, s'il existe, n'a pas été approché.
6. **La stabilité dans le temps** : une seule session, le 2026-09-20.
7. **La fréquence de mise à jour du nombre d'actions** : impossible en une
   session.
8. **La valeur LIGH de 1 435 Md d'actions** : rapportée, non recoupée.
9. **Lequel de `universe` (670 BDR) ou de B3 (335 BDR) a raison** : la base de
   production n'a pas été interrogée, la mission l'interdit.
10. **`GetStockIndex`** : appelé une fois (200, 1 982 octets), **contenu non
    inspecté**.
11. **Le champ `cont` de `GetTheoricalPortfolio`** et le `reductor` des indices :
    servis, non interprétés.
12. **Les prix** : B3 n'en sert pas par cette voie (`GetListedHeaderQuotation`
    → 404), donc rien à mesurer — mais je n'ai pas cherché d'autre proxy de
    cotation.

---

## 7. CE QUE ÇA CHANGE POUR LE POINT OUVERT N°6

Le point ouvert disait : « interface interne fragile, sans repli ; si elle
disparaît, l'appariement disparaît avec elle ».

**Deux des trois signes invoqués tiennent, le troisième s'est déplacé.**

- « **sans quota annoncé** » — **confirmé et aggravé** : zéro en-tête de débit
  sur 114 réponses. On ne peut pas savoir où est le mur avant de le heurter, et
  Cloudflare est en frontal.
- « **JSON doublement encodé** » — **confirmé, et circonscrit** : 2 endpoints
  sur 9, toujours les mêmes.
- « **non documentée publiquement** » — **confirmé**, mais la fragilité réelle
  mesurée n'est PAS la disponibilité (0 échec sur 138 requêtes, médiane 248 ms).
  **C'est qu'elle rend 200 sur des entrées fausses**, et une fois sur une fiche
  d'une AUTRE entité. Le risque n'est pas qu'elle tombe ; c'est qu'elle réponde.

Et la dépendance n'est plus seulement un pont d'appariement : **B3 est la seule
des trois sources testées à savoir qu'Embraer cote sous `EMBJ3`.**
