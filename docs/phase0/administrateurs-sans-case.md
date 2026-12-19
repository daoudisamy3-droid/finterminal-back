# D210-8 : les administrateurs servis sans leurs montants (Arcturus, Femasys, Natural Alternatives)

Constat, règle et critères écrits le 2026-12-19, après lecture des grilles gelées et **avant** la lecture du panel neuf.
Rejouer : `python -m scripts.measure_administrateurs_sans_case`.

## Constat

Circulaires relues à la SEC. Nous servons le total d'un administrateur sans une de ses parts :

| Titre | Cause |
|---|---|
| `ARCT` | intitulés sur trois lignes, deux colonnes non lues ; et l'émetteur additionne mal une ligne (Slaoui : 80 500 + 154 000, total imprimé 234 000), ce qui faisait refuser tout le tableau |
| `FEMY` | « Awards » : actions ou options, l'émetteur ne le dit pas ; 12 813 $ chacun |
| `NAII` | « Deferred Cash Awards » ; 78 320 $ chacun |

Et des appels de note restés collés aux noms : `SCHW` « Brian M. Levitt6 », `SOTK` « Philip Strasburg6 »,
`MSEX` « Dennis W. Doll* », `CRH` « P. Decker (iii) ».

## Règle

1. La lecture de D208-4 et D208-6 (`docs/phase0/montants-sans-case.md`, `cases-reconnues.md`) vaut aussi pour les
   administrateurs, dont la ligne se reconnaît au nom au lieu de l'exercice. Elle se fait À CÔTÉ : aucun montant déjà
   servi ne change. Un montant va dans sa case si son intitulé est celui du règlement, sinon dans `unclassified`,
   sous l'intitulé publié, et seulement si la ligne fait alors son total à 2 unités près.
2. Quand les lignes ainsi rangées sont plus nombreuses que les autres lignes sous leur total, dans le même tableau,
   ces dernières sont rangées de la même façon, telles que publiées : c'est l'émetteur qui additionne mal.
   `rows_off_total` les compte toujours, comme `PODD`.
3. L'appel de note est retiré du nom, une fois toutes les lectures faites : un chiffre collé à une minuscule, des
   astérisques, une lettre, un nombre ou un chiffre romain entre parenthèses.

## Critères

- **C0** : `ARCT` sert jetons et options pour ses sept administrateurs, une seule ligne hors total (Slaoui) ; `FEMY`
  et `NAII` leurs montants sous leur intitulé ; les quatre noms sont nets.
- **C1** : aucun montant déjà servi ne change, nulle part.
- **C2** : panel neuf, chaque ligne complétée est relue contre sa ligne imprimée : bon intitulé, bonne personne, bon
  montant. Aucune exigence sur le nombre de gains, mais il est dit ; sous dix lignes, la preuve est dite mince.
- **C3** : les totaux que l'émetteur publie faux (`PODD`, `AMN`, `RPRX`, `SDOT`, `LQDT`) gardent leurs montants.
- **C4** : chaque nom changé du panel neuf est relu : seul un appel de note est parti.
- **C5** : moins d'une seconde de plus par circulaire.
- **Refus** : un seul montant sous un intitulé qui n'est pas le sien, ou à une autre personne. Une règle retouchée
  après lecture du panel se juge sur un panel de plus.

Panel neuf : 240 circulaires du 4 mars au 2 juin 2024, une par société, tirées à tour de rôle de treize semaines par la
recherche plein texte de D203-23 (`"Fees Earned or Paid in Cash" "Summary Compensation Table"`). La liste est figée dans
`administrateurs-sans-case-panel.json` avant lecture. Les gels sont de 2025 et 2026 : une société peut s'y retrouver,
jamais la même circulaire.

## Grilles gelées (lues avant d'écrire les critères)

2 471 grilles, 2 299 servies. 90 lignes complétées chez 17 sociétés, toutes relues et justes, aucun montant servi changé :
`SOLS` et `ARCT` retrouvent leurs jetons et leurs attributions, `SHO` ses actions ; `OSTX` (« Fair value of options
granted »), `GLOO`, `ZOMDF`, `WGS`, `XHR`, `PRDO`, `NNI`, `CIZN`, `MCFT`, `RNGR`, `BNC`, `UNF` sous l'intitulé de l'émetteur.
Noms : 209 nettoyés dans 71 grilles (`MSFT`, `VZ`, `C`, `MS`…), aucun nom abîmé.
