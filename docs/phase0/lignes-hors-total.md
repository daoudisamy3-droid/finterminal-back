# D210-7 : dire combien de lignes de paie ne tombent pas sur le total publié

Critères écrits le 2026-12-17 vers 23:10 UTC, **avant** de lire les panels.
Rejouer : `python -m scripts.measure_lignes_hors_total --fetch` (SEC, chaîne de l'application), puis sans option.

## La question

`PODD` (suivie) publie pour Robert L. Huffines 14 443 $ de jetons et 149 306 $ d'actions, et un total de
149 306 $. Nous servons ces trois montants tels que publiés (D210-6), et rien ne dit au lecteur que la somme ne
tombe pas. Le même silence couvre une colonne que nous ne lisons pas (D208-4 : `PRK`, « Annual Incentive
Compensation ») : la ligne est sous son total, et rien ne le dit.

Les deux cas ne se distinguent pas sans relire le document. Le compte ne dit donc **pas qui se trompe** :
il dit combien de lignes servies ont des cases qui ne font pas leur total.

## La règle mesurée

- Une ligne est **hors total** quand elle porte un total publié et que la somme de ses cases servies
  (`equity_awards` comprise) s'en écarte de plus de **2 $ de l'unité publiée** — 2 $, ou 2 000 $ pour un
  tableau publié en milliers. C'est la tolérance de D210-5, D210-6 et `add_unsettled_awards`.
- Sans total publié, la ligne n'est pas comptée : rien à quoi la comparer.
- Le compte est servi par tableau, dirigeants et administrateurs, sur les lignes servies.

## Panels (fixés avant lecture)

- `admin_total_faux` : les douze émetteurs dont D210-6 a relu le total d'administrateur faux dans le document
  (`PODD`, `AMN`, `RPRX`, `AR`, `BLK`, `MRSH`, `SO`, `WOLF`, `FLZH`, `LQDT`, `MDT`, `SDOT`).
- `admin_repares` : les dix que D210-6 a remis sur leur total (`SCHW`, `MSEX`, `CRH`, `EPAC`, `GEF`, `CTGO`,
  `REPX`, `GETY`, `SOTK`, `MGNI`).
- `dirigeants_sous_total` : les quatorze de D208-4 (`PRK`, `KLC`, `GRML`, `FEMY`, `ARCT`, `NAII`, `IMUX`, `OIS`,
  `QURE`, `CPTP`, `RGR`, `WOR`, `ALLO`, `POCI`).
- `suivis` : portefeuille et watchlist, émetteurs américains (`EOG`, `CRWD`, `BSX`, `ADBE`, `NAVN`, `RS`, `MPWR`).
- `juste` : une sur trois du panel `juste` de D210-6 (25 sociétés), administrateurs tous sur leur total alors.

## Critères

- **C0** : `PODD` compte **une** ligne d'administrateur hors total, Huffines, et **aucune** de dirigeant
  (Chadwick 2024 s'écarte de 1 $, dans la tolérance).
- **C1** : chacun des douze de `admin_total_faux` compte au moins une ligne d'administrateur hors total.
- **C2** : chacun des quatorze de `dirigeants_sous_total` compte au moins une ligne de dirigeant hors total,
  sinon la ligne de D208-4 qui le nomme est dite réglée ou mal relevée, titre par titre.
- **C3** : `admin_repares` et `juste` : aucune ligne d'administrateur hors total ; chaque exception est nommée
  et sa cause lue.
- **C4** : la tolérance tient : moins d'une ligne sur cent avec un total tombe entre 2 et 10 unités publiées.
  Au-delà, la tolérance n'est pas élargie sans un panel de plus.
- **C5** : aucun montant servi ne change (le compte s'ajoute au payload, il ne le récrit pas).
- **Refus** : une ligne comptée hors total alors que ses cases font son total.

## Résultats (lus à la SEC le 2026-12-17 vers 23:15 UTC, 68 circulaires, aucune en erreur)

| Panel | Sociétés | Dirigeants hors total | Administrateurs hors total |
|---|---|---|---|
| `admin_total_faux` | 12 | 3 sur 142 | **35 sur 132** |
| `admin_repares` | 10 | 1 sur 106 | 0 sur 82 |
| `dirigeants_sous_total` | 14 | **79 sur 130** | 14 sur 83 |
| `suivis` | 7 | 0 sur 86 | 0 sur 60 |
| `juste` | 25 | 1 sur 276 | 0 sur 206 |

| Critère | Mesure | Verdict |
|---|---|---|
| C0 | `PODD` : 1 administrateur sur 9 (Huffines, 14 443 $ de trop), 0 dirigeant sur 17 | tenu |
| C1 | les douze comptent de 1 (`PODD`, `AR`, `BLK`…) à 12 lignes (`SDOT`) | tenu |
| C2 | treize sur quatorze ; `ARCT` : 0 dirigeant, mais ses **sept** administrateurs n'ont que leur total servi — D208-4 l'avait rangé chez les dirigeants | tenu, `ARCT` mal relevé |
| C3 | 0 administrateur hors total dans `admin_repares` et `juste` | tenu |
| C4 | **0** ligne entre 2 et 10 unités sur 1 287 lignes portant un total | tenu |
| C5 | le compte s'ajoute aux deux blocs ; le test le vérifie sur les lignes servies | tenu |
| Refus | le gel, recompté par le code de l'application : 0 tableau sur 136 où les deux comptes diffèrent | non déclenché |

Hors des lignes attendues, trois dirigeants hors total chez des sociétés justes, cause non cherchée : `WAB`
(Schweitzer 2023, 33 047 $ sous le total), `GETY` (Gandert 2025, 270 $ au-dessus), `AMN` (Laughlin 2025,
10 500 $ au-dessus ; Scott 2024, 30 $). Et des colonnes d'administrateurs tues que la file ne nommait pas :
`ARCT` (total seul, sept sur sept), `FEMY` (12 813 $ manquent à chacun des quatre), `NAII` (78 320 $ à chacun
des trois). `AMN` : les huit administrateurs comptent 1 000 $ de trop, l'« autre rémunération » publiée hors
du total.

## Limites

- Le compte ne dit pas qui se trompe : `PODD` (total publié faux) et `PRK` (colonne non lue) se ressemblent.
- Une ligne sans total publié n'est pas comptée.
- Les montants restent ceux du tableau publié ; aucun n'est corrigé ni marqué un par un.
