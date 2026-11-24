# Phase 0 de R18, troisième temps (R18-0c) — règles réécrites, panel neuf

**Protocole écrit et commité AVANT toute lecture d'un document** (2026-11-24).
Aucun communiqué de ce panel n'a été ouvert avant ce commit.

R18-0b (`resultats-guidance-coupe.md`) a laissé deux règles tombées et nommé
leurs échecs (§5.2) :

1. **la fin de la section guidance** : FC exacte 31 fois sur 39, jamais courte,
   8 débordements tous chez MPWR — numéro de page, « For further information,
   contact: », phrase de rachat d'actions ou de dividende sans titre ;
2. **la table de réconciliation** : aucune règle de libellés au-dessus de
   81,6 % de précision ; ce qui distingue une réconciliation d'un tableau de
   faits saillants est sa **forme** (une ligne comptable, des lignes
   d'ajustement, une ligne ajustée), pas son vocabulaire.

Les règles ci-dessous sont écrites d'après ces échecs, donc **ne se jugent pas
sur le panel qui a servi à les écrire** : elles se mesurent sur des titres
neufs. Le début (règle D, 97,5 % à R18-0b) n'est pas réécrit ; il est remesuré.

La sonde : `python -m scripts.measure_resultats_guidance_regles`, trois temps,
comme R18-0b :

- `--fetch` lit l'index des dépôts puis les pièces sur `www.sec.gov`
  (`SEC_EDGAR_USER_AGENT` de l'environnement du poste, jamais imprimée ; sortie
  **3** sans rien écrire si elle manque, si le premier titre ne se lit pas, ou
  si un document reste en erreur réseau après cinq essais à 30 s) et **fige**
  dans `docs/phase0/resultats-guidance-regles-brut.json` ce que le §2 nomme ;
- `--show` imprime sous `mesures/` les fenêtres et les tables du filet large
  **sans aucune coupe ni aucun verdict de règle** : la copie que l'œil lit ;
- sans option, elle relit le figé et la lecture à l'œil
  (`docs/phase0/resultats-guidance-regles-lecture.json`), applique les règles,
  écrit `docs/phase0/resultats-guidance-regles.json`. Aucun réseau.

## 1. Le panel, fixé avant lecture

**Neuf titres, aucun des sept de R18-0**, choisis par une règle et non à la
main :

- **CRWD** : la seule ligne du portefeuille (ouverte ou clôturée, relu par
  `portfolio_summary` le 2026-11-24 vers 14:10 UTC) qui dépose des 8-K et
  n'était pas dans R18-0 — position clôturée ;
- **NAVN** : la seule ligne de la watchlist dans le même cas ;
- pour chacun des sept titres de R18-0, **le premier pair servi** par
  `ticker_peers` (MCP FinTerminal, relevé le 2026-11-24 vers 14:10 UTC) :
  RS → **RGLD**, MPWR → **ADI**, KEX → **MATX**, ARDX → **ORIC**,
  TTAN → **ACIW**, EOG → **EPD**, TMDX → **IRTC**.

Par titre, **les quatre 8-K les plus récents** (formulaire `8-K` exactement)
déposés au plus tard le 2026-11-24, dont la colonne `items` de l'index porte
`2.02` et qui ont au moins une pièce HTML de type `EX-99*`. Un titre qui en a
moins de quatre est pris tel quel et nommé. **36 communiqués au plus.** Le CIK
se lit dans la table des symboles de la SEC par `edgartools` au moment du
`--fetch` et se fige avec le reste. ORIC (biotechnologie sans chiffre
d'affaires) est gardé : un communiqué sans guidance est un cas que R18-1 doit
servir `null`, pas un cas à retirer.

Les pièces lues, le texte, la normalisation et le découpage en lignes sont
ceux de R18-0b §1 (`EarningsRelease(pièce).document.text()`, jamais
`from_filing`).

## 2. Ce qui se fige, fixé avant lecture

### 2.1 La section guidance

**Début (D)** : la règle de R18-0b §2.1, inchangée. Se figent les lignes D et
la fenêtre (la première ligne D puis 80 lignes non vides, 160 caractères).

**Les règles de fin**, sur les lignes de la fenêtre qui suivent le début ; la
coupe est le rang de la première ligne **hors** section :

- **FC** (témoin) : la règle de R18-0b, inchangée (FA ou FB) ;
- **FD** : la première ligne qui vérifie FC **ou** l'une de :
  - **FD1, repères ajoutés** : commence (casse ignorée) par
    `for further information`, `for more information` ou `contact` ;
  - **FD2, numéro de page** : la ligne entière est un nombre d'un à trois
    chiffres, ou `page N` / `page N of M` ;
  - **FD3, phrase de capital hors prévision** : plus de 80 caractères,
    contient (mot entier, casse ignorée) `repurchase`, `repurchased`,
    `repurchases`, `repurchasing`, `buyback`, `buy-back`, `dividend` ou
    `dividends`, et **aucun** de `expect`, `expects`, `expected`,
    `anticipate`, `anticipates`, `outlook`, `guidance`, `forecast`,
    `project`, `projects`, `projected`, `estimate`, `estimates`, `plan`,
    `plans`, `intend`, `intends`, `target`.

Une règle qui ne coupe pas dans la fenêtre rend `null`.

### 2.2 Les tables

Chaque table de `EarningsRelease(pièce).tables`, figée comme R18-0b §2.2
(filet large : `gaap`, `ebitda`, `free cash flow`, `adjust`, `reconcil`,
`exclud` — tous les libellés, 60 au plus).

**Les règles de table** :

- **RT2** (témoin) : la règle de R18-0b, inchangée ;
- **RF — la forme** : parmi les libellés, **dans leur ordre**, il existe un
  rang *a* < *m* < *j* tel que :
  - le libellé *a* est une **ligne comptable** : il contient l'un de `gaap`
    (hors `non-gaap`), `net income`, `net loss`, `net earnings`,
    `operating income`, `operating loss`, `income from operations`,
    `loss from operations`, `gross margin`, `gross profit`,
    `net cash provided`, `net cash used` — et aucun de `non-gaap`,
    `adjusted`, `ebitda`, `free cash flow` ;
  - le libellé *j* est une **ligne ajustée** : il contient `non-gaap`,
    `adjusted`, `ebitda` ou `free cash flow` ;
  - le libellé *m* est une **ligne d'ajustement** qui n'est ni l'une ni
    l'autre : une fois retirés les signes de tête (espaces, `(`, `*`, `•`),
    il commence par `add`, `less`, `plus`, `minus`, `exclud`, `+` ou `-`, ou
    il contient l'un de `amortization`, `depreciation`, `stock-based`,
    `share-based`, `stock based`, `equity-based`, `compensation`,
    `restructuring`, `impairment`, `acquisition`, `integration`, `severance`,
    `litigation`, `tax effect`, `income tax`, `interest expense`,
    `interest income`, `gain`, `loss on`, `capital expenditure`,
    `purchases of property`, `transaction`.

  RF ne lit ni le titre ni les en-têtes : c'est l'ordre des lignes qui fait la
  forme. Elle écarte d'elle-même la table de prévision de TTAN (R18-0b §5.3 :
  pas de ligne comptable avant la ligne non-GAAP) sans règle de position : la
  condition « rien sous le titre de guidance » envisagée au §5.4 de R18-0b
  n'est donc pas ajoutée, et une **réconciliation de prévision** (MPWR) reste
  une réconciliation, comme le §3 de R18-0b la définit.

## 3. La lecture à l'œil, fixée avant lecture

Celle de R18-0b §3, mot pour mot : `start_ok` et `end` par fenêtre, `recon`
par forme de table du filet large (une table hors du filet est réputée non
réconciliatrice, limite dite au §5). La copie ne montre aucune coupe ni aucune
règle, et **la lecture est commitée et poussée avant que la sonde applique les
règles**.

## 4. Les critères, fixés avant lecture

Une règle pour tout le panel ; aucune règle n'est retouchée après la lecture.

- **KD — le début** : D retenue si `start_ok` dans **90 %** des fenêtres.
- **KF — la fin** : sur les fenêtres où `start_ok`, une règle est retenue si
  elle est **exacte dans 90 %** et **courte dans aucune**. **FD est la règle
  candidate** ; FC est mesurée à côté comme témoin et n'est retenue que si FD
  tombe et qu'elle passe.
- **KR — la table** : **RF est la règle candidate**, retenue si sa
  **précision** atteint **95 %** et si elle trouve au moins une table `recon`
  dans **90 %** des communiqués qui en ont une à l'œil. RT2 est mesurée à côté
  comme témoin, jamais retenue (elle est tombée à R18-0b).
- **KN — par titre** : avec RF retenue, un titre dont la règle rate un
  communiqué à table `recon` ou marque une table qui ne l'est pas est servi
  `null` avec la raison ; les autres sont servis.
- **KT — servi entier** : 95 % des communiqués sous 204 800 octets (section et
  tables marquées).

**Ce qui suit, écrit d'avance** :

- KF et KR passent → R18-1 se code avec D, FD et RF ;
- une seule passe → R18-1 se code pour celle-là, l'autre champ reste `null`
  avec sa raison (« coupe non fiable » ou « non localisée ») ;
- **aucune ne passe → R18-1 et R18-2 se closent « non servables sur mesure »**,
  comme R26-1 et R51 : deux jeux de règles écrits d'après les échecs n'auront
  pas tenu, et un troisième écrit d'après ce panel-ci n'aurait plus de panel
  neuf pour se juger.

## 5. Résultats

Lecture SEC le **2026-11-24 vers 14:07 UTC** depuis le pilote local
(`edgartools` 5.49.0) : **36 communiqués, 4 par titre, 0 erreur**, aucun 8-K
2.02 écarté faute de pièce. Protocole poussé avant le script (`cd693ed`) ;
figé **et lecture à l'œil poussés avant l'application des règles** (`502b925`).
`python -m scripts.measure_resultats_guidance_regles` rejoue tout hors réseau ;
`tests/test_measure_resultats_guidance_regles.py` épingle les nombres
ci-dessous. La lecture s'écrit par forme de table, comme R18-0b : 124 tables du
filet large, **113 formes**, 82 lues `recon`.

### 5.1 Verdict

| critère | résultat | seuil | verdict |
|---|---|---|---|
| **KD** — le début (D) | **18 fenêtres justes sur 28** | 90 % | **tombe** (64,3 %) |
| **KF** — la fin, **FD** | 13 exactes, **4 courtes**, 1 longue (sur 18) | 90 % exactes, 0 courte | **tombe** (72,2 %) |
| **KF** — la fin, FC (témoin) | 13 exactes, 4 courtes, 1 longue | 90 % exactes, 0 courte | tombe (72,2 %) |
| **KR** — **RF** | **précision 90,9 %** (80 sur 88), couverture **100 %** (29 sur 29), 88,9 % des tables | 95 % et 90 % | **tombe** |
| **KR** — RT2 (témoin) | précision 84,2 %, couverture 89,7 % | 95 % et 90 % | tombe |
| **KT** — servi entier | 29 communiqués, le plus lourd 11 625 octets (CRWD, 2026-03-03) | 95 % sous 204 800 | passe |

**Aucun des deux champs ne passe. Par la règle écrite d'avance au §4, R18-1 et
R18-2 se closent « non servables sur mesure ».**

### 5.2 Ce que les échecs disent

**Le début, acquis à 97,5 % sur le panel de R18-0, tombe à 64 % sur un panel
neuf.** Les dix fenêtres fausses ont une seule cause : la première ligne qui
porte `outlook` ou `guidance` est le **titre du communiqué** ou une **puce du
chapeau** — « Raises Fiscal Year 2027 Outlook » (NAVN), « MATSON, INC.
ANNOUNCES … AND RAISES FULL YEAR OUTLOOK » (MATX, ×2), « Raises full year
outlook » (MATX), « Results and Raises Full-Year Guidance » (ACIW, ×3) — ou le
titre d'une page de **diaporama** suivi de graduations de graphiques (MATX
`ex99d2`, ×3). C'est l'échec d'ARDX à R18-0b (1 fois sur 40), devenu la règle
sur un autre panel. Chez MATX, la prévision n'a d'ailleurs pas de section à
elle : elle est mêlée au commentaire des résultats sous « Third Quarter 2026
Discussion and Outlook for 2026 ».

