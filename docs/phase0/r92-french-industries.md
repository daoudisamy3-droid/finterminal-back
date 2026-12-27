# R92 — les portefeuilles sectoriels de Kenneth French, transcrits

R78 (`#1081`, `docs/phase0/historiques-sectoriels.md`) a mesuré l'archive et
laissé la transcription à faire. Ce lot la fait. **Tout ce que R78 a tranché est
repris tel quel et n'est pas remesuré** :

- **la bibliothèque ne publie AUCUNE condition d'utilisation, seulement un
  copyright** — « Copyright 2026 Eugene F. Fama and Kenneth R. French ». On cite
  la source et ce copyright, et on ne les présente **jamais** comme une licence ;
- **French ne se raccorde pas aux ETF sectoriels** : ce sont des rendements de
  portefeuilles définis par code SIC, pas des cours, et le découpage diffère du
  GICS. Servi **à côté**, un portefeuille à la fois, absences en `null` ;
- **le passé se réécrit à chaque millésime CRSP** : le millésime se sert avec la
  série ;
- profondeur **1926-07** en mensuel, mais **pas pour toutes les colonnes** : dans
  les découpages 38, 48 et 49, `Gold`, `Guns`, `Soda`, `Hlth`, `Softw`, `Garbg`
  et `Water` commencent plus tard.

## Le fait qui dicte la forme, et il est déjà mesuré

R78 a pesé les payloads : **un portefeuille mensuel tient en 21 194 octets au
plus**, mais un découpage entier **ne passe pas** — 10 industries pèsent
**209 338 octets**, 12 en pèsent **251 249**, contre un plafond de 204 800.

> **La route ne peut donc pas servir « le découpage en 12 ».** Ce n'est pas un
> choix de confort, c'est la mesure de R78 qui ferme la porte.

## Critères, posés le 2026-12-27 AVANT toute écriture de code

### C1 — l'archive répond encore, et le millésime a-t-il bougé ?

R78 a lu la base **CRSP 202610** le 11/12/2026, dernière observation
**2026-10**. Une seule archive est relue — le découpage en 12, celui que la
vue sectorielle rapprocherait — et trois choses sont comparées : les octets, le
millésime, la dernière observation.

**Prédiction réfutable : le millésime a changé** (deux mois et demi ont passé, et
R78 mesurait déjà six semaines de retard). Si c'est le cas, c'est la
démonstration du point 4 de R78 — le passé se réécrit — et le millésime servi
n'est pas décoratif. S'il n'a pas bougé, c'est écrit aussi.

### C2 — un portefeuille à la fois, et la borne est dans la ROUTE

La route sert **un** portefeuille, nommé. Demander un découpage entier doit
**échouer avant tout travail**, en 422, avec la mesure de R78 dans le message —
jamais une réponse tronquée, jamais un refus muet.

**Prédiction réfutable : le portefeuille le plus lourd du découpage en 12, servi
seul depuis 1926-07, tient sous 204 800 octets.** La mesure de R78 dit 21 194 au
plus ; si notre enveloppe le fait dépasser, c'est notre enveloppe qui est en
cause et elle est corrigée.

### C3 — les absences sont des `null`, et elles sont COMPTÉES

`-99.99` et `-999` sont les marqueurs d'absence de la bibliothèque. Servis tels
quels, ils seraient lus comme des rendements de **−99,99 %** — un chiffre
plausible pour un portefeuille sectoriel en 1929 ou en 2008, et c'est ce qui le
rend dangereux.

**Chaque marqueur devient `null`**, est compté dans `coverage`, et le début réel
de la colonne — première valeur non marquée — est servi à côté du début du
fichier. **Prédiction réfutable : le début réel du portefeuille le plus tardif du
découpage en 48 n'est PAS 1926-07**, R78 ayant mesuré `Gold`, `Guns` et `Soda` à
1963-07.

### C4 — le copyright est SERVI, et jamais sous le nom d'une licence

La ligne de copyright est dans le payload, dans un champ qui ne s'appelle pas
`license`. Un test vérifie que **le mot « licence » n'apparaît nulle part** dans
la réponse de cette famille — même doctrine que l'absence de « détresse » dans
les scores de qualité, et même raison : un mot sert de garantie dès qu'il est
écrit.

### C5 — ce qui ne doit pas changer

- **Aucune donnée de rendement gelée dans le dépôt.** R78 s'en est tenu aux
  dates et aux comptes ; ce lot aussi. Le gel de test porte des **formes**, pas
  des valeurs.
- **Budget de débit propre.** La bibliothèque de Dartmouth n'est ni la SEC, ni
  FINRA, ni la CFTC : **un limiteur par fournisseur, sans exception de
  commodité**, et aucune limite n'étant documentée, on reste prudent.
