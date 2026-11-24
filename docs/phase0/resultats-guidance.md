# Phase 0 de R18 — la guidance et la réconciliation non-GAAP du communiqué

**Protocole écrit et commité AVANT toute lecture d'un document** (2026-11-24).
Il prend les communiqués que 13-1 a figés (`docs/phase0/resultats-texte-brut.json`)
et rien d'autre.

La question : dans le communiqué de résultats (pièce `EX-99` du 8-K 2.02),
la **prévision** de la société (guidance) et le **passage du chiffre comptable
au chiffre ajusté** (réconciliation non-GAAP) se retrouvent-ils, titre par
titre ? Et la classe `EarningsRelease` d'`edgartools` (`edgar/earnings.py`),
que l'Arborescence nomme comme source, les trouve-t-elle — ou faut-il les
chercher dans le texte ?

La sonde : `python -m scripts.measure_resultats_guidance`. Deux temps, comme
13-1 :

- `--fetch` lit les pièces sur `www.sec.gov` par `edgartools` 5.49.0 et
  **fige** dans `docs/phase0/resultats-guidance-brut.json` ce que le §2 nomme
  — tables classées, lignes repérées, extraits courts — jamais le texte entier ;
- sans option, elle relit ce fichier figé et écrit
  `docs/phase0/resultats-guidance.json` : aucun réseau, aucune base, rejouable
  au bit près.

`--fetch` lit `SEC_EDGAR_USER_AGENT` dans l'environnement du poste (jamais
`.env`, jamais imprimée) ; sans elle, si le premier document ne se lit pas, ou
si un document reste en erreur réseau après cinq essais à 30 s, la sonde sort
en **3** sans rien écrire (13-1 §5 : une panne du poste n'est pas « aucune
guidance »).

## 1. Le panel, fixé avant lecture

