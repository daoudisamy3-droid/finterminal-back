# Phase 0 du lot 12-2 — reconnaître une rubrique du 8-K dans un titre de presse

**Protocole écrit et commité AVANT toute lecture du fil et des dépôts**
(2026-11-25). La sonde : `python -m scripts.measure_actualites_rubriques`, qui
relit deux gels — le fil `docs/phase0/actualites-rubriques-fil.json` (figé par
le MCP) et les 8-K `docs/phase0/actualites-rubriques-8k.json` (figés par
`--fetch` depuis la SEC) — et écrit `docs/phase0/actualites-rubriques.json`.
Sans `--fetch` : aucun réseau, aucune base, aucun aléa, rejouable au bit près.

## 0. La question

12-1 a fixé la liste fermée : **24 rubriques** du formulaire 8-K (sections 1
à 5, `docs/sources/sec-form-8-k.md`). Le formulaire nomme les événements mais
ne donne aucun mot qui les reconnaisse dans un titre de presse. Le lot interdit
qu'une lecture humaine ou un modèle décide de quoi parle un article. Reste une
règle mécanique, dont la justesse doit se mesurer **sans lire les articles**.

**Le juge** : les 8-K que l'émetteur a lui-même déposés, avec les rubriques
qu'il y a cochées. Un titre classé « 5.02 » est juste si l'émetteur a déposé
un 8-K portant la rubrique 5.02 autour de la date de l'article. C'est la SEC
qui tranche, pas un lecteur.

## 1. Les mots, fixés avant lecture : ceux du formulaire

Aucun mot n'est tiré d'un titre de presse : c'est la seule façon pour qu'aucun
panel n'ait vu naître la règle. Pour chaque rubrique, ses mots sont ceux de son
**titre publié** (colonne « titre publié » de `docs/sources/sec-form-8-k.md`) :

1. clé `nfkc_casefold_espaces` du lot 11d (`label_key`), puis découpe sur tout
   ce qui n'est pas une lettre `a-z` ;
2. retirer les mots de moins de 3 lettres et cette liste fermée de mots-outils :
   `the and for under with that from its into` ;
3. **singulier** : un mot de 5 lettres et plus finissant par `s` mais pas par
   `ss` perd ce `s` (`directors` → `director`, `results` → `result`) ;
4. retirer les mots présents dans les titres de **3 rubriques ou plus** sur 24
   (`material`, `registrant`, `change` : ils ne distinguent rien). Le décompte
   est fait par la sonde, pas à la main.

Un titre de presse se normalise de la même façon (étapes 1 et 3), **après
retrait des mots du nom court de l'émetteur** : sans ce retrait, chaque titre
sur Reliance (RS) porterait le mot `reliance` de la rubrique 4.02
(« Non-Reliance on Previously Issued Financial Statements… »).

**Deux variantes, déclarées ici, jugées chacune** :

- **V1** — le titre est classé dans la rubrique X s'il porte **au moins un**
  mot de X ;
- **V2** — **au moins deux mots distincts** de X.

Un titre peut être classé dans plusieurs rubriques ; chaque couple (titre,
rubrique) est une classification.

## 2. Le panel, fixé avant lecture : neuf et choisi par une règle

- Les positions ouvertes de `portfolio_summary` et la watchlist au 2026-11-25,
  **plus le premier pair** servi par `ticker_peers` de chacun, dédoublonnés.
- Ne restent que les **déposants de 8-K** : un symbole sans suffixe de place,
  présent dans `company_tickers.json` de la SEC, avec au moins un 8-K dans ses
  365 derniers jours de dépôts. Les autres sont nommés, hors couverture.
- Le nom de l'émetteur est le champ `name` de ses `submissions` SEC (même
  source pour tous, pairs compris) ; le nom court et le rattachement sont ceux
  de 12-0 (`docs/phase0/actualites-regles.md` §3 : R_nom OU R_symbole).
  **Seuls les articles rattachés sont classés** (12-0 §5.3).

Les mots viennent du formulaire et non d'un fil : le panel n'a pas vu naître
la règle. Il est quand même relu en deux moitiés, les symboles du portefeuille
et de la watchlist d'un côté, les pairs de l'autre (§5).

## 3. La lecture, fixée avant lecture

- **Fil** : `ticker_news(symbol, limit=30)` par le MCP, une fois par symbole ;
  figés par article `publishedDate`, `site`, `title`. La fenêtre réelle se
  mesure comme en 12-0 (§2) quand le fil est tronqué.
