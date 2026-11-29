# Phase 0 de D78 — une somme d'edgartools servie comme un chiffre publié, puis comme « retraité »

Dette D78 (`docs/chantiers.md`) : sur EOG, `RevenueFromContractWithCustomerIncludingAssessedTax`,
la colonne 2021 est servie 19 669 M$ avec `restated.first_reported`
18 642 M$. Mesuré le 2026-11-29 à la SEC : ce concept n'a **aucun fait sans
dimension** dans les deux 10-K en cause ; la ligne non ventilée est la somme des
membres faite par edgartools, et la liste des membres change d'un dépôt à
l'autre. Le total publié (`us-gaap_Revenues`) reste 18 642 M$.

Protocole écrit et poussé **avant** la lecture (2026-11-29, pilote local,
réveil de 06:26 UTC).

## 1. Données

Les deux gels de D76, sans réseau : `etats-presentes-faits-brut.json` (13
titres) et `etats-presentes-faits-neuf-brut.json` (8 titres). Chaque dépôt y
porte, par ligne non ventilée, la valeur rendue par `get_statement` et les faits
sans dimension du même concept à la même période (`plain`). L'assemblage de
production est rejoué avec la règle de lecture du job (`keep_columns`, D76).

## 2. Classement d'une entrée `restated`

Chaque entrée compare la valeur servie (dépôt `origin`) au premier chiffre
(dépôt `first_reported_in`). Chacun des deux bouts est `plain` si un fait sans
dimension de son dépôt, même concept, même période, porte la valeur (écart
relatif ≤ 1e-9, classement de D76), `computed` sinon. Quatre classes :
`both_plain`, `served_computed`, `first_computed`, `both_computed`.

## 3. Règle candidate

- une valeur sans fait sans dimension dans son dépôt est dite **calculée**
  (`computed`) : c'est la somme que fait la bibliothèque, pas un chiffre publié ;
  elle reste servie, aucune valeur ne change ;
- `restated` ne se pose que si la valeur servie est publiée (`plain`), et la
  compare au plus ancien dépôt dont la valeur à cette période est publiée elle
  aussi. Une somme ne contredit jamais un chiffre publié, ni une autre somme.

## 4. Critères, fixés avant la lecture

- **K1 (la sonde se reproduit)** : EOG, compte de résultat,
  `us-gaap_RevenueFromContractWithCustomerIncludingAssessedTax`, colonne 2021 :
  l'entrée `restated` existe et sort `both_computed`.
- **K2 (compté, sans seuil)** : les entrées `restated` des 21 titres par classe,
  par titre.
- **K3 (la règle ne change aucune valeur)** : rejouée, elle laisse **toutes**
  les valeurs servies identiques ; la cellule de K1 perd `restated` et sort
  calculée ; `us-gaap_Revenues` d'EOG en 2021, si la ligne est servie, reste
  18 642 M$ sans `restated`. Une seule valeur changée fait tomber K3.
- **K4 (compté, listé)** : les entrées que la règle retire alors qu'un des deux
  bouts est publié (`served_computed`, `first_computed` sans dépôt publié plus
  ancien), et celles qu'elle fait apparaître ou dont elle change le premier
  chiffre. Chacune est lue avant la décision.
- **K5 (compté)** : les cellules servies calculées, par titre.

K1 et K3 passent → la règle va dans le job (`_rows` porte la liste des périodes
calculées) et dans l'assemblage, test d'abord ; le jeu de production se relit
une fois au passage suivant (`READ_RULE_SINCE`). K1 tombe → la cause est
ailleurs, rien n'est codé.

## 5. Lecture (2026-11-29, 06:45 UTC, `python -m scripts.measure_etats_presentes_somme`, code 0)

Sortie figée : `etats-presentes-somme.json`.

- **K1 passe** : l'entrée d'EOG 2021 sort `both_computed` (19 669 contre 18 642 M$).
- **K2** : **195** entrées `restated` sur 21 titres (le compte de D77) ;
  **193 `both_plain`**, 1 `both_computed` (EOG), 1 `served_computed` (XOM),
  0 `first_computed`.
- **K3 passe** : 0 valeur servie changée ; EOG 2021 perd `restated` ;
  `us-gaap_Revenues` d'EOG en 2021 est servi 18 642 M$, sans `restated`.
- **K4** : une entrée retirée avec un bout publié, aucune apparue, aucun premier
  chiffre changé. Relue dans le gel : XOM, `us-gaap_OtherLiabilitiesNoncurrent`
  au 2022-12-31, servi 24 071 M$ (10-K 2023, aucun fait sans dimension du
  concept dans ce dépôt ni les deux suivants) contre 21 733 M$ publiés par le
  10-K 2022. **24 071 = 21 733 + 2 338**, où 2 338 M$ est
  `us-gaap_DueToRelatedPartiesNoncurrent` (« Long-term obligations to equity
  companies »), ligne à part du bilan du 10-K 2022 et absente de celui de 2023.
  Le chiffre publié n'a pas changé : la bibliothèque a additionné deux lignes.
  Ce n'est pas un retraitement non plus.
- **K5** : cellules servies calculées — EOG 10, CRWD 2, RIO 5, XOM 4, PG 9,
  NEE 16, VZ 5, PLD 23 ; les 13 autres titres 0. Ce sont les « sommes
  d'edgartools » de G3 (D76) : elles restent servies, désormais nommées.

**Décision** : la règle va dans le job et l'assemblage. Les deux seules entrées
qu'elle retire étaient des sommes ; les 193 autres sont gardées telles quelles.
Ce que la règle ne fait pas : elle ne dit pas quelle ligne publiée porte le
total (le front affiche la somme marquée, à côté du total que l'état présente
déjà), et elle ne corrige pas les valeurs calculées de XOM 2023 à 2025 qui
mêlent deux lignes.
