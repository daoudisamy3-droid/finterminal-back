# Positions vendeuses hors US — Japon, Hong Kong et Danemark

Mesures du 11/12/2026. Lectures HTTP réelles, `User-Agent` générique, aucune clé,
aucun compte, aucun contournement.

Le document `parallele-positions-vendeuses-hors-us.md` (back #996) mesurait le
Royaume-Uni et l'Allemagne, et **nommait le Japon et Hong Kong comme non
mesurés**. Ce document ferme ce trou. Les deux répondent, les deux sont
exploitables — et **chacun apporte un piège que les deux premiers n'avaient
pas**.

---

## 1. Japon (JPX) — des positions NOMMÉES, quotidiennes, et un ratio qui n'est pas un pourcentage

### Ce qui est servi

Page `jpx.co.jp/english/markets/public/short-selling/`, **200, 28 864 o**. Elle
liste neuf fichiers `.xls` quotidiens ; celui du jour était déjà là :

| | |
| --- | --- |
| Fichier | `20261211_Short_Positions.xls` |
| Taille | **225 792 o**, vrai BIFF OLE2 (signature `D0 CF 11 E0`) |
| `Last-Modified` | **Fri, 11 Dec 2026 08:00:30 GMT** — publié le matin même |
| Contenu | **753 positions nommées**, **496 titres**, **31 déclarants** |
| Dates de calcul | 2026-12-09 → 2026-12-10 |

C'est la forme allemande, pas la britannique : **chaque ligne nomme le vendeur**
(maison, adresse, mandant éventuel, nom du fonds), son ratio, sa quantité, **et
son ratio précédent** (740 lignes sur 753).

### Piège 1 — l'URL porte un identifiant OPAQUE, donc elle ne se construit pas

```
/short-selling/vk0khi000002xx9o-att/20261211_Short_Positions.xls
                ^^^^^^^^^^^^^^^^
```

Ce jeton change à chaque fichier et n'est dérivable de rien. **On ne peut pas
fabriquer l'URL de demain** : il faut lire la page. C'est la leçon P14 sous sa
forme la plus dure — au Royaume-Uni le nom du fichier mentait mais l'URL était
stable ; ici l'URL elle-même est imprévisible. Hong Kong fait pareil avec un
`?rev=<guid>`.

### Piège 2 — le ratio est une FRACTION, et lu en pourcent il est faux d'un facteur 100

| Registre | Ce que la cellule porte | Ce que ça veut dire |
| --- | --- | --- |
| Royaume-Uni (FCA) | `1.33` | 1,33 % |
| Allemagne (Bundesanzeiger) | `0,50` (virgule décimale) | 0,50 % |
| **Japon (JPX)** | **`0.0174`** | **1,74 %** |

Mesuré sur les 753 lignes : ratio brut médian **0,0087**, maximum **0,3703**.
Lu comme un pourcentage, le plus gros vendeur à découvert du Japon pèserait
**0,37 %** au lieu de **37,03 %**.

**Et c'est exactement la forme du piège `Adj Close` que le dépôt documente déjà :
un chiffre plausible, dans un ordre de grandeur crédible, que rien dans la série
ne signale.** 0,37 % est une position parfaitement banale. Aucun test de forme ne
l'attraperait ; seule la lecture de la fiche du registre tranche.

### Piège 3 — ici, `0` EST une mesure, et c'est l'inverse de la règle FINRA

`CLAUDE.md` établit, mesuré sur 22 341 lignes, que **FINRA ne publie jamais
`currentShortPosition == 0`** : un zéro y serait un trou, jamais une position
nulle.

**JPX publie des zéros, et ils veulent dire quelque chose.** Mesuré : **5 lignes
à ratio exactement `0.0`**, dont **4 avec une quantité également nulle**. Ce sont
des positions **déclarées closes** — l'information la plus intéressante de la
série, celle qui dit qu'un vendeur a débouclé.

Appliquer ici la doctrine FINRA (« un zéro est un trou, on le passe en `null` »)
**supprimerait précisément les lignes qui annoncent une sortie**. La règle
`null ≠ 0` ne se transporte pas d'un registre à l'autre : elle se remesure sur
chaque source. Les deux lectures sont justes, chacune chez elle.

### Piège 4 — 31 déclarants ne sont pas 31 maisons, et le fichier ne permet pas de regrouper

Les noms arrivent en deux écritures : **25 en caractères latins, 6 en japonais**.
Le soupçon naturel est un doublon d'orthographe. **Vérifié, c'est faux — et c'est
plus gênant que ça** : ce sont des **entités juridiques distinctes du même
groupe**.

| Groupe | Entités déclarantes distinctes | Lignes |
| --- | --- | ---: |
| Nomura | `Nomura International plc` (Londres) | 67 |
| | `野村證券株式会社` (Nomura Securities, Tokyo) | 4 |
| Morgan Stanley / MUFG | `モルガン・スタンレーMUFG証券株式会社` | 157 |
| | `三菱ＵＦＪモルガン・スタンレー証券株式会社` | 1 |

Les deux entités Nomura sont deux sociétés réelles, pas deux graphies. **Donc on
ne peut pas répondre « combien Goldman porte-t-il à découvert au Japon » sans une
table de correspondance groupe ↔ entités que le fichier ne contient pas** et
qu'il faudrait tenir à jour à la main.

C'est la **non-additivité une cinquième fois**, sous une forme neuve : au
Royaume-Uni on ne peut pas sommer parce que les positions sous le seuil ne sont
pas publiées ; ici on ne peut pas sommer **par groupe** parce que le registre
nomme des personnes morales, pas des groupes.

### Piège 5 — un fichier « quotidien » porte DEUX dates de calcul

Les 753 lignes se répartissent sur **deux dates** : 2026-12-09 et 2026-12-10. Le
fichier du 11 n'est donc pas la photographie d'un jour. Les dates sont en prime
stockées en **numéros de série Excel** (`46365.0` = 2026-12-09), donc illisibles
sans conversion.

**Un fichier n'est pas une date.** C'est la variante registre de la règle déjà
posée pour la courbe de taux : une courbe faite de points pris à des jours
différents n'est pas une courbe.

### Et le chiffre qui recoupe une règle déjà écrite

La plus grosse position du registre japonais est à **37,03 %**, portée par
Merrill Lynch International — **sur un ETF** (`NEXT FUNDS` Alimentation,
TOPIX-17). `CLAUDE.md` l'écrit déjà pour le `% du flottant` : « **ETF : pas de
% du flottant.** Le concept ne s'applique pas (création/rachat de parts à la
demande). SPY est à 10,3 % des actions en circulation sans que ce soit un
signal. »

