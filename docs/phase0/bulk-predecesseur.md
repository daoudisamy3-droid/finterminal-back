# Phase 0 — D28 : le cas C du bulk relu sur l'entité qui dépose

Mesuré le 2026-11-25 sur l'archive `companyfacts.zip` du 2026-11-23
(1 428 910 853 octets), rejouable :

    python -m scripts.measure_bulk_predecesseur --archive mesures/companyfacts.zip

Résultats figés : `docs/phase0/bulk-predecesseur.json`.

## Le défaut

MCP `screener(sector="Energy", market_cap="Mega Cap")`, 2026-11-25 : `XOM`
sert ses neuf ratios `null`, `fiscal_year` `null` ; `CVX`, sur la même
requête, sert un ROE de 6,60 % pour l'exercice 2025. `company_tickers.json`
désigne la holding 0002115436, qui ne dépose que des 10-Q ;
`scripts/refresh_bulk_facts.py` écrivait une ligne vide et la comptait en
`sans_fait_exploitable`. `/fundamentals/long` résout ce cas depuis
`docs/cik-entite-vide.md` ; l'ingestion du bulk ne le faisait pas.

## La règle, fixée avant la lecture (commit `97cb50a`)

Pas de règle neuve : celle de `app/services/cik_resolution.py`, rejouée sur
l'archive. Ticker EXACT attaché par `efts.sec.gov` à un autre CIK déposant un
10-K / 20-F / 40-F ; zéro contradiction sur les faits communs et au moins dix
montants > 1 M$ concordants ; au moins une série annuelle ; un seul candidat
retenu. Le périmètre mesuré est la table `company_tickers.json` entière (le
périmètre de l'ingestion, l'univers US vivant, n'est lisible qu'en base).

## Résultats

10 400 tickers dans la table du 2026-11-25 :

| cas | tickers |
|---|---|
| au moins une série annuelle | 8 048 |
| CIK absent de l'archive | 1 284 |
| B — aucune taxonomie exploitable | 122 |
| **C — une taxonomie, aucune série annuelle** | **946** |
| illisibles | 0 |

Le cas C a presque doublé depuis le 2026-09-19 (534) : il suit les
réorganisations de holdings, comme la Phase 0 de `cik-entite-vide` l'annonçait.

Décision de la règle sur les 946 :

| décision | tickers |
|---|---|
| aucun autre CIK attaché au ticker par l'index | 913 |
| candidat refusé (contradiction ou moins de dix montants) | 30 |
| **substitué** | **3** |
| ambigu (deux candidats retenus) | 0 |

Les trois substitués, chacun avec ses ratios une fois calculés :

| ticker | CIK de la table | CIK qui dépose | faits communs | contredits | montants > 1 M$ concordants | exercice | ROE |
|---|---|---|---|---|---|---|---|
| `XOM` | 2115436 ExxonMobil Holdings | 34088 Exxon Mobil Corp | 230 | 0 | 188 | 2025 | 11,12 % |
| `DMRC` | 2119322 Digimarc | 1438231 Digimarc | 253 | 0 | 130 | 2025 | −80,31 % |
| `XPRO` | 2126198 Expro Ltd | 1575828 Expro Group Holdings N.V. | 276 | 0 | 217 | 2025 | 3,37 % |

Les refus les plus proches de passer, pour la marge : `CLBK` (538 communs,
**50 contredits**), `PCG-P*` (198 communs, **1** contredit — six
préférentielles de PG&E), `NAVI` / `JSM` (169, **4**). Aucun ne passe à
« zéro contradiction » : la règle n'a pas de seuil à régler.

**`CLBK` sort de la liste du 2026-09-19** (344 communs, 0 contredit alors) :
la table pointe aujourd'hui une nouvelle holding, 2115119, dont 50 faits
contredisent ceux de 1723596. Le refus est la règle appliquée, pas un défaut
de la mesure ; `/fundamentals/long` refusera de même dès que son cache
expirera sur le nouveau CIK. Non creusé ici.

## Coût

Lecture de l'archive : 569 s sur le poste. Index full-text : 946 appels en
683 s, zéro erreur à la seconde passe (au premier passage du protocole, un
ticker, SPME, avait échoué trois fois puis répondu 200 une minute après :
d'où la seconde passe, dans la sonde comme dans l'ingestion). L'ingestion ne
relit que le cas C de son propre périmètre (univers US vivant), donc moins de
946 appels : quelques minutes de plus sur un job trimestriel d'environ 20 min.

## Ce que ça décide

- `scripts/refresh_bulk_facts.py` applique la règle au cas C : trois lignes
  de `financial_metrics` sur la table entière passent de neuf ratios `null` à
  des ratios calculés.
- **La ligne garde le CIK de la table** : `refresh_discovery_metrics` joint
  ses quatre étapes sur `financial_metrics.cik`, et deux d'entre elles lisent
  à raison la holding (actions de la page de garde, achats d'initiés).
  Conséquence nommée : Piotroski, Altman et le SIC de `XOM` restent `null`
  (lus sous la holding) — hors de cette étape.
