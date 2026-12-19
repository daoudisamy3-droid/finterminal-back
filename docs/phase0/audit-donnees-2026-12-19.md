# Audit data et finance — synthèse du 19/12/2026
Copie auditée : back `70fc5bd`. Correspondance avec la file : lignes 1 à 10 du tableau = D223 à D232 dans l'ordre du fichier des chantiers (dividende D223, dette D224, devise D225, exercices D226 et D226-2, relance D227, PER D228, flux libre D229, depuis janvier D230, un an D231, écart D232). Les rapports détaillés restent sur le poste de Daoudi.
Les gravités ci-dessous sont celles d'APRÈS contre-vérification.

## À corriger, dans cet ordre
| # | Problème | Constats | Gravité | Preuve | Ampleur mesurée |
|---|---|---|---|---|---|
| 1 | Rendement du dividende du filtre multiplié après une division d'actions | C2 | HAUT | BKNG 7,68 % servi, 1,10 % réel | 18 payeurs sur 1 001 |
| 2 | Dette lue au mauvais poste ou comptée deux fois | C1, B4 | CRITIQUE (rare) | DPZ −0,1× EBITDA servi, 4,5× réel ; BA +15 % | 2 cas graves sur 121, ~10 au-dessus de +3 % |
| 3 | Devise du consensus fausse hors US | F1 | HAUT | VALE3.SA en BRL pour des USD ; INFY.NS l'inverse | 2 titres sur 27 |
| 4 | Exercice de 52/53 semaines perdu ; résultat net de BKNG non lu depuis 2015 | C4, V1-12 | HAUT (rare) | JNJ, SNA | 0,8 % des déposants 2025 |
| 5 | Ratios du filtre périmés : relance MANUELLE `quarterly_bulk`, à faire APRÈS 1, 2 et 4 | C5, E1, D28, D29 | HAUT | MU ROE 15,8 % servi, 61,4 % déposé | 262 cotées sur 4 218 |
| 6 | PER « courant » sur le dernier exercice clos, pas sur 12 mois | B2 | HAUT | GOOGL 25,8 contre 14,5 | 40 titres sur 103 à plus de 25 % |
| 7 | « Flux libre » de ticker_ratios différent d'exploitation − investissements | C8 | HAUT | KO 4,3 contre 14,3 Md$ | 17 titres sur 42 à plus de 25 % |
| 8 | « Depuis janvier » part de la 1re séance de l'année | D-01 | HAUT | CAC 40 −0,50 % servi, +0,06 % juste | 22 séries sur 22 |
| 9 | « 1 an » des séries hebdomadaires = 53 semaines | E2 | HAUT | bilan Fed +3,22 % servi, +2,94 % juste | 10 séries sur 10 |
| 10 | Écart achat-vente estimé = bruit sur titres liquides | A1 | HAUT | SPY 0,28 % servi, 0,00 % publié | 15 titres sur 16 |

Moyens : B1, B3/C7 (après le n° 2), B5 (pétrolières), C3, C6, D-02 (non reproduit), D-03, A2 et E7 (dormants), E3 (EIA et CAPE en panne sans alerte), F2, F3 ; les autres moyens et bas sont dans les rapports, non contre-vérifiés.

## Contrôlé et juste
Portefeuille (PRU, plus-values, effet devise, TWR, XIRR, ETF de référence), change, CA/résultats/marges annuels, risque par titre, plus de 50 valeurs macro, mécanique du DCF.

## Manques
Oubliés : F4 thèse et conditions de vente sur les vraies lignes ; F5 concurrents étrangers ; F6 multiples à deux devises ; F12 révisions pour une idée neuve ; F10 valorisation hors US.
Déjà prévus : F7 (P5, R91, R85), F8 halal relié au filtre et au suivi (lot 3, P5), F11 effet d'un achat (S15), F9 (P5), F14.

## Limites
Affichage du front non contrôlé. Panels choisis, pas tirés au hasard : les ampleurs ne valent pas pour tout l'univers.
F1 : outils rappelés par la session principale ; F2 vu sur AZN.L ; F3 relevé par un seul agent.

## Annexe — contre-vérification des comptes et de la valorisation

