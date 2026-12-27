# AI4Finance-Foundation/FinRobot — ÉCARTÉ (porte B fermée), mais sa couche de PREUVE est retenue

> Lot R98, mesures du 2026-12-27 : `docs/phase0/r98-grille-ai-hedge-fund.md`.
> Commit lu : `6b1a4f7588b9`. Aucun code de ce dépôt n'a été exécuté, installé
> ni recopié.

## Fiche d'identité (`gh api`)

| | |
|---|---|
| Licence | **Apache-2.0** (`spdx_id`), ni absente ni AGPL |
| Archivé | non ; dernier commit sur `master` **2026-12-24**, soit 3 jours |
| Créé | 2024-02-27 |
| Visibilité | **8 649 étoiles, 1 470 forks**, 92 tickets ouverts |
| Taille | **38 356 Ko**, 649 fichiers `.md`/`.py` hors tests |
| Tests | **265 fichiers de test** |
| Générations | **trois dans le même dépôt** : `finrobot_desktop/` (542 fichiers), `finrobot_equity/` (53), `finrobot_autogen/` (50) |

## La doctrine des trois outils

**Gitingest**, avec la correction de R93 — et c'est ici que le défaut est le plus
spectaculaire :

| | sans `PYTHONUTF8=1` | **avec** |
|---|---:|---:|
| fichiers annoncés | 649 | **649** |
| erreurs cp1252 **dans la sortie** | **111** | **0** |
| octets | 5 001 028 | **8 186 700** |
| jetons annoncés | 1,2 M | **1,9 M** |

**Cent onze fichiers remplacés en silence par un message d'erreur, pour le même
compte annoncé, et 58 % de contenu en moins.** R93 avait mesuré le défaut sur
deux dépôts ; celui-ci est le quatrième sur quatre, et de loin le pire.

**GitDiagram** (`gitdiagram.com/AI4Finance-Foundation/FinRobot`) : schéma daté du
**2026-11-03**, soit **sept semaines avant le dernier commit**. Il voit bien les
trois générations et `engine/orchestrator.py` existe là où il l'annonce. **Mais
il ne montre AUCUN des huit agents du moteur** : il s'arrête à « Lead agent →
Research pipelines ». Le mot `judge` apparaît **47 fois dans le code** et **zéro
fois dans le schéma** — c'est-à-dire que le schéma manque précisément ce que ce
lot cherchait. La doctrine dit de recouper le schéma contre le code ; ici, s'en
tenir au schéma aurait coûté la conclusion.

## La structure réelle : un débat contradictoire avec arbitre

Huit instructions d'agent, une par fichier markdown, dans
`finrobot_desktop/finrobot/engine/agents/instructions/` : `data`, `analysis`,
`modeling`, **`bull`**, **`bear`**, **`judge`**, `synthesis`, `report`.

C'est une structure **différente** de celle de `ai-hedge-fund` : non pas des avis
indépendants notés chacun à son horizon, mais **un procès** — une partie longue,
une partie courte, et un président qui tranche.

### Ce que la couche de preuve fait très bien

L'instruction du taureau est la meilleure pièce du dépôt :

> « **You may not write any number yourself** — to cite a number, cite its
> evidence_id and the render layer fills in the real value. »

> « Do not twist bearish evidence into a bullish reason to pad the count. […]
> **Better to have only 1 solid argument than to manufacture a second, strained
> one.** »

> « Raise as many solid points as you have, up to 5 — **there is no lower bound**.
> […] if nothing is supportable, **return an empty arguments list**. »

> Et une exigence que nous n'avons nulle part : une affirmation de valorisation
> doit nommer **l'hypothèse porteuse** derrière le chiffre (« WACC 16.6 % · 5y
> growth 40 %→2.5 % · β2.24 »), parce que « merely translating "number is above
> the current price" into "the market undervalues it" is **tautological** ».

Un modèle qui ne peut pas écrire un chiffre lui-même, qui doit attacher un
identifiant de preuve à chaque affirmation, et à qui on autorise une liste vide :
c'est exactement la discipline que ce terminal applique à ses payloads.

### Et ce qui ferme la porte, dans le même dépôt

L'instruction du juge dit l'inverse, mot pour mot :

> « `call`: one of **BUY / HOLD / SELL** — you must **always place a definite
> directional bet**. **There is no "review" / "abstain" option**: weak or
> conflicting evidence is expressed as a LOW conviction, never as a refusal to
> call. »

> « **Never refuse to call.** When evidence is weak or the sides are evenly
> matched, still issue a directional call. »

**La couche de preuve a le droit de rendre une liste vide ; la couche de verdict
n'a pas le droit de s'abstenir.** C'est une contradiction interne au même dépôt,
et elle tranche la porte B : un système à qui il est *interdit* de s'abstenir
fabrique un verdict à partir d'une preuve insuffisante. C'est le contraire exact
du contrat de `ai-hedge-fund` (« LLM call/parse failures ABSTAIN ») et de la
doctrine de ce terminal, qui ne rend aucun verdict d'achat.

