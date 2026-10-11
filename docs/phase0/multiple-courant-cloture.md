# Phase 0 — le multiple COURANT sur une barre non close

Mesures du 2026-10-11 (dimanche, toutes places fermées), base `main` =
`24a798f`. Décision : `docs/multiple-courant-cloture.md`.

**Tout est rejouable, et cinq des six sous-mesures sans réseau :**

    python -m scripts.measure_current_multiple_close all --out <f> --series <f>

`collecte` est la seule qui appelle la source ; elle produit le `--series` que
les autres rejouent. L'invocation est **positionnelle**.

**Le 11/10/2026 est un dimanche** (vérifié : le 05/10 était un lundi). Aucune
bougie partielle ne circulait, donc **tout se mesure par INJECTION**. Rien
n'est fabriqué pour autant : les instants injectés sont des **clôtures de
bougies 1 h réelles** de la séance du 09/10, la colonne BORNÉ est la **vraie
clôture du 08/10**, et la colonne SERVI est le payload que la **production** a
rendu.

---

## 1. Périmètre — `sorted(d.keys())` avant toute conclusion

Deux sites d'appel `at="latest"` dans tout le dépôt, et deux seulement :

| ligne | fonction | route servie |
|---|---|---|
| 903 | `compute_valuation_bands` | `/ticker/{s}/valuation-bands` |
| 1011 | `current_multiples` | `/ticker/{s}/relative-valuation` (cible + 10 pairs) |

`compute_shareholder_returns` : **aucun**. Mesuré par observation des appels —
19 appels à `capitalisation`, `at` ne prenant qu'une seule valeur,
`{'fiscal_year_end'}`.

Routes et outils, lus dans le vrai `app.openapi()` et le vrai `list_tools()`
d'un serveur assemblé par `build_server()` (**80 outils**, pas 70) :

    route : /api/v1/ticker/{symbol}/relative-valuation
    route : /api/v1/ticker/{symbol}/shareholder-returns
    route : /api/v1/ticker/{symbol}/valuation-bands
    outil : ticker_relative_valuation
    outil : ticker_shareholder_returns
    outil : ticker_valuation_bands

Clés des payloads SERVIS, imprimées et jamais devinées :

    valuation_bands : ['as_of', 'bands', 'coverage', 'currency', 'current',
                       'definitions', 'history', 'market_data',
                       'market_value_share_basis',
                       'market_value_share_basis_reason', 'price_basis',
                       'status']
    .price_basis    : ['annual_report_form', 'presentation_currency',
                       'price_cutoff', 'price_series', 'price_source',
                       'quote_currency', 'reason', 'session_boundary',
                       'usable']
    .market_data    : ['history_end', 'history_start', 'price_series',
                       'quote_currency', 'reason', 'source', 'status']
    .current.market_value_of_equity :
                      ['price', 'price_close_split_adjusted', 'price_date',
                       'price_series', 'price_source', 'shares',
                       'shares_basis', 'shares_filed',
                       'split_factor_since_filing', 'value']
    shareholder_returns : ['coverage', 'currency', 'definitions',
                       'market_data', 'market_value_share_basis',
                       'market_value_share_basis_reason', 'price_basis',
                       'shares_concept', 'shares_concept_reason', 'status',
                       'years']

**Les trois noms servis qui promettent une clôture** :
`price_basis.price_series = "close_split_adjusted_only"`,
`current.market_value_of_equity.price_close_split_adjusted`, et `price_date`
(dont `as_of` est la copie).

### 1.1 Le périmètre est PLUS LARGE que le brief ne le croyait

Le brief annonçait `market_data.status == "not_requested"` avec la raison
`no_domestic_share_count`, mesuré sur KEX. **C'est vrai de `/ticker/quality`,
pas de ces routes.** `relative_value._load_market` retire explicitement le
court-circuit « bilan non classé » de `quality.load_market` et ne garde que le
déposant non domestique — son docstring le dit : « JPM a un P/E, un P/B et un
rendement pour l'actionnaire parfaitement définis ».

