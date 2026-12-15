# P24 / P25 — Un client DBnomics, ou un client par producteur ?

**Décision : UN CLIENT PAR PRODUCTEUR. DBnomics est écarté comme source de production, et gardé comme catalogue de découverte et filet de secours.**

Mesuré le 2026-12-15. Toutes les valeurs ci-dessous ont été lues dans des fichiers téléchargés, jamais dans une page de documentation.

---

## Le chiffre qui décide

**France, dette publique brute en % du PIB, année 2030, FMI World Economic Outlook — la même case, chez les deux :**

| servi par | valeur | millésime servi | profondeur |
|---|---|---|---|
| **DBnomics** (`IMF/WEO:2025-04/FRA.GGXWDG_NGDP.pcent_gdp`) | **128,39** | avril 2025 | 1980 → 2030 |
| **FMI en direct** (`api.imf.org`, `IMF.RES,WEO/FRA.GGXWDG_NGDP.A`, `COUNTRY_UPDATE_DATE = 2026-09-25`) | **123,24** | à jour | 1980 → 2031 |

**5,15 points de PIB d'écart sur la même case.** Et ce n'est pas une queue de projection : l'année **2024, déjà réalisée**, diffère aussi — 113,105 chez DBnomics contre 112,573 chez le FMI, **0,53 point**.

C'est ce chiffre qui tranche. Un terminal d'analyse financière qui affiche 128,4 % là où le FMI dit 123,2 % n'est pas en retard, il est **faux**.

---

## Pourquoi : DBnomics ne tient pas la promesse

L'artefact disait : *« DBnomics, à mesurer en premier, il peut éviter d'écrire un client par source »*. La promesse est **techniquement tenue et pratiquement vide**.

**Tenue** : les 94 fournisseurs incluent bien `IMF`, `OECD`, `Eurostat`, `ECB`, `WB` ; 47 648 jeux, 1 729 185 478 séries, un format unique `provider/dataset/series`, aucune clé, aucun 429 sur 12 appels d'affilée, réponses en 42 ms.

**Vide** : la donnée republiée est périmée, et elle l'est précisément chez les quatre producteurs de P24/P25.

Âge de la dernière indexation, lu dans le champ `indexed_at` des 94 fournisseurs (référence 2026-12-15) :

| fournisseur | dernière indexation | âge |
|---|---|---|
| ECB, FED, GGDC, INSEE | 2026-12-15 | **0 jour** |
| OECD | 2026-06-16 | **182 jours** |
| Eurostat | 2026-01-22 | **327 jours** |
| **IMF** | 2025-09-04 | **467 jours** |
| BIS | 2025-07-10 | 523 jours |
| **WB** | 2024-09-19 | **817 jours** |
| ILO | 2024-02-20 | 1 029 jours |

Et à l'échelle de la plateforme : **âge médian 325 jours**, **59 fournisseurs sur 94 au-delà de 90 jours**, **44 au-delà d'un an**, **36 au-delà de deux ans**. Seuls **35 sur 94** ont été rafraîchis dans le dernier mois.

Les trois séries comparées une à une avec leur producteur, toutes dans le même sens :

| série | DBnomics | producteur en direct | retard |
|---|---|---|---|
| France, dette brute % PIB (FMI WEO) | 1980 → **2030**, dernier millésime **2025-04** | 1980 → **2031**, mis à jour le **2026-09-25** | **2 millésimes** (2025-10 et 2026-04 absents) |
| France, dette consolidée % PIB (Eurostat `gov_10dd_edpt1`) | 1995 → **2024 = 113,2** | 1995 → **2025 = 115,7**, `updated 2026-10-21` | **1 an** |
| France, PIB courant USD (WB `NY.GDP.MKTP.CD`) | 1960 → **2023 = 3 030 904 089 607,9** | 1960 → **2025 = 3 366 315 927 447,33**, `lastupdated 2026-11-11` | **2 ans — et la valeur de 1960 elle-même a été révisée** (62 225 478 000,88 contre 61 959 085 885,34) |

Ce dernier point est le plus grave : DBnomics ne sert pas une série à jour tronquée en fin de période, il sert **un millésime entier périmé, révisions comprises**. Une fiche pays bâtie dessus serait fausse sur toute sa longueur, pas seulement sur sa dernière année.

**Le piège technique qui va avec, et c'est celui de Stooq** : `GET /v22/datasets/IMF/WEO:2025-10` rend **HTTP 200, 121 octets, `application/json`** — et un corps `{"datasets":{"docs":[],"num_found":0}}`. Idem pour `WEO:2026-04` et `WEO:2026-10`. Un contrôle de disponibilité qui regarde le code HTTP conclurait que DBnomics couvre les campagnes WEO récentes. Il faut ouvrir le fichier.

