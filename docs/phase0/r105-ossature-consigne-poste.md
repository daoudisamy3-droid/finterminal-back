# R105 — l'ossature d'une consigne de poste

Lot P8-3. Les deux dépôts sont **déjà mesurés et retenus** (grille P0, campagne
du 2026-12-15) : `virattt/ai-hedge-fund` **18/20** et
`AI4Finance-Foundation/FinRobot` **17/20**. Ce lot ne les réévalue pas — R98
vient de rappeler, à ses dépens, qu'on ne rejoue pas une grille déjà jouée.

**Ce qu'on reprend est le PATRON, jamais le code.** Une formule publiée se
transcrit, du code ne se recopie pas.

## Point de départ, déjà mesuré avant d'écrire ce protocole

Deux faits relevés dans le dépôt, et nommés ici comme mesures et non comme
prédictions, pour ne pas s'en attribuer le crédit :

1. **Il n'existe aucune énumération des postes dans `app/`.** `fund_journal.py`
   porte `role` en **texte libre**, et la décision est documentée : « L'équipe du
   fonds est décrite sur une page qui bouge encore (quatorze postes au
   25/10/2026) […] Figer ses intitulés dans une `Literal` obligerait à déployer
   pour renommer un poste ». La contrepartie y est assumée : deux orthographes
   d'un même poste produisent deux lignes de notation.
2. **Les rôles réellement employés sont des chaînes courtes** de la forme
   `FO · analyste actions`, `MO · risque`, `FO`.

**Conséquence de cadrage, écrite avant de commencer** : ce lot ne livre **pas**
seize consignes. La liste des seize postes vit dans un artefact que le pilote ne
lit pas, et l'inventer ici serait fabriquer la donnée que la doctrine refuse. Il
livre **l'ossature**, **son contrôle**, et **les instances des rôles que le dépôt
nomme déjà**.

## Critères, posés le 2026-12-27 AVANT toute lecture du reste

### C1 — l'échelle de confiance doit être CRÉÉE, pas reprise

**Prédiction réfutable : le dépôt borne déjà une conviction, mais ne porte aucune
échelle à paliers nommés.** `fund_journal` a `MIN_CONVICTION` et
`MAX_CONVICTION` ; une borne n'est pas une échelle. Si je trouve des paliers
nommés quelque part — quatre tranches, ou des libellés de conviction — alors
l'ossature doit **les reprendre** au lieu d'en poser de nouveaux, et le lot
rétrécit d'autant. **C'est le point où le lot peut le plus facilement fabriquer
un doublon**, donc il se mesure en premier.

### C2 — rien n'interdit aujourd'hui à un poste d'écrire un chiffre lui-même

**Prédiction réfutable : aucun test et aucun code du dépôt n'oblige un poste à
citer un identifiant de preuve plutôt qu'une valeur.** C'est la règle que les
deux fiches désignent comme la plus forte à reprendre. Si elle est déjà imposée
quelque part, l'ossature la cite au lieu de l'inventer.

### C3 — le vocabulaire écarté est ABSENT du dépôt, et doit le rester

**Prédiction réfutable : `bullish` et `bearish` n'apparaissent nulle part comme
sortie d'un poste.** La doctrine refuse le conseil d'achat ; le dépôt devrait
donc être déjà propre sur ce point. Si ces mots existent dans un chemin servi,
c'est un défaut à nommer, pas un acquis.

## Ce que le lot refuse, et c'est la moitié de son contenu

- **Les sorties `bullish` / `bearish`** des deux dépôts : c'est un conseil
  d'achat, que la doctrine refuse.
- **Leurs couches de données** : clés payantes des deux côtés.
- **Le `judge_agent` de FinRobot**, qui interdit l'abstention — « There is no
  "review" / "abstain" option », « Never refuse to call ». C'est **l'inverse
  exact de nos deux vetos**, et il est gardé comme **contre-exemple nommé**,
  jamais comme patron.
- **Les compétences de méthode de FinRobot**, qui viennent d'`anthropics/financial-services`
  sous MIT : **les prendre en amont, pas via FinRobot.**

## La règle de décision, écrite avant de mesurer

**UN DROIT DÉCLARÉ QUE RIEN NE VÉRIFIE EST PIRE QU'UN DROIT ABSENT : il rassure à
tort.** C'est la leçon que la fiche FinRobot tire de son propre `spec.py`, dont
les champs `requires_data` / `requires_tools` / `requires_skills` sont « parsed
but not enforced » depuis le 31/03/2026.

Donc : **l'ossature n'est pas livrée comme un gabarit à recopier, mais comme un
contrôle.** Un fichier de consigne qui ne porte pas ses blocs, ou qui porte le
vocabulaire écarté, doit faire **échouer la suite**. Si le lot ne sait pas
contrôler un bloc, il ne l'écrit pas dans l'ossature — mieux vaut quatre blocs
tenus que cinq blocs dont un décoratif.
