# D189 — les exercices antérieurs perdus, et un « exercice 2000 »

Règles et critères écrits le 2026-12-14, **avant** la retouche et avant de lire le
panel H. Rejouer : `python -m scripts.measure_exercices_decales`.

## La cause (lue sur `MKL`, `TFX`, `AM`, grilles déjà gelées)

La case du nom n'est écrite que sur la première ligne d'un bloc. Les lignes des
exercices antérieurs sont alors **plus courtes** que l'en-tête, et tout y glisse à
gauche d'autant de cases : 6 chez `MKL` (48 contre 42), 3 chez `TFX`, 1 chez `AM`.
Chez `AM`, la case lue comme année porte le salaire « 200,075 » : l'exercice servi
est **2000**.

## Les règles (R1 à R3)

1. Une ligne plus courte que l'en-tête est reculée d'autant de cases, **seulement**
   si une année écrite seule tombe alors dans la colonne « Year » et si la somme des
   composantes retombe sur le total publié (±2). La personne reste celle du bloc.
2. Un montant (« 200,075 ») écrit dans la colonne de l'année n'est jamais lu comme
   une année.
3. Un montant suivi d'une seule lettre d'appel de note (`MKL` « $859,896c ») est lu,
   dans la lecture par blocs seulement, donc sous le contrôle du total.

## Les panels

- **Vus** : tous les gels de gouvernance déjà commités.
- **H** (neuf) : sociétés de rang 1801 à 2000 de `company_tickers.json`, absentes
  de tout gel. Sa lecture « avant » est prise avant la retouche, sans être lue.

## Les critères

« Avant » = la chaîne de lecture en production (cache `v21`).

- **C0** contrôle : `MKL`, `TFX`, `PACS`, `FHN`, `HASI`, `ICUI` gagnent des
  exercices antérieurs ; `AM` et `PACS` ne servent plus l'exercice 2000 ; le
  salaire de Simon Wilson (`MKL`) n'est plus vide.
- **C1** : **chaque** ligne ajoutée retombe sur son total (±2), et son exercice
  est entre le dernier exercice du tableau moins 3 et le dernier moins 1.
- **C2** : aucune ligne perdue et aucun montant servi changé ou vidé. Seules
  exceptions : les lignes « 2000 » lues dans un montant.
- **C3** : aucun couple (nom, exercice) en double que la retouche aurait créé.
- **C4** : chaque montant qui passe de vide à rempli est sur une ligne qui retombe
  sur son total.
- **C5** : sur les titres de C0, les lignes ajoutées relues à la main sous leur
  personne.
- **Refus** : une ligne donnée à la mauvaise personne, un montant changé, ou un
  total qui ne tombe pas, sur n'importe quel panel : la règle fautive n'est pas
  appliquée. Aucune règle n'est retouchée après lecture de H.

## Résultats (2026-12-14)

| | vus | H (neuf) |
|---|---|---|
| tableaux lus | 863 | 100 |
| lignes après | 10 880 | 1 223 |
| lignes ajoutées | 2 258 | 304 |
| montants changés ou vidés (C2) | 0 | 0 |
| (nom, exercice) créés en double (C3) | 0 | 0 |
| lignes ajoutées hors total ou hors exercices (C1) | 0 | 0 |
| montants vides devenus remplis, tous au total (C4) | 2 | 0 |
| exercice 2000 encore servi | 0 | 0 |

- **C0** passe : `MKL`, `TFX`, `PACS`, `FHN`, `HASI`, `ICUI` retrouvent leurs
  exercices 2024 et 2023 ; `AM` ne sert plus 2000.
- **C5** passe : lignes relues dans les grilles (`MKL`, `TFX`, `PACS`, `FHN`).

## Deux durcissements écrits après la première mesure

Ils ne font que **refuser** des lignes ; aucun n'en ajoute. La première mesure
portait déjà sur H : ce panel ne les juge donc pas à neuf.

1. **Le total se contrôle sur ce qui sera servi.** La première version sommait les
   montants écrits de la ligne : 168 lignes ajoutées ne retombaient pas sur leur
   total une fois servies par colonnes (`FELE` : deux colonnes d'actions, une
   seule lue). C1 les refusait.
2. **Un tableau où quelqu'un aurait deux lignes pour un exercice est lu sans
   recul.** `RNST` : « James C. Mabry » n'est pas reconnu comme un nom, ses lignes
   seraient sorties sous « Chapman ». `SPHR` : la période de transition « TP 2024 »
   est déjà servie comme 2024. C3 les refusait.

## Un écart au texte de C2

L'exception nommait les lignes « 2000 ». Huit autres lignes retirées portent une
année impossible ou fausse (`FIGS` 2098, `EXEL` 2018, `GM` 2100, `PLMR` 2043,
`NHI` 2060, `ACMR` 2016, 2033, 2066) : chacune est un **salaire** lu comme année
(« 209,833 » → 2098), et la vraie ligne 2024 de la même personne la remplace.

## Ce que cela ne fait pas (dette D193)

Des paies sont **déjà servies sous le mauvais nom** et le restent : `FELE` (la paie
2024 de Sengstack sous « Ruzynski »), `RNST` (celle de Mabry sous « Chapman »).
`SPHR` sert sa période de transition comme un exercice 2024.
