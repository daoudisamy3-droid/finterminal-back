# D284 — la tolérance de somme des poids du benchmark

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de la
décision. Mesures du 2026-12-25, rejouables par `d284_mesure.py` et
`d284_quantum.py`.

## Le symptôme

`tests/test_benchmark_composition_network.py::test_the_benchmark_really_is_a_fund_and_serves_the_four_usable_blocks`
échouait sur `abs(sum(poids) - 1.0) <= WEIGHT_SUM_TOLERANCE` :

| | |
|---|---:|
| somme servie | **0,999 900 010 04** |
| écart | **9,999e-05** |
| tolérance | **1e-06** |
| rapport | **cent fois trop serrée** |

Défaut **préexistant**, vérifié comme tel : le test échoue aussi sur l'arbre
remisé et ne référence pas `fund_book`.

## L'explication écrite dans la dette est FAUSSE

La dette disait : *« les onze poids sont rendus arrondis à quatre décimales, donc
l'erreur d'arrondi cumulée sur onze termes peut atteindre ~5,5e-04 »*.

**Mesuré, les flottants servis portent 8 à 11 décimales** (`0.00090000004`,
`0.12100001`, `0.105299994`). La borne d'arrondi correspondante vaut 5,5e-11 à
5,5e-08 — **mille à dix millions de fois trop peu** pour expliquer un écart de
1e-04. L'hypothèse était plausible et elle est démentie par la mesure ; c'est
exactement pourquoi l'étape 1 de la dette demandait de borner l'écart **observé**
et non de le déduire de l'arrondi.

## Le vrai mécanisme, et il est net

Hypothèse de remplacement, posée avant la seconde lecture : *Yahoo publie des
pourcentages au centième, donc chaque poids est un multiple de `1e-4`, et la
somme de onze multiples de `1e-4` ne tombe pas sur 100,00 % mais sur 99,99 % ou
100,01 %.*

| vérification sur 8 fonds | résultat |
|---|---:|
| poids examinés | 88 |
| **poids non multiples de `1e-4`** | **0** |
| quanta d'écart observés | **`-1`, `0`, `+1`** |
| reste au-delà des quanta | ≤ **2,1e-08** (le `float32`) |

L'écart est donc un nombre **entier** de quanta, jamais une accumulation de
bruit.

| fonds | somme − 1 | quanta |
|---|---:|---:|
| ISDW.L | −9,999e-05 | −1 |
| IWDA.AS | −1,000e-04 | −1 |
| VWCE.DE | +2,0e-09 | 0 |
| SPY | −9,998e-05 | −1 |
| VTI | +6,0e-09 | 0 |
| EUNL.DE | −1,000e-04 | −1 |
| ISAC.L | −1,000e-04 | −1 |
| QQQ | +1,000e-04 | +1 |

### La fixture historique était un tirage chanceux

Les onze poids sur lesquels `1e-6` avait été calibré sont eux aussi **tous**
multiples de `1e-4`, et leur somme tombe à **zéro quantum** de 1,0000. La
tolérance avait donc été posée sur un tirage favorable pris pour une propriété de
la source. Elle est maintenant doublée d'une seconde fixture, la composition
réelle du 2026-12-25, qui s'écarte d'**un** quantum — le cas ordinaire, 6 fonds
sur 8.

## La tolérance retenue, et le calcul est à côté de la constante

```python
SECTOR_WEIGHT_QUANTUM = 1e-4
WEIGHT_SUM_TOLERANCE = 3 * SECTOR_WEIGHT_QUANTUM
```

Le facteur 3 est un **choix**, écrit comme tel, encadré par deux inégalités que
deux tests vérifient :

| contrainte | valeur | marge |
|---|---:|---:|
| au-dessus de l'écart **observé** maximum | 1,00008e-04 | **×3** |
| sous le **moindre poids réellement servi** (ISDW.L, 0,09 %) | 9,0e-04 | **×3** |

