# D174 — un intitulé de poste servi comme le nom d'un dirigeant

Critères écrits le 2026-12-14, **avant** d'appliquer la règle à un gel.
Rejouer : `python -m scripts.measure_noms_dirigeants`.

## La cause (lue dans les grilles gelées)

Le tableau publie le nom sur la première ligne d'un bloc et l'intitulé sur les
suivantes, dans la même colonne. `extract_summary_compensation` d'edgartools
prend toute cellule non vide de cette colonne pour une nouvelle personne.

## La règle

- **R1** : une cellule qui COMMENCE par un mot de fonction (`Chief`,
  `Executive`, `Global`…) ne renomme pas la personne ; son texte complète
  l'intitulé de la personne déjà nommée. Aucune personne nommée : inchangé.
- **R2** : un nom collé à son intitulé (`George KurtzChief Executive Officer`)
  est coupé à l'intitulé, s'il reste au moins deux mots avant.
- **R3** : un appel de note en fin de nom (`(4)`, `7`) est retiré.

Aucun nom n'est déduit : chaque nom servi est un morceau d'une cellule publiée.

## Les panels

- **A** : les 50 circulaires gelées par D172 (`actions-administrateurs-brut.json`),
  celles sur lesquelles la cause a été lue.
- **B** (à l'aveugle) : les titres du gel de D173 (`mediane-salarie-brut.json`)
  absents de A, lus **après** l'écriture de la règle.

## Les critères

- **C0** contrôle : sans la règle, `MPWR` et `CRWD` montrent le défaut.
- **C1** : noms servis qui ne sont pas ceux d'une personne, avant et après —
  liste de **tous** les noms servis après, relue à la main.
- **C2** : aucune ligne ni aucun montant perdu, ajouté ou changé (par position).
- **C3** : aucun couple (nom, exercice) en double que la règle aurait créé —
  ce serait deux personnes fondues en une.
- **C4** : chaque nom servi après est écrit dans la colonne du nom.
- **Refus** : C2, C3 ou C4 en échec sur A ou B, la règle n'est pas appliquée.

## Résultats (2026-12-14)

**Le panel B a invalidé la première forme de la règle** : des intitulés restaient
(`Hugh F. Johnston3Senior`, `Philip P. Boudreau,Executive`, `co-Chief`,
`Restaurant Experience Officer`…). Elle a été élargie, donc B n'est plus à
l'aveugle. Un panel **C** a été lu ensuite, sans retouche après : réponse du
screener (États-Unis, 60 à 140 Md$) hors A et B, les 40 premiers
(`noms-dirigeants-panel-c.json`).

| | A | B | C (aveugle) |
|---|---|---|---|
| tableaux lus | 22 | 25 | 26 |
| lignes | 190 | 229 | 221 |
| noms servis, avant → après | 139 → 110 | 157 → 137 | 172 → 139 |
| montants ou lignes changés (C2) | 0 | 0 | 0 |
| (nom, exercice) créés en double (C3) | 0 | 0 | 0 |
| noms non écrits dans la colonne (C4) | 0 | 0 | 0 |

- **C0** passe (`MPWR`, `CRWD`).
- **C5** passe : chaque nom disparu est un intitulé ou un exercice (`RTX`, `ACN`
  servaient `2025` comme nom — l'appel de note R3 le retire en entier), aucune
  personne.
- **C1, ce qui reste** : B, `PGR` sert encore `Personal Lines`, `Commercial Lines`,
  `Claims` (suite d'intitulé sans mot de fonction). C, 5 sur 139 : `APD`
  (`Kurt LefevereGroup`, `Francesco MaioneGroup`), `CSX` (`…(1)Retired
  Executive`), `FAST` (`Accounting Officer and Treasurer`), `HCA` (`– Chief Legal
  and`). Aucun n'est pire qu'avant. Non corrigés : retoucher la règle sur C ne
  laisserait aucun panel pour la juger (ligne D177).

Limite de R1 : l'appariement repose sur l'ordre du tableau (nom, puis intitulé).
