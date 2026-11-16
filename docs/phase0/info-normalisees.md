# Phase 0 — R9 : EV, EBITDA, flux libre, dette, trésorerie, flottant de `.info`

Ligne **R9** de `docs/chantiers.md` (feuille « Clés .info normalisées : EV,
EBITDA, FCF, dette totale, trésorerie, flottant », P2, Fiche ticker ›
Valorisation, source yfinance).

**Ce protocole est commité et poussé AVANT toute lecture.** Les sections 1 à 4
ne bougent plus après ce commit ; la section 5 reçoit les résultats.

## 0. D'où part la ligne

La note de la feuille dit ces clés « présentes dans /profile en brut, jamais
exploitées ». **Constaté le 2026-11-16 sur le payload MCP, c'est faux pour un
titre US** : `ticker_profile("EOG")` sort `source: fmp`, 36 champs FMP, aucune
des six clés. Elles ne sont dans `/profile` que quand le profil retombe sur
yfinance. `ticker_ratios("EOG")` sort `source: yfinance` et sert deux RATIOS
qui en dérivent (`enterpriseToEbitda` 5,268, `enterpriseToRevenue` 2,9), mais
aucun des six MONTANTS.

Le piège attendu est la **devise** : `.info` porte `currency` (cotation) et
`financialCurrency` (comptes). Sur `RIO.L`, lu une fois pour vérifier que Yahoo
répond depuis le poste (aucune autre lecture avant ce commit) : `currency`
`GBp`, `financialCurrency` `USD`. Un montant servi sans sa devise serait faux
d'un facteur 1,3 ou 130 selon qu'on le lit en livres ou en pence.

## 1. Panel

- **A — présence** : les dix titres de R3-0, une cotation par société :
  `RIO`, `AIXA.DE`, `EOG`, `TMDX`, `TTAN`, `RS`, `MPWR`, `KEX`, `ARDX`,
  `6525.T`.
- **B — témoins de devise, hors du compte de C1** : deux paires d'une même
  société cotée dans deux devises, comptes dans une troisième ou dans l'une
  des deux : `RIO` / `RIO.L` (comptes USD, cotations USD et GBp), `NVO` /
  `NOVO-B.CO` (comptes DKK, cotations USD et DKK).

Lus par `yfinance` (`Ticker(s).info`, la bibliothèque et la version du dépôt)
depuis le poste, par `python -m scripts.measure_info_normalisees --fetch`,
qui fige dans `docs/phase0/info-normalisees-brut.json` les seules clés du §2.

## 2. Clés lues

Les six de la feuille : `enterpriseValue`, `ebitda`, `freeCashflow`,
`totalDebt`, `totalCash`, `floatShares`.

Et pour les contrôler : `currency`, `financialCurrency`, `marketCap`,
`sharesOutstanding`, `impliedSharesOutstanding`, `regularMarketPrice`,
`enterpriseToEbitda`, `enterpriseToRevenue`, `totalRevenue`,
`mostRecentQuarter`, `lastFiscalYearEnd`.

## 3. Ce qui est mesuré

1. **T1 présence** : par clé, le nombre de titres du panel A où elle est
   servie non nulle.
2. **T2 devise par paire** : pour chaque montant (`enterpriseValue`,
   `ebitda`, `freeCashflow`, `totalDebt`, `totalCash`, `marketCap`), le
   rapport entre les deux cotations d'une paire. Égal à 1 à 0,5 % près → le
   montant est dans la devise des COMPTES sur les deux cotations.
3. **T3 EV contre EBITDA** : `enterpriseValue / ebitda` contre
   `enterpriseToEbitda` servi, écart relatif, sur tous les titres.
4. **T4 devise de la capitalisation** : `marketCap / (regularMarketPrice ×
   impliedSharesOutstanding)` (à défaut `sharesOutstanding`), le prix en
   pence divisé par 100 ; égal à 1 à 1 % près → capitalisation dans la devise
   de COTATION.
5. **T5 identité de l'EV** : écart relatif entre `enterpriseValue` et
   `marketCap + totalDebt − totalCash`, sur les seuls titres où `currency`
   (pence ramenés en livres) égale `financialCurrency`.
6. **T6 flottant** : `floatShares / sharesOutstanding` et
   `floatShares / impliedSharesOutstanding`.
7. **T7 poids** : le bloc des six clés, leur devise et leur base, au format
   servi (JSON compact).

## 4. Règle de décision, écrite d'avance

- **C1** — une clé passe au code si elle est servie non nulle sur **au moins
  6 titres sur 10** du panel A. En dessous, elle n'est pas servie, nommée.
- **C2** — un montant est servi avec la devise des comptes
  (`financialCurrency`) si T2 tient sur les DEUX paires. Sinon il n'est servi
  que là où `currency` égale `financialCurrency`, et ailleurs `null` avec
  `currency_basis_unmeasured`. La capitalisation n'est pas l'objet du lot :
  T4 dit seulement dans quelle devise la lire pour T5.
- **C3** — l'EV est servi TEL QUE YAHOO LE SERT, jamais recalculé. Si T5
  dépasse 5 % sur au moins 3 titres, le payload dit que l'EV servi n'est pas
  la somme de ses composantes servies (`basis` nommé) ; aucun EV recalculé
  dans ce lot.