## Les trois portes

**Porte A — OUVERTE, et c'est la surprise.** Les dépendances déclarées de
`finrobot_desktop` sont **quatorze**, et la donnée par défaut est **gratuite** :
`yfinance>=0.2` et `edgartools>=5.31.5` — notre propre pile. Les quatre clés de
fournisseurs payants (`fmp_api_key`, `finnhub_api_key`, `alpha_vantage_api_key`,
`adanos_api_key`) vivent dans `DATA_PROVIDER_SECRET_FIELDS`, un trousseau
**optionnel** d'enrichissement, et non dans le chemin obligatoire. **L'inverse
exact de `ai-hedge-fund`**, dont l'unique client de données est payant à l'appel.

**Porte B — FERMÉE.** Le livrable obligatoire du moteur est un `call` BUY / HOLD /
SELL assorti d'une conviction, avec interdiction explicite de s'abstenir. Même
motif que `claude-equity-research` (R93), `jakeschincariol/day-trader-skill` et
`trad` : **écarté sur ce seul motif, quelle que soit la note**.

**Porte C — OUVERTE. Apache-2.0**, déclarée dans `gh api` et dans le
`pyproject.toml` de la génération vivante. Ni absente, ni AGPL. **Mais aucun code
n'est repris** : seules les règles d'instruction sont transcrites.

## La note sur 20

| Critère | Note | Mesure |
|---|---|---|
| Utilité | **3 / 5** | La couche de preuve est excellente et transposable telle quelle en règles. Mais la moitié de la structure — l'arbitre — est inutilisable, et les deux générations antérieures (103 fichiers) sont du code mort pour nous. |
| Licence | **3 / 3** | Apache-2.0, vérifiée. |
| Poids des dépendances | **2 / 3** | **14 dépendances directes** pour la génération vivante, dont `yfinance` et `edgartools` que nous avons déjà. Mais le dépôt pèse **38 356 Ko** et porte trois générations, dont une sur AutoGen. |
| Maintenance | **2 / 2** | Non archivé, dernier commit **2026-12-24**, soit 3 jours. |
| Tests et CI | **1 / 2** | 265 fichiers de test, c'est beaucoup. Mais les seuls passages de CI relevés sur `master` sont des `pages build and deployment` — **aucune exécution de suite de tests visible**, et l'un des trois derniers est `cancelled`. Un test qui existe sans s'exécuter en intégration ne prouve rien. |
| Provenance | **2 / 2** | 8 649 étoiles, laboratoire universitaire AI4Finance, trois générations publiées : la trace est longue et vérifiable. |
| Doublon avec l'existant | **1 / 2** | `yfinance` + `edgartools` + valorisation + backtest : c'est notre terminal, en moins mesuré. Ce qu'il apporte est la discipline d'instruction, pas la fonction. |
| Coût réseau | **1 / 1** | La donnée par défaut est gratuite et sans clé. Le seul coût est l'appel LLM, qui est celui de l'abonnement déjà souscrit. |
| **Total** | **15 / 20** | |

## Décision

**ÉCARTÉ sur la porte B** — et la note de 15/20 ne change rien : **une note
mesure l'intérêt, les portes décident.** Le livrable obligatoire est une
recommandation d'achat dont l'abstention est explicitement interdite ; c'est le
motif exact qui a écarté `claude-equity-research`, et il est ici **plus net**,
puisque le dépôt écrit lui-même « never refuse to call ».

**Mais trois règles de sa couche de preuve sont retenues**, par transcription :

1. **Un modèle ne doit écrire aucun chiffre lui-même** : il cite un identifiant
   de preuve, et la couche de rendu remplit la valeur. C'est la garantie la plus
   forte contre un nombre inventé que la veille ait produite.
2. **Une liste vide est un résultat valable**, sans borne inférieure. Déjà notre
   règle (`data: []`, `means_no_filing_published: false`), confirmée ici sur un
   chemin d'agent.
3. **Une affirmation de valorisation doit nommer l'hypothèse porteuse** derrière
   son chiffre, faute de quoi elle est tautologique. **Nouveau pour nous** :
   `/dcf` sert ses hypothèses, mais rien n'oblige un commentaire à les nommer.

## Ce que cette fiche ne prouve pas

- **Que les 265 tests passent.** Aucune exécution de suite n'est visible dans la
  CI de `master`, et nous n'en lancerons aucune : ne jamais exécuter le code d'un
  dépôt ingéré.
- **Que les deux générations antérieures soient mortes.** Elles ne sont pas
  lues ; le schéma les dit anciennes, et le schéma est généré par une IA.
- **Que la couche de preuve tienne ses promesses.** Les instructions sont
  excellentes ; rien ici ne mesure ce que les modèles en font réellement.
