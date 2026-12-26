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

## Ce que la mesure a trouvé — elle réfute les DEUX moitiés du constat

### C1 — le faux vert est réel, et il a fallu le PROVOQUER pour le voir

À l'instant de la mesure, les trois PR ouvertes s'accordaient : GitHub disait
`MERGEABLE`, et `git merge-tree` contre la tête de `main` disait **PROPRE** pour
les trois. Aucun désaccord. Le critère aurait pu s'arrêter là — et il aurait
conclu à tort qu'il n'y a pas de défaut.

Le faux vert ne se voit qu'en **simulant l'écrasement**, en objets Git, sans
rien pousser : `merge-tree` rend un arbre, `commit-tree` en fait un commit à
**un seul parent** (`main`), donc les commits de la branche ne sont pas
ancêtres — c'est exactement ce que fait un squash. On rejoue alors la fusion de
la branche suivante.

| squash simulé | branche suivante | verdict local | ce que GitHub dit ENCORE |
|---|---|---|---|
| #1386 | #1388 | **CONFLIT** (1 fichier) | `MERGEABLE / UNSTABLE` |
| #1388 | #1386 | **CONFLIT** (1 fichier) | `MERGEABLE / UNSTABLE` |
| #1387 | #1386 | **CONFLIT** (1 fichier) | `MERGEABLE / UNSTABLE` |
| #1386 | #1387 | **CONFLIT** (1 fichier) | `MERGEABLE / CLEAN` |

Le `MERGEABLE` de GitHub n'est pas faux : il est **juste à l'instant où il est
rendu**, contre la tête de `main` d'alors. Il devient faux à la seconde où une
autre PR fusionne, et rien dans l'interface ne le dit. C'est un vert à date de
péremption, pas un mensonge.

### C4 — et la PRESCRIPTION de la file était fausse

Le constat proposait : « ne plus jamais empiler, chaque lot part de
`origin/main` ». **La règle était déjà tenue** — les trois PR ouvertes partaient
toutes de `main`, vérifié par `git merge-base --is-ancestor` :

| PR | base | sur `main` ? | commits |
|---|---|---|---|
| #1388 | `1c3e07fc` | **oui** | 2 |
| #1387 | `1c3e07fc` | **oui** | 3 |
| #1386 | `e546b277` | **oui** | 2 |

Le vrai facteur n'est pas une topologie, c'est un **fichier partagé** :
`docs/chantiers.md` et `docs/etat-chantiers.json` sont édités par les **trois**
PR, parce que tout lot doit éditer la file pour se clore. **Avec N lots ouverts,
N−1 demandent une reprise après chaque fusion, par construction** — et il y a eu
**51 fusions sur `main` le 2026-12-25**.

Appliquer la prescription d'origine aurait donc donné un lot « fait » et un
conflit à la fusion suivante.

### Et le conflit est bien plus petit qu'annoncé — UNE ligne, et elle est DÉRIVÉE

En rejouant la fusion fichier par fichier :

- **`docs/chantiers.md` fusionne tout seul.** 386 lignes de dette, **zéro
  doublon**, et les deux lots ressortent marqués `LIVRÉ`. Les lots éditent des
  lignes différentes du tableau, donc les hunks ne se recouvrent pas.
- **`docs/etat-chantiers.json` conflicte sur UNE ligne** :

  ```
  NOUS   { "cle": "dettes_ouvertes", "libelle": "Dettes ouvertes", "valeur": 22 }
  EUX    { "cle": "dettes_ouvertes", "libelle": "Dettes ouvertes", "valeur": 20 }
  ```

**Deux valeurs justes, chacune depuis sa propre base** — exactement le défaut des
compteurs d'outils MCP que `CLAUDE.md` documente sur sept fichiers de test,
transposé à la file. Et ce compteur est **recalculé** par
`scripts/format_etat_chantiers.py` : le conflit porte sur une valeur que
personne n'a à trancher.

### C2 — la détection est possible, mais ce n'est pas ce qu'il fallait livrer

`git merge-tree --write-tree` coûte **98 à 234 ms** par PR et **aucun appel à
l'API GitHub** : le critère de coût est franchi. Mais la détection dirait au
pilote de ne pas fusionner une PR qui est **réellement fusionnable**, et dont
seule la *suivante* souffrira. La borne posée d'avance s'applique : on ne
change pas la stratégie de fusion, et un pilote qui refuse une branche saine
arrête la file toute la nuit.

