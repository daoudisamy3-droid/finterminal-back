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
| **11c-3d** | l'inversion des rôles sur un tirage, pour mesurer le biais de position | un tirage inscrit AVANT l'argument — Phase 0 faite (`docs/phase0/comite-tirage.md`), découpage au § 11c-3d |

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

## 11c-3d — ce qui est décidé

Phase 0 : `docs/phase0/comite-tirage.md` (2026-11-12),
`python -m scripts.measure_comite_tirage`.

1. **Un tirage par paire d'agents et par titre**, p = ½ : une pièce désigne le
   haussier, l'autre est baissier. Deux tirages indépendants ne forment une
   partie qu'une fois sur deux (49,8 %) ; le tirage équilibré est le plus
   précis à chaque taille mesurée.
2. **Inscrit avant l'argument, à l'horloge de la base, en ajout seul**, dans
   une table `committee_draw` : `drawn_at`, `symbol`, les deux agents, le
   haussier désigné, `horizon_days`, la méthode (`secrets.randbelow(2)`).
3. **Aucun `ALTER`** : une table de liaison `committee_claim_draw`
   (`claim_id` UNIQUE, `draw_id`, UNIQUE sur `draw_id` et `side`) écrite dans
   la même transaction que l'affirmation. `create_all` crée les deux tables ;
   aucune colonne neuve sur `committee_claim`.
4. **L'inscription vérifie la correspondance** : même titre, même agent, le
   côté que le tirage a désigné, le même horizon. Une affirmation sans tirage
   reste permise (le registre existe avant 11c-3d) ; elle ne comptera pas dans
   le classement de 11c-3c-1.
5. **Trouvé en mesurant, pour 11c-3c-1** : le nul compté ½ aplatit l'écart
   (δ̂ ≈ 0,22 pour 0,40) sans changer l'ordre. Le modèle du nul se tranche là.

| morceau | ce qu'il livre |
|---|---|
| **11c-3d-0** | la Phase 0 et ce découpage — **fait** |
| **11c-3d-1** | `committee_draw` et `committee_claim_draw` (modèles), le module pur du tirage, `scripts/record_draw.py` (ajout seul, même construction que `record_claim`) — **fait** |
| **11c-3d-2** | `record_claim --draw-id` : la vérification de correspondance et la liaison dans la même transaction |

## 11c-3d-1 — ce qui est décidé en codant

Code : `app/services/committee_draws.py`, `scripts/record_draw.py`, modèles
`CommitteeDraw` et `CommitteeClaimDraw`. Tests : `tests/test_committee_draws.py`.

1. **La paire est RANGÉE** : `agent_a` est le plus petit des deux noms. La même
   paire saisie dans les deux sens donne la même ligne, et 11c-3c-1 la
   regroupera sans normaliser. La pièce désigne `agent_a` sur 0, `agent_b`
   sur 1 : ranger ne change rien à p = ½.
2. **L'agent est la chaîne inscrite** (11c-3a §5) : seuls les espaces de bord
   sont retirés, la casse n'est pas repliée. Deux agents identiques sont
   refusés : un agent contre lui-même n'est pas une partie.
3. **La pièce n'est lancée qu'au moment d'écrire** : jamais sur une saisie
   refusée, jamais en `--dry-run`, jamais sans base. Une pièce lancée à blanc
   montrerait un côté qu'on pourrait refuser en relançant. Les tests le
   verrouillent en faisant échouer `secrets.randbelow` sur ces trois chemins.
4. **Le haussier, la méthode et la pièce sont refusés en entrée**, nommément,
   comme l'horodatage et l'identifiant.
5. **Les bornes d'horizon sont celles de l'affirmation**
   (`fund_journal.MIN/MAX_HORIZON_DAYS`, importées) : un tirage que
   `validate_claim` refuserait ne pourrait jamais être joué.
