# R107 — les huit modèles de détresse, et ce que nos données permettent vraiment

Lot P23. `JerBouma/FinanceToolkit` a été mesuré **15/20 et écarté comme
dépendance** (`pip install --dry-run` rend `ResolutionImpossible` : il exige
`yfinance>=1.6` contre notre `yfinance<0.3`), retenu comme **source de
formules**. Sur les 13 capacités de sa case, **13 sont déjà construites ici**.
Le seul apport réel : **huit modèles de détresse que nous n'avons pas** —
Ohlson, Zmijewski, CHS, Shumway, Springate, Taffler, Fulmer, Grover.

**Les formules et les coefficients sont recopiés depuis les publications
d'origine, jamais le code**, et chaque modèle entre avec sa référence.

## Critères, posés le 2026-12-27 AVANT toute écriture de formule

### C1 — lesquels de ces huit sont calculables avec NOS données ?

C'est le critère qui décide de la taille du lot, et **je le mesure avant tout le
reste parce qu'il peut réfuter l'énoncé**. La file dit « posés dans le module de
scores de qualité qui a déjà la bonne forme » — cette phrase suppose que les
huit se calculent sur des fondamentaux. Je ne le crois pas, et voici la
prédiction que je pose, modèle par modèle, à partir de la seule lecture des
publications :

| modèle | entrées hors de nos 37 concepts | prédiction |
|---|---|---|
| **Zmijewski** (1984) | aucune | **calculable** |
| **Springate** (1978) | aucune | **calculable** |
| **Grover** (2001) | aucune | **calculable** |
| **Fulmer** (1984) | aucune | **calculable** |
| **Taffler** (1983) | un « no-credit interval » qui divise par des charges d'exploitation JOURNALIÈRES | **à trancher** |
| **Ohlson** (1980) | l'actif est déflaté par un **indice de prix du PNB** | **à trancher** |
| **CHS** (2008) | capitalisation, volatilité, rendement en excès d'un indice | **non calculable sans une seconde source** |
| **Shumway** (2001) | taille relative au marché, rendement en excès, volatilité | **non calculable sans une seconde source** |

**Les quatre premiers sont vérifiés terme à terme contre `CONCEPTS`, et la
prédiction tombe si un seul terme manque.** Les quatre autres sont le vrai sujet
de ce critère : un modèle de marché posé dans un module de scores comptables
hériterait d'une couverture et d'une date qui ne sont pas les siennes.

### C2 — S5 : aucun modèle servi sans réplication sur un jeu témoin

La règle du dépôt (`docs/parallele/specs.md` §S5) : « recalcul indépendant sur un
jeu témoin, par exemple les exemples publiés des auteurs des scores ».

**Prédiction réfutable, et c'est la plus dure de ce lot : pour chaque modèle
retenu, un cas chiffré est reproduit au centième.** Le cas vient de la
publication d'origine ou, à défaut, d'un jeu construit à la main dont chaque
terme est écrit dans le document — jamais d'un chiffre que je produirais
moi-même et que je comparerais à lui-même.

**Un modèle dont la réplication échoue n'est PAS servi.** Il est écrit comme
non répliqué, avec ce qui a été tenté. C'est exactement ce que S5 appelle un
modèle suspendu.

### C3 — le vocabulaire : aucun verdict, et le mot « détresse » ne sort pas

Le module porte déjà Altman et Beneish et leur doctrine : les seuils publiés sont
servis **comme références** dans `definitions`, et la position du chiffre sort en
`below_lower_reference_threshold` / `between_reference_thresholds` /
`above_upper_reference_threshold`. **Jamais « zone de détresse », jamais
« faillite probable ».**

Un test du dépôt verrouille déjà l'absence de ces mots dans le payload ; **ce lot
doit le passer sans l'élargir.** La mesure qui justifie la doctrine est
rappelée : 9,3 % des émetteurs us-gaap franchissent le seuil de Beneish — un
seuil qu'un dixième d'une population franchit est une coordonnée, pas un
jugement.

### C4 — la couverture, mesurée et pas promise

Pour chaque modèle retenu : part des émetteurs du bulk qui ont **tous** ses
termes. Attendu bas, comme le ROIC à 13,6 % et Beneish à ~7 %. **Un terme absent
rend le score `null` avec son statut, jamais un zéro** — et un modèle qui
compterait un terme manquant comme nul fabriquerait un jugement défavorable à
partir d'un trou de données, la forme la plus discrète du chiffre faux.

