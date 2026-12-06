# D111 — des déposants à jour gardent des actions de plus de 200 jours

## 1. Relevé

En D110-0 (`docs/phase0/capitalisation-perimee.md` §3, passage `market` du
**2026-12-04**) : 39 déposants (10-K / 10-Q d'août à novembre) servent des
actions de page de garde de plus de 200 jours, et **38** ont une page de garde
plus récente dans les jeux SEC « Financial Statement and Notes »
(`num.tsv`, `EntityCommonStockSharesOutstanding`). Exemples du gel :
`DUK` actions au 2026-04-30 (dernier 10-Q déposé le 2026-11-05), `NEE` et `SO`
au 2026-03-31, `PLD` au 2026-04-28. Depuis D110 (`#902`) ils sortent
`share_count_stale`, sans montant.

Lu dans le code (`scripts/refresh_discovery_metrics.py`) : les actions viennent
des cadres SEC `frames/dei/EntityCommonStockSharesOutstanding/shares` des
**trois trimestres civils clos** (`quarters_before(today, 3)` : au 2026-12-04,
`CY2026Q3I`, `CY2026Q2I`, `CY2026Q1I`), le plus récent d'abord, les suivants
ne complétant que les CIK absents.

Hypothèse de D110, **non mesurée** : déposants à plusieurs entités dont la
page de garde date ses actions par entité (fait à dimension), que le cadre
`frames` écarte.

## 2. Protocole (écrit et poussé AVANT toute lecture)

`scripts/measure_capitalisation_actions_entites.py`.

**Population S.** Les lignes du gel de D110-0
(`docs/phase0/capitalisation-perimee-gel.json`) servies `computed`, à actions
de plus de 200 jours au passage du 2026-12-04, dont l'émetteur est déposant
(même définition qu'en D110-0) : 39 attendues. **Population T** (témoin des
effets de bord) : les autres lignes `computed` du gel à CIK connu.

**Lectures, figées** dans `docs/phase0/capitalisation-actions-entites-gel.json` :

- jeux SEC 2026_08 à 2026_11 déjà sur disque (`mesures/fsn/`), pour chaque CIK
  de S : chaque fait `EntityCommonStockSharesOutstanding` d'un dépôt dont ce
  CIK est le déclarant (`sub.cik`) ou un co-déclarant (`aciks`) — `adsh`,
  forme, date de dépôt, `ddate`, valeur, `segments`, `coreg` ;
- cadres SEC `CY2026Q4I`, `CY2026Q3I`, `CY2026Q2I`, `CY2026Q1I` (une requête
  chacun, contact SEC lu dans l'environnement, jamais imprimé) : pour chaque
  CIK de S et de T, `val`, `end`, `accn`. Un cadre illisible : sortie 3,
  rien d'écrit.

**Mesuré sans critère** : pour chaque émetteur de S, la forme des faits de son
dernier dépôt (sans dimension ; `coreg` seul ; `segments`, et quel axe), et
dans quel cadre son dernier dépôt apparaît ou non. C'est ce qui confirme ou
réfute l'hypothèse de D110.

**Règles candidates** (une capitalisation d'aujourd'hui, pour la société du
symbole, sans une requête par émetteur) :

- **Sa** — le cadre du trimestre EN COURS passe en tête : `CY2026Q4I`, puis
  les trois clos. Coût : une requête de plus par passage.
- **Sb** — les jeux mensuels SEC : le fait du dernier dépôt où le CIK est
  déclarant (`sub.cik`), **sans `segments` ni `coreg`**, unique à sa date.
  Coût : un à quatre zips de 56 à 333 Mo par passage.

Aucune règle ne prend un fait à dimension ou à `coreg` : une entité qui n'est
pas celle du symbole ne prête jamais ses actions, et le membre d'un axe ne se
rattache pas à un symbole sans le deviner.

**Critères.**

- **C0** : la sonde retrouve, dans les jeux SEC, un fait plus récent que les
  actions servies pour au moins **35** des 38 émetteurs que D110-0 a vus.
  Sinon elle ne voit pas le cas relevé : rien de concluant.
- **C1** (par règle) : la règle rend, pour au moins **90 %** de S, une valeur
  datée de 200 jours au plus au 2026-12-04.
- **C2** (par règle, effets de bord) : sur T, parmi les émetteurs dont la
  règle changerait la valeur servie, au plus **1 %** sortent hors d'un
  facteur [0,8 ; 1,25] de la valeur servie (un écart plus grand sans split
  connu est le signe d'une autre entité ou d'une autre catégorie d'actions).
- **C3** : aucune valeur retenue ne vient d'un fait à dimension ou à `coreg`
  (vérifié ligne à ligne pour Sb ; pour Sa, le cadre ne sert que des faits
  sans dimension, à vérifier sur les `accn` de S).

**Décision écrite d'avance.** Sa passe C1 à C3 → elle est codée (D111-1).
Sa échoue et Sb passe → Sb n'est pas codée dans ce lot : son prix (un zip
mensuel par passage) se découpe en une ligne à part, mesure à l'appui. Les
deux échouent → rien à coder ; `share_count_stale` reste servi, à juste titre
tant qu'aucune source ne rend l'action de la société cotée, et la cause
mesurée s'écrit au §3.

## 3. Lecture (2026-12-06, 06:44 UTC)

Protocole poussé avant lecture (`83d386a`). Quatre cadres lus (`CY2026Q4I` :
438 sociétés, `Q3I` : 4 218, `Q2I` : 4 462, `Q1I` : 4 616), jeux SEC 2026_08 à
2026_11 relus sur disque. `capitalisation-actions-entites.json`, rejouable
depuis le gel sans réseau.

**Un défaut du lecteur, vu à la première lecture et corrigé avant la
seconde.** Les jeux « Notes » n'ont pas de colonne `segments` dans `num.tsv` :
la dimension y est `dimn` et `dimh`, que `dim.tsv` traduit. Lu absent, tout
fait passait « sans dimension » (première sortie : 22 dépôts « nus »). Les
critères n'ont pas bougé ; C0, C1 et la couverture de Sb sont identiques dans
les deux lectures, seule la forme décrite change.

| | valeur | seuil | |
|---|---|---|---|
| S (déposants à actions > 200 j) | 39 | | |
| T (témoin) | 2 985 | | |
| S avec un fait plus récent dans les jeux SEC | 38 | ≥ 35 | **C0 passe** |
| Sa (cadre en cours en tête) : valeur ≤ 200 j | 0 / 39 | ≥ 90 % | **C1 échoue** |
| Sa sur T : valeurs changées hors [0,8 ; 1,25] | 41 / 182 (22,5 %) | ≤ 1 % | **C2 échoue** |
| Sb (fait nu du dernier dépôt) : valeur ≤ 200 j | 31 / 39 (79,5 %) | ≥ 90 % | **C1 échoue** |

**Aucune règle retenue : rien à coder.** `share_count_stale` reste servi sur
ces lignes, à juste titre tant qu'aucune source lue par le passage ne rend
leurs actions à jour.

**La cause mesurée : l'API XBRL de la SEC n'a pas ingéré ces dépôts.** Le
dernier dépôt de chacun des 38 n'est dans **aucun** des quatre cadres ; pour
tous, le seul point servi est celui du 10-Q du premier trimestre
(`CY2026Q1I`, avril-mai). L'hypothèse de D110 (fait à dimension) n'explique
pas tout :

- **15** derniers dépôts n'ont que des faits nus (`AIV`, `CUBE`, `DLR`, `ETR`,
  `FRT`, `HIW`, `HPP`, `HUN`, `KRC`, `MAA`, `MPT`, `PLD`, `REG`, `SRE`, `UE`)
  et manquent quand même ;
- **16** ont un fait nu et des faits par entité (`LegalEntityAxis` : `AEP`,
  `CNP`, `D`, `DTB`, `DUK`, `EVRG`, `EXC`, `FE`, `LNT`, `NEE`, `OGE`, `OMF`,
  `PPL`, `RYN`, `SO`, `TXNM`) ;
- **7** n'ont que des faits par catégorie d'actions (`ClassOfStockAxis` :
  `AWX`, `BXBL`, `CTNT`, `FSUN`, `JEF`, `OPHC`, `TRUG`) — deux valeurs par
  date, aucune ne se rattache au symbole sans le deviner : Sb ne rend rien, à
  juste titre ;
- **1** (`EQS`) n'a aucun fait dans les jeux d'août à novembre.

Les 31 premiers ont **tous** au moins un co-déclarant (`aciks`). Mesuré hors
critère sur tout le périmètre (`scripts/measure_capitalisation_actions_entites_annexes.py`,
dépôts 10-Q / 10-K d'août à novembre portant un fait nu) : **4 870 / 5 059 (96,3 %)** des dépôts sans
co-déclarant sont dans un cadre, **32 / 92 (35 %)** de ceux qui en ont. Et la
base par société (`companyfacts`, relue à 06:50 UTC pour quatre émetteurs)
s'arrête au même point : `DUK` au 2026-04-30, `PLD` au 2026-04-28, `NEE` au
2026-03-31, `CTNT` au 2026-03-19 (le 10-K) — alors que les jeux mensuels portent leurs
10-Q de juillet et d'octobre. Une requête par émetteur à cette base ne rendrait
donc rien de plus que les cadres.

**Sa est en plus dangereuse sur le reste** : le cadre en cours ne couvre que
438 sociétés, et 41 des 182 valeurs qu'il changerait sortent d'un facteur
[0,8 ; 1,25] (`CTSO` × 0,05, `AMOD` × 12,9, `DBGI` × 12,7…). Regroupements
d'actions et symboles de bons y sont mêlés ; rien de cela n'est lu ici.

**Rouvrir seulement si** l'une de ces conditions est mesurée :

1. `companyfacts` de `DUK` (CIK 1326160) sert un point
   `dei/EntityCommonStockSharesOutstanding` postérieur au 2026-04-30 : la SEC
   a rattrapé ces dépôts, et D110 les rend sans code au passage suivant ;
2. une règle sur les jeux mensuels (Sb ou mieux) rend au moins 90 % de S sur
   un AUTRE mois de lecture — son prix (un zip de 56 à 333 Mo par mois) se
   chiffre alors dans sa propre ligne.
