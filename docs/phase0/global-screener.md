# Screener mondial (`yf.screen`) — la mesure

Mesuré le **2026-10-04**. Sonde : `scripts/measure_global_screener.py`, modes
positionnels `criteres`, `categories`, `places`, `pannes`, `bornes`, `unites`,
`base`, `tout`. Bibliothèque : **yfinance 0.2.66** (le dépôt épingle
`yfinance>=0.2.50,<0.3`).

Tout chiffre servi par la route `/api/v1/screener/global`, par son OpenAPI ou
par `docs/global-screener.md` est dans ce fichier. C'est la règle du dépôt
depuis le 2026-10-04 : aucun chiffre servi sans sa mesure commitée.

---

## 1. Combien de critères, exactement

L'arborescence annonçait « ~190 critères gratuits ». **C'est faux, et d'un
facteur deux.** Mode `criteres` :

| grandeur | mesure |
| --- | --- |
| entrées brutes dans `EQUITY_SCREENER_FIELDS` | **90** |
| noms UNIQUES (`forward_dividend_yield` est listé deux fois, sous `profitability` et sous `cash_flow`) | **89** |
| dont catégoriels (`region`, `sector`, `industry`, `exchange`, `peer_group`) | **5** |
| dont nom CONCATÉNÉ, refusé par Yahoo | **1** |
| critères numériques utilisables tels quels | **83** |
| critères numériques après récupération des deux `neteps` | **85** |

Donc **85**, pas 190. Et le `~190` n'est pas une approximation prudente : il
n'existe aucune liste de 190 critères, ni dans `yfinance.const`, ni du côté de
Yahoo pour `quoteType: EQUITY`.

## 2. Le bug `netepsbasic` / `netepsdiluted` : mesuré, et pire qu'annoncé

Le brief disait « bogués dans la bibliothèque ». Le mécanisme exact, mesuré :

`yfinance.const.EQUITY_SCREENER_FIELDS["income_statement"]` contient **une
seule chaîne** là où il en faut deux, faute d'une virgule :

```
netepsbasic.lasttwelvemonthsnetepsdiluted.lasttwelvemonths
```

Trois faits mesurés, dans cet ordre :

1. **Yahoo REFUSE ce nom** quand on le donne comme champ de tri :
   `400 — sort field is not a field: netepsbasic.lasttwelvemonthsnetepsdiluted.lasttwelvemonths`.
   C'est le seul des 89 noms annoncés que Yahoo refuse ; les 88 autres sont de
   vrais champs.
2. **Mais en FILTRE, Yahoo l'IGNORE EN SILENCE.**
   `region=fr` seul rend **7 549** lignes ;
   `region=fr` + `GT(nom_concaténé, −1e15)` rend **7 549** lignes aussi.
   Le filtre n'est pas appliqué, et rien dans la réponse ne le dit : statut
   200, pas de champ d'erreur. C'est un faux vert de la famille B3
   (`pageSize >= 150` → `200` avec `results: []`), mais dans l'autre sens : il
   ne cache pas des lignes, il en LAISSE PASSER.
3. **Les deux vrais champs existent et répondent.**
   `netepsbasic.lasttwelvemonths` → **515** lignes sur `region=fr`.
   `netepsdiluted.lasttwelvemonths` → **515** lignes.
   Ils sont inatteignables par `EquityQuery`, dont le validateur ne connaît que
   la chaîne collée.

Conséquence de doctrine, plus large que les deux champs : **un nom de critère
inconnu de Yahoo n'est pas une erreur, c'est un filtre perdu.** Mesure de
contrôle (mode `pannes`) : `GT("zzz_pas_un_champ", −1e15)` sur `region=fr` rend
**7 549**, soit le périmètre entier. Un screener qui relaie un nom de champ
venu de l'appelant élargit donc sa réponse au lieu de la refuser.

## 3. Les critères qui ne répondent pas

Mode `criteres`, trois oracles par critère : `sortField` (Yahoo connaît-il le
nom), `GT(champ, −1e15)` (combien de lignes portent une valeur),
`GT(champ, +1e15)` (doit rendre 0 ; rendre le total signifierait que le filtre
est ignoré).

- **`criteres_ignores_en_silence = 0`** sur les 85. Aucun des 85 n'est un
  filtre fantôme : la borne impossible rend 0 pour tous.
- **`criteres_en_panne = 1`** :
  `consecutive_years_of_dividend_growth_count` rend **HTTP 500 — OpenSearch
  error**, sur `region=fr` comme sur `region=us`, avec une borne large comme
  avec une borne impossible. Il est annoncé par la bibliothèque, accepté comme
  champ de tri, et **inutilisable comme filtre**.
- **`criteres_vides_hors_us = 5`**, tous de la famille du short interest, à
  **0 ligne** sur `region=fr` et bien remplis sur `region=us` :

  | critère | `region=fr` | `region=us` |
  | --- | --- | --- |
  | `short_interest.value` | 0 | 7 584 |
  | `days_to_cover_short.value` | 0 | 7 570 |
  | `short_interest_percentage_change.value` | 0 | 7 555 |
  | `short_percentage_of_float.value` | 0 | 6 249 |
  | `short_percentage_of_shares_outstanding.value` | 0 | 6 872 |

  Aucun n'est vide des deux côtés : c'est une couverture **américaine
  seulement**, pas un critère mort.

### 3 bis. La couverture des 84 critères qui répondent

Lignes PORTANT une valeur, par critère. `region=fr` fait **7 549** lignes,
`region=us` **20 199**. Le 85ᵉ critère
(`consecutive_years_of_dividend_growth_count`) est absent du tableau parce
qu'il rend un 500. Les comptes de volume et de cours dérivent d'une minute à
l'autre (`totalsharesoutstanding` relevé à 619 puis 620 à vingt minutes
d'écart) : ils datent la mesure, ils ne la contredisent pas.