Relevés MCP du 2026-12-19 (cours du 18/12). Scripts : `constats/V1_scripts/`. Chemins de code relatifs à `back/`.

**Échantillons mesurés.**
- Panel : 124 grands titres américains lus dans les comptes SEC (XOM non lu), dont 121 à bilan classé. C'est un panel de grandes valeurs, pas un tirage au hasard.
- Univers : jeux « frames » de la SEC, tous déposants.
- Screener : les 1 498 premières capitalisations.

« Rejeu » = règle du code refaite sur les comptes SEC, sans relecture au MCP. Montants en M$ sauf mention.

### Verdicts

| Constat | Verdict | Gravité annoncée → corrigée | Ampleur mesurée |
|---|---|---|---|
| B1 | CONFIRMÉ | HAUT → MOYEN | titres dont les dividendes viennent de FMP : 3 refus sur 3 testés |
| B2 | CONFIRMÉ | HAUT | 40 titres sur 103 décalés de plus de 25 % |
| B3 = C7 | PARTIEL (un seul constat) | HAUT → MOYEN | 5 changements de signe sur 112 ; 7 écarts > 0,25× EBITDA |
| B4 | CONFIRMÉ, même cause que C1 | HAUT | environ 10 titres sur 121 au-dessus de +3 % |
| B5 | PARTIEL | HAUT → MOYEN, HAUT pour les pétrolières | 6 titres sur 121 très faussés, tous pétroliers |
| C1 | CONFIRMÉ | CRITIQUE (rare) | 2 cas graves sur 121 ; 3 sur 94 jugeables dans l'univers |
| C2 | CONFIRMÉ | HAUT | 18 payeurs sur 1 001 |
| C3 | CONFIRMÉ | HAUT → MOYEN | 10 titres sur 124, exercices anciens seulement |
| C4 | CONFIRMÉ | HAUT, mais rare | 0,8 % des déposants pour 2025 |
| C5 | PARTIEL, mode manuel déjà connu | HAUT | 12 titres sur 124 périmés |
| C6 | CONFIRMÉ | HAUT → MOYEN | 1 titre sur 25 sondés |
| C8 | CONFIRMÉ | HAUT | 17 titres sur 42 au-delà de 25 % |

Aucun constat n'est entièrement réfuté. Deux affirmations le sont : la date des ratios dans C5, et le « coupon ajusté » de GMEX dans C2.

### C1 et B4 — Dette : une seule cause, deux effets opposés

**Cause.** `app/services/xbrl_facts.py:262-270` place `LongTermDebt` avant `LongTermDebtAndCapitalLeaseObligations`.
- Si `LongTermDebt` est un total, la part courante est ajoutée une seconde fois (`dcf.py:601-632`) : c'est B4.
- Si `LongTermDebt` n'est qu'une ligne résiduelle, l'essentiel de la dette disparaît : c'est C1.

Pas d'explication innocente : `docs/phase0/dette-courante-preuves.md:45` écrit « LongTermDebt (total, part courante comprise) ».

**C1, preuve DPZ.** Le MCP sert une dette brute de 14,7 et une dette nette de −111, soit −0,1× l'EBITDA. Les comptes donnent 4 817 et 4 691, soit 4,5×.
- Le coût de la dette est servi à **1 328,6 %**, statut `computed`.
- Le WACC (8,99 %) dépasse le coût des fonds propres (7,79 %), ce qui est impossible avec une dette normale.
- MAR, en rejeu : dette nette 874 contre 15 846.

**Nuance sur la valeur par action.** Le DCF central de DPZ est servi à 511,60 $. Les deux erreurs jouent en sens inverse :

| Correction | Valeur | Contre le cours (368,28 $) |
|---|---|---|
| Aucune (servi) | 511,60 $ | +39 % |
| Dette seule, WACC servi gardé | 371 $ | +1 % |
| Dette et WACC (6,51 %) | 684 $ | +86 % |

La croissance implicite passe de 4,45 % à 2,87 %. On ne peut donc pas dire que le DCF surestime DPZ. L'erreur sûre est l'endettement : une société à 4,5× l'EBITDA paraît sans dette. C'est ce qui justifie CRITIQUE.

