# Phase 0 — la devise du DCF : quel taux pour un exercice clos ?

**Date des mesures** : 2026-10-04.
**Base de code** : worktree `C:\Users\daoud\dev\wt-wc`, branche
`feat/working-capital-and-currency`, **commit `5985455`** (`WIP(dcf): fonds de
roulement dans le FCFF`), lui-même sur `be9b69a` (main).
**Périmètre** : mesure seule. Aucune ligne du dépôt écrite ou modifiée. Les
sondes vivent dans le scratchpad et sont nommées sous chaque mesure.
**Aucune recommandation finale** : les options sont nommées avec leurs
conséquences mesurées, la décision n'est pas ici.

> **AVERTISSEMENT DE CONCURRENCE, à lire avant les chiffres.** Au début de
> cette session `git status --short` était **vide**. Une demi-heure plus tard,
> sans qu'aucune écriture ne vienne de moi, il rendait `M app/services/dcf.py`,
> `M tests/test_dcf.py`, `?? docs/working-capital-mesure-absente.md` (+19
> lignes dans `dcf.py`, +347 dans `tests/test_dcf.py`). **Une autre session
> travaille dans ce worktree.** À la fin de cette session elle avait commité :
> `13b4e95 test(dcf): relecture du lot fonds de roulement — 9 exigences sous
> test`, et l'arbre était propre à nouveau. J'ai vérifié que le diff de
> `dcf.py` ne touche **aucune ligne de devise**
> (`git diff app/services/dcf.py | grep -i "curren\|devise\|quote\|fx"` →
> vide), donc les lectures ci-dessous tiennent. **Tous les numéros de ligne sont
> ceux de `5985455`** ; `13b4e95` en décale certains dans `dcf.py`.
> **Je n'ai moi-même rien écrit dans le dépôt** : `git status` était propre
> avant et après, tout mon travail est dans le scratchpad.

---

## Résumé des six mesures

| # | Question | Réponse mesurée |
|---|---|---|
| M1 | Combien d'émetteurs concernés ? | **47 sur 91** du panel divergent, dont **34 `fx_needed`** et 13 par la seule sous-unité. Mais dans le **périmètre réel du DCF** (gate US) : **10 sur 29** — et **aucun** ne serait débloqué par la seule décision de change (verrou ADR en amont) |
| M2 | La devise est-elle stable par exercice ? | **Le stockage ne garde QU'UNE devise par émetteur**, lue sur le dernier rapport annuel. Un changement réel existe et est mesuré (**Diageo GBP→USD**) : **470 faits écartés**, le résultat opérationnel servi tombe de 10 à **4 exercices**, capex et D&A à **0** |
| M3 | Ce que le dépôt sait déjà faire | **9 lecteurs de taux**, 2 sources (BCE SDMX, yfinance), **aucun** ne lit un taux d'exercice : tous lisent un taux de **jour** (date de transaction, ou date de clôture de cotation) |
| M4 | La source peut-elle servir ce qu'il faut ? | Oui pour le quotidien (**7 106 fixings USD depuis 1999-01-04**) et, surprise, **la clé `.A` EST la moyenne arithmétique de l'année civile — écart mesuré 0,0 % sur 22 observations**. Trois limites dures : 1 paire morte (TWD depuis 2020-10-30), toutes les paires contre l'EUR, et **504 au-delà de 10 ans de fenêtre** |
| M5 | Combien coûte l'arbitrage ? | **15,81 %** d'écart maximal entre les trois candidats sur un exercice (RIO 2015), médiane 3,1-3,3 %. **Pas négligeable.** Et un témoin publié par l'émetteur tranche autrement que la question : Diageo applique la **moyenne aux flux** et la **clôture aux positions**, l'écart entre les deux valant **9,13 %** sur son exercice 2022 |
| M6 | Où le taux s'appliquerait ? | **TROIS endroits, pas un.** La capitalisation (qui entre dans les POIDS du WACC), la conclusion (`margin_of_safety_pct` divise déjà deux devises), et la série HISTORIQUE d'un émetteur qui a changé de devise |

---

# M1 — L'ampleur : combien d'émetteurs sont concernés ?

## Le panel, nommé

**91 symboles uniques**, cinq blocs, aucun tirage aléatoire (la sonde les
recopie explicitement) :

| bloc | n | provenance |
|---|---|---|
| `portefeuille` | 7 | RIO, RIO.L, AIXA.DE, EOG, TMDX, TTAN, VOXR.DE |
| `pr117_locale` | 31 | les 31 cotations locales hors US de `docs/phase0/non-us-coverage.md` §1 |
| `pr117_ligne_us` | 15 | les 15 lignes américaines d'émetteurs étrangers du même §1 |
| `pr117_controle_us` | 2 | AAPL, KO |
| `doc_s5` | 30 | les cotations citées en exemple dans `docs/phase0/non-us-coverage.md` §5 |
| `companyfacts_depot` | 9 | DEO, EQNR, BHP, GE, JNJ, WMT, XOM, JPM, CAT — ceux dont le dépôt porte les companyfacts |

**Rejouer** :
`cd C:/Users/daoud/dev/wt-wc && python <scratchpad>/probe_m1_panel_currency.py`
→ écrit `<scratchpad>/m1_panel_currency.json`, trace dans
`<scratchpad>/m1_out.txt`.

La sonde lit exactement les deux champs que le dépôt lit — `info["currency"]`
(ce que `valuation.load_market` sert en `quote_currency`,
`app/services/valuation.py:131`) et `info["financialCurrency"]` (ce que
`yf_fundamentals` sert en `reporting_currency`,
`app/services/yf_fundamentals.py:373`) — et classe la relation avec la fonction
du dépôt, `yf_fundamentals.currency_basis` (l. 325-349), sans la réécrire.

## Le compte

| relation | n | part de 91 |
|---|---|---|
| `same` | 42 | 46,2 % |
| **`fx_needed`** (deux devises, un taux est nécessaire) | **34** | 37,4 % |
| `minor_unit` (même devise, ×100 — **PAS un change**) | 13 | 14,3 % |
| `unknown` (la source ne sert ni l'une ni l'autre) | 2 | 2,2 % |
| **devise de cotation ≠ devise de publication** | **47** | **51,6 %** |

> **Arithmétique précisée le 2026-10-04 après rejeu.** Les **47** sont
> `fx_needed` + `minor_unit` (34 + 13) — **les 2 `unknown` n'en font pas
> partie**, et ce découpage est le bon : un `unknown` est un symbole dont la
> source ne sert **aucune** des deux devises, donc on ne peut pas dire qu'elles
> diffèrent, on ne peut rien dire. Lire « 47 (+ 2 indéterminables) », jamais
> « 34 + 13 + 2 », qui ferait 49.

Les 13 `minor_unit` sont GBp/GBP (TSCO.L, LGEN.L, BATS.L, GSK.L, NG.L, BARC.L,
LLOY.L, RR.L, BA.L, SSE.L, REL.L), ZAc/ZAR (SOL.JO) et ILA/ILS (LUMI.TA). Le
facteur est 100 (`total_return.MINOR_UNIT_FACTOR`, l. 71) et **ce n'est pas un
taux de change** — c'est écrit noir sur blanc à cet endroit du dépôt, avec la
mesure de la faute (`docs/pence-total-return.md`, +50,8 % au lieu de +112,2 %
sur RIO.L). Ils sont comptés à part ici pour la même raison.

Les 2 `unknown` : **VOXR.DE** (yfinance lève `AttributeError: 'NoneType' object
has no attribute 'text'` — ligne du portefeuille, et la source ne dit aucune
des deux devises) et **AMX.MX** (les deux champs à `None`, déjà le cas unique
de `docs/phase0/non-us-coverage.md` §5).

**16 paires distinctes** sont exigées par le panel : `AUD/USD`, `CAD/USD`,
`EUR/USD`, `GBp/EUR`, `GBp/USD`, `HKD/CNY`, `ILA/USD`, `INR/USD`, `NOK/USD`,
`SEK/EUR`, `USD/CAD`, `USD/CNY`, `USD/EUR`, `USD/JPY`, `USD/TWD`, `ZAc/USD`.

## Le périmètre RÉEL du DCF — mesuré, pas supposé

