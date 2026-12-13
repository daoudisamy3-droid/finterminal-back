# La performance du portefeuille face à son indice — ce qui est décidé

Fichiers : `app/services/portfolio_benchmark.py`,
`app/services/performance_bridge.py`, `app/services/active_contribution.py`
(`/api/v1/portfolio/performance`). Le MIRR a sa fiche : `docs/portfolio-mirr.md`.

**L'indice reçoit les mêmes versements** (`docs/phase0/currency-conversion.md`) :

- chaque flux du portefeuille achète des parts à la même date ; ce n'est pas
  une courbe base 100, qui ne dit rien de versements étalés ;
- série en **rendement total**, à l'inverse de la courbe de valeur, qui prend
  les cours non ajustés : deux questions différentes, un test interdit de les
  « harmoniser » ;
- trois asymétries favorisent l'indice (sans frais, distributions brutes, flux
  supposés identiques) et le payload les dit ;
- devise autre qu'EUR ou USD, ou un flux sans cours ni change : refus entier.

**Le pont du rendement des cours au TWR** (`docs/phase0/pont-performance.md`) :
quatre TWR réels dans un ordre nommé (cours, + dividendes, + change, − frais).
L'ordre déplace une marche, donc l'étendue selon l'ordre est servie avec elle.
Le change BCE est servi à côté, il ne remplace pas la chaîne.

**La contribution de chaque ligne à l'écart** (`docs/phase0/contribution-ecart.md`) :
liée par Carino, Menchero servi à côté avec l'écart des deux, parce que le choix
du lien déplace une ligne d'un point.

Pont et contribution se **refusent** s'ils ne referment pas sur le chiffre
affiché : ils expliqueraient un autre chiffre.
