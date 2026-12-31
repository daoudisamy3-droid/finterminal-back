# R143 (P3-3) — la complexité et les doublons : `radon`, `jscpd`

## Critères, écrits avant la première mesure (2026-12-31)

Lecture seule. **Rien ne se modifie ni ne se supprime dans ce lot** : une
refonte est une décision de Daoudi, ligne par ligne.

**Périmètre.** Les fichiers suivis par git, rien d'autre (ni `mesures/`, ni
`node_modules/`, ni `dist/`, ni les journaux du poste). Back : `app/`,
`scripts/`, `tests/` (Python). Front : `../depot-front`, lu sans y écrire,
`src/`, `scripts/`, `tests/` (JavaScript, JSX, et le Python de
`scripts/fixtures/`). `radon` ne lit que le Python : **la complexité du front
n'est pas mesurée dans ce lot**, seuls ses doublons le sont.

**Chaque résultat est rangé dans une seule case, par le chemin de son fichier,
par une règle appliquée par le script, jamais à la main :**

1. **fixture** — tout fichier sous un dossier `fixtures/` ou `__snapshots__/`
   (les gels et les fixtures produites par les vraies routes, et les
   générateurs rangés avec elles dans `scripts/fixtures/` du front). **Exclus
   des classements**, comptés et dits.
2. **test** — sous `tests/`.
3. **cadre** — sous `scripts/` : l'outillage autour du produit (sondes de
   mesure, générateurs, contrôles `check:*` du front, inventaire).
4. **code produit** — sous `app/` (back) ou `src/` (front) : ce qui est servi.

Un doublon relie deux fichiers : sa case est celle de ses deux côtés s'ils
s'accordent, sinon « entre *a* et *b* ».

**Complexité (`radon cc`).** Seules les fonctions et méthodes se comptent (le
score d'une classe n'est qu'une moyenne de ses méthodes). Une fonction est
**« à relire » à partir du rang C, complexité cyclomatique 11** ; le nombre se
rend par case et par rang (C, D, E, F).

**Doublons (`jscpd`).** Un doublon est un bloc d'**au moins 50 lignes et
100 jetons** repris à l'identique (seuils passés tels quels à `jscpd`). Le back
et le front se mesurent séparément : un doublon d'un dépôt à l'autre n'est pas
cherché.

**Livrable.** Les **dix fonctions les plus complexes du code produit du back**,
et les **dix plus gros doublons (en lignes) dont au moins un côté est du code
produit**, back et front ensemble, nommés (fichier, ligne, nom), et pour chacun
s'il est **atteint par un test** :

- *back* : mesuré, pas déduit. `coverage` pendant `pytest tests -m "not
  network"` ; une fonction ou un bloc est « atteint » si au moins une de ses
  lignes exécutables a tourné, et la part de ses lignes exécutées se rend avec ;
- *front* : la couverture n'est pas installée dans le front, et ce lot n'y
  écrit pas. Règle statique, plus faible, dite comme telle : le fichier est
  **importé directement** par un test de `tests/` ou par un `scripts/check-*`.

**Critère de lecture** : chaque résultat a une case ; un résultat sans case est
un défaut du script, pas un résultat.
