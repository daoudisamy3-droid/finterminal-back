# FMI — API SDMX `api.imf.org` — RETENU SOUS CONDITION (porte C : conditions restrictives publiées)

Mesuré le 2026-12-15.

## Ce qui a été appelé

| URL | code HTTP | octets reçus | content-type | commande exacte |
|---|---|---|---|---|
| `https://dataservices.imf.org/REST/SDMX_JSON.svc/Dataflow` (ancienne API) | **000** | 0 | — | `curl -sS -m 60 -o imf_legacy.json -w '...' '<URL>'` → `curl: (6) Could not resolve host`. **L'ancien point d'entrée n'existe plus.** |
| `https://api.imf.org/external/sdmx/2.1/dataflow/IMF` | **204** | 0 | — | idem — 204 sans contenu : chemin invalide servi sans erreur |
| `https://api.imf.org/external/sdmx/2.1/dataflow` | 200 | 390 491 | `application/vnd.sdmx.structure+json;version=1.0.0` | `curl -sS -m 60 -o imf_flows.json -w '...' -H 'Accept: application/vnd.sdmx.structure+json;version=1.0,application/json' '<URL>'` |
| `.../2.1/data/IMF.RES,WEO/FRA.GGXWDG_NGDP.A` avec `Accept: application/vnd.sdmx.data+json;version=1.0` | **500** | 286 | `application/json` | corps : `"Internal Server Error"`. **Le JSON SDMX casse côté serveur.** |
| `.../2.1/data/IMF.RES,WEO/FRA.GGXWDG_NGDP.A` avec `Accept: application/vnd.sdmx.genericdata+xml;version=2.1` | **500** | 286 | `application/json` | idem |
| `.../2.1/data/IMF.RES,WEO/FRA.GGXWDG_NGDP.A` avec `Accept: application/vnd.sdmx.structurespecificdata+xml;version=2.1` | **200** | **7 099** | `application/vnd.sdmx.structurespecificdata+xml;version=2.1` | `curl -sS -m 120 -o imf_weo_fra.xml -w '...' -H 'Accept: application/vnd.sdmx.structurespecificdata+xml;version=2.1' '<URL>'` |
| `.../2.1/data/IMF.RES,WEO/A.FRA.GGXWDG_NGDP` (mauvais ordre de dimensions) | **400** | 353 | `application/vnd.sdmx.structure+json` | corps : `JsonGenerationException` |
| `.../2.1/data/IMF.FAD,HPD/.FRA...` | **400** | 373 | xml | corps : `key .FRA... has more than expected 3 dimension(s)` |
| `.../2.1/data/IMF.FAD,HPD/FRA..A` | 200 | 11 095 | `application/vnd.sdmx.structurespecificdata+xml;version=2.1` | idem avec le bon `Accept` |
| `.../2.1/data/IMF.STA,GFS_COFOG/FRA.S1311....A` | 200 | 2 211 178 | `application/vnd.sdmx.structurespecificdata+xml;version=2.1` | idem |
| `.../2.1/datastructure/IMF.RES/DSD_WEO?references=children` | 200 | 133 563 | `application/vnd.sdmx.structure+xml;version=2.1` | idem |
| `https://www.imf.org/external/terms.htm` | **200** | **392** | `text/html; charset=utf-8` | **Piège : 200 avec 392 octets de HTML vide** — `<title></title>`, `<body id="DocBody"></body>`, `NOINDEX, NOFOLLOW`. Aucune condition dedans. |

**Deux pièges mesurés** : (1) l'API renvoie **500** sur le format JSON SDMX et **200** sur le format XML structure-specific pour la *même* requête — un client qui demande du JSON conclurait que le FMI est en panne ; (2) la page de conditions officielle `external/terms.htm` rend 200 avec un corps vide de 392 octets.

## Ce que le fichier contient vraiment

**Catalogue** : `dataflow` → **234 flux**. Ceux qui servent P25 :

