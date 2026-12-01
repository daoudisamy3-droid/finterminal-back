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