Les **57 8-K 2.02 qui portent une pièce de communiqué** dans le figé de 13-1
(EOG 8, TMDX 9, TTAN 8, RS 8, MPWR 8, KEX 8, ARDX 8), par leur numéro
d'accession, sans relecture d'index. Les 9 2.02 **sans** pièce (7 d'EOG, 2
d'ARDX, 13-1 §5.2) sont hors panel : ce ne sont pas des communiqués. Les mises
à jour de prévision d'EOG qu'ils portent dans leur rubrique 2.02 sont un autre
sujet, nommé au §5.

## 2. La lecture, fixée avant lecture

`Filing(cik, company, form, filing_date, accession_no)` construit sur la ligne
figée. Puis :

- `exhibits` : **toutes** les pièces que rend
  `edgar.earnings.find_earnings_exhibits(filing.attachments)` (les `EX-99.*`
  HTML, dans leur ordre) ;
- `chosen` : le `document` de la pièce que retient
  `EarningsRelease.from_filing(filing)` — la règle d'`edgartools` lui-même ;
- par pièce, `EarningsRelease(pièce)` puis, pour **chaque** table de `.tables`
  : son rang (`raw_index`), `statement_type`, `title`, sa forme, ses en-têtes
  de colonnes (80 caractères chacun au plus), ses **6 premiers** libellés de
  ligne (120 caractères), la part de cellules numériques, et sa taille en
  octets au format servi (JSON compact de `dataframe.to_dict("split")`,
  valeurs non numériques en texte) ;
- par pièce, sur `document.text()` normalisé (tirets Unicode ramenés à `-`,
  espaces insécables à l'espace), trois relevés **indépendants des classes
  d'`edgartools`** :
  - `guidance_headings` : les lignes de **120 caractères au plus** qui
    contiennent `outlook`, `guidance` ou `forecast` (mot entier, casse
    ignorée) et ne contiennent pas `forward-looking` — 12 au plus, chacune
    avec les 400 caractères qui la suivent ;
  - `forward_sentences` : les phrases (coupe après `.` ou `;` suivi d'un
    blanc) de 600 caractères au plus qui contiennent un verbe ou un nom de
    prévision (`expect`, `expects`, `expected`, `anticipate(s)`, `project(s)`,
    `guidance`, `outlook`, `forecast(s)`) **et** une quantité (`$` suivi d'un
    chiffre, un nombre suivi de `%`, de `percent`, de `million` ou de
    `billion`), et aucun de `forward-looking`, `safe harbor`, `private
    securities` — leur nombre, et les 8 premières (300 caractères) ;
  - `reconciliation_headings` : les lignes de **200 caractères au plus** qui
    contiennent `reconcil` **et** l'un de `non-gaap`, `adjusted` — 12 au plus ;
  - `non_gaap_mentions` : le nombre d'occurrences de `non-gaap`.
- `error` : la classe et le message, jamais avalés.

### 2 bis. Amendement du 2026-11-24, 13:20 UTC — écrit après une première lecture

La première lecture (13:15 à 13:17 UTC, 57 communiqués, 0 erreur) a montré un
**défaut de lecture**, pas un résultat : `find_earnings_exhibits` ne rend
**aucune** pièce pour **20 communiqués sur 57** (RS 8 sur 8, EOG 6 sur 8,
MPWR 6 sur 8), alors que 13-1 y avait trouvé une pièce de communiqué pour
chacun. Cause, lue dans `edgar/earnings.py:1398` : la fonction cherche
`EX-99` dans la **description** ou `ex-?99` dans le **nom de fichier**, et
jamais dans le **type** de la pièce. Elle manque donc `PRESS RELEASE`
(`exh_991.htm`, RS), `PRESS RELEASE OF EOG RESOURCES, INC.`
(`exh99-1110526.htm`) et `EXHIBIT 99.1` (`ex_929254.htm`, MPWR), toutes de
type `EX-99.1`. Les deux juges du §3 ne lisaient alors rien pour ces 20
communiqués, et les comptaient « sans guidance » : le verdict agrégé de cette
lecture (seul vu) est jeté, son figé écrasé.

Amendement, seul changement : les pièces lues sont celles de
`find_earnings_exhibits` **plus** les pièces HTML dont le **type** commence
par `EX-99` (la règle de 13-1), chacune marquée `edgartools_finder` vrai ou
faux. `chosen` reste la règle d'`edgartools` telle quelle, et devient une
mesure de plus :

- **M0 — la pièce trouvée par `edgartools`.** Par titre, les communiqués où
  `EarningsRelease.from_filing` rend `None` alors qu'une pièce `EX-99` existe.

Les juges, les mesures M1 à M5 et les critères du §4 ne changent pas.

## 3. Les mesures, fixées avant lecture

Deux juges qui ne se doivent rien :

- **le texte** : un communiqué **porte une guidance** si sa pièce a au moins
  une ligne `guidance_headings` ou une phrase `forward_sentences` ; il
  **porte une réconciliation** s'il a au moins une ligne
  `reconciliation_headings` ;
- **`edgartools`** : il **trouve une guidance** si une table d'une pièce du
  8-K est classée `guidance` ; il **trouve une réconciliation** si une table
  est classée `gaap_reconciliation` ou `eps_reconciliation`.

Une table classée par `edgartools` est **confirmée** quand son titre, ses
en-têtes ou ses libellés figés contiennent, pour une guidance, `outlook`,
`guidance`, `forecast`, `expect` ou `estimate`, ou un exercice postérieur à
l'année du dépôt ; pour une réconciliation, `non-gaap`, `adjusted` ou
`reconcil`. La confirmation ne lit que le figé.

- **M1 — la couverture.** Par titre : communiqués, puis la table croisée
  texte × `edgartools`, pour la guidance et pour la réconciliation.
- **M2 — la précision.** Tables classées guidance (puis réconciliation) par
  `edgartools`, confirmées ou non ; les non confirmées **nommées** avec leurs
  libellés, telles quelles.
- **M3 — la pièce.** Quand la guidance (texte ou table confirmée) est dans
  une autre pièce que `chosen`, le dire, par titre.
- **M4 — l'exploitabilité.** Part de cellules numériques des tables
  confirmées (médiane par titre), et taille au format servi de l'ensemble des
  tables confirmées d'un communiqué : médiane, maximum, part sous
  `PAYLOAD_LIMIT_BYTES` = **204 800 octets**.
- **M5 — les désaccords.** Chaque communiqué où les deux juges divergent est
  publié avec ses extraits figés : on les cite, on ne les qualifie pas.

## 4. Les critères, fixés avant lecture

- **KG — la source de la guidance, par titre.** Un titre dont **moins de la
  moitié** des communiqués porte une guidance selon le texte : « pas de
  guidance chiffrée dans le communiqué », servie `null` avec cette raison.
  Sinon, la table `guidance` d'`edgartools` est la source si une table
  confirmée existe dans **90 %** au moins des communiqués qui en portent une
  selon le texte ; à défaut, la guidance est servie comme **extrait du texte**
  (la section sous la ligne `guidance_headings`) si une telle ligne existe
  dans 90 % au moins de ces communiqués ; à défaut, `null` avec la raison.
- **KN — la source de la réconciliation, par titre.** Même règle : table
  `edgartools` confirmée dans 90 % des communiqués qui en portent une selon
  le texte, sinon `null` avec la raison (une réconciliation sans ses chiffres
  ne se sert pas en prose).
- **KP — la classe seule ne suffit pas.** Si moins de **95 %** des tables
  classées guidance (resp. réconciliation) sur le panel sont confirmées, 13-2
  / R18-1 applique la règle de confirmation comme filtre, et ne sert jamais
  une table sur sa seule classe.
- **KT — servi entier.** Les tables confirmées d'un communiqué se servent
  entières si **95 %** au moins des communiqués passent sous 204 800 octets ;
  sinon le plus lourd est nommé et la coupe est un choix de R18-1.

## 5. Résultats

Lecture faite le **2026-11-24 vers 13:20 UTC** (deux minutes pour 57
communiqués, 0 erreur), depuis le pilote local, `edgartools` 5.49.0, après
l'amendement du §2 bis. `python -m scripts.measure_resultats_guidance` rejoue
tout hors réseau ; `tests/test_measure_resultats_guidance.py` épingle les
nombres ci-dessous.

### 5.1 Verdict

| symbole | communiqués | pièce manquée par `edgartools` (M0) | guidance selon le texte | … sous un titre | réconciliation selon le texte | tables classées guidance / réconc. | KG | KN |
|---|---:|---:|---:|---:|---:|---:|---|---|
| EOG | 8 | 6 | 0 | 0 | 8 | 0 / 0 | `null` — pas de guidance dans le communiqué | `null` — non localisée |
| TMDX | 9 | 0 | 8 | 8 | 4 | 0 / 0 | extrait du texte | `null` — non localisée |
| TTAN | 8 | 0 | 8 | 8 | 8 | 0 / 0 | extrait du texte | `null` — non localisée |
| RS | 8 | **8** | 8 | **0** | 8 | 0 / 0 | `null` — non localisée | `null` — non localisée |
| MPWR | 8 | 6 | 8 | 8 | 8 | 0 / 0 | extrait du texte | `null` — non localisée |
| KEX | 8 | 0 | 8 | 8 | 8 | 0 / 0 | extrait du texte | `null` — non localisée |
| ARDX | 8 | 0 | 6 | 3 | 0 | 0 / 0 | `null` — non localisée | `null` — pas de réconciliation |
| **panel** | **57** | **20** | **46** | **35** | **44** | **0 / 0** | | |

- **`edgartools` ne classe aucune table en guidance ni en réconciliation : 0
  sur 665.** Les 665 tables des 57 communiqués sont classées compte de
  résultat (274), inconnue (266), bilan (64), flux de trésorerie (53) ou
  définitions (8). Les classes `guidance`, `gaap_reconciliation` et
  `eps_reconciliation` d'`EarningsRelease` ne servent donc à rien sur ce
  panel : **KN tombe pour chaque titre**, et KP et KT sont sans objet (aucune
  table à confirmer ni à peser).
- **M0 : `EarningsRelease.from_filing` rend `None` pour 20 communiqués sur
  57** (RS 8 sur 8, EOG 6, MPWR 6) — c'est le défaut du §2 bis, mesuré : la
  pièce ne se choisit pas par `edgartools`, elle se prend par la règle de
  13-1 (le type `EX-99*`).
- **KG : la guidance s'extrait comme une section de texte pour TMDX, TTAN,
  MPWR et KEX** — chacun la publie sous un titre (« 2026 Financial Outlook »,
  « Fiscal Third Quarter and Fiscal Year 2027 Financial Outlook », « Q4 2026
  Business Outlook », « 2026 Outlook »), dans 100 % des communiqués qui en
  portent une. **EOG n'en publie aucune dans son communiqué** (0 titre, 0
  phrase chiffrée sur 8) : ses mises à jour de prévision sont dans la
  rubrique 2.02 de 8-K **sans** pièce (13-1 §5.2), un autre sujet. **RS et
  ARDX : `null`, non localisée** — RS écrit sa prévision en prose, sans titre
  (« the Company anticipates non-GAAP earnings per diluted share in the range
  of $4.50 to $4.70 for the first quarter of 2026 », 2026-02-18) ; ARDX n'a
  un titre que sur ses trois derniers communiqués (« 2026 Full-Year Guidance
  and Outlook », 2026-11-03), 3 sur 6.

### 5.2 Ce que le verdict cache

- **Les tables de réconciliation existent, `edgartools` les range ailleurs.**
  Relevé hors critère, sur le figé : une table dont le titre, les en-têtes ou
  les six premiers libellés portent `non-gaap`, `adjusted` ou `reconcil` se
  trouve dans **36 des 44** communiqués qui annoncent une réconciliation —
  EOG 8 sur 8, TMDX 4 sur 4, TTAN 8 sur 8, RS 8 sur 8, MPWR 8 sur 8, KEX 0
  sur 8 (sa réconciliation du flux de trésorerie libre ne se nomme pas dans
  ses libellés). Classées compte de résultat, inconnue, et même bilan chez
  EOG. C'est une règle **à nous**, pas une classe d'`edgartools` : elle ne se
  sert pas sans ses critères fixés d'avance — d'où R18-0b.
- **Le juge « phrase chiffrée » est bruité.** Chez RS, il retient des phrases
  au passé (« exceeding management's expectation of approximately $0.60 per
  share »). Il ne décide d'aucun verdict ici (RS tombe sur l'absence de
  titre), mais il ne servira jamais seul à dire qu'une guidance existe.