**B4, preuve BA.** Dette brute servie 62 309, déposée 54 098 (45 637 + 8 461), soit +15,2 %. Dette nette/EBITDA : 8,24× servi, 6,93× juste.

**Ampleur, panel** (23 titres sur 121 lus sur `LongTermDebt`) :
- double compte : BA +15, URI +12, CCI +11, TMO +8, GE +8, HD +6, LOW +6, T +6, UNP +5, OXY +3,5 % ;
- sous-estimation : DPZ et MAR graves, MU −37 %, VLO −13 %.

**Ampleur, univers** : 168 déposants à bilan classé exposés (B : 104 ; C : 985, non classés compris). Sur les 94 jugeables, 46 sont en double compte, dont environ 19 au-dessus de +5 %, et 3 sont servis à moins de la moitié (MAR, DPZ, PHREESIA).

**Correction.** Mettre la balise avec contrats de location avant `LongTermDebt`. À défaut, retrancher la part courante de `LongTermDebt`. Ajouter une garde sur un coût de la dette aberrant.

### B3 et C7 — Placements hors dette nette

**Faits confirmés.** Trésorerie = `CashAndCashEquivalents` seule (`xbrl_facts.py:185`). Placements courants puis non courants à la dernière clôture : AAPL 20 417 + 80 213 ; GOOGL 96 135 ; MSFT 55 908 ; META 45 719. NVDA : 39 520 de titres de dette, proche des 39 065 de B mais non identique. Les 5 536 de KO ne sont pas retrouvés en entier (3 602 sur une balise).

**Quelle convention est usuelle ?**
- Usage courant des analystes et fournisseurs : dette − (trésorerie + placements **courants**). Yahoo fait ainsi.
- Placements non courants : au cas par cas. Apple les compte dans sa propre trésorerie nette.
- La version stricte (trésorerie seule) existe aussi. Ce n'est pas une erreur de calcul.

**L'écran la nomme-t-il ?** À moitié. L'API et `docs/quality-scores.md:124,325` affichent « − trésorerie ». Rien ne dit que les placements sont exclus, ni leur montant. `ticker_ratios` (Yahoo) et `ticker_quality` n'utilisent pas la même trésorerie. L'écran du front n'a pas été ouvert.

**Ampleur.** 49 titres sur 112 ont des placements courants.
- Changement de signe : ADBE, GOOGL, META, MSFT, NKE. AAPL ne change de signe que si l'on compte aussi le non courant.
- Écart > 0,25× EBITDA : **BA 2,96**, MDT 0,77, TGT 0,56, CSCO 0,54, META 0,45, BKNG 0,33, QCOM 0,30.

**Effet.** Environ 4 % sur le DCF d'AAPL. Fort surtout pour BA : 3,96× une fois C1 et les placements corrigés.

### B2 — Multiple « courant » assis sur le dernier exercice

**Preuve.** GOOGL : P/E servi 25,84 ; sur 12 mois glissants 14,5 (résultat net 132 170 → 235 694), et `ticker_ratios` sert 14,75. Le percentile servi est 50. Comme 14,5 est sous le minimum historique (18,90), il serait de 0 : la lecture s'inverse.

**Ampleur** (103 titres) : écart absolu médian 16,8 % ; > 25 % chez 40 ; > 50 % chez 20. L'erreur va dans les deux sens : NVDA +88 %, mais PFE −48 %, T −40 %, MRK −87 %.

**Défense examinée.** Choix documenté (`docs/relative-valuation.md:264-280`) et `current.year` servi. Mais « courant » face à un cours du jour trompe, et la définition du P/E ne nomme pas l'exercice. Une partie des écarts vient d'éléments exceptionnels (GOOGL, CVS, JNJ) : le 12 mois n'est pas toujours plus représentatif.

### C8 — Deux flux libres sous le même nom

`info_amounts.py:30` relaie le `freeCashflow` de Yahoo. Sur 42 titres, le flux d'exploitation de Yahoo égale le flux déposé : seule la définition du flux libre diffère. Yahoo retient un flux après charges financières, selon sa propre formule.

