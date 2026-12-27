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
