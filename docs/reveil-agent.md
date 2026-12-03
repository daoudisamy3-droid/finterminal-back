# Un réveil, pas à pas — la procédure que les routines appliquent

Deux routines cloud déclenchent ce travail, et **elles partagent cette page** :
leur prompt n'est qu'un pointeur vers elle. Deux prompts jumeaux auraient dérivé
l'un de l'autre à la première correction.

| routine | cron (UTC) | ce qu'elle couvre (Paris) |
|---|---|---|
| nuits de lundi à jeudi | `0 0-4 * * 1-4` | 01h, 02h, 03h, 04h, 05h |
| le créneau de minuit | `0 23 * * 0-3` | 00h |

Ensemble : **chaque heure de 00h à 05h, les nuits du lundi au jeudi.** Le décalage
vient de l'heure d'hiver (Paris = UTC+1) ; **au passage à l'heure d'été, le
2027-03-28, la fenêtre glissera à 01h-06h** et les deux crons devront reculer
d'une heure. C'est le seul entretien calendaire de ce dispositif.

Daoudi peut aussi lancer un réveil à la main, depuis la page des routines, sans
attendre la nuit.

## Un réveil sans rien à faire ne commite RIEN

Décision de Daoudi, ticket `#838`, 2026-12-03 : douze réveils à vide en deux
heures avaient chacun fusionné une PR de journal, donc redéployé les onze crons.

« Rien à faire » : aucune PR à fusionner ou réparer, aucune réponse neuve de
Daoudi à appliquer, aucune ligne à prendre ou à débloquer, aucune question neuve
à poser. Ce réveil-là **ne pose pas le verrou, n'écrit aucun fichier d'état ni de
journal, ne fait aucun commit sur aucune branche, n'ouvre ni PR ni ticket**. Il
rend sa réponse finale, et c'est tout. Les étapes 0 à 3 se lisent donc sans rien
écrire.

## 0. Les deux vérifications d'entrée

Elles sont décrites dans `docs/doctrine-agent.md`, section « Les deux
vérifications d'entrée », et rien ne se fait avant elles : le fichier **`PAUSE`**
(on s'arrête), puis le verrou **`.agent-en-cours`** (on s'arrête si un autre
réveil travaille). Le verrou **se pose seulement quand il y a quelque chose à
faire**, avant la première écriture, après l'avoir relu.

**Le verrou vit sur la branche `verrou-agent`, et surtout PAS sur `main`** :
mesuré le 2026-11-09, un commit sur `main` redéploie les onze services cron, un
commit sur une autre branche n'en redéploie aucun. Les commandes exactes — par
la plomberie git, sans toucher l'arbre de travail — sont dans la doctrine.

## 1. Lire la doctrine

En entier, dans cet ordre : `docs/doctrine-agent.md`, `docs/chantiers.md`,
`docs/vue-chantiers.md`, puis la première entrée du journal, qui vit sur la
branche `journal-agent` (doctrine, section « Le journal »).
`CLAUDE.md` est gitignoré et n'existe pas dans le clone : toute la doctrine qui
lie un réveil est dans ces fichiers. Ce qui les contredit ne se fait pas, et se
dit dans le rapport.

## 2. GitHub : REST seulement

`gh pr list`, `gh pr create`, `gh pr checks` et `gh pr merge` **échouent en HTTP
403** en session cloud : ils passent par GraphQL, qui y est coupé.

```bash
R=daoudisamy3-droid/finterminal-back
gh api "repos/$R/pulls?state=open" --jq '.[] | "\(.number) \(.head.ref) \(.title)"'
gh api "repos/$R/commits/<sha>/check-runs" --jq '.check_runs[] | "\(.name) \(.status)/\(.conclusion)"'
gh api -X POST "repos/$R/pulls" -f title="<titre>" -f head="<branche>" -f base=main -F body=@corps.md --jq .number
gh api -X PUT  "repos/$R/pulls/<n>/merge" -f merge_method=squash
gh api "repos/$R/issues?labels=arbitrage&state=open" --jq '.[] | "\(.number) \(.title)"'
gh api "repos/$R/issues/<n>/comments" --jq '.[] | "\(.user.login): \(.body)"'
gh api -X POST "repos/$R/issues" -f title="<question>" -F body=@question.md -f "labels[]=arbitrage" --jq .number
gh api -X PATCH "repos/$R/issues/<n>" -f state=closed
```

Les corps longs vont dans un fichier temporaire **hors du dépôt**, passé par
`-F body=@`. Supprimer une branche distante est refusé : ne pas réessayer.

## 3. Les réponses de Daoudi, puis les PR en attente

**D'abord les tickets `arbitrage` ouverts.** Un commentaire de
`daoudisamy3-droid` est sa réponse : on l'applique comme une décision prise, on
ferme le ticket en disant ce qu'on en fait, et ce chantier redevient la priorité.
Un ticket sans réponse reste ouvert, son chantier reste `BLOQUÉ`, et **on ne
relance pas et on n'ouvre pas un second ticket sur la même question.**

**Puis les PR ouvertes**, par leurs check-runs :

- toutes `success` → **fusion en squash** par la route REST ; Railway déploie
  `main` tout seul ;
