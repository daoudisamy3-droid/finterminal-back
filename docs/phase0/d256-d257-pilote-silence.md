# D256 et D257 — le pilote se tait et ne se regarde pas : critères AVANT la mesure

**Poussé avant toute lecture.** Les deux dettes viennent de la même autopsie
(`docs/phase0/pilote-pause-silencieuse.md`) : une panne muette de **quatre
jours**, 830 tours `tour : pause` du 21/12 14:29 au 25/12, et pas un message.

Elles sont traitées ensemble parce qu'elles sont **les deux moitiés d'un seul
silence** : D256 est l'état qu'on oublie, D257 la cause qu'on n'a pas vue. Les
séparer ferait deux correctifs qui se croisent dans le même `un_tour`.

## Les quatre critères

### C1 — le silence de la pause est-il vraiment TOTAL ?

**Mesure** : lire la branche de pause de `un_tour`, et surtout **compter dans le
journal réel** les messages émis pendant les 830 tours de pause.

**Réfutation** : si le pilote a émis ne serait-ce qu'un rappel pendant cette
fenêtre, le constat est faux et le lot se réduit à régler une **fréquence**, pas
une absence.

### C2 — quel seuil de disque, et sur quelle mesure ?

C'est le critère qui empêche d'inventer un chiffre. Le dépôt proscrit les
constantes arbitraires.

**Mesure** : l'espace libre actuel, la taille réelle de ce que le pilote écrit
par jour (journaux, dépôts de travail, fichiers temporaires), et de là le délai
que laisse un seuil donné.

**Décision posée d'avance** : le seuil est fixé pour laisser **au moins 24 h**
entre l'avertissement et la saturation, au débit d'écriture mesuré. Un seuil qui
prévient trop tard ne sert à rien ; un seuil qui crie tous les jours est pire,
parce qu'on apprend à l'ignorer — et c'est exactement le défaut de D256.

### C3 — le rappel ne doit pas devenir le bruit qu'il remplace

**Mesure** : la cadence des tours du pilote, et donc le nombre de rappels qu'une
pause d'une semaine produirait.

**Décision posée d'avance** : **un rappel par jour au plus**, et il doit dire
depuis quand la pause dure — un message identique répété ne se distingue pas
d'un doublon, et le fil en porte plus de 150 par jour actif. Si la mesure montre
qu'un rappel quotidien dépasse les autres messages en volume, on espace.

### C4 — un relevé de disque ne doit pas coûter un tour

**Mesure** : la durée de `shutil.disk_usage` sur le volume du pilote, et la
taille de l'historique après un an de relevés à la cadence mesurée.

**Décision posée d'avance** : la mesure entre dans le tour si elle coûte **moins
de 50 ms** et si l'historique d'un an tient **sous 1 Mo**. Au-delà, elle est
reléguée hors du tour et on le dit.

## Ce que ces lots ne feront pas

- **Ils ne lèveront pas la pause.** C'est un état qu'un humain pose et qu'un
  humain seul retire ; le pilote qui se réveillerait tout seul serait un pilote
  dont la pause ne veut plus rien dire.
- **Ils ne supprimeront rien sur le disque.** Avertir n'est pas nettoyer, et un
  pilote qui efface des fichiers sous ses propres pieds est un autre incident.
- **Aucun seuil écrit avant sa mesure** : le chiffre vient du relevé, pas
  l'inverse.
- **D258 n'est pas traitée ici** : l'autopsie l'a mesurée **latente**, jamais
  empruntée, et un chemin jamais pris se corrige après ceux qui l'ont été.

## Ce que la mesure a trouvé — D257 avait tort sur la cause

### C1 — la pause était bien TOTALEMENT muette, mais le disque, lui, a parlé 126 fois

Relevé dans `logs/moteur.log`, fenêtre du 21 au 25/12 : **1 326 lignes**, dont
**553 tours `tour : pause`** et **156 lignes du fil Telegram**. La clause de
réfutation du critère C1 semblait donc s'appliquer — jusqu'à ce qu'on lise ces
156 lignes.

| ce que disaient les 156 lignes | occurrences |
|---|---:|
| `fil Telegram : [Errno 28] No space left on device` | **126** |
| `HTTP Error 502: Bad Gateway` | 3 |
| `gh api … (HTTP 503)` | 2 |
| divers délais dépassés | ~25 |

Et **zéro ligne mentionnant la pause**, hors des 553 `tour : pause`.

**Donc : le constat de D256 tient entier, et celui de D257 est faux sur sa
cause.** Le pilote n'était pas aveugle à son disque — il a écrit la cause, par
son nom, **126 fois**. Ce qui manquait n'était pas une sonde, c'était un
**canal** : le seul moyen qu'il avait de prévenir était celui que la panne
cassait.

> Une alarme qui voyage par le canal que la panne coupe n'est pas une alarme.

C'est toute la raison du seuil. Il ne sert pas à constater le disque plein — à
ce moment-là, plus rien ne part. Il sert à parler **pendant qu'il reste de la
place pour parler**. Et c'est pourquoi le relevé est placé **en première ligne
de `un_tour`, avant même le test de pause** : le mettre après le `return
"pause"` aurait reproduit trait pour trait la panne du 21/12.

