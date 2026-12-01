# D82-0 — le `0` servi comme rendement du dividende est-il une mesure ?

## 1. Critère, écrit le 2026-12-01 AVANT toute lecture d'historique

**Panel, par règle** : lignes ouvertes de `portfolio_summary`, titres de
`watchlist`, et le premier pair de `ticker_peers` de chacun (doctrine, R18-0c).

**Lectures**, au MCP : `ticker_ratios(S).dividendYield` (le champ que
`watchlist_metrics` et `ticker_tear_sheet` relaient) et
`ticker_dividends_splits(S)`.

**Fenêtre** : les détachements datés des 365 jours qui précèdent la mesure,
montant strictement positif.

| classe | `dividendYield` | détachements dans la fenêtre |
|---|---|---|
| Z — zéro cohérent | `0` | aucun |
| C — zéro contredit | `0` | au moins un |
| P — payeur servi | `> 0` | au moins un |
| T — trou | `null` ou absent | au moins un |
| A — absence | `null` ou absent | aucun |
| H — hors preuve | quelconque | historique non servi (erreur, ou symbole inconnu) |

**Décision, fixée d'avance** :

- **aucun C** : le `0` reste servi tel quel ; on corrige l'aide MCP et le texte du
  module, qui promettent `null` pour un non-payeur ;
- **au moins un C** : un `0` que l'historique contredit se sert `null` avec sa
  raison ; chaque cas C est nommé avec ses dates (une suspension annoncée se lit
  là, et se dit) ;
- les classes T et A sont comptées et rapportées, sans décider de cette dette.

Une réponse vide de `ticker_dividends_splits` en `200` ne prouve « aucun
versement » que si `ticker_profile` connaît le symbole (contrat de l'outil).

## 2. Mesure (2026-12-01, vers 11:30 UTC)

22 symboles (21 sociétés : `AIXA` et `AIXA.DE` sont la même), rejouée par
`python -m scripts.measure_rendement_zero` sur `rendement-zero.json`.

| classe | nombre | titres |
|---|---|---|
| Z, zéro cohérent | 9 | TMDX, TTAN, NAVN, KEX, ARDX, BGL, AXGN, ACIW, LXRX |
| C, zéro contredit | **0** | |
| P, payeur servi | 13 | RIO, AIXA, EOG, AIXA.DE, 6525.T, RS, MPWR, ELG.DE, OXY, 285A.T, RGLD, ADI, MATX |
| T, A, H | 0 | |

Les 9 symboles à `0` sont connus de `ticker_profile`.

**D’où vient le `0`** : lu le même jour sur le poste, `yfinance` 0.2.66, `.info`
brut des 9 titres Z : la clé `dividendYield` est présente et vaut `0.0` ; aucun
code du dépôt ne l’ajoute. Le 2026-09-13 la clé manquait à 5 titres sur 25
(`CRWD` entre autres) : ce que la source rend à un non-payeur a changé, ou
varie. Les deux formes restent possibles et sont servies telles quelles.

## 3. Décision

Aucun C : **le `0` reste servi**. Corrigés : l’aide MCP de `watchlist_metrics` et
le texte de `app/services/watchlist_metrics.py`, qui promettaient `null` pour un
non-payeur. Aucune valeur servie ne change.

**Limite** : un titre qui verse et dont la source ignorerait le montant n’a pas
été observé (13 payeurs sur 13 servis avec un rendement positif). Le panel ne
prouve pas qu’il n’en existe pas.
