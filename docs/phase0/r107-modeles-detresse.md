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