- une seule `failure` → **on la répare**, et c'est l'étape de ce réveil ;
- `in_progress` ou `queued` → on attend la fin avant de conclure ;
- **un doublon** (une PR qui refait ce qu'une autre a déjà fusionné) → on la
  ferme en disant laquelle l'a devancée.

Une PR rouge ne se fusionne jamais, et on ne désactive jamais un test pour la
faire passer.

## 4. Prendre l'étape suivante, et le dire tout de suite

La première ligne `PRÊT` de `docs/chantiers.md`, dans l'ordre du tableau. Les
dettes passent devant un lot neuf dès que leur symptôme est daté d'aujourd'hui ou
du passé.

**Dès le chantier choisi et AVANT de travailler**, poser le pouls : `statut` à
`EN COURS` dans `docs/etat-chantiers.json`, puis pousser le fichier dans la page
(procédure dans `docs/vue-chantiers.md`). Sans cette écriture, Daoudi ne peut pas
savoir qu'un réveil tourne : il consulte la page entre deux.

Une étape = une branche = une PR. Jamais deux lots dans une PR. Une étape trop
grosse pour une session se découpe, le découpage s'écrit dans
`docs/chantiers.md`, et on ne fait que le premier morceau.

**Bloqué sur une décision qui n'est pas la nôtre** — arbitrage de fond, choix de
produit, dépense : **un** ticket `arbitrage`, la question en titre, et dans le
corps ce qui a été mesuré, les options avec leur prix, et celle qu'on appliquerait
par défaut. Puis on passe au chantier suivant au lieu d'attendre. Pas de ticket
pour une question qu'une mesure ou une méthodologie publiée tranche : on va la
chercher.

## 5. Le travail, dans cet ordre

1. **Phase 0 d'abord si l'étape touche `app/`** : un script `scripts/measure_*.py`
   rejouable, les mesures dans `docs/phase0/`. Pas une ligne dans `app/` avant
   d'avoir mesuré. Phase 0 déjà rendue : la relire et passer au code.
2. **Les tests avant le code**, quand c'est un comportement neuf.
3. Code minimal, écrit comme le code autour de lui : même densité de
   commentaires, mêmes noms, mêmes idiomes. Un commentaire porte la mesure qui a
   tranché, jamais une paraphrase du code.
4. `pytest -m "not network"` avec **`python3.13`**. Ne jamais exporter
   `FINTERMINAL_API_KEY` pendant les tests.
5. Un outil MCP ajouté : le compteur est épinglé par **neuf assertions dans huit
   fichiers**, que `grep -rln --include=*.py "list_tools()" tests/` trouve
   (la liste entière, jamais coupée)
   (plus la liste de famille de `test_fund_book.py` pour un outil `fund_*`).
6. **Vérifier son propre résultat**, pas seulement ses tests. Le défaut le plus
   coûteux du dépôt n'a cassé aucun test. Chercher ce qui serait faux sans être
   rouge. Une livraison servie par l'API se vérifie sur le **payload du MCP
   FinTerminal**, jamais sur un journal.

## 6. Livrer

Branche nommée, commits en français, message qui dit **ce que la mesure a
tranché** et non ce que le diff montre. Dans la même PR : la ligne de
`docs/chantiers.md` passe à `LIVRÉ` avec son numéro de PR, ou à `BLOQUÉ` avec la
cause et **la commande exacte** à lancer — et `docs/etat-chantiers.json` suit.

Le corps de la PR dit : ce que ça change avec les nombres mesurés, le prix nommé
(migration manuelle, dépendance, limite), ce que ça ne fait pas, et comment c'est
vérifié. Il se termine par
`🤖 Generated with [Claude Code](https://claude.com/claude-code)`.

Puis CI verte → **on fusionne**.

## 7. Reposer le pouls, retirer le verrou, rendre compte

**Avant de rendre la main**, dans cet ordre :

1. `statut` à `AU REPOS`, `chantier` à `—`, `reveil_precedent` à ce qui vient
   d'être fait, `reveil_prochain` au prochain passage, `mis_a_jour` à maintenant ;
   les compteurs de `barre`, les lignes de `chantiers` et l'entrée de `journal`
   dans la même passe. Puis pousser le fichier dans la page.
2. **Retirer le verrou `.agent-en-cours`**, quoi qu'il arrive — échec, abandon ou
   blocage compris.
3. En tête du journal, sur la branche `journal-agent` et **jamais dans une PR**,
   une entrée datée de dix lignes au plus : l'étape prise, ce qui a été fusionné,
   ce qui a été mesuré, ce qui est bloqué et pourquoi, ce qu'on prendrait au
   réveil suivant. **C'est ce que Daoudi lira.**

On n'ouvre jamais une PR dont le seul contenu serait le journal ou l'horodatage
de la routine dans `docs/etat-chantiers.json`.

Un obstacle d'environnement que la doctrine ne connaissait pas s'écrit dans
`docs/doctrine-agent.md`, pour que le réveil suivant ne le repaie pas.

Finir par dix lignes maximum : étape, PR, fusion ou non, prochain pas.

## Ce qu'un réveil ne fait jamais

- toucher la table `transactions`, seule table non reconstructible ;
- chercher `DATABASE_URL` ou un jeton Railway : une session cloud n'en a pas,
  c'est voulu, et les opérations de production ne sont pas de son ressort — la
  commande exacte s'écrit dans la file, et on passe ;
- rendre un verdict de conformité charia, ou juger les liens d'une société : une
  exclusion est une ligne d'une liste publiée, un filtre sectoriel est une
  transcription de méthodologie publiée avec sa page citée ;
- fabriquer une valeur absente : `—` ou `null`, jamais un défaut, jamais un
  `except` muet ;
- écrire une clé ou un mot de passe dans un commit, une PR, un ticket ou un log ;
- toucher `src/pages/LandingPage.jsx` ni `src/components/ui/`.
