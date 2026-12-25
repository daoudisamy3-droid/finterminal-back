# D260 — la dilution comparait deux exercices dans deux bases de split

Mesures du 2026-12-25. Rejouables :
`PYTHONIOENCODING=utf-8 ./.venv/Scripts/python.exe -m scripts.measure_d260_bases_de_split`

## 1. Le défaut, lu en production au MCP

`ticker_shareholder_returns("AAPL")`, exercice 2018 :

```
value       20 000 435 000
previous     5 251 692 000
change_pct       +280,84
direction      dilution
```

Apple **rachetait** ses actions cet exercice-là. Le chiffre servi annonçait une
émission de 280 %, et c'était la division **4:1 du 2020-08-31**.

Les exercices voisins étaient justes : 2017 à −4,52 %, 2019 à −7,02 %. **Une
seule frontière était cassée**, et c'est ce qui rendait le défaut discret.

## 2. La cause : deux nombres, DEUX DÉPÔTS

Série réelle, lue à la SEC par `EDGARService.get_fundamentals_long("AAPL")`,
concept `shares_outstanding_diluted` :

| exercice | valeur | déposé | base |
|---:|---:|---|---|
| 2016 | 5 500 281 000 | 2018-11-05 | avant le split |
| 2017 | 5 251 692 000 | 2019-10-31 | avant |
| **2018** | **20 000 435 000** | **2020-10-30** | **APRÈS** |
| 2019 | 18 595 651 000 | 2021-10-29 | après |
| 2020 | 17 528 214 000 | 2022-10-28 | après |

Un exercice est repris en comparatif du rapport suivant, et la règle de
déduplication du dépôt retient **le dépôt le plus récent**. L'exercice 2018 est
donc servi depuis le 10-K FY2020, déposé APRÈS la division, tandis que 2017
vient du 10-K FY2019, déposé avant. Le quotient est faux du rapport du split.

C'est la règle que `CLAUDE.md` écrit déjà pour l'Altman Z — « dès qu'un nombre
d'actions daté rencontre un prix rétro-ajusté, le produit est faux du ratio » —
rencontrée ici sur **deux nombres d'actions** plutôt que sur un prix.

Corrigé : 20 000 435 000 / (5 251 692 000 × 4) − 1 = **−4,79 %**, `accretion`.

## 3. Les exercices redressés, sur quatre titres

Mesuré en faisant tourner le calcul SERVI sur les séries réelles et les plans de
divisions réels (concept `shares_outstanding_diluted`) :

| titre | exercices redressés | facteur |
|---|---|---:|
| AAPL | 2012, **2018** | 7, 4 |
| NVDA | 2020, 2023 | 4, 10 |
| AMZN | 2020 | 20 |
| GOOGL | **aucun** | — |

**Sept exercices sur quatre titres, et la file nommait les mauvaises années.**
Elle demandait de vérifier « NVDA 2024, AMZN et GOOGL 2022» : c'est NVDA **2023**,
AMZN **2020**, et GOOGL **rien du tout**. La raison est que le facteur se place
entre les deux **DATES DE DÉPÔT**, pas entre les exercices — un split de
juillet 2022 tombe entre deux dépôts de février, donc il décale l'exercice 2020
ou 2021, jamais celui qui porte son année civile.

Et les deux concepts d'actions ne sont pas touchés aux mêmes exercices : sur le
nombre de CLÔTURE (`shares_outstanding_end`, base de la capitalisation) AAPL est
redressé en 2013 et 2019, pas en 2018. Mesurer le mauvais concept donnait une
table juste qui ne décrivait pas le défaut servi.

## 4. Le correctif n'écrit aucun ajustement neuf

`_split_factor` est **défini une seule fois** (`quality_scores.py:588`) et était
**déjà importé** par `relative_valuation.py`, qui l'emploie plus haut pour la
base de la capitalisation. `quality_scores.c_shares` corrigeait exactement ce
piège depuis toujours. Le site de la dilution l'avait simplement omis.

Une seconde écriture de l'ajustement serait la divergence que le dépôt proscrit
(« Interdiction de recopier la reconstruction ailleurs »).

## 5. Le test est rouge sur le code d'avant, et il le prouve au chiffre

Correctif neutralisé, les tests de `tests/test_d260_dilution_base_split.py`
rendent :

```
assert 280.83792804300026 < 0
assert None == 4.0
assert 5251692000.0 == 21006768000.0
```

**280,83792804300026** est le chiffre de production à la quatorzième décimale :
la fixture est la série réelle, et le code d'avant lui rend exactement ce que le
MCP servait.

## 6. Le coût mesuré : les déposants non domestiques perdent le chiffre

Sans plan de divisions, la variation est refusée (`split_plan_unavailable`),
jamais servie non redressée — même choix que `c_shares`.

Or `relative_value._load_market` **court-circuite le chargement du bloc de
marché pour un déposant non domestique** (pas de ratio d'ADR, donc pas de
capitalisation), et `normalise_market` ne pose `splits` que sur un bloc
`status: "loaded"`. Donc un 20-F/40-F n'a aucun plan, et perd `change_pct`.

**20 des 50 émetteurs du panel de référence sont des 20-F/40-F.** Le test
`test_rio_dilution_is_served_and_is_a_dilution` a été retourné : il exigeait le
chiffre, il exige désormais le refus nommé.

Le refus est la position que le dépôt tient **déjà** sur la même question :
`c_shares` refuse tout déposant 20-F sous
`foreign_private_issuer_share_basis_unknown`.

Le vrai correctif — **charger le plan de divisions indépendamment de la base de
prix, dont il ne dépend pas** — est inscrit en dette : le plan vient du même
appel yfinance que les clôtures, et le court-circuit le saute entièrement alors
que la dilution n'a besoin d'aucun prix.

## 7. Un SECOND site porte le même défaut, et son correctif n'est pas disponible

`relative_value._ratios_by_cik` (lignes 425-429) bâtit la **distribution
sectorielle** de la variation d'actions :

```python
for cik, now in shares.items():
    before = shares_prev.get(cik)
    if before is not None and before > 0:
        change[cik] = 100.0 * (now - before) / before
```

Aucun facteur de split, et **aucune date de dépôt disponible** : les cadres SEC
sont coalescés en `{cik: float}`. Les deux cadres (année t et t−1) sont peuplés
depuis des dépôts différents, donc le même décalage s'applique, sur des milliers
d'émetteurs, et il alimente un **percentile**.

Le correctif demanderait un plan de divisions par société, c'est-à-dire
~5 000 séries de prix — ce que le dépôt a **déjà mesuré et refusé** (commentaire
de `SECTOR_METRIC_DEFINITIONS`).

**L'ampleur n'est PAS mesurée** et n'est pas estimée ici. Inscrit en dette.

## 8. Ce que la correction ne touche pas

- `previous` reste **le nombre tel que déposé** ; `previous_adjusted` et
  `split_factor_between_filings` sont servis à côté. Remplacer le premier
  cacherait le redressement ; ne servir que lui laisserait le lecteur refaire la
  division à la main et retomber sur le défaut.
- Le chemin **yfinance** (hors US) n'a aucun `filed` et ne sert qu'UNE base : il
  n'y a pas deux dépôts à raccorder, la comparaison passe telle quelle.
- Un plan **vide** n'est pas un plan **absent** : aucune division connue donne un
  facteur 1 et la variation est servie.
- La comparaison sectorielle de `relative_value.py:610` lit le champ corrigé :
  elle hérite du correctif sans une ligne de plus.
