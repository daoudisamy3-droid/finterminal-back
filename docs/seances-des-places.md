# Séances des places — l'état du calendrier, pas une observation

Fichier : `app/services/exchange_sessions.py`, derrière
`GET /api/v1/markets/sessions` et l'outil MCP `markets_sessions`. Mesures : `docs/phase0/seances-places.md`
(F11).

**Décision** : ouverte, en pause ou fermée maintenant, calculé localement avec
`exchange_calendars` : ni réseau, ni table, ni job.

- **Une place n'est servie qu'une fois recoupée** avec ce que publie son
  opérateur ; les autres sont dans `not_served` avec la cause, jamais avec un
  état.
- La pause de midi est un état à part (`break`), pas « fermé ».
- Une heure que l'opérateur n'a pas confirmée est servie **avec sa mention**
  (Sydney : ouverture tirée au sort ; Paris : clôture des 24 et 31 décembre,
  arbitrage `#435`).
- Au-delà des bornes du calendrier, `null` nommé.
- Une fermeture imprévue n'est dans aucun calendrier : le payload le dit.

La fiche d'ordre a sa propre liste de places, plus courte
(`docs/fiche-d-ordre.md`).
