# La dernière séance servie sans clôture

Fichier : `app/services/closing_quote.py` (D147). Mesures :
`docs/phase0/veille-sans-cours.md`.

Le matin, avant l'ouverture européenne, Yahoo sert souvent la veille avec son
volume et sans clôture. La cotation qui clôt cette séance porte les mêmes prix
que la ligne écrite ensuite : on complète les **prix absents**, et eux seuls,
si la place est l'une des huit mesurées, si la ligne est la dernière séance
close au calendrier et si la cotation porte le même volume à l'unité. Sur une
série ajustée, un coupon détaché depuis : refus. Sinon le prix reste `null` et
la ligne dit pourquoi (`closing_quote_check`).

Non couvert : la courte fenêtre du matin où la source retire la ligne entière.
