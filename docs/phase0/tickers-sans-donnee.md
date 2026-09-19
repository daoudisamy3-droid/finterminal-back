# Phase 0 — les tickers dont le CIK est absent de l'archive (mesures du 2026-09-19)

`CLAUDE.md` n'est pas versionné : les mesures de référence de ce chantier sont
ici. **Il n'y a pas de document de décision associé, et c'est volontaire** —
cette Phase 0 conclut qu'il n'y a presque rien à corriger sur la donnée, et
une seule chose à corriger sur la réponse. Elle est écrite pour qu'un lecteur
qui n'était pas là puisse trancher dans les deux sens.

Point de départ : `docs/phase0/cik-entite-vide.md` §7 laissait le cas A de côté
en une phrase — « le CIK n'est pas dans l'archive, l'appel companyfacts rend
404, et la sortie est un 404 nu ». 1 265 tickers, soit **12,1 %** de l'univers,
répondent « rien » sans dire pourquoi. Un 404 nu ne distingue pas « cette
société n'existe plus » de « notre archive a un trou » de « ce n'est pas une
action ordinaire ». Ce document dit laquelle des trois, et en quelles
proportions.

**La réponse courte, pour qui ne lit que l'en-tête :** ce n'est presque jamais
un trou d'archive (0 ticker sur 295 tirés au hasard est récupérable par
`companyfacts` en direct), ça ne coûte rien au portefeuille ni au screener
(0 ticker du cas A porte une capitalisation, donc aucun n'est filtrable), et le
seul défaut réellement grave trouvé en route n'est pas le 404 : **deux
endpoints sur six rendent un HTTP 500.**

---

## 0. Méthode, périmètre, et ce qui n'a rien coûté

- **Archive bulk locale**, déjà présente à la racine du dépôt :
  `companyfacts.zip`, **1 409 103 171 octets**, **20 378 entrées**, datée du
  **2026-09-18**. Aucun téléchargement : la partition des 10 438 tickers est
  faite hors réseau, comme `scripts/extract_xbrl_fixtures.py --archive`.
- **Table de tickers** : `company_tickers.json` du **2026-09-19**, **10 438**
  entrées, **8 031 CIK distincts**. **Un seul appel SEC** pour toute la passe 1.
- **Extraction** : `xbrl_facts.extract_fundamentals`, la fonction que
  `/fundamentals/long` sert réellement. Aucune logique de mesure parallèle —
  une partition calculée autrement mesurerait autre chose que l'endpoint.
- **Base de production en LECTURE SEULE**, et par les routes qui la servent.
  L'hôte `postgres.railway.internal` ne résout pas depuis le poste ; passer par
  `/api/v1/screener`, `/portfolio/watchlist` et `/portfolio/transactions` a un
  avantage qui n'était pas cherché : **on mesure ce que l'utilisateur atteint,
  pas ce que la table contient.**
- **Budget de débit** : tous les appels sortants de ce chantier passent par
  `SEC_LIMITER` (`app/services/edgar.py`), l'unique instance du process, à
  `SEC_RATE_LIMIT_PER_SEC = 6`. Le décompte complet est au §8.
- **Un appel par CIK, jamais par ticker.** 1 265 tickers se résolvent vers
  **996 CIK** : treize séries de préférentielles de Connecticut Light & Power
  partagent le CIK 23426, l'ADR et l'ordinaire d'un même émetteur étranger le
  partagent aussi. Interroger par ticker aurait payé 269 appels pour des
  réponses identiques.
- Les sorties complètes (une ligne par ticker) ont été écrites en fichiers
  UTF-8 puis interrogées ; la console Windows est en cp1252 et un `print` de
  `Zabka Group S.A./ADR` suffit à tuer un run de plusieurs minutes.

---

## 1. La partition, reproduite à l'identique

Les chiffres annoncés au lancement venaient d'un autre chantier et **pouvaient avoir
bougé** — le défaut suit les réorganisations de holdings, il était passé de 529
à 534 en une journée. Recalculés ici :

| cas | tickers | dont regex US | part |
|---|---|---|---|
| **OK** — au moins une série | 8 186 | 7 737 | 78,4 % |
| **A** — CIK absent de l'archive | **1 265** | **1 251** | **12,1 %** |
| **B** — CIK présent, aucune taxonomie exploitable | 453 | 433 | 4,3 % |
| **C** — taxonomie présente, 0 série | 534 | 474 | 5,1 % |

**Les quatre effectifs tombent exactement sur ceux annoncés** — 10 438 tickers,
dont 7 035 résolus vers un CIK que l'archive contient. Une précision de méthode
qui a coûté une reprise : la frontière B/C se lit sur `xbrl_facts.profile`
**restreint à `us-gaap` et `ifrs-full`**, pas sur « une taxonomie quelconque » —
`profile` retombe sur n'importe quelle clé hors `dei` faute de rapport annuel,
et compter `ffd`, `cef`, `spac` et `srt` comme des taxonomies exploitables
donnait 129 / 858 au lieu de 453 / 534. Le total des deux, 987, est le même :
seule la ligne de partage se déplace. Le détail du cas B : `ffd` 242, aucune
taxonomie 129, `cef` 79, `spac` 2, `srt` 1.

**1 251 des 1 265 passent la regex `^[A-Z]{1,5}$`**, donc atteignent réellement
les six endpoints adossés à `fundamentals_long`.

---

## 2. De quoi le cas A est fait — onze classes, sur les formes RÉELLEMENT déposées

La classification ne repose sur **aucune** heuristique de nom : le critère est
`filings.recent.form` de l'index `submissions`, c'est-à-dire la liste des
formulaires que la SEC enregistre elle-même sous ce CIK. C'est la même
exigence que la règle de substitution de `docs/cik-entite-vide.md` : un champ
écrit par la SEC, pas une ressemblance de libellé.

**Recensement, pas échantillon** : les 996 CIK ont tous été interrogés, et les
996 rendent **HTTP 200** sur `submissions`. Ce sont donc des entités SEC
réelles, pas des CIK fantômes.

Les règles sont ordonnées et mutuellement exclusives. La colonne `rang` donne
le rang de la règle dans l'ordre d'évaluation, et **il n'est pas celui du
tableau** : les lignes sont triées par effectif, les règles s'appliquent par
rang croissant. L'ordre tranche les recouvrements — une entité peut porter à la
fois un `F-6EF` et un `N-CSR`, et c'est le rang qui décide.

| rang | classe | tickers | CIK | part | remontés par le screener | avec capitalisation |
|---|---|---|---|---|---|---|
| 4 | ADR / certificat de dépôt, émetteur non déclarant (`F-6`, `F-6EF`) | **615** | 408 | 48,6 % | 0 | 0 |
| 8 | notice de placement privé seulement (`Form D`) | **281** | 272 | 22,2 % | 1 | 0 |
| 2 | fonds enregistré sous l'Investment Company Act (`N-CSR`, `N-CEN`, `N-2`) | **140** | 125 | 11,1 % | 110 | 0 |
| 3b | a cessé de déposer son rapport annuel (dernier ≤ 2024) | **68** | 52 | 5,4 % | 1 | 0 |
| 9 | enregistrement en cours, aucun rapport annuel (`S-1`, `F-1`, `DRS`, `8-A`) | **54** | 53 | 4,3 % | 2 | 0 |
| 3a | **rapport annuel 2025-2026 déposé, aucun fait XBRL** | **54** | 38 | 4,3 % | 18 | 0 |
| 5 | offre Reg A / Reg CF (`1-K`, jamais `10-K`) | **31** | 28 | 2,5 % | 0 | 0 |
| 7 | émetteur étranger dispensé, Rule 12g3-2(b) (`12G32BR`, `ARS`) | **14** | 13 | 1,1 % | 0 | 0 |
| 6 | radié / désenregistré sans rapport annuel (`15-12B`, `25-NSE`) | **3** | 3 | 0,2 % | 0 | 0 |
| 1 | présent à la SEC à un AUTRE titre (`13F-HR`, `13G`, `N-PX`) | **2** | 1 | 0,2 % | 2 | 0 |
| — | **non classé** | **3** | 3 | 0,2 % | 0 | 0 |
| | **TOTAL** | **1 265** | **996** | 100 % | **134** | **0** |

### 2.1 Les hypothèses de départ, testées une par une — trois sur sept tiennent

| hypothèse | mesuré | verdict |
|---|---|---|
| entités radiées | 68 + 3 = **71** tickers (5,6 %) | **réelle, minoritaire** |
| fonds (`ffd` / `cef`) | **140** (11,1 %) | **réelle**, mais identifiée par `N-CSR`, pas par une taxonomie : dans le cas A il n'y a **aucune** taxonomie à lire |
| SPAC | **3** tickers portent « Acquisition » dans leur nom | **fausse** — les SPAC sont dans le cas C (192 y étaient comptés), pas dans le cas A |
| warrants, droits, unités (suffixes `W`, `R`, `U`) | **4** tickers (2 en `U`, 1 en `W`, 1 en `-WT`), plus 13 préférentielles à trait d'union | **fausse** — 0,3 % |
| introduites en bourse APRÈS la date de l'archive | l'archive datant de la **veille**, la classe pertinente est « n'a pas encore déposé son premier rapport annuel » : **54** | **reformulée** |
| émetteurs étrangers déposant en 20-F / 40-F | **14** tickers déposent réellement un annuel étranger récent ; mais 615 + 14 + une partie des 281 sont des titres d'émetteurs étrangers qui **ne déposent rien** | **vraie sur l'origine, fausse sur le mécanisme** |
| entités de financement | **11** titrisations + **15** séries d'une filiale de service public = **26** | **réelle, minoritaire** |
| **reste non expliqué** | **3** tickers (0,24 %) | nommé au §2.3 |

Ce que ces sept hypothèses manquaient toutes : **le cas A est aux trois quarts
un problème de titres sans émetteur déclarant**, pas de sociétés disparues. 615
ADR + 281 notices de placement privé + 14 dispensés = **910 tickers (71,9 %)**
dont le CIK n'a **jamais** porté de rapport annuel et n'en portera pas : la
société existe, elle cote à l'OTC, et la SEC ne reçoit d'elle qu'un formulaire
de dépositaire (`F-6`) ou une notice de vente à des investisseurs américains
(`Form D`).

Deux signaux corroborent, tous deux écrits par la SEC :

- **964 tickers sur 1 265 n'ont aucun code SIC attribué** (763 CIK), et 963
  d'entre eux n'ont aucun rapport annuel. La SEC classe les déposants ; une
  entité sans SIC n'a jamais déposé en tant qu'émetteur.
- **La place de cotation vue par la SEC** : OTC 796, aucune place déclarée 285,
  place majeure US (NYSE, Nasdaq, CBOE) **184**.

### 2.2 La classe qui compte : 54 tickers avec un rapport annuel récent

C'est la seule classe où un rapport annuel 2025 ou 2026 existe et où
`companyfacts` ne rend rien. Sous-familles, par la forme déposée et le code SIC
de la SEC :

| sous-famille | tickers | CIK | exemples |
|---|---|---|---|
| filiale de service public, 10-K **combiné** avec la maison mère | 15 | 2 | les 13 séries `CN…` de Connecticut Light & Power, `ENJ`/`ENO` d'Entergy New Orleans |
| fiducie de redevances pétrolières et gazières (10-K) | 12 | 12 | `SJT`, `SBR`, `PBT`, `CRT`, `MTR`, `VOC`, `PVL`, `PRT`, `HGTXU`, `ECTM`, `GULTU`, `MARPS` |
| titrisation / produit structuré (10-K Reg AB) | 11 | 11 | `KTN`, `KTH`, `JBK`, `IPB`, `PYT`, `GJH`, `GJO`, `GJP`, `GJR`, `GJS`, `GJT` |
| émetteur étranger (20-F) | 8 | 6 | `IBN` (ICICI Bank, NYSE), `RTNTF` (Rio Tinto Ltd), `TGE`, `THH`, `TREO`, `BIOT` |
| MJDS canadien (40-F) | 6 | 5 | `MAKO`, `BMM`, `SCZM`, `BTQ`, `NICM`/`HUSIF` |
| autre 10-K | 2 | 2 | `BISA` (blank check), `NALG` |

### 2.3 Ce que je n'arrive pas à classer, nommé

**3 tickers, 3 CIK** : `MANA` (Grayscale Decentraland Trust), `GLIV` (Grayscale
Livepeer Trust) et `DEFG` (Grayscale Decentralized Finance Fund). Leur
historique de dépôts ne contient que des `Form D` et des `Form 144` — une
notice de placement privé et des avis de revente de titres restreints, sans
aucun formulaire d'émetteur ni de fonds enregistré. Ce sont des fiducies
mono-actif à placement privé qui ont acquis un ticker OTC par cotation sans
enregistrement. Je les laisse hors classe plutôt que de les ranger dans
« fonds » (ils ne déposent aucun formulaire du 1940 Act) ou dans « Form D »
(le `144` en fait autre chose qu'une simple levée) : **un reste de trois
tickers nommés vaut mieux qu'une classe élargie pour les absorber.**

### 2.4 Un seul cas limite de classement, et il est dit

`NUV` (Nuveen Municipal Value Fund, NYSE) porte à la fois des formulaires de
fonds et un vieux `10-K`. L'ordre des règles place « a déposé un rapport
annuel » avant « fonds », donc il sort en « a cessé de déposer » plutôt qu'en
« fonds ». **C'est le seul ticker des 1 265 dans ce cas** — mesuré, pas
supposé. Inverser l'ordre le rangerait correctement et déplacerait 1 ticker sur
1 265 ; l'ordre actuel est gardé parce qu'il fait remonter les entités qui
déposent, ce qui est la question du chantier.

Une décision de classification à connaître : **`N-PX` est volontairement hors
de la famille « fonds »**. Un gérant institutionnel le dépose aussi. Bank OZK
ne dépose que `13F-HR`, `N-PX` et des `13G` : le ranger en fonds sur la seule
présence de `N-PX` aurait fait passer une banque du Nasdaq pour un OPCVM.

---

## 3. Combien sont RÉCUPÉRABLES — et par quoi

### 3.1 L'échantillon : taille calculée, tirage uniforme

L'archive est un instantané, pas l'autorité : une entité absente du bulk peut
très bien avoir des faits dans l'API `companyfacts` en direct. C'est la seule
façon de le savoir, et elle coûte un appel par CIK.

Taille de l'échantillon, **calculée et non choisie** — proportion, confiance
95 %, marge absolue 5 points, cas le plus défavorable `p = 0,5`, population
finie `N = 1 265` :

```
n0 = z² p q / d² = 1,96² × 0,25 / 0,05² = 384,16
n  = n0 / (1 + (n0 − 1)/N) = 384,16 / (1 + 383,16/1265) = 294,8  ->  295
```

Tirage **uniforme sur les 1 265 tickers**, graine figée (`random.Random(20260919)`),
**sans strate et sans exclusion**. C'était le point à ne pas rater :
échantillonner les cas commodes — ceux qui portent un nom reconnaissable, ceux
qui sont dans l'univers du screener — aurait rendu une proportion de
récupérabilité fausse **vers le haut**, puisque ce sont précisément les
émetteurs les plus susceptibles de déposer. Les 295 tickers se résolvent vers
**279 CIK distincts**.

### 3.2 Le résultat : zéro

| | |
|---|---|
| tickers échantillonnés | 295 |
| CIK interrogés en direct sur `companyfacts` | 279 |
| **HTTP 200** | **0** |
| **HTTP 404** | **279 / 279** |
| récupérables | **0** |

Borne haute à 95 % sur la population, pour `k = 0` succès :

- loi binomiale, population infinie : `1 − 0,05^(1/295)` = **1,01 %** ;
- loi hypergéométrique, population finie `N = 1 265`, `n = 295` : **au plus
  12 tickers**, soit **0,95 %**.

**Recensement de contrôle sur la sous-population la plus favorable.** Les 89
CIK (121 tickers) qui ont déposé un rapport annuel à un moment quelconque ont
été interrogés **tous les 89**, pas échantillonnés : **89 fois HTTP 404**. La
borne ci-dessus n'est donc pas un artefact de tirage — le sous-ensemble où l'on
attendait le plus rend zéro lui aussi.

**Conséquence, et elle renverse la prémisse de départ : sur cette population,
l'instantané et l'autorité disent la même chose.** L'archive n'a pas de trou.
Ces CIK n'ont pas de faits XBRL chez la SEC, un point. Aucun correctif portant
sur la fraîcheur de l'archive ne récupérerait un seul ticker.

### 3.3 Mais alors, les rapports annuels de 2026 contiennent-ils du XBRL ?

`companyfacts` rend 404 sur les 38 CIK qui ont déposé un rapport annuel en
2025-2026. Deux lectures possibles, et elles n'ont **pas** les mêmes
conséquences : soit le dépôt ne contient aucun XBRL (rien à récupérer, jamais),
soit il en contient et c'est l'agrégat de la SEC qui ne l'expose pas
(récupérable, mais en parsant le dépôt — autre chantier).

Le drapeau `isXBRL` est écrit par la SEC à côté de chaque dépôt dans
`submissions` : **recensement sur les 38 CIK**, pas un sondage.

| | CIK | tickers |
|---|---|---|
| le rapport annuel **ne porte aucun XBRL** (`isXBRL = 0`) | **28** | **29** |
| le rapport annuel **porte du XBRL en ligne** (`isXBRL = 1`) | **10** | **25** |

Les 29 sans XBRL couvrent **les 12 fiducies de redevances et les 11
titrisations au complet**, plus `IBN` (le 20-F d'ICICI Bank du 2026-07-20 :
`isXBRL = 0`), `TREO`, `BIOT`/`BIOTW`, `BISA`, `NALG`, `MARPS`. Un 10-K de
fiducie de redevances fait 8 à 11 pièces et pas un fichier `.xsd` : **il n'y a
rien à récupérer, dans aucune archive, par aucun correctif.**

Pour les 25 avec XBRL, le **préfixe du schéma** dit sous quel nom l'instance est
taguée — donc dans les companyfacts de qui les faits partent. Mesuré, pièce par
pièce :

| tickers | CIK de la table | préfixe mesuré | lecture |
|---|---|---|---|
| les 13 séries `CN…` | 23426 Connecticut Light & Power | **`es-20251231`** | Eversource : **dépôt combiné**, les faits vivent sous le CIK du parent |
| `ENJ`, `ENO` | 71508 Entergy New Orleans | **`etr-20251231`** | Entergy Corp (`ETR`) : dépôt combiné |
| `RTNTF` | 887028 Rio Tinto Ltd | **`rio-20251231`** | 20-F conjoint avec Rio Tinto plc, CIK 863064 — **que nous servons déjà avec 30 concepts sous le ticker `RIO`** |
| `MAKO`, `BMM`, `SCZM`, `BTQ`, `NICM`/`HUSIF`, `TGE`/`TGE-WT`, `THH` | 7 CIK | **préfixe propre** (`mako-`, `sczm-`, `tge-`…) | les faits sont taggés sous l'émetteur lui-même, et `companyfacts` ne les rend pas : **trou d'agrégation de la SEC** |

Soit, sur les 1 265 :

- **16 tickers (3 CIK) récupérables en principe par substitution de CIK** — les
  faits existent, sous le CIK d'une maison mère que l'archive contient ;
- **9 tickers (7 CIK) récupérables seulement en parsant le dépôt** — le XBRL
  est dans le document, l'agrégat de la SEC l'ignore ;
- **1 240 tickers pour lesquels il n'existe aucun fait XBRL à récupérer,
  nulle part.**

### 3.4 Et la règle de substitution existante ne s'applique pas — par construction

La tentation immédiate est de réutiliser `app/services/cik_resolution.py` sur
les 16 tickers en dépôt combiné. **Elle ne peut pas fonctionner, et la raison
est la même que celle qui met le cas B hors règle** (`docs/cik-entite-vide.md`,
« Le cas B est hors règle par construction ») : la condition (3) de la règle
exige que les faits XBRL des deux entités **ne se contredisent sur aucun de
leurs points communs**, et s'accordent sur au moins 10 montants supérieurs à un
million. Or le CIK de la table n'a, dans le cas A, **aucun fait** — 0 point
commun, donc 0 montant accordé, donc refus. La preuve vit dans les faits du CIK
de la table ; une entité muette ne peut rien recouper.

Ce n'est pas une limite de commodité, c'est l'exigence lue à l'envers, et c'est
ce qui interdit d'écrire « il suffit d'étendre la règle ». Rendre ces 16
tickers demanderait une **autre** preuve — par exemple le préfixe du schéma
XBRL du dépôt, mesuré ci-dessus, qui désigne le déposant sans passer par un
nom. Cette preuve-là n'a pas été instruite ici : elle vaut 16 tickers, dont 15
sont des séries de préférentielles et d'obligations d'un service public.

---

## 4. Ce que ce trou coûte à l'utilisateur — la question qui décide

### 4.1 Le portefeuille et la watchlist : zéro ligne touchée

| symbole | origine | cas |
|---|---|---|
| `RIO` | portefeuille | **OK**, 30 concepts |
| `EOG` | portefeuille | **OK**, 28 concepts |
| `CRWD` | portefeuille | **OK**, 29 concepts |
| `TMDX` | portefeuille | **OK**, 31 concepts |
| `VOXR` | portefeuille | **OK**, 24 concepts |
| `NVO`, `TTAN`, `CASH` | transactions (dont lignes fermées) | **OK**, 34 / 30 / 26 concepts |
| `AIXA`, `AIXA.DE` | portefeuille | **absents de `company_tickers.json`** — ligne non-US, hors périmètre SEC par nature |
| `ARDX`, `KEX`, `MPWR`, `RS`, `TTAN` | watchlist | **OK** |
| `6525.T` | watchlist | **absent de `company_tickers.json`** — cotation japonaise |

**Aucune des 6 lignes du portefeuille, aucun des 6 titres de la watchlist n'est
dans le cas A.** Ce n'est pas une coïncidence heureuse : ce sont des actions
ordinaires d'émetteurs qui déposent, et le cas A est composé à 72 % de titres
dont l'émetteur ne dépose rien.

### 4.2 Le screener : zéro ticker filtrable, et le mécanisme est structurel

**0 des 1 265 tickers du cas A porte une capitalisation dans
`discovery_metrics`.** Le mécanisme n'est pas un hasard d'ingestion, il est dans
la chaîne des périmètres :

```
discovery_metrics.load_scope()  = les symboles de financial_metrics
financial_metrics.build_rows()  = "if name not in available: counters['absent_du_bulk'] += 1 ; continue"
```

`refresh_bulk_facts.py` écarte tout CIK absent de l'archive, `refresh_discovery_metrics.py`
prend son périmètre de `financial_metrics`, et le screener joint
`discovery_metrics` en LEFT JOIN. **Le cas A est donc exclu de la
capitalisation par construction**, et comme un filtre financier actif exclut les
`NULL` par sémantique SQL (`roe > 15` ne matche jamais `NULL`), **aucun ticker
du cas A ne peut remonter dans un screener dont une borne financière est
active.** Mesuré : `min_market_cap=0` rend 3 164 lignes, et pas une du cas A.

Reste la découverte sans borne financière. Le screener par défaut (places US
whitelistées, non radiées) rend **7 309 lignes**, dont **134 du cas A (1,8 %)**.
Par classe :

| classe | tickers remontés |
|---|---|
| fonds enregistré (Investment Company Act) | **110** |
| rapport annuel récent, aucun fait XBRL | **18** |
| présent à la SEC à un autre titre | 2 |
| enregistrement en cours | 2 |
| a cessé de déposer / Form D | 2 |

Les 110 fonds sont des closed-end funds et des trusts de matières premières
(`BDJ`, `BTZ`, `BHK`, `AWF`, `YSAG`, `YSAU`…), pour lesquels `/fundamentals/long`
n'a **aucun sens** : ils ne publient pas de compte de résultat d'exploitation,
et le dépôt a déjà tranché ailleurs qu'un fonds sort en refus (c'est la gate de
taxonomie qui écarte `ffd`/`cef` dans le cas B). Les 18 autres sont 12 fiducies
de redevances, 2 séries obligataires d'Entergy New Orleans et 6 titrisations
NYSE.

### 4.3 Combien de vraies sociétés, au total ?

La SEC dit que **184** tickers du cas A cotent sur une place majeure US. En
retirant les fonds enregistrés (134), les titrisations et les fiducies de
redevances, il reste **environ 30 tickers** qui sont une société opérationnelle
sur NYSE ou Nasdaq. Les voici en entier, parce que c'est cette liste qui décide
si la suite vaut la peine :

| ticker | entité | place | ce qui manque |
|---|---|---|---|
| `OZK`, `OZKAP` | **Bank OZK** | Nasdaq | banque à charte d'État **sans holding** : aucun dépôt d'émetteur à la SEC (`13F`, `13G`, `N-PX` seulement), aucun SIC attribué. Ses rapports périodiques vont à son régulateur bancaire |
| `PFBC` | **Preferred Bank** | Nasdaq | idem : aucun SIC, seule une notice `Form D` |
| `IBN` | **ICICI Bank** | NYSE | 20-F déposé le 2026-07-20, **`isXBRL = 0`** |
| `ENJ`, `ENO` | Entergy New Orleans | NYSE | séries obligataires, 10-K combiné sous `etr-` |
| `CUVL`, `CLVLF` | Clinuvel Pharmaceuticals | Nasdaq / OTC | ADR, émetteur non déclarant |
| `MSOL`, `MSSE` | Morgan Stanley Solana / Ethereum Trust | NYSE | fiducies crypto récentes, aucun rapport annuel encore |
| `AYA`, `BMM`, `MAKO`, `SCZM`, `BTQ`, `NICM`, `HUSIF`, `TREO`, `THH`, `TGE`, `TGE-WT`, `BIOT`, `BIOTW`, `AUXX`, `BRAI`, `FRTT`, `GIXI`, `RML`, `TRBG` | émetteurs canadiens, israéliens et australiens récemment cotés | Nasdaq / NYSE | 40-F ou 20-F récent, XBRL présent chez 6 d'entre eux mais absent de `companyfacts` ; les autres n'ont pas encore déposé leur premier annuel |
| `MARPS` | Marine Petroleum Trust | Nasdaq | fiducie, `isXBRL = 0` |

**Le verdict sur la question 3 est donc net, et il tient en une comparaison.**
La question était posée en ces termes : « un trou sur 1 200 microcapitalisations
sans capitalisation connue ne vaut pas le même chantier qu'un trou sur 40
sociétés filtrables ». Mesuré, c'est **le premier cas, et en plus dur** : il n'y
a pas 40 sociétés filtrables, il y en a **zéro** — aucun ticker du cas A n'est
filtrable, faute de capitalisation. Et sur les ~30 sociétés opérationnelles
cotées sur une place majeure, **aucune n'est récupérable** : pour Bank OZK et
Preferred Bank il n'existe aucun dépôt SEC, pour ICICI Bank le 20-F ne porte pas
de XBRL, pour les six MJDS canadiens le XBRL existe mais hors de
`companyfacts`.

**Il n'y a pas de chantier de donnée à faire.** Il y a une réponse à corriger.

---

## 5. Ce que l'API sert aujourd'hui, mesuré en production

Sondes du 2026-09-19 sur `finterminal-back-production`, un représentant par
classe.

### 5.1 Le 404 nu, et il est indiscernable d'un ticker inexistant

```
GET /api/v1/ticker/OZK/fundamentals/long   -> HTTP 404  {"detail":"Ticker OZK introuvable"}   35 octets
GET /api/v1/ticker/IBN/quality             -> HTTP 404  {"detail":"Ticker IBN introuvable"}   35 octets
GET /api/v1/ticker/SJT/fundamentals/long   -> HTTP 404  {"detail":"Ticker SJT introuvable"}   35 octets
```

Aucun champ `error`. Le corps est **le même** que pour un symbole qui n'existe
nulle part : la chaîne est `companyfacts` 404 → `EDGARService._get` lève
`TickerNotFoundError` → la route rend « introuvable ». **L'affirmation servie
est fausse** : `OZK` est dans `company_tickers.json`, la SEC lui connaît un CIK,
et notre propre API le sert par ailleurs.

### 5.2 La contradiction interne, chiffrée

Sur les **mêmes** symboles, au même instant :

| symbole | `/fundamentals/long` | `/profile` | `/filings` | `/governance` | `/short-interest` | `/ownership-filings` | `/peers` |
|---|---|---|---|---|---|---|---|
| `OZK` | **404 introuvable** | 200 (3 345 o) | 200 (**16 711 o**) | 200 | 200 (21 647 o) | 200 | 200 |
| `SJT` | **404 introuvable** | 200 | 200 (**129 091 o**) | 200 | 200 | 200 | 200 |
| `CNTHP` | **404 introuvable** | 200 | 200 (**106 786 o**) | — | — | — | — |
| `IBN` | **404 introuvable** | 200 | 200 (**164 509 o**) | — | — | — | — |
| `CET` | **404 introuvable** | 200 | 200 (**153 582 o**) | — | — | — | — |

`/filings` sert 164 Ko de dépôts pour `IBN` pendant que `/fundamentals/long`
annonce que le ticker est introuvable. **Ce n'est pas une incohérence de
couverture, c'est une contradiction dans la même réponse d'API** : l'un des
deux endpoints dit une chose fausse, et c'est celui qui refuse.

### 5.3 Le vrai défaut : deux endpoints sur six rendent un HTTP 500

Six familles lisent `fundamentals_long`. Mesuré sur `OZK` et sur `SJT`, les
deux fois identiquement :

| endpoint | statut | corps |
|---|---|---|
| `/fundamentals/long` | 404 | `{"detail":"Ticker … introuvable"}` |
| `/quality` | 404 | idem |
| `/cost-of-capital` | 404 | idem |
| `/dcf` | 404 | idem |
| **`/shareholder-returns`** | **500** | **`Internal Server Error`** (21 octets, texte brut) |
| **`/valuation-bands`** | **500** | **`Internal Server Error`** (21 octets, texte brut) |

La cause est lisible dans le code : ces deux routes appellent
`relative_value.get_shareholder_returns` / `get_valuation_bands` **directement**,
sans passer par `_route` ni `try_sources`, et `app/main.py` n'enregistre de
handler d'exception que pour `OutOfCoverageError` et
`EntityWithoutXBRLFactsError`. Le `TickerNotFoundError` levé par
`EDGARService._get` remonte donc non traité jusqu'à Starlette, qui rend un 500
en texte brut — sans corps JSON, donc sans même le champ `detail` que le front
sait lire.

C'est un manquement direct à la doctrine du dépôt (« les nouveaux endpoints
utilisent `try_sources_chain` + `ROUTING_POLICY` — dégradation en 200, jamais de
500 »), il touche **1 251 tickers** (tous ceux du cas A qui passent la regex
US), et il n'a aucun rapport avec l'étiquetage. **Si une seule chose doit être
corrigée, c'est celle-là**, et elle n'attend pas la décision sur le
vocabulaire : le 404 nu est une réponse pauvre, le 500 est une panne annoncée
là où il n'y a pas de panne.

