# D20-1 — la règle par émetteur, éprouvée sur un panel neuf

Suite de `actions-fin-exercice.md` (D20-0, `#327`). La Phase 0 a montré que,
sur le chemin Yahoo, le nombre d'actions de fin d'exercice
(`shares_outstanding_end`) change de base chez 5 émetteurs sur 24 classes US
(Berkshire ×1 500, Biglari ~×11, Andina 1/6, Petrobras 1/2, Brown-Forman
doublé), plus Greif à 0,67 — et qu'une règle par EXERCICE ne tient pas : à 0,5
pile, Petrobras et Brown-Forman ont des exercices des deux côtés de la borne
pour le même défaut.

Protocole écrit et commité **avant** toute lecture au MCP (2026-11-17, pilote
local, réveil de 04:35 UTC). Script : `python -m scripts.measure_actions_fin_exercice_regle`,
qui relit sans réseau le gel `docs/phase0/actions-fin-exercice-regle-brut.json`
(panel neuf) et le gel de D20-0 (`actions-fin-exercice-brut.json`).

**Lu avant ce commit, et dit ici** : D20-0 en entier (ses 42 cotations et ses
chiffres). Aucun symbole du panel ci-dessous n'a été lu au MCP.

## 1. La règle mise à l'épreuve — fixée ici, avant la lecture

Sur le payload Yahoo de `/fundamentals/long`, par symbole :

- `R[t] = shares_outstanding_diluted[t] / shares_outstanding_end[t]`, pour
  chaque exercice où les deux sont servis et > 0 ;
- **si un seul `R[t]` sort de `[0,9 ; 1,1]`, toute la série
  `shares_outstanding_end` du symbole est retirée** (nommée, jamais redressée) ;
- un exercice sans moyenne diluée n'est pas contrôlé, et ne retire rien.

Bornes `[0,9 ; 1,1]` : écrites dans D20-0 §6.3 avant cette lecture, non
réglées ici.

## 2. Panel neuf — aucun des 42 de D20-0

Chemin Yahoo uniquement (symbole hors de `^[A-Z]{1,5}$`). Choisi pour
**chercher les séries saines que la règle retirerait** : un exercice où le
nombre d'actions bouge beaucoup sans changer de base.

- **N1 — fractionnements et regroupements récents** : `8035.T 6857.T 6758.T
  9983.T 4063.T SHOP.TO CNQ.TO BBD-B.TO RELIANCE.NS`.
- **N2 — émissions, rachats massifs, fusions, unifications de classes** :
  `SHEL.L ULVR.L LSEG.L BHP.AX STLAM.MI PRX.AS HLN.L GLEN.L`.
- **N3 — classes et préférentielles hors US** : `ATCO-A.ST ATCO-B.ST
  INVE-B.ST HM-B.ST CARL-B.CO MAERSK-B.CO VOW3.DE ROG.SW TECK-B.TO
  005935.KS`.
- **N4 — témoins ordinaires** : `MC.PA 2330.TW 0700.HK 9988.HK CBA.AX SIE.DE`.

33 symboles. `ticker_fundamentals_long(symbol)`, paramètres par défaut. On
garde par symbole `http_status`, `source`, `data.taxonomy`, et par exercice
`year`, `end`, `shares_outstanding_end`, `shares_outstanding_diluted`,
`shares_outstanding_basic`, `eps_diluted`, `net_income` — la forme du gel de
D20-0.

## 3. Ce qui départage une série saine d'un changement de base

Pour chaque exercice `t` hors `[0,9 ; 1,1]` d'un symbole retiré :

- `S[t] = shares_outstanding_diluted[t+1] / shares_outstanding_end[t]` — la
  moyenne de l'exercice SUIVANT contre la fin de celui-ci ;
- **`événement`** si `S[t]` est dans `[0,9 ; 1,1]` : le nombre de fin
  d'exercice était le vrai nombre dans la base de la cotation, la moyenne l'a
  rattrapé (émission, rachat, fusion en cours d'année) ;
- **`base`** si `S[t]` en sort : le nombre de fin d'exercice ne rejoint jamais
  la moyenne, c'est une autre unité (le cas des 6 émetteurs de D20-0, vérifié
  sur leurs chiffres avant ce commit : Brown-Forman 2025 donne `S` ≈ 0,49) ;
- **`indéterminé`** si l'exercice `t+1` n'est pas servi avec sa moyenne.

Un symbole retiré est un **faux positif** si tous ses exercices hors bande sont
`événement` ; un **défaut** s'il en a au moins un `base` ; **indéterminé**
sinon. Contrôle annexe, nommé et non décisif : `(résultat net / BPA dilué) /
moyenne diluée` (C5 de D20-0), pour dire si c'est la MOYENNE qui a changé de
base.

## 4. Critères et décision, écrits d'avance

- **K1 — faux positifs sur le panel neuf.** Nombre de symboles retirés classés
  faux positifs.
- **K2 — rejeu sur D20-0.** La règle appliquée aux 42 cotations figées doit
  retirer exactement les 8 symboles des 6 émetteurs nommés (`BRK-B`, `BH-A`,
  `AKO-A`, `AKO-B`, `PBR-A`, `BF-A`, `BF-B`, `GEF-B`) et aucun autre.
- **K3 — marge.** Pire écart par symbole (`max |ln R|`) des symboles NON
  retirés, et nombre de symboles dont le pire `R` tombe dans `[0,8 ; 0,9[` ou
  `]1,1 ; 1,25]` (près de la borne). Informatif.

Décision :

- **K1 = 0 et K2 tenu** → la règle est ouverte pour **D20-2** telle quelle :
  retrait de toute la série de fin d'exercice du symbole, nommé dans
  `coverage` (valeurs servies par Yahoo, moyennes, rapports), jamais redressé,
  sans liste de symboles. Les indéterminés sont nommés dans la PR de D20-2.
