# R63-0 — Documents du FOMC (Federal Reserve) : Phase 0

Feuille : P3 · Actualités, « Documents du FOMC » (communiqués et minutes),
source Federal Reserve. Rejouable : `python -m scripts.measure_fomc_documents`
(relit le gel) ; `--freeze` relit le site de la Fed et réécrit le gel.

**Ce document est écrit et poussé AVANT toute lecture de valeur.** Les critères
ci-dessous ne bougent plus après ce commit ; un écart se dit au §5, jamais en
réécrivant le §3.

## 1. La question

Rien n'est servi aujourd'hui sur les réunions du FOMC. Le calendrier macro
(`macro_calendar`) les écarte exprès : la release FRED « FOMC Press Release »
apparaît chaque jour et ne dit rien des réunions (`app/services/macro_extended.py`).
La Fed publie pourtant, sur une seule page, chaque réunion de l'année en cours et
des cinq précédentes, avec le lien de son communiqué, de ses minutes (et leur
date de publication), de la conférence de presse et des projections. Avant
d'écrire une route, il faut savoir :

1. si cette page se lit **à la requête** (client caché) ou s'il faut un jeu
   reconstruit avec cron, seuil `/health` et `cron-watchdog` ;
2. si sa structure se lit **sans trou** : chaque réunion tenue a-t-elle son
   communiqué et ses minutes, avec des dates cohérentes ;
3. si elle est **à jour** : le flux RSS « Monetary Policy » de la Fed porte-t-il
   un communiqué ou des minutes que la page n'a pas encore ;
4. si le **texte** d'un communiqué et de minutes s'extrait proprement, et ce
   qu'il pèse au format servi.

Ce qui est hors du lot, quoi qu'il arrive : aucune lecture du « ton » d'un
communiqué (faucon, colombe, score de sentiment). On sert des documents datés,
avec leur lien ; leur lecture est celle de Daoudi.

## 2. Ce qui est figé avant la lecture

**Conditions d'utilisation**, relues avant ce commit (page
`https://www.federalreserve.gov/disclaimer.htm`, déposée dans
`docs/sources/federalreserve-conditions-2026-11-18.md`) : « Unless otherwise
indicated, information on Board's website is in the public domain and may be
copied and distributed without permission. » Rien à arbitrer.

**Lectures** (J = jour de la lecture, UTC) :

- **E1** — la page `https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm`,
  trois essais (latence) ; le gel garde le HTML du dernier.
- **E2** — le flux `https://www.federalreserve.gov/feeds/press_monetary.xml`,
  trois essais ; le gel garde le XML du dernier.
- **E3** — pour chaque réunion d'E1 qui porte un lien de communiqué HTML, la
  page du communiqué ; pour chaque réunion qui porte un lien de minutes HTML, la
  page des minutes. Un essai par document, une demi-seconde entre deux lectures.
  Le gel garde, par document : statut, latence, octets bruts, et le texte extrait.

**Règles de lecture d'E1, fixées d'avance** (lues sur la structure de la page,
aucune valeur relevée) :

- une année = un panneau titré `<h4>… AAAA FOMC Meetings</h4>` ;
- une réunion = un bloc `div.fomc-meeting` de ce panneau ; le mois se lit dans
  `.fomc-meeting__month`, les jours dans `.fomc-meeting__date` (texte brut
  gardé, `*` = réunion à projections) ; une réunion sur deux mois (« Apr/May »)
  prend le mois de son dernier jour ;
- **communiqué** : lien `/newsevents/pressreleases/monetaryAAAAMMJJa.htm` ;
  **minutes** : lien `/monetarypolicy/fomcminutesAAAAMMJJ.htm`, et la date de
  publication dans le texte « (Released Mois J, AAAA) » qui le suit ;
  **conférence de presse** : `/monetarypolicy/fomcpresconfAAAAMMJJ.htm` ;
  **projections** : `/monetarypolicy/fomcprojtablAAAAMMJJ.htm` ;
- une réunion est dite **tenue** si son dernier jour est antérieur à J, et
  **non programmée** si le texte du bloc porte « unscheduled » ou « notation
  vote » (insensible à la casse) ;
