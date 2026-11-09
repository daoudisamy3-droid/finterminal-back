# File d'attente des chantiers — la mémoire de la routine

La roadmap vit dans l'artefact **Arborescence FinTerminal**
(<https://claude.ai/artifact/8dEgv19yodLen1DZGJQaqi>), qui reste la vue de
référence pour Daoudi. Ce fichier-ci en est la **file d'exécution** : une ligne
par étape, ordonnée, versionnée, et c'est la seule mémoire d'une routine dont
chaque réveil est une session neuve.

**Règles de tenue.** Une étape = une PR. Celui qui livre une étape met sa ligne
à jour **dans la même PR** — un état qui se corrige après coup se corrige
rarement. On ne réordonne pas la file sans écrire pourquoi dans ce fichier. Les
compteurs globaux annoncés ici (barre, outils MCP) sont vrais à l'écriture et se
relisent dans le code.

États : `PRÊT` (rien n'empêche de commencer) · `EN COURS` (branche ouverte, PR
nommée) · `LIVRÉ` (fusionnée dans `main`) · `BLOQUÉ` (la cause est nommée).

## Barre de progression

**79/143 = 55,24 %** au 2026-11-01, recalculée en node avant chaque publication
de l'artefact. Le bloc « équipe du fonds » (lots 0 à 14) est **hors de la
barre** : ses lots n'y ajoutent aucune case, et les trois feuilles existantes
qu'il reprend gardent leur place dans l'arbre.

## Bloc « équipe du fonds » — priorité absolue

Aucune autre feuille de l'arborescence n'est ouverte tant que les lots 1 à 14 ne
sont pas clos. Décidé le 2026-10-25.

| N° | Lot | État | Ce qu'il reste |
|---|---|---|---|
| 0 | Phase 0 commune | **LIVRÉ** `#176` (`bb122eb`) | — |
| 1 | Portefeuille fictif noté | **LIVRÉ** `#177` (`d88d1c4`) | cron posé ; voir dette **D2** |
| 2 | Listes d'exclusion éthique | **LIVRÉ** `#178` (`d86c5b0`) | cron `cron-exclusions` posé le 2026-11-08 |
| 2 bis | `universe.isin` + `isin_exact` | **LIVRÉ** `#179` (`5333f11`) | prod remplie, 1 459 couples `isin_exact` |
| 3 | Filtre sectoriel charia | **BLOQUÉ** — sources hors réseau (mesuré le 2026-11-08 à 20:15 UTC) | la transcription exige les PDF publiés, et la session cloud n'y accède pas : `www.spglobal.com` et `www.msci.com` sortent en `CONNECT tunnel failed, response 403` (curl) et `ENOTFOUND` (WebFetch). Transcrire de mémoire serait citer une page jamais lue. Débloquer, au choix : **(a)** ajouter `www.spglobal.com` et `www.msci.com` aux domaines autorisés de l'environnement cloud de la routine ; **(b)** déposer les PDF dans `docs/sources/methodologies/` (S&P Shariah Indices, Dow Jones Islamic Market, MSCI Islamic Index Series) d'un commit. Vérifier : `curl -sS -o /dev/null -w '%{http_code}\n' https://www.spglobal.com/spdji/en/documents/methodologies/methodology-sp-shariah-indices.pdf` doit rendre `200`. Phase 0 : `docs/phase0/filtre-sectoriel-charia.md` sur la branche `measure/filtre-sectoriel` (`c74c769`) |
| 4 | Outil MCP multi-tickers | **LIVRÉ** `#186` (fusionnée sur GO de Daoudi, après `#184` et `#185`) | `tickers_batch(tool, symbols)` : 33 outils, 23 à dix titres ; plafond = pire cas le plus lourd du panel ou de la description de l'outil (`quality` refusé à 169 Ko, `shareholder_returns` 3, `valuation_bands` 5). Décision : `docs/mcp-tickers-batch.md`. Hors lot : paramètres par titre, parallélisme |
| 5a | Risque — concentration par ISIN | **LIVRÉ** `#187` (`b3a0a50`, fusionnée par Daoudi le 2026-11-09 à 12:44 UTC) | `totals.concentration.by_isin` à côté du HHI de lignes inchangé : AIXA et AIXA.DE (`DE000A0WMPJ6`) regroupées, 4,67 positions effectives au lieu de 5,12 lignes (HHI 0,2140 contre 0,1954, mesuré le 2026-11-09). Une ligne sans ISIN n'est jamais rapprochée. `/summary` en v12 |
| 5b | Risque — VaR/CVaR sur les poids actuels | **LIVRÉ** `#188` (`7053176`, fusionnée par Daoudi le 2026-11-09 à 12:50 UTC) | `portfolio.value_at_risk` et son jumeau dans `portfolio_eur` : VaR/CVaR historiques et VaR paramétrique (normale, moyenne nulle, σ déjà servi), seuil par niveau (189 / 504). Sur le portefeuille réel (Phase 0, à confirmer sur le payload) : 456 rendements communs → `levels_served: ["95"]`, le 99 % `null` avec `insufficient_history`. `/risk` en v9. Pas de Monte Carlo. Vérifier après déploiement sur `portfolio_risk` |
| 6a | Backtest — Phase 0 | **LIVRÉ** `#190` (`ae8ab30`, fusionnée par Daoudi le 2026-11-09) | `docs/phase0/backtest.md`, rejouable par `python -m scripts.measure_backtest`. **`bt` refusé sur mesure** : 16 paquets, 158 Mo, matplotlib et scikit-learn importés au chargement — la catégorie d'`alphalens` au lot 1 ; il tourne pourtant sous pandas 3 (17,0569 % contre 17,0577 % en direct, l'écart vient des actions entières). **SPA d'`arch` déjà en prod**, zéro dépendance. Un an d'ISDW.L à +17 % ne bat pas la trésorerie : t = 1,06, p = 0,128, ≈ 604 séances requises |
| 6b | Backtest — moteur maison + SPA | **BLOQUÉ** — ticket `arbitrage` `#189` (ouvert le 2026-11-09) | la famille de stratégies candidates n'est définie nulle part, et le journal du livre fictif est vide (0 proposition). **Par défaut, sans réponse : les variantes des règles des lots 9 (taille 1/σ, plafonds) et 10 (régime), donc 6b passe après le lot 10** — réordonnancement écrit ici parce que c'est le seul cas du dépôt où des variantes paramétrées se comparent. La routine prend le lot 7 en attendant |
| 7a | Initiés et détenteurs hors US — Phase 0 | **LIVRÉ** `#191` (sonde) + la mesure, lancée le 2026-11-09 à 20:30 UTC depuis le poste de Daoudi | 61 requêtes, 43 symboles. **`insider_purchases` : refuse — 0 cadre non nul sur 30 hors US ET 0 sur 5 ADR**, contre 7/7 aux US : c'est l'émetteur qui n'est pas soumis au Form 4, pas la place de cotation. Le refus du 24/10 est confirmé sur 35 cotations. **Servable** : `major_holders` 30/30, `institutional_holders` et `mutualfund_holders` 27/30 à 40 j d'âge médian. **Partiel** : `insider_roster_holders` et `insider_transactions`, 12/30, 47 j et 13,5 j. Au passage, la sonde rendait `servable` à 29/30 sur `insider_purchases` parce qu'elle comptait « Total Insider Shares Held », un STOCK — corrigé et verrouillé. Mesures : `docs/phase0/inities-hors-us.md` §5 |
| 7b | Initiés et détenteurs hors US — code | **LIVRÉ** | `/holders` sort de la grille US : ses trois jambes yfinance répondent hors US (27/30, 27/30, 7/7), seule la breadth 13F reste américaine et son absence est NOMMÉE — `breadth_unavailable_reason` vaut `out_of_us_coverage` (définitif) ou `no_breadth_row` (réparable par `refresh_13f`). `_CACHE_KEY_VERSION` v3 → v4, `US_ONLY_TOOLS` 13 → 12, aucun outil ajouté. **Reste hors lot** : `/insiders` fermé hors US sur mesure (cadre Yahoo à 12/30, verdict bâti sur les codes P/S du Form 4), les deux cadres `partiel` dans une étape à part, et les sources MAR art. 19. Décision : `docs/holders-hors-us.md` |
| 8a | Fiche d'ordre — Phase 0 | **LIVRÉ** `#192` (`7eb8b8e`, Phase 0 seule ; fusionnée sur GO de Daoudi le 2026-11-09) | `docs/phase0/fiche-ordre.md`, rejouable par `python -m scripts.measure_fiche_ordre`. **Frais : 1 € fixe observé** (0,99 à 1,01 € convertis) sur 14 ordres sur 19, 5 à frais nul que la table n'explique pas ; **14 payés sur 14 au-dessus de 1 %** (min 1,17 %, médiane 3,61 %) ; équilibre à 99,70 € (99,71 € sur les frais exacts, corrigé par `#193`), aucun ordre du compte au-dessus de 87 €. **Change : illisible**, aucun champ ne le porte et les jambes de trésorerie se lisent à −68 % et −45 %. **EDGE porté** (MIT), contrôlé par simulation : juste à 6 % près sur longue série de 0,5 à 2 %, mais à 0,10 % la médiane d'un mois le double ; AIXA.DE 0,96 %, TTAN 3,01 % (saut du 09/09 lu comme écart) ; aucun bid/ask servi pour recouper. **`exchange_calendars`** : +4 paquets, rien de déplacé, 3,0 Mo, XETR/XNYS/XNAS/XLON/XTSE couverts |
| 8b-1 | Fiche d'ordre — frais observé et équilibre | **LIVRÉ** `#193` (fusionnée par Daoudi le 2026-11-09 à 15:16Z) | `GET /portfolio/order-ticket` et l'outil MCP `portfolio_order_ticket` (89 outils). Frais observé **0,9971 €**, la médiane des 14 ordres payés rapprochés au centime ; **équilibre à 99,71 €** (la Phase 0 disait 99,70 € : elle arrondissait les frais avant la médiane). `limit_exceeded` vaut `true` ou `null`, jamais `false` : sans la jambe de change, le frais d'ordre n'est qu'une borne basse du coût complet. À vérifier après déploiement sur le payload MCP |
| 8b-2 | Fiche d'ordre — séance de la place | **EN COURS — à fusionner par Daoudi** `#194` | `exchange` (MIC) et `session_date` sur `GET /portfolio/order-ticket` et l'outil `portfolio_order_ticket`, `shape_version` 2 ; pas d'outil neuf (89). Les cinq places recoupées en Phase 0 §4 seulement (XETR, XNYS, XNAS, XLON, XTSE), toute autre en 422, la place jamais déduite du symbole. Jour fermé → `is_session: false` et la séance suivante ; hors bornes du calendrier (un an devant) → `session: null`, `outside_calendar_bounds`. Recoupé sur les témoins : XNYS fermée le 26/11, clôture 18:00 UTC anticipée le 27/11 ; XETR fermée le 24/12, anticipée le 30/12. `exchange_calendars` 4.13.2 et ses trois dépendances épinglés. À vérifier après déploiement sur le payload MCP |
| 8b-3 | Fiche d'ordre — écart estimé EDGE | **LIVRÉ** | `GET /portfolio/order-ticket?symbol=` et l'outil `portfolio_order_ticket(symbol=)` servent `spread`, `shape_version` 3, 89 outils inchangés. **Fenêtre 252 séances** — la seule dont la demi-bande p10-p90 tienne sous 25 % de l'écart vrai à 0,50 % (19 % ; 40 % à 63, 55 % à 21). **Aucune séance écartée** : retirer une séance rend adjacentes deux séances qui ne le sont pas et FABRIQUE un écart de nuit (AIXA.DE variait d'un facteur 7 selon le seuil). C'est la longueur de la fenêtre qui absorbe le saut : TTAN passe de 5,00 % sur 21 séances à 1,61 % sur 252. Le saut est NOMMÉ par `max_abs_daily_return`. Quatre `null` nommés (séances, plancher 0,20 %, estimateur, série muette), aucun verdict de liquidité, et l'écart n'entre PAS dans `limit_exceeded`. Série non ajustée des dividendes. Mesures : `docs/phase0/edge-fenetre.md` |
| 8c | Fiche d'ordre — coût complet | **BLOQUÉ** — grille XTB hors réseau (mesuré le 2026-11-09 à 04:10 UTC) | le frais de conversion n'est dans aucune table, et `www.xtb.com` sort en `CONNECT 403`. Débloquer, au choix : **(a)** autoriser `www.xtb.com` dans l'environnement de la routine ; **(b)** déposer la grille tarifaire publiée de XTB (frais d'ordre actions/ETF, frais de conversion), datée, dans `docs/sources/` d'un commit. Vérifier : `curl -sS -o /dev/null -w '%{http_code}\n' https://www.xtb.com/fr/frais-et-commissions` doit rendre `200` |
| 9a | Taille selon la volatilité — la règle | **LIVRÉ** | `app/services/volatility_sizing.py`, pur et testé sur les nombres mesurés. **σ PROPRE à chaque ligne** (`sigma_source` servi) : la fenêtre intersectée est fixée par la ligne la plus courte — 466 séances à cause de TTAN contre 1 254 pour RIO — et une taille qui bouge quand on ajoute une ligne étrangère est inusable. **Les DEUX plafonds par SOUS-JACENT** : lus par ligne, une seule société atteint **32,68 %** et le secteur IT **47,97 %** sans que rien ne le signale. **Sur ce portefeuille le 1/σ ne choisit rien** : 5 sous-jacents, plafond de 20 %, donc 5 × 20 % = 100 % — et TMDX, la plus volatile (72,55 %), est poussée de 10,28 % à son plafond. Les plafonds qui mordent, les passes et les totaux par secteur et par sous-jacent sont SERVIS. **Plancher 742 €** (735,65 € aux prix du test) contre 87 € au plus gros ordre réel. Mesures : `docs/phase0/taille-volatilite.md` |
| 9b | Taille selon la volatilité — l'exposition | **LIVRÉ** | `GET /portfolio/sizing?amount=` et l'outil `portfolio_sizing(amount)` — **90 outils MCP**, huit compteurs épinglés relevés dans sept fichiers. Les σ viennent de `get_risk` par le même appel : aucun second calcul de volatilité. Le secteur passe par `load_sector_map`, qui résout déjà par le symbole de cotation. Le panier d'actions entières est un bloc SÉPARÉ, **en USD** et aux clôtures de l'`as_of` du bloc risque — jamais mélangé aux prix de marché de `/summary`, dont l'écart est mesuré à 0,90 point. `shape_version` v1, documentaire (payload non caché). Sans `amount`, `whole_shares` vaut `null`, jamais un bloc vide |
| 10 | Régime macro calculé | PRÊT | `DynamicFactorMQ` déjà en prod ; **probabilités FILTRÉES**, jamais lissées (elles voient le futur) |
| 11 | Comité noté | PRÊT | dépend du registre du lot 1, sans le modifier |
| 12 | Actualités classées par règles | PRÊT | **aucun modèle de sentiment** ; le LLM reçoit la liste figée d'événements, jamais le texte à juger |
| 13 | Documents de résultats et flux propres | PRÊT | 8-K Item 2.02 et MD&A ; pas de transcripts (aucune source libre) |
| 14 | *(à lire dans l'artefact)* | **À LIRE** | le contenu de ce lot n'a pas encore été relevé ; le lire dans l'artefact avant de l'ordonnancer plutôt que de le deviner |

## Dettes — à traiter dans l'ordre d'apparition d'un symptôme

| Id | Dette | Symptôme | État |
|---|---|---|---|
| D1 | `universe` vieillit par sa tranche la plus ancienne | les 2 785 lignes qui portent le `min` sont sur 46 places et **toutes jamais confirmées** par une ingestion : l'amont ne les publie plus, donc aucun `refresh_universe` ne les atteint. Sur les lignes confirmées, le `min` est au 2026-10-06, soit 34 j. `/health` dira `stale` le **2026-11-11** (et non le 10 : la comparaison est stricte) | **à moitié traitée** — le surveillant distingue désormais `ARRIÉRÉ AMONT` de `JEU PÉRIMÉ` et sort en 0 sur le premier (PR en cours). **Reste l'arbitrage de périmètre** : cesser ou non de servir ces 4 225 lignes, que le screener sert aujourd'hui. Mesures : `docs/phase0/universe-min-tranche-retiree.md`, décision : `docs/universe-withdrawn-upstream.md` §9 |
| D2 | `fund_valuation` reste `no_rows` | le cron sort en `ok` trois soirs de suite avec « jeu absent ou table vide » : il tourne et n'écrit rien | **LIVRÉ** `#182` (`3b68a71`) — cause `#180` (livre vide, job sain) ; correction `#182` : `/health` sert `rows_expected` sur `fund_valuation`, le watchdog alerte `JAMAIS ÉCRIT` sur tout `no_rows` non justifié — 0/10 classé sain au lieu de 10/10, aucune fausse alarme sur la production du 2026-11-08 |
| D3 | `eu_fsf` injoignable | HTTP 500 côté UE ; le verdict servi porte `sources_missing: ["eu_fsf"]` et `verdict_is_complete: false` — dégradation voulue, aucune liste inventée | ouverte, retentée chaque samedi |
| D4 | le watchdog crie à chaque nouveau cron | `recording_since` est le `min(started_at)` **toutes lignes confondues** (`app/routes/health.py:873`), donc la grâce prévue pour une mise en service ne protège que le premier cron du projet. Un témoin par jeu rouvrirait le trou du 2026-09-18 (un cron qui n'a jamais journalisé) : il manque une troisième entrée, la date de déclaration de la planification | ouverte, Phase 0 à mesurer |
| D5 | l'artefact est en retard sur le dépôt | les cellules des lots 2 et 2 bis portent encore « À faire » ; `docs/arborescence-sources.md` n'est pas synchronisé | ouverte |
| D6 | branche distante morte | `measure/universe-isin`, redondante depuis `#179` | ouverte |

## Ce que la routine ne peut pas faire, et qui attend donc Daoudi ou une session locale

Une session cloud n'a **ni `DATABASE_URL` ni jeton Railway** : c'est voulu, et ça
ferme par construction la porte des opérations de production. Restent à faire à
la main, hors routine :

- les `ALTER TABLE` sur une table peuplée (pas d'Alembic) ;
- les `refresh_*` lancés contre la base de production ;
- toute création ou mutation de service Railway.

Quand une étape de la file en dépend, elle passe en `BLOQUÉ` avec la commande
exacte à lancer écrite dans sa ligne — pas une description, la commande.
