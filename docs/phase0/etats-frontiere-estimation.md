# R149-1 / P25-1 — où finit le chiffre publié par l'État, où commence l'estimation du FMI

Complément de `etats-budget-dette.md` (R149), écrit avant la première ligne
dans `app/`. Rejouable : `python -m scripts.measure_r149_1_frontiere`.

## Pourquoi cette mesure

R149 a écrit « le WEO ne distingue pas l'observé de la prévision : aucun des
sept attributs de série ne le dit ». **C'était vrai des attributs de SÉRIE, et
faux du message** : la sonde ne lisait que les éléments `Series`. En relisant
la structure du flux (`dataflow/IMF.RES/WEO/latest?references=all`, 3,2 Mo) et
deux séries brutes (France et États-Unis, dette brute) avant d'écrire ce
fichier, un attribut `LATEST_ACTUAL_ANNUAL_DATA` apparaît, **attaché au GROUPE
(pays, indicateur)** (`GROUP_COUNTRY__INDICATOR`), servi dans un élément
`Group` à côté des séries : `2025` pour les deux. C'est la seule lecture faite
avant ces critères, et elle est dite ici.

## Critères, écrits avant la mesure du panel

Panel : les 40 pays du gel de R149 (`etats-budget-dette.json`, `panel.pays`),
pas un autre. Six grandeurs du WEO, deux du GDD, une requête par flux, le panel
dans la clé.

- **C1 — la frontière est servie** : pour chaque couple (pays, grandeur) du WEO
  qui a au moins une valeur, `LATEST_ACTUAL_ANNUAL_DATA` est une année à
  quatre chiffres. **Passe** à 95 % des couples ou plus ; sinon l'écran ne
  pourra pas dire « estimation du FMI » et la ligne se bloque.
- **C2 — la frontière sépare bien** : pour chaque couple, au moins une valeur
  au-delà de la frontière (les prévisions du WEO vont jusqu'à 2031) et au moins
  une en deçà. Un couple dont la frontière dépasse sa dernière année, ou
  précède sa première, est nommé.
- **C3 — la dette longue du GDD** : les attributs de groupe et de série servis,
  relevés tels quels ; si aucun ne date la frontière, c'est écrit, et le GDD
  (qui s'arrête à l'année publiée) est servi sans marque d'estimation.
- **C4 — la taille servie** : une réponse « un pays, huit grandeurs, tout
  l'historique » et une réponse « une grandeur, 40 pays, une année », en JSON
  compact (`separators=(",", ":")`), restent sous 200 Ko. La plus lourde du
  panel est nommée.

## Résultat

*Écrit après la mesure.*
