# D291 — cinq routes tiennent leur connexion pendant le réseau : critères posés AVANT la mesure

**Poussé avant toute mesure.** D290 a rendu la connexion Postgres de huit routes
avant leur appel réseau, et nommé cinq qu'une ligne dans la route ne suffisait
pas à libérer : `get_benchmark` (**20,27 s** de bout en bout à froid en
production), `get_performance`, `get_relative_valuation` (**39,17 s**),
`sector_fundamentals` (6,46 s) et `get_sizing`. La file dit pourquoi : la
session part DANS la fonction qui fait le réseau, ou la base est lue APRÈS lui.

La durée de bout en bout mesurée par D290 ne dit pas **combien** d'appels réseau
partent pendant que la connexion est prise, ni lesquels. C'est ce que ce lot
mesure d'abord.

## La mesure

`python -m scripts.measure_d291_connexion_pendant_reseau` appelle les cinq
fonctions de route **hors réseau**, avec une session-sonde et des doublures de
réseau qui ne font que noter, à chaque appel, **si la session tient à ce
moment-là une connexion**. Une `AsyncSession` prend une connexion à sa première
requête et la garde jusqu'à `close()` : la sonde suit exactement cette règle
(tenue après `execute`, rendue après `close`).

Sont comptés comme « réseau » : yfinance, le change, la BCE, le service de
risque (qui lit des séries de cours), EDGAR (cadres, correspondance CIK, cœur
de valorisation, pairs) et le cache Redis. La sortie se fige dans
`docs/phase0/d291-connexion-pendant-reseau-avant.json` puis `-apres.json`.

## Les quatre critères

### C1 — combien d'appels réseau partent avec une connexion tenue ?

**Décision posée d'avance** : après le correctif, **zéro** sur les cinq routes.
Une seule route au-dessus de zéro et elle sort du lot, nommée avec la raison.

**Réfutation possible** : si une route est déjà à zéro AVANT tout correctif, la
file l'a mal classée et on ne la touche pas (une ligne ajoutée sans effet mesuré
est une ligne de trop).

### C2 — la correction change-t-elle ce qui est SERVI ?

**Mesure** : l'empreinte sha256 du payload de chaque route, avant et après, sur
les mêmes doublures et le même jour.

**Décision posée d'avance** : un seul octet de différence et le correctif est
faux.

### C3 — une doublure de test doit-elle être réécrite ?

Même critère que C4 de D290, repris tel quel : si un seul test existant doit
être réécrit pour accommoder le correctif, c'est le correctif qu'on revoit.

### C4 — une lecture faite APRÈS un appel réseau peut-elle être remontée ?

Pour chaque lecture placée après le réseau : soit elle se remonte en tête (lire
tout, puis appeler), soit elle dépend d'un résultat du réseau. Dans le second
cas, la connexion est reprise pour cette seule lecture **et rendue aussitôt** —
ce qui compte est qu'aucun appel réseau ne parte pendant qu'elle est prise, pas
que la base soit lue une seule fois.

## Ce que ce lot ne fera pas

- **Aucune écriture, aucune migration, aucun changement de contrat d'API.**
- Pas de réécriture de `get_db` ni de retrait de `Depends(get_db)` : c'est la
  couture par laquelle les tests substituent leur session (D252, D290).
- Pas de mesure en production : la sonde dit si une connexion est tenue PENDANT
  un appel réseau, pas combien de temps ; la durée réelle se relit au MCP après
  déploiement, comme D290 l'a fait.
