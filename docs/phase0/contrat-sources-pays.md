# R113 / P24-1 — le contrat de champ des quatre parseurs par pays

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de
la décision.

**Critères écrits AVANT toute lecture réseau.** Le premier commit de la branche
`lot/r113-contrat-sources-pays` les fige ; ce qui suit « Résultat » est écrit
après, et tout écart entre l'annonce et le fait est déclaré là plutôt que
corrigé ici.

## Ce qui est déjà tranché, et ce que ce lot ajoute

`docs/parallele/sources-pays.md` a mesuré l'**accès** : douze sources notées,
DBnomics écarté du chemin de la donnée (millésime d'avril 2025, **5,15 points
de PIB d'écart** avec le FMI sur la dette française 2030 ; client PyPI
**AGPLv3+**), et la forme retenue : **quatre parseurs, pas six clients** — un
SDMX 2.1 pour le FMI et l'OCDE, un JSON-stat pour Eurostat, deux lectures JSON
triviales pour la Banque mondiale et le Trésor américain.

**Ce lot n'ajoute aucune source et ne mesure plus l'accès. Il écrit le CONTRAT
DE CHAMP**, source par source, avant la première ligne de parseur :

1. **les noms et l'ordre des dimensions** — ce qui identifie une observation ;
2. **le format de période** — un millésime, un trimestre, une date ;
3. **la convention de valeur absente** — `null`, clé absente, chaîne vide, ou
   un code de statut à part ;
4. **l'unité ou la devise**, et **si la source en change** au fil d'une série.

## Pourquoi un `200` ne prouve rien, et c'est mesuré DEUX FOIS sur ce lot

C'est la leçon que la grille d'accès a déjà payée, et elle gouverne les
critères ci-dessous :

- **DBnomics** : `200` avec **121 octets** et `num_found: 0` — une absence
  servie comme un succès ;
- **les conditions d'utilisation du FMI** : `200` avec **392 octets de HTML
  vide** ;
- et dans l'autre sens, un **`404` qui dit exactement la même absence** qu'un
  de ces `200`.

Donc : **aucun contrôle de ce lot ne s'arrête au code HTTP.** Chaque lecture
doit se prononcer sur une **valeur connue**, pas sur un statut.

## Critères, et ce qui compte comme échec

- **C1 — les quatre contrats sont écrits, chacun adossé à une réponse réelle.**
  Pour chaque parseur : noms de dimensions, format de période, convention
  d'absence, champ d'unité. Un trait non mesuré s'écrit **« non mesuré »** et
  n'est pas déduit par analogie avec la source voisine — c'est la règle qui a
  fait ne pas totaliser sept notes sur douze dans la grille d'accès.
- **C2 — chaque lecture est jugée sur une VALEUR, jamais sur un `200`.** Le
  contrôle nomme la valeur attendue et la compare. Une réponse qui répond sans
  rien contenir doit sortir comme **échec**, pas comme succès.
- **C3 — la convention d'absence est MESURÉE sur un trou réel**, pas supposée.
  Il faut exhiber au moins une série où un point manque, et dire comment la
  source l'écrit. `null ≠ 0` : si la source écrit `0` là où elle ne sait pas,
  c'est un défaut à nommer, pas une valeur à relayer.
- **C4 — le SDMX est éprouvé sur les DEUX producteurs.** « Un parseur couvre le
  FMI et l'OCDE » est une hypothèse de la décision d'accès, pas un fait : si
  leurs réponses diffèrent sur un des quatre traits, le lot doit le dire et le
  parseur unique **tombe**. C'est le même piège que « même forme SDMX », déjà
  démenti une fois sur la Bundesbank, où le JSON était du SDMX **1.0** avec
  `dataSets` sous `data`.

## Ce que ce lot ne fait PAS, et les règles qui s'imposent à lui

- **Aucun parseur n'est écrit ici.** Le contrat d'abord ; le code au lot
  suivant. Écrire les deux ensemble reviendrait à mesurer la source avec
  l'outil qu'on est en train de bâtir sur elle.
- **Aucune aspiration en masse.** Le FMI l'interdit explicitement et ne nomme
  aucune licence : **une série par source, pas davantage**, et la mesure doit
  rester rejouable sans peser sur le producteur.
