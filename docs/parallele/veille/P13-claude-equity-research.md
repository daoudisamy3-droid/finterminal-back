# quant-sentiment-ai/claude-equity-research — ÉCARTÉ (porte B fermée)

Le nom du dépôt dans l'artefact était **exact** (`quant-sentiment-ai/claude-equity-research` existe).
En revanche, **sa description l'était moins** : l'artefact le présentait comme l'une de quatre « collections de skills ». **Ce dépôt ne contient aucun skill.** Il contient **un seul fichier de commande**. Le comptage est au paragraphe suivant.

## Fiche d'identité

| Élément | Valeur mesurée | Commande qui l'a lue |
|---|---|---|
| Nom complet | `quant-sentiment-ai/claude-equity-research` | `gh api repos/quant-sentiment-ai/claude-equity-research --jq '.full_name'` |
| Licence | **MIT** (LICENSE, 1 074 octets) | `gh api repos/.../license --jq '[.license.spdx_id,.license.name,(.size\|tostring)]\|@tsv'` |
| Archivé | **non** (`false`) | `gh api repos/... --jq '.archived'` |
| Copie d'un autre dépôt | **non** — `fork=false`, `parent=none` | `gh api repos/... --jq '.fork, (.parent.full_name // "none")'` |
| Étoiles | **778** | `gh api repos/... --jq '.stargazers_count'` |
| Forks | 94 | `gh api repos/... --jq '.forks_count'` |
| Issues ouvertes | 0 | `gh api repos/... --jq '.open_issues_count'` |
| Taille | **253 Ko**, **29 chemins au total** dans l'arbre | `gh api repos/... --jq '.size'` + `gh api repos/.../git/trees/main?recursive=1 --jq '.tree[] \| [.type,.path] \| @tsv'` |
| Créé le | 2025-09-09 | `gh api repos/... --jq '.created_at'` |
| **Dernier commit (branche `main`)** | **2026-12-14T21:02:00Z** — soit **1 jour** avant la mesure (15/12/2026) | `gh api 'repos/quant-sentiment-ai/claude-equity-research/commits?per_page=1' --jq '.[0].commit.committer.date'` |
| Branche principale | `main` | `gh api repos/... --jq '.default_branch'` |
| Tests | **aucun** — aucun chemin de test dans les 29 de l'arbre | arbre Git complet ci-dessus |
| CI | **2 workflows** : `star-history` et `Copilot`. Les 3 dernières exécutions sont **toutes `star-history`** (`success`, 2026-12-14, -13, -12) | `gh api repos/.../actions/workflows` et `gh api 'repos/.../actions/runs?per_page=3'` |

**Le point qui compte sur la maintenance** : le « dernier commit il y a 1 jour » est trompeur pris seul. Le seul workflow qui tourne est `star-history`, un job programmé qui **redessine le graphique d'étoiles du README** et commite `.github/star-history/chart.svg` et `stars.json`. L'activité quotidienne du dépôt est cosmétique, pas fonctionnelle. Le critère « commit < 6 mois » est satisfait à la lettre ; il ne dit rien de l'entretien du contenu.

## Les skills, comptés

- **Fichiers `SKILL.md` : 0.** Mesure : `gh api repos/quant-sentiment-ai/claude-equity-research/git/trees/main?recursive=1 --jq '.tree[].path' | grep -cE '/SKILL.md$'` → **0**.
- **Noms distincts : 0.**
- Aucun répertoire `skills/` n'existe dans l'arbre.

Ce n'est pas une collection de skills mais **un plugin à une seule commande slash**. L'arbre entier tient en 29 chemins, dont la totalité du contenu exécutable est :

| Chemin | Rôle | Taille |
|---|---|---|
| `commands/trading-ideas/commands/research.md` | **l'unique livrable** | **4 897 octets, 102 lignes** |
| `commands/trading-ideas/.claude-plugin/plugin.json` | manifeste du plugin | — |
| `.claude-plugin/marketplace.json` | déclaration de place de marché | — |
| `README.md`, `PLUGIN.md`, `SECURITY.md`, `docs/{installation,customization,methodology}.md` | documentation | — |
| `examples/sample_reports/{AAPL,HOOD}_analysis.md` | deux rapports d'exemple | — |
| `config/config.example.json`, `scripts/update-star-history.py`, `.github/star-history/*` | configuration et graphique d'étoiles | — |

Mesure : `gh api repos/.../contents/commands/trading-ideas/commands/research.md --jq '.content' | base64 -d | wc -l -c` → **102 lignes, 4 897 octets**.

### Le contenu réel de l'unique commande

Son frontmatter, lu intégralement :

```yaml
description: Professional equity research analysis with institutional-grade formatting
argument-hint: [TICKER] [--detailed]
allowed-tools: WebSearch, WebFetch
```

| Élément | Ce qu'il est | Données qu'il exige | Outil MCP FinTerminal qui les remplacerait | Poste de l'équipe |
|---|---|---|---|---|
| `/research <TICKER>` | **Une trame de rapport en prose.** Il n'y a aucune formule, aucun script, aucun contrat de données, aucun seuil. Le fichier demande à Claude de lancer trois recherches web en parallèle (performance financière, positionnement de marché, « advanced intelligence »), puis de remplir **neuf sections à trous** : résumé exécutif, analyse fondamentale, catalyseurs, valorisation et objectifs de cours, évaluation des risques, contexte technique et options, positionnement de marché, signaux d'initiés, tableau de synthèse | **`WebSearch` et `WebFetch` uniquement** — aucune source de données structurée, aucune clé | Pour la *matière* : `ticker_fundamentals`, `ticker_relative_valuation`, `ticker_price_target`, `ticker_insiders`, `ticker_technicals`, `ticker_news` — c'est-à-dire **`ticker_tear_sheet`**, qui agrège déjà tout cela | Aucun : le livrable existe déjà sous `ticker_tear_sheet` + `fund_committee` |

Et c'est bien un avis, pas une mesure. Ce que la trame **impose** de produire, mot pour mot :

> `**[BUY/SELL/HOLD]** with $[X] price target ([X]% upside/downside)`
> `**Position sizing**: [X]%-[Y]% allocation based on [volatility/beta/risk factors]`
> `| **Rating** | [BUY/SELL/HOLD] | … | **Position Size** | [X]%-[Y]% |`

Sous « Required Elements » : « Risk assessment must include position sizing guidance », « Provide specific position sizing recommendations ».

## Le schéma

**GitDiagram NON OBTENU.** Mesure explicite, parce qu'un code de retour ne suffit pas ici :

- `WebFetch` sur `https://gitdiagram.com/quant-sentiment-ai/claude-equity-research` a d'abord rapporté **HTTP 404**.
- Contrôle direct par `curl` : **HTTP 200, 52 566 octets, `text/html; charset=utf-8`**.
- Le 200 ne prouve rien : `grep -c "flowchart"` sur le corps renvoie **0**. La page servie est la coquille de l'application (titre, métadonnées SEO, invite « diagram of quant-sentiment-ai/claude-equity-research: its main components, how they connect… »), **sans aucun diagramme généré**. Pour comparaison mesurée, les deux dépôts qui ont, eux, un diagramme pèsent 178 228 et 217 977 octets.

Aucun schéma n'a donc été recoupé. Cela pèse peu : l'arbre entier fait 29 chemins et a été lu intégralement, ce qui remplace avantageusement un schéma.

## Les trois portes

**Porte A — OUVERTE.** MIT, dépôt public, aucune clé, aucun fournisseur payant (la commande n'a droit qu'à `WebSearch` et `WebFetch`), aucune détection de robot contournée, aucune clause de reprise.

**Porte C — OUVERTE.** MIT (`spdx_id = "MIT"`, LICENSE de 1 074 octets vérifié).

**Porte B — Utilité : FERMÉE. C'est elle qui décide, et seule.** Deux motifs, l'un et l'autre suffisants :

1. **Ce qu'il calcule n'est pas ce que la case demande.** Il ne calcule rien. 102 lignes de prose, zéro formule, zéro script, zéro seuil, zéro contrat de données. La règle du lot P13 — garder la **méthode** d'un skill et remplacer sa source par nos outils MCP — n'a rien à garder : il n'y a pas de méthode, seulement un gabarit de mise en page. La « méthode » revendiquée se résume à « lance trois recherches web en parallèle ».
2. **Ce qu'il produit est précisément ce que la doctrine du dépôt refuse.** Le livrable obligatoire est une note **BUY/SELL/HOLD** assortie d'un objectif de cours et d'une **fourchette d'allocation en pourcentage**, exigée deux fois dans les « Required Elements ». Le terminal mesure, il ne conseille jamais une allocation ni un achat. La clause de non-responsabilité en fin de fichier (« Not financial advice ») ne change pas la nature du livrable qu'il impose.

À quoi s'ajoute, sans être nécessaire à la décision, que ses neuf sections sont déjà servies : `ticker_tear_sheet` agrège la matière, `fund_committee` et `fund_committee_ranking` portent le comité noté, `ticker_relative_valuation` et `ticker_valuation_bands` la valorisation, `ticker_price_target` les objectifs, `ticker_insiders` les initiés, `ticker_technicals` le contexte technique.

## La note sur 20

**Non totalisée.** La grille est formelle : une porte fermée décide seule, et **on ne note pas ce qu'une porte a fermé**. La porte B est fermée.

Pour mémoire, les critères qui étaient mesurés avant l'arrêt — ils ne forment pas un total et ne doivent pas en former un :

| Critère | État |
|---|---|
| Utilité | **non noté** — porte B fermée |
| Licence | mesuré : MIT |
| Poids des dépendances | mesuré : nul (un fichier markdown, aucune dépendance, 253 Ko) |
| Maintenance | mesuré : non archivé, dernier commit 2026-12-14, mais activité produite par le job `star-history` |
| Tests et CI | mesuré : **aucun test** ; 2 workflows dont le seul actif redessine un graphique d'étoiles |
| Provenance | **non mesuré** — 778 étoiles et 94 forks sont des faits, mais l'organisation `quant-sentiment-ai` ne porte aucun auteur identifiable que j'aie vérifié |
| Doublon avec l'existant | mesuré : doublon franc de `ticker_tear_sheet` et `fund_committee` |
| Coût réseau | mesuré : trois recherches web en parallèle par ticker, sans cache |

## Décision

**ÉCARTÉ**, porte B fermée. La raison, écrite : **ce dépôt n'est pas une collection de skills mais un unique fichier de commande de 102 lignes et 4 897 octets, qui ne calcule rien et dont le livrable obligatoire est une recommandation BUY/SELL/HOLD avec objectif de cours et fourchette d'allocation — exactement ce que la doctrine du FinTerminal interdit.** Ses neuf sections sont par ailleurs déjà servies par `ticker_tear_sheet` et `fund_committee`.

Rien n'en est porté. Si l'on voulait malgré tout en retenir une miette, ce serait l'exigence éditoriale de ses « Quality Standards » — chaque métrique doit porter son chiffre et sa période (YoY, QoQ), chaque objectif de cours son calcul de potentiel, chaque scénario sa pondération de probabilité. C'est une reformulation de notre propre règle « aucun chiffre sans sa mesure », donc sans apport : **idée déjà acquise, pas un artefact à reprendre.**

## Ce que cette fiche ne prouve pas

- **Ce n'est pas un jugement sur la qualité rédactionnelle de la trame**, qui est soignée. C'est un jugement sur son adéquation à la case P13 et sur sa compatibilité avec la doctrine du dépôt. Un autre projet, qui chercherait un gabarit de note de recherche et accepterait de publier des recommandations, pourrait conclure autrement.
- **Je n'ai pas lu les deux rapports d'exemple** (`examples/sample_reports/AAPL_analysis.md` et `HOOD_analysis.md`) ni les trois pages de `docs/` dont `methodology.md`. Si une méthode chiffrée se cachait dans `docs/methodology.md`, je ne l'ai pas vue — mais elle ne serait pas dans la commande que le plugin exécute, qui est le seul artefact installé, et qui est le fichier que j'ai lu en entier.
- **Provenance non mesurée** : je n'ai pas cherché qui est derrière l'organisation `quant-sentiment-ai`, ni si le README est écrit par un humain. 778 étoiles ne valent pas revue par les pairs.
- **La transparence sur l'arbitrage** : si l'on avait jugé la porte B ouverte au motif que « une trame de note de recherche est une case », le total aurait tourné autour de **9 à 10 sur 20** (utilité 1/5, licence 3/3, dépendances 3/3, maintenance 2/2, tests et CI 0/2, provenance non mesurée, doublon 0/2, coût réseau 0/1) — soit la tranche « s'inspirer », pas « retenu ». La décision d'écarter ne tient donc pas au barème mais à la porte, et la porte tient à la doctrine : **BUY/SELL/HOLD et fourchette d'allocation imposés.** Le caller peut rouvrir cet arbitrage en connaissance de cause.
- Le total ci-dessus **n'est pas la note de la fiche** et ne doit pas être cité comme telle : c'est le chiffrage d'une hypothèse écartée.

## Lecture entière par Gitingest — ajoutée le 2026-12-27 (R93)

Cette fiche a été écrite sans le premier des trois outils de la doctrine : elle a
lu le dépôt **fichier par fichier**. R93 a comblé ce trou. **Le verdict ne bouge
pas : ÉCARTÉ, porte B fermée** — et la lecture entière retrouve mot pour mot ce
que la fiche reprochait déjà, le gabarit `**BUY** with $250 price target` dans
les rapports d'exemple.

```bash
PYTHONUTF8=1 PYTHONIOENCODING=utf-8 python -m gitingest \
  https://github.com/quant-sentiment-ai/claude-equity-research -o cer-utf8.txt
```

Commit lu : `79543f4670087041fa4a2480f9805f377c0e3c41`. **17 fichiers, 32,2k
jetons, 125 257 octets.**

**Cette fiche nomme chacun des dix-sept fichiers** — jusqu'à
`scripts/update-star-history.py`, `.github/star-history/stars.json`,
`config/config.example.json` et les deux rapports d'exemple. Sur un dépôt de cette
taille, la lecture par `gh api .../contents/` atteint tout, et la lecture entière
n'a **rien** ajouté à l'inventaire.

Elle a en revanche révélé un défaut de l'outil lui-même. **Sans
`PYTHONUTF8=1`, Gitingest perd deux fichiers sur dix-sept et annonce quand même
dix-sept fichiers lus** :

```
FILE: README.md
FILE: docs/installation.md
```

Le README et le fichier d'installation — le premier qu'on lit pour juger un
dépôt, et celui où une dépendance payante se déclare. Les jetons annoncés passent
de **27,7k à 32,2k** une fois la variable posée. Mesure et conséquence pour la
doctrine : `docs/phase0/r93-grille-skills-communaute.md`.

Ce que le README récupéré permet enfin d'affirmer : « **Claude Subscription**:
Paid subscription required (Pro, Team, or Enterprise) » et « **No API keys
needed** ». **Aucun produit payant caché** — c'est l'abonnement déjà souscrit, dit
en clair. La version amputée ne permettait pas de l'écrire.

Aucun code n'a été exécuté, aucun code n'a été recopié, aucun skill n'est
installé.
