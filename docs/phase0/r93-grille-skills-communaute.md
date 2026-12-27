# R93 — la grille sur 20 sur les quatre collections de skills

## Ce que l'audit a trouvé AVANT d'écrire quoi que ce soit

R93 demande les quatre dépôts nommés par l'onglet Veille, passés à la grille de
R83 (`#1090`), avec la **doctrine des trois outils** : Gitingest en ligne de
commande, GitDiagram, fiche d'identité par `gh api`.

**Les quatre fiches existent déjà** dans `docs/parallele/veille/`, avec leur note
et leur verdict :

| dépôt | verdict | fiche |
|---|---|---|
| `tradermonty/claude-trading-skills` | **RETENU (17/20)** | 18 180 octets |
| `himself65/finance-skills` | **RETENU (16/20)**, périmètre restreint | 15 547 octets |
| `fibtecltd/pyvar` | **RETENU (14/20)**, formules seulement | 21 672 octets |
| `quant-sentiment-ai/claude-equity-research` | **ÉCARTÉ** (porte B fermée) | 12 183 octets |

Donc R93 n'est pas un lot à faire : **c'est une ligne qui n'a jamais été close**.
Ce serait la conclusion, si l'audit s'arrêtait là. Il ne s'arrête pas là.

## Le trou, mesuré

Mention de chaque outil de la doctrine, comptée par `grep -ci` dans chaque fiche :

| dépôt | **Gitingest** | GitDiagram | `gh api` |
|---|---:|---:|---:|
| `claude-trading-skills` | 2 | 3 | 16 |
| `finance-skills` | 3 | 2 | 16 |
| **`pyvar`** | **0** | 2 | 15 |
| **`claude-equity-research`** | **0** | 2 | 14 |

**Deux fiches sur quatre n'ont jamais vu le premier des trois outils.** Elles ont
lu les dépôts **fichier par fichier**, par `gh api .../contents/`, ce qui est une
lecture légitime mais **pas la même** : la doctrine impose Gitingest précisément
parce qu'une lecture fichier par fichier ne montre que ce qu'on a pensé à
demander. C'est le reste de R93, et c'est falsifiable.

## Critères, posés le 2026-12-27 AVANT toute lecture

### C1 — Gitingest tourne sur les deux dépôts qui ne l'ont jamais vu

En ligne de commande, jamais le site (il reste sur « Loading… » pour un outil de
lecture web). `pyvar` pesant **60 Mo pour 1 792 chemins**, la doctrine impose de
cibler : arbre, puis `-i` sur les fichiers de contrat des skills.

**Prédiction réfutable : les deux verdicts tiennent.** `pyvar` reste RETENU pour
ses formules seules, `claude-equity-research` reste ÉCARTÉ — **une porte est une
porte, et une lecture plus large ne la rouvre pas**. Si un verdict bouge, c'est la
démonstration que la lecture fichier par fichier manquait quelque chose, et c'est
écrit comme tel.

### C2 — ce que la lecture entière ajoute, s'il y a quelque chose

Pour chaque dépôt : nombre de jetons annoncé par Gitingest, nombre de fichiers
ingérés, et **ce que la fiche ne disait pas**. Un « rien de neuf » est un
résultat, à condition d'être mesuré et non supposé.

**Prédiction réfutable : au moins un des deux dépôts porte quelque chose que sa
fiche ne nomme pas.** Les fiches sont longues et sérieuses, mais 1 792 chemins ne
se lisent pas à la main.

### C3 — la licence et les pièges de reprise, revérifiés

`gh api` rend la licence déclarée ; Gitingest rend le **contenu** des fichiers de
licence et des fichiers de configuration. Les deux ne disent pas forcément la même
chose : un dépôt MIT peut porter un sous-répertoire sous une autre licence, et une
dépendance à une clé ou à un service payant ne se voit pas dans `.license`.

**À signaler sans condition, comme l'exige la doctrine** : licence absente (= tous
droits réservés, **idée seulement**), AGPL (**idée seulement**), dépendance à une
clé ou à un service payant, données ou API imposées par défaut.

### C4 — ce qui n'est PAS fait, et ne le sera pas

- **Aucun code d'un dépôt ingéré n'est exécuté.** Les fichiers tombent dans un
  répertoire vide à eux, les scripts vivent ailleurs, les chemins passent en
  argument. Un fichier ingéré est une donnée, jamais un programme.
