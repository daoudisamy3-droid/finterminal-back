# P13 / R110 — la décision sur `gs-quant`, et le tableau du lot

Écrit le 2026-12-15. Grille appliquée : `docs/parallele/P0.md`.
Fiches détaillées dans le même dossier, une par candidat.

## Le tableau

| candidat | licence | dernier commit (branche principale) | archivé | rendu | note |
| --- | --- | --- | --- | --- | ---: |
| `goldmansachs/gs-quant` | Apache-2.0 | **2026-12-09** | non | **retenu** (formules et patrons) | **14/20** |
| `microsoft/SkillOpt` | MIT | **2026-12-15** | non | s'inspirer | 14/20 **mais utilité 2** |
| `google-research/timesfm` | Apache-2.0 (code) / **non-commerciale** (poids 3.0) | **2026-11-13** | non | **écarté — porte B** | non noté |
| `TauricResearch/TradingAgents` | Apache-2.0 | **2026-12-13** | non | **écarté — porte B, décision antérieure** | non noté |
| `public-apis/public-apis` | MIT | **2026-12-13** | non | s'inspirer | 13/20 |

Dates prises dans `repos/<o>/<r>/commits?per_page=1` → `.[0].commit.committer.date`,
jamais `pushed_at`.

---

## `gs-quant` — ce qu'on REPREND

Le dépôt se coupe en deux, et la coupure est nette et vérifiable : **tout ce qui
touche aux instruments, à la tarification, au risque et aux jeux de données
passe par un `GsSession` authentifié, réservé aux clients institutionnels de
Goldman Sachs** (`README.md` du dépôt, et `gs_quant/skills/gs-quant-overview/SKILL.md`
qui écrit « All API communication in `gs_quant` flows through an authenticated
`GsSession` »). Le diagramme GitDiagram le confirme en faisant partir chaque
flèche de données vers `session.py`, et le code le confirme à son tour : les
14 modules `measures_*.py` importent tous `GsDataApi`.

**Reste la moitié de calcul pur** — `gs_quant/timeseries/{algebra, analysis,
statistics, technicals, econometrics, datetime}` — qui n'importe que numpy,
pandas, scipy et statsmodels. **C'est tout ce qu'on reprend, et on le reprend
comme on a repris `FinanceToolkit` en R107 : des formules et des patrons
recopiés, jamais le paquet.**

### 1. Le patron de docstring d'une formule financière

Lu dans **`gs_quant/timeseries/statistics.py::winsorize`**. Chaque fonction porte,
dans cet ordre : la formule en LaTeX (`upper = μ + σ × limit`, puis
`R_t = max(min(X_t, upper), lower)`), un bloc `**Usage**` en prose qui dit ce que
la formule fait *et* ce qu'elle suppose, un bloc `**Examples**` exécutable, un
`**See also**` qui renvoie aux fonctions voisines, et un lien vers la référence
publique.

**Pourquoi c'est à nous** : R107 demande d'écrire huit modèles de détresse
(Ohlson, Zmijewski, CHS, Shumway, Springate, Taffler, Fulmer, Grover) « avec sa
publication d'origine citée ». Ce patron-là est la forme exacte de cette
exigence, et il est éprouvé sur une centaine de fonctions. À appliquer dans
`app/services/quality_scores.py`.

### 2. La séparation pure / réseau, marquée DANS le code

Lu dans **`gs_quant/timeseries/helper.py::requires_session`** — trois lignes,
`fn.requires_session = True; return fn` — et surtout dans le couple
**`gs_quant/timeseries/econometrics.py::excess_returns_pure`** /
**`::excess_returns`** : la même mesure, écrite deux fois, l'une recevant la
série de référence en argument, l'autre allant la chercher chez le fournisseur.

**Pourquoi c'est à nous** : notre règle « logique pure dans un module, réseau et
cache dans le service » est partout dans `CLAUDE.md` (short interest, ownership,
quality, CFTC) mais **elle n'est lisible nulle part à la signature d'une
fonction** — il faut connaître le dépôt. Le marqueur la rend visible, et il rend
possible un test qu'on n'a pas : *aucune fonction marquée pure n'importe un
client*. Le suffixe `_pure` sur la jumelle est le deuxième moitié du patron : il
nomme l'arbitrage au lieu de le cacher dans un paramètre optionnel.

### 3. Trois calculs que nous n'avons pas, à recopier

