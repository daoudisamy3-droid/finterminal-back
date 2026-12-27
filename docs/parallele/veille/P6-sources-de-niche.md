# R96 — sources de niche : ce qu'elles ajoutent à l'existant, mesuré

Lot **P6-1**, jamais ouvert. Trois candidats nommés par la page du Parallèle, et
**aucun n'a de mesure**.

Le livrable de P6 n'est pas « trois fiches » : c'est **une liste de sources
retenues, chacune reliée à une source primaire**, et P6 n'est fini que quand
chaque source retenue porte **une mesure d'apport par rapport à l'existant**.
C'est donc l'apport qui est l'objet du lot, pas l'existence de la source.

**Les transactions des élus du Congrès restent écartées** — décision déjà prise,
non rouverte ici.

## Ce que le terminal sert DÉJÀ, et contre quoi l'apport se mesure

- `/ticker/{s}/insiders` — Form 4, transactions de marché (codes P/S) lues chez
  EDGAR, avec le signal asymétrique `ACCUMULATION`/`DISTRIBUTION`/`NEUTRE`.
- `/ticker/{s}/ownership-filings` — 13D/13G et Form 144.
- `/ticker/{s}/filings/search` — recherche plein texte SEC.
- `/ticker/{s}/filing-alerts` — alertes de dépôts.

**Un candidat qui re-présente l'une de ces données n'apporte rien par son
contenu.** Il ne peut apporter que par trois choses, et ce sont elles qu'il faut
mesurer : **la fraîcheur** (plus tôt que nous), **l'ampleur** (un balayage que
nous ne savons pas faire) ou **un champ que nous n'avons pas**.

## Critères, posés le 2026-12-27 AVANT toute requête

### C1 — OpenInsider ne fait que re-présenter nos propres Form 4

**Prédiction réfutable : pour un titre et une fenêtre donnés, les transactions
de marché listées par OpenInsider sont les MÊMES que celles que nous servons,
ligne pour ligne.** Réfutable dans les deux sens : une ligne chez eux et pas chez
nous, ou l'inverse, réfute la prédiction — et dans ce cas **c'est l'écart qui est
le résultat**, pas la ressemblance.

Si la prédiction tient, le seul apport possible est la **fraîcheur** ou
l'**ampleur**, et il faut le dire chiffré, pas supposé.

### C2 — la lecture automatisée de X est payante

**Prédiction réfutable : le niveau d'accès le moins cher de l'API de X qui
autorise la LECTURE est payant.** Réfutable par un niveau gratuit documenté qui
permette de lire des publications.

Si elle se confirme : **écarté, et la raison est écrite** — c'est l'un des trois
signalements obligatoires de ce dépôt. La proposition de repli de la page (une
liste suivie à la main) reste hors du terminal : rien n'y entre sans le dépôt
officiel qui le prouve.

### C3 — l'offre gratuite de Quiver n'est pas un accès programmatique

**Prédiction réfutable : le niveau gratuit de Quiver Quantitative donne une vue
web, pas une API utilisable sans paiement.** Réfutable par un niveau d'API
gratuit documenté.

### C4 — aucun des trois n'est une source PRIMAIRE

**Prédiction réfutable : les trois candidats re-présentent des données dont le
publieur primaire est ailleurs** (la SEC pour les initiés, des publieurs divers
pour Quiver, aucun pour X). Conséquence attendue, et c'est l'issue probable du
lot : **zéro source retenue**, parce que la condition de P6 exige un lien à une
source primaire. Réfutable : l'un d'eux peut publier une donnée dont il est
lui-même l'origine.

**Un lot qui conclut « rien à retenir » n'est pas un lot raté** — à condition que
l'apport de chacun ait été mesuré et non supposé. C'est précisément ce que la
ligne de file reproche à l'état actuel : « probable doublon » est une supposition.

## Les limites, posées d'avance

- **`robots.txt` est lu AVANT la première page**, et respecté. Une interdiction
  s'applique : la source est alors écartée **pour cette raison-là**, nommée, et
  non contournée.
- **Aucun compte créé**, nulle part, pour personne.
- **Aucun abonnement souscrit, aucune limite payante contournée.**
- **Aucune clé ni aucun compte d'un tiers réutilisé.**
- **Une requête par page**, jamais de balayage : on ne mesure pas un fournisseur
  en le martelant.
- **Nom de client générique** (`FinTerminal-research/1.0`), **jamais l'adresse de
  l'utilisateur** dans un en-tête, une URL ou un corps.
- **Aucune source n'est branchée dans ce lot.** R96 mesure.
- Les comparaisons avec nos propres routes se font sur **nos titres**, par la
  production, **sans jamais écrire dans la base**.

