# Phase 0 — Mesures de risque et de performance (titre et portefeuille)

Mesures du **2026-09-17** (13:50 → 14:10 UTC), séance de référence
**2026-09-16** (dernière séance close à New York). Venv du projet, sources du
back (`YFinanceService.get_history`, `FXService`, `EcbClient`) sans cache, et
l'API de production en **lecture seule** (`GET /api/v1/portfolio/{history,
transactions, benchmark, summary}`) pour le portefeuille réel. Décision :
`docs/risk-performance.md`.

Scripts de mesure : hors dépôt (bloc-notes de session). Les séries figées qui
servent les tests sont extraites par `python -m
scripts.extract_risk_metrics_fixtures --cutoff 2026-09-16`.

---

## 1. Titre — combien d'historique charger

`get_history(period="10y")` demandé le 2026-09-17 rend une première séance au
**2016-09-19**, soit exactement dix ans plus tôt ; `5y` suit la même règle.
Le rendement glissant 5 ans part de `as_of − 5 ans`, et `as_of` est la veille
tant que la séance du jour n'est pas close : avec `5y`, la borne de départ
tombe AVANT la première séance chargée, et le rendement 5 ans serait `null`
une bonne partie de chaque journée. **Retenu : `10y`**, qui donne en prime au
drawdown les régimes 2020 et 2022.

| symbole | séances (10 ans) | 1re séance |
|---|---|---|
| AAPL | 2 513 | 2016-09-19 |
| RIO.L | 2 525 | 2016-09-19 |
| AIXA.DE | 2 540 | 2016-09-19 |
| ^GSPC / ^FTSE / ^GDAXI | 2 513 / 2 525 / 2 537 | 2016-09-19 |

---

## 2. Le rendement total de yfinance est FAUX sur les lignes en pence

Constat de départ : sur RIO.L, « rendement total » et « prix seul » ne
différaient que de 0,07 point sur un an, pour une ligne qui verse ~5 % par an.
Mesure du facteur appliqué le jour du dernier détachement :

| symbole | devise | coupon | clôture veille | facteur servi | facteur attendu `1 − d/P` |
|---|---|---|---|---|---|
| RIO.L | GBp | 156,6618 | 7 525,0 | **0,999792** | 0,979181 |
| BP.L | GBp | 6,4059 | 530,7 | **0,999879** | 0,987929 |
| VOD.L | GBp | 2,0294 | 113,3 | **0,999792** | 0,982089 |
| RIO (NYSE) | USD | 2,11 | 98,2 | 0,978513 | 0,978513 |

Le facteur servi vaut `1 − d/(100·P)` : le coupon est lu en livres, le cours
est en pence. **Toute ligne cotée en pence a un « rendement total » yfinance
quasi égal à son rendement de prix.**

### Reconstruction, et sa validation

Même règle que yfinance (chaque détachement multiplie les clôtures antérieures
par `1 − d / clôture de la veille`), appliquée à `Close` et `Dividends` d'un
appel `auto_adjust=False`. Écart maximal par rendement quotidien avec
`Adj Close`, sur 10 ans :

| symbole | coupons | écart max | cumul reconstruit (1 260 dernières lignes) | cumul `Adj Close` | cumul prix |
|---|---|---|---|---|---|
| AAPL | 40 | 8,0e-7 | +120,19 % | +120,19 % | +114,77 % |
| RIO | 20 | 5,1e-7 | +92,03 % | +92,03 % | +35,83 % |
| AIXA.DE | 6 | 4,2e-6 | +73,17 % | +73,17 % | +63,99 % |
| ISDW.L (USD) | 20 | 4,3e-7 | +73,09 % | +73,09 % | +60,72 % |
| **RIO.L** | 20 | **7,6e-2** | **+112,20 %** | **+50,84 %** | +50,33 % |

La reconstruction recoupe la source partout où la source a juste, et corrige
RIO.L de **61 points** sur la fenêtre. ISDW.L, benchmark du portefeuille, cote
en USD : `/portfolio/benchmark` n'est **pas** touché.

---

## 3. VaR 10 jours — pas défendable

Fenêtre 5 ans (1 260 rendements), rendement total :

| titre | niveau | VaR 1 j | √10 × VaR 1 j | VaR 10 j chevauchante (n=1 251, k) | VaR 10 j disjointe (n=126, k) | écart √10 / chevauchante |
|---|---|---|---|---|---|---|
| AAPL | 95 % | 2,72 % | 8,60 % | 8,19 % (63) | 7,14 % (7) | +5,0 % |
| AAPL | 99 % | 4,82 % | 15,23 % | 11,72 % (13) | 12,75 % (2) | **+29,9 %** |
| RIO.L | 99 % | 4,76 % | 15,06 % | 11,93 % (13) | 10,73 % (2) | **+26,3 %** |
| AIXA.DE | 99 % | 8,30 % | 26,26 % | 19,93 % (13) | 19,85 % (2) | **+31,8 %** |
| EOG | 99 % | 5,93 % | 18,74 % | 15,48 % (13) | 17,45 % (2) | +21,1 % |
| TMDX | 99 % | 9,33 % | 29,50 % | 32,87 % (13) | 36,97 % (2) | **−10,3 %** |

`√10` se trompe de −10 % à +32 % à 99 %, dans les deux sens ; la VaR
chevauchante ne repose que sur ~125 observations indépendantes. Autocorrélation
d'ordre 1 des rendements quotidiens : −0,039 à +0,031 (ce n'est pas elle qui
fait l'écart, ce sont les queues). **Aucune VaR 10 jours servie.**

---

## 4. Seuils d'observations — bootstrap par blocs

Méthode : rendements quotidiens des 5 dernières années (1 260 séances
intersectées titre/indice), bootstrap circulaire par blocs de 21 séances, 400
tirages par taille, graine 20260917. Cinq titres : AAPL, EOG, TMDX contre
^GSPC ; RIO.L contre ^FTSE ; AIXA.DE contre ^GDAXI. Valeur tabulée : **pire
titre** du panel.

**Coefficient de variation relatif** (écart-type bootstrap / valeur plein
échantillon) :

| n | vol. | VaR 95 | CVaR 95 | VaR 99 | CVaR 99 | tracking error |
|---|---|---|---|---|---|---|
| 60 | 0,283 | 0,292 | 0,289 | 0,636 | 0,426 | 0,294 |
| 126 | 0,206 | 0,244 | 0,224 | 0,315 | 0,314 | 0,217 |
| **189** | **0,181** | **0,198** | **0,189** | 0,333 | 0,322 | **0,188** |
| 252 | 0,147 | 0,185 | 0,175 | 0,250 | 0,283 | 0,156 |
| 378 | 0,127 | 0,160 | 0,147 | 0,208 | 0,247 | 0,133 |
| **504** | 0,122 | 0,128 | 0,122 | **0,178** | **0,197** | 0,128 |
| 756 | 0,090 | 0,110 | 0,105 | 0,161 | 0,183 | 0,095 |
| 1 260 | 0,073 | 0,076 | 0,076 | 0,129 | 0,148 | 0,076 |

Critère « CV ≤ 20 % sur le pire titre » : **189** pour la volatilité, la VaR
et la CVaR 95 %, la tracking error ; **504** pour la VaR et la CVaR 99 %.

**Bêta** — le CV relatif ne convient pas (EOG a un bêta de 0,56, son CV
explose sans que l'estimation soit pire). Écart-type absolu = CV × bêta :

| n | AAPL (1,18) | EOG (0,56) | TMDX (1,59) | RIO.L (1,11) | AIXA.DE (1,32) | pire |
|---|---|---|---|---|---|---|
| 189 | 0,146 | 0,282 | 0,384 | 0,192 | 0,195 | 0,384 |
| 252 | 0,136 | 0,243 | 0,302 | 0,175 | 0,172 | 0,302 |
| **378** | 0,105 | 0,205 | **0,244** | 0,142 | 0,138 | **0,244** |
| 504 | 0,089 | 0,169 | 0,226 | 0,128 | 0,113 | 0,226 |

Critère « écart-type ≤ 0,25 » : **378** (18 mois) pour bêta, corrélation, R².

**Ratios fondés sur une moyenne** — écart-type absolu du Sharpe annualisé :

| n | 60 | 126 | 189 | 252 | 378 | 504 | **756** | 1 008 | 1 260 |
|---|---|---|---|---|---|---|---|---|---|
| pire | 2,07 | 1,45 | 1,19 | 1,02 | 0,86 | 0,74 | **0,61** | 0,51 | 0,46 |

Écart-type de l'alpha annualisé à 756 : 0,12 (AAPL) à 0,40 (TMDX) — **12 à 40
points par an**. Aucun critère naturel ne s'impose : le seuil **756** (36
mois) est celui de la convention du Calmar, et la mesure dit ce qu'il achète.
À 252 séances, un Sharpe de 0,7 est indiscernable de zéro.

---

## 5. Bêta quotidien contre bêta hebdomadaire

Fenêtre 5 ans, séances intersectées, hebdomadaire = dernière séance commune
de chaque semaine ISO (261 semaines).

| titre | indice | séances communes | perdues (titre, indice) | bêta j. | R² j. | bêta hebdo | R² hebdo |
|---|---|---|---|---|---|---|---|
| AAPL | ^GSPC | 1 255 | 0, 0 | 1,182 | 0,516 | 1,146 | 0,458 |
| RIO.L | ^FTSE | 1 261 | 0, 1 | 1,110 | 0,271 | 1,089 | 0,255 |
| **RIO (NYSE)** | **^FTSE** | 1 229 | **26, 33** | **0,927** | 0,160 | **1,083** | 0,218 |
| RIO (NYSE) | ^GSPC | 1 255 | 0, 0 | 0,756 | 0,196 | 0,722 | 0,174 |
| AIXA.DE | ^GDAXI | 1 274 | 0, 1 | 1,315 | 0,185 | 1,065 | 0,128 |
| EOG | ^GSPC | 1 255 | 0, 0 | 0,552 | 0,084 | 0,514 | 0,059 |

RIO (New York) contre ^FTSE (Londres, mapping du portefeuille) : le bêta
quotidien est écrasé de ~14 % par l'asynchronisme des clôtures. Mais AIXA.DE,
même place que son indice, diverge aussi (1,315 / 1,065) : le bêta
hebdomadaire n'est pas un « bêta corrigé ». **Les deux sont servis**, avec un
drapeau `close_time_mismatch`.

Effet des dividendes sur un bêta : nul à la 3e décimale (AAPL 1,182 en
rendement total comme en prix seul). Sur la force relative, il ne l'est pas :
AAPL +132,3 % en rendement total contre +126,6 % en prix sur 5 ans, AIXA.DE
+55,9 % contre +47,7 %, alors que ^GSPC est un indice de prix (+71,9 % dans
les deux séries). D'où : **régression et force relative sur le PRIX seul des
deux côtés.**

---

## 6. Indices par marché — sondés le 2026-09-17

Champ `market` de `get_info`, 5 séances rendues pour chaque indice :

| marché | indice | devise | fuseau |
|---|---|---|---|
| us_market | ^GSPC | USD | America/New_York |
| gb_market | ^FTSE | GBP | Europe/London |
| de_market | ^GDAXI | EUR | Europe/Berlin |
| fr_market | ^FCHI | EUR | Europe/Paris |
| nl_market | ^AEX | EUR | Europe/Amsterdam |
| it_market | FTSEMIB.MI | EUR | Europe/Rome |
| es_market | ^IBEX | EUR | Europe/Madrid |
| ch_market | ^SSMI | CHF | Europe/Zurich |
| jp_market | ^N225 | JPY | Asia/Tokyo |
| hk_market | ^HSI | HKD | Asia/Hong_Kong |
| ca_market | ^GSPTSE | CAD | America/Toronto |
| au_market | ^AXJO | AUD | Australia/Sydney |
| kr_market | ^KS11 | KRW | Asia/Seoul |
| se_market | ^OMX | SEK | Europe/Stockholm |

Contrôles : AAPL, RIO, VOXR, TTAN → `us_market` ; MC.PA → `fr_market` ;
ASML.AS → `nl_market` ; ISDW.L → `gb_market` (ETF en USD) ; BTC-USD →
`ccc_market`, **aucune règle** (régression `null`, `no_benchmark_rule`).

---

## 7. Valeurs réelles — titres, séance du 2026-09-16

Calcul de la branche, réseau réel, sans cache. Payload servi : 26,9 à 27,3 Ko
(522 points hebdomadaires sous l'eau), 21,9 Ko pour TMDX (7 ans de cotation) —
**13 % du plafond MCP**.

| | AAPL | RIO.L | AIXA.DE | RIO (NYSE) |
|---|---|---|---|---|
| indice (règle) | ^GSPC (marché) | ^FTSE (marché) | ^GDAXI (portefeuille) | ^FTSE (portefeuille) |
| devise / fuseau différents | non / non | non / non | non / non | **oui / oui** |
| drawdown max (10 ans) | −38,52 % | −34,85 % | −75,94 % | −37,47 % |
| pic → creux | 2018-10-03 → 2019-01-03 | 2019-07-02 → 2020-03-12 | 2023-12-13 → 2025-04-04 | 2019-07-02 → 2020-03-23 |
| récupération | 2019-10-10 (194 séances) | 2020-06-08 (58) | 2026-04-10 (255) | 2020-06-08 (53) |
| drawdown courant | −2,17 % | −11,47 % | −43,50 % | −12,63 % |
| VaR / CVaR 95 % 1 j | 2,72 / 3,98 % | 2,63 / 3,59 % | 4,67 / 6,78 % | 2,92 / 3,97 % |
| VaR / CVaR 99 % 1 j | 4,82 / 5,91 % | 4,75 / 5,04 % | 8,30 / 10,96 % | 4,61 / 5,21 % |
| bêta quotidien (± e.-t.) | 1,183 (± 0,032) | 1,114 (± 0,051) | 1,316 (± 0,077) | 0,951 (± 0,061) |
| bêta de Blume | 1,123 | 1,076 | 1,212 | 0,967 |
| R² | 0,516 | 0,271 | 0,185 | 0,165 |
| alpha annualisé (± e.-t.) | +5,9 % (± 8,8) | +0,6 % (± 10,3) | +5,3 % (± 21,0) | +1,8 % (± 12,3) |
| bêta hebdomadaire | 1,143 | 1,092 | 1,066 | 1,107 |
| rendement total 1 / 3 / 5 ans | +40,1 / +92,5 / +129,1 % | +62,5 / +62,6 / +102,9 % | +176,7 / +0,9 / +46,2 % | +58,6 / +73,9 / +93,1 % |
| 5 ans annualisé | +18,0 % | +15,2 % | +7,9 % | +14,1 % |
| force relative prix 1 / 3 / 5 ans | +22,1 / +11,9 / +32,3 % | +33,3 / −1,8 / −5,5 % | +152,0 / −39,1 / −15,2 % | +29,9 / +4,9 / −10,2 % |

Aucun alpha n'est significatif (e.-t. supérieur à la valeur partout). RIO.L
avant correction du rendement total : +54,97 % sur 1 an et +44,24 % sur 5 ans
— 7,6 et 58,7 points de coupons perdus.

---

## 8. Portefeuille — la courbe de valeur n'est pas une performance

Production, 46 transactions (23 flux de titres : achats, ventes, dividendes ;
versements et retraits exclus comme pour le XIRR), 140 séances du 2026-03-03
au 2026-09-16.

### 8.1 Rendements naïfs contre rendements hors flux (mesure de 13:50 UTC)

| méthode | TWR cumulé | vol. annualisée | drawdown max | pire / meilleur jour |
|---|---|---|---|---|
| **naïf** `V_t / V_{t-1} − 1` | **+316,05 %** | **138,87 %** | **−55,19 %** | −52,43 % / +45,20 % |
| A — flux en fin de séance | +21,56 % | 32,45 % | −20,49 % | −5,14 % / +8,56 % |
| B — flux en début de séance | +25,37 % | 32,17 % | −20,66 % | idem |
| **C — achats début, ventes et dividendes fin** | **+23,85 %** | 32,00 % | −20,66 % | idem |

Le naïf : les cinq plus gros « rendements » sont cinq flux (16/03 vente NVO
−52,4 %, 20/04 achat EOG +45,2 %, 05/03 +44,7 %, 05/08 achat TMDX +39,5 %,
09/09 achat TTAN +22,0 %).

### 8.2 Les conventions, jour de flux par jour de flux

| date | V veille | V jour | achats | ventes + div. | A | B | C |
|---|---|---|---|---|---|---|---|
| 03/03 | 0,00 | 71,29 | 71,74 | 0 | — (÷0) | −0,63 % | −0,63 % |
| 05/03 | 75,23 | 108,87 | 57,60 | 22,33 | −2,16 % | −1,47 % | −1,22 % |
| **16/03** | 159,85 | 76,04 | 0 | **85,77** | +1,23 % | **+2,65 %** | **+1,23 %** |
| 20/04 | 90,37 | 131,22 | 42,57 | 0 | −1,90 % | −1,29 % | −1,29 % |
| 05/08 | 168,94 | 235,62 | 65,02 | 0 | +0,98 % | +0,71 % | +0,71 % |
| 06/08 | 235,62 | 199,79 | 0 | 36,89 | +0,45 % | +0,53 % | +0,45 % |
| 09/09 | 248,23 | 302,86 | 56,84 | 0 | −0,89 % | −0,73 % | −0,73 % |

C coïncide avec B sur les jours d'achat pur et avec A sur les jours de vente
pure — c'est-à-dire avec l'arithmétique exacte dans les deux cas. B surestime
le 16/03 de 1,42 point en retirant le produit de la vente d'un capital encore
exposé ; A n'a pas de premier jour.

### 8.3 Séances reportées : union, fusion, exclusion

Six séances portent un `stale_lines` (5 dans la fenêtre close) ; ISDW.L est
reporté 5 fois (06/04, 04/05, 25/05, 31/08, 16/09 — Londres fermé ou
clôture `NaN`).

| règle | n | vol. ptf | vol. ISDW (EUR) | bêta | corr. | TE | ISDW cumulé |
|---|---|---|---|---|---|---|---|
| union (zéros gardés) | 139 | 32,10 % | 16,34 % | 1,130 | 0,575 | 26,35 % | +17,03 % |
| **fusion** | 131 | 33,09 % | 16,73 % | 1,171 | 0,592 | 26,83 % | +16,92 % |
| exclusion | 131 | 32,94 % | 16,77 % | 1,145 | 0,583 | 26,87 % | **+14,29 %** |

L'union compte des zéros qui ne sont pas des observations (volatilité et bêta
tirés vers le bas) ; l'exclusion perd du rendement (−2,6 points sur ISDW). La
fusion — composer la séance reportée avec la suivante — conserve le rendement.
La séance reportée en fin de fenêtre reste « en attente » (−0,24 % côté
portefeuille ce jour-là).

### 8.4 Taux sans risque

Base EUR (valeur en euros, ISDW converti en euros) → **€STR**
(`EST.B.EU000A2X2A25.WT`, déjà servi par le dashboard BCE). 139 publications
sur la fenêtre, de 1,934 % (03/03) à 2,441 % (16/09), moyenne **2,054 %** ;
capitalisé en ACT/360 par jour calendaire : **2,11 %** en moyenne par
observation × 252 sur les périodes de la chaîne (un lundi porte les trois
jours du week-end). Un taux américain (DTB3, DGS3MO) n'aurait de sens
que pour une base USD ; pas de clé FRED sur ce poste, et pas besoin.

### 8.5 Valeurs servies — fixture extraite à 14:07 UTC

Entre 13:50 et 14:07 UTC, la valeur du **16/09** servie par `/history` est
passée de 296,59 € à **295,29 €** (−0,44 %) sans que le change du 16/09 ne
bouge (1,153762 aux deux lectures) : une clôture de la veille a été révisée
chez la source. La fixture porte la seconde lecture ; d'où un TWR de
+23,30 % contre +23,85 % au §8.1.

| mesure | portefeuille | ISDW.L (EUR, RT) |
|---|---|---|
| TWR cumulé (197 j) | **+23,30 %** | +15,13 % |
| TWR annualisé (avertissement < 365 j) | +47,42 % | +29,83 % |
| variation de la courbe de valeur | +314,22 % | — |
| drawdown max | −20,66 % (03/06 → 28/07, non récupéré) | −6,99 % (30/06 → 29/07, récupéré le 07/08) |
| drawdown courant | −13,00 % | −2,12 % |
| observations statistiques | 134 (5 fusionnées) | 134 |
| volatilité, VaR 95 % (seuil 189) | `null` | `null` |
| VaR 99 % (seuil 504) | `null` | `null` |
| Sharpe, Sortino, Calmar (seuil 756) | `null` | `null` |
| bêta, corrélation (seuil 378, n = 131) | `null` | — |
| TE (seuil 189), IR, Jensen, Treynor (756) | `null` | — |
| XIRR servi par `/summary` (argent pondéré) | +17,31 % (198 j) | +29,88 % (`/benchmark`) |

Payload : **8,1 Ko**.

**Ce que diraient les estimateurs sans seuil — NON servi, pour mémoire** :
volatilité 32,6 % (ISDW 16,4 %), Sharpe 1,34 (ISDW 1,74) avec un écart-type
de ~1,4 à 134 observations, Sortino 2,30, Calmar 2,30, VaR 95 % 2,63 % sur
**7** observations de queue, VaR 99 % sur **2**, bêta 1,171 ± 0,140,
corrélation 0,592, TE 26,8 %, IR 0,62, alpha de Jensen +11,8 %/an, Treynor
0,39. Aucun n'est un chiffre ; le Sharpe du portefeuille n'est pas
discernable de celui du benchmark, ni de zéro.

### 8.6 Quand les chiffres apparaîtront (≈ 21 séances par mois)

| famille | seuil | disponible au 16/09 | manque | date approximative |
|---|---|---|---|---|
| volatilité, VaR 95 %, TE | 189 | 134 / 131 | 55 à 58 | début décembre 2026 |
| bêta, corrélation | 378 | 131 | 247 | septembre 2027 |
| VaR 99 % | 504 | 134 | 370 | mars 2028 |
| Sharpe, Sortino, Calmar, IR, Jensen, Treynor | 756 | 134 / 131 | ~622 | mars 2029 |

---

## 9. Suite de tests

`python -m pytest -m "not network" -q -p no:cacheprovider` — base `main`
(dbb8df9) : 1 715 passed. Branche : **1 784 passed, 151 skipped, 10
deselected**, soit +69 : 36 dans `test_risk_metrics.py`, 31 dans
`test_portfolio_performance.py`, 2 garanties de description MCP. Compteurs MCP
épinglés passés de 49 à 51 dans les quatre fichiers.

## 10. Ce qui n'est pas mesuré

- *(Mesuré depuis : `docs/phase0/pence-total-return.md`, qui trouve aussi
  ZAc et ILA fautifs et −1,4 point de GARCH sur RIO.L.)* Le défaut « pence »
  sur les AUTRES consommateurs de `auto_adjust=True` :
  `/volatility` et `/portfolio/risk` sur une ligne `.L`, `/ohlcv`, la
  watchlist. L'effet sur une volatilité est minime (un rendement par
  détachement), sur un rendement cumulé il est de l'ordre du rendement du
  coupon. Aucune ligne `.L` n'est détenue aujourd'hui.
- La cause exacte de la révision de la clôture du 16/09 (§8.5).
- La profondeur réelle de chaque indice de la table au-delà de 5 séances.
