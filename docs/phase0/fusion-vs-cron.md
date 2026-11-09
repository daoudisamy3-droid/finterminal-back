# Une FUSION peut faire manquer un passage de cron — et le sens du décalage est mesurable

`CLAUDE.md` n'est pas versionné : **ce fichier est l'exemplaire de référence de
cette mesure.** Relevé du **2026-11-09 à 22:42 UTC**, sur les douze PR fusionnées
de la nuit et le `/health` servi par la production.

## Ce que la dette D7 a fermé, et ce qu'elle n'a PAS fermé

D7 (livrée par `#207`) a sorti le fichier de verrou de `main`, parce que
**chaque commit sur `main` redéploie les onze services cron** — mesuré commit par
commit : 13 commits sur `main` = 13 déploiements aux mêmes minutes, 10 pushes de
branches de travail = 0. Le verrou coûtait douze redéploiements par nuit.

**Mais une FUSION est aussi un commit sur `main`.** D7 a supprimé les
redéploiements du verrou ; elle n'a rien changé à ceux des fusions, et une nuit
de travail en produit une dizaine.

## La mesure : les deux cas vont dans des sens opposés

| | cron attendu | fusion la plus proche | écart | résultat |
|---|---|---|---:|---|
| `b3_market_cap` | **2026-11-09 21:30:00** | `#201` à **21:24:53** | fusion **5 min 07 s AVANT** | **passage MANQUÉ** — `expected_run_observed: false`, dernière exécution le 2026-11-06 |
| `analyst_estimates_capture` | **2026-11-09 22:00:00** | `#206` à **22:00:51** | fusion **51 s APRÈS** | **passage TENU** — démarré à 22:02:00, `outcome: ok` |

La fusion suivante, `#202` à 21:34:27, est **postérieure** à la fenêtre de B3 :
elle ne peut pas l'expliquer. Le seul événement qui précède le passage manqué
est la fusion de 21:24:53.

**L'asymétrie est le résultat.** Les deux crons sont à moins d'une minute d'une
fusion, et un seul a manqué son passage : celui dont le redéploiement a commencé
**avant** l'heure du déclenchement. Lecture cohérente avec les deux cas : un
redéploiement démarré à 21:24:53 était encore en cours à 21:30:00 et le service
n'a pas déclenché, là où un redéploiement démarré à 22:00:51 est arrivé **après**
un déclenchement déjà acquis.

## Ce qui n'est PAS prouvé, et ce qu'il faudrait

**La durée d'un redéploiement Railway n'est pas mesurée.** Sans elle, « encore en
cours à 21:30 » est une hypothèse cohérente avec deux observations, pas un fait.
Ce qui trancherait : les journaux du service `cron-b3-market-cap` autour de
21:25-21:31 UTC, que seul Daoudi peut lire (les mutations et les journaux Railway
restent à lui).

Deux observations ne font pas une loi, et c'est dit ici plutôt que gommé : la
règle ci-dessous est une **précaution proportionnée au coût** — elle ne coûte
qu'un report de quelques minutes — pas une conclusion établie.

## La règle qui en découle

**Avant de fusionner, regarder l'heure contre les minutes de cron.** Les heures
de déclenchement sont dans `/health`, par jeu, et non à deviner. Au 2026-11-09 :

| UTC | jeu | jours |
|---|---|---|
| 21:30 | `discovery_metrics_market_bvmf` | lun-ven |
| 22:00 | `analyst_estimates_capture` | tous |
| 23:00 | `discovery_metrics_market` | lun-ven |
| 23:30 | `fund_valuation` | lun-ven |
| 04:00 | `exclusions` | samedi |
| 01:00, 02:00, 03:00 | `universe`, `thirteenf`, `b3_universe`, `cvm_bresil` | dates fixes, cf. `/health` |

La fenêtre à éviter est donc **les dix minutes qui PRÉCÈDENT une de ces
minutes** — c'est le seul côté où le défaut a été observé. Fusionner juste après
l'heure pleine est, lui, mesuré sans effet.

**Et il y a un second côté, qui n'est pas le même défaut : la DURÉE du job.**
« Juste après l'heure pleine » ne veut pas dire « une fois le travail fait ».
`discovery_market` a tourné le 2026-11-06 de **23:04:35 à 23:12:09**, soit
**7 min 34 s** : une fusion à 23:05 redéploierait le service **pendant** son
exécution. Ce cas-là n'a pas été observé, donc on ne sait pas s'il interrompt le
job ou s'il est sans effet — raison de plus pour ne pas le tenter. Les durées se
lisent dans `/health`, chaque `last_run` portant son `started_at` et son
`finished_at`.

La fenêtre sûre est donc : **après la fin du dernier job lancé, et au moins dix
minutes avant le suivant.** Appliquée telle quelle ce soir — cette mesure a été
écrite à 22:42 et sa PR fusionnée après **23:13**, le job de 23:00 étant terminé
et celui de 23:30 encore loin.

**La parade n'est pas de renoncer à fusionner** : la délégation du 2026-11-08 est
explicite, et une PR verte qui attend est un coût réel. C'est de **décaler de
quelques minutes**, ce qui ne coûte rien, et de le dire dans le journal quand
c'est fait.

## Conséquence pour la file

Nouvelle dette **D8**, et elle est de la même famille que D7 sans être la même :
D7 portait sur un fichier que la routine écrivait elle-même et qu'elle pouvait
déplacer ; D8 porte sur l'acte de fusionner, qu'on ne peut pas déplacer ailleurs
que dans le temps. La correction propre serait côté Railway (ne redéployer que
les services dont le code a changé — aucun cron ne dépend d'un document de
`docs/`), et c'est une mutation Railway, donc hors de ce que la routine fait.
