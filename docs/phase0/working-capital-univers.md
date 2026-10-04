# ΔBFR : l'univers mesuré

**Mesure du 2026-10-04**, sonde
`scripts/measure_working_capital_universe.py`, sous-commande `universe`.
Lecture seule : aucune écriture en base, aucun DDL.

- bulk SEC `companyfacts.zip` — `Last-Modified` **Sat, 03 Oct 2026 04:27:27 GMT**,
  1 410 049 978 octets, 20 428 entrées ;
- périmètre : 9 574 symboles US vivants de
  `universe`, 7 082 résolus en CIK, soit
  **5 889 CIK distincts** — un émetteur est un
  déposant, pas une ligne de cotation ;
- durée du parcours : 430,9 s.

## 1. Les cinq dénominateurs, et ils ne sont pas les mêmes

C'est la première chose à lire. Deux pourcentages de ce document adossés à
deux dénominateurs différents **ne se comparent pas et ne s'additionnent
jamais**.

| | population | effectif |
|---|---|---|
| **D0** | CIK du périmètre lus dans le bulk | **5 732** |
| **D1** | … à bilan **classé** (hors banques et assureurs) | **4 433** |
| **D2** | … dont le **FCFF hors ΔBFR** est calculable | **1 339** |
| **D3** | … dont le **ΔBFR de l'exercice de référence** l'est aussi | **667** |
| **D4** | … à **FCFF hors ΔBFR strictement positif** | **610** |

Écartés du parcours : 157 CIK absents du bulk,
0 sans aucun fait exploitable,
0 illisibles.

## 2. M1 — couverture

**49,8 %** — numérateur **667** (D3), dénominateur
**1 339** (D2 : les émetteurs dont le FCFF hors ΔBFR est
calculable). C'est la part des émetteurs servis par `/dcf` pour lesquels le
ΔBFR de l'exercice de référence est également calculable.

Raisons du refus chez les D2 sans ΔBFR :

| raison servie | émetteurs |
|---|---|
| `working_capital_change_unavailable_for_fiscal_year` | 672 |

## 3. M2 — profondeur

**56,2 %** — numérateur **375**, dénominateur
**667**, c'est-à-dire **D3 et non D2**. Il s'agit de la part
des émetteurs qui ONT un ΔBFR de référence dont la chaîne tient sur les dix
derniers exercices (`working_capital_coverage.chain.complete_10y`).

Pour mémoire sur la même population D3 : chaîne 5 ans
**83,1 %**, chaîne 3 ans
**92,1 %**.

## 4. M3 — déplacement du flux

Population **D4** = **610** émetteurs (610
observations non nulles). Le filtre « FCFF positif » n'est pas cosmétique :
le déplacement est le rapport `flux ΔBFR inclus / flux ΔBFR exclu − 1`, et un
rapport dont le dénominateur change de signe n'a pas de médiane
interprétable.

| grandeur | valeur |
|---|---|
| médiane | **−10,5 %** |
| Q1 | **−34,8 %** |
| Q3 | **1,9 %** |
| déplacements de plus de 10 % en valeur absolue | **67,9 %** |
| déplacements négatifs (le flux BAISSE quand le ΔBFR entre) | **71,1 %** |

Signe dominant : **négatif**. Exclure le ΔBFR SURESTIME donc le flux
libre chez la majorité des émetteurs. C'est le sens que
`bias_when_excluded` sert par émetteur, et il est cohérent avec cette
distribution.

## 5. Changement de signe du flux — le seul critère de bascule mesurable ici

Sur **D3** (667 émetteurs), **62** voient le
flux libre CHANGER DE SIGNE quand le ΔBFR entre, soit
**9,3 %**. C'est `flow_sign_changes`, déjà servi
par émetteur.

**Ce n'est pas la part du panel coté dont une conclusion bascule**, et il ne
faut pas la lire comme telle. Une conclusion de `/dcf` (signe de la
croissance implicite, signe de la marge de sécurité) exige un COURS, donc le
payload complet des deux DCF, donc un bêta par émetteur régressé sur son
historique de prix et un taux sans risque — soit au moins trois appels réseau
par émetteur, sur les 1 339 émetteurs de D2. Hors budget, et un
panel choisi ne mesure pas un univers. Ce pourcentage-là **n'est donc pas
mesuré, et a été RETIRÉ** des textes servis plutôt que remplacé par une
approximation.

## 6. Le régime du ΔBFR — l'argument du capex moyen, vérifié

`scenario_assumptions` sert la MOYENNE des cinq derniers rapports
ΔBFR / chiffre d'affaires, et non celui de l'exercice de référence. La raison
est mesurable : sur **613** émetteurs de D3 portant au moins
**trois** rapports ΔBFR/CA dans la fenêtre de cinq exercices que
`scenario_assumptions` utilise,

| grandeur | valeur |
|---|---|
| même signe que la moyenne | **69,7 %** |
| rapport à la moyenne — médiane | **0,689** |
| rapport à la moyenne — Q1 | **−0,21** |
| rapport à la moyenne — Q3 | **1,66** |

Un ΔBFR d'un seul exercice est donc bien un **événement, pas un régime** :
son signe ne survit pas au tiers des cas, et son amplitude va de la moitié au
double de la moyenne entre les quartiles.

## 7. Les suites consécutives, et ce qu'elles ne recoupent PAS

**Population : D3**, et uniquement D3. La sonde ne calcule la couverture que
pour les émetteurs qui ont déjà passé D2 et D3 — chez les autres il n'y a pas
d'exercice de référence exploitable à partir duquel compter. Ces deux nombres
ne sont donc PAS des décomptes d'univers.

