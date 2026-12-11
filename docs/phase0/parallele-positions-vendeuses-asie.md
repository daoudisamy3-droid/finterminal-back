# Positions vendeuses — Japon et Hong Kong, les deux registres laissés non mesurés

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
