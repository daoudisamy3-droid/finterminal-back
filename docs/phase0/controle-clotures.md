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

## 3. État : sonde livrée, à lancer par Daoudi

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

## 4. Résultat

À remplir après le premier passage.