| critère | `region=fr` | `region=us` |
| --- | --- | --- |
| `altmanzscoreusingtheaveragestockinformationforaperiod.lasttwelvemonths` | 423 | 12 715 |
| `avgdailyvol3m` | 650 | 19 619 |
| `basicepscontinuingoperations.lasttwelvemonths` | 515 | 18 202 |
| `beta` | 586 | 17 383 |
| `bookvalueshare.lasttwelvemonths` | 513 | 18 338 |
| `capitalexpenditure.lasttwelvemonths` | 483 | 14 387 |
| `cashfromoperations.lasttwelvemonths` | 497 | 17 405 |
| `cashfromoperations1yrgrowth.lasttwelvemonths` | 462 | 15 417 |
| `currentratio.lasttwelvemonths` | 526 | 17 245 |
| `days_to_cover_short.value` | **0** | 7 570 |
| `dayvolume` | 7 541 | 19 779 |
| `dilutedeps1yrgrowth.lasttwelvemonths` | 504 | 17 008 |
| `dilutedepscontinuingoperations.lasttwelvemonths` | 515 | 18 195 |
| `ebit.lasttwelvemonths` | 553 | 17 192 |
| `ebitda.lasttwelvemonths` | 532 | 14 377 |
| `ebitda1yrgrowth.lasttwelvemonths` | 521 | 13 662 |
| `ebitdainterestexpense.lasttwelvemonths` | 519 | 13 069 |
| `ebitdamargin.lasttwelvemonths` | 529 | 13 010 |
| `ebitinterestexpense.lasttwelvemonths` | 531 | 14 353 |
| `environmental_score` | 126 | 3 004 |
| `eodprice` | 651 | 19 897 |
| `eodvolume` | 651 | 19 897 |
| `epsgrowth.lasttwelvemonths` | 497 | 16 969 |
| `esg_score` | 215 | 5 601 |
| `fiftytwowkpercentchange` | 651 | 19 697 |
| `forward_dividend_per_share` | 272 | 6 237 |
| `forward_dividend_yield` | 598 | 15 766 |
| `governance_score` | 126 | 3 004 |
| `grossprofit.lasttwelvemonths` | 576 | 16 244 |
| `grossprofitmargin.lasttwelvemonths` | 551 | 14 496 |
| `highest_controversy` | 59 | 1 311 |
| `intradaymarketcap` | 619 | 19 851 |
| `intradayprice` | 7 549 | 20 199 |
| `intradaypricechange` | 7 549 | 20 199 |
| `lastclose52weekhigh.lasttwelvemonths` | 578 | 18 299 |
| `lastclose52weeklow.lasttwelvemonths` | 578 | 18 299 |
| `lastclosemarketcap.lasttwelvemonths` | 578 | 18 298 |
| `lastclosemarketcaptotalrevenue.lasttwelvemonths` | 572 | 15 355 |
| `lastclosepriceearnings.lasttwelvemonths` | 515 | 17 959 |
| `lastclosepricetangiblebookvalue.lasttwelvemonths` | 513 | 18 098 |
| `lastclosetevebit.lasttwelvemonths` | 520 | 15 547 |
| `lastclosetevebitda.lasttwelvemonths` | 507 | 13 346 |
| `lastclosetevtotalrevenue.lasttwelvemonths` | 515 | 12 932 |
| `leveredfreecashflow.lasttwelvemonths` | 459 | 14 888 |
| `leveredfreecashflow1yrgrowth.lasttwelvemonths` | 447 | 14 115 |
| `ltdebtequity.lasttwelvemonths` | 505 | 13 525 |
| `netdebtebitda.lasttwelvemonths` | 507 | 14 502 |
| `netepsbasic.lasttwelvemonths` | 515 | 18 205 |
| `netepsdiluted.lasttwelvemonths` | 515 | 18 205 |
| `netincome1yrgrowth.lasttwelvemonths` | 572 | 17 288 |
| `netincomeis.lasttwelvemonths` | 580 | 18 553 |
| `netincomemargin.lasttwelvemonths` | 574 | 15 517 |
| `operatingcashflowtocurrentliabilities.lasttwelvemonths` | 470 | 16 541 |
| `operatingincome.lasttwelvemonths` | 580 | 18 535 |
| `pctheldinsider` | 600 | 17 429 |
| `pctheldinst` | 600 | 17 440 |
| `pegratio_5y` | 466 | 6 227 |
| `peratio.lasttwelvemonths` | 515 | 17 959 |
| `percentchange` | 7 549 | 20 199 |
| `pricebookratio.quarterly` | 477 | 18 135 |
| `quarterlyrevenuegrowth.quarterly` | 526 | 14 396 |
| `quickratio.lasttwelvemonths` | 523 | 17 107 |
| `returnonassets.lasttwelvemonths` | 542 | 17 011 |
| `returnonequity.lasttwelvemonths` | 542 | 17 174 |
| `returnontotalcapital.lasttwelvemonths` | 515 | 15 884 |
| `short_interest.value` | **0** | 7 584 |
| `short_interest_percentage_change.value` | **0** | 7 555 |
| `short_percentage_of_float.value` | **0** | 6 249 |
| `short_percentage_of_shares_outstanding.value` | **0** | 6 872 |
| `social_score` | 126 | 3 004 |
| `totalassets.lasttwelvemonths` | 551 | 18 391 |
| `totalcashandshortterminvestments.lasttwelvemonths` | 546 | 18 044 |
| `totalcommonequity.lasttwelvemonths` | 551 | 18 516 |
| `totalcommonsharesoutstanding.lasttwelvemonths` | 515 | 18 376 |
| `totalcurrentassets.lasttwelvemonths` | 551 | 18 290 |
| `totalcurrentliabilities.lasttwelvemonths` | 549 | 18 419 |
| `totaldebt.lasttwelvemonths` | 551 | 18 517 |
| `totaldebtebitda.lasttwelvemonths` | 503 | 13 659 |
| `totaldebtequity.lasttwelvemonths` | 519 | 15 881 |
| `totalequity.lasttwelvemonths` | 551 | 18 516 |
| `totalrevenues.lasttwelvemonths` | 574 | 15 750 |
| `totalrevenues1yrgrowth.lasttwelvemonths` | 566 | 14 880 |
| `totalsharesoutstanding` | 620 | 19 854 |
| `unleveredfreecashflow.lasttwelvemonths` | 459 | 14 888 |

Lecture d'ensemble, et c'est la vraie limite de cette source hors US :
`region=fr` compte **7 549** lignes mais seulement **651** portent un cours de
clôture et **574** un chiffre d'affaires. Le gros du périmètre français de
Yahoo est fait de certificats et de lignes sans comptes. La couverture
fondamentale n'est donc PAS de 7 % d'un marché : elle est de ~90 % des lignes
qui sont de vraies sociétés cotées, et le `total` d'une région est le mauvais
dénominateur.

## 4. Les valeurs catégorielles DÉCLARÉES, confrontées à Yahoo

Mode `categories`. Chaque valeur annoncée par `EQUITY_SCREENER_EQ_MAP` est
envoyée seule et son total relevé. Une valeur à 0 est un **zéro muet** : statut
200, aucune erreur, aucune ligne.

| champ | valeurs déclarées | à zéro |
| --- | --- | --- |
| `region` | 59 | **9** |
| `exchange` | 82 | **8** |
| `sector` | 11 | **0** |
| `industry` | 145 | **56** |
| `peer_group` | 103 | **21** |

Soit, par soustraction, les valeurs que la route accepte : **50** régions
(59 − 9), **74** codes de place (82 − 8), **11** secteurs et **89** libellés
d'industrie (145 − 56).

- `region` mortes : `co`, `lk`, `pe`, `ph`, `pk`, `ru`, `sr`, `sw`, `vn`.
  (`sw` n'est pas la Suède — c'est `se`, qui rend 1 160.)
