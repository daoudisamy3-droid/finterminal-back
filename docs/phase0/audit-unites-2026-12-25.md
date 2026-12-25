# Audit des unités (dimensional-analysis, Trail of Bits) — back FinTerminal, 25/12/2026

Lignes de la file : D260 à D276 (`docs/chantiers.md`).

Copie auditée : une copie jetable hors dépôt (main 65c132f1 du 21/12), commentaires d'unités seulement, rien poussé.
Périmètre choisi par Daoudi : les 118 fichiers critiques, hauts et moyens (142 fichiers « bas » exclus).
Méthode : 4 phases (repérage, vocabulaire, annotation, propagation, vérification adverse), 14 lots × 3 passes. 118/118 fichiers VALIDATED, 0 bloqué.
Détails par lot : rapports par lot hors dépôt (poste local). Vocabulaire : hors dépôt.

## Vérifié sur la production
- **AAPL `/shareholder-returns`** : exercice 2018, `shares.change_pct` = +280,8 % « dilution » (split 4:1 de 2020 non rebasé). Bug réel, servi aujourd'hui. (DIM-B06-1, relative_valuation.py:669-673/:708 ; correctif déjà écrit ailleurs : quality_scores.py:742-754.)
- Transactions du portefeuille : chaque ligne garde une seule devise, cohérente avec sa cotation ; tous les taux sont automatiques (aucun manuel). Les failles « mauvaise devise » sont donc latentes sur ce portefeuille.
- Watchlist : 6 titres US en USD → la faille PER/rendement multi-devises (DIM-B07-1) n'y joue pas aujourd'hui.
- Front : lit bien les `_pct` de `/portfolio/summary` comme des fractions ; le formulaire n'envoie pas de taux de change manuel.

## À corriger, atteignable aujourd'hui (par ordre)
1. **Splits non rebasés dans `/shareholder-returns`** (ci-dessus). CRITIQUE (mesuré).
2. **`/portfolio/summary` : `*_pct` en fraction, notice MCP qui cite « 43,90 % »** (mcp_tools_data.py:159-224) → une IA lit 0,17 % au lieu de 17 %. HAUT. Correctif : une phrase dans la notice.
3. **`/ticker/{s}/ratios` voie yfinance** : fractions et pourcentages mélangés sans champ d'unité ; `debtToEquity` ×100 selon la source (Yahoo % vs FMP fraction) (routes/ticker.py:949-966). HAUT.
4. **`/holders` `value_usd`** n'est pas en USD pour les titres non US (holders.py:228). HAUT.
5. **Screener** : `shares_outstanding` servi sans facteur de split (40/600 émetteurs, refresh_discovery_metrics.py:484) ; capitalisation B3 par classe d'actions comparée à des capitalisations émetteur (pairs, tri). HAUT.
6. **`dividends_eur` au taux d'achat moyen** au lieu du taux du jour de paiement (portfolio_service.py:1759) — quelques centimes, deux chiffres différents pour les mêmes dividendes. MOYEN.
7. **MIRR** : €STR ACT/360 pris pour un taux ACT/365F (2,09 % au lieu de 2,14 %, ~5 pb). MOYEN.
8. **Étiquettes fausses** : écarts en points servis « percent » (macro_extended spreads, euro_curve, alfred_revisions) ; EIA taux d'utilisation des raffineries en « % d'un % » ; `unit` macro non mis à jour avec `units=pc1`. MOYEN.
9. **Saisies piégeuses** : paramètres DCF en fraction (1 = 100 %), seuil des paris du comité (0,15 = 0,15 %), `/sizing` en USD alors que tout le reste est en EUR. MOYEN.
10. **Tri `/screener/global` par capitalisation/prix** sur plusieurs devises. MOYEN.

## Latent (rien de faux aujourd'hui, mais piège dès qu'un cas apparaît)
- Fonds virtuel : aucun traitement des splits (fund_book.py:770, fund_limits.py:159/179, fund_scorecard.py:173) → fausse perte et faux stop-loss au premier split d'une ligne. HAUT.
- risk.py:641/689, performance_bridge.py:108, portfolio_history.py:356 : devise de la position = devise de la DERNIÈRE transaction, jamais comparée à la devise de cotation. HAUT.
- Taux de change manuel inversé accepté sans contrôle via l'API (routes/portfolio.py:314/563). HAUT.
- Rapprochement des dividendes et fiche fiscale : pence/livres et devise de cotation vs devise d'ordre non vérifiées (dividend_reconciliation.py, tax_sheet.py:174-187). HAUT.
- CVM (Brésil) : signe de l'impôt inversé par rapport à XBRL (cvm_facts.py:277/632), non lu aujourd'hui. HAUT.
- Divers pence (GBp) : `currency.upper()` transforme GBp en GBP ; capex négatif non gardé dans le FCF.

## Écarté après vérification
Double ×1000 des rémunérations (edgar/governance), signe du capex dans le FCF, capitalisation smart money (route US seule), sens des taux BCE/twelvedata, colonne danoise des positions courtes, chemin DCF FCFF→valeur par action (propre).
