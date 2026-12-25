# D278 — l'ampleur du défaut D260 sur la distribution sectorielle

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de la
décision. Mesures du 2026-12-25, sur les cadres `us-gaap` réels de la SEC.

La dette demandait une **mesure** avant tout correctif, dans cet ordre :
(1) combien d'émetteurs tombent dans une bande de forme split ; (2) selon le
chiffre, nommer la limite dans le payload **ou** refuser la métrique.

**Verdict : 1,02 %, pour un effet d'au plus 0,42 point de percentile.** On nomme
donc la limite. Et la mesure en a trouvé une autre, bien plus grosse, que la
dette ne cherchait pas.

## Le critère, posé AVANT toute lecture

Un émetteur est dit **de forme split** si le rapport `now / before` du nombre
d'actions tombe à moins de **0,5 %** (relatif) d'un rapport de division courant :
`1,5  2  3  4  5  10  20` et leurs inverses.

**0,5 % et pas 5 %** : une émission réelle qui atterrit à un demi-pour-cent d'un
facteur 2 ou 10 **exact** est improbable, là où une division y tombe pile, aux
arrondis du nombre d'actions déclaré près. Le critère est volontairement étroit —
il **minore** donc l'ampleur, et c'est le bon sens de l'erreur : on ne veut pas
compter une émission réelle comme une division.

Trois bandes de contrôle, posées elles aussi d'avance, parce qu'un critère étroit
seul ne dit pas si le reste de la queue est sain : `|variation|` > 50, > 100,
> 200 %.

## Point (1) — l'ampleur : 1,02 %

Exercice 2024, deux cadres SEC, **4 413 émetteurs** avec les deux côtés.

| rapport | variation | émetteurs |
|---:|---:|---:|
| 20 | +1 900 % | 1 |
| 10 | +900 % | 2 |
| 5 | +400 % | 1 |
| 4 | +300 % | 3 |
| 3 | +200 % | 4 |
| 2 | +100 % | 5 |
| 1,5 | +50 % | 14 |
| 0,5 | −50 % | 1 |
| 0,2 | −80 % | 5 |
| 0,1 | −90 % | 7 |
| 0,05 | −95 % | 2 |
| **total** | | **45 = 1,02 %** |

### Et l'effet sur ce qui est VRAIMENT servi : un percentile

C'est ce chiffre-là, et lui seul, qui autorise à nommer plutôt qu'à refuser.

| une variation de | percentile **servi** | sans les 45 | écart |
|---:|---:|---:|---:|
| 0 % | p37,62 | p37,66 | **−0,044 pt** |
| 1 % | p53,50 | p53,71 | **−0,208 pt** |
| 5 % | p68,73 | p69,09 | **−0,365 pt** |
| 10 % | p74,24 | p74,66 | **−0,421 pt** |

**Au plus 0,42 point de percentile.** Refuser la métrique pour cela coûterait
trois indicateurs sectoriels sur une distorsion inférieure au demi-point.

## Ce que la mesure a trouvé d'AUTRE, et que la dette ne cherchait pas

Les bandes de contrôle ont parlé plus fort que le critère principal :

| | émetteurs | dont de forme split |
|---|---:|---:|
| `\|variation\|` > 50 % | 793 (17,97 %) | 38 (4,8 %) |
| `\|variation\|` > 100 % | 344 (7,80 %) | 11 (**3,2 %**) |
| `\|variation\|` > 200 % | 233 (5,28 %) | 8 (3,4 %) |

Et la distribution servie, telle quelle :

| | |
|---|---:|
| p1 | **−98,63 %** |
| p5 | −83,44 % |
| médiane | +0,685 % |
| p95 | +225,67 % |
| p99 | **+6 313,18 %** |
| maximum | **+23 067 847 500 %** |

### L'hypothèse, posée avant lecture, et confirmée

*Si la queue haute vient d'un dénominateur minuscule, alors `before` y est de
quelques milliers d'actions. Si elle venait d'une erreur d'échelle de
déclaration, `before` et `now` seraient tous deux plausibles et leur rapport
serait une puissance de dix ronde.*

Les dix plus fortes hausses du cadre 2024 :

| CIK | actions t−1 | actions t | variation |
|---:|---:|---:|---:|
| 1852317 | **1** | 230 678 476 | +23 067 847 500 % |
| 1763415 | **4** | 73 980 000 | +1 849 499 900 % |
| 1903709 | 100 | 229 000 001 | +228 999 901 % |
| 1948864 | 10 | 9 815 749 | +98 157 390 % |
| 1304280 | 1 100 | 600 000 000 | +54 545 354 % |

**Hypothèse confirmée : c'est le dénominateur.**

| | émetteurs | dont `\|variation\|` > 100 % |
|---|---:|---:|
| actions t−1 < 1 000 | 21 (0,48 %) | 10 |
| actions t−1 < 10 000 | 57 (1,29 %) | 32 |
| actions t−1 < 100 000 | 102 (2,31 %) | 58 |
| **actions t−1 < 1 000 000** | **240 (5,44 %)** | **126** |

