# D310-2a — garder les compteurs des sources heure par heure

Suite de D310-1 (`#1571`). Mesure qui fonde le lot : `docs/phase0/d310-echecs-sources.md`,
C4 — le compteur en mémoire repart de zéro à chaque fusion sur `main`, et au
passage du surveillant (06:00 UTC) il ne couvre en médiane que **0,79 h**
(10 jours sur 14 sous 12 h). La ligne D310-2 demandait un seuil « fixé sur une
semaine de D310-1 en production » : **cette semaine n'existe pas tant que rien
n'est gardé**, d'où le découpage.

## Ce que fait ce lot

- **Table `source_call_hours`** (neuve, `create_all`, aucune `ALTER`) : à chaque
  heure pleine, une ligne pour **chacun des 24 modules comptés**, appelé ou non.
  `calls = 0` est une mesure (le compteur tournait), pas une absence ; une
  fenêtre sans aucune ligne dit que le service n'écrivait pas.
- **Écrite par le service API lui-même**, tâche créée au démarrage comme
  `macro_prewarm` (`app/services/source_call_hours.py`). Pas de service Railway
  neuf : le compteur vit dans la mémoire de ce processus, aucun autre ne peut le
  lire. Une dernière fenêtre s'écrit à l'arrêt (bornée à 5 s), pour qu'une
  fusion ne perde pas l'heure entamée.
- **La différence depuis la dernière écriture réussie**, jamais le cumul. Une
  écriture refusée n'avance pas le point de départ : la ligne suivante couvre
  les deux heures et le dit (`window_start`, `window_end`).
- **Son âge dans `/health`** (`freshness.source_call_hours`, seuil 1 jour, mode
  `in_process`), donc **lu par le surveillant** comme tout jeu du bloc : « JEU
  PÉRIMÉ » si ni hier ni aujourd'hui n'ont de ligne. Les trois de la règle 3 :
  planification (la boucle horaire), seuil d'âge, surveillant.

## Ce qu'il ne fait pas

- **Aucun taux jugé.** Le seuil d'échec par source se fixe sur une semaine de
  ces lignes : D310-2b, pas avant le 2027-01-09 (le lot doit d'abord être
  déployé, puis tourner sept jours).
- Aucune purge : ~210 000 lignes par an (24 × 24 × 365, plus 24 par
  redémarrage).
- yfinance, edgartools, `curl_cffi` et `urllib` restent hors compte
  (`NOT_COUNTED` de D310-1).
- Limite nommée : un arrêt qui tombe ENTRE la fin d'une écriture et la mise à
  jour de son point de départ réécrirait la même fenêtre une fois. La boucle
  passe l'essentiel de son temps à dormir, et c'est là que l'arrêt l'annule.

## Vérifier après déploiement

`health` au MCP : `freshness.source_call_hours` doit passer de `no_rows` à
`age_days: 0` au premier passage d'une heure pleine après le déploiement, avec
`schedule.mode: in_process`.