- `exchange` mortes : `BER`, `CXI`, `FKA`, `OEM`, `PHP`, `PHS`, `SAP`, `YHD`.
- `industry` : les 56 mortes ont perdu leur ponctuation dans la table de la
  bibliothèque — `Oil Gas Integrated` au lieu de `Oil & Gas Integrated`,
  `Reit Diversified` au lieu de `REIT - Diversified`. Mesure de contrôle en
  mode `pannes` : `industry = "Oil Gas Integrated"` → **total 0, statut 200**.
- `peer_group` est une notion de FONDS ; sous `quoteType: EQUITY` elle n'a
  aucune raison d'être servie et elle est écartée.

**Correction d'une lecture que j'ai eue et qui était fausse** :
`EQUITY_SCREENER_EQ_MAP["exchange"]` n'est pas une copie de la liste des
régions. C'est un **dictionnaire** dont les CLÉS sont les 59 codes pays et les
VALEURS les 82 codes de place. D'où le piège : `exchange=fr` rend **0** parce
que `fr` est une clé, pas une valeur ; `exchange=PAR` rend **885**.

## 5. Les unités — et la capitalisation n'est pas en dollars

Mode `unites`. Deux mesures distinctes.

### 5.1 Les montants sont dans la devise de l'ÉMETTEUR, jamais en USD

`region=jp`, `totalrevenues.lasttwelvemonths` :

| borne | lignes |
| --- | --- |
| > 1 e9 | 3 669 |
| > 1 e11 | 1 031 |
| > 1 e12 | 213 |
| > 1 e13 | 15 |
| > 4 e13 | 1 |

La dernière ligne est `7203.T` (Toyota), dont la capitalisation servie vaut
**33 826 197 733 376** avec `currency: JPY`. Un seuil en dollars appliqué à ce
champ ne compare rien : **le même nombre vaut 1 USD, 1 JPY ou 1 BRL selon la
ligne.** Toute borne MONÉTAIRE est donc non comparable entre places, et c'est
la raison du refus en §7 de `docs/global-screener.md`.

### 5.2 La capitalisation servie est dans l'unité MAJEURE de `currency`

Identité vérifiée sur 30 lignes de 7 places : `marketCap / (prix × actions)`.

| place | ligne | `currency` | `financialCurrency` | rapport |
| --- | --- | --- | --- | --- |
| LSE | `HSBA.L` | GBp | USD | **0,0100** |
| LSE | `SHEL.L` | GBp | USD | **0,0100** |
| JNB | `BHG.JO` | ZAc | USD | **0,0100** |
| JNB | `BTI.JO` | ZAc | GBP | **0,0100** |
| TLV | `CYBR.TA` | ILA | USD | **0,0100** |
| GER | `NVD.DE` | EUR | USD | **1,0000** |
| JPX | `7203.T` | JPY | JPY | **1,0000** |
| SAO | `AAPL34.SA` | BRL | USD | **1,0000** |

Lecture : **le prix est dans `currency`, qui peut être une SOUS-UNITÉ** (GBp,
ZAc, ILA mesurées), **et la capitalisation est dans l'unité MAJEURE de cette
même `currency`** — GBP, ZAR, ILS. Le facteur 100 est déjà appliqué à la
capitalisation et ne doit pas l'être deux fois.

`financialCurrency` est la devise des COMPTES et **n'a aucun rapport avec
l'unité de la capitalisation** : `NVD.DE` a `financialCurrency: USD` et une
capitalisation en EUR. Le lire comme l'unité du montant servi serait l'erreur
exacte que ce dépôt appelle « une place de cotation n'est pas une source
comptable ».

**Une sous-unité à facteur MILLE, mesurée, et le dépôt n'en connaissait
aucune.** Sur `KUW` (Boursa Koweït), les quatre lignes qui portent les trois
champs rendent **0,00100** et non 0,0100 :

| ligne | `currency` | `financialCurrency` | prix | rapport |
| --- | --- | --- | --- | --- |
| `BOUBYAN.KW` | KWF | KWD | 663,0 | **0,00100** |
| `ZAIN.KW` | KWF | KWD | 595,0 | **0,00100** |
| `MABANEE.KW` | KWF | KWD | 922,0 | **0,00100** |
| `GBK.KW` | KWF | KWD | 328,0 | **0,00100** |

`KWF` est le fils, millième du dinar. Le `MINOR_UNIT_FACTOR` du dépôt
(`app/services/total_return.py`) vaut **100** et ne connaît que `GBp`, `GBX`,
`ZAc` et `ILA`. **Y ajouter `KWF` casserait la reconstruction du rendement
total en silence** : ce lot garde donc sa propre entrée, ne s'en sert que pour
NOMMER l'unité majeure, et ne convertit rien. Et le code `KWF` est TOUT EN
CAPITALES : l'idée de reconnaître une sous-unité à sa casse mixte, qui marche
sur `GBp`, `ZAc` et `ILA`, est fausse — la mesure l'interdit.

Deux places où le rapport s'écarte sans qu'aucune unité ne soit en cause, et
c'est la même cause qu'Alphabet — plusieurs classes d'actions dans la
capitalisation, une seule dans `sharesOutstanding` :

| ligne | `currency` | rapport |
| --- | --- | --- |
| `NOVO-B.CO` | DKK | 1,32175 |
| `MAERSK-B.CO` | DKK | 2,96178 |
| `MAERSK-A.CO` | DKK | 1,50977 |
| `NDA-DK.CO` | DKK | 1,00000 |
| `DANSKE.CO` | DKK | 1,00000 |

Quatre lignes sur 30 s'écartent de 1,0000 et de 0,0100 :
`ABEA.DE` **2,0845**, `ABEC.DE` **2,2128**, `GOGL34.SA` **2,0845**,
`GOGL35.SA` **2,2128** — Alphabet, dont la capitalisation couvre les deux
classes d'actions quand `sharesOutstanding` n'en couvre qu'une ; et `ANH.JO`
**1,0113**, `CFR.JO` **1,0110**. L'identité est donc une MESURE de l'unité, pas
une formule à recalculer en production.

### 5.3 L'échelle de chaque critère, confrontée à `.info` du même titre

Les valeurs de critère ne sont jamais rendues par l'endpoint (§6). Elles ont
donc été reconstituées par DICHOTOMIE sur un émetteur isolé — la plus forte
capitalisation d'une place, bornée jusqu'à `total == 1`. Place `SAU`, émetteur
isolé **2222.SR** (Saudi Aramco) :

