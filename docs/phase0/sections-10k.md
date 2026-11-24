# Phase 0 de R47 — les sections du 10-K, sous forme réduite

Feuille : *Sections du 10-K : activité, facteurs de risque, MD&A* (Fiche
ticker › News & Filings). Option **B** tranchée par Daoudi sur `#414`
(2026-11-20) : « sous forme réduite avec toutes les infos importantes ».

Protocole écrit et poussé **avant** la lecture du panel (2026-11-24, pilote
local, réveil de 08:10 UTC). Aucun 10-K n'a été ouvert pour l'écrire : ce qui
suit vient de `docs/phase0/phase0_10k_text.md` (volet B, 2026-08-19, mesures
faites en scratchpad, **non rejouables**) et du code d'edgartools 5.49.0.

## 0. Ce qui est acquis, et ce qui ne l'est pas

- Acquis (volet B, 19 émetteurs) : `TenK["Item 1A"]` rend le texte de la
  section sur 19/19, 23 items par dépôt ; le couple N / N−1 sur 10/10 ; 4,0 à
  14,0 s pour deux 10-K.
- Écarté sur mesure : les **intitulés** des facteurs de risque (7/19 = 37 %).
  Ils ne sont pas remesurés ici.
- **Jamais mesuré** : (a) les titres que Daoudi suit (EOG, TMDX, TTAN…),
  aucun n'était au panel ; (b) une fin de section qui déborde, vue seulement
  sur le markdown et pas sur `TenK[...]` ; (c) la **stabilité** d'un compte
  relu deux fois, sans laquelle un jeu stocké se contredit ; (d) **ce qui a
  changé**, pas seulement de combien : la réserve B.4 (« une variation de
  longueur ne dit pas ce qui a changé ») est précisément ce que « toutes les
  infos importantes » demande de lever.

La question : **sur les titres suivis, peut-on servir pour l'activité (Item 1),
les facteurs de risque (Item 1A) et le commentaire de la direction (Item 7),
exercice N contre N−1, le volume, la part de paragraphes repris mot pour mot,
et le début des paragraphes NOUVEAUX — sans résumer, sans juger, à un coût et
un poids tenables ?**

## 1. Panel (15 émetteurs), fixé avant lecture

- Suivis qui déposent un 10-K (portefeuille et watchlist lus au MCP le
  2026-11-24 à 08:15 UTC) : `EOG`, `TMDX`, `TTAN`, `CRWD`, `NAVN`, `RS`,
  `MPWR`, `KEX`, `ARDX`. (`RIO`, `NVO`, `VOXR`, `AIXA.DE`, `6525.T` déposent
  20-F, 40-F ou rien : hors du 10-K par construction.)
- Témoins : `AAPL`, `MSFT`, `BA`, `RTX`, `KO` (couple N/N−1 du volet B) et
  `PLTR` (la plus longue Item 1A du volet B, 298 634 caractères).

Lecture : par edgartools 5.49.0, `Company(sym).get_filings(form="10-K",
amendments=False)`, les **deux plus récents**. Un 10-K/A n'est pas lu.

## 2. Ce qui est figé (`docs/phase0/sections-10k-brut.json`)

Par 10-K : accession, date de dépôt, période, document principal, longueur du
texte entier (`filing.text()`), secondes de téléchargement et d'analyse, et
pour chacun des items `1`, `1A`, `1C`, `7`, `7A` : la longueur du texte rendu
par `TenK["Item X"]` (`null` si absent), puis la même longueur **relue sur un
second objet `TenK`** (stabilité). Pour `1`, `1A`, `7` : la liste des
paragraphes (§3) en empreinte (12 premiers caractères hexadécimaux de SHA-1)
et longueur ; pour `1A` seulement, les **160 premiers caractères** de chaque
paragraphe (sinon le gel pèserait plusieurs Mo).

## 3. Règles, fixées avant lecture

- **Paragraphe** : le texte de la section coupé sur les sauts de ligne, chaque
  morceau aux espaces réduits ; gardé s'il fait **au moins 40 caractères**
  (les intitulés de page, numéros et lignes de tableau courtes tombent).
- **Repris** : un paragraphe de N dont l'empreinte se trouve dans N−1 (même
  item). **Nouveau** : les autres. La part reprise = repris / paragraphes de N.
- **Débordement** : une section plus longue que **50 %** du texte entier du
  dépôt, ou la somme 1 + 1A + 7 plus longue que le texte entier.