`/dcf` (`app/routes/ticker.py:2202`) et `/cost-of-capital`
(`app/routes/ticker.py:2092`) appellent tous deux
`_require_us_coverage(symbol, …, reason=_SEC_DEPTH_REASON)`, qui lève
`OutOfCoverageError` (404) dès que `is_us_ticker` est faux —
`^[A-Z]{1,5}$` (`app/routing.py:23`). **#117 n'a PAS changé cela** : il a câblé
un `yf_func` sur `/fundamentals/long` (`ticker.py:456-461`) et sur `/quality`
(`ticker.py:494-500`), **pas** sur les deux routes de valorisation. La raison
servie est explicite et n'invoque pas la devise (`ticker.py:87-92`) :

> « ces blocs exigent dix exercices au moins et un nombre d'actions daté de son
> dépôt. La source hors SEC en sert 4 à 5 et ne date aucune publication. »

Donc **le DCF est US-seulement, et c'est la PROFONDEUR qui le ferme, pas la
devise.**

| | n | `same` | `fx_needed` | `minor_unit` | `unknown` |
|---|---|---|---|---|---|
| **dans le périmètre DCF** (`is_us_ticker`) | 29 | 19 | **10** | 0 | 0 |
| hors périmètre (404 `out_of_coverage`) | 62 | 23 | 24 | 13 | 2 |

Les 10 du périmètre, avec leur paire :

| symbole | cotation | publication | paire |
|---|---|---|---|
| TM | USD | JPY | USD/JPY |
| MUFG | USD | JPY | USD/JPY |
| ASML | USD | EUR | USD/EUR |
| SAP | USD | EUR | USD/EUR |
| STLA | USD | EUR | USD/EUR |
| SPOT | USD | EUR | USD/EUR |
| TSM | USD | TWD | USD/TWD |
| BABA | USD | CNY | USD/CNY |
| RY | USD | CAD | USD/CAD |
| CNQ | USD | CAD | USD/CAD |

## LE RÉSULTAT QUI COMPTE : deux autres verrous passent devant la devise

**Rejouer** : `python <scratchpad>/probe_m1b_gates.py`

Sur les companyfacts réels du dépôt — **17 fixtures parcourues** (14 sous
`xbrl/`, 3 sous `quality/`), dont **11 exploitables** ; les 6 écartées n'ont
aucun exercice lisible, et `xbrl/XOM_mapped` sort même sans devise de
présentation (compte corrigé le 2026-10-04 après rejeu : le texte disait
« 13 companyfacts », ce qui était faux ; **les conclusions qui en découlent —
7 verrous ADR, 3 devises ≠ USD en sous-ensemble strict — sont, elles,
exactes et reproduites à l'identique**). La forme du dépôt qui porte le nombre
d'actions :

| fixture | devise de publication | forme | verrou ADR ? |
|---|---|---|---|
| `xbrl/ASML` | **EUR** | 20-F | **oui** |
| `xbrl/SAP` | **EUR** | 20-F | **oui** |
| `xbrl/TM` | **JPY** | 20-F | **oui** |
| `xbrl/BHP` | USD | 20-F | **oui** |
| `xbrl/DEO` | USD | 20-F | **oui** |
| `xbrl/EQNR` | USD | 20-F | **oui** |
| `xbrl/RIO` | USD | 20-F | **oui** |
| `quality/AAPL`, `quality/CAT`, `quality/JPM`, `xbrl/XOM_filer` | USD | 10-K | non |

`DOMESTIC_ANNUAL_FORMS = {10-K, 10-K/A, 10-KT, 10-KT/A}`
(`app/services/quality_scores.py:102`). `dcf.share_count` (l. 518-519) refuse
tout le reste avec `foreign_private_issuer_adr_ratio_unknown`.

**Les 3 émetteurs dont la devise de publication n'est pas l'USD sont un
sous-ensemble STRICT des 7 verrouillés par l'ADR.** Et c'est structurel, pas
accidentel : une ligne cotée aux États-Unis qui publie dans une devise
étrangère est, par construction, un déposant privé étranger. Mesuré à l'appui
sur SAP (`probe_m6_dcf_trace.py`, passe 2) : en forçant
`quote_currency="EUR"` — c'est-à-dire en simulant une conversion qui lève le
verrou de devise — la capitalisation reste refusée, et la raison change
simplement de `quote_currency_differs_from_presentation_currency` à
`foreign_private_issuer_adr_ratio_unknown`. Le WACC reste `null`, le DCF reste
vide.

**Troisième verrou** : `RISK_FREE_BY_CURRENCY` ne couvre que USD et EUR
(`dcf.py:203-219`). Mesuré :

```
USD -> 0.0501 (DGS10)   EUR -> 0.0318 (IRLTLT01DEM156N)
GBP, JPY, CAD, TWD, CNY, None -> null, risk_free_rate_unavailable_for_currency
```

Sur les 10 symboles `fx_needed` du périmètre, **4 ont un taux sans risque**
(ASML, SAP, STLA, SPOT — EUR) et **6 n'en ont pas** (TM, MUFG en JPY ; TSM en
TWD ; BABA en CNY ; RY, CNQ en CAD).

