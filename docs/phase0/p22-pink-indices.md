# R165 (P22-15) — Pink Sheet, la feuille des indices : Phase 0

Rejouable : `python -m scripts.measure_p22_pink_indices` (`--fetch` télécharge le classeur une fois,
sans clé ; `--freeze` écrit `docs/phase0/p22-pink-indices.json`). Rien dans `app/`. Critères écrits
dans le script **avant** d'ouvrir le classeur.

## Verdict

**La feuille `Monthly Indices` est un jeu neuf de 16 séries, à servir.** Aucune n'est déjà servie par
`commodities_pink_sheet` (P14), qui ne porte qu'un seul indice, `natural_gas_index`.

## C1 — adresse : joignable

Page `https://www.worldbank.org/en/research/commodity-markets` en 200, **un seul lien** vers
`CMO-Historical-Data-Monthly.xlsx` (le même classeur que P14), 588 632 octets, SHA-256
`d7a05495…ec4e14`, `Last-Modified` du 2 décembre 2026, téléchargé le 2027-01-02. Sans clé ni compte.

## C2 — les feuilles

| feuille | lignes | périodes | verdict |
|---|---:|---|---|
| `Mismatch Details` | 156 | 2020M09 → 2026M07 | contrôle interne de la Banque (cellules vides contre cellules d'un envoi précédent) : **pas une donnée** |
| `Monthly Prices` | 809 | 1960M01 → 2026M11 | P14, déjà servie |
| **`Monthly Indices`** | 1 362 lignes dans le classeur, 803 périodes | **1960M01 → 2026M11** | **la feuille d'indices** ; les lignes après 2026M11 sont vides |
| `Description` | 413 | — | notes de méthode, P14 |
| `Index Weights` | 92 | — | **les pondérations des indices**, un tableau, pas une série |

Une seule feuille d'indices, trouvée par son nom (`Monthly Indices`). L'ordre des feuilles a déjà
changé entre millésimes (cf. P14) : la chercher par son nom, jamais par sa position.

## C3 — les 16 séries

Tous les indices ont **803 observations, de 1960M01 à 2026M11, sans une cellule absente, sans erreur
de formule, sans zéro.** Libellés tels que le classeur les donne ; ils sont posés sur quatre lignes
d'en-tête qui dessinent une **hiérarchie** (lignes 6 à 9), pas une liste plate :

- `Total Index`
  - `Energy`
  - `Non-energy **`
    - `Agriculture **` → `Beverages`, `Food **` (→ `Oils & Meals`, `Grains`, `Other Food **`), `Raw Materials` (→ `Timber`, `Other Raw Mat.`)
    - `Fertilizers **`
    - `Metals  & Minerals` → `Base Metals (ex. iron ore)`
  - `Precious Metals` : posé sur la première ligne d'en-tête, comme `Total Index`. **La grille ne dit
    pas à quoi il se rattache** ; `Index Weights` le range à part (ligne 66, pondérations à 100).
    Ne pas le ranger sous `Metals & Minerals` sans l'écrire.

**Les astérisques `**` font partie des libellés du classeur** (`Non-energy **`, `Agriculture **`,
`Food **`, `Other Food **`, `Fertilizers **`) ; la note du caoutchouc (TSR20 remplace RSS3 dans
`Other Raw Mat.` depuis 2018) est portée par `**` dans `Description`. À servir en clé propre, avec le
libellé brut à côté, jamais en supprimant le signe sans le dire.

**Précision : une décimale.** Le classeur porte `7.6`, `2.1`, `18.8` en 1960 : les premiers indices
sont arrondis à 0,1 point, un écart de 1 point sur une valeur de 7,6 fait 13 %. À dire, et ne jamais
calculer un rendement mensuel des années 1960 sans l'écrire.

## C4 — la base

Le classeur la donne lui-même, ligne 2 de `Monthly Indices` : **« monthly indices based on nominal US
dollars, 2010=100, 1960 to present »**, et ligne 3 : « (monthly series are available only in nominal
US dollar terms) ». Donc **dollars courants, jamais corrigés de l'inflation, base 2010 = 100** ; pas
d'indice en euros. `Index Weights` dit : indice de **Laspeyres**, pondérations fondées sur les
exportations des pays à revenu faible et intermédiaire de **2002-04**, répartition énergie 67 % / hors
énergie 33 %. Limites à dire : la somme de `Non-energy` y est de 100,046 (« arrondis », note du
classeur) ; le tableau est daté du 2 mai 2023 en pied de feuille.

## C5 — doublon avec P14

`Monthly Prices` ne porte qu'**une** série en `(2010=100)` : `natural_gas_index` (599 observations,
depuis 1977M01, dernière valeur 181,9 en 2026M11, relue au MCP). **Le gaz n'est pas l'un des 16
indices** : c'est l'indice de gaz naturel qui entre dans `Energy`. Comparées valeur à valeur aux 71
séries servies, les 16 indices partagent **au plus 7 valeurs sur 803 (0,9 %)** avec une série de prix :
du hasard (un nombre à une décimale revient), pas un doublon. Le critère C5 disait « au moins une
valeur commune » ; lu à la lettre il aurait signalé les 16 séries « recoupées en partie » : le taux est
donc servi à côté, et la lecture honnête est **« aucun doublon »**. Aucune série d'indice n'est servie
sous un autre nom.

## C6 — poids

Une série complète, au format servi (points `period`/`value`, JSON compact) : **27 Ko**. Les 16 :
**438 080 octets, soit 219 % du plafond MCP de 200 Ko** : la série entière ne passe **pas**. À 120
mois (le défaut de `commodities_pink_sheet_series`), une série pèse environ 4 Ko, les seize environ
65 Ko — estimation proportionnelle, à remesurer au code. Conséquence : même découpage que P14,
un catalogue puis des séries appelées par clés, au plus huit par appel (huit séries complètes :
environ 218 Ko, **encore au-dessus du plafond** — la borne doit tenir compte de la fenêtre, pas
seulement du nombre de clés).

## C7 — cadence

Mensuelle, avec le classeur : `Updated on December 02, 2026` dans la feuille, `Last-Modified` du même
jour. Même cycle que P14 : la lecture de P14 sert déjà les deux ; aucun job de plus n'est à écrire si
le code réutilise le classeur déjà téléchargé.

## Pièges relevés

1. **Hiérarchie sur quatre lignes d'en-tête** : un lecteur qui prend « la ligne 6 comme libellés »
   perd les trois quarts des séries.
2. **Le rang dans l'arbre n'est pas dans une colonne** : c'est la ligne d'en-tête où figure le nom. À
   transcrire une fois, testée, pas devinée.
3. **Précision d'une décimale** sur tout l'historique.
4. **Pas de lien avec `natural_gas_index`** (P14) : ne pas présenter l'indice énergie comme la somme
   de séries servies ; les pondérations (`Index Weights`, pétrole brut 84,6 % de l'énergie) sont un
   tableau à part.
5. Le classeur est **nominal en dollars** : ne pas le rapprocher d'un indice en euros.

## Ce que le code (R168) ferait

Étendre `commodities_pink_sheet` (catalogue) et `commodities_pink_sheet_series` pour servir ces 16
clés préfixées `index_…`, sans outil de plus, borne de poids à mesurer. Pondérations servies en bloc
avec leur date. Décision de Daoudi : aucune, la source est gratuite et sans clé.
