# D218 — des rendements négatifs servis comme la valeur de 100 $ investis

Sonde : `python -m scripts.measure_rendements_negatifs --fetch` (lit la SEC, fige
le brut), puis sans option (relit le gel avec la règle servie).

## 1. Protocole, écrit avant la lecture des cadres et des circulaires

Connu avant de lire (relevé de D217) : 59 valeurs négatives du rendement de la
société et 9 de celui des pairs dans les cadres `ecd` ; `SLQT`, `LEXX`, `CBL`.

Population : toute société des cadres `ecd` de la SEC, exercices 2021 à 2026.
Panel lu circulaire par circulaire : toutes celles dont un rendement est négatif,
plus 60 témoins répartis régulièrement parmi les autres.

Question : quand une valeur est négative, les autres exercices de la même colonne
sont-ils aussi en pourcentage ? La réponse se lit dans la case imprimée (signe `%`,
parenthèses) et dans l'intitulé, jamais dans la seule allure des nombres.

Critères :

- **C1** — une valeur négative n'est jamais servie : aucune base 100 ne descend
  sous 0.
- **C2** — les autres exercices d'une colonne ne sortent que si la circulaire
  prouve qu'ils partagent l'unité fausse. La règle retenue ne retire aucune valeur
  vraie relue à la main ; une colonne au signe isolé garde ses autres exercices.
- **C3** — aucun témoin touché sur 60.
- **C4** — rien n'est converti ; chaque retrait est nommé par `scale_errors`.
- **C5** — une société qui publie un pourcentage sans jamais être négative est
  comptée si la balise ou la case le prouve, sinon dite non prouvée.