Relevé en production le 11/10 sur KEX : `market_data.status = "loaded"`,
`market_value_share_basis = "shares_outstanding_diluted"`,
`market_value_share_basis_reason = "no_period_end_share_count"`. Le repli se
fait sur la base d'actions, pas sur le chargement du marché.

---

## 2. LA MESURE QUI A DÉPLACÉ LE CHANTIER — les deux caches sont MUETS

    relative_valuation:MPWR:V2          TTL 86 400 s
    relative_valuation_peers:MPWR:V2    TTL 86 400 s
    date de séance du jour présente dans la clé : False / False

À comparer aux **quatre** payloads dérivés que #163 recensait, qui la portent
tous :

| clé | où |
|---|---|
| `portfolio:risk:{version}:{cutoff}:{empreinte}` | `risk.py:369-375` |
| `ticker:volatility_cones:{version}:{symbole}:{cutoff}` | `risk.py:395-400` |
| `ticker:volatility:{version}:{symbole}:{cutoff}` | `risk.py:404-417` |
| `valuation:{kind}:{version}:{symbole}:{session}:{signature}` | `valuation.py:228-238` |

**Ces deux-ci sont la cinquième et la sixième, et ce sont les seules muettes.**

C'est le mécanisme exact de #163, remonté d'un étage : **#163 a mis la séance
dans la clé de la SÉRIE, pas dans celle du MULTIPLE qui en dérive.** Un défaut
de cache à 10:30 ET y gèle le prix d'une barre non close et le sert 86 400 s.
Les 390 minutes d'exposition d'une séance en redeviennent 1 440.

### 2.1 Pourquoi le « reste d'exposition » de #163 vaut ZÉRO ici sans rien dire

#163 mesure **78 lectures résiduelles sur 65 couples, toutes sur `6525.T`,
`ISDW.L` et `AIXA.DE`, et 0 sur les 8 lignes américaines**. C'est juste, et ça
ne s'applique pas : ces trois routes passent par `_require_us_coverage`, qui
impose `^[A-Z]{1,5}$`. **100 % des symboles qu'elles servent sont des lignes
américaines**, c'est-à-dire précisément celles où #163 mesure 0.

**Les deux chiffres ne portent pas sur la même grandeur** : #163 compte ce qui
est servi APRÈS la clôture d'une séance (la contamination inter-séance, 128 →
0, et le résidu 1 760 → 78) ; ce lot compte ce qui est servi PENDANT la séance
puis **figé 24 h par un cache dérivé sans date**. #163 écrit elle-même qu'elle
ne ferme pas le premier : « Elle ne ferme PAS le fait qu'une bougie partielle
soit servie pendant sa propre séance. »

Conclusion mesurée : **le reste d'exposition n'est pas nul, et un correctif
est justifié.** Ce n'était pas acquis avant la mesure.

---

## 3. Injection — le chemin intraséance réel du 09/10/2026

### MPWR — 7 bougies 1 h réelles

actions servies : 47 877 000 — prix servi : 1 386,2900 — capitalisation
servie : 66 371 408 200,20

| instant | prix | capitalisation | P/E | écart P/E | écart relatif |
|---|---:|---:|---:|---:|---:|
| SERVI (vraie clôture) | 1 386,2900 | 66 371 408 200 | 106,7952 | 0,0000 | +0,000 % |
| 09:30 | 1 375,3550 | 65 847 870 400 | 105,9528 | −0,8424 | −0,789 % |
| 10:30 | 1 361,0050 | 65 160 836 619 | 104,8473 | −1,9479 | −1,824 % |
| 11:30 | 1 362,1100 | 65 213 739 769 | 104,9325 | −1,8628 | −1,744 % |
| 12:30 | 1 363,4050 | 65 275 742 588 | 105,0322 | −1,7630 | −1,651 % |
| 13:30 | 1 369,5900 | 65 571 858 794 | 105,5087 | −1,2865 | −1,205 % |
| 14:30 | 1 376,9850 | 65 925 910 144 | 106,0784 | −0,7168 | −0,671 % |
| 15:30 | 1 385,2800 | 66 323 051 963 | 106,7174 | −0,0778 | −0,073 % |
| BORNÉ (clôture du 08/10/2026) | 1 369,8000 | 65 581 916 938 | 105,5249 | −1,2703 | −1,190 % |

