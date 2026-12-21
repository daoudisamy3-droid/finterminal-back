# R113 / P24-1 — le contrat de champ des quatre parseurs par pays

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de
la décision.

**Critères écrits AVANT toute lecture réseau.** Le premier commit de la branche
`lot/r113-contrat-sources-pays` les fige ; ce qui suit « Résultat » est écrit
après, et tout écart entre l'annonce et le fait est déclaré là plutôt que
corrigé ici.

## Ce qui est déjà tranché, et ce que ce lot ajoute

`docs/parallele/sources-pays.md` a mesuré l'**accès** : douze sources notées,
DBnomics écarté du chemin de la donnée (millésime d'avril 2025, **5,15 points
de PIB d'écart** avec le FMI sur la dette française 2030 ; client PyPI
**AGPLv3+**), et la forme retenue : **quatre parseurs, pas six clients** — un
SDMX 2.1 pour le FMI et l'OCDE, un JSON-stat pour Eurostat, deux lectures JSON
triviales pour la Banque mondiale et le Trésor américain.

**Ce lot n'ajoute aucune source et ne mesure plus l'accès. Il écrit le CONTRAT
DE CHAMP**, source par source, avant la première ligne de parseur :

1. **les noms et l'ordre des dimensions** — ce qui identifie une observation ;
2. **le format de période** — un millésime, un trimestre, une date ;
3. **la convention de valeur absente** — `null`, clé absente, chaîne vide, ou
   un code de statut à part ;
4. **l'unité ou la devise**, et **si la source en change** au fil d'une série.

## Pourquoi un `200` ne prouve rien, et c'est mesuré DEUX FOIS sur ce lot

C'est la leçon que la grille d'accès a déjà payée, et elle gouverne les
critères ci-dessous :

- **DBnomics** : `200` avec **121 octets** et `num_found: 0` — une absence
  servie comme un succès ;
- **les conditions d'utilisation du FMI** : `200` avec **392 octets de HTML
  vide** ;
- et dans l'autre sens, un **`404` qui dit exactement la même absence** qu'un
  de ces `200`.

Donc : **aucun contrôle de ce lot ne s'arrête au code HTTP.** Chaque lecture
doit se prononcer sur une **valeur connue**, pas sur un statut.

## Critères, et ce qui compte comme échec

- **C1 — les quatre contrats sont écrits, chacun adossé à une réponse réelle.**
  Pour chaque parseur : noms de dimensions, format de période, convention
  d'absence, champ d'unité. Un trait non mesuré s'écrit **« non mesuré »** et
  n'est pas déduit par analogie avec la source voisine — c'est la règle qui a
  fait ne pas totaliser sept notes sur douze dans la grille d'accès.
- **C2 — chaque lecture est jugée sur une VALEUR, jamais sur un `200`.** Le
  contrôle nomme la valeur attendue et la compare. Une réponse qui répond sans
  rien contenir doit sortir comme **échec**, pas comme succès.
- **C3 — la convention d'absence est MESURÉE sur un trou réel**, pas supposée.
  Il faut exhiber au moins une série où un point manque, et dire comment la
  source l'écrit. `null ≠ 0` : si la source écrit `0` là où elle ne sait pas,
  c'est un défaut à nommer, pas une valeur à relayer.
- **C4 — le SDMX est éprouvé sur les DEUX producteurs.** « Un parseur couvre le
  FMI et l'OCDE » est une hypothèse de la décision d'accès, pas un fait : si
  leurs réponses diffèrent sur un des quatre traits, le lot doit le dire et le
  parseur unique **tombe**. C'est le même piège que « même forme SDMX », déjà
  démenti une fois sur la Bundesbank, où le JSON était du SDMX **1.0** avec
  `dataSets` sous `data`.

## Ce que ce lot ne fait PAS, et les règles qui s'imposent à lui

- **Aucun parseur n'est écrit ici.** Le contrat d'abord ; le code au lot
  suivant. Écrire les deux ensemble reviendrait à mesurer la source avec
  l'outil qu'on est en train de bâtir sur elle.
- **Aucune aspiration en masse.** Le FMI l'interdit explicitement et ne nomme
  aucune licence : **une série par source, pas davantage**, et la mesure doit
  rester rejouable sans peser sur le producteur.
- **Aucun contournement de détection de robot.** La grille d'accès note un
  **403 anti-robot** sur les conditions d'utilisation d'`oecd.org`, rejoué
  quatre fois. Il reste **non lu** : on ne le contourne pas, on écrit qu'il
  n'est pas lu.
- **Aucune clé, aucun service payant.** L'API de l'ONU WPP exige un jeton :
  elle reste écartée.
- **Aucune donnée servie.** Ce lot ne branche rien sur le terminal.

## Résultat

À écrire après la mesure. Les critères ci-dessus sont figés par le premier
commit de la branche `lot/r113-contrat-sources-pays`.
