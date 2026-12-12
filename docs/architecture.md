# Architecture — ce que le terminal est devenu

Revue R73, écrite le 2026-12-12 sur `233c4c5b`. Trois sources, et aucune n'est la
mémoire : l'arbre du code (`python -m scripts.measure_architecture`, rejouable),
l'inventaire généré (`docs/inventaire.md`) et `/api/v1/health` lu en production
le 2026-12-12 à 22:46 UTC.

**Les nombres d'ici sont datés et se périment ; ceux de l'inventaire non.** Pour
savoir combien de routes, d'outils ou de tables existent, lire
`docs/inventaire.md`. Les trois frontières du §2 marquées « gardée » sont tenues
par `tests/test_measure_architecture.py`.

Cette revue constate et range. Elle ne propose **aucun** changement d'hébergeur,
de déploiement ou de sauvegarde : cela demande l'accord explicite de Daoudi.

## 1. La forme, en une page

```
 navigateur (dépôt front, SPA)     claude.ai / CLI
            |                             |
            |  HTTP + clé partagée        |  /mcp (clé ou jeton OAuth)
            v                             v
   +------------------ un processus uvicorn -------------------+
   |  middlewares : CORS > clé partagée > symbole de cotation  |
   |                                                           |
   |  routes/  <---- rappel ASGI, sans socket ---- outils MCP  |
   |     |                                                     |
   |  services/  (calcul pur, et un client par source)         |
   +-----|----------------------|---------------------|--------+
         v                      v                     v
   sources tierces      Redis (accélère)      Postgres
         ^                                            ^
         |          un service cron par travail       |
         +--- scripts/scheduled_refresh.py -----------+
                 surveillés par watchdog, lui-même
                 surveillé par watchdog_witness
```

Le back n'est plus « une API de fiches actions » : c'est **deux programmes qui se
parlent par Postgres**. Le serveur web lit les sources à la requête et met en
cache ; les travaux planifiés reconstruisent des jeux que le web ne fait que lire.
Rien d'autre ne les relie.

| couche | lignes | part de `app/` |
|---|---:|---:|
| `app/services/` | 76 425 | 71 % |
| `app/routes/` | 15 854 | 15 % |
| modules MCP | 7 632 | 7 % |
| `app/db/` | 3 042 | 3 % |
| reste (socle, modèles, `main`, outils) | 4 748 | 4 % |
| **`app/`** | **107 701** | |
| `scripts/` (mesures, gels, travaux) | 96 252 | — |

Une part importante de ces lignes est du commentaire qui porte une mesure : le
volume ne dit pas la complexité.

## 2. Les frontières

### Routes et services — gardée

Un service n'importe jamais une route (**0 lien**) ni `fastapi` (**0 module sur
180**) ; une route importe des services (132 liens). Un calcul se teste donc sans
application, et un travail planifié réutilise le même calcul que l'écran. Aucun
module n'est orphelin.

**Composer plusieurs familles se fait en rappelant les ROUTES**, pas leurs
services : la fiche synthèse et le lot de titres par le transport ASGI, l'agenda
et la note du matin par la fonction de route. La raison est mesurée sur `/all`,
qui recopie au lieu de rappeler et a divergé (§4).

### Boucles d'import — gardée

**Aucun cycle au chargement.** Trois boucles n'existent que par des imports
différés dans une fonction. La plus grande (13 modules) tient à un seul geste
voulu : un outil MCP rappelle l'application, que `app.main` construit. Les deux
autres : la base et ses modèles ; le risque et les cônes de volatilité.

### Serveur MCP

Un **transport** : il construit une URL, rappelle l'application par son propre
transport ASGI, rend le statut et le corps tels quels. Il ne calcule rien. Trois
conséquences tiennent l'ensemble :

- l'assistant et l'écran voient le même payload, erreurs étiquetées comprises ;
- le plafond de 200 Ko **refuse**, il ne tronque pas ;
- **aucun outil n'écrit**. La garantie est l'absence de l'outil.

### Écritures

Le web écrit trois choses, toutes saisies par Daoudi : les opérations du
portefeuille, la cible d'achats programmés, la liste suivie (plus les jetons
OAuth et le journal d'appels de l'assistant). Tout le reste de Postgres est écrit
par un script. `transactions` est la seule table qu'aucune source ne sait refaire.

### Symbole détenu, symbole coté

Une ligne est rangée sous la forme du relevé (`AIXA`) et cotée sous une autre
(`AIXA.DE`). La traduction se fait en **un** endroit, un middleware, et chaque
famille `/ticker/{symbol}/…` doit figurer dans une de ses deux listes : un test
l'exige.

## 3. Comment une donnée arrive à l'écran

**À la requête.** La route lit une chaîne de sources ordonnée, s'arrête à la
première qui répond et sert son nom dans `source`. Deux moteurs coexistent, et la
différence compte : `try_sources` ne passe à la suivante que sur une
**exception** et finit en 404 ou 503 ; `try_sources_chain` passe aussi sur `None`
et finit en 200 avec `source: "none"`. Mettre en tête de la première une source
qui rend un vide sans lever revient à supprimer toutes les suivantes.

