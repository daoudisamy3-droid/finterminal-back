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

## 5. Résultats (lus le 2026-11-23 à 09:15 UTC, depuis le pilote local)

Archive `companyfacts.zip` du 2026-11-23 : 20 609 membres, **15 896 émetteurs
us-gaap en USD**. Gel : `trimestres-neuf-mois-coalesce-brut.json.gz` ;
synthèse : `trimestres-neuf-mois-coalesce.json`.

| compte | valeur |
|---|---|
| N0 — trimestres servis `reported` | 1 198 427 |
| N1 — dont sans recoupement | 227 319 (19,0 %) |
| N2 — atteints par un recoupement coalescé | 13 269 trimestres |
| — `concordant` | 11 185 (4 006 émetteurs) |
| — `divergent` | 2 056 (936 émetteurs) |
| — `scale` | 28 (12 émetteurs, 15 triplets) |
| N3 — trimestres que la règle retirerait | 28 |
| N4 — triplets `scale` dont le fautif est confirmé | 14 sur 15 |

| critère | mesuré | seuil | verdict |
|---|---|---|---|
| K1 | BKTI T1 2024 sort `scale` (18 231 contre 18 231 000 impliqués, rapport 0,0014 à la médiane) | oui | **tient** |
| K2 | 11 185 / 13 269 = **84,3 %** | ≥ 90 % | **tombe** |
| K3 | 14 / 15 = **93,3 %** | ≥ 95 % | **tombe** |

**Verdict (§4) : K3 tombe, rien n'est codé.** La règle du triplet coalescé
n'entre pas dans `app/`.

Le cas que N4 ne confirme pas est un **faux refus**, et c'est exactement ce que
K3 devait attraper : CIK 787253, chiffre d'affaires, triplet clos le
2015-03-31 — deux trimestres sous `SalesRevenueNet` (18 695 000 et
18 618 000), le troisième sous `Revenues` (12 678 000), et le neuf-mois sous
`Revenues` à **31 354 000**, loin des 49 991 000 de la somme. « Neuf mois moins
les deux autres » donne −19 000 pour un trimestre déposé à 18 618 000 : un
rapport de mille par hasard, entre deux tags qui ne mesurent pas le même
périmètre. La règle aurait retiré un trimestre juste.

K2 dit la même chose à plus grande échelle : **15,5 %** des recoupements entre
tags divergent, quatre fois la part des recoupements par tag (3,9 %, C2 de
R2-0). Les tags d'une même chaîne ne mesurent pas assez souvent le même poste
pour qu'un neuf-mois de l'un juge un trimestre de l'autre.

Deux cas « confirmés » sont eux-mêmes douteux à la relecture, ce qui renforce
le verdict sans le changer : CIK 821026 (2016, 2 077 000 et 643 000 sous
`Revenues` contre 859 612 000 sous `SalesRevenueNet`) et CIK 1709682 (2018,
60 000 et 120 000 contre 64 082 000) ressemblent à un autre poste plus qu'à
une saisie en milliers.

## 6. Ce qui suit : D25-1, le pont par trimestre identique

Ce qui distingue BKTI du faux refus : l'autre tag porte **le même trimestre**
(T1 2024, du 2024-01-01 au 2024-03-31) à 18 231 000, et le T2 2024 commun aux
deux tags y est identique au dollar (20 254 000). La preuve qu'on cherche n'est
pas un neuf-mois d'un autre poste, c'est **le même trimestre déposé deux fois**.
Règle candidate de D25-1, à mesurer sous un protocole neuf commité avant la
lecture : un trimestre servi sans recoupement est comparé au même
`(début, fin)` sous les autres tags de sa chaîne ; refusé si l'un est à une
échelle de mille **et** qu'un autre trimestre commun aux deux tags concorde
(le pont qui prouve qu'ils mesurent le même poste).