- **`gs_quant/timeseries/technicals.py::seasonally_adjusted` et `::trend`** —
  décomposition saisonnière sur `statsmodels.tsa.seasonal`, avec
  `_freq_to_period` qui déduit la période de l'index au lieu de l'exiger en
  paramètre. Sert la case « saisonnalité » nommée dans P14.
- **`gs_quant/timeseries/statistics.py::winsorize`, `::percentiles`,
  `::percentile`** (`scipy.stats.percentileofscore`) **et `::linear_trend`** —
  servent la case « statistiques » de P14, et `percentileofscore` est exactement
  la mécanique de notre `percentile_3y` du CFTC, généralisée.
- **`gs_quant/timeseries/econometrics.py::max_drawdown`** avec fenêtre glissante
  (`_max_drawdown_in_window`) — nous servons un drawdown, pas une série roulante
  de drawdowns ; P14 nomme « drawdowns » au pluriel.

`statsmodels==0.14.6` et `scipy==1.18.0` sont **déjà** dans nos épingles : ces
trois reprises coûtent **zéro paquet**.

---

## `gs-quant` — ce qu'on REFUSE

| refusé | motif, mesuré |
| --- | --- |
| **Le paquet `gs-quant` comme dépendance** | `pip install --dry-run -c <épingles du back> gs-quant` : **aucun conflit** (contrairement à FinanceToolkit), mais **20 paquets** ajoutés, dont `opentelemetry-api` et `opentelemetry-sdk` — un SDK de télémétrie dans l'image qui sert les requêtes, pour des formules qui tiennent en une page |
| **Toute la moitié tarification / instruments / datasets / backtests** | **porte A fermée** : compte institutionnel GS. La reprendre produirait des endpoints en 503 perpétuel |
| **L'extra `mcp`** | exige `fastmcp>=3.0` ; `CLAUDE.md` a déjà mesuré que tout `fastmcp>=2.3` rend `ResolutionImpossible` sous `pydantic==2.9.2`. Notre `/mcp` reste sur `mcp==1.12.4` |
| **L'extra `internal`** | exige `gs-quant-internal>=2.0.183`, qui **n'existe pas sur PyPI public** (HTTP **404**) et vit sur `pypi.site.gs.com` |
| **L'authentification `--auth passthrough` de leur serveur MCP** | `gs_quant/mcp/README.md` : le serveur lit les **cookies** `GSSSO` et `MarqueeLogin` de la requête pour fabriquer une session par utilisateur. On ne copie pas un serveur qui se nourrit des cookies d'un navigateur, même chez son propre éditeur |
| **`analysis.smooth_spikes`, `smooth_outliers`, `fill_missing`, `repeat`, `datetime.interpolate`** | **contre-exemples nommés**. Interpolation et report de la valeur précédente : exactement ce que la doctrine des trous interdit chez nous (liquidité nette, FINRA, courbe BCE). Le dépôt les offre comme des commodités ; un trou reste un trou |

**Ce que gs-quant ne heurte PAS** : aucun verdict d'achat, aucun objectif de
cours, aucune allocation en pourcentage. C'est une bibliothèque de tarification
et de risque. Contrairement à `TradingAgents` et aux sorties `bullish/bearish`
de R105, **rien dans ce dépôt n'a eu à être écarté pour cause de conseil.**

---

## Les deux enseignements sur la grille P0 elle-même

**1. Le seuil de 14 vient d'être éprouvé, et par le candidat prioritaire.**
P0 écrivait : « Un seul cas éprouve la note ; le seuil de 14 n'a encore départagé
personne. Le premier candidat qui tombe entre 12 et 15 est celui qui le mettra à
l'épreuve. » `gs-quant` tombe **pile sur 14**, et le basculement tient à deux
points d'un seul : **CI publique absente (1/2)** et **doublon partiel (1/2)**.
Si l'un des deux avait été plein, il serait à 15 ; si les deux avaient été vides,
à 12, donc « s'inspirer ». Le verdict « retenu » est donc juste, mais il est
**fragile**, et la fiche dit lequel des huit critères le porte.