### C2 — le seuil, et il vient du relevé

| mesure | valeur | comment |
|---|---|---|
| espace libre au 2026-12-26 | **40,6 Gio** sur 236,9 | `shutil.disk_usage('C:/')` |
| rythme de remplissage | **−2,95 Gio/jour** | 45,0 Go au 25/12 → 40,6 au 26/12 |
| saturation prévue | **~14 jours** | au rythme ci-dessus |

| seuil | délai restant après l'alerte | verdict |
|---|---:|---|
| 5 Gio | 1,7 jour | trop près du point où les écritures de la file Telegram échouent |
| **10 Gio** | **3,4 jours** | **retenu** |
| 20 Gio | 6,8 jours | crierait dès aujourd'hui |

Le critère posé d'avance exigeait **au moins 24 h** entre l'avertissement et la
saturation : 10 Gio en laisse 3,4 jours. Et 20 Gio est écarté pour la raison
même de D256 — **un seuil qui crie tout de suite s'apprend à s'ignorer**.

**Une seconde raison de parler a été ajoutée après coup : la TENDANCE.** 30 Gio
libres mais 20 Gio perdus par jour, c'est 1,5 jour et non trois ; sans cette
règle, un remplissage brutal ne serait annoncé que douze heures avant la panne.

### Et la question que l'autopsie laissait ouverte : la part du pilote

L'autopsie notait que « ce qui a rempli le disque reste inconnu ». Sa part à lui
est maintenant mesurée :

| ce que le pilote écrit | taille | fichiers | rythme |
|---|---:|---:|---:|
| `logs/reveil-*.jsonl` | 3 218 Mio | 2 913 | **78 Mio/jour** |
| `logs/*.png` | 51 Mio | 239 | 1,3 Mio/jour |
| `logs/moteur.log` | 0,6 Mio | 2 | 0,1 Mio/jour |
| `depot/` (clones de travail) | 8 900 Mio | — | — |
| **total du dossier pilote** | **12 884 Mio** | — | — |

**Le pilote n'est PAS le principal responsable** : ses 78 Mio/jour pèsent **2,6 %**
des 2,95 Gio/jour mesurés sur le volume. Le reste n'est toujours pas nommé, et
ce lot ne prétend pas le nommer — **il prévient, il n'accuse pas.**

### C3 — un rappel par jour, et il dit depuis quand

288 tours par jour à `ATTENTE = 300 s`. Sans plafond, un rappel par tour ferait
**288 messages** dans un fil qui en porte déjà 150 les jours actifs. Plafond
mesuré en place : **un message par jour au plus**, horloge distincte pour
chacune des deux veilles — elles ne doivent pas se faire taire l'une l'autre.

Le rappel porte la durée dans l'unité qui convient (minutes, heures, jours) :
quatre jours et douze minutes appellent deux réactions différentes, et c'est
toute la différence entre l'incident du 21/12 et un arrêt volontaire.

### C4 — le relevé tient dans le tour

| critère posé d'avance | mesure | verdict |
|---|---|---|
| moins de 50 ms par relevé | **0,023 ms** (moyenne sur 200) | **passe** |
| un an d'historique sous 1 Mio | **317 Kio** | **passe** |

L'historique n'accepte **qu'un point par heure** — 34 points sur 33 h de tours
simulés — et il est borné à deux semaines. Il est stocké en **liste de paires et
non d'objets**, parce qu'il traverse le JSON d'état que `charger()` relit sans
connaître nos classes.

Et le débit reste **`null`** tant qu'il n'y a pas une heure de recul : une pente
sur deux relevés de la même minute dirait n'importe quoi — **exactement le
reproche que je me fais sur la mesure d'origine**, deux points à 1,5 jour
d'écart.

## La décision

| point | décision |
|---|---|
| le constat de D256 | **confirmé** : zéro rappel sur 553 tours de pause |
| le constat de D257 | **corrigé** : le pilote voyait, il ne pouvait pas le dire |
| seuil | **10 Gio**, pour 3,4 jours de marge au rythme mesuré |
| seconde règle | la **tendance** : parler si la saturation est sous 72 h, même au-dessus du seuil |
| cadence | **un message par jour**, deux horloges distinctes |
| place dans le tour | **avant** le test de pause — sinon la panne du 21/12 se reproduit |
| ce que le module ne fait pas | il ne supprime rien, ne lève pas la pause, n'émet rien lui-même |

## Ce qui reste

- **D258 n'est pas traitée** : l'autopsie l'a mesurée **latente**, jamais
  empruntée. Un chemin jamais pris se corrige après ceux qui l'ont été.
- **Le code est inerte tant que le pilote n'a pas redémarré** : c'est un seul
  processus, et il tourne. Le redémarrage n'est pas fait dans ce lot.
- **Ce qui remplit les 97 % restants du disque n'est pas identifié.** Le relevé
  horodaté que ce lot installe est précisément ce qui permettra de le savoir la
  prochaine fois.
