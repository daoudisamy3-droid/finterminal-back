# D219-2 : la somme de deux patrons servie comme un troisième (Phunware)

Protocole, règle et critères (§1 à §4) écrits le 2026-12-18, **avant** de lire le panel neuf ; résultat au §5.
Sonde : `python -m scripts.measure_somme_peo --fetch` (lit la SEC, fige le brut), puis sans option.

## 1. Ce qui est relevé

`ticker_governance("PHUN")`, relu au MCP le 2026-12-18, exercice 2025 : trois « dirigeants ». Krol 307 417 $, Chen
177 952 $, et une ligne sans nom à 485 369 $, qui est leur somme au dollar près. Même chose en 2024 (557 578 + 54 849 =
612 427). D219 a listé cinq sociétés de cette forme (`docs/phase0/ajustements-pas-patrons.md` §5).

## 2. Population

- **Développement** : le gel de D219, les deux moitiés, déjà lues. Aucune n'est donc neuve.
- **Neuf** : les circulaires annuelles (`DEF 14A`) déposées en **2025** par les sociétés des cadres `ecd`, la dernière de
  l'année pour chacune. Autres dépôts, lus une seule fois quand la règle est figée. Limite dite d'avance : ce sont souvent
  les mêmes sociétés, et leurs exercices 2023 et 2024 se recoupent avec le développement. Le résultat est donc compté à
  part pour les sociétés que le développement ne montrait pas.

## 3. Règle candidate

Par exercice, une fois sorties les lignes de D219, une ligne est une SOMME quand, sur l'une des deux colonnes, son montant
est celui de toutes les autres lignes qui portent cette colonne, au moins deux, à un dollar près par ligne. Elle sort de
`peos`. Le nom du membre n'est pas lu. Prouvée sur un exercice, elle l'est sur toute la circulaire, mais seulement là où
deux autres lignes restent : une ligne sans nom peut être une vraie personne une autre année.

Le montant retiré est publié, et c'est parfois le seul versé connu (Phunware ne balise le versé que pour les deux
ensemble). Il n'est pas perdu : il passe dans `peos_combined`, total et versé, `null` sinon.

## 4. Critères

- **C0** : `PHUN` sert deux dirigeants en 2023, 2024 et 2025 ; `peos_combined` vaut 485 369 et 485 369 en 2025.
- **C1** : aucun montant servi ne disparaît de la réponse ; aucun exercice à un seul dirigeant ne change.
- **C2** : chaque exercice modifié est relu, dans les deux gels. Une seule personne réelle retirée et la règle est refusée.
- **C3** : toute ligne laissée qui approche la somme des autres à 1 % près est listée, avec sa cause.
- Règle retouchée sur le développement seulement, jamais après le neuf.

### Amendement écrit après le développement, avant d'ouvrir le panel neuf

La preuve d'un exercice ne s'étend aux autres que pour la ligne **sans nom**. Un membre nommé doit être prouvé chaque
année : Alaunos balise la somme de 2025 sous « Boyle », vrai patron de 2023 selon la note 1 du même tableau.
