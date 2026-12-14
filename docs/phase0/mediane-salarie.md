# D173 — le salaire médian d'un employé dans l'onglet Gouvernance

Sonde : `python -m scripts.measure_mediane_salarie` (relit le gel de D171,
`remuneration-dirigeant-brut.json` ; aucune lecture réseau).

## 1. Ce qui est relevé

`ticker_governance("ABBV")`, 2026-12-14 : `median_employee_compensation` **100**,
ratio publié 192, total balisé du dirigeant 32 530 984 $ ; le texte publie
169 019 $. La médiane n'avait aucune garde : `consistent` reste `null` dès que
`ceo_compensation` est refusé.

## 2. Panel

Celui de D171, gelé avant cette question : 44 circulaires lues.

## 3. Règle candidate M, écrite avant lecture des médianes

Témoins : les totaux non nuls (`ecd:PeoTotalCompAmt`) du dernier exercice servi,
lus personne par personne (règle de D171).

La médiane sort à `null` si, et seulement si, le ratio publié est positif, qu'il
y a au moins un témoin, et que **pour chaque témoin** `(témoin / médiane) / ratio`
tombe hors de **[0,5 ; 2]**. L'intervalle est large exprès : un dirigeant arrivé
en cours d'année voit sa paie annualisée dans le ratio et pas dans le total
(`PODD`). Sans ratio ou sans témoin, la médiane reste servie comme aujourd'hui.

Aucun chiffre n'est réattribué : la règle retire, elle ne remplit pas.

## 4. Critères

- **C0** (contrôle) : le gel porte `ABBV` avec la médiane 100, le ratio 192 et le
  témoin 32 530 984. Sinon on s'arrête.
- **C1** : M retire la médiane d'`ABBV`.
- **C2** (aucune vraie médiane perdue) : chaque médiane que M retire est relue dans
  son passage figé ; le texte en publie une autre. Une seule juste retirée, et M
  est refusée.
- **C3** (hors de portée, à nommer) : chaque médiane gardée que le ratio contredit
  de plus de 5 % (`RATIO_TOLERANCE`) est listée et relue dans son passage.

## 5. Première lecture : M refusée

25 médianes lues, 24 jugées. M en retire trois : `ABBV` (100), `RS` (9 977 089)
et `AVGO` (378 281). Celle d'`AVGO` est **juste** : son texte la publie, et c'est
le ratio lu (93, celui du tableau supplémentaire) qui est faux — le ratio publié
est « 543 to 1 » = 205 278 006 / 378 281. **C2 échoué.**

## 6. Règle M2, écrite après cette lecture, jugée sur un panel neuf

M2 = M, **et** le passage du ratio (les 3 000 caractères qu'edgartools lit) ne
publie, pour aucun témoin, un rapport « N:1 », « N to 1 » ou « N-to-1 » avec N à
1 % près de `témoin / médiane`. Quand le texte le publie, la médiane et le total
s'accordent entre eux : on ne la retire pas.

Panel neuf : les sociétés de rang **41 à 120** de `company_tickers.json` (un CIK
compté une fois), jamais lues par D171, plus `ABBV`, `RS`, `AVGO` relus avec le
passage entier (contrôles). Critères : **C2'** sur le panel neuf, chaque médiane
retirée est fausse à la lecture du passage — une seule juste, M2 est refusée ;
**C4** `ABBV` retirée, `AVGO` gardée.

## 7. Verdict de M2 (lecture du 2026-12-14, 07:14 UTC) : retenue

Panel neuf : 80 rangs plus trois contrôles, **56 circulaires lues**, 22 médianes,
19 jugées, 0 erreur. Figé dans `mediane-salarie-brut.json`.

- **C4** tenu : `ABBV` retirée, `AVGO` gardée (le passage publie « 543 to 1 »).
- **C2'** tenu **sans cas neuf à juger** : M2 ne retire aucune médiane hors des
  contrôles. Ce panel ne prouve donc pas qu'un retrait de M2 est toujours juste ;
  il montre qu'elle n'en fait pas à tort sur 19 médianes.
- Le panel neuf porte en revanche un cas que M aurait détruit : `C` (Citigroup),
  médiane juste (73 145 $), ratio lu **17** quand le texte publie « 1,309 to 1 ».
  M2 la garde.
- `RS` relu : le passage publie 74 489 $ ; servi 9 977 089. Retirée, non
  réattribuée.
- `RDDT` (cas épinglé aux tests, ratio lu 3), lu après : le passage publie
  « 11.3:1 » = 3 101 009 / 274 953. M l'aurait retirée, M2 la garde.
- **C3** : `TMUS` seul (deux dirigeants, 0,93 et 1,33 fois le ratio publié) :
  annualisation, gardé.

Hors de portée : une médiane fausse de moins d'un facteur deux. Vu sans y
toucher : le **ratio** lui-même est lu faux chez `C`, `AVGO` et `RDDT` (ligne
D176 de la file).
