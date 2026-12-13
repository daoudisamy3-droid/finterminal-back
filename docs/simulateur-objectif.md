# Simulateur d'objectif : valeur future, versement, durée

Fichiers : `app/services/goal_simulator.py` (calcul pur), `app/routes/goal.py`
(`GET /api/v1/goal/simulate`, outil MCP `goal_simulator`). Mesures :
`docs/phase0/simulateur-objectif.md`.

Ce qui est décidé :

- les trois formules d'Excel (FV, PMT, NPER), avec `(1+r)^n − 1` écrit
  `expm1(n·log1p(r))` : l'écriture naïve perd la valeur près du taux nul ;
- le taux **saisi** est un taux annuel effectif, converti en taux mensuel
  équivalent ; la convention d'Exceljet (`taux/12`) est servie à côté comme
  témoin, avec l'écart ;
- aucun taux par défaut ni proposé ; ni impôt, ni frais, ni inflation
  (`not_included`) ;
- jamais de durée négative : `null` avec `goal_already_reached`,
  `goal_unreachable` ou `beyond_max_months` ; le départ se compare à l'objectif
  avant la formule ;
- un versement négatif (le départ grossi atteint seul l'objectif) est servi avec
  son signe et nommé, jamais ramené à zéro ;
- bornes : 1 à 1 200 mois, taux dans ]−99 ; 100] ; hors borne, 422 ;
- calcul au back seul : ni table, ni cache, ni cron.
