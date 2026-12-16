# D209 — à l'ouverture d'une place, la séance de la veille manque aux lignes

Sonde : `scripts/measure_seance_manquante.py`, critères poussés avant lecture
(`a8c31044`). Gels : `docs/phase0/veille-indices.json` (D145, 3 729 lectures) et
`docs/phase0/seance-manquante.json` (un an de lignes, 33 indices, lu le
2026-12-16 à 02:20 UTC).

    python -m scripts.measure_seance_manquante fige   # réseau
    python -m scripts.measure_seance_manquante        # verdict, hors réseau

## Le défaut

Quand une place d'Asie-Pacifique ouvre, Yahoo retire la ligne quotidienne de la
veille. « 5 séances plus tôt » tombe alors six séances plus tôt. Vu en production
le 2026-12-16 à 02:18 UTC sur les quatre indices d'Asie-Pacifique servis.

| lu à 02:20 UTC | 5 séances, servi | complété | 1 mois, servi | complété |
|---|---|---|---|---|
| `^KS11` (Séoul) | −6,778 % | **−5,581 %** | −6,111 % | **−2,612 %** |
| `^N225` (Tokyo) | −4,576 % | **−3,520 %** | −5,843 % | **−6,340 %** |
| `^AXJO` (Sydney) | −4,705 % | **−4,165 %** | −4,142 % | **−3,745 %** |
| `^HSI` (Hong Kong) | −3,565 % | **−3,095 %** | −7,991 % | **−8,441 %** |

**Durée** : le trou est là de l'ouverture jusqu'à la dernière lecture, à chaque
nuit lue — cinq heures à Wellington, trois à Sydney, deux à Tokyo et Séoul. Sa
fin n'a pas été vue. **Où** : quatorze indices d'Asie-Pacifique, aucun d'Europe
ni d'Amérique ; mais l'ouverture de l'Europe (08:00 UTC) n'a jamais été lue.

## Les critères

| critère | mesuré | état |
|---|---|---|
| P1, 0 séance posée fausse | 228 justes, 58 fausses, **toutes sur `^NZ50`** | **échoue** |
| P2, au moins 50 sur 5 indices | 228 sur 14 | passe |
| P3, refus ≤ 2 % | 3 sur 289 | passe |
| P4, aucune ligne un jour fermé au calendrier | `^VIX`, trois jours fériés de New York | **échoue** |

P1 et P4 échouent tels qu'écrits, et le code est livré quand même, pour deux
raisons précises :

- **`^NZ50` n'est pas servi.** Yahoo y récrit les clôtures après coup (vu à
  D145 : 14 045,18 puis 14 091,78 pour le 08/12). La règle ne s'applique qu'aux
  treize indices servis (`INDEX_CALENDARS`) : **99 séances posées, 99 justes**,
  un refus. Ces 99 viennent de quatre indices seulement.
- **`^VIX` a des lignes EN PLUS**, pas en moins. La règle ne cherche qu'une
  séance absente ; un trou un de ces jours-là ne serait pas vu, rien de faux ne
  serait posé.

## La règle codée

Indices servis seulement. Les séances de la place viennent du calendrier
(`exchange_calendars`, déjà dans le dépôt, aucun appel réseau).

- une séance manque, et la veille officielle est confirmée par le pourcentage
  publié : la veille est posée à sa date, `filled_session` le dit ;
- plusieurs manquent, ou la veille n'est pas confirmée : performances sur 5 et
  22 séances à `null`, `performance_unavailable_reason:
  "previous_session_missing"` ;
- la veille confirmée EST la dernière ligne : rien ne change. La règle candidate
  refusait ce cas ; changée **après lecture**, parce que le calendrier ouvre
  Séoul le 2026-07-17, jour où KRX a fermé, et qu'un typhon ferme Hong Kong sans
  prévenir. Prix : à l'ouverture de Shanghai (non servi), dix minutes fausses.

Rejouée par le vrai code sur les 1 469 lectures servies du gel de D145 : 95
séances posées et justes, 1 refus, 1 373 inchangées ; cours, variation du jour et
veille identiques sur les 1 469.

## Ce que ça ne corrige pas

- **Un trou plus ancien que la veille.** `^STOXX50E` n'a pas les séances des
  2026-01-02, 2026-05-14 et 2026-05-25 (calendrier de Francfort) : trois sur un
  an, aucune dans la fenêtre d'un mois à cette date. Rien ne les signale.
- La performance depuis janvier et les extrêmes d'un an : une séance de plus n'y
  change rien hors du tout début d'année.
