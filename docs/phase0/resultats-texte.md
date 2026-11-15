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

**Pas encore de lecture** (2026-11-15, 22:50 UTC). Le protocole est poussé
(commit `Lot 13-1 : protocole…`), la sonde et ses tests le suivent dans la même
PR. Aucun document n'a été ouvert : le pilote local n'a pas de contact déclaré
pour la SEC, et n'en fabrique pas.

La commande, depuis la racine du dépôt, sur le poste où `.env` porte
`SEC_EDGAR_USER_AGENT` :

```
.venv/Scripts/python -m scripts.measure_resultats_texte --fetch
```

Elle écrit `resultats-texte-brut.json` puis `resultats-texte.json`, à
committer tels quels. Code 3 : rien n'est écrit, la cause est imprimée.
122 documents, plusieurs requêtes chacun : la durée n'est pas mesurée.