| critère | écran (dichotomie) | `.info` | lecture |
| --- | --- | --- | --- |
| `returnonequity.lasttwelvemonths` | 23,7475 | `returnOnEquity` 0,23748 | **pourcentage** |
| `returnonassets.lasttwelvemonths` | 19,8052 | `returnOnAssets` 0,19805 | **pourcentage** |
| `returnontotalcapital.lasttwelvemonths` | 24,4298 | — | pourcentage |
| `grossprofitmargin.lasttwelvemonths` | 56,5699 | `grossMargins` 0,5657 | **pourcentage** |
| `netincomemargin.lasttwelvemonths` | 22,3951 | `profitMargins` 0,22395 | **pourcentage** |
| `ebitdamargin.lasttwelvemonths` | 49,2559 | `ebitdaMargins` 0,49256 | **pourcentage** |
| `ltdebtequity.lasttwelvemonths` | 17,1726 | — | pourcentage |
| `totaldebtequity.lasttwelvemonths` | 19,7825 | `debtToEquity` 19,783 | **pourcentage** |
| `netdebtebitda.lasttwelvemonths` | 0,13848 | — | **rapport** |
| `totaldebtebitda.lasttwelvemonths` | 0,39112 | — | **rapport** |
| `lastclosetevebitda.lasttwelvemonths` | 7,1418 | `enterpriseToEbitda` 7,27 | rapport |
| `lastclosetevtotalrevenue.lasttwelvemonths` | 3,5468 | — | rapport |
| `ebitinterestexpense.lasttwelvemonths` | 50,7517 | — | **couverture, rapport** |
| `ebitdainterestexpense.lasttwelvemonths` | 56,4877 | — | couverture, rapport |
| `quickratio.lasttwelvemonths` | 1,47069 | `quickRatio` 1,471 | rapport |
| `currentratio.lasttwelvemonths` | 2,00316 | `currentRatio` 2,003 | rapport |
| `peratio.lasttwelvemonths` | 14,9703 | `trailingPE` 15,0414 | rapport |
| `pricebookratio.quarterly` | 3,91431 | `priceToBook` 3,9362 | rapport |
| `forward_dividend_yield` | 5,36999 | `dividendYield` 5,37 | **pourcentage** |
| `totalrevenues1yrgrowth.lasttwelvemonths` | 5,40540 | `revenueGrowth` 0,282 | voir ci-dessous |

Contrôle arithmétique indépendant de `.info`, sur les deux critères de levier
qui sont la raison d'être de cette case. `.info` de 2222.SR donne
`totalDebt = 355 262 005 248`, `totalCash = 229 477 007 360`,
`ebitda = 898 174 025 728`, tous en SAR :

- dette nette / EBITDA à la main : (355 262 005 248 − 229 477 007 360) /
  898 174 025 728 = **0,14004**. L'écran dit **0,13848**, soit 1,1 % d'écart —
  deux définitions de la trésorerie, pas deux unités.
- dette totale / EBITDA à la main : 355 262 005 248 / 898 174 025 728 =
  **0,39554**. L'écran dit **0,39112**.

**Un critère qui MENT, nommé** : `totalrevenues1yrgrowth.lasttwelvemonths` vaut
**5,40540** là où `.info["revenueGrowth"]` vaut **0,282**. Ce n'est pas un
facteur 100 : ce sont deux grandeurs différentes — croissance sur douze mois
glissants d'un côté, croissance du dernier TRIMESTRE en glissement annuel de
l'autre. Les servir sous un même nom serait la fusion muette que ce dépôt
refuse.

**Un second écart, nommé** : sur `exchange=SAU`, le MAXIMUM de
`peratio.lasttwelvemonths` vaut **1 411,96** quand `.info["trailingPE"]` de la
ligne de tête (`4220.SR`) vaut **58,75**. Sur l'émetteur isolé 2222.SR les deux
concordent (14,9703 contre 15,0414). L'écart n'est donc pas systématique, mais
il existe, et il suffit à interdire de servir un P/E venu de cette source comme
une mesure.

### 5.4 Les banques n'ont presque aucun critère

Place `JPX`, émetteur isolé **8306.T** (Mitsubishi UFJ). Sur les 21 critères
du tableau, **13 rendent `None`** : `returnontotalcapital`,
`grossprofitmargin`, `ebitdamargin`, `ltdebtequity`, `totaldebtequity`,
`netdebtebitda`, `totaldebtebitda`, `lastclosetevebitda`,
`lastclosetevtotalrevenue`, `ebitinterestexpense`, `ebitdainterestexpense`,
`quickratio`, `currentratio`. Les 8 qui répondent :
`returnonequity` 9,4592, `returnonassets` 0,5147, `netincomemargin` 27,4461,
`peratio` 20,2547, `lastclosepriceearnings` 20,2547, `pricebookratio` 1,75730,
`forward_dividend_yield` 2,70999, `totalrevenues1yrgrowth` 33,4452,
`dilutedeps1yrgrowth` 62,2496.

C'est la raison pour laquelle le compte des lignes du périmètre qui ne PORTENT
pas le critère est servi par la route : une borne de levier posée sur un
périmètre bancaire écarte tout en silence sans qu'aucune valeur ne soit
fausse.

## 6. L'endpoint ne rend AUCUNE valeur de critère

Mode `bornes`, dernier bloc. Le corps POST accepte une clé `fields` ; Yahoo
l'IGNORE :

```
champs_demandes=3 presents_dans_la_reponse=1 -> ['symbol']
cles_rendues=82
```

Les 3 champs demandés étaient `symbol`, `netdebtebitda.lasttwelvemonths` et
`intradaymarketcap`. Seul `symbol` revient — et il revient parce que la
réponse le contient toujours, pas parce qu'il a été demandé. La réponse porte
**82 clés** de forme fixe (cotation, capitalisation, `trailingPE`,
`priceToBook`, `forwardPE`, `epsTrailingTwelveMonths`, `bookValue`,
`dividendYield`, `sharesOutstanding`, `financialCurrency`, bornes 52
semaines…), et **aucune n'est le critère filtré**. Contrôle direct : une
requête filtrée sur `netdebtebitda.lasttwelvemonths` rend 507 lignes dont
aucune ne contient une clé portant `ebitda` ou `netdebt`.

**Les 85 critères sont donc filtrables et non servables.** Le libellé de la
case — « ~190 critères gratuits (dette, dette nette/EBITDA, secteur,
région) » — se lit comme une promesse de COLONNES. C'en est une de FILTRES.

## 7. Modes de panne — aucun zéro n'est muet par accident

Mode `pannes`. Témoin : `region=fr` → 200, total **7 549**.

| cas | statut | total | message de Yahoo |
| --- | --- | --- | --- |
| critère inconnu (`zzz_pas_un_champ`) | 200 | **7 549** | — |
| champ concaténé de la bibliothèque | 200 | **7 549** | — |
| région inconnue (`zz`) | 200 | **0** | — |
| place inconnue (`ZZZ`) | 200 | **0** | — |
| industrie sans ponctuation | 200 | **0** | — |
| `operands: []` | **400** | — | `Unable to generate query` |
| clé `query` absente | **400** | — | `query field is not present` |
| `query: {}` | 200 | **234 066** | — |
| champ de tri inconnu | **400** | — | `sort field is not a field: …` |
| bornes impossibles (`roe > 1e9`) | 200 | **0** | — |

