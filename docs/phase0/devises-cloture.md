# D105-0 — la « clôture » quotidienne du change servie par Yahoo

Mesuré le **samedi 2026-12-05 à 21:06 UTC**, depuis le pilote local, sur les
10 paires de la page Marchés (`YAHOO_FOREX`, outil `markets_forex`), un an
d'historique. Rejouable :

    python -m scripts.measure_devises_cloture --fetch   # relit Yahoo et la BCE, fige le JSON
    python -m scripts.measure_devises_cloture           # relit le gel

Gel : `docs/phase0/devises-cloture.json` (barres quotidiennes ouverture /
clôture, lectures d'une heure retenues par jour, cotation officielle, fixings
BCE de sept devises). Les critères sont dans l'en-tête du script, **poussés
avant la première lecture** (`442bbb1`) ; aucun n'a été amendé.

D62-0 (`change-historique.md`) l'avait mesuré pour `EURUSD=X` seul et le
portefeuille lit déjà l'ouverture de la barre suivante ; la page Marchés lisait
toujours la « clôture ».

## Lectures

| | définition |
|---|---|
| R (référence) | clôture de la dernière barre d'une heure commencée avant 17:00 à New York le jour J |
| A (code d'avant) | « clôture » de la barre quotidienne J |
| C (règle du portefeuille) | ouverture de la barre quotidienne suivante |
| H (témoin de R) | barre d'une heure de 13:00 à Francfort, contre le fixing BCE du jour (14:15 : un quart d'heure d'écart) |

## Résultats (écarts absolus en %, 259 jours par paire)

| paire | barres plates | H médiane | A médiane / p90 / max | C médiane / p90 / max |
|---|---|---|---|---|
| EUR/USD | 85,8 % | 0,034 | 0,187 / 0,567 / 1,390 | 0,037 / 0,125 / 0,822 |
| GBP/USD | 88,1 % | 0,023 | 0,240 / 0,638 / 1,246 | 0,032 / 0,108 / 0,824 |
| USD/JPY | 75,0 % | 0,017 | 0,181 / 0,708 / 2,367 | **0,053** / 0,164 / 0,585 |
| USD/CHF | 78,8 % | 0,028 | 0,253 / 0,685 / 2,149 | **0,058** / 0,172 / 0,889 |
| USD/CAD | 94,6 % | 0,019 | 0,171 / 0,413 / 1,076 | 0,027 / 0,085 / 0,305 |
| AUD/USD | 70,1 % | 0,040 | 0,311 / 0,864 / 1,602 | **0,058** / 0,189 / 1,459 |
| NZD/USD | 70,9 % | 0,040 | 0,329 / 0,871 / 1,527 | **0,062** / 0,199 / 1,367 |
| EUR/GBP | 93,5 % | 0,015 | 0,115 / 0,339 / 0,764 | 0,029 / 0,075 / 0,167 |
| EUR/JPY | 82,0 % | 0,019 | 0,183 / 0,594 / 1,930 | 0,039 / 0,132 / 0,403 |
| EUR/CHF | 95,4 % | 0,021 | 0,151 / 0,392 / 1,329 | 0,038 / 0,099 / 0,406 |

« Barres plates » : |clôture − ouverture| < 0,02 % de l'ouverture. Contrôle sur
le gel de D103, sans nouvelle lecture : **indices 0 à 4,8 %, matières premières
0 à 12 %**, sauf le platine (`PL=F`, **68,9 %**, vu en passant, non mesuré
plus loin). Le défaut est propre au change.

## Ce que les critères tranchent

- **H passe, 10 / 10** (0,015 à 0,040 %) : les barres d'une heure sont de vrais
  cours, recoupés par un publicateur indépendant de Yahoo. La barre
  quotidienne, elle, est à 0,080 à 0,233 % du fixing (médianes).
- **K1 passe, 10 / 10** : A n'est une clôture sur aucune paire (médianes 0,115
  à 0,329 %, jusqu'à 2,37 % sur USD/JPY).
- **K2 tombe sur 4 paires** (USD/JPY, USD/CHF, AUD/USD, NZD/USD, médianes de
  0,053 à 0,062 % pour 0,05 exigés) : l'ouverture suivante, posée à minuit à
  Londres, deux heures après 17:00 à New York, n'est retenue pour aucune paire.
  **R est retenu** : une requête de plus par paire, mesurée à ~0,15 s pour
  ~6 200 barres d'un an.
- **R1 passe, 10 / 10** : avec R, la fonction de production déplace au moins une
  performance de 0,10 point ou plus sur chaque paire. Exemples : AUD/USD sur un
  mois −0,54 point, NZD/USD −0,52, EUR/USD sur 5 jours +0,31, USD/CHF sur un
  mois +0,31, plus bas d'un an d'USD/CHF −0,30 %. La position dans
  l'intervalle d'un an ne bouge que de 0 à 1,8 point.

## Règle appliquée (D105-1, même PR)

- paire de change (`instrumentType: CURRENCY`) : lignes de l'historique = R,
  du lundi au vendredi, `closes_basis: "last_hourly_bar_before_17h_new_york"` ;
- barres d'une heure illisibles : barres quotidiennes, nommées
  `closes_basis: "fx_daily_bar_near_open"` — jamais présentées comme des
  clôtures ;
- tout le reste (indices, matières premières) : `closes_basis: "daily_bar"`,
  aucune requête de plus ;
- la cotation officielle remplace toujours la ligne de sa séance (D59), et la
  règle du samedi (D103) lit désormais la même année d'heures au lieu d'une
  requête de cinq jours ;
- cache `markets` `v4`.

Vérifié en direct par le service après le code (samedi, vers 21:20 UTC) : les
10 paires sur `last_hourly_bar_before_17h_new_york`, courbe de 30 points,
instantané en 1,6 s ; l'or reste sur `daily_bar`.

## Les autres lecteurs des paires

| lecteur | ce qu'il lit | état |
|---|---|---|
| courbe et performance du portefeuille (`get_eurusd_daily_series`) | ouverture suivante (C) d'EUR/USD | C passe K2 sur EUR/USD (0,037 / 0,125) : inchangé |
| saisie datée d'une transaction | fixing BCE | inchangé |
| `get_eurusd_rate_current` | « clôture » du jour, repli du relevé sans heure | déjà nommée « ouverture » dans son code (D61) |
| équivalent en euro (`eur_equivalent`) | `regularMarketPrice` | non touché |
| `ticker_ohlcv("EURJPY=X")` | barres quotidiennes brutes : la « clôture » est l'ouverture | **non corrigé ici** : ligne D106 |

## Ce que ça ne fait pas

- `ticker_ohlcv` d'une paire de change sert toujours la barre quotidienne de
  Yahoo telle quelle (D106) ;
- le repli TwelveData n'est pas visé ;
- entre 17:00 et 19:00 à New York, la cotation officielle (datée à Londres)
  remplace encore la ligne du jour avec un cours de la séance suivante : deux
  heures par jour, non mesuré ;
- le platine n'est pas examiné.
