# Mesure — Banque mondiale, API Indicators v2 (WDI)

Lot **P24 · Atlas des pays** — écran proposé : Macro, premier pas de l'onglet Pays.
Mesuré le **2026-12-28**, appels réels avec `curl -A "FinTerminal-measure"`, sans clé, sans e-mail.
Fichiers bruts lus : `C:\Users\daoud\AppData\Local\Temp\claude\s\279768325233\scratchpad\wb\`.

---

## 1. Ce qui existe déjà dans le dépôt

**L'API Indicators n'est branchée nulle part dans `app/`.** Seule la Pink Sheet l'est.

- `app/services/worldbank.py:1` — le client `WorldBankClient` ne sert **que** le classeur Pink Sheet
  (`thedocs.worldbank.org`, regex ligne 93, `get_pink_sheet` ligne 158). Aucun appel à `api.worldbank.org`.
- `app/services/worldbank.py:96` — limiteur propre `WORLDBANK_LIMITER` ;
  `app/config.py:352-353` — 2 requêtes/s, rafale 4. **Réutilisable tel quel** pour l'API Indicators.
- `app/main.py:65` et `:160` — le client est créé une fois dans `app.state.worldbank` ;
  `app/routes/macro.py:1362` — accesseur `_worldbank(request)`, utilisé lignes 1413, 1452, 1517 (Pink Sheet).
- `api.worldbank.org` n'apparaît **que** dans des mesures, jamais dans du code servi :
  `scripts/measure_contrat_sources_pays.py:71` et `:325`, `docs/phase0/contrat-sources-pays.json:181`.
- **Une fiche de veille existe déjà** : `docs/parallele/veille/P24-banque-mondiale-wdi.md:1`
  (mesurée le 15/12, « RETENU », 20/20). Elle n'a lu **qu'une série** (PIB France en dollars courants)
  et n'a **pas sondé de quota** (`:70` et `:72`). La présente mesure complète ces deux trous.
- `docs/parallele/veille/P24-DECISION-DBNOMICS.md:3` — décision prise : **un client par producteur**,
  DBnomics écarté en production. Donc la Banque mondiale s'appelle en direct.
- `docs/parallele/lots.md:525-546` — section P24 : la Banque mondiale y est « à mesurer » (`:537`) ;
  livrable = onglet Pays, fiche par pays, comparateur, carte, outil MCP, **séries stockées chez nous** (`:544`) ;
  fini quand les 40 plus grandes économies ont une fiche complète (`:545-546`).

Style des clients existants (`app/services/worldbank.py`) : `httpx.AsyncClient` paresseux, un limiteur
par fournisseur, **ne lève jamais** — renvoie `(None, raison)` avec `logger.warning`, cache du résultat
parsé seulement, verrou sur la lecture froide, logique pure séparée (`pink_sheet.py`).

---

## 2. Mesure réelle

### Les appels

Une requête par indicateur, tous pays, tout l'historique (`per_page=20000` est accepté : **une seule page**).

| Indicateur | URL exacte | HTTP | content-type | octets | durée |
|---|---|---|---|---|---|
| Croissance du PIB | `https://api.worldbank.org/v2/country/all/indicator/NY.GDP.MKTP.KD.ZG?format=json&per_page=20000` | 200 | `application/json;charset=utf-8` | 3 820 189 | 1,02 s |
| Inflation | `https://api.worldbank.org/v2/country/all/indicator/FP.CPI.TOTL.ZG?format=json&per_page=20000` | 200 | idem | 4 012 595 | 1,00 s |
| Dette publique | `https://api.worldbank.org/v2/country/all/indicator/GC.DOD.TOTL.GD.ZS?format=json&per_page=20000` | 200 | idem | 4 018 344 | 1,03 s |
| Population | `https://api.worldbank.org/v2/country/all/indicator/SP.POP.TOTL?format=json&per_page=20000` | 200 | idem | 3 528 199 | 0,85 s |
| Comparaison 6 pays | `https://api.worldbank.org/v2/country/FRA;USA;DEU;JPN;SAU;MYS/indicator/GC.DOD.TOTL.GD.ZS?format=json&per_page=1000` | 200 | idem | 89 397 | — |
| Liste des entités | `https://api.worldbank.org/v2/country?format=json&per_page=400` | 200 | — | 113 954 | — |

La comparaison entre pays marche **en un seul appel** : codes séparés par `;` (396 lignes = 6 pays × 66 ans).
`mrnev=1` renvoie la dernière valeur non vide par pays (lu : France 2025, États-Unis 2024).

### Ce que contiennent les fichiers

Méta commun aux quatre : `total: 17 556` lignes (266 entités × 66 années, 1960→2025), `sourceid: 2`
(World Development Indicators), **`lastupdated: 2026-12-16`**. Fréquence : **annuelle** (champ
`Periodicity: Annual` des métadonnées de série). 296 entités dans la liste dont **79 agrégats**
(régions, niveaux de revenu) → **217 vrais pays**.

| Indicateur | Libellé source | Obs. non vides (pays) | Pays ≥ 1 valeur | 1re année non vide | Dernière année non vide | Pays remplis en 2025 |
|---|---|---|---|---|---|---|
| `NY.GDP.MKTP.KD.ZG` | GDP growth (annual %) | 11 420 | 214 / 217 | 1961 | 2025 | 198 |
| `FP.CPI.TOTL.ZG` | Inflation, consumer prices (annual %) | 9 149 | 193 / 217 | 1960 | 2025 | 169 |
| `GC.DOD.TOTL.GD.ZS` | Central government debt, total (% of GDP) | **1 665** | **109 / 217** | 1970 | 2025 | **13** |
| `SP.POP.TOTL` | Population, total | 14 292 | 217 / 217 | 1960 | 2025 | 217 |

