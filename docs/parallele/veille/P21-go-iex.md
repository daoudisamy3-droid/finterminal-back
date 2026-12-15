# P21 — `timpalpant/go-iex` (Go)

Mesuré le 15/12/2026. Dépôt **lu** via Gitingest (`-e "*.pcap*" -e "*.gz"`) ; **aucun code exécuté, rien installé**.

## Fiche d'identité (`gh api`)

| Champ | Valeur |
|---|---|
| Dépôt | `timpalpant/go-iex` |
| Langage | **Go** |
| Licence | **LGPL-3.0** (`.license.spdx_id`, confirmé dans le fichier LICENSE : « GNU LESSER GENERAL PUBLIC LICENSE Version 3 ») |
| Archivé | non |
| Étoiles | 93 (le plus étoilé des quatre) |
| Créé | 2017-06-30 |
| **Dernier commit (branche `master`)** | **2019-01-19T16:55:55Z** — soit ~8 ans (attention : `pushed_at` dit 2019-11-02, c'est un push de branche annexe, pas un commit de `master`) |
| Issues ouvertes | 5 |
| Taille | 5,9 Mo |
| Tests | **oui** — `iextp/iextp_test.go`, `iextp/deep/deep_test.go`, `iextp/tops/tops_test.go`, `pcap_test.go`, `client_test.go`, `interface_test.go` |
| CI | `.travis.yml` — **Travis CI, service mort pour l'open source**. Pas de GitHub Actions (`contents/.github/workflows` → 404) |

## Ce qu'il fait

Deux choses, et c'est important de les séparer :

1. **Un client de l'ancienne IEX Developer API** (`client.go`, `interface.go`, `testdata/responses/*.json`) — **entièrement mort** : IEX a retiré l'IEX API le 18/11/2021, et IEX Cloud a été arrêté le 31/08/2024. Cette moitié du dépôt ne sert plus à rien.
2. **Un décodeur pcap IEX-TP** (`pcap.go`, `iextp/iextp.go`, `iextp/deep/deep.go`, `iextp/tops/tops.go`) avec deux outils, `pcap2csv/` et `pcap2json/`. C'est la partie qui répondrait à la case P21 — même logique que `iex_parser`, en Go.

À noter : contrairement à `iex_parser` (qui s'appuie sur `scapy`), le décodage pcap est fait maison, donc léger en dépendances. C'est son seul avantage technique réel.

## Schéma

**GitDiagram : non obtenu.** `WebFetch` sur `https://gitdiagram.com/timpalpant/go-iex` → **HTTP 404**. Le service rend ses diagrammes en JavaScript (`curl` sur les autres dépôts → HTTP 200 mais contenu « Loading » seulement).
Structure Gitingest (37 fichiers) :

```
client.go / interface.go / doc.go      -> client IEX Developer API (mort)
pcap.go                               -> lecture du conteneur pcap
iextp/iextp.go                         -> transport IEX-TP v1
iextp/deep/deep.go, iextp/tops/tops.go -> décodage des messages
pcap2csv/main.go, pcap2json/main.go    -> CLI de conversion
consolidator/bars.go                   -> agrégation en barres
testdata/responses/*.json              -> fixtures de l'API morte
```

## Les trois portes

- **Porte A — Accès : ouverte.** Public, pas de clé, pas de compte, pas de service payant.
- **Porte B — Utilité : FERMÉE.**
  1. **Le langage.** L'arbitrage 5 vise nommément C++ et Java, mais la raison vaut telle quelle pour Go : le back est en **Python**, et ajouter Go, c'est ajouter un écosystème entier (toolchain, build Railway, un binaire à appeler en sous-processus) pour un gain de vitesse de décodage sans le moindre effet sur un portefeuille tenu 3 à 10 ans. **Go n'entre pas non plus.** Au mieux « s'inspirer ».
  2. **L'entrée n'existe plus** : pcap HIST actions injoignables (403 sur le listing et sur le bucket — voir `P21-IEX-source.md`).
  3. Et la moitié « client API » du dépôt vise des endpoints retirés en 2021.
- **Porte C — Licence : fermée au sens P0.** **LGPL-3.0** : copyleft. La règle du projet pose « GPL = les données jamais le code → au mieux s'inspirer ». La LGPL est plus souple que la GPL (liaison autorisée sans contaminer), mais toute reprise ou modification du code lui-même reste sous copyleft. Pour un back qu'on veut garder libre de contrainte, **plafond « s'inspirer »**.

**Deux portes fermées. On ne note pas.**

## Note sur 20

**Non notée.** Portes B et C fermées ; de surcroît le critère coût réseau est « non mesuré » (aucun `Content-Length` de fichier DEEP lisible), ce qui interdirait de totaliser de toute façon.

## Décision

**Écarté. Au mieux « s'inspirer ».**

C'est le dépôt le plus étoilé et le mieux testé du décodage IEX-TP, avec le bon réflexe d'écrire son propre lecteur pcap plutôt que d'embarquer scapy. Mais il est **en Go**, pas en Python : même raisonnement que pour le C++ et le Java, un écosystème de plus à maintenir pour des microsecondes qui ne servent à rien ici. Il est **sous LGPL-3.0**, donc le code ne se reprend pas librement. Son dernier commit sur `master` date du **19/01/2019**, sa CI est sur un Travis mort, et la moitié de son code vise une API retirée depuis 2021.

**Ce qu'on en garde** : `iextp/deep/deep.go` et ses tests sont la référence la plus propre du format DEEP. Lecture seule, jamais de reprise de code (LGPL).