**Erreur relative max sur le P/E servi : 1,824 %. Écart max de
capitalisation : 1 210 571 581 USD.**

Les trois multiples sont EXACTEMENT 1:1 en prix :

    pe    servi 106,7952  -> borné 105,5249
    pfcf  servi  99,6285  -> borné  98,4434
    pb    servi  21,5938  -> borné  21,3370

### RS — 7 bougies 1 h réelles

actions servies : 51 735 000 — prix servi : 402,4500 — capitalisation servie :
20 820 751 381,53

| instant | prix | capitalisation | P/E | écart P/E | écart relatif |
|---|---:|---:|---:|---:|---:|
| SERVI (vraie clôture) | 402,4500 | 20 820 751 382 | 28,1590 | 0,0000 | +0,000 % |
| 09:30 | 400,9650 | 20 743 924 086 | 28,0551 | −0,1039 | −0,369 % |
| 10:30 | 402,4600 | 20 821 267 658 | 28,1597 | +0,0007 | +0,002 % |
| 11:30 | 402,0600 | 20 800 573 974 | 28,1317 | −0,0273 | −0,097 % |
| 12:30 | 403,5600 | 20 878 176 474 | 28,2366 | +0,0777 | +0,276 % |
| 13:30 | 405,0700 | 20 956 296 829 | 28,3423 | +0,1833 | +0,651 % |
| 14:30 | 402,7450 | 20 836 012 322 | 28,1796 | +0,0206 | +0,073 % |
| 15:30 | 402,5600 | 20 826 441 474 | 28,1667 | +0,0077 | +0,027 % |
| BORNÉ (clôture du 08/10/2026) | 396,9100 | 20 534 139 039 | 27,7714 | −0,3876 | −1,377 % |

**Erreur relative max sur le P/E servi : 1,377 %. Écart max de
capitalisation : 286 612 342 USD.**

### `ev_ebitda` n'est PAS 1:1 — mesuré, pas supposé

Sur les fixtures AAPL réelles du dépôt, pour un écart de prix de +1,2485 % :
la capitalisation bouge de +1,2485 % (1:1), l'**écart de capitalisation passe
intégralement dans l'EV** (vérifié au bit près), mais le multiple
`ev_ebitda` ne bouge que de **+1,2304 %** — la dette nette l'amortit. **Trois
multiples 1:1, pas quatre.** Un test le verrouille dans les deux sens : 1:1
exact sur pe/pfcf/pb, et `low < high < low × ratio` sur `ev_ebitda`.

### Amplitude intraséance RÉELLE et SIGNÉE — 5 séances, 35 barres par ligne

| symbole | séances | barres | plus basse | plus haute |
|---|---:|---:|---:|---:|
| MPWR | 5 | 35 | −2,826 % | +3,077 % |
| RS | 5 | 35 | −0,369 % | +1,509 % |
| ARDX | 5 | 35 | −2,950 % | +1,687 % |
| KEX | 5 | 35 | −1,340 % | +1,218 % |
| TTAN | 5 | 35 | −4,052 % | +3,604 % |
| 6525.T | 5 | 35 | −3,439 % | +0,381 % |

**Amplitude intraséance max sur les lignes US : 4,052 %.** La mesure est
bornée par le pas horaire : une amplitude en tick serait plus large, et ce
n'est pas mesurable depuis les barres 1 h. **Le chiffre est donc un plancher,
pas un plafond, et il suffit déjà.**

---

## 4. Percentiles — 3 bords ACTIFS sur 14, et le brief en annonçait zéro

