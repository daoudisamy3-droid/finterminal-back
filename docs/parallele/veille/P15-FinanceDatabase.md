# JerBouma/FinanceDatabase — RETENU (19/20), en DONNÉES et non en paquet

Lot P15 / section R12 de l'artefact « Parallèle » — référentiel commun
multi-actifs et recherche multi-classes.
Évalué le 2026-12-15.

## Fiche d'identité

| Élément | Valeur mesurée | Commande qui l'a lue |
|---|---|---|
| Dépôt | `JerBouma/FinanceDatabase` | — |
| Licence | **MIT** | `gh api repos/JerBouma/FinanceDatabase --jq '.license.spdx_id'` → `MIT` ; recoupé par `gh api repos/JerBouma/FinanceDatabase/license --jq '.license.spdx_id + " | " + .path'` → `MIT | LICENSE` |
| Archivé | non (`"archived":false`) | `gh api repos/JerBouma/FinanceDatabase --jq '.archived'` |
| Étoiles | 9 726 | idem, `.stargazers_count` |
| Forks | 1 015 | idem, `.forks_count` |
| Issues ouvertes | 2 | idem, `.open_issues_count` |
| Taille du dépôt | 6 793 131 Ko (≈ **6,5 Go**, historique de données compris) | idem, `.size` |
| Créé le | 2021-01-28 | idem, `.created_at` |
| **Dernier commit de `main`** | **2026-12-13T12:09:44Z** (« Update README statistics [skip ci] ») | `gh api 'repos/JerBouma/FinanceDatabase/commits?per_page=1' --jq '.[0].commit.committer.date'` — pas `pushed_at` |
| **Dernier rafraîchissement des DONNÉES** | **2026-12-13T12:07:03Z** (« Update database with new tickers [skip ci] ») ; précédents : 2026-12-06, 2026-11-29 | `gh api 'repos/.../commits?path=database&per_page=5'` |
| Dernier rafraîchissement des fichiers compressés | **2026-12-13T12:08:38Z** (« Update Compression Files ») | `gh api 'repos/.../commits?path=compression&per_page=3'` |
| Version publiée | 2.5.2, roue de **0,19 Mo**, mise en ligne le 2026-11-14 | `curl https://pypi.org/pypi/financedatabase/json` → HTTP 200, 101 361 octets, `application/json` ; `license` = MIT |
| Fichiers de test | **32** fichiers `tests/**/test_*.py` | `gh api '...git/trees/main?recursive=1' --jq '[.tree[]\|select(.path\|test("^tests/.*test_.*\\.py$"))]\|length'` |
| CI | 5 workflows : `database_update`, `linting`, `testing`, `release`, `mcp_registry` | `gh api '...git/trees/main?recursive=1'` filtré sur `.github/workflows` |
| Derniers runs CI | `Database Update` **success** 2026-12-13T12:00:27Z ; `Run Tests` + `General Linting` **success** 2026-12-06 ; un `Database Update` **failure** le 2026-12-06T12:16:46Z suivi d'un succès à 12:18:20Z | `gh api 'repos/.../actions/runs?per_page=10&branch=main'` |
| Ingestion | Pas de `gitingest` complet : dépôt de 6,5 Go dont ~170 Mo de CSV servis. L'arbre, les contrôleurs, les scripts et les workflows ont été lus par `gh api '...git/trees/main?recursive=1'` et `curl` fichier par fichier (chaque appel noté avec son code, ses octets et son `content-type`). |

## Ce que le dépôt fait vraiment

C'est **un jeu de données sous Git**, plus un petit paquet Python qui le lit.

**Les données, mesurées, pas annoncées.** 186 fichiers sous `database/`,
170 520 961 octets au total (`gh api '...git/trees/main?recursive=1'` puis
somme des `.size`). Les 186 ont été téléchargés depuis
`raw.githubusercontent.com` :

> **186 réponses sur 186 : HTTP 200, `content-type: text/plain;`,
> 170 520 961 octets reçus au total** — exactement la somme annoncée par
> l'arbre Git. Aucun HTML, donc aucune page anti-robot.

Comptage des lignes de données (en-tête exclu) par lecteur CSV standard, sur
les fichiers téléchargés :

| Classe | Fichiers | Entrées **mesurées** | Colonnes |
|---|---|---|---|
| equities | 88 | **123 489** | 22 |
| indices | 1 | **82 436** | 8 |
| funds | 30 | **57 761** | 9 |
| etfs | 64 | **32 431** | 11 |
| cryptos | 1 | **6 111** | 7 |
| currencies | 1 | **2 516** | 6 |
| moneymarkets | 1 | **1 225** | 6 |
| **TOTAL** | **186** | **305 969** | |