6. **Aucune unicité sur (paire, titre)** : le classement demande ~50 tirages
   par paire. Le prix de l'ajout seul : un opérateur qui relancerait le script
   jusqu'à voir tomber le côté voulu laisse tous ses tirages dans la table.
   C'est la trace, et 11c-3c-1 dira s'il compte un tirage sans affirmation.

## Ce que 11c-3d-1 ne fait pas

- aucune liaison écrite : `committee_claim_draw` existe, vide, jusqu'à
  `record_claim --draw-id` (11c-3d-2) ;
- aucune route, aucun outil (93, inchangé), aucun job ;
- aucune colonne sur `committee_claim`, aucun `ALTER` : les deux tables
  naissent de `create_all` au prochain démarrage.

## 11c-3d-2 — `record_claim --draw-id`

Code : `check_claim_against_draw` (pur, `app/services/committee_draws.py`) et
`scripts/record_claim.py`. Tests : `tests/test_committee_claim_draw.py`.

1. **Quatre correspondances, aucune tolérée à peu près** : même titre, même
   horizon, agent dans la paire (chaîne inscrite, casse comprise), et le côté
   que la pièce lui a donné — `BULL` s'il est `bull_agent`, `BEAR` sinon. Un
   refus rend le code 2 et n'écrit rien.
2. **Une transaction** : l'affirmation et sa liaison `committee_claim_draw`
   se valident ensemble. Si `(draw_id, side)` est déjà pris, l'`IntegrityError`
   annule aussi l'affirmation (code 2) : c'est le schéma qui garde, pas une
   lecture préalable.
3. **Le côté est calculé, jamais saisi** : la liaison porte le côté attendu,
   et `--side` ne peut que le confirmer.