Le registre japonais fournit la démonstration étrangère de cette règle : 37 % sur
un ETF n'est pas un pari baissier, c'est de la tenue de marché. **La règle du
dépôt était juste avant d'avoir cette donnée.**

### Coût d'accès : une dépendance, mesurée et non estimée

Le format est du BIFF `.xls`, qu'`openpyxl` ne lit pas. Il faut **`xlrd`** —
mesuré : **version 2.0.2, roue pure Python, aucune dépendance transitive**. À
comparer au cas `fastmcp`, que les épinglages du dépôt refusent
(`ResolutionImpossible` sur 60 versions). Ici, zéro épingle déplacée.

Mesure faite dans un dossier à l'écart (`pip install --target`), **sans toucher
l'environnement du projet**.

---

## 2. Hong Kong (SFC) — agrégé, hebdomadaire, et SANS aucun pourcentage

| | |
| --- | --- |
| Page | **200, 552 411 o** |
| Fichiers | CSV **hebdomadaires depuis le 31/08/2012**, URL en `?rev=<guid>` |
| Dernier | `…Aggregated_Data_20261204.csv`, **200, `text/plain`, 52 129 o** |
| Contenu | **1 272 titres**, 5 colonnes |

```
Date,Stock Code,Stock Name,Aggregated Reportable Short Positions (Shares),
    Aggregated Reportable Short Positions (HK$)
04/12/2026,1,CKH HOLDINGS,45854788,3028708747
```

### Le piège de date, et il est l'INVERSE de celui du Royaume-Uni

`Last-Modified` : **Fri, 11 Dec 2026 03:41:04 GMT**. La donnée, elle, est datée du
**04/12/2026** — une semaine plus tôt. Le fichier a été republié aujourd'hui.

Au Royaume-Uni, le **nom** mentait (`short-positions-daily-update.xlsx` datait du
11 juillet) et `Last-Modified` disait vrai. **À Hong Kong, `Last-Modified` dit
aujourd'hui pour une donnée d'il y a une semaine.**

La règle hardie qui en sort, et c'est la plus utile du document : **ni le nom du
fichier, ni son `Last-Modified`, ne sont la date de la donnée. Seul son CONTENU
l'est.** Les deux métadonnées se contredisent dans des directions opposées sur
deux registres du même type.

### Quatre registres, quatre formes — et aucune comparaison directe possible