---

# Résultats, mesurés le 2026-12-27

## `robots.txt` lu en premier, et il tranche DEUX candidats avant toute question de prix

| hôte | règle pour un client générique | conséquence |
| --- | --- | --- |
| `openinsider.com` | **aucune règle `User-agent: *`** ; seuls `SemrushBot`, `dotbot` et `AhrefsBot` sont exclus | **lecture permise** |
| `www.quiverquant.com` | **`Disallow: /api/`** pour tous | **leur API est interdite aux clients automatisés** |
| `api.x.com` | **`User-agent: *` → `Disallow: /`** | **tout est interdit**, sauf Googlebot et Bingbot |

Deux des trois candidats sont donc réglés par leurs **propres** règles, et non par
un arbitrage de ma part. C'est l'ordre qui compte : lire `robots.txt` d'abord
évite de mesurer ce qu'on n'a pas le droit de lire.

## OpenInsider — et c'est NOTRE route que la mesure met en cause

### D'abord un fait qu'aucun des trois critères n'avait prévu

**`openinsider.com` ne répond qu'en HTTP CLAIR.** Le port 443 refuse la
connexion (deux tentatives, 2,5 s puis 120 s de patience), le port 80 répond
`200`. Le DNS résout bien (`97.107.141.159`). Pour un terminal qui lirait cette
source côté serveur, cela veut dire **une donnée financière transportée en clair
et modifiable en transit**. C'est un motif de disqualification qui ne dépend
d'aucun contenu — et il n'était dans aucun critère.

### C1 — confirmé sur le CONTENU, réfuté sur la PORTÉE

Comparaison sur **EOG**, notre propre titre, une requête de chaque côté.

**Dans la fenêtre commune (2026-05-28 → 2026-12-21) : 5 lignes sur 5, identiques.**

| date | initié | type | prix OpenInsider | **notre prix** | quantité |
| --- | --- | --- | ---: | ---: | ---: |
| 2026-12-21 | Leitzell | vente | 142,34 | **142,34** | 2 393 |
| 2026-09-25 | Leitzell | vente | 140,61 | **140,61** | 9 039 |
| 2026-09-11 | Donaldson | vente | 148,00 | **148,00** | 7 336 |
| 2026-08-24 | Yacob | vente | 152,10 | **152,097** | 35 942 |
| 2026-05-28 | Crisp | vente | 136,17 | **136,17** | 1 887 |

La seule différence est un **arrondi d'affichage** chez eux (152,10 contre
152,097). La prédiction de C1 tient donc exactement : **le contenu est le même,
parce que la source primaire est la même — le Form 4 de la SEC.**

**Et aucun avantage de fraîcheur non plus** : leur ligne la plus récente est la
nôtre, au jour près (2026-12-21, déposée le 2026-12-23).

### Ce que la comparaison a révélé, et qui ne concerne pas OpenInsider

**OpenInsider sert 17 transactions, du 2024-12-31 au 2026-12-21. Nous en servons
5, et nous ne pouvons pas en servir plus.**

Mesuré : `window_days=730` demandé rend `window_days_effective: 237`,
`filings_count: 50`, `window_truncated: true`. Le plafond est
`_SMART_MONEY_MAX_FILINGS = 50` (`app/services/edgar.py:1058`), **garde-fou de
débit délibéré et documenté**, appliqué après le filtre de date, les plus récents
d'abord.

**Douze transactions sur dix-sept sont donc hors de notre portée**, quel que soit
le paramètre demandé. Et la plus parlante est celle-ci :

> **un ACHAT de 7 actions à 107,83 $, transaction du 2025-04-14, déposée le
> 2025-10-27** — six mois et treize jours plus tard.

C'est le **seul achat en deux ans** sur ce titre. Notre signal est asymétrique :
il compte les acheteurs, et `n_buyers: 0` est ce que nous servons. Sept actions
pour 755 $ ressemblent fortement à un réinvestissement de dividende ou à un plan
salarié — que notre doctrine écarterait explicitement
(`n_plan_purchase_excluded`) **si elle le voyait**. Le défaut n'est pas de mal
juger cette ligne : c'est de **ne jamais l'avoir sous les yeux pour la juger**.

**Le vrai mécanisme du plafond, et c'est lui qu'il faut retenir : il porte sur
les DÉPÔTS, pas sur les transactions.** Cinquante dépôts n'ont donné que cinq
transactions de marché, soit **un rapport de dix pour un** — les quarante-cinq
autres sont des attributions, des exercices d'options et des retenues fiscales,
que le signal exclut à juste titre. C'est pourquoi une fenêtre de 730 jours
s'effondre à 237 : le plafond est consommé par des dépôts que le résultat ne
contient pas.

