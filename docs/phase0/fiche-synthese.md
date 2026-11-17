# Phase 0 de R31 — une fiche synthèse d'une page : ce qui est déjà servi, ce qu'elle coûte

Feuille : « Fiche synthèse d'une page (profil, valorisation, qualité, risques) »,
Fiche ticker › Vue d'ensemble, P3, calcul interne, source « méthode Forage ».
Rejouable par `python -m scripts.measure_fiche_synthese`.

**Ce document est d'abord un protocole.** Les §1 à §4 sont commités et poussés
avant la moindre lecture d'un payload ; les résultats vont au §5, la décision
au §6.

## 0. La question

Une fiche synthèse (« tear sheet ») ne calcule rien : elle **choisit** des
chiffres déjà servis et les met sur une page. Elle n'a donc de sens que si
(a) les rubriques qu'elle promet sont réellement servies sur les titres de
Daoudi, hors US compris, et (b) la sélection est beaucoup plus légère que les
réponses entières qu'un agent MCP devrait lire pour la composer lui-même —
`ticker_quality` seul pèse jusqu'à 169 Ko (`app/mcp_tools_batch.py`).

La source de la feuille, « méthode Forage », n'est pas un document publié : les
simulations J.P. Morgan sur Forage demandent un profil de société en
graphiques portant **les chiffres financiers clés, la valorisation et les
actionnaires** (description publique de la simulation, theforage.com, et
comptes rendus de participants ; aucune page citable). On ne transcrit donc
aucune méthode : les rubriques sont celles du titre de la feuille, plus les
« actionnaires » et la « valorisation indicative » de Forage.

## 1. Le panel

Six cotations, mêlant US, ADR et hors US : **RIO, AIXA.DE, EOG, NVO, CRWD, TTAN**.
Lues par le MCP FinTerminal de production (`tickers_batch`, ou l'outil par
titre quand le lot n'est pas permis), à une date unique écrite au §5.

## 2. Les rubriques et leurs concepts — fixés avant la lecture

| Rubrique | Concepts |
|---|---|
| identité | nom, secteur, pays, devise de cotation, place |
| cours | dernier cours, capitalisation, plus haut 52 semaines, plus bas 52 semaines |
| valorisation | P/E historique, P/E prévisionnel, P/B, EV/EBITDA, rendement du dividende |
| qualité | ROIC, couverture des intérêts, dette nette / EBITDA, score de Piotroski, Z d'Altman |
| risque | volatilité annualisée 1 an, bêta, perte maximale depuis un sommet |
| consensus et actionnaires | objectif de cours moyen, nombre d'analystes, part des institutions, part des initiés |

26 concepts. Pour chacun, le §5 nomme l'outil MCP et le chemin du champ qui le
porte (relevés sur les payloads : ce sont des noms, pas des choix qui touchent
un critère). Un concept que **aucun** outil ne sert est noté `non_servi` — il
ne sera jamais recalculé par la fiche.

## 3. Les critères — fixés avant la lecture

- **C1 — couverture.** Une rubrique est *servie* sur un titre si au moins la
  moitié de ses concepts y sont non nuls (`null`, `""`, absent = nul ; `0`
  est une valeur). C1 passe si **chaque** rubrique est servie sur au moins
  **5 titres sur 6**. Une rubrique servie sur **2 titres ou moins** sort de la
  fiche ; entre les deux, elle reste avec ses `null` nommés.
- **C2 — poids.** La sélection d'un titre (valeurs, plus pour chaque concept
  l'outil et le chemin d'origine), au format servi (JSON compact), pèse au plus
  **10 240 octets** sur chaque titre. Rapporté à la somme des réponses entières
  des outils lus pour la composer, quand le client MCP les a enregistrées.
- **C3 — une seule source par concept.** Un concept servi par deux outils
  (la capitalisation, le P/E…) est comparé : un écart relatif au-dessus de
  **1 %** sur un titre oblige R31-1 à nommer UNE source pour ce concept, écrite
  ici. Ce n'est pas un critère d'échec, c'est une règle à poser.
- **C4 — nombre d'outils.** Le nombre d'outils distincts qu'il faut lire pour
  composer une fiche. Au-dessus de **8**, le coût à froid de la composition se
  mesure en R31-1 avant toute route.

## 4. La décision, écrite d'avance

- **A** — C1 et C2 passent : R31-1 sert la fiche par une route et un outil MCP
  qui **composent dans le processus** les fonctions déjà servies, sans
  recalcul, chaque valeur avec son outil d'origine ; R31-2 l'affiche.
- **B** — C2 passe et C1 tombe sur une ou deux rubriques : comme A, les
  rubriques sous le seuil retirées ou servies avec leurs `null` nommés selon
  la règle de C1.
- **C** — moins de trois rubriques survivent, ou C2 tombe : la feuille est
  écartée, le motif écrit ; l'agent garde `tickers_batch` et les outils par
  titre.

Aucun verdict : la fiche n'additionne pas les rubriques en une note, ne colore
rien en « bon » ou « mauvais », et ne dit rien d'un achat.

## 5. Résultats

*(rempli après la lecture)*

## 6. Décision

*(rempli après la lecture)*