**Ampleur.** Écart médian 24 % ; > 25 % chez 17 ; > 50 % chez 10 ; Yahoo plus bas 33 fois. En Md$, Yahoo / comptes : GOOGL −1,2 / 19,7 ; MSFT 3,0 / 60,0 ; KO 4,3 / 14,3 ; COST 19,7 / 9,5.

Le champ `basis: as_served_by_yahoo` dit l'origine, pas la définition.

### C2 — Rendement multiplié par la division

**Cause.** `discovery_metrics.py:593` multiplie chaque coupon par le facteur de division, alors que Yahoo livre déjà des coupons ajustés. Preuve PIPR : Yahoo 0,175 $ pour 0,70 $ déposé à la SEC.

**Preuve.** PIPR servi 11,45 %, réel 3,68 %. **BKNG servi 7,68 %, réel 1,10 %** : c'est le seul résultat du filtre « rendement ≥ 7 %, capitalisation ≥ 30 Md$ ».

**Erreur de C, sans effet sur le verdict.** GMEX : 8 618,4 = 50,4 × 171, soit deux regroupements (1:9 et 1:19) que Yahoo a déjà appliqués.

**Ampleur.** 18 payeurs sur 1 001 (1,8 %), dont KLAC 0,58 → 3,05, CTVA 1,69 → 7,63, APH 0,48 → 0,79, et DD 1,56 → 1,04 dans l'autre sens. L'erreur remonte en tête des tris par rendement. Correction : retirer le facteur.

### C5 — Screener périmé

**Confirmé.** MU est servi sur l'exercice clos en 2025 (ROE 15,8 %) à côté du cours du 18/12/2026. Les dates de jeu et de clôture sont servies. Le mode manuel est documenté.

**Réfuté : « les ratios datent du 18/08 ».** Le screener sert déjà les exercices de juillet 2026 de CSCO, INTU et PANW, déposés les 2, 9 et 10 septembre. Les ratios de ces lignes sont donc postérieurs au 18/08, ce qui colle avec la date du 18/09 lue par `health`.
- La date affichée est fausse : `app/routes/screener.py:1408-1430` lit la date d'**une ligne quelconque** (`limit(1)` sans tri). Explication probable : une ligne non réécrite en septembre.
- `health` (92 jours, seuil 120) n'est donc pas pris en défaut comme C l'écrit.

**Ampleur.** 12 titres sur 124 (10 %) ont déposé un 10-K depuis le 18/09 : AAPL, MU, AVGO, COST, ACN, AZO, QCOM, EMR, SBUX, DIS, AMAT, DE.

### C4 — Exercices de 52/53 semaines

**Cause.** `xbrl_facts.py:626` prend l'année civile de la clôture.

**Preuve.**
- SNA : exercices 2026 et 2024 servis, 2025 absent ; Piotroski sans aucun critère.
- JNJ : l'exercice clos le 2023-01-01 est écrasé par celui du 2023-12-31. La croissance « 3 ans » couvre alors 4 ans : résultat net 8,7 % contre 14,3 % ; chiffre d'affaires 6,2 % contre 5,6 %.

**Ampleur.** Clôtures du 1er au 7 janvier : 45 déposants sur 5 739 pour 2025, 36 sur 6 814 pour 2022, 87 sur 6 375 pour 2020. Panel : SNA, SWK, CDNS, DPZ, JNJ.

### B5 — Croissance calculée depuis 2020

**Preuve.** EOG : 473,22 $ servi, retrouvé à l'identique, pour un cours de 141,44 $. Autres hypothèses : 10 ans (9,96 %) 305 $ ; depuis 2019 (4,5 %) 195 $ ; croissance décroissante 285 $ ; base 2021 202 $.

**Ampleur.** Croissance 5 ans > 10 % avec 3 ans < 3 % : 6 titres sur 121, tous pétroliers (COP, CVX, EOG, MPC, PSX, VLO). Plus largement, 23 titres voient une croissance > 15 % prolongée dix ans.

**Défense retenue en partie.** Règle documentée (`docs/reverse-dcf-wacc.md:293-315`), affichée, avec trois scénarios et le conseil de lire d'abord le DCF inversé (4,44 % pour EOG). Mais même le scénario bas donne +129 %. L'effet 2020 disparaîtra avec l'exercice 2026 ; la croissance constante sur dix ans restera.