---

## 6. Quelle étiquette servir — vocabulaire PROPOSÉ, non implémenté

Le dépôt sait déjà faire mieux qu'un 404 nu, avec trois étiquettes en service :
`out_of_coverage` (la SEC ne couvre pas ce titre), `entity_without_xbrl_facts`
(le CIK de la table dépose du XBRL mais aucun fait annuel — le cas C) et
`data_unavailable` (symbole absent de FinanceDatabase, sur `/peers`).

**Aucune des trois ne convient telle quelle**, et la raison est celle du
`reason` de FINRA appliquée une troisième fois : servir la mauvaise
justification envoie chercher la panne au mauvais endroit.

- `out_of_coverage` **affirmerait que la SEC ne couvre pas le titre**. C'est
  faux pour les 996 CIK, qui rendent tous 200 sur `submissions`, et
  spectaculairement faux pour `IBN`, dont la SEC détient un 20-F de juillet
  2026.
- `entity_without_xbrl_facts` dit « ce CIK dépose du XBRL, mais aucun fait de
  rapport annuel », et son message **nomme les formes réellement déposées**
  lues dans les companyfacts. Dans le cas A il n'y a **pas** de companyfacts :
  ni taxonomie, ni formes à nommer. Réutiliser l'étiquette confondrait deux
  causes différentes — « il dépose du XBRL mais pas d'annuel » et « il ne
  dépose aucun XBRL » — que la mesure sépare nettement.