**Sur les 344 émetteurs à plus de 100 % de variation, 126 — soit 36,6 % —
avaient moins d'un million d'actions l'année précédente**, contre 11 (3,2 %) de
forme split. Le dénominateur domine d'un **ordre de grandeur**.

Ce ne sont ni des divisions ni des erreurs d'échelle : ce sont des coquilles qui
se remplissent — SPAC avant introduction, fusion inversée. **La donnée est
juste.** Et le dépôt proscrit les heuristiques d'absurdité : on ne filtre pas.

Même en se restreignant aux **4 173** émetteurs à au moins un million d'actions,
la distribution reste très large et légitimement : p5 −81,98 %, médiane +0,63 %,
p95 +104,97 %.

Inscrit **D283** plutôt que traité ici : c'est un autre phénomène que celui de la
dette, et il demande sa propre décision.

## Point (2) — nommer la limite, et la COMPTER à chaque cadre

Deux choses sont servies à côté du percentile.

**Un `caveat` par métrique**, et seulement sur celle qui en a besoin — un caveat
partout ne dit rien. Il nomme les deux limites et renvoie aux deux compteurs.

**Un bloc `shares_change_population`**, calculé à **chaque construction du
cadre** :

```json
{
  "issuers": 4413,
  "split_shaped": 45,
  "split_shaped_pct": 1.0197,
  "split_shaped_by_ratio": {"0.05": 2, "0.1": 7, "0.2": 5, "0.5": 1,
                            "1.5": 14, "2": 5, "3": 4, "4": 3,
                            "5": 1, "10": 2, "20": 1},
  "split_tolerance": 0.005,
  "small_denominator": 240,
  "small_denominator_pct": 5.4385,
  "small_denominator_threshold_shares": 1000000
}
```

**Compté, jamais recopié.** Un chiffre écrit dans `docs/` est vrai le jour où il
est écrit et faux au cadre suivant — c'est la leçon des compteurs d'outils MCP,
appliquée avant d'en avoir eu besoin. Le bloc servi a été recoupé contre le
script de mesure : **4 413, 45 et 240, les trois au chiffre près**.

Et il est servi **des deux côtés** — fiche titre (`sector_comparison`) et écran
secteurs (`build_all_metrics_view`). Un caveat servi d'un seul côté serait pire
qu'aucun : le lecteur de l'autre écran se croirait mieux loti.

`SECTOR_FRAMES_CACHE_VERSION` **v1 → v2** et `RELATIVE_VALUATION_CACHE_VERSION`
**v18 → v19** : sans les deux bumps, un cadre déjà en cache servirait un
percentile sans sa limite pendant tout son TTL.

## Défis — huit, et le cinquième est tombé à ZÉRO

| défi | tests tombés |
|---|---:|
| la tolérance s'élargit à 5 % | 1 |
| la garde de signe du dénominateur saute | 1 |
| le caveat est servi sur toutes les métriques | 1 |
| le caveat remplace la définition | 1 |
| le seuil de petit dénominateur devient 1 000 | **0 → 2** |
| l'écran secteurs ne sert plus le bloc | 1 |
| les versions de cache reviennent en arrière | 1 |
| **contre-test** : tout le monde est de forme split | 1 |

### Le cinquième, et c'est la leçon du lot

`assert pop["small_denominator_threshold_shares"] == SMALL_DENOMINATOR_SHARES`
est une **tautologie** : elle lit la constante des deux côtés. Ramener le seuil de
1 000 000 à 1 000 ne faisait tomber **aucun** test — et l'autre test du seuil
utilisait un dénominateur de 1 action, que les deux seuils classent pareil.

Re-visé en deux temps : le seuil est épinglé **à sa valeur** (`== 1_000_000`), et
un cas **rencontre vraiment la garde** — 500 000 actions, qui est un petit
dénominateur à un million et ne l'est plus à mille — avec son contre-contrôle à
2 000 000, et les deux bords exacts (999 999 et 1 000 000). Le défi fait
désormais tomber **2 tests**.

C'est la même leçon que D271 et D275, sous une troisième forme : **un test qui
épingle une constante par son nom teste son propre import.**

## Fichiers

| fichier | rôle |
|---|---|
| `app/services/relative_valuation.py` | `split_shaped`, `shares_change_population`, `SECTOR_METRIC_CAVEATS`, `caveat` servi |
| `app/services/relative_value.py` | le bloc posé dans le cadre caché et remonté, cache `v19` |
| `app/services/sector_distribution.py` | le même bloc sur l'écran secteurs |
| `app/services/sec_frames.py` | `SECTOR_FRAMES_CACHE_VERSION` v2 |
| `tests/test_d278_distribution_sectorielle.py` | 40 tests |

**1 160 tests verts** sur le périmètre secteurs, valorisation relative, cadres
SEC, découverte, qualité, divisions et MCP.
