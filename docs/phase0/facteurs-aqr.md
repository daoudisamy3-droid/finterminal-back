# Phase 0 — facteurs AQR — R70

`docs/parallele/P18.md` les laisse « à vérifier » : la page des jeux répond, mais
les conditions d'utilisation n'ont pas été lues.

## 1. Protocole, écrit et poussé AVANT toute lecture des conditions

Sonde rejouable : `python -m scripts.measure_facteurs_aqr`. Lecture depuis le
poste, sans clé, sans compte, avec un `User-Agent` générique qui ne se fait pas
passer pour un navigateur et ne porte aucune adresse.

| n° | critère | passe si |
|---|---|---|
| C1 | adresse **lue**, jamais devinée | chaque page et chaque fichier vient d'un lien `href` d'une page d'AQR, depuis `aqr.com/Insights/Datasets` |
| C2 | le fichier est une donnée | HTTP 200, type de contenu autre que `text/html`, en-tête binaire d'un classeur |
| C3 | sans contournement | les lectures passent au premier `GET`, sans imitation de navigateur, cookie, case à cocher ni compte |
| C4 | droit de reprise | AQR **publie** une condition qui autorise à copier les séries ET à les réafficher dans un autre outil (citée mot pour mot) ; « usage personnel » ou « information seulement » sans droit de redistribution, un simple copyright, une interdiction ou rien → tombe |
| C5 | fraîcheur | dernière observation à 6 mois au plus de la lecture |
| C6 | lisible sans dépendance neuve | le classeur se lit avec ce que `requirements.txt` installe déjà |

Relevés sans seuil : octets, profondeur (première observation) et fréquence,
fichier par fichier.

C1 à C6 tenus → un lot de code s'ajoute à la file. Un seul tombe → rien dans
`app/`, et la cause est nommée ici. Si C4 tombe, la décision est « écarté » :
on ne demande pas d'autorisation écrite au nom de Daoudi.

## 2. Résultat, lu le 2026-12-12 à 19:39 UTC

**C4 tombe : AQR est écarté.** C1, C2, C3, C5 et C6 tiennent ; gel :
`docs/phase0/facteurs-aqr.json` (métadonnées seules, aucune valeur d'AQR).

Conditions d'utilisation (<https://www.aqr.com/Terms-of-Use>, « As of:
December 2023 »), mot pour mot : « You may not reproduce, modify, copy, alter
in any way, distribute, sell, resell, transmit, transfer, license, assign or
publish any information obtained from this Website without AQR's express prior
written consent. » Aucune page de jeu lue ne publie de condition
particulière qui l'emporterait, et l'onglet `Disclosures` du classeur QMJ
mensuel (une image) dit « solely for information purposes » sans accorder de
reprise. Servir ces séries dans le terminal serait les copier et les publier.

Dix classeurs liés depuis la page des jeux, tous en 200 au premier `GET` :

| classeur | fréquence | première → dernière observation | octets |
|---|---|---|---:|
| The Devil in HML, facteurs | mensuelle | 1926-07 → 2026-10 | 1 952 271 |
| The Devil in HML, facteurs | quotidienne | 1926-07-01 → 2026-10-30 | 26 239 268 |
| Betting Against Beta | mensuelle | 1930-12 → 2026-10 | 2 509 894 |
| Betting Against Beta | quotidienne | 1930-12-01 → 2026-10-30 | 31 608 390 |
| Quality Minus Junk, facteurs | mensuelle | 1957-07 → 2026-10 | 2 270 931 |
| QMJ, six portefeuilles | mensuelle | 1957-07 → 2026-10 | 211 723 |
| QMJ, dix portefeuilles | mensuelle | 1957-07 → 2026-10 | 293 757 |
| Value and Momentum Everywhere, portefeuilles | mensuelle | 1967-02 → 2026-10 | 465 678 |
| Value and Momentum Everywhere, facteurs | mensuelle | 1972-01 → 2026-10 | 255 079 |
| Momentum Indices | mensuelle | 1980-01 → 2026-11 | 58 307 |

La profondeur est celle du premier onglet daté de chaque classeur. Non lu : les
conditions des neuf autres onglets `Disclosures`.
