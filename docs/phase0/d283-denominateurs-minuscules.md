# D283 — les dénominateurs minuscules de `shares_change_pct` : protocole

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence des
critères de la mesure. **Il est poussé AVANT la première lecture de donnée**,
parce que le défaut que ce dépôt a rencontré quatre fois en un mois est la
conclusion écrite avant la mesure.

## Ce que la dette pose

D278 a mesuré, sur le cadre 2024, que **240 émetteurs sur 4 413 (5,44 %)**
avaient moins d'un million d'actions l'exercice précédent, et qu'ils
fournissent **126 des 344** dépassements de 100 % de variation (36,6 %) —
contre 11 (3,2 %) pour les formes split que D260 visait. Le maximum servi est
**+23 067 847 500 %**, depuis **UNE** action.

**La donnée est juste** : ce sont des coquilles qui se remplissent (SPAC avant
introduction, fusion inversée). Aucun filtre n'est donc envisageable — le dépôt
proscrit les heuristiques d'absurdité, et écrêter supprimerait de la vraie
donnée sur des milliers d'émetteurs qu'on ne peut pas tester un à un.

La dette ne demande pas de filtrer. Elle demande de trancher entre **deux**
options, et de mesurer avant de trancher :

1. un percentile calculé sur la population restreinte (actions t−1 ≥ 1 million)
   **servi À CÔTÉ** de celui de la population entière, jamais à sa place ;
2. ou un simple `population_note`, et rien de plus.

**Contrainte absolue, non négociable** : ne JAMAIS remplacer le percentile
servi. Il porte sur la population réelle, et c'est sa définition.

## Les critères, décidés maintenant

**C1 — l'ampleur.** Dans au moins un secteur d'au moins vingt émetteurs, l'écart
de percentile entre population entière et population restreinte dépasse
**5,0 points** sur au moins une des variations de référence.
→ si OUI : l'option (1) est justifiée. Si NON : option (2), et rien de plus.

Le seuil de 5 points n'est pas tiré au sort : D278 a accepté de **nommer** plutôt
que de refuser pour **0,42 point** au pire. Cinq points, c'est douze fois cette
distorsion — au-delà, deux lecteurs du même secteur ne lisent plus le même rang.

**C2 — la servabilité.** La population restreinte garde au moins **vingt**
émetteurs dans au moins **huit** secteurs sur les douze de l'écran.
→ si NON : un second percentile serait retenu dans la majorité des secteurs,
donc l'option (1) tombe quelle que soit l'ampleur mesurée en C1. Vingt est le
seuil DÉJÀ servi (`sector_comparison`), pas un seuil neuf.

**C3 — la contagion aux quartiles.** Pour chaque secteur, l'écart relatif de la
médiane et des quartiles entre les deux populations est relevé. Si la médiane
bouge de plus de **2,0 points de pourcentage** dans au moins un secteur, les
quartiles servis sont concernés eux aussi, et le lot devra les servir des deux
côtés — pas seulement le percentile.

## Variations de référence

−50, −10, 0, +1, +5, +10, +25, +50, +100 %. Les quatre premières de D278 (0, 1,
5, 10) sont reprises telles quelles, pour que les deux mesures se comparent.

## Ce que la mesure NE fera PAS

- Aucun filtre, aucun écrêtage, aucune heuristique d'absurdité.
- Aucune lecture d'écriture : `universe` est lue en SELECT seul, et c'est la
  même requête que le chemin servi.
- Aucun appel SEC hors `SEC_LIMITER`, un seul processus à la fois.
- Aucune ligne de `app/` avant que les critères soient tranchés.

## Rejouable

    PYTHONIOENCODING=utf-8 ./.venv/Scripts/python.exe \
        -m scripts.measure_d283_denominateurs_minuscules

## Ce que la mesure a trouvé

