# D133 — plus haut et plus bas sur 52 semaines : quelle base ?

Lecture du lundi 2026-12-07 à 13:29 UTC (New York fermé, Francfort ouvert).
Sonde : `scripts/measure_base_52_semaines.py`, critères écrits et commités
avant la lecture. Gel : `docs/phase0/base-52-semaines.json` (57 symboles).
Panel : 11 titres détenus ou suivis, 8 témoins américains, les 13 indices de
`markets_indices`, et 25 lignes d'un écran Yahoo. Le premier jet du panel
portait ATRC, qui n'est pas suivi ; remplacé par RS avant la collecte, critères
inchangés.

## Résultats

Un extrême est discriminant quand les deux bases s'écartent de plus de 0,1 %.

| C1, source | symboles | extrêmes discriminants | en séance | clôtures | base |
|---|---|---|---|---|---|
| Yahoo, titres (`.info`) | 19 | 36 | **36** | 0 | `intraday` |
| Yahoo, indices | 13 | 25 | **25** | 0 | `intraday` |
| Yahoo, écran | 22 | 44 | **43** | 0 | `intraday` |
| production, `ticker_quote` (source `yfinance`) | 19 | 36 | **36** | 0 | `intraday` |
| FMP | 0 | — | — | — | non mesurée |
| TwelveData | 0 | — | — | — | non mesurée |

Le seul cas qui ne s'accorde à aucune base est le plus bas de NOK. Cause non
cherchée. `AES`, `ANT` et `SPCX` ont moins de 350 jours d'historique : écartés.

**C2, l'écart entre les deux bases** (le plus grand des deux côtés) dépasse
0,5 % sur **10 titres sur 11**, médiane **2,3 %** : ARDX 5,13 %, NAVN 4,76 %,
AIXA.DE 3,71 %, KEX 3,34 %, TMDX 3,12 %, TTAN 2,3 %, 6525.T 2,03 %, RS 1,53 %,
MPWR 1,43 %, RIO 0,82 %, EOG 0,24 %. Sur les indices : 9 sur 13, médiane 0,73 %,
^VIX 11,54 %, ^KS11 2,97 %.

**C3** : Yahoo sert les extrêmes de séance pour **24 symboles sur 24** (titres
et indices), donc `ticker_quote` les a déjà.

## Décision

Nommer la base, `high_low_52w_basis`, sans servir une seconde paire :

| où | valeur |
|---|---|
| `ticker_quote`, par ligne | `intraday` si Yahoo répond ; `null` / `basis_not_measured_for_source` pour FMP et TwelveData ; `null` / `not_served_by_source` sans extrême |
| `ticker_tear_sheet`, sur `high_52w` et `low_52w` | celle de la cotation, relayée |
| `watchlist`, dans l'enveloppe | `close` |
| `markets_indices`, `markets_forex`, `markets_commodities`, par ligne | `close` ; `null` / `fx_daily_bar_near_open` (D105 : ces barres sont des ouvertures) ; `null` / `futures_contract_unavailable` |
| `screener_global`, dans l'enveloppe | `intraday` |

La liste suivie et les marchés gardent les clôtures : leur position dans la
plage y place une clôture (ou le cours du moment pour les marchés). Aucune
valeur servie ne change.

## Ce qui n'est pas fait

- L'écran ne dit encore rien : ligne F100.
- `/ticker/{symbole}/all` rend le `.info` brut de Yahoo, sans la clé (écart
  connu, écrit dans `app/routes/ticker.py`).
- `ticker_quote` sur une paire de change ou un contrat à terme : même champ de
  Yahoo, donc même base annoncée, mais ces deux familles ne sont pas au panel.
- Le repli TwelveData des marchés ne sert ni plus haut ni plus bas d'un an.
- La base de FMP et de TwelveData se mesure avec leurs clés, absentes du poste.
