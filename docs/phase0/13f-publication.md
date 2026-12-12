# D151 — le jeu 13F paraît parfois après le passage du 12

## Le relevé

Le 2026-12-12 vers 02:25 UTC, en vérifiant D56 au MCP : le job `thirteenf` venait
de passer (02:01, `ok`) et `ticker_holders` de `KEX` et `NUE` servait
`2026-Q2` (jeu `01jun2026-31aug2026`). Le 30 septembre + 70 jours tombe le
9 décembre : le code attendait `2026-Q3`, a eu 404 et a reculé d'un trimestre.

## La mesure

`python -m scripts.measure_13f_publication` (requêtes `HEAD`,
`13f-publication.json`) :

| trimestre | publié le (`Last-Modified`) | après le 12 |
|---|---|---|
| 2025-Q1 | 2025-06-03 | non |
| 2025-Q2 | 2025-09-02 | non |
| 2025-Q3 | 2025-12-03 | non |
| 2025-Q4 | 2026-03-03 | non |
| 2026-Q1 | 2026-06-04 | non |
| 2026-Q2 | 2026-09-14 | **oui** |
| 2026-Q3 | pas encore publié le 12/12 | **oui** |

La question (un seul jeu publié après le 12 suffit à le faire attendre trois
mois) est tranchée par les deux derniers. Les dates avaient été lues une fois
avant d'écrire le script.

## Ce que ça coûte sans correctif

Le prochain passage de `thirteenf` est le 2027-03-12 : il visera `2026-Q4`. La
détention institutionnelle à fin septembre ne serait jamais le dernier trimestre
servi, et fin juin resterait à l'écran jusqu'en mars.

## Le correctif

`python -m scripts.refresh_13f --if-new` : sonde l'adresse, ne télécharge que si
le trimestre publié dépasse `max(thirteenf_breadth.period)`. Second pas du job
`fails_to_deliver` (mercredi 05:00 UTC), après ses propres fichiers. Aucun cron
Railway à toucher, aucune variable neuve : ce service porte déjà
`DATABASE_URL` et le contact SEC.

## Ce qui n'est pas mesuré

- La mémoire du conteneur `cron-fails-to-deliver` pendant le scan des deux
  jeux (~90 Mo chacun). Le premier passage utile le dira : mercredi 16/12 si la
  SEC a publié, à lire dans `health` (`fails_to_deliver.schedule.last_run`).
- Après l'ingestion, `/holders` garde sa réponse en cache jusqu'à 7 jours par
  titre (`CACHE_TTL["holders"]`) : relevé sur `EOG` et `TMDX`, encore à
  `2026-Q1` le 12/12.