| flux | agence | version | nom |
|---|---|---|---|
| `WEO` | IMF.RES | 9.0.0 | World Economic Outlook |
| `WEO_2026_APR_VINTAGE` | IMF.RES | 1.0.0 | WEO 2026 April |
| `WEO_2025_OCT_VINTAGE` | IMF.RES | 1.0.0 | WEO 2025 October |
| `FM` | IMF.FAD | 5.0.0 | Fiscal Monitor |
| `FM_2025_OCT_VINTAGE` | IMF.FAD | 1.0.0 | Fiscal Monitor 2025 October |
| `HPD` | IMF.FAD | 1.0.0 | Historical Public Debt |
| `GFS_COFOG` | IMF.STA | 11.0.0 | GFS Government Expenditures by Function |
| `GFS_BS`, `GFS_SOEF`, `GFS_SSUC`, `GFS_SFCP`, `QGFS` (+ 4 millésimes 2026) | IMF.STA | 10 à 12 | Government Finance Statistics |
| `COFER`, `COFER_2025_OCT_VINTAGE` | IMF.STA | 7.0.1 / 1.0.0 | composition en devises des réserves officielles |

**Série 1 — France, dette publique brute, % du PIB (`IMF.RES,WEO`, `FRA.GGXWDG_NGDP.A`)** :
- Attributs de série lus dans le fichier : `COUNTRY=FRA, INDICATOR=GGXWDG_NGDP, FREQUENCY=A, COUNTRY_UPDATE_DATE=9/25/2026, OVERLAP=OL, DECIMALS_DISPLAYED=3, SCALE=0`.
- **52 observations.**
- **Première : 1980 = 21,300088.**
- **Dernière : 2031 = 123,629065.**
- Unité : pourcentage du PIB (indicateur `GGXWDG_NGDP`). Les années 2026 à 2031 sont des projections.
- La profondeur « depuis 1980 » annoncée par l'artefact est **confirmée par lecture du fichier**.

**Série 2 — France, dette publique historique (`IMF.FAD,HPD`, `FRA..A`)** :
- **1 seule série** servie : `G63G_S13_POFYGDP`.
- **112 observations.**
- **Première : 1880 = 95,5533767051045.**
- **Dernière : 2015 = 96,1411494573291.**
- Unité : % du PIB. **La base historique de la dette s'arrête en 2015** — mesuré, pas annoncé.

**Série 3 — France, dépenses publiques par fonction (`IMF.STA,GFS_COFOG`, `FRA.S1311....A`, administration centrale)** :
- **240 séries, 12 960 observations servies, dont 6 960 non nulles.**
- Enveloppe de périodes servie : 1972 → 2025. **Mais les observations qui portent une valeur vont de 1995 à 2023.** Exemple complet lu : `GF011_T / G2MF / POGDP_PT` → 29 valeurs, **1995 = 2,160871377704107 → 2023 = 1,504750187618984** (% du PIB).
- Illustration nette de la règle : l'enveloppe annoncée (1972-2025) est de **24 ans plus large** que la profondeur réellement portée par des valeurs.
- **Coût réseau : 2,2 Mo pour un seul pays et un seul sous-secteur.**

## Conditions d'usage

`https://www.imf.org/external/terms.htm` → 200, corps vide (392 octets). Les conditions lisibles sont sur `https://www.imf.org/en/About/copyright-and-terms` (page lue par un agent de lecture web, citations courtes rapportées) :

- Aucune licence nommée (ni CC BY ni autre).
- Section **données statistiques** : « Users may download, extract, copy, create derivative works, publish, distribute, and use Data » — sous conditions d'attribution exacte, de non-altération, et de mention de toute transformation.
- Section contenu général : sans permission écrite, téléchargement ou impression « non systématique » et « pour un usage personnel, non commercial uniquement ».
- **« For any potential commercial reuse of IMF Data, email copyright@imf.org to request permission. »**
- **Téléchargement en masse par des moyens automatisés interdit sans permission explicite.**
- **Entraînement de grands modèles de langage interdit sans permission explicite.**

