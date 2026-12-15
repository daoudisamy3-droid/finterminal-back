# OCDE — API SDMX `sdmx.oecd.org` — RETENU SOUS CONDITION (porte C non mesurée : conditions illisibles par machine)

Mesuré le 2026-12-15.

## Ce qui a été appelé

| URL | code HTTP | octets reçus | content-type | commande exacte |
|---|---|---|---|---|
| `https://sdmx.oecd.org/public/rest/dataflow/all/all/latest` | 200 | **8 988 015** | `application/vnd.sdmx.structure+xml; charset=utf-8; version=2.1` | `curl -sS -m 120 -o oecd_flows.xml -w 'code=%{http_code} octets=%{size_download} type=%{content_type}\n' '<URL>'` |
| `.../public/rest/data/OECD.SDD.NAD,DSD_NAMAIN1@DF_QNA_EXPENDITURE_NATIO_CURR,1.1/Q..FRA...B1GQ......?...` | **403** | 51 | `text/plain` | corps : `Not enough key values in query, expecting 13 got 12`. **Un 403 qui n'est pas un refus d'accès mais une erreur de requête.** |
| `.../public/rest/data/OECD.SDD.NAD,DSD_NASEC10@DF_TABLE11,1.1/A.FRA.......?dimensionAtObservation=AllDimensions` | **403** | 50 | `text/plain` | corps : `Not enough key values in query, expecting 13 got 9` — **rejoué avec une autre clé, voir ligne suivante** |
| `.../public/rest/data/OECD.SDD.NAD,DSD_NASEC10@DF_TABLE11,1.1/A.FRA............?dimensionAtObservation=AllDimensions&startPeriod=1995` | **200** | **12 242 553** | `application/vnd.sdmx.data+json; charset=utf-8; version=1.0` | `curl -sS -m 180 -o oecd_cofog_fr.json -w '...' -H 'Accept: application/vnd.sdmx.data+json;version=1.0' '<URL>'` |
| `https://www.oecd.org/en/about/terms-conditions.html` | **403** | 5 080 | `text/html` | corps : `Just a moment... Enable JavaScript and cookies to continue` — **page de vérification anti-robot (Cloudflare)** |
| `https://www.oecd.org/termsandconditions/` (adresse donnée par DBnomics) | **403** | 5 046 | `text/html` | **même page de vérification** — rejoué, même résultat |

**Le 403 a été rejoué trois fois** (deux URL de conditions par moi, deux URL par un agent de lecture web) : le refus sur `www.oecd.org` est constant et vient d'une détection de robot. **Le serveur de données `sdmx.oecd.org`, lui, ne pose aucune vérification** : 12,2 Mo de JSON servis sans clé ni cookie. Les deux 403 sur `sdmx.oecd.org` étaient des erreurs de requête (nombre de dimensions), pas des refus — démontré par le 200 obtenu en corrigeant la clé.

## Ce que le fichier contient vraiment

**Catalogue** : `dataflow/all/all/latest` → **1 557 flux**. Ceux qui servent la case « dépenses publiques par fonction » de P25 :

| agence | identifiant | version | nom |
|---|---|---|---|
| OECD.SDD.NAD | `DSD_NASEC10@DF_TABLE11` | 1.1 | Annual government expenditure by function (COFOG) |
| OECD.SDD.NAD | `DSD_NASEC10_IDC@DF_TABLE11_IDC` | 1.0 | idem, IDC |
| OECD.SDD.NAD | `DSD_NAAG_VI@DF_NAAG_OTEF` | 1.0 | NAAG Chapter 6A: Government expenditure by function |
| OECD.CFE.RDG | `DSD_DASHBOARD@COFOG` | 1.1 | Subnational government expenditure by COFOG |
| OECD.CFE.RDG | `DSD_SNG_WOFI@DF_COFOG` | 1.0 | SNG-WOFI: Subnational government functional expenditure |

**Série mesurée — France, dépenses publiques par fonction (`DSD_NASEC10@DF_TABLE11`, `A.FRA...`)** :
- `structure.name` : *Annual government expenditure by function (COFOG)*
- **215 040 observations pour la France seule.**
- 13 dimensions : `FREQ(1), REF_AREA(1), SECTOR(4), COUNTERPART_SECTOR(5), ACCOUNTING_ENTRY(1), TRANSACTION(20), INSTR_ASSET(1), EXPENDITURE(80), UNIT_MEASURE(1), VALUATION(1), PRICE_BASE(1), TRANSFORMATION(1), TABLE_IDENTIFIER(1)` × `TIME_PERIOD(30)`.
- **Première période : 1995. Dernière période : 2024.** (30 périodes, lues dans la dimension `TIME_PERIOD` du fichier, après tri : la liste brute est désordonnée — elle commence par 2023 et finit par 2002.)
- Secteurs servis : `S13` administrations publiques, `S1311` central, `S1313` local, `S1314` sécurité sociale.
- Fonctions : **80 postes** COFOG détaillés (`GF1002 Old age`, `GF0703 Hospital services`, `GF0303 Law courts`…), bien plus fins que les 10 fonctions d'Eurostat.
- Unité lue dans le fichier : **`XDC` = National currency** (pas de % du PIB sur cette coupe).
- `meta.prepared` : 2026-12-15T09:42:42Z (date de génération de la réponse, pas de la donnée).

