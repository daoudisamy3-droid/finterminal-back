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