La borne **théorique** de onze arrondis au centième — 5,5e-04 — est écartée
exprès : elle ne laisserait que **1,6 fois** de marge sous ce moindre poids, et
aucun fonds mesuré n'en approche. *On borne l'écart observé, pas l'écart
concevable.*

## UNE tolérance faisait TROIS métiers

C'est l'autre moitié du lot, et elle n'était pas dans la dette.

| emploi | nature | tolérance |
|---|---|---|
| la somme servie par Yahoo | quantifiée par la source au centième de point | **`WEIGHT_SUM_TOLERANCE` = 3e-4** |
| l'identité `gap_sum == mapped − benchmark` | flottant maison | `EXACTNESS_TOLERANCE` = 1e-6 |
| « la part non classée du portefeuille est nulle » | une part en euros, pleine précision | `EXACTNESS_TOLERANCE` = 1e-6 |

Élargir la constante unique aurait fait lire **0,03 % de portefeuille non classé**
comme « rien n'est non classé ». Même leçon qu'en D278 : une constante lue des
deux côtés rend un test vert des deux côtés. Les deux sont désormais **servies
côte à côte** dans `totals`, parce que `gap_sum_closes` les emploie toutes les
deux et qu'un lecteur doit pouvoir refaire le calcul. `SECTOR_GAPS_SHAPE_VERSION`
passe `v1` → `v2`.

## TROIS DÉFIS SONT TOMBÉS À ZÉRO SUR LA PREMIÈRE VERSION DE CE LOT

Et pour une seule raison, qui est le défaut que ce lot corrige, commis en le
corrigeant : **les tests épinglaient les constantes et leur rapport, jamais la
conséquence.**

| défi | avant | après |
|---|---:|---:|
| les deux tolérances refusionnent | **0** | 1 |
| la somme est arrondie avant d'être jugée | **0** | 1 |
| l'identité arithmétique est desserrée | **0** | **0**, et c'est normal |

Trois tests de comportement ont été ajoutés : la composition réelle écartée d'un
quantum est **acceptée** et sa somme n'est jamais arrondie ; 0,03 % de
portefeuille non classé ne **ferme pas** l'écart ; et l'écart ferme bien quand
rien n'est non classé.

### Le défi 5 reste à zéro, et c'est une propriété du garde-fou

L'identité de somme tient **par construction** — ce module la calcule lui-même —
donc aucune entrée ne peut la faire dévier dans la bande `1e-6`…`3e-4` où le
desserrement se verrait. Elle n'attrape qu'un défaut **futur** de cette
arithmétique. Écrire un test qui épingle la constante lue à cette ligne serait
épingler l'implémentation, c'est-à-dire refaire le défaut corrigé ici. La limite
est donc **écrite**, dans le module et dans un test qui dit ce qui *est*
vérifiable : l'identité ferme à moins de `1e-15`, pas « à la tolérance près ».

## Une observation à part, inscrite et non traitée ici

La composition relue le 2026-12-25 sert **`financial_services: 0,0022`** là où la
fixture d'octobre portait un **zéro mesuré**, documenté comme la signature du
filtre AAOIFI qui exclut l'intermédiation. 0,22 % de services financiers dans un
ETF *shariah* est soit une classification Yahoo grossière, soit un changement
réel de composition — les deux lectures appellent des réactions différentes, et
aucune ne se tranche sans mesure. Inscrit en **D286**.

## Vérification

| contrôle | résultat |
|---|---:|
| `tests/test_benchmark_composition.py` | **69 → 72 tests** |
| `tests/test_benchmark_composition_network.py` | **6 passés** (le rouge est levé) |
| périmètre benchmark / secteurs / portefeuille | **851 passés, 0 échec** |

## Scripts de mesure

- `d284_mesure.py` — les sommes servies, les écarts, les décimales
- `d284_quantum.py` — les 88 poids contre le quantum de `1e-4`
- `d284_defis.py` — les huit défis