> **Ce que ça implique pour la décision.** Le change concerne la moitié du
> monde coté (47/91) mais **zéro émetteur du périmètre DCF actuel** : la
> décision de taux, prise seule, ne débloque aucun chiffre. Elle ne devient
> opérante que couplée à l'un des deux autres chantiers — soit le ratio ADR
> (dont `docs/phase0/non-us-coverage.md` §6 a mesuré qu'aucune source gratuite
> fiable n'existe), soit l'ouverture du DCF hors US (bloquée par la profondeur
> de 4-5 exercices, pas par la devise). Choisir l'ordre est la vraie question ;
> ce n'est pas celle du brief.

---

# M2 — La devise est-elle stable dans le temps, pour un même émetteur ?

## Ce que dit le CODE : une seule devise pour tout l'émetteur

**Chemin SEC / XBRL** (`app/services/xbrl_facts.py`) :

1. `profile(facts)` (l. 749-774) rend **un couple `(taxonomie, devise)` pour
   l'émetteur entier**. La devise est « la plus fréquente dans le DERNIER
   rapport annuel » — `_scan_annual_reports` (l. 669) retient `best_original`,
   puis `_most_common(by_currency, ("USD",))` (l. 766).
2. `extract_fundamentals` (l. 917) appelle `profile` **une fois** (l. 923) et
   passe cette devise unique à chaque concept : `build_concept(facts, concept,
   currency, order)` (l. 933). L'unité servie par concept est
   `unit_for(concept.kind, currency)` (l. 936) — **la même pour tous les
   exercices**.
3. Tout fait monétaire dans une **autre** devise est **écarté** et seulement
   **compté** : `skipped.currency += annual` (l. 849) et
   `skipped.currencies |= {other}` (l. 851). Le `coverage` sert
   `currency_mismatched` (un entier) et `other_currencies` (une liste de codes)
   — l. 961-962. **Aucune dimension par exercice.**

Le module le dit lui-même (docstring l. 73-78) :

> « La devise servie est la devise de présentation : la plus fréquente dans le
> dernier rapport annuel original. […] Un émetteur qui a changé de devise de
> présentation (Diageo GBP → USD, argenx EUR → USD) ne garde donc que les
> exercices publiés — ou retraités — dans la devise actuelle. »

**Chemin hors SEC / Yahoo** (`app/services/yf_fundamentals.py`) : c'est pire,
et pour une raison de source. `reporting = meta.get("financialCurrency")`
(l. 373) — **un champ `.info` unique pour l'émetteur**, sans aucun axe
temporel. Yahoo ne date ni la publication ni la devise (`filed: null`,
`form: null`, docstring l. 78-84). Donc ce chemin ne **peut pas** porter un
changement de devise, même en principe.

**Conclusion de code, c'est le résultat majeur de M2 :
le stockage ne garde QU'UNE devise pour tout l'émetteur. Il n'y a pas
d'endroit où écrire une devise par exercice.**

## Ce que disent les DONNÉES : un cas de changement réel, et deux faux amis

**Rejouer** : `python <scratchpad>/probe_m2_currency_per_year.py`
(lecture OFFLINE des 14 companyfacts de `tests/fixtures/xbrl/`, extraits par
`scripts/extract_xbrl_fixtures.py`).

La sonde compte, exercice par exercice, les faits monétaires de rapport annuel
par devise — ce que le payload servi ne porte pas.

| fixture | devise retenue | faits écartés pour devise | autres devises | exercices dont la devise DOMINANTE ≠ retenue |
|---|---|---|---|---|
| **DEO** | USD | **470** | GBP | **2015, 2016, 2017, 2018, 2019, 2020, 2021, 2022** |
| SAP | EUR | 25 | USD | — |
| TM | JPY | 133 | USD | — |
| AAPL, ASML, BHP, EOG, EQNR, GE, JNJ, RIO, WMT, XOM | — | 0 | — | — |

**Un seul changement réel dans le panel, et il est net.** Diageo, résultat
opérationnel (`ifrs-full/ProfitLossFromOperatingActivities`), par devise et par
exercice de clôture :

```
GBP : 2016 2017 2018 2019 2020 2021 2022 2023
USD :                          2022 2023 2024 2025
```

**SAP et TM sont des FAUX AMIS, et il faut le dire.** Leurs 25 et 133 faits en
USD ne sont pas un changement de devise : c'est une **traduction de commodité**
(le cas que la docstring de `xbrl_facts` l. 68-71 nomme explicitement : « Toyota
déclare ses chiffres en JPY **et** une traduction de commodité en USD »). La
devise dominante de chaque exercice ne bouge jamais. **Un comptage de
`currency_mismatched` seul ne distingue pas les deux** — il a fallu descendre à
la devise dominante PAR EXERCICE pour trancher. C'est exactement l'information
que le payload ne sert pas.

## Ce que le changement COÛTE, chiffré

Profondeur réellement servie, par concept (même sonde) :

| concept | DEO (devise changée) | RIO (devise stable) | SAP (traduction de commodité) |
|---|---|---|---|
| `revenues` | **4** (2022-2025) | 11 (2015-2025) | 11 (2015-2025) |
| `operating_income` | **4** (2022-2025) | 11 | 11 |
| `capex` | **0** | 11 | 11 |
| `depreciation_amortization` | **0** | 11 | 11 |
| `accounts_payable` | **0** | 10 | 10 |
| `shares_outstanding_diluted` | 10 (2016-2025) | 11 | 11 |

**Conséquence directe, mesurée : le FCFF de Diageo est IMPOSSIBLE aujourd'hui.**
`dcf.free_cash_flow_to_firm` exige `operating_income`, `depreciation_
amortization` et `capex` (l. 644-654) ; les deux derniers sortent à zéro
exercice. Ce n'est pas « un trou », c'est l'amputation de 8 exercices sur 10 par
le filtre de devise, visible dans le payload uniquement sous la forme
`currency_mismatched: 470` et `other_currencies: ["GBP"]`.

Et 4 exercices sont **en dessous** du plus petit horizon autorisé du DCF
(`HORIZONS_ALLOWED = (5, 10)`, `dcf.py:246`) et des trois horizons de CAGR
historique (`HISTORY_HORIZONS_YEARS = (3, 5, 10)`, l. 278).

> **Ce que ça implique pour la décision.** Un taux unique par émetteur **ne
> suffit pas**, et la raison n'est pas la précision : c'est que la devise
> elle-même n'est pas unique. Pour un émetteur qui a changé de devise, la
> conversion n'est pas un ornement de la conclusion — c'est **la condition pour
> qu'il y ait une série à actualiser**. Et le dépôt n'a aujourd'hui **aucun
> champ** pour porter une devise par exercice : l'ajouter est un changement de
> forme d'`extract_fundamentals`, pas un ajout de taux.

---

# M3 — Ce que le dépôt sait déjà faire en change : inventaire exhaustif

Neuf lecteurs, deux sources, aucune clé d'API sur les deux chemins réellement
utilisés.

**Rejouer l'inventaire** :
`grep -rn "get_reference_rates\|get_eurusd_reference_rates\|get_eurusd_rate_at_date\|get_eurusd_rate_current\|get_eurusd_snapshot\|get_eurusd_daily_series" --include=*.py app/ scripts/ | grep -v "def "`

| # | lieu | source | paire(s) | granularité | taux DATÉ ? où la date est-elle servie ? | cache | clé d'API |
|---|---|---|---|---|---|---|---|
| 1 | `app/services/fx.py:89 get_eurusd_rate_current` | yfinance `EURUSD=X` (`_PAIR`, l. 32) | EUR/USD **seule** | dernier close (spot) | **non daté** (un float nu) | Redis, TTL **3 600 s** (`_TTL_CURRENT`, l. 33) | aucune |
| 2 | `app/services/fx.py:113 get_eurusd_snapshot` | yfinance `.info` | EUR/USD | spot horodaté | **oui** — `as_of` depuis `regularMarketTime` (l. 150), `null` si absent, **jamais `now()`** (docstring l. 130-132) | Redis, 3 600 s, clé versionnée `current_snapshot_v1` (l. 40) | aucune |
| 3 | `app/services/fx.py:170 get_eurusd_daily_series` | yfinance `history(interval="1d")` | EUR/USD | **quotidienne** | oui — la clé du dict EST la date | Redis par `period`, 3 600 s | aucune |
| 4 | `app/services/fx.py:222 get_eurusd_rate_at_date` | yfinance `history(start, end)` | EUR/USD | **un jour**, report arrière jusqu'à 7 j (l. 231) | oui par construction, mais **le report n'est PAS servi** (rend un float, pas la date effective) | Redis par date, TTL **604 800 s** (`_TTL_HISTORICAL`, l. 34 — « le passé ne change pas ») | aucune |
| 5 | `app/services/ecb.py:327 get_reference_rates(currency, start, end)` | **BCE SDMX**, flux `EXR`, `FX_REFERENCE_SERIES = "EXR.D.{currency}.EUR.SP00.A"` (l. 118) | **toute devise contre EUR** — la devise est un PARAMÈTRE | **quotidienne** (`D`) | oui — rend `{date ISO: taux}` (l. 364) | Redis, `CACHE_TTL["fx_reference"]` = **86 400 s** (`app/config.py:415`) | **aucune** (docstring l. 3 : « Gratuit, illimité, sans clé API ») |
| 6 | `app/services/ecb.py:368 get_eurusd_reference_rates` | idem, `currency="USD"` figé | EUR/USD | quotidienne | oui | idem | aucune |
| 7 | `app/services/risk.py:767` — **seul consommateur** du 6 | BCE | EUR/USD | fenêtre de 5 ans quotidienne | oui, et **la provenance est SERVIE** : bloc `fx` (l. 1132-1144) = `source: "ECB"`, `series: "EXR.D.USD.EUR.SP00.A"`, `pair`, `fixing: "concertation 14:15 CET, publication ~16:00 CET"`, l'approximation chiffrée (**+0,64 pt** de vol annualisée vs un spot aligné US), `available` | `CACHE_TTL["risk"]` = 604 800 s | aucune |
| 8 | `app/services/b3_market_cap.py:363 usd_per_brl` | BCE, **DEUX jambes** | USD/BRL **dérivé** de USD/EUR ÷ BRL/EUR | un jour, **les deux jambes au MÊME fixing** (docstring l. 371-377) | **oui, et c'est le modèle** : rend `(taux, date)`, « jamais un taux nu ». Écrit en base à côté du montant : `market_cap_fx_rate`, `market_cap_fx_rate_date`, `market_cap_fx_source` (`app/db/models.py:1061-1063`). Refus nommé `fx_rate_unavailable` (`discovery_metrics.py:277`) | via 5 | aucune |
| 9 | `app/routes/portfolio.py:465 _resolve_fx_rate` → `fx.get_eurusd_rate_at_date(payload.date)` (l. 489) | yfinance via 4 | EUR/USD | **un jour : la date de la transaction** | oui — figé en base par ligne : `fx_rate_to_eur`, `fx_rate_source` ∈ {`manual`, `auto`} (`app/db/models.py:94-95`). Idem `portfolio_import.py:230` | en base, définitif | aucune |

Trois lecteurs de plus, de spot pur, sans date ni historique :

- `app/routes/portfolio.py:1051 /portfolio/fx/eurusd` → `get_eurusd_rate_current`, sert `{pair, rate, usd_to_eur}` — **pas de date**.
- `app/services/portfolio_service.py:741, 826, 1023` → `get_eurusd_daily_series` ; `:1161` → `get_eurusd_snapshot`.
- `app/routes/markets.py:101 /markets/forex` → `yfinance_service.get_yfx_snapshot` (l. 1148) sur `YAHOO_FOREX` (l. 289-300), **10 paires dont `GBP/USD` = `GBPUSD=X`** ; repli `TwelveDataClient.get_forex_snapshot` (`twelvedata.py:230`) sur `FOREX` (l. 79-82, 9 paires). **Snapshot spot, aucun historique, aucune date explicite.** TwelveData **exige une clé** (`api_key`, l. 95 ; refus l. 113) — c'est le seul chemin de change du dépôt qui en demande une.

## Deux constats d'inventaire

**1. Aucun code du dépôt ne lit un taux d'EXERCICE.** Les neuf lecteurs lisent
soit un spot, soit un taux de **jour** : la date d'une transaction (9), la date
de clôture d'une cotation (8), ou une série quotidienne dont l'appelant prend
un jour. **Il n'existe nulle part une moyenne de période**, et le dépôt n'a
jamais eu à nommer la notion.

**2. Deux références mortes à signaler, trouvées en chemin.**
- `app/services/total_return.py:63-65` nomme un module `currency` « qui
  CONVERTIT » : **`app/services/currency.py` n'existe pas** (`ls` échoue,
  `grep -rn "services.currency"` ne rend rien).
