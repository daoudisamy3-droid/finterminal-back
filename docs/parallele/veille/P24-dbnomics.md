# DBnomics — S'INSPIRER (porte C fermée sur le client officiel, utilité réelle amputée par la fraîcheur)

Mesuré le 2026-12-15.

## Ce qui a été appelé

| URL | code HTTP | octets reçus | content-type | commande exacte |
|---|---|---|---|---|
| `https://api.db.nomics.world/v22/providers` | 200 | 22 476 | `application/json` | `curl -sS -o dbnomics_providers.json -w 'code=%{http_code} octets=%{size_download} type=%{content_type}\n' 'https://api.db.nomics.world/v22/providers'` |
| `.../v22/providers/IMF` | 200 | 8 251 | `application/json` | idem, URL `https://api.db.nomics.world/v22/providers/IMF` |
| `.../v22/search?q=WEO&limit=20` | 200 | 5 577 | `application/json` | idem |
| `.../v22/datasets/IMF/WEO:2025-10` | **200** | **121** | `application/json` | idem — **corps : `num_found: 0`, aucun jeu de données** |
| `.../v22/datasets/IMF/WEO:2026-04` | **200** | **121** | `application/json` | idem — `num_found: 0` |
| `.../v22/datasets/IMF/WEO:2026-10` | **200** | **121** | `application/json` | idem — `num_found: 0` |
| `.../v22/series/IMF/WEO:2025-04?dimensions={"weo-country":["FRA"],"weo-subject":["GGXWDG_NGDP"]}&observations=1` | 200 | 9 347 | `application/json` | `curl -sS -o dbn_fra_debt.json -w '...' '<URL encodée>'` |
| `.../v22/series/Eurostat/gov_10dd_edpt1?dimensions={geo:FR,na_item:GD,unit:PC_GDP,sector:S13}&observations=1` | 200 | 4 787 | `application/json` | idem |
| `.../v22/series/WB/WDI?dimensions={country:FRA,indicator:NY.GDP.MKTP.CD}&observations=1` | 200 | 128 445 | `application/json` | idem |
| 12 appels rapides d'affilée sur la même série | 200 × 12 | 9 319 chacun | `application/json` | boucle `for i in $(seq 1 12)` — **aucun 429, temps 42 à 240 ms** |
| `https://db.nomics.world/legal` | **404** | 37 849 | `text/html` | `curl -sSL -o dbn_legal.html -w '...'` — la page « legal » n'existe pas à cette adresse |
| `https://db.nomics.world/about` | 200 | 43 992 | `text/html` | idem |

**Piège rencontré, exactement celui de Stooq à l'envers** : `datasets/IMF/WEO:2025-10` rend **HTTP 200 avec 121 octets** et un corps `{"datasets":{"docs":[],"num_found":0}}`. Un test qui se contente du code HTTP conclurait que la campagne WEO d'octobre 2025 est disponible. Elle ne l'est pas.

## Ce que le fichier contient vraiment

**Périmètre annoncé et mesuré** : 94 fournisseurs, `nb_datasets = 47 648`, `nb_series = 1 729 185 478`. Les six producteurs visés par P24/P25 sont tous présents : `IMF`, `OECD`, `Eurostat`, `ECB`, `WB`, plus `BIS`, `ILO`, `UNDATA`, `GGDC`.

**Fraîcheur réelle, lue dans le champ `indexed_at` des 94 fournisseurs** (référence 2026-12-15) :

| mesure | valeur |
|---|---|
| âge médian de la dernière indexation | **325 jours** |
| fournisseurs indexés il y a plus de 90 jours | **59 / 94** |
| … plus de 365 jours | **44 / 94** |
| … plus de 730 jours | **36 / 94** |
| fournisseurs rafraîchis dans les 30 derniers jours | **35 / 94** |

`indexed_at` des producteurs de P24/P25 :

