# R121-2 — le journal des verdicts : ce que les registres gardaient, et ce qu'il pèse

Lot P29, phase 0 (`docs/parallele/lots.md`) : « table `decision_log` immuable
[…] date, titre, horizon, probabilité annoncée, fourchette, règles
déclenchées, instantané, version des règles et des prompts ». R121-0 a tranché
la contradiction de la fiche (`docs/phase0/r121-pit-companyfacts.md`, point 3) :
pas d'outil MCP `log_verdict` (règle n° 6), le journal s'écrit côté serveur
par le code qui produit le verdict, et le MCP le LIT.

Rejouable : `python -m scripts.measure_r121_2_decision_log` (SQLite en mémoire,
hors réseau, appelle `scripts.record_proposal.main` comme la ligne de commande).

## 1. La production, le 2026-12-30 à 15:20 UTC (MCP `fund_proposals`)

`rows_available: 0` propositions, `0` refus. Le journal démarre vide : aucun
rattrapage, aucune ligne antérieure à juger sous des règles inconnues.

## 2. Qui produit un verdict aujourd'hui

Un seul écrivain : `scripts/record_proposal.py`. Il passe deux portes sur un
achat — conformité (R90), puis limites (lot 15-1, `fund_limits.check_proposal`)
— et rend PASS, REVIEW ou BLOCK avec ses raisons et les poids du fonds. Le
comité noté (`committee_*`) a déjà ses propres registres chaînés, et son
verdict d'affirmation est figé dans `committee_verdict` (11c-2a) : il n'est pas
en cause ici.

## 3. Ce que les registres gardaient d'un verdict (mesuré)

Trois saisies : un achat de 1 000 € (REVIEW), un achat de 5 000 € (BLOCK, la
ligne pèserait 50 % pour 20 % permis), un EXIT.

| | codes de règles trouvés |
|---|---|
| affichés à l'opérateur | `fee_unknown`, `line_limit`, `sector_unknown` |
| `fund_proposal` (2 lignes) | aucun |
| `fund_position` (1 ligne) | aucun |
| `fund_refusal` (0 ligne) | aucun |
| `decision_log` (3 lignes, après ce lot) | `fee_unknown`, `line_limit`, `sector_unknown` |

**La porte calculait son verdict et ne faisait que l'afficher.** Un achat passé
en REVIEW ne gardait pas pourquoi ; un achat BLOQUÉ ne laissait aucune trace du
tout. La proposition, elle, gardait déjà date, titre, horizon, conviction et
thèse.

## 4. Ce qui en découle

1. **Une table neuve `decision_log`**, écrite dans la transaction de la
   proposition : verdict, règles déclenchées mot pour mot, instantané (état,
   poids, trésorerie, limites), `rules_version` = empreinte RFC 8785 des
   règles elles-mêmes (un seuil changé change la version sans que personne ait
   à l'incrémenter). Les flux de trésorerie ne sont pas recopiés : ils se
   refont depuis les registres du livre.
2. **Un BLOCK s'écrit aussi**, sans proposition (`outcome: blocked`) : « chaque
   verdict », et un journal des seuls achats passés ne dirait pas combien ont
   été tentés — le défaut que le protocole anti-surapprentissage de P29 vise.
3. **La prévision est optionnelle** (`--probability`, `--range P10 P50 P90`,
   `--prompt-version`, `--model`) : aucune n'est produite aujourd'hui, ces
   colonnes restent `NULL`. Ce sont les colonnes que les phases 3 et 4 de P29
   rempliront.
4. **Ajout seul garanti par la base** : triggers `audit_append_only`
   (`APPEND_ONLY_TABLES`), et les gardes de cohérence recopiées en `CHECK`.
   Hors de la chaîne d'empreintes, pour la raison de `fund_refusal` : une
   ligne écrite avant le DDL resterait hors chaîne pour toujours.

## 5. Le poids servi (JSON compact, pire cas construit)

Six raisons à la fois, détails de 120 caractères, secteur nommé, prévision
complète : **100 verdicts = 213 759 octets**, au-dessus du plafond MCP de
200 000 à eux seuls ; **25 = 53 481 octets** (27 % du plafond). D'où une page
de 25 verdicts au plus dans `fund_proposals`, quel que soit `limit`, avec
`truncated` et `rows_available` à côté.

## 6. Ce que ce lot ne fait pas

- le refus de conformité reste dans `fund_refusal`, qui le portait déjà ;
- les erreurs de saisie d'une dérogation (`--override-id` sur un EXIT,
  dérogation inconnue ou qui ne lève rien) ne sont pas des verdicts et n'y
  entrent pas ;
- les triggers ne valent qu'une fois le DDL passé, À LA MAIN, après le
  déploiement : `python -m scripts.audit_trail_ddl` (sort en 2 et rend le DDL
  tant qu'il manque). Avant, la table existe et s'écrit, mais la base ne
  refuse pas encore un UPDATE.
