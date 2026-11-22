# Phase 0 du lot 13-1 — le texte du communiqué et du MD&A

**Protocole écrit et commité AVANT toute lecture d'un document** (2026-11-15).
Il prend la liste que `docs/phase0/resultats-documents.md` §5.3 a fixée à la
fin de 13-0, et rien d'autre.

La sonde : `python -m scripts.measure_resultats_texte`. Deux temps, comme
13-0 :

- `--fetch` lit les documents sur `www.sec.gov` par `edgartools` 5.49.0 et
  **fige** dans `docs/phase0/resultats-texte-brut.json` ce que le §2 nomme —
  longueurs, rubriques, pièces, extraits courts — jamais le texte entier ;
- sans option, elle relit ce fichier figé et écrit
  `docs/phase0/resultats-texte.json` : aucun réseau, aucune base, rejouable au
  bit près.

**Où elle tourne.** `www.sec.gov` refuse un client sans contact déclaré
(mesuré le 2026-11-15 au lot 12-0), et le pilote local ne lit pas `.env` :
`--fetch` se lance sur le poste de Daoudi, là où `SEC_EDGAR_USER_AGENT` existe.
Sans cette variable, ou si la SEC ne répond pas au premier document (le
contrôle), la sonde sort en **3** sans rien écrire — jamais un « aucun
communiqué » fabriqué par un refus réseau.

## 1. Le panel et les documents, fixés avant lecture

Les **7 titres domestiques** de 13-0 (§5.1), CIK lus le 2026-11-15 par le MCP
(`ticker_filing_alerts`, `cik_source.cik`, origine `company_tickers_json`, aucun
substitué) :

| symbole | CIK |
|---|---|
| EOG | 821189 |
| TMDX | 1756262 |
| TTAN | 1638826 |
| RS | 861884 |
| MPWR | 1280452 |
| KEX | 56047 |
| ARDX | 1437402 |

RIO, AIXA, AIXA.DE et 6525.T sont hors de cette Phase 0 : 13-0 les a déjà
tranchés (`null` nommé, ou hors couverture).

Les documents sont ceux de l'index figé `docs/phase0/resultats-index.json`,
sans relecture de l'index :

- **tous** les 8-K dont `items` contient `2.02` dans la fenêtre — **66**
  (appariés ET non appariés : ce sont les non appariés qui disent ce qu'est un
  2.02 sans communiqué) ;
- **tous** les `10-Q` et `10-K` d'origine (sans les `/A`) — **56**.

## 2. La lecture, fixée avant lecture

`edgar.set_identity(SEC_EDGAR_USER_AGENT)`, puis par document
`Filing(cik, company=<symbole>, form, filing_date, accession_no)` construit sur
la ligne d'index — **aucune recherche** d'accession, aucun appel à l'index de
la SEC.