| fournisseur | `indexed_at` | âge |
|---|---|---|
| ECB | 2026-12-15T06:17Z | 0 j |
| FED | 2026-12-15T01:24Z | 0 j |
| GGDC | 2026-12-15T01:42Z | 0 j |
| INSEE | 2026-12-15T07:56Z | 0 j |
| OECD | 2026-06-16T14:03Z | **182 j** |
| Eurostat | 2026-01-22T22:10Z | **327 j** |
| IMF | 2025-09-04T02:25Z | **467 j** |
| BIS | 2025-07-10T21:01Z | **523 j** |
| WB | 2024-09-19T06:51Z | **817 j** |
| ILO | 2024-02-20T03:34Z | **1 029 j** |

**Trois séries comparées observation par observation avec le producteur d'origine** (la mesure qui tranche) :

1. *France — dette publique brute, % du PIB (FMI, WEO, `GGXWDG_NGDP`)*
   - DBnomics, `IMF/WEO:2025-04/FRA.GGXWDG_NGDP.pcent_gdp` : **51 observations, 1980 = 21,299 → 2030 = 128,39**. Le millésime le plus récent servi est **2025-04** ; `WEO:2025-10`, `WEO:2026-04` et `WEO:2026-10` renvoient `num_found: 0`.
   - FMI en direct (`api.imf.org`, flux `IMF.RES,WEO`, attribut `COUNTRY_UPDATE_DATE = 9/25/2026`) : **52 observations, 1980 = 21,300088 → 2031 = 123,629065**.
   - Écarts mesurés sur la même case : 2024 → 112,57 (FMI) contre 113,105 (DBnomics), **−0,53 pt** ; 2029 → **−3,57 pt** ; **2030 → 123,24 contre 128,39, soit 5,15 points de PIB d'écart**. Et il manque l'année 2031.

2. *France — dette publique consolidée, % du PIB (Eurostat, `gov_10dd_edpt1`)*
   - DBnomics : **30 observations, 1995 = 57,8 → 2024 = 113,2**.
   - Eurostat en direct (`updated: 2026-10-21T11:00`) : **31 observations, 1995 = 57,8 → 2025 = 115,7**. **Un an de retard.**

3. *France — PIB en dollars courants (Banque mondiale, `NY.GDP.MKTP.CD`)*
   - DBnomics : **64 observations, 1960 = 62 225 478 000,88 → 2023 = 3 030 904 089 607,9** (`indexed_at` de la série : 2024-06-29).
   - Banque mondiale en direct (`lastupdated: 2026-11-11`) : **66 observations, 1960 = 61 959 085 885,34 → 2025 = 3 366 315 927 447,33**. **Deux ans de retard — et même la valeur de 1960 a été révisée**, donc DBnomics ne sert pas seulement une queue tronquée, il sert un millésime entier périmé.

**Clé, quota** : aucune clé demandée, aucun en-tête d'authentification, aucun 429 sur 12 appels consécutifs. La documentation ne publie aucun chiffre de limite ; elle recommande de poser un cache et précise que l'API sert à interroger des sous-ensembles, pas à télécharger de gros jeux (client Python : `max_nb_series`, défaut 50 séries).

## Conditions d'usage

Lues sur `https://docs.db.nomics.world/legal-terms/` (page lue par un agent de lecture web ; `https://db.nomics.world/legal` rend 404) :

- « Data distributed by DBnomics is subject to the same license and terms of use as its original source provider. » — **DBnomics ne relicencie rien** : il faut donc, quoi qu'il arrive, respecter la licence de chacun des producteurs servis.
- Les jeux de données agrégés sont distribués sous **ODbL** (Open Database License) — licence à partage à l'identique sur la base de données dérivée.
- Le code : « la plupart des fetchers sont sous AGPLv3 ou ultérieure ». Documentation : « DBnomics copyright © 2015 – present, Cepremap ».
- Le champ `terms_of_use` de l'API pointe, fournisseur par fournisseur, vers les conditions du producteur ; **20 des 94 fournisseurs ont `terms_of_use: null`** (mesuré) : `BCB, BI, BIS, BLS, BOE, CEPREMAP, CSO, CWD, FED, Franc-zone, ICE, INE-SPAIN, IPP, MOSPI, openfisca-tunisia, RBA, SAFE, SCB, STATPOL, WB`. Pour `IMF`, le champ pointe vers `http://datahelp.imf.org/tos` — **hôte qui ne résout plus** (`curl: (6) Could not resolve host`, code=000, 0 octet). Le lien de conditions que DBnomics sert pour le FMI est donc mort.

