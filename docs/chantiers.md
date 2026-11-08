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
| 3 | Filtre sectoriel charia | **PRÊT** — Phase 0 rendue (`c74c769`, branche `measure/filtre-sectoriel`, sans PR) | implémenter la table d'activités, **transcrite depuis les méthodologies publiées avec la page citée par ligne** — ce n'est pas un avis, et ça ne demande donc aucun arbitrage préalable. Mesures : `docs/phase0/filtre-sectoriel-charia.md` |
| 4 | Outil MCP multi-tickers | PRÊT | plafond de titres **par outil**, dérivé de la mesure du lot 0 : 23 outils sur 37 tiennent dix titres, `ticker_ohlcv` n'en tient pas un |
| 5 | Risque sur les poids actuels | PRÊT | VaR/CVaR 95 % **seulement** (456 obs < 504) ; le niveau servi est nommé dans le payload ; HHI corrigé du doublon AIXA/AIXA.DE |
| 6 | Backtest | PRÊT | moteur `bt` (MIT) + test SPA d'`arch` |
| 7 | Initiés et détenteurs hors US | PRÊT | aucun code aujourd'hui |
| 8 | Fiche d'ordre et frais réels XTB | PRÊT | `exchange_calendars` ; estimateur EDGE **porté, pas importé** ; blocage « frais > 1 % » sur le coût **complet** |
| 9 | Taille selon la volatilité | PRÊT | 1/σ, plafonds 20 %/ligne et 40 %/secteur, actions entières ; **aucun optimiseur moyenne-variance** |
| 10 | Régime macro calculé | PRÊT | `DynamicFactorMQ` déjà en prod ; **probabilités FILTRÉES**, jamais lissées (elles voient le futur) |
| 11 | Comité noté | PRÊT | dépend du registre du lot 1, sans le modifier |
| 12 | Actualités classées par règles | PRÊT | **aucun modèle de sentiment** ; le LLM reçoit la liste figée d'événements, jamais le texte à juger |
| 13 | Documents de résultats et flux propres | PRÊT | 8-K Item 2.02 et MD&A ; pas de transcripts (aucune source libre) |
| 14 | *(à lire dans l'artefact)* | **À LIRE** | le contenu de ce lot n'a pas encore été relevé ; le lire dans l'artefact avant de l'ordonnancer plutôt que de le deviner |

## Dettes — à traiter dans l'ordre d'apparition d'un symptôme

| Id | Dette | Symptôme | État |
|---|---|---|---|
| D1 | `universe` vieillit par sa tranche la plus ancienne | 2 785 lignes datées du 2026-08-02 ; **`/health` dira `stale` le 2026-11-10** (98 j sur un seuil de 100). `refresh_universe` ne les rajeunit pas : chaque tranche est datée par son propre fichier amont | ouverte |
| D2 | `fund_valuation` reste `no_rows` | le cron sort en `ok` trois soirs de suite avec « jeu absent ou table vide » : il tourne et n'écrit rien | **cause tranchée, PRÊT pour la correction** — Phase 0 rendue (`docs/phase0/fund-valuation-no-rows.md`, PR `#180`) : le journal porte **0 proposition**, le vide est légitime et le job est sain. Le vrai trou est ailleurs : `check_schedules._verdict` classe **10/10 jeux `no_rows` comme sains** (« âge None j < seuil »), donc un jeu jamais écrit n'alerte jamais. Reste D2-b : `/health` sert le nombre de lignes à valoriser (`fund_position` entrée posée, `exit_date IS NULL`), le watchdog alerte `JAMAIS ÉCRIT` quand il est > 0 et sur tout `no_rows` des neuf autres jeux |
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