**Format servi** : le texte de `edgartools` (`.text()` d'une pièce, d'une
rubrique ou d'une section), et sa taille en **octets UTF-8 de
`json.dumps(texte, ensure_ascii=False, separators=(",", ":"))`** — le JSON
compact que rend Starlette (doctrine, lot 10a-3 : mesurer au format servi).

Par **8-K 2.02**, figés :

- `attachments` : pour chaque pièce, `document_type`, `document`,
  `description` — sauf les pièces XBRL et graphiques (préfixes `EX-101`,
  `GRAPHIC`, `XML`, `JSON`, `ZIP`, `JS`, `CSS`), comptées à part ;
- `release_exhibits` : les pièces que **`edgartools` lui-même** retient comme
  communiqué (`CurrentReport.press_releases`, `current_report.py:646` : une
  pièce `.htm` de type `EX-99.1`, `EX-99` ou `EX-99.01`, ou dont la
  description contient `RELEASE`). Pour chacune : type, caractères, octets au
  format servi, les 300 premiers caractères ;
- `item_202` : le texte de la rubrique 2.02 du corps du 8-K
  (`filing.obj()["Item 2.02"]`) — caractères, octets, et ses 600 premiers
  caractères : c'est ce qui dit ce que porte un 2.02 sans pièce ;
- `error` : la classe et le message de l'exception si la lecture échoue,
  jamais avalée.

Par **10-Q / 10-K**, figés :

- `mdna` : `filing.obj()["Part I, Item 2"]` pour un 10-Q (la Partie I, pas la
  Partie II, dont l'Item 2 est un autre sujet), `management_discussion`
  (Item 7) pour un 10-K — caractères, octets au format servi, 300 premiers et
  200 derniers caractères ;
- `error` comme ci-dessus.

Aucun texte entier n'est versionné : les extraits suffisent à relire à l'œil
qu'une section est bien la bonne (et pas l'entrée de la table des matières).

## 3. Les mesures, fixées avant lecture

- **T1 — la pièce.** Par 8-K 2.02 : `9.01` dans `items` ou non, nombre de
  pièces de communiqué. Table croisée `9.01` × pièce, par titre.
- **T2 — le 2.02 sans pièce.** Pour chaque 8-K 2.02 sans pièce de communiqué :
  la longueur de sa rubrique 2.02 et ses 600 premiers caractères, publiés
  tels quels. On ne qualifie pas ce qu'il dit : on le cite.
- **T3 — l'appariement corrigé.** On rejoue l'appariement de 13-0 §3 M2 avec
  une seule différence : le 8-K retenu est le plus tardif de la fenêtre
  `[reportDate, filingDate]` **qui porte une pièce de communiqué**. On compte
  les rapports dont le communiqué apparié CHANGE, et ceux qui deviennent
  orphelins. Le cas du 10-K de TMDX déposé le 2026-02-27 (13-0 §5.2) est
  rapporté nommément, avec les deux 8-K du 24 et du 27.
- **T4 — la taille.** Octets au format servi du communiqué (la plus grosse
  pièce de communiqué du 8-K apparié par T3) et du MD&A : médiane, maximum,
  et part sous le plafond MCP `PAYLOAD_LIMIT_BYTES` = **204 800 octets**
  (`app/mcp_server.py:165`), par titre et sur le panel.
- **T5 — l'extraction du MD&A.** Un MD&A est **extrait** si `edgartools` rend
  un texte d'au moins **2 000 caractères** ; sinon `null`, ou trop court, et
  c'est compté par cause (`error`, `none`, `short`).

## 4. Les critères, fixés avant lecture

- **K1 — la pièce est le communiqué.** La pièce de communiqué d'`edgartools`
  est la source du texte si, **pour chaque titre**, au moins **90 %** des
  rapports périodiques ont un communiqué apparié par T3. Sinon, le titre qui
  fait tomber le critère est nommé, et son communiqué sera servi `null` avec
  sa raison.
- **K2 — la règle d'appariement.** Si T3 change au moins un appariement, la
  règle de 13-2 est celle de T3 (le plus tardif **avec pièce**), et non celle
  de 13-0. Si T3 ne change rien sauf TMDX, idem : un seul cas suffit, puisque
  la règle corrigée ne coûte aucun appel de plus que la lecture des pièces.
- **K3 — servi entier ou coupé.** Le communiqué est servi entier si **95 %**
  au moins des communiqués appariés passent sous 204 800 octets ; même règle,
  séparément, pour le MD&A. Sinon la coupe (sections, pages) est un choix de
  13-2, et le titre le plus lourd est nommé.
- **K4 — `edgartools` extrait le MD&A.** Tenu si, **pour chaque titre**, au
  moins **90 %** de ses rapports sont extraits (T5). Un titre sous le seuil
  voit son MD&A servi `null`, raison nommée, jamais remplacé par le document
  entier.

## 5. Résultats

Lecture faite le **2026-11-22 de 22:13 à 22:26 UTC** (13 minutes pour 122
documents), depuis le pilote local (contact SEC posé par Daoudi dans
l'environnement du poste, `#339`). `edgartools` 5.49.0.
`python -m scripts.measure_resultats_texte` rejoue tout hors réseau ;
`tests/test_measure_resultats_texte.py` épingle les nombres ci-dessous.

**Deux lectures avortées d'abord, écrites ici.** Vers 22:05 UTC, le contrôle est
passé, puis le DNS du poste est tombé : **119 `ConnectError` et un
`ReadTimeout` figés comme 120 documents illisibles** — la sonde ne testait le
réseau que sur le premier document. Corrigé avant toute lecture du résultat
(commit `1ab038d`) : un document en erreur réseau est relu (5 essais à 30 s),
et s'il le reste la sonde sort en **3** sans rien écrire. La deuxième lecture
(vers 22:10, alors à 3 essais de 10 s) est sortie ainsi en 3 au 8ᵉ document ;
la troisième est la bonne. Le fichier faux de la première a été effacé sans
être mesuré.

**Une erreur de document, une seule** : le 10-Q d'EOG du 2025-08-07,
`AttributeError: 'NoneType' object has no attribute 'download'` dans
`edgartools` — figée telle quelle, comptée `error` en T5.

### 5.1 Verdict

| symbole | 8-K 2.02 | `9.01` + pièce | sans pièce | appariés (T3) | communiqué, octets (méd. ; max) | MD&A extraits | MD&A, octets (méd. ; max) |
|---|---:|---:|---:|---:|---|---:|---|
| EOG | 15 | 8 | 7 (sans `9.01`) | 8/8 | **259 311 ; 370 014** | 7/8 (1 `error`) | 60 429 ; 71 189 |
| TMDX | 9 | 9 | 0 | 8/8 | 21 552 ; 51 529 | 8/8 | 57 841 ; 62 337 |
| TTAN | 8 | 8 | 0 | 8/8 | 63 091 ; 67 471 | **2/8** (6 `none`) | 71 232 ; 76 056 |
| RS | 8 | 8 | 0 | 8/8 | 85 074 ; 96 484 | 8/8 | 35 638 ; 39 489 |
| MPWR | 8 | 8 | 0 | 8/8 | 58 377 ; 62 540 | **4/8** (4 `none`) | 28 260 ; 31 418 |
| KEX | 8 | 8 | 0 | 8/8 | 35 205 ; 41 107 | 8/8 | 69 511 ; 73 277 |
| ARDX | 10 | 8 | 2 (avec `9.01`) | 8/8 | 21 764 ; 25 005 | 8/8 | 23 769 ; 41 378 |
| **panel** | **66** | **57** | **9** | **56/56** | 52 926 ; 370 014 | 45/56 | 46 939 ; 76 056 |

- **K1 tenu, pour chaque titre : 56 rapports sur 56** ont un communiqué
  apparié qui porte une pièce au sens d'`edgartools`. La pièce `EX-99.1` est
  la source du texte du communiqué.
- **K2 : la règle de 13-0 reste.** T3 ne change **aucun** appariement (0 sur
  56). Le cas TMDX de 13-0 §5.2 n'en était pas un — voir 5.2.
- **K3 communiqué non tenu : 48 sur 56 sous 204 800 octets (85,7 %)**, sous le
  seuil de 95 %. **Les 8 au-dessus sont les 8 d'EOG, et eux seuls** (210 508
  à 370 014 octets ; 0 sur 8 sous le plafond). Les six autres titres passent à
  100 %, le plus lourd à 96 484 (RS). La coupe du communiqué est donc un choix
  de 13-2, et c'est EOG qui le pose.
- **K3 MD&A tenu : 45 sur 45 extraits sous le plafond** (max 76 056, TTAN).
  Le MD&A extrait se sert entier.
- **K4 non tenu pour trois titres : EOG (7/8), TTAN (2/8), MPWR (4/8).** Leur
  MD&A est servi `null` avec sa raison en 13-2, jamais remplacé par le
  document entier (§4).

### 5.2 Ce que le verdict cache

- **Le « mauvais appariement » de TMDX en 13-0 §5.2 était une erreur de
  lecture.** Le 10-K de TMDX est déposé le **2026-02-24**, le jour de son
  communiqué (`EX-99.1`, 22 553 octets, « Reports Fourth Quarter and Full Year
  2025 Financial Results ») ; le 8-K 2.02 du **2026-02-27** vient **après** le
  10-K, donc hors de sa fenêtre, et 13-0 ne l'apparie à rien. Ce qu'il porte se
  lit maintenant : une pièce `EX-99.1` de 11 474 octets, « Provides Additional
  Information on the Impact of the Release of the Valuation Allowance on
  Deferred Tax Assets » — un **complément** au communiqué, déposé trois jours
  plus tard. La conclusion de 13-0 (C1, C2) ne bouge pas : 56 appariés sur 56,
  l'écart du 10-K de TMDX est bien 0.
- **Un 2.02 sans pièce porte du texte, dans sa rubrique.** Les 7 d'EOG (vers le
  10 du premier mois du trimestre) mettent à jour une prévision dans le corps du
  8-K : 3 477 à 12 062 caractères, par exemple le 2026-10-08 « EOG … updated its
  guidance regarding current tax expense for the third quarter 2026 ». Les 2
  d'ARDX (janvier, `2.02,8.01,9.01`, 1 418 caractères) annoncent un chiffre
  d'affaires **non audité** du trimestre (« approximately $87 million » pour
  IBSRELA au T4 2025) avant le communiqué. Aucun n'est apparié à un rapport :
  ce sont des documents datés de plus, pas le communiqué.