**2. La grille a un trou, et `SkillOpt` l'a trouvé.** P0 dit « 14 et plus, **avec
au moins 3 en utilité** : retenu. De 8 à 13, ou porte C fermée : s'inspirer. »
`SkillOpt` fait **14 avec 2 en utilité** : ce cas n'appartient littéralement à
aucune des deux cases. Je l'ai rangé en « s'inspirer », au motif que l'utilité
commande le seuil. **La règle devrait le dire explicitement** : *une note ≥ 14
dont l'utilité est inférieure à 3 vaut « s'inspirer ».* Sans quoi un futur
arbitrage tranchera dans l'autre sens sans s'en apercevoir.

---

## Produits commerciaux trouvés dans le lot — trois, de trois formes différentes

1. **`public-apis` — le parrainage incorporé au classement.** La `homepage`
   rendue par `gh api` est un lien de parrainage
   (`APILayer.com/?utm_source=Github&utm_medium=Referral&utm_campaign=Public-apis-repo`),
   la première section du document est `### APILayer APIs` (onze produits du
   sponsor, dont Marketstack pour les cours), et le texte admet que la liste est
   tenue « by community members like you **and folks working at APILayer** ».
   Tous les liens du sponsor portent le marquage de parrainage, les vedettes en
   portant la variante `-Best-sellers`.
2. **`timesfm` — la licence coupée en deux et le nuage payant au bout.**
   `gh api` rend `Apache-2.0` ; c'est vrai du code et **faux des poids courants**.
   Mesuré sur l'API Hugging Face : `google/timesfm-2.5-200m-pytorch` →
   `apache-2.0` ; `google/timesfm-3.0-pytorch` → **`other`**, soit la
   `timesfm-non-commercial-license-v1.0`, qui interdit le
   « **production deployment** ». Et le `README.md` écrit le chemin de sortie :
   « Commercial and production use of TimesFM 3.0 is **fully permitted** through
   authorized Google Cloud services, including BigQuery ML ». **Code libre en
   vitrine, poids restreints, production payante.**
3. **`gs-quant` — l'extra qui n'existe que chez l'éditeur.** `pyproject.toml`
   déclare l'extra `internal = ["gs-quant-internal>=2.0.183"]` ; ce paquet rend
   **HTTP 404** sur PyPI public et vit sur `pypi.site.gs.com`, l'index interne
   nommé dans `.gitlab-ci.yml`. Pas un lien d'affiliation — la même mécanique :
   la bibliothèque libre est la vitrine d'un service dont l'accès se vend
   (« available to institutional clients »).

`SkillOpt` n'en porte pas, mais il porte une dépendance payante **de base** et
non en extra : `openai>=1.30.0` + `azure-identity` dans `[project] dependencies`.

---

## La frontière prévoir / conseiller — la réponse que le lot demandait

Formulation à porter dans la charte P11, en trois temps :

1. **Si la grandeur prévue est négociable, la prévision EST un conseil.** Un
   cours prévu avec ses quantiles se lit comme un objectif de cours, et le
   terminal relaie déjà les objectifs des courtiers **comme donnée tierce datée**
   sans jamais en fabriquer. Deux dépôts ont été écartés pour un
   `bullish/bearish` ; un quantile à 90 % sur un prix est le même objet sous une
   autre notation.
2. **Si elle n'est pas négociable, c'est quand même un fait fabriqué, et le
   terminal n'en sert pas.** `GDPNOW` a été écarté pour cette seule raison :
   « l'estimation d'un modèle pour un trimestre non publié ». Personne n'achète
   le PIB. Ce qui tranche n'est pas le risque de conseil, c'est qu'**une fois
   dans un tableau, rien ne distingue une mesure d'une estimation** : une
   prévision n'a ni `source` ni `data_age_days`.
3. **Le seul emploi admissible est un emploi qui n'est jamais servi** : une
   prévision comme **témoin** contre lequel dater une rupture, dont ne sort
   qu'une observation publiée accompagnée de son écart. Et même là, S5 exigerait
   une réplication sur un jeu témoin avant publication.

**La règle, en une phrase** : *le terminal ne sert aucune valeur future. Une
valeur future ne peut exister qu'à l'intérieur d'un calcul, comme témoin, et ce
qui sort du calcul est une observation publiée accompagnée de son écart au
témoin, jamais le témoin lui-même.*

---

## Ce que cette campagne NE prouve PAS

