# Exceljet — FV, PMT, NPER et leurs exemples d'épargne (lu le 2026-11-18)

Méthode de la feuille R64 (« Simulateur d'objectif »). Pages téléchargées le
2026-11-18 entre 11:24 et 11:27 UTC par `curl` depuis le poste (HTTP 200), auteur Dave
Bruns (Exceljet). Les pages ne portent pas de date de mise à jour lisible dans
le texte ; leur pied de page dit « © 2012-2026 Exceljet ». Seuls les passages
utilisés sont transcrits ; la méthode est publique, aucun code n'est repris.

| page | URL | octets | SHA-256 |
|---|---|---|---|
| FV | https://exceljet.net/functions/fv-function | 46 983 | `812af72897632904c4b667d307ad3910884429959d6b1a95f5a50348722caeaa` |
| PMT | https://exceljet.net/functions/pmt-function | 44 874 | `bbbd141978ed4a32514a33f73f59b7ad82a3367ed7c088f406eed87a512599e8` |
| NPER | https://exceljet.net/functions/nper-function | 41 691 | `9628ccab7a6f517804e56f2b17c3e7b0a3dc4437e9b6f1daffdc53ebbade457a` |
| épargne mensuelle | https://exceljet.net/formulas/monthly-savings-needed-to-reach-goal | 58 969 | `77f491c32371fa26f87437b1f4ed754bed689f1fa4a5e7c118a268559540a0f0` |
| durée | https://exceljet.net/formulas/time-needed-to-reach-savings-goal | 57 796 | `19ea9f20075187aaa113a23cab6c9932b697c4d0a72584afd6a871e07853edd1` |
| intérêts composés | https://exceljet.net/formulas/calculate-compound-interest | 45 938 | `e4736e3fdacd6e03160b1d8ae97c08d496c99b1a9c3c2ab780d3189092fa07fd` |
| valeur future d'une rente | https://exceljet.net/formulas/future-value-of-annuity | 41 659 | `aeae43fff9fb3bdad88cdfb0523be16c5c0051df43b453afcbe15667ed1ff7e0` |

Les trois pages de fonctions renvoient elles-mêmes à « Monthly savings needed
to reach goal » et « Time needed to reach savings goal » pour leur exemple
d'épargne : c'est là que sont les chiffres.

## Syntaxe (pages de fonctions)

- `=FV(rate, nper, pmt, [pv], [type])` — « pmt … Must be entered as a negative
  number » pour un versement ; « type … 0 = end of period, 1 = beginning of
  period. Default is 0. »
- `=PMT(rate, nper, pv, [fv], [type])` — « PMT also works in the other
  direction, to calculate the deposit needed each period to reach a savings
  target. »
- `=NPER(rate, pmt, pv, [fv], [type])` — « NPER also works for a savings plan,
  to calculate how many months it will take to reach a goal. »
- « Units for rate and nper must be consistent … use 12%/12 (annual rate/12 =
  monthly interest rate) ».

## La convention de taux (page « épargne mensuelle »)

> Note: dividing the annual rate by 12 treats 5% as a nominal annual rate,
> which is the convention used by most savings calculators. Compounded monthly,
> 5%/12 works out to an effective annual return of about 5.12%, which you can
> confirm with =EFFECT(C7,12). If your 5% is already an effective annual rate,
> use =NOMINAL(C7,12)/12 for the monthly rate.

## Les exemples chiffrés transcrits

Objectif 60 000 $, départ 10 000 $, 5 % par an, mensuel (`taux/12`) :

- `=PMT(C7/12,C6*12,C8,-C5)` sur 5 ans → **693,56** ; `=PMT(C7,C6,C8,-C5)`
  (annuel) → **8 548,74** ; signes inversés `=PMT(C7/12,C6*12,-C8,C5)` →
  **−693,56** ; départ 0 → **882,27** ; taux 0 → **833,33** ; `type` 1 →
  **690,68** ; table 2 %, 4 %, 6 %, 8 %, 10 % → **776,39 · 720,83 · 666,64 ·
  613,82 · 562,35** ; 10 ans à 7 % → **230,54**.
- « if the starting balance will grow past the goal on its own, PMT returns a
  negative result ».
- `=NPER(C7/12,C6,C8,-C5)` avec 500 $ par mois → **78,26** mois ; départ 0 →
  **97,51** ; taux 0 → **100** ; `type` 1 → **78,01** ; signes inversés →
  **78,26** ; table 250, 750, 1 000, 1 500 $ → **129,6 · 56,2 · 43,8 · 30,5** ;
  à 7 % « about 6.0 years ».
- « if the starting balance is already larger than the goal, NPER returns a
  negative number, and if both the starting balance and the monthly savings are
  zero, NPER returns #NUM! ».
- « Always round up here, since rounding to the nearest month (78) would leave
  you short » (`ROUNDUP` → 79).
- « none of these formulas account for taxes, fees, or inflation ».

Intérêts composés : `=FV(0.05/12,10*12,0,-1000)` → « approximately **1647** ».

Rente : `=FV(7%,25,-5000,0,0)` → **316 245,19** ; `type` 1 → **338 382,35**.
