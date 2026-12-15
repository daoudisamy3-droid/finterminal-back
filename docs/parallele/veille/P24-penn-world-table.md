# Penn World Table — RETENU SOUS CONDITION

Mesuré le 2026-12-15.

## Ce qui a été appelé

| URL | code HTTP | octets reçus | content-type | commande exacte |
|---|---|---|---|---|
| `https://dataverse.nl/api/access/datafile/354098` | 200 | **3 452 645** | **`application/x-stata-14`** | `curl -sSL -m 180 -o pwt.xlsx -w 'code=%{http_code} octets=%{size_download} type=%{content_type}\n' '<URL>'` |

**Piège mesuré** : l'identifiant visait une version XLSX, le serveur a servi un fichier **Stata** (`application/x-stata-14`). Le nom local `pwt.xlsx` est donc trompeur ; seule la lecture du fichier le révèle. Lu avec `pandas.read_stata`.

## Ce que le fichier contient vraiment

- **12 810 lignes × 52 colonnes.**
- **183 pays distincts (`countrycode`).**
- **Année minimale : 1950. Année maximale : 2019.** → C'est la **PWT 10.01**.
- France (`FRA`) : **70 lignes**, et pour chaque variable testée, 70 observations non nulles :

| variable | n | première observation | dernière observation |
|---|---|---|---|
| `rgdpe` (PIB réel, côté dépenses, PPA 2017) | 70 | 1950 = 325 814,25 | 2019 = 3 018 884,75 |
| `rgdpna` (PIB réel, comptes nationaux) | 70 | 1950 = 372 406,8125 | 2019 = 2 965 338,5 |
| `pop` (population, millions) | 70 | 1950 = 42,54991346993384 | 2019 = 67,351247 |
| `hc` (indice de capital humain) | 70 | 1950 = 2,1835975646972656 | 2019 = 3,230137348175049 |

Les 52 colonnes couvrent PIB (plusieurs concepts), population, emploi, heures travaillées, capital humain, stock de capital, PTF, parités de pouvoir d'achat, parts de la dépense — une matière bien plus riche que Maddison, sur une profondeur bien plus courte.

## Conditions d'usage

**AUCUNE CONDITION LUE.** Même situation que Maddison : téléchargement par identifiant Dataverse direct, aucune page de licence servie dans cet appel.

**Je n'écris aucune licence pour la PWT.** À lire avant tout service : la page de dépôt Dataverse du jeu et `https://www.rug.nl/ggdc/productivity/pwt/` (que DBnomics donne comme `terms_of_use` du fournisseur `GGDC`, et que je n'ai pas appelée).

## Les trois portes

- **Porte A — Accès : OUVERTE.** Aucune clé, aucune carte, aucun téléphone, aucune détection de robot.
- **Porte B — Utilité : OUVERTE.** 183 pays × 52 variables × 1950-2019 : la matière comparative la plus dense du panel pour un atlas des pays.
- **Porte C — NON MESURÉE.**

## La note sur 20

| critère | note | justification mesurée |
|---|---|---|
| Utilité /5 | 4 | 183 pays, 52 variables, 1950→2019 mesuré ; **mais la dernière année est 2019**, soit 7 ans de retard sur aujourd'hui |
| Licence /3 | **non mesuré** | aucune page de conditions appelée |
| Poids des dépendances /3 | 1 | Format **Stata** : impose `pandas` (ou `pyreadstat`) pour lire, là où un CSV n'imposerait rien |
| Maintenance /2 | 1 | PWT 10.01, dernière année 2019 ; publication pluriannuelle |
| Tests et CI /2 | 1 | Pas de client officiel ; fournisseur `GGDC` de DBnomics indexé le jour même |
| Provenance /2 | 2 | Groningen Growth and Development Centre + UC Davis, référence académique |
| Doublon /2 | 2 | Aucun |
| Coût réseau /1 | 1 | 3,45 Mo une fois, puis cache |
| **Total** | **la note ne se totalise pas** | le critère Licence est **non mesuré** ; sous-total des critères mesurés : **12 sur 17** |

## Décision

**RETENU SOUS CONDITION**, et avec une réserve d'usage : la PWT s'arrête en **2019** — elle sert à l'histoire comparée, jamais à l'état courant d'un pays. Condition préalable identique à Maddison : lire et écrire la licence. Condition technique : le fichier servi est du Stata, pas du XLSX ; prévoir `pandas` ou convertir une fois pour toutes en CSV ou Parquet à l'ingestion.

## Ce que cette fiche ne prouve pas

- **Elle ne prouve rien sur la licence.**
- L'identifiant `354098` n'a pas été rattaché à une page de dépôt lue : que ce soit bien la PWT 10.01 est déduit du contenu (183 pays, 1950-2019, 52 colonnes), pas d'une métadonnée de publication lue.
- Les unités (`rgdpe` en millions de dollars PPA 2017, `pop` en millions) viennent de la convention connue de la PWT, **pas d'une lecture des libellés de variables du fichier**.
- Une version plus récente (PWT 11) peut exister sans que je l'aie cherchée : je n'ai pas appelé la page du projet.