- **Section lue** : au moins **1 000 caractères**. En dessous, la section est
  comptée absente (un renvoi « voir ailleurs » ou « non requis » d'une petite
  société n'est pas une section).

## 4. Critères, fixés avant lecture

| | critère | seuil |
|---|---|---|
| **S1** couverture | cellules (émetteur suivi × item 1, 1A, 7) lues sur le dernier 10-K | ≥ 24 / 27 |
| **S2** couple | émetteurs suivis avec N et N−1 lus pour 1A | ≥ 7 / 9 ; chaque absence de N−1 nommée |
| **S3** bornes | débordements (§3) sur tout le panel | 0 |
| **S4** stabilité | longueurs relues identiques, tout le panel, tous items | 100 % |
| **P1** découpage | couples (1A) dont N a au moins 20 paragraphes | ≥ 90 % des couples |
| **P2** non dégénéré | couples (1A) dont la part reprise est entre 5 % et 99 % | ≥ 80 % des couples |
| **P3** à la main | sur 3 suivis tirés au §5 (le plus petit, le médian, le plus grand nombre de nouveaux en 1A), les 3 premiers « nouveaux » relus contre N−1 : vraiment absents de N−1 (ni repris à une virgule près) | ≥ 7 / 9 |
| **C1** coût | secondes par 10-K (téléchargement + analyse), médiane et pire | relevé ; > 5 s en médiane → jeu hebdomadaire, jamais à la requête |
| **C2** poids | bloc servi pour un titre : 3 items × (N, N−1, volume, paragraphes, repris, nouveaux) + liens | ≤ 5 000 o (JSON compact) |
| **C3** poids des nouveaux | 160 premiers caractères de chaque nouveau paragraphe 1A, pire suivi | relevé ; > 30 000 o → plafond de nombre à fixer en R47-1 |

Lecture des issues : S1 à S4 tiennent → le volume N/N−1 et le lien se servent
(la forme réduite du volet B). P1 à P3 tiennent en plus → la part reprise et
les débuts des nouveaux paragraphes 1A se servent aussi. Un P qui tombe :
volume seul, avec `basis: "volume_only"` (B.5).

## 5. Résultats

Lu le 2026-11-24 à 08:18 UTC depuis le pilote
(`.venv/Scripts/python -m scripts.measure_sections_10k --fetch`, code 0,
15/15, edgartools 5.49.0). Gel : `sections-10k-brut.json` (1,87 Mo, les
débuts de paragraphes 1A en sont l'essentiel) ; analyse : `sections-10k.json`.

| | résultat | seuil | issue |
|---|---|---|---|
| **S1** | 27 / 27 | ≥ 24 | passe — mais voir §6 (NAVN) |
| **S2** | 8 / 9 ; manque **NAVN** (un seul 10-K, introduite en bourse en 2025) | ≥ 7 | passe |
| **S3** | 0 débordement | 0 | passe — sans voir NAVN (§6) |
| **S4** | 145 / 145 longueurs identiques à la relecture | 100 % | passe |
| **P1** | 14 / 14 couples (1A ≥ 20 paragraphes ; KEX le plus court, 49) | ≥ 90 % | passe |
| **P2** | 14 / 14 (part reprise de 0,279 RTX à 0,846 CRWD) | ≥ 80 % | passe |
| **P3** | **1 / 9** | ≥ 7 / 9 | **échoue** |
| **C1** | 6,35 s par 10-K en médiane, 11,9 s au pire | > 5 s → jeu | **jeu hebdomadaire, jamais à la requête** |
| **C2** | 869 o au pire (TMDX) | ≤ 5 000 | passe |
| **C3** | 23 776 o au pire suivi (ARDX, 148 nouveaux) | relevé | sans objet (P3) |

Volumes servables, N contre N−1, Item 1A : EOG −4,1 %, TMDX +2,9 %, TTAN
−0,2 %, CRWD +1,4 %, RS −2,7 %, MPWR +1,3 %, KEX +1,4 %, ARDX **+10,5 %**.
Témoins : AAPL +27,2 %, MSFT +17,8 % et RTX −9,9 % — **les trois chiffres du
volet B se retrouvent au caractère près** (MSFT 81 066 contre 68 824, RTX
98 583 contre 109 419) : la mesure de 2026-08-19 est rejouée.

### P3 à la main : les « nouveaux » sont des retouches

Tirage du §4 (moins, médian, plus de nouveaux en 1A) : **KEX** (24),
**MPWR** (90), **ARDX** (148). Les trois premiers nouveaux de chacun, relus
contre le paragraphe le plus proche de N−1 :

| | début du nouveau | plus proche en N−1 | jugé |
|---|---|---|---|
| KEX #4 | « The Company transports a wide variety of petrochemicals… » | début identique sur 160 caractères | retouche |
| KEX #5 | « equipped tank barges and towing vessels… » | — : **morceau de phrase**, coupé par un saut de page | faux nouveau |
| KEX #7 | « KMT has approximately **3,054** employees… » | « …approximately **3,119** employees… » | chiffre mis à jour |
| MPWR #0 | « Our business involves numerous risks… » | début identique | retouche |
| MPWR #5 | « inherent risks associated with the operation in China… » | même risque, phrase réordonnée | retouche |
| MPWR #8 | « changes in international trade policy, such as tariffs… » | début identique | retouche |
| ARDX #2 | « We have incurred losses in each year since our inception, and if… » | même risque, fin réécrite | retouche |
| ARDX #4 | « We have incurred losses … since our inception in October 2007… » | même risque | retouche |
| ARDX #5 | « If we are unable to continue to increase revenue for IBSRELA and XPHOZAH… » | aucun proche (0,44) | **nouveau** |

**1 / 9.** Et ce n'est pas le tirage : parmi TOUS les nouveaux, ceux dont
le début a un quasi-jumeau en N−1 (rapport `difflib` ≥ 0,9 sur 160
caractères) sont **18/24** chez KEX, **57/90** chez MPWR, **88/148** chez
ARDX. Une égalité mot pour mot compte comme « nouveau » un effectif mis à
jour, une virgule déplacée ou un paragraphe recoupé par la page.

**Conséquence, par la règle du §4** : un P tombe → **volume seul**, avec
`basis: "volume_only"`. Ni la part reprise, ni les débuts de nouveaux
paragraphes ne se servent : « 148 paragraphes nouveaux » chez ARDX
annoncerait 148 risques nouveaux là où il y en a peut-être une poignée.

## 6. Trouvé en relisant, invisible aux critères : NAVN

NAVN sert **Item 1 à 302 390 caractères et Item 1A à 6 812** (le plus gros
Item 1 du panel, le plus petit 1A). Les cinq premiers paragraphes de son 1A
sont le **résumé des facteurs de risque** (« This summary does not contain all
of the information… », puis des puces) : edgartools a pris le résumé pour la
section, et la vraie section est partie dans l'Item 1. S3 ne l'a pas vu
(302 390 < 50 % des 654 714 caractères du dépôt), S1 l'a compté lu.

Servir ce volume dirait « facteurs de risque : 6 812 caractères » pour une
société dont la section en fait plus de deux cent mille. **Une règle de
bornes doit être fixée et jugée avant R47-1** (R47-0b) : sur ce gel, puis sur
un panel neuf, comme R35-0b.

Autres relevés, sans défaut : EOG regroupe « Items 1 and 2 » (Item 1 =
activité + propriétés, à dire) ; TTAN et CRWD clôturent fin janvier, la
période se lit dans `period` et non dans l'année de dépôt.

## 7. R47-0b — la règle de bornes (protocole, poussé avant la lecture)

Écrit le 2026-11-24 vers 08:50 UTC (pilote local), **avant** de relire le gel
de R47-0 sous la règle et avant d'ouvrir un seul 10-K du panel neuf. Seul le
§6 (NAVN) est connu.

### 7.1 La règle, tirée d'un texte publié

17 CFR 229.105(b) (`docs/sources/ecfr-17-cfr-229-105-2026-11-24.md`) : un
résumé des risques n'est exigé que si la discussion dépasse **15 pages**, et
il tient en **deux pages au plus**. D'où :

- **Marqueur de résumé** : l'un des **5 premiers paragraphes** (§3) de
  l'Item 1A contient le mot `summary` (mot entier, casse ignorée).
- **Plancher** : une page de 10-K porte au moins **2 000 caractères** (borne
  basse prudente : une page de texte courant en porte deux fois plus). Une
  discussion de plus de 15 pages fait donc **au moins 30 000 caractères**.
- **Refus `summary_only`** : marqueur présent ET Item 1A lu (≥ 1 000) mais
  **sous 30 000 caractères**. C'est le résumé seul (≤ 2 pages), la discussion
  est ailleurs.
- **Portée du refus** : l'Item 1A **et l'Item 1** du même dépôt — c'est la
  frontière entre les deux qui a cédé (NAVN : la discussion est partie dans
  l'Item 1). L'Item 7 n'est pas touché. Un couple N / N−1 dont un côté est
  refusé ne se compare pas (volume `null`, cause nommée).

Ce que la règle ne prétend pas voir : un Item 1A tronqué sans le mot
`summary`, ou une discussion avalée par un autre item sans résumé. B3
cherche précisément ces cas, à la main.

### 7.2 Panel neuf (15 émetteurs), tiré par règle

Le panel de `scripts/measure_trimestriels_10q_apparies.py` sans les deux
titres déjà lus en R47-0 (NAVN, MSFT) : `JNJ`, `XOM`, `PG`, `HD`, `CAT`,
`NUE`, `NEE`, `PLD`, `VZ`, `JPM` ; plus le panel B de
`scripts/measure_cotation_watchlist.py` sans HD (déjà pris) : `NVDA`, `WMT`,
`CRM`, `AVGO`, `ORCL`. Aucun n'est au panel de R47-0. Même lecture qu'au §1
(deux derniers 10-K, sans 10-K/A, edgartools 5.49.0).

Gel (`docs/phase0/sections-10k-bornes-brut.json`) : par 10-K, les longueurs
des items 1, 1A, 1C, 7, 7A et leur relecture (S4), le nombre de paragraphes
de 1A, les **160 premiers caractères de ses 10 premiers paragraphes**, et
pour l'Item 1 les débuts (160 car.) des paragraphes qui contiennent
`risk factors` (10 au plus, avec leur rang) — de quoi juger à la main une
discussion avalée.

### 7.3 Critères, fixés avant lecture

| | critère | seuil |
|---|---|---|
| **B1** gel de R47-0 | le dernier 10-K de NAVN refusé (1A et 1) ; les 29 autres dépôts | NAVN refusé **et** 0 autre refus |
| **B2** faux refus | chaque refus du panel neuf relu sur ses débuts de 1A : est-ce bien le résumé seul ? | 0 faux refus |
| **B3** manqués | à la main, chaque dépôt du panel neuf dont l'Item 1A lu fait moins de 30 000 caractères, ou dont l'Item 1 dépasse 150 000 : est-ce un 1A mal borné que la règle laisse passer ? | 0 manqué |
| **B4** stabilité | S4 du §4 sur le panel neuf | 100 % |
| **B5** coût | C1 du §4 rejoué | relevé |

Lecture : B1 à B4 tiennent → la règle entre dans R47-1a telle quelle (le jeu
range la cause du refus par item). B1 ou B2 tombe → la règle est refusée,
R47-1a reste `BLOQUÉ` et la cause s'écrit. B3 tombe → la règle est
insuffisante : le cas manqué s'écrit, et une seconde règle se juge sur un
troisième panel avant R47-1a.

### 7.4 Résultats

Panel neuf lu le 2026-11-24 à 09:07 UTC depuis le pilote
(`.venv/Scripts/python -m scripts.measure_sections_10k_bornes --fetch`,
code 0, 15/15 titres, 30/30 10-K, edgartools 5.49.0). Gel :
`sections-10k-bornes-brut.json` (84 Ko) ; analyse : `sections-10k-bornes.json`.
Rejouer sans réseau : `python -m scripts.measure_sections_10k_bornes`.

| | résultat | seuil | issue |
|---|---|---|---|
| **B1** | NAVN 2026-04-02 refusé (1A et 1, `summary_only`) ; 0 autre refus sur 29 | NAVN seul | **passe** |
| **B2** | 0 refus sur 30 dépôts, donc 0 faux refus | 0 | **passe** |
| **B3** | 2 dépôts relus (NUE 2026 et 2025, 1A à 23 973 et 24 279) ; 0 manqué | 0 | **passe** |
| **B4** | 150 / 150 longueurs identiques à la relecture | 100 % | **passe** |
| **B5** | 7,37 s par 10-K en médiane, 28,3 s au pire | relevé | jeu hebdomadaire (C1 confirmé) |

**La règle entre dans R47-1a telle quelle.**

Ce que le panel a vraiment éprouvé, et ce qu'il n'a pas pu éprouver :

- **Le plancher épargne les vraies sections qui s'ouvrent sur un résumé** :
  MPWR (111 987 et 110 529, gel de R47-0) et AVGO (90 395 et 85 753, panel
  neuf) portent le mot `summary` dans leurs premiers paragraphes et ne sont
  pas refusés. Sans plancher, quatre faux refus sur quatre.
- **La détection n'a qu'un cas, NAVN** : aucun dépôt du panel neuf n'est mal
  borné, donc B2 n'a jugé que les faux refus. Les grandes capitalisations
  bornent bien ; une société récemment cotée (le cas de NAVN) est le terrain
  à surveiller. R47-1a range la cause par item, de sorte qu'un cas nouveau
  se voie dans le jeu, sans attendre une Phase 0.
- **NUE, relu à la main** : la section s'ouvre sur « Many of the factors that
  affect our business… », puis un risque par intitulé (surcapacité, cycle,
  concurrence…), 47 et 48 paragraphes, aucun résumé — normal sous 15 pages.
  L'Item 1 ne contient aucun paragraphe « risk factors ». Section courte et
  complète, pas un manqué. Plus petit 1A lu ailleurs : XOM 32 356.
- Aucun Item 1 au-dessus de 150 000 caractères sur le panel neuf (le plus
  gros : NUE 71 306) ; aucun débordement S3 (JPM : Item 7 à 414 433 pour un
  dépôt de 1 561 592).

**Trouvé en lisant, sans rapport avec la règle : un 10-K peut être
passagèrement illisible.** Au premier passage (vers 08:50 UTC), 7 titres sur
15 sont sortis en `AttributeError: 'NoneType' object has no attribute
'download'` : edgartools rend `None` pour le document principal quand la page
d'index ne vient pas, et l'erreur ne ressemble pas à une panne réseau. PG
s'est relu une minute après. Le 10-K 2025 de NUE est resté illisible quatre
fois de suite (08:55 à 09:00), puis s'est lu à 09:05. Conséquences pour
R47-1a : **un 10-K illisible est une ligne nommée** (accession, cause), qui se
relit au passage suivant ; il ne fait ni tomber le titre ni le job, et il ne
s'écrit jamais comme une section absente.

## 8. R47-1a — le jeu, rejoué contre les deux gels

Le job (`scripts/refresh_tenk_sections.py`, rangement
`app/services/tenk_sections.py`) range chaque item en `{"chars", "cause"}` :
`not_found`, `under_1000_chars` (§3) ou `summary_only` (§7.1). Le marqueur
`summary` se cherche dans les **160 premiers caractères** de chaque paragraphe,
ce que les gels gardaient : la règle jugée, pas une voisine.

- **La règle rejouée sur les 59 dépôts des deux gels** (29 de R47-0, 30 du
  panel neuf) : mêmes refus que `measure_sections_10k_bornes.refusal`, NAVN
  seul (test `test_the_rule_is_the_one_R47_0b_judged_on_all_59_filings`).
- **Le vrai job contre la vraie SEC**, au poste le 2026-11-24 vers 09:28 UTC
  (`python -m scripts.measure_sections_10k_job`, lecture seule) : EOG, NAVN, TTAN, ARDX, MPWR,
  NUE, AVGO, **13 dépôts sur 13 aux longueurs du gel, item par item, au
  caractère**. Le `--dry-run` sur EOG, NAVN, RIO, AIXA.DE, TTAN, ARDX sort en
  0 : NAVN `summary_only`, l'Item 7A d'EOG `under_1000_chars` (420 caractères,
  un renvoi), RIO zéro 10-K lu (20-F), AIXA.DE passé.
- **Coût** : 2,5 à 3,9 s par 10-K, sans `filing.text()` que la Phase 0 lisait
  en plus pour S3. Le jeu reste hebdomadaire.

## 9. R47-1b — la route, ce qu'elle sert et ce qu'elle pèse

`GET /api/v1/ticker/{symbol}/tenk-sections` et l'outil `ticker_tenk_sections`
ne lisent que les deux tables du jeu. Rejoué hors réseau sur les 30 titres des
deux gels (`python -m scripts.measure_sections_10k_payload`) :

- **Poids** : 1 813 octets (NAVN, un seul 10-K) à **2 293 au pire (JPM)**, la
  réponse entière avec les deux liens, les dates et les causes ; C2 (869 o)
  ne comptait que les volumes.
- **Écarts servis** : EOG 1A −4,1 %, ARDX 1A +10,5 %, MSFT 1A +17,8 %, RTX 1A
  −9,9 %, AAPL 1A +27,2 % — les chiffres du §5, au dixième.
- **Refus vus au format servi** : l'Item 7A est un renvoi sous 1 000
  caractères chez 8 titres sur 30 (EOG, JNJ, XOM, PG, CAT, NEE, KEX, JPM),
  le 1C de JPM aussi (172) ; NAVN refuse 1 et 1A et n'a pas de N−1.
- **Trouvé en mesurant** : un écart sous 0,05 % s'arrondissait en `-0.0`
  (KO 1C, AAPL 7A) ; servi `0.0`, testé sur les 30 titres.
