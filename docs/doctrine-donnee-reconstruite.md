# Doctrine — une donnée reconstruite n'est pas livrée tant qu'elle n'est pas planifiée

> `CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de
> la doctrine. **Le texte du §1 est à recopier tel quel dans `CLAUDE.md`**, et
> la checklist du §2 dans les consignes de chaque chantier futur.

Ce document existe parce que la demande du product owner portait sur deux
choses et pas une : *« mets en place l'automatisation des refresh, et si
d'autres refresh automatiques doivent être faits, des éléments existants ou qui
vont arriver dans les futurs chantiers, alors fais-le à chaque fois. Il faut que
ça entre dans nos habitudes pour ne rien louper. »*

La mécanique est dans `docs/scheduled-refreshes.md`. Ce qui suit est
l'habitude.

---

## 1. Texte à ajouter à `CLAUDE.md`

À placer juste après la section **« Sauvegarde de `transactions` — manuelle,
hebdomadaire »**, dont elle est le pendant : celle-là dit ce qu'on ne
reconstruit pas, celle-ci dit ce qu'on reconstruit.

---

### Données reconstruites — la cadence fait partie de la livraison

**Un chantier qui crée une donnée reconstruite n'est pas fini tant que sa
cadence n'est pas planifiée et son âge lisible.** Au même titre qu'un endpoint
sans test ou qu'un payload caché sans version de forme : le code marche, la
production ment, et rien ne casse.

Une donnée est *reconstruite* dès qu'un script la rebâtit depuis une source
externe — c'est-à-dire tout sauf `transactions`, la seule table non
reconstructible du dépôt. Trois obligations, et aucune n'est facultative :

1. **Une entrée dans la grille**, `JOBS` de `app/services/scheduled_refresh.py`.
   Elle porte la cadence, les commandes, l'endroit où le job tourne, et la garde
   d'âge. Pas six commandes de cron : **un point d'entrée**,
   `python -m scripts.scheduled_refresh --job <nom>`, qui lit l'âge avant de
   travailler, ne refait rien sur une donnée fraîche, journalise une ligne, et
   **sort en code non nul quand le travail a échoué**. Sans ce dernier point, un
   cron qui échoue tous les jours ressemble à un cron qui marche.

2. **Un seuil dans `FRESHNESS_MAX_AGE_DAYS`** et une entrée dans
   `_FRESHNESS_SOURCES` (`app/routes/health.py`), pour que l'âge soit servi par
   `/api/v1/health`. **Un jeu planifié dont personne ne peut lire l'âge est une
   panne qui attend son heure.** Le cas s'est produit :
   `discovery_metrics_market`, la donnée la plus périssable du dépôt, a vécu un
   chantier entier sans que son âge soit lisible nulle part.

3. **Une cadence calée sur la fréquence de CHANGEMENT**, jamais sur celle de
   publication ni sur une habitude — exactement la règle des TTL de cache, et
   pour la même raison. Un cours change à chaque séance, un rapport annuel une
   fois par an, et un jeu structuré 13F **n'existe pas** entre deux publications
   SEC : y planifier un refresh, c'est retélécharger 180 Mo pour réécrire les
   mêmes lignes.

**Trois seuils, et l'ordre entre eux est un invariant :**

```
min_interval_days (le planificateur)  <  cadence du cron  <  max_age_days (l'alerte)
```

Le premier répond « est-ce assez vieux pour valoir le travail ? », le second
« est-ce assez vieux pour s'inquiéter ? ». **L'inversion de l'un ou l'autre ne
casse rien de visible** : trop de garde et le job refuse toujours de travailler,
trop peu de seuil et l'alerte crie entre deux exécutions normales — quatre fois
par an, jusqu'à ce qu'on apprenne à ne plus la lire. `universe` a porté un seuil
de 90 jours pendant qu'une cadence trimestrielle pouvant aller à 92 l'alimentait.
`tests/test_scheduled_refresh.py` dérive les intervalles réels de chaque
expression cron et verrouille l'ordre.

**Le processus web peut réchauffer un cache ; il n'écrit jamais un jeu.** Le
préchauffage macro (`app/services/macro_prewarm.py`) reste la seule tâche de
fond du `lifespan`, et il le reste pour une raison précise : il ne produit rien,
son échec ne dégrade rien, et un redémarrage au milieu ne laisse aucune trace.
Une ingestion est l'inverse sur les trois points — elle écrit dans des tables
peuplées, elle dure des minutes, et Railway tue le conteneur à chaque
déploiement. Les ingestions vont sur un **service cron dédié**, jetable par
construction. Rien de planifié ne doit retarder le démarrage du service web ni
pouvoir faire échouer son healthcheck.

**Un job qui ne peut pas tourner sur Railway se dit, il ne se contourne pas.**
`quarterly_bulk` télécharge 1,409 Go sur un disque éphémère dont la taille n'est
pas mesurable depuis le dépôt : il reste manuel, sa procédure et sa fréquence
sont écrites, et `/api/v1/health` sert `mode: "manual"` plutôt qu'une
planification qui n'existe pas. Un volume persistant loué à l'année pour quatre
exécutions, ou un `--limit` qui ingère un échantillon en laissant croire à un
jeu complet, auraient été des contournements fragiles.

**Ce qui ne s'automatise pas se NOMME**, dans `NOT_SCHEDULED` : la saisie halal
(verdict humain et sourcé — c'est pourquoi il n'existe aucun endpoint ni outil
MCP d'écriture) et la sauvegarde de `transactions` (manuelle par décision
documentée). Une absence non expliquée se lit comme un oubli, et quelqu'un finit
par « réparer » ce qui était une décision.

**La configuration Railway vit hors du dépôt, et c'est une contrainte de la
plateforme.** Railway ne lit `cronSchedule` que depuis le `railway.json` du
service auquel il est rattaché, or les services cron et le service web partagent
le même dépôt donc le même fichier. La parade : **tout ce qui est versionnable
est versionné** — la grille, les cadences, les commandes, les gardes — et
l'interface ne porte plus qu'un pointeur, une commande et une expression cron
par service. Marche à suivre exacte : `docs/scheduled-refreshes.md` §6.

Décision : `docs/scheduled-refreshes.md`. Mesures :
`docs/phase0/scheduled-refreshes.md`.

---

## 2. Checklist à recopier dans les consignes des prochains chantiers

À coller dans le brief de tout chantier qui crée ou modifie une table alimentée
par un script.

```markdown
### Données reconstruites — à faire avant de dire que c'est fini

- [ ] **La donnée est-elle reconstruite ?** Si un script la rebâtit depuis une
      source externe, les cases suivantes sont obligatoires. Sinon, dire
      pourquoi (une seule exception existe à ce jour : `transactions`).
- [ ] **Qu'est-ce qui la fait CHANGER ?** Une séance, un dépôt trimestriel, une
      publication réglementaire ? La cadence se cale là-dessus, pas sur la
      fréquence de publication de la source ni sur une habitude.
- [ ] **La source a-t-elle une règle de publication ?** (délai, fenêtre,
      calendrier). Si oui, ne pas planifier une date où elle n'a rien publié —
      et coder la garde, pas seulement l'écrire.
- [ ] **Entrée dans `JOBS`** (`app/services/scheduled_refresh.py`) : cadence,
      étapes, `min_interval_days`, `where`, clé de verrou distincte.
- [ ] **Seuil dans `FRESHNESS_MAX_AGE_DAYS`** + entrée dans
      `_FRESHNESS_SOURCES` : l'âge doit être servi par `/api/v1/health`.
- [ ] **Vérifier l'ordre** `min_interval_days < cadence < max_age_days`. Le test
      paramétré le fait, encore faut-il que le job y soit.
- [ ] **Coût mesuré** : durée, réseau, **disque**, mémoire. Le disque est ce qui
      décide si Railway peut porter le job — l'archive bulk fait 1,409 Go.
- [ ] **Où ça tourne**, et pourquoi. Rien dans le processus web. Si Railway ne
      peut pas, l'écrire franchement et livrer la procédure manuelle avec sa
      fréquence.
- [ ] **Si Railway** : la marche à suivre exacte dans l'interface (service,
      Start Command, Cron Schedule, pas de domaine, pas de healthcheck), parce
      que personne ne peut la versionner à ma place.
- [ ] **Tests hors réseau** : horloge injectée et base doublée. Un job frais ne
      travaille pas, un job périmé travaille, un échec sort en code non nul,
      deux exécutions ne se marchent pas dessus.
- [ ] **Ce qui n'est PAS automatisé est nommé** dans `NOT_SCHEDULED`, avec sa
      raison.
- [ ] **Deux documents** : la décision dans `docs/`, les mesures dans
      `docs/phase0/`.
```
