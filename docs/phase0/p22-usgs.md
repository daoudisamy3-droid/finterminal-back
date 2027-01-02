# R156 (P22-6) — l'USGS, production et réserves des métaux : Phase 0

Rejouable : `python -m scripts.measure_p22_usgs --fetch` (une fois), puis
`python -m scripts.measure_p22_usgs --freeze` → `docs/phase0/p22-usgs.json`. Les critères
sont dans le docstring du script, poussés dans un commit **avant** d'ouvrir le jeu
(`git log` de la branche). Rien dans `app/`.

## Le jeu, tel que lu (C1, C2)

- **Joignable, mais lent** : la recherche ScienceBase a répondu en 200 au bout de **38 s**
  (un premier essai à 25 s a expiré, un second à 90 s a passé) ; le script prend donc un délai
  de 170 s. Aucun refus. R108 avait lu 403 sur les « séries historiques » et un PDF de 10,4 Mo :
  **ce n'est plus le cas pour le jeu de données**, qui est un CSV.
- Adresse relevée **au catalogue**, pas mémorisée : « Mineral Commodity Summaries 2026 Data
  Release », fichier `MCS2026_Commodities_Data.csv`, **3 189 010 octets**, 8 886 lignes, SHA-256
  `582a0aa2…affe` (téléchargé le 2027-01-02).
- **Licence : domaine public, en toutes lettres sur la fiche** : « This work is marked with the
  Creative Commons Zero v1.0 Universal (CC0-1.0) public domain dedication ». DOI
  `10.5066/P1WKQ63T`. Date que la fiche se donne : **publication 2026-02-06**, période couverte
  2025-01-01 → 2025-12-31.
- Différence avec R155 : ici la republication est permise (CC0), pas seulement l'usage interne.

## Ce que le fichier sert, métal par métal (C3)

Une ligne = un pays, une statistique (production ou réserves), une année, une valeur. Les
agrégats (« World total », « Other countries ») ne sont jamais comptés comme des pays.

| métal (nom USGS) | pays avec production | pays avec réserves | cases non numériques | verdict |
|---|---:|---:|---|---|
| cuivre (Copper) | 17 (raffiné) / 14 (mine) | 14 | 9 tirets (pas de production déclarée) | **servable** |
| aluminium (Aluminum) | 12 (fonderie) | **0 sous ce nom** | — | **servable, production seule** |
| nickel | 9 | 9 | — | **servable** |
| zinc | 10 | 9 | 1 `NA` | **servable** |
| minerai de fer | 17 | 17 | — | **servable** |
| lithium | 9 | 10 | 2 `W` (États-Unis, retenu) | **servable** |
| or | 13 | 13 | — | **servable** |
| argent | 14 | 12 | 2 `NA` | **servable** |

- **Aluminium : les réserves existent, sous un autre nom.** L'USGS les range sous « Bauxite »
  (13 pays avec réserves, 20 lignes par année), pas sous « Aluminum ». Le critère C3 apparie par
  nom de produit, donc le verdict de la sonde reste « production seule » ; **la réserve de
  bauxite est à servir comme telle, avec son nom de minerai**, pas comme une réserve d'aluminium.
- **Les cases retenues sont rares** : 2 `W` (lithium, États-Unis), 1 `NA` (zinc), 2 `NA` (argent),
  9 tirets (cuivre). Elles se servent `null` avec leur raison (`retenu par l'USGS`,
  `non disponible`, `pas de production déclarée`), jamais 0. Un test le verrouille.
- **Le cuivre porte deux jeux** : production de mine et production de raffinerie, à ne pas
  additionner. L'unité change par métal (milliers de tonnes, tonnes, millions de tonnes pour les
  réserves de minerai de fer) : elle est portée par la ligne.

## La profondeur (C4) : un instantané, pas une série

