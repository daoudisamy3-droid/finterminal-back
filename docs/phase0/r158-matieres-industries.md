# R158 (P22-8) — la table matière → industrie du screener, vérifiée sur le servi

Rejouable, sans réseau : `python -m scripts.measure_r158_matieres_industries` (puis
`--freeze` → `docs/phase0/r158-matieres-industries.json`). Critères C1 à C6 dans le
docstring, commités **avant** la lecture des effectifs au MCP (commit `5e72c7c3` de la
branche) ; la décision D1, prise **après**, y est écrite comme telle. Sources figées :

| gel | contenu | origine |
|---|---|---|
| `sic-fama-french-gel.json` | libellés des plages SIC de `Siccodes48` | déjà commité (FF48, arbitrage `#385`) |
| `r158-gics-gel.json` | les 16 définitions de sous-industries GICS citées | classeur MSCI « GICS structure and definitions, effective close of 17 March 2023 », SHA-256 `344cc4d3…4e6e59`, lu le 2027-01-02 |
| `r158-financedatabase-categories.json` | la liste publiée des industries de FinanceDatabase | `scripts/categories.json` du dépôt `JerBouma/FinanceDatabase` (MIT, dernier commit 2027-01-01), lu le 2027-01-02 |
| `r158-screener-mcp.json` | options du screener, totaux par industrie, lignes par code SIC | MCP FinTerminal, 2027-01-02 entre 03:50 et 04:00 UTC |

Les lignes par code SIC viennent de `screener(ff48=…, country="all", mic="all")` pour les
neuf industries FF48 touchées (Oil, Util, Coal, Gold, Mines, Agric, Food, Chems, Txtls) :
chaque page est complète (lignes rendues = `total` servi). Six réponses sont arrivées en
fichier, trois en ligne (Coal 12, Agric 23, Txtls 7), recopiées champ par champ dans
`mesures/` puis dans le gel. `Util` dépassait le plafond de 200 Ko (216 750 octets) : lu en
deux pages de 100.

## Ce que la mesure a tranché

**1. Le screener ne parle pas GICS.** La colonne `industry` vient de FinanceDatabase, qui
l'écrit lui-même : « Equities are classified in this database's own three levels […] All
categorizations in the database are independently developed ». 99 libellés servis, dont
75 dans sa liste publiée ; les 24 autres sont des restes d'un ancien classement, et les
trois qui portent un nom GICS exact sont presque vides :

| libellé GICS exact | lignes, monde | jumeau FinanceDatabase | lignes, monde |
|---|---:|---|---:|
| Metals & Mining | 49 | Mining & Metals | 8 451 |
| Oil, Gas & Consumable Fuels | 22 | Oil, Gas & Fuels | 3 117 |
| Textiles, Apparel & Luxury Goods | 3 | — | — |

Et C4 le confirme : **0 à 2,9 %** des sociétés que les plages SIC rangent sous le pétrole,
le charbon ou l'or portent ces libellés. Sans `mic="all"`, le piège est pire : sur les
places américaines, « Textiles, Apparel & Luxury Goods » rend **0** ligne. D'où **D1** : un
libellé ne sert de filtre que s'il figure AUSSI dans la liste publiée de FinanceDatabase.
La règle tient à une liste publiée, pas à un seuil choisi sur le résultat. Restent
« Food Products » (2 662 lignes), « Chemicals » (3 061) et « Gas Utilities » (351), dont le
nom est commun aux deux classements ; C4 y trouve **79 à 90 %** des sociétés des plages SIC
du même badge (8,6 % seulement pour le gaz, dont les plages sont surtout des producteurs
pétroliers).

