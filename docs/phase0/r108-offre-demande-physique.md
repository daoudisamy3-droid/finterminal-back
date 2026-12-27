# R108 — l'offre et la demande physiques des matières premières, mesurées

Lot **P22-1**. Huit sources à mesurer, chacune avec **code HTTP, octets reçus,
`content-type`, et la première et la dernière observation LUES DANS LE FICHIER**.

Déjà servi par le terminal, et donc hors du périmètre : les prix mensuels de la
Banque mondiale (798 périodes × 89 séries depuis 1960M01), les futures, le
positionnement CFTC, les stocks de pétrole et de gaz, le risque géopolitique.
**Manquent l'offre et la demande physiques, le très long terme et le climat.**

## La règle de méthode, et elle vient de deux échecs passés

**UN 200 NE PROUVE RIEN.** C'est la leçon de Stooq : un code 200 peut porter une
page d'erreur, une redirection vers un portail, un HTML de consentement ou un
fichier vide. Donc aucune source n'est déclarée disponible sans que **la
première et la dernière observation aient été lues dans le fichier reçu**.

**ET UN 403 TOMBE AUSSI UN SAMEDI.** Un refus n'est pas forcément un blocage
permanent : il peut tenir au jour, à l'heure, à l'en-tête. Mesuré une fois, un
403 est noté comme tel, **jamais contourné** — ni par un en-tête déguisé, ni par
un détour. Si une source refuse l'accès automatisé, elle est **écartée et la
raison est écrite**.

## Critères, posés le 2026-12-27 AVANT toute requête

### C1 — la moitié au moins des huit sert un fichier LISIBLE sans clé

**Prédiction réfutable : au moins quatre des huit sources rendent un fichier
exploitable par machine (CSV, JSON, texte à largeur fixe) sans clé ni compte.**
Réfutable en comptant celles qui passent le contrôle de lecture.

### C2 — les sources de TRÈS LONG TERME sont des classeurs, pas des flux

**Prédiction réfutable : David Jacks (depuis 1850), Grilli et Yang (depuis 1900)
et la Banque d'Angleterre (données millénaires) servent des CLASSEURS déposés sur
une page, pas des points d'accès interrogeables.** Conséquence, si elle se
vérifie : ce sont des téléchargements **uniques et datés**, pas des jeux à
rafraîchir — et un jeu qu'on ne rafraîchit pas doit le dire, sans quoi il vieillit
en silence. Réfutable : l'un d'eux peut servir une API.

### C3 — NOAA est la moins chère des huit

**Prédiction réfutable : l'indice El Niño de la NOAA est la source la plus simple
du lot** — petit fichier texte, sans clé, sans inscription, mensuel depuis 1950.
Réfutable par la mesure : elle peut exiger un compte ou servir du NetCDF.

### C4 — l'USDA exige une clé, au moins sur une de ses deux portes

**Prédiction réfutable : au moins l'une des deux portes de l'USDA (WASDE, base
PSD) demande une clé ou un compte.** Si c'est le cas, c'est **signalé** : une
dépendance à une clé est l'un des trois signalements obligatoires de ce dépôt.

## Les limites, posées d'avance

- **Une requête par source, jamais de martelage** — on ne mesure pas un
  fournisseur en le bombardant.
- **Nom de client générique** (`FinTerminal-research/1.0`). **Jamais l'adresse
  de l'utilisateur** dans un en-tête, une URL ou un corps.
- **Aucun contournement** d'un blocage, d'un refus automatisé ou d'un CAPTCHA.
- **Aucun fichier téléchargé n'est exécuté**, et aucun n'est désérialisé depuis
  un format qui porte du code.
- **Aucune source n'entre dans le terminal dans ce lot** : R108 mesure, il ne
  branche pas. Ce qui est retenu est inscrit comme lot suivant.
- **Un limiteur par fournisseur** le jour où l'un d'eux sera branché : la règle
  du dépôt n'admet pas d'exception de commodité.
