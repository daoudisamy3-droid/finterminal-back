# D212-9 — des avis du conseil vides, parce que la phrase est tournée autrement

Sonde : `python -m scripts.measure_avis_tournures` (rejoue la règle sur les textes gardés dans
`mesures/avis-conseil/`, hors dépôt) ; `--fetch neuf14` lit la SEC, une fois.
Sections 1 à 3 écrites le 2026-12-17, **avant** la lecture du panel `neuf14`.

## 1. Ce qui est relevé

La dette nommait trois sociétés (Park National, Churchill Downs, Home Depot) et une cause, le
pluriel « recommend ». Compté sur 1 258 circulaires déjà lues, le pluriel est une cause mineure.
Environ 3 900 phrases portaient « recommend » puis « for » ou « against » sans être lues, dans
1 037 circulaires. Les tournures qui se répètent :

- « recommends that **the** stockholders vote », « that shareholders **of Park** vote » ;
- « recommends **voting** », « cast your vote », « vote **your shares** » ;
- le conseil loin de son verbe : « The Board has approved […] and recommends » ;
- « Board of **Trustees** », « the Trustees » ;
- des guillemets Windows non convertis, ou une espace entre le guillemet et « FOR » ;
- « WE RECOMMEND » (Home Depot, Cencora, Bath & Body Works).

## 2. Règle

On part du verbe et l'on cherche le conseil **devant lui, dans la même phrase**. Ne comptent pas :
un comité seul (« The Audit Committee of the Board recommends »), une question (« Why does the
Board recommend… »), une hésitation (« whether to recommend »), « a person it recommends for
nomination ». « We recommend » ne compte que si aucune phrase du conseil ne dit autre chose, et
jamais pour un « pour » sous la proposition d'un actionnaire, qui peut en être l'auteur.

Deux gardes ajoutées en relisant les gains un par un :

- AbbVie 2026 : le « pour » donné aux auditeurs allait à la proposition d'un actionnaire, seul
  titre numéroté du document. Un « pour » n'y va plus que s'il dit « this proposal ».
- Silo Pharma : « vote for future advisory votes […] to occur every three years » choisit une
  fréquence.

## 3. Critères

- **C0** : `PRK` n° 2 à 5, `CHDN` n° 2 et `HD` n° 1 sortent « pour ».
- **C1** : sur le panel neuf, chaque avis gagné est relu avec sa phrase ; au plus 1 % de faux, et
  aucun « pour » faux sur une proposition d'actionnaire.
- **C2** : aucun avis servi ne s'inverse, ni sur le panel neuf ni sur les quatorze d'avant ; chaque
  avis perdu est relu et s'explique par la règle (comité seul, question).
- **C3** : sur le panel neuf, la part des résolutions sans avis, votes de fréquence compris, baisse
  d'au moins un tiers.
- Panel `neuf14` : 150 circulaires `DEF 14A` réparties sur **2024/QTR2**, moins celles déjà lues,
  ouvert une fois. Un critère manqué est écrit ici, pas contourné.

## 4. Résultat

Panel `neuf14`, ouvert une fois : 116 circulaires une fois retirées celles déjà lues, 373
résolutions. Règle telle que figée avant l'ouverture : 34 avis gagnés, 2 retirés.

- **C0 tenu** : `PRK` n° 2 à 5, `CHDN` n° 2 et `HD` n° 1 (circulaires 2026) sortent « pour ».
- **C1 tenu** : les 34 avis gagnés, relus avec leur phrase, sont tous justes ; aucun sous une
  proposition d'actionnaire.
- **C2 manqué à la lettre** : deux avis retirés, chez Cboe Global Markets, pour une cause que le
  critère ne prévoyait pas. Les deux étaient faux : Cboe servait « contre » sa propre paie et ses
  propres auditeurs. La carte de vote écrit « AGAINST », puis « proposal 5 » à la ligne, pris pour
  un titre.
- **C3 tenu** : les résolutions sans avis passent de 69 à 37 (−46 %).

**Retouche postérieure au panel** : « proposal 5 » en minuscule au début d'une ligne n'est pas un
titre (la garde n'existait qu'au pluriel, pour Southwest). Cboe sert alors « pour » sur ses quatre
premières résolutions, ce que dit son texte. Le panel compte 35 avis gagnés et deux redressés ; il
ne prouve rien sur cette retouche-là, qui n'a pas de second cas.

Sur les quatorze panels d'avant (1 258 circulaires), règle finale : 441 avis gagnés, aucun perdu,
aucun inversé. Ces gains ont servi à écrire la règle ; ils ont été relus un par un dans une première
version (420), puis seulement ses différences.

## 5. Limites

- Un avis annoncé par une liste (« recommends that you vote: • FOR… ») n'est pas lu.
- AbbVie 2024 n'a qu'un avis sur huit : un seul titre y est numéroté dans le corps du texte.
- Un comité seul ne vaut pas le conseil : quand lui seul s'exprime, l'avis reste vide.

Laissé à **D212-10** : ces deux premiers points, Tenon Medical, `CASS` n° 3.
