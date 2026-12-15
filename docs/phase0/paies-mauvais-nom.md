# D193 — des paies servies sous le nom d'un autre dirigeant

Causes, règles et critères écrits le 2026-12-15, **avant** la retouche et avant de
lire le panel I. Rejouer : `python -m scripts.measure_paies_mauvais_nom`.

## Les causes (grilles déjà gelées)

- **`FELE`** : « Gregg C. Sengstack, Former Executive Chairperson and CEO » porte le
  mot « Chair ». La règle de D187 le prend pour la fin de l'intitulé de la
  personne d'au-dessus (Ruzynski). La paie 2024 de Sengstack sort sous Ruzynski,
  puis les doublons coupent le recul de D189 et les exercices antérieurs se
  perdent. Sur les 1 378 grilles gelées, c'est la seule fusion dont la case porte
  un nom de personne.
- **`SPHR`** : la case « TP 2024 » (période de transition) est lue comme
  l'exercice 2024. Seule case de ce genre sur les 1 378 grilles.
- **`RNST`** : déjà corrigé par D190.

## Les règles

1. **R1** : une case dont le nom porte une initiale (« Gregg C. Sengstack ») est
   une personne, jamais la suite d'un intitulé.
2. **R2** : une année précédée de « TP » n'est pas un exercice. La ligne n'est pas
   servie : aucun champ ne dit « période de transition ».

## Les panels

- **Vus** : tous les gels de gouvernance déjà commités.
- **I** (neuf) : sociétés de rang 2701 à 2900 de `company_tickers.json`, absentes
  de tout gel. Sa lecture « avant » est prise avant la retouche, sans être lue.

## Les critères

« Avant » = la chaîne de lecture de `main` (cache `v25`).

- **C0** contrôle : `FELE` sert Ruzynski 2024 à 6 399 979 et Sengstack 2024 à
  7 926 384 ; `SPHR` sert Dolan 2024 à 27 441 193, et plus aucune ligne au total
  de la période de transition (17 997 716).
- **C1** : hors `FELE` et `SPHR`, chaque tableau sort **identique**, ligne par
  ligne. Sur le panel I, toute différence est relue à la main contre sa grille.
- **C2** : chaque ligne ajoutée retombe sur son total (±2).
- **Refus** : une ligne donnée à la mauvaise personne sur n'importe quel panel :
  la règle fautive n'est pas appliquée. Aucune règle n'est retouchée après
  lecture du panel I.

## Résultats (2026-12-15)

| | vus | I (neuf) |
|---|---|---|
| tableaux lus | 1 378 | 103 |
| tableaux changés | 2 (`FELE`, `SPHR`) | 0 |

- **C1 tenu** : rien ne bouge hors des deux titres visés.
- **`SPHR` tenu** : cinq lignes « TP 2024 » retirées, neuf exercices complets
  retrouvés (dont Dolan 2024 à 27 441 193), chacun sur son total.
- **`FELE` à moitié** : la paie 2024 à 7 926 384 sort sous Sengstack. Mais **C0
  n'est pas tenu** pour Ruzynski 2024 (6 399 979) : sa ligne reste illisible, et
  rien n'est servi à sa place. Cause : le tableau a deux colonnes d'actions, la
  somme lue ne retombe pas sur le total, et le recul de D189 exige qu'elle
  retombe. Laissé à D195. La règle n'a pas été élargie après lecture.
- **C2** : les deux lignes `FELE` modifiées (nom, intitulé) ne retombent pas sur
  leur total, pour la même cause et comme avant la retouche.
