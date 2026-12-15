# P21 — `rob-blackbourn/iex_parser` (Python)

Mesuré le 15/12/2026. Le dépôt a été **lu** via Gitingest ; **aucun code n'a été exécuté ni installé**.

## Fiche d'identité (`gh api`)

| Champ | Valeur |
|---|---|
| Dépôt | `rob-blackbourn/iex_parser` |
| Langage | **Python** |
| Licence | **Apache-2.0** (`.license.spdx_id`) |
| Archivé | non |
| Étoiles | 31 |
| Fork | non |
| Créé | 2019-05-06 |
| **Dernier commit (branche `master`)** | **2022-01-22T09:01:03Z** — `repos/.../commits?per_page=1 → .[0].commit.committer.date` (le `pushed_at` dit 2022-01-22T09:07:33Z, cohérent) |
| Issues ouvertes | 8 |
| Taille | 156 Ko |
| Tests | **aucun** — 13 fichiers au total, pas de dossier `tests/`, pas de fichier `test_*.py` |
| CI | **aucune** — `repos/.../contents/.github/workflows` → 404 |
| Dépendances | `python = "^3.7"`, **`scapy = "^2.4"`** (dev : autopep8, mypy 0.740, pylint) |
| Publié | PyPI (`pip install iex_parser`), version 1.7.0 |

## Ce qu'il fait

Parseur des fichiers pcap HIST d'IEX : **DEEP 1.0** et **TOPS 1.5 / 1.6**. Il lit le `.pcap.gz` tel que téléchargé (pas besoin de décompresser), extrait les paquets UDP IEX-TP et décode les messages.

Pour la case « carnet d'ordres », le message qui compte est `price_level_update` : côté (`b'S'`/`b'B'`), prix (`Decimal`), taille, horodatage à la microseconde, symbole. C'est **exactement la profondeur par niveau de prix** que le lot P21 demande — rejouer la suite de ces messages reconstruit le carnet agrégé d'une séance.

Deux outils en ligne de commande livrés : `iex-to-csv` et `iex-to-json`, tous deux avec un filtre `-t <ticker>`, ce qui permet de ne garder qu'un titre. Le README est franc sur la performance : la lecture est lente parce que le pcap est plein de paquets « vides », et l'auteur écrit lui-même que la seule solution est de **pré-convertir** le pcap en CSV/JSON. Autrement dit : pas de lecture à la volée depuis un endpoint, il faut un pipeline de pré-traitement.

## Schéma

**GitDiagram : non obtenu.**
`curl` sur `https://gitdiagram.com/rob-blackbourn/iex_parser` → HTTP 200, 51 779 octets, `text/html; charset=utf-8`, mais le contenu ne porte que des marqueurs « Loading » / « Mermaid » : le diagramme est généré côté navigateur. `WebFetch` sur la même URL → **HTTP 404**. Rien de lisible.

Structure relevée par Gitingest à la place (13 fichiers) :

```
iex_parser/
  parser.py      -> scapy PcapReader -> Ether/UDP -> file d'attente (thread) -> decode_message
  messages.py    -> struct.unpack par type de message (DEEP_1_0, TOPS_1_5, TOPS_1_6)
  conversions.py
  iex_to_csv.py  -> CLI iex-to-csv
  iex_to_json.py -> CLI iex-to-json
examples/        -> read_deep.py, read_tops.py, deep_pcap_to_json.py, load_json.py
```

## Les trois portes

- **Porte A — Accès : ouverte.** Dépôt public, pas de clé, pas de compte, pas de service payant, pas de détection de robot. Apache-2.0 n'interdit pas la reprise.
- **Porte B — Utilité : ouverte sur le papier.** `price_level_update` répond précisément à la case « profondeur du carnet par niveau de prix ». Mais **son entrée n'existe plus** : voir `P21-IEX-source.md`, les pcap HIST actions sont injoignables (403 partout, page officielle : « not currently available for direct download »). Un lecteur sans fichier à lire ne calcule rien. Et le seul HIST gratuit encore annoncé par IEX est sur les **options**, en **Options Common Transport Protocol** — que ce parseur, bâti sur IEX-TP/DEEP 1.0, ne décodera pas.
- **Porte C — Licence : ouverte.** Apache-2.0, ni absente ni AGPL ni GPL.

## Note sur 20

| Critère | Note | Justification |
|---|---|---|
| Utilité /5 | 4 | Le bon message, le bon format, un filtre par ticker. −1 : lecture lente, impose un pré-traitement, et ne couvre que DEEP 1.0 / TOPS 1.5-1.6 (pas DEEP+ ni les specs options). |
| Licence /3 | 3 | Apache-2.0. |
| Poids des dépendances /3 | 1 | **`scapy`** pour lire un pcap : une bibliothèque de manipulation de paquets réseau complète, lourde et sans rapport avec le reste du back. Un back FastAPI qui n'a aucune raison d'embarquer scapy. |
| Maintenance /2 | 0 | Dernier commit **2022-01-22**, soit ~4 ans ; 8 issues ouvertes ; aucune réponse à la disparition de HIST. |
| Tests et CI /2 | 0 | **Aucun test, aucune CI** (13 fichiers, workflows → 404). |
| Provenance /2 | 1 | Auteur individuel, 31 étoiles, publié sur PyPI. Pas une organisation, pas d'adoption large. |
| Doublon /2 | 2 | Rien d'équivalent dans le back : aucune lecture de pcap, aucune profondeur de carnet. |
| **Coût réseau /1** | **non mesuré** | Impossible : aucun `Content-Length` de fichier DEEP lisible (403). Indice tiers non vérifié : « 13+ TB » pour l'archive complète, soit plusieurs Go/séance. |

**Total : non totalisé** — un critère est « non mesuré », la règle P0 interdit de totaliser.
Sous-total des sept critères mesurés : **11 / 19**, et il tomberait à 11/20 au mieux : **la zone « s'inspirer », jamais « retenu »**.

## Décision

**Écarté pour aujourd'hui — en réserve, pas retenu.**

Ce n'est pas le lecteur qui pèche : c'est le meilleur des quatre, le seul en Python, sous Apache-2.0, et il décode précisément le message dont la case a besoin. Il tombe sur deux choses :

1. **Sa source est tarie.** IEX ne publie plus les pcap HIST actions (403 sur le listing, 403 sur le bucket, page officielle explicite). Intégrer un parseur dont l'entrée n'existe pas est du code mort.
2. **Même si HIST revenait, il coûterait trop cher ici.** Plusieurs Go par séance à faire transiter et décompresser avant tout filtrage, sur un back Railway qui a déjà écarté GDELT pour 538 Mo/jour, avec en plus `scapy` à embarquer, zéro test et zéro CI, pour une donnée qu'IEX lui-même qualifie de « reference point only, rather than as a basis for making trading decisions ».

**Ce qu'on en garde** : le format. `messages.py` est une lecture courte et claire de la spec IEX-TP/DEEP 1.0 — c'est la meilleure documentation exécutable du format si la question du carnet revient un jour avec une source vivante.
