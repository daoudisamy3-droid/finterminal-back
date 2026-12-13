# Volumes échangés hors bourse (FINRA)

Fichier : `app/services/off_exchange.py` (logique pure). Mesures :
`docs/phase0/volumes-hors-bourse.md`.

Ce qui est décidé :

- les **totaux publiés** par FINRA sont servis, jamais recalculés ;
- ce volume n'est **ni un achat ni une vente** : FINRA ne publie pas le sens des
  échanges, aucun mot de ce registre n'est servi ;
- la part du volume consolidé porte ses deux sources et sort `null` avec sa
  raison, notamment pour une semaine antérieure à une division d'actions (FINRA
  sert les volumes tels que négociés, Yahoo les ajuste) ;
- le délai de publication dépend du palier du titre : une dernière semaine qui
  date de quatre semaines peut être normale.