Le README annonce exactement les mêmes nombres (123 489 / 32 431 / 57 761 /
82 436 / total **305 969**, lus dans `fd_readme.md`, HTTP 200, 38 702 octets).
**Le nombre annoncé est donc, ici, le nombre mesuré** — vérifié, pas supposé.
Le README est d'ailleurs régénéré par CI (`scripts/update_readme_stats.py`,
job `Update-README-Statistics`), ce qui explique l'accord.

Contrôle croisé sur les fichiers compressés que le paquet lit réellement
(7 téléchargements, **HTTP 200**, `content-type: application/octet-stream`,
13 263 276 / 1 239 201 / 2 105 249 / 1 171 499 / 52 682 / 49 692 / 28 004
octets) : les métadonnées Parquet donnent **exactement les mêmes 305 969
lignes**, classe par classe (`pyarrow.parquet.ParquetFile(...).metadata`).
CSV et Parquet sont cohérents et datés du même jour.

**Taux de remplissage mesurés sur les 123 489 actions** : ISIN renseigné sur
**98 287** lignes (**79,6 %**), capitalisation renseignée sur **109 773**
(**88,9 %**). Sur les 32 431 ETF, **1 723** sont marqués `delisted` (5,3 %) —
donc les radiations sont suivies, pas effacées.

**Colonnes des actions** (22) : `symbol, name, summary, currency, sector,
industry_group, industry, exchange, mic, market, country, state, city,
zipcode, website, market_cap, isin, cusip, figi, composite_figi,
shareclass_figi, delisted`.

**Ce que le référentiel NE contient PAS.** Les classes exportées par
`financedatabase/__init__.py` sont exactement : `Cryptos`, `Currencies`,
`ETFs`, `Equities`, `Funds`, `Indices`, `Moneymarkets`. **Aucune classe
« contrats à terme », aucune classe « obligations »** — alors que les
*topics* GitHub du dépôt annoncent encore `futures`. Les obligations
n'existent qu'indirectement, par la catégorie `Fixed Income` des ETF et des
fonds (exemple lu dans le README : `0252.BE`, Vanguard Total World Bond ETF,
catégorie `Fixed Income` / `Investment Grade Bonds`). Et le pipeline chasse
activement les titres obligataires des actions :
`scripts/remove_non_shares.py`, « any bond, note, warrant or certificate […]
is removed again ».

**Sonde d'utilité réelle.** Les six lignes du portefeuille du terminal ont été
cherchées dans les CSV téléchargés — **6 sur 6 trouvées, avec le bon ISIN et
la bonne place** :

| Symbole | Classe | Nom | Place | ISIN |
|---|---|---|---|---|
| RIO | equities | Rio Tinto plc | NYQ | GB0007188757 |
| AIXA.DE | equities | Aixtron Se | GER | DE000A0WMPJ6 |
| EOG | equities | EOG Resources, Inc. | NYQ | US26875P1012 |
| VOXR | equities | Vox Royalty Corp. | NMS | CA92919F1036 |
| CRWD | equities | CrowdStrike Holdings, Inc. Class A | NMS | US22788C1053 |
| NVO | equities | Novo Nordisk A/S | NYQ | US6701002056 |

Et deux ETF européens de contrôle, trouvés aussi : `ESE.PA` (BNP Paribas Easy
S&P 500, PAR, FR0011550185) et `IWDA.AS` (iShares Core MSCI World, AMS,
IE00B4L5Y983).

**Le paquet Python**, lui, est mince : 8 contrôleurs (un par classe plus
`database_controller`), `query_model.py`, `cache_model.py`, `frame_model.py`,
et un serveur MCP de 25 modules. Chaque contrôleur expose `select`, `search`
et `show_options` et rend un `FinanceFrame` (sous-classe de `DataFrame`) doté
d'un `to_toolkit()` qui passe la main à FinanceToolkit.

## D'où viennent ses données

**À l'exécution, le paquet télécharge depuis GitHub.** Mesuré dans
`financedatabase/database_controller.py:29` :

```
"https://raw.githubusercontent.com/JerBouma/FinanceDatabase/main/compression/"
```

