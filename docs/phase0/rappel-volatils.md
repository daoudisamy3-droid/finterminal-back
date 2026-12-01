# Lot 25-2 — quels champs changent d'une lecture à l'autre

Rejouer : `python -m scripts.measure_rappel_volatils` →
`docs/phase0/rappel-volatils.json` (comptes et noms de clés, aucune valeur).

## 1. Protocole, écrit avant la première lecture

- **Panel** : les transcriptions du poste ; chaque appel FinTerminal en HTTP 200 ;
  deux lectures consécutives du même (outil, paramètres) font une paire.
- **Trois écarts** : ≤ 10 minutes, ≤ 24 heures, plus. À 10 minutes presque rien
  ne se publie : ce qui change est surtout le bruit de lecture.
- **Règle du masque** : une clé n'est ajoutée aux trois que le lot nomme (cours
  `price`, `as_of`, `fetched_at`) que si elle change dans des paires ≤ 10 minutes
  ET qu'elle est soit l'heure ou l'état de la lecture (horodatage, cache, âge),
  soit le cours coté lui-même. Un montant **dérivé** du cours (valeur de ligne,
  poids, capitalisation, ratio) n'est pas masqué : il a bougé, c'est à dire.
- **C1** : avec le masque retenu, au moins **90 %** des paires ≤ 10 minutes
  sortent sans aucun écart. Passe → un « a bougé » est rare et mérite d'être lu.
  Échoue → les outils restants sont nommés ci-dessous, et le masque n'est pas
  élargi pour atteindre le chiffre.