- **C4** — si `floatShares` dépasse le nombre d'actions sur un seul titre,
  aucune part flottante (`floatShares / actions`) n'est servie dans ce lot :
  le nombre brut seul, avec la cotation qui le contredit nommée.
- **C5** — la période n'est pas devinée : `mostRecentQuarter` et
  `lastFiscalYearEnd` sont servis à côté si C1 les fait passer, sinon la
  base reste « telle que Yahoo la sert », écrite.
- Aucune conversion de devise dans ce lot (la règle du dépôt et l'arbitrage
  `#266` ouvert).

## 5. Résultats

Lu le 2026-11-16 à 08:24:34 UTC par `yfinance` 0.2.66 depuis le poste, 36 s
après le commit du protocole (`9715570`, 08:23:58 UTC) ; seule lecture
antérieure, celle de `RIO.L` déclarée au §0. Rejouer :
`python -m scripts.measure_info_normalisees` (relit
`info-normalisees-brut.json`, écrit `info-normalisees.json`). Aucun écart au
protocole dans la lecture.

### 5.1 Présence (T1, C1)

| Clé | Panel A | C1 |
|---|---|---|
| `enterpriseValue`, `ebitda`, `freeCashflow`, `totalDebt`, `totalCash` | 10 / 10 | passe |
| `floatShares` | 9 / 10 (AIXA.DE muet) | passe |
| `mostRecentQuarter`, `lastFiscalYearEnd` | 10 / 10 | passent : servis à côté (C5) |

### 5.2 Devise (T2, T4, C2) — l'EV n'est dans AUCUNE devise

| Montant | `RIO.L` / `RIO` | `NOVO-B.CO` / `NVO` | C2 |
|---|---|---|---|
| `ebitda`, `freeCashflow`, `totalDebt`, `totalCash` | écart 0 | écart 0 | devise des comptes, servi partout |
| `marketCap` | −25,5 % | +484,7 % | devise de cotation (T4 = 1,000 sur 13 titres sur 13) |
| `enterpriseValue` | −21,0 % | +384,3 % | **échoue** |

T2 attendait l'EV dans une devise ou dans l'autre ; la mesure montre qu'il est
**la capitalisation en devise de COTATION plus la dette et moins la trésorerie
en devise des COMPTES, additionnées sans conversion**. NVO : 183,52 G (USD) +
134,48 G (DKK) − 46,35 G (DKK) = 271,65 G, servi 271,68 G. Le ratio qui en
sort est faux d'autant : `enterpriseToEbitda` vaut **1,496** sur NVO contre
**7,248** sur NOVO-B.CO pour la même société et le même EBITDA ;
`enterpriseToRevenue` **0,814** contre **3,944**. Même mélange sur RIO.L
(GBP et USD).

Décision C2 appliquée : `ebitda`, `freeCashflow`, `totalDebt`, `totalCash`
servis avec `financialCurrency` ; `enterpriseValue` servi seulement quand
`currency` (pence ramenés en livres) égale `financialCurrency`, `null`
sinon. **Seul écart au protocole, écrit ici** : la raison sera nommée
`quote_and_financial_currency_differ` et non `currency_basis_unmeasured`,
puisque la base EST mesurée — et elle est mélangée.

### 5.3 Identité de l'EV (T5, C3)

Mesurée sur les 10 titres du panel A (tous cotés dans la devise de leurs
comptes). Sous 5 % sur 9 : 0 à 0,04 % sur les sept US hors RIO, 3,5 % sur
AIXA.DE, 4,2 % sur RIO. **6525.T à 10,3 %** (EV 1 371 G¥ contre 1 243 G¥ de
composantes) : cause non lue ici. Un titre sur trois requis : **C3 ne se
déclenche pas**, l'EV est servi tel que Yahoo le sert, jamais recalculé, et
l'écart de 6525.T reste nommé dans ce document.

### 5.4 Flottant (T6, C4)

**RIO : `floatShares` 1 432 M pour `sharesOutstanding` 1 255 M (114 %)**,
88 % des `impliedSharesOutstanding` (1 626 M) : le nombre d'actions de Yahoo
ne compte que Rio Tinto plc, le flottant compte le groupe à double cotation.
C4 s'applique : **aucune part flottante servie**, le nombre brut seul. Ailleurs
de 69 % (TTAN, sur les actions implicites) à 99,7 % (EOG).

### 5.5 Poids (T7)

274 octets au plus par titre au format servi (JSON compact), sur 6525.T.

### 5.6 Trouvé en mesurant : la dette D13

Les ratios servis aujourd'hui par `/ratios` et `ticker_ratios` sur une
cotation dont la devise diffère de celle des comptes **héritent du mélange** :
vérifié sur le payload MCP du 2026-11-16, `ticker_ratios("NVO")` sert
`enterpriseToEbitda` 1,496 et `enterpriseToRevenue` 0,814 (et
`priceToSalesTrailing12Months` 0,550, non mesuré ici). Aucun test rouge.
Ouvert en dette **D13** dans `docs/chantiers.md`, à traiter avant R9-1.

### 5.7 La suite, découpée

- **D13** (back) : les ratios de `/ratios` qui mêlent les deux devises.
- **R9-1** (back) : un bloc des six clés à côté des ratios, montants en devise
  des comptes nommée, EV `null` nommé quand les devises diffèrent, flottant
  brut seul, `mostRecentQuarter` et `lastFiscalYearEnd` à côté.
- **R9-2** (front) : l'affichage dans l'onglet Valorisation.
