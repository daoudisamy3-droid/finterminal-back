# Mesure — TTM hors US (`ttm_income_stmt`, `ttm_cashflow`)

**Date** : 2026-10-04. **Sonde commitée** : `scripts/measure_ttm_non_us.py`,
mode **POSITIONNEL** comme les deux plus gros `measure_*` du dépôt.

```
python -m scripts.measure_ttm_non_us panel     --out <fichier> [--json <fichier>]
python -m scripts.measure_ttm_non_us reconcile --out <fichier> [--json <fichier>]
python -m scripts.measure_ttm_non_us refus     --out <fichier> [--json <fichier>]
python -m scripts.measure_ttm_non_us all       --out <fichier> [--json <fichier>]
```

**Lecture seule.** Aucun moteur SQLAlchemy, aucune écriture, aucune ingestion.
La sonde n'interroge que Yahoo, via la même session `curl_cffi`
(`impersonate="chrome124"`) que `YFinanceService`, pour que ce qui est mesuré
soit ce que le back verra. **Requêtes sortantes réellement émises, comptées sur
la session et non supposées : 388** pour la passe `panel` + `reconcile`, 433 en
ajoutant `refus`.

Pile mesurée : **yfinance 0.2.66, pandas 3.0.5**. `repair=True` n'est employé
nulle part — il échoue 10 fois sur 10 sous pandas 3.

Les fixtures de test viennent d'une seconde sonde commitée,
`scripts/extract_ttm_fixtures.py`, qui fige 9 cotations dans
`tests/fixtures/yf_ttm/`.

---

## 0. Ce que cette mesure a corrigé dans le cadrage

Trois affirmations du cadrage sont **fausses sur mesure**, et elles changent la
décision :

1. **« Testé sur RIO.L : fonctionne là où la SEC ne répond pas »** — l'attribut
   répond, c'est exact, mais c'est le cas **le plus faible du panel**. Yahoo ne
   sert aucun cadre trimestriel pour RIO.L : la fenêtre de douze mois n'est
   vérifiable sur **aucun** de ses quatre postes. La cotation qui justifiait la
   case est celle sur laquelle on en sait le moins.
2. **« yfinance 0.2.x LÈVE sur un symbole inconnu, c'est exactement ce dont
   dépend cette détection »** — vrai de `.info`, **faux des quatre attributs
   d'états**. Sur `ZZZZNOTAREALTICKER.XX`, `ttm_income_stmt`, `ttm_cashflow`,
   `income_stmt` et `quarterly_income_stmt` rendent tous un DataFrame **vide**
   et ne lèvent pas. `_http_status` reste la bonne pièce, mais il ne voit
   l'exception que par `.info`.
3. **Le TTM n'est pas un sujet « hors US »** — le contrôle américain répond 7
   sur 7 et sa fenêtre est prouvée. Il n'existe aucun agrégat glissant dans les
   companyfacts XBRL : le TTM est un chemin yfinance dans les DEUX univers.

---

## 1. Panel — nommé et dimensionné

**43 cotations** en trois strates, plus **5 non-actions** pour la strate du
refus. La liste exacte est dans `PANEL_HORS_US`, `PANEL_ADR`, `PANEL_US` et
`PANEL_REFUS` de la sonde.

| strate | n | `ttm_income_stmt` répond | `ttm_cashflow` répond |
|---|---|---|---|
| hors US, cotations locales | 31 | **30 sur 31** | **28 sur 31** |
| ADR / cotations US d'émetteurs étrangers | 5 | 5 sur 5 | 5 sur 5 |
| contrôle US | 7 | 7 sur 7 | 7 sur 7 |

Les non-réponses, nommées :

- **`VOXR.DE`** — une ligne du portefeuille : les six cadres ET `.info` sont
  vides, `.info` lève. La source ne connaît pas ce symbole aujourd'hui.
- **`IBE.MC`** et **`RELIANCE.NS`** — le compte de résultat répond, le cadre de
  flux est **entièrement vide**. Soit **2 cotations sur 31** hors US, et c'est
  le refus partiel que le payload doit nommer.

