# Phase 0 — stress tests historiques 2008 / 2020 / 2022

`CLAUDE.md` n'est pas versionné : ce fichier porte les **mesures**, et
`docs/portfolio-historical-stress.md` la **décision** qu'elles justifient.

Sonde rejouable, commitée : `python -m scripts.measure_historical_stress`
(mode **positionnel** — `depth`, `episodes`, `fx`, `coverage`, `all`).
Fixtures figées par `python -m scripts.extract_stress_fixtures`.

Toutes les mesures ci-dessous datent du **2026-10-10**, sur
`feat/portfolio-historical-stress` basée sur `main = 22404b7`. Les poids du
portefeuille sont ceux que `/api/v1/portfolio/risk` sert en production à
`as_of = 2026-10-09`.

**Tout pourcentage servi par la route, par l'outil MCP ou par la note du
payload se retrouve LITTÉRALEMENT ci-dessous**, et
`tests/test_portfolio_stress.py::test_every_historical_stress_figure_SERVED_has_its_MEASUREMENT`
le balaie par regex sur les textes réellement servis (OpenAPI réelle +
`list_tools()`), sans aucune liste de nombres à tenir à jour.

---

## 1. La profondeur d'historique par ligne — le fait qui décide de la forme

`yf.Ticker(s).history(period="max", interval="1d", auto_adjust=False)`.

| symbole | séances | première | dernière | devise | détachements |
|---|---:|---|---|---|---:|
| `RIO` | 9 137 | **1990-06-28** | 2026-10-09 | USD | 72 |
| `EOG` | 9 322 | **1989-10-04** | 2026-10-09 | USD | 154 |
| `AIXA.DE` | 7 401 | **1997-11-11** | 2026-10-09 | EUR | 15 |
| `TMDX` | 1 871 | **2019-05-02** | 2026-10-09 | USD | 0 |
| `TTAN` | 457 | **2024-12-12** | 2026-10-09 | USD | 0 |
| `RIO.L` | 9 814 | 1988-07-01 | 2026-10-09 | **GBp** | 67 |

**Les cinq dates annoncées au chantier sont EXACTES**, au jour près, et
aucune n'a eu à être corrigée. `RIO.L` n'est pas une ligne du portefeuille :
elle est sondée parce qu'elle cote en sous-unité, donc parce qu'elle est le
seul contrôle qui vérifie que `Adj Close` n'est jamais relu.

La devise est lue dans `history_metadata` de la **même** réponse, jamais
déduite du suffixe — c'est la règle de `total_return.py`.

---

## 2. La série de référence — `^GSPC`, et l'alternative mesurée

| série | séances | première | détachements | verdict |
|---|---:|---|---:|---|
| `^GSPC` | **24 811** | **1927-12-30** | 0 | **retenue** |
| `^SP500TR` | 9 766 | 1988-01-04 | 0 | écartée, cf. §3 |
| `^STOXX50E` | 4 896 | 2007-03-30 | 0 | écartée : ne date pas un pic de juillet 2007 |
| `URTH` | 3 707 | 2012-01-12 | 31 | écartée : ne couvre pas 2008 |

`^GSPC` sert **24 811 séances depuis 1927-12-30**, soit très au-delà du
besoin, et il est **déjà dans la pile servie** (`app/config_portfolio.py`,
`YFinanceService.YAHOO_INDICES`, `watchlist_chart`). Les deux autres refus
sont des **mesures de profondeur**, pas des impressions : `^STOXX50E` commence
après le pic de 2007 et `URTH` quatre ans après le creux de 2009.

**`^GSPC` ne sert AUCUN détachement** — 0 sur 24 811 séances. Son drawdown est
donc un drawdown de **PRIX**, et le payload le nomme
(`reference.price_series: "close_price_only"`) là où les rendements de ligne
sont des rendements **TOTAUX**. Les deux ne se comparent pas terme à terme.

---

## 3. Les dates d'épisode — dérivées, et le choix de série ne les déplace pas

Règle : dans la fenêtre calendaire (la **seule** constante), le pic est la
clôture maximale et le creux la clôture minimale **postérieure ou égale** au
pic. Le minimum global d'une fenêtre peut précéder son maximum ; le couple
rendu ne serait alors pas une baisse.

