# R105 — l'ossature d'une consigne de poste

Lot P8-3. Les deux dépôts sont **déjà mesurés et retenus** (grille P0, campagne
du 2026-12-15) : `virattt/ai-hedge-fund` **18/20** et
`AI4Finance-Foundation/FinRobot` **17/20**. Ce lot ne les réévalue pas — R98
vient de rappeler, à ses dépens, qu'on ne rejoue pas une grille déjà jouée.

**Ce qu'on reprend est le PATRON, jamais le code.** Une formule publiée se
transcrit, du code ne se recopie pas.

## Point de départ, déjà mesuré avant d'écrire ce protocole

Deux faits relevés dans le dépôt, et nommés ici comme mesures et non comme
prédictions, pour ne pas s'en attribuer le crédit :

1. **Il n'existe aucune énumération des postes dans `app/`.** `fund_journal.py`
   porte `role` en **texte libre**, et la décision est documentée : « L'équipe du
   fonds est décrite sur une page qui bouge encore (quatorze postes au
   25/10/2026) […] Figer ses intitulés dans une `Literal` obligerait à déployer
   pour renommer un poste ». La contrepartie y est assumée : deux orthographes
   d'un même poste produisent deux lignes de notation.
2. **Les rôles réellement employés sont des chaînes courtes** de la forme
   `FO · analyste actions`, `MO · risque`, `FO`.

**Conséquence de cadrage, écrite avant de commencer** : ce lot ne livre **pas**
seize consignes. La liste des seize postes vit dans un artefact que le pilote ne
lit pas, et l'inventer ici serait fabriquer la donnée que la doctrine refuse. Il
livre **l'ossature**, **son contrôle**, et **les instances des rôles que le dépôt
nomme déjà**.

## Critères, posés le 2026-12-27 AVANT toute lecture du reste

### C1 — l'échelle de confiance doit être CRÉÉE, pas reprise

**Prédiction réfutable : le dépôt borne déjà une conviction, mais ne porte aucune
échelle à paliers nommés.** `fund_journal` a `MIN_CONVICTION` et
`MAX_CONVICTION` ; une borne n'est pas une échelle. Si je trouve des paliers
nommés quelque part — quatre tranches, ou des libellés de conviction — alors
l'ossature doit **les reprendre** au lieu d'en poser de nouveaux, et le lot
rétrécit d'autant. **C'est le point où le lot peut le plus facilement fabriquer
un doublon**, donc il se mesure en premier.

### C2 — rien n'interdit aujourd'hui à un poste d'écrire un chiffre lui-même

**Prédiction réfutable : aucun test et aucun code du dépôt n'oblige un poste à
citer un identifiant de preuve plutôt qu'une valeur.** C'est la règle que les
deux fiches désignent comme la plus forte à reprendre. Si elle est déjà imposée
quelque part, l'ossature la cite au lieu de l'inventer.

### C3 — le vocabulaire écarté est ABSENT du dépôt, et doit le rester

**Prédiction réfutable : `bullish` et `bearish` n'apparaissent nulle part comme
sortie d'un poste.** La doctrine refuse le conseil d'achat ; le dépôt devrait
donc être déjà propre sur ce point. Si ces mots existent dans un chemin servi,
c'est un défaut à nommer, pas un acquis.

## Ce que le lot refuse, et c'est la moitié de son contenu

- **Les sorties `bullish` / `bearish`** des deux dépôts : c'est un conseil
  d'achat, que la doctrine refuse.
- **Leurs couches de données** : clés payantes des deux côtés.
- **Le `judge_agent` de FinRobot**, qui interdit l'abstention — « There is no
  "review" / "abstain" option », « Never refuse to call ». C'est **l'inverse
  exact de nos deux vetos**, et il est gardé comme **contre-exemple nommé**,
  jamais comme patron.
- **Les compétences de méthode de FinRobot**, qui viennent d'`anthropics/financial-services`
  sous MIT : **les prendre en amont, pas via FinRobot.**

## La règle de décision, écrite avant de mesurer

**UN DROIT DÉCLARÉ QUE RIEN NE VÉRIFIE EST PIRE QU'UN DROIT ABSENT : il rassure à
tort.** C'est la leçon que la fiche FinRobot tire de son propre `spec.py`, dont
les champs `requires_data` / `requires_tools` / `requires_skills` sont « parsed
but not enforced » depuis le 31/03/2026.

Donc : **l'ossature n'est pas livrée comme un gabarit à recopier, mais comme un
contrôle.** Un fichier de consigne qui ne porte pas ses blocs, ou qui porte le
vocabulaire écarté, doit faire **échouer la suite**. Si le lot ne sait pas
contrôler un bloc, il ne l'écrit pas dans l'ossature — mieux vaut quatre blocs
tenus que cinq blocs dont un décoratif.

---

# Résultats, mesurés le 2026-12-27

## C1 — tenue, et c'est le constat qui a le plus changé le livrable

`app/services/fund_journal.py` borne la conviction — `MIN_CONVICTION = 1.0`,
`MAX_CONVICTION = 5.0` — et **ne nomme aucun palier**. Recherche de paliers
nommés ailleurs dans `app/` : **zéro résultat**.

