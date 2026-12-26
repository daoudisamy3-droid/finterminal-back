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
