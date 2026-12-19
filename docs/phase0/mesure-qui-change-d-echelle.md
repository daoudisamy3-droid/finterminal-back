# D220-4 — une mesure qui change d'échelle au milieu d'une circulaire

Sonde : `python -m scripts.measure_mesure_qui_change` (circulaires déjà lues à D220-3),
`--fetch companyfacts.zip` puis `--panel neuf` (rapports annuels : archive de la SEC du
2026-11-23 ; circulaires de 2024 : lues une à une à la SEC).

## 1. Ce qui est relevé

Haemonetics publie son chiffre d'affaires ajusté sur cinq exercices : trois en dollars,
2025 et 2026 en milliers (1 363 800 et 1 317 100 pour des milliards). La règle de D220-3
compare la série entière aux rapports annuels : les trois exercices justes protègent les
deux faux.

Sur les 1 201 dernières circulaires, déjà lues, 17 séries non retirées portent un rapport
de 90 ou plus entre deux exercices. Quatre sont fausses : Haemonetics, Alto Ingredients
(2024 et 2025 en milliers), CarMax (635 en 2026, en millions) et Mosaic (quatre exercices
en millions, 2025 en dollars). Les autres sont de vraies années creuses (Twilio, Expand
Energy, TG Therapeutics) ou des pourcentages (Annaly, Hecla).

## 2. Règle

Chaque exercice est rapporté au plus gros montant de son rapport annuel (ventes, résultat
d'exploitation, résultat avant impôt). Des exercices sont retirés si :

1. ils sont séparés des autres d'un facteur 50 au moins (100 d'abord : Alto, à 88,
   échappait ; changé sur les circulaires déjà lues, avant le panel neuf) ;
2. les autres sont bien des dollars : leur plus grande part va de 1 % à 200 % ;
3. ramenés de mille ou d'un million, ils retombent tous parmi les autres, de la moitié de
   la plus petite part au double de la plus grande ;
4. aucun d'eux n'est égal, à 1 % près, à un montant de son rapport annuel.

## 3. Critères, écrits avant d'ouvrir le panel neuf

Panel neuf : la circulaire déposée en **2024** par chacune de ces sociétés (la dernière de
l'année). Documents jamais lus, mais leurs exercices 2021 à 2023 recoupent ceux des
dernières : ce n'est pas un tirage de sociétés nouvelles. Prévu d'abord : toutes les
circulaires précédentes, par l'archive. Elle ne garde que la dernière de chaque société ;
panel redéfini avant d'en lire une.

- **C1** — aucune mesure égale à un montant du rapport annuel du même exercice n'est retirée.
- **C2** — chaque circulaire nouvellement touchée est relue. Au plus une erreur ; au-delà,
  la règle n'est pas livrée.
- **C3** — chaque série gardée malgré un facteur 50 est nommée et relue ; les fausses sont comptées.
- **C4** — aucun exercice retiré par D220-3 ne redevient servi.
- **C5** — au moins cinq circulaires touchées hors des quatre sociétés du §1 ; sinon la
  preuve est dite mince.
- **C6** — aucune lecture réseau de plus.

## 4. Premier panel neuf : 2024, une erreur sur deux

1 148 circulaires demandées, 1 024 lues (100 sans fichier de données, 24 sans mesure). Deux
touchées, relues dans leur texte :

- **NWPX Infrastructure** : juste. Résultat avant impôt « in thousands », 25 634 et 15 158
  balisés en dollars, les deux exercices suivants à la bonne échelle.
- **BioCryst** : **erreur**. Les ventes d'Orladeyo en 2020, « 133 » en milliers, valent bien
  133 000 $ : le médicament est sorti en décembre.

C2 tolérait une erreur. Une sur deux n'est pas livrable : la règle change.

5. Un montant rond au millier est déjà en dollars ; les exercices ne sont retirés que si l'un
   d'eux au moins ne l'est pas (1 363 800, 25 634, 635).

Le sens contraire (des exercices mille fois trop **grands**), jamais observé, est retiré de la
règle. Les quatre sociétés du §1 et NWPX restent touchées.

## 5. Second panel neuf, défini avant lecture

La circulaire déposée en **2023** par les mêmes sociétés (`--panel neuf2`), exercices 2020 à
2022. Mêmes critères, C2 durci : **aucune** erreur. Une erreur, et rien n'est livré. C5 se
compte sur les deux panels neufs ensemble.

## 6. Résultat (lecture du 2026-12-19)

| | dernières (servies, lues avant la règle) | 2024 | 2023 |
|---|---|---|---|
| circulaires lues | 1 201 | 1 024 | 964 |
| **touchées par la règle finale** | **4** | **1** | **0** |
| erreurs | 0 | 0 (une avant la garde du §4) | 0 |
| gardées malgré un facteur 50 | 28 | 18 | 10 |

En 2023 : 1 128 demandées, 132 sans fichier de données, 32 sans mesure.

- **C1**, **C4**, **C6** tiennent.
- **C2** tient : aucune erreur en 2023. Les quatre circulaires servies ont été relues dans leur
  texte : Haemonetics « Adjusted Revenue ($ in thousands) », CarMax « ($ Millions) », Alto
  « (in thousands) », Mosaic 2 202 à côté de 2 345 millions. La colonne entière y est dans la
  même unité : seul le balisage change d'un exercice à l'autre.
- **C3** : gardées à tort, Hertz 2023 (561, en millions ; ramené, il tombe sous la moitié des
  autres), Covenant 2023 (2 080 pour un bénéfice par action de 2,08), Chimera 2023 (192 759, une
  autre mesure en milliers, parmi des pourcentages), Capital Southwest (15,7 puis 0,135).
- **C5 ne tient pas : la preuve est mince.** Un seul cas juste hors des quatre sociétés qui ont
  fait la règle (NWPX), sur 1 988 circulaires neuves. Ce que les panels montrent bien, c'est
  qu'elle ne retire pas de vrai montant : 28 séries à fort écart y restent servies.

## 7. Ce qui est servi

Les exercices en cause sortent à `null`, nommés par `scale_errors`, sans recalcul ; les autres
restent. Le champ n'est affiché nulle part à l'écran. Le reste : D220-5.