**Coût réseau mesuré : 12 242 553 octets pour un seul pays.** C'est le plus lourd du panel, de très loin.

## Conditions d'usage

**NON MESURÉES.** Les deux adresses de conditions de l'OCDE (`www.oecd.org/en/about/terms-conditions.html` et `www.oecd.org/termsandconditions/`) rendent **403 avec une page de vérification anti-robot**, rejouée quatre fois au total. Je n'ai pas cherché à la contourner.

Le serveur de données `sdmx.oecd.org` ne publie aucune licence dans ses métadonnées : une recherche de `copyright` et de `licen[cs]e` dans les 8,99 Mo du catalogue de flux ne remonte que des libellés d'indicateurs (« nurses licensed to practice », « licence ou diplôme équivalent »), **aucune mention de licence de réutilisation**.

**Je n'écris donc aucune licence pour l'OCDE.** La condition reste à lire à la main dans un navigateur avant tout service de la donnée.

## Les trois portes

- **Porte A — Accès : OUVERTE pour la donnée, FERMÉE pour les conditions.** `sdmx.oecd.org` sert 12,2 Mo sans clé ni vérification. `www.oecd.org` pose une détection de robot. La règle du projet écarte une source qui pose une détection de robot — ici, la détection est sur le **site institutionnel**, pas sur le point d'accès aux données. Je ne tranche pas la porte A à la place de la règle : **le point d'accès aux données passe, la page de conditions non.**
- **Porte B — Utilité : OUVERTE.** 1 557 flux, et la coupe COFOG la plus fine du panel : 80 fonctions × 4 sous-secteurs × 20 transactions, 1995→2024.
- **Porte C — NON MESURÉE.** Conditions illisibles par machine, aucune licence dans les métadonnées.

## La note sur 20

| critère | note | justification mesurée |
|---|---|---|
| Utilité /5 | 4 | 80 fonctions COFOG × 4 sous-secteurs, 1995→2024 mesuré ; mais périmètre OCDE (pays riches), pas un atlas mondial |
| Licence /3 | **non mesuré** | 403 anti-robot sur les deux pages de conditions, aucune licence dans les métadonnées SDMX |
| Poids des dépendances /3 | 2 | SDMX-JSON lisible sans bibliothèque, mais 13 dimensions à renseigner exactement sous peine de 403 |
| Maintenance /2 | 2 | Dernière période de données 2024 sur un jeu annuel, catalogue à 1 557 flux servi le jour même |
| Tests et CI /2 | 1 | Pas de client officiel OCDE ; `pandasdmx`/`sdmx1` couvrent l'API mais n'ont pas été mesurés ici |
| Provenance /2 | 2 | Source primaire |
| Doublon /2 | 1 | Le terminal sert déjà « quelques séries OCDE » sur la page Macro — recoupement partiel à vérifier avant d'ajouter |
| Coût réseau /1 | 0 | **12,2 Mo pour un seul pays** |
| **Total** | **la note ne se totalise pas** | le critère Licence est **non mesuré** ; sous-total des critères mesurés : **12 sur 17** |

## Décision

**RETENU SOUS CONDITION**, et la condition est préalable : **lire à la main, dans un navigateur, les conditions d'usage de l'OCDE avant de servir un seul chiffre**. Techniquement la source est excellente et c'est la seule du panel qui donne les 80 postes COFOG ; mais la porte C n'est pas mesurée, donc la note ne se totalise pas et la source ne peut pas être déclarée « retenue » sèche. Deuxième condition, technique : filtrer les dimensions à l'appel, 12,2 Mo par pays est inacceptable pour une fiche pays.

## Ce que cette fiche ne prouve pas

- **Elle ne prouve rien sur la licence de l'OCDE.** Ni dans un sens ni dans l'autre.
- Un flux mesuré sur 1 557.
- Le 403 de `www.oecd.org` a été rejoué le même jour sur deux URL et par deux agents, **pas sur deux jours différents** : la règle « un 403 tombe aussi un samedi » n'est satisfaite qu'à moitié. Cela dit, le corps de la réponse nomme explicitement une vérification JavaScript, ce qui est un diagnostic, pas une déduction à partir du code.
- Le recoupement avec les « quelques séries OCDE » déjà servies par le terminal n'a pas été mesuré série par série : la note de doublon (1/2) est une estimation prudente, pas une mesure.
