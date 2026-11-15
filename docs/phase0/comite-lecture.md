# Phase 0 du lot 11c-2c — le poids d'une ligne de la lecture du comité

Rejouable : `python -m scripts.measure_comite_lecture` (aucun réseau, aucune
base), mesures dans `docs/phase0/comite-lecture.json`. Mesuré le 2026-11-11.

## La question

`GET /api/v1/fund/committee` sert une ligne par affirmation, et l'outil MCP qui
la relaiera (11c-2c-2) tombe sous le plafond de **204 800 octets** du relais.
L'argument est un **texte libre que la garde du lot 11b ne borne pas** : c'est
lui, et lui seul, qui fait varier la taille d'une ligne. Quel `limit` ?

## La mesure, au format SERVI

JSON compact, UTF-8, enveloppe du relais comprise ; lignes construites par
`committee_reading.build_entry` lui-même sur le cas RIO du lot 11a, les champs
courts portés haut (agent de 40 caractères, notes de 200).

| grandeur | octets |
|---|---|
| enveloppe (`source`, `counts`, `window`, `filters`, `write_path`) | 512 |
| ligne **figée**, argument vide | **1 047** |
| ligne en attente, argument vide | 686 |

Budget d'argument par ligne, toutes lignes figées (le pire cas) :

| `limit` | octets d'argument par ligne | caractères (texte FR, 1,0097 o/car) |
|---|---|---|
| 50 | 3 037 | 3 008 |
| 100 | 994 | 985 |
| 200 | **−27** | — |
| 500 | −640 | — |

Contrôle : 100 lignes à 994 octets d'argument pèsent 204 713 octets, à 995
octets 204 813 — la frontière tombe où le calcul la place.

## Ce que ça tranche

- **200 lignes figées débordent même vides** : la borne haute est **100**, pas
  les 500 du journal des propositions, dont une ligne est plus légère.
- **50 par défaut** : un argument d'un paragraphe long (≈ 3 000 caractères)
  tient. À 100, un argument moyen au-delà de ~1 000 caractères fait refuser la
  réponse par le relais — refus dit, avec « un `limit` plus petit », jamais
  une coupe silencieuse.
- La réponse HTTP elle-même n'a pas de plafond : la borne protège le relais.

## Ce que la mesure ne dit pas

La longueur RÉELLE des arguments : la table `committee_claim` n'existe pas
encore en production (la pile `#217` → `#221` attend sa fusion) et le journal
des propositions est vide (0 ligne), donc aucune distribution n'est
mesurable. À relire quand le comité aura écrit.
