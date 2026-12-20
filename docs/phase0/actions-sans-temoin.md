# D236-1 — le contrôle du nombre d'actions hors US sans son témoin

## 1. Protocole, écrit le 2026-12-20 vers 20:16 UTC, AVANT la lecture

**Question.** Yahoo ne sert plus la moyenne diluée d'actions
(`DilutedAverageShares`, relevé à D236). Or la règle de D20-2
(`yf_fundamentals.withhold_shares_end`) compare le nombre de fin d'exercice
(`Ordinary Shares Number`) à cette moyenne pour retirer une série comptée dans
une autre classe que celle cotée. Sans moyenne, « un exercice sans moyenne
diluée n'est pas contrôlé et ne retire rien » : la règle se tait-elle sur les
cotations qu'elle retirait ?

**Panel.** Les 33 cotations hors US de D20-1
(`docs/phase0/actions-fin-exercice-regle-brut.json`), choisies alors par une
règle et pas pour ce lot. Trois y étaient retirées : `005935.KS`, `PRX.AS`,
`BBD-B.TO`.

**Lecture.** La réponse brute de Yahoo (`fundamentals-timeseries`, annuel), sans
cache, pour `DilutedAverageShares`, `BasicAverageShares` et
`OrdinarySharesNumber` ; figée dans `docs/phase0/actions-sans-temoin.json`, puis
rejouée par la règle actuelle.

**Critères, fixés avant lecture.**

- **K1** : nombre de cotations qui ont au moins un point de moyenne diluée.
- **K2** : parmi les trois retirées en novembre, celles dont la série de fin
  d'exercice est servie aujourd'hui sans contrôle (bloc `None`, série non vide).
- **K3** : parmi les 33, celles dont la série de fin d'exercice sort sans
  contrôle.

**Décision écrite d'avance.** Si K1 = 0 et K2 ≥ 1, la règle « aucun exercice
contrôlable » ne doit plus servir la série : elle la retire et le dit
(`status: "unverifiable"`), sans la remplacer par rien. Si K1 > 0 pour les
trois retirées, la panne est partielle et la règle reste, le lot se réduit au
relevé.

**Commande.**

```
python -m scripts.measure_actions_sans_temoin --fetch   # lit Yahoo, fige
python -m scripts.measure_actions_sans_temoin           # rejoue le gel
```

Sortie 3 sans rien écrire si une cotation ne répond pas après deux reprises.

## 2. Résultat, lu le 2026-12-20 à 20:17 UTC

- **K1 = 0 sur 33** : aucune cotation n'a un seul point de moyenne diluée
  (ni de moyenne de base). Relu sur huit autres titres le même soir
  (`EOG`, `RIO`, `AIXA.DE`, `BRK-B`, `BBD-B.TO`, `AAPL`, `ASML.AS`, `7203.T`),
  en annuel, trimestriel et glissant : 0 partout. La panne de D236 dure.
- **K2 = 3 sur 3** : `005935.KS`, `PRX.AS` et `BBD-B.TO` sont servies sans
  contrôle. En production au MCP le même soir, `ticker_quality("BBD-B.TO")`
  sert un Piotroski 2025 « complet » 9/9 dont le critère « pas d'émission »
  échoue sur +88,6 % d'actions (98 646 873 → 186 068 555), deux nombres que
  la règle retirait en novembre (rapport 0,54).
- **K3 = 32 sur 33** ; `ROG.SW` ne sert pas de nombre de fin d'exercice.

**Décision appliquée** (§1) : sans aucun exercice comparable, la série est
retirée, `status: "unverifiable"`, les nombres de Yahoo nommés dans
`withheld_values`, jamais remplacés.

**Trouvé en rejouant les gels de novembre** : quatre actions PRÉFÉRENTIELLES
du panel de D20-0 (`DCOM-P`, `ETI-P`, `TFIN-P`, `TY-P`) n'avaient déjà aucune
moyenne diluée ; leur nombre de fin d'exercice est celui des ordinaires. Elles
étaient servies sans contrôle avant la panne, elles sont retirées aussi.

**Prix** : tant que Yahoo ne sert pas la moyenne diluée, aucune cotation hors
US n'a de nombre d'actions de fin d'exercice, et le critère Piotroski « pas
d'émission » y est `null` (8 critères évalués au plus). Le DCF ne lit pas ce
chemin (il exige `filed`), le modèle de résultat résiduel est US seulement.
Dès que la moyenne revient, la règle de D20-2 reprend seule.
