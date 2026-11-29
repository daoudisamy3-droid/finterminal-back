# D75-0 — dans quel cadre `frames` la SEC range-t-elle un exercice ?

Mesuré le 2026-11-29 sur `companyfacts.zip` (archive du 2026-11-23, hors dépôt),
sans réseau : `python -m scripts.measure_cadre_secteur`. Sortie brute :
`docs/phase0/cadre-secteur.json`.

## Le défaut

La comparaison au secteur (`ticker_relative_valuation`, bloc `sector`) demandait
à la SEC le cadre de l'**année de la clôture**. `TTAN`, `CRWD`, `NVDA` (exercices
clos en janvier 2026) recevaient `CY2026` : **143** sociétés rattachées, une
seule pour la variation du nombre d'actions (`n: 1`, quartiles servis à 0).
`EOG` (clos au 31/12/2025) recevait `CY2025` : **4 174** sociétés, `n` 134
(MCP, 2026-11-28 vers 23:00 UTC).

## Ce qui a été mesuré

Seuls les tags que la comparaison lit (chaînes `us-gaap` de `SECTOR_CONCEPTS`).
Règle de rétention écrite avant la lecture : **99,5 %** des faits expliqués.

**Faits de durée annuelle portant un `frame` `CYaaaa` : 440 121.**

| règle candidate | faits expliqués |
|---|---|
| année de la clôture (le code d'avant) | 89,86 % |
| année du milieu de l'exercice | 95,72 % |
| année de (clôture − 182 j) | 95,76 % |
| année qui porte le plus de jours | 95,75 % |
| **clôture avant le 30 juin → année précédente** | **99,9989 %** |

La cinquième règle a été ajoutée **après** la première lecture, et elle est dite
comme telle dans le script : les quatre premières butaient toutes sur les
18 523 clôtures du 30 juin, que la SEC range dans l'année de la clôture alors
que la moitié de l'exercice tombe l'année d'avant. Jour par jour : du 1ᵉʳ au
29 juin, année précédente (212 sur 217 le 29) ; à partir du 30 juin, année de
la clôture, sans exception. Les 5 faits non expliqués sont deux émetteurs à
exercice de 53 semaines clos le 29/06/2012 (CIK 878520 et 1316625).

Par mois de clôture : janvier à mai → toujours l'année précédente ; juillet à
décembre → toujours l'année de la clôture. **10,1 %** des faits annuels étaient
donc comparés à la mauvaise année.

Contrôles relus dans l'archive : `TTAN`, `CRWD`, `NAVN`, `WMT` (31/01/2026) et
`NVDA` (25/01/2026) en `CY2025` ; `ORCL` (31/05/2026) en `CY2025` ; `MSFT`
(30/06/2025) en `CY2025` ; `AAPL` (27/09/2025) et `COST` (31/08/2025) en `CY2025`.

**Faits instantanés portant un `frame` `CYaaaaQnI` : 309 680**, dont **99,999 %**
rangés à la fin de trimestre civil la plus proche. Une clôture du 31 janvier
tombe donc en `Q4I` de l'année précédente : le cadre instantané `CYaaaaQ4I` de
la même année que le cadre annuel reste le bon pour les clôtures de janvier.

## Ce qui a été décidé

- Le cadre lu est `frame_year(period_end)` (`app/services/sec_frames.py`) :
  année précédente si la clôture tombe avant le 30 juin.
- **Les exercices servis ne sont pas renommés** : `sector.year` reste
  l'exercice de l'émetteur (2026 pour `TTAN`), `sector.period_end` dit sa
  clôture, `period_annual` le cadre réellement lu (`CY2025`).
- Sans date de clôture, aucun cadre n'est deviné : `not_applicable` avec
  `fiscal_period_end_unknown`.
- **Sous vingt sociétés, les quartiles sortent à `null`** comme le percentile,
  avec la même raison `fewer_than_twenty_sector_issuers`. C'était déjà la règle
  de l'écran secteurs (`/discovery/sectors/fundamentals`) ; ici une « médiane du
  secteur » à 0 sur une seule société était servie.
- **Aucune clé de cache changée** : les distributions sectorielles sont rangées
  par cadre (`CY2025` reste `CY2025`), et les quartiles sont calculés à la
  lecture. Seul le choix du cadre change, et il n'est pas caché.

## Ce que ça ne fait pas

- Un exercice clos entre mi-février et mi-novembre est comparé, pour la
  variation du nombre d'actions, à des instantanés du 31 décembre (`Q4I`) alors
  que sa propre clôture tombe dans un autre trimestre : c'était déjà le cas, la
  mesure le montre, ce n'est pas corrigé ici.
- `ifrs-full` n'a toujours aucun cadre (inchangé).
