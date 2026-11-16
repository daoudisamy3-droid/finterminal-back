# Phase 0 de la dette D13 — quels ratios de `/ratios` mêlent deux devises

Protocole écrit et poussé **avant toute lecture** (2026-11-16, pilote local).
Rejouable : `python -m scripts.measure_ratios_devises` relit les clés figées
`docs/phase0/ratios-devises-brut.json` ; `--fetch` les relit depuis le poste.

## 1. La question

`/ratios` (chemin yfinance, en tête de chaîne) recopie dix-huit clés de
`.info`. La Phase 0 de R9 (§5.6) a vu `enterpriseToEbitda` de NVO à 1,496
quand la cotation danoise de la même société sort 7,248 : Yahoo additionne une
capitalisation en devise de COTATION et une dette en devise des COMPTES. La
question de D13 : **lesquelles des dix-huit clés ont ce défaut**, pour les
retirer — jamais les convertir (arbitrage `#266`, option A par défaut).

## 2. La méthode : une société, deux cotations

Un ratio est sans unité. Deux cotations de la même société, aux mêmes comptes,
doivent donc servir le même ratio, au décalage d'horaire des cours près. Pour
chaque paire, la cotation de **référence** est celle dont la devise de cotation
(pence ramenés à la livre) est la devise des comptes (`financialCurrency`) ;
l'autre est la cotation **testée**.

| société | référence | testée(s) | devise des comptes |
|---|---|---|---|
| Rio Tinto | `RIO` (USD) | `RIO.L` (GBp) | USD |
| Novo Nordisk | `NOVO-B.CO` (DKK) | `NVO` (USD) | DKK |
| ASML | `ASML.AS` (EUR) | `ASML` (USD) | EUR |
| SAP | `SAP.DE` (EUR) | `SAP` (USD) | EUR |
| Sony | `6758.T` (JPY) | `SONY` (USD) | JPY |
| Unilever | `UNA.AS` (EUR) | `UL` (USD), `ULVR.L` (GBp) | EUR |

Toutes ces cotations testées sont des ADR à **une action pour un certificat**
ou des actions ordinaires : un ratio par action n'y est pas faussé par un
rapport de conversion. Si la lecture montre une devise des comptes différente
de la colonne de droite, la référence se redésigne par la règle (devise de
cotation = devise des comptes) et c'est écrit ; une paire sans référence sort
de la mesure, nommée.

## 3. Ce qui est lu

Pour chaque cotation, `yfinance.Ticker(s).info` : les dix-huit clés de la route
(`app/routes/ticker.py`, `get_ratios`) et, en contrôle, `currency`,
`financialCurrency`, `regularMarketPrice`, `marketCap`, `totalRevenue`,
`bookValue`, `trailingEps`, `forwardEps`, `dividendRate`. Rien d'autre.

## 4. Les règles, fixées avant la lecture

Pour chaque clé et chaque cotation testée : écart `g = testée / référence − 1`.

- **R1 — touchée** : `|g| > 10 %` sur **au moins une** cotation testée. Un seul
  cas suffit : un ratio faux sur une cotation l'est pour tout titre dans ce cas.
- **R2 — saine** : `|g| ≤ 3 %` sur **toutes** les cotations testées où la clé est
  servie des deux côtés, et servie sur au moins trois paires.
- **R3 — indéterminée** : ni R1 ni R2 (écart entre 3 et 10 %, ou servie sur
  moins de trois paires). Une clé indéterminée est **retirée comme une touchée**
  sur une cotation à deux devises : on ne sert pas un ratio qu'on ne sait pas
  juste. C'est écrit dans le payload.
- Le décalage d'horaire entre places (lecture un lundi matin, Europe ouverte,
  US au vendredi soir) est borné par l'écart des **cours convertis**, relevé à
  côté, pour juger qu'un écart de 3 à 10 % n'est pas un défaut de devise.