### 6.1 La proposition

Sept étiquettes, toutes en **404** avec le corps plat `{error, detail, symbol}`
existant, chacune couvrant une classe mesurée :

| étiquette proposée | classes couvertes | tickers |
|---|---|---|
| `security_without_issuer_reporting` | ADR / certificat de dépôt (615), notice `Form D` seule (280, soit les 281 moins `PFBC`), dispensé Rule 12g3-2(b) (14), fiducies mono-actif non classées (3) | **912** |
| `investment_company` | fonds enregistrés sous l'Investment Company Act | **140** |
| `issuer_stopped_filing` | a cessé de déposer (68) + radié / désenregistré (3) — le message porte **l'année du dernier rapport annuel**, mesurée de 1998 à 2024 | **71** |
| `annual_report_without_xbrl` | rapport annuel 2025-2026 déposé, aucun fait XBRL servi | **54** |
| `awaiting_first_annual_report` | enregistrement en cours, cotation récente | **54** |
| `regulation_a_issuer` | offres Reg A / Reg CF, qui déposent `1-K` et jamais `10-K` | **31** |
| `issuer_reports_to_another_regulator` | `OZK`, `OZKAP`, `PFBC` — cotés sur une place majeure US, aucun dépôt d'émetteur à la SEC, aucun SIC attribué | **3** |
| | **total** | **1 265** |