Panel NOMMÉ et DIMENSIONNÉ : les **cinq lignes US de la watchlist réelle**.
Les 14 multiples à percentile servi ont été relus avec leur **distribution
complète** (`years` portant toute l'histoire). La comparaison est **signée** :
un percentile ne monte que si le prix monte.

| symbole | multiple | n | pct servi | seuil bas | seuil haut | ampl. basse | ampl. haute | bord |
|---|---|---:|---:|---:|---:|---:|---:|---|
| ARDX | pb | 12 | 50,0 | −10,0072 % | **+0,0273 %** | −2,950 % | +1,687 % | **ACTIF** |
| KEX | ev_ebitda | 15 | 80,0 | −2,1831 % | +11,0650 % | −1,340 % | +1,218 % | conditionnel |
| KEX | pb | 17 | 88,2 | −9,8143 % | +9,9457 % | −1,340 % | +1,218 % | conditionnel |
| KEX | pe | 15 | 73,3 | **−0,0109 %** | +2,9866 % | −1,340 % | +1,218 % | **ACTIF** |
| KEX | pfcf | 17 | 47,1 | −14,2553 % | +2,3540 % | −1,340 % | +1,218 % | conditionnel |
| MPWR | pb | 16 | 100,0 | −15,0505 % | — | −2,826 % | +3,077 % | conditionnel |
| MPWR | pe | 16 | 100,0 | −5,5617 % | — | −2,826 % | +3,077 % | conditionnel |
| MPWR | pfcf | 16 | 93,8 | −10,9858 % | **+1,5318 %** | −2,826 % | +3,077 % | **ACTIF** |
| RS | ev_ebitda | 17 | 100,0 | −26,6790 % | — | −0,369 % | +1,509 % | conditionnel |
| RS | pb | 17 | 100,0 | −28,2221 % | — | −0,369 % | +1,509 % | conditionnel |
| RS | pe | 17 | 100,0 | −23,5972 % | — | −0,369 % | +1,509 % | conditionnel |
| RS | pfcf | 17 | 94,1 | −10,3579 % | +12,4266 % | −0,369 % | +1,509 % | conditionnel |
| TTAN | pb | 2 | 50,0 | −32,2674 % | +7,9212 % | −4,052 % | +3,604 % | conditionnel |
| TTAN | pfcf | 2 | 0,0 | — | +7,9212 % | −4,052 % | +3,604 % | conditionnel |

**3 des 14 percentiles servis sont des bords ACTIFS : ARDX `pb`, KEX `pe`,
MPWR `pfcf`.** Le plus serré bascule pour **trois centièmes de pourcent** :
ARDX `pb` vaut 4,800705 quand la barre voisine de sa propre distribution (son
exercice 2020) vaut 4,802016. KEX `pe` vaut 21,536376 quand son exercice 2024
vaut 21,534037 — **0,0109 % en dessous**.

**Chaque percentile servi est recalculé par la sonde avant d'en dériver un
seuil**, et elle s'arrête si le recalcul ne retombe pas sur le chiffre servi :
une distribution mal recopiée ne doit pas produire un seuil plausible. Les 14
recalculs coïncident.

### Pourquoi une mesure plus courte se serait trompée trois fois

Un percentile à 0 ou à 100 a son seuil DANS les champs servis (`min` ou
`max`). Un percentile strictement entre les deux ne l'a pas :
`min`/`q1`/`median`/`q3`/`max` ne donnent pas la barre voisine. Sur les 14 cas,
**8 sont intérieurs** et ont exigé une relecture complète — et **les 3 bords
actifs sont TOUS dans ces 8**. Une mesure bornée aux quantiles servis aurait
conclu « aucun bord actif ».

### Ce que la mesure ne dit PAS

« 3 sur 14 » n'est pas un taux généralisable : ce qui décide n'est pas la
volatilité du titre mais la DISTANCE à la barre voisine de son histoire, qui
est propre à chaque couple (émetteur, multiple). Le même émetteur porte les
deux cas — MPWR `pe` conditionnel à −5,56 %, MPWR `pfcf` actif à +1,53 %.
**« Aucun sur le panel mesuré » ne veut pas dire « jamais », et « actif sur
trois » ne veut pas dire « toujours ».**

---

## 5. Bordure — les trois règles du dépôt, heure par heure

| instant UTC | instant ET | retenue (New York) | #162 (calendaire) | écart |
|---|---|---|---|---|
| 00:00 → 19:00 | 20:00 → 15:00 | 08/10/2026 | 08/10/2026 | — |
| 20:00 | 16:00 | **09/10/2026** | 08/10/2026 | **DIFFÈRENT** |
| 21:00 | 17:00 | **09/10/2026** | 08/10/2026 | **DIFFÈRENT** |
| 22:00 | 18:00 | **09/10/2026** | 08/10/2026 | **DIFFÈRENT** |
| 23:00 | 19:00 | **09/10/2026** | 08/10/2026 | **DIFFÈRENT** |

**Les deux règles divergent 4 h sur 24**, exactement la fenêtre 16:00 ET →
00:00 UTC. Appliquer la règle calendaire de #162 coûterait donc **4 h de
retard de plus par séance en heure d'été** (3 h en heure d'hiver), sur une
population de symboles entièrement américaine par construction.

