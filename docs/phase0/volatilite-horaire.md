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

*À remplir après la lecture, par `python -m scripts.measure_volatilite_horaire`.*
