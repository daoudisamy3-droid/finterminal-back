# Phase 0 de R35 — le chiffre d'affaires par segment et par zone

Feuille : *Chiffre d'affaires par segment et par zone* (P3 · Fiche ticker ›
Fondamentaux · source « SEC Financial Statement and Notes · by_dimension »).
Note de la feuille : « Trou coûteux : les axes sont propres à chaque émetteur. »

Protocole écrit et poussé **avant** la sonde et avant toute lecture
(2026-11-17, pilote local, réveil de 10:18 UTC). Rien n'a été lu à la SEC pour
l'écrire : le poste n'y a pas accès (§4).

## 0. Ce qui est déjà servi, relevé dans le code avant la mesure

- Aucune route, aucun outil MCP ne sert un chiffre d'affaires découpé :
  `grep -rn -i -w "segments\?\|axis\|dimensions\?"` sur `app/mcp_tools_ticker.py`,
  `app/routes/ticker.py` et `app/routing.py` ne rend que deux commentaires sans
  rapport (le nombre d'actions « sans dimension par période »).
- Les faits XBRL servis (`xbrl_facts.py`) viennent de `companyfacts`, qui
  **ne porte aucun fait dimensionnel** : un découpage par segment ne peut pas
  sortir du bulk déjà lu. Il faut l'instance XBRL du dépôt annuel lui-même.
- Le dépôt sait déjà lire une instance par edgartools (5.49 dans le venv),
  derrière `EDGAR_IDENTITY` (`app/services/edgar.py`).

La question n'est donc pas « la SEC a-t-elle le découpage ? » mais **« sur les
titres suivis, le dernier dépôt annuel porte-t-il un chiffre d'affaires
découpé sur un axe que l'on peut nommer sans le deviner, et sous quelle forme
le servir ? »**

## 1. Panel (13 titres)

- Les titres cotés aux US des panels précédents (`ratios-solidite.md` §1,
  `metadonnees-cotation.md`) : `EOG`, `TMDX`, `TTAM`, `RS`, `MPWR`, `KEX`,
  `ARDX`, `CRWD` (10-K attendus) ; `RIO`, `NVO` (20-F, IFRS) ; `VOXR` (40-F).
- Deux témoins au découpage connu pour être riche : `AAPL` (produits et
  zones), `XOM` (segments amont / aval / chimie).
- Écartés, avec leur raison : `AIXA.DE` et `6525.T` ne déposent pas à la SEC.

Formulaire lu : le plus récent des dépôts annuels `10-K`, `20-F`, `40-F` du
titre, amendements exclus. Le formulaire retenu est figé avec le reste.

## 2. Ce qui est figé (`docs/phase0/segments-revenus-brut.json`)

Par titre : formulaire, date de dépôt, numéro d'accès, fin d'exercice, et
**tous** les faits dont le concept est un chiffre d'affaires :

- `us-gaap` : `Revenues`, `RevenueFromContractWithCustomerExcludingAssessedTax`,
  `RevenueFromContractWithCustomerIncludingAssessedTax`, `SalesRevenueNet`,
  `RevenuesNetOfInterestExpense` ;
- `ifrs-full` : `Revenue`, `RevenueFromContractsWithCustomers`.

Chaque fait garde son concept, sa période (début, fin), sa valeur, sa devise,
et **toutes** ses dimensions (axe → membre), plus le libellé du membre quand
l'instance en donne un. Rien n'est filtré au gel : le tri se fait à l'analyse,
donc se rejoue.

## 3. Critères, fixés avant la lecture

Classement des axes (le seul « dictionnaire » de la mesure, écrit ici et pas
découvert dans les données) :

| classe | axes |
|---|---|
| `segment` | `us-gaap:StatementBusinessSegmentsAxis`, `ifrs-full:SegmentsAxis` |
| `zone` | `srt:StatementGeographicalAxis`, `ifrs-full:GeographicalAreasAxis` |
| `produit` | `srt:ProductOrServiceAxis`, `ifrs-full:ProductsAndServicesAxis` |
| `propre` | tout autre axe (axe de l'émetteur, `srt:ConsolidationItemsAxis`…) |

« Exercice courant » = la période d'environ un an (330 à 400 jours) qui finit
à la date de fin d'exercice du dépôt.

- **C1 — couverture (décide s'il y a une route).** Un titre est couvert s'il
  porte, sur l'exercice courant, au moins deux faits de chiffre d'affaires à
  **une seule** dimension sur un axe `segment` ou `zone`. **Passe à 9 titres
  sur 13 ou plus.** Sinon R35 se clôt « refusé sur mesure » : le trou n'est pas
  comblé par une source qui ne le comble pas.
- **C2 — additivité (décide si l'on montre une somme).** Pour chaque couple
  titre × axe standard couvert : la somme des membres comparée au fait
  consolidé (même concept, même période, aucune dimension). Additif si l'écart
  est ≤ 1 %. **Si moins de 80 % des couples sont additifs, la route sert les
  membres tels que publiés et ne calcule jamais de somme ni de part** ; la
  différence est servie comme un écart nommé, jamais répartie.
- **C3 — axes propres.** Nombre de titres dont le SEUL découpage de l'exercice
  courant est sur un axe `propre`. Au-dessus de 2, la route doit servir les
  axes propres avec leur nom d'axe tel quel (jamais rangés de force dans
  « segment » ou « zone ») ; sinon ils restent hors de la v1, comptés.
- **C4 — faits croisés.** Nombre de faits à deux dimensions ou plus (segment ×
  produit, par exemple). Hors v1 si aucun titre n'a son SEUL découpage là.
- **C5 — profondeur.** Nombre d'exercices découpés que porte le dernier
  dépôt (attendu : 3 pour un 10-K, 3 pour un 20-F IFRS). Si au moins 9 titres
  ont 3 exercices, un seul dépôt par titre suffit à la route.
- **C6 — taille.** Taille JSON compacte (`separators=(",", ":")`) des faits à
  une dimension sur axe standard, tous exercices, au pire titre. **Sous
  50 000 octets** : servie d'un bloc ; au-dessus, la route se pagine par
  exercice.
- **C7 — libellés.** Part des membres dont l'instance donne un libellé lisible.
  Sous 90 %, le front ne peut afficher que le nom technique du membre : à dire
  dans la PR de R35-2.
- **C8 — IFRS.** `RIO` et `NVO` lus à part : couverts ou non, et sur quel axe.
  Un 20-F IFRS non couvert ne fait pas échouer C1 à lui seul, mais il se dit.

## 4. Pourquoi la lecture n'est pas faite dans ce réveil

`www.sec.gov` refuse un client qui ne déclare pas de contact (mesuré au lot
12-0, le 2026-11-15) et le pilote n'en a pas : ni `EDGAR_IDENTITY` ni
`SEC_EDGAR_USER_AGENT` sur le poste, et la règle est de ne pas y mettre
l'adresse de Daoudi sans son accord. L'accord est demandé dans le ticket
`arbitrage` `#339`. La sonde sort en **3** sans rien écrire tant qu'aucune des
deux variables n'est posée.

Commande, sur le poste, une fois une des deux variables posée :

```
.venv/Scripts/python -m scripts.measure_segments_revenus --fetch
```

puis, sans réseau, `python -m scripts.measure_segments_revenus` relit le gel
et rend C1 à C8 dans `docs/phase0/segments-revenus.json`.

## 5. Résultats

À remplir après la lecture. Rien n'est écrit ici avant.
