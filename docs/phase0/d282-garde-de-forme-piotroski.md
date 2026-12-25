# D282 — la garde de forme de Piotroski reste, et voici la mesure

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de la
mesure. Lot livré le 2026-12-25. **La dette demandait de lever une garde ; la
mesure la confirme, et la garde reste.**

## Ce que la dette posait

D282 affirmait que `/ticker/{s}/shareholder-returns` et le critère « n'a pas
émis d'actions » de Piotroski « comparent pourtant les **MÊMES** deux nombres »,
et que le refus de `/quality` sur la forme du dépôt
(`foreign_private_issuer_share_basis_unknown`) était devenu une contrainte
inutile depuis que D277 rend le plan des divisions chargeable pour un déposant
étranger. Elle demandait — *si la mesure confirme* — de charger le plan côté
`/quality` et de retirer la garde de ce seul critère.

**La mesure ne confirme pas.** Elle a été faite avant de toucher une ligne de
code, et elle réfute la prémisse sur trois points.

## Le protocole

Panel : **6 déposants 20-F** (TM, NVO, E, STLA, SONY, ING) et **2 témoins 10-K**
(AAPL, NVDA), **6 exercices chacun**, lus en production le 2026-12-25 par les
services du dépôt (`SEC_LIMITER` et le chemin yfinance habituels, aucune écriture).
Critère écrit avant lecture : pour chaque couple (émetteur, exercice), comparer le
critère **tel qu'il est servi** à ce qu'il vaudrait **garde levée et plan chargé**,
en rejouant exactement l'arithmétique de `c_shares` postérieure à la garde.

**Deux erreurs de méthode, dans mes propres mesures, à ne pas répéter :**

1. La première comparaison lisait `met` et `unavailable_reason` dans le bloc d'un
   critère. Les clés réelles sont **`passed`** et **`reason`** : les deux côtés
   rendaient `None`, donc la comparaison ne comparait **rien** et annonçait « 0
   critère changé ». Un test qui lit la mauvaise clé est toujours vert.
2. La deuxième fournissait le plan **sans retirer la garde**. Or la garde est
   posée **avant** le contrôle du plan : fournir le plan ne change rien par
   construction. « Aucun changement » était vrai et sans valeur.

## Les trois réfutations

### 1. Les deux chemins ne comparent pas les mêmes nombres

`/shareholder-returns` sert `shares_concept: "shares_outstanding_diluted"` — la
moyenne pondérée **diluée**, le dénominateur du BPA. Piotroski lit
`shares_outstanding_end`, le nombre de **clôture**. Deux concepts, deux séries,
et surtout **deux jeux de dates de dépôt**. Vérifié dans le payload servi par
SONY et TM le 2026-12-25.

### 2. Pour le nombre de clôture, les deux points viennent souvent du MÊME dépôt

Un facteur de division indexé sur les **dates de dépôt** vaut alors 1 **par
construction** : il ne peut pas voir la division.