- **Aucun code n'est recopié.** Les formules et les coefficients d'une
  publication peuvent être transcrits ; du code sous licence, non — et la note
  d'un dépôt ne vaut pas autorisation de reprise.
- **Aucun skill n'est installé.** La grille note un candidat ; l'installation est
  une décision à part, et le précédent est écrit (le plugin ECC, écarté pour
  +25k jetons par session).

### C5 — la ligne de file dit ce qui a été fait ET ce qui l'était déjà

Clore R93 en laissant croire que les quatre fiches viennent de ce lot serait faux.
La ligne nomme ce qui existait (quatre fiches, quatre notes) et ce que ce lot
ajoute (la lecture entière des deux dépôts qui ne l'avaient pas eue, et ce qu'elle
change ou ne change pas).

## Règle de décision, écrite avant de mesurer

- **Si un verdict bouge**, la fiche est corrigée et le changement est daté — on ne
  réécrit pas l'histoire en silence.
- **Si rien ne bouge**, c'est écrit aussi, avec les jetons et les fichiers lus :
  « la lecture entière n'a rien ajouté » n'est une information que si on sait ce
  qu'elle a lu.
- **Aucune note n'est révisée à la hausse pour justifier le lot.** La grille a été
  écrite une fois (R83) pour que l'arbitrage ne se réinvente pas ; la rejouer avec
  plus d'indulgence serait pire que ne pas la rejouer.

---

# Mesures — 2026-12-27

Protocole poussé au commit `91f685e6`, **avant toute lecture**. Gitingest en
ligne de commande, jamais le site. Les ingestions sont tombées dans un répertoire
vide à elles, les scripts d'analyse vivent ailleurs, les chemins passent en
argument, et **aucun code des dépôts n'a été exécuté**.

## Le tableau des prédictions

| critère | ce que j'avais prédit | verdict |
|---|---|---|
| **C1** | les deux verdicts tiennent | **confirmée** |
| **C2** | au moins un dépôt porte quelque chose que sa fiche ne nomme pas | **RÉFUTÉE** |
| **C3** | rien à signaler sur les licences | confirmée |

## C1 — les deux verdicts tiennent, et aucune note n'a bougé

| dépôt | verdict | inchangé ? |
|---|---|---|
| `fibtecltd/pyvar` | **RETENU (14/20)**, formules seulement | oui |
| `quant-sentiment-ai/claude-equity-research` | **ÉCARTÉ**, porte B fermée | oui |

La porte B de `claude-equity-research` reste fermée pour le motif déjà écrit : le
livrable obligatoire est une note **BUY/SELL/HOLD** avec objectif de cours et
fourchette d'allocation, ce que la doctrine du dépôt refuse — *aucun verdict
d'achat dans le terminal*. La lecture entière l'a retrouvé mot pour mot dans les
rapports d'exemple (`**BUY** with $250 price target (9% upside)`), **et la fiche
le nommait déjà**.

## C2 — RÉFUTÉE : les deux fiches étaient exhaustives

Je prédisais qu'une lecture entière trouverait ce qu'une lecture fichier par
fichier avait manqué. Elle n'a rien trouvé de tel.

- **`claude-equity-research` (17 fichiers)** : la fiche **nomme chacun des
  dix-sept** — jusqu'à `scripts/update-star-history.py`, `.github/star-history/stars.json`,
  `config/config.example.json` et les deux rapports d'exemple. Sur un dépôt de
  cette taille, `gh api .../contents/` atteint tout.
- **`pyvar`** : la fiche annonce **26 fichiers `SKILL.md` et 13 noms distincts**.
  L'ingestion confirme les 26 chemins, un pour un.

**La prédiction est réfutée dans son propre terme, et c'est la bonne nouvelle du
lot** : la lecture fichier par fichier n'avait rien manqué. Mais la lecture
entière a trouvé autre chose, d'une autre nature.

## LE DÉFAUT EST DANS L'OUTIL, PAS DANS LES DÉPÔTS

En comptant les noms de skills dans l'ingestion de `pyvar`, j'en ai trouvé
**douze** là où la fiche en annonce treize. La fiche avait raison, et c'est
l'ingestion qui était fausse.

> `Error reading file with 'cp1252': 'charmap' codec can't decode byte 0x90`

**Gitingest annonce « 26 files analyzed » et remplace en silence le contenu de
deux d'entre eux par ce message d'erreur, à l'intérieur même de sa sortie.** Un
lecteur qui compte les `name:` de l'ingestion conclut que le dépôt porte douze
skills. Il en porte treize.

