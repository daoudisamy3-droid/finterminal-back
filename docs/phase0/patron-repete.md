# D219-4 : un patron répété sous un second nom (FIS, Blink), la moyenne des autres comptée comme un patron (Sunrun)

Protocole, règles et critères (§1 à §4) écrits le 2026-12-18, **avant** de lire le panel neuf ; résultat au §5.
Sonde : `python -m scripts.measure_patron_repete --fetch` (lit la SEC, fige le brut), puis sans option.

## 1. Ce qui est relevé

Dans le gel de D219 (2 146 sociétés, déjà lu en entier), les exercices servis à plusieurs patrons dont deux lignes
partagent un montant, et les lignes à un seul montant :

- **Deux écritures du même nom.** FIS, 2022 à 2025 : `Ms.FerrisMember` et `StephaineL.FerrisMember`, mêmes montants au
  dollar. Aussi Blink, Vaxart, Kopin, Beyond Air, Assertio, Paradium. Boston Omaha balise en plus un membre commun,
  « AdamPetersonAndAlexRozek… », qui porte le seul versé de Peterson.
- **Un rôle à côté du nom.** `ecd:PeoMember` (« le dirigeant », membre standard de la SEC) répète la personne : American
  Battery, Enovis, Chronoscale. NextTrip balise « PeoA » et « WilliamKerby ».
- **Un dollar d'arrondi.** Crown Castle 2023, Trupanion, Restaurant Brands 2024 : la ligne sans nom répète la personne à
  1 $ près sur le versé, et D206 exigeait l'égalité.
- **La moyenne des autres.** Sunrun (cinq exercices) et Lemonade 2025 : une ligne sans nom, à un seul montant, qui est
  exactement la moyenne publiée des autres dirigeants. D206 exigeait les deux colonnes.

**La file se trompait sur deux titres** : `ATLC` 2021 et `BTBT` 2023 sont déjà servis justes (la ligne sans nom y est
réunie depuis D206).

**Ce qu'il ne faut pas casser** : de vrais codirecteurs sont payés au même dollar. Rexford (Frankel et Schwimmer), Amylyx,
Warby Parker, Atlassian, Blue Owl, et **IREN, où les deux frères portent le même nom de famille** (Daniel et William
Roberts).

## 2. Population

- **Développement** : le gel de D219. Déjà lu, aucune société n'y est neuve.
- **Neuf** : la dernière `DEF 14A` déposée en **2023** par chaque société des cadres `ecd`, première année du balisage,
  jamais ouverte. Lue une seule fois, règles figées. Les sociétés absentes du développement sont comptées à part.

## 3. Règles candidates

Deux lignes se répètent quand chaque colonne qu'elles partagent est égale à 1 $ près, une au moins, **et** :

- **R1** : l'une n'a pas de membre (règle de D206, élargie à 1 $) ;
- **R2** : leurs noms sont compatibles. Le nom est découpé en mots, sans les civilités ni les mots de rôle ; chaque mot de
  l'un se retrouve dans l'autre, une initiale valant le prénom qu'elle ouvre, et un mot entier au moins est commun.
  « Daniel Roberts » et « William Roberts » ne le sont pas ;
- **R3** : l'une est un rôle sans nom (« PeoA », `ecd:PeoMember`) et l'autre une personne nommée, **sur les deux
  colonnes**. Deux rôles ne se réunissent que si l'un est `ecd:PeoMember`.

La ligne gardée est la plus complète en montants, puis au nom le plus long.

- **R4** : une ligne sans membre, à un seul montant, égal à la moyenne publiée des autres dirigeants dans la même colonne,
  n'est pas un patron.

## 4. Critères

- **C0** : FIS sert un patron en 2023, 2024 et 2025, deux en 2022 ; `BLNK` deux en 2025 ; `BOC` deux de 2021 à 2024, un en
  2025 ; `RUN` un patron de 2022 à 2025, deux en 2021 ; IREN, Rexford et Amylyx toujours deux.
