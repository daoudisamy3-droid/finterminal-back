# R151 — l'indice El Niño de la NOAA : deux indices, et la règle du seuil mesurée

Lot **P22-2**. La Phase 0 de la source est R108
(`docs/phase0/r108-offre-demande-physique.md`, « C3 » : 23 075 octets, sans
clé, DJF 1950 → SON 2026, 922 observations). Cette note ne remesure pas la
source : elle consigne les **deux choses que R108 ne savait pas**, trouvées en
repartant de la page de la NOAA, et la mesure qui a tranché la seconde.

Rejouable : `python -m scripts.measure_r151_oni` (sortie 0 si la règle
retenue reproduit 100 % du tableau). Sources et passages transcrits :
`docs/sources/noaa-pns26-05-roni-2027-01-01.md`.

## 1. L'indice officiel n'est plus l'ONI, c'est le RONI

La page `https://www.cpc.ncep.noaa.gov/data/indices/` (lue le 2027-01-01) lie
DEUX fichiers de même forme :

| fichier | octets | colonnes | saisons | première → dernière | SON 2026 |
|---|---:|---|---:|---|---:|
| `oni.ascii.txt` | 23 075 | `SEAS YR TOTAL ANOM` | 922 | DJF 1950 → SON 2026 | **+2,73** |
| `RONI.ascii.txt` | 14 768 | `SEAS YR ANOM` | 922 | DJF 1950 → SON 2026 | **+2,15** |

La NOAA a fait du **RONI (Relative ONI) l'indice officiel au 2026-02-01** (NWS
Public Information Statement 26-05, du 2026-01-13) et garde l'ONI « pour la
continuité ». R108 ne connaissait que l'ONI. Les deux divergent de 0,58 °C sur
la dernière saison : servir l'un sous le nom de l'autre serait faux.

**Décision** : les deux sont servis, jamais mêlés ; `roni` par défaut, marqué
`official: true`, l'ONI marqué `official: false`. Aucun sentinelle (`-99.9`)
dans aucun des deux, aucune saison manquante, 76 ou 77 de chaque.

## 2. Le seuil se lit sur la valeur arrondie au dixième

La règle publiée : ±0,5 °C, et un épisode = au moins cinq saisons consécutives.
Elle ne dit pas à quelle précision. Le fichier a deux décimales, le tableau
publié une seule.

**Critère fixé avant la mesure** : la règle retenue reproduit **100 %** des
cellules colorées du tableau ONI v6 (922 cellules, couleurs figées dans
`docs/phase0/climat-oni-tableau.json`).

| règle | cellules dont la couleur diffère du tableau |
|---|---:|
| A — valeur brute du fichier, ±0,5, cinq saisons | **42** |
| B — valeur arrondie au dixième (demie vers le haut), ±0,5, cinq saisons | **0** |

**B retenue.** 41 saisons de l'ONI valent entre 0,45 et 0,50 en valeur
absolue : c'est là que A se trompe (La Niña de 1954 ouverte en AMJ par le
tableau, à −0,48 ; A l'ouvre en JJA). La « demie vers le haut » est mesurée
sur les trois −0,45 (MAM 1976, 1988, 2006), que le tableau ne colore pas.

Trois valeurs **écrites** du tableau s'arrondissent autrement que B (0,95 →
0,9 en DJF 1964 et AMJ 2026, −0,85 → −0,9 en JFM 2021) : aucune n'est près du
seuil, et seule la valeur brute du fichier est servie.

**Limite** : la NOAA ne publie pas de tableau coloré du RONI. La même règle
lui est appliquée parce que la PIS 26-05 lui donne la même définition ; ce
n'est pas vérifié cellule par cellule.

## 3. L'âge

Une saison est datée par l'année de son mois central ; elle couvre jusqu'au
mois suivant (SON → novembre, NDJ 2025 → janvier 2026). La page dit « updated
by the 5th of each month ». Au 2027-01-01, la dernière saison (SON 2026)
couvre novembre 2026 : **deux mois** d'écart. La route sert ce dernier mois et
l'écart, sans seuil inventé de « retard » : la NOAA n'en publie pas.

## Branchement

Seconde étape du job quotidien `bis` (07:20 UTC) : **aucun service Railway
neuf**. Deux fichiers de moins de 25 Ko par jour. Jeu `climat_oni` dans
`/health`, seuil 3 jours sur le jour de la vérification, comme la BRI.
