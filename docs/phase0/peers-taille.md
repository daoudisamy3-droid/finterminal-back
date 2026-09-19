# Phase 0 — sélection des pairs par taille : ce qui a été mesuré

Mesures du **2026-09-19**, sur la base de production en LECTURE seule
(`discovery_metrics` + `universe`) et sur les chemins réels d'`EDGARService` /
`YFinanceService` pour les multiples. Décision : `docs/peers-taille.md`.

Quatre mesures, chacune rejouable en quelques minutes et décrite ici avec sa
méthode : couverture de la capitalisation sur les candidats (§2), effet des
bandes de taille (§3.1), prime avant/après sur le chemin réel (§3.2), coût SQL
du classement (§4). Les scripts sont ad hoc et **non versionnés** — ce qui doit
survivre, ce sont les nombres et la méthode, pas l'outil jetable qui les a
produits.

---

## 1. Le défaut, reproduit

`GET /api/v1/ticker/AAPL/peers` en production, dix lignes **par ordre
alphabétique** derrière la catégorie textuelle `universe.market_cap` :

| pair | catégorie | `market_cap_usd` | rapport à AAPL |
|---|---|---:|---:|
| AMOT | Small Cap | `null` | — |
| APH | Large Cap | 191,24 Md$ | 0,039 |
| ARW | Mid Cap | 11,16 Md$ | 0,0023 |
| **ATER** | Nano Cap | **12,6 M$** | **2,6e-06** |
| AVT | Mid Cap | 7,89 Md$ | 0,0016 |
| **BCHT** | Micro Cap | **46,3 M$** | **9,4e-06** |
| BELFA | Mid Cap | `null` | — |
| BHE | Mid Cap | 2,71 Md$ | 0,00055 |
| BKSY | Small Cap | 0,89 Md$ | 0,00018 |
| BNC | Micro Cap | 0,25 Md$ | 5,0e-05 |

AAPL vaut **4 905,54 Md$**. Aucune des dix lignes n'atteint le vingtième de sa
taille ; deux sont à cinq ordres de grandeur. `market_cap_usd` sortait `null`
sur toutes parce que `/peers` ne joignait pas `discovery_metrics`.

## 2. Couverture de `DiscoveryMetrics.market_cap` — la première question à trancher

Si les candidats sans montant étaient la majorité, classer par taille ne serait
pas un tri mais un **biais** : on écarterait surtout les émetteurs dont on ignore
la taille.

**Global** : `discovery_metrics` porte **6 989 lignes**, dont **3 434 avec un
montant** (49,1 %). Les 3 555 autres sont nommées par `market_cap_status` :

| `market_cap_status` | lignes |
|---|---:|
| `computed` | 3 434 |
| `share_count_unavailable` | 1 529 |
| `secondary_ticker_of_the_same_cik` | 1 021 |
| `share_basis_unverified` | 783 |
| `non_common_share_ticker` | 218 |
| `price_unavailable` | 4 |

**Sur les CANDIDATS, ce qui est la seule mesure qui compte** — 3 293 sujets
(univers vivant coté aux US, capitalisation connue, au moins un candidat) :

| couverture des candidats | valeur |
|---|---:|
| moyenne | **65,6 %** |
| médiane | **71,7 %** |
| p10 | 45,2 % |
| p90 | 81,2 % |
| sujets sous 50 % de couverture | **11,2 %** |

Panel de 14 émetteurs de secteurs différents :

