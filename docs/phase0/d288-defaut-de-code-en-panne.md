# D288 — un défaut de code servi comme une panne de fournisseur : critères AVANT la mesure

**Poussé avant toute lecture.** Le défaut a été rencontré, pas supposé : pendant
D251, une constante non importée dans `FredClient` a levé `NameError`, le
`except Exception` de `get_series_observations` l'a avalée, et la route a servi
`source: "none"`. Les tests de la route ont lu cela comme **une coupure de
FRED** (`assert 'none' == 'fred'`), et il a fallu quarante-quatre échecs pour
remonter à une ligne d'import.

La doctrine de dégradation gracieuse est juste : une clé absente ou un
fournisseur muet ne doivent jamais mettre l'API par terre. Ce qui ne l'est pas,
c'est que **mon bug et la panne d'un tiers sortent par la même porte, avec le
même mot**.

## Les quatre critères

### C1 — combien de ces gardes peuvent attraper autre chose que du réseau ?

**Mesure** : pour chaque `except Exception` des cinq clients qui « ne lèvent
jamais » (Finnhub, FRED, TwelveData, BCE, CFTC), injecter une à une les familles
d'exception — `NameError`, `AttributeError`, `KeyError`, `TypeError`,
`ZeroDivisionError` d'un côté ; `httpx.ConnectError`, `httpx.ReadTimeout`,
`asyncio.TimeoutError`, erreur de décodage JSON de l'autre — et relever ce que
le client **sert** et ce qu'il **journalise**.

**Réfutation** : si une seule de ces gardes distingue déjà les deux familles, le
constat ne vaut pas pour elle et elle sort du lot.

### C2 — le journal permet-il aujourd'hui de faire la différence ?

**Mesure** : le niveau et le texte exact de la ligne émise pour un `NameError`,
comparés à ceux émis pour un `ReadTimeout`, sur la même méthode.

**Décision posée d'avance** : si les deux lignes ont le **même niveau** et un
texte qui ne nomme pas le type, le constat tient entièrement — un exploitant qui
lit `WARNING ... indisponible` n'a aucune raison d'aller chercher un bug.

### C3 — la correction change-t-elle ce qui est SERVI ?

**Mesure** : le statut HTTP et le payload de chaque route concernée, avant et
après, sur les deux familles d'exception.

**Décision posée d'avance** : **un seul statut différent et le correctif est
faux.** La dégradation gracieuse ne se négocie pas ; seul le journal doit
changer. Un `500` gagné en route serait un échec du lot, pas un progrès.

### C4 — un défaut de code peut-il être rendu BRUYANT dans les tests sans les casser ?

C'est la partie qui vaut le plus : un journal en `ERROR` ne sert que si
quelqu'un le lit, et personne ne lit les journaux d'une suite de tests. La
piste est de **relancer** l'exception quand elle sent le défaut de code, mais
uniquement sous test.

**Mesure** : combien de tests du dépôt injectent délibérément une exception non
réseau dans l'un de ces cinq clients, et casseraient donc.

**Décision posée d'avance** :
- **zéro ou un** test concerné → on relance sous test, et le défaut devient
  impossible à confondre ;
- **plus d'un** → la relance casserait des tests qui ont leur raison d'être, et
  on s'en tient au niveau de journal, en le disant.

## Ce que ce lot ne fera pas

- **Aucun changement de statut, de champ ou de forme de payload.**
- **Aucune suppression de garde** : on ne retire pas la dégradation gracieuse,
  on la rend lisible.
- **Aucune heuristique sur le MESSAGE de l'exception** : on classe par **type**,
  jamais par le texte — un message est de la donnée du fournisseur, pas un
  contrat.

## Ce que la mesure a trouvé — et elle réduit le périmètre du constat

### C1 — trois clients sur cinq, pas cinq

Chaque famille d'exception a été injectée dans le `client.get` de chacun des cinq
clients, puis la méthode publique appelée, en relevant **ce qui est servi** et
**ce qui est journalisé**. Aucun appel réseau réel : le transport est remplacé.

| client | erreur de CODE | erreur de RÉSEAU |
|---|---|---|
| FRED | **avalée** → `WARNING … unexpected: NameError` | `WARNING … failed` |
| Finnhub | **avalée** → `WARNING … unexpected error` | `WARNING … failed` |
| TwelveData | **avalée** → `WARNING … unexpected error` | `WARNING … failed` |
| **BCE** | **PROPAGE** — rien n'est avalé | `WARNING` |
| **CFTC** | **PROPAGE** — rien n'est avalé | `WARNING` |