### 6.2 La variante minimale, et pourquoi je la recommande d'abord

Sept étiquettes, c'est sept valeurs de plus dans un contrat d'API, sept
descriptions d'outils MCP à écrire (ce sont des **garanties**, pas de la
documentation) et une classification à maintenir à mesure que les entités
changent d'état. Pour 0 ticker filtrable et 0 ligne du portefeuille.

La variante minimale rend l'essentiel de l'information pour un coût très
inférieur : **une seule étiquette neuve**, sœur de
`entity_without_xbrl_facts`, par exemple `no_xbrl_facts_for_cik`, dont le
`detail` nomme **le CIK, le nom d'entité et les formes réellement déposées** —
exactement ce que fait déjà le refus du cas C, mais lues dans `submissions` au
lieu des companyfacts. Le lecteur voit alors de lui-même `F-6EF` (un ADR),
`N-CSR` (un fonds), `1-K` (une offre Reg A) ou `10-K 2026-03-27` (une fiducie
de redevances) : **la classe est dans la réponse sans qu'on ait à figer une
taxonomie de sept valeurs.**

Et le coût en appels est nul dans le cas fréquent : `submissions` est **déjà
téléchargé et caché 24 h** par `/filings` (`get_submissions`, namespace
`edgar:submissions:{SYMBOL}`, TTL `filings`). Un ticker dont on vient de lire
les dépôts ne coûte aucun appel de plus ; un ticker consulté à froid en coûte
un, caché ensuite pour la journée.

