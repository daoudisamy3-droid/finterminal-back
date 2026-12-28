# Mesure — BRI / BIS (taux directeurs, crédit total, écart crédit/PIB)

Mesuré le 2026-12-28 entre 12:26 et 12:30 UTC. User-Agent « FinTerminal-measure », aucune clé, aucun e-mail.
Écran proposé : Macro > Taux. Lots : P24 (Atlas des pays), P25 (dettes).

## 1. Ce que le dépôt sert déjà

- **Aucun client BRI.** Aucun `stats.bis` ni `data.bis.org` dans `app/`, `scripts/`, `docs/`. Les seules mentions de la BRI sont des notes de veille :
  - `docs/parallele/lots.md:565` (P25) : « **BRI** : titres de dette et crédit total » — statut « à vérifier ».
  - `docs/parallele/veille/P24-DECISION-DBNOMICS.md:40` : la copie BRI chez DBnomics date du 2025-07-10 (523 jours) — donc passer par DBnomics n'est pas une option.
  - `docs/parallele/veille/P23-FinanceToolkit.md:102` : la BRI listée parmi les sources sans clé.
- **Taux directeurs déjà servis : seulement les États-Unis et la zone euro.**
  - Fed : `app/services/macro_extended.py:217-222` (EFFR, SOFR, IORB, fourchette Fed haute et basse, via FRED).
  - BCE : `app/services/ecb.py:7-11` et `:92`, `:125` — `ECB_MAIN_RATE` = facilité de dépôt (DFR) ; décision dans `docs/macro-history.md:85`.
  - Inventaire : `docs/arborescence-sources.md:132` et `:631`.
- **Crédit au secteur privé / écart crédit-PIB : rien** (aucune occurrence de « credit-to-GDP », « crédit … PIB », « credit_gap »).
- `docs/parallele/lots.md:531-533` (P24) : « la page Macro couvre surtout les États-Unis et la zone euro […] Aucune fiche par pays ».
- Style à reprendre : `app/services/ecb.py` (httpx, SDMX, limiteur propre par fournisseur `ECB_LIMITER`, version de cache dans la clé).

## 2. Mesure réelle

### 2.1 L'API SDMX est EN PANNE au moment de la mesure

| URL | HTTP | type | taille |
|---|---|---|---|
| `https://stats.bis.org/api/v1/dataflow/BIS/all/latest` | **503** | text/html | 2 503 o |
| `https://stats.bis.org/api/v2/structure/dataflow/BIS/*/+` | **503** | text/html | 2 503 o |
| `https://stats.bis.org/api/v1/data/WS_CBPOL/all/all?format=csv` | **503** | text/html | 2 503 o |
| `https://stats.bis.org/api/v2/data/dataflow/BIS/WS_CBPOL/1.0/D.US?lastNObservations=3&format=csv` | **503** | text/html | 2 503 o (4 essais, 12:26 → 12:29 UTC) |
| `https://stats.bis.org/api-doc/v2/` (documentation) | 200 | text/html | 11 145 o |

Le corps du 503 est une page OpenShift « Application is not available […] all pods are down ». Même réponse avec un User-Agent de navigateur : ce n'est pas un blocage du client, c'est le service. **Disponibilité de l'API : non mesurée au-delà de ces 4 minutes** ; à elle seule, la panne interdit de bâtir dessus sans repli.

### 2.2 Les fichiers complets (« bulk ») répondent, et suffisent

Lien trouvé sur `https://data.bis.org/bulkdownload` (HTTP 200). Trois formats par jeu : `csv_flat` (une ligne par observation), `csv_col` (une ligne par série, une colonne par date), `csv_row`.

| Jeu | URL | HTTP | type | taille zip | taille décompressée | Last-Modified | temps |
|---|---|---|---|---|---|---|---|
| WS_CBPOL (taux directeurs) | `https://data.bis.org/static/bulk/WS_CBPOL_csv_flat.zip` | 200 | application/zip | 4 159 548 o | 482 009 455 o | Tue, 22 Dec 2026 16:12:34 GMT | 1,76 s |
| WS_CBPOL, format colonnes | `https://data.bis.org/static/bulk/WS_CBPOL_csv_col.zip` | 200 | application/zip | **284 869 o** | 5 550 505 o | non relevé | non relevé |
| WS_TC (crédit total) | `https://data.bis.org/static/bulk/WS_TC_csv_flat.zip` | 200 | application/zip | 1 823 953 o | 74 916 212 o | Tue, 22 Dec 2026 16:13:02 GMT | 1,15 s |
| WS_CREDIT_GAP (écart crédit/PIB) | `https://data.bis.org/static/bulk/WS_CREDIT_GAP_csv_flat.zip` | 200 | application/zip | 255 277 o | 6 576 955 o | Tue, 22 Dec 2026 16:12:34 GMT | 0,22 s |

