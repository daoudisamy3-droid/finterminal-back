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

## 4. Après la correction (D2-b) — même script, mêmes fonctions

`python -m scripts.measure_fund_valuation_no_rows watchdog`, rejoué le
2026-11-08 sur la branche `fix/watchdog-jamais-ecrit` :

| cas | avant | après |
|---|---|---|
| `no_rows`, passage observé, aucun compte dû servi | 10/10 « sain » | **10/10 « alerte » `JAMAIS ÉCRIT`** |
| témoin : écrit une fois, âge = seuil + 1 | 10/10 « alerte » | 10/10 « alerte » (inchangé) |

`/health` sert désormais, sur `fund_valuation` seulement, `rows_due` (le nombre
de `fund_position` dont `entry_date` est posée) et `rows_due_criterion`. Le
critère s'écarte de la §3 sur un point : **les lignes soldées comptent aussi**.
`fund_scorecard.exposed_on` lit `entry_date`, et une ligne entrée puis sortie a
été exposée au moins une séance — une table vide est alors une panne aussi.

Rejoué sur le payload de `/health` servi par le MCP le 2026-11-08T19:24Z, avec
le `rows_due: 0` que servira le livre vide : **0 alerte**, `fund_valuation | ok
| aucune ligne | rien à écrire : 0`. Aucun autre jeu n'est `no_rows` en
production ce jour-là, donc le déploiement ne fait crier personne.

Effet de bord voulu : `table_unreadable` sortait lui aussi « sain » avec un âge
`None` ; il sort maintenant en alerte `TABLE ILLISIBLE`.
