# Lot 11c-2 — les verdicts du comité noté, figés en ajout seul

Phase 0 : `docs/phase0/comite-note.md` (lot 11a). Registre :
`docs/comite-registre.md` (11b). Règle : `docs/comite-resolution.md` (11c-1).
Code de ce lot : `app/services/committee_verdicts.py` (la garde, pure), la table
`committee_verdict` (`app/db/models.py`). Tests : `tests/test_committee_verdicts.py`.

## Pourquoi 11c-2 se découpe à son tour

La ligne de la file disait « table des verdicts en ajout seul, la lecture à la
demande par le job du soir ou une route en lecture seule ». Ce sont trois
choses, et la deuxième exige une mesure qu'aucun lot n'a encore faite :

- **11c-2a** — la table et la garde qui décide quoi y figer (ce lot) ;
- **11c-2b** — le passage qui lit la série et écrit. Il doit lire **la série
  que sert `ticker_ohlcv` `1day`**, outil que le catalogue écrit dans chaque
  affirmation (`resolution_tool`). Or cette route a trois jambes —
  yfinance, puis FMP, puis TwelveData — qui ne servent pas la même grandeur
  (TwelveData n'ajuste aucun dividende, FMP n'a jamais été mesuré), et
  yfinance reconstruit les lignes en sous-unité (pence). Le passage lit donc
  la jambe yfinance seule, et la reconstruction pence se mesure avant d'être
  acceptée, par le MCP (la seule sortie réseau de la session) ;
- **11c-2c** — la lecture : une route et un outil MCP **en lecture seule**,
  qui servent l'affirmation, son verdict figé s'il existe, et sinon l'attente
  calculée avec sa raison.

## Ce qui est décidé

1. **Seul `resolved` se fige.** `pending` attend. **`unresolved` (série coupée
   après l'échéance) ne se fige pas** : ce n'est pas une réponse, le figer
   interdirait de trancher le jour où la série revient, et 11c-3 ne le compte
   ni pour ni contre. Il reste calculé à la lecture, avec sa raison.
2. **Une affirmation tranchée ne se re-tranche pas** : `claim_id` est UNIQUE.
   C'est le schéma qui le garantit, pas le code qui écrit — un second passage
   heurte la contrainte, comme `fund_valuation(position_id, session_date)`.
3. **Le verdict se refait à la main sans relire la source** : les deux
   séances, les deux clôtures, le rendement arrondi tel que la règle le
   compare, et le verdict. Une source qui réviserait sa série plus tard ne
   déplace pas ce qui a été compté à l'agent.
4. **La garde refuse une résolution qui ne correspond pas à sa ligne** —
   variable, base de rendement, comparateur, seuil — et un `claim_holds`
   incohérent avec le rendement qu'il porte. Un verdict figé ne se corrige
   plus ; une résolution refusée se refait au passage suivant.
5. **La série est nommée dans chaque ligne** : `series_source` et
   `adjustment_rule`. **Seule la jambe `yfinance` est acceptée**, la seule
   dont l'ajustement soit mesuré (`adjustment_rule_block` rend `applied: None`
   ailleurs), **avec deux règles** : `source_adj_close` et, depuis la mesure de
   11c-2b (`docs/phase0/comite-pence.md`), `rebuilt_from_close_and_dividends`
   — mêmes niveaux au bit près entre fenêtres, rapport insensible à un coupon
   postérieur, coupon appliqué en pence. `dividend_unadjusted_close`
   (intraday) n'ajuste aucun dividende, donc n'est pas un rendement total.
6. **`rule` est écrite par ligne** (`committee_resolution.resolve_total_return`) :
   une règle changée plus tard ne réécrit pas le passé.

## Le prix

- une table neuve : `create_all` la crée au démarrage, **aucun `ALTER TABLE`** ;
  elle n'est pas dans `_RECREATED_WHEN_EMPTY` ;
- aucune route, aucun outil MCP (91 au compteur), aucune dépendance, aucun job.
  **Ce n'est pas un jeu reconstruit** (règle 3 de la doctrine) : c'est un
  journal en ajout seul, comme `committee_claim` et `fund_proposal`.

## Ce que ce lot ne fait pas

- il n'écrit aucun verdict : la table reste vide jusqu'à 11c-2b ;
- il ne sert rien : 11c-2c ;
- aucune notation, aucun Elo : 11c-3.

## Le passage (11c-2b)

`app/services/committee_pass.run_pass`, lancé par `python -m scripts.resolve_claims`
(codes 0/3/1). Tests : `tests/test_committee_pass.py`.

- lit les affirmations SANS verdict, la série `get_history(period="max",
  interval="1d")` ajustée — la même fonction et le même cache que la route —,
  bornée à la dernière séance close de la place ;
- **la règle d'ajustement se lit sur la devise de `get_info`**, et une devise
  absente n'écrit rien (`currency_unknown`) : la règle par défaut nommerait
  `source_adj_close` une série reconstruite, dans une ligne qui ne se corrige
  plus ;
- une source muette n'écrit rien (`series_unavailable`) et nomme le symbole ;
- `pending` et `unresolved` sont comptés par raison, jamais écrits.

**Planifié en deuxième étape du job du soir** (lot 11c-2b2) : `fund_valuation`
enchaîne `scripts.value_fund_book` puis `scripts.resolve_claims`, 23:30 UTC du
lundi au vendredi, même service Railway, aucune mutation de service. Pas un jeu
reconstruit, donc ni seuil `/health` ni surveillant neuf (règle 3 de la
doctrine). **L'ordre est la garantie** : `run_steps` s'arrête au premier échec,
donc un passage en échec ne peut pas empêcher la séance du livre d'être écrite
— l'ordre inverse le pourrait. Marge mesurée sur un an de soirs : 1 h 20 au
plus juste avant le cron suivant. Ce que le branchement ne couvre pas : le
surveillant classe sain un job en `failed` (dette **D9**) ; un passage en échec
se voit dans `/health` (`last_run.outcome`) et dans Railway (code de sortie
relayé), pas dans l'alerte. Mesures : `docs/phase0/comite-job-soir.md`.

## La lecture (11c-2c)

`GET /api/v1/fund/committee?symbol=&agent=&side=&limit=` (route
`app/routes/fund.py`, logique `app/services/committee_reading.py`). Tests :
`tests/test_committee_reading.py`. **Découpé** : 11c-2c-1 la route (ce lot),
11c-2c-2 l'outil MCP qui la relaie et les huit compteurs.

- une ligne par affirmation, la plus récente d'abord, avec **cinq états** :
  `frozen` (le seul qui porte un verdict, celui que 11c-3 comptera),
  `pending`, `unresolved`, `awaiting_pass`, `unknown` — chacun avec sa raison ;
- **`awaiting_pass` ne sert ni rendement ni `claim_holds`** : la règle
  trancherait, mais seul le passage du soir fige, et un verdict lu à 15 h sur
  une série encore révisable n'est pas celui qui sera compté ;
- **ne pas pouvoir regarder n'est jamais attendre** : série muette, devise
  absente, règle qui refuse → `unknown` nommé, jamais `pending` ;
- l'état calculé suit le passage à la lettre : même `read_series` (rendue
  publique pour ça), même règle, même refus d'une devise absente ; une série
  par symbole et par requête, et aucune pour une ligne figée ;
- `limit` 50 par défaut, **100 au plus** : 200 lignes figées débordent le
  plafond MCP même sans argument (`docs/phase0/comite-lecture.md`) ;
- aucune route d'écriture : `write_path` le dit dans le payload, et un test
  vérifie que le routeur `fund` ne porte que des `GET`.
