# D196 — plusieurs exercices dans la même case : des montants fabriqués

Causes, règles et critères écrits le 2026-12-15, **avant** la retouche et avant de
lire le panel J. Rejouer : `python -m scripts.measure_cases_multiples`.

## Le défaut

Relevé au MCP le 2026-12-15 en lisant D194 : `ticker_governance("DNOW")` sert un
salaire de **999 173 977 952 947 100 $** pour 2025. La case porte
« $999,173$977,952 $947,116 », les trois exercices d'un coup, et edgartools ôte
`$`, virgules et espaces avant de convertir : les trois montants n'en font qu'un.

Sur les 2 642 grilles gelées, 22 tableaux servent au moins une valeur qu'aucune
case n'écrit (`AMGN`, `AMAT`, `SCHW`, `WY`, `UUUU`…). Deux causes :

- des **exercices empilés** dans une case (« 202520242023 » sous « Year ») ;
- un **appel de note collé** à un montant (`KNX` « 3,242,6673 » → 32 426 673).

## Les règles

1. **R1** : un texte à virgules n'est un montant que s'il est bien formé (groupes
   de trois chiffres, un seul nombre). Sinon `null`.
2. **R2** : dans le tableau des dirigeants, une ligne dont la case de l'année porte
   N ≥ 2 exercices décroissants est rendue en N lignes, si **chaque** autre case
   est vide ou porte exactement N valeurs, et si **chacune** des N lignes retombe
   sur son total publié (±2). Sinon la ligne reste telle quelle. Une case sans
   aucun chiffre ne porte aucune valeur (`SBCF` écrit « ------ » pour trois ans ;
   précisé après lecture des grilles vues, avant celle de J).

## Les panels

- **Vus** : tous les gels de gouvernance déjà commités.
- **J** (neuf) : sociétés de rang 2901 à 3100 de `company_tickers.json`, absentes
  de tout gel. Sa lecture « avant » est prise avant la retouche, sans être lue.

## Les critères

« Avant » = la chaîne de lecture de `main` (cache `v26`).

- **C0** contrôle : `DNOW` sert, avant, un salaire 2025 à plus de 10¹² ; après,
  Cherechinsky 999 173 / 977 952 / 947 116, totaux 7 118 605 / 6 081 037 /
  5 580 418.
- **C1** : un tableau sans case à plusieurs montants ni montant mal formé sort
  **identique**.
- **C2** : aucune valeur **écrite dans la grille** et servie avant n'est perdue ou
  changée.
- **C3** : toute ligne ajoutée retombe sur son total (±2).
- **C4** : sur J, chaque différence est relue à la main contre sa grille.
- **Refus** : une ligne donnée à la mauvaise personne ou au mauvais exercice, sur
  n'importe quel panel : la règle R2 n'est pas appliquée. Aucune règle n'est
  retouchée après lecture du panel J.

## Résultats (2026-12-15)

| | vus | J (neuf) |
|---|---|---|
| tableaux lus | 2 642 | 192 |
| lignes, avant → après | 24 275 → 24 376 | 1 464 → 1 464 |
| tableaux changés | 20 | 0 |
| lignes ajoutées hors total (C3) | 0 | 0 |

- **C0 tenu** : `DNOW` rend ses exercices 2025, 2024 et 2023, chacun sur son total.
- **C1 tenu** : quatre tableaux sans exercices empilés changent (`KNX`, `AIN`,
  `HTFL`, `MGNI`), tous pour un montant mal formé (R1), qui passe à `null`.
- **C2** : une seule valeur retirée « écrite » au sens du contrôle, le -96 346 de
  `MBIN` (Sievers 2025). La case porte « - 96,346 » : le tiret de 2025 collé au
  montant de 2024. C'était une valeur fabriquée.
- **C3 tenu**, **C4** sans objet : J ne porte aucun cas. Il ne juge que la
  régression.
- **Restent illisibles**, servis à `null` au lieu d'un montant faux : `UUUU`
  (colonnes non reconnues, la somme ne tombe pas sur le total) et une ligne de
  `SBCF` (« 1,749.963 » écrit par l'émetteur).
- Le contrôle « valeur absente de la grille » signale encore `MTB` (montants à
  centimes, arrondis), `BFH`, `IOSP` et `CE` : valeurs identiques avant la
  retouche, non traitées ici.
