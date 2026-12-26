# D254 (reste) — le cache d'ancres sur disque : critères posés AVANT la mesure

**Ce fichier est écrit et poussé avant toute lecture.** Le reproche que ce dépôt
se fait le plus souvent est d'écrire la conclusion avant la mesure ; la parade
est de figer d'abord ce qui compterait comme réfutation.

## Ce que la première mesure a déjà tranché

`docs/phase0/d254-journal-et-cache-disque.md` a montré que **le constat F249 ne
décrit pas cette installation** : `is_using_local_storage()` est `False`, aucune
soumission SGML n'est gardée, et le cache contient 3 401 fichiers pour
**88,43 Ko**, soit 27 octets de moyenne, tous dans `anchors/`. Ce qui restait
ouvert n'est donc **pas** le poids, mais deux choses :

1. le **NOMBRE** de fichiers, que rien ne borne ;
2. le **COÛT** de l'extinction, qu'on avait refusé d'affirmer sans le mesurer.

## Les quatre critères

### C1 — où ce cache vit-il en PRODUCTION, et y survit-il à un déploiement ?

**Mesure** : le chemin que `edgar.get_cache_directory()` résout, et si le dépôt
monte le moindre volume Railway dessus (`railway.json`, `Dockerfile`, variables
de service).

**Réfutation** : si le chemin est sur le système de fichiers **éphémère** du
conteneur, alors la croissance est bornée par la durée de vie d'un conteneur, et
« rien ne borne le nombre » cesse d'être un risque d'accumulation pour devenir
un coût de démarrage à froid. Si un volume persistant est monté dessus, le
constat tient entièrement.

### C2 — quel est le DÉBIT de croissance, en fichiers par lecture ?

**Mesure** : fichiers et octets ajoutés par une lecture de gouvernance, sur
trois émetteurs, cache vidé entre deux. Puis extrapolation : combien de lectures
pour atteindre 100 000 fichiers.

**Décision posée d'avance** : si le nombre de lectures nécessaires dépasse ce
qu'un conteneur peut servir en un mois, le constat est une **fuite lente**, pas
un risque — et le correctif est de le dire, pas de borner. S'il est atteignable
en un mois, une borne est due.

### C3 — combien coûte l'extinction, et le plafond de 18 s est-il franchi ?

**Mesure** : la même lecture de gouvernance, cache d'ancres présent puis retiré,
sur les émetteurs les plus coûteux connus (EOG, à 14,7 s à froid contre un
plafond dur de 18 s).

**Décision posée d'avance** :
- écart médian **sous 1 s** et aucun émetteur au-dessus de 18 s → on **éteint**,
  c'est la solution la plus simple et elle supprime le constat ;
- un seul émetteur au-dessus de **18 s** → on **garde** le cache, et la borne
  porte sur le nombre de fichiers, pas sur son existence.

### C4 — ce cache sert-il entre deux PROCESSUS, ou seulement dans un ?

**Mesure** : le payload de gouvernance est déjà caché **sept jours dans Redis**.
Le cache d'ancres ne peut donc servir que sur un défaut de Redis. Compter, sur
une séquence réaliste (deux lectures du même émetteur), combien de fois le cache
d'ancres est réellement consulté.

**Réfutation** : s'il n'est consulté qu'une fois par émetteur et par semaine, il
est **redondant avec notre propre cache** et son extinction ne coûte que ce
premier appel — ce qui change la réponse à C3 sans la contredire.

## Ce que la mesure ne fera pas

- **Aucun martèlement de la SEC.** Trois émetteurs, par le chemin de service et
  son limiteur, un seul processus à la fois.
- **Aucun ALTER sur la table d'audit** : le budget d'octets du journal (F26)
  reste BLOQUÉ et attend un go de Daoudi, ce lot n'y touche pas.
