# P13 · Décision sur cinq dépôts de la Veille (GH 6 à 10)

Ligne **R103**, lot **P13**, campagne du **2026-12-15**. Grille : `docs/parallele/P0.md`.
Trois des cinq étaient marqués « non lu (limite de lecture) » : **personne ne les avait
jamais ouverts. Les cinq le sont maintenant.**

## Le tableau

| # | dépôt | licence (`gh api`) | dernier commit de la branche principale | décision |
| ---: | --- | --- | --- | --- |
| 6 | `cosminchirita/sql-stock-market-data-warehouse` | **MIT** | **2026-06-23** | **ÉCARTÉ** — porte B |
| 7 | `jainil20/SQL---Finance-and-Market-Analysis` | **aucune** (tous droits réservés) | **2023-10-04** | **ÉCARTÉ** — portes B **et** C |
| 8 | `hong1yuan/market` | **aucune** (tous droits réservés) | **2018-07-26** | **ÉCARTÉ** — portes B **et** C |
| 9 | `wanghemath/Book-MathFinance` | `NOASSERTION` → **CC BY-NC 4.0** | **2026-06-22** | **NOTION** — porte C fermée, pas un outil |
| 10 | `formal-applied-math/formal-mathfin` | **Apache-2.0** | **2026-12-15** (le jour même) | **S'INSPIRER — 13/20** |

Aucun n'est archivé. Les dates viennent toutes de `commits?per_page=1` →
`.[0].commit.committer.date`, **jamais de `pushed_at`**.

**Une seule note sur cinq a été faite.** Quatre dépôts sont décidés par une porte, et `P0.md`
interdit de noter ce qu'une porte a fermé.

## Les cinq existent — mais deux portent un nom qui ment

Les cinq noms ont été vérifiés par `gh api repos/<owner>/<repo>` avant tout ingest.
**Les cinq existent** : aucun `iex-cppparser` cette fois, aucune recherche `gh search repos`
nécessaire. Mais le contrôle a tout de même trouvé deux fausses pistes, d'une autre nature :

1. **`jainil20/SQL---Finance-and-Market-Analysis` n'a rien de financier.** C'est l'exercice de
   reporting commercial « AtliQ Hardware » du cours Codebasics : ventes brutes du client
   « Croma », classement des produits, justesse de prévision de ventes. « market » y désigne
   une **zone de vente** (`'India'`), « finance » la **comptabilité de vente** (remises avant
   et après facture). **Zéro ligne touche un prix de titre.** Le titre est celui de son auteur,
   et il décrit un contenu qui n'existe pas.
2. **`hong1yuan/market` : le `data.sql` que la Veille citait est un schéma de droits d'accès.**
   4 163 octets, export Navicat du 2018-07-25, **5 tables** — `sys_menu_info`, `sys_role_info`,
   `sys_role_menu`, `sys_user_info`, `sys_user_role` — et **5 `INSERT`** qui posent un menu de
   démonstration et un rôle d'administrateur. La description GitHub le disait depuis le début,
   en chinois : `后台管理小项目`, « petit projet d'administration de back-office ».
   La mention « contient un `data.sql` » était **vraie et entièrement trompeuse**.

**La leçon de méthode** : la vérification d'existence par `gh api` ne suffit pas. Un dépôt peut
exister, répondre 200, porter le bon nom — et parler d'autre chose. Ce qui l'a tranché ici,
c'est la **description GitHub** pour l'un et les **noms de tables** pour l'autre, deux lectures
qui coûtent un appel d'API chacune.

## GitDiagram : zéro diagramme sur cinq

| dépôt | code | octets | `content-type` | `grep -c flowchart` |
| --- | ---: | ---: | --- | ---: |
| sql-stock-market-data-warehouse | 200 | 52 728 | `text/html` | **0** |
| SQL---Finance-and-Market-Analysis | 308 → **200** | 52 596 | `text/html` | **0** |
| market | 200 | 51 596 | `text/html` | **0** |
| Book-MathFinance | 308 → **200** | 51 858 | `text/html` | **0** |
| formal-mathfin | 200 | 52 200 | `text/html` | **0** |

**Le piège déjà payé s'est repayé cinq fois sur cinq.** 200, ~52 Ko, `text/html`, et aucun
diagramme : c'est la coquille de l'application. Le `<title>` est lui-même trompeur — il porte
« how it works (diagram) », généré par gabarit à partir du nom du dépôt, sur une page qui ne
contient **ni `flowchart`, ni `mermaid`, ni `graph TD`**.

**Deux faits neufs à ajouter au dossier du piège** : (1) l'URL n'est pas celle qu'on écrit —
un nom à majuscules rend **308** et redirige vers sa forme minuscule, qu'il faut suivre
(`curl -sL`) avant de conclure quoi que ce soit ; (2) **un 308 n'est pas un échec et un 200
n'est pas un succès** — les deux mènent à la même coquille. Seul `grep -c flowchart` tranche.

**Troisième lecture donc manquante sur les cinq dépôts.** L'architecture a été recoupée par le
code et par l'arbre de l'API, ce qui suffisait ici : quatre des cinq sont minuscules, et le
cinquième décrit son organisation dans son README.

