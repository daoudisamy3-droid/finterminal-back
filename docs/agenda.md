# L'agenda unifié — `GET /api/v1/agenda`, outil MCP `agenda` (R71)

Mesures : `docs/phase0/agenda.md`. Code : `app/services/agenda.py` (assemblage
pur), `app/routes/agenda.py`.

Une seule liste de dates à venir, composée de six calendriers déjà servis. La
route appelle leurs fonctions, elle ne recopie aucune logique. `days` de 1 à 90,
90 par défaut. Toujours 200.

## Ce qui a été tranché

- **Le filtre « à venir » est refait ici, contre un seul jour** (`as_of`) : les
  six panneaux ont trois horloges. `days_until` est signé et jamais borné à zéro.
- **Le paiement d'un dividende se lit pour lui-même** : une ligne détachée est
  `past` dans son panneau alors que l'argent n'est pas versé.
- **Les titres détenus ont leurs résultats**, pas seulement les titres suivis.
  `earnings_rows` (`app/routes/watchlist.py`) sert les deux : une règle unique.
- **Deux dates candidates restent un événement**, rangé à la plus proche, les
  deux dans `candidate_dates`. `status` n'existe que pour les résultats.
- **Les divisions se limitent aux titres détenus ou suivis**, les autres sont
  comptées dans `rows_out_of_scope`. Les introductions restent toutes servies :
  un titre pas encore coté n'est dans aucune liste.
- **Chaque famille dit jusqu'où elle voit** : `covered_until` (la borne de
  l'appel) et `last_date` (la dernière date que la source a posée). Ce sont deux
  choses : FRED couvre 90 jours mais ne date rien après le 31/12.
- **Rien ne disparaît sans être compté** : `rows_read` est la somme des cinq
  comptes, un test le tient.
- **Aucune heure**, aucun tri par importance, aucun montant.

## Limites

- La composition lit la base deux fois à la suite, jamais en parallèle (D154).
- Le rapprochement des divisions se fait sur le symbole exact : une division
  annoncée sur une autre cotation du même émetteur reste hors périmètre, comptée.
- Aucun écran encore (ligne F120).
