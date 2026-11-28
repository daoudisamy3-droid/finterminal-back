# D72-0 — nombre d'actions déposé hors d'échelle

Mesuré le 2026-11-28 vers 19:35 UTC depuis le poste, par le chemin de
`/fundamentals/long` (`EDGARService` pour les cotations US, normalizer Yahoo
pour les autres, cache désactivé). Rejouable :
`scripts/measure_actions_echelle.py` puis
`scripts/measure_actions_echelle_depots.py` (`--fetch` fige les deux `.json`
voisins).

**Panel** : portefeuille, watchlist, premier pair de chacun, 21 titres
(17 SEC, 4 Yahoo). **Seuil, écrit avant la lecture** : rapport au témoin du même
exercice hors de [1/100 ; 100]. Témoin : résultat net / BPA dilué ; sans lui,
l'autre concept d'actions.

| verdict | points |
|---|---|
| dans l'échelle (facteur 3) | 424 |
| écart entre 3 et 100, non jugé | 3 (`AXGN` 2011, `ACIW` 2012, `COLL` 2013, tous à la clôture) |
| **hors d'échelle** | **5** |
| sans témoin | 3 (`RIO` 2015-2017, BPA en cents retiré par D12) |

Aucun point hors d'échelle sur les quatre titres Yahoo (4 exercices chacun au
plus).

## Les cinq points, et la cause

| titre | concept | exercice | servi | dépôt antérieur du même exercice |
|---|---|---|---|---|
| `MPWR` | diluées | 2010 | 37 826 | 37 826 000 (10-K du 2012-03-12) |
| `MPWR` | clôture | 2012 | 35 673 | 35 673 282 (10-K du 2013-03-05) |
| `KEX` | diluées | 2019 | 59 909 | 59 909 000 (10-K de 2020 et 2021) |
| `AXGN` | diluées | 2016 | 30 702 | 30 702 164 (10-K de 2017 et 2018) |
| `AXGN` | diluées | 2017 | 33 323 | 33 322 767 (10-K du 2018-02-28) |

Rapport au témoin : 0,00097 à 0,0010 sur les cinq. **La cause est établie** : un
10-K plus récent redépose l'exercice comparatif en milliers sous l'unité
`shares`, et `build_concept` garde le dépôt le plus récent. Les cinq ont un
dépôt antérieur à la bonne échelle.

## Ce qu'en tirent les routes

- `ticker_fundamentals_long` : sert la valeur telle quelle (c'est le gel).
- `ticker_shareholder_returns("AXGN")`, MCP : actions **−99,9 %** en 2016 puis
  **+111 316 %** en 2018. La capitalisation d'`AXGN` n'est pas touchée (base :
  actions à la clôture).
- `ticker_quality("MPWR")`, MCP : capitalisation 2012 de l'Altman Z
  **794 794 $** au lieu d'environ 795 M$ ; critère Piotroski « pas d'émission »
  réussi en 2012 (−99,9 %) et échoué en 2013 (+107 239 %).
- `ticker_valuation_bands` (`KEX`, `MPWR`) : déjà mesuré à la ligne D72-0 de
  `docs/chantiers.md`.
- `ticker_dcf` : **lu dans le code**, non appelé : il lit les actions de
  l'exercice évalué ; aucun des cinq points n'est un dernier exercice.

## Ce que la mesure tranche pour D72-1

- Retirer l'exercice n'est pas nécessaire sur le panel : la valeur juste est
  **déposée**. Servir le dépôt antérieur à la bonne échelle, nommer le chiffre
  écarté dans `coverage`, retirer l'exercice seulement si aucun dépôt ne
  convient. Aucune multiplication par 1 000.
- Juger sur le témoin, pas sur le seul écart entre dépôts : un regroupement
  d'actions de plus de 100 pour 1 retraité plus tard aurait la même allure.
- Sans témoin, rien n'est touché.

## Ce que ça ne mesure pas

Les exercices hors du panel, les autres concepts exprimés en actions, et les
montants en devise déposés à la mauvaise échelle.
