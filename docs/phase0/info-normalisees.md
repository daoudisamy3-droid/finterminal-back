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

*(à remplir après la lecture)*