Quatre familles, et elles exigent quatre réponses différentes :

1. **Un nom de critère inconnu élargit** la réponse au périmètre entier. Le
   plus dangereux des quatre, parce qu'il se lit comme un succès.
2. **Une valeur catégorielle inconnue rend 0 sans le dire.** Trois cas mesurés
   (région, place, industrie), tous en 200.
3. **Ne rien demander rend TOUT** : `query: {}` → **234 066** lignes, soit
   l'univers actions de Yahoo. La clé absente, elle, est refusée en 400.
4. **Un vrai zéro** (bornes trop étroites) est indistinguable des trois
   précédents dans la réponse brute : même statut, même forme, même `total: 0`.

**Débit** : 400 requêtes consécutives sans pause en **19,3 s** (≈ 20,7
requêtes/s), **400 réponses 200, aucun 429**. Le mode de panne « dépassement
de débit » n'est donc PAS observable à ce volume ; il n'est pas mesuré, et la
route ne prétend pas le connaître — elle se contente de relayer le statut
qu'elle lit.

## 8. Bornes de page et pagination

Mode `bornes`, périmètre `region=fr` (total 7 549) :

| `size` | statut | lignes rendues |
| --- | --- | --- |
| 0 | 200 | 0 |
| 1 | 200 | 1 |
| 100 | 200 | 100 |
| 249 | 200 | 249 |
| **250** | 200 | **250** |
| 251 | **400** `size is too large` | — |
| 300 | **400** `size is too large` | — |
| 1000 | **400** `size is too large` | — |

Le plafond est donc **250**, refusé net au-delà — pas de troncature muette.
`size = 0` rend `0` ligne avec le `total` JUSTE (7 549) : c'est le seul faux
vert de forme B3 ici, et il reste détectable parce que `total` ne menteur pas.

Pagination : `total` est constant et correct à tous les décalages.

| `offset` | lignes rendues |
| --- | --- |
| 0 | 250 |
| 7 000 | 250 |
| 7 400 | **149** (= 7 549 − 7 400) |
| 7 549 | 0 |
| 9 999 | 0 |
| 100 000 | 0 |

Aucune erreur au-delà du total, et aucune limite de profondeur rencontrée :
le dépassement se lit en comparant `offset` à `total`, pas à un statut.

## 9. Le panel de places — nommé et dimensionné

Mode `places`. **44 places**, dont **42 hors États-Unis**. `total` est le
nombre de lignes que Yahoo range sous ce code de place ; `avec_CA` celles qui
portent `totalrevenues.lasttwelvemonths` ; `avec_dette_nette_EBITDA` celles qui
portent `netdebtebitda.lasttwelvemonths`.

| place | nom | total | avec_CA | avec dette nette/EBITDA | devise de cotation |
| --- | --- | --- | --- | --- | --- |
| PAR | Euronext Paris | 885 | 574 | 507 | EUR |
| AMS | Euronext Amsterdam | 307 | 108 | 95 | EUR |
| BRU | Euronext Bruxelles | 180 | 104 | 95 | EUR |
| LIS | Euronext Lisbonne | 73 | 29 | 29 | EUR |
| GER | Xetra | 2 055 | 1 232 | 1 149 | EUR |
| MIL | Borsa Italiana | 29 979 | 1 018 | 959 | EUR |
| MCE | BME Madrid | 188 | 173 | 160 | EUR |
| LSE | London Stock Exchange | 3 397 | 2 881 | 2 468 | GBp |
| EBS | SIX Swiss | 577 | 271 | 228 | CHF |
| VIE | Wiener Börse | 7 836 | 1 081 | 1 007 | EUR |
| STO | Nasdaq Stockholm | 1 160 | 841 | 787 | SEK |
| CPH | Nasdaq Copenhague | 575 | 145 | 114 | DKK |
| HEL | Nasdaq Helsinki | 201 | 189 | 183 | EUR |
| OSL | Oslo Børs | 546 | 277 | 234 | NOK |
| ATH | Athex | 143 | 123 | 111 | EUR |
| WSE | GPW Varsovie | 429 | 375 | 343 | PLN |
| IST | Borsa Istanbul | 628 | 620 | 583 | TRY |
| SAO | B3 São Paulo | 2 739 | 1 137 | 986 | BRL |
| MEX | BMV Mexico | 695 | 661 | 614 | MXN |
| BUE | BYMA Buenos Aires | 1 414 | 738 | 621 | ARS |
| SGO | Santiago | 547 | 112 | 98 | CLP |
| TOR | TSX Toronto | 1 037 | 793 | 766 | CAD |
| JPX | Tokyo | 3 834 | 3 750 | 3 433 | JPY |
| HKG | HKEX | 8 718 | 2 570 | 2 446 | HKD |
| KSC | KRX Kospi | 935 | 913 | 861 | KRW |
| KOE | KRX Kosdaq | 1 751 | 1 667 | 1 627 | KRW |
| TAI | TWSE Taipei | 17 936 | 1 118 | 1 080 | TWD |
| NSI | NSE Inde | 3 556 | 2 589 | 2 389 | INR |
| BSE | BSE Inde | 4 932 | 4 471 | 3 967 | INR |
| SES | SGX Singapour | 528 | 525 | 491 | SGD |
| KLS | Bursa Malaisie | 1 077 | 1 064 | 1 032 | MYR |
| SET | SET Thaïlande | 2 278 | 2 207 | 2 036 | THB |
| JKT | IDX Jakarta | 837 | 834 | 759 | IDR |
| ASX | ASX Australie | 1 916 | 1 618 | 1 550 | AUD |
| NZE | NZX | 283 | 117 | 101 | NZD |
| SAU | Tadawul | 392 | 377 | 360 | SAR |
| DOH | QSE Doha | 55 | 53 | 41 | QAR |
| KUW | Boursa Koweït | 137 | 136 | 108 | KWF |
| JNB | JSE Johannesburg | 517 | 273 | 222 | ZAc |
| TLV | TASE Tel-Aviv | 865 | 490 | 460 | ILA |
| SHH | Shanghai | 3 478 | 2 362 | 2 294 | CNY |
| SHZ | Shenzhen | 3 991 | 2 940 | 2 911 | CNY |
| NYQ | NYSE (témoin US) | 2 821 | 2 391 | 1 826 | USD |
| NMS | Nasdaq GS (témoin US) | 1 433 | 1 359 | 1 191 | USD |

**Totaux hors États-Unis** : `total` = **113 607**, `avec_CA` = **43 556**,
`avec dette nette/EBITDA` = **40 305**.

