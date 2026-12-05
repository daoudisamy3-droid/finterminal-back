# Phase 0 de D97 — la part détenue par les dirigeants, servie sur les titres américains

Rejouable : `python -m scripts.measure_part_dirigeants` (relit le gel) ;
`--fetch` relit Yahoo et la SEC depuis le poste.

## 1. Le défaut, mesuré le 2026-12-05 vers 13:30 UTC

`ticker_tear_sheet` lit `insiders_pct` dans `ticker_profile`. Sur les titres
américains ce profil est servi par FMP, qui ne porte pas ce chiffre : la fiche
écrit `null` / `not_served_by_source` sur 9 titres américains sur 9
(`app/services/tear_sheet.py`, `_profile`, clé `None`). Yahoo le publie
(`heldPercentInsiders`), dans le même relevé `info` que `/holders` lit déjà
pour la part des institutions.

## 2. Protocole — fixé AVANT la lecture

**Panel (choisi par une règle, pas à la main)** : les positions ouvertes de
`portfolio_summary` (`RIO`, `AIXA.DE`, `EOG`, `TMDX`, `TTAN`), les titres de
`watchlist` (`NAVN`, `6525.T`, `RS`, `MPWR`, `KEX`, `ARDX`), et le premier
pair servi par `ticker_peers` pour chacun (`BGL`, `ELG.DE`, `OXY`, `AXGN`,
`ACIW` — premier pair de `TTAN` et de `NAVN` —, `285A.T`, `RGLD`, `ADI`,
`MATX`, `OLMA`), lus au MCP le 2026-12-05. 20 titres (compte corrigé à la
lecture : 11 sujets et 10 pairs distincts font **21**). `AIXA` (doublon de
cotation de `AIXA.DE`) n'entre pas.

**La route qui servira le chiffre** : `/holders` (`ticker_holders`). Elle
lit déjà `yfinance.get_info` pour `heldPercentInstitutions` ; la part des
dirigeants sort du MÊME relevé, au même instant, avec la même convention
d'unité que sa voisine (pourcentage, `× 100`). La fiche relit alors ses deux
chiffres d'actionnariat dans un seul outil, sur tous les marchés, au lieu
d'un chiffre qui dépend de la source qui a répondu au profil.

**P1 — couverture** : `heldPercentInsiders` publié sur au moins 15 des
20 titres, et sur au moins 8 des 10 titres américains du panel
hors ADR (`RIO`, `BGL` sont des émetteurs étrangers cotés à New York).

**P2 — bornes** : une valeur recevable est un nombre fini entre 0 et 1
inclus. Hors bornes → la route la sert `null` avec sa raison, jamais bornée
ni corrigée. Le nombre de valeurs hors bornes est compté ; une seule suffit à
écrire la garde.

