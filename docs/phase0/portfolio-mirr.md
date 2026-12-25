# MIRR à côté du XIRR — les mesures

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence des
MESURES du lot. La décision qu'elles justifient est dans
`docs/portfolio-mirr.md`.

Sonde : `python -m scripts.measure_mirr {identity|sensitivity|prod|all} --out <f>`

Deux provenances, nommées parce qu'elles n'ont pas la même force :

- les mesures **hors réseau** (§4, §5) rejouent la fixture versionnée
  `tests/fixtures/risk_metrics/portfolio.json` — reproductibles par n'importe
  qui, sans clé ;
- les mesures **de production** (§1, §2, §3, §6) ont été relevées le
  **2026-10-09 / 2026-10-10** sur `GET /api/v1/portfolio/performance` et
  `GET /api/v1/portfolio/summary` à travers le relais MCP du dépôt, qui porte
  la clé partagée. `scripts/measure_mirr prod` les rejoue à l'identique dès
  que `FINTERMINAL_API_KEY` est dans l'environnement.

---

## 1. Ce qui était DÉJÀ servi — mesuré avant d'écrire une ligne de code

La case du document de suivi se lit « Rendement pondéré par le temps (TWR) et
MIRR, à côté du XIRR », motif « Isole la performance de gestion de l'effet des
versements ». Avant de coder, les deux tiers annoncés ont été vérifiés dans le
payload de production (`shape_version: "v1"`, `app/routes/portfolio.py`) :

| champ servi | valeur mesurée le 2026-10-09 |
|---|---|
| `twr.cumulative_pct` | 30.64366728048784 |
| `twr.annualized_pct` | 55.81208803216025 |
| `twr.window_days` | 220 |
| `twr.horizon_warning` | `true` |
| `twr.horizon_warning_below_days` | 365 |
| `money_weighted.xirr` | 0.32262597648648506 |
| `money_weighted.xirr_horizon_warning` | `true` |
| `money_weighted.xirr_window_days` | 220 |
| `money_weighted.xirr_day_count` | `ACT/365F` |
| `money_weighted.xirr_valuation_date` | 2026-10-09 |
| `coverage.cash_flows` | 23 |
| `risk_free.series` | `EST.B.EU000A2X2A25.WT` |
| `risk_free.mean_annual_pct` | 2.0936064516129034 |
| `risk_free.first_date` / `last_date` | 2026-03-03 / 2026-10-08 |

Et `grep -rni mirr app/ scripts/ tests/` rendait **0 occurrence
fonctionnelle** : deux faux positifs seulement, les noms de test
`test_a_withdrawal_is_the_exact_mirror_of_a_deposit_on_the_pockets` et
`test_the_payable_chain_mirrors_the_receivable_one_tag_for_tag`.

**Conclusion mesurée : le TWR était servi, le XIRR aussi, seul le MIRR
manquait.** Le TWR servi répond bien à ce que la case promet — il exclut les
versements, et le payload le dit (`Versements et retraits n'entrent pas : ils
déplacent de la trésorerie, pas des titres`). La case ne promet ni un TWR par
ligne, ni une série temporelle de TWR : aucune des deux formulations n'apparaît
dans les deux lignes du document de suivi.

---

## 2. Les deux termes que le MIRR devait lire ailleurs, et le piège mesuré

Le MIRR a besoin de la **valeur terminale** et de la **date de valorisation**.
Deux candidats existaient, et ils ne sont pas égaux :

| source | valeur | ce qu'elle est |
|---|---|---|
| `/summary` `totals.current_value_eur` | **312.8709884526533** | prix de MARCHÉ, ce que le XIRR escompte réellement |
| `/performance` `value_change.last_value_eur` | **312.87099623420823** | dernier point de la courbe de `/history`, aux CLÔTURES |

**Écart : 7,8e-6 €.** C'est la mesure qui a décidé de l'architecture : deux
nombres distants de huit millionièmes d'euro sont deux nombres qu'aucune
relecture ne distingue, et un MIRR bâti sur le second reposerait sur une
valeur terminale que le XIRR n'a jamais vue — sans qu'un seul test casse.

Le MIRR lit donc `terminal_value_eur` et `xirr_valuation_date` dans
`money_weighted`, que `/summary` remplit. Contrôle de cohérence sur les
comptes de flux :

- `coverage.cash_flows` = **23** (flux réels, hors valeur terminale) ;
- `totals.xirr_cash_flows` = **24** (les 23 plus la valeur terminale) ;
- `money_weighted.mirr_cash_flows` = **24**, le même ensemble.