- **K1 ≥ 1** → la règle n'est **pas** ouverte. Chaque faux positif est nommé.
  D20-2 se borne à NOMMER l'écart (rapport par exercice dans `coverage`, sans
  rien retirer) et à le dire dans la description de l'outil.
- **K2 non tenu** → le script ou le gel de D20-0 est faux : on s'arrête et on
  le dit, aucune décision.

## 5. Résultats (lus au MCP le 2026-11-17 entre 04:38:47 et 04:40:11 UTC, après le commit `c13849d`)

`python -m scripts.measure_actions_fin_exercice_regle` (sortie 0) relit
`docs/phase0/actions-fin-exercice-regle-brut.json` ; résultat dans
`docs/phase0/actions-fin-exercice-regle.json`.

**Comment les chiffres ont été figés.** Les 33 réponses sont arrivées EN LIGNE,
sans réessai : trois agents ont recopié les champs du §2, chacun relisant son
fichier contre la réponse reçue. Un exercice n'est gardé que si l'un des cinq
champs y est servi (trois années écartées qui ne portaient que d'autres postes :
`8035.T` 2022, `SHOP.TO` 2021, `ULVR.L` 2021, plus `LSEG.L` et `GLEN.L` 2021,
`9988.HK` 2022). Recoupement interne : pour les trois symboles retirés,
`(résultat net / BPA) / moyenne diluée` retombe à 0,996-1,013 — trois nombres
recopiés séparément qui se tiennent.

- **Servis** : 32/33, tous `yfinance`, `yfinance-normalised`. `ROG.SW` sort en
  404 « Ticker ROG.SW introuvable ».
- **Retirés par la règle : 3 symboles sur 32.**

  | symbole | exercice hors bande | `R` | `S` | classement | lecture |
  |---|---|---|---|---|---|
  | `005935.KS` (Samsung, préférentielle) | 2022, 2023, 2024 (2025 à 1,011) | 1,138 à 1,144 | 1,129 à 1,138 | **base** | fin d'exercice ~5,94-5,97 Md (le nombre des ordinaires), moyenne ~6,79 Md (ordinaires + préférentielles) : le nombre de fin d'exercice n'est ni celui de la cotation ni celui de l'émetteur |
  | `PRX.AS` (Prosus) | 2023 | 0,680 | 0,641 | **base** | 4 042 802 560 en fin d'exercice, 2 750 274 287 en moyenne, 2 592 606 455 l'année suivante : le nombre ne rejoint jamais la moyenne (année du dénouement des participations croisées avec Naspers — non jugé ici) |
  | `BBD-B.TO` (Bombardier B) | 2025 | 0,540 | — | **indéterminé** | 186 068 555 en fin d'exercice contre 100 491 000 en moyenne, 98 646 873 un an plus tôt ; exercice 2026 pas encore servi |

- **K1 — faux positifs : 0.** Aucun symbole retiré n'a d'exercice `événement`.
  Les fractionnements (`8035.T`, `6857.T`, `6758.T`, `9983.T`, `4063.T`,
  `SHOP.TO`, `CNQ.TO`, `RELIANCE.NS`), les unifications et grosses opérations
  (`SHEL.L`, `ULVR.L`, `LSEG.L`, `BHP.AX`, `STLAM.MI`, `HLN.L`, `GLEN.L`) et
  les classes hors US (`ATCO-A/B.ST`, `INVE-B.ST`, `HM-B.ST`, `CARL-B.CO`,
  `MAERSK-B.CO`, `VOW3.DE`, `TECK-B.TO`) restent tous dans la bande : Yahoo
  ajuste fin d'exercice et moyenne ensemble.
- **K2 — rejeu sur D20-0 : tenu.** Les 8 symboles attendus, et eux seuls, tous
  classés `base` (les derniers exercices de `BRK-B`, `BH-A`, Andina, `PBR-A`,
  `GEF-B` `indéterminé`, faute d'exercice suivant).
- **K3 — marge.** Symboles gardés : pire `R` de 0,9931 (`SHOP.TO`) à 1,0749
  (`CBA.AX`), `max |ln R|` 0,072 ; **aucun** près de la borne. Le défaut le plus
  proche de la borne est `005935.KS` à 1,138 : 3,8 points au-delà.

## 6. Ce que la mesure décide (règle du §4 appliquée)

1. **K1 = 0 et K2 tenu : la règle est ouverte pour D20-2**, telle qu'écrite au
   §1 — un exercice hors `[0,9 ; 1,1]` retire toute la série
   `shares_outstanding_end` du symbole sur le chemin Yahoo, nommée dans
   `coverage` (valeurs servies, moyennes, rapports), jamais redressée, sans
   liste de symboles.
2. **Les indéterminés sont nommés** : `BBD-B.TO` 2025 (aucun exercice suivant
   pour dire si c'est une émission) ; la règle le retire quand même, c'est le
   prix — si 2026 rattrape 186 M, ce sera un faux positif, et la PR de D20-2
   le dit.
3. **Le défaut déborde les classes US** : 2 émetteurs hors US de plus
   (Samsung préférentielle, Prosus), sur un panel qui ne visait pas à les
   trouver. Sur les deux panels : 11 symboles de 9 émetteurs retirés sur 72
   cotations servies (40 + 32), dont un indéterminé, aucune série saine
   retirée.
4. **Ce que la mesure ne dit pas** : un panel de 32 ne prouve pas l'absence de
   faux positif ailleurs ; une émission de plus de 10 % tard dans l'exercice
   serait retirée à tort l'année même — aucune n'est apparue ici, y compris sur
   les opérations les plus lourdes choisies pour ça.