Les cinq statuts existants sont réutilisés tels quels (`computed`,
`missing_inputs`, `undefined`, `not_applicable`, et `partial` qui reste propre à
Piotroski). **Aucun statut neuf** : six vocabulaires de statut dans un même
payload seraient illisibles.

### C5 — ce qui ne doit pas changer

- **Aucun changement de schéma, aucun `ALTER TABLE`** : les scores sont calculés
  à la lecture depuis `fundamentals_long`, comme les six déjà servis.
- **Aucune dépendance ajoutée.** `FinanceToolkit` n'est pas installé, et son
  conflit d'épingle est la raison mesurée, pas une préférence.
- **Le bilan non classé reste `not_applicable`** sur tout modèle qui lit l'actif
  courant — c'est le cas de six des huit. Banques et assureurs publient un bilan
  sans distinction courant / non courant, et le critère est **dans la donnée**,
  jamais dans un code SIC.
- **`QUALITY_CACHE_VERSION` est bumpé**, la forme du payload changeant.

## Règle de décision, écrite avant de mesurer

- **C2 est bloquant, modèle par modèle.** Pas de réplication, pas de service.
- **Un modèle que C1 déclare non calculable n'est pas approché par un
  substitut.** Remplacer un rendement en excès par autre chose donnerait un
  nombre qui porte le nom d'un modèle publié sans en être un. Il est écrit comme
  hors de portée, avec ce qu'il faudrait.
- **Si C1 réfute moins de modèles que prévu, tant mieux** : la prédiction est
  écrite pour être fausse dans ce sens-là aussi, et la réfutation sera notée.
- Le lot livre **ce qui passe C1 et C2**, et **nomme le reste** — il ne se
  déclare pas fini en ayant servi huit noms dont la moitié seraient des
  approximations.

## C1 — quatre sur huit, et la prédiction n'est PAS réfutée

Vérification terme à terme contre les 37 concepts de `xbrl_facts` :

| modèle | termes comptables | ce qui manque | verdict |
|---|---:|---|---|
| **Zmijewski** (1984) | 3 | — | **calculable** |
| **Springate** (1978) | 4 | — | **calculable** |
| **Grover** (2001) | 3 | — | **calculable** |
| **Fulmer** (1984) | 9 | — | **calculable (puis suspendu, voir C2)** |
| **Taffler** (1983) | 3 | `X4`, un « no-credit interval » qui divise par des charges d'exploitation **journalières** | incomplet |
| **Ohlson** (1980) | 5 | `X1`, l'actif déflaté par un **indice de prix du PNB** | incomplet |
| **CHS** (2008) | 3 | rendement mensuel en excès, volatilité à 3 mois, capitalisation relative, valeur de marché des fonds propres | **hors de portée** |
| **Shumway** (2001) | 2 | taille relative au marché, rendement annuel en excès, écart-type des résidus de régression | **hors de portée** |

La prédiction du protocole — quatre calculables, deux à trancher, deux non
calculables — **tombe exactement**, modèle par modèle.

**Aucun des quatre écartés n'est approché par un substitut.** Remplacer un
rendement en excès par autre chose donnerait un nombre qui porte le nom d'un
modèle publié sans en être un, ce qui est pire que son absence. Et les deux
modèles de marché ne sont pas déplaçables ici par commodité : posés dans un
module de scores comptables, ils hériteraient d'une couverture et d'une date qui
ne sont pas les leurs.

## C2 — trois répliqués, et FULMER EST SUSPENDU

Le critère bloquant. Chaque terme du jeu témoin est écrit, et le résultat attendu
est calculé **à la main depuis la formule publiée** — pas produit par le code puis
comparé à lui-même.

| modèle | attendu | obtenu |
|---|---:|---:|
| **Springate** — 1,03(0,20) + 3,07(0,16) + 0,66(0,56) + 0,40(1,20) | **1,5468** | 1,5468 |
| **Grover** — 1,650(0,20) + 3,404(0,16) − 0,016(0,10) + 0,057 | **0,930040** | 0,930040 |
| **Zmijewski** X(+) — socle −1,3799, terme +0,008 | **−1,3719** | −1,3719 |
| **Zmijewski** X(−) — même socle, terme −0,008 | **−1,3879** | −1,3879 |

### Fulmer n'est pas servi, et c'est une décision

Son modèle à neuf facteurs porte neuf coefficients, et **aucune source consultée
ne les publie.** Les écrire de mémoire dans un terminal financier serait
exactement le défaut que ce dépôt traque — une conclusion posée avant la mesure.
S5 le nomme : « aucun modèle servi sans validation ». Statut
`coefficients_not_replicated`.