### Sur `^GSPC`

| épisode | fenêtre | séances | pic | creux | drawdown |
|---|---|---:|---|---|---:|
| `crisis_2008` | 2007-07-01 → 2009-06-30 | 504 | **2007-10-09** (1 565,15) | **2009-03-09** (676,53) | **−56,775 %** |
| `covid_2020` | 2020-01-01 → 2020-06-30 | 125 | **2020-02-19** (3 386,15) | **2020-03-23** (2 237,40) | **−33,925 %** |
| `tightening_2022` | 2022-01-01 → 2022-12-31 | 251 | **2022-01-03** (4 796,56) | **2022-10-12** (3 577,03) | **−25,425 %** |

### Sur `^SP500TR`, pour chiffrer ce que coûte le choix

| épisode | pic | creux | drawdown |
|---|---|---|---:|
| `crisis_2008` | 2007-10-09 | 2009-03-09 | −55,250 % |
| `covid_2020` | 2020-02-19 | 2020-03-23 | −33,790 % |
| `tightening_2022` | 2022-01-03 | 2022-10-12 | −24,492 % |

**Le choix de la série ne déplace AUCUNE des six dates — 3 épisodes sur 3.**
C'est contre-intuitif : un indice de rendement total monte plus vite qu'un
indice de prix, on s'attend à ce qu'il place son pic et son creux ailleurs. Il
les place exactement au même endroit ; seule l'amplitude du drawdown change,
de l'écart du dividende de l'indice (1,525 point en 2008, 0,135 en 2020,
0,933 en 2022). La profondeur reste donc le seul critère, et elle désigne
`^GSPC` — 61 ans de plus, et déjà servi.

**`peak_on_window_edge` est servi plutôt que corrigé.** Le pic de 2022 tombe
sur la **première séance** de sa fenêtre (2022-01-03) : rien dans la fenêtre ne
dit qu'une clôture plus haute ne l'attendait pas juste avant. Élargir la
fenêtre serait décider à la place de la mesure. Les deux autres épisodes ne
portent pas le drapeau — un drapeau toujours vrai ne dirait rien.

---

## 4. La devise — profondeur ECB, et un mode de panne qui a dicté la forme

Série `EXR.D.USD.EUR.SP00.A`, via `EcbClient.get_reference_rates`, cache
neutralisé.

| fenêtre demandée | taux rendus | premier | dernier |
|---|---:|---|---|
| **1990-01-01 → aujourd'hui** | **0 — `ReadTimeout`** | — | — |
| 1995-01-01 → 2000-12-31 | 514 | **1999-01-04** (1,1789) | 2000-12-29 (0,9305) |
| 2007-07-01 → 2009-06-30 | 510 | 2007-07-02 (1,3588) | 2009-06-30 (1,4134) |
| 2020-01-01 → 2020-06-30 | 126 | 2020-01-02 (1,1193) | 2020-06-30 (1,1198) |
| 2022-01-01 → 2022-12-31 | 257 | 2022-01-03 (1,1355) | 2022-12-30 (1,0666) |

**Deux mesures, deux conséquences de forme :**

1. **La série commence le 1999-01-04** — l'euro n'existait pas avant. Les
   trois épisodes du chantier sont postérieurs, donc la limite ne mord pas
   aujourd'hui. Elle mordrait sur un épisode de 1987 ou de 1973, et le payload
   dit déjà où elle est (`fx.series_starts`) plutôt que de servir un chiffre
   non converti le jour où on l'ajoutera.
2. **Une requête sur toute la profondeur rend `ReadTimeout`**, là où les
   fenêtres bornées répondent. D'où **un appel par épisode**, et non un appel
   unique : la forme suit la mesure.

### L'EUR/USD de 2008, aux bornes RÉELLEMENT mesurées

Le souvenir de 2008 est « l'euro est passé de 1,60 à 1,25 ». Aux bornes
mesurées de l'épisode, le fixing vaut **1,4037** au pic (2007-10-09) et
**1,2565** au creux (2009-03-09), soit **−10,49 %** sur la paire. Le 1,60 de
juillet 2008 est à l'**intérieur** de l'épisode : un impact pic-creux ne le
voit jamais.

### Ce que la conversion déplace sur l'agrégat