Cadre 2024, lu le 2026-12-26 : **2 appels SEC** (le nombre d'actions de clôture
de l'exercice et celui du précédent), **4 772 émetteurs** à t, **4 972** à t−1,
**4 413** dans la population servie, dont **240 (5,44 %)** à moins d'un million
d'actions à t−1. Les chiffres de D278 sont reproduits au centième près.

### C2 — la servabilité : TIENT

| secteur | population entière | restreinte | perdus | garde vingt ? |
|---|---:|---:|---:|---|
| Health Care | 849 | 774 | **75** | oui |
| Financials | 567 | 559 | 8 | oui |
| Information Technology | 547 | 528 | 19 | oui |
| Industrials | 454 | 440 | 14 | oui |
| Consumer Discretionary | 329 | 320 | 9 | oui |
| Real Estate | 180 | 176 | 4 | oui |
| Materials | 165 | 162 | 3 | oui |
| Consumer Staples | 133 | 127 | 6 | oui |
| Energy | 130 | 128 | 2 | oui |
| Communication Services | 111 | 108 | 3 | oui |
| Utilities | 65 | 65 | **0** | oui |

**11 secteurs sur 11** gardent vingt émetteurs. C2 tient — mais C2 seul ne
justifie rien : il dit qu'on POURRAIT servir un second percentile, pas qu'on
doit.

**Et il dit autre chose, que la dette ne demandait pas : la répartition est très
inégale.** 75 des 240 émetteurs sont dans la SEULE santé — **8,83 %** de ses 849
contre **0,00 %** des 65 services aux collectivités. Un lecteur de la santé lit
une queue dont un émetteur sur onze porte un dénominateur minuscule, et le
compteur global de 5,44 % le lui cache.

### C1 — l'ampleur : TOMBE

Écart de percentile (restreinte − entière), en points, par secteur et par
variation de référence :

| secteur | −50 % | −10 % | 0 % | +1 % | +5 % | +10 % | +25 % | +50 % | +100 % |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Health Care | −0,90 | −1,10 | −0,20 | +0,80 | +2,40 | +2,90 | +4,10 | +4,60 | **+4,70** |
| Financials | −0,10 | −0,30 | 0,00 | +0,40 | +0,60 | +0,60 | +0,70 | +0,80 | +0,70 |
| Information Technology | −0,10 | −0,10 | +0,30 | +0,80 | +1,40 | +1,70 | +1,70 | +2,00 | +2,20 |
| Industrials | +0,20 | 0,00 | +0,50 | +1,10 | +1,60 | +1,70 | +2,00 | +1,80 | +1,80 |
| Consumer Discretionary | −1,10 | −1,00 | +0,20 | +0,70 | +1,10 | +1,30 | +1,40 | +1,50 | +1,50 |
| Real Estate | −1,60 | −1,60 | −1,00 | −0,50 | 0,00 | +0,20 | +0,30 | +0,50 | +0,60 |
| Materials | +0,10 | +0,10 | +0,70 | +1,20 | +1,40 | +1,50 | +1,60 | +1,80 | +1,80 |
| Consumer Staples | +0,40 | +0,40 | +2,10 | +3,00 | +3,00 | +3,10 | +3,40 | +3,50 | +3,60 |
| Energy | 0,00 | +0,10 | −0,10 | +0,10 | +0,20 | +0,30 | +0,60 | +0,70 | +0,70 |
| Communication Services | +0,20 | +0,30 | +0,30 | +0,60 | +1,10 | +1,30 | +1,50 | +1,60 | +0,70 |
| Utilities | 0,00 | 0,00 | 0,00 | 0,00 | 0,00 | 0,00 | 0,00 | 0,00 | 0,00 |

**Écart le plus fort : +4,70 point**, Health Care à +100 % de variation.
**4,70 < 5,00 : C1 TOMBE, et l'option (1) est refusée.**

Le seuil n'a pas été choisi après la lecture : il est écrit dans la première
moitié de ce fichier, poussée au commit `e987d27c` avant le premier appel SEC.

Il faut dire les deux moitiés de ce résultat, parce qu'une seule des deux
mentirait. **L'écart est réel et il est onze fois celui de D278** (4,70 contre
0,42 point) — ce n'est pas du bruit. **Et il reste sous le seuil** : servir deux
rangs pour la même société coûterait au lecteur une ambiguïté permanente
(« lequel est le mien ? ») pour corriger au mieux 4,7 points sur une échelle
de cent, dans un seul secteur, à la variation la plus extrême des neuf.

