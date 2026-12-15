# P13 · `cosminchirita/sql-stock-market-data-warehouse` — ÉCARTÉ (porte B)

Analysé le 2026-12-15, ligne R103, lot P13. `P0.md` est la grille.

## Fiche d'identité (`gh api`, 2026-12-15)

| | |
| --- | --- |
| Licence | **MIT** (`.license.spdx_id`) |
| Dernier commit de `main` | **2026-06-23T11:29:47Z** (`commits?per_page=1` → `.[0].commit.committer.date`), « Improve README and project documentation » |
| Archivé | non — `fork` : non |
| Taille, étoiles | 297 Ko, **1 étoile** |
| Créé | 2026-06-23T11:17:04Z — **le dépôt entier tient en 12 minutes de commits** |

`pushed_at` dit `11:29:51Z`, 4 s après le commit : pas d'écart ici, mais la date
servie est celle du commit, comme la règle l'impose.

## Les trois lectures

1. **Gitingest** (CLI) : 8 fichiers, **2,2 k tokens**, tout lu, rien de ciblé à faire.
   Le README n'est pas rendu par gitingest (`Error reading file with 'cp1252'`) ;
   relu par `gh api contents/README.md`.
2. **GitDiagram** : `https://gitdiagram.com/cosminchirita/sql-stock-market-data-warehouse`
   rend **HTTP 200, 52 728 octets, `text/html`**, et `grep -c flowchart` = **0**,
   `grep -c mermaid` = **0**. C'est la coquille de l'application (son `<title>` est
   « Sql-stock-market-data-warehouse: how it works (diagram) », généré par gabarit).
   **Le diagramme n'est PAS obtenu.** Le piège déjà payé, repayé à l'identique.
3. **`gh api`** : ci-dessus.

Aucun fichier `.sql` n'a été exécuté : les quatre sont lus comme du texte.

## Ce que le dépôt contient, mesuré

Arbre complet : `README.md`, `LICENSE`, `data/stock_prices.csv`, et `sql/` à cinq fichiers.

- **4 tables** (`sql/01_create_tables.sql`), en **SQLite** (`INTEGER PRIMARY KEY AUTOINCREMENT`,
  syntaxe propre à SQLite, pas à Postgres) : `companies`, `stock_prices`,
  `technical_indicators`, `news_sentiment`.
- **`data/stock_prices.csv` est VIDE** (gitingest : `[Empty file]`) — le seul fichier de
  données annoncé par l'arbre ne contient rien.
- Les données vivent donc dans `02_insert_sample_data.sql` : **4 émetteurs et 12 lignes de
  prix**, inventées à la main (AAPL à 180, NVDA à 850). **Elles sont datées des 1er, 2 et
  3 janvier 2026, dont le 1er janvier, jour de fermeture des marchés américains.** Une série
  de prix qui porte une séance inexistante n'est pas un échantillon, c'est un décor.
- `test_views.sql` n'est pas un test : deux `SELECT *` sans aucune assertion. **Ni test, ni CI**
  (aucun `.github/`).
- Aucune source de données nommée : ni fournisseur, ni date de collecte, ni unité, ni devise.

## Les trois portes

| porte | état | mesure |
| --- | --- | --- |
| **A. Accès** | ouverte | aucune clé, aucun service, aucun appel sortant |
| **B. Utilité** | **FERMÉE** | voir ci-dessous |
| **C. Licence** | ouverte | MIT, texte standard non altéré |

**Porte B, la mesure.** La case que la Veille lui assignait est le référentiel d'instruments,
**S16** (`docs/parallele/specs.md` §S16). S16 demande par instrument : symbole **par source**,
**ISIN**, **MIC**, **devise**, type, pays, nomenclature de classification nommée, statut halal
daté et périmé, exclusions, composition d'ETF, **statut (actif / suspendu / radié)**,
**`valid_from` / `valid_to`** — plus une table `corporate_action` entière (dividende, division,
regroupement, fusion, changement de symbole, radiation, avec dates d'annonce, de détachement,
de paiement et d'effet).

La table `companies` du dépôt porte **4 colonnes** : `ticker`, `company_name`, `sector`,
`exchange`. Donc :

- **0 des 5 champs d'identité que S16 rend obligatoires** (ISIN, MIC, devise, `valid_from`,
  `valid_to`) ;