## Le doublon, qui devait décider — et qui a décidé

L'état de départ, mesuré dans le dépôt le 2026-12-15 : **44 tables**
(`grep -c __tablename__ app/db/models.py`), **159 déclarations de route**
(`@router.get|post|put|delete` sur `app/routes/*.py`), **141 décorateurs d'outil MCP**
(86 `data` + 53 `ticker` + 1 `batch` + 1 `health`). La consigne annonçait 43 tables et
157 routes : **l'écart est dans le bon sens et il est normal** — un compteur écrit se périme,
c'est la règle même de `CLAUDE.md`.

### Le candidat « le plus prometteur » est le plus vide

`cosminchirita/sql-stock-market-data-warehouse` était désigné comme tel. Mesuré :

- **8 fichiers, 2,2 k tokens**, un dépôt créé et terminé en **12 minutes** (créé 11:17:04,
  dernier commit 11:29:47) ;
- **4 tables en SQLite** (`INTEGER PRIMARY KEY AUTOINCREMENT`), pas en Postgres ;
- **`data/stock_prices.csv` est VIDE** — le seul fichier de données de l'arbre ;
- les données sont **12 lignes écrites à la main**, datées des 1er, 2 et 3 janvier 2026,
  **dont le 1er janvier, jour de fermeture des marchés américains** ;
- `test_views.sql` est **deux `SELECT *` sans assertion** ; ni test, ni CI.