- `app/services/dcf.py` cite **deux documents inexistants**, trois fois :
  `docs/phase0/working-capital-and-currency.md` (l. 41, 297) et
  `docs/working-capital-and-currency.md` (l. 48). Une autre session semble s'en
  occuper (`?? docs/working-capital-mesure-absente.md`).

Et le **piège de documentation du brief est confirmé en une ligne**, comme
demandé : `docs/phase0/currency-conversion.md` (782 lignes) et
`docs/phase0/retrait-multidevise.md` traitent le **type de transaction**
`CURRENCY_CONVERSION` / `WITHDRAWAL` du portefeuille (« Les `WITHDRAWAL`
sont-ils soustraits des poches ? » — §0 du premier). **Aucune conclusion n'en
est tirée ici.**

> **Ce que ça implique pour la décision.** Le dépôt possède déjà, en
> `b3_market_cap.usd_per_brl`, **exactement le patron dont ce chantier a
> besoin** : deux jambes BCE au même fixing, croisement par division, résultat
> rendu `(taux, date)` et jamais nu, date écrite à côté du montant, refus
> nommé. Il ne reste à inventer que la notion qu'aucun lecteur n'a jamais
> portée : **un taux de PÉRIODE** (moyenne) à côté du taux de JOUR.

---

# M4 — La source est-elle capable de servir ce qu'il faut ? (réseau réel)

**Rejouer** : `python <scratchpad>/probe_m4_m5_ecb.py`
→ `<scratchpad>/m4_m5_ecb.json`, trace dans `<scratchpad>/m4_m5_out.txt`.
La sonde passe par la même base d'URL et le même header que
`app/services/ecb.py` (`https://data-api.ecb.europa.eu/service/data`,
`Accept: application/json`) et recopie son `_parse_history`.

## (a) Le quotidien, par devise — 20 devises interrogées

| devise | `D` (quotidien) | dernière observation `D` |
|---|---|---|
| USD, GBP, CHF, CAD, HKD, CNY, INR, ZAR, SEK, DKK, NOK, KRW, MXN, SGD | **HTTP 200** | 2026-10-02 |
| **TWD** | HTTP 200 | **2020-10-30** — la série est MORTE |
| **EUR** | **HTTP 404** | — |
| JPY, AUD, BRL | HTTP 504 (transitoire) | — |

Trois lectures à ne pas confondre :

- **Les 504 sont transitoires, pas une absence.** Le dépôt consomme déjà
  `EXR.D.BRL.EUR.SP00.A` **en production** (`docs/b3-market-cap.md:218` :
  5,8857 le 2026-09-18), et ma sonde M5 a chargé GBP sans incident juste après.
  Appeler 60 fois la BCE en rafale provoque des 504 ; ils disent la charge, pas
  la couverture.
- **Le 404 de l'EUR est exact et utile** : l'EUR contre l'EUR n'existe pas sur
  le flux. Conséquence directe : une conversion **vers ou depuis l'EUR est une
  jambe UNIQUE**, pas une division. SAP (USD/EUR), STLA, SPOT et ULVR.L
  (GBp/EUR), EQT.ST (SEK/EUR) sont dans ce cas.
- **TWD est un refus mesuré.** `TSM` (USD/TWD) n'a **aucune** jambe BCE
  quotidienne depuis 2020-10-30. La paire est hors d'atteinte avec la source
  que le dépôt utilise déjà, et cela ne se devine pas d'un HTTP 200.

## (b) Les clés `.M` et `.A` existent — et `.A` EST la moyenne

Les clés `EXR.M.{cur}.EUR.SP00.A` et `EXR.A.{cur}.EUR.SP00.A` répondent sur le
même flux (ex. `M` USD : `2026-09` → 1,1513227272727276 ;
`A` CHF : `2025` → 0,9370309803922).

**La mesure décisive** : la clé `.A` comparée à la **moyenne arithmétique des
fixings quotidiens de la même année civile**, sur 11 ans × 2 devises :

| année | `A` USD | moyenne quotidienne USD | n | écart | `A` GBP | moyenne quotidienne GBP | écart |
|---|---|---|---|---|---|---|---|
| 2015 | 1,109512890625 | 1,109513 | 256 | **0,0 %** | 0,725835390625 | 0,725835 | **0,0 %** |
| 2016 | 1,1069031128405 | 1,106903 | 257 | 0,0 % | 0,81948307393 | 0,819483 | 0,0 % |
| 2017 | 1,1296811764706 | 1,129681 | 255 | 0,0 % | 0,8766743529412 | 0,876674 | 0,0 % |
| 2018 | 1,1809545098039 | 1,180955 | 255 | 0,0 % | 0,8847057647059 | 0,884706 | 0,0 % |
| 2019 | 1,1194745098039 | 1,119475 | 255 | 0,0 % | 0,8777705882353 | 0,877771 | 0,0 % |
| 2020 | 1,1421961089494 | 1,142196 | 257 | 0,0 % | 0,8897040856031 | 0,889704 | 0,0 % |
| 2021 | 1,1827403100775 | 1,18274 | 258 | 0,0 % | 0,8596035658915 | 0,859604 | 0,0 % |
| 2022 | 1,0530486381323 | 1,053049 | 257 | 0,0 % | 0,8527608560311 | 0,852761 | 0,0 % |
| 2023 | 1,081268627451 | 1,081269 | 255 | 0,0 % | 0,8697865098039 | 0,869787 | 0,0 % |
| 2024 | 1,08238046875 | 1,08238 | 256 | 0,0 % | 0,8466166015625 | 0,846617 | 0,0 % |
| 2025 | 1,1299831372549 | 1,129983 | 255 | 0,0 % | 0,8567923137255 | 0,856792 | 0,0 % |

**22 observations, écart 0,0 % partout** (les dénominateurs se lisent dans les
valeurs : 1,109512890625 = somme/256, exactement). **La BCE publie donc la
moyenne de période nativement**, et le dépôt n'a pas à la recalculer — **pour
une année CIVILE**.

**La limite est immédiate et elle compte** : Diageo clôt au **30 juin**. La clé
`.A` ne sert alors à rien, et la moyenne doit être recalculée depuis la série
quotidienne. Même chose pour tout exercice décalé (WMT clôt au 31 janvier :
mesuré `years_max: 2026` sur son fixture).

## (c) Profondeur du quotidien

**USD : 7 106 fixings, du 1999-01-04 au 2026-10-02**, 1 076 474 octets de
SDMX-JSON. Les dix exercices que le DCF demande sont servis **avec 18 ans de
marge**.

## (d) Les trous, et comment le dépôt les traite déjà

**53 jours de semaine sans fixing depuis 2016-01-01** sur la série USD. Les
premiers : `2016-01-01, 2016-03-25, 2016-03-28, 2016-12-26, 2017-04-14,
2017-04-17, 2017-05-01, 2017-12-25, 2017-12-26, 2018-01-01, 2018-03-30,
2018-04-02` — jours fériés TARGET (1er janvier, Vendredi saint, lundi de
Pâques, 1er mai, 25-26 décembre).

Le traitement existant est **déjà écrit, et il est trois règles différentes
assumées** :

1. `b3_market_cap.usd_per_brl` (l. 377-386) : **le dernier fixing commun aux
   DEUX jambes à `on_or_before` ou avant**. Aucune interpolation ; le report
   arrière est **daté et servi**. La docstring nomme la faute évitée :
   « chercher la dernière date connue de chaque série indépendamment
   fabriquerait un croisement entre deux jours différents, c'est-à-dire **un
   taux qui n'a jamais existé** ».
