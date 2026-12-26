# D8 — une fusion peut faire manquer un passage de cron

## Pourquoi ce lot commence par un aveu

**J'ai annoncé ce défaut corrigé deux fois, à tort, le 2026-11-15**, et la file
le consigne : essai 1 (`["**", "!docs/**", "!**/*.md"]`) et essai 2 (motifs
positifs). Les deux ont été déclarés bons **avant** d'être mesurés, et les deux
ont redéployé les onze crons sur une PR qui ne touchait que `docs/`.

C'est le défaut que la fiche de ce dépôt nomme comme le mien : **la conclusion
écrite avant la mesure**. Ce protocole part donc avant toute lecture, et il
contient de quoi me contredire.

## Ce que la file sait déjà, et qu'il ne faut pas re-découvrir

| fait | date |
|---|---|
| `#201` fusionnée à 21:24:53, `b3_market_cap` attendu à 21:30, `expected_run_observed: false` | 2026-11-09 |
| `#206` fusionnée à 22:00:51 n'a PAS empêché le passage de 22:00 | 2026-11-09 |
| essai 1 : `#229`, que du `docs/`, a redéployé les onze crons | 2026-11-15 14:07:14 |
| essai 2 : motifs positifs, `#230`, que du `docs/` et `tests/`, idem | 2026-11-15 14:18:05 |
| `b3_market_cap` (21:30) et `discovery_market` (23:00) sans passage constaté | 2026-11-27 |
| les passages démarrent 1 à 5 min après leur minute et durent jusqu'à 6 min | 2026-11-26/28 |

Et surtout, le constat porte sa propre limite, écrite : **« journaux Railway non
lus »**. C'est de là que part ce lot.

## Les critères, posés avant toute lecture

- **C1 — le passage est-il VRAIMENT manqué ?** `expected_run_observed: false`
  vient de **notre propre sonde**, pas de Railway. Il faut le confronter aux
  journaux de déploiement de Railway, qui sont la source primaire. **Si Railway
  montre un passage que notre sonde a déclaré absent, c'est la SONDE qui est en
  cause et le défaut change entièrement de nature.**
- **C2 — la fusion est-elle la cause, ou une coïncidence d'heures ?** Le relevé
  du 27/11 le dit lui-même : « coïncidence d'heures ». À corréler sur plusieurs
  semaines, pas sur deux cas. **S'il existe des passages manqués SANS fusion
  proche, la fusion n'est pas la cause.**
- **C3 — où atterrit la valeur des Watch Paths ?** Lecture seule, par l'API, sur
  les 14 services de cron. L'hypothèse de la file — « le champ lu n'est pas celui
  que `serviceInstanceUpdate` écrit » — est à vérifier **sans rien écrire**.
- **C4 — la règle de fenêtre est-elle correctement bornée ?** Elle dit « dix
  minutes avant la minute, jusqu'à la fin du passage ». La durée réelle d'un
  passage doit être mesurée, par service, et la fenêtre en découler. Une règle
  qui se trompe de borne ne protège pas.

## Ce que ce lot NE fera PAS, et c'est une limite d'autorisation

- **Aucune écriture dans la configuration Railway.** Les deux essais du 15/11 ont
  écrit ; celui-ci ne le fera pas sans un « go » de Daoudi. La configuration
  d'hébergement est l'un des sept cas qui l'exigent.
- **Le pas suivant que la file nomme — poser les Watch Paths à la main dans
  l'écran Railway — n'est pas à ma portée** : c'est une action dans son compte.
  Ce lot prépare cette action en disant exactement quoi regarder après.
- **Il ne réécrira pas la règle de fenêtre sans l'avoir mesurée.** Elle est
  aujourd'hui la seule protection réelle ; la relâcher sur une intuition serait
  la troisième annonce à tort.

## C3 — RÉFUTÉ : les Watch Paths sont écrits, relus ET honorés

L'hypothèse de la file — « les motifs sont écrits et relus par l'API, mais
Railway ne les honore pas sur ces services » — est **fausse**, et une seule
colonne le montre.