Le format `csv_flat` est obèse (482 Mo pour CBPOL) parce que chaque ligne répète les longues notes de méthode. **Le format `csv_col` du même jeu pèse 15 fois moins (285 Ko)** : 98 lignes (une par série), 30 936 colonnes. C'est lui qu'il faut lire.

Aucun en-tête de quota (`RateLimit`, `Retry-After`) sur les réponses. **Quota : non publié, non mesuré.** Les conditions des API disent seulement que la BRI « reserves the right to limit or suspend any User's IP address access to the APIs at any time and without notice ».

### 2.3 WS_CBPOL — taux directeurs

- **49 zones**, **98 séries** (une quotidienne + une mensuelle par zone). 736 306 lignes, dont 666 037 valeurs (70 216 cases vides en quotidien, 53 en mensuel).
- Quotidien : **1945-01-01 → 2026-12-21**, une ligne par jour calendaire (week-ends inclus, valeur reportée). Mensuel : 1945-01 → 2026-11.
- Unité : « 368: Per cent per year ». Seulement **33 173 changements de valeur** sur 666 037 observations quotidiennes.
- Pays dont la série s'arrête : les 11 membres de l'euro au 1998-12-31 (FR, DE, IT, ES, NL, BE, AT, PT…), GR 2000-12-31, HR 2022-07-18, **AR 2025-07-10 (17 mois sans valeur)**.
- Retards en fin de série : la plupart au 2026-12-16…21 ; **IN 2026-10-19**, **MA 2026-08-31**, IL 2026-11-30.
- La méthode change dans le temps, et la BRI l'écrit en clair (colonne `COMPILATION`). Exemples : US = « From 19 Dec 1985 onwards: mid-point of the Federal Reserve target rate; from 1 Jul 1954 to 18 Dec 1985: US Fed Funds effective rate » ; XM = « From 18 Sep 2024 onwards: official central bank steering rate is the deposit facility rate ». **Même choix que notre `ECB_MAIN_RATE` = DFR.**

Trois valeurs recopiées du fichier :

| Pays | Date | Valeur | Unité |
|---|---|---|---|
| United States | 2026-12-21 | 4.125 (milieu de la fourchette Fed) | % par an |
| Euro area (XM) | 2026-12-21 | 2.5 | % par an |
| Brazil | 1986-06-04 | 17.8 | % par an |

(Autres derniers points : JP 1.5, GB 4, CH 0, TR 36, RU 14, CN 3.)

**Recoupement avec notre propre source BCE** (outil MCP `macro_eu_dashboard`, 2026-12-28) : DFR = 2,5 du 2026-09-16 au 2026-12-22, puis **2,75 à partir du 2026-12-23**. La BRI dit 2,5 au 2026-12-21 : **concordant**. Mais le fichier BRI, figé au 22/12, **n'a pas la hausse du 23/12** : au 28/12 il a 6 jours de retard et sert un taux périmé pour la zone euro.

**Délai de publication** : dernière observation le 21/12, fichier publié le 22/12 16:12 UTC (1 jour) ; âge du fichier au 28/12 : 6 jours. Cadence de mise à jour du fichier : **non mesurée** (un seul Last-Modified observé).

### 2.4 WS_TC — crédit total au secteur non financier