2. `fx.get_eurusd_daily_series` (docstring l. 178-183) : la série est rendue
   **avec ses trous**, et c'est l'appelant qui tranche —
   `/portfolio/history` reporte la dernière clôture connue **et le dit** ;
   `/portfolio/risk` **exclut** la séance.
3. `risk.py` sert `fx.available` à côté de la mesure.

Mesure concrète du report dans M5 : l'exercice RIO 2016 prend le fixing du
**2016-12-30** (le 31 était un samedi), 2017 celui du **2017-12-29**, 2022
celui du **2022-12-30**. Trois exercices sur onze ne closent pas un jour de
fixing — et la date effective doit donc être servie, pas devinée.

## (e) LA LIMITE QUE PERSONNE N'AVAIT MESURÉE : la CHARGE de la passerelle

> **Titre corrigé le 2026-10-04 après rejeu.** Cette section s'appelait « la
> longueur de fenêtre », et ce titre disait l'inverse de ce que son propre corps
> mesure. Le rejeu l'a tranché : des fenêtres de **trois** ans ont rendu 504
> **quatre lancements de suite** pendant qu'une fenêtre de **dix** ans passait en
> **0,5 s**, et la fenêtre de 28 ans **bornée** rendait 504 là où la **même série
> non bornée** rendait 200. **La taille de la demande n'est pas le
> déterminant.**

**Rejouer** : la commande est dans la trace, en une ligne de `python -u -c`
sur `EXR/D.USD.EUR.SP00.A` avec `startPeriod`/`endPeriod` variables.

| fenêtre | bornes | HTTP | durée | octets | n obs |
|---|---|---|---|---|---|
| 1 an | 2025-01-01 → 2025-12-31 | 200 | 1,3 s | 40 271 | 255 |
| 2 ans | 2024-01-01 → 2025-12-31 | 200 | 1,9 s | 77 883 | 511 |
| 5 ans | 2021-01-01 → 2025-12-31 | 200 | 7,3 s | 191 271 | 1 281 |
| **10 ans** | 2016-01-01 → 2025-12-31 | **200** | **15,2 s** | 381 825 | 2 560 |
| **13 ans** | 2014-01-01 → 2026-12-31 | **504** | **30,7 s** | 12 059 | — |
| tout | 1999-01-04 → 2026-12-31 | 200 | 25,9 s | 1 076 474 | 7 168 |

Le 504 à 13 ans alors que 28 ans passe dit que la limite n'est pas la taille :
c'est **un délai de passerelle d'environ 30 s sur un temps de réponse
erratique**. Et le client du dépôt pose `httpx.Timeout(30.0, connect=10.0)`
(`app/services/ecb.py:127`). Donc **une fenêtre de dix exercices, mesurée à
15,2 s un bon jour, n'a aucune marge un mauvais jour** — et `_fetch_raw`
rend `None` sur `TimeoutException` (l. 153-157), ce qui fait que
`get_reference_rates` rend `None` (l. 362) et que l'appelant lit
« indisponible », pas « lent ».

Ma sonde M5 a donc dû **découper en fenêtres de 3 ans** pour charger 2014-2026.

> **CORRIGÉ le 2026-10-04 après rejeu.** Cette ligne disait « ce découpage n'est
> pas une précaution de style : il est mesuré ». **C'est faux, et c'est la seule
> conclusion de cette Phase 0 que le rejeu renverse.** Le découpage en fenêtres
> courtes **ne protège de rien par lui-même** : des fenêtres de 3 ans ont échoué
> quatre lancements de suite quand une fenêtre de 10 ans passait en 0,5 s.
> Ce qui rend la mesure rejouable est la **reprise de la MÊME fenêtre** (jusqu'à
> 4 tentatives espacées de 5 s, chacune journalisée, cf.
> `scripts/measure_devise_dcf.py`), et le **refus de servir un chiffre** quand
> elles échouent toutes. Sans cette reprise, M5 n'était **pas rejouable** le jour
> du rejeu — le fichier aurait donc donné l'illusion exacte de reproductibilité
> qu'une Phase 0 doit empêcher.
> **Preuve que ces 504 sont du bruit et non une absence** : les devises qui
> tombent changent d'une passe à l'autre (la première perd JPY, AUD et BRL ; le
> rejeu les obtient et perd EUR, CNY, ZAR, ILS et SGD), et sur la profondeur
> l'une obtient USD en perdant GBP quand l'autre fait l'inverse — **avec, des
> deux côtés, exactement les mêmes 7 106 fixings et les mêmes 53 trous.**

## (f) Toutes les paires sont contre l'EUR — l'opération à NOMMER

Confirmé : il n'existe pas de série `EXR.D.USD.GBP…`. Un taux **USD→GBP** est
donc **dérivé par division de deux séries EUR** :

```
USD par 1 GBP = (USD pour 1 EUR) / (GBP pour 1 EUR)
```

Mesuré sur la fenêtre 2014-01-02 → 2026-10-02 : jambe USD **3 264 fixings**,
jambe GBP **3 264 fixings**, **jours communs 3 264** — donc **zéro** jour
présent dans une jambe et pas dans l'autre sur cette paire. Le croisement est
toujours possible quand l'une des deux publie.

Le dépôt **nomme déjà** cette opération (`b3_market_cap.usd_per_brl`,
« deux jambes sur le MÊME flux `EXR`, à une lettre de clé près »,
`scripts/refresh_b3_market_cap.py:342`), et il la **date**. Un taux dérivé
rendu nu, sans dire qu'il est un quotient de deux fixings du même jour, serait
exactement le « chiffre plausible » que le dépôt refuse ailleurs.

> **Ce que ça implique pour la décision.** Les trois candidats du brief ne sont
> pas d'égale difficulté. Le **taux du jour** est déjà servi partout (gratuit).
> Le **taux moyen d'une année CIVILE** est servi nativement par la BCE sur la
> clé `.A`, à 0,0 % près — le moins coûteux des deux taux de période. Le **taux
> de clôture** demande un report arrière daté, que le dépôt sait déjà faire. Et
> le **taux moyen d'un exercice DÉCALÉ** est le seul qui exige de charger la
> série quotidienne — donc le seul qui paie la limite de fenêtre de 30 s et le
> découpage. Une paire (USD/TWD) est hors d'atteinte quelle que soit l'option.

---

# M5 — La mesure qui chiffre l'enjeu

## M5.1 — LE TÉMOIN : Diageo publie DEUX exercices dans les DEUX devises

**Rejouer** : `python -u <scratchpad>/probe_m5_deo.py`
→ `<scratchpad>/m5_deo_rio.json`

C'est la mesure la plus forte du rapport, et elle n'était pas prévue par le
brief. Diageo a changé de devise de publication (M2) et ses 20-F de 2023 et
2024 publient **les mêmes lignes dans les deux devises**. Le rapport
`USD / GBP` d'une même ligne est donc **le taux que l'émetteur a réellement
appliqué** — un témoin, pas une hypothèse. **54 périodes** sont dans ce cas.

### Exercice clos le 2022-06-30
ECB clôture **1,21032** (fixing du 2022-06-30) · ECB moyenne de l'exercice
(2021-07-01 → 2022-06-30) **1,33160** (259 fixings) · spot **1,32008**
(2026-10-02)

| grandeur | type | GBP | USD | taux implicite | vs clôture | vs moyenne | vs spot |
|---|---|---|---|---|---|---|---|
| `Revenue` | flux | 22 448 M | 29 751 M | 1,32533 | **+9,50 %** | **−0,47 %** | +0,40 % |
| `ProfitLossFromOperatingActivities` | flux | 4 409 M | 5 897 M | 1,33749 | **+10,51 %** | **+0,44 %** | +1,32 % |
| `GrossProfit` | flux | 9 479 M | 12 593 M | 1,32852 | +9,77 % | −0,23 % | +0,64 % |
| `ProfitLoss` | flux | 3 338 M | 4 410 M | 1,32115 | +9,16 % | −0,78 % | +0,08 % |
| `CashFlowsFromUsedInOperatingActivities` | flux | 3 935 M | 5 213 M | 1,32478 | +9,46 % | −0,51 % | +0,36 % |
| `Assets` | position | 36 516 M | 44 183 M | 1,20996 | **−0,03 %** | **−9,13 %** | −8,34 % |
| `Inventories` | position | 7 094 M | 8 584 M | 1,21004 | −0,02 % | −9,13 % | −8,34 % |
| `LongtermBorrowings` | position | 14 498 M | 17 543 M | 1,21003 | −0,02 % | −9,13 % | −8,34 % |
| `Equity` | position | 9 514 M | 11 511 M | 1,20990 | −0,03 % | −9,14 % | −8,35 % |
| **`RetainedEarnings`** | position | 3 550 M | 6 267 M | **1,76535** | **+45,86 %** | +32,57 % | +33,73 % |

