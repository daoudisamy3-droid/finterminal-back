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

*(rempli après la lecture)*
