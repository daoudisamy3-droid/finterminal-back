# Lot 11c-3 — la notation du comité

Phase 0 : `docs/phase0/comite-note.md` (lot 11a, `#214`) pour le comité, et
`docs/portefeuille-fictif-note.md` §4 pour le seuil de 25 soldes. Aucune
mesure neuve n'est nécessaire à 11c-3a : il ne relit aucune source, il compte
ce que le passage du soir a figé.

La cellule demande trois choses distinctes, découpées en trois étapes :

| étape | ce qu'elle livre | ce qui la conditionne |
|---|---|---|
| **11c-3a** | le taux de réussite par agent et par côté, le service pur et sa lecture en base | rien — livré ici |
| **11c-3b** | la route et l'outil MCP qui servent ces taux — **fait**, voir § ci-dessous | 11c-3a |
| **11c-3c** | le classement Elo (ou TrueSkill) par agent | une Phase 0 : qu'est-ce qu'une « partie » ? |
| **11c-3d** | l'inversion des rôles sur un tirage, pour mesurer le biais de position | un tirage inscrit AVANT l'argument, donc une colonne du registre |

## 11c-3a — ce qui est décidé

Code : `app/services/committee_scoring.py`. Tests : `tests/test_committee_scoring.py`.

1. **Seul un verdict FIGÉ est un solde.** `pending`, `awaiting_pass` et
   `unknown` n'ont pas de verdict. `unresolved` (série coupée après
   l'échéance) ne se fige jamais (`committee_verdicts.verdict_row`) et n'est
   pas un échec de l'agent : le compter noterait l'agent sur la santé de la
   source.
2. **Une réussite est `claim_holds`, quel que soit le côté.** Le verdict porte
   sur l'affirmation. Le « ≤ −15 % » d'un baissier qui se vérifie est une
   réussite du baissier ; le comparateur n'est jamais réinterprété.
3. **25 soldes avant tout chiffre**, importé de
   `fund_scorecard.MIN_CLOSED_FOR_HIT_RATE` et non recopié : même critère
   (erreur-type d'une proportion ≤ 10 points), même dépôt. Sous le seuil,
   `value` est `null` avec `observations` et `observations_required`, forme
   `risk_metrics.metric`. C'est le « poids nul avant 25 soldes » de la
   cellule ; le poids AU-DESSUS du seuil appartient au classement (11c-3c).
4. **Le seuil se compte à chaque niveau** : un agent à 35 soldes dont 10
   baissiers a un taux global et haussier, pas de taux baissier.
5. **L'agent est la chaîne inscrite, telle quelle.** « Haussier » et
   « haussier » sont deux agents : les regrouper serait décider à la place du
   registre qui est qui. Le prix : une faute de frappe à l'inscription crée un
   agent ; elle se voit dans `by_agent`, et le registre étant en ajout seul,
   elle ne se corrige pas.
6. **Aucune fenêtre** : un taux sur les 50 dernières lignes ne serait pas le
   taux de l'agent. La lecture joint tous les verdicts figés, trois colonnes
   chacun.

## Ce que 11c-3a ne fait pas

- aucune route, aucun outil (92 outils, inchangé) : 11c-3b ;
- aucune table, aucune colonne, aucun `ALTER` ;
- **ne traite pas la dépendance entre affirmations** : dix affirmations du même
  agent sur le même titre et la même échéance sont dix soldes, alors qu'elles
  se tranchent sur une seule série. L'erreur-type à 25 soldes est donc un
  plancher, pas une garantie. Le dire dans le payload de 11c-3b ;
- aucun Elo, aucune inversion des rôles.

## 11c-3b — servir les taux

`GET /api/v1/fund/committee/scores?agent=&limit=` et l'outil
`fund_committee_scores` (93 outils). `serve_hit_rates` (pur) ne coupe que
`by_agent` : `overall` et `by_side` restent ceux de tous les verdicts figés.
`agent` est une égalité exacte (la clé est `as_recorded`). La coupe garde
d'abord les agents les plus soldés. `limit` 100 par défaut, 200 au plus, mesuré
en Phase 0 (`docs/phase0/comite-taux.md`) : ~423 octets par agent au nom de 40
caractères, 482 agents sous le plafond MCP, 1 000 le débordent.

**La dépendance est dite dans le payload**, pas corrigée : `independence`
porte `assumed: false` et sa raison. Corriger exigerait de décider ce qu'est
une observation indépendante (un titre ? un titre et une échéance ?), et c'est
la même question que la « partie » de 11c-3c : elle se tranche là.

## 11c-3c — la question que l'Elo pose avant d'être codé

Un Elo met à jour deux joueurs sur une partie. Le registre n'a pas de partie :
une affirmation se tranche seule contre le marché. Trois lectures étaient
ouvertes ; la Phase 0 (`docs/phase0/comite-partie.md`, 2026-11-12) les a
tranchées :

- **chaque agent contre le marché** — **rejetée** : mêmes issues, 1 000 ordres,
  l'Elo s'étale sur 258 points à 100 soldes pour un taux identique. Il
  n'ajoute au taux de 11c-3a que l'ordre du passage du soir ;
- **TrueSkill** — **écartée** : 0.4.5 publiée en 2018, séquentielle comme
  l'Elo, et ne dit pas ce qu'est une partie ; l'exécuter a été refusé en
  session (« Code from External ») ;
- **haussier contre baissier sur la même fenêtre** — **retenue**, critère tenu
  (62,5 % de parties décisives à ±10 % sur 3 mois). Mais sur la même fenêtre
  c'est le marché qui désigne le vainqueur : le côté haussier gagne 72 % des
  parties décisives à 3 mois, 98 % à 12 mois, sur les titres mesurés.

## 11c-3c — ce qui est décidé

1. **Une partie** : un verdict haussier et un verdict baissier figés sur le
   même `symbol`, la même `base_session` et la même `end_session`. Le lien se
   dérive de `committee_verdict` : aucune colonne, aucun `ALTER`.
2. **Victoire** si exactement une affirmation tient ; **nul** si les deux ou
   aucune. Le nul se compte : sa part va de 0 à 81 % selon le seuil choisi.
3. **Bradley-Terry ajusté sur toutes les parties**, sans ordre, avec un terme
   d'avantage de côté ; pas d'Elo séquentiel, aucune dépendance.
4. **Après 11c-3d** : un agent qui ne joue qu'un côté est confondu avec le
   terme de côté, sa force n'est pas identifiable. Servir un classement avant
   l'inversion des rôles, ce serait servir la direction du marché sous le nom
   d'un agent.