**Contrôle du mécanisme**, sans incidence sur la règle : pour les clés
touchées, la mesure recalcule sur la cotation testée la valeur « mélangée »
(par exemple `marketCap / totalRevenue` pour `priceToSalesTrailing12Months`)
et la compare à la valeur servie.

## 5. Ce que la décision en fera

Sur une cotation dont la devise de cotation (pence ramenés) diffère de
`financialCurrency`, ou dont l'une des deux manque, les clés touchées ou
indéterminées sortent à `null`, avec leur liste et la raison nommée
(`quote_and_financial_currency_differ`, `currency_unknown`). Les clés saines
restent servies. Aucune conversion.

## 6. Résultats

Lu le **2026-11-16 à 08:48 UTC** depuis le poste, `yfinance 0.2.66`, treize
cotations, figées dans `ratios-devises-brut.json` ; `ratios-devises.json` est
la sortie de la sonde. Les six références attendues se sont désignées d'elles-
mêmes (aucune redésignée, aucune paire hors mesure). Chaque clé est servie sur
les **sept** cotations testées.

### 6.1 Le verdict par clé

| clé | verdict | pire écart | où |
|---|---|---|---|
| `priceToBook` | **touchée** | ×55,8 | ASML (et SAP ×13,8) : `bookValue` de l'ADR à 1,16 pour 57,59 € |
| `priceToSalesTrailing12Months` | **touchée** | −99,4 % | SONY : capitalisation en USD sur un CA en JPY |
| `enterpriseToRevenue` | **touchée** | ×63,4 | ASML (EV de l'ADR à 31 800 G) ; SONY −97 %, NVO −79 % |
| `enterpriseToEbitda` | **touchée** | ×63,4 | idem ; NVO 1,496 pour 7,248 |
| `dividendYield` | **touchée** | −26,3 % | SONY (0,59 contre 0,80) ; ASML +10,7 % |
| `payoutRatio` | **touchée** | −60,2 % | SONY seul (0,057 contre 0,142) |
| `trailingPE` | indéterminée | −6,5 % | NVO ; UL −6,1 %, SAP −5,6 % |
| `forwardPE` | indéterminée | +4,1 % | RIO.L |
| marges (3), ROA, ROE, dette/fonds propres, liquidité (2), PEG, bêta | saines | ≤ 1,3 % | — |

### 6.2 Contrôle du mécanisme

Sur les sept cotations testées, `priceToSalesTrailing12Months` vaut
`marketCap / totalRevenue` **à l'arrondi près** (écart 0) et
`enterpriseToEbitda` vaut `enterpriseValue / ebitda` (écart ≤ 0,15 %) : Yahoo
divise une capitalisation en devise de cotation par un montant en devise des
comptes. `priceToBook` n'a pas ce mécanisme : `bookValue` est convertie sur
cinq cotations sur sept, et fausse sur ASML et SAP (la colonne « P/B recalculé »
de RIO.L et ULVR.L sort à −99 % parce que la sonde ne ramène pas les pence :
artefact du contrôle, pas du ratio). `payoutRatio` et `dividendYield` sur SONY
viennent d'une autre donnée de dividende pour l'ADR, pas d'un mélange
démontré : la règle R1 les retire quand même, un seul cas suffit.

### 6.3 La décision appliquée

Huit clés (six touchées, deux indéterminées) sortent à `null` sur toute
cotation dont la devise de cotation, pence ramenés, diffère de
`financialCurrency`, ou dont l'une des deux manque. Prix nommé : **le PER de
NVO, RIO.L ou UL disparaît** alors qu'il n'est faux que de 0,7 à 6,5 % —
c'est la règle R3, écrite avant la lecture. `financialCurrency` est servie sur
les 13 cotations de cette mesure et les 13 de la Phase 0 de R9 :
`currency_unknown` reste un cas d'école. Le chemin FMP (repli, muet depuis le
2026-09-14) n'est pas touché.
