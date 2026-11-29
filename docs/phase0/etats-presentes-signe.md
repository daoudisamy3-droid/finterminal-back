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

## 4. Lecture (2026-11-29, pilote local, `python -m scripts.measure_etats_presentes_signe`)

- **S1 passe** : la charge de VOXR en 2024 sort changement de signe.
- **19 changements de signe sur 195 retraitements** servis (21 titres), dont 12
  exacts : 18 chez VOXR, 1 chez KEX (acquisitions 2021, 9 115 000 servis,
  −9 115 000 premier publié ; relu au MCP le même jour sur le jeu de production).
- **8 signes contraires au-delà de 0,5 %**, non marqués. Sept ont un autre
  montant (34 % à 96 % d'écart) ; le huitième est au ras du seuil : VOXR,
  regroupements d'entreprises 2024, 3 693 000 contre −3 673 928 (0,52 %). Le
  seuil, écrit avant la lecture, n'est pas déplacé après elle.
- Lignes servant les deux signes : de 7 à 23 par titre, presque toutes sans
  changement de signe constaté (VOXR : 20, dont 7 avec). Confirmé : deux signes
  sur une ligne ne disent rien à eux seuls.

**Décision** : `restated[].sign_flip`, posé à la lecture par la route
(`mark_sign_flips`), donc sans réécrire le jeu. Aucune valeur modifiée.

**Reste** : les colonnes qu'un seul dépôt porte (VOXR, charges 2023, négatives)
n'ont pas de marque propre ; l'entrée `sign_flip` d'une autre colonne de la même
ligne est le seul fait constaté, et l'affichage (R34-2) le dit au niveau de la
ligne. VOXR n'est plus détenu (position close, `portfolio_summary` du même jour) :
le jeu de production ne le porte plus.
