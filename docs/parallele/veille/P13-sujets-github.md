# R104 — GH-11 à GH-31, les sujets GitHub : au plus cinq dépôts par page

Lot **P13-5**, libéré par la fermeture de R103 (`#1403`).

**Dix-sept pages de sujets GitHub**, plus deux à confirmer. La règle posée par
l'artefact : **au plus les CINQ dépôts les plus utiles de chaque page, quel que
soit leur nombre d'étoiles** — « étoiles ≠ utilité ».

## Ce que le protocole V2 de la veille impose, et que ce lot suit

1. **Tri rapide d'abord**, vu le volume : pour chaque dépôt, **légende et
   description seulement**, puis une étiquette parmi **dépôt ou outil**, **notion
   ou cours**, **doublon** ou **sans intérêt**. **Seuls les deux premiers passent
   à l'analyse complète.**
2. L'analyse complète, elle, suit la doctrine des trois outils : **Gitingest en
   CLI** (hors de l'environnement du back, avec `PYTHONUTF8=1`), **GitDiagram**,
   **fiche d'identité `gh api`** — licence, dernier commit de la branche
   principale, archivé ou non.

**Et les trois signalements obligatoires** : licence absente (= tous droits
réservés, idée seulement), AGPL (idée seulement), dépendance à une clé ou un
service payant, données ou API imposées par défaut.

## Critères, posés le 2026-12-27 AVANT toute lecture

### C1 — les deux sujets `marketing-*` portent sur le marketing

**Prédiction réfutable : `marketing-analysis` et `marketing-analytics` ne portent
pas sur les marchés financiers et sont à écarter.** C'est l'hypothèse que la
veille a écrite ; je la vérifie au lieu de la recopier. Réfutable : il suffit
qu'un dépôt de ces pages serve une donnée de marché.

### C2 — la MAJORITÉ des dix-sept pages ne rendra AUCUN dépôt retenu

**Prédiction réfutable : plus de la moitié des pages rendront zéro dépôt digne
d'une analyse complète.** Raison posée d'avance : ce sont des étiquettes
génériques de génie logiciel (`real-time-analytics`, `realtimedatabase`,
`sql-analytics`), pas des étiquettes de finance. Réfutable en comptant les pages
qui rendent au moins un dépôt retenu.

### C3 — la famille « temps réel » rend ZÉRO, pour une raison de FOND

**Prédiction réfutable : les cinq sujets de temps réel** —
`real-time-analytics`, `sp500-real-time-data`, `real-time-data`,
`real-time-forex-data`, `realtimedatabase` — **ne rendent aucun dépôt retenu**,
parce que l'horizon du terminal est de **3 à 10 ans**. C'est la même raison qui a
fait écarter Quincy Data et le temps réel de Databento dans cette même feuille.
Réfutable : un dépôt de ces pages peut servir un **historique** profond sous une
étiquette de temps réel.

## La règle de méthode, écrite avant de mesurer

**UNE ÉTIQUETTE DE SUJET N'EST PAS UNE MESURE DE CONTENU.**

C'est la forme que prend ici le défaut que ce dépôt a payé cinq fois en un mois :
*une ressemblance de surface tenue pour une mesure*. Un dépôt étiqueté
`market-data` peut ne servir aucune donnée de marché, et un dépôt étiqueté
`realtimedatabase` peut porter vingt ans d'historique. Donc **le tri rapide se
fait sur la description et la fiche d'identité, jamais sur le nom du sujet**, et
**un dépôt n'est retenu qu'après lecture**.

Et les limites posées d'avance :

- **Aucun code d'un dépôt ingéré n'est exécuté**, jamais.
- **Aucune installation dans l'environnement du back.**
- **Rien n'est repris d'un dépôt sans licence ou sous AGPL** : idée seulement, et
  le signalement est écrit.