- **0 table d'événement sur titre** — or c'est la moitié de S16, et c'est la moitié qui porte
  les tests que S16 exige (« une division appliquée laisse la valeur de la ligne inchangée ») ;
- `exchange` est un nom de place en texte libre (`'NASDAQ'`), pas un MIC ISO 10383 — notre
  `universe` sépare déjà les deux (`exchange` **et** `mic`) parce que les confondre a un coût
  mesuré sur la recherche de symbole.

Ce que le dépôt modélise n'est pas ce que la case demande. **Porte B fermée, donc aucune note
n'est faite** — c'est la règle de `P0.md` : on ne note pas ce qu'une porte a fermé.

## Le doublon, compté quand même

La porte décide seule, mais le compte est dû (consigne R103) : **4 capacités sur 4 sont déjà
bâties chez nous**, et l'une des quatre est un dessin que le dépôt a explicitement refusé.

| table du dépôt | chez nous | état |
| --- | --- | --- |
| `companies` | table `universe` (112 k lignes, `symbol`/`name`/`sector`/`industry`/`country`/`exchange`/`mic`/`delisted`/`snapshot_date`/`snapshot_date_source`) | **déjà fait, et plus riche** |
| `stock_prices` | `/ticker/{s}/ohlcv`, servi à la demande, **jamais stocké** | **déjà fait — et le stockage est un dessin REFUSÉ** |
| `technical_indicators` (ma50, ma200, rsi, macd) | `/ticker/{s}/technicals` | **déjà fait** |
| `news_sentiment` | `/ticker/{s}/news` | **déjà fait** (et nous ne servons aucun score de sentiment : ce serait un verdict) |

Le point qui tranche : **stocker les séries de prix est une décision déjà prise et déjà
écrite contre**. `CLAUDE.md` (section « Ratios financiers du screener ») mesure l'arbitrage —
l'option « séries stockées » pesait **710 518 lignes et 133 Mo**, elle a été rejetée au profit
de 6 909 lignes et 6,2 Mo. Reprendre `stock_prices` ne serait pas un ajout, ce serait la
réouverture d'un arbitrage tranché sur mesure.

Et la cinquième capacité, le sentiment, est refusée par doctrine : nos quatre vocabulaires de
signal sont nommés et cloisonnés (`ACCUMULATION`/`DISTRIBUTION`, `BREADTH_UP`/`BREADTH_DOWN`,
position courte ouverte, positionnement CFTC). Un `sentiment_label: 'Bullish'` est exactement
le verdict que le terminal n'émet pas.

## Décision

**ÉCARTÉ.** Porte B fermée : le schéma ne répond à aucun des champs d'identité de S16 et ne
porte aucun événement sur titre. Et à titre surabondant, **4 de ses 4 tables sont déjà
servies**, dont une par un dessin que nous avons mesuré et rejeté.

**Rien à reprendre, pas même une requête.** Les six requêtes de `03_analysis_queries.sql`
(dernier cours, moyenne, rendement quotidien par `LAG`, volume cumulé, signal RSI/MA,
agrégat de sentiment) sont toutes servies, et la cinquième émet un verdict
(`'Oversold'`/`'Bullish Trend'`) que la doctrine interdit.

## Ce que cette fiche ne prouve pas

- Le diagramme GitDiagram n'a pas été obtenu : l'architecture n'a été recoupée que par le code,
  ce qui suffit ici (8 fichiers) et ne suffirait pas sur un gros dépôt.
- Aucun `.sql` n'a été joué : la validité syntaxique des quatre fichiers sous SQLite est
  **non vérifiée**, et ne change rien à la décision.