| sujet | industrie | candidats | avec montant | % | capitalisation |
|---|---|---:|---:|---:|---:|
| AAPL | Electronic Equipment | 109 | 69 | 63,3 | 4 905,54 Md$ |
| MSFT | Software | 351 | 187 | 53,3 | 3 666,59 Md$ |
| EOG | Oil, Gas & Consumable Fuels | 132 | 79 | 59,8 | 75,65 Md$ |
| **RIO** | Metals & Mining | **5** | **0** | **0,0** | **`null`** (`share_basis_unverified`) |
| JPM | Banks | 340 | 251 | 73,8 | 929,49 Md$ |
| PLD | Equity REITs | 229 | 163 | 71,2 | 125,72 Md$ |
| O | Equity REITs | 229 | 163 | 71,2 | 53,61 Md$ |
| BCHT | Electronic Equipment | 109 | 69 | 63,3 | 46,3 M$ |
| ATER | Electronic Equipment | 109 | 69 | 63,3 | 12,6 M$ |
| KO | Beverages | 23 | 14 | 60,9 | 379,70 Md$ |
| LLY | Pharmaceuticals | 48 | 37 | 77,1 | 1 085,32 Md$ |
| NEE | Electric Utilities | 60 | 30 | 50,0 | 167,81 Md$ |
| UNP | Road & Rail | 9 | 8 | 88,9 | 165,97 Md$ |
| VZ | Diversified Telecom | 135 | 61 | 45,2 | 199,80 Md$ |

**Conclusion 1 :** la couverture est majoritaire partout sauf sur un cas de
forme, donc classer par taille n'écarte pas « surtout les inconnus ». **Mais
`RIO` montre le cas limite qui décide de la règle de repli** : ni le sujet ni
aucun de ses cinq candidats n'a de montant. Un classement par taille y
écarterait tout le monde, donc il ne doit pas s'appliquer — et le payload doit le
dire.

**Ce que l'ordre alphabétique servait réellement**, sur les 3 293 sujets :

| au moins un pair servi… | part des sujets |
|---|---:|
| au-delà d'un facteur 10 | **37,1 %** |
| au-delà d'un facteur 100 | **16,8 %** |
| au-delà d'un facteur 1 000 | **7,5 %** |

## 3. Classement par proximité, ou borne ? Les deux mesurés

### 3.1 Combien de candidats une bande garde-t-elle ? (3 293 sujets)

| bande | ≥ 3 candidats | ≥ 10 candidats | aucun | médiane du compte |
|---|---:|---:|---:|---:|
| ×3 | 88,2 % | 69,3 % | 5,2 % | 18 |
| **×10** | **93,1 %** | **83,0 %** | **3,5 %** | **36** |
| ×30 | 94,5 % | 88,0 % | 2,6 % | 49 |
| ×100 | 95,1 % | 90,4 % | 2,2 % | 58 |

Les 226 sujets (**6,9 %**) sous trois candidats en bande ×10 ont une
capitalisation médiane de **168 M$** : ce ne sont pas seulement des mega-caps,
c'est aussi le bas de l'univers dans des industries fines. Les plus gros
d'entre eux : AAPL (0 en bande, 5 à ×100), MSFT (1), AMZN (0), TSLA (0),
WMT (2), LIN (0), CP (0), IBM (1), ETN (1), SLB (2).

### 3.2 Ce que chaque variante change sur la PRIME (chemin réel, EDGAR + yfinance)

Trois listes comparées à multiples identiques : **actuelle** (10 premiers par
ordre alphabétique), **taille** (10 plus proches par rapport de capitalisations),
**bande ×10** (les seuls candidats à un ordre de grandeur, 10 au plus).

| sujet | multiple | actuelle | taille (10 plus proches) | bande ×10 |
|---|---|---:|---:|---:|
| AAPL | P/E | +29,4 % (n=4) | −5,2 % (n=10) | `null` (0 en bande) |
| AAPL | P/FCF | `null` (n=2) | +83,0 % (n=7) | `null` |
| **AAPL** | **P/B** | **+3 769,7 %** (n=7) | **+702,9 %** (n=10) | `null` |
| AAPL | EV/EBITDA | +94,3 % (n=4) | +78,9 % (n=6) | `null` |
| EOG | P/E | +6,3 % (n=8) | −32,4 % (n=9) | −32,4 % (n=9) |
| EOG | EV/EBITDA | +36,6 % (n=4) | −46,4 % (n=5) | −46,4 % (n=5) |
| JPM | P/E | +18,7 % (n=7) | +25,8 % (n=10) | +25,2 % (n=5) |
| JPM | P/B | +76,6 % (n=7) | +99,3 % (n=10) | +76,5 % (n=5) |
| PLD | P/E | +22,0 % (n=9) | −48,4 % (n=8) | −48,4 % (n=8) |
| PLD | EV/EBITDA | `null` (n=2) | +7,2 % (n=3) | +7,2 % (n=3) |
| **KO** | **P/B** | **+154,1 %** (n=7) | **+272,1 %** (n=10) | **+35,5 %** (n=3) |
| KO | P/FCF | +222,9 % (n=5) | +209,5 % (n=7) | +157,1 % (n=3) |
| KO | EV/EBITDA | `null` (n=2) | +91,7 % (n=3) | `null` (n=1) |

