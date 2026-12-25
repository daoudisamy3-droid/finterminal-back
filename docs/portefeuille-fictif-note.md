# Portefeuille fictif noté — décision (lot 1 du bloc « équipe du fonds »)

`CLAUDE.md` n'est pas versionné : **ce fichier est l'exemplaire de référence de
la décision.** Les mesures qui la justifient vivent dans
`docs/phase0/portefeuille-fictif-note.md` ; celles qui conditionnaient tout le
bloc sont dans `docs/phase0/equipe-fonds.md` (lot 0, PR #176).

Ce que le lot livre : **trois tables en ajout seul**, **deux scripts locaux**
d'écriture, **trois routes et trois outils MCP de lecture**, et **un job du soir
planifié** avec son seuil d'âge et son watchdog.

Les règles décidées ici vivent dans trois fichiers :
`app/services/fund_journal.py` (saisie et séance d'entrée),
`app/services/fund_book.py` (lecture et passage du soir) et
`app/services/fund_scorecard.py` (la note). La porte de limites, venue après,
a sa fiche : `docs/porte-de-limites.md`.

---

## 1. Pourquoi l'écriture ne passe NI par une route NI par un outil MCP

Mesuré en Phase 0 §6 : sur les 86 `relay_get` des trois modules MCP, il y a
**zéro** relais en écriture — `relay_post`, `put`, `patch` et `delete`
n'existent pas, et aucun outil ne porte un nom d'écriture. Le point à trancher
était donc réel et **structurel, pas un réglage**.

Trois chemins possibles, et le défaut de chacun :

| chemin | ce qui cloche |
|---|---|
| route d'écriture derrière la clé partagée | la clé part en clair dans le bundle du SPA (`app/middleware.py`) : un journal servant à **juger** l'équipe serait falsifiable par quiconque ouvre les devtools, et l'horodatage serait auto-déclaré |
| saisie humaine (modèle `set_halal_status`) | l'horodatage devient celui de la **transcription** → le prix d'entrée n'est plus « la clôture d'après », et la cadence quotidienne demande un travail manuel que le cadrage exclut |
| **script local lancé par la session qui propose** | aucune surface publique, aucune clé nouvelle, et l'horodatage est celui de la **base** |

**Retenu : le troisième**, avec trois contraintes qui en font la valeur :

1. **La table est en AJOUT SEUL.** `scripts/record_proposal.py` n'a ni
   `--update`, ni `--delete`, ni `--force`, ni `--recorded-at` — et quatre
   tests paramétrés vérifient que ces drapeaux n'existent pas. Un journal qu'on
   peut réécrire ne mesure rien.
2. **L'horodatage vient du serveur de base** (`server_default=func.now()`),
   jamais de l'appelant. `validate_proposal` **refuse** un champ `recorded_at`
   en entrée, et un test vérifie que la colonne a bien un défaut serveur et
   **aucun** défaut Python.
3. **Aucun outil MCP d'écriture n'est ajouté.** Les trois outils du lot sont en
   lecture, et un test épingle leurs noms : un modèle qui consulte le livre ne
   peut pas récrire son propre historique.

**Le cas de `halal_status` ne se recopie PAS, et c'est la nuance qui a décidé du
chemin.** Un statut halal est un verdict **humain** recopié d'un certificateur :
le faire saisir par un humain est exactement juste. Une proposition est une
sortie **de machine** dont toute la valeur tient à l'instant où elle a été
produite.

Coût assumé et nommé : une proposition ne peut être enregistrée que depuis une
session qui a `DATABASE_URL`, donc depuis le poste. C'est déjà la condition de
toutes les ingestions du dépôt (`refresh_*`).

---

## 2. Trois tables, et pourquoi pas deux ni quatre

| table | ce qu'elle porte | qui l'écrit |
|---|---|---|
| `fund_proposal` | la revendication, **immuable**, horodatée par la base | `scripts/record_proposal.py` |
| `fund_position` | la ligne fictive, entrée et sortie **gelées à l'écriture** | `scripts/value_fund_book.py` |
| `fund_valuation` | une valorisation par ligne et par séance, **en ajout seul** | `scripts/value_fund_book.py` |

- **`fund_proposal` n'a pas d'`updated_at`**, et c'est un fait de conception :
  solder une ligne n'altère pas la proposition qui l'a ouverte, c'est une
  proposition `EXIT` de plus. Un test vérifie l'absence de la colonne.
- **Aucune table ne porte de colonne `status`.** L'état se dérive
  (`fund_journal.position_status`) : `PENDING_ENTRY`, `OPEN`, `CLOSED`. Un
  état stocké serait faux dès l'écriture suivante — même raison que l'état de
  péremption de `halal_status`. Une sortie sans entrée **lève** au lieu de
  rendre `CLOSED` : c'est un état impossible, donc un défaut de code, et le
  servir comme un état normal le noierait dans le payload.
- **Il n'y a pas de quatrième table de notes.** Le scorecard est **recalculé à
  la lecture**, comme les positions, le PRU et le P&L du portefeuille réel.
- **Premières clés étrangères du dépôt**, et c'est délibéré : la chaîne
  proposition → position → valorisation EST la mesure, et une valorisation
  orpheline ne casserait rien visiblement — elle ferait juste disparaître une
  ligne du scorecard. SQLite ne les applique pas sans `PRAGMA foreign_keys=ON`,
  donc c'est Postgres qui les tient, et aucun test ne prétend le contraire.

Les trois tables sont **neuves**, donc `create_all` les crée d'un seul tenant :
aucun `ALTER TABLE` n'est en jeu. La contrepartie est celle de `halal_status` —
**le schéma doit être complet du premier coup**, une colonne ajoutée après coup
sur une table déjà créée n'étant jamais émise. D'où un `notes` partout. Aucune
des trois n'entre dans `_RECREATED_WHEN_EMPTY` : le vide y est l'état du premier
jour, pas l'état de régime.

---

## 3. « Prix d'entrée = première clôture APRÈS la proposition »

C'est la garantie du lot, et **elle est portée par la DATE, pas par le nombre.**

`fund_journal.entry_session` rend la première séance de la série de prix dont la
**clôture** suit l'instant de la proposition. L'heure de clôture vient de
`risk.market_close_local`, c'est-à-dire de la table mesurée du module risque —
le lot n'en écrit pas une seconde. Conséquences, toutes testées :

- une proposition de 10:00 à New York entre **à la clôture du jour** : la règle
  naïve « la séance suivante » ferait perdre une séance à chaque proposition du
  matin, et le prix d'entrée porterait un jour de nouvelles que la proposition
  ne connaissait pas ;
- une proposition d'après clôture entre à la **séance suivante** ;
- le week-end et les jours fériés se traversent **par les séances servies**,
  jamais par un calendrier écrit ici — aucune table de fêtes à prolonger ;
- **place non tabulée : le jour local de la proposition est sauté en entier.**
  La prudence ne va pas du même côté que dans `last_closed_session_date` :
  là-bas la question est « quelle barre est sûrement close ? » et on recule
  d'un jour ; ici c'est « quelle clôture est sûrement à venir ? », et reculer
  rendrait éligible une séance déjà close ;
- aucune séance postérieure ⇒ `PENDING_ENTRY`, **jamais la dernière clôture
  connue**.

**Pourquoi geler un prix qu'on saurait recalculer.** « La première clôture après
telle date » est déterministe. Deux raisons de figer quand même : une clôture
déjà servie **peut être révisée** chez la source entre deux lectures (−0,44 %
mesuré sur la valeur du portefeuille du 2026-09-16), et le prix d'entrée est la
pièce qu'on veut pouvoir opposer plus tard. Un test le verrouille : un second
passage servant une clôture différente pour la même séance **ne réécrit rien**
(`WHERE entry_price IS NULL`).

`entry_price` est une clôture **ajustée des splits seulement** — ce que la ligne
a coûté, même convention que `/portfolio/history`, et le contraire de celle du
benchmark. Les deux séries restent volontairement opposées.

---

## 4. La notation : quatre grandeurs qui ne se fusionnent pas

| grandeur | sur quoi | lisible à partir de |
|---|---|---|
| taux de réussite | propositions **soldées** | **25** soldes |
| coefficient d'information | rendement à l'**horizon revendiqué** | **17** horizons écoulés |
| bêta contre la référence | séances du livre | **378** séances |
| alpha annualisé | séances du livre | **756** séances |
| TWR, drawdown | séances du livre | 2 séances |

Les deux premiers seuils sont posés par ce lot, **chacun depuis un critère
écrit** et non arrondi à la main :

- taux de réussite : l'erreur-type d'une proportion vaut au pire `0,5/√n`, la
  borner à **10 points** donne `n ≥ 25` ;
- coefficient d'information : l'erreur-type d'un coefficient de rang vaut
  approximativement `1/√(n−1)`, la borner à **0,25** donne `n ≥ 17` — le même
  critère que celui retenu pour le bêta dans
  `docs/phase0/risk-performance.md`.

Les deux autres (**378** et **756**) sont ceux du dépôt, importés tels quels :
le livre fictif n'a pas droit à une exigence plus douce que le portefeuille
réel, et deux exigences différentes pour la même statistique dans le même dépôt
seraient indéfendables.

**Conséquence assumée et dite : à la livraison, presque tout le scorecard est
`null`**, avec `observations` et `observations_required` à côté. C'est la bonne
réponse, pas un trou — exactement comme `/portfolio/performance`, qui ne sert
que son TWR et ses drawdowns à 134 observations.

`hit_rate` et `hit_rate_vs_benchmark` sont servis **côte à côte** parce qu'ils
diffèrent : en marché porteur, gagner huit fois sur dix peut rester sous
l'indice. L'IC est un **Spearman sur les rangs** — il mesure si un poste sait
*classer* ses idées, pas si ses convictions sont proportionnelles aux
rendements. `no_conviction_spread` est une raison **distincte** d'un manque
d'historique : un poste qui met la même note partout n'a rien classé, et
attendre n'y changera rien.

### Le piège central : la valeur d'un livre monte quand on y met une ligne

C'est le défaut que `/portfolio/history` documente déjà (+316,1 % dont
l'essentiel est de l'argent apporté). Les rendements du livre sont donc
**chaînés sur l'ensemble commun** de deux séances consécutives : une ligne qui
entre pèse au dénominateur **à son coût**, une ligne sortie ne pèse dans aucun
des deux termes de la séance suivante. Le drawdown porte sur l'**indice chaîné**,
base 1 à la séance qui précède le premier rendement — sans ce point de départ,
un recul initial serait invisible (mesuré en test : un livre à −10 % dès la
première séance rendait un drawdown de 0,00 %).

### Ni `alphalens-reloaded` ni `empyrical-reloaded`

Le plan du lot les nommait. Mesuré (§1 des mesures) :

- **`alphalens-reloaded` est refusé deux fois** : il tire **24 paquets** —
  matplotlib, seaborn, IPython, jedi, prompt_toolkit, psutil — dans l'image qui
  sert les requêtes, et ses IC par quantile supposent une **coupe transversale
  par date**, soit des dizaines de titres notés le même jour, quand un comité
  en propose quelques-uns par semaine. La seconde raison suffirait.
- **`empyrical-reloaded` FONCTIONNE sous nos épingles** — vérifié, pas supposé.
  Ce n'est donc pas un refus de compatibilité : c'est que chacune des grandeurs
  qu'il servirait existe **déjà** dans `app/services/risk_metrics.py`, avec les
  seuils mesurés du dépôt et ses conventions. L'ajouter donnerait deux alphas
  qui ne tomberaient pas d'accord, pour +3 paquets et zéro capacité nouvelle.

Le scorecard réutilise donc `risk_metrics.ols`, `metric` et `drawdown_block`.
`convention.scoring_library` le **dit dans le payload** : une absence de
bibliothèque est une décision, pas un oubli.

---

## 5. Ce que le livre ne porte pas, et le dit dans `caveats`

- **des frais supposés, pas observés : 1 % à l'achat et 1 % à la vente**,
  chacun sur le montant de son ordre (Daoudi, `#1317`, 2026-12-22 ; cette ligne
  disait « aucun frais » jusque-là, et la trésorerie n'en prélevait qu'à
  l'achat). Le taux de réussite et le rendement moyen réalisé sont **nets**, le
  brut servi à côté sous `*_gross` ; le TWR, le drawdown et l'alpha du livre
  restent bruts jusqu'à D241-2 ; le coefficient d'information n'en dépend pas
  (même facteur sur toutes les lignes, aucun rang ne bouge). **Aucun écart
  achat-vente, aucun impact de marché.** Sur le compte réel, les frais mesurés
  pèsent **52 % du gain total** ;
- **aucun dividende**, d'aucun côté. La référence est lue **en prix** elle
  aussi, donc la comparaison est symétrique — mais un ETF de capitalisation
  réinvestit ses coupons dans son propre cours et garde un avantage que ce lot
  ne corrige pas. C'est écrit dans `caveats`, pas déduit ;
- **euro et dollar seulement.** Le dépôt n'a qu'un seul chemin de change :
  accepter une devise de plus appliquerait le taux du dollar, en silence, à une
  monnaie qui n'est pas le dollar. Une proposition sur une ligne en yens ou en
  pence est **enregistrée** — le journal est un journal — et sa position reste
  en attente avec `fx_unsupported_currency`. C'est la limite la plus gênante du
  lot, et la seule façon de la lever est de câbler un taux d'abord ;
- **aucun ordre n'a jamais été passé**, et aucune proposition n'est une
  recommandation d'achat. Ce livre existe pour noter un dispositif.

Le change des entrées et des valorisations est le **fixing de référence de la
BCE**, pas le spot : le livre doit être reproductible pour une séance donnée.
Même arbitrage que `/portfolio/risk` contre `/portfolio/summary`, avec le même
écart de fixing documenté. **Aucun report de la veille** : pas de taux ce
jour-là ⇒ pas d'entrée.

---

## 6. Le job du soir, sa cadence et son âge lisible

`JOBS["fund_valuation"]`, `30 23 * * 1-5`, `min_interval_days=1`,
`FRESHNESS_MAX_AGE_DAYS["fund_valuation"] = 4`. L'ordre invariant tient :
`1 < 1 à 3 < 4`.

- **23:30 UTC** : on est encore le même jour à New York (18:30 ou 19:30 ET),
  donc chaque exécution valorise la séance du jour. 30 minutes après
  `discovery_market` pour ne pas croiser son conteneur.
- **Une seule `session_date` pour tout le livre**, horloge de New York : même
  arbitrage que l'`as_of` unique de `/portfolio/risk`. Une ligne XETRA est donc
  valorisée avec un jour de retard entre 17:30 et 22:00 CET, et ce retard est
  **lisible** dans `session_date`.
- **Idempotent par le SCHÉMA** : `WHERE entry_price IS NULL` pour les entrées,
  `UniqueConstraint(position_id, session_date)` pour les valorisations. Une
  relance le même soir ne change rien ; une exécution ratée se rattrape au tour
  suivant.
- **Une seule séance passée est rattrapée : celle de l'entrée**, parce que son
  prix vient de la même lecture de série que le prix d'entrée gelé dans la même
  passe. Aucun autre trou n'est comblé après coup — utiliser la lecture de ce
  soir pour une clôture ancienne réécrirait l'histoire du livre.
- **Un soir sans aucune ligne n'est pas un échec** : le livre peut être vide, et
  sortir en code non nul apprendrait à ignorer l'alerte du cron.
- L'âge se lit sur `fund_valuation.session_date`, **jamais `recorded_at`** : un
  passage relancé à la main pour une séance ancienne porterait un `recorded_at`
  du jour, et l'âge se lirait « 0 ». Ce qui vieillit, c'est la donnée.
- Le watchdog (`scripts/check_schedules.py`) lit la grille : aucune entrée
  supplémentaire à écrire.

**À savoir avant de diagnostiquer une alerte** : un jour férié américain ne
produit **aucune** valorisation (aucune ligne n'a de clôture à cette date, et le
dépôt ne reporte jamais la veille). L'âge monte donc légitimement à 2 ou 3 jours
autour d'un férié, et c'est la marge du seuil qui l'absorbe.

---

## 7. Le reste à déployer après la fusion

Le job n'existe sur Railway qu'une fois son service cron créé : la PR livre la
grille, pas l'infrastructure. Deux variables suffisent (`DATABASE_URL`, et les
clés déjà en place) — et **rien n'est à faire côté front**, ce lot n'y touche
pas.
