# R142 (P3-2) — les branches mortes : fusionnées ou sans PR

## Critères, écrits avant la première mesure (2026-12-31)

Lecture seule. **Aucune branche ne se supprime dans ce lot** : la suppression
d'une branche distante est refusée à l'agent (doctrine), et reste une décision
de Daoudi. Le lot rend la liste, avec le SHA de la pointe de chaque branche pour
qu'une suppression se rattrape (`git push origin <sha>:refs/heads/<nom>`).

**Périmètre.** Les branches distantes du back (`finterminal-back`) et du front
(`finterminal-front`), lues par `gh api` (toutes les pages). Le front n'est lu
que par l'API : aucun `git fetch` dans `../depot-front`.

**Exclues, comptées à part, jamais rangées** : `main`, `verrou-agent`,
`journal-agent`, toute branche dont une PR est **ouverte**, et toute branche dont
la pointe date de **moins de 90 minutes** sans PR (travail d'un réveil en cours,
même seuil que le verrou).

**Rangement d'une branche, une seule case, dans cet ordre** (règle appliquée
par le script, jamais à la main : une branche sans case est un défaut du
script) :

1. **fusionnée, rien en plus** — une PR portant cette branche en tête a été
   fusionnée, ET la pointe est celle de la PR au moment de la fusion, OU la
   pointe est un ancêtre de `main`. La suppression ne perd aucun commit.
2. **fusionnée, puis prolongée** — une PR fusionnée, mais la pointe actuelle
   diffère de celle de la PR et n'est pas un ancêtre de `main` : des commits
   existent sur la branche qui ne sont pas dans `main`. **Ne pas supprimer sans
   les relire** ; le script les compte.
3. **PR fermée sans fusion** — aucune PR fusionnée, au moins une fermée.
4. **sans PR** — aucune PR n'a jamais porté cette branche en tête. Le script
   compte les commits que la branche porte et que `main` n'a pas.

**Ce qui se compte** : le nombre de branches par case, par dépôt ; pour chaque
branche, nom, SHA de la pointe, date du dernier commit, numéro de PR, nombre de
commits hors `main`. **Critère de réussite** : chaque branche distante est soit
exclue, soit dans une case, la somme des cases + exclues = le nombre de branches
lu par l'API, pour chaque dépôt.

**Ce que le lot ne fait pas** : supprimer, ni juger qu'une branche « sans PR »
est abandonnée (elle peut porter un travail que Daoudi garde) ; il la liste avec
l'âge de sa dernière modification.
