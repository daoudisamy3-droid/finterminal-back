# Perspectives de la population mondiale de l'ONU (UN WPP) — RETENU (fichiers en vrac) / API ÉCARTÉE

Mesuré le 2026-12-15.

## Ce qui a été appelé

| URL | code HTTP | octets reçus | content-type | commande exacte |
|---|---|---|---|---|
| `https://population.un.org/dataportalapi/api/v1/indicators` | 200 | 98 515 | `application/json; charset=utf-8` | `curl -sS -m 90 -o un_wpp.json -w 'code=%{http_code} octets=%{size_download} type=%{content_type}\n' '<URL>'` |
| `.../api/v1/locations?pageSize=1` | 200 | 291 | `application/json; charset=utf-8` | idem |
| `.../api/v1/data/indicators/49/locations/250/start/1950/end/2100` | **401** | **0** | — | idem |
| `.../api/v1/data/indicators/49/locations/250/start/2020/end/2024?format=json` | **401** | **0** | — | idem — **rejoué avec une autre plage de dates et le paramètre `format`, même refus** |
| idem, en-têtes affichés (`curl -D`) | **401** | 0 | — | en-têtes de réponse : `HTTP/1.1 401 Unauthorized`, `Content-Length: 0`, **`WWW-Authenticate: Bearer`** |
| `https://population.un.org/wpp/assets/Excel%20Files/1_Indicator%20(Standard)/CSV_FILES/WPP2024_Demographic_Indicators_Medium.csv.gz` | 200 | **16 557 272** | `application/x-gzip` | `curl -sSL -m 300 -o wpp_demo.gz -w '...' '<URL>'` |

**Piège mesuré, de la famille EDINET** : le portail de données de l'ONU sert ses **métadonnées** sans clé (200, 98 Ko d'indicateurs ; 200, liste des 300 lieux) mais refuse ses **données** par un `401` avec **0 octet** et un en-tête `WWW-Authenticate: Bearer`. Un test qui n'appelle que `/indicators` conclut que l'API est ouverte. Elle ne l'est pas.

## Ce que le fichier contient vraiment

**Métadonnées de l'API (accessibles)** : `total: 86` indicateurs (premier : `Contraceptive prevalence: Any method (Percent)`) ; `total: 300` lieux (premier : Afghanistan).

**Fichier en vrac `WPP2024_Demographic_Indicators_Medium.csv.gz` (accessible, 16,56 Mo compressés)** :
- **84 360 lignes.**
- Colonnes lues dans le fichier : `SortOrder, LocID, Notes, ISO3_code, ISO2_code, SDMX_code, LocTypeID, LocTypeName, ParentID, Location, VarID, Variant, Time, TPopulation1Jan, TPopulation1July, TPopulationMale1July, TPopulationFemale1July, PopDensity, PopSexRatio, MedianAgePop…`
- **`Time` minimal : 1950. `Time` maximal : 2101.**
- France (`ISO3_code = FRA`) : **152 observations, première `Time = 1950` → `TPopulation1Jan = 41 651,596` ; dernière `Time = 2101` → `TPopulation1Jan = 68 473,408`.**
- Unité : **milliers de personnes** (41 651,596 milliers = 41,65 millions, cohérent avec la population française de 1950).
- Variante : `Medium` (scénario médian). Le fichier porte `VarID` et `Variant`, donc le scénario est explicite dans la donnée.

Les colonnes `ISO3_code`, `LocTypeName` et `ParentID` donnent directement la hiérarchie géographique d'un atlas.

## Conditions d'usage

**NON MESURÉES.** Aucune page de conditions de `population.un.org` n'a été appelée dans cette campagne. Le champ `terms_of_use` que DBnomics associe au fournisseur `UNDATA` pointe vers `https://data.un.org/Host.aspx?Content=UNdataUse` — **non appelée non plus**.

**Je n'écris aucune licence pour l'ONU.**

## Les trois portes

- **Porte A — Accès : FERMÉE pour l'API de données, OUVERTE pour les fichiers en vrac.**
  - L'API `/data/...` exige un jeton `Bearer` : **la voie API est écartée** tant qu'on n'a pas vérifié que l'obtention du jeton ne demande ni carte ni téléphone. Cette vérification n'a pas été faite.
  - Les fichiers CSV compressés du site WPP sont servis sans aucune authentification : 16,56 Mo de gzip valide (`gzip compressed data`, taille décompressée annoncée dans l'en-tête gzip).
- **Porte B — Utilité : OUVERTE.** 1950→2101, 300 lieux, population totale, par sexe, densité, âge médian : la case démographique de P24, que le terminal n'a pas du tout.
- **Porte C — NON MESURÉE.**

## La note sur 20

| critère | note | justification mesurée |
|---|---|---|
| Utilité /5 | 5 | 84 360 lignes, 1950→2101, 300 lieux, hiérarchie géographique et scénario explicites dans la donnée |
| Licence /3 | **non mesuré** | aucune page de conditions appelée |
| Poids des dépendances /3 | 3 | CSV gzip, lisible avec `gzip` + `csv` de la bibliothèque standard |
| Maintenance /2 | 1 | Révision **WPP 2024** ; le cycle est bisannuel, donc une révision 2026 est attendue mais n'a pas été cherchée |
| Tests et CI /2 | 0 | Pas de client officiel ; l'API officielle, qui serait la voie d'un client, est fermée par jeton |
| Provenance /2 | 2 | Division de la population des Nations unies, source primaire mondiale |
| Doublon /2 | 2 | Aucun |
| Coût réseau /1 | 0 | **16,56 Mo compressés** par fichier, et il faut tout prendre : pas de filtre par pays |
| **Total** | **la note ne se totalise pas** | le critère Licence est **non mesuré** ; sous-total des critères mesurés : **13 sur 17** |

## Décision

**L'API de données est ÉCARTÉE** : `401` avec `WWW-Authenticate: Bearer`, mesuré deux fois sur deux plages de dates différentes. La raison s'écrit : *le portail exige un jeton que je n'ai pas cherché à obtenir, et dont je ne peux donc pas garantir qu'il est gratuit sans carte ni téléphone.*

**Les fichiers en vrac sont RETENUS SOUS CONDITION** : la donnée est là, complète et au bon format, mais la licence n'a pas été lue. À faire avant de servir un chiffre : lire les conditions de `population.un.org`. Condition technique : 16,56 Mo à ingérer en une fois et à stocker localement — on ne requête pas l'ONU à la volée pour une fiche pays.

## Ce que cette fiche ne prouve pas

- **Elle ne prouve rien sur la licence.**
- Elle ne prouve pas que le jeton `Bearer` de l'API soit payant ou qu'il exige une carte : **je n'ai pas essayé d'en obtenir un**. Il est possible qu'il soit gratuit et immédiat, auquel cas la porte A de l'API serait ouverte. C'est à mesurer.
- Un fichier en vrac sur plusieurs dizaines (le site publie aussi les pyramides par âge, la fécondité, la mortalité, les variantes haute et basse) : seule la variante `Medium` des indicateurs démographiques a été mesurée.
- L'indicateur `49` utilisé dans les appels `/data/` n'a pas été identifié dans la liste des 86 : le 401 tombe avant toute validation de l'indicateur, donc ce choix n'a aucune incidence sur le résultat.
