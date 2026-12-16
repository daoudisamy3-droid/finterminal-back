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
