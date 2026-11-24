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

Lecture SEC le **2026-11-24 vers 14:05 UTC** depuis le pilote local
(`edgartools` 5.49.0, 57 communiqués, 0 erreur). Protocole poussé avant le
script (`6b123ca`) ; figé **et lecture à l'œil poussés avant l'application des
règles** (`8db717d`). `python -m scripts.measure_resultats_guidance_coupe`
rejoue tout hors réseau ; `tests/test_measure_resultats_guidance_coupe.py`
épingle les nombres ci-dessous.

**Une précision d'affichage, pas de critère** : la copie des tables est
regroupée par *forme* (même titre et mêmes libellés, chiffres masqués) — 422
tables du filet large, **242 formes** lues une fois chacune ; la lecture
s'applique à chaque table de la forme. La copie des fenêtres a été lue sur
ses 34 premières lignes, toutes les fins tombant avant.

### 5.1 Verdict

| critère | résultat | seuil | verdict |
|---|---|---|---|
| **KD** — le début | 39 fenêtres justes sur 40 | 90 % | **passe** (97,5 %) |
| **KF** — la fin, FB | 24 exactes, 0 courte, 15 longues | 90 % exactes, 0 courte | tombe (61,5 %) |
| **KF** — la fin, FC | **31 exactes**, 0 courte, 8 longues | 90 % exactes, 0 courte | tombe (79,5 %) |
| **KF** — la fin, FA | 23 exactes, 0 courte, 16 longues | 90 % exactes, 0 courte | tombe (59,0 %) |
| **KR** — RT1 | précision 79,0 %, couverture 81,8 % | 95 % et 90 % | tombe |
| **KR** — RT2 | précision 81,6 %, couverture 81,8 % (96,2 % des tables) | 95 % et 90 % | tombe |
| **KR** — RT3 | précision 80,8 %, couverture 79,5 % | 95 % et 90 % | tombe |
| **KT** — servi entier | 34 communiqués, le plus lourd 2 052 octets (MPWR, 2025-07-31) | 95 % sous 204 800 | passe (section seule) |

- **La guidance de R18-1 reste `null` (« coupe non fiable »)** : aucune règle
  de fin ne passe. La meilleure, **FC**, n'est **jamais courte** — elle ne
  coupe jamais une prévision — mais elle déborde dans 8 fenêtres sur 39, toutes
  chez MPWR, de 1 à 4 lignes.
- **La réconciliation de R18-1 reste `null` (« non localisée ») pour les sept
  titres** : aucune règle de libellés n'atteint 95 % de précision. RT2 trouve
  96 % des tables de réconciliation, mais une table sur cinq qu'elle marque
  n'en est pas une.

### 5.2 Ce que les échecs disent (cités, pas corrigés ici)

**La coupe (FC, 8 débordements, tous MPWR) :**

- 4 fois, la ligne qui suit la prévision est un **numéro de page** (`6`) ou
  **« For further information, contact: »**, puis un nom (« Tony Balow »)
  que FA prend pour un titre : débordement de 1 à 2 lignes, sans contenu ;
- 4 fois, la prévision est suivie **sans titre** d'une phrase sur un autre
  sujet — **rachat d'actions** (2026-10-29, 2026-07-30) ou **hausse du
  dividende** (2026-02-05, 2025-02-06) : débordement de 2 à 4 lignes, qui
  servirait une annonce de capital comme une prévision.
- FB seul déborde aussi chez ARDX de 12 à 15 lignes (« Pipeline Updates »,
  « Corporate Updates » ne sont pas des repères) : c'est FA qui les coupe.
- **Le début** : une seule fenêtre fausse, ARDX 2026-08-06, où la règle D
  prend une puce du chapeau (« Revising FY 2026 and long-term guidance ») ;
  la vraie section est 7 lignes plus bas, sous « Updated Financial Guidance
  and Outlook ».

**Les tables (RT2, 69 faux positifs, 12 oublis) :**

| ce que la règle marque à tort | tables |
|---|---:|
| tableaux de faits saillants (publié et ajusté côte à côte, sans pont) — RS 8, TTAN 6, EOG 6, TMDX 3 | 23 |
| passages du BPA d'un trimestre au suivant (EOG, GAAP → GAAP ou ajusté → ajusté) | 15 |
| puces de mise en page (MPWR) | 9 |
| sommaires de la pièce (EOG) | 8 |
| calcul du BPA non-GAAP, sans ajustement (TTAN) | 6 |
| **tables de prévision** (TTAN : « Total revenue / Non-GAAP income from operations ») | 6 |
| réserves prouvées (EOG) | 2 |

- Les **12 oublis** : KEX 11 (son flux de trésorerie disponible — « Net cash
  provided by operating activities / Less: Capital expenditures / Free cash
  flow » — ne porte aucun des trois mots) et RS 1.
- **Un mot ne suffit pas** : ce qui distingue une réconciliation d'un tableau
  de faits saillants est sa **forme** — une ligne comptable, des lignes
  d'ajustement, une ligne ajustée qui en est la somme — et pas son
  vocabulaire, que les deux partagent.

### 5.3 Trouvé en lisant

- **TTAN publie sa prévision en TABLE, et RT1 à RT3 la marquent comme
  réconciliation** (6 faux positifs) : « Total revenue / Non-GAAP income from
  operations » sous « Fiscal … Financial Outlook ». Une règle de table devra
  écarter ce qui est sous le titre de guidance.
- **MPWR réconcilie sa prévision** : deux tables « Three Months Ending » (marge
  brute et charges prévues, GAAP → non-GAAP) à chacun de ses 8 trimestres,
  dans le communiqué comme dans les commentaires du directeur financier.
- **TTAN imprime le renvoi de sa prévision ailleurs** (2025-01-13,
  2025-03-13 : après « About ServiceTitan » ou les mentions légales) : servir
  la section seule perd la phrase « ServiceTitan n'est pas en mesure de
  fournir une prévision GAAP ».

### 5.4 Ce que R18-1 reçoit, et la suite

- **R18-1 ne se code pas en l'état** : il n'aurait rien à servir que `null`.
- **Le prochain pas est R18-0c** : une règle de fin et une règle de table
  **écrites d'après les échecs nommés au §5.2**, fixées d'avance, et mesurées
  sur un **panel neuf** (d'autres titres que les sept) — les rejouer sur ce
  panel-ci, qui a servi à les écrire, ne prouverait rien. Pistes à fixer
  alors, pas ici : pour la fin, FC plus les repères « for further
  information », les lignes de chiffres seules (numéros de page), et une
  phrase hors prévision (rachat, dividende) ; pour la table, une ligne
  ajustée **précédée** d'une ligne comptable et de lignes d'ajustement, et
  rien sous le titre de guidance.
- **Le début (D) est acquis** à 97,5 %, et le poids n'est pas un sujet
  (2 052 octets au plus).