| épisode | EUR/USD pic → creux | bloc USD | bloc EUR | écart |
|---|---|---:|---:|---:|
| `crisis_2008` | 1,4037 → 1,2565 | −30,3315 % | −27,5439 % | **2,7876 points** |
| `covid_2020` | 1,0800 → 1,0783 | −28,9508 % | −28,8727 % | **0,0781 point** |
| `tightening_2022` | 1,1355 → 0,9706 | +32,9198 % | +51,4747 % | **18,5549 points** |

**C'est en 2022, pas en 2008, que la devise pèse le plus** : l'euro perd
14,52 % contre le dollar entre le pic et le creux, et l'écart entre les deux
blocs atteint 18,5549 points. En 2008 il n'est que de 2,7876 points, et en
2020 de 0,0781 point — le fixing bouge de 17 points de base en cinq semaines.

### L'agrégat NON converti, mesuré pour montrer qu'il est faux

Une somme pondérée de rendements mesurés dans deux devises différentes ne
répond à aucune question. Elle vaut **−29,2452 %** en 2008, **−28,9272 %** en
2020 et **+37,6512 %** en 2022 — ni le bloc dollar ni le bloc euro, et elle
serait lue comme l'un des deux. **Elle n'est jamais servie** ; le rendement
natif reste servi **par ligne**, là où il est exact et nommé.

---

## 5. La série de prix — rendement total, et l'écart au prix seul

Reconstruction depuis `Close` et `Dividends` par `total_return_factors`.
`Adj Close` n'est jamais lu.

| ligne | épisode | rendement total | prix seul | écart |
|---|---|---:|---:|---:|
| RIO | `tightening_2022` | −7,4415 % | −16,9039 % | **9,46 points** |
| EOG | `tightening_2022` | +43,1582 % | +35,4322 % | 7,73 points |
| RIO | `covid_2020` | −29,6807 % | −32,9776 % | 3,30 points |
| AIXA.DE | `tightening_2022` | +36,4649 % | +34,8812 % | 1,58 point |
| RIO | `crisis_2008` | −71,2340 % | −72,4045 % | 1,17 point |
| EOG | `crisis_2008` | −35,0594 % | −35,5737 % | 0,51 point |
| AIXA.DE | `crisis_2008` | −56,6109 % | −56,9333 % | 0,32 point |
| TMDX | `covid_2020`, `tightening_2022` | identique | identique | 0 (aucun détachement) |

**L'écart atteint 9,46 points**, donc le choix n'est pas cosmétique : un stress
test servi en prix seul sous-estimerait la détention de près de dix points sur
la ligne la plus ancienne du portefeuille. C'est aussi la règle du dépôt pour
un rendement réalisé (`risk_metrics` reconstruit toutes ses lignes).

---

## 6. La couverture — en poids ET en lignes, et le brief était à corriger

Poids relevés sur `/api/v1/portfolio/risk` le **2026-10-10 à 08:22:50 UTC**,
`as_of = 2026-10-09`, `weights_priced_at: "as_of_close"`. L'horodatage de la
lecture n'est pas décoratif : le §12 montre que ces poids ne sont **pas**
reproductibles deux heures plus tard, et pourquoi.

| ligne | cotation | devise | poids USD | poids EUR |
|---|---|---|---:|---:|
| RIO | `RIO` | USD | 14,2654 % | 14,2715 % |
| AIXA | **`AIXA.DE`** | EUR | 11,9453 % | 11,9291 % |
| EOG | `EOG` | USD | 15,8812 % | 15,8880 % |
| TMDX | `TMDX` | USD | 22,2351 % | 22,2446 % |
| AIXA.DE | **`AIXA.DE`** | EUR | 11,9291 % | 11,9129 % |
| TTAN | `TTAN` | USD | 23,7438 % | 23,7539 % |

### La correction mesurée la plus importante du chantier

Le brief annonçait « **2008 ne couvre que 3 lignes sur 5** ». Le portefeuille
**servi** compte **six** lignes, et `AIXA` résout la même cotation
qu'`AIXA.DE` (`resolve_quote_ticker`). 2008 couvre donc **4 lignes sur 6** —
RIO, AIXA, EOG et AIXA.DE.