- **TMDX ne publie des chiffres non-GAAP que depuis 2026** : 0 mention dans ses
  cinq communiqués de 2025 et du 2026-02-24, 7 à 16 ensuite. Le « 4 sur 9 »
  est la société, pas la lecture.
- **La guidance de MPWR porte sa propre réconciliation** : sous « 2026 FOURTH
  QUARTER OUTLOOK », une table « RECONCILIATION OF GROSS MARGIN TO NON-GAAP
  GROSS MARGIN » sur le trimestre à venir.
- **La fin d'une section n'est pas mesurée.** Le figé garde 400 caractères
  après chaque titre : assez pour dire que la section est la bonne, pas pour
  dire où elle s'arrête. C'est la première question de R18-0b.

### 5.3 Ce que R18-1 reçoit, et ce qui reste à mesurer

- **La pièce** : par le type `EX-99*` (règle de 13-1), jamais par
  `EarningsRelease.from_filing` (20 manquées sur 57).
- **Aucune classe d'`EarningsRelease`** pour la guidance ni la réconciliation
  (0 sur 665).
- **Guidance** : section de texte sous son titre pour TMDX, TTAN, MPWR, KEX ;
  `null` nommé pour EOG (« pas de guidance dans le communiqué »), RS et ARDX
  (« non localisée »).
- **R18-0b, avant tout code** : critères fixés d'avance pour (1) la coupe de
  la section guidance (où elle finit), (2) la règle « table de réconciliation
  par ses libellés » ci-dessus, contrôlée à l'œil table par table (faux
  positifs compris), sur le même panel.
