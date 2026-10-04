# Les sondes de la Phase 0 « devise du DCF » — comment les rejouer

**Objet** : `docs/phase0/devise-dcf.md` publie six mesures. Ce fichier dit, pour
chacune, **la commande exacte qui la refait**, ce qu'elle interroge, ce qu'elle
coûte et **ce qu'elle exige de l'environnement**. Le producteur unique est
`scripts/measure_devise_dcf.py`.

**Pourquoi il existe.** Les six mesures ont d'abord été écrites dans six sondes
de scratchpad (`probe_m1_panel_currency.py`, `probe_m1b_gates.py`,
`probe_m2_currency_per_year.py`, `probe_m4_m5_ecb.py`, `probe_m5_deo.py`,
`probe_m6_dcf_trace.py`), qui ne survivent pas à la session. Un chiffre publié
sans la commande qui le refait n'est pas une mesure, c'est une affirmation — et
ce projet a déjà payé deux fois la perte de sources de régénération. Les sondes
sont ici **consolidées, pas réécrites** : la logique de mesure est la leur.

---

## Les sous-mesures, une par une

| sous-mesure | commande | ce qu'elle interroge | coût mesuré | exigences |
|---|---|---|---|---|
| **m1** | `python -m scripts.measure_devise_dcf m1 --out <f> --json <f>` | **réseau Yahoo** : `info["currency"]` et `info["financialCurrency"]` de 91 symboles nommés | ~91 appels, pause de 0,25 s, **4-6 min** | réseau sortant vers Yahoo ; `yfinance` + `curl_cffi` (dans `requirements.txt`). **Aucune clé.** |
| **m1b** | `python -m scripts.measure_devise_dcf m1b --out <f>` | **lecture de code + fixtures** : `xbrl_facts.profile`, la forme du rapport annuel, `dcf.share_count` | **2 s**, aucun appel | le dépôt seul. Tourne hors ligne. |
| **m2** | `python -m scripts.measure_devise_dcf m2 --out <f>` | **fixtures** : les 14 companyfacts de `tests/fixtures/xbrl/`, devise dominante par exercice | **1 s**, aucun appel | le dépôt seul. Tourne hors ligne. |
| **m4** | `python -m scripts.measure_devise_dcf m4 --out <f> --json <f>` | **réseau BCE** (flux SDMX `EXR`) : 20 devises × 3 fréquences, `.A` contre la moyenne quotidienne, profondeur, trous, jambes d'une paire dérivée | ~66 appels dont 2 très lourds (~1 Mo chacun), **10-20 min un jour de charge** | réseau sortant vers `data-api.ecb.europa.eu`. **Aucune clé** (`ecb.py` : « gratuit, illimité, sans clé API »). |
| **m4-fenetres** | `python -m scripts.measure_devise_dcf m4-fenetres --out <f> --json <f>` | **réseau BCE** : six longueurs de fenêtre sur la même série, pour retrouver la limite de la passerelle | 6 appels, **1-2 min**, dont un qui **doit** échouer | idem m4. |
| **m5** | `python -m scripts.measure_devise_dcf m5 --out <f> --json <f>` | **réseau BCE + fixture DEO** : témoin Diageo bi-devise, puis RIO sur 11 exercices | ~10 fenêtres de 3 ans, **2-4 min** | idem m4, plus `tests/fixtures/xbrl/DEO.json`. |
| **m6** | `python -m scripts.measure_devise_dcf m6 --out <f> --json <f>` | **exécution du code du dépôt** sur fixtures : `dcf.build_cost_of_capital` + `dcf.build_dcf`, par le même chemin que `tests/test_dcf.py` | **1 s**, aucun appel | le dépôt seul. Tourne hors ligne. |
| toutes | `python -m scripts.measure_devise_dcf all --out <f> --json <f>` | — | **~20-30 min**, dominé par m4 | réseau Yahoo **et** BCE. |

`--out` est **obligatoire** et reçoit toute la trace en UTF-8. La console
Windows est en cp1252 : un nom d'émetteur hors cp1252 lèverait
`UnicodeEncodeError` au milieu d'un run, c'est-à-dire **entre la mesure et sa
lecture**. Seul l'avancement, en ASCII, part dans le journal. `--json` dépose en
plus la mesure structurée.

---

## Ce que cet environnement permet, et ce qu'il ne permet pas

Mesuré sur ce poste le 2026-10-04 :

- **aucune base locale** : pas de `.env` (seul `.env.example` existe), donc
  `DATABASE_URL` est vide et le moteur SQLAlchemy vaut `None`.
- **pas de `SEC_EDGAR_USER_AGENT`** : le chemin SEC du dépôt est désactivé
  (`app/config.py:679`), donc **aucun companyfacts ne peut être téléchargé**.