Un écart de cette table à garder sous la main, parce que c'est lui que la
route sert dans `criteria_coverage` : sur `JPX`, **3 433** des **3 834** lignes
du périmètre portent la dette nette/EBITDA. **401** ne la portent donc PAS, et
une borne de levier les écarte sans qu'aucune de leurs valeurs ne soit fausse.
Les banques sont les premières concernées (cf. §5.4).

Trois places gonflent leur `total` sans gonfler leur couverture — MIL
(29 979 pour 1 018), TAI (17 936 pour 1 118), VIE (7 836 pour 1 081). Ce sont
des codes de place qui rangent aussi des certificats et des lignes
secondaires. Le chiffre à citer est donc celui des lignes qui PORTENT le
critère, pas le `total`.

Trois devises de cotation en SOUS-UNITÉ dans ce panel : **GBp** (LSE),
**ZAc** (JNB), **ILA** (TLV). Cf. §5.2.

## 10. Le gain : ce que notre base ne sait pas demander

Mode `base`. Deux comptes sur NOTRE screener en production
(`/api/v1/screener`), pour 29 pays :

- `base_univers` : `country=<pays>&mic=all` — les lignes de la table
  `universe`.
- `base_borne_financiere` : la même requête plus `min_roe=-1000000`, une borne
  volontairement si large qu'elle n'écarte aucune valeur. Ce qui reste est le
  nombre de lignes sur lesquelles on peut POSER une question financière.

| pays | base_univers | base_borne_financière | Yahoo total | Yahoo avec_CA |
| --- | --- | --- | --- | --- |
| France | 2 668 | **15** | 7 549 | 574 |
| Allemagne | 4 474 | **14** | 72 587 | 15 161 |
| Royaume-Uni | 3 964 | **85** | 5 746 | 4 991 |
| Japon | 5 617 | **26** | 3 834 | 3 750 |
| Brésil | 1 409 | **463** | 2 739 | 1 137 |
| Inde | 5 575 | **8** | 8 488 | 7 060 |
| Corée du Sud | 1 845 | **12** | 2 686 | 2 580 |
| Taïwan | 1 592 | **19** | 23 948 | 2 235 |
| Hong Kong | 2 436 | **81** | 8 718 | 2 570 |
| Australie | 3 856 | **27** | 3 519 | 3 054 |
| Canada | 9 458 | **229** | 4 631 | 1 541 |
| Suisse | 766 | **26** | 577 | 271 |
| Pays-Bas | 845 | **22** | 2 587 | 108 |
| Italie | 1 296 | **7** | 35 708 | 1 049 |
| Espagne | 821 | **6** | 188 | 173 |
| Suède | 2 161 | **7** | 1 160 | 841 |
| Arabie saoudite | 153 | **0** | 392 | 377 |
| Turquie | 460 | **2** | 628 | 620 |
| Malaisie | 204 | **14** | 1 077 | 1 064 |
| Thaïlande | 1 698 | **5** | 2 278 | 2 207 |
| Indonésie | 1 007 | **3** | 837 | 834 |
| Mexique | 336 | **21** | 695 | 661 |
| Afrique du Sud | 611 | **8** | 517 | 273 |
| Singapour | 1 077 | **72** | 528 | 525 |
| Pologne | 389 | **1** | 429 | 375 |
| Norvège | 1 013 | **2** | 546 | 277 |
| Danemark | 749 | **6** | 575 | 145 |
| Finlande | 611 | **2** | 201 | 189 |
| **États-Unis (témoin)** | 24 996 | **3 823** | 20 199 | 15 750 |

Hors États-Unis, 28 pays :

| grandeur | mesure |
| --- | --- |
| lignes d'univers dans notre base | **57 091** |
| lignes auxquelles notre base peut poser une borne financière | **1 183** |
| part | **2,07 %** |
| lignes que Yahoo rend avec un chiffre d'affaires sur les mêmes régions | **54 642** |

Une ligne de ce tableau à ne PAS lire comme un gain : l'Allemagne, **15 161**
lignes avec un chiffre d'affaires pour **72 587** lignes au total. `region=de`
range les cotations de Francfort, Stuttgart, Munich et Xetra, cross-cotations
américaines comprises — le même émetteur y revient plusieurs fois. La mesure
PAR PLACE du §9 corrige cette inflation : Xetra seul (`GER`) fait **2 055**
lignes dont **1 232** avec un chiffre d'affaires.

Et les 1 183 ne sont pas une couverture mondiale : **463 sont brésiliennes**
(la CVM, `cvm_financial_metrics`), le reste est constitué d'émetteurs
étrangers qui déposent auprès de la SEC et portent donc un CIK. L'Arabie
saoudite est à **0**.

**Le gain, chiffré de deux façons, sur deux référentiels explicitement
différents** — le nôtre est le PAYS DU SIÈGE, celui de Yahoo la RÉGION DE
COTATION ; les confondre serait le mélange de référentiels que ce lot refuse
par ailleurs :

- par région, sur les 28 régions du panel : **54 642** lignes présélectionnables
  chez Yahoo contre **1 183** chez nous, soit **+53 459** lignes et un rapport
  de **46,2**.
- par place, sur les 42 places hors US du §9 : **43 556** lignes portant un
  chiffre d'affaires et **40 305** portant une dette nette/EBITDA — là où notre
  base, hors États-Unis et hors Brésil, en porte **720**.

## 11. Ce que la mesure CONTREDIT dans le cadrage de départ

1. **« ~190 critères »** → **85**. Facteur 2,2.
2. **« les champs `netepsbasic`/`netepsdiluted` sont bogués dans la
   bibliothèque »** → vrai, mais le mode de panne annoncé est faux. Ils ne
   lèvent pas : ils sont **ignorés en silence** et la réponse s'élargit au
   périmètre entier (7 549 au lieu de 515). Et les deux VRAIS champs
   fonctionnent parfaitement chez Yahoo.
3. **« ~190 critères gratuits (dette, dette nette/EBITDA…) »** se lit comme des
   colonnes → aucune valeur de critère n'est jamais rendue (§6). Ce sont des
   filtres.
4. **`EQUITY_SCREENER_EQ_MAP["exchange"]`** n'est pas une liste de codes pays :
   c'est un dictionnaire pays → places, de **82** codes de place. (Correction
   d'une lecture que j'avais faite moi-même et qui était fausse.)
5. **Le dépassement de débit n'est pas mesurable** : 400 requêtes en 19,3 s,
   zéro 429. Rien ne permet d'affirmer qu'un plafond existe à ce volume.
6. **Le dépôt supposait que toute sous-unité valait un centième.** `KWF` vaut
   un **millième** de KWD, mesuré à 0,00100 sur quatre lignes. Le point ouvert
   du dépôt sur l'unité de la capitalisation hors Brésil était donc plus large
   qu'annoncé : il ne manquait pas une unité, il manquait un FACTEUR.
