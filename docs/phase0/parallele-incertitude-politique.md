# Phase 0 — incertitude de politique économique (EPU)

Chantier **Parallèle, lot P19**. Mesures prises le **11/12/2026**, deux voies :
la recherche FRED **de la production** (donc avec la clé réelle, par
`macro_us_search`) pour les métadonnées, et `fredgraph.csv` **sans clé** pour
les valeurs. Agent `FinTerminal-research/1.0`, une requête à la fois.

Famille Baker-Bloom-Davis, construite en comptant les articles de presse qui
associent économie, politique et incertitude. Rien de tout cela n'est servi
aujourd'hui : les 17 séries retenues rendent `series_key: null` dans
`macro_us_search`, ce qui veut dire « trouvée chez FRED, non servie par le
terminal ».

---

## 1. Ce qui existe, et dans quel état

Toutes en 200, `application/csv`, aucun trou (`.` absent de toutes les
colonnes de valeur).

| Série | Fréq. | Points | Début | Dernier point |
| --- | --- | ---: | --- | --- |
| `USEPUINDXD` | quotidienne | **15 318** | 1985-01-01 (103,83) | 2026-12-09 (410,98) |
| `USEPUINDXM` | mensuelle | 503 | 1985-01-01 (125,22) | **2026-11-01** (185,91) |
| `USEPUNEWSINDXM` | mensuelle | **1 523** | **1900-01-01** (139,91) | 2026-11-01 (236,40) |
| `CATEPUINDXM` | mensuelle | 502 | 1985-01-01 (213,68) | **2026-10-01** (267,02) |
| `GEPUCURRENT` | mensuelle | 359 | 1997-01-01 (77,18) | 2026-11-01 (308,14) |
| `GEPUPPP` | mensuelle | 359 | 1997-01-01 (81,58) | 2026-11-01 (316,64) |
| 11 catégories `EPU*` | mensuelle | 502 | 1985-01-01 | 2026-10-01 |

**`USEPUNEWSINDXM` remonte à janvier 1900** : 126 ans d'historique mensuel,
la série la plus profonde rencontrée dans ce dépôt. Elle ne mesure pas la même
chose que `USEPUINDXM` — c'est la seule composante fondée sur la presse, sans
les deux composantes fiscales qui n'existent pas avant-guerre.

**Et la recherche FRED ne trouve AUCUN indice de risque géopolitique** :
`geopolitical risk index` rend `count: 0`. Le GPR de Caldara-Iacoviello n'est
pas publié par FRED — écarté faute de source, pas par arbitrage.

---

## 2. Quatre intuitions réfutées par la mesure

### 2.1 « Daily, 7-Day » n'est pas une moyenne mobile sur 7 jours

C'est ce que la métadonnée FRED laisse croire, et c'est faux : **7-Day veut
dire sept jours par semaine**. Mesuré : **15 318 points pour 15 318 jours
civils, 0 trou** — donc tous les jours, samedis et dimanches compris, et les
valeurs de week-end sont réelles et vives :

| Jour | Valeur |
| --- | ---: |
| ven. 2026-12-04 | 291,88 |
| **sam. 2026-12-05** | **861,00** |
| dim. 2026-12-06 | 451,86 |
| lun. 2026-12-07 | 438,06 |

Sur les 30 derniers jours, le saut quotidien médian est de **188,4 points** et
le maximum de **612,6**, soit **77 % de l'amplitude du mois**. Une moyenne
glissante sur sept jours ne peut pas sauter de plus d'un septième de
l'amplitude : l'hypothèse est arithmétiquement exclue.

**Conséquence sur la doctrine des trous, et elle est à l'envers de celle du
volume short FINRA** : il n'y a aucun jour ouvré manquant à nommer ici, et un
filtre « jours ouvrés » **supprimerait deux septièmes de la série**. La règle
du dépôt n'est donc pas « nommer les trous » mais « lire la fréquence réelle
dans la donnée avant de supposer un calendrier de marché ».

### 2.2 Les catégories ne somment pas à l'ensemble — d'un facteur dix

Sur les **502 mois**, somme des 11 catégories rapportée à `CATEPUINDXM` :

| | valeur |
| --- | ---: |
| médiane | **10,68** |
| minimum | 6,22 |
| maximum | 25,81 |
| mois où la somme dépasse l'ensemble | **502 sur 502 (100 %)** |

Et ce n'est pas qu'une question d'échelle : **cinq catégories dépassent
SEULES l'indice d'ensemble la majorité du temps** — `EPUHEALTHCARE` sur 310
mois, `EPUREG` 276, `EPUENTITLE` 267, `EPUTAXES` 260, `EPUFISCAL` 232. Un même
article compte dans plusieurs catégories, et chaque catégorie est normalisée
pour elle-même.