**Conclusion 2 :** le classement seul ne suffit pas. Sur KO, l'industrie
« Beverages » n'a que 14 candidats avec un montant et **3** à un ordre de
grandeur : les « dix plus proches » comprennent encore `WVVI` (10,7 M$),
`BLNE` (33,6 M$) et `SRXH` (33,8 M$), et la médiane de P/B part à **+272,1 %**,
soit **plus loin** que le défaut initial. La bande la ramène à **+35,5 %** sur
PEP, MNST et KDP. **Le classement ORDONNE, la borne FILTRE**, et il faut les
deux.

**Conclusion 3 :** une bande ×10 seule vide la liste d'AAPL (et de 3,5 % des
sujets). C'est le compromis qu'il fallait trancher, et les deux termes sont
mesurés : 10 pairs dont 6 au-delà du facteur 100, ou **aucun pair et la raison**.
Les listes servies aux pairs de taille d'AAPL (`SNDK`, `APH`, `GLW`, `COHR`,
`KEYS`, `JBL`, `TDY`, `FTV`, `TRMB`, `TTMI`) sont toutes des Large Cap, donc
lisibles — mais leur médiane reste celle d'émetteurs 19 à 400 fois plus petits,
et c'est précisément ce que `/relative-valuation` transformerait en « prime ».

## 4. Coût SQL du classement

Le classement interdit le `LIMIT 10` en SQL : les dix plus proches ne sont pas
les dix premiers. Le pool entier est donc rapporté (médiane 105 candidats, p99 et
maximum **1 006** — « Diversified Financial Services »). Mesuré, médiane de cinq
appels sur la base de production :

| sujet | candidats | `LIMIT 10` (avant) | pool complet + jointure (après) |
|---|---:|---:|---:|
| PANW | 1 006 | 30,9 ms | **85,8 ms** |
| JPM | 340 | 33,4 ms | 55,5 ms |
| EOG | 132 | 25,7 ms | 33,7 ms |
| AAPL | 109 | 24,6 ms | 31,2 ms |

+55 ms sur le pire cas du dépôt, pour un front dont le plafond est 20 s. Le
`row_number()` scannait déjà toute la partition : seul le transfert grossit.

## 5. Ce qui n'a PAS été mesuré, et reste ouvert

- **La comparabilité par MODÈLE ÉCONOMIQUE.** L'industrie FinanceDatabase est le
  seul axe disponible et elle mêle des métiers : les dix pairs de taille d'EOG
  (E&P) sont majoritairement des **midstream** (`KMI`, `EPD`, `WMB`, `TRGP`,
  `OKE`), dont les multiples sont structurellement plus élevés — d'où un P/E qui
  passe de +6,3 % à −32,4 %. Aucun des deux chiffres n'est faux ; ils comparent
  deux choses. Couper par code SIC (`discovery_metrics.sic`) demanderait de
  mesurer d'abord combien de pairs ça retire.
- **La fraîcheur du montant.** `market_snapshot_date` date l'étape `market` de
  `refresh_discovery_metrics` ; un cours de la semaine dernière déplace un
  rapport de quelques pour cent, sans effet sur une bande d'un ordre de
  grandeur. Non instrumenté ici.
- **Les sujets hors US.** La bande s'applique dès que le montant existe, mais
  `discovery_metrics` ne couvre que le périmètre US : un sujet coté à XETR
  retombe sur l'ordre historique, nommé.