**Ce que je ne recommande pas** : classer par ticker à l'avance dans une table.
Les classes bougent — 54 tickers attendent leur premier rapport annuel, et 38
CIK en ont déposé un cette année. Une classification stockée serait fausse le
jour où l'entité change d'état, sur la seule donnée dont tout l'intérêt est de
ne pas mentir.

---

## 7. Ce que cette mesure ne dit pas

1. **Une seule source de récupération a été testée**, `companyfacts`. Les
   *Financial Statement Data Sets* trimestriels et l'API `frames` sont
   alimentés par le même pipeline XBRL de la SEC : mesurer l'un des deux
   reviendrait très probablement à remesurer 404, mais ce n'est pas mesuré.
2. **Parser le dépôt lui-même n'a pas été évalué.** C'est la seule voie pour
   les 9 tickers dont le XBRL existe sous leur propre préfixe, et elle est hors
   du périmètre d'une Phase 0 d'étiquetage.
3. **Le drapeau `isXBRL` n'a été recensé que sur les 38 CIK à rapport annuel
   récent**, pas sur les 52 qui ont cessé de déposer. Un 10-K de 2008 ne porte
   de toute façon pas de XBRL — l'obligation démarre en 2009 — donc la question
   ne se pose que pour les 2 CIK dont le dernier annuel est de 2024, soit 2
   tickers.