- **texte d'un document** (E3) : le contenu textuel de `div#article`, espaces
  normalisés.

## 3. Les critères

- **C1 — lecture à la requête** : E1 et E2 rendent 200 aux trois essais ;
  latence médiane d'E1 ≤ 2,0 s ; chaque document d'E3 rend 200, latence médiane
  ≤ 2,0 s. Échec sur la latence seule → jeu reconstruit, avec ses trois gardes.
- **C2 — complétude** : pour chacune des années pleines lues (2021 à 2025),
  au moins 8 réunions ; et **toutes** les réunions programmées tenues au moins
  28 jours avant J portent un lien de communiqué ET un lien de minutes avec sa
  date de publication (100 %, la page est la seule source).
- **C3 — dates cohérentes** : sur les réunions qui en portent, la date du lien de
  communiqué égale le dernier jour de la réunion pour ≥ 98 % d'entre elles ; la
  date du lien de minutes égale celle du communiqué pour ≥ 98 % ; la date de
  publication des minutes est postérieure au dernier jour de la réunion pour
  100 %. Un écart se sert tel que publié, jamais recalculé.
- **C4 — à jour** : chaque élément d'E2 dont le lien est un communiqué
  (`monetaryAAAAMMJJa.htm`) ou des minutes (`fomcminutesAAAAMMJJ.htm`) du FOMC
  se retrouve, au même lien, dans E1 (100 %). Sinon la page retarde sur le flux.
- **C5 — texte et taille** : `div#article` rend un texte non vide pour 100 %
  des documents d'E3 ; le texte d'un communiqué fait de 1 000 à 15 000
  caractères pour ≥ 95 % d'entre eux ; le bloc type de la liste (pour chaque
  réunion d'E1 : année, mois, jours, dernier jour, projections, programmée,
  tenue, les quatre liens et la date de publication des minutes) pèse ≤ 40 Ko
  en JSON compact (`separators=(",", ":")`). Le plus gros texte de minutes
  est comparé au plafond MCP de **204 800 octets** (descriptif ; il décide
  seulement si les minutes se servent en texte ou en lien).

**Décision fixée d'avance** :

- C1 à C5 tiennent → **R63-1** code une route à la requête (page du calendrier
  cachée quelques heures, documents cachés, aucune table) et un outil MCP en
  lecture : la liste des réunions avec leurs liens et dates, réunions à venir
  comprises, et le texte du communiqué d'une réunion ; les minutes en texte si
  leur plus gros texte tient sous 204 800 octets au format servi, sinon en lien
  seulement ;
- C1 tombe sur la latence seule → jeu reconstruit, cron, `/health`,
  `cron-watchdog` ;
- C2 ou C3 tombe → la page ne suffit pas seule : R63 se bloque avec la mesure
  (les trous nommés) ;
- C4 tombe → la page retarde sur le flux : R63-1 lit les deux et le dit, écart
  mesuré au §5.

Descriptif, sans critère : réunions par année, réunions non programmées,
réunions à projections, délai de publication des minutes (min, médiane, max),
longueur des communiqués et des minutes, réunions à venir et leur nombre.

## 4. Découpage

R63-0 (cette mesure), R63-1 (la route et l'outil MCP), R63-2 (l'affichage, page
Actualités ou Macro, tranché à R63-1 sur la forme servie).

## 5. Résultats

Lu le 2026-11-18 à 09:46 UTC depuis le poste de Daoudi (pilote local),
`httpx`, après le commit du protocole (`edff3c2`). Gel :
`docs/phase0/fomc-documents-gel.json` (230 Ko : HTML d'E1, XML d'E2, et pour
chacun des 94 documents d'E3 statut, latence, longueurs, empreinte et début du
texte). Sortie : `docs/phase0/fomc-documents.json`. Rejoué par
`tests/test_measure_fomc_documents.py`.

