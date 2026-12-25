# D252 (F64) — la BCE a son propre budget de débit

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de la
décision, et `docs/phase0/d252-limiteurs-yahoo-bce.md` celui des mesures.

## La décision

`ECB_LIMITER = RateLimiter(2.0, capacity=22)`, déclaré dans
`app/services/ecb.py`, consommé sur **l'unique point de sortie HTTP** du client.

- **Le débit est REPRIS**, pas mesuré : 2 req/s, celui de la Bundesbank, seul
  précédent du dépôt pour cette classe de source (API SDMX d'une banque
  centrale, sans clé, sans limite documentée). Deux clients tiers publics pacent
  à 1 et 4 req/s : cela encadre le choix sans l'autoriser.
- **La rafale est MESURÉE** : 22, la courbe euro servie dans ses deux variantes
  de notation, le chemin le plus lourd du code. Aucune page réellement servie
  n'attend — et c'est voulu.

## Pourquoi, alors que le dépôt avait écrit l'inverse

`app/config.py` écrivait « la BCE n'a pas de limiteur du tout (gratuite,
illimitée, sans clé) ». **Gratuite et sans clé sont vérifiables ; « illimitée »
ne l'a jamais été.** Relevé le 2026-12-25 : la BCE **ne publie aucune limite**.

« Aucune limite publiée » et « aucune limite » ne sont pas la même phrase — et
le dépôt le savait, puisqu'il a tranché l'**inverse** pour la Bundesbank sur la
**même preuve** : « aucune limite n'est documentée, d'où la prudence ».

**Ce lot referme une incohérence interne, pas un risque nouveau.** La règle « un
limiteur par fournisseur, aucune exception de commodité » n'avait pas d'exception
écrite ; elle avait une exception *raisonnée*, et le raisonnement portait sur un
fait non établi.

## Pourquoi la rafale n'est pas celle du voisin

Mesuré : tableau de bord 7 appels, courbe une variante 11, **courbe deux
variantes 22**, taux de référence 1. Une rafale de 5 aurait fait attendre la
courbe **8,5 s** sans rien protéger : la rafale du trafic légitime est **bornée
par le code**. Le rôle de ce limiteur est de borner la **boucle pathologique**.

Un test le prouve dans les deux sens : 22 acquisitions ne dorment pas, 25 en font
dormir 3.

## Ce qui rend ce budget vérifiable

**Le client BCE n'a qu'UN point de sortie HTTP.** Un test le compte par analyse
syntaxique et exige qu'il reste unique : un second serait un appel **hors
budget**, et aucun test fonctionnel ne le dirait. C'est la même forme de garde
que `SEC_LIMITER`, dont la sanction est un bannissement par IP.

## Yahoo (F36) : pas livré, et la raison est structurelle

`yfinance` est **synchrone et émet ses requêtes elle-même**. Un `acquire()` posé
avant `to_thread` compterait **nos appels**, pas les requêtes émises — c'est
exactement ce que `SEC_LIMITER` a dû résoudre pour edgartools avec
`_run_metered`, le limiteur passé **dans** le thread.

Le même dispositif est le seul honnête ici, mais il demande d'abord de mesurer
**combien de requêtes chaque point d'entrée émet**. Un budget posé sur la
mauvaise grandeur est pire qu'un budget absent : il se croit tenu. Cette mesure
n'est pas faite, et le lot le dit plutôt que de le deviner.