Les 23 flux se décomposent en **15 `BUY`, 4 `SELL`, 4 `DIVIDEND`**, soit les
19 ordres de `totals.orders` plus les 4 dividendes. Les 15 `DEPOSIT` et 8
`WITHDRAWAL` sont exclus par `typed_portfolio_cash_flows`, inchangé.

---

## 3. Le MIRR mesuré, et ses deux taux

Les flux ont été rejoués hors ligne par `typed_portfolio_cash_flows` sur les
transactions réelles de production, puis le XIRR recalculé par
`app.services.xirr.xirr` pour vérifier que l'ensemble de flux reconstruit est
bien celui de production :

```
XIRR recalculé  : 0.32262597648648506
XIRR servi      : 0.32262597648648506
```

Égalité **bit à bit** : le jeu de flux est le même, donc le MIRR qui suit
porte sur le même argent.

| grandeur | valeur |
|---|---|
| taux de financement posé | 0.020936064516129033 (**2,09 %**) |
| taux de réinvestissement posé | 0.020936064516129033 (**2,09 %**) |
| **MIRR** | **0.13046073927067092**, soit **13,05 %** |
| XIRR | 0.32262597648648506, soit **32,26 %** |
| `mirr_vs_xirr_pp` | −19.216523721581414 |
| fenêtre | 220 jours, `n` = 0.6027397260273972 année |
| `mirr_horizon_warning` | `true`, seuil 365 j, **même constante que le XIRR** |
| âge du taux | 1 jour (`as_of` 2026-10-09 − `last_date` 2026-10-08) |

Décomposition de la formule, servie pour qu'elle se vérifie à la main :

```
VF(flux positifs au taux de réinvestissement) = 461.2958653187842
VA(flux négatifs au taux de financement)      = 428.4304856291976
rapport                                       = 1.076711113685853
(1.076711113685853) ^ (1 / 0.6027397260273972) - 1 = 0.13046073927067092
```

**Le MIRR sort très en dessous du XIRR : c'est arithmétique, et ce n'est pas un
verdict.** §4 dit exactement ce que l'écart mesure.

### Pourquoi l'€STR, et pourquoi les deux fois

Le candidat est déjà dans le payload, sous `risk_free` : même série, même
source, **aucun appel réseau supplémentaire**, et il se rafraîchit seul — à la
différence de la prime de risque Damodaran de `dcf.py`, figée en constante
datée avec son `age_days`, son seuil de 45 jours et sa procédure de mise à
jour. Les deux hypothèses prennent la même valeur pour **deux raisons
distinctes, chacune mesurée** :

- **financement** — les achats sont payés par de la trésorerie en euros. Le
  modèle de transactions n'a aucun type d'emprunt : les cinq types sont `BUY`,
  `SELL`, `DIVIDEND`, `DEPOSIT`, `WITHDRAWAL`, et les versements mesurés valent
  684.9733195586434 € sur 15 lignes. Sans levier, le coût d'une sortie est le
  rendement auquel ces euros ont renoncé, c'est-à-dire le taux de la
  trésorerie en euros.
- **réinvestissement** — les ventes et dividendes ne sont PAS replacés
  automatiquement : ils dorment en liquidités. Mesuré au 2026-10-09,
  `totals.cash_eur` = 130.01016556963125 € pour un portefeuille de
  312.8709884526533 €, soit **41,55 %** de liquidités inemployées. Poser le
  taux du portefeuille lui-même supposerait une décision de replacement que
  personne n'a prise.

---

## 4. L'identité qui vérifie le module — et qui dit ce que l'écart MESURE

`python -m scripts.measure_mirr identity`, hors réseau, sur la fixture
versionnée (46 transactions, 24 flux, valeur terminale 296.5589755027692 € au
2026-09-17) :

```
XIRR             : 0.16945178001357408
MIRR(xirr, xirr) : 0.1694517800135742
écart absolu     : 1.1102230246251565e-16
```

Rejouée sur les flux de PRODUCTION, la même propriété donne :

```
XIRR             : 0.32262597648648506
MIRR(xirr, xirr) : 0.32262597648648494
écart absolu     : 1.1102230246251565e-16
```

**Quand les deux taux posés valent le XIRR, le MIRR vaut le XIRR.** C'est la
définition du TRI, donc c'est vrai sur n'importe quel jeu de flux : le test
n'a aucune valeur de référence à maintenir, et il reste vrai si la fixture est
ré-extraite.

**Conséquence, et c'est la seule lecture honnête du chiffre servi :** l'écart
MIRR − XIRR est une fonction continue des deux taux, nulle exactement au taux
interne. Les −19.216523721581414 points mesurés au §3 mesurent donc la
distance entre les taux DÉCLARÉS (2,09 %) et le taux interne du portefeuille
(32,26 %), **et rien d'autre** — ni une qualité de gestion, ni un classement
des trois mesures.

