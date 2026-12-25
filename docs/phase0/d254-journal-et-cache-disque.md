# D254 — ce que le journal MCP et le cache disque accumulent vraiment

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence des
mesures, et `docs/d254-journal-et-cache-disque.md` celui de la décision.

Mesures du **2026-12-25**, rejouables :

```
PYTHONIOENCODING=utf-8 ./.venv/Scripts/python.exe \
    -m scripts.measure_d254_journal_et_cache
```

Aucun réseau, aucune base, **aucune donnée de production touchée**.

## 0. Ce que la mesure cherche

D254 porte quatre constats de l'audit sécurité du 2026-12-19. **Deux sont déjà
livrés** et la file ne le disait pas ; les deux autres sont mesurés ici, et la
mesure **change le correctif que l'audit proposait** dans les deux cas.

| constat | état réel, mesuré |
|---|---|
| **F63** — une exception remonte au client MCP avec le SQL | **livré** par `#1338` (`raise_app_exceptions=False`) |
| **F52** — FastMCP sans `transport_security` | **livré** par `#1338` (`TransportSecuritySettings`) |
| **F26** — `mcp_call_log` sans quota ni purge | mesuré ici, §1 |
| **F249** — edgartools garde des soumissions SGML entières | mesuré ici, §2 — **le constat ne décrit pas cette installation** |

Que F63 et F52 soient livrés depuis le matin même sans que la ligne de file
bouge est le défaut récurrent du dépôt, pas un détail : **une feuille n'est pas
la ligne de la file**, et la réciproque mord aussi.

## 1. F26 — le budget du journal, et l'obstacle que l'audit n'a pas vu

### 1.1 Ce que le journal coûte, depuis les volumes déjà mesurés

Volumes de la Phase 0 du journal (`docs/phase0/journal-mcp.md`) : médiane
**37 appels par jour actif**, pic **476** ; réponse servie médiane **6 461 o**,
maximum **194 066 o**.

| régime | par jour | par an |
|---|---:|---:|
| médiane (37 × 6 461 o) | 0,23 Mo | **0,08 Go** |
| pic d'appels, réponse médiane | 2,93 Mo | 1,05 Go |
| **pic d'appels, réponse maximale** | **88,07 Mo** | **31,39 Go** |

**Le pire cas absolu n'est pas le régime courant** — il suppose 476 appels
servant chacun 194 Ko, tous les jours. Le régime courant tient dans **87 Mo par
an**, ce qui n'inquiète aucune base. Mais **rien ne borne le pire cas**, et
c'est exactement ce que le constat nomme.

### 1.2 Les deux obstacles au correctif proposé, mesurés et non supposés

L'audit demande « quota par appelant et budget d'octets par jour sur le
journal », donc une purge. **Les deux moitiés butent sur le schéma.**

**1. Il n'y a pas d'appelant.** `mcp_call_log` n'a **aucune colonne
d'appelant** — `id`, `called_at`, `path`, `params`, `http_status`, `bytes`,
`sha256`, `body` — et le serveur MCP n'en distingue qu'un seul : la clé
partagée. Un quota « par appelant » **n'est pas exprimable** sur ce schéma.

**2. La purge contredit le trigger.** La table est **en ajout seul par
trigger** (`audit_append_only`, rendus par `scripts.audit_trail_ddl`) —
vérifié dans `app/db/models.py` par la mesure. Le `DELETE` est interdit **par
construction, et c'est voulu**. Purger demanderait de lever la garantie d'ajout
seul d'une piste d'audit : **une décision qui ne se prend pas au détour d'un
correctif de volume.**

### 1.3 Le seul levier licite, et pourquoi il demande quand même une migration

Sans toucher ni au schéma ni au trigger, le levier est **à l'écriture** :
cesser de garder le **corps** au-delà d'un budget, en gardant chemin, taille et
empreinte. La colonne `body` est déjà `nullable`, donc rien à altérer.

