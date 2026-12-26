# D283 — les dénominateurs minuscules de `shares_change_pct` : protocole

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence des
critères de la mesure. **Il est poussé AVANT la première lecture de donnée**,
parce que le défaut que ce dépôt a rencontré quatre fois en un mois est la
conclusion écrite avant la mesure.

## Ce que la dette pose

D278 a mesuré, sur le cadre 2024, que **240 émetteurs sur 4 413 (5,44 %)**
avaient moins d'un million d'actions l'exercice précédent, et qu'ils
fournissent **126 des 344** dépassements de 100 % de variation (36,6 %) —
contre 11 (3,2 %) pour les formes split que D260 visait. Le maximum servi est
**+23 067 847 500 %**, depuis **UNE** action.

**La donnée est juste** : ce sont des coquilles qui se remplissent (SPAC avant
introduction, fusion inversée). Aucun filtre n'est donc envisageable — le dépôt
proscrit les heuristiques d'absurdité, et écrêter supprimerait de la vraie
donnée sur des milliers d'émetteurs qu'on ne peut pas tester un à un.

La dette ne demande pas de filtrer. Elle demande de trancher entre **deux**
options, et de mesurer avant de trancher :

1. un percentile calculé sur la population restreinte (actions t−1 ≥ 1 million)
   **servi À CÔTÉ** de celui de la population entière, jamais à sa place ;
2. ou un simple `population_note`, et rien de plus.

**Contrainte absolue, non négociable** : ne JAMAIS remplacer le percentile
servi. Il porte sur la population réelle, et c'est sa définition.

## Les critères, décidés maintenant

**C1 — l'ampleur.** Dans au moins un secteur d'au moins vingt émetteurs, l'écart
de percentile entre population entière et population restreinte dépasse
**5,0 points** sur au moins une des variations de référence.
→ si OUI : l'option (1) est justifiée. Si NON : option (2), et rien de plus.

Le seuil de 5 points n'est pas tiré au sort : D278 a accepté de **nommer** plutôt
que de refuser pour **0,42 point** au pire. Cinq points, c'est douze fois cette
distorsion — au-delà, deux lecteurs du même secteur ne lisent plus le même rang.

**C2 — la servabilité.** La population restreinte garde au moins **vingt**
émetteurs dans au moins **huit** secteurs sur les douze de l'écran.
→ si NON : un second percentile serait retenu dans la majorité des secteurs,
donc l'option (1) tombe quelle que soit l'ampleur mesurée en C1. Vingt est le
seuil DÉJÀ servi (`sector_comparison`), pas un seuil neuf.

**C3 — la contagion aux quartiles.** Pour chaque secteur, l'écart relatif de la
médiane et des quartiles entre les deux populations est relevé. Si la médiane
bouge de plus de **2,0 points de pourcentage** dans au moins un secteur, les
quartiles servis sont concernés eux aussi, et le lot devra les servir des deux
côtés — pas seulement le percentile.

## Variations de référence

−50, −10, 0, +1, +5, +10, +25, +50, +100 %. Les quatre premières de D278 (0, 1,
5, 10) sont reprises telles quelles, pour que les deux mesures se comparent.

## Ce que la mesure NE fera PAS

- Aucun filtre, aucun écrêtage, aucune heuristique d'absurdité.
- Aucune lecture d'écriture : `universe` est lue en SELECT seul, et c'est la
  même requête que le chemin servi.
- Aucun appel SEC hors `SEC_LIMITER`, un seul processus à la fois.
- Aucune ligne de `app/` avant que les critères soient tranchés.

## Rejouable

    PYTHONIOENCODING=utf-8 ./.venv/Scripts/python.exe \
        -m scripts.measure_d283_denominateurs_minuscules