| critère | mesure | verdict |
|---|---|---|
| **C1** à la requête | E1 et E2 en 200 aux trois essais, médianes **0,052 s** et **0,034 s** ; les **94** documents d'E3 en 200, médiane **0,145 s**, max 0,187 s | tient |
| **C2** complétude | **8** réunions par an de 2021 à 2024, **9** en 2025 (dont un vote par écrit le 22 août, non programmé), 8 en 2026 et 8 en 2027 ; **46** réunions programmées tenues avant le 2026-10-21 : **46** portent communiqué, minutes et date de publication ; 0 date illisible | tient |
| **C3** dates | date du communiqué = dernier jour de la réunion **48/48** ; date des minutes = date du communiqué **46/46** ; publication des minutes après la réunion **46/46** | tient |
| **C4** à jour | 13 éléments du flux ont un lien de la forme fixée ; **9** sont absents de la page | **tombe à la lettre** |
| **C5** texte et taille | `div#article` non vide **94/94** ; communiqués de **1 039 à 4 124** caractères (médiane 2 453), 48/48 dans la fourchette ; bloc de la liste (57 réunions) **25 022 octets** en JSON compact | tient |

**C4, lu élément par élément (hors protocole).** La forme de lien que le §2 a
fixée pour un communiqué, `monetaryAAAAMMJJa.htm`, est celle de **tout**
communiqué de la politique monétaire de la Fed, pas des seuls communiqués du
FOMC. Les neuf éléments absents de la page sont :

- trois **annonces de publication des minutes** du FOMC (2026-07-08, 08-19,
  10-07) : le document des minutes lui-même est sur la page, et la date de
  publication qu'elle porte est **le jour même** de l'annonce, trois sur trois ;
- quatre **minutes du taux d'escompte** du Board (pas du FOMC) ;
- le **calendrier révisé 2027** (12 novembre) — dont les huit réunions sont
  déjà sur la page — et l'annonce des **groupes de travail** (9 juillet).

Les quatre communiqués du FOMC du flux (17 juin, 29 juillet, 16 septembre,
28 octobre) sont tous sur la page, au même lien. **Écart mesuré sur les
documents du FOMC : zéro.** La décision fixée pour C4 s'applique quand même,
telle qu'écrite : R63-1 lit la page **et** le flux, et le dit. Le flux y sert
de témoin de fraîcheur — un communiqué « Federal Reserve issues FOMC statement »
du flux absent de la page se sert depuis le flux, marqué comme tel — puisque
la page se lit avec un cache de quelques heures et qu'un jour de décision le
communiqué tombe à 14 h, heure de New York.

**Minutes en texte** : le plus gros texte de minutes pèse **89 932 octets** au
format servi (89 836 caractères), aucun au-dessus de 204 800 : les minutes
peuvent se servir en texte, une réunion par appel.

**Décision** (`decision` : `R63-1_reads_page_and_feed`) : R63-1 code une route à
la requête (page du calendrier et flux cachés, documents cachés, aucune table,
donc ni cron ni `/health`) et un outil MCP en lecture : la liste des réunions
avec leurs dates, liens et date de publication des minutes, réunions à venir
comprises ; le texte du communiqué et celui des minutes d'une réunion donnée ;
le flux en témoin de fraîcheur. Source citée à chaque réponse (« Board of
Governors of the Federal Reserve System »), et aucun encadrement d'une page de
la Fed côté front (`docs/sources/federalreserve-conditions-2026-11-18.md`).

**Descriptif.** 24 réunions à projections (`*`) sur 57. Délai de publication
des minutes : **19 à 21 jours**, médiane 21. Minutes de 35 961 à 89 836
caractères (médiane 50 317). Dernière réunion tenue : **2026-10-28** — ses
minutes, attendues le jour de la lecture (21 jours), n'étaient pas encore
publiées à 09:46 UTC. Neuf réunions à venir : le **2026-12-09** (à
projections), puis les huit de 2027 (calendrier « provisoire révisé » du
12 novembre). Le texte extrait commence par l'en-tête du communiqué (date,
titre, « For release at 2:00 p.m. EDT », « Share ») : R63-1 le servira tel
quel ou le coupera, à dire dans sa PR.

**Ce que la mesure ne dit pas** : les pages des années antérieures à 2021
(`fomc_historical.htm`, une page par année) ne sont pas lues ; leur structure
est différente et R63-1 s'en tient à la fenêtre de la page du calendrier.