| Sony | valeur |
|---|---|
| exercice 2025, nombre de clôture | 6 149 810 645, déposé **2025-06-20** |
| exercice 2024, nombre de clôture | 1 261 231 889, déposé **2025-06-20** |
| division au plan | 5:1 le **2024-10-09** — le plan la porte |
| facteur entre les deux dépôts | **1** (intervalle vide) |
| ce que la garde levée servirait | **+387,60 %** |
| ce que la production sert (concept dilué, deux dépôts d'écart, facteur 5) | **−0,79 %** |

### 3. Pour Toyota, le plan de l'ADR ne porte pas la division de l'action ordinaire

| Toyota | valeur |
|---|---|
| exercice 2022, nombre de clôture | 13 979 743 000, déposé 2022-06-23 |
| exercice 2021, nombre de clôture | 2 766 153 000, déposé 2021-06-24 |
| division au plan `TM` | dernière entrée **1991-06-25** |
| facteur entre les deux dépôts | **1** (plan muet) |
| ce que la garde levée servirait | **+405,39 %** |

La division 5:1 de septembre 2021 porte sur l'**action ordinaire** ; l'ADR `TM`
n'a pas été divisé, c'est son **ratio** qui a changé. D'où la correction de la
phrase de la dette : « le ratio d'ADR n'entre pas dans un rapport de deux nombres
d'actions ordinaires » est **vrai pour les deux nombres, et sans objet pour le
PLAN** — le plan lu chez yfinance est celui de l'ADR, et il ne décrit pas les
divisions de l'action ordinaire.

## Bilan chiffré

Lever la garde ferait gagner le critère à **29 couples (émetteur, exercice)** du
panel, dont **au moins 5 porteraient une division ou un changement de périmètre,
jamais une émission** :

| couple | ce qui serait servi |
|---|---:|
| TM 2021 | **+405,39 %** (division 5:1 absente du plan) |
| SONY 2025 | **+387,60 %** (division dans le même dépôt) |
| SONY 2022 | **−80,00 %** (l'inverse de la même division) |
| STLA 2021 | **+54,76 %** |
| STLA 2024 | **+23,94 %** |

Seul **NVO est juste sur ses six exercices**, et précisément parce que sa
division 2:1 du 2023-09-20 tombe **entre** les dépôts du 2023-02-01 et du
2024-01-31 : le facteur 2 s'applique, et la variation sort à −1,70 %.

Répartition des raisons servies aujourd'hui sur les 48 couples du panel :
**23 `foreign_private_issuer_share_basis_unknown`**, 12 servis (les deux témoins
10-K), 7 `missing_inputs`, 6 sans raison. Et **15 émetteurs sur 24 sondés n'ont
aucun point `shares_outstanding_end`** (RIO, SAP, TSM, BHP, DEO, SHEL, BP, AZN,
GSK, UL, HSBC, SNY, TTE, MUFG et… **KO**) : la garde ne les concerne même pas.

## Pourquoi aucun correctif simple n'existe

Les deux mécanismes sont **opposés**, et c'est ce qui ferme la porte :

- **Sony** : le plan *contient* la division, l'intervalle de dépôts ne la
  contient pas. Un plan plus complet n'y changerait rien.
- **Toyota** : l'intervalle de dépôts est bon, le *plan* est muet. Un facteur
  indexé sur les **périodes** plutôt que sur les dépôts n'y changerait rien.

Chacun des deux demanderait une donnée que les companyfacts ne portent pas : la
date effective de la division de l'action **ordinaire**, et la base dans laquelle
chaque chiffre comparatif est exprimé. Tant qu'elles manquent, **`null` honnête**
reste la seule réponse — la doctrine du dépôt, appliquée à sa propre demande.

## Rien n'est faux en production aujourd'hui

Contrôle fait, parce que D277 a ouvert `/shareholder-returns` aux déposants
étrangers et que le même piège pouvait y vivre :

- **SONY** sert **−0,79 %** sur 2023 avec `split_factor_between_filings: 5` —
  **correct**, le concept dilué mettant les deux points dans deux dépôts.
- **TM** : le croisement dangereux (2021→2022) est **retenu**
  (`value: null`, `change_pct: null`), la moyenne diluée de 2022 étant absente.
  Le chiffre n'est donc jamais servi — par chance, pas par construction, et c'est
  dit ici pour qu'une session future ne s'y fie pas.

## Ce que le lot livre

Aucun changement de comportement. Dix tests
(`tests/test_d282_garde_de_forme_piotroski.py`) qui **tombent si une session
future lève la garde**, avec les deux contre-exemples mesurés en fixtures :

| défi | tests qui tombent |
|---|---:|
| 1. la garde est retirée (ce que la dette demandait) | **3** |
| 2. la garde est déplacée après le contrôle du plan | **1** |
| 3. le 20-F entre dans les formes domestiques | **3** |
| 4. la raison est renommée en « plan absent » | **4** |
| 5. la garde ne regarde que le point le plus récent | **1** |
| 6. le facteur de division est ignoré, même pour un 10-K | **1** |

Les défis 5 et 6 sont tombés **à zéro** au premier passage : deux points 20-F ne
distinguent pas « regarder les deux » de « regarder le plus récent », et un
témoin 10-K sans division ne distingue pas « appliquer le facteur » de « ne pas
l'appliquer ». Fermés par un couple **20-F → 10-K** (changement de régime de
dépôt) et par deux 10-K **séparés par une division 4:1** (+296 % sans facteur,
−0,99 % avec).