### Contre-mesure : la part de l'écart imputable au NIVEAU du taux seul

Une lecture tentante serait « 19 points d'écart pour 30 points de taux, donc
l'écart est proportionnel ». Mesuré, c'est faux :

| hypothèse posée | MIRR |
|---|---|
| 0 % / 0 % | 0.11642161863761946 |
| €STR / €STR (2,09 %) | 0.13046073927067092 |
| XIRR / XIRR (32,26 %) | 0.32262597648648494 |

Passer de 0 % à l'€STR (+2,09 pt) déplace le MIRR de **1.403912063305146
point** ; passer de l'€STR au XIRR (+30,17 pt) le déplace de **19,22 points**.
La réponse est fortement **non linéaire**, parce que l'exposant `1/n` vaut
1.659 à `n` = 0,60 année. C'est la même amplification que celle qui justifie
l'avertissement d'horizon du XIRR, et elle justifie celui du MIRR pour la
même raison.

---

## 5. Sensibilité — un point sur chaque hypothèse, séparément

`python -m scripts.measure_mirr sensitivity`, hors réseau, taux posé 2 % de
part et d'autre :

| déplacement | MIRR | delta |
|---|---|---|
| base | 0.07092843475189148 | — |
| réinvestissement +1 pt | 0.0735657178438669 | +0.26372830919754175 pt |
| réinvestissement −1 pt | 0.06828076564754437 | −0.26476691043471057 pt |
| financement +1 pt | 0.07502393355852677 | +0.40954988066352893 pt |
| financement −1 pt | 0.06679978693025101 | −0.4128647821640463 pt |

Sur les flux de production, les mêmes déplacements autour de l'€STR donnent
+0.2773526945410998 / −0.27834767469234745 point pour le réinvestissement et
+0.3885789673161666 / −0.3918719070795884 point pour le financement.

**Les deux hypothèses ne pèsent pas pareil, et le financement pèse plus.**
La raison est mesurée : la valeur terminale est datée du JOUR de valorisation,
donc elle ne capitalise sur aucun jour.

| | fixture | production |
|---|---|---|
| flux positifs | 8 | 8 |
| total des flux positifs | 443.5462324628788 € | 459.85824541276287 € |
| dont antérieurs à la valorisation | 146.98725696010956 € | 146.98725696010957 € |
| part exposée au réinvestissement | **33,14 %** | **31,96 %** |

Donc **68,04 %** des rentrées de production ne sont pas exposées à
l'hypothèse de réinvestissement, là où **100 %** des sorties sont exposées à
celle de financement. C'est pour cette raison que les deux sensibilités sont
servies séparément : une sensibilité jointe cacherait que l'une pèse une fois
et demie l'autre.

---

## 6. Ce que le lot a changé dans la forme servie

`PERFORMANCE_SHAPE_VERSION` passe **v1 → v2** (version DOCUMENTAIRE : ce
payload n'est pas caché, la constante n'entre dans aucune clé). Le changement
est **additif** — aucun champ retiré, aucun champ changé de sens :

- `money_weighted` gagne `xirr_first_cash_flow`, `terminal_value_eur` et le
  bloc `mirr_*` ;