4. **La proportion de récupérabilité est mesurée sur l'univers des tickers, pas
   pondérée par l'usage.** Personne ne consulte ces 1 265 tickers dans des
   proportions égales ; faute de journal d'accès exploité ici, je ne sais pas
   lesquels sont réellement demandés. C'est la mesure qui manquerait le plus si
   la décision était serrée — elle ne l'est pas, 0 ticker étant filtrable.
5. **Le cas B (453) et le cas C (534) ne sont pas retouchés.** Le cas C a sa
   règle et son refus nommé ; le cas B est hors règle par construction.

---

## 8. Coût en appels SEC

Tous sous `SEC_LIMITER`, à 6 req/s, depuis le poste de travail.

| passe | appels | ce qu'elle mesure |
|---|---|---|
| table de tickers | **1** | `company_tickers.json`, 10 438 entrées |
| partition des 10 438 tickers contre l'archive | **0** | archive bulk locale, aucun appel sortant |
| recensement `submissions` du cas A | **996** | les 996 CIK, classification (§2) |
| `companyfacts` en direct, échantillon aléatoire | **279** | récupérabilité, 295 tickers → 279 CIK (§3.2) |
| `submissions` daté + `companyfacts`, déposants annuels | **178** | 89 CIK × 2 (§3.2, §2.2) |
| `isXBRL` des 38 CIK à annuel récent | **38** | §3.3 |
| index de dépôt, 10 dépôts | **20** | présence et préfixe du XBRL (§3.3) |
| **total** | **1 512** | **0 reprise, 0 HTTP 429, 0 HTTP 5xx** |