Mais le compte de lignes ne suffit pas : ces quatre lignes ne portent que
**TROIS sous-jacents**. `AIXA` + `AIXA.DE` pèsent ensemble **23,8744 %** du
portefeuille, soit **44,20 % de la part couverte en 2008** (23,2910 % et
**43,17 %** sur les poids recalculés du §12 — le rapport bouge avec les poids,
la lecture non). Dire « quatre lignes couvertes » sans dire « trois
sous-jacents » laisserait croire à une diversité que la mesure ne montre
pas — d'où `coverage.distinct_underlyings_covered` et
`coverage.duplicated_underlyings`. Deux lignes sur quatre, et près de la
moitié du poids couvert, pour un seul émetteur.

### Couverture par épisode

| épisode | lignes | sous-jacents | poids couvert | poids NON couvert | lignes non couvertes |
|---|---|---|---:|---:|---|
| `crisis_2008` | **4 / 6** | 3 / 5 | **54,0211 %** | **45,9789 %** | TMDX, TTAN |
| `covid_2020` | **5 / 6** | 4 / 5 | **76,2562 %** | **23,7438 %** | TTAN |
| `tightening_2022` | **5 / 6** | 4 / 5 | **76,2562 %** | **23,7438 %** | TTAN |

Chaque ligne non couverte porte **sa raison nommée** :
`no_price_history_before_2007-10-09`,
`no_price_history_before_2020-02-19`,
`no_price_history_before_2022-01-03`. La raison porte **la date du pic**, pas
un « pas d'historique » qui ne dirait pas jusqu'à quand. Et son rendement
reste `null` dans les trois devises — **jamais un `0.0` muet**.

**`is_complete_portfolio` vaut `false` sur les trois épisodes.** Aucun des
trois ne couvre le portefeuille entier.

---

## 7. Les deux grandeurs étiquetées

| épisode | bloc | `impact_pct` (portefeuille entier) | `impact_on_covered_part_pct` |
|---|---|---:|---:|
| `crisis_2008` | USD | **−30,3315 %** | **−56,1476 %** |
| `crisis_2008` | EUR | **−27,5439 %** | **−51,0058 %** |
| `covid_2020` | USD | **−28,9508 %** | **−37,9652 %** |
| `covid_2020` | EUR | **−28,8727 %** | **−37,8677 %** |
| `tightening_2022` | USD | **+32,9198 %** | **+43,1700 %** |
| `tightening_2022` | EUR | **+51,4747 %** | **+67,5113 %** |

`impact_pct` est `Σ wᵢ · rᵢ` sur les lignes **couvertes**, **aux poids réels**.
Elle est **mécaniquement sous-estimée** : les 45,9789 % non couverts de 2008
n'apportent aucun rendement à cette somme, et cette absence n'est pas un zéro
mesuré. `is_understated_by_construction: true` le dit dans le payload.

`impact_on_covered_part_pct` est la même grandeur divisée par
`weight_covered`, et son étiquette dit « sur la part couverte seulement ».
**Jamais l'une sans l'autre, jamais sans la couverture** — un test l'épingle
sur les deux blocs et les trois épisodes.

**Les poids ne sont JAMAIS renormalisés à 100 %.** La somme des poids servis
sur les lignes couvertes de 2008 vaut 0,540211, pas 1
(`weights_renormalized: false` à trois endroits du payload). Renormaliser
cacherait le trou — exactement le faux que la barre de couverture du Benchmark
existe pour empêcher.

---

## 8. La dispersion de 2022 — une mesure, jamais un jugement

| ligne | rendement USD | rendement EUR |
|---|---:|---:|
| RIO | **−7,4415 %** | +8,2837 % |
| AIXA | +16,6472 % | **+36,4649 %** |
| EOG | **+43,1582 %** | +67,4800 % |
| TMDX | **+104,1278 %** | +138,8080 % |
| AIXA.DE | +16,6472 % | +36,4649 % |

Les signes divergent : RIO recule en dollars, EOG monte, TMDX double. Le
payload sert ces nombres et **aucune phrase** — ni « les matières premières
ont protégé », ni « la tech a souffert ». Un test grep les mots de jugement
dans tous les textes servis, sur le modèle de `scripts/check-benchmark.mjs`.