**Porte B fermée, et c'est la mesure qui la ferme** : la case qu'il devait servir est **S16**
(référentiel d'instruments). S16 exige par instrument l'ISIN, le MIC, la devise, le statut
(actif / suspendu / radié), `valid_from`, `valid_to`, plus une table `corporate_action`
entière. Sa table `companies` porte **4 colonnes** — `ticker`, `company_name`, `sector`,
`exchange` — soit **0 des 5 champs d'identité obligatoires** et **0 table d'événement sur
titre**, c'est-à-dire la moitié de S16, celle qui porte les tests que S16 réclame.

Et le compte du doublon, dû même quand une porte a décidé : **4 capacités sur 4 déjà bâties**
(`companies` → `universe` ; `stock_prices` → `/ohlcv` servi à la demande ;
`technical_indicators` → `/technicals` ; `news_sentiment` → `/news`). Avec un cas aggravant :
**stocker les séries de prix est un dessin déjà mesuré et REJETÉ** — l'option « séries
stockées » pesait 710 518 lignes et 133 Mo, écartée au profit de 6 909 lignes et 6,2 Mo
(`CLAUDE.md`, ratios du screener). Reprendre `stock_prices` rouvrirait un arbitrage tranché.

Sa cinquième idée, le score de sentiment, est refusée par doctrine : `'Bullish'` est un verdict,
et le terminal n'en émet pas — nos quatre vocabulaires de signal sont nommés et cloisonnés.

### Et le seul candidat sérieux est déjà fait lui aussi

`formal-mathfin` est un vrai projet : Apache-2.0, 1 593 fichiers, **1 357 `.lean`**, 17
workflows CI, 30 fichiers de test, arXiv, DOI Zenodo, commit du jour. Les quatre corpus qui
touchent nos familles ont été ouverts et comptés : **78/78, 64/64, 84/84 `full`**, et
**9 `full` + 2 `reduced_core`** pour le DCF — 237 entrées vérifiées sur les 1 148 annoncées.

**Les quatre sont déjà servis chez nous** : VaR et CVaR plus leur contrôle hors échantillon
(Kupiec, Christoffersen, feu de Bâle, `var_backtest.py`), Markowitz et bêta (`risk.py`),
DCF et Gordon (`equity_models.py`). Et les ~900 entrées restantes portent sur des instruments
que le terminal **n'évalue pas**. D'où **doublon 1/2**, **utilité 2/5**, et un total de
**13/20**.

## Le seuil de 14, et l'épreuve que `P0.md` attendait

`P0.md` se terminait ainsi : *« le seuil de 14 n'a encore départagé personne. Le premier
candidat qui tombe entre 12 et 15 est celui qui le mettra à l'épreuve. »*

**`formal-mathfin` tombe à 13.** Il est donc le premier à entrer dans la fourchette — **et il
n'éprouve pourtant pas le seuil**, parce que la seconde condition tranche avant lui : « retenu »
exige **au moins 3 en utilité**, et il est à 2. Un dépôt exemplairement tenu, maintenu le jour
même, sous licence permissive, avec une CI que nous pourrions lui envier, reste « s'inspirer » —
non pour un défaut de qualité, mais parce que **rien chez nous ne demande ce qu'il produit**.

C'est le constat le plus utile de la campagne : **la grille ne récompense pas la qualité, elle
récompense l'adéquation à une case.** Les deux conditions du seuil sont indépendantes, et c'est
la seconde qui a mordu. Le seuil de 14 reste donc **non éprouvé**, et il faut le dire.

## Ce qu'il y a à reprendre

**Aucun dépôt retenu. Donc aucun code à reprendre.** Une seule chose mérite d'être relevée, et
ce n'est pas du code :

- **`tests/test_readme_claims.py`** de `formal-mathfin` — un test qui vérifie la prose du README
  contre le dépôt. C'est le remède exact au défaut que `CLAUDE.md` documente **cinq fois** sur
  ses propres compteurs d'outils MCP (« ne jamais croire la liste »). Nos tests épinglent des
  compteurs ; celui-là teste la phrase qui les annonce.
- **Le statut par entrée** (`full` / `library_wrapper` / `reduced_core`) avec la règle « seuls
  `full` et `library_wrapper` peuvent être cités sous le nom du théorème », et un
  `docs/coverage.md` qui liste ce qui manque à chacun des 29 noyaux réduits. C'est notre
  « null honnête » et les cinq `status` de `/quality`, appliqués à une bibliographie.

Les deux sont des idées de méthode, reprenables sous Apache-2.0 sans rien importer.

## Les signalements de doctrine

- **Licence absente = tous droits réservés** : `jainil20` et `hong1yuan`. Idée seulement, et
  ici il n'y a même pas d'idée.
- **Données détenues par un tiers** : le README de `jainil20` écrit lui-même « The rights to the
  data remain with **Codebasics** » — un éditeur de cours payants. Le code n'a pas de licence
  **et** les données appartiennent à quelqu'un d'autre : deux fermetures pour deux raisons.
- **`NOASSERTION` creusé, et il cachait bien une clause** : `wanghemath/Book-MathFinance` est
  sous **CC BY-NC 4.0**, et le texte de `License.md` étend nommément la clause
  **NonCommercial** aux **labs**, donc au code Python. Ce n'est pas une licence de logiciel
  permissive mal reconnue : c'est une restriction d'usage, appliquée au code comme au texte.
  Le terminal est personnel et sans but lucratif, donc la clause ne mord peut-être pas
  aujourd'hui — **elle est signalée quand même, et elle décide** : source d'idée, jamais de code.
- **Dépendances redistribuées sans licence** : `hong1yuan/market` embarque jQuery 3.3.1,
  Bootstrap 3.3.7, Font Awesome 4.7.0 et le thème Klorofil **sans aucun fichier de licence**.
- **Aucune clé, aucun service payant, aucune API imposée** dans les cinq. Vérifié sur
  `formal-mathfin` par balayage de ses 2,6 Mo de fichiers de contrat : `api_key` 0,
  `subscription` 0, `credit card` 0 ; les 4 « billing » sont **« Billingsley »** (la référence
  bibliographique) et l'unique « OpenAI » est une note de métadonnée créditant le modèle d'une
  preuve, pas une dépendance d'exécution.
- **Aucun code n'a été lancé.** Aucun `.sql` joué, aucun `lake`, aucun `lean`, aucun des 70
  `.py` de `formal-mathfin`, rien installé.
- **Aucune détection de robot contournée, aucun mot de passe, aucun compte créé.**

## Ce que cette campagne ne prouve pas

1. **Le diagramme GitDiagram n'a été obtenu pour aucun des cinq.** La troisième lecture de la
   méthode manque partout. Elle a été remplacée par l'arbre de l'API et la lecture du code —
   acceptable sur quatre dépôts minuscules, **insuffisant sur `formal-mathfin`**, dont les
   1 357 fichiers Lean n'ont pas d'autre carte que la prose de son propre README.
2. **`formal-mathfin` n'a pas été lu au fond.** 237 entrées de corpus vérifiées sur 1 148 ;
   **aucun `.lean` lu ni compilé**. L'absence de `sorry`, l'épingle d'axiomes et le replay de
   noyau sont **ses affirmations**, pas nos mesures. Les vérifier demanderait la chaîne Lean —
   celle-là même que la grille note 0/3 en poids de dépendances.
3. **`Book-MathFinance` n'a pas été ingéré par gitingest** : 15,7 Mo pour 601 fichiers, dont
   141 PNG, 71 PDF et 109 JSON d'artefacts de rendu. Lu par l'arbre, le README et `License.md`.
   **C'est un écart assumé à la méthode des trois outils**, et il est écrit plutôt que tu. Ses
   31 chapitres et ses 18 notebooks n'ont pas été ouverts : il est donc **possible qu'un lab
   porte une démonstration numérique intéressante**, qui resterait de l'idée sous CC BY-NC.
4. **`hong1yuan/market` n'a pas été lu en entier** : 242,7 k tokens, dont l'essentiel est le
   gabarit Bootstrap. L'arbre, le `README.txt` (vide), le `data.sql` et la liste des 20 plus
   gros fichiers ont suffi à fermer deux portes. **Les 15 classes Java n'ont pas été lues** —
   et aucune lecture ne rouvrirait une licence absente.
5. **La validité syntaxique des `.sql`** des trois dépôts SQL est **non vérifiée** : ils ont été
   lus, jamais joués, comme la consigne l'impose.
6. **Le seuil de 14 de `P0.md` reste non éprouvé.** Le premier candidat de la fourchette s'est
   décidé sur l'autre condition (utilité ≥ 3), pas sur le total.