- **Aucun contournement de détection de robot.** La grille d'accès note un
  **403 anti-robot** sur les conditions d'utilisation d'`oecd.org`, rejoué
  quatre fois. Il reste **non lu** : on ne le contourne pas, on écrit qu'il
  n'est pas lu.
- **Aucune clé, aucun service payant.** L'API de l'ONU WPP exige un jeton :
  elle reste écartée.
- **Aucune donnée servie.** Ce lot ne branche rien sur le terminal.

## Résultat

**Lu le 2026-12-21.** Gel : `contrat-sources-pays.json`, rejouable par
`python -m scripts.measure_contrat_sources_pays`.

### C4 ÉCHOUE : le parseur SDMX unique ne tient pas

C'est le résultat principal, et il contredit la décision d'accès. Celle-ci
écrivait « **un parseur SDMX 2.1 couvre le FMI et l'OCDE** ». Mesuré, les deux
producteurs ne servent pas le même format :

| | FMI (`api.imf.org`) | OCDE (`sdmx.oecd.org`) |
|---|---|---|
| format | **XML** `StructureSpecificData` | **SDMX-JSON 1.0** |
| type servi | `…structurespecificdata+xml;version=2.1` | `…data+json; version=1.0` |
| le JSON | **500** (mesuré à la veille) | c'est le seul format |
| racine utile | `<Series>` puis `<Obs>` | `structure` **sous `data`** |
| dimensions | **7**, en ATTRIBUTS XML de `<Series>` | **14**, dans `structure.dimensions.observation` |
| une observation | `<Obs TIME_PERIOD="1980" OBS_VALUE="21.300088"/>` | clé `"0:0:0:…:0"` → tableau `[valeur, …indices d'attributs]` |
| la période | un attribut de l'observation | **la 14ᵉ dimension**, `TIME_PERIOD` |

Deux arborescences, deux façons d'identifier une observation, deux langages.
**Ce sont deux parseurs, pas un.** Le « `structure` sous `data` » est le même
piège que la Bundesbank, où « même forme SDMX » était faux et le JSON était du
SDMX **1.0** : c'est la deuxième fois que l'analogie de format se dément, et
c'est exactement pourquoi C4 avait été écrit.

### LE PIÈGE DU LOT : un `200` à 3 273 octets qui ne contient RIEN

La veille avait mesuré un **`400`** sur un mauvais ordre de dimensions au FMI
(`A.FRA.GGXWDG_NGDP` au lieu de `FRA.GGXWDG_NGDP.A`). Aujourd'hui, la même
requête rend :

```
http 200 | 3 273 octets | application/vnd.sdmx.structurespecificdata+xml;version=2.1
séries 0 | observations 0
```

**Le contrat d'erreur du producteur a changé** : un refus propre est devenu un
succès d'apparence substantielle. 3 273 octets et le bon type de contenu ne
ressemblent en rien à une absence — contrairement aux 121 octets de DBnomics.
C'est la **troisième** forme du même piège dans cette famille, et la plus
coûteuse.

**Conséquence, et c'est la clause centrale du contrat : un parseur de cette
famille ne doit JAMAIS conclure sur le code HTTP, ni sur la taille, ni sur le
type de contenu. Il compte les observations.** Zéro observation est une
absence, quel que soit le reste.

Et le symétrique est mesuré sur l'OCDE : une clé trop courte rend **`403` avec
50 octets** — `Not enough key values in query, expecting 13 got 9`. **Un `403`
qui n'est pas un refus d'accès mais une erreur de requête.** Le lire comme un
blocage ferait chercher la panne du côté des droits.

### Les quatre contrats de champ, mesurés

**FMI — SDMX 2.1, XML structure-specific.** Dimensions de série, dans cet
ordre : `COUNTRY`, `INDICATOR`, `FREQUENCY`, puis quatre champs de présentation
(`COUNTRY_UPDATE_DATE`, `OVERLAP`, `DECIMALS_DISPLAYED`, `SCALE`). **L'ordre de
la clé d'URL est `pays.indicateur.fréquence` et il n'est pas commutatif.**
Période : un millésime (`"1980"` → `"2031"`, prévisions comprises). Valeur :
`OBS_VALUE`, **une chaîne**. `COUNTRY_UPDATE_DATE` est servi au format
américain `9/25/2026`. Aucune unité ni devise dans la série : l'indicateur la
porte (`GGXWDG_NGDP` = pourcentage du PIB).