- **48 zones** (dont 4 agrégats : G2, 4T, 5A, 5R), **1 133 séries**, 188 399 valeurs trimestrielles (plus 1 133 lignes d'attributs sans date).
- **1940-Q2 → 2026-Q2** ; toutes les séries se terminent en 2026-Q2. Fréquence : trimestrielle.
- Emprunteurs : secteur privé non financier (P), ménages (H), sociétés non financières (N), administrations publiques (G), secteur non financier total (C). Prêteurs : tous secteurs (A) ou banques (B). Unités : % du PIB (770), monnaie nationale (XDC), dollar (USD), en milliards.
- **Délai : 2026-Q2 (clos le 30/06) disponible au 28/12 → environ 6 mois.**

| Pays | Date | Valeur | Unité |
|---|---|---|---|
| France, privé non financier, tous prêteurs | 2026-Q2 | 217.7 | % du PIB |
| China, privé non financier, tous prêteurs | 2026-Q2 | 202.1 | % du PIB |
| United States, privé non financier, tous prêteurs | 2026-Q2 | 45 276.074 | milliards USD |

### 2.5 WS_CREDIT_GAP — écart crédit/PIB

- **44 zones**, **132 séries** (ratio réel, tendance filtre HP, écart), 24 752 valeurs trimestrielles, **1947-Q4 → 2026-Q2**, toutes à 2026-Q2. Délai : ~6 mois.

| Pays | Date | Valeur | Unité |
|---|---|---|---|
| France, écart (réel − tendance) | 2026-Q2 | -12.6648 | points de % du PIB |
| Euro area, écart | 2026-Q2 | -15.6996 | points de % du PIB |
| United States, écart | 2026-Q2 | -9.4095 | points de % du PIB |

### 2.6 Licence et conditions

- `https://data.bis.org/help/legal` (« Terms of permitted use of BIS statistics ») : reproduction permise, y compris dans un produit, à condition que « the BIS must be cited in your publication or product as the source of the statistics » et que l'inclusion « will not result in any additional charge to subscribers or other users ». « No other use is permissible. » Pas de licence nommée (ni CC BY ni autre).
- Conditions des API : « Users may not to modify, distribute, decompile, disassemble, reverse engineer […] the APIs » (vise l'API, pas les chiffres) ; surveillance et coupure possibles sans préavis.
- `https://www.bis.org/terms_conditions.htm` : renvoie aux conditions du Data Portal pour les statistiques ; « all rights are reserved » pour le reste.
- **Russie** : depuis le 28/02/2022, la BRI ne reçoit plus de données russes et continue « where possible » depuis des sources « public or commercial ». À afficher sur la fiche.
- Aucune clé, aucun service payant, aucune AGPL.

## 3. Volume estimé dans Postgres

Hypothèse : table `(serie_id int, date date, valeur numeric)` + clé primaire, ~75 octets par ligne index compris.

| Jeu | Lignes | Volume |
|---|---|---|
| CBPOL quotidien, tous les jours | 666 037 | ~50 Mo |
| CBPOL quotidien, **seulement les changements** | 33 173 | **~2,5 Mo** |
| CBPOL mensuel | ~25 000 | ~2 Mo |
| WS_TC | 188 399 | ~14 Mo |
| WS_CREDIT_GAP | 24 752 | ~2 Mo |
| **Total (CBPOL en changements)** | ~270 000 | **~20 Mo** |

Les métadonnées (une note de méthode par série, ~1 300 séries) pèsent moins de 2 Mo. Volume réel en base : non mesuré.

## 4. Verdict : À BRANCHER — par les fichiers complets, pas par l'API

Ce que ça AJOUTE :
1. **Les taux directeurs de 47 zones de plus** que les deux servies (US, zone euro), certaines depuis 1945, avec la note de méthode de chaque rupture. C'est le cœur d'un écran Macro > Taux mondial et de la fiche pays de P24.
2. **Le crédit total par secteur** (ménages, entreprises, État) en % du PIB pour 44 pays + 4 agrégats, depuis 1940 : la ligne « dette en détail » de P25 (`docs/parallele/lots.md:565`) passe de « à vérifier » à mesurée.
3. **L'écart crédit/PIB** (indicateur d'alerte de Bâle III), 44 pays, déjà calculé par la BRI : rien à calculer chez nous.

Conditions de branchement :
- Lire `WS_*_csv_col.zip` (285 Ko pour CBPOL), contrôler `Last-Modified`/`ETag`, et **ouvrir le fichier** : l'API a répondu 503 pendant toute la mesure.
- **Ne PAS remplacer** les flux BCE et Fed pour US et zone euro : la BRI avait 6 jours de retard et a manqué la hausse BCE du 23/12. La BRI sert le reste du monde ; FRED et la BCE restent la source des deux grands.
- Afficher la date de la dernière valeur par pays (Argentine figée depuis 2025-07-10, Inde au 2026-10-19), la mention « milieu de fourchette » pour les US, la note Russie, et citer « Source : BRI ».
- Exclure ou marquer les agrégats (G2, 4T, 5A, 5R) dans une liste de pays.