**Synthèse par nature** :
- **12 lignes de FLUX** : médiane du taux implicite **1,32878** →
  **−0,21 % de la MOYENNE**, **+9,79 % de la CLÔTURE**, +0,66 % du spot.
- **13 lignes de POSITION** : médiane **1,21002** →
  **−0,03 % de la CLÔTURE**, **−9,13 % de la MOYENNE**, −8,34 % du spot.

### Exercice clos le 2023-06-30
ECB clôture **1,26602** · ECB moyenne **1,20386** (257 fixings) · spot
**1,32008**

- **12 lignes de FLUX** : médiane **1,19825** → **−0,47 % de la MOYENNE**,
  **−5,35 % de la clôture**, −9,23 % du spot.
- **16 lignes de POSITION** : médiane **1,25998** → **−0,48 % de la CLÔTURE**,
  **+4,66 % de la moyenne**, −4,55 % du spot.
- `RetainedEarnings` **1,69061** → +33,54 % de la clôture.

### Ce que le témoin tranche

1. **Il n'y a pas UN taux par exercice, il y en a au moins DEUX**, et le choix
   dépend de la NATURE de la grandeur, pas de l'exercice : la **moyenne** pour
   les flux (−0,21 % puis −0,47 % de recoupement), la **clôture** pour les
   positions (−0,03 % puis −0,48 %). C'est la règle d'IAS 21, et elle est ici
   **mesurée sur les chiffres publiés**, pas citée.
2. **Se tromper de taux coûte 9,13 %** sur les positions de l'exercice 2022 et
   **4,66 %** sur celles de 2023 ; **9,79 %** et **5,35 %** sur les flux.
3. **`RetainedEarnings` n'obéit à AUCUN des trois candidats** (+45,86 % de la
   clôture) : c'est une accumulation historique, traduite cumulativement. Toute
   règle « une devise, un taux, tous les postes » se casse dessus, et le dépôt
   lit ce concept (`retained_earnings`, servi par `extract_fundamentals`).
4. **Le fixing BCE n'est pas le taux de clôture de l'émetteur.** L'écart
   résiduel vaut **−0,03 %** en 2022 et **−0,48 %** en 2023 : l'émetteur emploie
   son propre taux de clôture, le fixing BCE est arrêté à la concertation de
   14:15 CET (`ecb.py` docstring l. 338-341). **−0,48 % est le prix mesuré du
   fixing BCE**, et il est plus petit que n'importe lequel des écarts entre
   candidats. Mais il n'est pas nul, et il ne doit pas être caché.

## M5.2 — RIO : l'arbitrage sur onze exercices clos

RIO publie en USD et cote en GBp (`probe_m1` : `RIO.L` → `GBp / USD`,
`fx_needed`, paire `GBp/USD`). Exercice = année civile. Taux **USD par GBP**,
dérivé des deux jambes EUR.

| exercice | jour de clôture retenu | taux clôture | taux moyen | n fixings | taux du jour | moy/clôt % | jour/clôt % | jour/moy % | **écart max %** |
|---|---|---|---|---|---|---|---|---|---|
| 2015 | 2015-12-31 | 1,48334 | 1,52878 | 256 | 1,32008 | +3,06 | −11,01 | −13,65 | **15,81** |
| 2016 | **2016-12-30** | 1,23117 | 1,35504 | 257 | 1,32008 | +10,06 | +7,22 | −2,58 | **10,06** |
| 2017 | **2017-12-29** | 1,35174 | 1,28816 | 255 | 1,32008 | −4,70 | −2,34 | +2,48 | 4,94 |
| 2018 | 2018-12-31 | 1,28000 | 1,33515 | 255 | 1,32008 | +4,31 | +3,13 | −1,13 | 4,31 |
| 2019 | 2019-12-31 | 1,32040 | 1,27606 | 255 | 1,32008 | −3,36 | **−0,02** | +3,45 | 3,48 |
| 2020 | 2020-12-31 | 1,36492 | 1,28389 | 257 | 1,32008 | −5,94 | −3,29 | +2,82 | 6,31 |
| 2021 | 2021-12-31 | 1,34788 | 1,37587 | 258 | 1,32008 | +2,08 | −2,06 | −4,05 | 4,23 |
| 2022 | **2022-12-30** | 1,20258 | 1,23604 | 257 | 1,32008 | +2,78 | +9,77 | +6,80 | 9,77 |
| 2023 | **2023-12-29** | 1,27150 | 1,24338 | 255 | 1,32008 | −2,21 | +3,82 | +6,17 | 6,17 |
| 2024 | 2024-12-31 | 1,25292 | 1,27859 | 256 | 1,32008 | +2,05 | +5,36 | +3,24 | 5,36 |
| 2025 | 2025-12-31 | 1,34655 | 1,31842 | 255 | 1,32008 | −2,09 | −1,97 | +0,13 | 2,13 |

- écart |moyenne − clôture| : **min 2,05 % · médiane 3,06 % · max 10,06 %** (2016, Brexit)
- écart |jour − clôture| : **min 0,02 % (2019) · médiane 3,29 % · max 11,01 %** (2015)
- **écart MAXIMAL entre les trois candidats sur un exercice : 15,81 % (2015)**
- **11 exercices mesurés** (2015-2025), sur 3 264 fixings communs
- **3 exercices sur 11 ne closent pas un jour de fixing** (2016, 2017, 2022) et
  prennent un report arrière de 1 à 2 jours

**L'écart n'est PAS négligeable.** 15,81 % sur le taux se propage
intégralement, un pour un, à la valeur par action et à la marge de sécurité :
`value_per_share = equity / shares` puis `margin_of_safety_pct = per_share /
price − 1` (`dcf.py:1265, 1268`) — aucun amortissement en route.

Et le taux du jour se distingue des deux autres par une propriété que les
chiffres montrent : **il est le MÊME pour les onze exercices** (1,32008). Il ne
porte aucune information de millésime. Son écart à la clôture vaut 0,02 % en
2019 et 11,01 % en 2015 — la qualité du choix dépend entièrement de l'exercice
regardé, et rien dans le payload ne le dirait.

> **Ce que ça implique pour la décision.** L'arbitrage pèse jusqu'à **15,81 %**,
> donc il doit être tranché et servi. Mais le témoin Diageo dit que la question
> « clôture, moyenne ou jour ? » posée comme un choix unique est **mal posée** :
> sur les chiffres de l'émetteur, un taux unique par exercice se trompe de
> **9,13 %** sur la moitié des grandeurs. Les options réellement mesurées sont :
> (a) **deux taux par exercice** — moyenne pour les flux, clôture pour les
> positions, recoupé à ±0,5 % sur le témoin, plus une exception nommée pour
> `RetainedEarnings` ; (b) **un seul taux par exercice**, qui achète la
> simplicité au prix mesuré de 4,66 à 9,13 % selon l'exercice sur la moitié des
> postes ; (c) **le taux du jour**, qui coûte jusqu'à 11,01 % contre la clôture
> et ne porte aucun millésime.

---

# M6 — Où le taux s'appliquerait-il ? (lecture du code + trace réelle)

**Rejouer** : `python <scratchpad>/probe_m6_dcf_trace.py`
Trois passes sur les fixtures RÉELLES, par le même chemin que
`tests/test_dcf.py` (mêmes `PATHS`, même `market()`, mêmes `rates()`) :
SAP tel quel, SAP avec `quote_currency` forcé à `"EUR"`, AAPL témoin, RIO.

## Le tableau des grandeurs

