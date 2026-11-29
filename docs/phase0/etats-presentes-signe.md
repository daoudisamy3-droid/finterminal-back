# Phase 0 de D77 — un changement de signe servi comme un retraitement

Dette D77 (`docs/chantiers.md`) : sur VOXR, `ifrs-full_OperatingExpense`, la
colonne 2024 est servie 6 821 000 avec `restated.first_reported` −6 820 676.
Le montant est le même, seul le signe diffère d'un 40-F à l'autre.

Protocole écrit et poussé **avant** la lecture (2026-11-29, pilote local).

## 1. Données

Les deux gels de D76, sans réseau : `etats-presentes-faits-brut.json` (13
titres) et `etats-presentes-faits-neuf-brut.json` (8 titres). L'assemblage de
production est rejoué avec la règle de lecture du job (`keep_columns`, D76).

## 2. Comptes

- les entrées `restated` du tableau servi ;
- parmi elles, les **changements de signe** : valeur servie et premier chiffre
  publié de signes contraires, et `|valeur + premier| / max(|valeur|, |premier|)`
  ≤ 0,5 % (`RESTATED_TOLERANCE`, le seuil sous lequel deux chiffres sont déjà
  dits égaux) ;
- les signes contraires au-delà de 0,5 % (non marqués : le montant a changé
  aussi), et les changements de signe retenus par un seuil exact, pour dire ce
  que le seuil décide ;
- les lignes qui servent des valeurs des deux signes, avec et sans changement de
  signe constaté.

## 3. Critères

- **S1** : VOXR `ifrs-full_OperatingExpense`, colonne 2024, sort changement de
  signe.
- **S2** : aucun seuil sur le nombre ; les cas sont listés par titre.

S1 passe → chaque entrée `restated` du payload porte `sign_flip` (booléen).
**Aucune valeur modifiée ni retournée** ; aucun signe n'est inféré pour une
colonne qu'aucun second dépôt ne contredit : deux signes sur une même ligne sont
souvent justes (résultat, flux de trésorerie).