Détail contre-intuitif, et c'est une mesure : **RIO baisse de 7,44 % en
dollars et monte de 8,28 % en euros** sur le même épisode. Les deux chiffres
sont justes ; l'écart est le change, et c'est précisément pourquoi les deux
blocs sont servis côte à côte.

---

## 9. Le plafond du relais ne borne pas le calcul

| grandeur | octets | rapport au plafond |
|---|---:|---:|
| `PAYLOAD_LIMIT_BYTES` (`app/mcp_server.py`) | **204 800** | ×1 |
| série quotidienne `max` de RIO en `list[dict]` | **2 052 351** | **×10,0** |
| série quotidienne `max` d'EOG en `list[dict]` | 2 093 818 | ×10,2 |
| payload servi par la route (6 lignes, 3 épisodes) | **21 618** | **×0,106** |

Le payload complet a été mesuré **bout en bout, en réseau réel** le
2026-10-10 : 21 618 octets, et il reproduit les fixtures au chiffre près sur
les trois épisodes.

`PAYLOAD_LIMIT_BYTES` vaut bien `200 * 1024 = 204 800` octets, et non 200 000.
**Il borne ce qui est TRANSPORTÉ, pas ce que le service lit** : la série
complète de RIO pèse dix fois ce plafond et elle est lue sans difficulté,
puisqu'elle ne sort jamais. C'est ce qui permet de dater 2008 sans tronquer —
et le payload servi, lui, ne porte que deux clôtures par ligne et par épisode.

---

## 10. Les fixtures — tranchées aux fenêtres, profondeur écrite à part

`python -m scripts.extract_stress_fixtures` fige 8 séries et 4 fenêtres de
change, pour **≈ 384 Ko**.

| symbole | séances réelles | lignes figées | décision protégée |
|---|---:|---:|---|
| `^GSPC` | 24 811 | 895 | aucune date d'épisode en dur |
| `^SP500TR` | 9 766 | 895 | le choix de série ne déplace pas les dates |
| `RIO` | 9 137 | 895 | le rendement TOTAL (72 détachements) |
| `EOG` | 9 322 | 895 | aucun verdict (signe inversé 2008 / 2022) |
| `AIXA.DE` | 7 401 | 903 | le bloc de change et le sous-jacent en double |
| `TMDX` | 1 871 | 391 | couverture PARTIELLE |
| `TTAN` | 457 | 15 | couverte par AUCUN épisode |
| `RIO.L` | 9 814 | 896 | cotée en GBp : `Adj Close` jamais relu |

**La troncature est exacte, et c'est une propriété, pas une approximation.**
Le ratio de rendement total entre le pic et le creux ne dépend que des coupons
de l'intervalle `(pic, creux]`, donc une tranche qui contient toute la fenêtre
le reproduit **au bit près**. Une série `max` complète aurait pesé ~2 Mo par
symbole.

**Mais la PROFONDEUR ne se déduit pas d'une tranche**, et c'est pourquoi
`LineInput.first_session` est un champ **passé** et non `min(levels)`. Déduire
la profondeur d'une série tronquée en amont la rendrait fausse **dans le sens
flatteur** — en faisant croire qu'une ligne ne cotait pas encore alors qu'elle
cotait. C'est la classe de défaut des séries ICE BofA de FRED (profondeur
réduite à 3 ans sans signal) et du mensuel Yahoo tronqué à 1985. Un test
tronque volontairement `levels` et exige que la couverture ne bouge pas.

---

## 11. Ce qui a contredit le brief du chantier