**Depuis un jeu reconstruit.** Planification, seuil d'âge dans `/health` et
surveillant : les trois ou rien (`docs/doctrine-donnee-reconstruite.md`). Le
travail décide sur l'âge du jeu, pas sur le calendrier : un passage manqué se
rattrape au suivant.

**Le cache.** Redis, une clé par famille, une durée calée sur la fréquence de
changement de la donnée, une version dans la clé quand la forme change. Pour les
séries datées, c'est la **clé** (séance, heure) qui garantit la justesse, la
durée ne fait que libérer la mémoire. Les limiteurs de débit, eux, vivent dans le
processus : le budget SEC de 6 requêtes par seconde ne vaut que pour **un seul
processus web**, ce qu'est le `Procfile` aujourd'hui.

## 4. Ce qui s'est accumulé

Classé par ce que ça peut coûter. Chaque point renvoie à sa ligne de file.

**a. Une panne de Redis en cours de service ne se verrait nulle part** (D157).
`Cache.enabled` n'est posé qu'à la connexion, au démarrage. Ensuite, une lecture
ou une écriture qui échoue rend `None` et s'écrit au niveau `DEBUG`, que la
configuration des journaux (`INFO`) n'affiche pas ; `/health` sert
`redis_connected` depuis ce même drapeau, donc `true`. L'application resterait
juste mais lente, et chaque page repaierait les budgets des sources (FMP 250 par
jour, TwelveData 800). À l'inverse, un Redis absent au démarrage laisse le cache
éteint jusqu'au déploiement suivant, et là `/health` le dit. Lu dans le code ;
jamais observé en production.

**b. Hors États-Unis, une seule source.** Dans le plan international, **14
familles sur 14** commencent par Yahoo, et deux seulement ont un repli (la
cotation et les cours, par TwelveData, dont la couverture n'est pas mesurée). Les
9 autres familles sont vides : elles lisent des dépôts à la SEC. `yfinance` est borné
sous 0.3 : le passage en 1.x est refusé sur mesure
(`docs/yfinance-1x-arbitrage.md`). C'est le premier risque de disponibilité du
terminal, et il est connu, pas résolu.

**c. `/ticker/{symbol}/all` sert des chiffres que ses voisines ont corrigés**
(R77). La route recopie cinq familles au lieu de les rappeler : cotation en
`.info` brut, actualités par une autre chaîne de sources que `/news`, aucun
contrôle de division. L'écran ne l'appelle pas (son manifeste la déclare
« agrégat redondant ») et aucun outil MCP ne l'expose.

**d. Deux tables de routage, et sept entrées que personne ne lit** (R76).
`ROUTING_POLICY` et `_US_ROUTING`/`_INTL_ROUTING` décrivent en partie les mêmes
familles. Sans lecteur : `ohlcv_daily`, `macro_us`, `ipo_calendar`, `holders`,
`short_interest` et `off_exchange` dans la première, `holders` dans la seconde.
Seule la ligne `holders` se dit documentaire ; celle de `ohlcv_daily` affirme
« cette chaîne est enfin SUIVIE », alors que la route suit l'autre table. Même
ordre aujourd'hui, donc aucun chiffre faux ; changer l'une ne changerait rien.

**e. Des documents qui annoncent un autre programme** (R76). `README.md` décrit 39
outils MCP quand l'inventaire en compte 138, et un arbre de trois services ; la
description de `/quote` dit « FMP prioritaire » quand Yahoo est en tête depuis le
2026-09-18 ; l'étape « Compteur d'outils MCP » de la CI additionne trois modules
sur quatre et imprime **137**. Rien de tout cela n'est servi à l'écran.

**f. Cinq fichiers de plus de 2 400 lignes** : les deux modules d'outils MCP, les
routes d'un titre, les modèles de base, le DCF. Les découper ne corrigerait aucun
chiffre et rendrait leur historique illisible : **non recommandé** tant qu'aucune
modification n'y a buté.

**g. Chaque fusion redéploie tous les services planifiés** (D8, ouverte). Une
fusion à la minute d'un travail le fait sauter : le jeu des comptes présentés a
13 jours pour un seuil de 10 depuis le passage manqué du 06/12 (D114). Son
passage suivant est dimanche 13/12 à 04:00 UTC.

## 5. Ce qu'il ne faut pas défaire

- le rappel des routes pour composer, jamais la recopie ;
- `null` avec sa raison, jamais un défaut ni un `except` muet ;
- l'absence d'outil d'écriture côté MCP ;
- un seul processus web tant que les limiteurs de débit vivent en mémoire ;
- la séparation entre le web, qui lit, et les travaux, qui écrivent.

## 6. Limites de cette revue

Le script lit les imports, pas les appels : une famille de routage passée par une
variable non résolue passerait pour « sans lecteur », donc les sept entrées du
§4d ont été recoupées par une recherche de texte. Ni le dépôt du front, ni la
configuration Railway (hors dépôt), ni les temps de réponse n'ont été revus.
