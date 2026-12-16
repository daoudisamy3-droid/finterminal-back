# D213 : un ratio de paie servi sans le salaire médian que la circulaire publie

Sonde : `python -m scripts.measure_mediane_publiee` (relit les gels et les textes
de D212-2, aucune lecture réseau).

## 1. Constat (MCP, 2026-12-16 à 12:00 UTC)

`ticker_governance("WU")` sert `ratio` 293 et `median_employee_compensation`
`null`, `median_unavailable_reason` `null`. **`TMDX`, détenu, fait pareil** (86),
alors que son passage écrit « the 2025 median […] was $127,304 ».

La dette demandait de compter. Premier compte, sur les 122 textes du panel « dev »
de D212-2 (lus avant d'écrire ceci) : **42 ratios lus, 22 sans médiane**, et le
passage la publie presque toujours. edgartools cherche des tournures (« median
employee was $X ») et manque « our median employee's annual total compensation was
$X ». Nommer l'absence ne suffit donc pas : on sait la lire.

## 2. Règle R, écrite avant la lecture du panel neuf

Ne joue que si un ratio `r` est servi (après D176 et D180) et que la médiane est
`null`, quelle qu'en soit la raison. Dans le passage de 3 000 caractères que la
route lit déjà, un montant en dollars `A` est la médiane publiée si :

1. le mot « median » est à moins de 200 caractères avant lui ou 100 après ;
2. `C / A` vaut `r` à 1 % près, ou à l'arrondi de `r` près (0,5 pour un ratio
   entier), `C` étant un total balisé du dirigeant ou un autre montant du passage ;
3. un seul montant remplit 1 et 2, et il n'égale le total d'aucun dirigeant (D202).

**Rien n'est calculé** : `A` est écrit par l'émetteur, le ratio ne sert qu'à le
vérifier. Sinon la médiane reste `null` ; si aucune raison n'est déjà nommée, elle
vaut `not_read`. Cette raison dit « nous ne l'avons pas lue », pas « elle n'est pas
publiée » : le règlement (Item 402(u)) impose la médiane avec le ratio.

### Amendée après le panel dev, avant le panel neuf

Le panel dev a rendu 51 médianes sur 61, toutes justes, et deux surprises :

- **une médiane déjà servie peut être fausse**. `IBM` sert 48 001 $, son salaire de
  base ; la circulaire publie 49 630 $, et 37 989 685 / 49 630 = 765, le ratio
  publié. `DAKT` sert 59 800 $ (salaire de base) pour 62 494 $. Quand R trouve un
  montant unique et différent, **il remplace** donc la médiane lue ;
- 6 refus sur 10 viennent d'un passage coupé à 3 000 caractères (`BAC`, `HD`,
  `KHC`…) : R lit 8 000 caractères depuis le même début, les autres gardes
  gardent leurs 3 000. Et « median » peut être à 300 caractères avant (`WELL`).

## 3. Critères

- **C0** (contrôle) : `TMDX` rend 127 304, `RS` 74 489, `ABBV` 169 019.
- **C1** : chaque médiane que R sert est relue dans son passage et est la
  rémunération du salarié médian. Une seule fausse, et R est refusée.
- **C2** : chaque médiane déjà servie que R remplace est relue, l'ancienne et la
  nouvelle. Une seule juste remplacée par une fausse, et R ne remplace plus rien.
- **C3** : le nombre de médianes déjà servies que R confirme est compté.
- **C4** : sur le panel neuf, R retrouve au moins la moitié des médianes absentes.
- Ce que R laisse est compté par cause : aucun montant près de « median », aucun
  montant qui retombe sur le ratio, plusieurs montants.

Panels. **Dev** : textes « dev » de D212-2, gels de D171 et D173. **Neuf** : textes
« neuf », « neuf2 », « neuf3 » de D212-2, gels de D176 (deux) et de D180, jamais
lus pour la médiane ; seuls leurs comptes d'absences (27, 39 et 31) sont connus.
