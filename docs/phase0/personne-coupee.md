# D219-3 : une personne coupée en deux (Gulfport), un versé balisé en publié (Phunware)

Protocole, règles et critères (§1 à §4) écrits le 2026-12-18, **avant** de lire le panel neuf ; résultat au §5.
Sonde : `python -m scripts.measure_personne_coupee --fetch` (lit la SEC, fige le brut), puis sans option.

## 1. Ce qui est relevé

Dans le gel de D219 (2 146 sociétés, déjà lu en entier) :

- **Coupée en deux.** Gulfport, exercice 2025 : `SummaryCompensationTableTotalForPEO32Reinhart` porte 7 320 257 $ de
  total, `CompensationActuallyPaidToPEO3Reinhart` 14 436 146 $ de versé. C'est Reinhart seul, servi comme deux patrons.
  Cinq sociétés : `GPOR`, `CXAI`, `SOWG`, CapForce, Alset. `SOWG` ajoute une ligne sans nom qui est la différence
  (6 741 086 + 878 002 = 7 619 088).
- **Dans la mauvaise colonne.** Phunware, exercice 2023 : Buyse 495 700 et Snavely 282 551 sont balisés « total ». Leur
  somme, 778 251, est le **versé** publié pour les deux ; le total publié est 691 361.

## 2. Population

- **Développement** : le gel de D219. Déjà lu, aucune société n'y est neuve.
- **Neuf** : la dernière circulaire annuelle (`DEF 14A`) déposée en **2024** par chaque société des cadres `ecd`. Lue une
  seule fois, règles figées. Limite dite d'avance : souvent les mêmes sociétés ; les nouvelles sont comptées à part.

## 3. Règles candidates

**R1, la personne coupée.** Deux lignes nommées du même exercice, l'une avec le seul total, l'autre avec le seul versé,
sont la même personne quand leurs noms de membre sont identiques une fois retirés les mots qui désignent la colonne
(Summary, Compensation, Table, Total, Actually, Paid, for, to), les chiffres et les lettres isolées. Une seule de chaque,
sinon rien. Le nom est lu ici, contrairement à D219 : rien d'autre ne relie deux montants qui n'ont pas à se ressembler.
La ligne réunie garde le nom publié avec le total. Si une ligne sans nom vaut alors exactement versé moins total, au
dollar près, elle sort : c'est une différence, pas une paie.

**R2, la mauvaise colonne.** Quand au moins deux personnes n'ont qu'un total, que leur somme est le versé de la ligne
sans nom (au dollar près par personne) et n'est pas son total, leurs montants sont des versés : ils changent de colonne,
et leur total sort à `null`.

## 4. Critères

- **C0** : `GPOR` sert un patron en 2022, 2024 et 2025 (7 320 257 et 14 436 146 en 2025), deux en 2021 et 2023, chacun
  avec ses deux montants. `PHUN` 2023 sert 495 700 et 282 551 en versé, `null` en total.
- **C1** : aucun exercice hors R1 et R2 ne change. Aucun montant ne disparaît, sauf la différence de `SOWG`.
- **C2** : chaque exercice modifié est relu, dans les deux gels. Deux personnes réelles réunies, une seule fois, et R1 est
  refusée. R2 se vérifie en plus dans la circulaire de Phunware.
- **C3** : tout exercice où restent un total seul et un versé seul, sous deux noms, est listé avec sa cause.
- Règles retouchées sur le développement seulement, jamais après le neuf.

### Amendement écrit après la circulaire de Phunware, avant d'ouvrir le panel neuf

La circulaire imprime les quatre noms sous « Compensation Actually Paid to PEO », pour 2023, 2024 et 2025. En 2024 et
2025 le total et le versé communs sont égaux, donc la somme ne dit pas la colonne. Prouvée sur un exercice, la mauvaise
colonne vaut pour toute la circulaire, là où la somme retombe aussi sur le versé. Sans un tel exercice, rien ne bouge.

## 5. Résultat (lecture du 2026-12-18)

| | développement (gel de D219) | neuf (circulaires de 2024) |
|---|---|---|
| dépôts lus (en erreur, sans balisage) | 2 146 (2, 0) | 2 035 (2, 697) |
| exercices avec une ligne incomplète | 130 | 45 |
| exercices modifiés | 18, chez 6 sociétés | 5, chez 2 sociétés |
| dont société absente du développement | sans objet | **1** (PVH) |
| personnes réelles réunies à tort | 0 | 0 |

- **C0 tenu**, par la vraie chaîne du service : `GPOR` sert un patron en 2022, 2024 et 2025, deux en 2021 et 2023 ;
  `PHUN` sert les quatre noms en versé, et le total commun à part. `EOG` n'a aucun exercice modifié.
- **C1 tenu** : seule la différence de `SOWG` quitte la réponse, trois exercices.
- **C2 tenu** : les 23 exercices relus sur leurs membres et leurs montants.
- **R1 est confirmée sur un nom neuf** : PVH (exercice clos le 2024-02-04) balise 15 613 904 et 31 275 630 sans membre, et
  les répète sous deux membres. Deux patrons servis pour un seul.
- **R2 ne repose que sur une société.** La circulaire de Phunware la confirme, le panel neuf n'a aucun autre cas. Elle y
  est sans dégât, pas confirmée.
- **C3** : deux sociétés. `MTCH` 2022, où Dubey est entière et où la paie de Kim est peut-être partagée entre son nom et une
  ligne sans nom : rien ne le prouve, rien n'est réuni. FREYR (circulaire de 2024), où le versé de Jensen est aussi balisé
  sous « Steen » : erreur de l'émetteur, trois lignes gardées.

## 6. Ce qui reste (D219-4)

- Une personne réunie, quand elles sont deux dans l'année, garde le nom publié avec le total :
  « Summary Compensation Table Total For PEO1Cutt » (`GPOR` 2021 et 2023).
- Les formes 3 et 4 de D219 §5 : un patron répété (`BOC`, `BLNK`, `BTBT`, `ATLC`), et les causes non cherchées.