| grandeur | d'où elle vient | devise AUJOURD'HUI | un champ de devise l'accompagne-t-il ? |
|---|---|---|---|
| en-tête `currency` | `fundamentals.currency` (XBRL) | **publication** | **oui** — et c'est **le SEUL** champ de devise de l'en-tête du payload `/dcf` (mesuré : `[k for k in out if 'curren' in k]` → `['currency']`) |
| `free_cash_flow.value` | FCFF calculé | publication | **NON** |
| ses composantes `operating_income`, `depreciation_amortization`, `capex`, `working_capital_change` | XBRL | publication | **NON** |
| `capital_structure.book_value_of_debt` | XBRL | publication | oui (le bloc porte une clé `currency` via `**detail`) |
| `cash_and_equivalents`, `net_debt` | XBRL | publication | **NON** |
| `market_value_of_equity.price` | yfinance `get_quote_snapshot` | **COTATION** | **oui** — `quote_currency` **et** `presentation_currency`, mais **seulement dans ce bloc** (`dcf.py:1647-1648`) |
| `market_value_of_equity.shares` | XBRL dilué × facteur de splits | sans devise (un décompte) | s. o. |
| `market_value_of_equity.value` = price × shares | mixte | **serait MIXTE** | refusé aujourd'hui (`REASON_CURRENCY`, l. 1653-1654) |
| `wacc.weight_equity` / `weight_debt` | cap (mixte) ÷ (cap + dette en publication) | **rapport de deux devises** | **NON** |
| `reverse_dcf.market_enterprise_value` = cap + dette − trésorerie | mixte | **MIXTE** | **NON** |
| `dcf_fcff.scenarios.*.enterprise_value`, `equity_value` | flux + `net_debt` | publication | **NON** |
| **`...value_per_share`** = equity ÷ shares (l. 1265) | | **PUBLICATION** | **NON** |
| **`...price`** (l. 1246, recopié brut) | | **COTATION** | **NON** |
| **`...margin_of_safety_pct`** = per_share ÷ price − 1 (l. 1268) | | **INDÉFINIE** | **NON** |
| `risk_free_rate` | FRED selon la devise des COMPTES | publication | **oui** (`currency`, l. 1420) |
| `equity_risk_premium`, `beta`, `terminal_growth` | hypothèses / régression | sans dimension | s. o. |
| `sensitivity` (grille 3×3) | recalculs | hérite | **NON** (clés : `axes`, `cells`, `note`, `scenario`, `step_pp`) |

## Réponse à la question posée : NON, un seul endroit ne suffit pas

**Trois endroits distincts**, et ils ne sont pas de même nature :

**1. La CAPITALISATION — une grandeur INTERMÉDIAIRE, pas la conclusion.**
`price × shares` alimente les **POIDS du WACC** (`dcf.wacc`, l. 899-939, qui
exige `market_value_of_equity` l. 921-922) **et** la valeur d'entreprise
implicite du DCF inversé (`market_ev = cap + debt − cash`, l. 1760-1762).
Convertir là change le WACC, donc **toutes** les valeurs actualisées et **toute
la grille de sensibilité**. Mesuré sur AAPL (USD/USD, donc calculable) :
`we = 0,9824`, `wd = 0,0176`, `wacc = 0,09486`. Une erreur de change sur la
capitalisation déplace ces poids, pas seulement le résultat final.

**2. La CONCLUSION comparée au cours — et c'est là que la faute se logerait.**
`margin_of_safety_pct` (l. 1268) divise une valeur par action en devise de
**publication** par un cours en devise de **cotation**, **sans aucune garde et
sans aucun champ de devise**. Mesuré sur AAPL : `vps = 162,86`, `price = 337,0`,
`MoS = −51,67 %` — juste, puisque les deux sont en USD. Mais rien dans le code
ne le VÉRIFIE à cet endroit.

**3. La SÉRIE HISTORIQUE, pour un émetteur qui a changé de devise.** Diageo :
8 exercices écartés (M2), donc `growth_history` (l. 1016) et les CAGR à 3, 5 et
10 ans n'ont rien à comparer, et le FCFF n'est même pas calculable. Ici la
conversion n'est pas une unité servie : c'est **la condition d'existence de la
série**, et elle demande **un taux PAR EXERCICE**.

## Le refus actuel : réel, mais INDIRECT

Mesuré sur SAP (comptes EUR, cotation USD — le cas du périmètre DCF) :

```
market_value_of_equity : value=None  status=undefined
                         reason=quote_currency_differs_from_presentation_currency
  price=213.66 (devise 'USD')   presentation_currency='EUR'
wacc                   : value=None  status=missing_inputs
                         missing=['market_value_of_equity']
cost_of_equity=0.07137  cost_of_debt=0.06334  rf=0.0318 (devise du rf : 'EUR')
free_cash_flow.value   = 7 432 189 094  (EUR, sans champ de devise)
market_enterprise_value= None  reason=enterprise_value_inputs_missing
implied_growth         = None  reason=wacc_unavailable
scenarios low/central/high : vps=None  price=213.66  MoS=None  missing=['wacc']
```

La chaîne est : **devise ≠ → capitalisation `undefined` → WACC `null` →
croissance implicite `null` et trois scénarios `missing_inputs: ['wacc']`.**
Donc le DCF **est bien refusé en entier** — et un test du dépôt le verrouille
déjà (`tests/test_dcf.py:1110
test_a_quote_currency_different_from_the_books_blocks_the_market_cap`).

**Mais il n'existe AUCUN contrôle de devise dans `build_dcf`.** Le refus voyage
par le WACC. Et deux détails mesurés disent où la faute se logerait le jour où
une conversion lèverait ce verrou :

- `cap_extra` remplit `price` et `shares` **même quand la capitalisation est
  refusée** (`dcf.py:1643-1650`) ;
- `build_dcf` les relit depuis ce bloc refusé (`shares` l. 1747, `price`
  l. 1748) et les passe tels quels à `run_scenario`, avec `net_debt` (XBRL, en
  devise de publication).

Donc **seule l'absence de WACC arrête le calcul**. Qu'une conversion rende la
capitalisation disponible, et `run_scenario` servira immédiatement un
`value_per_share` en devise de publication, un `price` en devise de cotation et
un `margin_of_safety_pct` qui les divise — **sans garde, sans champ de devise,
et sans qu'aucun test existant ne casse**. C'est, précisément, à
`dcf.py:1265-1268`.

Dernière vérification demandée : **le filtre `base` de `build_dcf` (l. 1710-1714)
retient bien `"currency"`**, donc le payload `/dcf` porte la devise de
PUBLICATION dans son en-tête. Il ne porte **nulle part** la devise de
COTATION ni la devise de la conclusion.

> **Ce que ça implique pour la décision.** Deux conversions au minimum — une
> intermédiaire (la capitalisation, qui entre dans le WACC) et une sur la
> conclusion (ou, symétriquement, sur le cours auquel on la compare) — plus une
> troisième, par exercice, pour les émetteurs qui ont changé de devise. Et un
> choix de présentation qui n'est pas dans le brief : **le payload n'a
> aujourd'hui aucun champ pour dire en quelle devise il conclut.** Le refus
> actuel est robuste par accident (il passe par le WACC) ; lever le verrou sans
> poser un contrôle explicite à `dcf.py:1268` déplacerait un refus franc vers
> un chiffre faux.

---

# CE QUI CONTREDIT LE BRIEF

**Elle n'est pas vide. Six points.**

**1. RIO n'est pas le cas canonique de ce chantier — ce n'est même pas un cas.**
Le brief dit « RIO/RIO.L est le cas canonique du dépôt : comptes en USD,
cotation en GBp ». Mesuré :
- `RIO.L` → **404 `out_of_coverage`** sur `/dcf` (`is_us_ticker("RIO.L")` est
  faux, `app/routing.py:23`). Il n'atteint jamais le code de change.
- `RIO` (NYSE) → `info["currency"] = "USD"` et
  `info["financialCurrency"] = "USD"`, relation **`same`** (`probe_m1`,
  ligne 1). **Le verrou de devise ne se déclenche jamais sur RIO.** Il est
  refusé pour `foreign_private_issuer_adr_ratio_unknown` (trace `probe_m6`,
  passe 4).

Le témoin de DEVISE dans le périmètre DCF est **SAP** (et 9 autres). Le témoin
de **CHANGEMENT** de devise est **DEO**. RIO sert pour la paire GBp/USD de M5,
et pour rien d'autre.

