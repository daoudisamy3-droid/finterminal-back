# Phase 0 — lot 11c-2b2 : brancher le passage du comité sur le job du soir

Rejouable : `python -m scripts.measure_comite_job_soir` (hors réseau, relit
`docs/phase0/comite-job-soir.json`, instantané `/health` lu par le MCP le
2026-11-11 à 01:05 UTC, et la grille `JOBS` du dépôt). Mesuré le 2026-11-11.

Critère fixé d'avance : marge >= 1 h avant le cron suivant ET valorisation
exécutée quoi que rende l'étape ajoutée. **Tenu.**

## 1. La marge

- Durée mesurée de `fund_valuation` (dernier passage, livre vide) : **2,24 s**.
- Budget retenu : la mesure **plus dix minutes** pour le passage — large : il
  fait deux appels yfinance par symbole distinct, et le registre est court.
- Plus petite marge sur 365 soirs à partir du 2026-11-11 : **1 h 19 min 58 s**,
  le soir du **2026-12-31**, avant `universe` (01:00 UTC le 1er de trimestre).
  Tous les autres soirs : la marge court jusqu'à 05:00 (vendredi,
  `macro_regime_stress`) ou 21:30 le lendemain.

## 2. L'isolement — l'ordre des étapes est la garantie

`run_steps` s'arrête à la PREMIÈRE étape en échec. Sur un exécuteur factice,
codes de sortie du passage 0, 1 et 3 :

| ordre | passage 0 | passage 1 | passage 3 |
|---|---|---|---|
| valorisation puis passage | les deux | les deux | les deux |
| passage puis valorisation | les deux | **passage seul** | **passage seul** |

Le passage va donc **après** la valorisation, jamais avant : dans l'autre
ordre, une base où `committee_verdict` manque ferait perdre une séance du
livre, perte définitive (la clôture du soir n'est plus relisible à l'identique).

## 3. La visibilité — ce que le branchement ne couvre pas

Le surveillant `check_schedules._verdict`, servi l'instantané avec
`last_run.outcome = "failed"` et l'étape 2 nommée : **0 alerte, classé sain**
(« aucune ligne, et 0 attendue »). Il ne lit ni `outcome` ni `exit_code` —
aucun job de la grille, pas seulement celui-ci. Un passage en échec reste
visible dans `/health` (`last_run.outcome`, `reason` qui nomme l'étape) et dans
Railway (`scheduled_refresh` relaie le code de sortie), pas dans l'alerte.
Ouvert en dette **D9**, hors de ce lot : c'est un changement du surveillant,
pour toute la grille.

**Fermé le 2026-11-11** (dette D9) : `check_schedules._failed_run` alerte
`PASSAGE EN ÉCHEC`, avec le code relayé et l'étape nommée, sur tout
`last_run.outcome == "failed"` d'un passage constaté. Le même jour, en
production, aucun des onze jeux de `/health` ne servait de `failed` : la règle
n'ajoute aucune alerte à l'état présent.

## Ce qui reste vrai sans être mesuré ici

- Le service cron n'appelle pas `init_db` : `committee_verdict` (lot 11c-2a)
  n'existe en production qu'après le redémarrage du service API qui suit la
  fusion. Le passage d'un soir où elle manquerait sort en `1`, nommé, après
  une valorisation déjà écrite — c'est le cas de la ligne 2 du tableau.
- Le verdict ne dépend pas du soir de calcul : la règle tranche à la séance
  d'échéance (`docs/comite-resolution.md`). Un soir manqué se rattrape.