| déploiement de `cron-estimates` | statut | `meta.skippedReason` |
|---|---|---|
| `7851f29` « D293 : un moteur jeté sous la session… » | **SKIPPED** | **`No changes to watched files`** |
| `f870f7c` « F164-2 : passe LIVRÉ (front#319 fusionnée) » | **SKIPPED** | **`No changes to watched files`** |
| `ab16400` « F164 : passe LIVRÉ (front#318 fusionnée) » | **SKIPPED** | **`No changes to watched files`** |
| `ce43c79` « D282 : la mesure réfute la dette… » | **SKIPPED** | **`No changes to watched files`** |
| `a21a583` « D241-2 : le livre fictif rend son… » | SUCCESS | — |

**Sept commits sur les quarante derniers sortent en `SKIPPED` avec cette raison
exacte**, et ce sont précisément les commits qui ne touchent que `docs/`. Les
motifs de l'essai 2 sont relus tels qu'ils ont été écrits le 2026-11-15 :

```
['app/**', 'scripts/**', 'Procfile', 'requirements.txt',
 'requirements-dev.txt', '.python-version']
```

**Ce que je n'ai PAS prouvé, et qu'il ne faut pas écrire comme acquis** :
l'explication la plus probable du relevé du 15/11 est que **`serviceInstanceUpdate`
déclenche lui-même un redéploiement**, et que les « onze crons redéployés à
14:07:14 puis à 14:18:05 » étaient l'effet des deux écritures de configuration et
non du commit de `docs/`. C'est une **hypothèse**. Les déploiements de novembre
sont hors de portée de l'API : 500 déploiements de `cron-b3-market-cap` ne
remontent qu'au **2026-12-05**. Je ne la vérifierai pas en réécrivant la
configuration — ce serait refaire l'essai qui a produit le faux constat.

## Un fait que la file ignore : HUIT services de cron n'ont AUCUN motif

Le dépôt parle des « onze crons ». Mesuré aujourd'hui : **le projet porte 19 services de cron**,
et **8 ont `watchPatterns` vide**.

| service sans motif | planification |
|---|---|
| `cron-discovery-insiders` | `0 5 * * 0` |
| `cron-fails-to-deliver` | `0 5 * * 3` |
| `cron-foreign-reports` | `0 5 * * 2` |
| `cron-presented-statements` | `0 4 * * 0` |
| `cron-proxy-contests` | `0 5 * * 4` |
| `cron-revenue-segments` | `0 5 * * 1` |
| `cron-tenk-sections` | `0 5 * * 6` |
| `cron-watchdog-witness` | `0 12 * * *` |

Les onze autres portent **le même jeu de motifs, à l'identique** — celui de
l'essai 2. Autrement dit : **l'essai 2 a fonctionné, et il n'a simplement jamais
été étendu aux services créés après lui.** Ces huit-là redéploient sur **chaque**
commit, `docs/` compris, et sur la journée du 2026-12-25 cela fait **31
déploiements** pour un service qui ne tourne qu'une fois par semaine.

## C1 — non tranché, et la raison est elle-même une mesure

Le constat porte la limite « journaux Railway non lus ». Je sais maintenant
**pourquoi** elle est difficile, et c'est plus instructif que de la laisser
ouverte sans explication.

> **Un passage programmé ne crée pas de déploiement.** Sur `cron-estimates`
> (`0 22 * * *`, quotidien), **6 jours sur 18** portent un déploiement dans la
> fenêtre 22:00–22:15 — et **les 6 portent un `commitHash`**. Ce sont des
> déploiements de code, pas des passages.

La liste des déploiements ne peut donc **pas** confirmer ni infirmer un passage,
et `expected_run_observed` de notre propre sonde reste la seule observation
disponible. `railway logs --service cron-estimates --deployment --lines 300` rend
**zéro ligne** : le dernier déploiement de ce service est `REMOVED`, et le CLI n'y
attache aucun journal. Deux tentatives, pas davantage — ce n'est pas le genre de
chose qu'on débloque en réessayant.

**Conséquence pour le pilotage** : le seul chemin de confirmation d'un passage de
cron est l'écran Railway ou notre sonde. Pas le CLI, pas l'API des déploiements.

## C4 — et ici j'ai failli publier un faux chiffre

Mon premier relevé donnait « durée des déploiements : médiane **22 minutes**, max
**85 minutes** », calculée sur `statusUpdatedAt − createdAt`. **C'est faux.** Sur
un déploiement `REMOVED`, `statusUpdatedAt` date sa **suppression**, c'est-à-dire
le moment où le suivant l'a remplacé — pas sa fin de construction. Mesurer la
durée d'un build par la date à laquelle un autre build l'a évincé n'a aucun sens,
et le chiffre était parfaitement plausible.

Ce qui est réellement mesurable, et c'est maigre :

| mesure | valeur |
|---|---|
| déploiements portant `meta.duration` | **2 sur 40** |
| ces deux durées | **32 s** et **44 s** |
| le seul `SUCCESS` de l'échantillon, `createdAt` → `statusUpdatedAt` | **2 min 36 s** |

**La borne haute de la fenêtre interdite n'est donc pas mesurable par cette API.**
Les « 1 à 5 min après la minute » et les « jusqu'à 6 min de durée » du relevé du
27/11 ne sont ni confirmés ni contredits. **La règle de fenêtre reste donc telle
qu'elle est écrite** — dix minutes avant la minute, jusqu'à la fin du passage — et
je ne l'ai pas touchée, comme le protocole l'annonçait.

## Verdict : D8 reste OUVERTE, mais son énoncé était faux sur un point

Ce qui change :

- **l'hypothèse « Railway n'honore pas les motifs » est réfutée** : il les honore,
  et `skippedReason` le dit mot pour mot ;
- **le pas suivant que la file nommait est caduc** : il n'y a rien à diagnostiquer
  dans l'écran Railway, les motifs atterrissent au bon endroit ;
- **le vrai manque est ailleurs** : huit services de cron n'ont aucun motif ;
- **le défaut de fond subsiste quand même**, et il faut le dire : les motifs ne
  sautent que les commits de `docs/`. Un commit de **code** redéploie les 19
  services, donc la coïncidence « redéploiement en cours à l'heure du
  déclenchement » reste possible pour tous. **Les Watch Paths réduisent
  l'exposition, ils ne la suppriment pas.** La règle de fenêtre demeure la seule
  protection réelle.

## Ce que ce lot n'a pas fait, et pourquoi

**Aucune écriture dans la configuration Railway**, comme le protocole l'écrivait
avant toute lecture. Poser les motifs sur les huit services sans motif est le
geste utile et il est à portée d'une commande — mais c'est de la configuration
d'hébergement, l'un des sept cas qui demandent le « go » de Daoudi, et les deux
écritures du 15/11 sont précisément ce qui a produit un faux constat.

Le geste est préparé, pas exécuté : il consiste à poser sur ces huit services le
jeu de motifs **déjà en service sur les onze autres**, vérifié relisible par
l'API, et à contrôler ensuite qu'un commit de `docs/` sort bien en `SKIPPED`
sur l'un d'eux — le contrôle que l'essai 2 n'avait pas fait.