- **Dépôts** : `data.sec.gov/submissions/CIK##########.json` par la sonde
  (`--fetch`, contact déclaré du poste, `#339`). Figés : chaque formulaire
  `8-K` (les `8-K/A` reviennent sur un événement déjà déclaré et ne comptent
  pas), sa `filingDate` et ses `items`. Une erreur réseau se relit (5 essais
  à 30 s), et si elle reste la sonde sort en **3 sans rien écrire**.

## 4. Les mesures, fixées avant lecture

Pour un article de date `d` (date UTC de `publishedDate`) et une rubrique X,
**la fenêtre** est `[d − 7 j, d + 7 j]` : un 8-K se dépose dans les 4 jours
ouvrés qui suivent l'événement (jusqu'à 6 jours civils avec un week-end), et la
presse en parle avant (le communiqué) comme après (les commentaires).

- **M1 — volume** : couples classés, par variante et par rubrique.
- **M2 — justesse** : part des couples (article, X) dont la fenêtre contient
  un 8-K de l'émetteur portant X.
- **M3 — hasard** : un émetteur qui dépose souvent une rubrique la rend juste
  par hasard. Pour un couple (a, X), `b(a, X)` = part des articles rattachés du
  même symbole dont la fenêtre contient un 8-K portant X. Le hasard est la
  moyenne de `b` sur les couples classés ; **l'apport = justesse − hasard**.
- **M4 — rappel (descriptif)** : parmi les rubriques des 24 déposées par un
  symbole entre son article le plus ancien et la date de lecture, la part
  qu'au moins un article rattaché classé dans cette rubrique encadre à
  ± 7 jours.
- **M5 — non classés** : part des articles rattachés qu'aucune rubrique ne
  prend.

## 5. Les critères, fixés avant lecture

Une variante est **servable** si, sur le panel entier :

- **C1** : au moins **20 couples** classés ;
- **C2** : justesse **≥ 0,70** ;
- **C3** : apport **≥ 0,30** (la règle fait mieux que « cette rubrique est
  souvent déposée autour des articles »).

Les deux moitiés du panel (§2) sont servies à part, sans critère : elles disent
si le verdict tient d'un côté seulement.

**Verdict** :

- une variante servable → 12-3 code le module pur avec elle (V2 si les deux le
  sont : la plus étroite) ;
- aucune → la reconnaissance par titre **n'est pas servable**, 12-3 passe
  `BLOQUÉ`, et **aucune troisième règle ne s'écrit sur ce panel** (doctrine,
  R18-0c). Le lot 12 se rabat alors sur ce que la mesure aura montré : les
  rubriques que l'émetteur a déclarées lui-même, servies par `/filings`.

## 6. Les limites, nommées avant lecture

- **Un avant-papier compte juste** : « ce qu'il faut attendre des résultats de
  jeudi » classé 2.02 tombe dans la fenêtre du 8-K de jeudi. La justesse
  mesure « un 8-K de cette rubrique encadre l'article », pas « l'article
  annonce l'événement ».
- **Un événement déclaré en 7.01 ou 8.01** (hors liste, 12-1) compte faux
  même si l'article en parle bien : un rachat d'actions se déclare souvent en
  8.01.
- **Le fil est américain** (12-0 §5.2) ; la liste aussi.
- La justesse d'un panel de quelques symboles sur 30 jours **n'est pas** celle
  de toute la cote : le verdict le dit avec ses effectifs.

## 7. Résultats

Lecture faite le 2026-11-24 entre 23:52 et 23:58 UTC, **après** le commit du
protocole (`6fc4ea9`) — le protocole dit « au 2026-11-25 » en date de Paris ;
c'est la même nuit : 8-K par `--fetch` (contact déclaré du pilote), fil par
le MCP. `python -m scripts.measure_actualites_rubriques` rejoue tout depuis les
deux gels ; `tests/test_measure_actualites_rubriques.py` épingle les nombres
ci-dessous.

### 7.1 Le panel

