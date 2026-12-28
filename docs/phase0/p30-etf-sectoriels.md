# P30 étape 1 — ETF sectoriels Monde et Europe : mesures du 2026-12-28

Décision : `docs/performances-sectorielles.md` (section P30). Code :
`app/services/sector_markets.py`. Fixtures : `tests/fixtures/p30_sectors/`.

## Comment c'est mesuré

- **Monde** : profils (`/ticker/{s}/profile`) et historiques mensuels `max`
  (`/ticker/{s}/ohlcv`) relevés sur la production le 2026-12-28 (dossier
  d'audit `p30/mesures-etf/`, hors dépôt).
- **Europe** : `yfinance.Ticker(s).info`, 19 appels SÉQUENTIELS depuis le poste
  le 2026-12-28 (1,5 s entre deux).
- **Fiche émetteur** : justETF, lu le 2026-12-28 pour les dix ETF Monde et EXV1
  (indice suivi, politique de distribution, date de lancement).
- **Profondeur réelle** : route `/markets/sector-performance/{s}` montée en
  process sur le vrai service Yahoo — XDWT.DE sert **2 714 séances depuis le
  2016-04-18**, EXV1.DE **4 818 séances depuis le 2008-01-02**.
- **Performances** : la route `?market=world|europe` montée en process le
  2026-12-28 à 15:12 UTC : 10/10 et 19/19 servis, D = 2026-12-23 pour les 29
  (Xetra fermé les 24, 25 et 26/12 ; le 28 en séance, bougie écartée).

Appels Yahoo depuis le poste ce jour-là : 19 (fiches Europe) + 23 (capture US
avant modification) + 31 (captures Monde, Europe, deux détails) = 73.

## Trois pièges trouvés

1. **`fundInceptionDate` de Yahoo est faux sur 4 lignes sur 29** : XDWT.DE
   (2026-09-14), XDWI.DE et XDWU.DE (2026-06-18), EXV1.DE (2026-10-14) — tous
   POSTÉRIEURS à la première séance cotée. La date servie est celle de justETF
   quand elle a été lue (`inception_source: "justetf"`), sinon celle de Yahoo
   (`"yahoo"`, plausible : antérieure à la première séance).
2. **Yahoo ne sert rien avant le 2008-01-02 en Europe**, pour des fonds lancés
   en 2001-2002 (`firstTradeDateMilliseconds` = 1199260800000 sur les 19).
   `history_start_served` est donc la première séance SERVIE, pas le lancement.
   XDWF.DE : lancé le 2016-03-04, servi à partir du 2017-04-19 seulement.
3. **Trois ETF Europe suivent des indices HISTORIQUES.** À la réforme ICB
   appliquée par STOXX le 21/09/2020, Oil & Gas est devenu Energy, Food &
   Beverage est devenu Food, Beverage and Tobacco, Personal & Household Goods
   est devenu Consumer Products and Services, et Personal Care, Drug and Grocery
   Stores a été créé. STOXX a conservé les anciens indices (« legacy »),
   recomposés depuis (annonce Qontigo/Eurex). EXH1, EXH3 et EXH7 en portent
   encore le nom : ils sont servis sous ce nom, sans code ICB, et les quatre
   supersecteurs sans ETF exact sont dans `absent`.

## Monde — Xtrackers MSCI World, GICS, Xetra, EUR, capitalisants (1C)

| Secteur GICS | Symbole | Indice (justETF) | Lancement (justETF) | 1re séance servie | Yahoo `fundInceptionDate` |
|---|---|---|---|---|---|
| Matériaux | XDWM.DE | MSCI World Materials | 2016-03-16 | 2016-04-18 | 2016-03-16 |
| Services de communication | XWTS.DE | MSCI World Communication Services 20/35 Custom | 2016-03-16 | 2016-04-18 | 2016-03-16 |
| Énergie | XDW0.DE | MSCI World Energy | 2016-03-09 | 2016-04-18 | 2016-03-09 |
| Finance | XDWF.DE | MSCI World Financials | 2016-03-04 | 2017-04-19 | 2016-03-04 |
| Industrie | XDWI.DE | MSCI World Industrials | 2016-03-14 | 2016-04-18 | **2026-06-18** |
| Technologies de l'information | XDWT.DE | MSCI World Information Technology 20/35 Custom | 2016-03-09 | 2016-04-18 | **2026-09-14** |
| Consommation de base | XDWS.DE | MSCI World Consumer Staples | 2016-03-09 | 2016-04-18 | 2016-03-09 |
| Services aux collectivités | XDWU.DE | MSCI World Utilities | 2016-03-16 | 2016-04-18 | **2026-06-18** |
| Santé | XDWH.DE | MSCI World Health Care | 2016-03-04 | 2016-04-18 | 2016-03-04 |
| Consommation discrétionnaire | XDWC.DE | MSCI World Consumer Discretionary | 2016-03-14 | 2016-04-18 | 2016-03-14 |
| **Immobilier** | — | **ABSENT** | | | |

Capitalisants : nom en « 1C », 0 mois avec dividende sur 117 à 129 mois servis,
`yield` 0. La devise de cotation est l'EUR ; la devise du fonds est l'USD
(justETF) : la performance servie inclut le change.

Immobilier absent : IWDP.L (iShares Developed Markets Property Yield) suit le
FTSE EPRA Nareit Developed Dividend+, distribue (52 mois avec dividende) et
cote en GBp à Londres — autre indice, autre place, autre devise. Écarté.

Les ZPD*.DE (SPDR S&P U.S. Select Sector UCITS) mesurés le même jour sont des
secteurs AMÉRICAINS cotés à Xetra, pas Monde : écartés de ce panneau.

## Europe — iShares STOXX Europe 600 (DE), ICB, Xetra, EUR, distribuants

| Supersecteur ICB | Code | Symbole | Indice suivi | Lancement | Source | `yield` |
|---|---|---|---|---|---|---|
| Technologie | 1010 | EXV3.DE | STOXX Europe 600 Technology | 2001-04-25 | Yahoo | 0,54 % |
| Télécommunications | 1510 | EXV2.DE | STOXX Europe 600 Telecommunications | 2001-04-25 | Yahoo | 2,33 % |
| Santé | 2010 | EXV4.DE | STOXX Europe 600 Health Care | 2001-04-25 | Yahoo | 1,46 % |
| Banques | 3010 | EXV1.DE | STOXX Europe 600 Banks | 2001-04-25 | justETF | 3,98 % |
| Services financiers | 3020 | EXH2.DE | STOXX Europe 600 Financial Services | 2002-07-08 | Yahoo | 1,94 % |
| Assurance | 3030 | EXH5.DE | STOXX Europe 600 Insurance | 2002-07-08 | Yahoo | 3,21 % |
| Immobilier | 3510 | EXI5.DE | STOXX Europe 600 Real Estate | 2006-09-19 | Yahoo | 2,62 % |
| Automobiles et équipementiers | 4010 | EXV5.DE | STOXX Europe 600 Automobiles & Parts | 2002-07-08 | Yahoo | 3,79 % |
| Médias | 4030 | EXH6.DE | STOXX Europe 600 Media | 2002-07-08 | Yahoo | 4,62 % |
| Distribution | 4040 | EXH8.DE | STOXX Europe 600 Retail | 2002-07-08 | Yahoo | 2,15 % |
| Voyages et loisirs | 4050 | EXV9.DE | STOXX Europe 600 Travel & Leisure | 2002-07-08 | Yahoo | 1,51 % |
| Construction et matériaux | 5010 | EXV8.DE | STOXX Europe 600 Construction & Materials | 2002-07-08 | Yahoo | 1,95 % |
| Biens et services industriels | 5020 | EXH4.DE | STOXX Europe 600 Industrial Goods & Services | 2002-07-08 | Yahoo | 1,27 % |
| Ressources de base | 5510 | EXV6.DE | STOXX Europe 600 Basic Resources | 2002-07-08 | Yahoo | 2,71 % |
| Chimie | 5520 | EXV7.DE | STOXX Europe 600 Chemicals | 2002-07-08 | Yahoo | 2,37 % |
| Services aux collectivités | 6510 | EXH9.DE | STOXX Europe 600 Utilities | 2002-07-08 | Yahoo | 2,81 % |
| *Pétrole et gaz (indice historique)* | — | EXH1.DE | STOXX Europe 600 Oil & Gas (legacy) | 2002-07-08 | Yahoo | 2,88 % |
| *Alimentation et boissons (indice historique)* | — | EXH3.DE | STOXX Europe 600 Food & Beverage (legacy) | 2002-07-08 | Yahoo | 2,12 % |
| *Biens personnels et ménagers (indice historique)* | — | EXH7.DE | STOXX Europe 600 Personal & Household Goods (legacy) | 2002-07-08 | Yahoo | 2,57 % |
| **Énergie** | 6010 | — | **ABSENT** (EXH1 suit l'indice historique) | | | |
| **Alimentation, boissons et tabac** | 4510 | — | **ABSENT** (EXH3 suit l'indice historique) | | | |
| **Produits et services de consommation** | 4020 | — | **ABSENT** (EXH7 suit l'indice historique) | | | |
| **Soins personnels, pharmacies et épiceries** | 4520 | — | **ABSENT** (aucun ETF) | | | |

Distribuants : `yield` et `dividendYield` non nuls sur les 19, nom « (Dist) »
ou « dis » sur trois, EXV1 confirmé distribuant trimestriel sur justETF, EXI5 :
54 mois avec dividende sur 228 servis. Première séance servie : 2008-01-02 pour
les 19. L'indice suivi est lu dans le NOM du fonds (vérifié sur justETF pour
EXV1 seulement).

## Trois performances réelles (D = 2026-12-23, ratio)

| Symbole | Séance | Semaine | Mois | Un an |
|---|---|---|---|---|
| XDWT.DE | 0,009941 | 0,075929 | 0,024966 | 0,194976 |
| EXV1.DE | 0,010731 | 0,062914 | −0,015419 | 0,120544 |
| XLK (US, D = 2026-12-24) | 0,004496 | 0,014112 | 0,068275 | 0,1512 |

## Ce qui n'est pas fait

- Les dates de lancement Europe autres qu'EXV1 viennent de Yahoo, non
  recoupées sur la fiche émetteur.
- Pas de test contre le hasard de la saisonnalité sur ces panneaux : la note
  servie le dit.
