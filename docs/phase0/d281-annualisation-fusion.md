# D281 — annualiser par les OBSERVATIONS, pas par les séances

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de la
mesure. Lot livré le 2026-12-25, mesures refaites le même jour en production.

## Le défaut

`merge_stale` (`app/services/portfolio_performance.py`) compose le rendement
d'une séance reportée avec celui de la séance fraîche suivante. La chaîne de
statistiques compte alors **moins d'observations que de séances**, et chaque
observation **couvre plus d'une séance**. `own_block` et `relative_block` les
annualisaient toutes par `√252`, ce qui sur-annualise d'un facteur
`√(séances couvertes / observations)`.

L'approximation était **déjà déclarée** dans `assumptions` (« Annualisation par
√252 par observation, y compris pour une observation fusionnée sur deux
séances ») : ce n'était pas un chiffre faux caché, c'était une approximation
nommée dont la **taille** n'avait pas été mesurée.

## La mesure, refaite AVANT d'écrire le correctif

Production, fenêtre 1 an, séance du **2026-12-24**, forme `v6` (avant le lot) :

| compteur | valeur |
|---|---:|
| séances | **212** |
| observations de statistiques | **203** |
| séances fondues | **7** |
| séances **en attente** (queue) | **1** |
| **séances couvertes** = 203 + 7 | **210** |

| chiffre servi | servi (√252) | corrigé | écart | sur-annualisation |
|---|---:|---:|---:|---:|
| volatilité du portefeuille | 31,984383 % | **31,446793 %** | **0,538 point** | **+1,71 %** |
| écart de suivi (199 obs) | 26,771890 % | **26,061291 %** | **0,711 point** | **+2,73 %** |

Sharpe, Sortino, ratio d'information, bêta et corrélation sont `null` faute
d'historique : **l'effet ne porte que sur ces deux chiffres**. Le bêta et la
corrélation n'ont de toute façon aucune unité de temps et ne sont jamais
annualisés — un test le vérifie sur quatre facteurs différents.

## LA DETTE SE TROMPAIT D'UNE SÉANCE, ET CE LOT LA CORRIGE

La dette annonçait « **203 observations pour 211 séances** », donc +1,95 % et
+2,97 %, soit 0,612 et 0,773 point. **211 est la longueur de la chaîne de
statistiques** — 212 moins la première séance, qui n'a pas de rendement — et
elle **compte la séance en attente**, que précisément aucune observation ne
couvre. Le bon dénominateur est **210**, et l'effet servi est donc **plus petit
que prédit** : 0,538 point au lieu de 0,612, 0,711 au lieu de 0,773.

D'où `len(stats_chain) - own_pending` au point d'appel, et non `len(stats_chain)`.

**La leçon de méthode, et c'est la quinzième forme de la même :** une dette
énonce une mesure, pas une vérité. Celle-ci avait son chiffre, sa date et sa
source, et elle était fausse d'une séance — la prédiction a été refaite avant
d'écrire une ligne de correctif, pas après, et c'est la seule raison pour
laquelle l'écart s'est vu. *Un défaut à guetter : la conclusion écrite avant la
mesure.*

## Le correctif

```python
def annualization_for(observations: int, sessions_covered: int) -> float:
    if observations <= 0 or sessions_covered <= 0:
        return float(ANNUALIZATION_FACTOR)
    return ANNUALIZATION_FACTOR * observations / sessions_covered
```

- **`own_block(..., annualization=...)`** et **`relative_block(..., annualization=...)`**
  prennent le facteur ; omis, il retombe sur `252`, et le défaut de l'argument
  est le comportement d'avant **au bit près** (un test compare les `repr`).
- Trois facteurs calculés, un par chaîne, chacun depuis **ses propres**
  compteurs : portefeuille `len(own) / (len(stats_chain) - own_pending)`,
  indice `len(b_own) / (len(b_stats) - b_pending)`, chaîne jointe
  `len(p_joint) / (len(common) - joint_pending)`. Dans la fixture ils valent
  **242,935 / 244,696 / 239,217** — trois valeurs distinctes, et un test l'exige.
