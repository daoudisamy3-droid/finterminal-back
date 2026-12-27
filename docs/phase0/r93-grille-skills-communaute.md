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
