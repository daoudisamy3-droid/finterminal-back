# Phase 0 de R7 — le profil enrichi depuis l'index `submissions` de la SEC

Feuille : *Profil enrichi : code SIC, catégorie de déposant, fin d'exercice,
places* (P2 · Fiche ticker › Vue d'ensemble · source SEC submissions). Note de
la feuille : « champs présents dans la réponse actuelle mais non relayés ».

Protocole écrit et commité **avant** la lecture des payloads (2026-11-16,
réveil cloud de 03:00 UTC). Script : `python -m scripts.measure_profil_sec`,
qui relit les points figés `docs/phase0/profil-sec-brut.json` sans réseau.

## 0. Ce qui est déjà servi, relevé dans le code avant la mesure

- `/profile` (`ticker_profile`) : FMP ou `.info` brut, **aucun** des quatre
  champs (mesuré sur AAPL le 2026-11-16 : `cik`, `exchange`, `industry`, pas
  de `sic`, pas de catégorie, pas de fin d'exercice).
- `/filings` (`ticker_filings`) : l'index `submissions` **brut**, 23 champs
  d'entité dont les quatre — mais avec 1 000 dépôts, refusé par le MCP au-delà
  de 200 Ko (BAC 1,78 Mo, JPM 4,57 Mo, mesurés le 2026-09-19).
- `/quality` : `sic` et `sic_description`, lus par `quality.load_issuer` sur le
  CIK **de la table** (`get_submissions`), pas sur l'index résolu.

La feuille ne demande donc pas une source neuve : elle demande un **relais
léger** de champs que le back lit déjà.

## 1. Panel

Les dix titres de `docs/phase0/ratios-solidite.md` §1 (`RIO`, `AIXA.DE`, `EOG`,
`TMDX`, `TTAN`, `RS`, `MPWR`, `KEX`, `ARDX`, `6525.T`), plus les trois
émetteurs à deux CIK de `docs/phase0/cik-cinq-familles.md` (`XOM`, `CLBK`,
`DMRC`), dont les deux index sont déjà figés dans
`tests/fixtures/cik_cinq_familles/`. Lus par `ticker_filings` ; seuls les
champs d'entité sont gardés (jamais `filings`).

## 2. Champs mesurés

`cik`, `name`, `entityType`, `sic`, `sicDescription`, `category`,
`fiscalYearEnd`, `exchanges`, `tickers`, `stateOfIncorporation`, `ownerOrg`.

## 3. Critères, fixés avant la lecture

- **C1 — couverture.** Sur les titres que `/filings` sert (200), chacun des
  quatre champs de la feuille (`sic`, `category`, `fiscalYearEnd`,
  `exchanges`) est non vide sur **au moins 80 %**. Un titre hors couverture
  SEC (404 `out_of_coverage`) n'entre pas au dénominateur : le relais sera
  `null` avec sa raison, comme `/quality` sans SEC.
- **C2 — deux CIK.** Sur les émetteurs fusionnés, chaque champ est comparé
  entre le CIK de la table et le CIK qui publie les comptes. Un champ qui
  diverge sur au moins un émetteur doit être servi **avec le CIK dont il
  vient** ; aucun champ n'est servi « fusionné ».
- **C3 — forme.** `category` est relevé tel que servi ; s'il porte un
  séparateur, le relais rendra une liste et le séparateur est nommé.
  `fiscalYearEnd` est relevé tel que servi (attendu `MMDD`).
- **C4 — poids.** Le bloc relayé (champs du §2, JSON compact) pèse moins de
  1 Ko par titre, contre l'index entier.

Si C1 échoue, R7-1 passe `BLOQUÉ` avec le champ manquant ; si C2 trouve une
divergence, la règle de choix du CIK s'écrit ici avant toute ligne dans `app/`.

## 4. Résultats — lus le 2026-11-16 vers 03:20 UTC, après le commit du protocole

`python -m scripts.measure_profil_sec` → `docs/phase0/profil-sec.json`, depuis
`docs/phase0/profil-sec-brut.json` (dix réponses enregistrées par le client MCP)
et `docs/phase0/profil-sec-transcrit.json` (CLBK, rendu en ligne : champs
recopiés, taille non relevée → `null`).

- **Couverture SEC : 11 sur 13.** `AIXA.DE` et `6525.T` sortent en 404
  `out_of_coverage`, comme attendu.
- **C1 passe : 11 sur 11 pour chacun des quatre champs** (`sic`, `category`,
  `fiscalYearEnd`, `exchanges`), aucun vide.
- **C2 : un seul champ de la feuille diverge entre les deux CIK, les places.**
  Sur XOM et DMRC (fusionnés aujourd'hui), le CIK qui publie les comptes sert
  `exchanges: []` et `tickers: []` ; le CIK de la table sert `NYSE` / `Nasdaq`.
  `sic`, `category` et `fiscalYearEnd` sont identiques sur les trois paires.
  Hors feuille, divergent aussi `name` (3 sur 3) et `stateOfIncorporation`
  (XOM : TX contre NJ ; CLBK : MD contre DE). **`/filings` sert déjà les
  champs d'entité du CIK de la table, sur les trois** (`served_entity_is:
  table`), et `quality.load_issuer` lit le même CIK. CLBK n'est **plus**
  fusionné : le CIK de la table dépose désormais son propre 10-Q.
- **C3 : deux formes à traiter, une à NE PAS traiter.**
  `category` porte le séparateur HTML `<br>` chez DMRC
  (`Non-accelerated filer<br>Smaller reporting company`) : 1 sur 11.
  `fiscalYearEnd` est `MMDD` sur 11 sur 11, et TTAN clôt au **31 janvier**
  (`0131`) — le seul exemple du panel qui prouve qu'on ne peut pas supposer
  décembre. RIO porte **deux places pour deux symboles** (`NYSE`/`RIO`,
  `OTC`/`RTPPF`) : `exchanges` est parallèle à `tickers`, il se sert en paires.
  À ne pas corriger : RS sert `Wholesale-Metals Service Centers & of fices`
  (coquille de la SEC, servie telle quelle), RIO sert l'État d'incorporation
  `X0` (code pays EDGAR) et `entityType: other`.
- **C4 passe : 285 à 339 octets** par titre au format compact, contre 54 à
  184 Ko pour l'index entier (BAC 1,78 Mo et JPM 4,57 Mo refusés par le MCP).

## 5. Ce que la mesure tranche pour R7-1

- **Un bloc `sec_entity` léger**, lu par `get_submissions` (CIK de la table,
  celui que `/filings` et `/quality` lisent déjà) : `cik`, `sic`,
  `sic_description`, `filer_category` (liste, coupée sur `<br>`),
  `fiscal_year_end` (`MMDD` tel que servi, plus `--MM-DD`), `listings`
  (paires `{ticker, exchange}`), `state_of_incorporation`. Hors couverture
  SEC : bloc `null` avec `reason: out_of_coverage`, jamais un défaut.
- **Aucune lecture du CIK déclarant pour ce bloc** : il n'apporte rien sur les
  champs de la feuille, et il ferait perdre les places (vides chez lui).
- **Où le servir** : à trancher en R7-1 par une lecture du code de `/profile`
  (chemin sans normalizer, forme dépendante de la source) — le bloc s'ajoute à
  côté de `data`, jamais dedans, pour ne pas mélanger deux sources dans un objet.
- **Prix** : un appel `submissions` de plus par `/profile` non caché ; l'index
  est déjà en cache pour `/filings` et `/quality` (même clé `submissions`).
