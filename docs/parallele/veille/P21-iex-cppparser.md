# P21 — `iex-cppparser` → **le nom est faux**, corrigé en `rosskidson/IEX_pcap` (C++)

Mesuré le 15/12/2026. Dépôt **lu** via Gitingest ; **aucun code exécuté, rien installé, rien compilé**.

## L'artefact se trompait

**Il n'existe aucun dépôt GitHub nommé `iex-cppparser`.**
Vérifications :

- `gh search repos "iex-cppparser"` → **un seul résultat**, et ce n'est pas un parseur : `achrafzahid/IEX_LOB` (Python, 0 ★), qui *mentionne* dans sa description « based on the iex DEEP open data and cppparser lib ». C'est très probablement de là que le nom de l'artefact est venu — d'une description tierce, pas d'un dépôt réel.
- `gh api 'search/repositories?q=cppparser+in:name'` → 10 résultats, **tous des parseurs de code source C/C++** (`satya-das/cppparser` 382 ★, `nfer/cppparser` 56 ★, …). Aucun rapport avec IEX.

**Le lecteur C++ d'IEX réel, le plus étoilé et le mieux décrit, est `rosskidson/IEX_pcap`** — « C++ library for decoding IEX exchange pcap files ». C'est lui que j'ai passé à la grille.

Autres lecteurs C++ d'IEX trouvés en corrigeant le nom (pour mémoire, non retenus pour la fiche) :

| dépôt | licence | ★ | dernier commit |
|---|---|---|---|
| `Sai271828/iex-parser` | BSD-2-Clause | 8 | 2024-07-04 |
| `Anirudhsekar96/IEX_DEEP_HISTORICAL_DATA_PARSER` | **GPL-3.0** | 3 | 2022-06-28 |
| `kushal-goenka/iex-pcap-parser` | — | 0 | — |

---

## Fiche d'identité — `rosskidson/IEX_pcap` (`gh api`)

| Champ | Valeur |
|---|---|
| Langage | **C++** |
| Licence | **MIT** |
| Archivé | non |
| Étoiles | 15 |
| **Dernier commit (branche principale)** | **2018-11-01T21:30:32Z** — soit **plus de 8 ans** |
| Tests | `test/test.cpp` (un fichier) |
| CI | **aucune** — `contents/.github/workflows` → 404 |
| Build | CMake |

## Ce qu'il fait

Décode les pcap HIST d'IEX en C++ : `iex_decoder.h` / `iex_messages.h` exposent les messages IEX-TP, et `src/csv_example.cpp` montre l'extraction des ticks L1 d'un ticker vers un CSV.
Son README décrit la source au passé-présent de 2018 : « The IEX stock market exchange provides all historical data from their exchange, **free to download**, since end of 2016 ». C'était vrai à l'époque ; ce n'est plus vrai aujourd'hui (voir `P21-IEX-source.md`).

## Schéma

**GitDiagram : non obtenu** (service rendu en JavaScript ; `WebFetch` → 404, `curl` → 200 avec un contenu « Loading » seulement).
Structure Gitingest (9 fichiers) :

```
include/iex_decoder.h, iex_messages.h
src/iex_decoder.cpp, iex_messages.cpp, csv_example.cpp
test/test.cpp
CMakeLists.txt
```

## Les trois portes

- **Porte A — Accès : ouverte.** Public, MIT, pas de clé ni de service payant.
- **Porte B — Utilité : FERMÉE.** Deux fois.
  1. **Le langage.** L'arbitrage 5 de l'artefact Parallèle tranche : **C++ et Java n'entrent pas**. Ils servent à gagner des microsecondes, ce qui n'a aucun effet sur un portefeuille tenu 3 à 10 ans, et ils ajouteraient un écosystème entier à maintenir (toolchain, CMake, build Railway) sur un back qui est en Python. Un lecteur C++ est **au mieux « s'inspirer » du format, jamais « retenu »**.
  2. **L'entrée n'existe plus.** Les pcap HIST actions sont injoignables (403 sur le listing et sur le bucket).
- **Porte C — Licence : ouverte.** MIT.

## Note sur 20

**Non notée. Une porte fermée décide seule, et on ne note pas ce qu'une porte a fermé.**
Pour mémoire, le critère coût réseau serait de toute façon « non mesuré » (aucun `Content-Length` lisible), donc aucune note n'aurait pu être totalisée.

## Décision

**Écarté. Au mieux « s'inspirer ».**

Disons-le franchement, comme demandé : **ce dépôt est en C++, donc il n'entre pas.** Le back de FinTerminal est en Python ; brancher un décodeur C++ voudrait dire ajouter une chaîne de compilation, un binding et un build Railway pour gagner une vitesse de décodage dont un horizon de 3 à 10 ans n'a strictement aucun usage.
Et par-dessus : dernier commit **2018-11-01**, aucune CI, un seul fichier de test, et une source qui n'existe plus.

**Ce qu'on en garde** : rien que `iex_parser` ne donne déjà mieux. Si la question du format IEX-TP revient, `messages.py` en Python se lit en dix minutes ; `iex_messages.cpp` ne vaut d'être ouvert que pour lever une ambiguïté de spec.

**Et à écrire dans l'artefact** : le nom `iex-cppparser` n'existe pas, il faut le remplacer par `rosskidson/IEX_pcap` — ou, plus utile, le retirer, puisque la porte est fermée dans tous les cas.