### Délai : dernière année remplie, au 2026-12-28

| Pays | Croissance PIB | Inflation | Dette publique | Population |
|---|---|---|---|---|
| France (FRA) | 2025 | 2025 | **aucune valeur** | 2025 |
| États-Unis (USA) | 2025 | 2024 | 2025 | 2025 |
| Allemagne (DEU) | 2025 | 2025 | **1990 seulement** (1 valeur) | 2025 |
| Japon (JPN) | 2025 | 2025 | **aucune valeur** | 2025 |
| Arabie saoudite (SAU) | 2025 | 2025 | **aucune valeur** | 2025 |
| Malaisie (MYS) | 2025 | 2025 | 2024 | 2025 |

Délai type : **un an** (année N disponible en décembre N+1), base mise à jour le 16/12/2026.

### Valeurs réelles recopiées des fichiers

- **France, 2025, croissance du PIB = 0,804517938987416 %** (variation annuelle en volume).
- **Arabie saoudite, 2025, inflation = 2,03559944812264 %** (prix à la consommation, annuel).
- **Malaisie, 2024, dette de l'administration centrale = 64,5358854305608 % du PIB.**
- (en plus) Malaisie, 2025, population = 35 977 838 habitants.

### Quota

- **Aucun quota publié** sur la page d'aide officielle
  (`https://datahelpdesk.worldbank.org/knowledgebase/articles/898581-api-basic-call-structures`, HTTP 200) :
  seule la pagination y est décrite (50 par défaut).
- Aucun en-tête de limite dans la réponse. En-têtes lus : `Server: cloudflare`,
  `Cache-Control: public, max-age=82140`, `Age: 44126` → **les réponses sortent d'un cache CDN d'environ 23 h**.
- Rafale de **20 appels d'affilée : 20 × HTTP 200**, aucun 429. Plafond réel : **non mesuré** au-delà.

### Piège à coder

Un code d'indicateur invalide (`XX.FAKE`) renvoie **HTTP 200** en `application/json` avec
`[{"message":[{"id":"120","key":"Invalid value",...}]}]`. **Le 200 ne prouve rien** : le client doit
vérifier que la réponse est une liste de deux éléments avant de lire les données.
Autre piège : **5 agrégats ont un `countryiso3code` vide** (ex. « High income », 330 lignes) —
filtrer les pays par la liste `/v2/country` (région ≠ « Aggregates »), pas par le code vide.

### Licence

- Page officielle `https://datacatalog.worldbank.org/public-licenses` (HTTP 200, 17 657 octets), citée :
  « The World Bank Group makes data publicly available according to open data standards and licenses
  datasets under the Creative Commons Attribution 4.0 International license (CC-BY 4.0). »
  et « allows users to copy, modify and distribute data in any format for any purpose, including commercial use ».
- **Vérifié série par série** dans les métadonnées (`/v2/sources/2/series/{code}/metadata`) :
  les quatre indicateurs portent **`License_Type: CC BY-4.0`**.
- Obligation : afficher « Source : Banque mondiale (WDI), CC BY 4.0 » et signaler toute transformation.
  Producteurs d'origine affichés par la Banque mondiale : inflation et dette = FMI ; population = ONU (WPP).

---

## 3. Volume pour Postgres

**Les quatre indicateurs, tout l'historique, toutes entités** : 70 224 lignes, dont **45 222 non vides**
(36 526 pour les seuls pays). Brut JSON : 15,4 Mo.
Une ligne (pays, indicateur, année, valeur, date de publication) ≈ 90 octets avec index
→ **environ 4 Mo**. Négligeable ; un rechargement complet = 4 appels, ~4 s.

**Tout le catalogue WDI** (estimation, pas mesurée) : 1 498 indicateurs dans la source 2 (mesuré),
× 266 entités × 66 ans = **26,3 millions de cases au maximum**, soit **≈ 2,4 Go** si tout était rempli.
Le taux de remplissage réel de tout WDI est **non mesuré** (64 % sur ces quatre-ci, qui sont parmi
les mieux remplis). Conclusion : stocker une **liste choisie** d'indicateurs, pas tout WDI.

---

## 4. Verdict

**À BRANCHER — pour croissance, inflation et population. À ÉCARTER pour la dette publique.**

Ce que ça **ajoute** au terminal :
- la **première donnée par pays hors États-Unis et zone euro** : 217 pays, de 1960 à 2025, en 4 appels ;
- la **population**, absente aujourd'hui (aucune donnée démographique dans le dépôt, `lots.md:531-532`) ;
- un **comparateur entre pays natif** (`FRA;USA;DEU` en un appel) et les axes région / niveau de revenu
  fournis par `/v2/country` — exactement ce qu'il faut pour la carte et le comparateur de P24 ;
- une licence propre, vérifiée série par série, et un client déjà en place à étendre
  (`WorldBankClient` + `WORLDBANK_LIMITER`), sans nouvelle dépendance.

Pourquoi **la dette n'est pas à prendre ici** : `GC.DOD.TOTL.GD.ZS` couvre 109 pays sur 217 et
**seulement 13 pour 2025** ; ni la France, ni le Japon, ni l'Arabie saoudite, ni l'Allemagne
(hors 1990). C'est la dette de l'administration **centrale**, pas des administrations publiques.
Pour la dette, prendre le FMI WEO `GGXWDG_NGDP` en direct (déjà mesuré :
`docs/parallele/veille/P24-DECISION-DBNOMICS.md:11-16`), c'est le terrain du lot P25.

Réserves : délai d'un an (série annuelle, pas de trimestriel) ; inflation américaine 2025 encore absente ;
plafond de débit non publié et non mesuré au-delà de 20 appels ; cache CDN d'environ 23 h côté source.