- **Production par pays : deux années seulement** (2024, 2025, la seconde est une estimation).
- **Réserves par pays : une seule année** (2025).
- **Aucune série de dix ans ou plus par pays.** La seule série longue du fichier est américaine et
  courte : les **prix annuels moyens des États-Unis, 2021-2025** (cinq points) — cuivre (COMEX,
  LME, producteur), aluminium (lingot), nickel et zinc (LME), minerai de fer (valeur unitaire
  minière), lithium (carbonate, dollars réels), or et argent. Ce sont des prix **annuels
  américains**, pas un cours de marché.
- Les éditions d'avant 2026 sont publiées **par produit** (un élément de catalogue par métal,
  fichiers `…_salient.csv` et `…_world.csv`) ; remonter dans le temps demande une lecture par
  métal et par année d'édition : un lot à part, **non mesuré ici**.

## Taille (C5)

Les huit métaux, production et réserves par pays : **23 239 octets** au format servi (JSON
compact), soit **11 %** du plafond MCP de 200 Ko ; le plus lourd, le minerai de fer, 8 783 octets.

## Cadence (C6)

Une édition par an, la dernière publiée le **2026-02-06**. Un `HEAD` par semaine sur l'adresse
du fichier suffit à voir une édition neuve ; le nom du fichier porte l'année (`MCS2026_…`), donc
une édition neuve est aussi une adresse neuve, à relever sur le catalogue comme le fait `--fetch`.

## Ce que ça change pour la suite

- **Les « graphiques par pays » des badges métaux sont servables** sous CC0, mais en
  **instantané** (deux années de production, une de réserves) : un classement des pays
  producteurs, pas une courbe. Le dire à l'écran.
- Le graphique « prix de très long terme » du catalogue S20 **n'y gagne rien** : cinq points
  américains.
- À arbitrer par R157 : faut-il un lot « USGS » (un jeu, huit métaux, ~23 Ko, un cron annuel),
  et faut-il lire les éditions anciennes par produit pour obtenir une série ?
- Non touchés : les réserves d'or des banques centrales (R149-2, FMI).

## R162 — le jeu servi, mesuré sur le fichier entier

Rejouable, hors réseau : `python -m scripts.measure_r162_usgs_servi` (le fichier de R156,
empreinte vérifiée contre `meta.json`, chargé par le VRAI job dans un SQLite, lu par la VRAIE
route) → `docs/phase0/r162-usgs-servi.json`.

- **526 cases mondiales** pour neuf produits (les huit de S20 et la bauxite, sous son nom de
  minerai) ; aucune case en double sur (produit, pays, statistique, détail, année).
- **36 cases sans valeur numérique, toutes nommées, aucune à 0** : 27 tirets
  (`none_reported`), 4 `W` (`withheld_by_usgs`, lithium et bauxite des États-Unis), 3 `NA`,
  et **2 bornes basses que R156 n'avait pas vues** : les réserves de nickel des « Other
  countries » (`>9,100,000`) et du monde (`>140,000,000`). R156 les classait « texte » ;
  R162 les sert `value: null`, `absent_reason: lower_bound_only`, borne dans `lower_bound`.
- **Le total mondial n'est publié que sous un détail à part** (« Mine production: rounded »,
  « …, rounded » pour le minerai de fer) : **33 `World total` sur 33**. La route le replie
  dans sa série de base, marqué `rounded: true` ; la table garde le détail tel que publié.
- L'aluminium porte aussi sa **capacité de fonderie** (`Capacity`, 28 cases), servie telle quelle.
- **Taille servie : 52 580 octets** pour les neuf produits (JSON compact), **26 % du plafond
  MCP** ; le plus lourd, le minerai de fer seul, 12 908 octets. 33 séries servies.
- Cadence : troisième étape du job hebdomadaire `worldbank_wdi` (mercredi 04:30 UTC), aucun
  service Railway neuf ; seuil d'âge 10 jours sur le jour de la vérification.
