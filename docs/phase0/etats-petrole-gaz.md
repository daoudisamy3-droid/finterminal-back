# R149-5c / P25-5c — réserves prouvées de pétrole et de gaz des États : une source libre ?

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de
la décision. Lot P25, après R149-5b (`etats-charbon-eia.md`). **Phase 0
seulement : rien n'est servi, rien n'est écrit dans `app/`.**

**Critères écrits AVANT la mesure**, dans la docstring de
`scripts/measure_r149_5c_petrole_gaz.py`, premier commit de la branche
`lot/r149-5c-petrole-gaz`. Rejouer : `python -m scripts.measure_r149_5c_petrole_gaz`
(réseau, sans clé, environ une minute : 260 fiches). Gel :
`etats-petrole-gaz.json`.

## Ce qui était déjà tranché

- R149 et R149-5b : le fichier complet de l'EIA ne porte que le charbon ;
  l'API de l'EIA exige une clé (compte par e-mail que seul Daoudi peut créer).
- Relevé du 2027-01-01 à 18:55 UTC, depuis le poste : `asb.opec.org` et
  `www.energyinst.org` répondent **403** ; `www.eia.gov/international/data/world`
  aussi. Le site `www.cia.gov` répond 200 mais sert la même coquille HTML de
  535 018 octets à toute adresse (une application à chargement dynamique : le
  chiffre ne s'y lit pas).

## Ce que la mesure a trouvé

**Une seule source libre est joignable : le CIA World Factbook, par sa copie
JSON `factbook/factbook.json`** (un fichier par pays, champs « crude oil
estimated reserves » et, pour le gaz, « proven reserves »). Et **cette source
est morte** : le README de la copie dit que la CIA a retiré le Factbook en
février 2026 (« the CIA nuked / wiped out completely the World Factbook in Feb
2026 »). La copie ne bougera plus : dernier passage automatique le
2026-01-22, soit 343 jours avant la lecture.

| critère | mesure | verdict |
|---|---|---|
| C1 licence | README : « offers free country profiles in the public domain (that is, no copyright(s), no rights reserved, no license) » ; `LICENSE.md` = CC0 1.0 | rempli |
| C2 couverture | pétrole **34/40**, gaz **35/40** avec une valeur numérique | rempli |
| C3 forme | une seule unité par famille (barils ; mètres cubes), échelles `million` / `billion` / `trillion` lues par une règle écrite d'avance ; 0 texte illisible | rempli |
| C4 âge | **34 et 35 valeurs sur 34 et 35 portent « (2021 est.) »**, aucune autre année | rempli — **toutes les valeurs ont cinq ans** |
| C5 zéro et absence | 0 valeur à zéro ; champ absent : pétrole 6 (Corée du Sud, Suisse, Belgique, Irlande, Suède, Singapour), gaz 5 (Suisse, Belgique, Suède, Singapour, Afrique du Sud) ; jamais remplacé | — |
| C6 fraîcheur de la copie | dernier commit de données 2026-01-22, 343 jours ; **la source est fermée** | **signalé** |
| C7 réseau | 260 fiches en 200, chacune sous 1 Mo | rempli |

Verdict d'avance : « utilisable ». **Lu avec le C6 : une photo figée de 2021,
pas un jeu qui se rafraîchit.** Trois noms du panel ne s'appariaient pas à la
première lecture (Corée du Sud, Turquie, Émirats : la fiche porte « South
Korea », « Turkey », et « none » comme forme courte pour les Émirats) ; un
appariement par la forme longue les a rendus, 40/40 appariés.

Quelques valeurs lues (texte publié, recopié) : Arabie saoudite 258,6
milliards de barils et 9,423 billions de mètres cubes de gaz ; États-Unis 38,212
milliards de barils ; France 61,719 millions de barils et 7,787 milliards de
mètres cubes de gaz.

## Ce que ça ne prouve pas

- **Aucun recoupement par une seconde source** : aucune autre source libre
  n'est joignable, et un chiffre de mémoire n'en est pas une. Les valeurs sont
  celles que le Factbook publiait, sans plus.
- Un champ absent n'est pas un zéro : la Suisse n'a « rien » dans la fiche, ce
  qui ne dit pas qu'elle n'a pas de réserves.
- Le Factbook reprenait des estimations de tiers (l'appellation « estimated
  reserves » pour le pétrole, « proven » pour le gaz) : on ne les présente pas
  comme les « réserves prouvées » d'un organisme.

## Décision

Ce qui se code, **sans rien demander à Daoudi** (R149-5d) : servir la photo de
2021 comme un jeu **statique**, fichier versionné avec l'empreinte SHA-256 de
chaque fiche lue et la phrase de licence, **sans job ni service Railway** (rien
ne se rafraîchit, donc ni planification, ni seuil d'âge dans `/health`, ni
surveillant : la règle « les trois ou rien » vise les jeux reconstruits). Chaque
réponse porte `as_of: 2021`, `frozen_at_source: true` et la source
fermée, comme les rentes des ressources de R149-5a.

**La clé de l'EIA reste l'option payante en attention** (gratuite, mais un
compte que seul Daoudi peut créer) : elle donnerait des chiffres récents pour le
pétrole et le gaz. Pas de ticket ouvert ce réveil : la photo de 2021, datée à
l'écran, suffit pour commencer, et le ticket se posera si Daoudi veut des
chiffres plus récents.

## Rejouer

```bash
python -m scripts.measure_r149_5c_petrole_gaz
```