4. **`--dry-run` ne lit pas le tirage** (il n'ouvre aucune base) et le dit :
   « correspondance non verifiee ».
5. Une affirmation sans `--draw-id` reste permise et ne compte pas au
   classement (11c-3c-1).

Ne fait pas : aucune route, aucun outil (93), aucune table neuve, aucun `ALTER`.

## 11c-3c-1 — le classement, découpé

Phase 0 du nul : `docs/phase0/comite-nul.md` (2026-11-15),
`python -m scripts.measure_comite_nul`.

1. **Le nul ne compte pas dans la force** : Bradley-Terry sur les seules
   parties décisives, avec le terme de côté. Compté ½, le nul biaise l'écart de
   −0,16 à −0,18 logit (pour 0,40) quelle que soit la taille ; sur les
   décisives seules le biais s'éteint (+0,009 à 200 tirages) dans les deux
   mondes simulés. **Les nuls sont comptés et servis à part**, par agent.
   Ceci remplace le « nul compté ½ » de §11c-3c, point 2.
2. **Pas de Davidson** : 1,8 % de RMSE gagnée, un paramètre de plus, et un
   biais qui reste à −0,033 à 400 tirages si le nul ne dépend pas de la force.
3. **Non identifiable → `null` nommé** (22 % des cas à 25 tirages, 4,2 % à 50).
4. **100 tirages par paire**, pas 50 : sur les décisives, le signe est juste
   79,0 % du temps à 50 tirages dans le monde du nul indépendant, 91,4 % à 100.
5. **Seuls comptent les tirages liés** (`committee_claim_draw`) et figés des
   deux côtés — une affirmation sans tirage ne joue pas (§11c-3d-2, point 5).

| morceau | ce qu'il livre |
|---|---|
| **11c-3c-1a** | la Phase 0 du nul et ce découpage — **fait** |
| **11c-3c-1b** | le module pur : parties dérivées des verdicts figés liés à un même tirage, Bradley-Terry à K agents (référence somme nulle, graphe connexe exigé), seuil par agent, `null` nommé ; la lecture en base — **fait** (`#243`) |
| **11c-3c-1c** | la route et l'outil MCP qui servent le classement, Phase 0 de taille comprise — **fait** |

## 11c-3c-1b — ce qui est décidé en codant

Code : `app/services/committee_ranking.py` (`games_from_links`,
`fit_bradley_terry`, `rank`, `read_ranking`). Tests :
`tests/test_committee_ranking.py`.

1. **La fenêtre se vérifie, le tirage ne la garantit pas.** Le tirage fixe le
   titre et l'horizon ; deux affirmations inscrites à deux jours d'écart ont
   deux séances de base, et le marché qui les départage n'est plus le même.
   Un tel tirage est compté `window_mismatch` et ne joue pas. Un tirage figé
   d'un seul côté est compté `one_side_frozen`.
2. **Le seuil est par agent et vaut 100 parties, décisives ou non** : à deux
   agents chacun joue toutes les parties de la paire, donc c'est exactement le
   seuil mesuré. Sous le seuil, l'agent reste dans l'ajustement (il sert
   l'échelle des autres) mais sa force n'est pas servie.
3. **Une erreur-type accompagne chaque force servie** (inverse de
   l'information de Fisher, transportée sur l'agent de référence par la
   contrainte de somme nulle) : une force sans elle ne se lit pas.
4. **Non identifiable = tout le classement `null`**, jamais un agent retiré
   pour faire converger les autres : séparation complète, côté qui gagne tout,
   agent qui n'a joué qu'un côté (confondu avec `s`, §11c-3c point 4), ou
   graphe des décisives non connexe. Un agent sans décisive est seul à être
   `null` (`no_decisive_game`) : il n'apporte rien à l'ajustement.
5. **Même vraisemblance que la Phase 0** : à deux agents, θ_A − θ_B égale le
   δ̂ de `scripts/measure_comite_nul._fit_logistic` à 1e-8 près, épinglé.

Ne fait pas : aucune route, aucun outil (94), aucune table, aucun `ALTER`.

## 11c-3c-1c — servir le classement

Phase 0 : `docs/phase0/comite-classement.md` (2026-11-15),
`python -m scripts.measure_comite_classement`, protocole poussé avant la
mesure (`cd6a0fc`).

1. **L'ajustement d'abord** : la boucle par partie de 11c-3c-1b prenait
   **7,0 s à 100 agents**. Réécrite à estimateur identique (laplacien pondéré,
   une élimination pour la covariance) : **0,028 s**, 2,3 s à 500 agents.
   Sorties identiques à 1,4·10⁻¹⁵ sur 15 mondes ; un test épingle la boucle
   d'origine.
2. **`GET /api/v1/fund/committee/ranking?agent=&limit=`** et l'outil
   **`fund_committee_ranking`** (95 outils). `serve_ranking` (pur) ne coupe
   que `by_agent`, servi de l'agent qui a le plus joué au moins ; `fit` et
   `games` portent sur tout le classement. `limit` 100 par défaut, 200 au
   plus : ~316 octets par agent au nom de 40 caractères, 646 agents sous le
   plafond MCP, 1 000 le débordent.
3. **`independence.assumed: true`, et sa limite écrite** : l'erreur-type
   suppose les parties indépendantes, alors que plusieurs tirages sur le même
   titre et la même fenêtre se départagent sur une seule série — elle est
   optimiste. Corriger (erreur-type groupée par fenêtre) est une étape à part.

Ne fait pas : aucune table, aucun `ALTER`, aucun job. L'ajustement bloque la
boucle de l'application le temps du calcul (2,3 s à 500 agents) ; le registre
compte aujourd'hui zéro tirage figé.

## 11d-1 — le dossier des risques

Phase 0 : `docs/phase0/comite-risques.md` (2026-11-15), §5.

1. **Table `committee_risk`** en ajout seul, horloge de la base, créée par
   `create_all` (aucun `ALTER`) : étiquette saisie (espaces de bord retirés),
   sa clé `label_key` et le nom du comparateur côte à côte.
   **`UNIQUE(symbol, label_key)`** : une retape n'entre pas deux fois au
   dossier du titre, et c'est le schéma qui le tient (vérifié sur une base).
2. **Module pur `app/services/committee_risks.py`** : `label_key`
   (`nfkc_casefold_espaces`), `validate_risk`, `frozen_risks` (lignes du titre
   STRICTEMENT antérieures au `drawn_at`, `[]` sur un dossier vide, horloges
   naïve et datée refusées plutôt que comparées), `check_new_risk` (refuse une
   clé déjà dans la liste figée et nomme la ligne ; refuse une ligne écrite par
   un autre comparateur plutôt que de la comparer).
3. **La clé rejoue la Phase 0 à travers le module de l'application** : 48
   retapes sur 48, 0 paire minimale fusionnée, et la limite `’` ≠ `'` épinglée
   par un test — s'il tombe, la limite écrite est devenue fausse.
4. **`python -m scripts.record_risk --symbol RIO --label "…"`** : 0, 2 (saisie
   refusée, ou déjà au dossier — la ligne est nommée), 3 sans base ;
   `--dry-run` sans base ; aucun drapeau de réécriture.

Ne fait pas : aucune route, aucun outil (95), aucun lien à une affirmation.

**À trancher en 11d-2** : le risque neuf d'un baissier entre-t-il aussi au
dossier ? Si oui, `UNIQUE(symbol, label_key)` le refuserait quand la même clé a
été inscrite APRÈS le tirage — exactement ce que la liste figée laisse passer.
La liaison `committee_claim_risk` doit donc porter elle-même l'étiquette et sa
clé, pas seulement un `risk_id`. — **Tranché en 11d-2, ci-dessous.**

## 11d-2 — `record_claim --new-risk`, la règle du baissier

Code : `committee_risks.claim_risk` (pur), table `committee_claim_risk`,
`scripts/record_claim.py`. Tests : `tests/test_committee_claim_risk.py`.

1. **Le baissier d'un tirage APPORTE un risque, c'est exigé** : sans
   `--new-risk`, refus (code 2). La cellule du lot 11 en fait la règle du
   baissier ; optionnelle, elle ne serait vérifiée que pour qui choisit de s'y
   soumettre. **Le haussier n'en apporte pas** (refus), et **sans `--draw-id`
   le drapeau est refusé** : aucun tirage, aucun `drawn_at`, aucune liste
   figée. Une affirmation sans tirage reste permise sans risque, comme avant.
   Seule assertion existante touchée : le baissier de
   `test_committee_claim_draw.py`, qui vient maintenant avec son risque.
2. **Refusé si sa clé est dans la liste figée** — inscriptions du titre
   STRICTEMENT antérieures au `drawn_at` (`frozen_risks`, Phase 0 §4.1) ; la
   ligne qui la porte est nommée. Une inscription à l'instant même du tirage,
   ou après, ne compte pas.
3. **La liaison porte l'étiquette, sa clé et le comparateur**, `claim_id`
   UNIQUE et **aucune** unicité sur la clé : une clé inscrite après le tirage
   laisse le baissier en règle, et rien dans la liaison ne le refuse.
4. **Le risque entre aussi au dossier**, sinon le même risque « neuf »
   resservirait à chaque tirage suivant du titre — sauf si sa clé y est déjà
   (inscrite après le tirage) : pas de seconde ligne, le dossier garde la
   sienne, la liaison la sienne.
5. **Une seule transaction** : affirmation, liaison au tirage, liaison au
   risque, entrée au dossier. Un refus de n'importe laquelle (côté déjà pris,
   inscription croisée) n'écrit rien, l'entrée au dossier comprise.
6. **`--dry-run` ne lit pas le dossier** et le dit : « nouveauté du risque non
   vérifiée ». Ce qui se juge sans base (risque manquant, risque du haussier,
   risque sans tirage) est refusé avant toute lecture, dry-run compris.

Ne fait pas : aucune route, aucun outil (95), aucun `ALTER` (table neuve). La
reformulation reste hors d'atteinte du code (Phase 0 §3), et le payload du
comité ne sert pas encore le risque d'un baissier — à ouvrir avec la lecture.