- `money_weighted.note` nomme désormais les TROIS mesures ;
- `assumptions` gagne deux entrées (les deux taux, et la lecture de l'écart) ;
- la route gagne `mirr_finance_rate` et `mirr_reinvestment_rate`, bornés à
  [-0.99 ; 1.0], `null` par défaut.

`SUMMARY_SHAPE_VERSION` n'est **pas** touché : `/summary` sert exactement ce
qu'il servait, et le MIRR vit dans `/performance` — le seul endroit qui porte
à la fois les flux, la valeur terminale relue et l'€STR. Un MIRR servi dans
`/summary` aurait exigé d'y faire entrer la BCE, donc une seconde moyenne
d'€STR dans le dépôt, donc deux hypothèses sous un seul nom.

**Un numéro de forme n'est pas un compteur local à une branche** : le
2026-10-04, `DCF_SHAPE_VERSION` a été porté à `v2` par deux branches en
parallèle, git a auto-fusionné la ligne de valeur et n'a signalé que le
désaccord des commentaires. La valeur `v1` a donc été relue sur `main`
(`22404b7`) avant le bump, pas dans la branche.

---

## 7. Refus — six raisons disjointes, et aucune ne vaut `0.0`

| raison | quand |
|---|---|
| `no_cash_flow` | aucun flux |
| `no_negative_cash_flow` | aucun achat : rien à financer |
| `no_positive_cash_flow` | aucune rentrée : rien à réinvestir |
| `single_date` | durée nulle ou négative — le taux annualisé n'existe pas |
| `no_valuation` | valeur terminale inconnue |
| `assumption_rate_unavailable` | aucune moyenne d'€STR servie |
| `non_positive_base` | VF ou VA non positive : la puissance fractionnaire n'est pas réelle |
| `money_weighted_unavailable` | `/summary` muet, donc ni valeur terminale ni date |

« Aucun achat » et « aucune rentrée » sont **deux** raisons parce qu'elles se
corrigent différemment ; les confondre enverrait chercher le défaut du mauvais
côté du calcul. Dans tous les cas `mirr` vaut `null`, **jamais `0.0`** : un
zéro affirmerait « rendement modifié nul », ce qui est une mesure et non une
absence de mesure.

---

## 8. Conversions d'unité citées dans les textes servis

Pour que le contrôle « aucun chiffre servi sans sa mesure » puisse être
mécanique, les arrondis affichés sont posés ici :

- 0.020936064516129033 → **2,09 %**
- 0.13046073927067092 → **13,05 %**
- 0.32262597648648506 → **32,26 %**
- 146.98725696010957 / 459.85824541276287 → **31,96 %**
- 312.8709884526533 − 146.98725696010957 part → **68,04 %**
- 146.98725696010956 / 443.5462324628788 → **33,14 %**
- 130.01016556963125 / 312.8709884526533 → **41,55 %**

## D267 — l'€STR est en ACT/360 SIMPLE, le MIRR capitalise en ACT/365F

Mesuré le 2026-12-25 sur la production (`/portfolio/performance`), flux réels
reconstruits par `typed_portfolio_cash_flows` et **recoupés au MIRR servi à
0,00e+00 près**, ce qui prouve que ce sont bien les siens.

La moyenne de l'€STR entrait dans le quotient **telle quelle**, comme si elle
était un taux annuel effectif. Elle ne l'est pas : la BCE la publie en intérêts
simples sur une année de 360 jours.

| | valeur |
|---|---:|
| €STR moyen servi (`risk_free.mean_annual_pct`) | **2,184890 %** |
| pris tel quel comme taux effectif ACT/365F | 2,184890 % |
| équivalent annuel **EFFECTIF** | **2,239885 %** |
| écart de taux | **5,500 pb** |
| MIRR avant (= celui que la production servait) | **11,5260347428 %** |
| MIRR après | **11,5577523599 %** |
| déplacement du MIRR | **3,172 pb** |

**L'écart n'est pas un biais constant : il croît avec le niveau du taux.**

| €STR moyen | écart de conversion |
|---:|---:|
| 1,50 % | **3,2 pb** |
| 2,50 % | 6,70 pb |
| 3,00 % | 8,83 pb |
| 4,00 % | **13,9 pb** |

Donc on ne referme pas ce point en disant « cinq points de base, négligeable » :
le chiffre dépend du régime de taux, et le prochain cycle le fera monter.

### Ce qui tranche : la contradiction était ÉCRITE DANS LE PAYLOAD

La même réponse sert `risk_free.day_count: "ACT/360"` et
`mirr_day_count: "ACT/365F"`, la seconde consommant le taux de la première sans
le convertir. Le bloc d'hypothèses allait jusqu'à annoncer « €STR capitalisé par
jour calendaire en ACT/360 » — ce que le **Sharpe** fait bel et bien
(`portfolio_performance.py`, `growth *= 1 + rate / 100 / 360`), et que le MIRR
ne faisait pas. Deux conventions sous un seul nom, dans un seul payload.

### Le correctif, et le piège qu'il a failli introduire

`mirr.effective_annual_from_act360` convertit, et elle est **nommée** : la
convention est une donnée du modèle, pas une expression enfouie.
`expm1`/`log1p` plutôt que `(1 + r/360) ** 365 - 1`, qui perd des chiffres
significatifs près de zéro ; un taux nul rend exactement `0.0` et un taux négatif
reste négatif (−0,500000 % → −0,505665 %).

**Seul le taux qui ENTRE dans le calcul est converti.** `risk_free` et
`mirr_rate_assumption.mean_annual_pct` continuent de servir le taux de la BCE :
y servir le converti le ferait mentir sur sa source. C'est précisément l'erreur
que la première version du correctif a commise, et c'est un test existant
(`test_the_assumption_is_SOURCED_DATED_and_carries_its_AGE`) qui l'a vue — d'où
le paramètre `reference_rate_as_published`, distinct de `reference_rate`.

`PERFORMANCE_SHAPE_VERSION` passe **v5 → v6** : deux valeurs servies changent.
