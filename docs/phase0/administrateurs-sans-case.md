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

## Résultats (2026-12-19)

252 circulaires lues à la SEC (12 témoins, 240 neuves), aucune en erreur. Règle non retouchée, ni après les gels ni
après le panel.

| Critère | Résultat |
|---|---|
| C0 | tenu : `ARCT` sept lignes rangées, une seule hors total (Slaoui, 500 $) ; `FEMY` et `NAII` sous leur intitulé ; quatre noms nets |
| C1 | tenu : aucun montant servi ne change, sur 1 730 lignes en direct et 16 775 gelées |
| C2 | **sans objet : aucune ligne complétée sur les 240 circulaires neuves.** Ce panel prouve que la règle n'invente rien, pas qu'elle range bien |
| C3 | tenu : `PODD`, `AMN`, `RPRX`, `SDOT`, `LQDT` inchangés |
| C4 | tenu : 18 noms changés chez six sociétés, seul l'appel de note est parti |
| C5 | tenu : 0,01 s |

Ce qui montre que la règle range bien, ce sont les grilles gelées : 76 lignes chez 14 sociétés que personne ne
connaissait quand elle a été écrite, toutes justes. Mais elles ont été lues avant que les critères soient posés : c'est
une preuve moins forte qu'un panel neuf.

Relu par la vraie route : `ARCT`, `FEMY`, `SOLS` (8 lignes retrouvent jetons et actions), `SCHW` ; `TMDX` inchangé.

## Limites

- Tout ou rien par ligne : chez `SHO`, deux administrateurs ont en plus un don égalé, donc leurs actions sont dans
  `unclassified` quand celles des six autres sont dans leur case.
- Un tableau en milliers dont aucun montant n'atteint mille (« 105 ») n'est pas relu : `null`.
- Un intitulé est servi tel quel, même s'il dit peu seul : « OTHER » (`MCFT`).
- L'écran ne montre pas encore `unclassified` pour les administrateurs : F149. Les montants rangés dans leur case, si.
- Non faits, à D210-9 : les tableaux vides, les dirigeants de `WAB`, `GETY`, `AMN`, et les sociétés dont plusieurs
  administrateurs restent hors de leur total.
