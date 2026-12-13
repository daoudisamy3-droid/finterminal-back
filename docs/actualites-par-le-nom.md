# Actualités hors US : la recherche par le nom de l'émetteur

Fichier : `app/services/news_name_search.py` (logique pure) ; repli de
`/ticker/{symbol}/news`. Mesures : `docs/phase0/actualites-hors-us.md`, puis
`docs/phase0/actualites-hors-us-nom-long.md`.

Ce qui est décidé :

- repli **seulement** quand le titre n'est pas américain et qu'aucune source n'a
  répondu ;
- on cherche par le **nom long** (le court à défaut), formes juridiques
  retirées ; la liste de ces formes est fermée, l'élargir exige une mesure ;
- un article est rattaché s'il est étiqueté à la cotation **ou** titré au nom,
  et la réponse dit lequel ; les autres sont écartés et comptés ;
- « rattaché » ne veut pas dire « porte sur l'émetteur » : aucun texte n'est
  jugé ;
- une lecture vide est servie comme lecture vide, pas comme « aucun article ».