Parmi les **667** émetteurs de D3, **641**
portent un ΔBFR sur au moins **deux** exercices consécutifs et
**622** sur au moins **trois**.

La §3.3 de `docs/phase0/xbrl-concepts-v7.md` compte, elle, 2 438 émetteurs à
trois jambes sur ≥ 2 exercices **COMMUNS** (et non consécutifs), sur un
périmètre de **symboles** et non de CIK distincts, et sans aucune condition de
FCFF calculable. **Les deux nombres ne mesurent pas la même chose, sur trois
dimensions à la fois — ils ne se comparent pas, ne se soustraient pas, et le
rapport des deux ne veut rien dire.** Il est écrit ici pour qu'on ne les
confonde pas, pas pour qu'on les mette en regard.

## 8. Ce qui n'est pas mesurable depuis ce chemin

- **La part du panel coté dont une conclusion bascule** (§5) : exige un cours
  et un bêta par émetteur. Retirée des textes servis.
- **Le détail par critère** (signe de la croissance implicite d'un côté, signe
  de la marge de sécurité de l'autre) : même raison. Et les deux ne
  s'additionneraient pas — un émetteur peut basculer des deux côtés, donc
  c'est une union qu'il faudrait compter, pas une somme.

## 9. Ce qui était servi avant cette mesure, et ce que la mesure en dit

C'est le résultat le plus intéressant de ce document, et il contredit
l'hypothèse de départ. Les chiffres servis par les quatre textes du lot ΔBFR
n'avaient **aucune mesure dans le dépôt** et renvoyaient vers deux documents
inexistants (`docs/working-capital-mesure-absente.md`). On s'attendait donc à
les voir s'effondrer. **Six d'entre eux tombent à moins d'un demi-point de la
mesure.** Chaque ligne du tableau porte le nom de la grandeur ; les
dénominateurs sont ceux des §1 à §6, et deux lignes de ce tableau ne se
comparent pas entre elles.

| servi avant | mesuré ici | écart |
|---|---|---|
| 49,4 % (couverture) | **49,8 %** | 0,4 pt |
| 51,9 % (chaîne 10 ans) | **56,2 %** | 4,3 pt |
| −10,6 % (déplacement médian) | **−10,5 %** | 0,1 pt |
| Q1 −35,6 % | **−34,8 %** | 0,8 pt |
| Q3 +1,9 % | **1,9 %** | 0,0 pt |
| 68,2 % (déplacés de plus de 10 %) | **67,9 %** | 0,3 pt |
| 638 émetteurs à FCFF positif | **610** | 28 émetteurs |
| 69,8 % (même signe que la moyenne) | **69,7 %** | 0,1 pt |
| 646 émetteurs (population du régime) | **613** | 33 émetteurs |
| médiane 0,885 du rapport à la moyenne | **0,689** | 0,196 |
| Q1 −0,28 | **−0,21** | 0,07 |
| Q3 1,94 | **1,66** | 0,28 |
| 24,0 % (conclusion qui bascule) | **non mesurable** (§5, §8) | — |
| 10,3 % (signe de la croissance implicite) | **non mesurable** | — |
| 13,4 % (marge de sécurité qui bascule) | **non mesurable** | — |
| 2 438 émetteurs à trois jambes | **déjà mesuré ailleurs** | — |
| 1 921 émetteurs sur un couple consécutif | **non reproductible ici** | — |

Les deux dernières lignes demandent une précision, parce qu'elles ne sont ni
justes ni fausses. **2 438 était bel et bien mesuré** — par la §3.3 de
`docs/phase0/xbrl-concepts-v7.md`, sur un périmètre de symboles et sur des
exercices communs — mais la docstring qui le servait ne citait pas ce
document, elle citait les deux fichiers inexistants. Un chiffre juste dont la
source affichée n'existe pas est invérifiable au même titre qu'un chiffre
faux ; la citation a donc été corrigée. **1 921 n'est pas reproductible par
cette sonde** : son dénominateur est la population des 2 438, que cette sonde
ne parcourt pas (elle ne calcule la couverture qu'à partir de D3). Il a été
retiré de la docstring et remplacé par le couple 667 / 1 339 de la §2, qui
porte le même argument sur une population que la sonde mesure vraiment.

**Ce que cet écart signifie.** Une concordance à ce niveau sur autant de
grandeurs indépendantes n'est pas un hasard : **une mesure a bel et bien
existé, par ce chemin de calcul, et elle n'a simplement jamais été
commitée.** Les écarts résiduels s'expliquent par la date du bulk — celui-ci
est du 2026-10-03, et chaque 10-K déposé depuis la mesure d'origine déplace
l'exercice de référence d'un émetteur, donc son ΔBFR et son FCFF.

Deux grandeurs sortent du lot et il faut le dire : la **chaîne sur dix
exercices** (56,2 % contre 51,9 % annoncés) et la **médiane du rapport à
la moyenne** (0,689 contre 0,885) s'écartent nettement. La
première va dans le sens FAVORABLE à l'inclusion par défaut, pas contre : la
couverture décennale est meilleure qu'annoncée. Elle ne retourne pas la
décision pour autant — 49,8 % de couverture sur l'exercice de référence
reste la moitié de la population, et c'est cet argument-là qui porte le défaut.

**Rien de tout cela ne rattrape l'écart de méthode.** Un chiffre juste sans
mesure commitée reste un chiffre sans source : personne ne pouvait le
vérifier, le document cité n'existait pas, et il était impossible de
distinguer les onze qui tombaient juste des trois qui n'étaient pas
mesurables du tout. C'est exactement la raison pour laquelle les trois
derniers ont été retirés et les onze autres remplacés par la valeur de CETTE
mesure, et non conservés parce qu'ils étaient « probablement justes ».

