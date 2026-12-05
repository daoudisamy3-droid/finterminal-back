# D106-0 — la « clôture » d'une paire de change dans `ticker_ohlcv`

Mesuré le 2026-12-05 à 21:54 UTC. Sonde rejouable :
`python -m scripts.measure_devises_bougies` (gel `devises-bougies.json`).
Critères écrits dans la sonde et poussés avant `--fetch` (commit `8958259`),
après lecture au MCP de `EURUSD=X` en `1week` et `1month`, ce qui y est dit.
Seuils repris de D105-0 sans ajustement.

## Question

D105-0 a tranché la barre quotidienne : sa « clôture » est proche de
l'ouverture du jour. La ligne D106 supposait la même chose à la semaine et au
mois. Ce n'était pas mesuré.

Référence R : dernière barre d'une heure commencée avant 17:00 à New York, au
dernier jour du seau. Écart absolu |clôture du seau − R|, un an, 10 paires,
seaux terminés. « proche » : médiane ≤ 0,05 % et p90 ≤ 0,20 %. « loin » :
médiane > 0,05 %.

## Résultat

| paire | `1wk` médiane / p90 (n=52) | | `1mo` médiane / p90 (n=11) | |
|---|---|---|---|---|
| EUR/USD | 0,0339 / 0,0892 | proche | 0,1936 / 0,433 | loin |
| GBP/USD | 0,051 / 0,2448 | loin | 0,0745 / 0,4174 | loin |
| USD/JPY | 0,0173 / 0,0387 | proche | 0,1013 / 1,679 | loin |
| USD/CHF | 0,055 / 0,266 | loin | 0,1213 / 0,5618 | loin |
| USD/CAD | 0,036 / 0,1133 | proche | 0,1071 / 0,3473 | loin |
| AUD/USD | 0,1243 / 0,3188 | loin | 0,46 / 1,0126 | loin |
| NZD/USD | 0,0878 / 0,4235 | loin | 0,227 / 0,5806 | loin |
| EUR/GBP | 0,0541 / 0,1107 | loin | 0,1357 / 0,4477 | loin |
| EUR/JPY | 0,0917 / 0,4268 | loin | 0,1867 / 1,6572 | loin |
| EUR/CHF | 0,0766 / 0,2058 | loin | 0,1725 / 0,7366 | loin |

- `1mo` : « loin » sur 10 paires sur 10. La clôture mensuelle n'est pas une
  clôture de fin de mois.
- `1wk` : 7 « loin », 3 « proche ». **Non établi** : ni « clôture de fin de
  semaine », ni « proche de l'ouverture ». La barre hebdomadaire reste pourtant
  plus près de R que la barre quotidienne du même jour (médianes quotidiennes
  de 0,12 à 0,28 %) : la mesure ne permet pas d'en dire plus.
- S1 : `instrumentType == "CURRENCY"` si et seulement si le symbole finit par
  `=X`, sur les 10 paires et six témoins (`GC=F`, `BTC-USD`, `^GSPC`,
  `DX-Y.NYB`, `AIXA.DE`, `RIO`). Le suffixe suffit : aucune requête de plus.

## Ce qui est servi

Sur un symbole en `=X` seulement, en `1day`, `1week`, `1month` ; aucune bougie
n'est recalculée.

| intervalle | `closes_basis` | `closes_basis_unavailable_reason` |
|---|---|---|
| `1day` | `fx_daily_bar_near_open` (le nom de `markets_forex`) | — |
| `1month` | `fx_month_bar_not_period_close` | — |
| `1week` | `null` | `fx_weekly_close_not_established` |
| autre source que yfinance | `null` | `fx_close_unmeasured_for_source` |

Les barres intrajournalières et les autres titres ne portent pas le champ.

## Ce que cette mesure ne dit pas

- Un seul an, dix paires ; une paire hors de cette liste hérite de la règle.
- Onze mois par paire : le verdict mensuel dit « pas une clôture de fin de
  mois », pas de combien elle s'en écarte d'ordinaire.
- Les replis FMP et TwelveData n'ont pas été lus.
- Les indicateurs calculés ailleurs sur des barres quotidiennes de change ne
  sont pas visés.
