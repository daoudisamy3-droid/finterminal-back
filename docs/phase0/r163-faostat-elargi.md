# R163 (P22-13) — FAOSTAT élargi : orge, coton, huiles de soja et de colza, élevage

Rejouable, sans réseau : `python -m scripts.measure_r163_faostat_elargi` (`--freeze` écrit
`docs/phase0/r163-faostat-elargi.json`, la mesure, et `r163-faostat-elargi-panel.json`, le
panel des sept que les tests rejouent). Même archive que R153/R154 (publiée le 2026-12-31,
SHA-256 `063a7319…fa0d1`, `docs/phase0/p22-faostat.md`) : aucune source neuve. Les critères
C1 à C5 et la règle de résolution sont dans l'en-tête du script, poussés **avant** la lecture
(premier commit de la branche `lot/r163-faostat-elargi`).

## La règle, écrite avant la lecture

Sept badges (R157, graphique 5 « production par pays ») : orge, coton, huile de soja, huile de
colza, bœuf, porc, volaille. Pour chacun, une liste **ordonnée** de noms FAOSTAT ; le premier
présent sous l'élément `Production`, en tonnes, est retenu. Le **produit échangé** passe avant
la culture brute, et une culture déjà servie n'est **jamais** un repli (l'huile de soja ne se
replie pas sur `Soya beans`, déjà servie par `soja`). Volaille : le poulet seul.

## Ce que la lecture a rendu

| badge | nom FAOSTAT retenu | dernière année | 1er pays (dernière année) | monde |
|---|---|---:|---|---:|
| orge | `Barley` | 2025 | Russie 19 666 152 t (`A`) | 151 844 515 t |
| coton | `Cotton lint, ginned` | **2024** | Chine continentale 6 160 000 t (`A`) | 27 081 239 t |
| huile de soja | `Soya bean oil` | **2024** | Chine continentale 18 109 300 t (`X`) | 60 984 874 t |
| huile de colza | `Rapeseed or canola oil, crude` | **2024** | Canada 4 838 324 t (`A`) | 31 417 583 t |
| bœuf | `Meat of cattle with the bone, fresh or chilled` | 2025 | États-Unis 11 838 716 t (`A`) | 70 755 737 t |
| porc | `Meat of pig with the bone, fresh or chilled` | 2025 | Chine continentale 59 380 000 t (`A`) | 128 697 121 t |
| volaille | `Meat of chickens, fresh or chilled` | 2025 | États-Unis 21 773 000 t (`A`) | 136 587 226 t |

Les sept se résolvent sur le premier nom de leur liste (C1 7/7), tous depuis 1961 pour le monde,
dix pays distincts, aucun composite (C5). Le poulet fait **88,3 %** de `Meat, Poultry` (monde,
2025) : l'agrégat, relevé à titre d'information, n'est pas servi. Les viandes sont en poids de
carcasse (« with the bone »).

## Ce que la mesure a trouvé — et qui aurait cassé le job entier

1. **Trois produits s'arrêtent en 2024, un an avant le fichier.** La fibre de coton et les deux
   huiles (des produits transformés) n'ont aucune valeur 2025. La règle de R154 classe sur la
   dernière année **du fichier** : zéro pays classé (C2 faux à la première sortie), et
   `parse_archive` lève alors `FaostatFormatError` pour le **panel entier** — le chargement
   quotidien serait sorti en échec sur les quinze produits, pas seulement sur ces trois.
   **Correction, écrite dans le script après la première sortie** : le classement se fait sur
   la dernière année **du produit**, ce que la route faisait déjà (`ranking_year`). Les huit de
   R153 ont 2025 : leur panel est identique au gel de R153, valeur par valeur (test). La
   première sortie est gardée hors dépôt.
2. **Les huiles, des chiffres d'organisation externe.** Sur les dix premiers pays de 2024, 4
   (soja) et 5 (colza) portent le drapeau `X` (valeur d'une organisation extérieure), dont la
   Chine pour les deux. Le drapeau voyage avec la valeur.
3. **Le défaut à quinze ne tient plus sous le plafond** (C4) : **250 220 octets** servis pour
   204 800 ; les huit d'avant pesaient 136 706. Chaque produit seul : 16 251 (huile de colza) à
   19 357 octets (canne à sucre) (C3). La conséquence, **fixée avant la mesure**, s'applique :
   la route n'a jamais servi une ligne en production (table vide, D312) et aucun écran ne la
   lit (F203 bloquée), donc sans `crop` elle rend un **refus nommé** (422 `crop_required`, les
   clés connues) plutôt qu'une réponse que le relais MCP ne porterait pas. Décidé après la
   mesure, et dit comme tel : **huit produits au plus par appel** (`too_many_crops`), les huit
   plus lourds tenant sous 80 % du plafond (test sur l'extrait réel).

## Les mesures

| | |
|---|---|
| lecture en flux de l'archive entière | 27,5 s, 4 288 090 lignes |
| panel des quinze | **10 218 lignes** (5 533 des huit + 4 685 des sept) |
| un produit seul, servi | 16 251 à 19 357 octets |
| les quinze, servis | 250 220 octets (plafond 204 800) |

## Ce que ça change dans le code

- `app/services/faostat_production.py` : sept clés de plus, **un seul nom FAOSTAT chacune**
  (deux noms mêleraient fibre et graine de coton sous une clé), classement sur l'année du produit.
- `app/routes/faostat_production.py` : `crop` obligatoire, huit au plus, refus nommés.
- `scripts/refresh_faostat_production.py` : un panel stocké sous une **autre liste de produits**
  se recharge même à `ETag` égal. Sans ça, si D312 est levée avant cette fusion, la table se
  chargerait sur les huit, garderait l'`ETag` du 2026-12-31, et les sept attendraient la
  prochaine republication de la FAO, des mois. Plancher du panel : 9 000 lignes (10 218 mesurées).
- `tests/fixtures/faostat/` : extrait réel régénéré par `python -m scripts.build_faostat_fixture`
  (352 Ko, 57 zones), qui prend lui aussi les 11e et 12e pays sur l'année du produit.

## Ce que ça ne fait pas

- Rien n'est servi en production tant que D312 n'est pas levée (`cron-bis` tourne un code
  d'avant le 01/01) : relu au MCP le 2027-01-02, `commodities_faostat_production(crop="ble")`
  rend `no_rows`.
- Le catalogue de R157 (`docs/phase0/p22-catalogue-badges.md`) n'est pas rejoué : c'est un gel
  daté ; les sept cases passeront de « non mesuré » à « branché, vide » puis « servi » au
  prochain relevé.
- Pas d'écran : la ligne F203 montrera les quinze produits.