**Donc : aucune somme, aucun empilement, aucune part du total.** Un graphique
empilé de ces onze séries serait faux d'un facteur dix, et une « part de
l'incertitude due au commerce » n'a pas de sens ici. C'est la même interdiction
que « ne jamais additionner les axes » du CRM, sur une autre donnée.

### 2.3 Il y a DEUX « Overall » américains, et ils diffèrent

`USEPUINDXM` et `CATEPUINDXM` portent tous deux le mot *Overall* dans leur
titre FRED. Sur leurs 502 mois communs, `CATEPUINDXM − USEPUINDXM` :

| | valeur |
| --- | ---: |
| médiane | **−10,78 points** |
| minimum | −70,67 |
| maximum | **+234,40** |

Et leur fraîcheur diffère : `USEPUINDXM` va jusqu'au **2026-11-01**, le
catégoriel seulement jusqu'au **2026-10-01**. Deux séries de même nom, un mois
d'écart de fraîcheur, jusqu'à 234 points d'écart de valeur. Les libellés
servis doivent les distinguer, sans quoi l'appelant croit lire la même chose.

### 2.4 Le mensuel n'est pas la moyenne du quotidien

Sur **503 mois**, l'écart entre la moyenne des jours du mois et le point
mensuel publié vaut **17,30 % en médiane et jusqu'à 172,28 %**. Agréger le
quotidien pour obtenir du mensuel fabriquerait donc un **troisième** chiffre,
différent des deux que la source publie. `frequency=m` sur la série quotidienne
est une transformation de FRED, pas la série mensuelle : les deux sont servies
séparément et ne se substituent pas.

---

## 3. Des zéros qui sont de vrais zéros

| Série | Mois à 0,0 | Période |
| --- | ---: | --- |
| `EPUSOVDEBT` | **38** | 1985-01 → 2013-11 |
| `EPUFINREG` | 4 | 1985-02 → 2004-03 |

Aucun article sur la dette souveraine ce mois-là : c'est **une mesure, pas une
absence**. La doctrine `null ≠ 0` joue donc ici dans le sens qu'on oublie —
il faut **conserver** ces zéros, pas les convertir en `null`. Un `or None` sur
une valeur fausse de ce côté-là effacerait 38 mesures réelles.

---

## 4. Les deux variantes mondiales, et le signe qui change

`GEPUCURRENT` (PIB à prix courants) et `GEPUPPP` (PIB en parité de pouvoir
d'achat) sont le même indice, pondéré deux fois. Sur 359 mois communs :

| | valeur |
| --- | ---: |
| écart médian PPA − courant | **+1,29 point (+1,01 %)** |
| minimum | **−45,49** |
| maximum | **+25,84** |
| mois où PPA > courant | 203 |
| mois où PPA < courant | **156** |

**Le signe change 156 fois sur 359** : aucune des deux n'est systématiquement
au-dessus, donc l'une ne se déduit pas de l'autre et choisir pour l'appelant
serait un arbitrage caché. Même situation que `CP` / `CPATAX` sur les profits
du BEA (8,9 % d'écart) et que les deux variantes de notation de la courbe euro
(71,93 pb à 10 ans) : **les deux, sous des libellés qui nomment la pondération**.

---

## 5. Ce que ces mesures tranchent

1. **DEUX groupes, pas un de dix-sept.** Le dépôt dit qu'un groupe est l'unité
   de **chargement** de `/macro/us/extended`, pas une catégorie de rangement —
   c'est l'argument qui a créé `profits` à deux séries. Un groupe unique
   ferait payer **17 appels FRED** à qui ne veut que l'indice principal. D'où
   `uncertainty` (6 indices d'ensemble) et `uncertainty_topics` (11 catégories).
2. **Par le client FRED existant, avec sa clé** — et pas par `fredgraph.csv`
   sans clé, bien que la mesure prouve que ce chemin répond. Un second chemin
   d'accès au même fournisseur contournerait `FRED_LIMITER`, le cache, les
   versions de clé et le 422 avant appel. La production porte la clé
   (`fred.key_present: true`, lu sur `/health`), donc le chemin sans clé ne
   résout aucun problème réel ; il reste noté ici comme voie de secours mesurée.
3. **Aucun verdict, aucun seuil.** Un indice d'incertitude élevé n'est ni un
   signal de vente ni une prévision. Les quatre vocabulaires du dépôt ne sont
   pas étendus, et le mot « extrême » n'entre pas plus ici qu'au positionnement
   CFTC.
4. **Le plafond MCP mord sur la quotidienne** : 15 318 points, donc très
   au-dessus des ~2 000 que les 200 Ko portent. Le refus et son `narrow_with`
   existent déjà ; aucune mécanique neuve.
