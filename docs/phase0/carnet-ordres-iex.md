# R150 / P21-0 — carnet d'ordres : ce qu'IEX publie gratuitement

Phase 0 seulement : rien n'est installé, rien n'entre dans `app/`. Aucun
verdict d'investissement : c'est une donnée de compréhension du marché.
Mesure rejouable : `python -m scripts.measure_p21_iex` ; gel :
`docs/phase0/carnet-ordres-iex.json`.

## Critères — écrits AVANT la première mesure du script

Ce qui a été lu avant les critères (sondage à la main, 2027-01-01) : la page
d'IEX renvoie à un listing hébergé sur `marketdata.iex.io`, et les anciennes
adresses (`iextrading.com/api/1.0/hist`) rendent 403. Rien d'autre : aucune
taille, aucune licence n'avait été retenue.

- **C1 — la liste.** Le listing publié donne au moins une séance et les quatre
  flux `TOPS`, `DEEP`, `DPLC`, `DPLS`. On relève le nombre de séances listées
  (la fenêtre glissante) et la date la plus ancienne et la plus récente.
- **C2 — le poids.** Taille en octets lue dans le listing, par flux et par
  séance, recoupée par une requête `HEAD` (`Content-Length`). **Plafond de
  lecture écrit d'avance : 64 Kio par fichier**, pour vérifier l'en-tête gzip
  (deux octets `1f 8b`) par une lecture partielle ; aucun fichier n'est
  téléchargé en entier. Un écart de plus de 1 % entre listing et `HEAD` fait
  échouer le contrôle.
- **C3 — les conditions d'usage.** Le texte des conditions (`/legal/hist-data-terms`)
  est lu en entier, ses clauses numérotées comptées. Compatible si aucune
  clause n'interdit la copie, le stockage ou l'usage personnel non commercial,
  et si l'obligation de citer la source est respectable (une ligne). Les clauses
  sont transcrites, pas résumées.
- **C4 — les lecteurs libres.** Pour `iex_parser`, `iex-cppparser`, `go-iex`,
  `iextrading4j-hist` : licence (`spdx_id`), date du **dernier commit** sur la
  branche principale (pas `pushed_at`), archivé ou non, par `gh api`. Aucun code
  n'est téléchargé ni lancé.

**Verdicts possibles, dans cet ordre de priorité :**

1. « conditions d'usage incompatibles » si C3 échoue ;
2. « trop lourde pour Railway » si **un fichier d'une séance dépasse 1 Gio
   compressé** (plafond fixé d'avance : le volume Railway de R119 est à
   dimensionner pour l'univers des rendements, et un fichier unique plus gros
   que lui ne se traite pas sur le service) ;
3. « donnée utilisable » sinon.

Un contrôle qui ne répond pas (réseau) sort en code 3 sans rien écrire : on ne
conclut jamais sur une panne.

## Résultats

Mesuré le 2027-01-01 (gel `carnet-ordres-iex.json`) : **C1, C2 et C3 passent,
le verdict est « trop lourde pour Railway ».**

- **C1.** 5 séances listées (2026-12-23 au 2026-12-30, week-end et jour férié
  exclus), les 4 flux pour chacune : fenêtre glissante de 5 jours, rien avant.
  Aucun historique : pour en avoir, il faut copier chaque jour soi-même.
- **C2.** Un fichier par séance et par flux (`.pcap.gz`), de **4,4 à 9,6 Go
  compressés** : TOPS 4,5 à 8,1 Go, DEEP 4,4 à 8,1, DPLC 5,2 à 9,6, DPLS 4,5 à
  8,1. Une séance entière d'un flux pèse donc jusqu'à 9,6 Go, cinq séances
  d'un flux de 33 à 39 Go. `HEAD` égal au listing à l'octet près, en-tête gzip
  lu (64 Kio lus par fichier, le plafond), `Accept-Ranges: bytes` : un
  fichier se lit en morceaux, sans tout télécharger. Les fichiers couvrent
  **tout le marché** IEX, pas nos titres : en extraire une vingtaine de lignes
  oblige à lire les 4 à 10 Go du jour.
- **C3.** Dix clauses lues, aucune n'interdit la copie, le stockage ou l'usage
  non commercial. Obligations : citer « Data provided for free by IEX » avec le
  lien vers les conditions si la donnée est distribuée ; les données restent
  la propriété d'IEX ; fournies « en l'état », « point de repère seulement,
  pas une base de décision de trading » (clauses 8 et 10) ; indemnisation
  d'IEX en cas de manquement (clause 7). Les conditions d'usage ne bloquent
  donc pas ; la clause 8 cadre l'usage comme compréhension du marché.
- **C4.** `iextrading4j-hist` (Apache-2.0, dernier commit 2027-01-01, non
  archivé) est le seul lecteur vivant ; `iex_parser` (Apache-2.0, dernier
  commit 2022-01-22) et `go-iex` (LGPL-3.0, 2019-01-19) sont dormants ;
  `iex-cppparser` n'a pas de dépôt de ce nom exact sur GitHub.

**Ce que le verdict ne dit pas.** « Trop lourde » vaut pour copier les
fichiers bruts sur un volume Railway. Il reste une voie que cette phase ne
mesure pas : lire chaque fichier en flux, ne garder que les titres suivis
(une vingtaine) et jeter le reste — le coût devient du temps de calcul (4 à
10 Go à lire par flux et par jour) et non du stockage. L'autre voie est payante
(Databento, carte exigée) : à arbitrer par Daoudi, jamais installée seule.
Ajout honnête : le format des lignes d'un carnet (TOPS 1.6, DEEP 1.0) n'a pas
été lu ici, seulement l'enveloppe.
