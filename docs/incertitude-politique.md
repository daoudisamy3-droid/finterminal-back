# Incertitude de politique économique — décision

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de
la décision. Mesures : `docs/phase0/parallele-incertitude-politique.md`.

Chantier **Parallèle, lot P19**, livré le 11/12/2026. **17 séries FRED**
ajoutées au registre `app/services/macro_extended.py` (75 → **92**), en
**deux groupes** : `uncertainty` (6) et `uncertainty_topics` (11).

## Ce que cette famille apporte que le dépôt n'avait pas

Le terminal savait déjà dire **combien** le marché paie pour se couvrir : le
VIX, les indices de stress de Chicago et de Saint-Louis, les spreads de
crédit. Aucune de ces séries ne dit **de quoi** on s'inquiète.

La famille Baker-Bloom-Davis se construit en comptant les articles de presse
qui associent économie, politique et incertitude — donc elle mesure autre
chose, par une méthode qui n'est pas de marché. Et elle se décompose : les onze
indices par sujet disent si l'inquiétude porte sur le commerce, la politique
monétaire, le budget, la dette souveraine ou la réglementation.

## Deux groupes, et c'est la doctrine du dépôt qui l'impose

Un groupe est l'unité de **chargement** de `/macro/us/extended`, pas une
catégorie de rangement — c'est l'argument qui a créé le groupe `profits` à deux
séries. Un groupe unique de dix-sept ferait payer **17 appels FRED** à qui ne
veut que l'indice principal.

| Groupe | Séries | Répond à | Coût mesuré |
| --- | ---: | --- | ---: |
| `uncertainty` | 6 | « l'incertitude monte-t-elle ? » | 6 appels, 10 244 o |
| `uncertainty_topics` | 11 | « de quoi ? » | 11 appels, 17 366 o |

Conséquence sur le budget, et elle est dite dans la description MCP : le
chargement **complet** passe de 66 à **83 appels**, soit **42,0 s** d'attente
imposée par le débit FRED — le double du délai de 30 s du relais. Trois groupes
coûtent au pire **44 appels, 16,0 s**. Le levier reste celui du dépôt : on
**borne l'appelant** (`groups` obligatoire, 3 au plus), on ne desserre pas le
budget.

## Par le client FRED existant, avec sa clé

Les mesures ont été prises sans clé sur `fredgraph.csv`, et ce chemin répond.
Il n'est pourtant **pas** utilisé : un second chemin d'accès au même
fournisseur contournerait `FRED_LIMITER`, le cache, les versions de clé et le
422 avant appel. La production porte la clé (`fred.key_present: true`, lu sur
`/health`), donc le chemin sans clé ne résout aucun problème réel. Il reste
nommé dans la Phase 0 comme voie de secours mesurée — et c'est déjà celui que
`scripts/extract_macro_extended_fixtures.py` emploie pour figer les fixtures.

## Trois pièges mesurés, chacun capable d'un chiffre faux et plausible

### 1. Les onze sujets ne s'additionnent pas — d'un facteur dix

Sur 502 mois, leur somme vaut **10,68 fois** l'indice d'ensemble catégoriel en
médiane (6,22 au minimum, 25,81 au maximum) et le dépasse sur **502 mois sur
502**. Pire : **cinq sujets dépassent seuls l'ensemble la majorité du temps** —
`EPUHEALTHCARE` sur 310 mois, et sa popularité FRED est de 7 sur 100.

Un même article compte dans plusieurs sujets et chacun est normalisé pour
lui-même. **Aucun empilement, aucune part du total** : un graphique empilé
serait faux d'un facteur dix, et « la part de l'incertitude due au commerce »
n'a pas de sens. Même interdiction que « ne jamais additionner les axes ».

### 2. Deux séries portent le mot « ensemble », et elles diffèrent

