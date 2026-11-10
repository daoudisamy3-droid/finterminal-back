# Lot 11c-1 — la règle qui tranche une affirmation de rendement total

Phase 0 : `docs/phase0/comite-note.md` (lot 11a). Registre : `docs/comite-registre.md`
(lot 11b). Code : `app/services/committee_resolution.py`, pur. Tests :
`tests/test_committee_resolution.py`.

## Pourquoi le lot 11c se découpe en trois

La cellule demande un « job de résolution à l'échéance » **et** une notation
par agent. Mais la Phase 0 §3 réserve le job aux familles qui **ne se relisent
pas** (objectif de cours, macro) — et le catalogue de 11b n'en ouvre aucune.
La seule famille ouverte, `total_return`, se relit exactement : un job qui
figerait sa valeur à l'échéance ne protégerait rien. Poser aujourd'hui un job
planifié, son seuil `/health` et son watchdog (« les trois, ou rien ») pour une
table qui n'aura rien à figer serait du code sans objet. D'où :

- **11c-1** — la règle, pure (ce lot) ;
- **11c-2** — les verdicts servis : table en ajout seul, lecture seule (découpé en 2a, 2b, 2c : `docs/comite-verdicts.md`) ;
- **11c-3** — la notation par agent et par côté, poids nul avant 25 soldes.

Le job « à l'échéance » viendra avec la première famille non relisible ouverte,
pas avant.

## Ce qui est décidé

1. **Trois dates reprises du lot 1, aucune réinventée.** Base =
   `fund_journal.entry_session` : première séance dont la CLÔTURE suit
   l'inscription, à l'heure de clôture de la place. Échéance = base +
   `horizon_days` jours calendaires. Fin = première séance servie à l'échéance
   ou après, comme `fund_scorecard.horizon_return`. Deux règles différentes
   pour le livre fictif et pour le comité rendraient les deux notations
   incomparables.
2. **Tranché à la séance d'échéance, pas sur le chemin.** « La ligne a touché
   −15 % » est un minimum glissant, et le registre n'a aucun champ pour le dire.
   La forme servie porte `evaluated_at: "maturity_session"`. Ouvrir le chemin
   exigera une colonne au registre, donc une décision écrite dans
   `docs/comite-registre.md`.
3. **Le verdict est celui de l'affirmation, pas du côté** (`claim_holds`). La
   notation lira `side` à côté, sans réinterpréter le comparateur.
4. **Seuil comparé au rendement arrondi à six décimales de point**,
   comparateurs inclusifs : `3,3 / 3,0 − 1` vaut 9,999999999999987 % en
   flottant, et un « ≥ 10 % » ne doit pas se perdre là-dessus.
5. **Aucun faux par défaut.** Trois états : `resolved`, `pending` (raison
   `no_session_after_recorded_at` ou `maturity_not_reached`), `unresolved`
   (`no_session_after_maturity`, série coupée — titre radié). Ce dernier n'est
   déclaré qu'après **7 jours calendaires** sans séance au-delà de l'échéance,
   pour couvrir un pont de fêtes et la séance servie `NaN` puis close le
   lendemain (mesuré sur AIXA.DE, `risk.parse_closes`).
6. **Une bougie en cours ne tranche jamais** : les séances après
   `last_closed` sont écartées même si l'appelant les a laissé passer.

## Sur le cas de la Phase 0

RIO, inscription le 31 juillet 2026 avant la clôture, horizon 91 jours :
base 94,769, fin 81,89 → **−13,59 %**. Le « ≤ −15 % » du baissier est **faux**
en rendement total ; il aurait été vrai en prix (−15,37 %). Verrouillé par
`test_le_pre_mortem_moins_15_de_rio_est_faux_en_rendement_total`, sur les
clôtures figées de `docs/phase0/comite-note-mesures.json`.

## Le prix

Rien : un module pur, aucune table, aucune route, aucun outil MCP (91 au
compteur de la pile), aucune dépendance.

## Ce que ce lot ne fait pas

- aucune lecture de `ticker_ohlcv`, aucune écriture de verdict (11c-2) ;
- aucune notation, aucun Elo (11c-3) ;
- pas les titres cotés en sous-unité (pence), dont la série suit une autre
  règle d'ajustement (`rebuilt_from_close_and_dividends`) que la Phase 0 n'a
  pas couverte : 11c-2 devra la mesurer avant de les servir.
