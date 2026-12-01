# 10b-0 — axe croissance : la lecture descriptive recoupe-t-elle l'existant ?

## 0. Protocole, écrit avant toute mesure de recoupement

Demande de Daoudi (`#771`, 2026-12-01) : pas d'indicateur maison ; (1) la
trajectoire des estimations GDPNow du trimestre en cours, (2) l'élan « moyenne
3 mois contre 12 mois » de l'emploi (`PAYEMS`), de la production industrielle
(`INDPRO`) et des ventes au détail (`RSAFS`). « Si cette version recoupe trop ce
qui est déjà affiché, on ferme le lot. »

Règle de fermeture, fixée ici :

- **(1) est recouverte** si l'écran affiche tous les points servis par
  `macro_us_gdpnow` → `workbook.evolution`.
- **(2), lecture « variation mensuelle moyenne »** : sur chaque mois depuis
  2000-01, comparer le sens de l'élan calculé (moyenne des 3 dernières
  variations mensuelles moins moyenne des 12) au sens qu'on lit avec les deux
  variations **déjà affichées**, 3 mois et 1 an, ramenées au mois et arrondies à
  2 décimales comme à l'écran. **Recouverte si le sens concorde sur au moins
  95 % des mois pour chacune des trois séries.**
- **(2), lecture « niveau moyen »** (moyenne des niveaux sur 3 mois contre
  12 mois) : elle ne porte une information que si son sens minoritaire occupe au
  moins **15 %** des mois ; en dessous, elle dit presque toujours la même chose.
- Le lot **se ferme** si (1) et la première lecture de (2) sont recouvertes et
  qu'aucune série n'atteint les 15 % en lecture « niveau moyen ». Sinon il se
  code, sur ce qui manque seulement.

## 1. Résultats (2026-12-01, `python -m scripts.measure_regime_croissance`, JSON à côté)

### 1.1 La trajectoire GDPNow est déjà affichée, entièrement

`macro_us_gdpnow` à 09:21 UTC : 12 points dans `workbook.evolution` pour le
trimestre ouvert le 01/10 (3,22 % le 29/10, 2,90 % le 25/11).
`GdpnowSection.jsx` (front, carte « Évolution de l'estimation ce trimestre »)
les affiche **tous**, avec leur date et les statistiques publiées ce jour-là.
**(1) est recouverte : rien à coder.**

### 1.2 Ce que l'écran montre des trois séries

| série | où | variations affichées |
|---|---|---|
| `PAYEMS` | Macro, « Cycle et récession » | 3 mois, 6 mois, 1 an |
| `INDPRO` | Macro, « Cycle et récession » | 3 mois, 6 mois, 1 an |
| `RSAFS` | Macro, « Activité économique » (`RetailSalesCard`) | **1 an seulement** |

Aucune moyenne 3 mois ni 12 mois n'est calculée à l'écran.

### 1.3 L'élan, sur 322 mois (2000-01 → 2026-10, aucun trou)

| série | « variation mensuelle moyenne » : sens retrouvé à l'écran | « niveau moyen » : 3 mois au-dessus de 12 mois | sens minoritaire |
|---|---|---|---|
| `PAYEMS` | 100 % | 80,75 % des mois | **19,25 %** |
| `INDPRO` | 100 % | 68,63 % | **31,37 %** |
| `RSAFS` | 99,38 % (si le 3 mois était affiché) | 92,86 % | 7,14 % |

La première lecture n'apporte pas de sens neuf : c'est la variation 3 mois et
1 an divisée par le nombre de mois (identité, pas coïncidence). Pour les ventes
au détail, la variation 3 mois manque quand même à l'écran. La seconde porte une
information sur l'emploi et la production ; sur les ventes, en dollars courants,
elle dit presque toujours « au-dessus ».

Dernières valeurs lues : 159 293 (`PAYEMS`), 102,2421 (`INDPRO`),
748 220 (`RSAFS`), identiques au MCP (`macro_us_extended`, `macro_us_dashboard`).

## 2. Décision, par la règle du §0

**Le lot ne se ferme pas** : deux séries passent les 15 % en lecture « niveau
moyen ». Il se code **sur ce qui manque seulement** :

- rien pour GDPNow ;
- `10b-1` : pour les trois séries, la moyenne des 3 derniers mois contre celle
  des 12 derniers (écart en %), et le rythme mensuel moyen 3 mois contre
  12 mois à côté. Aucun appel FRED neuf : `history_12mo` (13 points) est déjà
  servi par les deux routes. Ni seuil, ni étiquette, ni couleur de gain ou de
  perte ; sur les ventes, dire que la série est en dollars courants et que son
  niveau moyen monte presque toujours (92,86 % des mois).

**Limite.** Valeurs lues au dernier millésime FRED, révisions comprises : la
mesure dit si deux lectures se recoupent, pas ce qu'on aurait lu à l'époque.
