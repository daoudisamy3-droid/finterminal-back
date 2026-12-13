# Change : quel taux pour quelle question

Fichiers : `app/services/fx.py` (EUR/USD, `GET /api/v1/portfolio/fx/eurusd`),
`app/services/eur_equivalent.py` (équivalent en euro à côté d'un montant).

## EUR/USD

Trois questions, trois taux :

- **maintenant** : la cotation Yahoo avec son heure ; marché fermé, le dernier
  échange du vendredi (D119, `docs/phase0/change-portefeuille-weekend.md`).
  Sans heure servie, `as_of` est `null`, jamais l'heure du serveur ;
- **un jour passé d'une courbe** : le taux de fin de journée, c'est-à-dire
  l'ouverture de la barre suivante (la « clôture » Yahoo d'une barre de change
  est son ouverture, `docs/phase0/change-historique.md`). Les trous restent des
  trous : l'appelant décide ;
- **une transaction datée** : le fixing BCE du jour. BCE muette : la saisie
  refuse et propose le taux manuel.

Le risque du portefeuille n'emploie pas ce spot mais les fixings BCE
(`app/services/ecb.py`) : une série reproductible, pas la valeur de l'instant.

## Équivalent en euro (arbitrage `#266`, 2026-11-16)

Un montant reste dans la devise où la société le publie ; l'euro s'ajoute à
côté, au cours du jour, indicatif, avec taux, source et heure. Cotation
`EUR<C>=X` inversée (jamais `<C>EUR=X`, trop arrondie), repli sur le fixing BCE
de moins de 5 jours, sinon `null` et `fx_unavailable`. Jamais de taux croisé par
le dollar. Mesures : `docs/phase0/equivalent-euro.md`.