- **pas de `FRED_API_KEY`** : aucun taux sans risque ne peut être lu en ligne
  (`app/config.py:685`).
- **pas de Redis** : aucun cache ; chaque appel part réellement.

Conséquences, dites franchement :

| sous-mesure | tourne sur ce poste ? |
|---|---|
| m1b, m2, m6 | **oui, complètement.** Elles ne lisent que le dépôt. m6 n'a pas besoin de clé FRED parce que les taux viennent de `tests/fixtures/dcf/inputs.json`, pas du réseau. |
| m1 | **oui**, à condition d'un réseau sortant vers Yahoo. Yahoo n'a pas de limiteur dans ce dépôt : la pause de 0,25 s est la seule politesse, et l'échantillon est fixe. |
| m4, m4-fenetres, m5 | **oui**, à condition d'un réseau sortant vers la BCE. |
| **ce qui ne tourne PAS ici** | **le poids des cas `fx_needed` dans l'univers** (112 671 lignes en base) : il exige `DATABASE_URL`. m1 mesure un **panel de 91 symboles NOMMÉ**, pas une population — et aucune sous-mesure ne prétend le contraire. |
| **ce qui ne tourne PAS ici** | **la forme de dépôt des 7 symboles `fx_needed` dont le dépôt ne porte pas les companyfacts** (TSM, BABA, MUFG, STLA, SPOT, RY, CNQ) : il faudrait un fetch SEC, donc `SEC_EDGAR_USER_AGENT`. m1b ne mesure que les fixtures versionnées. |
| **ce qui ne tourne PAS ici** | **les payloads `/dcf` de PRODUCTION** : le connecteur MCP n'expose ni `ticker_dcf` ni `ticker_cost_of_capital`. m6 exécute les fonctions pures sur les fixtures réelles — mêmes payloads, sans le réseau, mais ce n'est **pas** ce que la prod sert aujourd'hui. |

---

## Trois pièges à connaître avant de lire une sortie

**1. Les `504` de la BCE disent la CHARGE, pas l'absence.** Le dépôt consomme
`EXR.D.BRL.EUR.SP00.A` **en production** (`docs/b3-market-cap.md:218`). Un `504`
sur JPY, AUD ou BRL dans la passe de m4 n'infirme donc aucune couverture : il dit
qu'on a appelé le flux 60 fois en rafale. Le seul refus **mesuré** est l'inverse,
et il ne se devine pas d'un code HTTP : `TWD` répond `200` et sa dernière
observation quotidienne est le **2020-10-30**.

Preuve directe que ces `504` sont du bruit et non de la couverture : entre le
rapport et son rejeu, **les devises en `504` ne sont pas les mêmes**. Le rapport
voit JPY, AUD, BRL échouer en quotidien ; le rejeu voit JPY et AUD répondre `200`
et EUR, CNY, BRL, ZAR, ILS, SGD échouer. Même phénomène sur la profondeur : le
rapport obtient l'historique USD et perd GBP, le rejeu obtient GBP et perd USD —
avec, des deux côtés, **exactement les mêmes 7 106 fixings et les mêmes 53
trous**. Une devise absente d'une passe doit donc être **redemandée**, jamais
comptée comme non couverte.

**C'est aussi la raison du seul ajout de ce script par rapport aux sondes.** Le
2026-10-04, la passerelle a rendu `504` sur des fenêtres de **trois** ans — celles
que la sonde croyait sûres — de façon erratique : sur quatre lancements
successifs, l'échec s'est déplacé de `2020-2022` à `2023-2025` puis à `2026`, et
**aucun lancement n'a pu finir**. `_one_window` redemande donc jusqu'à quatre
fois la **même** fenêtre, avec 5 s de pause, et **journalise chaque tentative**.
Cette reprise ne change aucun chiffre — même intervalle, même source — mais sans
elle m5 n'est **pas** rejouable un jour de charge, ce qui est exactement ce que
ce fichier existe pour empêcher. Quand les quatre tentatives échouent, la
sous-mesure **refuse de servir un chiffre** et l'écrit.

**2. m4 et m5 ne calculent pas la paire dans le même SENS.** La passe `m4 (f)`
rend **GBP pour 1 USD** (`gbp[j] / usd[j]`), m5 rend **USD pour 1 GBP**
(`usd[j] / gbp[j]`). Les deux sondes d'origine divergeaient déjà ainsi, et le
tableau M5.2 du rapport (1,48334 en 2015) est celui de **m5**. Les taux imprimés
par `m4 (f)` sont donc les **réciproques**, et les écarts en % ne se transposent
pas terme à terme. Ce que `m4 (f)` mesure et qui compte pour M4, c'est le nombre
de **jours communs aux deux jambes** (3 264 sur 3 264).