Couverture hors US : **31 cotations locales**, dont **22 sur 31** atteignent au
moins 15 des 19 concepts de flux. Le maximum observé est 19 sur 19 (`ASML.AS`).

---

## 2. Ce que les deux attributs servent réellement

### 2.1 Colonnes et arrêté

**Une seule colonne, toujours. 0 cotation sur 43 n'en rend plus d'une.** Il n'y
a donc aucune profondeur à servir et rien à comparer dans le temps.

Arrêtés servis, sur les 42 cotations qui en portent un :

| arrêté | n |
|---|---|
| `2026-06-30` | **40 sur 43** |
| `2026-02-28` (`TSCO.L`, exercice clos fin février) | 1 |
| `2026-07-31` (`WMT`, exercice décalé) | 1 |

L'arrêté suit le calendrier de l'émetteur, **normalisé en fin de mois** par
Yahoo. Sur 43 cotations, **1 seule** (`VALE3.SA`) porte un arrêté TTM qui ne
figure dans aucune de ses colonnes intermédiaires.

### 2.2 Lignes et concepts

Le vocabulaire TTM de Yahoo est **le même que son vocabulaire annuel** : la
table de libellés déjà mesurée (`YF_LINES` de `app/services/yf_fundamentals.py`)
s'applique sans un seul ajout. Nombre de lignes servies : de 31 à 57 pour le
compte de résultat, de 0 à 62 pour le flux.

**19 concepts de FLUX, pas 37.** Les 37 concepts du dépôt se partagent en 19 de
`duration` et 18 d'`instant`. **`hasattr(Ticker, "ttm_balance_sheet")` vaut
`False`** : il n'existe aucun bilan glissant, et les attributs liés au TTM sont
exactement `ttm_cash_flow`, `ttm_cashflow`, `ttm_financials`, `ttm_income_stmt`,
`ttm_incomestmt`. Les 18 concepts d'instant ne sont donc **pas servables** ici.

Atteinte de chacun des 19 concepts de flux sur les 43 cotations :

| concept | atteint |
|---|---|
| `revenues` | 42 sur 43 |
| `net_income` | 42 sur 43 |
| `income_tax` | 42 sur 43 |
| `pretax_income` | 42 sur 43 |
| `interest_expense` | 41 sur 43 |
| `shares_outstanding_basic` | 40 sur 43 |
| `shares_outstanding_diluted` | 40 sur 43 |
| `eps_diluted` | 40 sur 43 |
| `operating_cash_flow` | 40 sur 43 |
| `capex` | 38 sur 43 |
| `depreciation_amortization` | 38 sur 43 |
| `operating_income` | 37 sur 43 |
| `dividends_paid` | 37 sur 43 |
| `gross_profit` | 35 sur 43 |
| `sga` | 34 sur 43 |
| `share_repurchases` | 26 sur 43 |
| `research_and_development` | 20 sur 43 |
| `share_based_compensation` | 14 sur 43 |
| `share_issuance_proceeds` | 13 sur 43 |

**Aucun des 19 n'est inatteignable** : 0 concept de flux sort à zéro sur tout le
panel.

### 2.3 Le libellé TTM est-il le même dans le cadre intermédiaire ?

La fenêtre ne se vérifie qu'en comparant **la même ligne** de part et d'autre :
sommer un `Net Income` trimestriel pour contrôler un
`Net Income Common Stockholders` TTM comparerait deux grandeurs. Mesuré sur les
669 cellules (19 concepts x 43 cotations) qui portent une valeur TTM :

| cas | cellules |
|---|---|
| même libellé de part et d'autre | **525 sur 669** |
| cadre intermédiaire ABSENT (émetteur semestriel) | **140 sur 669** |
| cadre PLEIN, libellé différent ou absent | **4 sur 669** |

Soit **4 cellules sur 669** où la comparaison doit être refusée pour une raison
qui n'est pas celle de l'émetteur semestriel. Les voici, nommées :

- `PETR4.SA` / `depreciation_amortization` — **vraie divergence de libellé** :
  `Depreciation Amortization Depletion` côté TTM, `Depreciation And
  Amortization` côté trimestriel. Les sommer l'un avec l'autre comparerait deux
  lignes différentes.