| Registre | Granularité | Unité servie | Seuil |
| --- | --- | --- | --- |
| Royaume-Uni (FCA) | agrégé **+** positions nommées | **% du capital** | nommé ≥ 0,5 % |
| Allemagne (Bundesanzeiger) | positions nommées | **% du capital** (virgule) | ≥ 0,5 % |
| Japon (JPX) | positions nommées | **fraction** du capital | sous 0,5 % inclus (69 lignes) |
| **Hong Kong (SFC)** | **agrégé seul** | **actions ET HK$** | — |

**Hong Kong ne publie aucun pourcentage.** Pour obtenir un ratio comparable, il
faudrait un nombre d'actions en circulation par titre, que le fichier ne porte
pas — et le dépôt sait déjà où ça mène : le `percent_of_float` a été **reporté**
parce que la source de substitution rendait **1 009 % sur BRK-B**.

Donc : **on ne compare pas une position vendeuse entre ces quatre registres sans
porter, à chaque fois, le dénominateur de ce registre-là.** Servir « 1,5 % » sans
dire de quoi serait un chiffre sans unité.

---

## 3. Ce qui reste non mesuré, et c'est dit

- **FINRA TRACE** : la page de catalogue répond **404**. Non contourné.
- **AMF (France)** : l'endpoint connu répond **404**.
- **HKEX CCASS / Stock Connect** : non ouvert.
- **Interventions de change du MOF japonais** : non ouvertes.

Aucune de ces quatre n'est déclarée impossible. Elles sont déclarées **non
mesurées** — la distinction a coûté une correction le jour même sur les reels
Instagram, que j'avais crus inaccessibles alors que 36 étaient déjà analysés sur
ce poste.

---

## 4. Danemark (Finanstilsynet) — le registre le plus frais, et il porte la colonne qui manque partout ailleurs

Ajouté le même jour. **NVO est une ligne du portefeuille** : ce registre n'était
donc pas un bonus, c'était le trou le plus coûteux de la série.

Les trois URL devinées répondaient 404. **Deviner une URL est l'ornière à
éviter** : une recherche a donné l'adresse, et la mesure a corrigé la recherche
sur un point important (voir plus bas).

### Deux publications, et leurs fraîcheurs sont incomparables

| | Liste **agrégée** | Fichier **individuel** |
| --- | --- | --- |
| Réponse | 200, 94 286 o | 200, **891 692 o** |
| Contenu | **51 émetteurs**, 5 colonnes | **9 328 lignes**, 9 colonnes |
| Seuil | somme des positions **≥ 0,1 %** | publications **≥ 0,5 %** |
| Fraîcheur | **horodatée à la seconde, aujourd'hui** | `Last-Modified` **13 nov.**, un mois |

La liste agrégée porte, par émetteur, l'heure du dernier signalement :
`11-12-2026 09:36:27` sur Zealand Pharma, `09:16:26` sur Novo Nordisk. **C'est le
plus frais des cinq registres mesurés** — plus frais que le quotidien japonais.

**Et la recherche web se trompait** : elle annonçait une mise à jour « environ une
fois par mois ». Les horodatages du jour la démentent. Une recherche donne un
pointeur, jamais un fait.

### Le résultat sur le portefeuille : NVO est short à 0,40 %, et c'est INVISIBLE dans le registre nominatif

| | |
| --- | --- |
| **NOVO NORDISK A/S** (`DK0062498333`) | **0,40 %**, rang 38 sur 51, au **11/12/2026 09:16** |
| Novozymes A/S (`DK0060336014`) | 2,15 %, rang 19 |

Et le point qui compte : **dans les 9 328 lignes du fichier nominatif, Novo
Nordisk n'apparaît que DEUX fois**, toutes deux `Historisk`, toutes deux de
**février 2026** (D. E. Shaw, 0,48 % puis 0,53 %).

**Donc aujourd'hui aucun détenteur ne porte de position nommée sur Novo Nordisk,
et pourtant l'agrégat vaut 0,40 %.** Les 0,40 % sont intégralement composés de
positions **sous le seuil de publication de 0,5 %**, invisibles une par une.

Un terminal qui ne lirait que les registres nominatifs — la forme allemande et
la forme japonaise — conclurait que **personne n'est vendeur de Novo Nordisk**.
C'est la leçon de non-additivité de la FCA, vérifiée une seconde fois, et cette
fois **sur une ligne réellement détenue**.

### La colonne `Aktiv/Historisk` — ce qui manque au Bundesanzeiger, et pourquoi la zombie de 2012 existait