**Et la licence du raccourci est fermée** : le client Python officiel `dbnomics` (PyPI 1.2.7, 2025-06-18) est sous **AGPLv3+**. Selon la règle du projet, AGPL = idée seulement. Le raccourci « une bibliothèque au lieu de six clients » n'existe donc même pas : il faudrait de toute façon écrire le client HTTP à la main.

---

## Le coût réel de l'alternative : six clients, ou plutôt deux et demi

L'argument « un client au lieu de six » suppose six clients différents. La mesure dit autre chose. Sur les cinq producteurs visés, **trois parlent le même protocole** :

| producteur | protocole mesuré | clé | format qui marche |
|---|---|---|---|
| FMI (`api.imf.org`) | SDMX 2.1 | non | `application/vnd.sdmx.structurespecificdata+xml;version=2.1` (**le JSON SDMX rend 500**) |
| OCDE (`sdmx.oecd.org`) | SDMX 2.1 | non | `application/vnd.sdmx.data+json;version=1.0` |
| Eurostat (`ec.europa.eu/eurostat/api/dissemination`) | JSON-stat 2.0 | non | `format=JSON` |
| Banque mondiale (`api.worldbank.org/v2`) | JSON maison | non | `format=json` |
| Trésor américain (`api.fiscaldata.treasury.gov`) | JSON maison | non | `format=json` |

Un parseur SDMX 2.1 couvre le FMI **et** l'OCDE. Un parseur JSON-stat couvre Eurostat. Deux clients JSON triviaux (trois paramètres d'URL chacun) couvrent la Banque mondiale et le Trésor. **Soit quatre morceaux de code, dont deux tiennent en dix lignes** — contre un client DBnomics qui servirait des chiffres faux.

À quoi s'ajoute un avantage que DBnomics ne peut pas donner : chez le producteur, la série porte sa propre date de mise à jour (`COUNTRY_UPDATE_DATE` chez le FMI, `updated` chez Eurostat, `lastupdated` chez la Banque mondiale). Chez DBnomics, elle porte la date à laquelle **DBnomics** l'a indexée, ce qui ne dit rien de la fraîcheur de la donnée amont.

---

## Ce que DBnomics garde quand même

1. **Catalogue de découverte.** `/v22/search?q=…` sur 47 648 jeux est le moyen le plus rapide de trouver le code d'une série chez un producteur dont la documentation est illisible. On s'en sert pour **trouver le code**, puis on va chercher **la valeur** chez le producteur.
2. **Filet de secours.** Quatre fournisseurs sont indexés le jour même (ECB, FED, GGDC, INSEE) : si l'API d'un de ceux-là tombe, DBnomics peut dépanner, à condition de vérifier `indexed_at` sur la série servie.
3. **Modèle de données.** Le schéma `provider / dataset / series / period / value` avec un `terms_of_use` par fournisseur est un bon patron pour la table de sources du terminal. On copie l'idée, pas la donnée.

---

## Décision, en une ligne

**Un client par producteur** — FMI et OCDE partagent un parseur SDMX, Eurostat un parseur JSON-stat, Banque mondiale et Trésor un appel JSON direct. **DBnomics n'entre pas dans le chemin de la donnée servie.** Le chiffre qui décide : 5,15 points de PIB d'écart sur la dette française de 2030, et 0,53 point sur une année déjà réalisée.

---

## Ce que cette décision ne prouve pas

- Elle repose sur **trois** séries comparées sur 1,73 milliard. `indexed_at` est un indice fort et cohérent avec les trois mesures, mais ce n'est pas une preuve série par série.
- Elle ne prouve pas que DBnomics restera en retard : quatre fournisseurs indexés le jour de la mesure montrent que la machine tourne. Si le FMI et la Banque mondiale sont réindexés, l'arbitrage doit être rejoué.
- Elle ne mesure pas le coût réel d'écriture des quatre clients : seules les requêtes ont été testées, pas la gestion des erreurs, des reprises, du cache ni des quotas.
- Les conditions d'usage de l'**OCDE** n'ont pas pu être lues (403 anti-robot, rejoué quatre fois) et celles de Maddison, de la PWT, de l'ONU et de JST n'ont pas été appelées : quatre sources de P24/P25 restent sans licence mesurée, et leurs notes ne se totalisent pas.
