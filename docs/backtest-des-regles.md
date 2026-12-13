# Backtest des règles de taille et de régime — non démontré

Fichier : `app/services/backtest_family.py` (moteur pur), rejoué par
`scripts/measure_backtest_passage.py`. Mesures : `docs/phase0/backtest.md`,
`docs/phase0/backtest-famille.md`, `docs/phase0/backtest-passage.md` (lot 6).

**Question** (ticket `#189`) : les règles de taille (1/σ, plafond de 20 %) et de
régime (trésorerie en période de stress) ajoutent-elles quelque chose à la
taille égale, sur les mêmes fonds ?

- La famille, l'univers et les règles ont été **fixés et commités avant de lire
  un seul rendement** (`dcd7258`). Aucune variante de paramètre : ce serait une
  recherche de paramètre que le test devrait payer.
- Le test est le SPA de Hansen (`arch`), qui paie le fait d'avoir essayé
  plusieurs candidats. Deux séries identiques n'en font qu'un.
- **Résultat : `not_demonstrated`** sur 6 758 séances (2000 → novembre 2026),
  p = 0,896, et aucun des trois candidats n'a un écart favorable à la taille
  égale. Ce n'est pas la preuve que les règles ne valent rien : un apport plus
  petit que le seuil détectable échappait au test.
- **Conséquence : aucune route, aucun outil MCP, aucun cron.** Le moteur reste
  pour un rejeu, rien ne le sert.
- Rendements bruts, rotation à côté : aucun coût supposé. Réserves (révisions de
  `NFCI`, série ajustée de la source) : `docs/phase0/backtest-passage.md` §4.