| affirmation du brief | mesure | verdict |
|---|---|---|
| RIO 1990-06, EOG 1989-10, AIXA.DE 1997-11, TMDX 2019-05, TTAN 2024-12 | 1990-06-28, 1989-10-04, 1997-11-11, 2019-05-02, 2024-12-12 | **les 5 exactes** |
| `^GSPC` a de la profondeur depuis 1927 | 24 811 séances depuis 1927-12-30 | **exact** |
| `PAYLOAD_LIMIT_BYTES = 204 800`, pas 200 000 | `200 * 1024 = 204 800` | **exact** |
| « 2008 ne couvre que 3 lignes sur 5 » | **4 lignes sur 6**, 3 sous-jacents sur 5 | **corrigé** |
| « en 2008 l'EUR/USD est passé d'environ 1,60 à 1,25 » | **1,4037 → 1,2565** aux bornes mesurées, soit −10,49 %. Le 1,60 est à l'intérieur de l'épisode | **corrigé** |
| « un impact non converti serait faux de dizaines de points » | **2,7876 points** en 2008, 0,0781 en 2020, **18,5549 en 2022** | **vrai, mais en 2022** |
| corrélation `AIXA`/`AIXA.DE` « 1 exactement » | **1 exactement** dans le bloc USD de `/portfolio/risk`, **0,9999999999999999** dans le bloc EUR | **nuancé** |
| `mcp_tools_data.py = 38` outils | **40** sur `main = 22404b7`, 41 après ce chantier. `test_mcp_data_tools.py` épinglait déjà 40 | **corrigé** |
| compteur global `list_tools()` = 77 | **77** sur `main`, 78 après | **exact** |
| « en 2022 les lignes de matières premières ont monté » | EOG **+43,1582 %**, RIO **−7,4415 %** en dollars | **à moitié** |
| les poids de `/portfolio/risk` sont la référence des poids servis | **non reproductibles** à deux heures d'écart : jusqu'à **+0,38 point**, toute la cause sur `AIXA.DE` (37,73 € contre 36,41 € pour la MÊME séance close) | **défaut trouvé, §12** |

### Le détail de la dernière ligne, parce qu'il compte

Le brief annonçait, sans en faire un verdict, que « en 2022 les lignes de
matières premières ont monté ». EOG (pétrolier) monte bien de 43,1582 %. **RIO
(minier diversifié) BAISSE de 7,4415 %** en dollars sur le même épisode. Les
deux lignes sont classées en matières premières et vont en sens opposé : c'est
exactement la raison pour laquelle aucun commentaire sectoriel n'est servi.

Et la plus forte hausse du panel n'est pas une matière première : **TMDX
+104,1278 %**, une ligne de dispositifs médicaux.

### Le détail de l'avant-dernière ligne

`AIXA` et `AIXA.DE` sont bien le même sous-jacent, et `/portfolio/risk` le
montre : volatilités identiques au dernier chiffre (52,35409107323433 % dans
les deux vues), GARCH identique paramètre par paramètre. La corrélation vaut
**exactement 1** dans le bloc `portfolio` (USD) mais
**0,9999999999999999** dans le bloc `portfolio_eur` — la diagonale est posée à
1,0 exactement depuis `PORTFOLIO_SHAPE_VERSION = v2`, l'hors-diagonale ne
l'est pas. Aucun test ne peut donc épingler l'égalité exacte des deux côtés,
et c'est la même classe de limite que `WEIGHT_SUM_TOLERANCE = 1e-6` du bloc
Benchmark.

---

## 12. Le défaut trouvé en vérifiant ce chantier, et il n'est PAS dans ce chantier

C'est le test `test_the_weights_follow_the_SAME_RULE_as_portfolio_risk` qui l'a
levé : il devait prouver que cette route sert **exactement** les poids de
`/portfolio/risk`. Il a prouvé le contraire, et la cause n'est pas dans le code
livré ici.

### La mesure

Poids recalculés sur les fixtures, à la clôture du 2026-10-09 pour les six
lignes, contre ceux que la production servait le 2026-10-10 à 08:22:50 UTC :

| ligne | prod 08:22 UTC | recalculé 16:40 UTC | écart |
|---|---:|---:|---:|
| RIO | 14,2654 % | 14,6439 % | **+0,38 point** |
| AIXA | 11,9453 % | 11,6534 % | −0,29 point |
| EOG | 15,8812 % | 16,0170 % | +0,14 point |
| TMDX | 22,2351 % | 22,1567 % | −0,08 point |
| AIXA.DE | 11,9291 % | 11,6376 % | −0,29 point |
| TTAN | 23,7438 % | 23,8914 % | +0,15 point |

Conséquence sur la couverture : **54,0211 % → 53,9519 %** en 2008, et
**76,2562 % → 76,1086 %** en 2020 et 2022. Sur l'impact du portefeuille en
2008 : **−30,3315 % → −30,2919 %**.

### La cause est dans UNE ligne, et elle est identifiée

Les quatre lignes en dollars se retrouvent **au bit près** sur la clôture du
2026-10-08 :