Premiers pairs servis par `ticker_peers` : EOG → EPD, TMDX → IRTC, TTAN et
NAVN → ACIW, RS → RGLD, MPWR → ADI, KEX → MATX, ARDX → LXRX, RIO → BGL,
AIXA.DE → ELG.DE, 6525.T → 285A.T ; AIXA sort en 404 (hors univers).
**15 déposants de 8-K** (8 du portefeuille et de la watchlist, 7 pairs) ;
hors couverture : RIO et BGL (aucun 8-K en 365 jours : 6-K), AIXA (absent de
`company_tickers.json`), AIXA.DE, 6525.T, ELG.DE, 285A.T (suffixe de place).
400 articles servis, **216 rattachés**, 137 8-K sur 365 jours.

### 7.2 Verdict : aucune variante n'est servable

| variante | couples | justes | justesse | hasard | apport | C1 | C2 | C3 |
|---|---:|---:|---:|---:|---:|---|---|---|
| V1 (un mot) | 72 | 20 | **0,278** | 0,242 | **0,036** | tenu | tombe | tombe |
| V2 (deux mots) | 2 | 1 | 0,500 | 0,333 | 0,167 | tombe | tombe | tombe |

Moitiés (V1) : portefeuille et watchlist 32 couples, justesse 0,250, apport
0,015 ; pairs 40 couples, justesse 0,300, apport 0,053. **Le verdict tient des
deux côtés.** 161 articles rattachés sur 216 (74,5 %) ne sont classés nulle
part par V1, 214 (99,1 %) par V2. **La reconnaissance par titre n'est pas
servable : 12-3 passe `BLOQUÉ`, et aucune troisième règle ne s'écrit sur ce
panel.**

### 7.3 Ce que le verdict cache

Par rubrique (V1), le hasard calculé comme au §4 :

| rubrique | couples | justes | justesse | hasard |
|---|---:|---:|---:|---:|
| 2.02 résultats | 20 | 18 | 0,90 | **0,83** |
| 5.02 dirigeants | 2 | 2 | 1,00 | 0,42 |
| les douze autres | 50 | **0** | 0 | 0 |

- **Les résultats sont reconnus, mais le hasard en fait presque autant** : la
  presse parle d'un émetteur surtout autour de ses résultats, donc 83 % des
  articles rattachés tombent déjà dans la fenêtre d'un 8-K 2.02. La règle
  n'ajoute que 7 points.
- **Les mots génériques des titres du formulaire déclenchent à tort, 50 fois
  sur 50** : `sale` (3.02, « Unregistered Sales of Equity Securities ») prend
  chaque « Sales $203.005M Beat » (13 fois) ; `report` et `non` (4.02,
  « Non-Reliance… Audit Report ») prennent « Reports Third Quarter Results »
  et « Non-AI-Centric » (14 fois) ; `fiscal` et `year` (5.03) prennent
  « Full Year Outlook » et « Pivotal Year » (7 fois) ; `shareholder` et
  `director` (5.08) prennent un relèvement de dividende et une nomination. Le formulaire nomme
  des événements juridiques avec des mots de la langue courante de la presse
  financière.
- **Le rappel est bon sur ce qui se déclare souvent** : sur 11 rubriques
  déposées pendant les fenêtres lues, 9 sont encadrées par un titre classé
  dans la même rubrique (7 sur 8 pour 2.02, 2 sur 3 pour 5.02). Aucune autre
  rubrique des 24 n'a été déposée pendant les fenêtres lues : le panel ne dit
  rien de 1.01 ou 2.01 vus en vrai.
- **Le nom SEC change le rattachement de RS** : la SEC nomme l'émetteur
  « RELIANCE, INC. » (et non plus « Reliance Steel & Aluminum Co. », le nom de
  12-0), dont le nom court `reliance` rattache aussi Reliance Global Group,
  Reliance Worldwide et Reliance Industries — 12 articles rattachés au lieu
  de 2. Écrit, pas corrigé : la règle du §2 était fixée avant lecture.
  EPD garde `l.p` en fin de nom court (absent de la liste de 12-0) : 2 articles
  rattachés sur 30.

### 7.4 Ce que le lot 12 reçoit

Les rubriques qu'un émetteur coche lui-même dans ses 8-K sont déjà servies
par `/filings` (et `filing_alerts`) : c'est la seule source qui nomme un
événement du formulaire sans lecture. Le fil d'actualités reste servi tel quel,
rattaché à l'émetteur (12-0), **sans classement par rubrique**.
**Rouvrir 12-3 seulement si** un lexique de presse publié par un tiers
(liste de mots par type d'événement, citée avec sa page) existe, et se mesure
alors sur un panel neuf choisi par la même règle.
