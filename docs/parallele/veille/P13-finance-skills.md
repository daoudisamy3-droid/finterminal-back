# himself65/finance-skills — RETENU (16/20), périmètre restreint

Le nom de l'artefact était **exact** : le dépôt existe sous `himself65/finance-skills`.

## Fiche d'identité

| Élément | Valeur mesurée | Commande qui l'a lue |
|---|---|---|
| Nom complet | `himself65/finance-skills` | `gh api repos/himself65/finance-skills --jq '.full_name'` |
| Licence | **MIT** (LICENSE, 1 066 octets) | `gh api repos/.../license --jq '[.license.spdx_id,.license.name,(.size\|tostring)]\|@tsv'` |
| Archivé | **non** (`false`) | `gh api repos/... --jq '.archived'` |
| Copie d'un autre dépôt | **non** — `fork=false`, `parent=none` | `gh api repos/... --jq '.fork, (.parent.full_name // "none")'` |
| Étoiles | **3 687** | `gh api repos/... --jq '.stargazers_count'` |
| Forks | 416 | `gh api repos/... --jq '.forks_count'` |
| Issues ouvertes | **0** | `gh api repos/... --jq '.open_issues_count'` |
| Taille | **1 656 Ko** (~1,6 Mo), 177 fichiers | `gh api repos/... --jq '.size'` + sortie Gitingest « Files analyzed: 177 » |
| Créé le | 2026-03-13 | `gh api repos/... --jq '.created_at'` |
| **Dernier commit (branche `main`)** | **2026-10-25T07:34:56Z** — soit **51 jours** avant la mesure (15/12/2026) | `gh api 'repos/himself65/finance-skills/commits?per_page=1' --jq '.[0].commit.committer.date'` |
| Attention au piège | `pushed_at` vaut 2026-11-04, **dix jours plus récent** que le dernier commit de `main` : c'est bien 2026-10-25 qui fait foi | `gh api repos/... --jq '.pushed_at'` vs la commande ci-dessus |
| Branche principale | `main` | `gh api repos/... --jq '.default_branch'` |
| CI | **4 workflows actifs** : `Skill Lint`, `opencli-plugin-test`, `Plugin Packages`, `Release Skills and Plugins` | `gh api repos/.../actions/workflows --jq '.workflows[] \| [.name,.state] \| @tsv'` |
| Dernières exécutions CI | **3 × `success`**, toutes le 2026-10-25 | `gh api 'repos/.../actions/runs?per_page=3' --jq '.workflow_runs[] \| [.name,.conclusion,.created_at] \| @tsv'` |
| Ingestion | Gitingest complet : **217,2 k tokens**, 177 fichiers, 857 414 octets | `python -m gitingest https://github.com/himself65/finance-skills -o finance-skills.txt` |

## Les skills, comptés

**Le README n'annonce aucun nombre de skills** — il ne parle que de « 6 plugins » (2 occurrences, lignes 421 et 545 du texte ingéré). Le comptage réel :

- **Fichiers `SKILL.md` : 26.**
- **Noms distincts : 26.** Pas de duplication ici, contrairement à `claude-trading-skills` et à `anthropics/financial-services` : un nom = un fichier.

Répartition par plugin (`gh api repos/.../git/trees/main?recursive=1 --jq '.tree[].path' | grep -E '/SKILL.md$'`) :

| Plugin | Skills |
|---|---|
| `market-analysis` | 11 |
| `data-providers` | 6 |
| `social-readers` | 6 |
| `startup-tools` | 1 |
| `ui-tools` | 1 |
| `skill-creator` | 1 |

### Les skills qui servent une case P13

Tous les skills `market-analysis` suivent le même patron, lu dans quatre fichiers en entier : une sonde shell (`python3 -c "import yfinance..."`), puis `pip install -q yfinance pandas numpy` si besoin, puis le calcul. **Aucune clé, aucun compte** (`grep -oiE "yfinance|API key"` sur `company-valuation` → 12 × yfinance, 0 × API key ; idem `stock-liquidity` → 14 × yfinance).

| Skill | Sa méthode | Données qu'il exige | Outil MCP FinTerminal qui les remplace | Poste de l'équipe |
|---|---|---|---|---|
| **`options-payoff`** | Courbe de P&L à l'échéance (valeur intrinsèque) **plus** valeur théorique Black-Scholes au DTE/IV courant, en HTML interactif avec curseurs (strikes, prime, IV, DTE, spot) ; sort max profit, max perte, points morts, P&L au spot. Gère verticales, calendaires, diagonales, ratios, papillons, condors, straddles, strangles, covered calls, et l'extraction depuis une capture de courtier | Strikes et primes saisis ou lus sur capture ; cote spot | **`ticker_quote`** (spot) + **`ticker_implied_volatility`** / **`ticker_volatility_cones`** (IV) ; le reste est du calcul pur | Front / dérivés |
| **`etf-premium`** | Prime ou décote du prix de marché d'un ETF **vis-à-vis de sa VNI**, comparaison et criblage entre ETF, explication de l'écart, et décomposition d'un saut en part VNI vs part structurelle (gamma des teneurs de marché, arbitrage création/rachat bloqué, sentiment). Visé en particulier sur les ETF obligataires, internationaux, à levier, inverses, matières premières et crypto | yfinance : prix et VNI | **`ticker_quote`** + **`ticker_profile`** ; la VNI reste à router (trou de données identifié) | Portefeuille / ETF |
| **`stock-liquidity`** | Note de liquidité composite : fourchette achat-vente, volume et **volume en dollars (ADTV)**, profondeur au premier rang et sur options, **impact de marché en racine carrée** et glissement estimé, ratio de rotation, **illiquidité d'Amihud** | yfinance | **`ticker_ohlcv`** (volume), **`ticker_quote`** (fourchette), **`ticker_profile`** (flottant) | Risque / exécution |
| `stock-correlation` | Pairs corrélées d'un ticker, bêta et écart entre tickers, matrice de corrélation d'un groupe, **corrélation glissante et dépendante du régime** | yfinance, pandas, numpy | **`ticker_ohlcv`** + **`tickers_batch`** ; `ticker_peers` et `ticker_also_viewed` pour l'amorce de l'univers | Risque |
| `saas-valuation-compression` | Évolution du multiple d'ARR d'un éditeur **privé** d'un tour de table à l'autre, et attribution de la compression aux cycles de taux, à la décélération de croissance, au récit (prime IA), à la concurrence et à la demande d'investisseurs, face aux médianes du marché privé | **Recherche web** (pas de yfinance) | Aucun — données de marché privé, hors de notre périmètre coté | Hors périmètre |
| `hormuz-strait` | Suivi du détroit d'Ormuz | Sources publiques | **`macro_chokepoints`** — **doublon** | Macro |

### Doublons francs avec l'existant (à ne pas porter)

| Skill | Ce qu'il fait | Ce que nous servons déjà |
|---|---|---|
| `company-valuation` | DCF + multiples de pairs + somme des parties, mélangés en un prix implicite, avec grille de sensibilité WACC / croissance terminale et scénarios haussier/base/baissier | `ticker_dcf`, `ticker_equity_valuation`, `ticker_relative_valuation`, `ticker_cost_of_capital`, `ticker_valuation_bands` — **doublon complet, y compris le DCF inversé** |
| `estimate-analysis` | Consensus BPA et CA par période, dispersion, révisions à 7/30/60/90 jours, ampleur des révisions haussières/baissières, précision historique | `ticker_analyst_estimates`, `ticker_estimate_revisions`, `ticker_growth_estimates`, `ticker_earnings_surprises` |
| `earnings-preview` / `earnings-recap` | Dossier avant/après publication | `ticker_earnings_calendar`, `ticker_earnings_documents`, `ticker_earnings_surprises`, `ticker_analyst_estimates` |
| `fintel-data` | Intérêt vendeur, ratio de couverture, coût d'emprunt, volume vendeur, défauts de livraison, 13F, initiés, objectifs de cours | `ticker_short_interest`, `ticker_short_volume`, `ticker_fails_to_deliver`, `short_positions_intl`, `ticker_holders`, `ticker_insiders`, `ticker_price_target` |
| `sepa-strategy` | Méthode SEPA de Minervini | `ticker_technicals` |
| `finance-sentiment` | Sentiment de marché | `research_signals`, `ticker_news` |

## Le schéma

**GitDiagram obtenu.** `https://gitdiagram.com/himself65/finance-skills` → mesure `curl` : **HTTP 200, 217 977 octets, `text/html; charset=utf-8`**, avec un `flowchart TD` Mermaid présent.

Il montre un nœud « Agent / User » qui attaque quatre groupes de skills (market analysis, data providers, social readers, divers) et, surtout, **deux runtimes OpenCLI détaillés** : le lecteur Hyperliquid (`markets.js` → `api.js` → `api.hyperliquid.xyz/info`, avec normaliseurs marchés / financement / carnet / chandelles) et le lecteur TradingView (`screener.js` → `scanner.js` / `news.js` → `cookies.js` → `cdp.js` → TradingView).

**C'est ce schéma qui a levé le drapeau décisif**, et le code l'a confirmé : la flèche `cookies.js --"harvests cookies"--> cdp.js` est réelle. Vérification dans les sources ingérées (`grep -n -iE "harvest|getCookies"` sur `finance-skills.txt`) :

> ligne 2863-2866 : « 1. Connect to the running app's CDP (`http://127.0.0.1:9222/json/version`) … 3. Call `Storage.getCookies` to harvest the user's `.tradingview.com` session cookies … 4. Fire HTTP requests from Node directly with those cookies in a `Cookie` header — no browser, no CORS preflight »
>
> ligne 2868 : « This was discovered the hard way: page-context `fetch()` from any TradingView page is blocked by CORS preflight, even though the website itself uses these endpoints. »

La page GitDiagram prévient qu'elle est générée par IA et que beaucoup d'instructions de skills n'ont pas été échantillonnées ; sa date de dernière mise à jour affichée est le 2026-10-01. Les deux runtimes, eux, sont recoupés fichier par fichier dans l'ingestion.

## Les trois portes

**Porte A — FERMÉE pour 3 skills sur 26, OUVERTE pour les 23 autres.**

Fermée, et ces skills ne sont pas notés :
- **`tradingview-reader` et `tradingview-mcp`** : moissonnage des cookies de session `.tradingview.com` de l'utilisateur via le protocole CDP, **expressément pour contourner le préflight CORS qui bloque ces endpoints** (citations ci-dessus). C'est un contournement du contrôle d'accès du site avec la session connectée de l'utilisateur. Écartés, quelle que soit leur utilité.
- **`fintel-data`** : exige une clé de `fintel.io`, plateforme sur abonnement. Et accessoirement doublon complet de sept de nos outils.

Ouverte pour le reste, en particulier les 11 skills `market-analysis` : yfinance sans clé ni compte, installé par `pip`, aucune détection de robot, licence MIT sans clause de reprise. Le lecteur Hyperliquid est lui aussi propre — le code le dit : « Every command hits `https://api.hyperliquid.xyz/info` directly — no API key, no auth, no cookies, no running app » (ligne 1647) — mais la crypto est hors de notre case.

Les 6 `social-readers` (Twitter, Telegram, Discord, LinkedIn, YC, OpenCLI) ne sont **pas notés non plus**, pour porte B : aucune case P13 à servir.

**Porte B — OUVERTE** sur le périmètre retenu. Trois cases précises que nous ne servons pas : la courbe de payoff d'options avec valeur Black-Scholes, la prime/décote d'un ETF contre sa VNI, et la note de liquidité (Amihud, impact en racine carrée, ADTV, rotation). Ce qu'ils calculent est bien ce que la case demande.

**Porte C — OUVERTE.** MIT (`spdx_id = "MIT"`, LICENSE de 1 066 octets). Code et données reprenables.

## La note sur 20

Notée sur le périmètre dont la porte A est ouverte et la porte B pertinente : les 11 skills `market-analysis`. Les 3 skills fermés par la porte A et les 6 `social-readers` fermés par la porte B ne sont pas notés.

| Critère | Note | Mesure |
|---|---|---|
| Utilité | **3 / 5** | 3 cases réellement nouvelles sur 11 skills évalués (`options-payoff`, `etf-premium`, `stock-liquidity`), plus la corrélation glissante en appoint. Pas davantage : `company-valuation`, `estimate-analysis`, `earnings-preview`/`-recap` recouvrent exactement nos outils de valorisation et d'analystes. |
| Licence | **3 / 3** | MIT. |
| Poids des dépendances | **3 / 3** | yfinance + pandas + numpy, **aucune clé**, dépôt de 1 656 Ko / 177 fichiers. Les skills sondent l'environnement avant d'installer quoi que ce soit. Le plus léger des quatre candidats. |
| Maintenance | **2 / 2** | Non archivé ; dernier commit de `main` **2026-10-25**, soit 51 jours — sous les 6 mois, donc plein. |
| Tests et CI | **1 / 2** | 4 workflows actifs, 3 dernières exécutions en `success` le 2026-10-25. Mais ce sont du **lint de skills et de l'empaquetage** (`Skill Lint`, `Plugin Packages`, `Release Skills and Plugins`) : rien ne teste numériquement un Black-Scholes, une VNI ou un Amihud. 0 issue ouverte. |
| Provenance | **2 / 2** | 3 687 étoiles, 416 forks, auteur nommé et identifiable, avertissement « Not financial advice » et « yfinance is not affiliated with Yahoo, Inc. » répété dans chaque skill. |
| Doublon avec l'existant | **1 / 2** | 6 skills au moins doublonnent franchement (valorisation, estimations, résultats, Fintel, SEPA, Ormuz) ; les 3 retenus ne doublonnent rien. |
| Coût réseau | **1 / 1** | yfinance seul, gratuit, sans quota facturé. |
| **Total** | **16 / 20** | |

## Décision

**RETENU**, à 16/20 et 3/5 en utilité (les deux seuils sont franchis : ≥ 14 et ≥ 3), **mais sur un périmètre explicitement restreint**.

On porte trois méthodes, et trois seulement : **`options-payoff`** (payoff à l'échéance + valeur Black-Scholes, branché sur `ticker_quote` et `ticker_implied_volatility`), **`stock-liquidity`** (Amihud, impact en racine carrée, ADTV, rotation, sur `ticker_ohlcv`), et **`etf-premium`** (prime/décote contre VNI — en notant que la VNI est une donnée que nous ne servons pas encore et qu'il faudra router).

On écarte nommément : les deux skills TradingView (moissonnage de cookies de session via CDP pour contourner le préflight CORS), `fintel-data` (clé d'une plateforme payante, et doublon de sept de nos outils), les six lecteurs sociaux (aucune case), et les six doublons de valorisation et de résultats.

**Remarque utile pour le projet** : c'est le seul des quatre candidats dont le patron d'installation — sonder l'environnement, puis installer seulement ce qui manque, puis calculer — mérite d'être copié tel quel pour nos propres skills.

## Ce que cette fiche ne prouve pas

- **J'ai lu 9 des 26 SKILL.md** en entier ou en frontmatter complet : `estimate-analysis`, `stock-correlation`, `options-payoff`, `etf-premium`, `earnings-preview`, `company-valuation` (13 397 o), `stock-liquidity` (20 026 o), `saas-valuation-compression` (7 297 o), `fintel-data`. Les 17 autres sont jugés sur leur nom, leur plugin et le schéma. `company-valuation` et `stock-liquidity` **n'ont pas pu être lus par Gitingest** (`Error reading file with 'cp1252'` pour l'un, « [Binary file] » pour l'autre) et ont dû être repris par `gh api ... | base64 -d` — un rappel que l'ingestion n'est pas exhaustive en silence.
- **Je n'ai exécuté aucun code du dépôt** : ni le Black-Scholes d'`options-payoff`, ni l'Amihud de `stock-liquidity`. Leur justesse numérique n'est pas vérifiée, et la CI ne la vérifie pas non plus.
- Le contournement CORS est établi **par les commentaires du code source lu dans l'ingestion**, pas par exécution : je n'ai pas lancé `cdp.js` et n'ai pas vérifié qu'il fonctionne. Cela ne change rien à la décision — l'intention documentée suffit à fermer la porte A.
- Je n'ai **pas** lu les conditions d'utilisation de TradingView ni de Fintel : je qualifie le moissonnage de cookies de contournement d'après ce que le code dit faire et pourquoi, pas d'après une clause citée.
- La prime/décote d'`etf-premium` suppose une VNI fiable ; **je n'ai pas vérifié que yfinance sert réellement une VNI exploitable** pour les ETF visés, ni que nos outils pourraient la fournir. Le trou de données est signalé, pas mesuré.
- `0 issue ouverte` est un fait, mais je n'ai pas regardé si les issues sont désactivées sur le dépôt : l'absence d'issues n'est donc pas une preuve d'absence de bugs signalés.
