# D171 — la rémunération du dirigeant dans l'onglet Gouvernance

Sonde : `python -m scripts.measure_remuneration_dirigeant --fetch` (lit la SEC,
fige `remuneration-dirigeant-brut.json`), puis sans option (relit le gel).

## 1. Ce qui est relevé, et la cause supposée

`ticker_governance("PODD")`, 2026-12-14 : `peo_total_comp` et
`peo_actually_paid_comp` à `0` sur cinq exercices ; `ceo_compensation` 94 703.

Lu dans edgartools (`proxy/core.py`, `_get_concept_series`) : les faits d'un
concept sont triés par fin de période puis **`drop_duplicates(period_end)`**,
sans regarder les dimensions. Quand la circulaire balise plusieurs dirigeants
(axe `ecd_IndividualAxis`), un seul fait survit par exercice, celui que l'ordre
du tableau met devant. Hypothèse à vérifier : le tableau de `PODD` porte un
« — » balisé `0` pour chaque dirigeant qui n'était pas en poste. Si elle tient,
le défaut ne se limite pas aux zéros : avec deux dirigeants la même année, un
montant est servi au hasard pour l'autre.

## 2. Panel, fixé avant lecture

- Les titres américains détenus, suivis ou déjà détenus : `EOG`, `TMDX`, `TTAN`,
  `CRWD`, `BSX`, `ADBE`, `PODD`, `NAVN`, `RS`, `MPWR`.
- Les **40 premières sociétés** de `company_tickers.json` de la SEC, dans
  l'ordre du fichier, un CIK compté une fois. Une société sans DEF 14A reste une
  ligne nommée.

## 3. Règle candidate R, écrite avant lecture

Pour un exercice et un concept (`ecd:PeoTotalCompAmt`,
`ecd:PeoActuallyPaidCompAmt`), les faits dédoublonnés sur (dimensions, valeur) :

1. aucun fait : `null` ;
2. une seule personne balisée (ou aucune dimension), une seule valeur : cette
   valeur, **`0` compris** (un dirigeant à 0 $ est un fait) ;
3. plusieurs personnes, **une seule non nulle** : cette valeur ; les `0` des
   autres sont le « — » de ceux qui n'étaient pas en poste ;
4. plusieurs personnes non nulles : `null`, raison `several_peos`, et les
   montants servis par personne, jamais additionnés ni choisis ;
5. plusieurs personnes toutes à `0`, ou deux valeurs pour la même personne :
   `null`, raison `ambiguous_peo`.

Pour `ceo_compensation` (lu dans le texte) : servi s'il est à 1 % près l'un des
totaux non nuls du dernier exercice ; `null` (`ceo_comp_mismatch`) sinon. Sans
aucun total non nul, on relaie comme aujourd'hui, **sauf** si la mesure en trouve
un faux (C4).

## 4. Critères

- **C0** (contrôle) : la sonde retrouve sur `PODD` les cinq `0` et 94 703. Sinon
  elle ne mesure pas ce que la route sert, et on s'arrête.
- **C1** (cause) : sur chaque exercice servi à `0` aujourd'hui, au moins un autre
  fait du même concept et de la même période est non nul et porte une personne.
  Un `0` qui n'a pas d'autre fait n'est pas ce défaut.
- **C2** (pas de régression) : sur les exercices à une seule personne, R rend
  exactement la valeur servie aujourd'hui : 100 %.
- **C3** (justesse) : chaque exercice où R rend une valeur **différente** de celle
  d'aujourd'hui est recoupé au tableau des rémunérations lu dans la page
  (`summary_compensation_table`, 1 %) quand ce tableau porte l'exercice :
  **aucune contradiction**. Un désaccord se lit à la main dans la circulaire.
- **C4** : liste des `ceo_compensation` servis sans aucun second témoin, chacun
  relu dans son passage. Un seul faux, et le champ sans témoin sort à `null`
  (`ceo_comp_unverified`).

C0 à C3 tenus : la règle va dans `app/`. C3 échoué : les exercices à plusieurs
personnes sortent tous à `null`.