- `BARC.L` / `interest_expense`, `BARC.L` / `sga`, `ASML.AS` /
  `interest_expense` — le cadre trimestriel est plein mais ne porte **aucun**
  libellé de la chaîne de ce concept.

**Conséquence sur les refus** : ces quatre cellules ne doivent PAS sortir sous
`no_interim_statement_available`, qui désigne l'émetteur semestriel sans aucun
cadre. Elles ont leur nom propre,
`concept_absent_from_interim_statement` — c'est la raison d'être du **huitième**
statut de fenêtre, et ce nom a été ajouté APRÈS cette mesure, pas avant.

### 2.4 Somme ou MOYENNE ? L'opération qui recompose la colonne TTM

**Tous les postes ne se recomposent pas par une somme, et le supposer produit
exactement le genre de faux chiffre que ce dépôt interdit.** Mesuré sur les
postes d'actions et de BPA, fenêtre complète seulement :

| poste | opération qui colle | cellules |
|---|---|---|
| `Basic Average Shares` | **moyenne** | 13 sur 13 |
| `Diluted Average Shares` | **moyenne** | 13 sur 13 |
| `Diluted EPS` | somme | 9 sur 12 |
| `Basic EPS` | somme | 9 sur 12 |

**Les nombres d'actions sont DÉJÀ des moyennes de période.** Les sommer sur
quatre trimestres rend exactement quatre fois le bon chiffre :

| cotation | poste | TTM servi | somme des 4 | écart somme | moyenne des 4 | écart moyenne |
|---|---|---|---|---|---|---|
| `AAPL` | `Diluted Average Shares` | 14 778 629 000 | 59 114 514 000 | **75,00 %** | 14 778 628 500 | **0,00 %** |
| `AAPL` | `Basic Average Shares` | 14 723 212 750 | 58 892 853 000 | 75,00 % | 14 723 213 250 | 0,00 % |
| `EOG` | `Diluted Average Shares` | 537 500 000 | 2 147 000 000 | 74,97 % | 536 750 000 | **0,14 %** |

La moyenne les recompose sur **13 cellules sur 13** du panel, sans une seule
exception, là où la somme se trompe de trois quarts à chaque fois.

C'est **la classe de défaut du `GBp` ×100** : un chiffre plausible, dans le bon
ordre de grandeur, et rien dans la série pour le dire. Pire, il serait sorti
sous le statut « la somme diverge », c'est-à-dire en **accusant la source d'une
erreur qui aurait été la nôtre**. Le défaut a été écrit, mesuré, puis corrigé
avant la livraison — c'est la mesure qui l'a trouvé, pas la relecture.

**Le BPA n'est NI une somme NI une moyenne.** La somme des BPA trimestriels
colle sur **9 cellules sur 12** et manque sur 3, et les trois écarts sont
réels :

| cotation | poste | TTM servi | somme des 4 | écart |
|---|---|---|---|---|
| `6758.T` | `Diluted EPS` | −36,06 | −37,22 | **3,12 %** |
| `SAP` | `Diluted EPS` | 6,68 | 6,81 | **1,91 %** |
| `INTC` | `Diluted EPS` | −2,09 | −2,11 | **0,95 %** |

