# Phase 0 de R45 — les communiqués des émetteurs étrangers (6-K)

Feuille : *Communiqués des émetteurs étrangers (6-K)* (P3 · Fiche ticker ›
Résultats & Calendrier · source edgartools SixK · note : « Équivalent du 8-K
pour RIO »).

Protocole écrit et poussé **avant** la lecture du panel (2026-11-24, pilote
local, réveil de 03:15 UTC). Aucun 6-K, aucune description de document et
aucune page d'index n'a été ouvert pour l'écrire : ce qui suit vient du code
déjà livré et des mesures 13-0.

## 0. Ce qui est déjà servi, relevé dans le code avant la mesure

- `ticker_filings` sert l'index des dépôts, 6-K compris (52 pour RIO à 13-0),
  avec forme, date et numéro d'accès. **Aucun sujet** : un 6-K n'a pas de
  colonne `items` (0 sur 52 chez RIO, `docs/phase0/resultats-documents.md`
  C3), donc rien ne dit ce qu'il annonce.
- `earnings_documents` sert pour un étranger `reports: []` avec
  `results_document_not_identifiable_in_index` : il ne prend jamais un 6-K au
  hasard.
- `filing_alerts` ne lit pas `primaryDocDescription` : sur les avenants
  `10-K/A`, elle répète la forme (`tests/test_filing_alerts.py`). **Sur un 6-K,
  elle n'a jamais été mesurée.**

La question : **sur les émetteurs étrangers suivis, peut-on dire de chaque 6-K
ce qu'il annonce, avec les seuls mots que l'émetteur a écrits dans l'index ou
dans ses documents, sans interpréter, et à quel coût de lecture ?**

## 1. Panel (10 émetteurs)

- Étrangers suivis : `RIO`, `NVO`, `TTAM`, `VOXR`.
- Témoins, gros déposants de 6-K de places et de langues différentes :
  `BHP`, `TM`, `ASML`, `SHEL`, `TSM`, `SAP`.

Fenêtre : les 6-K et 6-K/A déposés dans les **365 jours** avant la lecture.

## 2. Ce qui est figé (`docs/phase0/communiques-6k-brut.json`)

Par émetteur : le CIK, une lecture de `data.sec.gov/submissions/CIK….json`
(durée gardée), si `filings.recent` remonte jusqu'au début de la fenêtre
(`recent_covers_window`), et pour chaque 6-K de la fenêtre : forme, date,
numéro d'accès, `primaryDocument`, `primaryDocDescription`.

Puis, pour les **60 plus récents** 6-K de chaque émetteur (plafond fixé pour
tenir la lecture sous dix minutes ; le nombre écarté est figé) :

- la page d'index du dépôt (`…/<accession>-index.htm`) : durée de lecture, et
  chaque ligne du tableau des documents (`Seq`, `Description`, `Document`,
  `Type`, `Size`) telle que publiée ;
- le **document du sujet** : la première pièce de type `EX-99*`, sinon le
  document principal ; sa taille, sa balise `<title>` et ses 300 premiers
  caractères de texte nettoyé.

L'analyse (`docs/phase0/communiques-6k.json`) se refait sur le gel, sans réseau.

## 3. Ce que l'analyse appelle une description « parlante »

Une chaîne écrite par l'émetteur (description de l'index, description d'une
pièce, titre d'un document) est **parlante** si, une fois en majuscules et
débarrassée de la ponctuation, il lui reste **au moins deux mots d'au moins
trois lettres** hors de cette liste, fixée maintenant :
`FORM`, `EXHIBIT`, `DOCUMENT`, `COVER`, `PAGE`, `PRESS`, `RELEASE`, `NEWS`,
`ANNOUNCEMENT`, `THE`, `AND`, `FOR`, `FILE`, `HTML`, `HTM`, `REPORT`,
`FOREIGN`, `PRIVATE`, `ISSUER`, `PURSUANT`, `RULE`, `UNDER`, `SECURITIES`,
`EXCHANGE`, `ACT`, `MONTH`, `COMMISSION`, `NUMBER`, `DATED`, et le nom
de la société (chacun de ses mots de trois lettres et plus, lu dans
`submissions.name`). Un mot qui contient un chiffre ne compte pas.

Un 6-K a un **sujet lu dans l'index** si sa `primaryDocDescription` ou la
description d'une de ses pièces est parlante ; un **sujet lu dans le
document** si le titre ou le début du document du sujet l'est.

Rien n'est classé : ni « résultats », ni « gouvernance », ni « important ».
Le sujet est servi tel qu'écrit, ou il ne l'est pas.

## 4. Critères, fixés avant la lecture

- **C1 — les suivis déposent.** Au moins **4** 6-K dans la fenêtre chez **3
  sur 4** étrangers suivis. Échec : la feuille ne sert qu'une poignée de
  dépôts, déjà dans `ticker_filings`, et se ferme.
- **C2 — un sujet sans ouvrir le document.** Part des 6-K lus (§2) dont le
  sujet est **lu dans l'index**, sur le panel : **passe à 80 %**. Rendue aussi
  par émetteur ; un émetteur sous 50 % est nommé. Échec : on regarde C2b.
- **C2a — l'index seul suffit-il ?** Part des 6-K de la fenêtre dont la seule
  `primaryDocDescription` est parlante. **Aucun seuil** : à 80 % et plus, une
  seule lecture (`submissions`, déjà cachée par `/filings`) sert le sujet de
  tous les 6-K ; en dessous, il faut une page d'index par dépôt (C3).
- **C2b — le document.** Part des 6-K lus dont le sujet est lu dans l'index
  **ou** dans le document. **Aucun seuil**, rendue pour décider s'il vaut la
  peine d'ouvrir un document quand l'index se tait.
- **C3 — le coût.** Médiane de lecture d'une page d'index, multipliée par le
  nombre de 6-K du plus gros déposant **suivi** sur la fenêtre : **≤ 10 s**,
  lecture dans la route en cache ; au-delà, un jeu reconstruit par semaine
  (planification, seuil `/health`, surveillant). Sans objet si C2a passe 80 %.
- **C4 — la taille.** Le bloc qu'une route ajouterait (par 6-K : date, forme,
  numéro d'accès, lien, sujet tronqué à 200 caractères) sur les 365 jours, JSON
  compact : **< 30 000 octets** chez le plus gros déposant **suivi**. Échec :
  un paramètre de nombre avec un défaut, mesuré sur le témoin le plus lourd.
- **C5 — sans critère, pour 13-0.** Par étranger suivi, les sujets des 6-K
  (lus dans l'index) recopiés tels quels, pour que le réveil suivant juge si
  un communiqué de résultats se reconnaît **par ses propres mots** — la
  question que 13-0 C3 avait laissée fermée. Aucun verdict ici.

## 5. Ce qui sort de la mesure

*Écrit après la lecture, sous ce protocole, sans le retoucher.*