**OCDE — SDMX-JSON 1.0.** `structure` **sous `data`**. **14** dimensions
d'observation, `TIME_PERIOD` en dernier ; **8** attributs d'observation, dont
`UNIT_MULT` et `CURRENCY`. **L'unité est une DIMENSION (`UNIT_MEASURE`), pas un
attribut** — donc deux unités cohabitent dans un même jeu et une série lue sans
fixer cette dimension mélange des grandeurs. Observations : 15 680 pour deux
années sur un seul pays, soit **914 Ko** là où le FMI tient en 7 Ko.

**Eurostat — JSON-stat 2.0.** `class: "dataset"`, `updated: 2026-10-21`.
Dimensions dans `id`, ordonnées : `freq, unit, sector, na_item, geo, time`,
avec `size` en regard. Période : millésime. Unité **nommée en clair**
(« Percentage of gross domestic product (GDP) »). Valeur : `value` est un
**dictionnaire indexé par la position**, pas un tableau.

**Banque mondiale — JSON trivial.** Une **liste de deux** : en-tête
(`page`, `total`, `lastupdated`) puis les lignes. Huit champs par ligne, dont
`obs_status`, `unit` et `decimal`. Période : `date`, **une chaîne**.

**Trésor américain — JSON trivial.** `data`, `meta`, `links`. Période :
`record_date` au format ISO (`2026-12-17`). **Tous les montants sont servis en
CHAÎNES** (`"40859375553777.73"`), y compris les entiers de calendrier : un
parseur qui les lit comme des nombres se repose sur la conversion implicite de
son langage.

### C3 : trois conventions d'absence, et deux sont OPPOSÉES

France n'a aucun trou sur les cinq séries principales. Il a donc fallu en
**exhiber** ailleurs, sinon le critère était supposé et non mesuré.

| source | ce que la source fait d'un point manquant |
|---|---|
| **Banque mondiale** | **la ligne EXISTE**, `value: null`, et `obs_status` reste une chaîne **vide** — il n'explique rien. 31 lignes nulles sur 66 (dépense d'éducation, France) ; 58 sur 66 (PIB, Soudan du Sud) |
| **Eurostat** | la période existe dans `time.category.index` mais son index est **ABSENT de `value`** : **20 valeurs pour 51 périodes** (PIB, Monténégro) |
| **FMI** | l'observation **n'est pas servie du tout** : la série est plus courte. Soudan du Sud **2012→2031**, Syrie **1990→2010**, et **zéro** année manquante entre les bornes |

**Les deux premières se contredisent, et chacune porte son propre piège :**

- compter les **lignes** de la Banque mondiale **surestime la couverture** : 66
  lignes dont 58 vides se lisent comme 66 points ;
- zipper le `value` d'Eurostat sur la liste des périodes **décale toute la
  série** — 20 valeurs posées sur 51 années attribueraient chaque chiffre à une
  mauvaise année, et le résultat resterait parfaitement plausible. L'indexation
  **doit** passer par `str(index[période])`.

Aucune des trois sources n'écrit `0` là où elle ne sait pas : la doctrine
`null ≠ 0` tient côté producteur.

### Les écarts à ce qui était annoncé, déclarés et non corrigés plus haut

1. **Trois séries lues chez le FMI, pas une.** Les critères s'imposaient « une
   série par source » ; C3 exigeait un trou réel, et la France n'en a pas.
   France, Soudan du Sud et Syrie : trois séries ne sont pas une aspiration en
   masse, mais cela dépasse ce qui était écrit, donc c'est dit ici.
2. **La valeur de la Banque mondiale a BOUGÉ depuis la grille d'accès** : PIB
   France 2025 servi à **3 379 842 729 586,78** contre 3 366 315 927 447,33 le
   mois dernier, `lastupdated: 2026-12-16`. Une révision, pas une erreur — mais
   elle interdit d'épingler une valeur de cette source dans un test.
3. **Les conditions d'utilisation de l'OCDE restent NON LUES** — `403`
   anti-robot sur `oecd.org`, **non contourné**. C'est écrit, pas résolu.

### Rejouer

```bash
python -m scripts.measure_contrat_sources_pays
```
