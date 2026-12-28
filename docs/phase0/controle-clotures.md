# Lot 20-0 — le contrôle indépendant : ce qu'il peut recouper aujourd'hui

Phase 0 du lot 20 (« un contrôle indépendant des chiffres » : recalcul de
`fund_valuation` au centime, clôtures contre TwelveData, rapprochement contre
l'export XTB ; signale, ne réécrit jamais). Rien dans `app/`.

## 1. Ce que les trois volets ont à contrôler, mesuré le 2026-11-30 vers 05:32 UTC

| volet | ce qu'il recoupe | état mesuré | suite |
|---|---|---|---|
| recalcul de `fund_valuation` | `value_eur = quantity × close × fx`, `cost_eur`, `pnl_eur` à 0,01 € | **livre fictif vide** : `fund_book` sert 0 ligne ; `/health` → `fund_valuation.unavailable_reason: no_rows`, `rows_expected.count: 0` ; dernier passage du job le 2026-11-27 à 23:34 UTC, « jeu absent ou table vide » | **20-1** : codable sans autre mesure — la règle est l'arithmétique de `FundBookService._append_valuation`, et il n'y a aucune ligne de production à rapprocher. Testé sur la base de la CI |
| clôtures contre TwelveData | la clôture qui valorise, relue chez une seconde source | **non mesuré** : la couverture hors US de TwelveData n'a jamais été lue avec une vraie clé (`source-resilience.md` §2), et le pilote local n'a pas `TWELVEDATA_API_KEY` (présence testée par `os.environ`, valeur jamais lue) | **20-0** ci-dessous, puis **20-2** |
| rapprochement contre l'export XTB | `transactions` contre le relevé du courtier | attend l'export réel du lot 21 | **20-3**, après 21 |

Le recalcul seul ne serait pas un contrôle INDÉPENDANT : il relirait les
clôtures et le change que le job a écrits. C'est la seconde source qui rend
le contrôle indépendant, d'où la sonde.

## 2. Le protocole, écrit avant toute lecture

Sonde : `python -m scripts.measure_controle_clotures --fetch`.

**Panel, tiré par une règle** (MCP, 2026-11-30 vers 05:35 UTC) : les lignes
ouvertes de `portfolio_summary` par symbole de cotation (`RIO`, `EOG`, `TMDX`,
`TTAN`, `AIXA.DE` — `AIXA` détenue cote sous `AIXA.DE`), les sept titres de
`watchlist` (`NAVN`, `6525.T`, `RS`, `MPWR`, `KEX`, `ARDX`, et `TTAN` déjà
compté), la référence du livre `ISDW.L`. Douze symboles.

**Deux séries par symbole.** yfinance comme le job du soir
(`auto_adjust=False`, bornée à `last_closed_session_date()`, `parse_closes`) ;
TwelveData `/time_series`, `1day`, 90 séances, bornée à la même date. Deux
formes de symbole chez TwelveData : `yahoo_as_is` (ce que le repli OHLCV de
l'application envoie aujourd'hui, `routes/ticker.py`) puis, pour un suffixe
connu, `root_mic` (racine + `mic_code` : `.DE` → XETR, `.L` → XLON, `.T` →
XJPX). Au plus 15 crédits sur 800, cadencés à 8 par minute.

**Fenêtre** : les 60 dernières séances yfinance.

**Critères (fixés ici, jamais retouchés après lecture)** :

- **C1 couverture** : chaque symbole DÉTENU a une série TwelveData sous une
  des deux formes.
- **C2 accord** : par symbole couvert, au moins **99 %** des séances communes
  à **0,1 %** près (`|td / yf − 1| ≤ 0,001`).
- **C3 calendrier** : par symbole couvert, au plus **2** séances d'un seul
  côté sur la fenêtre.

**Ce que chaque issue décide pour 20-2** :

| issue | décision |
|---|---|
| C1, C2, C3 passent | 20-2 code le contrôle des clôtures sur toutes les lignes détenues ; seuil de signalement = le plus grand de 0,1 % et du p99 mesuré |
| C1 tombe | 20-2 contrôle les lignes couvertes ; une ligne non couverte est servie `null` avec sa raison (`second_source_not_covered`), jamais recoupée par une troisième source sans mesure. Si la ligne non couverte est européenne, la question d'un plan payant se pose à Daoudi par un ticket, prix nommé |
| C2 tombe sur un symbole | sa pire séance (`worst_session`) est lue pour nommer la cause (split, devise en sous-unité, bougie partielle) ; aucun seuil n'est tiré de ce symbole |
| C3 tombe | le contrôle compare les seules séances communes et sert les listes `only_yf` / `only_td` |
| `yahoo_as_is` vide là où `root_mic` répond | dette à ouvrir : le repli OHLCV de l'application envoie à TwelveData une forme qu'il ne connaît pas |

**Sorties** : 0 mesure écrite dans `docs/phase0/controle-clotures.json` ;
3 clé absente, TwelveData injoignable sur chaque appel ou yfinance muet sur
tout le panel (rien d'écrit) ; 2 lancée sans `--fetch` (rien lu).

## 3. État au 2026-11-30 : sonde livrée, à lancer par Daoudi (lancée le 2026-12-27, voir §4)

Le pilote n'a pas la clé, et il ne lit pas `.env`. Deux façons de lever le
blocage, au choix de Daoudi :

1. **poser `TWELVEDATA_API_KEY` dans l'environnement du poste**, comme
   `SEC_EDGAR_USER_AGENT` l'a été (`#339`) : le réveil suivant lance la sonde
   lui-même (la présence se teste dans un script, la valeur ne s'imprime
   jamais), commite le JSON et remplit le §4 ;
2. ou la lancer lui-même, depuis le clone qui porte le `.env`, après avoir
   tiré `main`, puis committer `docs/phase0/controle-clotures.json` :

```
python -m scripts.measure_controle_clotures --fetch
```

## 4. Résultat — sonde lancée le 2026-12-27 à 15:37 UTC, lue le 2026-12-28

`python -m scripts.measure_controle_clotures --fetch`, session locale, clé lue
sur Railway et jamais affichée. 15 crédits, 0 erreur réseau, fenêtre du
2026-10-01 au 2026-12-24 (60 séances), `docs/phase0/controle-clotures.json`.
Les critères du §2 n'ont pas été retouchés.

| critère | issue | mesure |
|---|---|---|
| **C1 couverture** | **échoue** | 4 lignes détenues sur 5 : RIO, EOG, TMDX, TTAN. **AIXA.DE non couverte** : `AIXA.DE` en 404, et `AIXA` + `XETR` refusé (« available starting with the Grow or Venture plan »). |
| **C2 accord** | passe | 9 symboles couverts (les 4 détenus et NAVN, RS, MPWR, KEX, ARDX), **60 séances sur 60 à 0,1 %** chacun ; écart relatif maximal 5,7e-8 (NAVN), médianes de 9e-10 à 2,3e-8, soit l'arrondi à deux décimales de TwelveData contre le flottant de Yahoo. |
| **C3 calendrier** | passe | 0 séance d'un seul côté (`only_yf` et `only_td` vides) sur les 9. |

Aussi non couverts, hors critère C1 : `ISDW.L` (référence du livre, `ISDW` +
`XLON` : « Grow or Venture ») et `6525.T` (watchlist, `6525` + `XJPX` : « Pro or
Venture »). **Aucun symbole couvert n'a eu besoin de la forme `root_mic`** : les
neuf américains répondent en `yahoo_as_is`, donc la ligne « `yahoo_as_is` vide
là où `root_mic` répond » du §2 ne se déclenche pas ; le repli OHLCV de
l'application n'envoie à TwelveData que des symboles qu'il connaît.

### Ce que la décision du §2 fait pour 20-2

« C1 tombe » : **20-2 contrôle les lignes couvertes** (aujourd'hui toutes
américaines) ; une ligne non couverte est servie `null` avec sa raison
`second_source_not_covered`, jamais recoupée par une troisième source sans
mesure. Seuil de signalement : le plus grand de 0,1 % et du p99 mesuré, soit
**0,1 %** (p99 maximal 5,7e-8). La ligne non couverte détenue est européenne :
la question du plan payant est posée à Daoudi par le ticket `#1441`, prix lus
sur `twelvedata.com/pricing` le 2026-12-28 (usage personnel) : **Grow 29 $/mois
(24 $ en annuel)** pour Xetra et Londres d'après les messages d'erreur du
service, **Pro 99 $/mois (82 $ en annuel)** pour Tokyo. La couverture réelle
d'un plan Grow n'est **pas mesurée** : aucun plan n'est acheté sans cette
mesure, et l'option par défaut est de ne rien payer. 20-2 ne l'attend pas.

## 5. 20-2 livré — ce que la décision est devenue dans le code

`GET /api/v1/portfolio/close-check`, outil MCP `portfolio_close_check`
(`app/services/portfolio_close_check.py`). Par ligne OUVERTE du portefeuille :

- **référence** : la série même de `/portfolio/history`
  (`PortfolioService._load_close_series`, yfinance, ajustée des splits et pas
  des dividendes), bornée à `last_closed_session_date()`, ses 60 dernières
  séances ;
- **second avis** : `/time_series` de TwelveData, 90 séances, **une seule
  forme par symbole** — racine + MIC pour un suffixe mesuré (`.DE`, `.L`,
  `.T`), le symbole tel quel sinon. La forme Yahoo d'un suffixe n'a rien servi
  au §4 ; une seconde forme coûterait un crédit et quinze secondes de plus au
  débit de 4 appels par minute ;
- **seuil** : 10 points de base, servi (`tolerance_bps`), l'écart brut sur
  chaque séance signalée. Le fonds garde son 1 bp (S10-1) : le module commun
  prend le seuil en paramètre, son défaut n'a pas bougé ;
- **refus** : un HTTP 404 de TwelveData (`TwelveDataClient.time_series_attempt`,
  qui rend le statut au lieu de l'avaler) donne `checked: false`,
  `second_source_not_covered` ; une autre absence `second_source_silent` ;
  sans clé `second_source_unconfigured`. Jamais une troisième source ;
- **cache** : six heures, clé = date + lignes ouvertes, jamais quand une source
  s'est tue. Le client ne met pas les refus en cache : sans celui-ci, chaque
  appel repaierait le crédit d'AIXA.DE.

Coût au pire, cache froid : 5 crédits sur 800, la cinquième requête attendant
environ 15 s le régulateur partagé (plafond MCP : 30 s).

**Non vérifié depuis le pilote** : il n'a pas `TWELVEDATA_API_KEY`. Le payload
se relit au MCP après déploiement : attendu, 4 lignes `checked: true` (RIO,
EOG, TMDX, TTAN) et AIXA.DE `second_source_not_covered`.
