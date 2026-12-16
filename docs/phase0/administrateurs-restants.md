# D210-2 : les administrateurs publiés, trouvés, et encore refusés

Causes et règles tirées du panel de travail le 2026-12-16 ; critères écrits le même jour,
règles figées, **avant** de lire le panel neuf.
Rejouer : `python -m scripts.measure_administrateurs_restants`.

## Constat

D210 laisse 268 circulaires sans administrateurs sur ses deux panels. Le dénombrement demandé
par la dette : 217 n'ont aucun tableau d'honoraires (fonds, sociétés sans activité), une est
illisible, **50 en portent un**, y compris des tableaux qui ne sont pas la paie (bilans, barèmes).
Les sept sociétés nommées par la dette ne sont pas le gros du défaut :

| cause | titres |
|---|---|
| rien n'est écrit au-dessus des noms | `BRT`, `CGBD`, `CXW`, `EWSB`, `FBLA`, `FDSB`, `MFBI`, `RBKB`, `TCBS`, `TKO`, `VWFB` |
| les honoraires tiennent en plusieurs colonnes, avec ou sans leur total | `PG`, `PPG`, `RMNI`, `FRT`, `AQB` |
| la fonction ou le grade est écrit avec le nom | `KRMN`, `IMAX`, `XPL`, `ACM`, `CGBD`, `MSGM` |
| cases fusionnées sur plusieurs lignes (`rowspan`), ignorées : l'intitulé ou le nom glisse | `PG`, `THO` |
| en-tête de plus de huit lignes, ou abîmé, ou mots dans un autre ordre | `RBCAA`, `GECC`, `COSM` |
| appel de note collé au montant, attributions en parts | `BHM` |
| honoraires en actions, « Total Fees » pour seul total | `RGCO` |

## Règles

Elles ne jouent qu'en **dernier**, quand toutes les lectures, D210 comprise, ne rendent
**aucun** administrateur.

- **R1** : les cases fusionnées dans les deux sens sont respectées ; l'intitulé d'un groupe
  s'ajoute à celui de chaque colonne qu'il coiffe.
- **R2** : la colonne du premier texte de la première ligne payée est celle des noms. Elle peut
  n'avoir aucun intitulé ; si elle en a un, il dit « name », « director » ou « trustee ».
- **R3** : les colonnes d'honoraires en numéraire sont lues par leur total publié, sinon par leur
  somme. « Paid in Shares » est une attribution d'actions.
- **R4** : rien n'est lu après le premier total (actions détenues, autres fonds du groupe).
- **R5** : la fonction qui suit le nom et le grade « General » sont ôtés.
- **R6** : D210 tient toujours : le tableau est servi **entier ou pas du tout**, chaque ligne
  retombe sur son total. En plus, aucun nom n'est répété, et aucun ne porte un mot de barème
  (« committee », « retainer », « fund »…).

### Complétées après le premier panel neuf

