# P24 et P25 — les sources par pays, mesurées (2026-12-15)

Douze sources appelées pour de vrai depuis le poste, **sans clé et sans compte**. Pour chacune :
code HTTP, octets reçus, et **la première et la dernière observation lues dans le fichier** —
jamais dans un README. Fiches détaillées dans [`veille/`](veille/), mesures brutes conservées
hors dépôt.

## La question centrale était : un seul client DBnomics, ou un client par producteur ?

**Réponse : un client par producteur.** Et ce n'est pas un choix d'architecture, c'est une
mesure.

**Le chiffre qui décide.** France, dette publique brute en % du PIB, **même case, deux
sources** : **DBnomics donne 128,39 % pour 2030, le FMI donne 123,24 %. Soit 5,15 points de
PIB d'écart.** Et **0,53 point d'écart même sur 2024, qui est déjà réalisée** — ce n'est donc
pas une question de prévision, c'est une question de millésime.

**Pourquoi.** DBnomics est bloqué sur le millésime des *Perspectives de l'économie mondiale*
d'**avril 2025**. Vérifié deux fois, par deux chemins qui ne rendent pas le même code :

| Millésime demandé | Mesure de l'agent | Ma propre mesure |
| --- | --- | --- |
| WEO **2025-04** | 200, série trouvée | **200, 9 309 octets, `num_found = 1`** |
| WEO 2025-10 | 200, 121 octets, `num_found: 0` | **404, 308 octets** |
| WEO 2026-04 | 200, 121 octets, `num_found: 0` | **404, 308 octets** |
| WEO 2026-10 | 200, 121 octets, `num_found: 0` | **404, 308 octets** |

Les deux mesures prouvent la même absence par des réponses différentes : un `200` qui ne
contient rien, et un `404`. **C'est encore le même piège — un 200 ne prouve rien — et il vaut
aussi dans l'autre sens : deux codes différents peuvent dire le même fait.**

**La fraîcheur, mesurée sur les 94 fournisseurs de DBnomics : âge médian 325 jours.** FMI
467 jours, Eurostat 327, **Banque mondiale 817** — dont le PIB français s'arrête en 2023, et
dont la valeur de 1960 est elle-même un millésime périmé. Ce sont exactement les quatre
producteurs dont P24 et P25 ont besoin.

**Et le raccourci n'existe pas non plus côté code** : le client officiel `dbnomics` est
**AGPLv3 ou ultérieure**, écarté par la règle du projet. L'alternative n'est pas « six clients »
mais **quatre** : un parseur SDMX 2.1 couvre le FMI **et** l'OCDE, un parseur JSON-stat couvre
Eurostat, et deux appels JSON triviaux couvrent la Banque mondiale et le Trésor américain.

**Ce qu'on garde de DBnomics** : un **catalogue de découverte** — chercher le code d'une série
parmi ses 47 648 jeux — et un **filet de secours** sur les 35 fournisseurs rafraîchis à moins de
30 jours. **Jamais dans le chemin de la donnée servie.**

## Le tableau des douze

