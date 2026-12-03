# Le contrôle qui compare les jobs déclarés aux services qui les lancent

**Design — 2026-12-03.** À porter dans `finterminal-back` sous
`docs/superpowers/specs/` par la PR qui l'implémente.

## 1. L'intention, et pourquoi maintenant

Un job de rafraîchissement peut être **entièrement livré sans jamais tourner** :
enregistré dans `app/services/scheduled_refresh.py` avec sa cadence, son script
`refresh_*` fusionné, ses tests verts, son mode opératoire écrit dans
`docs/scheduled-refreshes.md` §6 — et aucun service Railway qui le lance. La
cause est structurelle et le dépôt l'écrit déjà (§6, §8) : Railway ne lit
`cronSchedule` que dans le `railway.json` **du service**, tous les services
partagent un dépôt donc un fichier, et un fichier ne peut pas décrire douze
services qui ne diffèrent que par leur commande. **La seule partie de la chaîne
qui ne passe par aucune revue de code est celle qui décide si le code tourne.**

Mesuré, deux fois :

- **26/11/2026** — six jobs déclarés (`tenk_sections`, `presented_statements`,
  `revenue_segments`, `foreign_reports`, `fails_to_deliver`, `proxy_contests`)
  sans service. Six lots front BLOQUÉS avec la note « attend un jeu écrit en
  production », dont un annonçant un passage sur un service inexistant.
- **30/11 et 27/11** — récidive sur `discovery_insiders` (déclaré le 27/11) et
  `watchdog_witness` (déclaré le 30/11). Conséquences relevées sur `/health` le
  02/12 à 19:22 UTC : `discovery_metrics_insiders` périmé de **75 jours** contre
  un seuil de 10 ; `watchdog_witness` **jamais passé**, alors qu'il existe pour
  la seule raison d'attraper un surveillant muet.

- **02/12, le défaut symétrique, posé par la réparation elle-même.** Le service
  `cron-watchdog-witness` créé ce soir-là portait
  `scheduled_refresh --job watchdog_witness`, un nom que `JOBS.get()` ne résout
  pas puisque `WITNESS` est déclaré hors du registre. Il aurait échoué à son
  premier passage. Trouvé et corrigé le 03/12 **en écrivant ce design**, pas par
  un contrôle. Un service dont la commande ne correspond à rien est l'autre
  moitié du même angle mort, et personne ne la regardait.

Le 26/11 il a été écrit qu'il restait à bâtir ce contrôle. Il ne l'a pas été, et
le trou a remordu en quatre jours, puis une troisième fois par la main qui le
réparait. **Ce n'est pas un oubli, c'est une récidive**, et c'est ce qui justifie
de le bâtir plutôt que de recréer les services à la main une fois de plus.

## 2. Ce qui est déjà là, et ce qui manque exactement

Le surveillant `scripts/check_schedules.py` (06:00 UTC) a bien parlé. Relu dans
le code, sa branche `observed is False` passe avant la péremption, donc son
verdict des deux pannes était :

```
discovery_metrics_insiders | PASSAGE MANQUÉ | attendu 2026-11-29T05:00:00+00:00 | dernier aucune exécution enregistrée
```

**L'information était servie.** Le défaut est ailleurs, et il est double :

1. Ce verdict est **indiscernable** de celui d'un job qui tourne depuis des mois
   et a raté une seule occurrence. Les deux rendent la même phrase.
2. Il arrive dans une liste de **quatre alertes chaque matin** (relevé du 02/12 :
   « ALERTE | 4 à signaler, 1 arriéré amont, 1 indécidable, 14 sains »). Un
   signal vrai mais permanent et banalisé est exactement l'alarme que
   `app/routes/health.py` décrit comme destructrice de toutes les autres.

Et surtout : **aucun contrôle du dépôt ne connaît la liste réelle des services.**
Tous lisent la base ou `/health`. La vérité « quels services existent » n'est ni
dans le dépôt, ni dans Postgres. C'est le trou de connaissance, pas seulement le
trou d'alarme.

## 3. Buts, non-buts, contre-buts

**Buts**

- Qu'un job déclaré à cadence sans service soit **nommé comme tel**, et pas
  confondu avec un passage raté ou un jeu périmé.
