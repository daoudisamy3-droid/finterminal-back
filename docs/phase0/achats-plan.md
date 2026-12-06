# D117 — un achat fait par un plan compté comme un achat décidé sur le marché

## 1. Le symptôme

Relevé le 2026-12-06 au MCP : `screener_insider_cluster_buys` (jeu `2026q3`) met
`TSM` en tête avec 29 acheteurs, 82 transactions et 1,38 M$. Dans
`ticker_insiders("TSM")`, 21 dirigeants achètent le 06/11 de 6 à 155 titres au
même prix de 70,50 $, et le verdict servi est `ACCUMULATION`. L'hypothèse, un plan
d'achat d'actions des salariés déclaré en code `P`, n'est pas mesurée ici : aucune
note de `TSM` n'a été lue à l'écriture de §2 et §3.

## 2. La règle candidate, écrite AVANT toute lecture des notes

Une ligne `P` est un **achat par un plan** si une note **que la ligne appelle sur
la transaction elle-même** le dit. Les renvois lus : titre, date, code, quantité,
prix, sens (`SECURITY_TITLE_FN`, `TRANS_DATE_FN`, `DEEMED_EXECUTION_DATE_FN`,
`EQUITY_SWAP_TRANS_CD_FN`, `TRANS_TIMELINESS_FN`, `TRANS_SHARES_FN`,
`TRANS_PRICEPERSHARE_FN`, `TRANS_ACQUIRED_DISP_CD_FN`). Les renvois de la détention
(titres détenus après, nature) ne sont **pas** lus : « comprend 500 titres acquis
par le plan » y décrit le stock, pas l'achat.

Texte en minuscules, tout ce qui n'est ni lettre ni chiffre devient une espace :

- **(a)** `espp`, ou `employee(s)` suivi d'au plus cinq mots puis `plan(s)`,
  `program(s)`, `programme(s)` ou `scheme(s)` ;
- **(b)** `drip`, ou `dividend(s)` / `distribution(s)` et un mot en `reinvest…`
  séparés d'au plus cinq mots, dans un sens ou dans l'autre.

Un plan 10b5-1 n'est pas visé : l'initié y décide lui-même d'acheter. Ni le prix
commun, ni la date commune, ni la petite taille ne prouvent un plan.

**Effet** : ni achat groupé ni acheteur ; la ligne est comptée à part.

## 3. Critères, poussés AVANT la lecture

Deux jeux qu'aucune mesure du dépôt n'a lus note à note : **`2026q3`** (le jeu
servi), puis **`2026q2`**. Les deux sont jugés ; si la règle est réécrite après
`2026q3`, seul `2026q2`, non lu, peut l'accepter.

- **P1 — précision, 100 %** : chaque note distincte (chiffres neutralisés) qui
  écarte une ligne est relue. Aucune ne doit décrire un achat décidé sur le marché.
- **P2 — rappel, 90 % des lignes** : parmi les lignes gardées, chaque texte (note
  de la transaction, autre note du dépôt, remarques) contenant `plan`, `program`,
  `programme`, `scheme`, `reinvest…`, `payroll`, `espp` ou `drip` est relu ; ceux
  qui disent que CET achat vient d'un plan de salariés ou d'un réinvestissement
  sont des manqués.
- **P3 — innocuité** : aucun émetteur sans ligne écartée ne change.
- **P4 — mise à l'épreuve** : au moins 10 lignes écartées par jeu.
- **P5 — le symptôme** : si les notes de `TSM` nomment un plan, ses lignes sont
  écartées ; si elles ne le nomment pas, `TSM` reste compté, et c'est écrit.

Servis sans seuil : les émetteurs qui passent sous deux acheteurs ; les groupes
d'au moins trois dépôts de même émetteur, même jour et même prix, avec et sans
note ; les doublons écartés sur `TSM`.

P1 à P5 tiennent, ou rien n'entre dans `app/`.

Rejouer : `python -m scripts.measure_achats_plan --quarter 2026q3` (télécharge,
`SEC_EDGAR_USER_AGENT` requise et jamais imprimée ; sortie 3, rien d'écrit, si le
jeu ne se lit pas), ou `--zip mesures/form345-2026q3.zip`.
