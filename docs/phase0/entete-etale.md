# D191 : l'en-tête étalé sur plusieurs lignes

Écrit le 2026-12-14, **avant** la lecture du panel (seul `EOG` a été lu).

## Constat

`EOG` (détenu) sert `executive_compensation.rows: []` et
`director_compensation.rows: []`. Les deux tableaux sont publiés, mais leur
en-tête occupe cinq ou six lignes (« Fees / Earned / or Paid in / Cash /
($)(a) ») : edgartools ne cherche l'en-tête que dans les trois ou quatre
premières, et D188 aussi.

## Règle R

1. Elle ne joue **que** quand la lecture d'aujourd'hui ne rend **aucune ligne**.
2. Candidats : les dix tableaux qui suivent un passage-titre. Dirigeants : le
   titre de D188. Administrateurs : les passages qu'edgartools reconnaît déjà,
   mais tous, pas seulement le premier.
3. L'en-tête est fait de **toutes les lignes avant la première ligne de données**
   (dirigeants : une année seule et un montant ; administrateurs : un montant), au
   plus huit ; elles sont empilées colonne par colonne.
4. L'en-tête empilé doit porter, pour les dirigeants, « year », « salary »,
   « total » et « name » ou « principal » ; pour les administrateurs, « name » ou
   « director », « fees » ou « retainer », « total », et jamais « salary ».
5. Le tableau n'est servi que si **chaque** ligne lue a un total et que la somme
   de ses composantes le redonne à 2 $ près, et si une ligne au moins a deux
   composantes non nulles. Le premier candidat qui tient est servi ; sinon rien,
   comme aujourd'hui.

## Panel

Toutes les sociétés des gels de `docs/phase0/` dont le tableau des dirigeants ou
celui des administrateurs n'est pas trouvé, ou est trouvé sans ligne lue, plus
`EOG`.

## Critères (fixés avant lecture)

- **C0** : `EOG` rend onze lignes de dirigeants (Yacob 2025 = 17 576 636 $, égal
  à `peo_total_comp`) et dix administrateurs (Clark = 424 891 $).
- **C1** : aucune société servie aujourd'hui ne change (par construction ; tenu
  par un test).
- **C2** : au moins 95 % des sociétés retrouvées côté dirigeants qui balisent
  `peo_total_comp` portent ce total au dernier exercice (tolérance 1 %) ; chaque
  écart est relu, et aucun ne vient d'un mauvais tableau.
- **C3** : au plus 2 % des noms servis ne sont pas ceux d'une personne, dans
  chaque famille ; chaque cas est nommé.
- **C4** : aucune ligne nommée du tableau, avec un montant, n'est perdue sans être
  comptée ; au plus 2 % des lignes, chaque cas nommé.
- **C5** : côté administrateurs, aucun second témoin balisé n'existe. Vingt
  tableaux tirés par ordre alphabétique sont relus à l'œil : aucun ne doit être
  autre chose que la paie annuelle des administrateurs.

## Durcissement (écrit après la première lecture, avant le panel neuf)

La première lecture (651 sociétés, règle R telle qu'écrite) tenait les critères,
et sa relecture a montré des défauts qu'ils toléraient :

- `RDN` et `CEG` : le nom du premier dirigeant, seul sur sa ligne, était empilé
  avec l'en-tête ; `RDN` perdait la paie de son directeur général, `CEG` la
  servait sous « President and Chief Executive Officer » ;
- `MCHP`, `MRVI`, `CRUS` : une ligne payée manquait sans que rien ne le dise.

R devient donc : (3 bis) l'en-tête finit à la **dernière ligne de trois intitulés**
avant les données ; (5 bis) le tableau est **refusé** si une ligne portant deux
montants n'est pas servie, ou si un « nom » servi commence comme un intitulé.

Jugée sur un **panel neuf** `H` (rangs 2 401 à 2 700 de la liste de la SEC, jamais
lus), avec les mêmes critères C2 et C3 ; C4 devient vrai par construction.

## Résultats (2026-12-14, `scripts/measure_entete_etale.py`)

| | panel vu (651) | panel neuf `H` (300) |
|---|---|---|
| sans dirigeants aujourd'hui, retrouvées | **125** sur 416 (1 659 lignes) | **13** sur 67 (170 lignes) |
| sans administrateurs aujourd'hui, retrouvées | **175** sur 398 (1 520 lignes) | **24** sur 86 (188 lignes) |
| C2 : total du dirigeant balisé retrouvé | 119 sur 121 | 12 sur 12 |
| C3 : noms qui ne sont pas une personne | 0 | 0 |

- **C0 passe** : `EOG` rend onze lignes de dirigeants (Yacob 2025 = 17 576 636 $)
  et **neuf** administrateurs. Le « dix » du critère était une erreur de compte de
  ma part : le tableau publié en porte neuf, tous lus.
- **C1 passe** : par construction, et `test_a_table_already_read_is_never_read_again`.
- **C2 passe**. Les deux écarts viennent du document, pas du tableau : `DCOM`
  (4 108 525 $ publiés, somme juste, 4 172 480 $ balisés) et `PRVA`
  (10 472 698 $ contre 9 241 448 $).
- **C3 passe** : `MDU` ne publie que des noms de famille. Restes **collés** à un
  nom juste, versés à D194 : `WERN` (trois dirigeants), `MRVI`, `HE`, `GEO`.
- **C5 passe** : les 20 premiers tableaux du panel vu et les 24 du panel neuf,
  relus par leur en-tête et leurs premières lignes, sont tous la paie annuelle
  des administrateurs.
- Le coût ne se paie que sur un tableau vide : 3,6 s au pire, trois lectures en
  parallèle sur le poste ; 0,2 s sur `EOG`.

Parmi les titres suivis, `ADBE` retrouve ses onze administrateurs.

## Ce qui reste

`RDN`, `MCHP`, `CRUS` et les autres tableaux refusés restent vides : ligne D192,
où `TTAN` (**détenu**, aucun dirigeant servi) passe en premier.
