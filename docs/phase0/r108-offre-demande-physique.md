# R108 — l'offre et la demande physiques des matières premières, mesurées

Lot **P22-1**. Huit sources à mesurer, chacune avec **code HTTP, octets reçus,
`content-type`, et la première et la dernière observation LUES DANS LE FICHIER**.

Déjà servi par le terminal, et donc hors du périmètre : les prix mensuels de la
Banque mondiale (798 périodes × 89 séries depuis 1960M01), les futures, le
positionnement CFTC, les stocks de pétrole et de gaz, le risque géopolitique.
**Manquent l'offre et la demande physiques, le très long terme et le climat.**

## La règle de méthode, et elle vient de deux échecs passés

**UN 200 NE PROUVE RIEN.** C'est la leçon de Stooq : un code 200 peut porter une
page d'erreur, une redirection vers un portail, un HTML de consentement ou un
fichier vide. Donc aucune source n'est déclarée disponible sans que **la
première et la dernière observation aient été lues dans le fichier reçu**.

**ET UN 403 TOMBE AUSSI UN SAMEDI.** Un refus n'est pas forcément un blocage
permanent : il peut tenir au jour, à l'heure, à l'en-tête. Mesuré une fois, un
403 est noté comme tel, **jamais contourné** — ni par un en-tête déguisé, ni par
un détour. Si une source refuse l'accès automatisé, elle est **écartée et la
raison est écrite**.

## Critères, posés le 2026-12-27 AVANT toute requête

### C1 — la moitié au moins des huit sert un fichier LISIBLE sans clé

**Prédiction réfutable : au moins quatre des huit sources rendent un fichier
exploitable par machine (CSV, JSON, texte à largeur fixe) sans clé ni compte.**
Réfutable en comptant celles qui passent le contrôle de lecture.

### C2 — les sources de TRÈS LONG TERME sont des classeurs, pas des flux

**Prédiction réfutable : David Jacks (depuis 1850), Grilli et Yang (depuis 1900)
et la Banque d'Angleterre (données millénaires) servent des CLASSEURS déposés sur
une page, pas des points d'accès interrogeables.** Conséquence, si elle se
vérifie : ce sont des téléchargements **uniques et datés**, pas des jeux à
rafraîchir — et un jeu qu'on ne rafraîchit pas doit le dire, sans quoi il vieillit
en silence. Réfutable : l'un d'eux peut servir une API.

### C3 — NOAA est la moins chère des huit

**Prédiction réfutable : l'indice El Niño de la NOAA est la source la plus simple
du lot** — petit fichier texte, sans clé, sans inscription, mensuel depuis 1950.
Réfutable par la mesure : elle peut exiger un compte ou servir du NetCDF.

### C4 — l'USDA exige une clé, au moins sur une de ses deux portes

**Prédiction réfutable : au moins l'une des deux portes de l'USDA (WASDE, base
PSD) demande une clé ou un compte.** Si c'est le cas, c'est **signalé** : une
dépendance à une clé est l'un des trois signalements obligatoires de ce dépôt.

## Les limites, posées d'avance

- **Une requête par source, jamais de martelage** — on ne mesure pas un
  fournisseur en le bombardant.
- **Nom de client générique** (`FinTerminal-research/1.0`). **Jamais l'adresse
  de l'utilisateur** dans un en-tête, une URL ou un corps.
- **Aucun contournement** d'un blocage, d'un refus automatisé ou d'un CAPTCHA.
- **Aucun fichier téléchargé n'est exécuté**, et aucun n'est désérialisé depuis
  un format qui porte du code.
- **Aucune source n'entre dans le terminal dans ce lot** : R108 mesure, il ne
  branche pas. Ce qui est retenu est inscrit comme lot suivant.
- **Un limiteur par fournisseur** le jour où l'un d'eux sera branché : la règle
  du dépôt n'admet pas d'exception de commodité.

---

# Résultats, mesurés le 2026-12-27

Toutes les requêtes portent le nom de client générique `FinTerminal-research/1.0`.
**Une requête par source** ; les seules secondes tentatives sont celles qui sont
nommées ci-dessous, et aucune n'a contourné quoi que ce soit.

## Le tableau, avec les bornes LUES DANS LE FICHIER

