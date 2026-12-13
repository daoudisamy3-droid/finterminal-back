# Inflation, liquidité et élan de la croissance

Fichiers : `app/services/macro_inflation_liquidity.py`,
`app/services/macro_enrichment.py`. Mesures :
`docs/phase0/regime-inflation-liquidite.md`,
`docs/phase0/regime-croissance.md`.

**Inflation et liquidité** : une coordonnée, jamais un régime (arbitrage `#204`,
option A). Aucun seuil ni étiquette.

- Un taux se percentile en niveau ; un indice de prix ou un stock en dollars, en
  variation annuelle.
- La base du percentile est **figée par axe** et servie avec lui : inflation
  depuis 2003, liquidité sur toute l'histoire. La changer déplace le même
  chiffre de 30 points sans information nouvelle.
- Une variation annuelle absente est nommée : la dernière position existante est
  servie avec sa date.

**Élan 3 mois contre 12 mois** : sur l'emploi, la production et les ventes au
détail seulement, là où il dit autre chose que les variations déjà affichées.
Les ventes portent leur note (dollars courants).

`macro_enrichment` porte aussi les dates et variations communes aux routes
macro.
