# Phase 0 — D224-2 : `LongTermDebt` seul à côté d'une part courante, total ou part non courante ?

Rejouable, archive SEC hors réseau, Yahoo pour le seul témoin :

    python -m scripts.extract_dette_postes --archive mesures/companyfacts.zip
    python -m scripts.extract_dette_echeancier --archive mesures/companyfacts.zip
    python -m scripts.measure_dette_echeancier --panel vu
    python -m scripts.measure_dette_echeancier --panel neuf

Résultats figés : `docs/phase0/dette-echeancier.json`. Suite de `dette-postes.md`.

## La population

`LongTermDebt` (T) publié sans `LongTermDebtNoncurrent` ni la ligne avec
locations, à côté d'une part courante (C). Depuis 2019 : 268 déposants, 521
exercices. Si T est un total, l'application compte C deux fois.

## Lu AVANT ce protocole : les 95 déposants dont le DERNIER exercice est dans ce cas

1. **T = C au dollar près** chez 18 : toute la dette à long terme est devenue
   courante. Wolfspeed (6 538 M$), Advanced Energy (567,5), Liberty Live
   (1 666,5) : dette servie au double.
2. **La somme de l'échéancier** tombe sur T chez les uns (Exelon, Diodes,
   Douglas Dynamics : 1,000), sur T + C chez les autres (Tesla 1,242 pour 1,238).
3. Le témoin a trois lectures et non deux : chez Simpson, Lifetime Brands ou
   Peloton, T n'est qu'un emprunt parmi d'autres, et ni T ni T − C ne tombe à
   2 % de Yahoo. Ces cas sont comptés à part, pas jugés.

## La règle candidate

T est un total quand l'exercice lui-même le prouve :

- **T égale la part courante publiée** (`LongTermDebtCurrent`, sa variante avec
  locations, ou `DebtCurrent`), ou
- **l'échéancier de la même clôture, première année comprise, somme à T à 1 %
  près**, plus près de T que de T + C.

La dette à long terme servie devient alors T − C. Sinon T reste, et le doute est
nommé quand rien ne tranche.

## Le protocole, fixé AVANT la lecture du panel neuf

**Panel neuf** : les déposants qui ne sont PAS dans ce cas au dernier exercice
mais l'ont été à une clôture depuis 2022 (Yahoo ne remonte pas plus loin) ; un
exercice par déposant, le plus récent. Leur témoin n'a jamais été lu. Le nombre de
verdicts l'a été : environ 23 égalités, 12 totaux, 7 non courants.

- **Q1** — là où la règle dit « total » et où Yahoo tombe à 2 % d'une des deux
  lectures : Yahoo dit « total » chez **au moins 90 %**, sur au moins 15 jugés.
- **Q2** — la même chose pour la seule branche de l'échéancier : **au moins
  85 %**, sur au moins 8 jugés.
- **Q3** — tous jugés, autre périmètre compris, où la part courante est résolue :
  l'erreur sur la dette totale augmente de plus de 5 points chez **au plus 10 %**.

Q1 et Q3 passent → la règle est codée ; si Q2 tombe, seule l'égalité l'est.
Donné sans seuil : les « non courants », où rien ne change.

Le groupe déjà lu, pour mémoire : 26 sur 26 (dont 11 sur 11 à l'échéancier), 2
erreurs aggravées sur 28 (`FTHM`, `CURR`), 19 réduites. La règle et les seuils ont
été écrits en le voyant : il ne prouve rien.
