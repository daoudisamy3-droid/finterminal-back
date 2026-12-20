# Ratios et montants de `.info` quand la cotation et les comptes diffèrent de devise

Fichiers : `app/services/ratio_currency.py` (les ratios de `/ratios`) et
`app/services/info_amounts.py` (le bloc `amounts` à côté d'eux). Mesures :
`docs/phase0/ratios-devises.md` (D13) et `docs/phase0/info-normalisees.md`
(R9, `#274`).

- **Aucune conversion** (arbitrage `#266`) : ce qui mêle deux devises sort à
  `null`, avec la raison.
- Sur une cotation dont la devise (pence ramenés) diffère de celle des comptes,
  ou quand l'une manque, huit ratios sont retirés : les deux PER, cours sur
  actif net, cours sur ventes, les deux ratios de valeur d'entreprise, rendement
  et taux de distribution. Les marges, ROA, ROE, dette, liquidité, PEG et bêta
  restent servis. Prix nommé : le PER de NVO disparaît alors qu'il n'était faux
  que de quelques pour cent.
- Le **flux libre** (`freeCashflow`) ne vient pas de `.info` (D229) : c'est le flux
  d'exploitation moins les investissements des comptes déposés à la SEC, sur douze
  mois prouvés, en dollars. Le `freeCashflow` de Yahoo, son « Levered Free Cash
  Flow », est servi à côté sous `leveredFreeCashflow`.
  `docs/phase0/flux-libre-douze-mois.md`.
- EBITDA, flux libre de Yahoo, dette et trésorerie sont dans la **devise des
  comptes** et servis avec elle. La valeur d'entreprise n'est servie que si les deux devises
  coïncident : sinon Yahoo additionne les deux sans convertir.
- Le flottant est servi en nombre d'actions seul, **sans part flottante** : sur
  RIO il dépasse le nombre d'actions que Yahoo compte.
