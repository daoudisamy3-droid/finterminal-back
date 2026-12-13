# Les versements réguliers — le suivi et la projection

Fichiers : `app/services/portfolio_dca.py`, `app/services/dca_projection.py`.

**Suivi mensuel** (cible saisie, versé réel, écart) :

- seuls les dépôts comptent, pas les achats ; les retraits sont servis à côté,
  jamais soustraits (ticket `#654`) ;
- la série commence au **premier dépôt** : avant lui le registre est muet, `0`
  affirmerait une absence de versement ;
- le mois en cours a son propre statut, le premier mois n'est pas proratisé ;
- statuts descriptifs, aucun jugement ; chaque dépôt au change de son jour.

**Projection** (`docs/phase0/projection-versements.md`, arbitrage `#418`) :

- rendement et versement sont **saisis** ; seule la volatilité vient de
  l'historique, le rendement passé est retiré ;
- la fourchette rejoue des blocs de 21 séances, une log-normale est servie à
  côté en témoin ;
- la volatilité n'est pas stable : la sensibilité est servie ;
- ni impôt, ni frais, ni inflation ; horizon plafonné à 120 mois.