- **C1** : aucun exercice hors de ces règles ne change. Aucun montant ne disparaît, sauf une répétition (1 $ près) et une
  moyenne déjà servie dans sa propre colonne.
- **C2** : chaque exercice modifié est relu, dans les deux gels. Deux personnes réelles réunies, une seule fois, et la
  règle en cause est refusée.
- **C3** : les lignes aux montants égaux qui restent à deux sont listées, avec leur cause quand elle se lit.
- Règles retouchées sur le développement seulement, jamais après le neuf.

## 5. Résultat (lecture du 2026-12-18)

| | développement (gel de D219) | neuf (circulaires de 2023) |
|---|---|---|
| dépôts lus (en erreur, sans balisage) | 2 146 (2, 0) | 1 995 (2, 761) |
| exercices à plusieurs lignes | 1 339 | 432 |
| exercices modifiés | 40, chez 19 sociétés | 11, chez 4 sociétés |
| dont sociétés que le développement ne corrigeait pas | sans objet | **3** (Medtronic, Parker Hannifin, RBB) |
| personnes réelles réunies à tort | 0 | 0 |
| montants perdus hors répétition et moyenne | 0 | 0 |

- **C0 tenu**, par la vraie chaîne du service : FIS, `BLNK`, `BOC`, `RUN` et IREN comme écrit ; `EOG` inchangé. Rexford et
  Amylyx sont vérifiés sur le gel seulement.
- **C1 et C2 tenus** : les 51 exercices modifiés sont relus sur leurs membres et leurs montants.
- **Deux cas non écrits au §1** entrent par les mêmes règles : TPG RE Finance 2025 (centimes sans membre, dollars sous
  Bouquard) et Kartoon 2023 (versé à 1 $ près).
- **Ce que le panel neuf confirme** : R2 chez Medtronic (« Martha » et « GeoffMartha ») et RBB, R3 chez Parker Hannifin
  (« PEO1 » et Thomas Williams). **R1 à 1 $ n'y a aucun cas, et R4 n'y retrouve que Sunrun** : sans dégât, pas confirmées.
- **Un test épinglé change de sens.** Sur l'exemple de Mastercard, un montant sans membre égal à la moyenne des autres
  comptait comme une seconde personne. Il ne compte plus, et n'est toujours pas attribué au directeur général : son versé
  reste à `null`. C'était l'objet de la garde.
- À égalité de montants, le membre de l'émetteur est gardé plutôt que `ecd:PeoMember` : `ENOV` réutilise `Peo2` en 2025.

## 6. Ce qui reste

**C3**, 43 exercices à montants égaux chez 26 sociétés dans le développement, 23 chez 11 dans le neuf :

- de vrais codirecteurs, à garder : IREN, Rexford, Amylyx, Warby Parker, Atlassian, Lemonade 2021, Blue Owl… ;
- **la paie d'une personne portée aussi sous le nom d'une autre** (cause supposée, non vérifiée) : Marqeta 2021 à 2023
  (Gardner et Milotich), Zillow, Credit Acceptance, Citi Trends et Trane 2025, LTC 2024, Ceva 2023, Under Armour 2025. Les
  noms sont ceux de deux personnes : seul le tableau de paie de la même circulaire peut trancher (D219-5) ;
- HighPeak 2023 : 8 972 590 et 8 972 950, 360 $ d'écart entre deux balises, au-delà de la tolérance ;
- dans le neuf seulement, pas retouché après lecture : Euronet, QuinStreet et Provident (versé répété sous un second
  rôle), Celsius (« Fieldly » et « Fieldlys »). Leurs circulaires plus récentes, celles qui sont servies, n'ont plus ce cas.

Hors de ces règles : `RDNW` 2023 (une moyenne sous un nom maison), `VNCE` (dates de fin d'exercice fausses).
