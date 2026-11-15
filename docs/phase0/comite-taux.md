# Phase 0 du lot 11c-3b — combien pèse un agent dans les taux servis

Rejouer : `python -m scripts.measure_comite_taux` (aucun réseau, aucune base ;
écrit `docs/phase0/comite-taux.json`). Mesuré le 2026-11-12.

## La question

La route des taux (`GET /api/v1/fund/committee/scores`) peut-elle servir **tous**
les agents sans `limit` ? L'agent est un texte libre (`committee_claims._text`) :
ni leur nombre ni la longueur de leur nom ne sont bornés, et ce sont les deux
seules grandeurs qui font varier la réponse — `hit_rates` ne sert que des comptes
et des taux.

**Critère fixé d'avance** : pas de `limit` si 1 000 agents de 40 caractères
tiennent sous le plafond MCP (`PAYLOAD_LIMIT_BYTES`, 204 800 octets). Sinon, une
borne.

## La mesure

Au format SERVI : JSON compact, `ensure_ascii=False`, enveloppe de la route puis
celle du relais MCP. Taux calculés par `hit_rates` lui-même, au-dessus de 25
soldes à chaque niveau (des flottants partout, la forme la plus lourde).

| agents × caractères du nom | octets servis |
|---|---|
| 10 × 40 | 4 774 |
| 100 × 10 | 36 847 |
| 100 × 40 | 42 847 |
| 100 × 200 | 74 847 |
| 1 000 × 10 | 363 550 |
| 1 000 × 40 | **423 550** |
| 1 000 × 200 | 743 550 |

Enveloppe sans agent : 548 octets. Un agent au nom de 40 caractères : **~423
octets** (trois blocs `metric` et son nom). **482 agents** tiennent sous le
plafond.

## Ce que ça tranche

**Critère non tenu** : 1 000 agents de 40 caractères pèsent deux fois le plafond.
D'où une borne sur `by_agent` seul :

- `limit` vaut **100** par défaut (~43 Ko à 40 caractères) et **200** au plus
  (~85 Ko à 40 caractères, ~150 Ko à 200 caractères : sous le plafond dans les
  deux cas) ;
- `overall` et `by_side` restent ceux de TOUS les verdicts figés — c'est la base
  de comparaison d'un agent ;
- la coupe garde d'abord les agents **les plus soldés**, puis l'ordre du nom :
  couper par ordre alphabétique cacherait l'agent sur lequel il y a le plus à
  dire. `window.truncated` et `agents_available` disent la coupe ;
- au-delà du plafond (des noms de plusieurs Ko), le relais refuse en nommant
  « un `limit` plus petit ou le filtre `agent` » plutôt que de couper.

## Ce que la mesure ne dit pas

Combien d'agents la production portera : le registre est neuf, le premier
passage du soir (2026-11-11 23:33 UTC) est sorti à 0 verdict. La borne protège
d'un cas qui n'existe pas encore ; elle ne coûte rien tant qu'il n'existe pas.
