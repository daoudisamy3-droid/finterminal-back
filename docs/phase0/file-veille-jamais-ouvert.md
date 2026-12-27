# La file affirmait « jamais ouvert » sur un travail déjà sur le disque

Mesure du 2026-12-27, à la suite de R98 (`#1402`).

## Ce qui a déclenché la mesure

R93 (`#1400`) avait trouvé que **les quatre fiches de son lot existaient déjà**,
avec leur note et leur verdict. La leçon a été écrite, documentée et verrouillée
par un test de contenu. **Six jours plus tard, R98 a répété le défaut au lot
suivant** : `P8-ai-hedge-fund.md` (18/20) et `P8-FinRobot.md` (17/20) étaient là
depuis le 15/12, et la ligne de la file disait « jamais mesurés ».

La conclusion de R98 était qu'**une leçon écrite ne protège de rien tant qu'elle
n'est pas un contrôle**, et elle nommait la garde manquante. Ce document est la
mesure qui a suivi, et `tests/test_file_veille_coherente.py` est la garde.

## Ce que la garde a trouvé, et que le balayage à la main avait manqué

Le balayage à la main — comparer les fiches de `docs/parallele/veille/` aux
lignes `R` encore `PRÊT` — avait relevé **deux cas**, R99 et R103. **La première
version du contrôle en a levé six**, soit **quatre de plus**. C'est l'argument
le plus net en faveur d'un contrôle plutôt que d'une relecture : la relecture
avait raison sur ce qu'elle a vu, et aveugle sur le reste.

**Mais quatre des six étaient des faux positifs, et c'est la seconde leçon.**

| ligne | ce que la ligne dit vraiment | verdict |
|---|---|---|
| **R99** | « Lot P9 du Parallèle, **jamais ouvert** » | **mensonge** |
| **R103** | « cinq dépôts **jamais lus** » | **mensonge** |
| R105 | « **PRÊT après R98** » | honnête : une dépendance déclarée |
| R110 | « **PRÊT — mais BLOQUÉ PAR R111** », et porte le compte « cinq des onze candidats sont notés » | honnête : un blocage déclaré **et chiffré** |

**Une ligne qui déclare sa dépendance ou son blocage ne ment pas** — et un
contrôle qui la signale quand même apprend à être ignoré, donc ne protège plus de
rien. C'est le défaut classique d'une garde trop large, et il a été corrigé avant
publication : le contrôle ne mord que sur **l'affirmation fausse**.

## Le contrôle, dans sa forme définitive

Une ligne est fautive quand **les deux** conditions tiennent :

1. un document de `docs/parallele/veille/` **se réclame d'elle** — « ligne R99 »,
   « Ligne **R103** », « lot P13 (ligne R110) » ;
2. la ligne **affirme** que personne n'y a touché : `jamais ouvert`,
   `jamais mesuré`, `jamais lu`.

Résultat après correction : **R99 et R103, zéro faux positif.**

**Trois garde-fous protègent le contrôle lui-même**, parce qu'un contrôle muet est
pire qu'aucun contrôle :

- la file doit porter **au moins 30 lignes `R`** — un parseur cassé rendrait le
  contrôle vert ;
- **au moins cinq fiches** doivent nommer leur ligne — sinon le contrôle ne
  couvrirait presque rien ;
- la file doit encore **employer au moins une des trois formes** cherchées — le
  jour où elle change de vocabulaire, le test échoue et oblige à lui apprendre la
  forme neuve, au lieu de passer au vert en silence.

Le troisième est le plus important, et c'est la leçon des compteurs d'outils MCP
appliquée ailleurs : **un contrôle qui cherche une formulation se périme quand la
formulation change, et il se périme SANS BRUIT.**

## Les deux lignes, refermées sans rien refaire

**R99 — `docs/parallele/veille/P9-DECISION.md`, 13 517 octets, campagne du
2026-12-15.** Le document s'intitule « ligne **R99** ». Les quatre candidats sont
notés avec leur licence lue dans le dépôt, leur dernier commit et leur compte de
dépendances : **marimo 18/20 retenu**, **Grist 14/20** retenu par la grille mais
non adopté pour P9, **Ghostfolio** et **Fincept Terminal** non notés (porte C
fermée, AGPL) et rangés en « s'inspirer ». Les quatre fiches existent.

Sa section « ce que ça ne prouve pas » porte une correction de méthode qui vaut
au-delà du lot : **le contrôle prescrit sur GitDiagram donne un faux négatif.**
`grep -c flowchart` rend **0** sur Grist, ce qui ferait écrire « diagramme non
obtenu », alors que la page sert bien un diagramme — en `graph TB` et non en
`flowchart TD`. Le contrôle honnête est
`grep -ci 'flowchart\|graph T[BD]\|subgraph'`, suivi de la lecture du bloc.

**R103 — `docs/parallele/veille/P13-DECISION-GH6-10.md`, 13 843 octets, même
campagne.** Le document s'intitule « Ligne **R103** » et écrit que les trois
dépôts marqués « non lu (limite de lecture) » **le sont maintenant**. Les cinq
sont décidés : `sql-stock-market-data-warehouse` (MIT) écarté porte B,
`SQL---Finance-and-Market-Analysis` et `hong1yuan/market` — **licence absente,
donc tous droits réservés** — écartés portes B **et** C, `Book-MathFinance`
(**CC BY-NC 4.0**) classé NOTION, `formal-mathfin` traité.

Sa section « ce que ça ne prouve pas » est exemplaire sur un point :
`hong1yuan/market` n'a pas été lu en entier (242,7 k jetons, dont l'essentiel est
un gabarit Bootstrap), **et aucune lecture ne rouvrirait une licence absente** —
une limite nommée dont on démontre qu'elle ne change rien à la décision.

**Aucun travail n'a été refait, aucune note révisée.** Les deux lignes sont
refermées **en citant ce qui existe**, et `lots_livres` passe de **564 à 566**.

## Ce que cette mesure ne prouve pas

- **Que les deux travaux soient complets.** Ils sont *faits* : leurs documents le
  disent, datés, avec leur grille et leurs limites. Rien ici ne les ré-audite.
- **Qu'il n'y ait pas d'autres lignes dans ce cas.** Le contrôle ne voit que les
  lignes qu'un document **nomme**. Une fiche qui ne cite pas sa ligne reste
  invisible, et c'est la limite assumée de cette forme : elle échange de la
  couverture contre zéro faux positif. Le balayage manuel reste nécessaire pour
  les fiches muettes — **mais il a déjà montré qu'il en manque**.
- **Que la garde empêche le défaut d'origine.** Elle le rend visible **après
  coup**, à l'ouverture d'un lot comme à chaque exécution de la suite. Elle
  n'empêche personne d'écrire une seconde fiche ; c'est le test de R98 qui
  interdit ce doublon-là, et seulement pour ces deux dépôts.
