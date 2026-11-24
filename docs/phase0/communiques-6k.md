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

*Écrit après la lecture, sous ce protocole, sans le retoucher.* Lu le
2026-11-24 à 03:22 UTC depuis le pilote (`--fetch`, code 0, 10/10 émetteurs,
fenêtre depuis le 2025-11-24), `python -m scripts.measure_communiques_6k`
pour rejouer l'analyse.

**Deux défauts de comptage trouvés avant de conclure**, et tous deux
gonflaient le résultat :

| défaut | ce qu'il rendait | traitement |
|---|---|---|
| chaque page d'index finit par une ligne sans `Seq`, « Complete submission text file », **écrite par EDGAR**, pas par l'émetteur | C2 à **303/303** à elle seule | écartée par l'analyse (le §3 ne compte que les mots de l'émetteur), le gel la garde ; épinglé par un test |
| le « début du document » commence par l'**enveloppe** de la SEC (type, rang, nom de fichier, description : « EX-99.1 2 ex1prodresults.htm EX-99.1 Document ») puis, sans pièce 99, par la **page de garde** (« UNITED STATES … Washington, D.C. 20549 ») | C2b à **303/303**, NVO compris, dont le sujet n'est pas dans le gel | **C2b tel qu'écrit ne conclut pas** ; il est refait à la main ci-dessous |

