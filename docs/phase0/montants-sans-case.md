# D208-4 : un montant publié que nous ne rangeons pas est servi sous l'intitulé de l'émetteur (WOR, PRK, KLC)

Causes, règles et critères écrits le 2026-12-19, **avant** d'écrire le code et de lire les panels neufs.
Rejouer : `python -m scripts.measure_montants_sans_case`.

## Constat

Circulaires relues à la SEC. La ligne imprimée tombe juste ; nous servons le total sans l'une de ses parts, à `null` :

| Titre | Intitulé publié que nous ne rangeons pas | Exemple |
|---|---|---|
| `WOR` | « Annual Incentive Bonus » et « Performance Award », sous « Non-Equity Incentive Plan Compensation » | Hayek 2026 : 1 468 800 et 309 900 |
| `PRK` | « Annual Incentive Compensation » (prime ou intéressement ?) | Trautman 2025 : 758 000 |
| `KLC` | « Bonus Awards » (numéraire ou actions ?) | Wyatt 2024 : 1 451 646 |
| `NAII` | « Deferred Cash Awards » | LeDoux 2026 : 145 800 |
| `IMUX` | « Stock Appreciation Rights », à côté des options | Vitt 2025 : 133 300 |
| `QURE` | « Medicare benefits » | Kapusta 2025 : 29 571 |
| `CPTP` | « Medical Reimbursement Plan » | Eder 2024 : 113 591 |
| `GRML`, `FEMY` | « Awards » seul | Sinkule 2024 : 1 174 900 |
| `ALLO` | « RSU awards » et « PSU awards » | Chang 2025 : 1 071 218 et 1 338 319 |
| `RGR`, `OIS` | « Profit Sharing » ; « Long-Term Incentive Cash Awards » | à lire |

La file disait qu'`ALLO` additionnait mal : c'est vrai de deux lignes (2025, Roberts et Parker), pas des deux autres.

Une règle par intitulé trancherait à la place de l'émetteur, et le prochain intitulé resterait vide.

## Règle

Une lecture À CÔTÉ, après toute la chaîne : aucun montant déjà servi ne peut changer. Pour une ligne sous son total
(`equity_awards` comprise), le tableau qui porte ce total et cet exercice est relu :

- chaque montant imprimé va à l'intitulé de sa case ou, à défaut, de son rang ;
- chaque montant déjà servi doit s'y retrouver, sous un intitulé de sa donnée, seul ou somme de ses colonnes (`RGR`,
  ajouté après lecture des témoins et avant les panels) ;
- les montants restants, additionnés, font l'écart au total, à 2 unités publiées près.

Alors seulement `unclassified` porte ces montants, chacun sous son intitulé publié. Sinon `null` : on ne sait pas.
`rows_off_total` ne change pas : l'écran en tire un avertissement, qui disparaîtrait avant que les montants s'y affichent.

## Critères (fixés avant lecture)

- **C0** : les montants du tableau ci-dessus sont servis ; `WOR`, `PRK` et `KLC` n'ont plus de ligne hors total
  inexpliquée.
- **C1** : aucun champ déjà servi ne change, sur les témoins, les gels et les panels.
- **C2** : panel neuf, toutes les sociétés des panels figés de D203-21, D203-23 et D203-24 qui ont une ligne de dirigeant
  sous son total, relues à la SEC, et une sur cinq (120) des 600 circulaires de D203-23, lues en entier. Chaque
  société complétée est relue contre son tableau : bon intitulé, bonne personne, bon exercice. Aucune exigence sur le nombre de gains, mais il est dit.
- **C3** : une ligne que l'émetteur additionne mal (`OPK`, `FOCL`) reste à `null`.
- **C4** : la lecture ajoute moins d'une seconde par circulaire.
- **Refus** : un seul montant servi sous un intitulé qui n'est pas le sien. Aucune règle retouchée après lecture sans
  un panel de plus.

## Résultats (2026-12-19)

156 circulaires lues à la SEC (14 témoins, 142 neuves), aucune en erreur, et 2 653 grilles gelées. Règle non retouchée après
la lecture des panels.

| Critère | Résultat |
|---|---|
| C0 | tenu : les douze sociétés du constat ; `WOR` 13 lignes, `PRK` 9, `KLC` 4, `RGR` 15 expliquées, `ALLO` 2 sur 4 |
| C1 | tenu : aucun champ servi ne change, ni en direct ni sur le gel |
| C2 | tenu : quatre sociétés neuves complétées (South Dakota Soybean Processors 13 lignes, `LIFD` 8, iPower 2, `ESCA` 1), relues et justes. Sur le gel, 23 sociétés et 119 lignes sur 435 |
| C3 | tenu, mais pas par les témoins choisis : `OPK` et `FOCL` n'ont aucune ligne sous leur total. Ce sont `ALOY`, `NPWR`, `SNTI`, `MUX`, relues, qui additionnent mal et restent à `null` |
| C4 | tenu : 0,07 s au plus (`RGR`) |

## Limites

- **Un intitulé courant laissé dans `unclassified`** : `NVTS`, `BKYI`, `POCI` (« Stock Awards ») et `ENBP` (« All Other
  Compensation ») ont une colonne reconnue dont la case reste vide, vérifié en direct. Le montant est servi et
  nommé, pas rangé. La remplir change la règle, donc demande un panel de plus : D208-6.
- `WOR` : l'intitulé commun « Non-Equity Incentive Plan Compensation » ne précède que la première de ses deux colonnes.
- Un intitulé est servi tel quel, même s'il dit peu seul : « Restricted » (`PARK`), « Director » (`AEON`).
- Refusés bien que la ligne tombe juste : `AIRT` (en-tête sur deux étages mal aligné), `FF` (la colonne des noms dit
  « Person »), `FIZZ` (deux totaux).
- Dirigeants seulement ; les administrateurs sont à D210-8.

## Correction D208-4b (2026-12-19)

Les résultats ci-dessus étaient ceux de la fonction, pas de la route : celle-ci passe des décimaux, et « 2,977,449.0 »
n'est imprimé nulle part. `unclassified` était donc `null` pour tous les titres. Le total est maintenant cherché tel
qu'imprimé. Rejouer sur la vraie route : `python -m scripts.measure_montants_sans_case_route PRK WOR ALLO`.

Les quatorze témoins, `ESCA` et `LIFD` relus ainsi donnent les mêmes lignes, intitulés et montants que le gel : 82
lignes servies, aucune chez `OPK` ni `FOCL`. South Dakota Soybean Processors et iPower n'ont pas été relus par la route.