| source | code | octets | `content-type` | première → dernière observation | verdict |
| --- | ---: | ---: | --- | --- | --- |
| **NOAA, indice El Niño (ONI)** | 200 | 23 075 | `text/plain` | **DJF 1950 → SON 2026**, 922 observations | **RETENUE** |
| **FAO, indice des prix alimentaires** | 200 | 48 318 | `text/csv` | **1990-01 → 2026-11**, 6 séries | **RETENUE** |
| **FAOSTAT, production** | 200 | 33 921 825 | `application/x-zip-compressed` | **1961 → 2024**, 4 209 110 lignes | **RETENUE** |
| **Banque d'Angleterre, données millénaires** | 200 | 27 533 690 | `…spreadsheetml.sheet` | **1270 → 1870** (agriculture anglaise), 109 feuilles | **RETENUE, mais classeur** |
| **USGS** | 200 (PDF) / **403** (données) | 10 431 998 | `application/pdf` | **aucune : pas de table lisible** | **ÉCARTÉE en l'état** |
| **USDA** | **000** / **403** | 0 / 133 | `application/json` | **aucune** | **ÉCARTÉE — clé exigée** |
| **AMIS (G20)** | **000** sur 80 **et** 443 | 0 | — | **aucune** | **ÉCARTÉE — injoignable** |
| **David Jacks (1850)** | **403** | 5 255 | `text/html` | **aucune** | **ÉCARTÉE — accès automatisé refusé** |
| **Grilli et Yang (1900)** | **le DNS ne résout pas** | 0 | — | **aucune** | **ÉCARTÉE — le site n'existe plus** |

## C1 — confirmé, mais de justesse : **quatre sur huit**

La prédiction disait « au moins quatre ». Il y en a **exactement quatre**, pas une
de plus : NOAA, FAO, FAOSTAT, Banque d'Angleterre. Le critère passe **au seuil**,
et c'est une information en soi : une prédiction qui tombe pile sur sa borne n'est
pas une prédiction confortée, c'est une prédiction qui a failli tomber.

## C2 — confirmé là où il POUVAIT l'être, et c'est le point

Prédiction : les trois sources de très long terme servent des classeurs, pas des
points d'accès.

- **Banque d'Angleterre** : **confirmé**. Un classeur de 27,5 Mo déposé sur une
  page, 109 feuilles, aucune interrogation possible.
- **David Jacks** : **intestable**. Le jeu a migré de `sfu.ca` (404) vers
  openICPSR, qui **refuse l'accès automatisé par un 403**. Je ne peux donc pas
  dire si c'est un classeur ou une API — et je ne le devine pas.
- **Grilli et Yang** : **intestable**. Le site de diffusion
  (`stephan-pfaffenzeller.com`) **ne résout plus en DNS**. Il n'y a plus rien à
  mesurer.

**Donc C2 n'est vérifiable que sur UN de ses trois sujets.** Le critère était mal
posé : il prédisait la FORME de l'accès sans avoir vérifié que l'accès existait.
On ne peut pas mesurer la forme d'une porte fermée.

## C3 — confirmé, et chiffré

L'indice El Niño de la NOAA est bien la source la plus simple des huit, et l'écart
n'est pas marginal : **23 075 octets**, soit **1 470 fois moins** que l'archive
FAOSTAT et **1 193 fois moins** que le classeur de la Banque d'Angleterre. C'est
aussi **la seule des huit qui ne demande ni décompression, ni lecteur de
classeur, ni archive** : un fichier texte, lu tel quel, 922 observations
mensuelles de `DJF 1950` à `SON 2026`.

## C4 — confirmé par la source elle-même, et au-delà

La prédiction disait « au moins l'une des deux portes de l'USDA demande une clé ».
**Les deux portes échouent, et pour deux raisons différentes :**

- `api.fas.usda.gov` répond **403** avec, mot pour mot :
  `{"error": {"code": "API_KEY_MISSING", "message": "No api_key was supplied."}}`.
  **La source nomme elle-même sa dépendance à une clé** — rien à déduire.
- `apps.fas.usda.gov`, l'hôte des téléchargements en masse, **ne répond pas du
  tout** : échec de connexion sur 443 après 21 s, puis après 150 s à la seconde
  tentative. Ce n'est ni un 403 ni un 404 : **aucune réponse**.

**SIGNALEMENT OBLIGATOIRE : l'USDA dépend d'une clé.** C'est l'un des trois
signalements que ce dépôt exige, et il est écrit ici plutôt que sous-entendu.

## Ce que le protocole n'avait pas prévu

### 1. Une adresse donnée par une recherche n'est pas une mesure

La recherche web a rendu l'adresse du CSV de la FAO. Elle rend **404 avec 215
octets de XML**. Le chemin avait changé — de `default-document-library` vers
`wfs-library` — et le paramètre de version de `_78` vers `_86`. La bonne adresse
a été trouvée en **lisant la page officielle** et en y relevant le lien.

