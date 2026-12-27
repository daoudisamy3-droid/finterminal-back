# R94 — la méthode de deux skills retenus, portée sur nos outils

Lot **P13-2**. `anthropics/financial-services` est **déjà mesuré et RETENU**
(Apache-2.0, fiche du 12/12 dans `docs/parallele/veille/`). **Ce lot ne rejoue
pas sa grille** — R98 a montré ce que coûte de rouvrir une grille déjà jouée. Il
ouvre les deux skills que la fiche nomme comme « reste à analyser » :
**`thesis-tracker`** et **`catalyst-calendar`**.

**Règle du lot P13 : on garde la méthode, on remplace la source de données par
nos outils.** Le code ne se recopie pas ; l'**attribution** se porte
(`anthropics/financial-services`, Apache-2.0).

Et la contrainte de la ligne, répétée ici parce qu'elle est facile à enfreindre
sans y penser : **ne rien installer dans l'environnement du back**, aucun
connecteur de données du dépôt lu.

## Ce que la fiche a DÉJÀ établi, et qu'on ne remesure pas

- **La valeur de ces skills est la FORME du livrable**, pas la donnée : le
  terminal sert des payloads, jamais une note.
- **`morning-note` est livré** (R66), et un seul de ses besoins n'était pas
  servi : la **révision de guidance** de la direction.
- **La ligne qui ne passe pas** : « Be opinionated — morning notes that just
  summarize news without a view are useless. » C'est l'inverse exact de la
  doctrine, qui interdit tout verdict maison. **La forme se reprend ;
  l'injonction d'opiner, non.**

## Critères, posés le 2026-12-27 AVANT d'ouvrir les deux skills

### C1 — `catalyst-calendar` doit être servi, à un trou près au plus

**Prédiction réfutable : tous les besoins de données de `catalyst-calendar` sont
servis par l'agenda unifié (R71) et les outils existants, à AU PLUS UN trou
près** — par symétrie avec `morning-note`, qui n'en avait qu'un. Si j'en trouve
deux ou plus, la prédiction tombe et le lot doit dire lesquels.

### C2 — `thesis-tracker` doit buter sur quelque chose que nous n'avons PAS

**Prédiction réfutable : `thesis-tracker` exige au moins un élément que le dépôt
ne sait pas servir, et ce sera de la PERSISTANCE** — suivre une thèse dans le
temps suppose de la stocker, or le terminal sert des payloads et ne garde un état
que pour le portefeuille, le livre fictif et les captures d'estimations. Si le
skill se contente de recalculer à la demande, la prédiction tombe.

### C3 — l'injonction d'opiner se retrouve dans les deux

**Prédiction réfutable : les deux skills portent la même injonction à prendre
parti que `morning-note`.** Si elle est propre à `morning-note`, alors la ligne
rouge est moins large que la fiche ne le laisse croire, et il faut le dire.

## La règle de décision, écrite avant de lire

**UNE MÉTHODE QUI SUPPOSE UN AVIS N'EST PAS UNE MÉTHODE QU'ON PEUT « ADAPTER ».**

C'est le piège de ce lot. Reprendre un gabarit en retirant simplement la colonne
« notre avis » produit parfois un livrable cohérent — `morning-note` l'a montré —
et parfois un livrable **vide de sens**, si tout le reste de la méthode n'existait
que pour soutenir cet avis. Les deux cas doivent être distingués par la lecture,
et le second doit être nommé comme un refus, pas maquillé en adaptation.

Donc la sortie du lot est, pour chaque skill : **méthode gardée**, **données
requises**, **outil FinTerminal qui les remplace**, **décision** — et la décision
a le droit d'être « on n'en reprend rien », à condition de dire pourquoi.