- **Aucun code d'aucun dépôt n'a été exécuté. Rien n'a été installé.** Les deux
  seules mesures de dépendances sont des `pip install --dry-run -c pins.txt`,
  avec un fichier d'épingles dérivé de `requirements.txt` du back **dont les
  extras ont été retirés** (`sqlalchemy[asyncio]` → `sqlalchemy`,
  `uvicorn[standard]` → `uvicorn`) parce que pip refuse un extra dans un fichier
  de contraintes. **Un conflit porté par un extra passerait donc inaperçu.**
- **gs-quant : 27,4 Mo, et je n'en ai lu qu'une part.** Ingéré : les 172 fichiers
  de documentation et de configuration (67,2 k tokens) et les 28 fichiers de
  `gs_quant/timeseries` (267,0 k tokens, dépouillés par script, trois fonctions
  lues au texte). **Jamais ingérés, jamais lus** : `gs_quant/{instrument, markets,
  risk, backtests, analytics, api, models, data, session.py en partie}`, soit
  l'essentiel du dépôt — y compris le code de `backtests`, que je classe « porte
  A fermée » sur la foi du README et du diagramme, **sans l'avoir ouvert**.
  Son test suite (`gs_quant/test`) a été **listée** par `gh api`, pas lue :
  je n'ai mesuré ni sa couverture, ni si les tests passent.
- **`measures.py` fait 249 Ko et `measures_rates.py` 133 Ko. Non lus.** Mon
  affirmation « les 14 modules `measures_*.py` exigent une session » repose sur
  leurs **imports** (`GsDataApi`, `QueryType`), pas sur la lecture de leurs
  fonctions.
- **SkillOpt : aucun fichier Python lu.** L'ingest a porté sur la documentation
  seule, et son `README.md` a dû être récupéré par `gh api` parce que gitingest
  le rend `[Binary file]`. Ma description de la boucle vient de
  `docs/guide/skill-document.md`, du `README.md` et du diagramme — **pas du code
  de `gate.py`**, que je n'ai pas ouvert. Les tests ont été listés, pas lus.
- **TimesFM : ni `src/timesfm`, ni `v1/`, ni `tests/` n'ont été lus.** Le verdict
  est rendu par la porte B, sur la doctrine déjà écrite, et par la licence des
  poids, lue à la source. Je n'ai **pas** vérifié dans le code que TimesFM ne
  produit rien d'autre que des prévisions — je l'ai déduit du `pyproject.toml`
  (numpy, huggingface_hub, safetensors) et du diagramme.
- **`TradingAgents` : les trois lectures n'ont PAS été faites.** Seules la fiche
  d'identité et la vérification du nom l'ont été. Décision antérieure, non
  rouverte, conformément à P0.
- **`public-apis` : 133 lignes financières, 51 déclarées sans clé, et j'en ai
  testé TROIS** (FiscalData, Econdb, ucitsfinder). Deux sur trois ont démenti ou
  n'ont pas confirmé leur étiquette. **Les 48 autres restent non mesurées**, et
  le dépouillement lui-même a été fait sur la copie `raw.githubusercontent.com`
  du README (429 062 octets), **pas** sur l'ingest gitingest, qui saute ce
  fichier sans le dire.
- **GitDiagram : quatre pages sur cinq.** `gs-quant` (230 713 o), `skillopt`
  (256 782 o), `timesfm` (200 482 o), `public-apis` (101 077 o) — toutes HTTP 200,
  `text/html; charset=utf-8`, `grep -c flowchart` = 1, donc diagramme
  réellement obtenu. **Celle de `TradingAgents` n'a pas été appelée.** Les
  diagrammes de `gs-quant`, `skillopt` et `timesfm` ont été recoupés avec le
  code ou les textes ; **celui de `public-apis` n'a pas été lu** (le dépôt est un
  document, pas un logiciel).
- **Rien n'a été écrit dans `C:/Users/daoud/dev/finterminal-back`** : aucun
  fichier, aucune branche, aucun commit. Tout est dans ce dossier.
- **`docs/parallele/go-no-go.md` n'existe pas** dans le dépôt, et **la ligne
  `R110` non plus** : `docs/chantiers.md` s'arrête à `R109`. La consigne du lot
  les cite tous les deux. J'ai travaillé à partir de `docs/parallele/P0.md`, de
  la section `P13` de `docs/parallele/lots.md` et de `R105`–`R109` de
  `docs/chantiers.md`. **Si `go-no-go.md` existe sur la page en ligne, son
  contenu n'a pas été pris en compte** — et la page en ligne gagne en cas de
  divergence.