| ligne | clôture prod | clôture 2026-10-08 remesurée |
|---|---:|---:|
| RIO | 93,33999633789062 | 93,33999633789062 |
| EOG | 148,50999450683594 | 148,50999450683594 |
| TMDX | 79,0 | 79,0 |
| TTAN | 72,93000030517578 | 72,93000030517578 |

La cinquième, la seule cotée en euros, ne se retrouve à **aucune** des deux
dates. La production sert **37,73 €** en la datant `priced_at: "2026-10-09"` ;
la source sert **36,50 €** pour le 2026-10-08 et **36,41 €** pour le
2026-10-09, et elle les sert ainsi en `period="max"` comme en `period="5y"`,
`auto_adjust` à `True` comme à `False` — les quatre combinaisons mesurées
donnent le même couple. **Écart sur la ligne : −3,50 %.**

### La lecture la plus probable, et pourquoi la règle calendaire ne l'attrape pas

`/portfolio/risk` datait RIO au **2026-10-08** et AIXA au **2026-10-09** dans
la même réponse. Une seule fenêtre d'écriture explique les deux : un appel du
**2026-10-09 entre 07:00 et 13:30 UTC**. XETRA ouvre à 07:00 UTC, donc la
série d'`AIXA.DE` portait déjà une barre du 10-09 — **partielle** ; le NYSE
n'ouvre qu'à 13:30 UTC, donc celle de RIO n'en portait aucune. Le cache
`history_v2_5y_1d` (TTL `ohlcv_daily`, 24 h) a conservé cette barre partielle,
et le payload de risque l'a servie le lendemain matin comme une clôture, sous
l'étiquette `weights_priced_at: "as_of_close"`.

**La règle calendaire de l'`as_of` ne peut pas l'attraper.** Elle exclut la
barre du JOUR — ce qu'elle fait correctement : à 08:22 UTC le 2026-10-10,
l'horloge de New York donne bien `as_of = 2026-10-09`. Ce qu'elle n'exclut
pas, c'est une barre partielle **d'hier**, devenue entre-temps la barre d'une
séance close, conservée 24 h par un cache écrit pendant cette séance. C'est le
**troisième bord** de la bougie partielle, après les deux mesurés le 05/10 sur
l'ouverture de fenêtre.

### Ce que ce chantier en fait, et ce qu'il n'en fait pas

**Il ne corrige rien, et c'est délibéré.** Le correctif est au niveau de
`YFinanceService.get_history` — ne pas écrire en cache la dernière barre
lorsqu'elle porte la séance en cours au moment de l'écriture — et ce chemin
est partagé par **cinq** consommateurs (`/ohlcv`, `/volatility`,
`/portfolio/risk`, `/portfolio/benchmark`, `/portfolio/performance`). Le
toucher depuis une branche de stress test ferait bouger les nombres attendus
de quatre familles de tests sans qu'aucune mesure de ce chantier ne le
justifie.

**Il rend le défaut LISIBLE**, ce qui est tout ce qu'une branche peut faire
honnêtement ici :

- `weight_priced_at` est servi **par ligne** — la séance qui a pricé ce poids,
  qui n'est ni `as_of` ni la séance de l'épisode ;
- `weights.per_line_sessions` les rassemble, et `weights.caveat` dit qu'une
  séance de retard sur une seule ligne déplace **tous** les poids ;
- `weights.same_basis_as` nomme `/api/v1/portfolio/risk`, donc l'écart se
  compare au lieu de se deviner.

Et les poids ne sont **pas** recopiés depuis `/portfolio/risk` : s'ils
l'étaient, le défaut serait importé en silence et aucun test ne pourrait le
voir. Les recalculer est ce qui l'a révélé.

### Un effet de bord mesuré, qui confirme la lecture

Sur les poids recalculés, `weights` et `weights_eur` sont identiques à
**1e-16** près, là où la production les sert différents (14,2654 % contre
14,2715 % sur RIO). C'est cohérent : quand toutes les lignes sont pricées à la
**même** séance, le taux de change se simplifie entre le numérateur et le
dénominateur et les deux jeux de poids coïncident. Leur divergence en
production est donc une **signature** du désalignement des séances, pas une
propriété du change.