**La fin (FD = FC, FD1 à FD3 n'ont jamais coupé avant FC) :**

- **courte 4 fois** — ce que le §4 interdit, puisque ce serait servir une
  prévision amputée : chez NAVN (×2) la phrase de renvoi est coupée en deux
  lignes et la seconde commence par « forward-looking basis … », que FB prend
  pour l'avertissement légal ; chez RGLD (×2) la prévision est un **tableau**
  dont l'en-tête « Total Sales » a la forme d'un titre (FA), et la coupe tombe
  dans le tableau, avant les chiffres ;
- **longue 1 fois** : « Earnings Webcast: » (NAVN) finit par `:`, que FA
  écarte, et ne commence par aucun repère de FB.

**Les tables (RF, 8 faux positifs, 10 oublis) :**

- **la forme marche mieux que les mots** : RF trouve une réconciliation dans
  **chacun** des 29 communiqués qui en ont une, et monte de 84,2 % à 90,9 % de
  précision contre RT2 ;
- **les 8 faux positifs sont deux formes de sommaire**, une par titre : le
  tableau de faits saillants d'ADI (×4 : « Operating income … Adjusted gross
  margin … Capital expenditures … Free cash flow ») et les « données choisies »
  d'EPD (×4 : « Net income … Interest expense … Non-GAAP Adjusted EBITDA »).
  Une liste qui énumère publié puis ajusté a la forme d'un pont sans en être un ;