### Les trois règles, et pourquoi la troisième

1. `risk.last_closed_session_date` — horloge de place, table de deux entrées
2. `watchlist.session_cutoff` — calendaire, sans table (#162)
3. `valuation.current_session` — New York, justifiée par la gate US

La troisième sert déjà `/cost-of-capital` et `/dcf`, sous la **même** gate
`_require_us_coverage` et avec la **même** justification écrite. Ce lot n'en
crée pas une quatrième : `relative_valuation.price_cutoff` délègue à
`last_closed_session_date` comme elle. Vérifié :
`price_cutoff() == last_closed_session_date()` → `True`.

### Le repli de `_MARKET_CLOSE_LOCAL` n'est pas atteint ici

C'est ce repli (« place non tabulée → hier ») qui interdisait à #163
d'employer cette fonction en BORDURE sur la watchlist : `6525.T` y aurait pris
un jour de retard PERMANENT. Ici la place est tabulée. **La table n'est pas
élargie**, et ses deux asymétries sont nommées et non réparées : New York à
16:00 PILE contre un dernier print mesuré à 16:00:03 (3 secondes), et un
fuseau invalide traité moins prudemment qu'un fuseau valide non tabulé.

---

## 6. Invariance — ce qui NE bouge pas, et c'est une mesure utile

### `/shareholder-returns`

    appels à `capitalisation` : 19
    valeurs de `at` observées : ['fiscal_year_end']

**Elle ne croise aucun prix courant.** Le brief la comptait parmi les deux
routes affectées : mesure contraire.

### L'Altman Z de `/ticker/quality`

| exercice | fin d'exercice | clôture choisie | postérieure ? |
|---|---|---|---|
| 2025 | 27/09/2025 | 26/09/2025 | non |
| 2024 | 28/09/2024 | 27/09/2024 | non |
| 2023 | 30/09/2023 | 29/09/2023 | non |

`bisect_right` sur la fin d'exercice, plus un écart maximal de
`PRICE_MAX_GAP_DAYS = 7` jours : **une barre datée d'aujourd'hui n'est jamais
candidate.** `/ticker/quality` ne voit bouger que `history_end`.

### La fixture du dépôt sous la règle réelle

    dernière clôture de la fixture : 26/09/2025
    borne du jour                  : 10/10/2026
    payload identique à l'ancien   : True

**C'est la mesure qui décide du sort de
`tests/test_relative_valuation.py:516`** : sa fixture ne tombe pas. Détail
dans `docs/multiple-courant-cloture.md` §7.

### Mesure trouvée en chemin, contraire au brief : les DEUX branches sont
exposées

Le brief posait que seul `at="latest"` choisit `closes[-1]`. **Faux en
principe** : la branche `fiscal_year_end` peut aussi y retomber. Mesuré sur la
fixture AAPL — fin d'exercice 2025 au `2025-09-27`, série s'arrêtant au
`2025-09-26`, donc `bisect_right` rend bien `closes[-1]`, à 1 jour près quand
`PRICE_MAX_GAP_DAYS` en autorise 7.

En production ce chemin est **inatteignable** : une fin d'exercice vient d'un
rapport DÉPOSÉ, donc datée de plusieurs mois. Mais on ne s'appuie pas sur
cette circonstance — la borne couvre **les deux branches**, l'invariant
devient total (« aucune clôture postérieure à la borne n'entre dans aucune
capitalisation ») et un test l'observe là où la fixture le rend visible. Une
mutation qui retire la borne de la seule branche `fiscal_year_end` fait
rougir ce test.

---

## 7. Preuve par MUTATION — 7 mutations, 7 rougissements

Chaque garde est retirée une par une, la suite doit rougir **en nommant la
bonne chose**, puis la garde est remise.

| mutation | ce qu'elle retire | résultat |
|---|---|---|
| M0 | rien (état livré) | **VERT**, 69 tests |
| M1 | la bordure du prix courant (retour à `closes[-1]` nu) | **ROUGE**, 6 tests |
| M2 | le défaut-est-la-garde dans `compute_valuation_bands` | **ROUGE**, 1 test |
| M2b | le défaut-est-la-garde dans `current_multiples` | **ROUGE**, 1 test |
| M3 | la bordure sur la branche `fiscal_year_end` | **ROUGE**, 1 test |
| M4 | la règle NOMMÉE dans `price_basis` | **ROUGE**, 4 tests |
| M5 | la règle de New York remplacée par celle de #162 | **ROUGE**, 1 test |
| M6 | les deux bumps de version de cache (retour à `v2`) | **ROUGE**, 1 test |
| M7 | rien (état remis) | **VERT**, 69 tests |

**Deux mutations étaient d'abord passées VERTES**, et c'est ce qui a corrigé
les tests plutôt que la conclusion :

- **M2** ciblait le défaut de `capitalisation`, qui est **inatteignable**
  depuis les trois points d'entrée — ils calculent le `bound` eux-mêmes et le
  passent toujours. La mutation était du code mort ; elle a été redirigée vers
  les deux défauts réellement atteignables, et un test détournant l'horloge a
  été ajouté. Le défaut de `capitalisation` reste, pour les appels directs.
- **M5** ne rougissait pas parce que l'instant choisi dans le test (10:30 UTC)
  est l'un des 20 où les deux règles **coïncident**. Le test a été réécrit sur
  l'instant où elles diffèrent (21:00 UTC = 17:00 ET), et il porte maintenant
  les deux cas.

---

## 8. Suite de tests

Référence mesurée sur `main@24a798f` : **3 629 collectés / 3 612
sélectionnés** sous `-m "not network"`.

**Un échec PRÉEXISTANT sur `main`, prouvé par arbre nu** —
`C:/Users/daoud/dev/finterminal-back` à `24a798f`, arbre propre :

    tests/test_history_cache_session.py : 1 failed, 14 passed
    test_no_TTL_and_no_SHAPE_VERSION_moves_with_this_change
        assert WATCHLIST_SHAPE_VERSION == "v2"  ->  'v3' == 'v2'

C'est l'épingle littérale de **#163** tombée au merge de **#162**, qui a
bumpé `WATCHLIST_SHAPE_VERSION` en `v3`. **Elle n'est pas imputable à ce lot
et n'est pas corrigée ici** — `tests/test_history_cache_session.py` est hors
périmètre. Lot à part, et troisième occurrence du jour de la leçon de
`tests/test_portfolio_dca.py:490`.

`tests/test_governance.py` n'est pas lancé : bruit local connu, ordre-dépendant.