**Conclusion : OpenInsider n'apporte rien, et la mesure vaut quand même.** Elle
nomme une limite de notre propre route que « probable doublon » aurait laissée
invisible. Le remède est chez nous — paginer au-delà de cinquante dépôts, ou
plafonner sur les dépôts *utiles* — et il est inscrit comme lot, pas tranché ici.

### Deux choses vues et NON mesurées, nommées plutôt que devinées

- OpenInsider distingue un type **`S - Sale+OE`** (vente accompagnée d'un exercice
  d'options), 5 lignes sur 17. Nous traitons la vente de la même façon et
  excluons l'exercice, donc le fond ne diverge pas — mais l'étiquette est une
  information que nous ne servons pas.
- La première colonne porte des marques **`D`, `M`, `DM`**, qu'aucune légende de
  la page ne définit. **Je ne les interprète pas.**

## X — écarté, sur DEUX motifs indépendants

**C2 confirmé, et par la source elle-même.**

1. **`api.x.com/robots.txt` interdit tout accès automatisé** (`User-agent: *`,
   `Disallow: /`). Cela suffit, avant même le prix.
2. **Il n'existe aucun niveau gratuit.** La page officielle dit : « The X API uses
   pay-per-usage pricing. **No subscriptions** — pay only for what you use. » Le
   tarif de lecture d'une publication est **0,005 $ par ressource rendue**. Le
   niveau Enterprise est « custom-tailored », sur contact commercial.
3. Et le seul crédit « gratuit » annoncé — 20 $ — exige de **« save your first
   eligible payment card »**. **Une carte bancaire : jamais, et pas même pour
   mesurer.**

**SIGNALEMENT OBLIGATOIRE : la lecture automatisée de X est payante.** La
proposition de repli de la page du Parallèle — une liste suivie à la main —
**reste hors du terminal** : rien n'y entre sans le dépôt officiel qui le prouve,
et un fil de publications n'en est pas un.

## Quiver Quantitative — intestable, et par ses deux portes

**C3 confirmé, et plus nettement que prédit.** La prédiction disait « une vue web,
pas une API ». La mesure dit mieux : **les deux portes sont fermées.**

1. **`/pricing/` redirige vers `/register/?next=pricing`** (`200`, une
   redirection, URL finale mesurée). **La grille tarifaire elle-même est derrière
   un mur d'inscription.** Je ne crée aucun compte, donc je ne peux pas lire
   l'ampleur de l'offre gratuite — **et c'est le résultat, pas un échec**.
2. **`/api/` est interdit par leur propre `robots.txt`.** Je n'y vais pas.

**C'est le même cas que le C2 de R108 : un critère qui prédisait la forme d'un
accès sans vérifier que l'accès existait.** On ne mesure pas l'ampleur d'une offre
dont on ne peut pas lire la grille.

Ce que la page d'accueil montre sans inscription est tout de même informatif :
l'essentiel des jeux mis en avant est **politique** — transactions du Congrès,
financement électoral, lobbying, marchés de contrats publics — or **les
transactions des élus restent écartées** par décision antérieure, non rouverte.

## C4 — confirmé : aucun des trois n'est une source primaire

| candidat | publieur primaire réel |
| --- | --- |
| OpenInsider | **la SEC** (Form 4) — prouvé par nos 5 lignes sur 5 identiques |
| Quiver | des publieurs divers qu'il agrège (Congrès, lobbying, marchés publics, Reddit, Google Trends) |
| X | les auteurs des publications ; X héberge, il ne publie aucun fait financier |

## Le livrable de P6 : **zéro source retenue**

La condition du lot est qu'une source retenue soit **reliée à une source
primaire**. Aucun des trois ne l'est. Ce n'est pas un lot raté : l'apport de
chacun a été **mesuré** et non supposé, ce qui était exactement le reproche fait
à l'état antérieur — « probable doublon » est une supposition, « 5 lignes sur 5
identiques et 12 hors de notre portée » est une mesure.

**Et la mesure a produit autre chose que son verdict** : la portée réelle de notre
propre route d'initiés, qu'aucun test ne disait.

## Ce que ce lot NE fait PAS

Aucune source branchée, aucun paquet ajouté, **aucun compte créé**, aucun
abonnement, aucune carte enregistrée, aucune limite payante contournée, et
**aucun chemin interdit par un `robots.txt` n'a été visité**. Les lectures de nos
propres routes sont passées par la production **sans jamais écrire en base**.