Un poste **par action** est le quotient de deux agrégats — résultat de la
fenêtre divisé par les actions moyennes de la fenêtre — et le nombre d'actions
bouge pendant la fenêtre. Revendiquer 9 sur 12 comme une preuve ferait sortir
les 3 autres en « la somme diverge ». **La fenêtre du BPA n'est donc pas
vérifiée du tout**, et le statut `concept_not_verifiable_by_period_aggregation`
le dit. La moyenne, elle, est fausse partout sur ce poste (environ 75 %
d'écart) : les deux opérations ont été essayées avant d'être écartées.

Conséquence : `window.aggregation` est servi sur **chaque** concept, y compris
quand rien n'a pu être recomposé. Un consommateur n'a pas à deviner si
`interim_aggregate` est une somme ou une moyenne.

### 2.5 Devise

**Le cadre TTM ne porte AUCUNE devise** : ni dans son index, ni dans ses
colonnes, ni dans un attribut du DataFrame. Elle ne peut venir que
d'`info["financialCurrency"]` — le MÊME champ que le chemin annuel, avec la
MÊME limite, et cette limite ne peut pas être levée : **une seule devise par
émetteur, sans aucune dimension par période.** Le chemin XBRL du dépôt a la même
borne par une autre cause (il retient la devise du dernier rapport annuel et
jette les faits libellés autrement). Le chemin yfinance n'a même pas la
possibilité d'une dimension par exercice.

Divergence entre devise de publication et devise de cotation : **15 cotations
sur 42** où les deux sont connues.

| cotation | publie en | cote en | relation |
|---|---|---|---|
| `RIO.L` | USD | GBp | `fx_needed` |
| `SHEL.L` | USD | GBp | `fx_needed` |
| `DGE.L` | USD | GBp | `fx_needed` |
| `AZN.L` | USD | GBp | `fx_needed` |
| `TSCO.L` | GBP | GBp | `minor_unit` |
| `BARC.L` | GBP | GBp | `minor_unit` |
| `GSK.L` | GBP | GBp | `minor_unit` |
| `TTE.PA` | USD | EUR | `fx_needed` |
| `BHP.AX` | USD | AUD | `fx_needed` |
| `1398.HK` | CNY | HKD | `fx_needed` |
| `SOL.JO` | ZAR | ZAc | `minor_unit` |
| `LUMI.TA` | ILS | ILA | `minor_unit` |
| `SAP` | EUR | USD | `fx_needed` |
| `NVO` | DKK | USD | `fx_needed` |
| `TM` | JPY | USD | `fx_needed` |

La sous-unité (GBp face à GBP, facteur 100) **n'est pas un taux de change** :
même devise, autre unité. Rien n'est converti.

---

## 3. La mesure qui décide — la fenêtre de douze mois

**La colonne TTM porte une date d'arrêté mais ne déclare JAMAIS la durée
qu'elle couvre.** C'est le point qui rend la case non cochable telle quelle : un
agrégat glissant sans fenêtre nommée est un chiffre sans mesure.

### 3.1 Méthode

Pour chaque cotation et chacun des 4 postes présents sur 48 cotations du panel
annuel (`Total Revenue`, `Net Income`, `Operating Cash Flow`,
`Capital Expenditure`) :

1. le **rythme** de publication est LU dans les colonnes intermédiaires — écart
   médian de 3 mois (trimestriel) ou de 6 mois (semestriel) — **jamais déduit du
   suffixe du symbole** ;
2. la **fenêtre** que l'arrêté TTM implique est construite à reculons ;
3. chaque période attendue est appariée à **plus ou moins 20 jours** (Yahoo
   normalise en fin de mois, et un émetteur décale son arrêté de quelques jours
   d'un exercice à l'autre ; deux arrêtés trimestriels sont séparés d'environ 91
   jours) ;
4. la somme n'est comparée **que si la fenêtre est complète**, à **0,5 %**
   relatif près — tolérance d'arrondi, pas de jugement.

Le signe est retourné des deux côtés (`flip` de `YF_LINES`) avant comparaison :
sans cela tout poste de sortie de trésorerie sortirait divergent pour la seule
raison du signe.

> **La première écriture de cette mesure était FAUSSE et a été refaite.** Elle
> essayait des sommes de 4, 2, 3 puis 1 périodes et retenait la première qui
> collait. Elle comptait 105 cellules « sommées » sur 172 — dont des sommes de 4
> colonnes avec un trou, qui ne couvrent pas douze mois même quand elles tombent
> juste. La méthode ci-dessus en compte **103 sur 172**, et elle sait dire
> pourquoi pour les 69 autres.

### 3.2 Résultat — 43 cotations x 4 postes = 172 cellules

| statut de fenêtre | cellules |
|---|---|
| `somme_verifiee` — fenêtre complète, somme exacte | **103 sur 172** |
| `aucun_interim` — aucune période intermédiaire publiée | **37 sur 172** |
| `trou_dans_la_grille` — une période de la fenêtre manque | **11 sur 172** |
| `poste_absent_du_ttm` — la ligne n'est pas dans le cadre | **10 sur 172** |
| `interims_en_retard` — le TTM est plus frais que les intérims | **10 sur 172** |
| `somme_divergente` — fenêtre complète, somme fausse | **1 sur 172** |
| `cadence_illisible` | 0 sur 172 |

**La fenêtre de douze mois est PROUVÉE sur 103 cellules sur 172, et sur aucune
autre.** Les 69 restantes ne sont pas fausses : elles sont **invérifiables sur
les sources du dépôt**, et c'est une information différente qui doit être servie
différemment.

Par cotation : **28 sur 43** ont au moins une fenêtre prouvée, dont **18 sur 31**
hors US.

### 3.3 Une seule cellule sur 172 accuse la source

`ASML.AS` / `Net Income` : la fenêtre est complète (2026-06-30, 2026-03-31,
2025-12-31, 2025-09-30) et la somme des quatre trimestres vaut **10 638,4 M€**
contre **9 813,9** servis en TTM, soit **7,75 %** d'écart. Le chiffre d'affaires
du même émetteur se recompose à l'euro près : 9 326,5 + 8 766,9 + 9 718,1 +
7 516,0 = 35 327,5. **Une divergence par POSTE, pas par émetteur** — d'où un
statut de fenêtre par concept et non par payload.

### 3.4 Les 37 cellules sans aucune période intermédiaire

Dix cotations, et ce sont des **émetteurs semestriels** dont Yahoo ne sert aucun
cadre trimestriel : `RIO.L`, `RIO`, `TSCO.L`, `DGE.L`, `MC.PA`, `NESN.SW`,
`BHP.AX`, `CBA.AX`, `SOL.JO`, et `BARC.L` sur le seul flux d'exploitation.

C'est le cœur du problème de la case : **les émetteurs européens et
britanniques, exactement la cible du chantier, sont ceux dont la fenêtre est le
moins vérifiable.** Huit cotations locales hors US y sont sur les quatre postes.

`RIO.L`, en détail — la cotation qui justifiait la case :

| poste | TTM servi | arrêté | exercice annuel | intérims disponibles |
|---|---|---|---|---|
| `Total Revenue` | 61 793 M USD | 2026-06-30 | 57 638 au 2025-12-31 | 0 |
| `Net Income` | 12 102 M USD | 2026-06-30 | 9 966 au 2025-12-31 | 0 |
| `Operating Cash Flow` | 19 081 M USD | 2026-06-30 | 15 599 au 2024-12-31 | 0 |
| `Capital Expenditure` | −13 548 M USD | 2026-06-30 | −12 335 au 2025-12-31 | 0 |

Les quatre chiffres sont plausibles et probablement justes. **Le dépôt ne peut
ni les confirmer ni les contredire**, et son compteur de fenêtres prouvées pour
`RIO.L` vaut **0 sur 19**.

### 3.5 Les 10 cellules où le TTM est plus frais que les intérims

`EOG` (4 postes), `VALE3.SA` (4 postes), `ASML.AS` (2 postes de flux) : la
colonne TTM est arrêtée au 2026-06-30 quand le dernier intérim servi s'arrête au
2026-03-31. Le trimestre qui ferait la différence n'est pas dans le cadre. Ce
n'est **pas** une divergence — c'est une impossibilité de contrôler, et la
colonne TTM est la donnée la plus fraîche des deux.

### 3.6 Les 11 cellules trouées — toujours le même trimestre

`AIXA.DE` (4 postes), `1398.HK` (3), `IBE.MC` (2), `RELIANCE.NS` (2). Dans les
onze cas, la période manquante est **`2025-09-30`** : ces émetteurs publient des
comptes complets par semestre et des éléments trimestriels partiels, et le cadre
de Yahoo porte la trace de ce mélange.

Sur `AIXA.DE` — une ligne du portefeuille — sommer les quatre colonnes les plus
récentes disponibles donnerait 115 105 + 59 378 + 187 047 + 137 415 = 498 945 k€
contre 481 085 servis en TTM : **un nombre plausible, à 3,7 % près, qui saute un
trimestre et en reprend un de l'année précédente.** C'est exactement le genre de
chiffre qu'il ne faut pas servir.

### 3.7 Quand le TTM n'apporte rien de plus que l'annuel

**27 cellules sur 172, réparties sur 9 cotations sur 43.** Quand l'exercice vient
de clore, la fenêtre glissante et l'exercice coïncident : ce n'est pas une faute
de la source, c'est de l'arithmétique.

| cotation | postes concernés | exercice clos | arrêté TTM |
|---|---|---|---|
| `BHP.AX` | 4 sur 4 | 2026-06-30 | 2026-06-30 |
| `CBA.AX` | 4 sur 4 | 2026-06-30 | 2026-06-30 |
| `DGE.L` | 4 sur 4 | 2026-06-30 | 2026-06-30 |
| `MSFT` | 4 sur 4 | 2026-06-30 | 2026-06-30 |
| `SOL.JO` | 4 sur 4 | 2026-06-30 | 2026-06-30 |
| `TSCO.L` | 4 sur 4 | 2026-02-28 | 2026-02-28 |
| `GSK.L` | 1 sur 4 | 2025-12-31 | 2026-06-30 |
| `MC.PA` | 1 sur 4 | 2025-12-31 | 2026-06-30 |
| `VALE3.SA` | 1 sur 4 | 2025-12-31 | 2026-06-30 |

Mais `/fundamentals/long` sert déjà ces chiffres. Un lecteur qui croit tenir une
donnée plus fraîche se trompe, d'où `equals_last_annual` sur chaque concept.

---

## 4. Refus — ce que rendent les symboles qui ne sont pas une action

| symbole | `quoteType` | `ttm_income_stmt` | `ttm_cashflow` | `.info` |
|---|---|---|---|---|
| `SPY` | ETF | cadre VIDE | cadre VIDE | répond |
| `^GSPC` | INDEX | cadre VIDE | cadre VIDE | répond |
| `EURUSD=X` | CURRENCY | cadre VIDE | cadre VIDE | répond |
| `BTC-USD` | CRYPTOCURRENCY | cadre VIDE | cadre VIDE | répond |
| `ZZZZNOTAREALTICKER.XX` | — | cadre VIDE | cadre VIDE | **LÈVE** |

**5 sur 5 rendent un cadre VIDE, et aucun ne lève sur les attributs d'états.**
Conséquence directe sur l'implémentation : la détection du ticker introuvable ne
peut **pas** venir des cadres TTM — un ETF et un symbole inexistant y sont
indiscernables. Elle vient de `.info`, dont la levée est
`AttributeError: 'NoneType' object has no attribute 'text'` — le message masqué
que `_http_status` sait décoder. Vérifié :

```
YFinanceService._http_status(exc)    -> 404
YFinanceService._classify_error(exc) -> TickerNotFoundError
```

C'est pour cela que `get_fundamentals_ttm` appelle `get_info` **seul et
d'abord**, hors du `gather` : dans le `gather`, un cadre vide arrivé plus vite
décidirait à sa place.

---

## 5. Ce que cette mesure NE dit pas

- **Elle ne dit pas si les 69 cellules invérifiables sont justes.** Elle dit
  qu'aucune source du dépôt ne permet d'en juger. Les confirmer demanderait les
  communiqués semestriels des émetteurs, qui ne sont pas une source câblée.
- **Elle ne dit rien de la devise par période.** Le champ est unique par
  émetteur ; aucune mesure ne peut lever cette borne depuis cette source.
- **Elle ne mesure pas la stabilité dans le temps.** Les arrêtés relevés sont
  ceux du 2026-10-04 ; la colonne entière se décale quand un trimestre tombe.
  C'est ce qui fixe le TTL à 24 h et non aux 7 jours de `fundamentals`.
- **Elle ne porte pas sur un univers, mais sur un panel CHOISI de grandes
  capitalisations.** Un screener rencontrerait des nano-capitalisations et des
  symboles en forme d'ISIN, où le taux de réponse serait plus bas — même réserve
  que `docs/phase0/screener-hors-us.md` sur le « 31 sur 31 » de la PR #117.