7. **Un critère annoncé rend un 500** :
   `consecutive_years_of_dividend_growth_count`, « OpenSearch error ». Il est
   refusé par nom, pas servi à zéro.

## 12. Ce que coûte une réponse, et le cache qui l'amortit

La route accepte **27** bornes posées sur **22** champs distincts (les paires
`_min`/`_max` partagent leur champ). Une réponse coûte donc, au plus :

| appel | combien |
| --- | --- |
| la page de résultats | 1 |
| le comptage du périmètre (`scope_total`) | 1 |
| un comptage par CHAMP borné, et non par critère | jusqu'à 22 |
| **total au pire** | **24** |

Rapporté au débit mesuré au §7 (400 requêtes en 19,3 s, soit 20,7 par
seconde), une réponse à bornes pleines coûte un peu plus d'une seconde
d'allers-retours. C'est ce coût que le cache amortit, à
**3 600** secondes — la fréquence de CHANGEMENT de ce payload est la
publication des comptes, pas la séance : aucune valeur de critère n'est servie
(§6) et les seuls prix de la réponse sont ceux de la cotation, déjà retardés de
quinze minutes par la source.

## 13. Le poids d'une réponse, et pourquoi l'outil MCP borne plus bas que la route

Le relais MCP du dépôt refuse — il ne tronque pas — toute réponse au-dessus de
**204 800** octets (`PAYLOAD_LIMIT_BYTES`, 200 Ko). Le plafond se mesure sur
les octets SERVIS, avant désérialisation, donc exactement ce que cette mesure
pèse.

Première série, tri par capitalisation décroissante, les lignes les mieux
remplies :

| place | `limit` | lignes | octets | octets/ligne |
| --- | --- | --- | --- | --- |
| LSE | 250 | 250 | 170 541 | 682 |
| PAR | 250 | 250 | 167 019 | 668 |
| NSI | 250 | 250 | 165 007 | 660 |
| JPX | 250 | 250 | 163 926 | 656 |
| LSE | 150 | 150 | 101 583 | 677 |
| LSE | 100 | 100 | 67 934 | 679 |

À ce régime, `limit=250` passe. **Et c'est le piège** : ce tri sert les lignes
les plus GARNIES, donc les plus légères en raisons d'indisponibilité. Dix-huit
combinaisons de place et de tri ont été pesées ; **sept dépassent le plafond** :

| place / tri | lignes | octets | octets/ligne | raisons servies | verdict |
| --- | --- | --- | --- | --- | --- |
| MIL / prix croissant | 250 | **254 436** | 1 018 | 2 000 | **dépasse** |
| TAI / symbole croissant | 250 | **253 596** | 1 014 | 2 000 | **dépasse** |
| MIL / symbole décroissant | 250 | **250 961** | 1 004 | 1 920 | **dépasse** |
| KOE / symbole croissant | 250 | **233 993** | 936 | 1 426 | **dépasse** |
| VIE / symbole croissant | 250 | **220 468** | 882 | 1 229 | **dépasse** |
| JNB / symbole croissant | 250 | **215 635** | 863 | 1 048 | **dépasse** |
| SAO / symbole croissant | 250 | **211 738** | 847 | 1 035 | **dépasse** |
| BSE / capitalisation croissante | 250 | 204 431 | 818 | 892 | 99,8 % |
| LSE / symbole croissant | 250 | 201 080 | 804 | 920 | 98,2 % |
| HKG / capitalisation croissante | 250 | 200 544 | 802 | 801 | 97,9 % |
| SET / symbole croissant | 250 | 191 206 | 765 | 587 | sous le plafond |
| MIL / symbole croissant | 250 | 176 991 | 708 | 394 | sous le plafond |
| JPX / symbole croissant | 250 | 172 327 | 689 | 256 | sous le plafond |

La cause est NOMMÉE et elle est le prix de la doctrine : **un champ absent
coûte plus cher qu'un champ rempli.** Une ligne sans cotation exploitable
porte jusqu'à **8** entrées dans `unavailable_reasons`, chacune un nom de champ
plus un nom de raison. C'est voulu — `0.0` serait moins lourd et faux — mais ça
change le dimensionnement.

Le pire cas, mesuré par pas sur `MIL` trié par prix croissant :

| `limit` | octets | part du plafond |
| --- | --- | --- |
| 250 | 254 436 | **124,2 %** |
| 200 | 203 780 | **99,5 %** |
| 180 | 183 551 | 89,6 % |
| 160 | 163 302 | 79,7 % |
| **150** | **153 183** | **74,8 %** |
| 140 | 143 055 | 69,9 % |
| 120 | 122 799 | 60,0 % |
| 100 | 102 541 | 50,1 % |