C'est la valeur par défaut du paramètre `base_url` (`DATA_REPO`), et le
contrôleur accepte aussi `use_local_location` pour lire un chemin local
(`database_controller.py:86-87`). `cache_model.py` écrit ensuite un cache
Parquet local (`get_cache_directory()` : `%LOCALAPPDATA%\financedatabase\Cache`
sous Windows, `~/.cache` sous Linux) et convertit le `.bz2` en Parquet
(`convert_bz2_to_parquet`). **Aucune clé, aucun compte, aucune
authentification.** La roue PyPI ne pèse que 0,19 Mo, ce qui confirme que les
données ne sont pas embarquées : elles arrivent par le réseau.

**En amont, le dépôt se nourrit de sources officielles nommées**, lues dans
`.github/workflows/database_update.yml` et `scripts/` :

- Actions US : `scripts/update_us_equities.py` — listes NASDAQ / NYSE / NYSE
  American via `rreichel3/US-Stock-Symbols`, plus les paliers de
  capitalisation.
- Autres places : `scripts/update_listings.py` — annuaires officiels de
  symboles **HKEX, NSE, JPX, ASX, TSX/TSXV, Nasdaq Trader, Xetra, Euronext,
  SIX**, enrichis par **OpenFIGI** et **SEC EDGAR**. `OPENFIGI_API_KEY` est
  **facultative** (« it works without it ») ; `SEC_USER_AGENT_EMAIL` est une
  variable de dépôt, et sans elle les ETF américains perdent seulement leurs
  objectifs SEC.
- Cryptos / devises / indices : `scripts/update_markets.py` — **CoinGecko**,
  **ISO 4217**, **Euronext**.

**Le pipeline a un garde-fou mesurable** : `scripts/check_database.py
--restore` tourne avant le commit et **annule** une mise à jour qui aurait
cassé la base (symboles en double ou croisés entre classes, colonnes
changées, pertes de lignes massives). Chaque source est isolée
(`continue-on-error`, `timeout-minutes`) : une source bloquée est sautée et
journalisée, elle ne vide pas la base.

**La fraîcheur, mesurée et non supposée** : planification `cron: '0 12 * * SUN'`
(tous les dimanches à 12 h UTC) **plus** un déclenchement à chaque `push` sur
`main`. Les commits le confirment : 2026-12-13, 2026-12-06, 2026-11-29 — un
par dimanche, le dernier **il y a deux jours**. Ce n'est pas un fichier de
symboles figé.

## Le schéma

Obtenu. `WebFetch` sur `https://gitdiagram.com/JerBouma/FinanceDatabase` a
rendu une page HTTP 200 avec un diagramme Mermaid, mais **mis à jour le
2025-03-30, soit environ 20 mois avant aujourd'hui** : `flowchart TD` à quatre
sous-graphes — *Data Source / Storage* ; *Business Logic / API* (les modules
`financedatabase`) ; *Integration* (les exemples et `to_toolkit`) ;
*DevOps / Quality* — une douzaine de nœuds.

Recoupé dans le code : les modules par classe d'actifs exposant `select`,
`search` et `options` en rendant des DataFrames pandas, et le passage à
FinanceToolkit par `to_toolkit` — exact (`frame_model.py:29`). En revanche le
schéma est trop ancien pour montrer `mcp_server/` (25 modules), le cache
Parquet de `cache_model.py` et la dépendance Polars. **Le schéma est donc
d'une génération antérieure au dépôt lu**, et seul ce qui a été recoupé est
repris ici.

L'agent qui a lu la page signale qu'elle contenait aussi une liste parasite
de consignes d'édition (« Label every component clearly… ») : traitée comme du
texte de page, jamais comme une instruction.

## Les trois portes

| Porte | Verdict | Mesure |
|---|---|---|
| **A — Accès** | **OUVERTE** | Aucune carte, aucun abonnement, aucune clé. 186 + 7 téléchargements, **193 réponses HTTP 200**, `text/plain;` pour les CSV et `application/octet-stream` pour les Parquet, octets reçus **identiques** aux tailles de l'arbre Git — donc du contenu, pas une page anti-robot. `OPENFIGI_API_KEY` ne concerne que la CI du dépôt et y est facultative. |
| **B — Utilité** | **OUVERTE** | La case R12 demande action, ETF, obligation, indice, devise, contrat à terme, avec la classe affichée. Mesuré : **action, ETF, indice et devise servies** (plus fonds, crypto, money markets), **obligation seulement par la catégorie `Fixed Income` des ETF/fonds**, **contrat à terme absent**. 4 des 6 classes nommées, plus 3 non demandées. Suffisant pour ouvrir la porte, insuffisant pour 5/5. |
| **C — Licence** | **OUVERTE** | **MIT**, mesurée par `gh api repos/JerBouma/FinanceDatabase/license` → `MIT | LICENSE`, recoupée par PyPI (`license: MIT`) et `pyproject.toml`. Les données **et** le code sont reprenables avec mention. |