- Que le constat arrive **le jour de la fusion**, pas à la première occurrence
  manquée (jusqu'à sept jours pour un job hebdomadaire).
- Attraper aussi les deux défauts symétriques, jamais regardés jusqu'ici : un
  service qui lance un job **qui n'existe plus** dans le code, et un service
  dont la **cadence diverge** de celle déclarée.

**Non-buts**

- **Créer le service automatiquement.** §7 du doc des refresh pose le principe :
  ce qui engage de l'argent ou un verdict se fait par un humain, et une absence
  non expliquée se lit comme un oubli que quelqu'un « répare ». Le contrôle
  signale et nomme la commande exacte à lancer ; il ne la lance pas.
- Toucher `/health`, le compteur d'outils MCP, une version de forme de cache, ou
  le `lifespan`.
- Poser une protection de branche sur le dépôt.

**Contre-buts** — ce qui ferait de ce chantier un échec même en marchant :

- **Un rouge permanent de plus.** Si le contrôle crie chaque jour un état que
  personne n'éteint, il détruit la valeur des alarmes existantes et il aura
  aggravé le problème qu'il traite.
- **Un faux positif.** Mesuré sur le cas réel : `proxy_contests` a un service
  depuis le 26/11 à 23:25 UTC mais n'a **jamais** tourné, parce qu'il a été créé
  après son heure du jeudi. Un verdict « aucun service » fondé sur « n'a jamais
  tourné » l'accuserait à tort. Le design ci-dessous ne le fait pas.
- **Un contrôle qui a lui-même besoin d'un service cron neuf** — donc du geste
  qu'on oublie précisément.

## 4. Contraintes, toutes vérifiées

| Contrainte | Vérification |
|---|---|
| **La CI n'a aucun secret, par décision écrite.** L'en-tête de `.github/workflows/tests.yml` : « Aucun secret, et c'est ce qui rend ce workflow sûr ». | `gh secret list` → **vide**. Aucun jeton à y poser. |
| La CI **ne bloque pas** la fusion (aucune protection de branche). | Dit dans le même en-tête. Un contrôle de CI n'aurait arrêté ni l'une ni l'autre des deux pannes. |
| Le `depot/` du pilote **n'est pas lié** à Railway. | `railway status --json` depuis `finterminal-pilote/depot` → « No linked project found ». |
| Les noms de services ne sont **pas** un identifiant fiable. | Le doc §6.c-terdecies prescrit `cron-insiders` ; le service réel est `cron-discovery-insiders`. **Le seul lien est le `--job <nom>` de la commande de démarrage.** |
| Le jeton Railway existe déjà sur le poste. | `~/.railway/config.json` → `user.token`. Aucun secret nouveau à créer. |
| Un contrôle doit laisser sa ligne. | Lot 26-2a : un contrôle qui ne trace rien ne distingue plus « il a parlé » de « il est mort ». |

## 5. Les approches, et celle qui a été retenue

**A — Un contrôle de CI qui interroge l'API Railway sur chaque PR.** Le bon
moment (le trou naît d'une fusion), mais il exige un jeton Railway dans les
secrets GitHub, ce qui **casse une décision écrite du dépôt**, et il
n'arrêterait rien puisque la CI ne bloque pas. *Rejetée.*

**B — Un cron Railway qui interroge l'API Railway.** Exact et dans le nuage,
mais il faut y déposer un jeton à portée d'écriture sur le projet, et il réclame
**un service cron neuf** — l'objet même qu'on oublie de créer. *Rejetée.*

**C — Le verdict manquant dans le surveillant** (déduction, base seule). Zéro
jeton, zéro service neuf, et il réemprunte l'alarme qui atteint déjà Daoudi.
Tardif, et il ne peut pas distinguer « pas de service » de « service créé après
sa première heure ». *Retenue.*

**D — La vraie comparaison, lancée par le pilote.** Le seul qui compare
réellement le code à la liste des services, et le seul précoce : il voit le trou
le jour de la fusion. Il n'a besoin d'aucun secret nouveau, le jeton étant déjà
sur le poste. Il dépend du poste branché. *Retenue.*

**Daoudi a choisi C et D ensemble**, et elles se couvrent : D tombe quand le
poste est débranché, C non ; C est lent, D est immédiat. C dit « ce job n'a
jamais tourné » ; D dit **pourquoi**.

## 6. Contrôle C — le verdict `JAMAIS LANCÉ`

Dans `scripts/check_schedules.py`, fonction `_verdict`, **avant** la branche
`observed is False`.

**Condition** : `schedule.mode == "scheduled"` **et** `observed is False`
**et** `schedule.last_run is None` — le job n'a jamais exécuté une seule fois,
pas une.

**Pourquoi `last_run is None` et pas l'âge.** Un service supprimé après avoir
tourné laisse son `last_run` : c'est un vrai passage manqué, et il doit garder
son verdict. La différence mesurable entre les deux pannes et un raté ordinaire
est exactement « ce job a-t-il **jamais** tourné ». Les deux l'avaient.

**Il ne dit PAS « aucun service », et c'est le point de prudence.** La base ne
peut pas savoir si un service existe ; elle sait seulement que rien n'a tourné.
Le verdict se nomme donc `JAMAIS LANCÉ` et porte le nombre d'heures attendues
écoulées **depuis `declared_on`** (déjà servi par `/health`) :

```
discovery_insiders | JAMAIS LANCÉ | déclaré le 2026-11-27, cadence « 0 5 * * 0 »
  | 1 heure attendue écoulée, aucune ligne | si son service existe, il a été
  créé après sa première heure — `scripts.check_services` tranche
```

Une heure écoulée est un soupçon ; deux en font une certitude, et la phrase le
dit au lieu de l'affirmer. C'est ce qui évite le faux positif de
`proxy_contests`, qui en est à une seule.

**Code de sortie** : 1, comme `PASSAGE MANQUÉ` — c'est une alerte, elle change
seulement de nom. Aucun code nouveau, aucune autre branche touchée.

**Ce qui le verrouille** : le test existant qui compare la sortie du surveillant
à celle de `/health` ne doit pas bouger (le contrat « il ne réimplémente rien »).
Deux tests neufs : un job jamais lancé sort en `JAMAIS LANCÉ`, un job avec un
`last_run` garde `PASSAGE MANQUÉ`.

### Ce que C ne couvre PAS, et il faut le dire

`_verdict` boucle sur le payload `freshness`, où **les deux veilleurs ne figurent
pas** : `WATCHDOG` et `WITNESS` sont déclarés hors du registre `JOBS`
(`scheduled_refresh.py` : `JOBS` s'arrête l. 970, `WATCHDOG` l. 1002, `WITNESS`
l. 1028) et sont traités par une branche séparée de `_watch`, qui les classe
`INDÉCIDABLE` quand `last_run is None` — **avec sa raison écrite dans le code** :
« son service Railway se crée à la main, et crier avant qu'il existe ajouterait
chaque matin une alerte que seul ce geste éteint ».

Cette décision **est conservée**, et la version précédente de ce design avait
tort de laisser entendre que C couvrirait `watchdog_witness`. Elle dit la même
chose que le contre-but du §3, au même endroit, et la contredire pour gagner une
alerte reviendrait à fabriquer le rouge permanent qu'on veut éviter. **C ne
couvre donc que les jeux du payload ; les deux veilleurs sont la charge de D**,
qui est le seul des deux à pouvoir regarder la liste des services au lieu de la
déduire. C'est la limite nommée de ce contrôle.

## 7. Contrôle D — `scripts/check_services.py`

Dans **le dépôt back**, versionné et testé, et lancé par le pilote. Le pilote
reste mince : il exécute et relaie.

**Le périmètre : les 16 jobs à cadence de `JOBS`, PLUS les deux veilleurs.**
`WATCHDOG` et `WITNESS` vivent hors du registre, et `iter_scheduled()` ne rend
que `JOBS.values()` — mais `watchdog_witness` est **l'une des deux pannes du
§1**. L'exclure ferait manquer au chantier la moitié de sa preuve. La référence
de D est donc `iter_scheduled()` **plus** `(WATCHDOG, WITNESS)`, et c'est
explicite dans le code, pas implicite.

**Deux modes d'appariement, parce que les veilleurs ne portent pas de `--job`.**
Mesuré sur les services réels : `cron-watchdog` lance
`python -m scripts.check_schedules`, et non `scheduled_refresh --job …`. Donc :

1. commande de la forme `… scheduled_refresh --job <nom>` → appariée au job `<nom>` ;
2. commande de la forme `python -m <module>` → appariée au job dont le premier
   pas (`Job.steps[0][0]`) est ce module.

Un service qui n'est apparié par **aucun** des deux est `ORPHELIN`. C'est ce
mode 2 qui rend les veilleurs comparables au lieu de les faire crier à tort.

**Cette règle a déjà payé avant d'être écrite.** Le 02/12 à 19:36 UTC j'ai créé
`cron-watchdog-witness` avec `scheduled_refresh --job watchdog_witness`. Comme
`WITNESS` est hors de `JOBS`, `scripts/scheduled_refresh.py` l. 574
(`JOBS.get(args.job)`) ne l'aurait pas résolu : **le service aurait échoué à son
premier passage, 12:00 UTC le 03/12.** Corrigé le 03/12 en
`python -m scripts.check_watchdog`. Un `ORPHELIN` en production, posé par la
main même qui bâtit le contrôle : c'est la justification la plus honnête du
verdict 2 du tableau ci-dessous.

**Découpage imposé par la testabilité** — la partie qui parle à Railway n'est pas
testable en CI (aucun secret), donc elle est séparée de la partie qui juge :

```
lire_services(...)  -> list[tuple[str, str | None, str | None]]   # (service, startCommand, cronSchedule)   [E/S]
comparer(jobs, services) -> Verdict                               # pure, testée
```

`comparer` compare des **jobs**, jamais des noms de services (cf. §4).

**Quatre verdicts, et les trois derniers sont des trous que personne n'avait vus :**

| verdict | condition | sortie |
|---|---|---|
| `MANQUANT` | job à cadence et `where="railway"` qu'**aucun service ne lance à une heure** | 1 |
| `SANS HORAIRE` | un service porte la bonne commande mais son `cronSchedule` est vide | 1 |
| `ORPHELIN` | un service dont la commande n'est appariée à aucun job | 1 |
| `CADENCE DIVERGENTE` | le `cronSchedule` du service diffère du `cron` du job | 1 |

`SANS HORAIRE` est un verdict à part et non un `MANQUANT`, parce que le geste de
réparation diffère : il ne faut pas créer un service, il faut poser un champ. Le
cas n'est pas théorique — le doc des refresh §6.c-ter documente l'ordre payé le
02/10 (`startCommand` **puis** `cronSchedule`), qui laisse une fenêtre où le
service existe sans heure, et le §6.f prescrit un service sans horaire pour
éprouver `quarterly_bulk`. Ni C ni l'ancien design ne le voyaient : `last_run`
reste `None` et C aurait dit « son service a été créé après sa première heure »,
ce qui est faux.

Pour `CADENCE DIVERGENTE`, **le code est la référence** et Railway l'écart : le
code est relu, le champ Railway ne l'est par personne. Comparaison sur les
champs cron normalisés, pas sur la chaîne — `0 5 * * 0` et `0 5 * * SUN` sont la
même cadence.

**Lecture de Railway : l'API GraphQL, pas le CLI.** Raison mesurée — le `depot/`
du pilote n'est pas lié (`railway status` → « No linked project found »), et le
lier ajouterait un état par répertoire que le pilote ne possède pas. Jeton lu
dans `~/.railway/config.json` → `user.token`, en-tête `Authorization: Bearer`,
sur `https://backboard.railway.com/graphql/v2` ; requête `project → services →
serviceInstances`, filtrée sur l'environnement. **Éprouvé contre l'API réelle
le 02/12 et le 03/12**, donc la pointe manuelle que réclamerait ce lot est déjà
faite.

**Les identifiants de projet et d'environnement ne vont PAS dans le dépôt back.**
Ils sont passés en arguments, et le pilote les tient dans son `.env`, à côté de
ses autres réglages de déploiement. Le dépôt est privé, donc ce n'est pas une
question de fuite : c'est que `check_services.py` n'a pas à savoir quel projet
Railway l'héberge, sinon il devient intestable ailleurs. Le jeton ne doit
**jamais** atteindre un journal : `install_secret_redaction()` comme les autres
scripts.

**D ne lit JAMAIS la valeur d'une variable.** La signature de `lire_services`
s'arrête à `(service, commande, cadence)`, et c'est volontaire : les valeurs
sont des URL de base et des clés d'API, elles partiraient dans un message
Telegram via `notif.blocage` puis sur le disque dans
`etat-pilote.json.file_sortante`, et `install_secret_redaction()` protège les
**journaux**, pas le texte que le pilote relaie. Le « profil de variables »
nommé dans le geste de réparation est donc une **table figée d'expressions de
référence** (`${{Postgres.DATABASE_URL}}`, `${{Redis.REDIS_URL}}`,
`${{finterminal-back.EDGAR_IDENTITY}}`, `${{finterminal-back.SEC_EDGAR_USER_AGENT}}`),
recopiée des §6.c-* du doc. Une expression de référence n'est pas un secret ;
une valeur l'est.

**Codes de sortie**, mêmes conventions que le reste :

| code | sens |
|---|---|
| 0 | rien à signaler |
| 1 | au moins un `MANQUANT`, `ORPHELIN` ou `CADENCE DIVERGENTE` |
| 2 | Railway illisible — **jamais confondu avec « tout va bien »** |

**Il nomme le geste à faire**, sans le faire : pour chaque `MANQUANT`, la
commande de démarrage exacte, la cadence, et le profil de variables du service
voisin qui lance le même code.

**Exceptions explicites.** Si un job à cadence ne doit légitimement pas avoir de
service, il le déclare — même principe que `NOT_SCHEDULED` au §7 du doc des
refresh, dont un test vérifie le contenu, parce qu'une absence non expliquée se
lit comme un oubli.

## 8. Le branchement dans le pilote

Dans `pilote/moteur.py`, `un_tour()`, après `_annoncer_livres()` — là où se font
déjà les étapes qui ne coûtent aucun quota — mais **dans son propre
`try/except`, pas dans celui de la fusion.** Le bloc existant avale tout dans
`log.warning("étape fusion : %s", e)` : un contrôle qui y planterait chaque tour
(jeton périmé, dépendance absente, `python` introuvable) rendrait exactement le
même silence qu'un contrôle qui ne trouve rien, et on aurait rebâti le défaut
qu'on traite, un cran plus haut.

### Sur quel état du code il compare — `origin/main`, jamais l'arbre du pilote

**Le point le plus dangereux du lot, et il a été mesuré :** le `depot/` du
pilote n'est pas sur `main`, il est sur la branche de travail du réveil en cours
(relevé le 03/12 : `agent/journal-2026-12-03-0903`), puisque `reveil.py` lance
Claude avec `cwd=DEPOT`. Comparer les `JOBS` de cet arbre aux services de
production crierait `MANQUANT` sur **tout job déclaré par une PR encore
ouverte**, à chaque tour jusqu'à la fusion : le contre-but du §3, en boucle.

D lit donc le code **depuis `origin/main`**, et le moyen retenu est le clone
distinct déjà présent sur le poste, `C:\Users\daoud\dev\finterminal-back`, remis
sur `origin/main` avant chaque passage. Raisons de ne pas faire autrement :
analyser `scheduled_refresh.py` par `git show` imposerait de lire du Python en
texte, ce qui se casse au premier refactor ; et basculer le `depot/` sur `main`
écraserait le travail de l'agent de réveil.

**Quand il tourne** (178 tours par jour : le lancer à chaque tour serait 178
appels Railway pour rien) :

- **immédiatement après la fusion d'une PR qui touche
  `app/services/scheduled_refresh.py`** — c'est la fusion qui crée le trou, donc
  c'est le moment de regarder ;
- **et au plus une fois par jour** par ailleurs, pour attraper un service
  supprimé à la main sur Railway.

**Comment il le dit** : `ba.emettre(notif.blocage("services cron", …))`. Donc il
passe par la file sortante — si Telegram est coupé, rien ne se perd.

**Anti-répétition, et c'est une exigence, pas un confort** : une empreinte du
dernier verdict est gardée dans `etat-pilote.json`, et le message ne repart que
si elle change. Sans ça, le contrôle enverrait la même alerte chaque jour
jusqu'au geste humain — le contre-but du §3.

### Qui apprend que D s'est tu

La contrainte du §4 (« un contrôle doit laisser sa ligne », lot 26-2a) vaut
aussi pour lui, et l'anti-répétition ci-dessus la rend plus aiguë : une fois
l'empreinte posée, un contrôle devenu aveugle est muet comme un contrôle
satisfait. Deux règles, et elles suffisent sans ajouter de table :

- **L'horodatage du dernier passage ABOUTI** est gardé dans `etat-pilote.json`
  à côté de l'empreinte, et le surveillant du matin n'a rien à voir avec ça :
  c'est une ligne que D lui-même relit. Si elle date de plus de **deux jours**,
  le prochain passage parle quoi qu'il arrive, empreinte ou pas. Un poste
  débranché le déclenchera donc aussi — et c'est juste, puisque le contrôle est
  bien hors service.
- **Le code 2 (Railway illisible) émet**, une fois, avec sa propre empreinte
  distincte de celle des verdicts : une coupure réseau ne doit pas se confondre
  avec « rien à signaler », et la règle des deux jours ci-dessus garantit qu'un
  jeton périmé reparle au lieu de s'éteindre pour toujours.

`scheduler_runs` reste hors du périmètre, et c'est maintenant une décision
plutôt qu'une omission : cette table sert à distinguer « le service a parlé »
de « le service est mort » pour les jobs **du nuage**, qui n'ont que le rouge de
Railway pour s'exprimer. D tourne sur le poste et a Telegram : il n'a pas ce
problème. À rouvrir si le contrôle migre un jour dans le nuage.

## 9. Ce qui reste au constructeur

- Le nom exact des trois champs à ajouter dans `Etat` (`pilote/etat.py`) :
  empreinte des verdicts, empreinte du code 2, horodatage du dernier passage
  abouti. Suivre le style des champs voisins.
- La lecture des fichiers d'une PR, absente de `pilote/github.py`, pour
  déclencher le passage immédiat après une fusion touchant
  `scheduled_refresh.py`. Pure plomberie ; la passe quotidienne rattrape de
  toute façon les fusions faites hors du pilote, donc ce déclencheur peut
  arriver en second.
- Où déclarer les exceptions explicites : un dictionnaire voisin de
  `NOT_SCHEDULED`, avec son test de contenu, ne casse rien d'existant.
- L'ordre des deux lots. **Proposition** : C d'abord — il tient dans une
  fonction, et il rend immédiatement le diagnostic juste sur un état qui existe
  en production aujourd'hui.

## 10. Ce que la relecture a changé

Le document a été relu par un constructeur neuf avant d'être remis. Sept
questions, toutes tranchées ici, et trois ont corrigé une erreur de fond :

1. **Le périmètre oubliait les deux veilleurs**, donc la moitié de la preuve du
   §1. Corrigé au §7 : périmètre élargi, et **second mode d'appariement** par
   module exécuté, puisque leurs services ne portent pas de `--job`.
2. **C ne peut pas couvrir `watchdog_witness`**, et le prétendre contredisait une
   décision déjà écrite dans le code. Corrigé au §6 : limite nommée.
3. **D aurait comparé le code d'une branche en cours** aux services de
   production, et crié sur toute PR ouverte. Corrigé au §8 : lecture depuis
   `origin/main`, dans le clone distinct.
4. **Un service sans horaire** échappait aux deux contrôles. Nouveau verdict
   `SANS HORAIRE` (§7).
5. **Les valeurs de variables auraient pu partir sur Telegram** et finir sur le
   disque dans `file_sortante`. Corrigé au §7 : D ne lit jamais une valeur, et
   le geste de réparation ne nomme que des expressions de référence.
6. **Le point de greffe avalait les pannes de D** dans le `try/except` de la
   fusion. Corrigé au §8, avec la règle des deux jours et le sort du code 2.
7. **La provenance du jeton et des identifiants** était en l'air. Tranchée au
   §7 : jeton depuis `~/.railway/config.json`, identifiants hors du dépôt back.