| Source | HTTP | Octets | Profondeur **lue dans le fichier** | Conditions | Décision |
| --- | ---: | ---: | --- | --- | --- |
| **Banque mondiale WDI** | 200 | 13 684 | PIB France **1960 = 61 959 085 885,34 → 2025 = 3 366 315 927 447,33** ; 29 544 indicateurs, 296 entités | **CC BY 4.0**, commercial autorisé | **retenu, 20/20** |
| **Eurostat** | 200 | 3 772 | Dette France **1995 = 57,8 → 2025 = 115,7**, mise à jour `2026-10-21` | réutilisation commerciale autorisée contre attribution | **retenu, 18/20** |
| **Our World in Data** | 200 | 605 252 | Espérance de vie **1543 → 2023**, 265 entités ; France 1816 = 40,1 → 2023 = 83,3253 | **CC BY 4.0** + citer les sources amont | **retenu, 18/20** |
| **Trésor américain** | 200 | 2 481 | Dette **1993-04-01 = 4 225 873 987 843,44 → 2026-12-11 = 40 808 018 192 972,59** | « free, without restriction… commercial purposes » | **retenu, 16/20** |
| **FMI** (`api.imf.org`) | 200 en XML, **500 en JSON** | 7 099 | Dette France **1980 = 21,300088 → 2031 = 123,629065** ; dette historique **1880 → 2015** ; COFOG 1995 → 2023 | **aucune licence nommée** ; commercial sur demande écrite ; aspiration en masse interdite | **retenu sous condition**, 14/18 **non totalisé** |
| **OCDE** (`sdmx.oecd.org`) | 200 | **12 242 553** | COFOG France **1995 → 2024**, 80 fonctions, 215 040 observations ; 1 557 flux | **illisibles : 403 anti-robot, rejoué quatre fois** sur `oecd.org` | **retenu sous condition**, 12/17 **non totalisé** |
| **Maddison 2023** | 200 | 4 903 804 | **an 1 → 2022**, 169 pays, 131 144 lignes ; France 748 observations | non lues | sous condition, 13/17 non totalisé |
| **Penn World Table 10.01** | 200 | 3 452 645 | **1950 → 2019**, 183 pays, 52 variables | non lues | sous condition, 12/17 non totalisé |
| **Jordà-Schularick-Taylor R6** | 200 | 1 098 335 | **1870 → 2020, 18 pays** (et non 17) ; France `debtgdp` 1880 = 0,9555 → 2020 = 1,150422 | non lues | sous condition, 10/17 non totalisé |
| **DBnomics** | 200 | 22 476 | France dette WEO 1980 → 2030, **millésime d'avril 2025** | ODbL + licence du producteur ; **client PyPI AGPLv3+** | **s'inspirer, 13/20** |
| **V-Dem** | 200 (page) | 42 515 | **aucune observation lue** | **CC BY-SA 4.0** → partage à l'identique imposé aux dérivés ; paquet R **sans licence** | sous condition, **à mesurer**, 8/11 non totalisé |
| **ONU WPP** | **401, 0 octet** sur l'API ; 200 sur le fichier en vrac (16 557 272 o) | — | vrac **1950 → 2101** ; France 1950 = 41 651,596 → 2101 = 68 473,408 | non lues | **API écartée** (jeton exigé), vrac sous condition, 13/17 non totalisé |

**Sept notes sur douze ne sont pas totalisées**, parce qu'un critère au moins n'a pas été mesuré.
La grille l'impose : *« un critère non mesuré s'écrit "non mesuré" et le total n'est pas fait. »*

## Les cinq pièges attrapés, tous du même genre

1. **DBnomics** : `200` avec **121 octets** et `num_found: 0` sur trois millésimes.
2. **Les conditions d'utilisation du FMI** : `200` avec **392 octets de HTML vide**.
3. **Jordà-Schularick-Taylor** : servi avec un `content-type` de classeur Excel, alors que **les
   octets eux-mêmes commencent par `<stata_dta>`**. Le type annoncé ment.
4. **L'ONU** : `401` avec **0 octet** et un en-tête `WWW-Authenticate: Bearer` — un jeton est
   exigé, donc un compte.
5. **Le FMI** : `500` en JSON et `200` en XML **pour la même requête**. Un échec de format n'est
   pas une source morte.

Et une leçon dans l'autre sens : **les deux premiers `403` de `sdmx.oecd.org` étaient de ma
faute** — une clé à 13 dimensions mal formée — ce qu'a prouvé le `200` obtenu après correction.
**Les `403` de `www.oecd.org`, eux, ont été rejoués quatre fois et restent une vérification
anti-robot.** Un `403` ne dit pas tout seul qui a tort.

## Ce qui reste ouvert

- **V-Dem n'a aucune observation lue** : sa profondeur est **inconnue**, pas « longue ». Et sa
  licence impose le **partage à l'identique** sur tout dérivé — à trancher avant d'y toucher.
- **Quatre sources ont leurs conditions « non lues »** (Maddison, Penn World Table, ONU,
  Jordà-Schularick-Taylor). Elles sont retenues *sous condition*, et la condition est
  exactement celle-là.
- **L'OCDE est retenue avec ses conditions illisibles** : les données répondent, le contrat non.
