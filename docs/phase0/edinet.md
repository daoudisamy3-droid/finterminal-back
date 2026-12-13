# R85 — Japon par EDINET : ce qui se lit sans la clé

Lu le 2026-12-13 (UTC). Sources, empreintes et pages :
[`docs/sources/edinet-api-2026-12-13.md`](../sources/edinet-api-2026-12-13.md).
**Aucune donnée japonaise n'a été lue** : sans clé, l'API ne répond pas. Rien dans `app/`.

## Ce qui a changé depuis que la ligne a été écrite

La ligne visait `6525.T`, « suivie ». Au MCP, le 13/12 : `watchlist` porte 6 titres
(`BSX`, `ADBE`, `PODD`, `NAVN`, `RS`, `MPWR`), tous cotés aux États-Unis ;
`portfolio_summary` n'a aucune ligne japonaise. La condition de fin du lot P5,
« le Japon mesuré sur les lignes détenues ou suivies », porte aujourd'hui sur
**zéro ligne**.

## Ce que la documentation annonce

| question | réponse |
|---|---|
| Prix, licence | réutilisation libre sous PDL1.0, source à citer ; aucun tarif dans les deux documents lus |
| Clé | compte avec e-mail **et téléphone** (SMS ou appel) |
| Quota | aucun nombre ; `429` au-delà, accès massifs interdits |
| Profondeur | liste des dépôts : 10 ans au plus. Durée des grandes participations non écrite ; « depuis mars 2021 » (texte de la ligne) **non vérifié** |
| Formats | XBRL (ZIP), PDF, CSV, documents en anglais quand ils existent |
| Recherche | par date seulement, aucune par société : un an d'historique coûte 365 appels de liste, puis le filtre se fait chez nous |
| Écran | pas d'appel depuis le navigateur : il faudrait un jeu côté serveur |

## Suite

Question posée dans le ticket `#1093` : clore la ligne (défaut), ou créer la clé.
Avec la clé, à mesurer : présence des déposants sur les codes choisis, part des
rapports en CSV, et durée réellement servie pour les grandes participations.
