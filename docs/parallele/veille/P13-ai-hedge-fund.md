# virattt/ai-hedge-fund — RETENU (15/20), la STRUCTURE seulement, jamais la donnée

> Lot R98, mesures du 2026-12-27 : `docs/phase0/r98-grille-ai-hedge-fund.md`.
> Commit lu : `4b9a91e472ba`. Aucun code de ce dépôt n'a été exécuté, installé
> ni recopié.

## Fiche d'identité (`gh api`)

| | |
|---|---|
| Licence | **MIT** (`spdx_id`), ni absente ni AGPL |
| Archivé | non ; dernier commit sur `main` **2026-12-08** |
| Créé | 2024-11-29 |
| Visibilité | **65 290 étoiles, 11 445 forks**, 198 tickets ouverts |
| Taille | 4 529 Ko |
| Tests | **44 fichiers de test**, côte à côte avec le code qu'ils couvrent |
| Avertissement du dépôt | « This project is for **educational and research purposes only** », « the system does **not actually make any trades** » |

## La doctrine des trois outils

**Gitingest**, avec la correction mesurée par R93 :

```
PYTHONUTF8=1 PYTHONIOENCODING=utf-8 python -m gitingest \
    https://github.com/virattt/ai-hedge-fund -i "*.md" -i "*.py" -e "tests/*" -o ahf.txt
grep -c "Error reading file with" ahf.txt   # doit rendre 0
```

**Et le contrôle a mordu sur ce dépôt** : sans `PYTHONUTF8=1`, **6 fichiers** sont
remplacés en silence par un message d'erreur cp1252, pour **136 fichiers annoncés
dans les deux cas** — 242,7k jetons contre 262,7k.

**GitDiagram** (`gitdiagram.com/virattt/ai-hedge-fund`, schéma daté du 2026-11-21,
produit depuis le commit `4b9a91e`, le même que celui lu ici) : cinq sous-graphes,
28 arêtes. Recoupé contre le code — **il dit juste** : `fund/spec.py` →
`signals/base.py` → `models.py` → `portfolio/construction.py` → `risk/limits.py`
→ `brokers/protocol.py`, et `pipeline/session.py` → `scorecard/`.

## Ce que ce dépôt fait, et qui n'existe pas chez nous

**Un persona n'est QU'UN PROMPT SYSTÈME.** Le dépôt l'écrit comme une règle, pas
comme un constat :

> « The persona is ONLY a system prompt — all machinery lives in LLMAgent; all
> data comes from the point-in-time FundamentalsSnapshot. »

Cinq personas (`buffett`, `munger`, `graham`, `lynch`, `druckenmiller`) tiennent
chacun dans ~2,4 Ko dont l'essentiel est le prompt. La machinerie — cache de
prompt, extraction JSON, abstention, horizon — vit une seule fois dans
`llm_agent.py` (9,3 Ko).

**LE CONTRAT D'ÉCHEC EST « VERROUILLÉ », ET C'EST LA PIÈCE LA PLUS PROCHE DE
NOTRE PROPRE DOCTRINE** :

> « Data-layer errors PROPAGATE (fail loud — **a broken snapshot must never
> silently become a neutral view**). LLM call/parse failures ABSTAIN:
> `Signal(value=0.0, metadata.abstained=True)`. »

C'est `null ≠ 0` appliqué à un agent : une donnée cassée ne doit pas se
transformer en avis neutre. Et l'abstention est un **résultat de première
classe**, pas un cas d'erreur.

**CHAQUE MODÈLE DÉCLARE SON PROPRE HORIZON, ET IL EST NOTÉ LÀ.**
`horizon_days = 252` pour Buffett — « a year: the shortest honest grade of a
business-owner's view » — contre les semaines d'un modèle de dérive post-annonce.
Le `Scorecard` note chaque avis **à l'horizon que le modèle a lui-même déclaré**,
et non à un horizon commun choisi par l'évaluateur.

**LE COMPTE VOYAGE AVEC LE TAUX.** `AnalystScore` porte `n_views`,
`n_directional`, `n_abstained`, `n_pending`, `n_dates` à côté de `hit_rate`,
`slugging`, `ic_mean`, `ic_t_stat` :

> « Every rate carries its count so **a hit rate from twelve calls reads as the
> noise it is**. `None` means there was nothing to measure. »

**ET LE P&L INEXPLIQUÉ EST SERVI.** `Scorecard.unattributed` =
`fund_pnl − Σ sleeve_pnl`, « **Reported, never hidden** ».

**La discipline point-in-time est dans le prompt lui-même** : « Treat the most
recent filing date shown as the present day; do not use any knowledge of anything
that happened after it. Do not invent numbers. »

## Les trois portes

**Porte A — FERMÉE sur la donnée, OUVERTE sur la structure.** Le seul client de
données du dépôt est `api.financialdatasets.ai`, **payant à l'appel**, et le
`pyproject.toml` le dit sans détour :

> « Pay Financial Datasets **per call** with x402 instead of an API key »

