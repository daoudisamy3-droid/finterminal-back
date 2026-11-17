# Phase 0 de R48-0 — le profil de volatilité intrajournalier

Feuille : « Profil de volatilité intrajournalier (saisonnalité horaire) », P3,
Fiche ticker › Risque. Source annoncée : `/ohlcv` `1hour` (back `#167`),
Andersen & Bollerslev (1997). La feuille affirme deux choses à vérifier ici :
la saisonnalité de la VOLATILITÉ tient hors échantillon, le biais de DIRECTION
non ; la profondeur est limitée à 5 mois, comme l'horaire servi.

**Ce protocole est commité et poussé AVANT toute lecture du panel.** Aucune
barre horaire n'a été lue pour ce lot avant ce commit. Ce que le dépôt savait
déjà vient de `docs/phase0/ohlcv-intraday-hourly.md` (2026-10-17) et de la
description de `ticker_ohlcv` : 5 mois tiennent sous le plafond MCP sur tout
le panel de six titres, la barre horaire n'est pas ajustée des dividendes,
elle l'est des splits, la dernière barre de New York est tronquée (15:30 pour
une cloche à 16:00), et le volume de la première barre vaut souvent 0 hors US.

## 1. Panel et lecture

Dix cotations, fixées ici, sur cinq places : les six de la Phase 0 horaire
(`MPWR`, `AAPL`, `RIO.L`, `BHP.AX`, `6525.T`, `AIXA.DE`) et quatre lignes du
portefeuille cotées à New York (`EOG`, `CRWD`, `NVO`, `TMDX`).

