# Phase 0 de R35 — le chiffre d'affaires par segment et par zone

Feuille : *Chiffre d'affaires par segment et par zone* (P3 · Fiche ticker ›
Fondamentaux · source « SEC Financial Statement and Notes · by_dimension »).
Note de la feuille : « Trou coûteux : les axes sont propres à chaque émetteur. »

Protocole écrit et poussé **avant** la sonde et avant toute lecture
(2026-11-17, pilote local, réveil de 10:18 UTC). Rien n'a été lu à la SEC pour
l'écrire : le poste n'y a pas accès (§4).

## 0. Ce qui est déjà servi, relevé dans le code avant la mesure

- Aucune route, aucun outil MCP ne sert un chiffre d'affaires découpé :
  `grep -rn -i -w "segments\?\|axis\|dimensions\?"` sur `app/mcp_tools_ticker.py`,
  `app/routes/ticker.py` et `app/routing.py` ne rend que deux commentaires sans
  rapport (le nombre d'actions « sans dimension par période »).
- Les faits XBRL servis (`xbrl_facts.py`) viennent de `companyfacts`, qui
  **ne porte aucun fait dimensionnel** : un découpage par segment ne peut pas
  sortir du bulk déjà lu. Il faut l'instance XBRL du dépôt annuel lui-même.
- Le dépôt sait déjà lire une instance par edgartools (5.49 dans le venv),
  derrière `EDGAR_IDENTITY` (`app/services/edgar.py`).

La question n'est donc pas « la SEC a-t-elle le découpage ? » mais **« sur les
titres suivis, le dernier dépôt annuel porte-t-il un chiffre d'affaires
découpé sur un axe que l'on peut nommer sans le deviner, et sous quelle forme
le servir ? »**

## 1. Panel (13 titres)

- Les titres cotés aux US des panels précédents (`ratios-solidite.md` §1,
  `metadonnees-cotation.md`) : `EOG`, `TMDX`, `TTAM`, `RS`, `MPWR`, `KEX`,
  `ARDX`, `CRWD` (10-K attendus) ; `RIO`, `NVO` (20-F, IFRS) ; `VOXR` (40-F).
- Deux témoins au découpage connu pour être riche : `AAPL` (produits et
  zones), `XOM` (segments amont / aval / chimie).
- Écartés, avec leur raison : `AIXA.DE` et `6525.T` ne déposent pas à la SEC.

Formulaire lu : le plus récent des dépôts annuels `10-K`, `20-F`, `40-F` du
titre, amendements exclus. Le formulaire retenu est figé avec le reste.

## 2. Ce qui est figé (`docs/phase0/segments-revenus-brut.json`)

Par titre : formulaire, date de dépôt, numéro d'accès, fin d'exercice, et
**tous** les faits dont le concept est un chiffre d'affaires :

- `us-gaap` : `Revenues`, `RevenueFromContractWithCustomerExcludingAssessedTax`,
  `RevenueFromContractWithCustomerIncludingAssessedTax`, `SalesRevenueNet`,
  `RevenuesNetOfInterestExpense` ;
- `ifrs-full` : `Revenue`, `RevenueFromContractsWithCustomers`.

Chaque fait garde son concept, sa période (début, fin), sa valeur, sa devise,
et **toutes** ses dimensions (axe → membre), plus le libellé du membre quand
l'instance en donne un. Rien n'est filtré au gel : le tri se fait à l'analyse,
donc se rejoue.

## 3. Critères, fixés avant la lecture

Classement des axes (le seul « dictionnaire » de la mesure, écrit ici et pas
découvert dans les données) :

| classe | axes |
|---|---|
| `segment` | `us-gaap:StatementBusinessSegmentsAxis`, `ifrs-full:SegmentsAxis` |
| `zone` | `srt:StatementGeographicalAxis`, `ifrs-full:GeographicalAreasAxis` |
| `produit` | `srt:ProductOrServiceAxis`, `ifrs-full:ProductsAndServicesAxis` |
| `propre` | tout autre axe (axe de l'émetteur, `srt:ConsolidationItemsAxis`…) |

« Exercice courant » = la période d'environ un an (330 à 400 jours) qui finit
à la date de fin d'exercice du dépôt.

- **C1 — couverture (décide s'il y a une route).** Un titre est couvert s'il
  porte, sur l'exercice courant, au moins deux faits de chiffre d'affaires à
  **une seule** dimension sur un axe `segment` ou `zone`. **Passe à 9 titres
  sur 13 ou plus.** Sinon R35 se clôt « refusé sur mesure » : le trou n'est pas
  comblé par une source qui ne le comble pas.
- **C2 — additivité (décide si l'on montre une somme).** Pour chaque couple
  titre × axe standard couvert : la somme des membres comparée au fait
  consolidé (même concept, même période, aucune dimension). Additif si l'écart
  est ≤ 1 %. **Si moins de 80 % des couples sont additifs, la route sert les
  membres tels que publiés et ne calcule jamais de somme ni de part** ; la
  différence est servie comme un écart nommé, jamais répartie.
- **C3 — axes propres.** Nombre de titres dont le SEUL découpage de l'exercice
  courant est sur un axe `propre`. Au-dessus de 2, la route doit servir les
  axes propres avec leur nom d'axe tel quel (jamais rangés de force dans
  « segment » ou « zone ») ; sinon ils restent hors de la v1, comptés.
- **C4 — faits croisés.** Nombre de faits à deux dimensions ou plus (segment ×
  produit, par exemple). Hors v1 si aucun titre n'a son SEUL découpage là.
- **C5 — profondeur.** Nombre d'exercices découpés que porte le dernier
  dépôt (attendu : 3 pour un 10-K, 3 pour un 20-F IFRS). Si au moins 9 titres
  ont 3 exercices, un seul dépôt par titre suffit à la route.
- **C6 — taille.** Taille JSON compacte (`separators=(",", ":")`) des faits à
  une dimension sur axe standard, tous exercices, au pire titre. **Sous
  50 000 octets** : servie d'un bloc ; au-dessus, la route se pagine par
  exercice.
- **C7 — libellés.** Part des membres dont l'instance donne un libellé lisible.
  Sous 90 %, le front ne peut afficher que le nom technique du membre : à dire
  dans la PR de R35-2.
- **C8 — IFRS.** `RIO` et `NVO` lus à part : couverts ou non, et sur quel axe.
  Un 20-F IFRS non couvert ne fait pas échouer C1 à lui seul, mais il se dit.

## 4. Pourquoi la lecture n'est pas faite dans ce réveil

`www.sec.gov` refuse un client qui ne déclare pas de contact (mesuré au lot
12-0, le 2026-11-15) et le pilote n'en a pas : ni `EDGAR_IDENTITY` ni
`SEC_EDGAR_USER_AGENT` sur le poste, et la règle est de ne pas y mettre
l'adresse de Daoudi sans son accord. L'accord est demandé dans le ticket
`arbitrage` `#339`. La sonde sort en **3** sans rien écrire tant qu'aucune des
deux variables n'est posée.

Commande, sur le poste, une fois une des deux variables posée :

```
.venv/Scripts/python -m scripts.measure_segments_revenus --fetch
```

puis, sans réseau, `python -m scripts.measure_segments_revenus` relit le gel
et rend C1 à C8 dans `docs/phase0/segments-revenus.json`.

## 5. Résultats

Lu le **2026-11-23 à 22:10 UTC** depuis le pilote local (contact SEC posé sur
le poste, `#339`), code 0, 13 titres sur 13 ont répondu. Gel :
`docs/phase0/segments-revenus-brut.json` (513 Ko), analyse :
`docs/phase0/segments-revenus.json`. Le contact déclaré n'apparaît ni dans le
gel, ni dans l'analyse, ni dans la sortie de la sonde (0 « @ »).

| titre | formulaire | dépôt | couvert | axes de l'exercice courant |
|---|---|---|---|---|
| EOG | 10-K | 2026-02-24 | oui | segment (3), produit |
| TMDX | 10-K | 2026-02-24 | **non** | 1 segment ; zone seulement croisée |
| TTAM | 20-F | 2026-03-24 | **non** | produit ; segments seulement croisés |
| RS | 10-K | 2026-02-26 | **non** | 1 segment ; zone seulement croisée |
| MPWR | 10-K | 2026-02-27 | oui | zone (8) |
| KEX | 10-K | 2026-02-17 | oui | segment (2), propre |
| ARDX | 10-K | 2026-02-19 | oui | zone (3), 1 segment, produit |
| CRWD | 10-K | 2026-03-05 | oui | zone (4), produit |
| RIO | 20-F | 2026-02-19 | oui | zone (10), 1 segment, produit, 3 propres |
| NVO | 20-F | 2026-02-04 | oui | segment (2), zone (6, imbriquée) |
| VOXR | 40-F | 2026-03-30 | **non** | aucun (2 faits, consolidés) |
| AAPL | 10-K | 2026-11-03 | oui | zone (3), produit, propre |
| XOM | 10-K | 2026-02-18 | **non** | propres ; segments seulement croisés |

### 5.1 Un défaut de lecture trouvé et corrigé avant de conclure

edgartools rend **un même fait une fois par tableau où il paraît**. La
première analyse comptait ces doublons : **C1 sortait à 9/13 (« passe »)**,
parce que RS — un seul segment, rendu deux fois — passait pour « deux
membres », et C2 sortait KEX non additif à +100 % (ses deux segments rendus
deux fois). L'analyse retire désormais le doublon (même concept, même
période, mêmes dimensions, même valeur ; deux membres distincts de même
valeur restent deux). Le gel, lui, garde tout. Test :
`test_a_fact_repeated_by_the_instance_counts_once`.

C4 était aussi mal calculé : il ne signalait un titre que s'il n'avait
**aucun** fait à une dimension, si bien qu'XOM (faits à une dimension sur
`ConsolidationItemsAxis` : total des segments, siège, éliminations) échappait.
Recalculé selon le protocole : le seul découpage segment ou zone est croisé.

### 5.2 Les critères

- **C1 — 8/13 : ÉCHOUE** (seuil 9, fixé avant la lecture). Non couverts :
  TMDX, RS (un seul segment, leur zone n'existe que croisée avec lui), TTAM,
  XOM (segments publiés seulement croisés), VOXR (le 40-F ne porte que le
  consolidé). **R35-1 et R35-2 ne se codent pas** sur ce protocole.
- **C2 — 8/9 additifs (89 %)** : une somme pourrait être servie. Le seul non
  additif est NVO par zone (+44 %) : ses zones sont **imbriquées**
  (International = EUCAN + Emerging Markets + APAC + Chine, 135 898 M DKK),
  donc une somme naïve compterait deux fois. Un écart ≤ 1 % ne prouve pas
  l'absence de hiérarchie ailleurs : à vérifier si R35 rouvre.
- **C3** — seul XOM n'a qu'un axe propre à une dimension ; 1 ≤ 2 : les axes
  propres resteraient hors v1.
- **C4 — 4 titres n'ont leur découpage que croisé** : RS, TMDX, TTAM, XOM.
  Le protocole disait « hors v1 si aucun titre n'a son SEUL découpage là » :
  la condition est fausse, quatre fois.
- **C5 — 10/13** ont trois exercices découpés : un dépôt par titre suffirait.
- **C6 — 6 774 octets au pire (RIO)** : un seul bloc.
- **C7 — 133/133** membres libellés.
- **C8** — RIO couvert (zone, 10 membres), NVO couvert (segment et zone).

### 5.3 Ce que la mesure ne tranche pas

Si l'on comptait aussi les découpages **croisés**, RS et TMDX seraient
découpés par zone (RS : États-Unis 13 430 M$, hors États-Unis 865 M$),
TTAM par segment (Floride 1 024 M$, Mid-Atlantic 640 M$), XOM par segment ×
zone (quatre segments, deux zones, éliminations inter-segments à part) :
**12/13**, VOXR seul resterait vide. Mais ce critère serait écrit **après**
avoir vu les données, et les faits croisés d'XOM ne se somment pas sans ses
éliminations. Rouvrir R35 sur cette base est un choix de produit, posé à
Daoudi dans un ticket `arbitrage` ; par défaut, R35 reste fermé.

## 6. R35-0b — la règle amendée, jugée sur un panel neuf

Daoudi a répondu « Oui » à `#519` le 2026-11-24 à 07:07 UTC : option **B**,
rouvrir en lisant aussi les découpages croisés, servis tels que publiés,
jamais sommés. Mais la règle amendée a été écrite **après** avoir vu les
treize dépôts du §5 : elle ne peut pas être jugée sur eux. Ce paragraphe est
écrit et poussé **avant** toute lecture du panel neuf (2026-11-24, réveil de
07:10 UTC) ; rien de ce panel n'a été lu pour l'écrire. La seule lecture faite
avant est un fait croisé d'XOM (panel du §5), pour connaître les clés que rend
edgartools : `full_dimension_label` y porte un libellé par axe — et le membre
`country:US` y est libellé « Pension Benefits - U.S. », d'où K5.

### 6.1 La règle amendée

Un titre est **couvert** si, sur l'exercice courant (§3), ses faits de chiffre
d'affaires dédoublonnés (§5.1) portent **au moins deux membres distincts d'un
même axe `segment` ou `zone`**, que ces faits aient une seule dimension ou
plusieurs. Un fait est **servi** s'il porte au moins un axe `segment` ou `zone`
(seul ou croisé), sur n'importe quel exercice annuel du dépôt.

### 6.2 Panel neuf, fixé par une règle et non choisi

Le panel de `scripts/measure_trimestriels_10q_apparies.py` (douze titres US
tirés par secteur pour une autre mesure), **XOM retiré** (déjà lu au §5),
plus `TTAN` (watchlist, jamais lu ici), plus les trois ADR de
`scripts/measure_ttm_non_us.py` qui ne sont pas déjà au §5 (`SAP`, `TM`,
`SHEL`, dépôts 20-F) : **15 titres** —
`NAVN MSFT JNJ PG HD CAT NUE NEE PLD VZ JPM TTAN SAP TM SHEL`.
Même formulaire, mêmes concepts, mêmes classes d'axes qu'aux §1 à §3.

### 6.3 Critères, fixés avant la lecture

- **K0 — fidélité.** La règle amendée, rejouée sans réseau sur le gel du §5,
  rend **12/13, VOXR seul non couvert** — ce qui a été dit à Daoudi sur `#519`.
  Sinon le code n'applique pas la règle annoncée : on s'arrête.
- **K1 — couverture, sur le panel neuf (décide s'il y a une route).** **Passe à
  11 titres sur 15 ou plus** (73 %, au-dessus des 9/13 = 69 % du §3). Sinon
  R35 se clôt refusé sur mesure, malgré l'option B, et on le dit à Daoudi.
- **K2 — croisés seulement.** Les titres du panel neuf couverts par la règle
  amendée et pas par celle du §3 : nommés. C'est ce que l'option B apporte.
- **K3 — taille.** JSON compact des faits servis (concept, début, fin, valeur,
  devise, dimensions, libellé complet), tous exercices, au pire titre des deux
  gels. **Sous 50 000 octets** : un bloc ; sinon la route se pagine par
  exercice, et le pire exercice seul doit passer sous 50 000.
- **K4 — libellés.** Part des faits servis du panel neuf dont
  `full_dimension_label` est présent, se découpe en autant de parties que le
  fait a de dimensions, et dont aucune partie n'est un nom technique (`xxx:`
  ou un mot finissant par `Member`). **≥ 90 %** : la route sert ce libellé ;
  sinon elle ne sert que les noms techniques, et le front le dit.
- **K5 — libellés stables.** Couples (axe, membre) d'un même titre qui
  reçoivent **deux libellés différents ou plus** parmi les faits servis. Si plus
  de **5 %** des couples du panel neuf sont dans ce cas, le libellé par membre
  ne se sert pas tel quel : la route sert le nom technique du membre, et le
  libellé complet seulement comme texte du fait.
- **K6 — lignes de rapprochement.** Titres dont les faits servis portent un
  axe `srt:ConsolidationItemsAxis` ou un membre d'élimination
  (`…Elimination…`) : nommés. Ces lignes se servent telles quelles avec leur
  axe ; aucun total n'est recalculé (option B).
- **K7 — devise.** Titres dont les faits servis portent plus d'une devise :
  nommés (une devise par fait est servie de toute façon).

Commande, sur le poste (contact SEC posé) :

```
.venv/Scripts/python -m scripts.measure_segments_croises --fetch
```

puis, sans réseau, `python -m scripts.measure_segments_croises` relit les deux
gels et rend K0 à K7 dans `docs/phase0/segments-croises.json`.

### 6.4 Résultats

Lu le **2026-11-24 à 07:16 UTC** depuis le pilote local, code 0, 15 titres sur
15 ont répondu, aucune erreur. Gel : `docs/phase0/segments-croises-brut.json`
(803 Ko, 0 « @ » : le contact déclaré n'y est pas).

| titre | formulaire | couvert (§6.1) | couvert (§3) | faits servis | dont croisés | octets |
|---|---|---|---|---|---|---|
| NAVN | 10-K | oui | oui | 9 | 0 | 2 321 |
| MSFT | 10-K | oui | oui | 15 | 0 | 4 401 |
| JNJ | 10-K | oui | oui | 486 | 474 | **221 993** |
| PG | 10-K | oui | **non** | 21 | 21 | 6 904 |
| HD | 10-K | oui | oui | 72 | 60 | 24 821 |
| CAT | 10-K | oui | oui | 174 | 150 | 67 993 |
| NUE | 10-K | oui | **non** | 18 | 18 | 6 753 |
| NEE | 10-K | **non** | non | 0 | 0 | — |
| PLD | 10-K | oui | **non** | 42 | 42 | 16 954 |
| VZ | 10-K | oui | **non** | 66 | 66 | 28 138 |
| JPM | 10-K | oui | oui | 24 | 9 | 6 607 |
| TTAN | 10-K | **non** | non | 0 | 0 | — |
| SAP | 20-F | oui | oui | 127 | 100 | 60 944 |
| TM | 20-F | oui | oui | 42 | 30 | 12 931 |
| SHEL | 20-F | oui | oui | 51 | 18 | 14 227 |

- **K0 — passe** : 12/13 sur le gel de R35-0, VOXR seul non couvert.
- **K1 — 13/15 : passe** (seuil 11). Non couverts : NEE (seul axe
  `dei:LegalEntityAxis`, ses filiales), TTAN (axe produit seulement). **R35-1
  se code.** Sous la règle du §3, le panel neuf aurait donné 9/15 (60 %).
- **K2** — PG, NUE, PLD, VZ ne sont couverts que par leurs faits croisés :
  4 titres sur 15, comme RS, TMDX, TTAM et XOM au §5.
- **K3 — échoue.** Au pire titre, JNJ : 221 993 octets tous exercices, **74 028
  pour un seul exercice**, au-dessus des 50 000 même paginé. La cause est
  unique : 237 faits à **quatre** dimensions (produit × zone × segment ×
  sous-segment, chaque médicament aux États-Unis et hors États-Unis). Relevé
  **après** lecture, donc informatif : JNJ, un exercice, faits à trois
  dimensions au plus = **33 656 octets** ; tout autre titre des deux gels tient
  sous 25 000 par exercice (CAT 22 668, SAP 23 972).
- **K4 — passe** : 1 132 faits servis sur 1 147 ont un libellé complet lisible
  (98,7 %).
- **K5 — passe au chiffre** (4 couples instables sur 186, 2,2 %), **mais la
  relecture trouve deux libellés faux que le critère ne voit pas** : chez PLD,
  l'axe géographique est nommé « Europe [Member] » dans chaque fait (les
  quatre couples instables le portent, plus « , Investment » : un segment
  sans nom d'axe) ; chez XOM (§6), `country:US` est libellé « Pension Benefits
  - U.S. ». Un libellé d'edgartools peut être stable et faux.
- **K6** — 10 titres sur 15 ont des lignes de rapprochement (axe
  `ConsolidationItemsAxis` ou élimination) : CAT, HD, JNJ, JPM, NUE, PG, PLD,
  SHEL, TM, VZ. Elles se servent telles quelles, aucun total recalculé.
- **K7** — aucun titre à plusieurs devises.

### 6.5 Ce que R35-1 en reçoit

1. La règle du §6.1 sert la route : un titre est découpé s'il a deux membres
   d'un même axe segment ou zone sur l'exercice courant, seuls ou croisés.
2. **Par exercice** (K3), dernier exercice par défaut. Les faits à **quatre
   dimensions ou plus** sont **comptés, pas listés** par défaut (comme les
   images des 6-K en R45-1a) : borne posée après lecture sur un titre sur 28,
   à revérifier au code sur le payload servi.
3. **Chaque dimension sert son axe et son membre techniques** à côté du
   libellé ; le nom de l'axe affiché vient de notre classe (segment, zone,
   produit, propre), jamais du libellé d'edgartools (K5 : PLD, XOM).
4. Jamais de somme ni de part ; les lignes de rapprochement (K6) gardent leur
   axe.

### 6.6 Relevé en écrivant R35-1a : la borne « quatre dimensions » ne tient pas

Le §6.4 disait « tout autre titre des deux gels tient sous 25 000 par
exercice ». **C'est faux pour NVO** : `worst_year_bytes` n'était calculé que
sur le panel neuf, et le gel de R35-0 n'entrait dans K3 qu'en total. Rejoué
sur les deux gels (forme de K3, pire exercice, selon le nombre de dimensions
gardées) :

| dimensions ≤ | NVO | JNJ | CAT | XOM | pire autre |
|---|---|---|---|---|---|
| 1 | 1 546 | 1 033 | 1 760 | 0 | 2 531 (SHEL) |
| 2 | 12 227 | 8 116 | 11 041 | 2 792 | 6 886 (HD) |
| 3 | **64 315** | 33 656 | 22 668 | 12 908 | 9 380 (VZ) |
| tout | 64 315 | **74 028** | 22 668 | 12 908 | 23 972 (SAP) |

NVO porte **168 faits à trois dimensions** par exercice (médicament × zone ×
segment : Ozempic aux États-Unis, 88 467 M DKK en 2025). Lu par le vrai job le
2026-11-24 (`python -m scripts.measure_segments_poids NVO JNJ XOM`, libellés compris, forme
servie) : NVO 2025 **93 397 octets** tout compris, **16 679** à deux dimensions
au plus ; JNJ 2025 83 376 / 37 474 à trois / 8 844 à deux ; XOM 18 768 / 3 828.

Conséquence : **le jeu (R35-1a) garde tous les faits** et compte chaque
exercice par nombre de dimensions ; **la règle de ce que la route liste par
défaut se fixe en R35-1b**, avant d'écrire la route, sur ces nombres. Une
borne à deux dimensions tient tous les titres des deux gels sous 17 000
octets ; elle masquerait par défaut 6 faits sur 9 de TMDX et 32 sur 43 d'XOM,
servis sur demande et comptés.

Le vrai job, rejoué au poste le 2026-11-24 sans écrire (`--dry-run`) : NVO
654 faits (41,2 s), EOG 28 (0,9 s), RIO 45 (22,4 s), VOXR dépôt lu et non
découpé, AIXA.DE passé — les comptes des gels.

### 6.7 Fixé en R35-1b, avant la route : ce qui se liste par défaut

Relu le 2026-11-24 sur les deux gels (dernier exercice de chacun des 25 titres
découpés, `assemble` puis la forme servie, JSON compact, sans les libellés
complets que les gels n'ont pas) :

| borne (dimensions ≤) | pire titre | octets | titres sans AUCUN fait listé |
|---|---|---|---|
| 1 | SHEL | 2 639 | **PG, NUE, PLD, VZ, TTAM** (et XOM : 0 sur 43) |
| **2** | NVO | **15 287** (16 679 avec libellés, §6.6) | aucun |
| 3 | NVO | 84 511 | aucun |
| tout | NVO | 84 511 (93 397 avec libellés) | aucun |

Une borne à une dimension rendrait vide le découpage des titres que l'option B
a fait entrer (K2) : elle est écartée. **Deux dimensions par défaut** : chaque
titre découpé liste au moins un fait, tous sous 17 000 octets. Le reste est
**compté** (`not_listed`, `by_dimensions`) et servi sur demande
(`max_dimensions`, 1 à 10) : tout compris, le pire exercice reste sous
100 000 octets, la demande n'a donc pas de plafond à elle. La classe d'axe est
servie **une fois par axe** (`axes`), pas par dimension : par dimension, NVO
(596 dimensions sur 2025) passerait 100 000. Testé par
`tests/test_revenue_segments_route.py`.
