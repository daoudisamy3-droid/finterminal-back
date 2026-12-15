# D195-2 : des colonnes de paie non reconnues vident le tableau

Écrit le 2026-12-15, **avant** la retouche et avant la lecture du panel neuf.

## Constat (grilles gelées de `docs/phase0/`)

Trois tableaux sortent **sans aucune ligne**. La cause est un intitulé :

| titre | intitulé | ce qu'edgartools en fait |
|---|---|---|
| `AGM` | « SARsAwards », « Stockand RSUAwards » | rien : les colonnes d'options et d'actions manquent |
| `PCTY` | « Stock-basedAwards » | rien : la colonne d'actions manque |
| `CSCO` | « Total asAdjusted for Alternative Stock Award Values » | un second total, qui prend la place du vrai |

Les trois ont « FiscalYear » en un mot : la lecture de D192 sert alors le tableau
entier ou pas du tout, et une seule colonne manquante le vide.

## Règle

1. Un en-tête ENTIER « SARs Awards » est une colonne d'options.
2. Un en-tête ENTIER « Stock-based Awards » ou « Stock and RSU Awards » est une
   colonne d'actions.
3. « Total as Adjusted » n'est aucune colonne de composition (comme « Total
   Without Change in Pension Value », D195-1).

## Critères (fixés avant lecture)

Comparaison sans et avec la règle, ligne à ligne (nom, exercice), sur tous les
tableaux gelés, puis sur un panel neuf (rangs SEC 3301 à
3500). Mêmes C1, C2, C6, C7 que D195-1 :

- **C1** : une ligne qui tombait sur son total y tombe toujours, et aucun
  montant non vide n'y change.
- **C2** : aucun tableau ne perd de ligne ni de ligne qui tombe sur son total.
- **C4** : C1, C2, C6, C7 tiennent sur le panel neuf.
- **C5** : tout montant neuf sur une ligne qui ne tombe pas sur son total est
  nommé.
- **C6** : un tableau des dirigeants qui n'existait pas sans la règle est
  entièrement juste ou n'est pas servi.
- **C7** : aucun doublon (nom, exercice) nouveau.

## Résultats (`scripts/measure_entetes_actions.py`)

| | gelés | panel neuf (rangs 3301 à 3500) |
|---|---|---|
| tableaux | 3 081 | 164 |
| tableaux changés | 3 (`AGM`, `CSCO`, `PCTY`) | 0 |
| lignes qui tombent sur leur total | 26 705 → 26 747 | 1 076 → 1 076 |

- **C1, C2, C6, C7 passent** sur les deux, **C5** est vide : les 42 lignes
  retrouvées tombent toutes sur leur total publié.
- **C4** tient **à vide** : le panel neuf ne porte aucun des quatre intitulés. Il
  prouve l'absence d'effet de bord, pas le gain.

## Hors périmètre

`GS` (actions sur deux sous-colonnes), `MRK` (ligne de tirets), `GEN` (en-tête à
deux étages), `FELE` (deux colonnes d'actions), `TTC`, `RDN`, `MCHP`, `CRUS` :
ligne D195-3.