### La cause, isolée et mesurée

`PYTHONIOENCODING=utf-8` — la variable que la doctrine prescrit — gouverne les
**flux standard**, pas l'encodage par défaut d'`open()`. Sur Windows, Gitingest
lit donc les fichiers avec la page de code ANSI du système, et tout octet absent
de cp1252 (un emoji, un tiret cadratin, 0x90…) fait échouer la lecture du fichier
entier. `PYTHONUTF8=1` est la variable qui change l'encodage par défaut.

| | sans `PYTHONUTF8=1` | **avec** |
|---|---:|---:|
| `pyvar` — erreurs cp1252 | **2** | **0** |
| `pyvar` — skills comptés au frontmatter | **12** | **13** |
| `pyvar` — octets de l'ingestion | 406 429 | **423 191** |
| `claude-equity-research` — erreurs | **2** | **0** |
| `claude-equity-research` — jetons annoncés | 27,7k | **32,2k** |
| `claude-equity-research` — octets | 105 466 | **125 257** |

### Et les deux fichiers perdus sur `claude-equity-research` sont les pires

```
FILE: README.md
FILE: docs/installation.md
```

**Le README** — le seul fichier qu'on lit toujours en premier pour juger un
dépôt — et **le fichier d'installation**, précisément là où une dépendance à une
clé ou à un service payant se déclare. Les deux ont été remplacés par un message
d'erreur, pendant que l'outil annonçait dix-sept fichiers lus et un nombre de
jetons parfaitement plausible.

**C'est la forme la plus discrète du faux vert** : non pas une erreur, mais un
succès annoncé sur une lecture amputée. Et c'est le même piège cp1252 que celui
déjà rencontré en relisant un journal de session — **même cause, outil
différent**, ce qui le rend transverse plutôt qu'anecdotique.

### La commande de la doctrine est donc incomplète

Celle qui est écrite :

```bash
cd "<scratchpad>/ingest" && PYTHONIOENCODING=utf-8 python -m gitingest https://github.com/<owner>/<repo> -o <repo>.txt
```

Celle qui lit vraiment tout :

```bash
cd "<scratchpad>/ingest" && PYTHONUTF8=1 PYTHONIOENCODING=utf-8 python -m gitingest https://github.com/<owner>/<repo> -o <repo>.txt
```

**Et le contrôle qui va avec, parce qu'une variable posée ne prouve rien :**

```bash
grep -c "Error reading file with" <repo>.txt   # doit rendre 0
```

Sans ce contrôle, rien ne distingue une ingestion complète d'une ingestion
amputée : le compte de fichiers est le même, et le nombre de jetons reste
crédible.

## C3 — licences et pièges de reprise

| dépôt | licence déclarée | contenu confirmé | AGPL | produit payant caché |
|---|---|---|---|---|
| `pyvar` | **Apache-2.0** | oui | non | non |
| `claude-equity-research` | **MIT** | oui | non | **non** |

`claude-equity-research` déclare dans son README retrouvé : « **Claude
Subscription**: Paid subscription required (Pro, Team, or Enterprise) » et « **No
API keys needed** ». Ce n'est pas un produit payant caché : c'est l'abonnement
déjà souscrit, et c'est dit en clair. **Rien à signaler**, donc — mais il a fallu
récupérer le README pour pouvoir l'écrire, et la version amputée ne permettait
pas de le dire.

Le coût d'exploitation de `pyvar` reste celui que sa fiche nomme :
« ~$900–1,000/month (real prod invoice) » — **revendiqué par son README pour sa
propre plateforme**, et c'est l'une des raisons de ne retenir que ses formules.

## Ce qui n'a PAS été fait

- **Aucun code d'un dépôt ingéré n'exécuté.** Les trois ingestions sont des
  fichiers texte dans un répertoire à eux ; l'analyse tourne avec `python -I`
  depuis ailleurs, les chemins en argument.
- **Aucun code recopié.** La note d'un dépôt ne vaut pas autorisation de reprise.
- **Aucun skill installé.** La grille note un candidat ; l'installation est une
  décision à part, et le précédent est écrit.
- **Aucune note révisée.** `pyvar` reste à 14/20 et `claude-equity-research` reste
  non noté, porte fermée. Rejouer la grille avec plus d'indulgence pour justifier
  le lot aurait été pire que ne pas la rejouer.
