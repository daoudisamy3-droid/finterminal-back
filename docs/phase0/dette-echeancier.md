# Phase 0 — D224-2 : `LongTermDebt` seul à côté d'une part courante, total ou part non courante ?

Rejouable, archive SEC hors réseau, Yahoo pour le seul témoin :

    python -m scripts.extract_dette_postes --archive mesures/companyfacts.zip
    python -m scripts.extract_dette_echeancier --archive mesures/companyfacts.zip
    python -m scripts.measure_dette_echeancier --panel vu
    python -m scripts.measure_dette_echeancier --panel neuf
    python -m scripts.measure_dette_echeancier --panel sec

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

## Premier verdict, panel neuf : la règle est REFUSÉE

| critère | mesuré | verdict |
|---|---|---|
| Q1 | « total » chez 22 sur 23, **95,7 %** (raté : `MGYR`) | passe |
| Q2 | 4 sur 4, pour 8 jugés requis | **tombe**, trop peu de cas |
| Q3 | 7 erreurs aggravées sur 28, **25 %** pour 10 % (18 réduites) | **tombe** |

Les sept (`GPUS`, `IQST`, `SSII`, `UXIN`, `ABTC`, `VSEE`, `BIYA`) : Yahoo n'y lit
jamais T comme non courant ; il compte une autre dette, absente des balises lues, et le
double comptage la compensait par hasard. Q3 mesurait donc le périmètre de Yahoo
autant que la règle. Le critère n'est pas réécrit : le verdict reste un refus. Et
`MGYR` condamne l'égalité avec `DebtCurrent`, qui n'est pas la part courante de T.

## Le second protocole, écrit AVANT de lire son panel

**Le témoin devient l'émetteur lui-même.** Les déposants qui publient à la même
clôture T, sa part non courante (NC) et sa part courante (C, au moins 5 % de T)
disent si leur T est un total (NC = T − C) ou la part non courante (NC = T), à 2 %
de T près. Un exercice par déposant, le plus récent depuis 2019 ; aucun n'est dans les
deux premiers panels, aucun n'a été lu. Réserve : qui publie NC emploie peut-être T plus
souvent comme total. D'où un critère sur les seuls T non courants, qui n'en
dépend pas.

**Trois preuves, jugées séparément** :

- **égalité** : T = C (`LongTermDebtCurrent` ou sa variante avec locations) ;
- **échéancier** : sa somme tombe sur T, comme plus haut ;
- **plafond**, neuve, tirée de la comptabilité et non des données : une dette non
  courante ne dépasse jamais le passif non courant. T plus grand que lui de plus de 1 %
  contient donc de la dette courante. Sans `Liabilities`, actif moins capitaux propres
  moins passif courant le majore. Vu avant ce protocole, sur les cas sans NC : 2
  contradictions avec 56 échéanciers « non courants ».

Une preuve est codée si, sur au moins 15 « total » jugés et au moins 40 T non
courants dans le panel :

- **S1** — elle se trompe chez **au plus 5 %** des cas où elle dit « total » ;
- **S2** — elle dit « total » chez **au plus 5 %** des T non courants.

## Second verdict : les trois preuves sont RETENUES

1 085 déposants, 956 jugés, dont 63 T non courants.

| preuve | dit « total » | se trompe (S1) | sur les 63 non courants (S2) | verdict |
|---|---:|---|---|---|
| égalité | 58 | 1, **1,7 %** (`MSEX`) | 1,6 % | passe |
| échéancier | 421 | 3, **0,7 %** (`TVE`, `BJ`, `CVNA`) | 4,8 % | passe, de justesse sur S2 |
| plafond | 220 | **0** | 0 % | passe |

Un raté de plus sur les T non courants aurait fait tomber l'échéancier.

## Ce qui est codé

`xbrl_facts._check_long_term_debt` : sans ligne non courante ni ligne avec
locations, une des trois preuves retire la part courante. Le montant déposé, la part
retirée et la preuve sont dans `coverage.long_term_debt_check.current_portion_removed` ;
sans preuve, T reste et l'exercice est dans `undetermined`. L'égalité avec
`DebtCurrent` n'est pas une preuve (`MGYR`).

Le code servi, rejoué sur les 268 déposants de la population, tous exercices
(`--panel effet`) : 126 changent, 258 exercices, aucun montant négatif. Au dernier
exercice, 44 :

| | dette à long terme avant | après | preuve |
|---|---:|---:|---|
| Corpay | 10 001,7 M$ | 6 656,2 M$ | plafond |
| Wolfspeed | 6 538 M$ | 0 (tout est courant) | égalité |
| Liberty Live | 1 666,5 M$ | 0 (tout est courant) | égalité |
| Exelon | 49 428 M$ | 47 763 M$ | échéancier |

Corpay retombe sur les 6 656 M$ relevés à D224, sans échéancier déposé.
Sa dette nette passe de 4,58 à 3,18 fois l'EBITDA (10 939 puis 7 594 M$, pour 2 387).

## Ce qui reste

- **51 déposants au dernier exercice restent sans preuve**, nommés : Tesla, Xerox,
  CarMax, où T est juste, et d'autres où rien ne tranche.
- Chez de petites sociétés, retirer le double comptage éloigne le total de celui de
  Yahoo : une autre dette n'est pas lue, et les deux erreurs se compensaient.
- Chez Simpson ou Lifetime Brands, T n'est qu'un emprunt parmi d'autres : la dette
  reste sous-estimée, et baisse encore de la part courante.