**Une adresse citée n'est pas une adresse mesurée.** C'est la même leçon que « un
200 ne prouve rien », appliquée un cran plus tôt : avant de vérifier ce que rend
une URL, il faut vérifier que c'est la bonne URL.

### 2. Le CSV de la FAO a une forme piégeuse

```
ligne 1 : FAO Food Price Index,,,,,,,…        (titre)
ligne 2 : 2014-2016=100,,,,,,,…               (base)
ligne 3 : Date,Food Price Index,Meat,Dairy,…  (le VRAI en-tête)
ligne 4 : ,,,,,,,…                            (vide)
ligne 5 : 1990-01,64.4,74.3,53.5,64.1,…       (première donnée)
```

Deux lignes de titre avant l'en-tête, une ligne vide après, et **une cinquantaine
de colonnes vides en queue de chaque ligne**. Un `csv.DictReader` naïf prend la
ligne 1 pour l'en-tête et rend des clés vides. Noté ici pour le lot qui
branchera : **le parseur doit sauter quatre lignes et couper les colonnes
vides**, pas deviner.

### 3. FAOSTAT : 33,9 Mo deviennent 545 Mo

L'archive pèse 33,9 Mo ; le seul fichier de données qu'elle contient fait
**545 005 770 octets décompressés**, soit **seize fois** plus, pour **4 209 110
lignes**. Ce n'est pas un téléchargement, c'est une ingestion : à comparer aux
306 223 lignes de tout le référentiel d'instruments de R106. Le lot qui la
branchera devra lire **en flux**, jamais en mémoire.

### 4. La donnée physique est en retard de deux ans

La dernière année de FAOSTAT est **2024**, pas 2026. C'est inhérent : un bilan de
production se publie après coup. Un terminal qui sert cette donnée à côté d'un
prix du jour **doit afficher la date de la dernière observation**, sans quoi il
laisse croire que l'offre et la demande sont connues aussi vite que le prix.

### 5. `openpyxl` refuse un fichier sur son EXTENSION, pas sur son contenu

Les mêmes octets, nommés `.bin`, lèvent
`InvalidFileException: openpyxl does not support .bin file format` ; renommés
`.xlsx`, ils s'ouvrent sans un mot. Le lecteur ne regarde pas les octets. À
retenir pour tout téléchargement : **le nom du fichier téléchargé fait partie du
contrat de lecture.**

### 6. La Banque d'Angleterre est vraiment millénaire — vérifié, pas supposé

La feuille `A3. Eng. Agriculture 1270-1870` commence bien à **1270**, valeur lue.
`A35. Trade volumes and prices` commence à **1280**. Ce n'est pas un titre
publicitaire.

## Ce qui est retenu, et ce qui ne l'est pas

**Retenu, chacun relié à sa source primaire officielle :**

1. **NOAA ONI** — climat, 1950→2026, texte, sans clé. **Le moins cher et le plus long.**
2. **FAO, indice des prix alimentaires** — 1990→2026-11, CSV, sans clé.
3. **FAOSTAT production** — offre physique, 1961→2024, 4,2 M lignes. **C'est la
   donnée que ce lot cherchait.**
4. **Banque d'Angleterre** — très long terme, 1270→, classeur. **À télécharger une
   fois et à dater**, pas à rafraîchir : un jeu figé qui ne dit pas qu'il est figé
   vieillit en silence.

**Écarté, avec la raison écrite :**

- **USDA** — **dépend d'une clé**, dit par la source (`API_KEY_MISSING`), et son
  hôte de téléchargement ne répond pas.
- **AMIS** — **injoignable** sur les deux ports. Rien à contourner, rien à mesurer.
- **David Jacks** — **403 d'openICPSR**. Un refus d'accès automatisé **n'est pas
  contourné**, jamais.
- **Grilli et Yang** — **le site de diffusion n'existe plus** (le DNS ne résout pas).
- **USGS** — sert ses réserves en **PDF de 10,4 Mo** ; ses séries historiques
  rendent **403**. Écartée **en l'état** : extraire des tables d'un PDF de 200
  pages serait un lot à soi, pas une ligne de code.

## Ce que ce lot NE fait PAS

**Aucune source n'est branchée.** R108 mesure. Les quatre retenues sont inscrites
comme lots suivants, chacune avec son propre limiteur — un par fournisseur, sans
exception de commodité. **Aucun paquet n'est ajouté** : `openpyxl` était déjà là
(3.1.5) et n'a servi qu'à mesurer.
