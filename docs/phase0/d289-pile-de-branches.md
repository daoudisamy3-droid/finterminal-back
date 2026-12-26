# D289 — une pile de branches ment en vert : critères AVANT la mesure

**Poussé avant toute lecture.** Le défaut a été rencontré plusieurs fois, dont
deux dans la seule journée du 2026-12-26 : le pilote fusionne en **squash**,
donc les commits d'une branche empilée ne deviennent jamais des ancêtres de
`main`. Dès que la branche parente est fusionnée, les mêmes hunks apparaissent
deux fois et les branches empilées restantes conflictent — **pendant que GitHub
rapporte encore `MERGEABLE CLEAN`**. C'est un faux vert, exactement ce que le
dépôt proscrit.

## Les quatre critères

### C1 — le faux vert est-il REPRODUCTIBLE, ou l'ai-je simplement mal lu ?

C'est le critère qui peut renvoyer le lot à zéro, et il doit passer en premier :
je l'ai constaté deux fois **après coup**, jamais provoqué exprès.

**Mesure** : sur les PR réellement ouvertes, relever `mergeable` et
`mergeStateStatus` au moment où GitHub les sert, **puis** calculer soi-même, par
`git merge-tree`, si chacune s'appliquerait proprement sur la tête courante de
`main`. Un désaccord entre les deux est le faux vert.

**Réfutation** : si GitHub rend `UNKNOWN` ou `CONFLICTING` partout où le calcul
local trouve un conflit, il n'y a **pas** de faux vert, seulement un délai de
calcul que j'ai lu trop tôt — et le lot se réduit à « attendre que `mergeable`
cesse d'être `UNKNOWN` ».

### C2 — le pilote PEUT-il le détecter avant de proposer la fusion ?

**Mesure** : le coût et la fiabilité de `git merge-tree --write-tree` entre la
tête de `main` et celle de la branche, **en secondes et en appels réseau**, sur
chaque PR ouverte.

**Décision posée d'avance** : la détection n'entre dans le pilote que si elle
coûte **moins d'une seconde par PR** et ne demande **aucun appel à l'API
GitHub** au-delà de ce que le pilote fait déjà. Au-delà, on s'en tient à la
règle d'hygiène (« chaque lot part de `origin/main` ») et on le dit.

### C3 — la détection ne doit produire AUCUN faux positif

**Mesure** : la passer sur les PR qui se fusionnent réellement sans histoire, et
sur une branche construite exprès pour être propre.

**Décision posée d'avance** : **un seul faux positif et la détection ne part
pas.** Un pilote qui refuse de fusionner une branche saine est pire que le
défaut qu'il corrige : le défaut se rattrape à la main en dix minutes, un pilote
qui bloque arrête la file entière pendant la nuit.

### C4 — la règle d'hygiène est-elle TENUE, ou seulement écrite ?

**Mesure** : sur les branches `dette/*` et `fix/*` réellement poussées, compter
celles dont le point de départ n'est **pas** un ancêtre de `main` au moment du
départ — c'est-à-dire celles qui étaient empilées.

**Décision posée d'avance** : si la règle est déjà tenue partout, le lot se
réduit à un garde-fou automatique et le dire est la moitié du travail ; si elle
ne l'est pas, le garde-fou est **nécessaire** et pas seulement confortable.

## Ce que ce lot ne fera pas

- **Il ne changera pas la stratégie de fusion du pilote.** Passer en `merge`
  classique réglerait le symptôme et réécrirait l'historique du dépôt : hors
  périmètre, et ce serait une décision de Daoudi.
- **Il ne fusionnera aucune PR.** Le pilote fusionne ; moi, jamais.
- **Aucune heuristique sur le NOM des branches** : on mesure la topologie
  (`git merge-base --is-ancestor`), pas une convention de nommage.
