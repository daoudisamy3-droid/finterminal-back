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

## Ce que la mesure a trouvé — et elle RÉFUTE le reste du constat

### C1 — le cache vit sur un système de fichiers ÉPHÉMÈRE

| mesure | valeur |
|---|---|
| répertoire résolu | `~/.edgar_cache` (le `HOME` du conteneur) |
| variable `EDGAR_CACHE_DIR` en production | **absente** |
| volume Railway monté dessus | **aucun** — pas une seule variable `RAILWAY_VOLUME_*` sur le service |
| fusions sur `main` par jour en décembre | **17 à 51** |

Chaque fusion déclenche un déploiement, et chaque déploiement repart d'un
conteneur neuf. **Le cache est donc effacé des dizaines de fois par jour.**
« Rien ne borne le nombre de fichiers » cesse d'être un risque d'accumulation :
la borne existe, c'est la durée de vie d'un conteneur.

Les 3 401 fichiers mesurés au premier relevé sont ceux d'une machine de
développement qui, elle, ne redémarre pas — pas ceux de la production.

### C2 — la croissance est NULLE pour quatre émetteurs sur cinq

| émetteur | fichiers écrits par une lecture à froid |
|---|---:|
| KO | 1 |
| PFE | 0 |
| MRK | 0 |
| JNJ | 0 |
| XOM | 0 |

**Médiane : zéro.** Une ancre n'est écrite que lorsqu'un motif de section
*inédit* est rencontré ; la grande majorité des proxies n'en apporte aucun. Le
premier relevé avait lu « 1,5 fichier par lecture » sur deux émetteurs — cinq
émetteurs disent zéro.

### C3 — le gain semblait porter… dans un seul processus

| émetteur | froid | chaud | gain |
|---|---:|---:|---:|
| KO | 6,72 s | 2,07 s | 4,65 s |
| PFE | 5,38 s | 3,26 s | 2,12 s |
| MRK | 4,39 s | 2,00 s | 2,39 s |
| JNJ | 3,78 s | 2,16 s | 1,62 s |
| XOM | 6,65 s | 3,45 s | 3,21 s |

Gain médian **2,39 s**, pire lecture à froid **6,72 s** contre un plafond dur de
18 s. Au vu de ces seuls chiffres, le critère C3 disait « arbitrage à rendre ».

**Mais quatre émetteurs sur cinq ont écrit ZÉRO fichier et ont quand même
gagné 1,6 à 3,2 s.** Un gain sans écriture ne peut pas venir du disque — c'est
ce qui a imposé l'expérience suivante.

### C4 — le disque n'apporte RIEN entre deux processus

Trois processus, un seul facteur qui change, et un témoin obligatoire :

| processus | cache | durée |
|---|---|---:|
| A | neuf (il garnit le disque) | 6,66 s |
| B | **le même, disque chaud, mémoire froide** | **6,00 s** |
| C | **témoin : cache vide** | 6,42 s |

**B n'est pas distinguable de C.** Les 0,42 s d'écart sont dans le bruit du
réseau de la SEC, que les lectures précédentes mesurent à ±1,5 s sur le même
émetteur. Le gain de C3 est donc une **mémoïsation en mémoire** d'edgartools,
qui ne survit à aucun redémarrage — et pas le cache sur disque.

Le critère C3, posé d'avance, disait : *écart médian sous 1 s et aucun émetteur
au-dessus de 18 s → on éteint*. Mesuré entre processus, l'écart est de 0,42 s et
aucun émetteur n'approche le plafond. **Le critère dit d'éteindre.**

### Et il n'y a AUCUN INTERRUPTEUR pour le faire

Le seul levier supporté par edgartools est `EDGAR_CACHE_DIR`, qui **déplace** le
cache sans l'éteindre. Le cache d'ancres est un singleton privé de module
(`edgar/documents/utils/anchor_cache.py`, `_anchor_cache = AnchorCache()`) :
l'éteindre demanderait de le remplacer à l'exécution, c'est-à-dire la fragilité
que ce dépôt signale déjà pour les deux attributs privés de yfinance.

**Échanger 27 octets par motif inédit, sur un disque effacé trente fois par
jour, contre un remplacement de singleton privé à revérifier à chaque montée de
version : ce n'est pas un bon échange.** Le constat est réfuté ; le correctif
qu'il proposait n'existe pas et ne manquerait à personne.

### Le débit — la question de D252, posée au régulateur

`EDGAR_ACCESS_MODE` ne règle pas le cache : il règle le **débit**, et le mode par
défaut (`NORMAL`) ouvre jusqu'à **dix connexions simultanées**. D252 venait de
montrer sur Yahoo qu'un seul de nos appels peut en valoir quatre ; ici la
sanction d'un dépassement n'est pas la même — un ban par IP à déblocage manuel.

| émetteur | requêtes HTTP | jetons de `SEC_LIMITER` | ratio | hôtes |
|---|---:|---:|---:|---|
| KO | 13 | 12 | **1,08** | `data.sec.gov` 8, `www.sec.gov` 5 |
| MRK | 12 | 11 | **1,09** | `data.sec.gov` 8, `www.sec.gov` 4 |

**Le budget borne bien le trafic, et pas seulement les intentions.** À 6 req/s
de réglage, le débit réel vaut 6,5 req/s contre les 10 de la politique SEC. Le
surplus d'une requête sur treize est compatible avec une seule redirection
suivie par `httpx`. C'est la marge que `test_le_budget_SEC_reste_sous_la_politique_du_regulateur`
garde — pas le chiffre.

## Le faux pas, et c'est le même que celui que ce dépôt se reproche

**La première passe a conclu d'un UNIQUE échec.** PFE a dépassé le plafond de
18 s sur un cache vide, et j'en ai déduit que le cache était portant — au point
de monter une expérience pour « prouver » qu'il était inter-émetteurs.
L'expérience a réfuté son hypothèse : **PFE répond en 6,11 s sur un cache
vide**, et les 18 s étaient de la variance réseau.

> Un seul échec n'est pas une mesure, et une explication construite dessus
> survit d'autant mieux qu'elle est élégante.

C'est ce qui a imposé la reprise sur cinq émetteurs, puis le témoin de C4. Les
deux corrections ont changé la conclusion du lot.

## La décision

| constat | décision |
|---|---|
| **F249** (soumissions SGML sans plafond) | **RÉFUTÉ** : stockage local éteint, 27 octets par ancre, médiane de **0 fichier** par lecture, répertoire éphémère effacé 17 à 51 fois par jour, et **aucun gain mesurable** entre deux processus |
| le correctif proposé (« couper le cache ») | **sans objet** : aucun interrupteur supporté, et couper ne rendrait rien |
| **F26** (budget d'octets du journal) | **reste BLOQUÉ** — il demande un `ALTER` sur une table d'audit peuplée, donc un go de Daoudi |

Ce que le lot livre n'est donc pas un correctif mais une **réfutation gardée** :
`tests/test_d254_cache_ancres.py` verrouille les deux interrupteurs qui
rendraient F249 vrai (stockage local, stockage nuage), vérifie qu'aucun code du
dépôt ne les allume, et garde la marge du budget SEC.