| critère | mesuré | verdict |
|---|---|---|
| C1 — les suivis déposent | **4/4** : RIO 25, NVO 74, TTAM 14, VOXR 27 | passe |
| C2 — sujet lu dans l'index | **33/303** (10,9 %) : TM 26/27, VOXR 7/23, **les huit autres 0** | **échoue** ; sous 50 % : tous sauf TM |
| C2a — `primaryDocDescription` seule | **0/324** : elle vaut toujours « 6-K », « FORM 6-K » ou « REPORT OF FOREIGN PRIVATE ISSUER » | une lecture ne suffit pas |
| C2b — index ou document | 303/303 au compteur, **faux** (défaut 2) ; refait à la main sur les suivis : RIO 25/25, TTAM 14/14, VOXR 23/23 (7 par l'index, 16 par la pièce 99.1), **NVO 0/60** | non conclu par la règle ; voir plus bas |
| C3 — coût | page d'index **0,298 s** en médiane × 74 6-K de NVO = **22,05 s** (la lecture du document n'est pas chronométrée à part et s'y ajoute) | **au-delà de 10 s : jeu reconstruit par semaine** |
| C4 — taille sur 365 jours | **14 801 o** (NVO, sujet `null` partout) ; même NVO en tête du panel, SHEL 10 855 o | passe |

Lectures en erreur, figées : sept pages d'index en **404** (VOXR 4, SHEL 3),
hors des dénominateurs « lus ». La balise `<title>` ne porte le sujet que chez
TM (26/27) et TSM (4/55) : ailleurs elle vaut « Document », le nom du fichier
ou rien.

**Ce que dit la relecture à la main (C5).** Le sujet existe, écrit par
l'émetteur, mais **dans le texte de la pièce et pas dans l'index** :

- RIO : première ligne de la pièce 99.1 après « Notice to LSE » ou « Notice
  to ASX/LSE » — « Rio Tinto releases third quarter 2026 production
  results », « Total Voting Rights » (un 6-K par mois sur 25) ;
- TTAM : première ligne après « Exhibit 99.1 » — « Titan America Announces
  … », « Titan America Declares Fourth-Quarter … » ;
- VOXR : titres d'index quand il n'y a pas de communiqué (« UNAUDITED
  CONDENSED INTERIM CONSOLIDATED FINANCIAL STATEMENTS », « NOTICE OF ANNUAL
  GENERAL MEETING »), première ligne de la pièce 99.1 sinon ;
- **NVO : aucune pièce 99** (0 sur 60). Le 6-K est un seul document dont les
  300 premiers caractères sont la page de garde ; le sujet est plus loin et
  **n'est pas dans le gel**. BHP (0 pièce 99 sur 34) et SHEL (11 sur 51) ont
  la même forme.

**Conclusion pour la suite.** La feuille ne se sert pas sur l'index : sur
trois émetteurs suivis sur quatre, le sujet se lit dans la première ligne de
la pièce 99.1, une fois retirées l'enveloppe et la mention « Exhibit 99.1 » ;
chez NVO, le plus gros déposant suivi et une position du portefeuille, il
n'est pas encore localisé. Et la lecture coûte une page d'index et un
document par 6-K (plus de 22 s chez NVO) : ce sera un jeu reconstruit par
semaine, pas une lecture dans la route.

- **R45-0b (mesure)** : une règle d'extraction écrite d'avance — retirer
  l'enveloppe, la mention de la pièce, les « Notice to … », prendre la
  première phrase de 200 caractères au plus ; pour un 6-K sans pièce 99,
  lire **après** la page de garde (après « Form 20-F … Form 40-F » et la case
  à cocher) — rejouée sur les quatre suivis et les témoins, avec un seuil
  fixé avant, un contrôle à la main de la phrase rendue contre le document,
  et la durée de lecture du document chronométrée à part.
- **R45-1** (après R45-0b) : le jeu (tables, job hebdomadaire, seuil
  `/health`, surveillant) puis la route ; **R45-2** l'affichage dans
  Résultats & Calendrier. Rien n'est classé : ni « résultats », ni
  « gouvernance ».

## 6. R45-0b — la règle d'extraction du sujet, écrite avant la relecture

Écrite et poussée le 2026-11-24 (pilote local, réveil de 03:57 UTC) **avant**
la lecture du nouveau gel. Seuls les 300 premiers caractères du gel de R45-0
ont servi à l'écrire (ceux cités au §5).

**Ce qui est lu** (`python -m scripts.measure_communiques_6k_sujet --fetch`) :
pour chaque 6-K **lu** à R45-0 (page d'index figée), le document du sujet
désigné par le §2 (première pièce `EX-99*`, sinon le document principal),
retrouvé par son nom dans le tableau des documents figé. Tous les 6-K lus des
quatre suivis ; les **20 plus récents** de chaque témoin. Par document : sa
taille, sa **durée de lecture chronométrée seule** (sans la page d'index), et
ses **150 premières lignes de texte** (texte découpé aux blocs HTML, espaces
réduits, lignes vides retirées, chaque ligne coupée à 300 caractères), figées
dans `docs/phase0/communiques-6k-sujet-brut.json`. L'analyse se rejoue sans
réseau.

**La règle**, appliquée ligne à ligne, dans cet ordre :

1. **L'enveloppe.** Retirer en tête les lignes égales au type du document
   (`EX-99.1`, `6-K`…), à un nombre seul, au nom du fichier, ou à la
   description de ce document dans l'index.
2. **La page de garde**, seulement quand le document du sujet est le document
   principal (pas de pièce 99) : couper après la **dernière** ligne qui
   contient « Form 40-F » parmi les 80 premières ; puis passer les lignes qui
   commencent par « Indicate by check mark », qui contiennent « Rule
   101(b) » ou « Form 20-F », ou qui valent « Yes » / « No » suivis ou non
   d'une case. Sans ligne « Form 40-F », rien n'est coupé.
3. **Les mentions.** Passer les lignes qui ne sont qu'une mention de pièce
   (`Exhibit 99.1`, `EX-99.1`, `EXHIBIT 99`), un « Notice to … » de moins de
   30 caractères, « [Reference Translation] » ; et retirer une mention de pièce
   placée en tête d'une ligne qui continue.
4. **La première ligne parlante** au sens du §3 (deux mots d'au moins trois
   lettres hors liste et hors nom de la société) est le sujet. Coupé à la
   première fin de phrase (`. ` suivi d'une majuscule), puis à
   **200 caractères** au plus sur une fin de mot ; une coupe à 200 est
   comptée (`truncated`).
5. Aucune ligne parlante dans les 150 lignes : sujet `null`, jamais un défaut.

Rien n'est classé, rien n'est traduit, rien n'est réécrit : le sujet est une
ligne de l'émetteur, raccourcie.

**Critères, fixés avant la lecture :**

- **D1 — la règle rend un sujet.** Part des documents lus où le sujet n'est
  pas `null` : **≥ 80 % chez 3 suivis sur 4**, rendue par émetteur ; un
  suivi sous 80 % est nommé.
- **D2 — le sujet rendu est le bon.** Contrôle à la main, sur le gel, des
  **3 plus récents** 6-K de **chaque** émetteur du panel (30 au plus) : la
  phrase rendue est-elle le titre ou la première phrase que l'émetteur a
  donnée à son communiqué (et non une date, une adresse, un avertissement, une
  formule de la page de garde ou une ligne de tableau) ? **Passe à 90 %**
  (27 sur 30). Chaque cas jugé est écrit avec la phrase rendue et la ligne
  attendue. Un `null` compte faux.
- **D3 — le coût du document**, sans seuil : médiane de lecture d'un
  document, et coût par semaine du plus gros déposant suivi (6-K de la
  fenêtre × (médiane d'index de R45-0 + médiane de document)). Rendu pour
  dimensionner le job de R45-1, qui est déjà hebdomadaire (R45-0 C3).
- **D4 — la coupe**, sans seuil : nombre de sujets coupés à 200 caractères.

**Ce que décide le résultat.** D1 et D2 passent : R45-1 sert le sujet par
cette règle, telle quelle. D2 échoue : la règle ne se sert pas ; les cas faux
disent si une étape de plus (écrite d'avance dans une R45-0c) les reprend, ou
si le sujet reste `null` et R45-1 ne sert que la date, la forme et le lien.
D1 échoue chez NVO seul : R45-1 sert le sujet quand il est trouvé et `null`
chez NVO, dit par une raison.

## 7. Ce qui sort de R45-0b

*Écrit après la lecture, sous le §6, sans le retoucher.* Lu le 2026-11-24 à
04:01 UTC depuis le pilote (`--fetch`, code 0, 216 documents, 0 erreur, 1 min
51 s), `python -m scripts.measure_communiques_6k_sujet` pour rejouer.

| critère | mesuré | verdict |
|---|---|---|
| D1 — la règle rend un sujet | RIO 25/25, NVO 60/60, TTAM 14/14, VOXR 22/23 ; témoins 94/94 | passe (4/4), **mais ne dit rien** : la règle rend presque toujours une ligne, juste ou non |
| D2 — le sujet rendu est le bon | **13/30** justes ; 5 partiels (titre sur deux lignes, ou titre suivi du chapeau) ; 12 faux | **échoue** (27 exigés) ; partiels comptés justes : 18/30, échoue aussi |
| D3 — le coût du document | médiane **0,189 s**, pire 1,277 s ; NVO 74 × (0,298 + 0,189) = **36 s** par passage | le job hebdomadaire de R45-1 tient |
| D4 — la coupe à 200 | 13 sujets coupés, **dont 11 chez RIO** | voir défaut b |

**D2, cas par cas** (phrase rendue → ligne attendue ; ✓ juste, ≈ partiel, ✗ faux) :

| titre | date | rendu | attendu | |
|---|---|---|---|---|
| RIO | 11-02 | Total Voting Rights and Issued Capital | idem | ✓ |
| RIO | 10-14 | « Rio Tinto releases third quarter 2026 production results 14 October 2026 Strong operational… » (coupé à 200) | le titre seul | ≈ |
| RIO | 10-01 | « Notice to LSE Total Voting Rights … 1 September 2026 In accordance with… » | Total Voting Rights and Issued Capital | ✗ |
| NVO | 11-23, 11-16, 11-09 | Novo Nordisk A/S – Share repurchase programme | idem | ✓ ✓ ✓ |
| TTAM | 11-04 | Titan America Announces Third Quarter 2026 Results | idem | ✓ |
| TTAM | 10-29 | Titan America Declares Fourth-Quarter 2026 Distribution of Issue Premium Payment | idem | ✓ |
| TTAM | 08-12 | Section B – Copy to be published in the Annexes to the Belgian Official Gazette | l'objet de l'acte (en-tête de formulaire rendu) | ✗ |
| VOXR | 11-12 | CONDENSED INTERIM CONSOLIDATED FINANCIAL STATEMENTS | + « FOR THE THREE AND NINE MONTHS ENDED SEPTEMBER 30, 2026 » | ≈ |
| VOXR | 11-04 | Vox Royalty Provides Update | + « & Timeline for Assets Entering Production » | ≈ |
| VOXR | 10-01 | Vox Royalty Expands Revolving Credit Facility Up to $150 Million | + « and Strengthens Leadership Team » | ≈ |
| BHP | 11-23, 11-12, 11-12 | « If "Yes" is marked, indicate below the file number… » | Exchange release / Appendix 3Y / … | ✗ ✗ ✗ |
| TM | 11-05 | TMC Announces Changes to Organizational Structure and Executive | + « and Senior Professional/Senior Management Employee Positions » | ≈ |
| TM | 11-04, 10-05 | Company name: | NOTICE CONCERNING THE STATUS OF THE REPURCHASE OF SHARES | ✗ ✗ |
| ASML | 10-14, 07-15, 04-23 | ASML reports €11.7 billion… / €9.3 billion… / ASML discloses 2026 AGM results | idem | ✓ ✓ ✓ |
| SHEL | 11-16, 11-02, 11-02 | DIRECTOR DECLARATION / Transaction in Own Shares / Director/PDMR Shareholding | idem | ✓ ✓ ✓ |
| TSM | 11-13 | 2026 Q3Consolidated Report- Document Template(ENG) - PRD (For SEC) | nom de gabarit, pas un titre | ✗ |
| TSM | 11-12, 11-10 | « Pursuant to the requirements of the Securities Exchange Act of 1934… » | la signature : le communiqué est dans une autre pièce | ✗ ✗ |
| SAP | 10-26 | Current cloud backlog of €24.1 billion, up 28% | Quarterly Statement Q3 2026 | ✗ |
| SAP | 07-28 | Quarterly Statement Q2 2026 | idem | ✓ |
| SAP | 05-08 | Annual General | Annual General Meeting on 05/05/2026 | ✗ |

Sur les **quatre suivis** seuls : 6/12 justes, 10/12 en comptant les partiels.

**Les cinq défauts, tous absents des 300 caractères qui ont servi à écrire la règle :**

- **a. Un titre sur plusieurs lignes** (VOXR, TM, SAP, et NVO : « Nordisk A/S –
  Share repurchase programme » 12 fois, « Novo » seul sur la ligne d'avant) :
  la règle n'en prend que la première ligne.
- **b. Titre, date et chapeau dans un même bloc** (RIO, 11 coupes à 200 sur
  25) : sans point après le titre, la « première phrase » court jusqu'à la
  coupe. Et le « Notice to ASX/LSE » de tête n'est retiré que seul sur sa
  ligne (étape 3, moins de 30 caractères).
- **c. Des pages de garde plus longues** que la règle ne connaît (BHP et NVO :
  « If "Yes" is marked… 12g3-2(b) » ; TSM : la page de garde suivie de la
  seule signature, le communiqué étant une pièce d'un autre type).
- **d. L'enveloppe qui mange le titre** (TM) : le titre est identique à la
  description de l'index, l'étape 1 le retire comme enveloppe.
- **e. Des en-têtes de formulaire ou de gabarit** (TTAM, acte belge ; TSM,
  nom de gabarit) pris pour un titre.

**Conclusion.** D2 échoue : **la règle ne se sert pas telle quelle**, et D1
ne prouve rien (une ligne est presque toujours rendue). Les défauts a à d sont
de forme et se reprennent par des étapes écrites ; e touche des émetteurs dont
aucun n'est suivi sauf TTAM (1 dépôt sur 14). D'où **R45-0c** : une règle
amendée (a : joindre les lignes de titre qui suivent ; b : couper avant la
première date ; c : les formules « If "Yes" » et « SIGNATURES » ; d :
l'enveloppe n'est retirée qu'une fois, dans l'ordre type, rang, fichier,
description), **écrite et poussée avant**, et jugée sur un **autre
échantillon** — les rangs 4 à 6 de chaque émetteur — pour ne pas juger la règle
sur les cas qui l'ont dictée. Même seuil, 27 sur 30. Si R45-0c échoue encore,
R45-1 sert date, forme et lien, et le sujet `null` avec sa raison.

## 8. R45-0c — la règle amendée, écrite avant d'être jugée

Écrite et poussée le 2026-11-24 (pilote local, réveil de 04:19 UTC) **avant**
d'appliquer la règle et avant de lire les rangs 4 à 6 du gel. Seuls les cas du
§7 (rangs 1 à 3) ont servi à l'écrire. **Aucune lecture réseau** : la règle se
rejoue sur `communiques-6k-sujet-brut.json` tel que figé à R45-0b
(`python -m scripts.measure_communiques_6k_sujet --rule c`).

**La règle amendée**, appliquée dans cet ordre (ce qui n'est pas dit reste
comme au §6) :

1. **L'enveloppe, une seule fois (défaut d).** En tête, consommer **au plus
   une** ligne de chaque sorte, **dans cet ordre** et chacune facultative : le
   type du document (`EX-99.1`, `6-K`…), un nombre seul (le rang), le nom du
   fichier, puis la description de l'index — **celle-ci seulement si l'une des
   trois précédentes a été consommée** (sinon c'est un titre qui ressemble à la
   description, pas une enveloppe). L'étape s'arrête à la première ligne qui
   n'est pas la sorte attendue.
2. **La page de garde** : comme au §6 (coupe après la dernière « Form 40-F »
   des 80 premières lignes, sans pièce 99 seulement).
3. **Les formules qu'on passe partout (défaut c)**, en plus de celles du §6 :
   une ligne qui commence par `If "Yes" is marked` (guillemets droits ou
   typographiques) ou qui contient `12g3-2(b)`. Et **un arrêt** : une ligne qui
   vaut `SIGNATURE` ou `SIGNATURES`, ou qui commence par `Pursuant to the
   requirements of the Securities Exchange Act`, arrête la recherche — sujet
   `null`, raison `signature_reached` (le communiqué est dans une autre pièce,
   que ce gel ne porte pas).
4. **Les mentions** : comme au §6, plus le préfixe `Notice to <SIGLE>` en tête
   d'une ligne qui continue (sigle de 2 à 5 majuscules, éventuellement
   `ASX/LSE`), retiré comme une mention de pièce (défaut b).
5. **La première ligne parlante** (§3, inchangé) est le début du sujet.
6. **Les lignes de titre jointes (défaut a).** Vers l'arrière : si la ligne
   retenue immédiatement avant, non passée aux étapes 1 à 4, n'est faite que
   de mots du nom de la société (« Novo »), elle est jointe devant. Vers
   l'avant, au plus deux fois : tant que la ligne retenue ne finit pas par
   `.`, `!`, `?` ou `:`, la ligne suivante est jointe si elle commence par une
   minuscule, par `&`, ou par l'un des mots `and`, `or`, `of`, `for`, `to`,
   `in`, `on`, `with`, `at`, `by`, `from` (casse indifférente). Jointure par
   une espace.
7. **La coupe avant la première date (défaut b).** Une date au format
   « 14 October 2026 » ou « October 14, 2026 » (mois en toutes lettres, en
   anglais) **suivie d'autre texte** : le sujet est coupé juste avant, et la
   ponctuation pendante (` ,;:-–—`) retirée. Une date en fin de sujet reste
   (« … Meeting on 5 May 2026 ») ; une date en chiffres n'est jamais coupée.
   Si la coupe laisse moins de deux mots parlants, elle est annulée.
8. Puis, comme au §6 : première fin de phrase, 200 caractères au plus sur une
   fin de mot (`truncated`).
9. Aucune ligne parlante dans les 150 lignes : `null`, raison
   `no_telling_line`.

Le défaut e (en-têtes de formulaire belges de TTAM, nom de gabarit de TSM)
**n'est pas repris** : aucune règle de forme ne le sépare d'un titre sans
liste d'émetteurs, et une liste par émetteur ne se généralise pas. Il comptera
faux s'il retombe dans l'échantillon.

**Critères, fixés avant :**

- **D2c — le sujet rendu est le bon, sur un autre échantillon.** Contrôle à la
  main, sur le gel, des **rangs 4, 5 et 6** (dans l'ordre du gel, le plus
  récent en tête) de chaque émetteur du panel : 30 cas, tous les émetteurs ont
  au moins 7 documents lus. Même jugement qu'au §6 (titre ou première phrase
  donnés par l'émetteur ; ni date, ni adresse, ni formule, ni ligne de
  tableau). **Un partiel compte faux, un `null` compte faux. Passe à 27 sur
  30.** Chaque cas est écrit avec la phrase rendue et la ligne attendue.
- **D2r — les rangs 1 à 3 rejoués**, sans seuil : rendus pour voir ce que les
  amendements reprennent, mais ce n'est **pas** une preuve (ils les ont
  dictés).
- **D1c, D4c** : part des sujets non `null` par émetteur, et nombre de coupes à
  200, rendus sans seuil ; les `null` sont comptés par raison.

**Ce que décide le résultat.** D2c passe : R45-1 sert le sujet par cette
règle, telle quelle, sans retouche entre la mesure et le code. D2c échoue :
**on n'amende plus** (une troisième règle se jugerait sur un échantillon déjà
vu) — R45-1 sert la date, la forme et le lien du 6-K, et le sujet reste `null`
avec la raison `subject_not_extracted`.

## 9. Ce qui sort de R45-0c

*Écrit après la relecture, sous le §8, sans le retoucher.* Rejoué le
2026-11-24 vers 04:40 UTC sur le gel de R45-0b, sans réseau
(`python -m scripts.measure_communiques_6k_sujet --rule c`, code 0),
résultat dans `docs/phase0/communiques-6k-sujet-c.json`. Une lecture du §8
précisée en codant : `SIGNATURE(S)` est reconnu sans égard à la casse.

| critère | mesuré | verdict |
|---|---|---|
| D2c — le bon sujet, rangs 4 à 6 | **17/30** justes ; 6 partiels comptés faux ; 7 faux (dont 2 `null`) | **échoue** (27 exigés) ; même partiels comptés justes : 23/30, échoue |
| D2r — rangs 1 à 3 rejoués (pas une preuve) | les quatre suivis à 11/12 (TTAM du 08-12, en-tête de formulaire belge, reste faux) ; TSM 2 `null` | sans seuil |
| D1c — sujet non `null` | 9 émetteurs sur 10 à 95 % ou plus ; **TSM 4/20** (16 `signature_reached`) ; VOXR 22/23 (`no_telling_line`) | sans seuil |
| D4c — coupes à 200 | **5** (13 à R45-0b, dont 11 chez RIO) | la coupe avant la date a joué |

**D2c, cas par cas** (rendu → attendu ; ✓ juste, ≈ partiel compté faux, ✗ faux) :

| titre | rang | date | rendu | attendu | |
|---|---|---|---|---|---|
| RIO | 4 | 09-01 | Issue of Shares | idem | ✓ |
| RIO | 5 | 08-03 | Total Voting Rights and Issued Capital | idem (préfixe « Notice to LSE » et date coupés) | ✓ |
| RIO | 6 | 07-29 | Unaudited Condensed Consolidated Interim Financial Report for the six months ended 30 June 2026 | idem (ligne jointe par « for ») | ✓ |
| NVO | 4 | 11-05 | in Novo Nordisk shares by board members, executives and associated persons | « Trading in Novo Nordisk shares… » : « Trading », seul sur sa ligne, n'est ni parlant ni du nom de la société | ≈ |
| NVO | 5 | 11-04 | Investor Relations | l'adresse de l'émetteur, pas le titre du communiqué du 3ᵉ trimestre | ✗ |
| NVO | 6 | 11-03 | Novo Nordisk A/S – Share repurchase programme | idem | ✓ |
| TTAM | 4, 5, 6 | 07-28, 07-28, 05-05 | Titan America Announces Second Quarter 2026 Results / Declares Third-Quarter 2026 Distribution… / Announces First Quarter 2026 Results | idem | ✓ ✓ ✓ |
| VOXR | 4 | 09-28 | Vox to Acquire Silver Royalty over the | + « Sorby Hills Project in Australia » | ≈ |
| VOXR | 5 | 09-14 | Vox Royalty Completes Acquisitions of White Dam, | + « Kalman and Sylvania Australian Gold & Copper Royalties » | ≈ |
| VOXR | 6 | 09-02 | Vox Royalty Enters into Binding Agreement to | + « Acquire the White Dam Gold Royalty in Australia » | ≈ |
| BHP | 4 | 10-22 | BHP Annual General Meeting 2026 results | idem | ✓ |
| BHP | 5 | 10-22 | BHP Annual General Meeting 2026 addresses | idem | ✓ |
| BHP | 6 | 10-21 | Operational review for the quarter ended 30 September 2026 | idem | ✓ |
| TM | 4, 5 | 09-03, 08-07 | NOTICE CONCERNING THE STATUS OF THE REPURCHASE OF SHARES / … DETERMINATION OF DISPOSAL PRICE | idem (l'enveloppe ne mange plus le titre) | ✓ ✓ |
| TM | 6 | 08-07 | This Amendment to Form 6-K (the | la première phrase d'un 6-K/A, coupée à la parenthèse sur une ligne | ✗ |
| ASML | 4 | 04-15 | ASML reports €8.8 billion total net sales and €2.8 billion net income in Q1 2026 | idem | ✓ |
| ASML | 5 | 03-11 | pressrelease_asmlpublish | « ASML publishes agenda Annual General Meeting 2026 » : un nom de fichier sans extension, hors de l'enveloppe | ✗ |
| ASML | 6 | 02-25 | ASML is a leading innovator in the global semiconductor ecosystem. | le rapport annuel 2025 : la phrase rendue n'en dit pas le sujet | ✗ |
| SHEL | 4 | 10-29 | Three and nine month periods ended September 30, 2026 | « Unaudited Condensed Interim Financial Report » (la ligne suivante) | ≈ |
| SHEL | 5 | 10-29 | Shell plc Third Quarter 2026 Interim Dividend | idem | ✓ |
| SHEL | 6 | 10-13 | Director/PDMR Shareholding | idem | ✓ |
| TSM | 4, 5 | 11-10, 10-22 | `null` (`signature_reached`) | le communiqué est dans une autre pièce | ✗ ✗ |
| TSM | 6 | 10-15 | TSMC Reports Third Quarter EPS of NT$29.43 | idem | ✓ |
| SAP | 4 | 04-28 | Quarterly Statement Q1 2026 | idem | ✓ |
| SAP | 5 | 04-21 | to the Annual General Meeting of Shareholders 2026 | « Invitation to the Annual General Meeting… » : « Invitation » seul sur sa ligne | ≈ |
| SAP | 6 | 03-06 | About This Report | « Integrated Report 2025 » (deux lignes d'un mot chacune avant) | ✗ |

Sur les **quatre suivis** : 7/12 justes, 11/12 en comptant les partiels.

**Ce que l'autre échantillon a montré, que les rangs 1 à 3 cachaient :**

- **Un titre coupé se lit à la fin de la ligne d'avant, pas au début de la
  suivante** : VOXR 3 fois (« over the », « White Dam, », « Agreement to »),
  et la suite commence par une majuscule. La règle du §8 regardait le début de
  la ligne suivante — juste sur les rangs 1 à 3, faux ici.
- **Le premier mot d'un titre, seul sur sa ligne** (« Trading », « Invitation »,
  « Integrated / Report 2025 ») : ni parlant au sens du §3, ni du nom de la
  société, donc perdu.
- **Le titre est la deuxième ligne parlante** (SHEL, NVO : la période ou
  l'adresse vient avant le titre).
- **TSM dépose son communiqué dans une pièce d'un autre type** : 16 de ses 20
  documents lus s'arrêtent à la signature. L'arrêt rend un `null` honnête au
  lieu d'une formule, mais pas le sujet.

**Conclusion.** D2c échoue, à 17 sur 30 contre 13 sur 30 au §7 : les
amendements reprennent les défauts qu'ils visaient (RIO, BHP, TM, la coupe
avant la date) et l'autre échantillon en montre d'autres, de même nature —
**une règle de forme sur le texte brut ne retrouve pas un titre qu'aucune
balise ne désigne**. Comme décidé d'avance au §8, **on n'amende plus** :
R45-1 sert, pour chaque 6-K, la date, la forme, le lien et les descriptions
de pièces telles que l'index les publie, et le **sujet `null`** avec la
raison `subject_not_extracted`. Le jeu reste hebdomadaire (R45-0 C3) ; la
lecture du document (D3 : 36 s par passage chez NVO) n'est plus nécessaire.

## 10. R45-1a — deux faits relevés en construisant le jeu

Mesurés le 2026-11-24 depuis le pilote, sur la vraie SEC, avant d'écrire le job.

- **Un 404 de page d'index n'est pas une absence publiée.** Les 7 pages en
  404 du gel (VOXR 4, SHEL 3, lues à 03:22 UTC) rendaient toutes **200** à
  vers 04:40 UTC le même jour. Le job relit donc une fois toute erreur, puis
  laisse le titre en échec (ses lignes d'avant restent, son âge monte) ; il
  n'écrit jamais un 6-K « sans document ». Rejoué quelques minutes après :
  VOXR 27 sur 27.
- **Les images noient le tableau des documents.** RIO : 2 006 lignes
  `GRAPHIC` sur 2 206 (165 sur 179 dans le seul 6-K du 2026-11-02), toutes
  décrites « GRAPHIC ». Listées, l'année de RIO pèse **193 828 o**, au-delà du
  seuil C4 (30 000 o) ; comptées et non listées, **17 888 o**. Le jeu garde
  chaque autre ligne telle que publiée et le seul nombre d'images.

Le job rejoué sur la vraie SEC dans une base jetable : RIO 25, NVO 74, TTAM
14, VOXR 27 6-K (identique à C1), 0 échec ; premier passage 27 s, passage
suivant 0,8 s (aucune page relue) ; NVO 5 897 o, VOXR 6 347 o, TTAM 2 633 o.