**P3 — témoin** : la définition de Yahoo n'est pas publiée avec le chiffre.
Sur `EOG`, `RS` et `KEX`, la ligne « all directors and executive officers as
a group » du tableau de propriété du dernier DEF 14A (17 CFR 229.403) est
relue, et comparée. Concordance : écart au plus de 2 points de pourcentage,
OU rapport entre 0,5 et 2 (les deux dates diffèrent ; une part sous 1 % se
publie souvent `*`, alors seul l'ordre « moins de 1 % » est comparé).
**Deux témoins sur trois doivent concorder**, sinon on ne sert pas : le
chiffre ne serait pas ce que son libellé dit, et la ligne passe `BLOQUÉ`.

**P4 — même relevé** : `heldPercentInstitutions × 100` doit égaler, au
centième, `aggregate.institutional_ownership_pct` servi par `ticker_holders`
sur au moins un titre relu au MCP le même jour — preuve que la route lit
bien le relevé mesuré ici.

## 3. Résultats — lus le 2026-12-05 à 13:37 UTC (yfinance 0.2.66, edgartools 5.49.0)

Gel : `part-dirigeants-brut.json` ; analyse : `part-dirigeants.json`.

| critère | mesure | verdict |
|---|---|---|
| P1 couverture | 21 / 21 publiés, 15 / 15 américains hors ADR | **passe** |
| P2 bornes | 0 valeur hors de [0, 1] | la garde s'écrit quand même (`out_of_bounds`) |
| P3 témoin | 3 / 3 concordent | **passe** |
| P4 même relevé | KEX 104,002 au gel contre 103,99 servis (non caché, ≈ 8 min plus tard) ; NAVN 72,589 contre 72,568 (caché) | **échoue à la lettre** (écart de 0,01 à 0,02 point) |

Valeurs (en %) : RIO 0,018 · AIXA.DE 1,598 · EOG 0,285 · TMDX 3,698 ·
TTAN 7,367 · NAVN 20,223 · 6525.T 4,993 · RS 0,418 · MPWR 3,573 · KEX 0,77 ·
ARDX 2,986 · BGL 35,234 · ELG.DE 47,926 · OXY 26,807 · AXGN 1,942 ·
ACIW 1,272 · 285A.T 10,446 · RGLD 0,265 · ADI 0,257 · MATX 1,768 · OLMA 1,762.

Témoins (proxy DEF 14A, ligne du groupe, transcrite depuis le gel et
vérifiée mot pour mot par le script) :

- **EOG** (proxy du 2026-03-27) : « had total ownership of approximately
  0.2% » (0,1 % en propriété au sens strict) — Yahoo 0,285 %.
- **RS** (2026-04-02) : « 204,474(13) * * Less than 1% » — Yahoo 0,418 %.
- **KEX** (2026-03-06) : 431 609 actions, « No percent of class is shown for
  holdings of less than 1% » — Yahoo 0,77 %.

P4 : la lettre du critère (« au centième ») était trop stricte pour un
chiffre que Yahoo révise entre deux lectures et que la route garde sept
jours. Ce que P4 devait prouver, la route le prouve par son code :
`app/services/holders.py`, `_fetch_yfinance_block`, lit
`info.get("heldPercentInstitutions")` dans le même `get_info` que la sonde.
Écrit ici plutôt que réécrit dans le protocole.

## 4. Ce que la lecture a trouvé hors protocole — dit comme tel

**Le chiffre de Yahoo n'est pas « les dirigeants ».** OXY sort à 26,807 %,
BGL à 35,2 %, ELG.DE à 47,9 % : aucun groupe de dirigeants d'une grande
société américaine ne détient un quart du capital. Contre-témoin relu dans le
proxy d'OXY (2026-03-19, `0001628280-26-019816`), transcrit et vérifié par
le script :

- « executive officers and directors as a group (17 persons) … 4,926,491 »
  actions, soit ≈ 0,5 % du capital ;
- « Warren E. Buffett and affiliated entities(1) 348,853,373 32.43% ».

Yahoo compte donc dans ses « insiders » les actionnaires de plus de 10 %
(Berkshire), au sens de la section 16 de l'Exchange Act. Les trois témoins de
P3 n'en ont pas, d'où leur concordance. Le chiffre reste servable — c'est ce
que Yahoo publie, et le libellé de l'écran (« Détenu par les dirigeants »)
le décrivait déjà mal sur les titres non américains servis par le profil
Yahoo (ELG.DE). Décision :

1. `/holders` sert `aggregate.insiders_ownership_pct` (pourcentage), sa
   source et sa raison d'absence ; la description de l'outil dit ce qu'il
   compte, OXY à l'appui ;
2. la fiche lit `insiders_pct` dans `ticker_holders` sur tous les marchés,
   `unit: percent`, `nature: insiders_incl_large_holders` ;
3. le libellé de l'écran se corrige au front (ligne `F71` de la file) :
   « Détenu par les initiés », avec la phrase qui dit que les gros
   actionnaires y entrent.