- **Le facteur employé est SERVI** sous `annualization_factor_effective` dans
  les trois blocs, à côté du `method.annualization_factor` nominal (252), que
  `method.annualization_factor_note` désigne désormais comme nominal.
  Un facteur appliqué et non servi serait un chiffre qu'on ne peut pas refaire.
- `PERFORMANCE_SHAPE_VERSION` **v6 → v7** (version documentaire : ce payload
  n'est pas caché).

## Sans fusion, RIEN ne bouge — et c'est vérifié au bit près

`observations == sessions_covered` donne un quotient de `1.0` exactement, donc
`252 * 1.0`, dont l'empreinte flottante est celle de l'entier. Deux tests le
posent : `annualization_for(n, n) == float(252)` avec égalité de `repr` pour
cinq valeurs de `n`, et un payload rejoué **sans aucune séance reportée** (le
drapeau `stale_lines` retiré, donc par le vrai chemin) dont les trois facteurs
sont `repr(252.0)`.

**Mais « l'indice ne bouge pas » est un état du portefeuille, pas une propriété
de l'indice.** La dette l'affirmait (« 205 obs pour 205 séances, aucune
fusion ») : c'est vrai en production et **faux dans la fixture**, où l'indice
reporte des séances et son facteur vaut 244,696. Un indice qui reporte une
clôture voit ses chiffres bouger comme le portefeuille, et c'est correct. Le
test porte donc sur l'invariant vrai, pas sur l'affirmation.

## Les huit défis

Le correctif a été attaqué en reposant le défaut de huit façons
(`d281_defis.py`). Tous font tomber au moins un test :

| défi | tests qui tombent |
|---|---:|
| 1. le facteur redevient 252 partout (le défaut d'origine) | **9** |
| 2. la séance en attente est recomptée couverte (**l'erreur de la dette**) | **1** |
| 3. le rapport est inversé (séances / observations) | **12** |
| 4. `own_block` ignore le facteur reçu | **1** |
| 5. `relative_block` ignore le facteur reçu | **1** |
| 6. le facteur n'est plus servi dans le bloc portefeuille | **6** |
| 7. la chaîne jointe emprunte le facteur du portefeuille | **1** |
| 8. la garde du zéro disparaît | **1** |

**Les défis 2 et 7 sont tombés à ZÉRO au premier passage**, et c'est le point à
retenir. La fixture n'a **aucune** séance en attente côté portefeuille
(`pending_tail_sessions == 0`) : les deux dénominateurs y coïncident, donc aucun
test bâti sur elle ne pouvait distinguer `len(stats_chain)` de
`len(stats_chain) - own_pending`. Le terme était **juste par accident de
fixture** — exactement la forme du défaut que ce lot corrige.

Deux tests de comportement les ferment : un payload où la **dernière séance de
la fenêtre** est marquée reportée (donc sans séance fraîche où se fondre), et un
test qui refait le facteur de **chaque** bloc depuis les compteurs de ce bloc et
exige que les trois diffèrent.

*Et le piège du second : la fixture porte des points au-delà d'`as_of`, que
`build_performance` coupe — marquer `points[-1]` ne produit aucune queue. La
séance à marquer est `coverage.last_session`.*

## Vérifications

| contrôle | résultat |
|---|---|
| `tests/test_d281_annualisation.py` | 4 échecs → 2 → 1 → **18 passés** |
| huit défis, premier passage | 7, **0**, 10, 1, ancre absente, 4, **0**, 1 |
| huit défis, après les deux tests de comportement | 9, 1, 12, 1, 1, 6, 1, 1 — **tous tombent** |
| périmètre `performance / benchmark / mirr` | **294 passés, 0 échec** |
| périmètre large `-m "not network"` | voir le journal du lot |
| fins de ligne | module 1 027 CRLF, test 399 CRLF, **0 LF nu** |

## Ce que ce lot ne fait pas

- Il ne touche **pas** `ANNUALIZATION_FACTOR` (252), ni dans `risk.py` ni dans
  `risk_metrics.py` : ces deux modules ne fusionnent aucune séance.
- Il ne change **pas** `assumptions` : l'approximation y était déclarée, elle
  n'y est plus, mais la phrase décrit la méthode générale et reste exacte pour
  un lecteur qui lit `annualization_factor_effective` à côté.
