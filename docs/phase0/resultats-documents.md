# Phase 0 du lot 13 — documents de résultats : lequel porte les chiffres, et quand

**Protocole écrit et commité AVANT toute lecture de l'index** (2026-11-15). La
sonde : `python -m scripts.measure_resultats_documents`, qui relit l'index figé
`docs/phase0/resultats-index.json` et écrit `docs/phase0/resultats-documents.json`.
Aucun réseau, aucune base : rejouable au bit près sur le fichier figé.

## 0. Ce que le lot demande, et ce que cette page tranche

La cellule du lot 13 : les **documents de résultats** de l'émetteur, lus à sa
propre source — le communiqué de l'item **2.02** d'un 8-K et le **MD&A** (le
commentaire de la direction, Item 2 d'un 10-Q, Item 7 d'un 10-K) ; **pas de
transcripts**, faute de source libre.

Avant de lire un seul document, il faut savoir **quel dépôt porte quoi, et
quand**, sur le panel réel. Deux documents qui arrivent le même jour se
serviraient ensemble ; deux documents séparés de plusieurs semaines sont deux
événements, et le comité qui lit le communiqué ne doit pas croire lire le MD&A.
Le découpage du lot :

- **13-0** (cette page) — sur l'**index** des dépôts (`ticker_filings`, la
  colonne `items` mesurée à 100 % par `docs/filing-alerts.md` §1) : quelles
  formes portent les résultats de chaque titre du panel, si chaque rapport
  périodique est précédé d'un 8-K 2.02, et l'écart en jours entre les deux ;
- **13-1** — le **texte** : taille du communiqué (pièce `EX-99.1`) et du MD&A,
  et leur extraction par `edgartools` (déjà épinglé, 5.49.0). Il exige de lire
  des documents sur `www.sec.gov`, qui refuse le poste sans contact déclaré
  (mesuré le 2026-11-15 au lot 12-0) : sonde rejouable, lancée là où
  `SEC_EDGAR_USER_AGENT` existe ;
- **13-2** et suivants — le module, puis la route et l'outil.

La sonde ne lit AUCUN document : elle compte des lignes d'index.

## 1. Le panel, fixé avant lecture

Celui du lot 12-0 (`docs/phase0/actualites-regles.md` §1), positions ouvertes
et watchlist au 2026-11-15 : **RIO, AIXA, AIXA.DE, EOG, TMDX, TTAN, 6525.T, RS,
MPWR, KEX, ARDX**. AIXA, AIXA.DE et 6525.T sont hors couverture SEC : la route
rend 404 `out_of_coverage`, compté comme tel, jamais comme « aucun résultat ».

## 2. La lecture, fixée avant lecture

`ticker_filings(symbol)` par le MCP, une fois par symbole. **Fenêtre : 24 mois**,
du 2024-11-15 au 2026-11-15 inclus, sur `filingDate`.

Champs figés par ligne de `filings.recent`, **pour les seules formes** `8-K`,
`8-K/A`, `6-K`, `6-K/A`, `10-Q`, `10-Q/A`, `10-K`, `10-K/A`, `20-F`, `20-F/A`,
`40-F`, `40-F/A` dans la fenêtre : `form`, `filingDate`, `reportDate`, `items`,
`accessionNumber`, `size`. Par symbole : `http_status` ou `error`, le nombre de
lignes de `recent`, et la plus ancienne `filingDate` de `recent` — si elle est
postérieure au 2024-11-15, la fenêtre est **tronquée** par l'index et c'est
écrit.

## 3. Les mesures, fixées avant lecture

- **M1 — formes** : par symbole, le nombre de 8-K (toutes variantes), de 8-K
  dont `items` contient `2.02`, de 6-K, de 10-Q, de 10-K, de 20-F et 40-F.
  **Profil** : `domestique` si au moins un 10-Q ou 10-K, `étranger` si au moins
  un 20-F, 40-F ou 6-K et aucun 10-Q, `hors_couverture` sur un 404.
- **M2 — appariement** : pour chaque rapport périodique (`10-Q`, `10-K`, sans
  les `/A`) d'un titre domestique, le 8-K 2.02 **apparié** est le PLUS TARDIF
  dont la `filingDate` tombe dans `[reportDate, filingDate du rapport]` (bornes
  incluses). Rapport **apparié** s'il en existe un, **orphelin** sinon. Un 8-K
  2.02 qui n'est apparié à aucun rapport est compté à part (annonce
  préliminaire, résultats d'un rapport hors fenêtre, ou autre).
- **M3 — écart** : pour chaque rapport apparié, `filingDate du rapport −
  filingDate du 8-K 2.02` en jours calendaires ; médiane, minimum et maximum
  par titre et sur le panel, séparément pour 10-Q et 10-K.
- **M4 — étranger** : pour un titre `étranger`, la part des 6-K dont `items`
  est non vide. L'index ne dit pas lequel porte des résultats si elle est
  nulle ; on ne le devine pas sur le nom du fichier.
- **M5 — poids** : `size` (octets du dépôt ENTIER, pièces et XBRL compris)
  des 8-K 2.02 et des 10-Q/10-K : médiane et maximum. **Borne haute** du coût
  de lecture, jamais la taille du texte servi — celle-là est le travail de
  13-1.

## 4. Les critères, fixés avant lecture

- **C1 — la clé du communiqué.** Le 8-K 2.02 de l'index est la clé du
  communiqué d'un titre domestique si, **pour chaque** titre domestique, au
  moins **90 %** de ses rapports périodiques de la fenêtre sont appariés (M2).
  Sinon, la clé est le rapport périodique lui-même, et le titre qui fait
  tomber le critère est nommé.
- **C2 — un document ou deux.** Le communiqué et le MD&A se servent comme
  **deux documents datés chacun** si la médiane panel de l'écart M3 est d'au
  moins **1 jour** ; à 0 jour, ils se servent ensemble sous la date commune.
- **C3 — l'étranger.** Un titre `étranger` dont la part M4 est nulle n'a pas de
  communiqué identifiable dans l'index : il est servi `null` avec la raison
  `results_document_not_identifiable_in_index`, jamais rapproché d'un 6-K par
  son nom de fichier ou sa date.
- Quel que soit le verdict, M3 et M5 sont servis par titre, pour que 13-1
  sache combien de documents lire et de quel poids.

## 5. Résultats

*À remplir après la lecture, sans toucher aux §1 à §4.*