Le fichier danois porte **`Aktiv/Historisk`** en colonne 8. Le registre allemand
n'a **rien de tel** : il liste les positions « non retirées », sans drapeau — ce
qui explique après coup la ligne Pennant Windward datée du **29/10/2012** trouvée
sur AIXTRON, qui s'y lit exactement comme une position du jour.

**Mesuré sur les 9 328 lignes danoises :**

| état | lignes | part |
| --- | ---: | ---: |
| `Historisk` | **9 252** | **99,2 %** |
| `Aktiv` | **76** | **0,8 %** |

Profondeur : **2012-11-01 → 2026-10-30**.

> **Lire ce fichier comme « les positions vendeuses courantes » donne 9 328
> positions là où il y en a 76 — faux d'un facteur 123.**

Et c'est la forme dure de la règle déjà posée : **« courant » est une COLONNE,
pas une propriété du fichier.** Là où la colonne existe, il faut jeter 99,2 % des
lignes. Là où elle n'existe pas — l'Allemagne — **on ne peut pas faire la
distinction du tout**, et la ligne de 2012 est la preuve qu'on se tromperait.

### Et le drapeau ne suffit PAS : sixième non-additivité, à l'intérieur de la colonne

Les 76 lignes `Aktiv` ne portent que **49 couples (détenteur, émetteur)
distincts** : **27 couples en portent plusieurs**.

| détenteur | émetteur | lignes `Aktiv` |
| --- | --- | --- |
| Marshall Wace LLP | `DK0061539921` (Vestas) | 0,89 % au 30/10 **et** 0,61 % au 23/09 |
| Citadel Advisors LLC | `DK0060634707` | 0,89 % au 30/10 **et** 0,71 % au 23/09 |
| Citadel Advisors LLC | `DK0060257814` (Zealand) | 0,59 % au 30/10 **et** 0,88 % au 21/09 |

Sommer les lignes `Aktiv` de Marshall Wace sur Vestas donne **1,50 %** quand la
position est de **0,89 %**. **27 couples sur 49, soit 55 %, seraient comptés
double.**

Donc la règle complète, et elle tient en deux temps : **filtrer sur `Aktiv`, PUIS
ne garder que la ligne la plus RÉCENTE par couple (détenteur, émetteur).** Le
drapeau est nécessaire et insuffisant — le piège s'est déplacé à l'intérieur de
la colonne qui devait le résoudre.

---

## 5. Canada — REFUSÉ par le site, et non contourné

`ciro.ca/markets/equity-markets/consolidated-short-position-report` répond
**403**. C'est un blocage côté serveur, pas une page manquante.

**Non contourné, et ce n'est pas négociable** : contourner une détection de robot
est hors de ce que je fais, même pour une donnée utile. **VOXR reste donc sans
registre de positions vendeuses**, et c'est dit plutôt que comblé par une
approximation.

Pour mémoire, ESMA ne remplace pas les registres nationaux : son registre répond
bien 200 (175 226 o) mais c'est une **application JavaScript** sans fichier
téléchargeable.

---

## 6. Les cinq registres, et la couverture réelle du portefeuille

| Registre | Forme | Unité | Fraîcheur mesurée | Drapeau d'état |
| --- | --- | --- | --- | --- |
| Royaume-Uni (FCA) | agrégé **+** nommé | % du capital | 10/12 | non |
| Allemagne (Bundesanzeiger) | nommé | % (virgule) | 09/12 | **non** |
| Japon (JPX) | nommé | **fraction** | **jour même, 08:00** | non |
| Hong Kong (SFC) | agrégé seul | **actions et HK$** | semaine | sans objet |
| **Danemark (Finanstilsynet)** | **agrégé + nommé** | % du capital | **jour même, à la seconde** | **oui** |

| Ligne du portefeuille | Place | Couverture |
| --- | --- | --- |
| **RIO** | Londres | **FCA — 0,40 % au 03/12/2026** |
| **AIXA.DE** | Francfort | **Bundesanzeiger — 3 positions nommées vivantes** |
| **NVO** | Copenhague | **Finanstilsynet — 0,40 % au 11/12/2026 09:16** |
| EOG, CRWD | États-Unis | FINRA, **déjà servi par le dépôt** |
| VOXR | Canada | **aucune — registre en 403** |

**Cinq lignes sur six sont couvertes**, et les trois hors US le sont par trois
registres de trois formes différentes, avec trois conventions d'unité. La
sixième est fermée par un blocage que je ne contourne pas.