L'alternative proposée est un paiement crypto par portefeuille EVM. Il n'existe
**aucun palier gratuit** dans ce chemin : `FINANCIAL_DATASETS_API_KEY` est la clé
du seul `DataClient` livré. Notre terminal a déjà ses sources gratuites (yfinance,
EDGAR, FRED, BCE) et la doctrine refuse une donnée imposée par défaut. **La porte
est donc fermée pour la donnée, et seule la structure passe.**

**Porte B — OUVERTE pour la structure, FERMÉE pour le livrable.** Le vocabulaire
de sortie est `bullish` / `bearish` / `neutral` avec une confiance de 0 à 100,
replié en une conviction signée dans `[-1, +1]`, puis exécuté par un courtier
simulé. **C'est un avis directionnel, donc un verdict**, et le terminal n'en rend
aucun. Mais — et c'est la distinction qui sauve le lot — le dépôt **sépare
explicitement l'avis du dimensionnement** (« Interfaces for models that produce
investment views, **independent of sizing** »). La couche persona est donc
détachable de la couche qui tranche.

**Porte C — OUVERTE. MIT**, vérifiée sur `gh api`. Ni absente, ni AGPL, ni GPL.
**Mais ce lot ne reprend aucun code** : une structure se transcrit, du code ne se
recopie pas.

## La note sur 20

| Critère | Note | Mesure |
|---|---|---|
| Utilité | **4 / 5** | Quatre idées de structure directement transposables : le persona réduit à un prompt, le contrat d'échec « propage / abstient », l'horizon déclaré par le modèle et noté là, le compte attaché à chaque taux. Pas 5 : rien de ce qu'il **calcule** ne nous sert, la donnée étant payante et le livrable un verdict. |
| Licence | **3 / 3** | MIT, vérifiée sur le fichier. |
| Poids des dépendances | **1 / 3** | **18 dépendances directes**, dont **cinq paquets langchain** (anthropic, openai, deepseek, google-genai, xai), plus `textual`, `matplotlib`, `rich`, `pandas`, `scipy`. Et la donnée exige une clé payante ou un portefeuille crypto. |
| Maintenance | **2 / 2** | Non archivé, dernier commit **2026-12-08**, soit 19 jours. |
| Tests et CI | **2 / 2** | 44 fichiers de test rangés **à côté** du code couvert (`test_llm_agents.py` dans `signals/`), un `conftest.py` par paquet, CI `success` au dernier relevé. |
| Provenance | **2 / 2** | 65 290 étoiles, 11 445 forks : le dépôt le plus relu de la veille. Et il **se dénonce lui-même** — « not the actual individuals and not endorsements », « does not actually make any trades », « educational purposes only ». |
| Doublon avec l'existant | **1 / 2** | Notre équipe de fonds existe (`fund_committee`, `fund_scorecard`, `fund_proposals`) et couvre déjà la composition d'un comité. Ce qu'il apporte est la **discipline** autour, pas la fonction. |
| Coût réseau | **0 / 1** | Un appel LLM par persona et par titre, plus un appel de données payant par instantané. Le cache de prompt (« an unchanged snapshot never pays for a second LLM call ») réduit le second appel, pas le premier. |
| **Total** | **15 / 20** | |

## Décision

**RETENU — la structure seulement, et par transcription, jamais par reprise de
code.** Quatre idées sont à porter, et une seule est nouvelle pour nous :

1. **L'abstention comme résultat de première classe**, distincte d'un avis neutre.
   Nous l'avons déjà sous d'autres noms (`status: missing_inputs` / `undefined`
   de `/quality`, `partial` de Piotroski) — ce dépôt confirme la règle sur un
   quatrième chemin plutôt qu'il ne l'apporte.
2. **L'horizon déclaré par le modèle et noté à cet horizon-là.** Nouveau.
   `fund_committee` n'attache aucun horizon à un avis, donc rien ne dit à quelle
   échéance un avis serait jugé — ni, par conséquent, s'il a eu raison.
3. **Le compte à côté du taux.** Déjà notre règle (`criteria_evaluated` /
   `criteria_total`, `n_views`), appliquée ici à un carnet d'avis.
4. **Le P&L inexpliqué servi plutôt que réparti.** Déjà notre règle
   (`unattributed`, `dates_skipped`, `rows_without_session_date`).

**Rien de la donnée, rien du livrable.** La source est payante à l'appel et le
livrable est un verdict d'achat : les deux sont hors doctrine.

## Ce que cette fiche ne prouve pas

- **Que les personas produisent de bons avis.** Aucune mesure de performance n'a
  été lue, et le dépôt lui-même ne revendique rien de tel.
- **Que le contrat d'échec tient en pratique.** Il est écrit et testé dans le
  dépôt ; nous ne l'avons pas exécuté, et nous ne l'exécuterons pas.
- **Que le schéma GitDiagram soit complet.** Il est juste sur ce qu'il montre ;
  la page avertit elle-même que « some subsystem links rely on the SOURCE INDEX
  or README because their implementation was not excerpted ».