**2. La SEC ne range pas les mineurs par métal.** Les plages de `Siccodes48` qui nomment un
métal — minerai de fer (1010-1019), cuivre (1020-1029), plomb et zinc (1030-1039), bauxite
(1050-1059) — sont **vides**, comme les liquides de gaz naturel (1320-1329) et le café
torréfié (2095). Les 82 lignes de FF48 `Mines` sont toutes sous 1000 « Metal mining »
(Rio Tinto, Freeport-McMoRan, Southern Copper, BHP, Vale), 1090 ou 1400. Une plage vide est
une erreur de la table (C3), pas une absence de sociétés : elle en sort.

**3. Le compte.**

| | badges |
|---|---:|
| badges avec un graphique 12 | 33 |
| servis après R158 | **25** |
| dont servis avant (R157) | 2 (charbon, or) |
| **cases neuves** | **23** (annoncées : 30) |
| case perdue | 1 : le minerai de fer, que R157 servait par « Steel Works Etc », un libellé qui ne nomme pas le minerai |
| sans ligne | 8 : cuivre, aluminium, zinc, minerai de fer, nickel, lithium, platine, palladium |

Le catalogue de R157, rejoué avec la table : **113 cases servies** sur 468 (91 avant),
**177 jamais cherchées** (199 avant).

## La table livrée (`app/services/matieres_industries.py`)

61 lignes pour 25 badges. Chaque ligne porte sa phrase publiée, son `role` (production,
transformation, distribution) et sa `precision` : **`nommee`** quand la phrase porte le nom
de la matière, **`famille`** quand elle ne porte qu'un mot de famille. Le front ne doit pas
les présenter de la même façon : les 14 sociétés de « Agricultural production - crops »
(Dole, Del Monte, Alico…) ne cultivent pas du cacao.

| badges | lignes SIC (sociétés au gel) | ligne industrie | précision |
|---|---|---|---|
| pétrole WTI, Brent | 1310-1319 « Crude petroleum & natural gas » (87), 2900-2912 « Petroleum refining » (17) | — | nommée |
| gaz (É.-U., Europe) | 1310-1319 (87), 4920-4922 (20), 4923 (6), 4924-4925 (15) | Gas Utilities (351) | nommée ; industrie : famille |
| charbon | 1200-1299 « Bituminous coal and lignite mining » (12) | — | nommée |
| or, argent | 1040-1049 « Gold & silver ores » (69) — les deux ensemble, la source ne les sépare pas | — | nommée |
| 10 cultures | 0100-0199 « Agricultural production - crops » (14) ; céréales + 2040-2046 (6), sucre + 2060-2063 (4), coton + 2200-2269 (5), palme + 2070-2079 (5) | Food Products (2 662) | famille, sauf sucre 2060 |
| huiles de soja, de colza | 2070-2079 « Fats and oils » (5) | — | famille |
| bœuf, porc, volaille | 0200-0299 « livestock » (2), 2010-2019 « Meat products » (8) | Food Products (2 662) | famille ; volaille : nommée (GICS « poultry ») |
| urée, phosphates, potasse | 2870-2879 « Agriculture chemicals » (11) | Chemicals (3 061) | famille ; potasse : nommée (GICS « potash ») |

Une ligne `industry` rend **l'industrie entière** (`portee: "industrie_entiere"`) : le
screener ne filtre pas la sous-industrie GICS citée.

## Ce qu'elle ne fait pas

- **Rien n'est servi de neuf** : aucune route, aucun outil MCP. La table alimente le
  graphique « entreprises » des badges, à brancher au front (S20).
- Les lignes SIC ne couvrent que les **déposants SEC** (le code SIC n'existe pas ailleurs) ;
  le filtre `sic` du screener est exact, une plage s'appelle code par code (codes présents
  dans le gel).
- Aucun lien de **consommation** (compagnies aériennes et kérosène, etc.) : aucune phrase
  publiée lue ici ne le nomme.
- Aucun jugement : une ligne dit où chercher, jamais quelle société retenir.
- **Lot suivant pour les 8 métaux** (`entreprises_metaux` dans le catalogue) : un
  classement qui nomme le métal, à chercher ; ni la SEC ni FinanceDatabase n'en donnent un.
