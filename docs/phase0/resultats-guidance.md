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

À écrire après la lecture.
