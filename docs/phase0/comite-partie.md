# Phase 0 du lot 11c-3c — qu'est-ce qu'une « partie » pour classer les agents ?

Rejouer : `python -m scripts.measure_comite_partie` (aucun réseau, aucune base ;
relit `docs/phase0/comite-note-mesures.json`, écrit
`docs/phase0/comite-partie.json`). Mesuré le 2026-11-12.

## La question

Un Elo met à jour deux joueurs sur une partie. Le registre n'en a pas : une
affirmation se tranche seule contre le rendement total
(`docs/comite-notation.md` §11c-3c). Deux lectures se mesurent sans base ; la
troisième (TrueSkill) est une dépendance.

**Critère fixé d'avance** : la partie « haussier contre baissier sur la même
fenêtre » est retenue si, au seuil symétrique ±10 % sur 3 mois, **au moins la
moitié** des fenêtres désignent un vainqueur (exactement une des deux
affirmations tient). Sinon une partie est d'abord un nul.

## 1. Chaque agent contre le marché : l'Elo n'ajoute que l'ordre d'arrivée

Mêmes issues, 1 000 ordres tirés (graine `20261112`), Elo K = 32 contre un
adversaire fixe à 1 500 :

| soldes | taux de réussite | Elo min | Elo max | écart-type |
|---|---|---|---|---|
| 15 / 25 | 0,600 | 1 503,3 | 1 599,9 | 15,9 |
| 30 / 50 | 0,600 | 1 470,0 | 1 643,9 | 28,8 |
| 60 / 100 | 0,600 | 1 429,6 | 1 687,9 | **39,8** |

Le taux de 11c-3a est le même dans les 1 000 cas ; l'Elo s'étale sur **258
points** à 100 soldes, et **s'étale davantage quand les soldes s'accumulent** :
un Elo séquentiel pèse les derniers verdicts plus que les premiers. Contre un
adversaire fixe, il ne dit rien que le taux ne dise, et il y ajoute le hasard
de l'ordre dans lequel le passage du soir fige les verdicts. **Rejetée.**

## 2. Haussier contre baissier sur la même fenêtre : décisive, mais jouée par le marché

Quatre titres (AIXA.DE, EOG, MPWR, RIO), clôtures mensuelles `source_adj_close`
figées au lot 11a, la bougie en cours exclue. Haussier `>= +t`, baissier
`<= −t` sur la même fenêtre :

| horizon | seuil | fenêtres | décisives | dont gagnées par le haussier |
|---|---|---|---|---|
| 1 mois | ±10 % | 88 | 38,6 % | 64,7 % |
| 3 mois | ±5 % | 80 | 83,8 % | 68,7 % |
| **3 mois** | **±10 %** | **80** | **62,5 %** | **72,0 %** |
| 3 mois | ±15 % | 80 | 43,8 % | 85,7 % |
| 6 mois | ±10 % | 68 | 76,5 % | 90,4 % |
| 12 mois | ±10 % | 44 | 95,5 % | 97,6 % |

Tableau complet (seuils 0, 5, 10, 15 et seuils qui se recouvrent, ±5 inversés)
dans le JSON. **Critère tenu : 62,5 % ≥ 50 %.** Mais deux résultats pèsent plus
que lui :

- **la part de nuls dépend du seuil choisi par l'agent**, de 0 % (seuil nul) à
  80,7 % (±15 % sur un mois). Un nul n'est donc pas un accident à jeter : il se
  compte (½ partie), sinon un agent qui écrit des seuils prudents ne joue jamais ;
- **le côté haussier gagne 72 % des parties décisives à 3 mois, 90 % à 6 mois,
  98 % à 12 mois** — sur ces quatre titres, sur ces 24 mois. Quand deux agents
  jouent la même fenêtre, c'est le **marché** qui choisit le vainqueur. Si
  chaque agent garde son rôle (le haussier écrit toujours `BULL`), un classement
  entre eux mesure la direction du marché sur la période, pas l'agent.

Le second point est structurel : dans un modèle de Bradley-Terry (dont l'Elo
est la mise à jour séquentielle) avec un terme d'avantage de côté — l'« avantage
du terrain » —, un agent qui ne joue qu'un côté est confondu avec ce terme : sa
force n'est pas identifiable. Elle le devient dès que les agents jouent **les
deux** côtés, ce qui est exactement l'inversion des rôles de **11c-3d**.

## 3. TrueSkill : une dépendance figée, non exécutable ici

Métadonnées PyPI lues le 2026-11-12 : `trueskill` **0.4.5**, publiée le
**2018-09-07** (aucune version depuis), licence BSD, `requires_dist` vide.
`openskill` 6.2.0 (2026-01-11) est l'alternative maintenue. L'importer pour
mesurer a été **refusé par le garde-fou de la session** (« Code from External ») :
rien n'en est dit au-delà des métadonnées. Et TrueSkill est séquentiel comme
l'Elo (§1), et pose la même question de partie (§2) : il ne la résout pas.

## Ce que ça tranche

1. **Une partie est un couple haussier/baissier sur la MÊME fenêtre** : même
   `symbol`, même `base_session` et même `end_session` — trois colonnes déjà
   figées dans `committee_verdict`. Aucune colonne neuve, aucun `ALTER` : le
   lien que le registre n'écrit pas se DÉRIVE des verdicts figés, et deux
   verdicts sur la même fenêtre portent le même rendement par construction.
2. **Exactement une affirmation tient → victoire ; les deux ou aucune → nul.**
3. **Pas d'Elo séquentiel** : un modèle de Bradley-Terry ajusté sur TOUTES les
   parties figées, sans ordre, avec un terme d'avantage de côté. C'est le modèle
   dont l'Elo est l'approximation en ligne ; il rend le même classement quel
   que soit l'ordre du passage du soir. Aucune dépendance.
4. **11c-3c attend 11c-3d** : sans agent qui joue les deux côtés, la force
   d'un agent n'est pas séparable de la direction du marché, et le classement
   servi serait faux sans être rouge. La file est réordonnée en conséquence.

## Ce que la mesure ne dit pas

- **Combien de parties la production portera** : le registre est neuf, le
  premier passage du soir (2026-11-11 23:33 UTC) est sorti à 0 verdict, et
  aucun outil MCP ne sert encore le registre (`#222`, `#223` non fusionnées).
- **Les fenêtres se chevauchent** : 80 fenêtres de 3 mois sur 4 titres × 23
  mois ne sont pas 80 observations indépendantes. Les parts sont des ordres de
  grandeur sur une période haussière, pas des probabilités.
- Le seuil réel des agents : les seuils symétriques sont une grille de mesure,
  pas une prévision de ce que le comité écrira.
