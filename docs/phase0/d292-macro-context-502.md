# D292 — `/macro-context` rend 502 sur un cache froid

## Les critères, posés avant de toucher au code

La file demandait explicitement de mesurer avant de corriger, et nommait trois
pistes. Ce protocole les reprend et ajoute ce qu'il faut pour pouvoir les
départager plutôt que d'en choisir une d'avance.

- **C1 — d'où viennent les 24 s ?** Combien d'appels sortants, lesquels, et
  combien chacun coûte. **Si un seul symbole domine, le correctif est de le
  traiter à part, pas de cacher l'ensemble.**
- **C2 — ces lectures sont-elles déjà faites ailleurs ?** La route porte un
  commentaire « D60 : la même lecture que la page Marchés ». Si c'est littéral —
  la même fonction — alors le payload par symbole est identique et un cache
  partagé est possible. **Si ce n'est pas la même fonction, le commentaire est
  faux et partager changerait le payload servi.**
- **C3 — le TTL est-il plus court que l'intervalle réel entre deux
  chargements ?** Un cache de 5 min sur une page ouverte deux fois par jour ne
  sert jamais personne.
- **C4 — un cache par symbole ne doit pas EMPILER deux retards.** Le dépôt
  interdit déjà qu'un cache se superpose à un autre sans mesurer la somme
  (`quality` à 24 h sous `fundamentals_long` à 7 j). Si la somme dépasse ce que
  la page tolère, **c'est le correctif qu'on revoit**, pas le seuil.

## Ce que ce lot ne fera pas

- **Il ne touchera pas à l'épingle `yfinance<0.3`**, qui est une garde portant sa
  raison en commentaire et verrouillée par `tests/test_yfinance_pin.py`.
- **Il ne fabriquera pas de parallélisme** en donnant une session par appel :
  ce serait une modification de la plomberie du fournisseur, sans mesure de ce
  qu'elle casse ailleurs.
- **Il ne masquera pas le coût derrière un 200 dégradé** tant qu'un correctif
  qui le SUPPRIME est disponible. Un `unavailable_reason` sur une route qui
  pourrait répondre juste serait une panne acceptée par confort.

## C1 — onze appels, et le coût est RÉPARTI

Pour les six lignes ouvertes du portefeuille :

| phase | appels |
|---|---:|
| `_line_benchmark` → `get_info` (lignes sans règle d'indice : CRWD, NVO) | **2** |
| `get_yahoo_quote_enriched` (symboles uniques) | **9** |
| **total sortant à froid** | **11** |

Les neuf symboles : `^FTSE`, `^GDAXI`, `^GSPC`, `BZ=F`, `CL=F`, `GC=F`, `HG=F`,
`NG=F`, `SI=F`.

Coût par symbole, mesuré en série, cookie Yahoo déjà chaud :

| symbole | coût |
|---|---:|
| `^GSPC` | 0,84 s |
| `BZ=F` | 0,93 s |
| `^GDAXI` | 0,96 s |
| `^FTSE` | 1,20 s |
| `CL=F` | 2,97 s |
| `GC=F` | 3,49 s |
| `NG=F` | 3,49 s |
| `SI=F` | 3,50 s |
| `HG=F` | 3,51 s |
| **total** | **20,90 s** |

**Aucun symbole ne domine** : le plus cher pèse 17 % du total, les trois plus
chers 50 %. Les cinq contrats à terme métaux et gaz coûtent à eux seuls ~17 s.
**Il n'y a donc personne à traiter à part**, et c'est ce qui écarte la première
hypothèse du protocole.

Et le chiffre reproduit la production : **20,90 s ici contre 24,27 s mesurés en
prod**, pour une passerelle qui abandonne vers 24 s. La route tombe exactement
sur la limite.

## Le `gather` n'apporte RIEN, et j'ai d'abord conclu l'inverse

C'est la mesure la plus instructive du lot, et elle commence par mon erreur.

| passage | durée |
|---|---:|
| un appel seul, cookie froid (`^GSPC`) | **0,77 s** |
| 9 en parallèle, 1ᵉʳ passage | **20,92 s** |
| 9 en parallèle, 2ᵉ passage, cookie chaud | **21,01 s** |
| **9 EN SÉRIE, cookie chaud** | **21,00 s** |

**Parallèle et série coûtent exactement la même chose.** `asyncio.gather` sur ce
service ne parallélise rien — et le pool de threads fait **12** pour 9 appels,
donc ce ne sont pas les threads qui manquent. Quelque chose sérialise le travail
en aval, très probablement la session `curl_cffi` partagée par le service.

**Ma première conclusion était fausse, et il faut dire pourquoi.** J'avais lu
« 9 appels coûtent 27 fois un appel seul » et j'en avais conclu que *le
parallélisme lui-même* était le coût, donc que sérialiser ferait gagner un
facteur 3. L'erreur est dans la référence : mon appel seul était `^GSPC`, qui est
**le symbole le MOINS cher des neuf** (0,84 s). Le coût moyen réel est de 2,33 s.
Une fois la bonne référence prise, les trois passages tombent à la même seconde.

C'est exactement le défaut que ce dépôt me reproche ailleurs : **une conclusion
écrite avant que la mesure ne soit complète.** La garde qui l'a attrapée est
d'avoir cherché à réfuter ma propre explication — ici l'hypothèse de la course
au cookie — au lieu de la confirmer.

**Portée au-delà de D292** : `_market_snapshot` est le chemin commun des quatre
snapshots de la page Marchés, et il emploie le même `gather`. Les indices en
comptent **13** et les matières **9**. Le défaut n'est donc pas propre à
`/macro-context`.

## C2 — c'est littéralement la même lecture, et le commentaire D60 est exact

```python
async def _market_snapshot(self, mapping):
    results = await asyncio.gather(
        *(self.get_yahoo_quote_enriched(mapping[k]) for k in labels), ...
    )
```

La page Marchés appelle **`get_yahoo_quote_enriched`, symbole par symbole** —
la même fonction que `/macro-context`. Le payload par symbole est donc identique
au bit près, et le commentaire « D60 : la même lecture que la page Marchés,
sinon les deux se contredisent » est littéral, pas approximatif.

Et la couverture est totale :

| symboles dont `/macro-context` a besoin | 9 |
|---|---:|
| déjà dans le snapshot **indices** (13 symboles) | `^FTSE`, `^GDAXI`, `^GSPC` |
| déjà dans le snapshot **commodities** (9 symboles) | `BZ=F`, `CL=F`, `GC=F`, `HG=F`, `NG=F`, `SI=F` |
| **couverts** | **9 sur 9** |
| non couverts | **aucun** |

> **Les deux pages lisent les mêmes neuf symboles, par la même fonction, et
> paient deux fois.**

## C3 — ce qui est caché, et ce qui ne l'est pas

| ce qui est caché | clé | TTL |
|---|---|---:|
| le payload entier de `/macro-context` | `portfolio:macro_context:v7` | **300 s** |
| le snapshot indices entier | `markets:indices:…` | 300 s |
| le snapshot commodities entier | `markets:commodities:…` | 300 s |
| **une quote enrichie, par symbole** | **aucune** | **—** |

`get_yahoo_quote_enriched` **n'a aucun cache**. Le dépôt porte pourtant un TTL
`quote` de 60 s, que cette fonction ne lit pas.

Trois caches de payload entier, aucun cache de l'unité qu'ils partagent : chaque
expiration de l'un des trois repaie les neuf lectures pour son propre compte.
C'est la cause du 502, et elle est structurelle, pas accidentelle.