Soit l'équivalent de **1,2 passe** sur les 1 265 tickers, pour un recensement
complet de la classification plus une mesure échantillonnée de la
récupérabilité. Le dédoublonnage par CIK (1 265 tickers → 996 CIK) a économisé
269 appels sur la seule passe de recensement.

À part, et non instrumentés à l'appel près : **60 requêtes HTTP vers notre API
de production** (sondes du §5) et **55 requêtes** pour lire l'univers et la
watchlist par les routes (§4). Les premières font émettre au back ses propres
appels SEC, sous **son** limiteur et depuis **son** IP ; l'ordre de grandeur est
de 2 à 6 par couple (symbole, route) non caché, soit au plus une centaine. Les
secondes ne touchent que Postgres.

Deux passes ont été lancées en tâche de fond et aucune n'a été tuée : le
parcours de l'archive lit une entrée à la fois et ne garde qu'un verdict par
CIK, ce qui tient dans le gigaoctet libre du poste.

---

## 9. Si la décision est de corriger, dans cet ordre

1. **Les deux HTTP 500 de `/shareholder-returns` et `/valuation-bands`**
   (§5.3). Indépendant de tout le reste, indiscutable au regard de la doctrine
   du dépôt, et il touche 1 251 tickers. Un handler d'exception pour
   `TickerNotFoundError` dans `app/main.py` refermerait la famille entière
   plutôt que ces deux routes ; c'est à arbitrer, un handler global changeant
   le corps servi par d'autres chemins.
2. **Une étiquette nommée à la place de « Ticker X introuvable »** (§6.2), avec
   les formes réellement déposées, lues dans le `submissions` déjà caché. Coût
   proche de zéro en appels, et cela referme la contradiction du §5.2.
3. **Rien sur la donnée.** 0 ticker récupérable par `companyfacts`, borne haute
   95 % à 12 tickers sur 1 265, 0 ticker filtrable par le screener, 0 ligne du
   portefeuille touchée.
4. **Optionnel, 16 tickers** : la substitution de CIK pour les dépôts
   combinés (Connecticut Light & Power, Entergy New Orleans, Rio Tinto Ltd),
   qui demande une **autre** preuve que celle de `cik_resolution.py` — le
   préfixe du schéma XBRL du dépôt, mesuré au §3.3, plutôt qu'un recoupement de
   faits que l'entité muette rend impossible. Quinze des seize sont des séries
   de préférentielles et d'obligations.
5. **À re-mesurer plus tard, pas maintenant** : les 54 tickers qui attendent
   leur premier rapport annuel. Ils basculeront seuls dans le cas OK ou dans la
   classe « rapport annuel sans XBRL » à la prochaine saison de dépôts, et le
   refus servi entre-temps est exact.
