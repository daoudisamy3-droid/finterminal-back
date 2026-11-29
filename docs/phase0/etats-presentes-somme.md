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