### C3 — la contagion aux quartiles : TOMBE, et la mesure CORRIGE le critère

| secteur | q1 | q1 restr. | médiane | méd. restr. | q3 | q3 restr. | Δ médiane |
|---|---:|---:|---:|---:|---:|---:|---:|
| Health Care | 0,22 | 0,22 | 4,24 | 3,52 | **33,39** | **25,98** | −0,72 |
| Financials | −0,87 | −0,86 | 0,26 | 0,25 | 2,93 | 2,68 | −0,00 |
| Information Technology | −0,31 | −0,34 | 1,21 | 1,13 | 10,16 | 8,77 | −0,08 |
| Industrials | −1,31 | −1,34 | 0,16 | 0,14 | 2,36 | 2,13 | −0,02 |
| Consumer Discretionary | −3,03 | −2,83 | 0,00 | 0,00 | 1,54 | 1,47 | +0,00 |
| Real Estate | 0,00 | 0,00 | 0,48 | 0,50 | 5,86 | 5,86 | +0,03 |
| Materials | −0,68 | −0,70 | 0,36 | 0,33 | 6,19 | 4,79 | −0,03 |
| Consumer Staples | −0,98 | −1,11 | 0,15 | 0,11 | 2,40 | 1,83 | −0,04 |
| Energy | −0,63 | −0,59 | 0,56 | 0,56 | 11,21 | 10,53 | +0,00 |
| Communication Services | −1,31 | −1,49 | 0,62 | 0,54 | 5,10 | 4,36 | −0,08 |
| Utilities | 0,23 | 0,23 | 1,35 | 1,35 | 4,88 | 4,88 | +0,00 |

Déplacement de médiane le plus fort : **−0,72 point** (Health Care), sous les
2,0 décidés d'avance. **C3 TOMBE.**

**Mais le critère était braqué sur la mauvaise statistique, et c'est la trouvaille
du lot.** Le troisième quartile de la santé passe de **33,39 % à 25,98 %**, soit
**7,41 points de pourcentage** — **dix fois** le déplacement de la médiane que
C3 surveillait. C'est le chiffre SERVI le plus déplacé par la restriction, et
aucun des trois critères ne le visait. Il est donc nommé dans le caveat, avec son
ampleur.

Une médiane est robuste à une queue par construction : la surveiller pour mesurer
l'effet d'une queue, c'est choisir la statistique qui ne peut pas bouger. Le
critère n'était pas faux, il était mal visé — et un critère mal visé passe
d'autant plus facilement qu'il est écrit d'avance.

### Recoupement de la distribution entière

| | n | p1 | p5 | médiane | p95 | p99 | maximum |
|---|---:|---:|---:|---:|---:|---:|---:|
| entière | 4 413 | −98,62 | −83,44 | +0,68 | +224,61 | +6 276,60 | **+23 067 847 500** |
| restreinte | 4 173 | −98,33 | −81,77 | +0,63 | +104,85 | +708,75 | +36 760 |

Les percentiles hauts changent d'un ordre de grandeur (**p99 : 6 277 contre
709**) alors que le rang d'une société donnée bouge de moins de cinq points.
Ce n'est pas une contradiction : la queue est **longue** et **peu peuplée**.
Déplacer p99 demande 1 % de la population, déplacer un rang en demande autant
que l'écart de rang.

## La décision

**Option (2), et rien de plus** — le compteur nommé, pas le second percentile.
Avec trois ajouts que la mesure a rendus nécessaires :

1. **Le décompte est ventilé PAR SECTEUR** (`population_sector`), parce que le
   global de 5,44 % cache un 8,83 % dans la santé et un 0,00 % ailleurs. Gratuit :
   les deux cadres d'actions sont déjà en mémoire, aucun appel SEC de plus — six
   cadres avant, six après, et un test le compte.