Le premier panel neuf (194 circulaires, 13 tableaux de paie d'administrateurs) rend 6 tableaux,
tous justes à la relecture, mais **6 sur 13 manque C6**. Trois refus ont une cause lisible ; les
quatre autres (`GNLX`, `PAVM`, `SCNX`, `TAOX`) publient un total qui ne tombe pas sur ses cases.

- **R7** : « FEESEARNEDOR PAIDIN CASH », mots collés (`FDX`), est une colonne d'honoraires ;
  « Common Share and Unit Awards » (`KRG`) une colonne d'actions.
- **R8** : un tableau entier seulement avec ses « Equity Awards » (`KSS`, `FA`, `VIRT`, `ERII`)
  est servi ; D208-2 les rend à part (`equity_awards`), sans trancher entre actions et options.
  La lecture servie doit porter les mêmes totaux que celle qui les compte : `VIRT` sortait
  d'abord sans total, ses montants étant deux cases à droite de leur intitulé. Chaque montant
  est donc rangé dans le bloc de sa colonne.

Ces règles sont jugées sur un **second panel neuf** (rangs `[3::6]`), figé avec la chaîne
d'avant le lot, par les mêmes critères, écrits ici avant de le lire.

## Critères

Sur le panel de travail (`vu`), puis sur un **panel neuf** (rangs `[2::6]` des titres gelés sans
grille, moins ceux que D210 a lus), figé avec la chaîne d'avant le lot et jamais lu.

- **C0** : `PG` sert quatorze administrateurs, Amy L. Chang à 140 000 $ d'honoraires, 220 000 $
  d'actions et 360 000 $ au total.
- **C1** : aucun titre déjà servi ne change.
- **C2** : tout montant servi est écrit sur la ligne publiée de la même personne ; des honoraires
  sommés le sont de cases de cette ligne.
- **C3** : chaque tableau gagné du panel neuf est relu contre sa grille : c'est la paie des
  administrateurs, chaque montant est sous son intitulé, chaque nom est une personne.
- **C4** : aucune ligne payée ne manque.
- **C5** : la lecture la plus lente ajoute moins de 3 s (plafond de 18 s de la route).
- **C6** : au moins la moitié des tableaux de paie d'administrateurs du panel neuf, comptés à la
  main, sortent enfin ; en dessous, c'est dit.
- **Refus** : un montant mal rangé, une personne qui n'est pas administrateur, ou un tableau qui
  n'est pas celui de leur paie. Aucune règle n'est retouchée après lecture du panel neuf sans un
  panel de plus (rangs `[3::6]`).

## Résultats (`scripts/measure_administrateurs_restants.py`, 2026-12-16)

| | panel de travail | premier panel neuf | second panel neuf |
|---|---|---|---|
| circulaires lues (aucun administrateur avant le lot, ou déjà servies) | 268 | 194 | 188 |
| avec un tableau qui parle d'honoraires | 50 | 13 | 19 |
| tableaux gagnés | 31 | 6, puis 9 avec R7 et R8 | 12, puis 11 avec la garde |
| montants hors de la ligne de la personne | 0 | 0 | 0 |
| lignes payées manquantes | 0 | 0 | 0 |

- **C0 tenu**, sur la circulaire entière relue en direct : `PG` sert quatorze administrateurs,
  Amy L. Chang à 140 000 $, 220 000 $ et 360 000 $. `FDX` en sert dix, `PPG` onze, `TKO` huit.
- **C1 tenu** : les règles ne jouent que quand rien n'est servi. Vérifié en direct, avant et
  après, sur `TMDX`, `PODD`, `EOG`, `CRWD`, `MSFT`, `KO`, `WU` et `EPD` : identiques.
- **C2 et C4 tenus** sur les trois panels. Les sommes d'honoraires (`PPG`, `FRT`, `AMP`, `CAL`) et
  d'actions (`FDX`) sont faites de cases de la même ligne, sous le même groupe d'intitulés.
- **C3 : un refus au second panel neuf.** `NESR` publie des « Waived Fees Earned » : Yousef
  Al Nowais a renoncé à 50 000 $ d'honoraires et 68 900 $ d'actions, que le total compte, et
  nous les aurions servis comme touchés. Garde ajoutée **après** cette lecture : un en-tête
  qui dit « waived », « forgone » ou « declined » fait refuser le tableau. Elle ne peut que
  retirer, elle n'a donc pas été rejugée sur un panel de plus. Les onze autres tableaux sont
  justes : intitulés, noms et montants relus.
- **C5 tenu** : 0,15 s de plus au pire (`KSS`) ; 1,0 s pour la plus longue, `CITR`, comme avant.
- **C6 manqué puis tenu** : 6 sur 13 (46 %) au premier panel neuf ; 11 sur 18 (61 %) au second,
  garde comprise (`WTG` n'est pas un tableau de paie).

## Limites

- Le second panel neuf n'a servi qu'à juger : aucun refus n'y a été corrigé. Ceux dont la cause
  est lisible sont laissés à D210-3 : deux notes derrière un nom (`RHEP`, « (1) (4) »),
  « Non-qualified » avec un tiret (`BCTF`), « Totals » (`LUCD`), noms de famille seuls (`SYF`,
  `SR`), notes collées au montant (`FG`, « 89,0003 » ; `BFST`, « 25,024² »), et `PRKA`.
- Refusés à raison, le total publié ne tombant pas sur ses cases : `BIRD`, `NVTS`, `GNLX`,
  `SCNX`, `TAOX`, `IRT`, et `UE`, `PTN`, `PAVM` (« 124.995 » écrit pour 124 995). `NNE` publie
  plusieurs exercices par personne, `NMFC` une ligne fausse.
- Chez `CAL`, des honoraires versés en actions sont sous « Fees Earned or Paid in Cash » : c'est
  l'intitulé de la société, il est gardé.
- Un administrateur sans aucun montant n'est pas servi (`TKO`, Dwayne Johnson), comme avant.
- La dette disait « deux noms dans l'en-tête » pour `PRKA` : c'était faux, l'en-tête est normal.

## D210-3 — les causes mesurées, avant le correctif (2026-12-16)

Les huit refus que D210-2 a laissés sont relus un par un dans les gels. Trois ne disaient pas
ce que la dette annonçait, et `PRKA` n'avait pas de cause du tout : la voici.

| symbole | ce qui refuse, mesuré |
|---|---|
| `RHEP` | deux appels de note derrière le nom, « C. Christian Winkle (1) (4) » : edgartools laisse tomber la LIGNE ENTIÈRE. Six payées pour sept publiées, donc tableau refusé. Avec un seul appel, les sept sont servies |
| `BCTF` | « Non-qualified deferred compensation earnings » n'est pas classé : le motif du fournisseur s'écrit `nonqualified\s*deferred`, SANS tiret. Les 3 105 $ de Randal Rabon manquent, son total ne tombe plus |
| `FG` | « 89,0003 » et « —3 » : le chiffre de note est collé au montant, donc la case n'est plus un montant et les honoraires manquent sur trois lignes |
| `BFST` | « 25,024² » : même défaut en exposant. Treize lignes sur dix-huit sont hors total, de 25 024 $ chaque fois |
| `LUCD` | « Totals » : `\btotal\b` ne le voit pas, aucune colonne n'est le total, la grille n'est pas bâtie |
| `SYF`, `SR` | des noms de famille seuls (« Aguirre », « Borer ») : la garde exige deux mots, parce qu'un intitulé en porte un seul. Autre famille, laissée à part |
| `PRKA` | chaque administrateur a une ligne de suite qui ne porte que « $ — », et Matthew Hansen n'a pas de total. Trois payées pour deux publiées. Autre famille, laissée à part |

### Critères, posés AVANT la lecture du panel neuf

- **C0** — un tableau gagné est servi ENTIER, relu sur la circulaire en direct et non sur le gel.
- **C1** — les règles ne jouent que quand rien n'est servi : les circulaires déjà servies ne bougent
  pas d'un montant.
- **C2** — aucun montant lu hors de la ligne de la personne.
- **C3** — aucun montant que la société n'attribue pas à la personne (garde « waived »).
- **C4** — aucune ligne payée perdue.
- **C5** — pas plus d'une seconde de lecture en plus au pire.
- **C6** — la part des tableaux d'honoraires gagnés monte sur un panel neuf (rangs `[4::6]`).

Deux critères propres à ce lot, parce que c'est là qu'un correctif peut fabriquer un faux chiffre :

- **C7** — une note collée à un montant n'est retirée que si elle ne peut pas être un chiffre du
  montant : au-delà d'un groupe de trois complet (« 89,0003 » donne 89 000, « 1 234 » reste 1 234),
  derrière un tiret (« —3 »), ou en exposant (« 25,024² »). Un montant sans virgule n'est jamais
  raccourci.
- **C8** — retirer les appels de note du nom ne change pas le nom servi : `read` les retirait déjà
  en sortie. Le gain est que le fournisseur ne jette plus la ligne.

### Résultats du correctif (2026-12-16)

| | panel de travail | 1er neuf | 2e neuf | **3e neuf (rang 4)** | **4e neuf (rang 5)** |
|---|---|---|---|---|---|
| circulaires lues | 268 | 194 | 188 | **184** | **178** |
| avec un tableau qui parle d'honoraires | 50 | 13 | 19 | **4** | **7** |
| tableaux gagnés | 31 → **32** | 9 | 11 → **15** | **0** | **1** |
| montants hors de la ligne de la personne | 0 | 0 | 0 | **0** | **0** |
| lignes payées manquantes | 0 | 0 | 0 | **0** | **0** |

**Cinq tableaux gagnés, un par cause** : `BFST` (panel de travail), `RHEP`, `BCTF`, `FG` et `LUCD`
(2e panel neuf). Quarante-quatre administrateurs servis, chacun tombant sur son total publié —
Rabon 36 000 + 3 105 + 1 056 = 40 161, Calkins 32 994 + 25 024 = 58 018, Palumbo
21 087 + 139 750 = 160 837.

- **C0 tenu**, sur les circulaires relues EN DIRECT et non sur les gels : 0 → 7 (`RHEP`), 0 → 6
  (`BCTF`), 0 → 6 (`FG`), 0 → 7 (`LUCD`), 0 → 18 (`BFST`).
- **C1 tenu** : `PG`, `FDX`, `PPG`, `TKO`, `EOG`, `CRWD`, `MSFT`, `KO`, `WU` et `EPD` relus en
  direct avant et après — **identiques au montant près**, 100 administrateurs.
- **C2, C3, C4 tenus** sur les cinq panels : 0 montant hors ligne, 0 ligne payée perdue, aucune
  garde « waived » franchie. Une somme de plus au 2e panel neuf, `FG` Ammerman
  137 075 + 210 007 = 347 082 : deux cases de la MÊME ligne, voir les limites.
- **C5 tenu** : 0,04 s au pire, contre 0,13 s avant.
- **C7 et C8 tenus**, chacun verrouillé par un test dont le rouge a été vérifié : aucun montant
  bien formé n'est raccourci (« 1234 », « 1,234 », « 1,234,567 », « 2024 » intacts), et le nom
  servi ne change pas.
- **C6 MANQUÉ : 1 tableau gagné sur 11** aux deux panels neufs. Le seul est `FKYS`, dont la
  colonne « Non-qualified » est lue pour la première fois (Saracino 48 700 + 1 064 + 29 587
  = 79 351). Le correctif ne généralise donc presque pas : il ferme cinq causes nommées, il
  n'ouvre pas une famille.

### Pourquoi C6 est manqué, mesuré et non supposé

Sur les 11 tableaux des deux panels neufs, **3 ne sont pas des tableaux d'administrateurs** :
`DUNXF`, `MGYR` et `SRCE` sont des annexes de la paie des DIRIGEANTS, retenues par le filtre
parce qu'une de leurs colonnes s'appelle « Directors Fees ». Même cas que `WTG`. Sur les 8 qui
en sont, 1 est gagné et 7 sont refusés pour des causes neuves, toutes lisibles :

| symbole | cause |
|---|---|
| `ACOG` | le total publié ne tombe pas sur ses cases (Len Mertz : 280 000 contre 285 000) — refusé à raison |
| `IPAR` | un nom de famille seul (« Kappauf »), comme `SYF` et `SR` |
| `IVDA` | l'appel de note est dans sa PROPRE case après le montant (« 71,000 | (1) ») |
| `DAR` | une seconde colonne d'honoraires (« paid in deferred stock ») et une ligne décalée d'une case |
| `NRT` | la fonction est collée au nom par un tiret (« Ahron H. Haspel - Trustee, Audit Committee Chairperson ») |
| `PETV` | une ligne hors total (`Dave Deming`), cause non cherchée |
| `VENU` | « Option or Warrant Awards » n'est pas classé : `option\s*award` ne voit pas le mot intercalé |

### Limites

- **`FG` : la colonne « Fees Earned or Paid in Stock » est servie sous `stock_awards`, pas sous
  `fees_earned`.** C'est la règle `_PAID_IN_STOCK` de D210-2, et elle suit le règlement : l'Item
  402(k) réserve « Fees Earned or Paid in Cash » aux honoraires en NUMÉRAIRE et range la valeur
  des titres sous « Stock Awards ». Le total tombe (89 000 + 347 082 = 436 082), mais le partage
  entre honoraires et actions est le nôtre, pas celui de la société.
- `SYF`, `SR`, `IPAR` (noms de famille seuls) et `PRKA` (une ligne de suite « $ — » par personne)
  ne sont PAS traités ici : la garde des deux mots existe parce qu'un intitulé n'en porte qu'un,
  la lever demande sa propre mesure. Laissés à D210-4 avec les sept ci-dessus.
- Les deux panels neufs rendent peu de tableaux (4 et 7 contre 13 et 19) : les rangs précédents
  ont consommé les circulaires qui en portaient. Un troisième rang ne jugerait pas mieux.

## D210-4 — le nom de famille seul, et deux variantes d'intitulé (2026-12-16)

### Ce que la garde des deux mots protégeait vraiment

`_whole_director_table` exigeait deux mots dans un nom, parce qu'un INTITULÉ n'en porte
qu'un (« Lead Director »). Mesuré sur les cinq panels — 93 tableaux d'honoraires — **sept
tableaux portent un nom d'un seul mot, et ils se séparent en deux familles** :

| famille | tableaux | ce que porte le « nom » |
|---|---|---|
| de vrais noms de famille | `SYF` (10 sur 11), `SR` (tous), `IPAR` (1 sur 6) | « Aguirre », « Borer », « Kappauf » |
| des **débris de lecture** | `PG`, `RMNI`, `GECC`, `THO` | la chaîne vide, « $ », « $— » |

Lever la garde en bloc ferait entrer les quatre seconds — et **`PG` comme `RMNI` sont déjà
servis**, par un AUTRE candidat retenu APRÈS le refus de celui-là. Le critère retenu sépare
les deux : un mot capitalisé qui porte une minuscule, et qui n'est ni un total, ni un
sous-total, ni une moyenne, ni une médiane, ni un agrégat, ni « non-employee ». Vérifié —
16 noms sur 16 acceptés, 0 débris sur 8, 0 mot piège sur 16.

**Un test existant disait le contraire, et c'est la règle qu'il encodait qui était fausse.**
`test_a_directors_table_is_served_whole_or_not_at_all` portait un cas « Ray », posé pour dire
qu'un seul mot ne prouve pas une personne. « Ray » est désormais servi ; le cas a été remplacé
par « Average », qui est ce qu'il fallait vraiment refuser, et le nouveau test tient les deux
bouts. Ce n'est pas une attente contournée, c'est une attente démentie par la mesure.

### Les deux autres causes

- `NRT` colle la fonction au nom par un **tiret entouré d'espaces** : « Ahron H. Haspel -
  Trustee, Audit Committee Chairperson ». Les espaces sont exigées dans le motif, sans quoi
  « Gabai-Pinsky » et « Bousquet-Chavanne » (`IPAR`) perdraient leur seconde moitié et
  « McCollister, Jr. » son suffixe. Vérifié sur les six formes.
- `VENU` intitule « Option or Warrant Awards » ; `option\s*award` exige les deux mots collés.

### Résultats

| | panel de travail | 1er neuf | 2e neuf | 3e neuf | 4e neuf | **5e neuf (rang 6)** |
|---|---|---|---|---|---|---|
| circulaires lues | 268 | 194 | 188 | 184 | 178 | **181** |
| avec un tableau d'honoraires | 50 | 13 | 19 | 4 | 7 | **11** |
| tableaux gagnés | 32 → **33** | 9 | 15 → **16** | 0 → **1** | 1 → **3** | **0** |
| hors ligne / hors total / perdues | 0 | 0 | 0 | 0 | 0 | **0** |

**Cinq tableaux gagnés** : `SR`, `SYF`, `IPAR` (noms de famille), `NRT` (le tiret), `VENU`
(la colonne d'options). **Tous les tableaux déjà servis sont inchangés** — contrôle sur les
93, `PG`, `RMNI`, `GECC`, `THO`, `FDX` et `PPG` compris, ligne par ligne.

Arithmétique relue : Borer 131 667 + 139 843 + 15 076 = 286 586 ; Naylor 245 000 + 345 330
= 590 330 ; Kappauf 15 000 + 30 770 = 45 770 ; Heilbronn 26 000 + 30 770 + 110 019 = 166 789.

**C6 MANQUÉ, pour la deuxième fois : 0 tableau gagné sur 11** au rang 6, 181 circulaires
jamais lues. La leçon de D210-3 se répète et doit être écrite comme telle : **fermer des
causes nommées une par une ne fait pas progresser la couverture sur des circulaires neuves.**

### La carte des onze refus du rang 6 — et une famille qui SE RÉPÈTE

C'est le premier panel où une cause revient deux fois sur des circulaires jamais lues :

| cause | tableaux |
|---|---|
| **une colonne qui compte des TITRES à côté d'une colonne en dollars** | **`GLPI`** (« Stock Awards (#) » 8 203 contre « Stock Awards($) » 395 056) et **`RGR`** (« Number of Shares Underlying » 2 944 contre « Stock Awards ($) » 127 667) |
| **des lignes de SECTION entre les noms, et des totaux « fonds »** | **`OXLC`** et **`SLRC`** (« Interested Directors », « Independent Directors », « Total Compensation from the Fund Complex ») |
| la colonne des noms s'intitule « Board Members » | `MRVL` — ni *name*, ni *director*, ni *trustee* |
| des lignes de CLASSE d'actions entre les personnes | `LBTYA` (« Liberty Global Class A », « Class C ») |
| un en-tête coupé sur deux lignes | `PARR` (« Fees Earned or / Paid in Cash ») |
| une ligne entièrement en tirets | `ATRO` (Peter J. Gundermann) |
| **le total publié ne tombe pas sur ses cases — refusés à raison** | `CSBB` (217 $ d'écart), `SKYA` (130 $) |
| **ce n'est pas un tableau de paie** | `FNFI` (un tableau de FLUX DE TRÉSORERIE) |

La colonne en nombre de titres est à prendre en premier à D210-5 : c'est la seule qui, sur un
tableau sans total publié pour l'arrêter, ferait **additionner des actions à des dollars**.
