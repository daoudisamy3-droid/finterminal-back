# D25-1 — le même trimestre déposé sous deux tags, avec un pont

Protocole écrit et commité **avant** la lecture de l'archive (§1 à §4) ; les
résultats (§5 et suivants) sont ajoutés après, sans toucher aux seuils.

    python -m scripts.measure_trimestres_pont --archive mesures/companyfacts.zip   # lit, fige
    python -m scripts.measure_trimestres_pont                                       # relit le figé

## 1. D'où l'on part

D25-0 (`docs/phase0/trimestres-neuf-mois-coalesce.md`, `#498`) a refusé de
recouper un trimestre par le neuf-mois d'un AUTRE tag : 15,5 % de divergents
entre tags, et un faux refus sur quinze (CIK 787253, chiffre d'affaires,
triplet clos le 2015-03-31 : un rapport de mille par hasard entre deux postes
différents). Ce qui distingue le témoin BKTI (CIK 2186) de ce faux refus :
l'autre tag porte **le même trimestre**.

| tag | T1 2024 (2024-01-01 → 2024-03-31) | T2 2024 |
|---|---|---|
| `Revenues` (premier de la chaîne, servi) | **18 231** | 20 254 000 |
| `RevenueFromContractWithCustomerIncludingAssessedTax` | 18 231 000 | 20 254 000 |

Le T2 2024, commun aux deux tags et identique, est le **pont** : il prouve que
les deux tags mesurent ici le même poste. Le T1 2024 du premier est alors à
une échelle de mille du même trimestre déposé sous le second.

## 2. La règle candidate

Pour chaque trimestre servi `reported` **sans recoupement**
(`nine_month_check: null`) par `xbrl_quarters.build_quarters` tel que livré,
sous le tag `T` qui le porte (valeur `v`, bornes `(début, fin)`) :

1. pour chaque autre tag `T'` de la chaîne us-gaap du concept, chercher un
   trimestre 10-Q strict de `T'` aux **mêmes bornes** (début et fin à
   `SAME_DAY` près), valeur `v'` ;
2. si `at_scale(v, v')` (rapport dans l'une des deux bandes de mille de
   `SCALE_BANDS`), chercher un **pont** : un AUTRE trimestre (fin différente)
   déposé en 10-Q strict sous `T` et sous `T'` aux mêmes bornes, avec des
   valeurs `concordant` (1 % ou 1 unité) ;
3. pont trouvé → le trimestre est **refusé** (`scale_refused`, valeur déposée
   nommée, l'autre tag, sa valeur et le pont nommés), jamais divisé, jamais
   comblé par la valeur de `T'` (règle de R2-1). Pas de pont → servi tel quel.

Seul le trimestre fautif est retiré : la comparaison est directe, aucun voisin
n'est impliqué. Un trimestre qui a son propre recoupement par neuf-mois n'est
pas touché (D25-0 : le recoupement par tag est le plus fort).

## 3. Ce qu'on compte (cinq concepts de `QUARTER_CONCEPTS`, tous les émetteurs us-gaap USD de l'archive)

- **M0** : trimestres servis `reported` ; **M1** : dont sans recoupement ;
- **M2** : parmi M1, ceux qui ont un même trimestre sous un autre tag, par
  relation (`concordant`, `divergent`, `scale`) et par nombre d'émetteurs ;
- **M3** : parmi les `scale` de M2, ceux qui ont un pont → **refusés** par la
  règle ; et ceux qui n'en ont pas (servis tels quels, comptés) ;
- **M4** (contrôle de vérité, même définition que N4 de D25-0) : pour chaque
  trimestre refusé, le rapport entre sa valeur et la médiane des autres
  trimestres servis du même concept et du même émetteur ; **confirmé** s'il
  est hors de [1/100 ; 100].

## 4. Critères, fixés avant la lecture

| critère | quoi | seuil |
|---|---|---|
| K1 | le témoin BKTI T1 2024 (CIK 2186, `revenues`, fin 2024-03-31) est refusé | oui |
| K2 | le faux refus de D25-0 (CIK 787253, `revenues`, fin 2015-03-31) n'est PAS refusé | oui |
| K3 | part des refusés que M4 confirme | ≥ 95 % |
| K4 | au moins 10 refusés, sur au moins 5 émetteurs (sinon la règle est mesurée sur trop peu) | oui |

- **K1 à K4 tiennent** → la règle du §2 est codée telle quelle dans
  `app/services/xbrl_quarters.py`, test sur le témoin et sur un cas sans pont.
- **K4 seul tombe, K1 à K3 tiennent** → la règle est codée (elle ne refuse
  que des fautifs confirmés), la faible base est écrite dans le module.
- **K1, K2 ou K3 tombe** → rien n'est codé ; la ligne D25 passe `BLOQUÉ` avec
  la mesure.
