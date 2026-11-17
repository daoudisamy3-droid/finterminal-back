# Phase 0 de D20 — le nombre d'actions de fin d'exercice sur le chemin Yahoo

Dette : *sous `BRK-B`, le nombre d'actions de fin d'exercice est celui de la
classe A* (trouvée le 2026-11-17 en Phase 0 de D19, `classes-tiret.md` §5 :
`shares_outstanding_diluted` 2 157 333 421 en base B, `shares_outstanding_end`
1 438 223 en base A, rapport 1 500,0 en 2025).

Protocole écrit et commité **avant** toute lecture au MCP (2026-11-17, pilote
local, réveil de 04:04 UTC). Script : `python -m scripts.measure_actions_fin_exercice`,
qui relit sans réseau les réponses MCP figées dans
`docs/phase0/actions-fin-exercice-brut.json`.

**Lu avant ce commit, et dit ici** : le code (§0) et le seul chiffre déjà
publié par D19-0 (BRK-B ci-dessus). Aucun appel MCP n'a été fait.

## 0. Qui lit `shares_outstanding_end` sur le chemin Yahoo — relevé dans le code

Une cotation à tiret (`BRK-B`) n'est pas `is_us_ticker` (`^[A-Z]{1,5}$`, inchangé
par D19-1) : `/fundamentals/long` et `/quality` la servent par les états
normalisés de Yahoo (`yf_fundamentals.YF_LINES["shares_outstanding_end"]` =
« Ordinary Shares Number », bilan), `form` et `filed` à `null`.

| lecteur | ce qu'il fait du nombre | atteint par `BRK-B` ? |
|---|---|---|
| `/fundamentals/long` (payload brut, MCP `ticker_fundamentals_long`) | le sert tel quel | **oui** |
| front, Fondamentaux › historique long (`longHistoryLabels.js` : « Actions en circulation (fin d'exercice) ») | l'affiche à côté de la moyenne diluée | **oui** |
| `quality_scores` Piotroski « n'a pas émis d'actions » (l. 708-713) | compare `end[t]` à `end[t-1]` — un rapport dans la MÊME base | oui, sans défaut si la base ne change pas d'une année à l'autre |
| `quality_scores.market_value_of_equity` (Altman Z, l. 829) | cours × actions | non : `form` ∉ `DOMESTIC_ANNUAL_FORMS`, et le chemin Yahoo ne charge aucun cours (`market_block_without_sec`) |
| `relative_valuation.capitalisation`, `dcf` (l. 687), `/shareholder-returns`, `/valuation-bands`, `/relative-valuation`, `/dcf`, `/cost-of-capital` | cours × actions, ou valeur ÷ actions | non : `_require_us_coverage` (404) et `form` exigé `10-K` |
| `discovery_metrics` (capitalisation de la découverte) | cours × actions | non : forme stricte, écartée exprès par D19 |
| `relative_value` (cadres SEC), `cvm_facts` (Brésil) | — | non : autres sources |

**Conclusion du relevé : aucun produit calculé ne multiplie aujourd'hui ce
nombre par un cours de `BRK-B`.** Le défaut est le CHIFFRE SERVI lui-même, lu
par Daoudi dans le tableau et par un modèle au MCP — qui, lui, multipliera.

## 1. La question

Le rapport `R = shares_outstanding_diluted / shares_outstanding_end` du même
exercice, dans le même payload Yahoo, vaut ~1 quand les deux nombres parlent de
la même action (l'écart est celui des rachats, des émissions et de la dilution
de l'exercice). Il vaut ~1 500 sous `BRK-B`. **La mesure dit si un écart de
base se SÉPARE des écarts ordinaires**, assez nettement pour qu'une règle sans
liste de symboles retire le point fautif.

## 2. Panel et lecture au MCP

`ticker_fundamentals_long(symbol)` sur chacun des symboles ci-dessous (par
`tickers_batch` à 2, son plafond, ou un à un). On garde par symbole :
`http_status`, `source`, `data.taxonomy`, et par exercice `year`, `end`, la
valeur de `shares_outstanding_end`, `shares_outstanding_diluted`,
`shares_outstanding_basic`, `eps_diluted`, `net_income`.

- **A — les 30 classes à tiret de la table SEC** (panel de D19-0, §1) :
  `AGM-A AKO-A AKO-B AXIA-P BF-A BF-B BH-A BIO-B BRK-A BRK-B CIG-C CRD-A CRD-B
  DCOM-P ETI-P GEF-B GTN-A HEI-A HVT-A LEN-B MKC-V MOG-A MOG-B PBR-A PHXE-P
  TAP-A TFIN-P TY-P UHAL-B WSO-B`.
- **B — témoins hors US sans classe** (chemin Yahoo ordinaire) :
  `ASML.AS 7203.T RIO.L AIXA.DE SAP.DE NESN.SW TSCO.L 6525.T VALE3.SA`.
- **C — classes hors US** (même chemin, classes à droits économiques égaux) :
  `NOVO-B.CO ERIC-B.ST VOLV-B.ST`.

En plus, pour `BRK-B` seulement : rien d'autre. Le relevé du §0 tient lieu de
mesure des produits calculés ; aucun `ticker_quality` (169 Ko au pire cas).

## 3. Critères, fixés avant la lecture

Un point compte si les deux nombres du même exercice sont servis et > 0.

- **C1 — bande des témoins.** Sur B, `min` et `max` de `R`. Attendu : dans
  `[0,5 ; 2]`.
- **C2 — classes hors US.** Sur C, symboles dont un `R` sort de `[0,5 ; 2]`.
- **C3 — classes US.** Sur A, symboles dont un `R` sort de `[0,5 ; 2]`, avec
  leurs rapports.
- **C4 — l'écart est-il un fossé ?** Tous panels confondus, nombre de points
  avec `R` dans `]2 ; 10[` ou `]0,1 ; 0,5[` (la zone grise).
- **C5 — quelle base a raison ?** Pour chaque symbole hors bande, rapport
  `net_income / eps_diluted` sur `shares_outstanding_diluted` (≈ 1 si la
  moyenne diluée est dans la base de la cotation, comme le BPA servi).

## 4. Ce que la mesure décidera, écrit d'avance

- **Si C1 tient (témoins dans `[0,5 ; 2]`) ET C4 vaut 0** : D20-1 retire du
  payload Yahoo de `/fundamentals/long` chaque point de
  `shares_outstanding_end` dont `R` sort de `[0,5 ; 2]`, et le NOMME dans
  `coverage` (valeur servie par Yahoo, moyenne diluée, rapport) — comme D12 le
  fait du BPA en cents. **Jamais redressé** : le rapport de conversion entre
  classes n'est servi par aucune source lue ici, diviser par 1 500 serait
  fabriquer. Un exercice sans moyenne diluée est listé non contrôlé. Le prix
  nommé : le critère Piotroski « n'a pas émis d'actions » perd ces exercices.
  Règle sans liste de symboles, appliquée à toute cotation du chemin Yahoo.
- **Si C4 > 0** : les points de la zone grise sont nommés un à un (fusion,
  émission massive, autre) avant toute règle ; D20-1 n'est ouverte qu'avec une
  borne qui les laisse servis, ou passe en `BLOQUÉ` avec la question.
- **Si C1 ne tient pas** : aucune règle par rapport ; D20-1 se borne à nommer
  le défaut dans la description de l'outil, et la ligne reste ouverte.
- Le chemin SEC (companyfacts, classes dimensionnées) n'est **pas** mesuré
  ici : `BRK-B` n'y passe pas, et une classe sans tiret (`GOOGL`) est une autre
  question.
