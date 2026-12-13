# Douze industries pendant les récessions (R82-3)

`app/services/industry_recessions.py`, servi par
`GET /api/v1/markets/industry-recessions` et l'outil MCP
`markets_industry_recessions`. Méthode et mesures :
`docs/phase0/recessions-par-industrie.md`.

## Ce que le code a dû décider

- **À la requête, sans table ni travail planifié.** Deux archives de French
  (139 Ko et 13 Ko) et `USREC` : 1,3 à 2 s à froid, 0,07 s avec le cache de 24 h.
  Donc pas de seuil d'âge dans `/health` : la réponse porte `coverage` (dernier
  mois de rendement, dernier mois connu du NBER) et l'heure de lecture.
- **Aucun rendement mensuel de French n'est servi ni commité** : la bibliothèque
  publie un copyright et aucune condition (`#385`). On sert des écarts cumulés
  calculés ici, avec la source et son copyright. Les tests tournent donc sur des
  séries fabriquées.
- **Le hasard (`chance`) est une mesure datée**, pas un calcul de la requête : 2 000
  tirages. `beyond_threshold_count` est, lui, recompté à chaque lecture ; s'il
  s'écarte de `chance`, French a révisé ou une récession est entrée, et la sonde se
  relance.
- **Les deux calculs ont le même rang** dans la réponse. Aucun champ ne désigne le
  « bon » : la note dit ce que chacun retire.
- **Une récession en cours n'a pas de fenêtre « entière »** (`recession_not_over`),
  une fenêtre au-delà du dernier rendement n'est pas tronquée.
- **Le bloc lu est vérifié par son titre** : le fichier en porte huit, dont un
  équipondéré de même forme.

## Contrôle sur les vraies sources, le 2026-12-13 à 21:52 UTC

Route rejouée depuis le poste (French en direct, `USREC` par l'export public) :
**48 statistiques comparées au gel de la Phase 0, 0 écart** (12 industries, 2
fenêtres, 2 calculs ; moyenne, erreur-type, nombre du même côté, récessions qui
portent la moyenne). 14 récessions, 46 745 octets. Deux récessions nommées sans
mesure (1926-11, 1929-09) : moins de 60 mois d'estimation.

À relire après déploiement : `markets_industry_recessions()`, attendu santé,
récession entière, `market_subtracted` 8,55 ± 2,54 et `market_model` 6,12 ± 3,43.

## Limites

- La crise de 1929 manque.
- Les douze industries de French ne sont ni les secteurs GICS de Marchés ›
  Secteurs, ni ceux de Yahoo : les rapprocher un à un serait faux.
- Le retard de l'annonce du NBER n'est pas chiffré (`nber.org` en 403).