- **Dégradation gracieuse** : archive muette → `source: "none"`, jamais un 500.
- **Le compteur d'outils MCP se relit dans `list_tools()`**, jamais ici : **142
  au 2026-12-27** (1 + 54 ticker + 87 data), et le relevé des assertions se fait
  **par valeur courante, sans filtrer**, puis à la lecture — c'est la seule forme
  qui n'a rien perdu, et elle a été payée quatre fois.

## Règle de décision, écrite avant de mesurer

- **Si C2 est réfuté**, la route se borne davantage (une fenêtre de dates) avant
  d'élargir le plafond. **On borne l'appelant, on ne desserre pas le budget.**
- **Si le millésime a changé (C1), on ne compare pas les valeurs** : R78 n'en a
  gelé aucune, et deux millésimes ne se recoupent pas valeur à valeur. On note le
  changement, c'est tout.
- **Aucun rapprochement avec les ETF sectoriels n'est servi**, même en champ
  dérivé. R78 l'a tranché, et un rapprochement « pour information » serait un
  raccordement de fait.

---

# Mesures — 2026-12-27

Protocole poussé au commit `2a545d26`, **avant toute écriture de code**. Deux
archives lues, 2 s entre les deux, en-tête générique `FinTerminal-research/1.0`,
aucune coordonnée transmise. Les fichiers sont tombés dans un répertoire vide à
eux, et aucun code du fournisseur n'a été exécuté.

## Le tableau des prédictions

| critère | ce que j'avais prédit | verdict |
|---|---|---|
| **C1** | le millésime a changé | **RÉFUTÉE** |
| **C2** | le portefeuille le plus lourd tient sous 204 800 octets | confirmée, **23 943** |
| **C3** | le portefeuille le plus tardif de 48 ne part pas de 1926-07 | confirmée, **1969-07** |

## C1 — le millésime n'a PAS bougé, et c'est contre ma prévision

| | 12 industries | 48 industries |
|---|---:|---:|
| HTTP | 200 | 200 |
| octets | **139 331** | 481 870 |
| type | `application/x-zip-compressed` | idem |
| `Last-Modified` | 2026-12-08 21:24:31 | 2026-12-08 21:24:19 |
| millésime | CRSP **202610** | CRSP **202610** |
| dernière observation | **2026-10** | **2026-10** |
| mois | 1 204 | 1 204 |
| colonnes | 12 | 48 |

R78 avait lu **CRSP 202610** et **2026-10** le 11/12/2026. Seize jours plus tard,
les deux sont inchangés — alors que les fichiers ont bien été republiés le
2026-12-08. J'annonçais un changement en invoquant les six semaines de retard
déjà mesurées ; **le retard ne prédit pas la cadence**. Il y a maintenant près de
deux mois entre la dernière observation et la lecture, et c'est précisément
pourquoi le millésime est servi : un lecteur qui compare deux de nos réponses
doit pouvoir voir qu'elles reposent sur la même base, ou non.

Un écart avec R78 est relevé sans être expliqué : il note « 178 487 octets au
11/12/2026 » pour « l'archive », nous mesurons **139 331** pour celle des 12
industries. Les deux chiffres ne portent probablement pas sur le même fichier —
R78 en a lu seize — et **aucune des deux mesures n'est corrigée sur une
supposition**.

Le copyright est identique dans les deux fichiers, mot pour mot :

> `Copyright 2026 Eugene F. Fama and Kenneth R. French`

Et **rien d'autre** : aucune condition d'utilisation, comme R78 l'avait tranché.

## C2 — la borne tient, avec deux ordres de grandeur de marge

| | taille servie |
|---|---:|
| **le portefeuille le plus lourd (48 industries, `Coal`)** | **23 943 octets** |
| le plus lourd du découpage en 12 (`Durbl`) | 23 785 octets |
| l'index du découpage en 12 | **2 227 octets** |
| l'index du découpage en 48 | 8 285 octets |
| *plafond* | *204 800* |

1 204 mois tiennent donc **huit fois** sous le plafond. La prédiction est
confirmée, et R78 l'avait déjà bornée à 21 194 : notre enveloppe ajoute 2 749
octets de couverture, de millésime et de copyright, ce qui est le prix de ce
qu'elle promet.

**Ce que la mesure interdit reste interdit** : 10 industries ensemble pèsent
209 338 octets et 12 en pèsent 251 249. Un découpage entier ne peut donc pas être
servi avec ses valeurs — d'où l'**index**, qui ne porte que des dates et des
comptes.