Le commentaire du dépôt dit pourquoi cette borne existe :

> Échelle de conviction. Ce n'est pas un agrément : c'est le SIGNAL dont le
> coefficient d'information mesure le pouvoir de classement, donc il doit vivre
> sur une échelle bornée et **commune à tous les postes**.

**Les deux dépôts d'origine notent de 0 à 100.** Transcrire leur échelle telle
quelle — ce qu'une reprise naïve aurait fait, puisque c'est le chiffre qui figure
dans leurs prompts — aurait posé **une seconde échelle de conviction** à côté de
celle du dépôt. Le coefficient d'information aurait mélangé des 4 et des 80
**sans qu'un seul test tombe** : rien, aujourd'hui, ne compare les deux.

C'est l'illustration la plus nette de la consigne du lot, « le patron et non le
code » : **le patron (une échelle bornée, commune, déclarée) se reprend ; le
chiffre ne se reprend pas.** Un test le verrouille dans les deux sens —
`test_chaque_consigne_emploie_l_echelle_DU_DEPOT_et_pas_celle_des_depots_lus`
refuse « 0 à 100 » dans une consigne, et
`test_l_echelle_annoncee_est_CELLE_DU_CODE` relit les bornes dans
`fund_journal.py` pour que l'ossature cesse de passer si le code en change.

Les **paliers nommés**, eux, sont neufs et assumés comme tels : le dépôt bornait
sans nommer, donc deux postes pouvaient écrire 4 pour deux degrés de certitude
différents.

## C2 — tenue : la règle n'existait nulle part

Recherche de `evidence_id`, « identifiant de preuve », « cite la preuve » dans
`app/` et `tests/` : **aucun résultat**. Rien, aujourd'hui, n'oblige un poste à
citer l'identifiant d'une mesure plutôt que d'écrire la valeur. La règle est donc
**créée** par ce lot, et son origine est citée.

## C3 — tenue, et mieux que prévu

`bullish` et `bearish` n'apparaissent **dans aucun chemin servi**. La seule
occurrence dans `app/` est un **commentaire** de `yahoo_discovery.py` qui
documente un champ Yahoo (`investmentRating`) précisément pour dire qu'on ne le
sert pas.

Dans `tests/`, ces mots n'apparaissent **que dans des listes de vocabulaire
interdit** : le dépôt se contrôle déjà sur ce point.

## Le constat qui n'était pas cherché : dix-sept listes, cinq noms, aucune source commune

**Dix-sept** fichiers de `tests/` portent une vraie liste de vocabulaire proscrit,
de **4 à 54 termes**, sous **cinq** noms de constante différents : `_FORBIDDEN`
(2 fichiers), `FORBIDDEN_WORDS` (4), `FORBIDDEN_PATTERNS`, `FORBIDDEN_COMPARISONS`,
`FORBIDDEN`. **Aucune source commune.**

**Ce n'est PAS corrigé par ce lot, et la raison est mesurée** : chaque liste est
taillée pour son payload. `contango` et `backwardation` n'ont de sens que pour la
structure du VIX ; `overbought` et `oversold` que pour les cônes de volatilité.
Les fondre en une liste unique servirait un contrôle plus faible à chaque endroit.
Ce qui est fait, en revanche : **la liste des consignes de poste vit en un seul
endroit** (`VERDICTS_PROSCRITS`), et n'est recopiée dans aucune consigne. Une
dix-huitième liste éparse aurait répété le défaut en prétendant le corriger.

## ET LE LOT S'EST TROMPÉ UNE FOIS, SUR UN CHIFFRE QU'IL ALLAIT PUBLIER

Le premier balayage de ces listes a compté **89 fichiers**. Le chiffre est **faux**,
et il était prêt à partir dans ce document.

La cause : le balayage cherchait les mots `buy`, `sell`, `achat`, `vendre` dans
tout `tests/`, et `"buy"` apparaît dans **70** fichiers parce que c'est **le type
de transaction du portefeuille** — une valeur parfaitement légitime, pas un mot
proscrit. Le second balayage ne retient qu'une **séquence littérale d'au moins
deux chaînes dont une est un mot de verdict**, et rend **17**.

**Une mesure large donne un nombre faux avec la même assurance qu'une mesure
juste.** C'est la même forme d'erreur que les compteurs d'outils MCP et que le
`'limiter' in src.lower()` de D252 qui matchait `RateLimitError` : le contrôle
répondait, donc on l'a cru.

## Ce que le lot refuse de livrer, et pourquoi c'est écrit ici

**Les seize consignes.** La liste des seize postes vit dans un artefact que ce
dépôt ne lit pas (`#1096`), et `fund_journal.py` garde `role` en **texte libre**
par décision écrite et motivée. Les inventer ici aurait fabriqué exactement la
donnée que la doctrine refuse. Les deux consignes livrées portent les rôles que
le dépôt nomme déjà : `FO · analyste actions` et `MO · risque`, relevés dans le
code et les tests.

