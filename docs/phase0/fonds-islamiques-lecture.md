# D26 — `/islamic-funds` sort en 503 : la lecture des quatorze documents SEC

## 1. Le symptôme (2026-11-23, 15:35 UTC)

- **Production** : `ticker_islamic_funds("EOG")` au MCP rend **503** deux fois
  de suite (« toutes les sources ont échoué »), quelques heures après la
  fusion de `#507`. Aucune réponse n'a donc jamais été mise en cache : le
  résultat réduit ne se cache qu'après une lecture complète.
- **Poste du pilote** (vraie route, application montée, sans Redis), en
  préparant la fixture de R14-2 : **un appel sur deux** sort en 503 —
  EOG, NVO, VOXR, ZZZZQ en 503, CRWD, RIO, AIXA.DE, ZZZZQ en 200, en
  alternance. Le journal dit `erreur réseau : ` avec un message vide, 13 à
  15 s après la dernière requête servie : la signature d'un `ReadTimeout`
  httpx (timeout du client `EDGARService` : 15 s).
- La route lit **quinze** documents (la table des fonds, puis sept listes Atom
  et sept N-PORT) en `asyncio.gather` : **une seule** requête qui traîne fait
  tomber toute la réponse. La Phase 0 de R14-0 les avait lus **un par un**,
  avec un timeout de 60 s : la lecture concurrente n'a jamais été mesurée.

## 2. Protocole, fixé avant la lecture

`scripts/measure_fonds_islamiques_lecture.py --fetch` : le vrai
`EDGARService` (même client, même timeout de 15 s, même limiteur), sans cache,
six tours, chaque tour en `parallele` (l'ordonnancement de `#507`) puis en
`serie` (les mêmes requêtes une à une). Chaque requête est notée : URL,
durée, issue, type d'exception et sa cause.

- **C1** : un tour réussit si ses quinze requêtes (hors table) rendent 200.
- **C2** : l'ordonnancement retenu réussit **6 tours sur 6**.
- **C3** : son tour le plus long reste **sous 15 s**.

Décision écrite d'avance : si `serie` passe C2 et C3 et que `parallele`
échoue C2, la route lit en série. Si les deux échouent C2, la cause n'est pas
l'ordonnancement : on regarde les requêtes en erreur avant de coder.

## 3. Mesures

(rempli après `--fetch`)
