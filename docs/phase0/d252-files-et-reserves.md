# D252 (reste) — la réserve de connexions, et ce qu'on tient pendant qu'on attend

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de
la décision.

## Ce qui reste de D252

L'audit sécurité du 2026-12-19 a relevé onze constats sous cette dette. F12,
F19, F93, F94, F159, F37 et F64 sont livrés. **Il en reste quatre, et ils se
composent** — c'est ce qui les rend plus graves que leur somme :

| constat | ce que l'audit affirme |
|---|---|
| **F24, F53** | une connexion Postgres est tenue pendant les appels SEC, Yahoo, BCE et Monte-Carlo |
| **pool** | `pool_size` et `pool_timeout` ne sont pas réglés |
| **F25** | `/dca/projection` n'a aucun cache |
| **F36** | Yahoo n'a aucun limiteur de débit |

Une connexion tenue pendant un appel réseau n'est un défaut que si la réserve
est petite ; une réserve non réglée n'est un défaut que si quelque chose la
tient longtemps. **Les deux premiers constats ne se mesurent donc PAS
séparément**, et c'est le premier critère.

## Les critères, décidés AVANT la première lecture

### C1 — la saturation : À COMBIEN DE REQUÊTES ?

**Critère : lire les paramètres de réserve RÉELLEMENT en vigueur, puis calculer
le nombre de requêtes simultanées qui l'épuisent, en prenant pour durée de
tenue celle d'un appel réseau servi.** Si ce nombre dépasse cent, les deux
constats sont réfutés — une réserve qu'une charge réaliste n'atteint pas n'est
pas un défaut de sécurité.

Le poste est mono-utilisateur, mais la réserve est partagée par **les crons
Railway, le serveur MCP et le front**, qui ne s'attendent pas les uns les
autres.

### C2 — l'étendue : COMBIEN DE ROUTES TIENNENT LA SESSION ?

**Critère : compter les routes qui reçoivent une session par `Depends(get_db)`
ET qui attendent un appel réseau avant de la rendre.** Le comptage se fait sur
le code, route par route, pas sur une impression.

En deçà de trois routes, le correctif est local et se fait ici. Au-delà de dix,
c'est un chantier de structure : on corrige la ou les routes mesurées comme les
plus lentes et on inscrit le reste, plutôt que de réécrire vingt routes dans un
lot de sécurité.

### C3 — le coût de `/dca/projection` (F25) : CACHER QUOI ?

**Critère : mesurer le temps de calcul pur de la projection, sans réseau et
sans base.** Sous cent millisecondes, « on ne cache pas ce qui ne coûte rien à
reconstruire » s'applique et F25 est réfuté. Au-dessus d'une seconde, il tient.

Et une question que l'audit ne pose pas : **la projection est-elle
déterministe ?** Un Monte-Carlo tiré au hasard ne se cache pas sans changer ce
qui est servi — deux appels identiques rendraient le même chiffre là où ils en
rendaient deux. Si le tirage n'est pas reproductible, cacher la projection
serait un changement de contrat, pas une optimisation.

### C4 — Yahoo sans limiteur (F36) : QUE PEUT-ON BORNER ?

La difficulté est connue et structurelle : `yfinance` émet ses propres requêtes
par `curl_cffi`, donc un budget posé sur nos appels ne borne pas le trafic
réel.

**Critère : compter, sur un appel servi, le rapport entre NOS appels à
`yfinance` et les requêtes HTTP réellement émises.** À un pour un, un limiteur
posé sur nos appels suffit et F36 se corrige ici. Au-delà, il ne suffit pas, et
le lot doit le dire plutôt que poser un limiteur qui rassure sans borner.

## La contrainte qui ne se négocie pas

**Aucun de ces correctifs ne doit changer ce qui est SERVI.** Régler une
réserve, fermer une session plus tôt, cacher un calcul déterministe et borner
un débit sont des changements de plomberie. Dès que l'un d'eux changerait une
valeur rendue — un Monte-Carlo figé, une réponse refusée faute de connexion —
il sort du périmètre de ce lot et s'inscrit comme chantier à part.
