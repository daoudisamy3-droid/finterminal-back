# Phase 0 du lot 11d — la liste figée des risques : quand la figer, comment comparer

**Protocole écrit et commité AVANT la sonde** (2026-11-15). La sonde :
`python -m scripts.measure_comite_risques`, sortie
`docs/phase0/comite-risques.json`. Aucun réseau, aucune base, aucun aléa : tout
est une énumération exhaustive, donc rejouable au bit près.

## 0. Ce que le lot demande, et ce qui manque pour le coder

La cellule du lot 11 : le baissier doit apporter un **risque absent du
dossier**, et c'est le code qui le vérifie — « son étiquette n'est pas dans la
liste figée des risques ». Défaut retenu en 11a (`docs/phase0/comite-note.md`
§4) : la liste est celle du dossier, inscrite en ajout seul AVANT que le
baissier écrive ; le code vérifie l'appartenance littérale d'une étiquette,
aucun jugement de modèle.

Ce défaut laisse deux choix ouverts, et chacun change le verdict de la règle :

1. **l'instant de gel** — « avant que le baissier écrive » se lit de trois
   façons, et elles ne protègent pas la même chose ;
2. **ce que « littéral » compare** — la même étiquette tapée deux fois diffère
   souvent d'un octet (casse, espace, accent composé ou décomposé, espace
   insécable), et une normalisation trop forte fusionne deux mots différents.

Les mesures de corpus réel sont hors d'atteinte : aucun outil MCP ne sert le
texte des intitulés de risques (`ticker_filings_search` rend des métadonnées de
dépôts, pas l'Item 1A), et le comité n'a inscrit aucune affirmation. La sonde
mesure donc ce qui se mesure sans corpus : l'ensemble des ordres d'événements
possibles, et des familles de chaînes fixées ci-dessous.

## 1. Question 1 — à quel instant la liste se fige

**Événements d'une partie** (lot 11c-3d) : `D` le tirage (les côtés deviennent
connus), `H` l'affirmation du haussier, `B` celle du baissier, et `R` une
inscription au dossier du titre. Contraintes du dépôt : `D` précède `H` et `B`
(`record_claim --draw-id` exige un tirage existant). `R` peut tomber n'importe
où.

**Le défaut à éviter** : une inscription faite APRÈS le tirage est faite en
connaissant le baissier, donc elle peut viser son risque neuf et le faire
refuser (« il est au dossier »). Une telle inscription est dite **informée**.

**Candidats** :

- `gel_au_tirage` — la liste est celle des inscriptions antérieures à `D` ;
- `gel_au_premier_argument` — antérieures au premier de `H` et `B` ;
- `gel_a_l_argument_baissier` — antérieures à `B`.

**Mesure** : sur tous les ordres de `{D, H, B, R}` qui respectent les
contraintes, le nombre où une inscription informée entre dans la liste.

**Règle fixée d'avance** : retenir le candidat qui compte **zéro** inscription
informée ; à égalité, celui dont la liste est la plus longue (le moins
d'inscriptions perdues).

## 2. Question 2 — ce que compare « littéral »

**Comparateurs candidats**, du plus faible au plus fort :

1. `exact` — les octets tels quels ;
2. `strip` — espaces de bord retirés ;
3. `casefold` — `strip`, puis `str.casefold()` ;
4. `nfkc_casefold_espaces` — NFKC, `casefold`, espaces internes réduits à un ;
5. `sans_accents` — le précédent, puis les diacritiques retirés (NFD, catégorie
   `Mn` supprimée).

**Deux familles de chaînes, fixées ici et nulle part ailleurs.**

*Variantes typographiques d'une même étiquette* — ce qu'un opérateur produit en
retapant ce qu'il a déjà inscrit. Pour chaque étiquette de base, six variantes :
majuscule initiale changée, tout en capitales, espace de bord, espace interne
doublé, accents en forme décomposée (NFD), espace insécable (U+00A0) à la place
d'une espace. Étiquettes de base :
`risque de change`, `dépendance à un client`, `réglementation des émissions`,
`concentration géographique`, `endettement à taux variable`,
`rupture d'approvisionnement`, `dilution par émission d'actions`,
`expiration d'un brevet`.

*Paires minimales* — deux mots français distincts que seuls des accents
séparent : `marché`/`marche`, `côte`/`cote`, `pêche`/`péché`,
`retraité`/`retraite`, `traité`/`traite`, `dû`/`du`.

**Mesures** : par comparateur, la part des variantes reconnues comme l'étiquette
de base (un faux « neuf » évité), et le nombre de paires minimales fusionnées
(un vrai neuf refusé).

**Règle fixée d'avance** : retenir le comparateur le plus fort qui fusionne
**zéro** paire minimale. Une variante non reconnue par le comparateur retenu est
NOMMÉE dans ce document comme limite, pas corrigée par une règle ad hoc.

## 3. Ce que cette Phase 0 ne tranche pas

- **la reformulation** : « risque de change » et « exposition au dollar » sont
  deux étiquettes pour le code. Le défaut de 11a l'accepte : la règle est un
  plancher vérifiable, pas un jugement de nouveauté, et les deux étiquettes
  restent lisibles côte à côte dans le payload ;
- **un catalogue fermé de catégories de risque** (une taxonomie publiée, comme
  le catalogue des variables du lot 11b) fermerait la reformulation, mais exige
  une source citée par page : hors de ce lot ;
- le rattachement d'un dossier à une proposition du lot 1 : le dossier est
  celui du TITRE (`symbol`, forme portefeuille), comme le tirage.

## 4. Résultats

*(rempli par la sonde, après le commit de ce protocole)*