**2. La question « clôture, moyenne ou jour ? » est mal posée comme un choix
unique.** Diageo publie deux exercices dans les deux devises et applique
**simultanément** la moyenne aux flux (recoupé à −0,21 % et −0,47 %) et la
clôture aux positions (−0,03 % et −0,48 %). Un taux unique par exercice se
trompe de **9,13 %** (2022) et **4,66 %** (2023) sur la moitié des grandeurs.
Et `RetainedEarnings` n'obéit à **aucun** des trois (+45,86 %).

**3. La prémisse implicite — « trancher le change débloquerait des DCF » — est
mesurée fausse.** Zéro émetteur du périmètre actuel serait débloqué : les 7
déposants étrangers dont le dépôt porte les companyfacts sont **tous** en 20-F
donc tous verrouillés par l'ADR, et les 3 à devise ≠ USD sont un sous-ensemble
**strict** des 7. Preuve directe : SAP avec `quote_currency` forcé à `"EUR"`
reste refusé, raison `foreign_private_issuer_adr_ratio_unknown`. Et 6 des 10
symboles `fx_needed` du périmètre n'ont de toute façon **pas de taux sans
risque** (JPY, TWD, CNY, CAD absents de `RISK_FREE_BY_CURRENCY`).

**4. L'état du worktree annoncé est faux.** Le brief et la mémoire de session
parlent de « 501 lignes non commitées dans `wt-wc`, base vieille de 27
commits ». Mesuré au début de cette session : `git status --short` **vide**, le
travail est dans le commit WIP **`5985455`**, posé directement sur **`be9b69a`**
(`fix(freshness)`, #145), c'est-à-dire sur `main` récent — pas 27 commits en
retard.

**5. Une autre session écrit dans ce worktree PENDANT cette mesure.**
`git status` est passé de vide à `M app/services/dcf.py` (+19 lignes),
`M tests/test_dcf.py` (+347), `?? docs/working-capital-mesure-absente.md`, sans
aucune écriture de ma part ; puis à nouveau propre, sur un commit neuf
`13b4e95 test(dcf): relecture du lot fonds de roulement — 9 exigences sous
test`. Le diff de `dcf.py` ne touche aucune ligne de devise (vérifié), donc mes
lectures tiennent — mais **tous mes numéros de ligne sont ceux de `5985455`**,
et `13b4e95` en décale certains.

**6. `dcf.py` cite trois fois deux documents qui n'existent pas.**
`docs/phase0/working-capital-and-currency.md` (l. 41, 297) et
`docs/working-capital-and-currency.md` (l. 48). Le second est présenté comme
portant la DÉCISION du chantier ΔBFR. Ni l'un ni l'autre n'est sur le disque.
Et `total_return.py:63-65` nomme un module `currency` « qui CONVERTIT » :
`app/services/currency.py` n'existe pas non plus.

**Le piège de documentation du brief, lui, est confirmé** (ce n'est pas une
contradiction) : `docs/phase0/currency-conversion.md` et
`docs/phase0/retrait-multidevise.md` portent sur le type de transaction
`CURRENCY_CONVERSION` / `WITHDRAWAL` du portefeuille. Aucune conclusion n'en est
tirée.

---

# CE QUE JE N'AI PAS PU MESURER, ET POURQUOI

**1. L'univers en base (112 671 lignes, 84 places, 117 pays).**
Aucun `.env` sur cette machine (seul `.env.example` existe), donc pas de
`DATABASE_URL` : la table `universe` est inatteignable. **Conséquence
assumée : M1 est mesuré sur un panel de 91 symboles NOMMÉ, pas sur
l'univers.** Le chiffre du dépôt lui-même (25/46,
`docs/non-us-coverage.md:623`) porte sur un panel également choisi — donc ni
l'un ni l'autre n'est un taux de population. Ce qui manque est **le poids des
cas `fx_needed` dans l'univers**, et il demande un accès base.

**2. Les payloads `/dcf` de PRODUCTION.**
Le connecteur MCP FinTerminal n'expose **aucun outil `ticker_dcf` ni
`ticker_cost_of_capital`** (vérifié sur la liste d'outils disponibles de la
session). Les blocs de valorisation ne sont donc pas interrogeables en prod
depuis ici. **Remplacé par** l'exécution des fonctions pures sur les fixtures
réelles du dépôt (`probe_m6_dcf_trace.py`), ce qui donne les mêmes payloads
sans le réseau — mais ne dit pas ce que la prod sert aujourd'hui.

**3. L'erreur en % sur une valeur par action de RIO.L.**
Impossible, et pour deux raisons mesurées qui se cumulent : `/dcf` rend 404 sur
`RIO.L`, et le chemin hors SEC ne sert que 4-5 exercices
(`yf_fundamentals.py` docstring l. 18-22) contre les 5 ou 10 que
`HORIZONS_ALLOWED` exige. **Donc M5 chiffre l'écart sur le TAUX (jusqu'à
15,81 %), pas sur une valeur par action.** La propagation est démontrée par le
code (`vps = equity/shares`, `MoS = vps/price − 1`, aucun amortissement), pas
par un chiffre de bout en bout.

**4. Si les 10 symboles `fx_needed` du périmètre sont TOUS des déposants 20-F.**
Vérifié sur 3 d'entre eux seulement (ASML, SAP, TM — les companyfacts que le
dépôt porte), plus 4 autres déposants étrangers (BHP, DEO, EQNR, RIO) : **7/7 en
20-F**. Les 7 restants (TSM, BABA, MUFG, STLA, SPOT, RY, CNQ) demanderaient un
fetch SEC avec `SEC_EDGAR_USER_AGENT`, non configuré. L'argument structurel —
une ligne US qui publie en devise étrangère est un déposant privé étranger —
n'est pas une mesure et je ne le compte pas comme telle.

**5. La paire USD/TWD, pour TSM.**
Mesurée **impossible** avec la source que le dépôt utilise :
`EXR.D.TWD.EUR.SP00.A` rend HTTP 200 mais sa dernière observation est le
**2020-10-30**. La clé `.A` s'arrête à **2019**. C'est un résultat, pas un
échec de sonde — mais je n'ai pas cherché de source alternative pour cette
paire.

**6. Les devises de VOXR.DE et AMX.MX.**
2 symboles sur 91 sortent `unknown` : VOXR.DE lève `AttributeError: 'NoneType'
object has no attribute 'text'` chez yfinance, AMX.MX rend les deux champs à
`None`. VOXR.DE est une ligne du PORTEFEUILLE : **le dépôt ne sait pas dans
quelle devise elle cote ni dans quelle devise elle publie.** Je n'ai pas cherché
pourquoi (autre chantier).

**7. Les frontières exactes du 504 de la BCE.**
Mesuré : 10 ans passe en 15,2 s, 13 ans échoue en 30,7 s, 28 ans passe en
25,9 s. **Le comportement est erratique, donc je n'ai pas de seuil** — seulement
la constatation qu'une fenêtre de dix exercices n'a pas de marge sous le
`httpx.Timeout(30.0)` du dépôt. Le mesurer proprement demanderait des dizaines
de répétitions sur plusieurs heures.

**8. Les séries `.M` de certaines devises.**
GBP, BRL, ZAR, ILS, NOK, TWD ont rendu 504 sur `.M` dans la passe en rafale, et
USD a rendu 504 sur `.A` dans la même passe alors que `.A` USD répond
parfaitement dans la passe suivante (11 années chargées). **Les 504 de la passe
(a) ne prouvent donc aucune absence** ; seul le cas TWD, qui répond 200 avec un
historique arrêté, est une absence mesurée.

---

## Sondes écrites (toutes dans le scratchpad, aucune dans le dépôt)

| fichier | mesure |
|---|---|
| `probe_m1_panel_currency.py` → `m1_panel_currency.json`, `m1_out.txt` | M1 : 91 symboles, cotation vs publication, relation par la fonction du dépôt |
| `probe_m1b_gates.py` | M1 : les deux verrous (devise, ADR) sur les 13 companyfacts du dépôt |
| `probe_m2_currency_per_year.py` | M2 : devise dominante par exercice, offline, sur companyfacts réels |
| `probe_m4_m5_ecb.py` → `m4_m5_ecb.json`, `m4_m5_out.txt` | M4 : fréquences D/M/A × 20 devises, `.A` vs moyenne quotidienne, profondeur, trous |
| `probe_m5_deo.py` → `m5_deo_rio.json` | M5 : témoin Diageo bi-devise (54 périodes) + RIO sur 11 exercices |
| `probe_m6_dcf_trace.py` | M6 : trace des grandeurs et de leur devise, 4 passes sur fixtures réelles |