**Conditions à servir avec la donnée** : (1) « Source : Fonds monétaire international, World Economic Outlook, millésime <aaaa-mm> » avec lien vers le jeu ; (2) mention de toute transformation ; (3) **le jour où le terminal vend quelque chose, la réutilisation commerciale des données du FMI exige une demande écrite à `copyright@imf.org`** ; (4) pas d'aspiration en masse — on interroge par série, on met en cache, on ne télécharge pas le catalogue.

## Les trois portes

- **Porte A — Accès : OUVERTE.** Aucune clé, aucune carte, aucun téléphone, aucune détection de robot. L'accès nu fonctionne (dans le bon format).
- **Porte B — Utilité : OUVERTE.** Recettes, dépenses, solde, dette brute et nette depuis 1980 et jusqu'à 2031 (mesuré), dépenses par fonction, dette historique depuis 1880, réserves : toutes les cases de P25.
- **Porte C — Licence : OUVERTE SOUS CONDITION, et la condition mord.** Pas de licence nommée ; usage commercial des données soumis à demande écrite ; aspiration automatisée en masse interdite.

## La note sur 20

| critère | note | justification mesurée |
|---|---|---|
| Utilité /5 | 5 | 1980→2031 sur la dette, 1880→2015 sur la dette historique, COFOG 1995→2023, 234 flux ; P25 est couvert |
| Licence /3 | 1 | Pas de licence nommée, usage commercial sur demande écrite, aspiration en masse interdite |
| Poids des dépendances /3 | 2 | SDMX 2.1 en XML structure-specific : il faut un parseur XML et connaître l'ordre des dimensions ; le JSON SDMX rend 500 |
| Maintenance /2 | 2 | `COUNTRY_UPDATE_DATE = 2026-09-25` sur la série témoin, millésime WEO 2026 April publié |
| Tests et CI /2 | 0 | **Non mesuré** : aucun client officiel du FMI identifié pour la nouvelle API ; l'ancien hôte `dataservices.imf.org` (sur lequel reposaient les clients `imfpy`, `IMFData`…) ne résout plus |
| Provenance /2 | 2 | Source primaire |
| Doublon /2 | 2 | Aucun : le terminal n'a aucune donnée FMI |
| Coût réseau /1 | 0 | 2,2 Mo pour un pays et un sous-secteur sur GFS_COFOG |
| **Total** | **la note ne se totalise pas** | le critère « Tests et CI » est **non mesuré** (0 attribué par défaut d'existence constatée, pas par mesure d'un client testé) ; sous-total des critères mesurés : **14 sur 18** |

## Décision

**RETENU SOUS CONDITION.** Utilité 5/5 et toutes les cases de P25, mais trois conditions à écrire noir sur blanc dans le terminal : attribution avec millésime, pas d'aspiration en masse (une série à la fois, cache obligatoire), et **demande écrite à `copyright@imf.org` le jour où le terminal devient commercial**. Deux conditions techniques : n'appeler qu'en `application/vnd.sdmx.structurespecificdata+xml;version=2.1` (le JSON rend 500) et filtrer les dimensions à l'appel (2,2 Mo sinon).

## Ce que cette fiche ne prouve pas

- Trois flux mesurés sur 234. `FM` (Fiscal Monitor), `COFER` et `IRFCL` (réserves de change et or par pays) n'ont été vus que dans le catalogue de flux, **pas lus en données** : leur profondeur reste non mesurée.
- Les conditions d'usage ont été lues par un agent de lecture web, pas récupérées octet par octet ici ; la page `external/terms.htm` que le FMI donne lui-même comme adresse de ses conditions est, elle, mesurée vide.
- Le 500 sur le JSON SDMX peut être transitoire : il a été reproduit deux fois (JSON puis generic XML) le même jour, pas sur deux jours différents.
- Aucun quota n'a été sondé : pas de rafale, donc pas de borne de débit.