**Client Python officiel `dbnomics` (PyPI)** : version 1.2.7, publiée le **2025-06-18**, classifier `License :: OSI Approved :: GNU Affero General Public License v3 or later (AGPLv3+)`, dépendances `pandas>=2.2.3, requests>=2.32.3, tenacity>=9.0.0`, dépôt sur `git.nomics.world` (GitHub : 404). **AGPL → interdit de l'embarquer dans le back selon la règle du projet.** L'API HTTP reste appelable à la main.

## Les trois portes

- **Porte A — Accès : OUVERTE.** Aucune clé, aucune carte, aucun téléphone, aucune détection de robot, aucun 429 mesuré.
- **Porte B — Utilité : OUVERTE mais amputée.** Les cases de P24/P25 existent bien chez DBnomics, mais la donnée servie n'est **pas** celle que la case demande pour les producteurs qui comptent : la dette 2030 de la France y vaut 5,15 points de PIB de plus que chez le FMI, et le PIB français s'arrête en 2023 au lieu de 2025.
- **Porte C — Licence : FERMÉE pour le client officiel (AGPLv3+), OUVERTE sous condition pour l'API.** Conditions à servir avec la donnée : (1) la licence du producteur d'origine, producteur par producteur ; (2) l'ODbL sur la base agrégée, qui impose le partage à l'identique de toute base dérivée redistribuée.

## La note sur 20

| critère | note | justification mesurée |
|---|---|---|
| Utilité /5 | 2 | Les cases y sont, la donnée est périmée sur IMF (467 j), WB (817 j), Eurostat (327 j), OECD (182 j) — soit les quatre producteurs de P24/P25 |
| Licence /3 | 1 | ODbL à partage à l'identique + licence du producteur à répercuter + client officiel AGPL |
| Poids des dépendances /3 | 3 | API HTTP nue, JSON, aucune dépendance obligatoire si on n'utilise pas le client AGPL |
| Maintenance /2 | 1 | La plateforme vit (ECB, FED, INSEE, GGDC indexés le jour même) mais 59 fournisseurs sur 94 dorment depuis plus de 90 jours ; client Python figé au 2025-06-18 |
| Tests et CI /2 | 1 | Client officiel existe mais AGPL, donc inutilisable ici ; pas de client réutilisable sous licence permissive |
| Provenance /2 | 2 | Cepremap (centre de recherche public français), chaque série porte son producteur et son `terms_of_use` |
| Doublon /2 | 2 | Aucun doublon : le terminal n'a aucune fiche pays |
| Coût réseau /1 | 1 | 9 KB pour une série de 51 points, réponses en 42 ms |
| **Total** | **13/20** | |

## Décision

**S'INSPIRER.** 13/20, et surtout : DBnomics ne remplit pas la promesse qui justifiait de l'évaluer en premier. On garde l'idée — un schéma de série unique, `provider/dataset/series` — et on garde DBnomics comme **source de secours et comme catalogue de découverte** (son index de 47 648 jeux est un bon moyen de trouver le code d'une série). On ne le met pas en source de production pour P24/P25.

## Ce que cette fiche ne prouve pas

- Elle mesure **trois** séries sur 1,7 milliard. Il est possible que d'autres couples producteur/jeu soient à jour ; le champ `indexed_at` est un indice fort, pas une preuve série par série.
- Elle ne prouve pas que DBnomics ne rattrapera pas son retard : l'indexation d'ECB, FED, INSEE et GGDC le 2026-12-15 montre que la machine tourne.
- Les conditions d'usage de `docs.db.nomics.world` ont été lues par un agent de lecture web, pas par un `curl` de ma main : le texte de l'ODbL n'a pas été récupéré octet par octet ici.
- Aucune limite de débit publiée n'a été trouvée ; 12 appels ne suffisent pas à borner un quota horaire ou journalier.