### B1 — Modèle de dividendes

**Cause.** FMP ne livre que 5 lignes, et `equity_models.py:177` compte les versements sur deux ans puis divise par 2. Un payeur trimestriel devient semestriel.

**Preuve.** KO, CVX et CSCO : fréquence 2, écart de −50 à −52 %, modèle refusé. HD et O (Yahoo, historique complet) sont calculés. JPM, MSFT et XOM n'ont aussi que 5 lignes : même panne attendue, non relue.

**Gravité.** Le contrôle joue son rôle : aucune valeur fausse n'est servie. Le motif est trompeur, et la fréquence et le dividende régulier affichés sont faux de moitié. Le rendement 12 mois est juste.

### C3 — Division lue comme dilution

**Cause.** `relative_valuation.py:643-650, 682` compare deux exercices sans ramener à la même base.

**Preuve.** NVDA 2023 : +889 %, −1,1 % à base égale. ORLY 2023 : +1 308 %, −6,1 % à base égale.

**Ampleur.** 10 titres sur 124 faussés par une division depuis 2020 (AMZN, AVGO, KLAC, LRCX, NOW, NVDA, ORLY, PANW, TSLA, WMT). D'autres ruptures sont de vraies entrées en bourse (ABNB, CRWD). Les exercices récents sont justes (NVDA 2026 −1,17 %, ORLY 2025 −2,80 %), car les comptes retraitent trois ans. Valeur absurde, donc visible.

### C6 — BRK-B

**Preuve.** P/B servi 0,001 et valeur d'entreprise de −243,6 Md$, sans retrait ni motif. Valeurs justes : P/B 1,61 et environ 978 Md$.

**Ampleur.** Seul cas absurde sur 25 titres sondés. Une garde doit rester large : FOXA 0,77, CWEN 1,28 et GEF-B 1,41 ont des écarts bien moindres.

### Trouvailles nouvelles

1. **BKNG n'a plus de résultat net depuis 2015 — HAUT.** `xbrl_facts.py:169-172` ne lit que `NetIncomeLoss` et `ProfitLoss`. BKNG dépose le sien sous `NetIncomeLossAvailableToCommonStockholdersBasic` (5 404 pour 2025). Effets lus au MCP : P/E absent, et ligne du screener restée sur **l'exercice 2015** à côté du cours de 2026. Seul cas du panel (1 sur 124) ; univers non mesuré.
2. **Coût de la dette sans plafond — MOYEN.** 1 328,6 % servi comme calculé (DPZ).
3. **Date des ratios du screener — MOYEN.** Voir C5.
4. **Scissions codées comme divisions — inclus dans C2.** CTVA, DD, FDX, HON et IP : le facteur y est encore moins justifié.

### Causes communes et ordre de correction

1. **C2** : une ligne, indépendant, repris par la tâche quotidienne de marché.
2. **C1 + B4** : une seule correction. Elle change dette nette, ROIC, WACC et DCF.
3. **B3 / C7** ensuite : second champ nommé « avec placements courants ». Avant C1, il rendrait DPZ encore plus « riche ». Sur BA : 8,24 → 6,93 → 3,96×.
4. **C4 et le résultat net de BKNG**, avant tout recalcul.
5. **C5** : relancer le lot trimestriel **après** 2 et 4. Lancé avant, il réécrit les mêmes erreurs et sera à refaire.
6. **B2**, avec un calcul sur 12 mois glissants qui sert aussi à **C8** (exploitation − investissements).
7. **B5** après 2 et 3, car la dette nette et le WACC entrent dans la valeur.
8. **B1, C3, C6** : isolés.

### Non contrôlé

- Écran du front : ce que voit réellement l'utilisateur.
- MAR, TMO, CCI, T, GE, HD et les autres cas de dette hors DPZ et BA : rejeu, non relus au MCP.
- Part exacte des titres servis par FMP (B1).
- Minoritaires et participations dans le passage à la valeur par action (KO, INTC) : calcul cohérent, balises non relues.
- Trous d'exercices de TGT et TMO : autre cause, non élucidée.