**La matrice poste × outil.** C'est la limite que FinRobot a payée : ses champs
`requires_data` / `requires_tools` / `requires_skills` sont « parsed but not
enforced » depuis le 31/03/2026. **Un droit déclaré que rien ne vérifie est pire
qu'un droit absent**, donc tant que rien ne peut le vérifier chez nous, il n'est
pas écrit — et l'ossature le dit à la place de l'écrire.

## Limites de ce lot, écrites plutôt que tues

- **Le contrôle vérifie la FORME, jamais la qualité du contenu.** Une consigne
  peut porter ses cinq blocs, son échelle, ses quatre règles dures, et rester
  creuse. Aucun test ne mesure si une liste de contrôle est pertinente.
- **« Propre à ce poste » est cherché comme une mention**, pas comme une
  propriété. Deux consignes pourraient écrire la même règle propre et passer.
  Le contrôle le dirait si les consignes se multipliaient ; à deux, un
  recoupement se voit à l'œil, et un test qui compare les règles deux à deux
  serait du travail posé sur une hypothèse non vérifiée.
- **Aucune de ces consignes n'est branchée sur quoi que ce soit.** Ce sont des
  documents. Le jour où un dispositif les charge, c'est lui qui devra vérifier
  qu'il les a lues — et cette vérification-là n'existe pas encore.

## Les défis — et DEUX gardes sur onze étaient CREUSES

Vingt défis joués contre le contrôle, par substitution d'octets avec restauration
d'octets (jamais `git checkout`). **Dix-huit tombent, deux ne tombaient pas** — et
ces deux-là sont le vrai apport de l'exercice, parce que les dix-huit tests
passaient au vert avant comme après.

### Garde creuse n° 1 — la clause d'échappement autorisait l'attaque

Le test qui refuse une seconde échelle de conviction était écrit ainsi :

```python
assert interdite not in plat or "pas 0 à 100" in plat
```

**Or chaque consigne porte « 1 à 5 et pas 0 à 100 » par construction** : l'échappatoire
était donc TOUJOURS vraie, et la garde ne mordait sur rien. Le défi a remplacé
l'échelle du dépôt par celle des deux dépôts lus **sans faire tomber un seul
test** — c'est-à-dire exactement le défaut que ce lot existe pour empêcher, passé
sous le nez du contrôle qui le nomme.

Corrigé en **retirant d'abord les mentions autorisées, puis en interdisant le
reste**. Et le replay a trouvé une troisième forme : la liste blanche contenait
`"de 0 à 100"`, qui autorisait l'insertion « Note **de 0 à 100** au besoin ».
**Une liste blanche large est une porte, pas une garde** : elle ne doit contenir
que ce qui est RÉELLEMENT écrit dans les fichiers contrôlés, mot pour mot.

### Garde creuse n° 2 — le repli en minuscules captait un autre bloc

Le test qui exige une règle propre au poste acceptait `"Propre à ce poste"` **ou**
`"propre à ce poste"`. Le second captait « (Question **propre à ce poste**.) », qui
est le marqueur du **bloc 2** : une consigne pouvait donc perdre toutes les règles
propres de son bloc 5 et passer quand même. Corrigé : seul le marqueur capitalisé
compte, et **il en faut deux** — une seule règle propre se confond avec une
reformulation des règles communes.

### Le défi qui NE tombe PAS, et c'est la bonne réponse

Le défi 15 retire « et pas 0 à 100 » d'une consigne, en laissant « 1 à 5 ». **Le
contrôle passe, et il a raison de passer** : l'échelle du dépôt est toujours
nommée, aucune seconde échelle n'est introduite. Resserrer le test pour le faire
tomber reviendrait à exiger une tournure de phrase, pas une propriété. **Un défi
qui ne tombe pas n'est pas toujours un trou** — ici c'est la frontière du
contrôle, et elle est à sa place.

### Ce que ces deux gardes creuses ont en commun

**Les deux étaient des clauses d'échappement écrites par commodité**, pour que le
test accepte le texte que je venais d'écrire. Chacune a transformé une garde en
décor, et **les dix-huit tests restaient verts** : rien, dans l'exécution
ordinaire de la suite, ne pouvait le dire. C'est la forme de faux vert la plus
coûteuse du dépôt — la même que le `'limiter' in src.lower()` de D252, qui
matchait `RateLimitError`.

La règle à retenir : **quand un test refuse quelque chose et qu'on lui ajoute un
`or` pour qu'il passe, c'est le texte qu'il faut changer, pas le test.**

### Deux détails de méthode, pour la prochaine fois

- **Trois ancres de défi ont rendu « absente » parce que la phrase visée
  traversait un CRLF** (`parsed\r\n  but not enforced`, `pire qu'un droit\r\n>
  absent`). Le test lit le texte **aplati** (`_plat`), le défi cherchait les
  octets bruts : les deux sont justes, et il faut reconstituer la coupure pour
  jouer le défi. Rejoués sur l'ancre réelle, ils tombent.
- Le contrôle de vérité après restauration (`octets identiques : True`) est
  exécuté à chaque passage, et il est lu.
