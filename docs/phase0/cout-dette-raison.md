# D233 — « aucune dette publiée » dit d'une société qui en publie

Sonde : `python -m scripts.measure_cout_dette_raison --archive mesures/companyfacts.zip`
(hors réseau, l'archive SEC seule, passée par le code servi). Résultats figés :
`docs/phase0/cout-dette-raison.json`.

## Le défaut

Relevé le 2026-12-20 pendant F151 : `ticker_cost_of_capital("NAVN")` (suivie)
publie 124,8 M$ de dette à long terme, et le coût de la dette sort
`debt_not_reported` parce que la seule part courante manque.
`_cost_of_debt_one_year` (`app/services/dcf.py`) rend `REASON_NO_DEBT` dès que
`total_debt` est `null` aux deux bouts, **quelle que soit la jambe qui manque** ;
le bloc « dette au bilan » du même payload, lui, nomme déjà le poste absent
(`current_debt_reason`).

## Règle essayée (écrite avant la lecture)

Quand `total_debt` est `null` aux deux bouts :

- aucune des deux jambes publiée, à aucun des deux bouts → `debt_not_reported`
  inchangé (c'est vrai : rien n'est publié) ;
- au moins une jambe publiée → la raison de `total_debt` (`current_debt_not_reported`,
  `current_debt_components_without_total` ou `long_term_debt_not_reported`),
  qui nomme le poste absent. Le taux, lui, reste `null` : on ne devine pas une
  jambe.

## Critères (fixés avant la lecture)

- **C1** : `NAVN` (CIK 1639723) sort `current_debt_not_reported` avec la règle,
  `debt_not_reported` sans.
- **C2** : aucun `value` ne change (la règle ne touche que `reason`) : nombre de
  sociétés dont le taux diffère entre l'ancien et le nouveau code = **0**.
- **C3** : toute société qui garde `debt_not_reported` n'a **aucune** jambe
  publiée aux deux bouts : compte des exceptions = **0**.
- Le compte des déposants touchés (jambe publiée, raison jusqu'ici fausse) est
  rendu tel quel : il n'a pas de seuil, il dit l'ampleur.

## Résultats

Lu le 2026-12-20 à 09:44 UTC sur l'archive du 23/11 : 5 911 émetteurs de la
population (classés, exercice 2024 ou plus), 871 s.

| | émetteurs |
|---|---|
| coût de la dette vide faute de dette connue aux deux bouts | **1 728** |
| dont **aucune** jambe publiée (`debt_not_reported`, juste) | 887 (51,3 %) |
| dont **une jambe publiée** : raison jusqu'ici fausse | **841 (48,7 %)** |

Les 841 se répartissent ainsi : `current_debt_not_reported` 423 (long terme
publié, courante absente — le cas de `NAVN`), `current_debt_components_without_total`
230, `long_term_debt_not_reported` 188.

- **C1 passe** : `NAVN` (exercice 2026, long terme 124,8 M$ au dernier bout, 617,9 M$
  à l'ouverture, aucune dette courante) sort `current_debt_not_reported`.
- **C2** : la règle ne touche que `reason` d'un terme déjà `null` ; le test
  `test_an_empty_cost_of_debt_names_the_missing_leg_when_the_other_is_published`
  vérifie que `value` reste `null` dans les cinq cas, et les 130 tests de
  `test_dcf.py` passent.
- **C3 passe** : 0 société garde `debt_not_reported` avec une jambe publiée.

Décision : la règle est retenue. Une société sur deux dont le coût de la dette
disait « aucune dette publiée » en publiait une partie.