Ce qui manque est **la publication, pas la donnée** : les neuf termes comptables
sont tous disponibles, et le lot rouvrira le jour où elle sera lue. Écrire le
contraire serait plus confortable et faux.

### Le signe de Zmijewski est disputé, et il est SERVI comme tel

Le terme de liquidité porte un coefficient de **0,004**, déclaré non significatif
dans la publication d'origine, et **les reprises secondaires se contredisent sur
son signe** : plusieurs écrivent `− 0,004 × (actif courant / passif courant)`,
d'autres `+ 0,004`.

Le dépôt n'arbitre pas un désaccord de sources par préférence. **Les deux signes
sont calculés** — `value` porte la variante positive, `value_negative_sign`
l'autre — et quand les deux placent le score **de part et d'autre du seuil**, la
`position` sort à **`null`** avec `liquidity_sign_disputed`.

> **Le score, lui, reste servi.** C'est un chiffre, et le lecteur doit pouvoir
> voir de combien le désaccord le déplace. Mesuré sur un cas extrême — actif
> courant 950, passif courant 1 — les deux variantes tombent à **+3,80** et
> **−3,80**, de part et d'autre de zéro.

### Et une correction, faite dans le code avant d'être écrite ici

J'avais annoté la constante de Grover comme valant « près de trois fois la
largeur de la zone grise ». **Le quotient dit 1,9** : 0,057 / 0,03. Le chiffre a
été corrigé dans le module et un test le verrouille. L'annotation était plausible
et fausse, ce qui est précisément le cas où personne ne la vérifie.

## C4 — MA PRÉVISION EST RÉFUTÉE, et dans le bon sens

Mesuré sur l'archive `companyfacts.zip` déjà présente sur le disque (datée du
**2026-09-18**, aucun appel réseau), **échantillon d'une entrée sur 15** :

| modèle | notés | couverture |
|---|---:|---:|
| **Grover** (2001) | 723 | **70,5 %** |
| **Zmijewski** (1984) | 659 | **64,2 %** |
| **Springate** (1978) | 504 | **49,1 %** |
| *Altman Z″ (témoin)* | 567 | *55,3 %* |
| *ROIC (témoin)* | 96 | *9,4 %* |

Sur **1 026** émetteurs portant au moins un exercice, dont **14,7 %** à bilan non
classé (la documentation en annonce ~16 % : l'ordre de grandeur se recoupe).

**Le protocole annonçait une couverture « basse, comme le ROIC à 13,6 % et
Beneish à ~7 % ». Elle est de 3 à 7 fois supérieure, et la raison est
mesurable** : aucun des trois ne lit les tags de **dette courante**, absents chez
57 % des émetteurs à bilan classé, et ce sont eux qui coulent le ROIC — 9,4 % sur
ce même échantillon, à côté de 70,5 % pour Grover.

L'ordre des trois s'explique de la même façon : Grover ne demande que l'actif, le
couple courant, le résultat opérationnel et le résultat net ; Zmijewski ajoute le
passif total ; Springate ajoute en plus le résultat avant impôt **et** le chiffre
d'affaires. Chaque terme supplémentaire coûte des émetteurs.

**Le périmètre est nommé, et il n'est pas celui des chiffres documentés
ailleurs** : ce sont les entrées de l'archive elle-même, pas le périmètre
d'ingestion (émetteurs US vivants de `universe`), qui aurait demandé la base. Le
témoin ROIC le montre — 9,4 % ici contre 13,6 % documenté. Les deux mesures
répondent à deux questions, et c'est pourquoi le témoin est dans le tableau.

## C5 — ce qui n'a pas changé

| contrôle | résultat |
|---|---|
| schéma de base | **inchangé**, aucun `ALTER TABLE` — les scores se calculent à la lecture |
| dépendances | **aucune ajoutée** ; `FinanceToolkit` n'est pas installé |
| bilan non classé | **`not_applicable`** sur les trois, le critère restant dans la donnée |
| statuts | **aucun neuf** — les quatre existants suffisent |
| vocabulaire | **aucun verdict** ; le test de doctrine passe **sans avoir été élargi** |

Ce dernier point a mordu : `calibration_population` portait « 40 faillites et 800
survivants », et le mot `faillite` est dans la liste interdite du test. Réécrit en
« 40 sociétés en défaut et 800 appariées ». Le test a eu raison, et l'élargir
aurait été le geste à ne pas faire.

## Vérifications

| contrôle | résultat |
|---|---|
| tests du lot | **14 passent** |
| `tests/test_quality_scores.py` | **56 passent** |
| périmètre `quality` | **98 passent** |
| appels réseau | **0** — archive déjà sur le disque |