**Mais `body = NULL` porte DÉJÀ deux sens** : la réponse refusée au-dessus du
plafond de transport (`transported=False`), et des octets qui ne sont pas un
texte que Postgres accepte (UTF-8 invalide, caractère nul). Un **troisième**
sens sous le même `NULL` serait l'ambiguïté que ce dépôt proscrit partout
ailleurs — et les deux premiers sont **déjà** indiscernables l'un de l'autre
depuis la ligne.

Distinguer demande donc **une colonne**, donc un `ALTER` sur une table peuplée,
donc **une migration à la main** : Alembic a été retiré, `create_all` ne
recrée `transactions` que vide, et le dépôt documente qu'un changement de schéma
sur une table peuplée se migre à la main.

**C'est pour cela que F26 n'est pas corrigé ici.** Toucher au schéma d'une table
d'audit en production relève des cas qui demandent un « go » de Daoudi, et le
bâcler sous un `NULL` ambigu serait pire que l'attendre. Ce qui est fait : la
mesure, l'obstacle nommé, et la ligne de file qui le dit.

## 2. F249 — le cache disque, et le constat ne décrit pas cette installation

### 2.1 Ce que le cache contient réellement

Mesuré sur la machine qui lit la SEC depuis des semaines. **Les fichiers ne sont
jamais désérialisés** : un pickle est du code, et le désérialiser serait
exécuter ce que la SEC a servi.

| | valeur mesurée |
|---|---|
| edgartools | **5.49.0** |
| `is_using_local_storage()` | **False** |
| `is_cloud_storage_enabled()` | **False** |
| répertoire | `C:\Users\daoud\.edgar_cache` |

| dossier | fichiers | poids | moyenne |
|---|---:|---:|---:|
| `anchors` | **3 401** | **88,43 Ko** | **27 o** |

**Il n'y a pas d'autre dossier.**

### 2.2 Ce que la mesure corrige dans le constat

Le constat annonce « des soumissions SGML entières, sans plafond ». **Ce n'est
pas ce que cette installation écrit.** Le stockage local, qui est le chemin qui
garde les soumissions, est **éteint** — et il l'est par défaut, aucune variable
`EDGAR_USE_LOCAL_DATA` n'étant posée.

Ce qui grossit est le **cache d'ancres** de `edgar.proxy.html_extractor`, que
notre chemin gouvernance emprunte (`app/services/edgar.py`). Ce sont des
**marqueurs de 27 octets en moyenne**.

### 2.3 Ce qui reste réel, et pourquoi l'éteindre est un ÉCHANGE

Le poids n'est pas le sujet : 88 Ko après des semaines. **Le nombre de fichiers
l'est** — 3 401, rien ne le borne, et il grandit à chaque document lu. Sur un
conteneur dont le système de fichiers est éphémère, c'est une fuite lente plutôt
qu'un risque de saturation.

Et **l'éteindre n'est pas un correctif gratuit** : chaque lecture de gouvernance
relirait le HTML du proxy, dont le dépôt mesure déjà qu'il coûte 2,5 à 14,7 s à
froid en production contre un plafond dur de 18 s. **Le coût de l'extinction
n'est pas mesuré ici**, et le dire vaut mieux que de couper un cache dont on
ignore ce qu'il économise.

Les deux autres caches à pickles d'edgartools (`documents/ranking/cache.py`,
`documents/utils/anchor_cache.py`) **portent leurs propres bornes** dans la
bibliothèque — éviction LRU, TTL de 24 h, `unlink` — ce qui est une raison de
plus de ne pas en réécrire une par-dessus.

## 3. Ce que ce lot livre, et ce qu'il n'invente pas

| | |
|---|---|
| **livré** | la mesure rejouable, les deux constats déjà faits rendus à la file, les deux obstacles de F26 nommés, le constat F249 corrigé sur mesure |
| **pas livré, et dit** | le budget d'octets du journal (demande une colonne, donc une migration à la main sur une table d'audit peuplée) ; l'extinction du cache d'ancres (demande d'abord de mesurer ce qu'il économise) |

**Aucun chiffre de cette page n'a été écrit avant sa mesure**, et deux d'entre
eux contredisent l'audit : il n'y a pas d'appelant à qui donner un quota, et il
n'y a pas de soumission SGML sur le disque.