2. **Le caveat porte l'AMPLEUR MESURÉE** (4,70 / 0,72 / 7,41), pas seulement la
   limite. « La queue vient d'un dénominateur minuscule » laissait le lecteur
   sans moyen de savoir si cela déplace son rang de 0,4 ou de 40 points.
3. **Le troisième quartile est nommé comme le chiffre le plus déplacé**, puisque
   c'est ce que la mesure a trouvé et qu'aucun critère ne cherchait.

Ce qui n'est PAS fait, et qui ne le sera pas sans une mesure neuve : aucun
filtre, aucun écrêtage, aucun second percentile, et **le percentile servi n'est
jamais remplacé**. Un secteur sans petit dénominateur sert **0**, jamais `null` :
c'est une mesure, pas une absence.

## Les deux caches

Deux payloads changent de forme, donc deux bumps :
`SECTOR_FRAMES_CACHE_VERSION` **v2 → v3** et `RELATIVE_VALUATION_CACHE_VERSION`
**v19 → v20**. Sans eux, un cadre déjà chaud servirait le bloc par secteur à
`null` pendant **sept jours** — le TTL le plus long du dépôt côté cadres SEC.

Au passage, **les lignes de commentaire de `v18` et `v19` manquaient** : D277 et
D278 ont bumpé la constante sans documenter leur palier, alors que la liste
remonte à `v2`. Les trois lignes sont posées.

## Défis — dix, et TROIS sont tombés à ZÉRO

| défi | tests qui tombent |
|---|---:|
| 1. le percentile servi est remplacé par celui de la population restreinte | **1** |
| 2. les dénominateurs minuscules sont écartés du cadre | **2** |
| 3. le bloc par secteur sort du cadre caché | **1** |
| 4. le bloc par secteur n'est plus servi dans la réponse | 1 |
| 5. le caveat perd l'ampleur mesurée | 1 |
| 6. le comptage par secteur relit le cadre à la SEC | 3 |
| 7. la version de forme des cadres ne bouge pas | 1 |
| 8. la version du payload servi ne bouge pas | 1 |
| 9. le caveat est collé sur les trois métriques | 2 |
| 10. le seuil du petit dénominateur devient cent mille | 3 |

**Les défis 1, 2 et 3 sont passés sans qu'un seul test bouge au premier
passage**, et la cause est la même pour les trois : les tests grattaient la
SOURCE au lieu d'exercer le CODE.

Le troisième est le plus instructif. Le test exigeait la chaîne
`"shares_change_small_by_sector"` dans le module — et elle y est **deux fois** :
une fois au site qui PRODUIT la clé, une fois au site qui la LIT. Renommer la
clé produite laissait le grep vert grâce au consommateur. **Un grep de source ne
distingue pas un producteur d'un consommateur**, et c'est exactement ce qu'un
test de forme de payload doit distinguer.

Fermés en appelant les fonctions : `_sector_distributions` sur un chemin froid
avec cadres et session simulés (défis 3 et 6, ce dernier par le COMPTE d'appels),
`_ratios_by_cik` sur un émetteur à mille actions (défi 2), et `sector_comparison`
sur une distribution à queue extrême (défi 1).

## Vérifications

| contrôle | résultat |
|---|---|
| `tests/test_d283_denominateurs_minuscules.py` | **15 passés** |
| dix défis, après révision | 1, 2, 1, 1, 1, 3, 1, 1, 2, 3 — **tous tombent** |
| périmètre valorisation / secteurs / cadres / qualité | **1 468 passés, 19 ignorés, 0 échec** |
| appels SEC du cadre | **6 avant, 6 après** |
| fins de ligne | module 717 CRLF, test 391 CRLF, mesure 211 CRLF — **0 LF nu** |

## Fichiers

- `app/services/relative_value.py` — le décompte par secteur, produit et servi.
- `app/services/relative_valuation.py` — le caveat avec son ampleur mesurée.
- `app/services/sec_frames.py` — `v3`.
- `tests/test_d283_denominateurs_minuscules.py` — 15 tests.
- `scripts/measure_d283_denominateurs_minuscules.py` — la mesure, rejouable.
