# R115 / S3-1 — décomposer le P&L du fonds fictif en effet PRIX et effet CHANGE

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de
la décision.

**Critères écrits AVANT toute lecture.** Le premier commit de la branche
`lot/r115-pnl-decomposition` les fige ; ce qui suit la section « Résultat » est
écrit après, et tout écart entre ce qui était annoncé et ce qui a été fait est
déclaré là plutôt que corrigé ici.

## Ce que le lot demande

La variation de valeur d'une ligne entre deux séances se décompose en un effet
de **prix** et un effet de **change**, dont la somme doit refermer la variation
totale. `residual` est servi **comme un champ** et doit être **nul par
construction** sur ce livre, qui ne détient que des actions au comptant : un
résidu non nul est un défaut de code ou de données, pas une subtilité de
marché.

## LE PIÈGE EST DANS LA SPÉCIFICATION, ET IL EST RELEVÉ AVANT DE CODER

S3 écrit la décomposition ainsi :

```
effet_prix   = q × (P(t) − P(t−1)) / X(t−1)
effet_change = q × P(t) × (1/X(t) − 1/X(t−1))
```

Cette écriture suppose `X` = **unités de devise étrangère par euro** (1,08 USD
pour un euro). **Le dépôt stocke l'inverse.** Mesuré dans le code, sans aucune
lecture réseau — `app/services/fund_book.py:701` :

```python
value_eur = float(quantity) * close * fx_rate
```

`fund_valuation.fx_rate_to_eur` **multiplie** : c'est un nombre d'euros par
unité de devise (0,92 € pour un dollar). Appliquer la formule de S3 à la lettre
sur la colonne stockée **inverserait le signe de l'effet de change sur toute
ligne non-euro**, et refermerait quand même la variation totale à peu près —
donc le défaut passerait les contrôles les plus évidents.

La décomposition retenue, en notant `R = fx_rate_to_eur` :

```
V(t)          = q × P(t) × R(t)
effet_prix    = q × (P(t) − P(t−1)) × R(t−1)
effet_change  = q × P(t)   × (R(t)   − R(t−1))
résidu        = ΔV − effet_prix − effet_change
```

La somme vaut `q × [P(t)·R(t) − P(t−1)·R(t−1)]`, c'est-à-dire `ΔV`
**exactement** : le résidu est nul par construction, et non par chance
numérique.

**L'asymétrie est un CHOIX, pas un oubli.** L'effet prix est pris à l'ancien
change, l'effet change au nouveau prix. L'autre répartition — prix au nouveau
change, change à l'ancien prix — referme tout aussi exactement, et place le
terme croisé `q × ΔP × ΔR` dans l'autre effet. S3 tranche, et c'est sa
répartition qui est implémentée. Le terme croisé est **servi** (`cross_term`)
pour que l'arbitrage soit lisible plutôt qu'enfoui.

## Critères, et ce qui compte comme échec

- **C1 — l'identité referme sur des données RÉELLES.** Sur chaque couple de
  séances consécutives du panel, `|résidu| ≤ 1e-9 €`. Au-dessus, le lot
  échoue : ce n'est pas une tolérance de marché mais une tolérance de flottant.
- **C2 — un résidu non nul est DÉTECTÉ.** Trois erreurs plantées doivent sortir
  en résidu non nul : le change inversé (`1/R` au lieu de `R`), le terme croisé
  attribué deux fois, et un prix reporté de la veille. Une décomposition qui
  referme quoi qu'on lui donne ne contrôle rien.
- **C3 — les trois cas limites de S3 sont traités, sur des dates RÉELLES.**
  Place fermée (`P(t) = P(t−1)`, effet prix nul, effet change possible),
  division d'actions (quantité et prix ajustés **avant** calcul, effet nul), et
  ligne achetée à la clôture de `t`, qui ne contribue **qu'à partir de** `t+1`.
- **C4 — aucune source neuve, aucune table neuve.** La décomposition doit se
  calculer depuis les seules colonnes que `fund_valuation` porte déjà
  (`close_native`, `fx_rate_to_eur`, la quantité de la position). Si elle exige
  une colonne ou un appel de plus, le lot est mal découpé et on le dit.

## Ce que ce lot ne fait PAS

- **Aucun verdict.** La décomposition dit d'où vient la variation, jamais si
  elle est bonne.
- **Aucun prix reporté.** Une séance sans clôture reste une séance sans
  décomposition, comme `fund_valuation` lui-même refuse de reporter.
- **`null` n'est pas `0`.** Un effet non calculable est `null` ; un effet
  réellement nul est `0`. Une place fermée produit un effet prix **nul**, pas
  absent — c'est une mesure.
- **Pas de dépendance à R114 ni à P11.** Ni le capital contesté, ni la charte
  n'entrent dans une identité arithmétique.

## Deux faits établis AVANT de mesurer

1. **Le livre du fonds est VIDE** (0 proposition, 0 ligne, 0 valorisation),
   relevé en production le 2026-12-21 pendant R116. Il n'existe donc **aucune
   ligne `fund_valuation` réelle** à décomposer, et le panel sera construit : de
   **vraies** clôtures et de **vrais** taux de change, sur de **vraies**
   séances, avec une quantité fictive. La quantité est le seul terme inventé, et
   elle se simplifie dans le résidu — c'est pourquoi le panel reste une mesure.
2. **`fx_rate_to_eur` multiplie**, mesuré dans le code (ci-dessus). Ce fait est
   posé ici avant la première lecture parce qu'il décide du signe.

## Résultat

À écrire après la lecture. Les critères ci-dessus sont figés par le premier
commit de la branche `lot/r115-pnl-decomposition`.
