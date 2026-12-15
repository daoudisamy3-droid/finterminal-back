# Banque mondiale, indicateurs du développement (WDI) — RETENU

Mesuré le 2026-12-15.

## Ce qui a été appelé

| URL | code HTTP | octets reçus | content-type | commande exacte |
|---|---|---|---|---|
| `https://api.worldbank.org/v2/country/FRA/indicator/NY.GDP.MKTP.CD?format=json&per_page=200` | 200 | 13 684 | `application/json;charset=utf-8` | `curl -sS -o wb_fra_gdp.json -w 'code=%{http_code} octets=%{size_download} type=%{content_type}\n' '<URL>'` |
| `https://api.worldbank.org/v2/indicator?format=json&per_page=1` | 200 | 465 | `application/json;charset=utf-8` | idem |
| `https://api.worldbank.org/v2/country?format=json&per_page=1` | 200 | 425 | `application/json;charset=utf-8` | idem |
| `https://datacatalog.worldbank.org/public-licenses` | 200 | 17 657 | `text/html; charset=utf-8` | `curl -sSL -o wb_tou.html -w '...'` |

Aucune clé envoyée, aucun en-tête d'authentification, aucune page de vérification : les 13 684 octets sont du JSON de données.

## Ce que le fichier contient vraiment

**Série mesurée** : France, `NY.GDP.MKTP.CD` (*GDP (current US$)*).
- Bloc méta : `{"page":1,"pages":1,"per_page":200,"total":66,"sourceid":"2","lastupdated":"2026-11-11"}`
- **66 observations, 66 non nulles.**
- **Première observation lue dans le fichier : 1960 = 61 959 085 885,3427.**
- **Dernière observation lue dans le fichier : 2025 = 3 366 315 927 447,33.**
- Unité : dollars américains courants (libellé `GDP (current US$)`).
- `lastupdated: 2026-11-11` → **34 jours avant la mesure**.

**Volume du catalogue, lu dans les blocs méta** :
- `/v2/indicator` → `total: 29 544` indicateurs (l'artefact annonçait « >1000 » : la mesure est bien plus large, mais tous ne sont pas des WDI — le catalogue agrège 37+ sources, par ex. `LAC Equity Lab` sur le premier enregistrement renvoyé).
- `/v2/country` → `total: 296` entités (pays **et** agrégats régionaux/revenus : le premier enregistrement est `ABW / Aruba`, avec `region`, `adminregion`, `incomeLevel`, `lendingType` — exactement les axes d'un atlas des pays).

La profondeur « la plupart depuis 1960 » annoncée est **confirmée sur cette série** : 1960 est bien la première année, et elle porte une valeur. Elle n'est pas confirmée indicateur par indicateur.

## Conditions d'usage

Lues sur `https://datacatalog.worldbank.org/public-licenses` :

> « The World Bank Group makes data publicly available according to open data standards and licenses datasets under the **Creative Commons Attribution 4.0 International license (CC-BY 4.0)**. »

> « The Creative Commons Attribution 4.0 International license allows users to copy, modify and distribute data in any format **for any purpose, including commercial use**. Users are only obligated to give appropriate credit (attribution) and indicate if they have made any changes, including translations. »

> « CC-BY 4.0, with the additional terms below, is the default license for **all Datasets produced by the World Bank itself** and distributed as open data. »

Réserve explicite, citée : « Many datasets are available under other licenses. They are labeled accordingly ». **Condition à servir avec la donnée** : mention « Source : Banque mondiale, CC BY 4.0 » + signalement de toute transformation ; et pour un indicateur qui ne vient pas de la Banque mondiale elle-même (le catalogue en agrège 37+ sources), vérifier sa licence propre avant de le servir.

## Les trois portes

- **Porte A — Accès : OUVERTE.** Aucune clé, aucune carte, aucun téléphone, aucune détection de robot. 200 avec du vrai JSON.
- **Porte B — Utilité : OUVERTE.** 296 entités × 29 544 indicateurs avec région, niveau de revenu et type de prêt : c'est la colonne vertébrale d'un atlas des pays (P24), et la case sociale/démographique que le terminal n'a pas du tout.
- **Porte C — Licence : OUVERTE sous condition.** CC BY 4.0, usage commercial explicitement autorisé. Condition : attribution + mention des modifications, et vérification par indicateur pour les jeux tiers du catalogue.

## La note sur 20

| critère | note | justification mesurée |
|---|---|---|
| Utilité /5 | 5 | 296 entités, 29 544 indicateurs, 1960→2025 mesuré sur la série témoin, axes région/revenu inclus |
| Licence /3 | 3 | CC BY 4.0, usage commercial autorisé par écrit |
| Poids des dépendances /3 | 3 | JSON sur HTTP, sans clé ; `wbgapi` facultatif (MIT, 3 dépendances) |
| Maintenance /2 | 2 | `lastupdated: 2026-11-11`, soit 34 jours |
| Tests et CI /2 | 2 | Client officieux de référence `tgherzog/wbgapi` : MIT, dernier commit **2026-02-27**, non archivé, 179 étoiles, PyPI 1.0.14 du 2026-02-27, dépendances `requests, PyYAML, tabulate` |
| Provenance /2 | 2 | Banque mondiale, source primaire |
| Doublon /2 | 2 | Le terminal n'a de la Banque mondiale que le Pink Sheet (matières premières) ; aucun indicateur pays |
| Coût réseau /1 | 1 | 13,7 KB pour 66 points ; pagination par `per_page` |
| **Total** | **20/20** | |

## Décision

**RETENU** (20/20, utilité 5/5). Source de référence de P24. `wbgapi` est utilisable (MIT) mais pas nécessaire : trois paramètres d'URL suffisent.

## Ce que cette fiche ne prouve pas

- Une seule série a été lue de bout en bout. « La plupart depuis 1960 » n'est vérifié que pour `NY.GDP.MKTP.CD` sur la France.
- Les 29 544 indicateurs ne sont pas tous des WDI ni tous sous CC BY 4.0 : la page de licences le dit elle-même. La licence par indicateur reste à vérifier au cas par cas.
- Aucun quota n'a été sondé : je n'ai pas lancé de rafale pour chercher un 429. Un budget de débit peut exister sans être annoncé.
- `wbgapi` n'a pas été installé ni exécuté : sa licence, sa date de commit et ses dépendances viennent de `gh api` et de l'API PyPI, pas d'un essai.