**La clause de réfutation du critère C1 s'applique à deux clients sur cinq.** BCE
et CFTC réduisent leur garde large au seul `resp.json()` et laissent remonter
tout le reste. Elles sortent du lot, et **rien n'a été changé chez elles** —
un test vérifie qu'elles n'ont pas été touchées, précisément pour que le
prochain lecteur ne les recâble pas « par cohérence ».

C'est le troisième lot de suite où la file annonce un périmètre que la mesure
corrige : D290 disait douze routes pour treize, D254 annonçait un cache portant
qui ne l'était pas, D288 disait cinq clients pour trois.

**Et ma propre heuristique de lecture était fausse.** J'ai d'abord mesuré la
*largeur* de chaque garde par AST, en comptant les instructions protégées —
toutes en protègent **une seule**. La conclusion aurait été « toutes étroites,
donc aucune ne peut avaler un NameError », et elle aurait été fausse : l'unique
instruction de `_safe` est `return await coro()`, c'est-à-dire **tout le travail
du client**. La largeur en lignes ne dit rien ; ce que l'appel fait
transitivement décide. Seule l'injection a tranché.

### C2 — le journal ne permettait pas de faire la différence

Le constat tient entièrement sur les trois clients retenus. Le niveau est
**WARNING dans les deux cas**, et un exploitant qui filtre sur `ERROR` ne voyait
rien. Le mot `unexpected` tentait bien une distinction — **et il se trompait dans
les deux sens** : `asyncio.TimeoutError` et `json.JSONDecodeError`, deux symptômes
de fournisseur, sortaient eux aussi en `unexpected error`, exactement comme un
`NameError`. Une distinction fausse sur la moitié des familles réseau ne vaut pas
mieux que pas de distinction.

### C3 — rien de ce qui est SERVI ne change

La même injection, après correctif : **`None` dans les deux cas, comme avant**.
Seuls le niveau et le texte du journal changent. Périmètre local — FRED,
Finnhub, TwelveData, macro, routage, résilience, secteurs, DCF, note du matin —
**1 651 passés, 0 échec**.

Et l'aide ne lève jamais, pas même sur une exception dont le `__str__` explose :
le critère disait *un seul statut différent et le correctif est faux*, et le
seul endroit d'où une exception aurait pu repartir est verrouillé par un test.

### C4 — un seul test injecte une exception non réseau, et il a raison de le faire

Le relevé en trouve **un** : `tests/test_source_resilience.py:671`, qui lève
`RuntimeError("FRED muet")` pour simuler un fournisseur muet.

La décision posée d'avance autorisait alors la relance sous test. **Elle n'a pas
été prise, et c'est ce test-là qui l'a empêchée** : il montre qu'une
`RuntimeError` est un vocabulaire légitime pour « le fournisseur ne répond
pas ». La famille des défauts de code est donc **étroite à dessein** —
`KeyError`, `ValueError`, `IndexError` et `RuntimeError` n'y sont PAS, bien
qu'un bug en produise souvent, parce qu'un payload mal formé produit exactement
ces quatre-là.

> Mieux vaut manquer un bug que désigner un coupable au hasard.

Conséquence assumée, et elle est visible dans la mesure : un `KeyError` sort
toujours en WARNING après correctif. Le lot ne prétend pas attraper tous les
défauts de code, seulement ceux dont le **type** ne laisse aucun doute.

## La décision

| point | décision |
|---|---|
| classification | par **TYPE**, jamais par le message — un message est de la donnée du fournisseur |
| famille retenue | 11 types sans cause réseau possible (`NameError`, `AttributeError`, `TypeError`, `UnboundLocalError`, `ZeroDivisionError`, `ImportError`, …) |
| famille écartée | `KeyError`, `ValueError`, `IndexError`, `RuntimeError` — un payload biscornu les produit |
| journal | **ERROR avec la pile** pour un défaut de code, **WARNING inchangé** pour une panne |
| clients câblés | FRED (4 gardes), Finnhub (1), TwelveData (1) |
| clients non touchés | **BCE et CFTC**, disculpés par la mesure, et un test le verrouille |
| relance sous test | **écartée**, sur la foi du test qui simule un fournisseur muet |
| ce qui est servi | **inchangé**, vérifié par la même injection avant et après |