**3. m6 suit le code, pas le rapport.** Elle exécute `app/services/dcf.py` tel
qu'il est sur le disque. Ses chiffres **bougent quand `dcf.py` bouge** — c'est
voulu : une trace figée mentirait. Les numéros de ligne cités dans
`docs/phase0/devise-dcf.md` sont ceux du commit `5985455`.

---

## Le rejeu du 2026-10-04

Le script a été exécuté contre les chiffres publiés, sous-mesure par
sous-mesure. **m1, m1b, m2, m5 et m6 se reproduisent à la décimale** (RIO : les
onze lignes identiques, écart maximal 15,81 % en 2015 ; Diageo : flux −0,21 % de
la moyenne et positions −0,03 % de la clôture sur l'exercice 2022, `n=12` et
`n=13` ; DEO : 470 faits écartés et 8 exercices à devise dominante différente ;
SAP : FCFF 7 432 189 094 et le refus qui bascule de
`quote_currency_differs_from_presentation_currency` à
`foreign_private_issuer_adr_ratio_unknown` quand on force la devise de
cotation ; AAPL : `we = 0,9824`, `wacc = 0,09486`, `MoS = −51,67 %`).

**m4 se reproduit sur tout ce qui est structurel, et PAS sur les durées.** Les
22 observations de la clé `.A` tombent au même chiffre (écart 0,0 %), la
profondeur du quotidien est la même (**7 106 fixings, du 1999-01-04 au
2026-10-02, 1 076 474 octets**), les **53** jours de semaine sans fixing depuis
2016 et leurs douze premières dates sont identiques, `TWD` répond `200` et
s'arrête au **2020-10-30**, la clé `.A` de `TWD` s'arrête à **2019**. Le `404`
de l'EUR se reproduit, mais **sur la clé `.M`** — sa clé `.D` est tombée en
`504` ce jour-là, et un `504` ne dit rien : c'est le `404` qui prouve que l'EUR
contre l'EUR n'existe pas sur le flux. Les tailles
de réponse par longueur de fenêtre sont identiques à l'octet (40 271 / 77 883 /
191 271 / 381 825). **Mais les durées, non** : 10 ans a mis **0,5 s** au lieu de
15,2 s, et la fenêtre « tout » (28 ans, bornée) a rendu **504** là où le rapport
la mesure à `200` en 25,9 s — alors que la même série demandée **sans
`endPeriod`** rendait `200` deux minutes plus tard.

**Et ça déplace une conclusion du rapport.** Le §M4 (e) attribue le refus à la
**longueur de fenêtre**, et en tire que le découpage de m5 en fenêtres de 3 ans
« n'est pas une précaution de style ». Mesuré le 2026-10-04 : des fenêtres de
**trois** ans ont rendu `504` quatre lancements de suite, pendant qu'une fenêtre
de **dix** ans passait en 0,5 s. La longueur de fenêtre n'est donc **pas** le
déterminant — c'est la charge de la passerelle, qui varie d'une minute à
l'autre. Le découpage en 3 ans ne protège de rien par lui-même ; ce qui rend m5
rejouable, c'est la **reprise** décrite plus haut. Le rapport le pressent
d'ailleurs (« le comportement est erratique, donc je n'ai pas de seuil »), mais
son titre de section dit l'inverse. **Arbitrage au propriétaire du document.**

Deux points d'arithmétique relevés par le rejeu, **laissés tels quels dans le
rapport** parce que corriger un document publié n'est pas le rôle d'une sonde :

- le total « devise de cotation ≠ devise de publication » vaut **47 = 34
  `fx_needed` + 13 `minor_unit`**. Les **2 `unknown`** ne peuvent pas y être
  ajoutés : quand la source ne sert **aucune** des deux devises, on ne peut pas
  dire qu'elles diffèrent. Le script les compte donc **à part**, et c'est ce que
  dit sa ligne de sortie.
- m1b parcourt **17** fixtures de companyfacts (14 dans `xbrl/`, 3 dans
  `quality/`), dont 11 portent un exercice exploitable. Le rapport parle de
  « 13 companyfacts réels » ; les chiffres qui en sortent (7 verrous ADR,
  3 devises de présentation hors USD) sont, eux, exacts.

**Ce qui bouge avec le temps n'est pas un écart** : le taux du jour, la dernière
observation d'une série, le nombre de fixings de l'année courante. Le rejeu du
2026-10-04 est tombé le même jour que la mesure, donc même spot (1,32008 au
2026-10-02) ; un rejeu ultérieur verra ce nombre changer, et les colonnes
« taux du jour » avec lui.