- **les 10 oublis** : EPD réconcilie aussi **à l'envers** (« Total gross
  operating margin (non-GAAP) » → « Total operating income (GAAP) », ×4) et
  depuis un flux de trésorerie GAAP vers un flux ajusté sans ligne comptable
  reconnue avant (×5) ; IRTC part d'« Operating expenses, as reported » (×1),
  qui n'est pas une ligne comptable de la liste.

### 5.3 Trouvé en lisant

- **ORIC (biotechnologie) ne publie ni guidance ni réconciliation** dans ses
  quatre communiqués, et **EPD aucune ligne D** : servir `null` sur ces deux
  titres serait juste — mais la sonde ne mesure pas si une prévision existe
  ailleurs que sous un titre (limite du protocole, comme à R18-0b).
- **Les échecs de la fin sont concentrés sur deux titres** : FD est exacte
  13 fois sur 13 chez CRWD, ADI, IRTC et ACIW (février), et 0 fois sur 5 chez
  NAVN et RGLD — là où la prévision est un tableau (RGLD) ou une phrase coupée
  en deux lignes (NAVN). C'est un constat, pas une règle : il ne se mesure plus
  sur un panel neuf, et chaque panel neuf a apporté sa propre mise en page.

### 5.4 Ce que la file reçoit

- **R18-1 et R18-2 passent « non servables sur mesure »**, comme R26-1 et
  R51 : deux jeux de règles écrits d'après les échecs n'ont pas tenu, et un
  troisième écrit d'après ce panel-ci n'aurait plus de panel neuf pour se
  juger. **Rien dans `app/`.**
- **Rouvrir seulement si** une source sert la guidance ou la réconciliation
  **déjà structurée** (un champ balisé, pas un texte à couper) — par exemple
  si la SEC ou `edgartools` exposent un jour les pièces `EX-99` en XBRL ; la
  sonde se rejoue alors sur ce panel et celui de R18-0.
- Le **lien vers le communiqué** reste servi (`ticker_earnings_documents`) :
  c'est là que la prévision se lit, à l'œil, sans qu'un outil la coupe.