### C3 — un résolveur qui ne résout QUE ce qu'il peut prouver dérivé

D'où `scripts/resoudre_etat_chantiers.py`, utilisable en pilote de fusion Git
(contrat `%O %A %B`) ou à la main. Sa règle unique : **un bloc n'est résolu que
si toutes les lignes de ses deux côtés sont des compteurs dérivés.**

Éprouvé sur quatre cas, dont le conflit réel de #1386 × #1388 :

| cas | résultat |
|---|---|
| le conflit réel (`dettes_ouvertes` 22 / 20) | **résolu**, 0 marqueur, JSON valide, 1 010 chantiers |
| une vraie dette en conflit de contenu | **refusé**, marqueurs laissés en place |
| un bloc **mixte** (un compteur + une dette) | **refusé en entier** |
| `pr_ouvertes`, qui porte une date et non un calcul | **refusé** |
| une ligne illisible, un bloc tronqué | **refusés** |

La clé est lue par `json.loads`, **jamais cherchée en sous-chaîne** : « Dettes
ouvertes » et « PR ouvertes » partagent un mot, et c'est le faux positif qui a
coûté deux tests à D254.

Et `.gitattributes` ne déclare **ni `text` ni `eol`** : une normalisation
globale réécrirait des milliers de lignes et casserait d'un coup la discipline
CRLF que le dépôt vérifie fichier par fichier. Un test le verrouille.

## La décision

| point | décision |
|---|---|
| « ne plus jamais empiler » | **écartée** : la règle était déjà tenue, elle ne corrige rien |
| détection avant fusion dans le pilote | **écartée** : elle bloquerait une PR réellement fusionnable |
| stratégie de fusion du pilote | **non touchée** — hors périmètre, et ce serait une décision de Daoudi |
| ce qui est livré | un résolveur qui ne tranche **que** les compteurs dérivés, et refuse tout le reste |
| `.git/config` non versionné | **dit** dans `.gitattributes`, et l'outil marche sans l'enregistrement |

## Ce qui reste vrai, et qu'il faut savoir

**Le conflit reviendra à chaque fusion**, et c'est normal : il est dans la nature
d'une file que tous les lots partagent. Ce lot ne le supprime pas, il le rend
mécanique — une commande au lieu d'une lecture de marqueurs. La reprise reste à
faire (`git rebase origin/main`), et c'est seulement sa partie la plus bête qui
disparaît.

## Un second faux pas, le jour même, et il vaut la peine d'être écrit

Après la fusion de #1387, les quatre PR ouvertes se sont mises à conflicter —
exactement comme ce lot le prédit. En les reprenant, j'ai réécrit à la volée la
règle du résolveur dans un script jeté, et **son motif ignorait les CRLF** : le
fichier porte `=======\r\n`, le motif attendait `=======\n`. Le bloc n'a pas été
reconnu.

Le pire n'est pas là. Mon enchaînement faisait `git add` **après** l'échec du
résolveur, sans le vérifier : **j'ai donc poussé des marqueurs de conflit sur
deux branches**, et il a fallu une seconde reprise pour les retirer.

Deux leçons, et la seconde est la vraie :

1. **Le résolveur du dépôt, lui, était juste** — il `rstrip` avant de comparer le
   `=======`. Mais **ses tests ne construisaient que du LF**, donc rien ne le
   prouvait sur la forme réelle du fichier. Deux tests ont été ajoutés : l'un
   paramétré sur les deux fins de ligne, l'autre qui injecte le bloc de conflit
   dans **le vrai fichier**, octets compris.
2. **Un outil juste ne protège de rien tant qu'on le recopie de travers
   ailleurs.** La règle n'était pas « écrire un résolveur » mais « s'en servir ».
   Et une vérification sautée dans un enchaînement de reprise coûte exactement
   ce qu'elle devait éviter.

C'est aussi, en passant, une **troisième face de D289** que la mesure n'avait pas
vue : après la fusion de #1387, la CI de #1388 est sortie **rouge sur `etat`**
avec `dettes_ouvertes : 20 écrit dans la barre, 19 dans le tableau`, **sans
aucun conflit Git** — GitHub annonçait `MERGEABLE`. Un compteur dérivé peut donc
mentir sans qu'une seule ligne ne s'oppose à une autre, et c'est la CI du
résultat de fusion qui le dit. Le résolveur ne couvre pas ce cas-là : il faut
recaler les compteurs après chaque fusion, ce que `format_etat_chantiers` fait
en une commande.