`USEPUINDXM` (l'indice d'ensemble) et `CATEPUINDXM` (l'ensemble **catégoriel**)
portent tous deux *Overall* dans leur titre FRED. Écart mesuré sur 502 mois
communs : **−10,78 points en médiane, jusqu'à +234,40**. Et leur fraîcheur
diffère d'un mois (2026-11-01 contre 2026-10-01).

Les libellés servis les distinguent — le mot `CATEGORIEL` est dans l'un et pas
dans l'autre — et un test le verrouille. Sans cela, l'appelant croit lire la
même chose.

### 3. La série quotidienne n'est pas une moyenne mobile

La métadonnée FRED dit « Daily, 7-Day », ce qui se lit naturellement comme une
moyenne sur sept jours. C'est faux : **sept jours par semaine**. Mesuré,
**15 318 points pour 15 318 jours civils, 0 trou**, et les valeurs de week-end
sont réelles et vives (samedi 2026-12-05 à **861,00** contre 291,88 la veille).
Le saut quotidien médian est de 188,4 points, le maximum de 612,6, soit **77 %
de l'amplitude du mois** — arithmétiquement impossible pour une moyenne à sept
termes.

**Et la doctrine des trous s'applique à l'envers de celle du volume short
FINRA** : il n'y a aucun jour ouvré manquant à nommer, et un filtre « jours
ouvrés » **supprimerait deux septièmes de la série**. La règle n'est donc pas
« nommer les trous » mais **lire la fréquence réelle dans la donnée avant de
supposer un calendrier de marché**.

Corollaire : le point mensuel **n'est pas** la moyenne des jours — 17,30 %
d'écart médian, jusqu'à 172,28 %. Agréger la quotidienne fabriquerait un
troisième chiffre, différent des deux publiés. Les deux séries coexistent au
registre et ne se substituent pas.

## Les deux pondérations mondiales, parce que le signe change

`GEPUCURRENT` (PIB à prix courants) et `GEPUPPP` (parité de pouvoir d'achat)
sont le même indice pondéré deux fois. Écart médian de **+1,29 point**, mais le
signe **change 156 fois sur 359 mois**, de −45,49 à +25,84. Aucune ne résume
l'autre ; choisir pour l'appelant serait un arbitrage caché. Les deux sont
servies, la pondération **nommée** dans chaque libellé — comme `CP` / `CPATAX`
sur les profits du BEA et les deux variantes de notation de la courbe euro.

## Des zéros qui sont de vrais zéros

`EPUSOVDEBT` vaut **0,0 sur 38 mois** jusqu'en novembre 2013, `EPUFINREG` sur
4 mois. Aucun article sur le sujet ce mois-là : **c'est une mesure, pas une
absence**. La doctrine `null ≠ 0` joue donc dans le sens qu'on oublie — il faut
**conserver** ces zéros. Un `or None` les effacerait, et avec eux 42 mesures
réelles.

## Aucun verdict, aucun seuil

Un indice d'incertitude élevé n'est ni un signal de vente ni une prévision. Les
quatre vocabulaires du dépôt ne sont pas étendus et le mot « extrême » n'entre
pas plus ici qu'au positionnement CFTC.

Le test qui le vérifie porte sur la **structure** — aucun champ `signal`,
`verdict`, `score`, `zone`, `seuil`… — et pas sur des sous-chaînes. C'est une
leçon payée **deux fois dans la même session** : la première version cherchait
« achat » dans tout le payload et attrapait « parité de pouvoir d'**achat** »,
après que le lot P7 avait produit le même faux positif en cherchant
« baissier » dans une note disant « ni un pari baissier ». **Un mot français
court est presque toujours contenu dans un autre** : on teste la forme, et on
ne cherche en sous-chaîne que des expressions sans homonyme.

## Ce qui n'est pas servi

- **Le risque géopolitique.** La recherche FRED rend `count: 0` sur
  `geopolitical risk index` : le GPR de Caldara-Iacoviello n'y est pas publié.
  Écarté **faute de source**, pas par arbitrage — à reprendre si une source
  primaire licenciée apparaît. **Levé le
  2026-12-12** (R69) : le site des auteurs la publie sous Creative Commons BY —
  `docs/phase0/risque-geopolitique.md`, code en R69-1.
- **La famille `EMV`** (Equity Market Volatility Tracker, ~30 séries
  mensuelles depuis 1985, décomposée par thème). Mesurée présente et vivante,
  non retenue dans ce lot : elle décompose la volatilité *boursière* attribuée
  à l'actualité, ce qui est une troisième chose encore, et trente séries de
  plus auraient demandé un troisième groupe. Candidate à un lot propre.
- **`USEPUFEARINDX`** (Migration Fear Index) : trimestriel, dernier point
  2026-04-01, donc huit mois de retard. Écarté sur sa fraîcheur.