> **Le protocole promettait un 422 ; il y a un index à la place, et c'est mieux.**
> Il faut le dire plutôt que de le présenter comme prévu : « donne-moi ce
> découpage » a une réponse juste et bon marché — la liste de ses portefeuilles
> avec leur profondeur réelle — là où un refus aurait laissé l'appelant deviner
> les codes. Le refus de servir les **valeurs** d'un découpage entier, lui, est
> intact : il n'est tout simplement pas exprimable.

## C3 — huit colonnes tardives, là où R78 en nommait quatre

Découpage en 48, début réel de chaque colonne qui ne part pas du fichier :

| colonne | début réel | mois absents **avant** | **après** son début |
|---|---|---:|---:|
| **`Hlth`** | **1969-07** | 516 | 0 |
| `Gold` | 1963-07 | 444 | 0 |
| `Guns` | 1963-07 | 444 | 0 |
| `Soda` | 1963-07 | 444 | 0 |
| **`FabPr`** | **1963-07** | 444 | 0 |
| `Rubbr` | 1930-07 | 48 | **12** |
| `Paper` | 1929-07 | 36 | 0 |
| `PerSv` | 1927-07 | 12 | 0 |

**La prédiction est confirmée** : le plus tardif part de 1969-07, pas de 1926-07.
Servir « ce portefeuille couvre un siècle » serait faux de **43 ans** sur `Hlth`.

**R78 n'avait pas tort, son énumération était incomplète** — il nomme `Gold`,
`Guns`, `Soda` (1963-07) et `Hlth` (1969-07), soit les quatre plus tardifs, et
laisse de côté `FabPr`, `Rubbr`, `Paper` et `PerSv`. Et sa mesure la plus fine
est **exacte** : « dans 48 et 49, seul `Rubbr` est troué (12 mois) » — c'est
précisément ce que donne la colonne de droite, et c'est ce qui oblige à compter
les absences **avant** et **après** le début séparément. Les confondre ferait
lire 48 trous là où il y en a 12, et ferait disparaître la différence entre « n'a
pas encore commencé » et « manque au milieu ».

Le découpage en 12, lui, n'a **aucune** colonne tardive et **aucun** trou : c'est
celui que R78 recommandait, et la mesure le confirme.

## C4 — le copyright est servi, et le mot « licence » n'est nulle part

`copyright` et `vintage` sont dans chaque réponse, dans des champs qui ne
s'appellent pas `license`. Un test vérifie que ni `license` ni `licence`
n'apparaissent dans un payload, et que dans la source le mot ne figure que dans
une phrase qui **dit son absence**.

## C5 — ce qui n'a pas changé

- **Aucune valeur de rendement n'est gelée dans le dépôt.** Les jeux témoins des
  tests sont écrits à la main, six mois et trois colonnes.
- **Le lecteur d'archive n'est pas réécrit** : `parse_archive`
  (`industry_recessions`) est déjà juste, et un test interdit au module neuf
  d'importer `zipfile` ou de décoder lui-même.
- **Un seul limiteur pour Dartmouth** : `get_division` partage le client,
  l'en-tête et `FRENCH_LIMITER` de `get()`. Un limiteur par fournisseur — mais
  deux limiteurs pour le même fournisseur n'en seraient pas un.
- **Dégradation gracieuse** : archive muette → 200, `source: "none"` et la raison
  nommée. 404 seulement sur un découpage ou un portefeuille inconnu, avec la
  liste des codes.
- **Aucun changement de schéma, aucune dépendance ajoutée.** Outils MCP : **142 →
  143** (`list_tools()`), module `data` **86 → 87**, 0 doublon. Huit assertions
  relevées dans sept fichiers, trouvées **du premier coup** par le balayage par
  valeur courante **sans filtre**.

## Trois défauts à moi, trouvés par mes propres tests

1. **Une garde bannissait le mot `license` partout dans la source** — elle
   rougissait sur le docstring qui dit « un champ qui ne s'appelle pas
   `license` », c'est-à-dire sur la **documentation du défaut au lieu du
   défaut**. Resserrée sur le payload et sur les noms de champs.
2. **Une autre bannissait `-99.99`** pour prouver que le lecteur n'était pas
   réécrit — donc interdisait le commentaire qui explique pourquoi les marqueurs
   sortent en `null`. Resserrée sur le mécanisme (`zipfile`, `decode(`,
   `namelist`).
3. **Et la plus instructive : une tranche de source partait de la PREMIÈRE
   occurrence de son ancre de fin**, qui se trouve dans le tableau du docstring,
   **en tête de fichier**. La tranche sortait vide, donc le test passait **à
   vide** — le faux vert exact que ce dépôt traque, dans la garde censée
   l'empêcher. C'est la même leçon que D258, D289, R101 et R107, sous une forme
   de plus : **un test qui balaie un fichier trouve son ancre ailleurs**, et ici
   il ne gardait plus rien du tout.
