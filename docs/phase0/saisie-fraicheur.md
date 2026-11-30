# Phase 0 du lot 26 — la saisie est en retard depuis le 1ᵉʳ octobre, et le surveillant est rouge sans laisser de trace

Lot 26 (`docs/lots-14-29.md`) : « Fraîcheur de la saisie dans `/health` +
témoin du surveillant (second cron qui lit `scheduler_runs`). » Rejouable hors
réseau par `python -m scripts.measure_saisie_fraicheur`, sur deux gels MCP du
2026-11-30 :

- `docs/phase0/contrat-transactions-served.json` (lot 22-0, 07:25 UTC) : les
  46 lignes de `portfolio_transactions` et les dividendes par action ;
- `docs/phase0/saisie-fraicheur-gel.json` (ce lot, 18:21 UTC) : le
  `created_at` de chacune des mêmes 46 lignes (rien d'autre recopié), et le bloc
  `freshness` de `health`.

Résultat complet : `docs/phase0/saisie-fraicheur.json`.

**Ordre de lecture, dit franchement** : les dates d'écriture ont été vues au
MCP avant d'écrire la sonde (c'est en les lisant que la question s'est posée).
La définition du retard, la grâce de sept jours, les seuils candidats et le
critère de choix ont été écrits dans la sonde avant son premier passage ;
aucun n'a été changé après.

## 1. Ce qui est mesuré sur la saisie

| grandeur | valeur au 2026-11-30 |
|---|---|
| dernière écriture (`created_at`) | **2026-09-13**, il y a **78 jours** |
| dernière opération (`date`) | 2026-09-09, il y a 82 jours |
| jours d'écriture | 6 : 28/05 (15 lignes), 22/08 (11), 09/09 (2), 10/09 (4), 11/09 (5), 13/09 (9) |
| délai date → écriture | médiane **65 j**, p90 192 j, max 195 j ; 30 lignes sur 46 écrites plus de 30 j après |

**La saisie se fait par paquets**, à partir des relevés : l'écart entre deux
jours d'écriture a été de 86 jours (28/05 → 22/08).

**Deux dividendes sont versés et pas saisis** (méthode et montants du lot 22-0,
`docs/phase0/contrat-transactions.md`) : le plus long délai de versement
observé sur les quatre reçus est 41 jours (5, 15, 17, 41) ; au-delà, le
versement est sûr.

| titre | détachement | brut attendu | versé au plus tard |
|---|---|---|---|
| RIO (`US7672041008`) | 2026-08-14 | 1,143 $ | 2026-09-24 |
| EOG (`US26875P1012`) | 2026-10-16 | 0,387 $ | 2026-11-26 |

## 2. Rejoué jour par jour : la saisie n'a été à jour que 18 jours sur 187

« En retard au jour D » (fixé avant de compter) : une opération datée au plus
tard D − 7 et pas encore écrite au jour D, ou un dividende du §1 versé au plus
tard D − 7 et jamais saisi. Fenêtre : du 2026-05-28 (première écriture) au
2026-11-30.

- **169 jours en retard sur 187.** Deux épisodes : 28/05 → 12/09 (les
  versements de février-mars ont été écrits en septembre), puis **depuis le
  1ᵉʳ octobre, toujours en cours** (le dividende RIO).
- **À jour du 13 au 30 septembre seulement : 18 jours.**

Ce que deux âges lisibles dans la base seule auraient dit (critère fixé
d'avance : le plus petit seuil dont les fausses alertes restent sous 10 % des
jours à jour) :

| seuil | âge de la dernière écriture : fausses / manqués | âge de la dernière opération : fausses / manqués |
|---|---|---|
| 7 j | 11 (61 %) / 18 (11 %) | 15 (83 %) / 4 (2 %) |
| 14 j | 4 (22 %) / 32 (19 %) | 8 (44 %) / 9 (5 %) |
| **21 j** | **0 / 46 (27 %)** | **1 (5,6 %) / 21 (12 %)** |
| 30 j | 0 / 64 (38 %) | 0 / 47 (28 %) |
| 35 j | 0 / 74 (44 %) | 0 / 61 (36 %) |
| 45 j | 0 / 94 (56 %) | 0 / 81 (48 %) |
| 60 j | 0 / 124 (73 %) | 0 / 111 (66 %) |
| 90 j | 0 / 169 (100 %) | 0 / 164 (97 %) |

**Le critère retient 21 jours pour les deux âges.** À 21 jours, l'âge de la
dernière opération manque deux fois moins de jours en retard (21 contre 46),
pour un jour de fausse alerte. Et il ne se laisse pas rajeunir par une
écriture tardive : recopier en novembre un versement de mars remet l'âge de la
dernière écriture à zéro, pas celui de la dernière opération.

**Limite nommée** : la part des fausses alertes est mesurée sur 18 jours à jour
seulement. Elle est donc mal connue ; le seuil se revérifie quand la saisie aura
été tenue à jour plus longtemps (rejouer la sonde sur un gel neuf).

**Ce qu'aucun âge ne dit** : CE qui manque. Le 1ᵉʳ octobre, les deux âges
valaient 18 et 22 jours ; l'âge de la dernière opération aurait sonné à 21,
mais il aurait sonné de même si Daoudi n'avait simplement rien acheté en
septembre. Seul le témoin des dividendes savait que RIO manquait, et un
dividende oublié au milieu d'une saisie régulière ne fait vieillir aucun âge. Ce témoin exige le montant par action
publié (une source externe à la requête), donc il n'a pas sa place dans
`/health`, qui ne lit que la base.

**Une importation remet `created_at` à l'heure de l'import** (la restauration le
garde, `app/routes/portfolio.py`) : l'âge de la dernière écriture se lit après
un import comme « saisi aujourd'hui ». Raison de plus pour juger sur la date
des opérations.

## 3. Le surveillant : rouge aujourd'hui, et rien ne le distingue d'un surveillant mort

Rejoué sur le bloc `freshness` figé, par la fonction du surveillant lui-même
(`scripts.check_schedules._verdict`), jamais réécrite :

- **code de sortie 1, sept alertes** : `discovery_metrics_insiders`,
  `fails_to_deliver`, `proxy_contests` (services jamais créés), les deux
  passages de vendredi 27/11 de `discovery_metrics_market` et
  `discovery_metrics_market_bvmf` (la dette D8 de la fenêtre de fusion),
  `exclusions` en échec le 28/11, `universe_b3_listed` périmé (58 j pour 45) ;
  plus un arriéré amont (`universe`, code 0) ;
- `fails_to_deliver` est attendu depuis le 2026-11-25 05:00 sans aucune
  exécution : **le service `cron-watchdog` sort donc en rouge chaque matin
  depuis au moins le 2026-11-25** ;
- **aucun des 18 jeux de `/health` n'est le surveillant**, et
  `check_schedules` n'écrit rien dans `scheduler_runs` (lu dans le code).

Conséquence : un surveillant qui plante (import cassé par un commit, base
injoignable — code 3) affiche dans Railway le même rouge qu'un surveillant qui
signale sept alertes. **Le rouge ne distingue plus « il a parlé » de « il est
mort »**, et rien dans ce que FinTerminal sert ne dit quand il a tourné pour la
dernière fois. C'est le trou que `docs/scheduled-refreshes.md` §9 nommait
(« si lui-même ne tourne pas, personne ne le saura »), devenu réel.

## 4. Ce que les étapes suivantes en font

- **26-1 — la saisie dans `/health`.** Un jeu `transactions_entry` dans
  `freshness`, en mode manuel (sans cron) : `last_operation_on` et son âge,
  `last_written_on` et son âge, `max_age_days` **21** sur l'âge de la dernière
  opération, `stale` en conséquence. Le surveillant le lit sans changement
  (« JEU PÉRIMÉ »). Lu par la base seule, aucune source externe. Aujourd'hui il
  sortirait périmé : 82 jours.
  **Écart nommé à la livraison** : le bloc entier juge `âge > max_age_days`, là
  où le §2 comptait une alerte dès `âge >= seuil`. Avec `max_age_days` 21 et la
  règle du bloc, l'alerte part au 22e jour. Rejoué sur les mêmes gels : 0 fausse
  alerte sur les 18 jours à jour (au lieu de 1) et 23 jours de retard non vus
  (au lieu de 21). Le critère reste tenu ; la règle commune n'a pas d'exception.
- **26-2 — le témoin du surveillant.** `check_schedules` écrit sa propre ligne
  dans `scheduler_runs` (issue, nombre d'alertes, code), qu'il ait trouvé
  quelque chose ou non ; `/health` sert son dernier passage et son passage
  attendu (`0 6 * * *`) ; un second service cron, à une autre heure, lit cette
  ligne et sort en rouge si le passage du matin manque — et laisse lui-même sa
  ligne, que le surveillant du matin lit à son tour. Un service à créer par
  Daoudi. Ce qui reste commun aux deux et que rien ne couvre : Railway ou la
  base tombés ensemble.
- **26-3 — le témoin des dividendes.** Un détachement sur une ligne détenue,
  sûrement versé, sans dividende saisi, nommé avec son montant brut attendu.
  Il lit une source externe : pas dans `/health`, une route du portefeuille.
- **Hors lot, nommé** : sept alertes permanentes, dont trois services jamais
  créés, rendent le rouge du surveillant inaudible. Les créer
  (`cron-fails-to-deliver` et `cron-proxy-contests`, lignes R40-2 et R42-3 de
  la file ; le service de `discovery_insiders`) ou les sortir de la grille est
  une décision de Daoudi.