Et la ligne la plus lourde rencontrée, seule : **1 091** octets
(`WEXE26.MI`, 8 raisons d'indisponibilité ; `TAI` plafonne à 1 074).

**D'où la borne de l'outil MCP : `limit` de 1 à 150, défaut 50.** Ce n'est pas
le plus grand `limit` qui passe — c'est le plus grand qui passe *même si
chaque ligne était la plus lourde jamais mesurée* :
150 × 1 091 = **163 650** octets, soit **79,9 %** du plafond. À 200, la même
arithmétique donne 218 200 octets, au-dessus du plafond, et la mesure réelle
tient à 99,5 % — un demi-pour-cent de marge n'est pas une marge.

La route HTTP garde son `limit` à **250** : elle n'a pas ce plafond, et le
borner priverait le front d'une page pleine. Les deux bornes diffèrent donc, et
la description de l'outil MCP le dit — un agent qui lirait 250 sur la route et
recevrait un refus à 250 par l'outil n'aurait aucun moyen de comprendre.

### 13 bis. L'outil MCP appelé pour de vrai, à travers le relais

Mesures prises en appelant `build_server().call_tool(...)` sur l'application
réelle, donc à travers `relay_get` et son plafond :

| appel | octets du payload MCP |
| --- | --- |
| `screener_global(exchange="PAR", net_debt_to_ebitda_max=3, roe_min=10, limit=2)` | **3 456** |
| `screener_global(exchange="MIL", sort="price", order="asc", limit=150)` — le pire cas | **163 002**, soit **79,6 %** du plafond |
| `screener_global(exchange="BER", limit=5)` — place morte | **251**, `http_status: 422`, raison nommée |
| `screener_global(sector="Energy", limit=5)` — sans périmètre | **204**, `http_status: 422` |
| `screener_global_options()` | **12 043** |

Le pire cas réel à `limit=150` (163 002) tombe juste sous la borne
arithmétique du §13 (150 × 1 091 = 163 650), ce qui confirme la borne plutôt
que de la contredire. Les deux refus en 422 traversent le relais avec leur
`detail` intact : ils ne sont ni traduits en prose, ni réduits à un booléen
d'erreur.

Le schéma d'entrée de l'outil porte **28** paramètres, et son `limit` déclare
`minimum: 1`, `maximum: 150`, `default: 50`.


## 14. D270 — le tri trie des montants de devises differentes

Mesure du **2026-12-25**, en production, `exchange=LSE`, `sort=price`, ordre
decroissant, 10 lignes servies sur un perimetre de **3 352**.

La route refusait deja toute borne MONETAIRE pour la raison exacte du §2 — un
meme nombre valant une unite de dollar, de yen ou de real selon la ligne — et
servait pourtant le TRI sur ces memes montants, `market_cap` etant son DEFAUT.

**Quatre unites dans la colonne triee**, et c'est le payload lui-meme qui les
declare, champ `price_unit` :

| rang | symbole | nom | `price` | `price_unit` |
|---:|---|---|---:|---|
| 1 | `0HN0.L` | Berkshire Hathaway Inc. | 882 940,5 | **USD** |
| 2 | `0QKN.L` | Chocoladefabriken Lindt & Spruengli AG | 86 700 | **CHF** |
| 3 | `KNM.L` | Konami Group Corporation | 32 020 | **JPY** |
| 4 | `GLDW.L` | WisdomTree Core Physical Gold | 28 251 | **GBp** |
| 5 | `SGLP.L` | Invesco Physical Gold ETC | 27 372 | GBp |
| 6 | `SGBX.L` | WisdomTree Physical Swiss Gold | 27 189,5 | GBp |
| 7 | `PHGP.L` | WisdomTree Physical Gold | 26 364 | GBp |
| 8 | `GBSS.L` | Gold Bullion Securities | 25 949 | GBp |
| 9 | `PHPP.L` | WisdomTree Physical Precious Metals | 16 470 | GBp |
| 10 | `NXT.L` | NEXT plc | 14 980 | GBp |

`GBp` est une **sous-unite** de `GBP`, et la reponse le dit deja par ailleurs :
`market_cap_unit` vaut `GBP` sur ces memes lignes, sous la regle
`market_cap_unit_rule: "unite_majeure_mesuree"`. Les deux montants d'une meme
ligne sont donc a **100 pres** l'un de l'autre.

**Et l'ordre est FAUX, pas seulement l'etiquette.** Toujours dans ce payload,
sur la capitalisation :

| symbole | `market_cap` | `market_cap_unit` |
|---|---:|---|
| `KNM.L` (Konami) | 4 340 513 767 424 | **JPY** |
| `0HN0.L` (Berkshire) | 1 280 678 690 816 | **USD** |

Le nombre de Konami vaut **3,39 fois** celui de Berkshire, donc un tri numerique
decroissant — le DEFAUT de la route — met Konami devant l'une des plus grosses
capitalisations du monde. C'est de l'arithmetique sur deux champs du meme
payload, sans aucune source externe.

**Ce qui est fait, et ce qui ne l'est pas.** Rien n'est retrie : le tri a lieu
chez Yahoo, avant nous, et chaque valeur est JUSTE dans sa devise. Retrier
demanderait un taux de change par devise et par ligne — une source de plus dans
une route qui n'en a qu'une — et un classement recalcule ne serait plus celui de
la source. Refuser le tri par defaut viderait la route de son usage principal.
Reste la troisieme voie : **nommer**, par le bloc `sort_comparability`
(`app/services/sort_comparability.py`).

**Six champs de tri sur huit sont comparables partout**, et la liste est etroite
a dessein : `volume` compte des ACTIONS (une action est une action quelle que
soit la place), `net_debt_to_ebitda`, `roe`, `pe` et `dividend_yield` sont des
RAPPORTS donc sans unite, `symbol` est une chaine. Elargir la liste « par
prudence » ferait porter un avertissement a des tris qui n'en ont pas besoin, et
un avertissement qui crie partout ne s'entend nulle part.

**Les deux bornes dette / fonds propres ont un alias `_pct`.** Elles sont en
POURCENTAGE ici (50 = 0,5x, recoupe au §2 a 19,7825 sur `2222.SR`) quand leurs
homonymes de `/api/v1/screener` sont des RAPPORTS : un nombre a **100x pres**
pour la meme idee. Les noms nus restent, deux valeurs differentes sortent en
422. Les neuf autres bornes en pourcentage de cette route gardent leur nom :
**aucune ne COLLISIONNE** avec un homonyme de `/screener` qui attendrait un
rapport, et c'est la collision — pas le fait d'etre un pourcentage — qui rend le
nom dangereux.

## 15. Lot 3-3c — le filtre d'activites, verifie sur la fiche de chaque ligne

Mesure du **2026-12-28**, depuis le poste, contre Yahoo :
`python -m scripts.measure_fiche_screener_mondial --fetch`, gel
`docs/phase0/filtre-sectoriel-mondial.json`. Panel par regle, fixe et pousse
avant la lecture : les **25** premieres lignes par capitalisation de cinq
regions de cotation (`fr`, `de`, `gb`, `jp`, `sa`), soit **125** lignes.

Le screener ne sait pas ecarter banques, assurances, alcool ni defense : ces
industries sont parmi les 56 declarees mais vides (§4). La verification se fait
donc APRES la recherche, sur la fiche yfinance de chaque ligne de la page
(`.info["industryKey"]`, cache 7 jours), lue par `yahoo_label_from_key`.

| critere (fixe avant lecture) | mesure |
|---|---|
| C1 : >= 90 % des lignes EQUITY portent une `industryKey` reconnue | **119 / 125 = 95,2 %** ; les 6 autres sont des obligations Credit Agricole cotees comme actions a Paris (`ACALS.PA`…), sans industrie |
| C2 : cout d'une lecture `.info` a froid | mediane 0,43 s, 95e centile **0,74** s ; 125 lectures en **7,31** s a huit en parallele, 0 echec |
| C3 : lignes que la portee `whole` retirerait | **22** par methodologie : BNP, AXA, Societe Generale, Credit Agricole, HSBC, Santander, BAT, quatre japonaises, et **8 banques saoudiennes sur 25** |

**Le piege des banques islamiques.** Sur `region=sa`, les `Banks Regional`
retirees comprennent Al Rajhi (`1120.SR`), Alinma (`1150.SR`) et Albilad
(`1140.SR`), que l'exception publiee (institutions financieres islamiques,
MSCI p. 4, S&P p. 6) exempte. Un libelle ne les distingue pas : chaque ligne
retiree est donc NOMMEE dans `activity_exclusion.removed`, jamais ecartee en
silence.

**La page la plus longue verifiee : 100 lignes.** A huit en parallele, cent
fiches a froid tiennent sous dix secondes, loin du delai de 20 s du front ; 250
en demanderaient une quinzaine. Au-dela, 422 avant tout appel.
