# D25 — recouper un trimestre 10-Q par le neuf-mois d'un AUTRE tag du même concept

Protocole écrit et commité **avant** la lecture de l'archive (§1 à §4) ; les
résultats (§5 et suivants) sont ajoutés après, sans toucher aux seuils.

    python -m scripts.measure_trimestres_neuf_mois --archive mesures/companyfacts.zip   # lit, fige
    python -m scripts.measure_trimestres_neuf_mois                                       # relit le figé

## 1. Le défaut

Trouvé par `front#147`, recoupé au MCP le 2026-11-23 à 08:50 UTC
(`ticker_fundamentals_long("BKTI", period="quarters_10q", quarters=14)`) : le
chiffre d'affaires du T1 2024 de BK Technologies (CIK 2186) est servi
`reported` à **18 231 $** (tag `Revenues`, `nine_month_check: null`), le T2
2024 à 20 254 000 $. Lu dans l'archive avant ce protocole (exploration d'un
seul émetteur, celui qui motive la dette) :

| tag | T1 2024 | T2 2024 | T3 2024 | neuf-mois 2024 |
|---|---|---|---|---|
| `Revenues` (premier de la chaîne) | **18 231** (10-Q du 2024-05-09) | 20 254 000 | — | — |
| `RevenueFromContractWithCustomerIncludingAssessedTax` | 18 231 000 (comparatif, 2025-05-13) | 20 254 000 | 20 179 000 | 58 664 000 |

`_nine_month_checks` (`app/services/xbrl_quarters.py`) recoupe **tag par
tag**, avant la coalescence : le triplet 2024 de `Revenues` n'a pas de
neuf-mois sous ce tag, donc aucun recoupement ; celui de l'autre tag est
concordant, mais la coalescence garde la valeur de `Revenues`. Le chiffre
faux passe sans marque.

## 2. La règle candidate

Après la coalescence, pour chaque trimestre **servi sans recoupement**
(`nine_month_check: null`), refaire le recoupement sur le concept coalescé :
trimestres = les valeurs coalescées servies ; neuf-mois = pour chaque
`(début, fin)`, celui du premier tag de la chaîne qui le porte (même priorité
que les trimestres). Le recoupement par tag, quand il existe, n'est jamais
remplacé : il compare des chiffres d'un même poste, il est plus fort.

Sur un statut `scale`, les trimestres du triplet **sans recoupement propre**
sont retirés (`scale_refused`, valeur déposée nommée, jamais divisée), comme
le fait déjà la règle par tag pour les trois trimestres du triplet. Un
trimestre du triplet qui a son propre recoupement le garde. Un trimestre
retiré n'est jamais comblé par un tag moins prioritaire (règle de R2-1).

## 3. Ce qu'on compte (cinq concepts de `QUARTER_CONCEPTS`, tous les émetteurs us-gaap USD de l'archive)

- **N0** : trimestres servis `reported` par `build_quarters` tel que livré ;
  **N1** : parmi eux, sans recoupement (`nine_month_check: null`) ;
- **N2** : parmi N1, ceux qu'un recoupement coalescé atteint, par statut
  (`concordant`, `divergent`, `scale`) et par nombre d'émetteurs ;
- **N3** : trimestres que la règle retirerait (le trimestre fautif et ses
  voisins sans recoupement propre) ;
- **N4** (contrôle de vérité des `scale`) : pour chaque trimestre désigné
  fautif par `at_scale`, le rapport entre sa valeur et la médiane des autres
  trimestres servis du même concept et du même émetteur. Il est **confirmé**
  si ce rapport est hors de [1/100 ; 100] : un chiffre saisi en milliers est
  à environ mille fois ses voisins, un poste qui change de périmètre ne l'est
  pas.

## 4. Critères, fixés avant la lecture

| critère | quoi | seuil |
|---|---|---|
| K1 | le témoin BKTI T1 2024 (CIK 2186, `revenues`, fin 2024-03-31) sort `scale` | oui |
| K2 | part de `concordant` parmi les recoupements coalescés (N2) | ≥ 90 % |
| K3 | part des trimestres désignés fautifs que N4 confirme | ≥ 95 % |

- **K1, K2 et K3 tiennent** → la règle du §2 est codée telle quelle.
- **K2 tombe, K1 et K3 tiennent** → les tags d'un même concept ne mesurent
  pas assez souvent le même poste pour qu'un écart les départage : seul
  `scale` est appliqué (un rapport de mille n'est pas un écart de périmètre),
  `concordant` et `divergent` ne sont pas servis.
- **K1 ou K3 tombe** → rien n'est codé ; la ligne D25 passe `BLOQUÉ` avec
  la mesure.