Aucune porte fermée : la note se totalise.

## La note sur 20

| Critère | Note | Mesure |
|---|---|---|
| **Utilité** | **4 / 5** | Ce qui manque aujourd'hui au terminal, et ce que ce dépôt comble. `GET /discovery/search` (`app/routes/discovery.py:615`) interroge Yahoo (`yf.Search` + `yf.Lookup`) et **ne sert aucun ISIN** : chaque cotation porte `isin: null` et `isin_unavailable_reason: "yfinance_isin_is_unreliable"`, décision mesurée et documentée (`ASML.AS` rendait un ISIN argentin). Ici : **98 287 ISIN sur 123 489 actions (79,6 %)**, plus `mic`, `cusip`, `figi`, `composite_figi`, `shareclass_figi`, secteur, industrie, pays. **305 969 entrées sur 7 classes**, hors ligne. Pas 5/5 pour deux raisons mesurées : **aucun contrat à terme, aucune obligation en direct**, et le back sert **déjà** une classe d'actifs par `quote_type` (`app/services/yahoo_discovery.py:513, 571, 635`) — la case disait « aucune classe d'actifs affichée », ce n'est pas exact au niveau du back. |
| **Licence** | **3 / 3** | MIT mesurée par `gh api` (voir porte C), sur les données comme sur le code. |
| **Poids des dépendances** | **3 / 3** *(chemin retenu : les données seules)* | **Mesuré** : `compression/equities.bz2` (HTTP 200, **18 800 021 octets**, `application/octet-stream`) se décompresse à **111 247 502 octets** et se lit avec **le seul `bz2` + `csv` de la bibliothèque standard** → **123 489 lignes, 22 colonnes**. **Zéro paquet ajouté à l'image.** Le chemin Parquet, lui, exigerait `pyarrow` (que `requirements.txt` évite explicitement : « pandas 3.0 importe pyarrow (88 Mo) à chaque boot dès qu'il est présent ») — donc on prend le bz2. **Pour mémoire, le paquet pip vaudrait 0/3** : `pip install --dry-run --ignore-installed financedatabase==2.5.2` → **32 paquets**, dont `polars==2.2.0` + `polars-runtime-32` et `financetoolkit==2.4.4`, lequel exige `yfinance>=1.6` et rend l'installation **ResolutionImpossible** sous les épingles du back (`yfinance<0.3`). |
| **Maintenance** | **2 / 2** | Dernier commit de `main` **2026-12-13**, données rafraîchies **2026-12-13**, cron hebdomadaire actif et vérifié sur trois dimanches consécutifs, 2 issues ouvertes, non archivé, 9 726 étoiles. |
| **Tests et CI** | **2 / 2** | **32** fichiers de test (dont `test_invariants.py`, `test_layout.py`, `validation/test_integrity_model.py`, `validation/test_identifiers_model.py`). `Run Tests` et `General Linting` verts le 2026-12-06. Surtout : `scripts/check_database.py --restore` **annule** avant commit toute mise à jour qui casserait la base — un garde-fou sur la donnée, pas seulement sur le code. Un `Database Update` rouge le 2026-12-06T12:16:46Z, rattrapé par un succès à 12:18:20Z. |
| **Provenance** | **2 / 2** | Chaque classe a sa source nommée dans le workflow et dans `scripts/README.md` : annuaires officiels HKEX, NSE, JPX, ASX, TSX/TSXV, Nasdaq Trader, Xetra, Euronext, SIX ; OpenFIGI et SEC EDGAR pour l'enrichissement ; CoinGecko, ISO 4217 et Euronext pour cryptos/devises/indices. Les chiffres du README sont **régénérés par CI** et recoupent les comptes mesurés à l'unité près. |
| **Doublon avec l'existant** | **2 / 2** | Le terminal n'a **aucun référentiel multi-classes hors ligne**. Sa table `universe` est, de son propre aveu dans le code, « un INVENTAIRE, pas une autorité d'existence » (`AIXA` en est absent alors qu'AIXTRON cote) ; la recherche dépend d'un appel réseau à Yahoo et ne sert pas d'ISIN. Seul recouvrement mesuré : `quote_type` est déjà exposé. |
| **Coût réseau** | **1 / 1** | **Mesuré : un seul téléchargement de 18 800 021 octets** (actions) pour tout le référentiel actions, ou 13 263 276 octets en Parquet ; 17 909 603 octets pour les 7 classes en Parquet (somme des 7 `size_download` relevés). Rafraîchissement utile : **une fois par semaine** (la source ne bouge que le dimanche). Ensuite, **zéro requête par recherche** : la recherche devient locale, alors qu'aujourd'hui chaque `/discovery/search` appelle Yahoo. |
| **TOTAL** | **19 / 20** | Seuil ≥ 14 avec utilité ≥ 3 → **retenu**. |