Lecture : `ticker_ohlcv(symbol, period="5mo", timeframe="1hour")` par le MCP
FinTerminal (l'API de production n'est pas joignable d'un script), gel réduit
dans `docs/phase0/volatilite-horaire-brut.json` : horodatage tel que servi
(avec son décalage), `open`, `close`, `source`, `partial_candles`, taille du
payload. La barre nommée en cours par `partial_candles` est écartée, et c'est
compté.

## 2. Ce qui se calcule

- **Séance** : la date LOCALE de la barre, lue sur le décalage servi (jamais
  UTC). **Case horaire** : l'heure locale de début de la barre (`HH:MM`). Le
  passage à l'heure d'hiver ne doit donc pas déplacer les cases — compté au
  §4 (cases distinctes en heure locale contre en UTC).
- **Rendement d'une barre** : `ln(close / close de la barre précédente de la
  MÊME séance)` ; pour la première barre d'une séance, `ln(close / open)`. Le
  saut de nuit (`ln(open / close de la veille)`) n'entre dans AUCUNE case : il
  est mesuré à part (rapport médian saut de nuit / |rendement| de la première
  case), parce qu'il mêlerait une nuit entière à une heure.
- **Profil** : par case, la moyenne de `|r|` (statistique A) et la racine de
  la moyenne de `r²` (statistique B). Une case n'est gardée que si elle porte
  au moins **40** observations.
- **Moitiés** : les séances, rangées dans l'ordre chronologique, coupées en
  deux moitiés de même nombre (la séance du milieu, s'il y en a une impaire,
  va à la seconde). Les deux profils se calculent sur les seules cases gardées
  dans les DEUX moitiés (20 observations au moins par moitié).

## 3. Critères, fixés d'avance

- **C1 — profondeur** : au moins **60** séances et au moins **5** cases
  gardées, sur au moins **8 cotations sur 10**.
- **C2 — stabilité hors échantillon** (la volatilité) : corrélation de rang
  de Spearman entre le profil de la première moitié et celui de la seconde
  **≥ 0,6** sur au moins **8 cotations sur 10**, pour la statistique retenue
  (C6). En témoin, la case la plus agitée de la première moitié est-elle dans
  les deux plus agitées de la seconde ? (relevé, pas critère).
- **C3 — le profil n'est pas plat** : test de Kruskal-Wallis des `|r|` par
  case sur toutes les séances, **p < 0,01** sur au moins **8 cotations sur
  10** ; et le rapport case la plus agitée / médiane des cases est servi.
- **C4 — la direction ne tient pas** (la seconde affirmation de la feuille,
  qui décide de ce qu'on NE sert PAS) : même Spearman entre moitiés sur la
  moyenne SIGNÉE de `r` par case. Si elle est **≥ 0,6** sur 8 cotations sur
  10, la feuille est fausse sur ce point et c'est écrit ; sinon, aucune
  moyenne signée n'est servie.
- **C5 — taille** : le bloc du profil d'une cotation (par case : heure, `n`,
  statistique retenue, plus la séance de début et de fin et le compte des
  séances) pèse **≤ 2 048 octets** en JSON compact, sur le panel entier.
- **C6 — quelle statistique** : est retenue celle des deux (A, B) dont la
  MÉDIANE des Spearman de C2 sur le panel est la plus haute ; à moins de
  **0,05** d'écart, A (moins sensible aux sauts isolés).

**Règle de décision.** C1, C2, C3 et C5 tenus : R48-1 code le profil (back),
puis R48-2 l'affiche (front). Un seul tombé : on n'écrit pas une ligne dans
`app/`, le constat est écrit ici et la ligne R48 se ferme ou se redécoupe
selon ce qui est tombé.

## 4. Relevés hors critère, nommés d'avance

- la case tronquée de fin de séance (New York 15:30) : son `|r|` moyen à côté
  des autres, puisqu'elle couvre 30 minutes et non 60 ;
- le saut de nuit rapporté à la première case ;
- les cases distinctes en heure locale contre en UTC (changement d'heure du
  2026-10-25 en Europe, du 2026-11-01 à New York) ;
- le nombre de barres écartées comme en cours.

## 5. Résultats

Lu le **2026-11-17 entre 17:25 et 17:30 UTC** (New York en séance, les autres
places fermées), dix appels au MCP, tous `200`, `source: yfinance`, de 98 213
(6525.T) à 184 531 octets (AIXA.DE). Réponses enregistrées par le client puis
réduites dans `volatilite-horaire-brut.json` ; mesure rejouable hors réseau :
`python -m scripts.measure_volatilite_horaire` → `volatilite-horaire.json`.

### 5.1 Les critères

| Critère | Seuil | Mesuré | Verdict |
|---|---|---|---|
| C1 profondeur | ≥ 60 séances, ≥ 5 cases, 8/10 | **10/10** : 101 à 110 séances, 7 à 9 cases, aucune case écartée | tenu |
| C2 stabilité (A) | Spearman ≥ 0,6, 8/10 | **10/10**, de 0,679 (MPWR, NVO) à 0,964 (BHP.AX, CRWD), médiane **0,845** | tenu |
| C3 non plat | Kruskal-Wallis p < 0,01, 8/10 | **10/10**, p de 6,3·10⁻⁹ (BHP.AX) à 1,1·10⁻²⁸ (CRWD) | tenu |
| C4 direction | Spearman signé ≥ 0,6, 8/10 | **1/10** (AAPL 0,75), médiane **0,018**, cinq négatifs jusqu'à −0,75 | la direction ne tient pas : la feuille a raison |
| C5 taille | ≤ 2 048 o | **562 o** au plus (RIO.L, AIXA.DE, neuf cases) | tenu |
| C6 statistique | médiane des Spearman | A **0,845** contre B **0,742** | **A**, moyenne de \|r\| |

**Décision (règle du §3) : C1, C2, C3 et C5 tenus — R48-1 code le profil.**
Statistique servie : la moyenne de `|r|` par case. Aucune moyenne signée
n'est servie (C4), et le texte servi ne parle que d'amplitude.

### 5.2 Les profils (statistique A, en % par barre)

| Cotation | case la plus agitée | rapport à la médiane | Spearman A | B | signé |
|---|---|---|---|---|---|
| MPWR | 09:30 (1,72) | 2,84 | 0,679 | 0,643 | −0,571 |
| AAPL | 09:30 (0,85) | 3,24 | 0,821 | 0,821 | 0,750 |
| RIO.L | 08:00 (1,44) | 4,48 | 0,917 | 0,733 | −0,517 |
| BHP.AX | 10:00 (0,50) | 1,93 | 0,964 | 0,750 | −0,036 |
| 6525.T | 09:00 (2,24) | 2,37 | 0,821 | 0,643 | 0,071 |
| AIXA.DE | 09:00 (1,28) | 1,99 | 0,833 | 0,783 | 0,383 |
| EOG | 09:30 (0,82) | 3,07 | 0,857 | 0,821 | 0,071 |
| CRWD | 09:30 (2,20) | 4,28 | 0,964 | 0,893 | −0,750 |
| NVO | 09:30 (0,78) | 2,56 | 0,679 | 0,536 | −0,536 |
| TMDX | 09:30 (2,03) | 3,09 | 0,893 | 0,643 | 0,214 |

**La case d'ouverture est la plus agitée sur les dix**, et la plus agitée de
la première moitié est dans les deux plus agitées de la seconde sur 10/10. Le
profil n'est pas qu'une ouverture : AIXA.DE remonte à 15:00 et 16:00 (0,98 et
0,97, l'ouverture de New York à 15:30 heure de Francfort), RIO.L à 14:00 (0,44,
même cause), 6525.T à 12:00 (1,08, la reprise après la pause de midi de Tokyo).
C'est ce que décrit Andersen & Bollerslev (1997) : une forme en U, déformée par
les ouvertures des autres places.

### 5.3 Relevés hors critère (§4)

- **Case tronquée de fin de séance** : New York 15:30 (30 minutes), Londres
  16:00, Francfort 17:00 (30 minutes chacune) ne sont pas plus basses que le
  milieu de séance (EOG 0,24 contre 0,27 à 13:30 ; AIXA.DE 0,55 contre 0,57 à
  12:00). Une demi-heure de clôture pèse une heure de milieu de séance : à
  **nommer** (`duration` de la case), jamais à renormaliser — la durée de la
  case se lit sur le calendrier de la place, pas sur la ligne servie.
- **Saut de nuit** : médiane du rapport saut de nuit / |r| de la première case
  de **0,42** (TMDX) à **2,54** (BHP.AX), au-dessus de 1 sur 7 cotations sur 10.
  Le mettre dans la première case la doublerait souvent : il reste à part.
- **Heure locale contre UTC** : 7 cases locales contre **8 en UTC** à New
  York, Sydney ; 9 contre **10** à Londres et Francfort ; 7 contre 7 à Tokyo
  (pas de changement d'heure). Ranger en UTC créerait une case fantôme à chaque
  changement d'heure : **la case se lit en heure locale**, sur le décalage servi.
- **Barre en cours** : 1 barre écartée sur chacune des six cotations de New
  York (en séance à la lecture), 0 ailleurs.
- **Bord de fenêtre, non prévu au protocole** : la fenêtre de 5 mois s'ouvre
  en cours de séance à New York (première barre 2026-06-17 11:30) et à Sydney
  (2026-06-17 15:00) ; cette première barre est comptée dans sa case comme une
  ouverture (`ln(close / open)`), 1 observation sur ~107. R48-1 doit écarter la première
  séance quand elle ne commence pas à l'ouverture de la place.

### 5.4 Ce que R48-1 doit porter

Un bloc par cotation : la fenêtre (première et dernière séance, nombre de
séances), par case l'heure locale de début, `n` et la moyenne de `|r|` ; le
saut de nuit servi à part ; la case tronquée nommée ; la barre en cours et la
première séance incomplète écartées et comptées ; une case sous 40
observations retirée et nommée ; aucune moyenne signée, aucun mot « meilleure
heure pour acheter ». Calcul sur la série `1hour` déjà servie (5 mois), aucune
source neuve, aucune table.
