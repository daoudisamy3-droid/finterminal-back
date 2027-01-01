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

(remplis par la mesure — voir ci-dessous)
