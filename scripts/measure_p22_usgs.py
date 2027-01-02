"""R156 (P22-6) : l'USGS, production et reserves des metaux : Phase 0 de la source.

    python -m scripts.measure_p22_usgs --fetch     # decouvre le jeu sur ScienceBase, telecharge (une fois)
    python -m scripts.measure_p22_usgs             # mesure, sans reseau
    python -m scripts.measure_p22_usgs --freeze    # ecrit docs/phase0/p22-usgs.json (resultats)

Phase 0 seulement : rien dans `app/`. Le jeu est FIGE par l'USGS (une edition par
an, les « Mineral Commodity Summaries ») : pas de job, un fichier versionne avec sa
date de telechargement et son empreinte SHA-256, comme R155.

CRITERES (fixes AVANT d'ouvrir le moindre fichier du jeu, jamais ajustes apres) :

- C1 adresse : on part de la recherche ScienceBase (`CATALOGUE`, terme
  « Mineral Commodity Summaries data release »), jamais d'une adresse memorisee.
  « joignable » = l'hote repond 200 depuis le pilote ET le jeu porte au moins un
  fichier CSV telechargeable. Sinon « injoignable », avec le code reçu (R108 a lu
  403 sur les donnees historiques : on ne suppose pas que c'est encore vrai).
  Aucun contournement d'un refus.
- C2 licence et date : la phrase de licence ou de droit d'usage portee PAR la
  fiche du jeu (champ `rights` / `disclaimer` / `purpose`), recopiee telle
  quelle ; la date de publication que la fiche se donne elle-meme (pas celle du
  fichier) ; le DOI. « domaine public » = la fiche le dit en toutes lettres ou
  nomme « public domain » / « CC0 » ; sinon « licence non etablie ».
- C3 couverture : pour chacun des metaux de `METAUX` (liste fixee ici, ceux des
  badges de S20), on releve dans le CSV des chiffres MONDIAUX PAR PAYS : le
  nombre de pays avec une PRODUCTION numerique, le nombre avec des RESERVES
  numeriques, les annees que le fichier porte, et le nombre de cases `W`
  (retenu par l'USGS), `NA`, `--` ou vides. Une case `W` ne vaut JAMAIS 0 : elle
  se sert `null` avec sa raison. Un metal « complet » = production ET reserves
  numeriques pour au moins cinq pays ; « production seule » = production sans
  reserves ; « absent » sinon.
- C4 profondeur : une edition du jeu = une ou deux annees de production et UNE
  annee de reserves. On releve les annees que le fichier porte reellement, pas
  celles du titre, et on dit si une SERIE (dix annees ou plus) existe : sinon
  l'USGS ne sert qu'un instantane, et le dire tel quel.
- C5 taille : les lignes des metaux de C3, au format SERVI (JSON compact,
  `separators=(",", ":")`), tiennent sous le plafond MCP de 200 Ko.
- C6 cadence : une edition par an, publiee en janvier ; on releve la date de
  publication de l'edition lue et on dit qu'un `HEAD` par semaine suffit a voir
  une edition neuve.

VERDICT PAR METAL (un seul mot) :

- « servable » : complet (C3) ET fiche de domaine public (C2) ET hote joignable (C1) ;
- « servable, production seule » : idem sans reserves ;
- « ecarte » : C1 injoignable, ou metal absent.

Jamais de valeur inventee pour une case retenue. Les reserves d'or des banques
centrales sont DEJA servies (R149-2, FMI) : non refaites ici.
Sortie 0 si la mesure va au bout, 3 si l'hote ou le fichier est absent.
"""

from __future__ import annotations

import sys

CATALOGUE = "https://www.sciencebase.gov/catalog/items"
METAUX = ("copper", "aluminum", "nickel", "zinc", "iron ore", "lithium", "gold", "silver")


def main(argv: list[str]) -> int:
    sys.stdout.write("criteres poses, mesure a ecrire apres leur commit\n")
    return 3


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