## Décision

**RETENU — 19/20 — en données, pas en paquet.**

C'est la meilleure note des deux candidats, et elle tient à un fait simple :
ce dépôt ne nous demande ni clé, ni carte, ni paquet. Il nous donne
**305 969 lignes de CSV sous MIT, rafraîchies tous les dimanches**, lisibles
avec la bibliothèque standard.

**Ce qu'on en reprend concrètement :**

1. **Les 7 fichiers `compression/*.bz2`**, tirés une fois par semaine et
   stockés chez nous (table ou fichier), pour bâtir le référentiel du lot
   P15 / R12 : symbole, **classe d'actifs**, nom, place (`exchange` + `mic`),
   devise, pays, secteur/industrie ou catégorie/famille, et **ISIN**. La
   classe d'actifs demandée par la case vient du fichier d'où la ligne sort —
   elle n'a pas à être devinée.
2. **Les 98 287 ISIN des actions**, qui comblent précisément le trou que
   `app/routes/discovery.py` nomme déjà (`isin_unavailable_reason:
   "yfinance_isin_is_unreliable"`) : un ISIN de source officielle (OpenFIGI,
   annuaires de places) à la place d'un ISIN que le back refuse de servir
   parce qu'il serait faux.
3. **Les 82 436 indices et 2 516 devises**, que la recherche Yahoo du back
   couvre mal et qui font deux des classes demandées par R12.
4. **Le `base_url` surchargeable et `use_local_location`** : si l'on voulait
   un jour le paquet, il sait lire un miroir local. Ce n'est pas le chemin
   retenu, mais c'est une porte de sortie qui ne coûte rien à noter.

**Ce qu'on ne reprend pas** : `pip install financedatabase` (32 paquets,
Polars, et `ResolutionImpossible` par FinanceToolkit → yfinance ≥ 1.6), le
cache Parquet du paquet (il exigerait `pyarrow`, 88 Mo), et son serveur MCP
(le back a le sien).

**Ce qu'il faudra chercher ailleurs** : les **contrats à terme** et les
**obligations en direct**, que ce dépôt ne porte pas. Deux des six classes de
la case R12 restent ouvertes après ce lot. À écrire dans la file : le
référentiel P15 sera multi-classes mais pas complet, et ce n'est pas un défaut
d'intégration.

## Ce que cette fiche ne prouve pas

- **Elle ne prouve pas que les 305 969 lignes sont justes.** Elle prouve
  qu'elles sont au nombre annoncé, datées du 2026-12-13, et que 8 symboles
  sondés sur 8 (dont les 6 du portefeuille) portent le bon nom, la bonne place
  et le bon ISIN. Aucun contrôle de masse de la justesse des ISIN, des
  secteurs ou des capitalisations n'a été fait.
- **Elle ne mesure pas la couverture par place.** 88 fichiers d'actions
  existent, mais rien ne dit ici si une place donnée est complète ou
  partielle ; `scripts/README.md` n'a pas été lu en entier.
- **Elle ne mesure pas la latence de la radiation** : 1 723 ETF sont marqués
  `delisted`, mais on ignore combien de temps s'écoule entre la radiation
  réelle et la marque. Les actions, elles, portent une colonne `delisted`
  dont le remplissage n'a pas été compté.
- **Rien du dépôt n'a été exécuté ni installé.** Les deux `pip install` sont
  des `--dry-run`, et les CSV/Parquet/bz2 n'ont été lus que par la
  bibliothèque standard et `pyarrow` (métadonnées seulement), depuis un
  répertoire séparé des scripts, avec `python -I`.
- **Le schéma GitDiagram date du 2025-03-30**, vingt mois avant aujourd'hui :
  il ne décrit pas le dépôt actuel, et seul ce qui a été recoupé dans le code
  figure ici.
- **La taille de 6,5 Go du dépôt** est celle de l'historique Git, pas celle du
  jeu de données servi (170 Mo en CSV, 19 Mo pour les actions en bz2). Un
  `git clone` complet, lui, coûterait les 6,5 Go — raison de plus pour tirer
  les fichiers par `raw.githubusercontent.com`.
