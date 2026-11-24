# Phase 0 de R18, second temps (R18-0b) — où finit la guidance, quelles tables réconcilient

**Protocole écrit et commité AVANT toute lecture d'un document** (2026-11-24).
Il prend les 57 communiqués de R18-0 (`docs/phase0/resultats-guidance-brut.json`,
par leur numéro d'accession) et rien d'autre.

R18-0 a tranché la source : la guidance se lit comme **section de texte sous
son titre** (TMDX, TTAN, MPWR, KEX), aucune classe d'`edgartools` ne trouve ni
guidance ni réconciliation (0 table sur 665), et une table de réconciliation se
reconnaît à ses libellés dans 36 communiqués sur 44 (relevé hors critère,
`resultats-guidance.md` §5.2). Deux questions restent, que R18-1 ne peut pas
coder sans réponse :

1. **la coupe** : où commence et où finit la section guidance ;
2. **la règle des tables** : quelle règle de libellés reconnaît une table de
   réconciliation, faux positifs et oublis comptés.

La sonde : `python -m scripts.measure_resultats_guidance_coupe`, trois temps.

- `--fetch` relit les pièces sur `www.sec.gov` (`SEC_EDGAR_USER_AGENT` de
  l'environnement du poste, jamais imprimée ; sortie **3** sans rien écrire
  si elle manque, si le premier document ne se lit pas, ou si un document
  reste en erreur réseau après cinq essais à 30 s, comme R18-0) et **fige** dans
  `docs/phase0/resultats-guidance-coupe-brut.json` ce que le §2 nomme ;
- `--show` imprime, dans un fichier sous `mesures/`, les fenêtres et les
  tables **sans aucune coupe ni aucun verdict de règle** : c'est la copie
  que l'œil lit (§3) ;
- sans option, elle relit le figé et la lecture à l'œil, applique les règles,
  écrit `docs/phase0/resultats-guidance-coupe.json`. Aucun réseau.

## 1. Le panel, fixé avant lecture

Les 57 communiqués de R18-0. **Les pièces lues sont celles de la règle que
R18-1 appliquera** : les pièces HTML dont le **type** commence par `EX-99`
(13-1, et R18-0 M0 : jamais `EarningsRelease.from_filing`). Le texte d'une
pièce est `EarningsRelease(pièce).document.text()`, normalisé comme R18-0
(tirets Unicode à `-`, espace insécable à l'espace), découpé en lignes, lignes
vides retirées.

## 2. Ce qui se fige, fixé avant lecture

### 2.1 La section guidance

**Règle de début (D)** — une ligne *titre de guidance* : 80 caractères au plus
une fois rognée ; contient `outlook`, `guidance` ou `forecast` (mot entier,
casse ignorée) ; ne contient pas `forward-looking` ; ne contient aucune suite
de trois espaces ou plus (une ligne de tableau rendu en texte en contient) ;
ne finit pas par `.`, `,` ou `;` ; commence par une majuscule ou un chiffre.
Le début de la section est la **première** ligne D de la pièce.

Par pièce qui a une ligne D, on fige : toutes les lignes D (rang, texte), et la
**fenêtre** : la ligne D retenue puis les **80 lignes non vides** qui la suivent,
chacune tronquée à 160 caractères, avec leur rang. Rien d'autre du texte.

**Les règles de fin**, appliquées aux lignes de la fenêtre qui suivent le
début ; la coupe est le rang de la première ligne **hors** section :

- **FA — le titre suivant** : la première ligne de 80 caractères au plus, sans
  suite de trois espaces, ne finissant pas par `.`, `,`, `;` ou `:`, sans `$`
  ni `%`, commençant par une majuscule ou un chiffre, et dont au moins 60 %
  des mots de quatre lettres ou plus commencent par une majuscule ;
- **FB — les repères** : la première ligne qui commence (casse ignorée) par
  l'un de : `conference call`, `webcast`, `earnings call`, `about `,
  `forward-looking`, `forward looking`, `cautionary`, `safe harbor`,
  `non-gaap financial measure`, `use of non-gaap`, `non-gaap measures`,
  `investor contact`, `media contact`, `contacts`, `investor relations` ;
- **FC** : la première des deux, FA ou FB.

Une règle qui ne coupe pas dans la fenêtre rend `null` (« au-delà de 80
lignes »).

### 2.2 Les tables

Par pièce, **chaque** table de `EarningsRelease(pièce).tables` : son rang
(`raw_index`), sa classe, son titre, ses en-têtes de colonnes (80 caractères),
sa forme, sa taille au format servi (JSON compact, comme R18-0), et :

- si son titre, ses en-têtes ou **l'un quelconque** de ses libellés contient
  (casse ignorée) `gaap`, `ebitda`, `free cash flow`, `adjust`, `reconcil`,
  `exclud` — le **filet large** — **tous** ses libellés (60 au plus, 120
  caractères) ;
- sinon ses 6 premiers libellés, comme R18-0.

**Les règles de table** :

- **RT1** (le relevé de R18-0) : titre, en-têtes ou **6 premiers** libellés
  contiennent `non-gaap`, `adjusted` ou `reconcil` ;
- **RT2** : la même chose sur **tous** les libellés ;
- **RT3** : RT2, **et** un libellé, le titre ou un en-tête porte un ancrage
  comptable : `gaap` (hors `non-gaap`), `net income`, `net loss`,
  `net earnings`, `operating income`, `operating loss`, `income from
  operations`, `loss from operations`, `gross margin`, `gross profit`,
  `net cash provided`, `net cash used`.

## 3. La lecture à l'œil, fixée avant lecture

L'œil lit la copie de `--show`, **qui n'affiche aucune coupe ni aucune
règle**, et écrit sa lecture dans
`docs/phase0/resultats-guidance-coupe-lecture.json`, commitée telle quelle.

- **Par fenêtre** : `start_ok` — la ligne D est-elle bien le titre de la
  section qui donne la prévision de la société (et non un titre de faits
  saillants, une phrase, un en-tête de colonne) ; `end` — le rang de la
  première ligne qui **n'appartient plus** à la section, `null` si la section
  dépasse la fenêtre. Appartient à la section : tout ce qui énonce la
  prévision (prose, tableau rendu en texte, ses notes et renvois), jusqu'au
  premier sujet différent (appel aux investisseurs, définitions, « à propos »,
  autre titre). Une phrase de transition générale sous le titre en fait
  partie.
- **Par table du filet large** : `recon` vrai si la table **passe d'un chiffre
  comptable à un chiffre ajusté** (une ligne GAAP, des lignes d'ajustement,
  une ligne non-GAAP), ou si son titre dit qu'elle le fait ; faux sinon. Une
  table hors du filet large n'est pas lue : elle est **réputée non
  réconciliatrice**, et c'est une limite de la mesure, dite au §5.

Une hésitation s'écrit dans `note`, et la ligne compte selon la lecture
retenue, jamais en double.

## 4. Les critères, fixés avant lecture

**Une règle pour tout le panel** : R18-1 servira n'importe quel titre, pas
seulement les sept. On ne règle pas une coupe par symbole.

- **KD — le début.** La règle D est retenue si `start_ok` est vrai dans
  **90 %** au moins des fenêtres ; les fenêtres fausses sont nommées.
- **KF — la fin.** Sur les fenêtres où `start_ok` est vrai : une règle de fin
  est **exacte** quand elle coupe au rang `end`, **courte** quand elle coupe
  avant (elle servirait une prévision amputée), **longue** sinon. Une règle
  est retenue si elle est exacte dans **90 %** au moins des fenêtres et
  **courte dans aucune**. Si plusieurs passent, la plus exacte ; à égalité,
  dans l'ordre FB, FC, FA. Si aucune ne passe : la guidance de R18-1 reste
  `null` (« coupe non fiable ») et la meilleure règle est nommée avec ses
  échecs.
- **KR — la table de réconciliation.** Sur les tables lues : une règle est
  retenue si sa **précision** (tables qu'elle marque qui sont `recon`) atteint
  **95 %**, et si elle trouve au moins une table `recon` dans **90 %** des
  communiqués qui en ont une à l'œil. Si plusieurs passent, la meilleure
  couverture par table ; à égalité, la plus simple (RT1, RT2, RT3). Si aucune
  ne passe : la réconciliation reste `null` (« non localisée »).
- **KN — par titre.** Avec la règle retenue par KR : un titre dont la règle
  rate un communiqué à table `recon`, ou marque une table qui ne l'est pas,
  est servi `null` avec la raison nommée ; les autres sont servis.
- **KT — servi entier.** Les tables `recon` marquées d'un communiqué se
  servent entières, et la section guidance aussi, si **95 %** au moins des
  communiqués passent sous 204 800 octets au format servi ; sinon le plus
  lourd est nommé et la coupe est un choix de R18-1.

## 5. Résultats

*À écrire après la lecture.*
