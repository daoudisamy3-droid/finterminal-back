# Phase 0 du lot 11c-3c-1c — ce que coûte le classement servi

Rejouer : `python -m scripts.measure_comite_classement` (aucun réseau, aucune
base ; écrit `docs/phase0/comite-classement.json`).

## Le protocole — fixé et poussé AVANT toute mesure (2026-11-15)

La route du classement appellera `committee_ranking.read_ranking`, qui ajuste
Bradley-Terry sur TOUS les agents à chaque requête. Le nombre d'agents n'est
pas borné (l'agent est un texte libre), et deux grandeurs en dépendent :

1. **la taille servie**, comme au lot 11c-3b (`docs/phase0/comite-taux.md`) ;
2. **le temps de l'ajustement**, que 11c-3b n'avait pas : Newton sur K
   paramètres, puis l'erreur-type par K résolutions de Gauss. Une `limit` sur
   la liste servie ne coupe PAS ce calcul — l'échelle commune exige tous les
   agents.

**Monde simulé** (graine fixe, rien n'est servi ni écrit) : K agents de forces
θ régulièrement espacées sur [−0,4 ; +0,4], terme de côté +0,4, **100 parties
par agent** (le seuil de service, `MIN_GAMES_PER_AGENT`), soit 50·K parties ;
chaque partie oppose deux agents tirés au hasard, côté tiré à pile ou face ;
nul une fois sur trois, indépendant de la force. Une chaîne 0-1-…-(K−1) est
jouée d'abord pour que le graphe soit connexe.

**Format servi** : JSON compact, `ensure_ascii=False`, enveloppe de la route
`{"source", "data", "family"}` puis celle du relais `{"http_status", "body"}`.
Temps : médiane de 5 appels de `rank()` sur le poste.

**Critères :**

- **Taille** — pas de `limit` si 1 000 agents au nom de 40 caractères tiennent
  sous `PAYLOAD_LIMIT_BYTES` (204 800 octets). Sinon une borne sur `by_agent`
  seul, choisie comme en 11c-3b : le maximum doit tenir sous la MOITIÉ du
  plafond à 40 caractères.
- **Temps** — l'ajustement se fait à la requête si `rank()` tient en **1 s à
  K = 100 agents** (5 000 parties). Sinon, avant toute route : rendre
  l'ajustement plus rapide **à estimateur identique** (forces épinglées à 1e-8
  sur les tests existants), et remesurer. Un `null` nommé au-delà d'un K
  maximal n'est retenu que si l'accélération échoue. Le délai du relais MCP
  (30 s, `_INTERNAL_TIMEOUT_SECONDS`) est une borne dure, pas une cible.

## La mesure

*(à remplir par le script, après ce commit)*