- **Le communiqué d'EOG est lourd par ses tableaux**, pas par sa prose : 249 636
  à 368 283 caractères, la rubrique 2.02 qui l'annonce en fait 735 à 741. Le
  plus lourd est celui du 10-K (2026-02-24).
- **Pourquoi TTAN et MPWR n'extraient pas.** Diagnostic hors protocole, sur
  trois 10-Q relus à 22:30 UTC (`mesures/diag_mdna.py`, non versionné) : pour
  TTAN 2026-09-08 et MPWR 2026-05-04, la liste des rubriques d'`edgartools`
  **ne contient pas** `Part I, Item 2` alors que le titre « Management's
  Discussion » est dans le texte ; `obj["Item 2"]` rend 766 et 1 043
  caractères — **la rubrique 2 de la Partie II**, un autre sujet. MPWR
  2026-11-03 la trouve (26 975 caractères). C'est le découpage en sections
  d'`edgartools` qui manque le titre sur ces dépôts, pas le dépôt qui manque
  de MD&A. Le protocole avait raison de demander la Partie I nommément : un
  repli sur « Item 2 » aurait servi la mauvaise section.

### 5.3 Ce que 13-2 reçoit

- **Clé** : le 8-K 2.02 apparié par la règle de 13-0 (le plus tardif de
  `[reportDate, filingDate du rapport]`), sa pièce de communiqué au sens
  d'`edgartools`. Un 2.02 sans pièce n'est jamais présenté comme le
  communiqué.
- **Communiqué** : servi entier pour TMDX, TTAN, RS, MPWR, KEX, ARDX ; **pour
  EOG, une coupe à choisir en 13-2** (le plus lourd fait 370 014 octets, 1,8
  fois le plafond).
- **MD&A** : servi entier (45 sur 45 sous le plafond) pour TMDX, RS, KEX,
  ARDX ; **`null` avec sa raison pour EOG, TTAN et MPWR** (K4), sans repli sur
  « Item 2 ».
- RIO, AIXA, AIXA.DE et 6525.T restent hors de cette voie (13-0).
