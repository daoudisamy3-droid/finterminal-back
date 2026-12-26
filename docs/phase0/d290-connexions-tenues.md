# D290 — douze routes tiennent leur connexion Postgres : critères posés AVANT la mesure

**Poussé avant toute lecture.** D252 a mesuré treize routes qui reçoivent une
session par `Depends(get_db)` et attendent ensuite un appel réseau ;
`/dca/projection` a été corrigée, les douze autres sont ici. Le réglage de
réserve de D252 a déplacé la saturation de 15 à 25 connexions simultanées — **il
n'a raccourci aucune tenue.**

## Les quatre critères

### C1 — combien de temps chaque route tient-elle vraiment sa connexion ?

**Mesure** : la durée de bout en bout de chaque route en production, à froid et
à chaud, par les outils MCP qui les servent. La connexion étant tenue jusqu'à la
réponse, cette durée **est** la tenue.

**Décision posée d'avance** : la correction se justifie si la tenue médiane
dépasse **100 ms**, c'est-à-dire l'ordre de grandeur d'une requête Postgres. En
dessous, la connexion n'est pas « tenue pendant du réseau », elle est rendue
presque tout de suite, et le constat est de la comptabilité.

### C2 — la lecture en base est-elle vraiment la PREMIÈRE chose que fait la route ?

**Mesure** : pour chacune des douze, la ligne du dernier usage de la session, et
ce qui vient après. Une route qui relit la base après son appel réseau ne peut
pas rendre sa connexion tôt, et devrait être traitée autrement.

**Réfutation** : si une seule des douze écrit ou relit après le réseau, elle
sort du lot et son cas est nommé plutôt que forcé.

### C3 — la correction change-t-elle ce qui est SERVI ?

**Mesure** : le payload de chaque route avant et après, comparé champ à champ.

**Décision posée d'avance** : un seul octet de différence et le correctif est
faux. Rendre une connexion ne doit rien changer à la réponse — c'est la
propriété qui autorise à toucher douze routes d'un coup.

### C4 — la fermeture précoce casse-t-elle une doublure de test ?

C'est la leçon la plus chère de D252, et elle est posée ici en critère : **les
tests substituent leur session par `dependency_overrides`**, et certains
y mettent `lambda: None`. Retirer `Depends` retire le point de substitution, et
une session absente fait planter une fermeture naïve.

**Mesure** : combien de routes, sur les douze, ont une doublure qui rend `None`
ou un objet sans `close`.

**Décision posée d'avance** : la fermeture passe par un **helper unique**,
tolérant à l'absence, et `Depends(get_db)` reste dans chaque signature. Si un
seul test doit être réécrit pour accommoder le correctif, c'est le correctif
qu'on revoit, pas le test.

## Ce que ce lot ne fera pas

- **Aucune écriture, aucune purge, aucune migration.** Douze routes de lecture.
- **Aucun changement de contrat d'API** : ni statut, ni champ, ni paramètre.
- **Pas de réécriture de `get_db`** : les trente autres routes qui le reçoivent
  ne sont pas touchées, et celles qui écrivent doivent garder leur session
  jusqu'au `commit`.
