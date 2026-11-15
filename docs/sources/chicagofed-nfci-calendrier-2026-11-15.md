# Chicago Fed — le calendrier de publication du NFCI, lu le 2026-11-15

Transcription des passages dont le lot 6b-2 (le passage unique du backtest) a
besoin : **quand une observation de `NFCI` devient-elle publique ?**
`stress_signal_as_of` n'a pas de défaut pour ce délai, exprès : il se cite.
Le reste de la page n'est pas transcrit.

| | |
|---|---|
| page | « National Financial Conditions Index (NFCI) — Current Data » |
| URL | `https://www.chicagofed.org/research/data/nfci/current-data` |
| téléchargée le | 2026-11-15, depuis le poste de Daoudi (pilote local) |
| SHA-256 du HTML reçu | `ef07a1191cdc774c57e50b4a7ebf4aa0aef1e0395e46ddc3fa4014598fa5a311` (80 227 octets) |
| date que la page se donne | « Updated: 1/5/2022 » (pied de page) |

**Le HTML n'est pas déposé** : c'est une page web, pas un document, et son
empreinte ne survivra pas à la prochaine mise à jour des chiffres qu'elle
affiche. Les deux phrases utiles sont recopiées mot pour mot ; la page se date
elle-même du 5 janvier 2022, donc la règle n'a pas bougé depuis au moins cette
date.

## 1. Le jour de publication

> The NFCI and ANFCI are updated on a weekly basis at 8:30 a.m. ET on
> Wednesday, and cover the time period through the previous Friday. When a
> federal holiday falls on a Wednesday or earlier in the week, the NFCI and
> ANFCI will be updated on Thursday.

**Ce qu'on en tire** : FRED date chaque observation du vendredi qui clôt sa
semaine (mesuré : les 2 914 observations de `NFCI`, 1971-01-08 → 2026-11-06,
tombent toutes un vendredi). Une observation datée du vendredi F est publiée le
mercredi F + 5, ou le jeudi F + 6 quand un férié tombe en début de semaine.
**Délai retenu : 6 jours, le pire cas cité** (`NFCI_PUBLICATION_LAG_DAYS` dans
`scripts/measure_backtest_passage.py`). À un vendredi de décision D, le
backtest lit donc l'observation de D − 7, jamais celle de D. Cas récent, par la
règle et non observé : l'observation du 2026-11-06 sort le jeudi 2026-11-12,
le mercredi 11 étant le Veterans Day.

## 2. Les révisions

> The history of the NFCI and the ANFCI can change from week to week depending
> on incoming data, data revisions, and changes in the estimated weight given
> each financial indicator, although these changes tend to be very small.

> Because they include a number of monthly and quarterly financial indicators
> that are regularly revised, revisions to the NFCI and ANFCI will tend to be
> more pronounced near the beginning of each month.

**Ce qu'on en tire** : le backtest lit le millésime COURANT de toute
l'histoire, pas ce qui était publié à chaque vendredi. La réserve de la Phase 0
(`docs/phase0/backtest-famille.md` §3, « les révisions de `NFCI` ») reste
ouverte : la page dit les révisions « très petites » sans les chiffrer ici, et
ALFRED, qui porte les millésimes, exige la clé FRED.
