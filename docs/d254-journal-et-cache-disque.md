# D254 — le journal MCP et le cache disque, mesurés avant d'être touchés

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de la
décision, et `docs/phase0/d254-journal-et-cache-disque.md` celui des mesures.

## Ce que la file disait, et ce que le code disait

D254 portait quatre constats de l'audit sécurité du 2026-12-19. **Deux étaient
déjà livrés** — F63 (`raise_app_exceptions=False`) et F52
(`TransportSecuritySettings`), partis avec `#1338` le matin même — **et la ligne
de file ne le disait pas**.

Ce n'est pas un détail de tenue de registre : c'est le défaut récurrent du
dépôt, et il mord dans les deux sens. **Une feuille n'est pas la ligne de la
file**, et la file peut aussi bien annoncer un travail à faire qui est fait que
l'inverse. La première chose faite sur cette dette a donc été de **lire le
code** plutôt que de croire la file.

## F26 — le journal : le correctif proposé n'est pas applicable, et on dit pourquoi

### Le coût réel, et le pire cas que rien ne borne

| régime | par an |
|---|---:|
| courant (37 appels/jour, réponse médiane) | **0,08 Go** |
| pic d'appels, réponse médiane | 1,05 Go |
| **pic d'appels, réponse maximale** | **31,39 Go** |

Le régime courant n'inquiète aucune base. **Mais rien ne borne le pire cas**, et
c'est bien un défaut.

### Les deux obstacles, mesurés

L'audit demande « quota par appelant et budget d'octets par jour », donc une
purge. **Les deux moitiés butent sur le schéma, et c'est la mesure qui le dit :**

1. **Il n'y a aucune colonne d'appelant.** Le serveur MCP n'en distingue qu'un,
   la clé partagée. Un quota « par appelant » **n'est pas exprimable**.
2. **La purge contredit le trigger `audit_append_only`**, qui interdit le
   `DELETE` par construction et à dessein. Purger demanderait de **lever la
   garantie d'ajout seul d'une piste d'audit** — une décision qui ne se prend pas
   au détour d'un correctif de volume.

### Pourquoi le levier restant attend un « go »

Le seul levier licite est **à l'écriture** : cesser de garder le corps au-delà
d'un budget, en gardant chemin, taille et empreinte. Mais **`body = NULL` porte
déjà deux sens** (refus au-dessus du plafond de transport, octets non textuels),
**déjà indiscernables l'un de l'autre depuis la ligne**. Un troisième sens sous
le même `NULL` serait exactement l'ambiguïté que ce dépôt proscrit partout.

Distinguer demande **une colonne**, donc un `ALTER` sur une table d'audit
**peuplée**, donc une **migration à la main** — Alembic a été retiré et
`create_all` n'altère rien. Cela relève des cas qui demandent le « go » de
Daoudi, et **le bâcler sous un `NULL` ambigu serait pire que l'attendre**.

## F249 — le cache disque : le constat ne décrit pas cette installation

| mesuré | valeur |
|---|---|
| `is_using_local_storage()` | **False** |
| fichiers dans le cache | **3 401** |
| poids total | **88,43 Ko** |
| moyenne par fichier | **27 o** |
| dossiers | **un seul**, `anchors` |

L'audit annonce « des soumissions SGML entières, sans plafond ». **Le chemin qui
garde les soumissions est éteint**, et il l'est par défaut. Ce qui grossit est le
cache d'**ancres** de `edgar.proxy.html_extractor`, qu'emprunte notre chemin
gouvernance : des marqueurs de quelques dizaines d'octets.

**Ce qui reste réel n'est pas le poids mais le NOMBRE de fichiers** — rien ne le
borne, et il grandit à chaque document lu. Sur un conteneur au système de
fichiers éphémère, c'est une fuite lente, pas un risque de saturation.

**Et l'éteindre est un échange, pas un correctif gratuit** : chaque lecture de
gouvernance relirait le HTML du proxy, dont le dépôt mesure déjà qu'il coûte 2,5
à 14,7 s à froid en production contre un plafond dur de 18 s. **Le coût de
l'extinction n'est pas mesuré**, et le dire vaut mieux que de couper un cache
dont on ignore ce qu'il économise. Les deux autres caches à pickles
d'edgartools portent d'ailleurs **leurs propres bornes** dans la bibliothèque
(éviction LRU, TTL de 24 h, `unlink`) — une raison de plus de ne pas en
réécrire une par-dessus.

## Ce que ce lot livre, et ce qu'il n'invente pas

| | |
|---|---|
| **livré** | la mesure rejouable ; les deux constats déjà faits rendus à la file ; les deux obstacles de F26 nommés ; le constat F249 corrigé **sur mesure** |
| **pas livré, et dit** | le budget d'octets du journal — attend un « go », migration à la main sur une table d'audit peuplée ; l'extinction du cache d'ancres — attend d'abord la mesure de ce qu'il économise |

**Deux chiffres de ce lot contredisent l'audit** : il n'y a pas d'appelant à qui
donner un quota, et il n'y a aucune soumission SGML sur le disque. Aucun n'a été
écrit avant sa mesure.
