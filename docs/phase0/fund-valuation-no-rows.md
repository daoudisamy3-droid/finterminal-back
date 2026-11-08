# Phase 0 — dette D2 : `fund_valuation` reste `no_rows`

Mesuré le 2026-11-08. Script rejouable : `python -m scripts.measure_fund_valuation_no_rows`
(`watchdog` hors réseau, `cause` contre l'API avec `FINTERMINAL_API_BASE`).

## 1. La cause : le livre est vide, le job n'a rien à écrire

Lu sur le payload servi par le MCP FinTerminal, 2026-11-08T18:02:34Z :

| outil | lecture |
|---|---|
| `fund_proposals` | `window.rows_available: 0` — **aucune proposition n'a jamais été enregistrée** |
| `fund_book` | `totals.lines: 0`, `open: 0`, `value_eur: null` |
| `health` → `freshness.fund_valuation` | `unavailable_reason: "no_rows"`, `stale: null` ; `last_run.outcome: "ok"`, raison « jeu absent ou table vide », passage du 2026-11-06T23:30Z observé |

Le job valorise « une ligne par ligne exposée » (`scripts/value_fund_book.py`).
Zéro proposition ⇒ zéro ligne ⇒ zéro valorisation. `no_rows` est donc
**la bonne réponse aujourd'hui**, et le cron fait exactement ce qu'il doit :
`decide()` le lance parce que la table est vide, il ne trouve rien, il sort en 0.
**Ce n'est pas un défaut du job.** Il n'y a rien à réparer dans `value_fund_book`.

Le symptôme disparaîtra au premier `python -m scripts.record_proposal` suivi
d'une séance close — acte humain, hors routine.

## 2. Le vrai trou : le watchdog compte « jamais écrit » comme sain

`scripts/check_schedules.py::_verdict` n'alerte que sur `expected_run_observed
is False` ou `stale is True`. Un jeu jamais écrit sert `stale: null` : il tombe
dans la branche `else` et sort **sain**, avec une phrase fausse.

Mesuré sur les fonctions RÉELLES (`_freshness_entry` de `/health`, `_verdict`
du watchdog), pour chacun des jeux de `FRESHNESS_MAX_AGE_DAYS`, cron planifié
et passage observé :

| cas | jeux classés |
|---|---|
| `no_rows` (jamais écrit) | **10/10 « sain »** — ligne servie : `fund_valuation \| ok \| âge None j < seuil 4 j` |
| témoin : écrit une fois, âge = seuil + 1 | 10/10 « alerte » `JEU PÉRIMÉ` |

Conséquence pour D2 : le jour où une proposition est enregistrée et où le job,
pour une raison quelconque, n'écrit toujours rien, **le watchdog ne dira jamais
rien** — `stale` reste `null` indéfiniment, puisqu'il n'y a pas de date à
vieillir. C'est précisément la panne que la règle 3 (planification + seuil +
watchdog) devait fermer, et pour `fund_valuation` elle est la plus chère : une
séance non valorisée est un trou **définitif** dans la série qui porte l'alpha.

## 3. Ce que la correction doit trancher (prochaine étape, dans `app/` et `scripts/`)

Alerter sur tout `no_rows` crierait **ce soir** sur `fund_valuation`, dont le
vide est légitime — et un watchdog qui crie à tort apprend à l'ignorer (c'est
déjà la dette D4). Il faut donc que `/health` serve **ce qu'il y avait à écrire** :

- pour `fund_valuation` : le nombre de lignes du livre dont l'entrée est posée
  et qui ne sont pas soldées (`fund_position.entry_price IS NOT NULL AND exit_date IS NULL`). `0` ⇒ `no_rows` légitime, servi comme tel ; `> 0` ⇒ alerte
  `JAMAIS ÉCRIT` ;
- pour les neuf autres jeux : une table vide n'est jamais légitime en
  production ⇒ alerte `JAMAIS ÉCRIT` dès que le passage attendu est observé.

Et dans tous les cas, la ligne « saine » ne doit plus imprimer `âge None j <
seuil` : elle doit dire `aucune ligne` et pourquoi c'est acceptable.

Aucune colonne neuve : le compte se lit sur `fund_position`, déjà créée par
`create_all`. Pas de DDL manuel attendu.

## 4. Ce que la correction a tranché (dette D2-b, 2026-11-08)

- `/health` sert `freshness.fund_valuation.rows_expected = {count, criterion}`
  quand le jeu est `no_rows`. Critère retenu : `fund_position.entry_price IS
  NOT NULL`, **soldée ou non** — l'`exit_date IS NULL` du §3 est écarté : une
  ligne soldée a elle aussi sa séance d'entrée à valoriser, écrite dans la même
  passe que l'entrée.
- `check_schedules._verdict` : `no_rows` + `count == 0` ⇒ sain, avec
  « aucune ligne, et 0 attendue » ; `count > 0` ou jeu sans attendu, passage
  constaté ⇒ alerte `JAMAIS ÉCRIT` ; compte illisible ou passage non
  constatable ⇒ indécidable. `table_unreadable` ⇒ indécidable, plus jamais sain.
- Rejoué (`watchdog`) : **0/10** `no_rows` classé sain, contre 10/10 avant.
  Bloc servi en production le 2026-11-08T19:18Z passé dans le nouveau verdict :
  aucune alerte — le livre vide reste légitime.
