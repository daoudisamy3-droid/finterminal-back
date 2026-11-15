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

## La mesure (2026-11-15, poste de Daoudi)

### Le temps — critère NON tenu au premier passage, tenu après l'accélération

`rank()`, médiane de 5 appels, 100 parties par agent :

| K agents | parties | boucle par partie (`#243`) | après accélération |
|---|---|---|---|
| 2 | 100 | 0,0008 s | 0,0006 s |
| 10 | 500 | 0,011 s | 0,002 s |
| 25 | 1 250 | 0,077 s | 0,0045 s |
| 50 | 2 500 | 0,70 s | 0,011 s |
| 100 | 5 000 | **7,02 s** | **0,028 s** |
| 200 | 10 000 | — | 0,16 s |
| 500 | 25 000 | — | 2,3 s |

La boucle de `#243` croissait d'un facteur 10 quand K doublait : elle
parcourait, pour chaque partie, une ligne de K coefficients, puis résolvait K
systèmes pour l'erreur-type. **Accélération, conformément au protocole, à
estimateur identique** : même paramétrisation (somme nulle par θ_K = −Σ θ_i),
même Newton, même seuil de pivot. L'information se lit sur le laplacien pondéré
des parties (`bincount`), et la covariance par UNE élimination à second membre
matriciel. Contrôle : sur 15 mondes (K = 2, 3, 10, 25, 50 × 3 graines), toutes
les sorties de `rank()` — forces, erreurs-types, comptes, raisons de `null` —
**identiques à 1,4·10⁻¹⁵ près** à celles de `#243`, figées avant la réécriture ;
épinglé par un test contre la boucle d'origine recopiée (1e-10).

**Aucun K maximal** : 500 agents s'ajustent en 2,3 s, loin des 30 s du relais.
Prix nommé : la route est asynchrone et l'ajustement ne l'est pas ; à 500
agents, il bloque la boucle de l'application 2,3 s. Le registre compte
aujourd'hui zéro tirage figé ; à ce prix-là, `asyncio.to_thread` le jour où K
dépasse la centaine.

### La taille — critère NON tenu

Par différence entre 10 et 20 agents (la taille d'un agent servi ne dépend pas
de K) : enveloppe **580 octets** ; par agent **256 o** (nom de 10 caractères),
**316 o** (40), **636 o** (200). 1 000 agents de 40 caractères pèsent
**316 Ko** ; **646** tiennent sous le plafond.

## Ce que ça tranche

- **Ajustement à la requête**, sur tous les agents, sans cache ni jeu
  reconstruit : donc aucun cron à créer.
- **`limit` sur `by_agent` seul**, 100 par défaut, **200 au plus** : ~64 Ko à
  40 caractères (sous la moitié du plafond), ~128 Ko à 200 (sous le plafond).
  `fit` et `games` restent ceux de tout le classement — une coupe ne change
  pas l'échelle commune.
- **La coupe garde d'abord les agents qui ont le plus joué**, comme les taux de
  11c-3b ; `window.truncated` et `agents_available` la disent.

## Ce que la mesure ne dit pas

Combien d'agents la production portera, ni la forme la plus lourde exacte :
dans ce monde, une partie des agents est sous 100 parties et sert une force
`null`, plus courte de deux flottants (~40 octets). Même au pire, 200 agents
de 40 caractères restent sous 75 Ko.
