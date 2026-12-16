# D212-4 — une phrase du mode d'emploi servie comme intitulé de résolution

Sonde : `python -m scripts.measure_intitules_phrases` (rejoue la règle sur les textes
gardés dans `mesures/avis-conseil/`, hors dépôt) ; `--fetch neuf6` lit la SEC.
Sections 1 à 3 écrites le 2026-12-16, **avant** la lecture du panel `neuf6`.

## 1. Ce qui est relevé

`ticker_governance("MPWR")`, relu au MCP le 2026-12-16 vers 17:05 UTC (après `#1185`) : la
n° 1 a pour intitulé « A broker non-vote occurs when a nominee holding shares… ». Le texte
écrit « PROPOSAL ONE / ELECTION OF DIRECTORS », que `_proposal_titles` lit déjà.

edgartools sert la première ligne où « Proposal 1 » est suivi de texte, y compris au milieu
d'un paragraphe (« …will have no effect on Proposal 1. A broker non-vote occurs… »). Sur les
422 circulaires de D212-2 et D212-3 (1 281 résolutions), les 225 intitulés qui ne se lisent
pas comme un titre ont été relus un à un. Environ 65 sont des phrases du mode d'emploi. Les autres
disent le sujet (« To elect two Class II directors… », « Election of directors Majority of
votes cast ») : ils ne doivent pas bouger.

## 2. Règle

1. Une **phrase** se reconnaît à son premier mot (« If », « Abstentions », « The affirmative
   vote », « Majority of ») ou à un verbe conjugué dans sa proposition principale (« will »,
   « requires »). Un verbe après « which », « if », « until » est dans une incise et ne compte pas.
2. Elle est remplacée, dans cet ordre, par l'intitulé que `_proposal_titles` lit ; par celui
   écrit **avant** son numéro (« ELECTION OF DIRECTORS (Proposal 1) », `PARK NATIONAL`) ; par la
   ligne de la liste d'ouverture qui commence par l'action soumise au vote (« Proposal 1: The
   election of eight directors… », `IES`).
3. Sinon l'intitulé est `null` : la résolution reste servie, sans sujet inventé. Son type,
   déduit de l'intitulé, est `null` aussi.

## 3. Critères

- **C0** : `MPWR` n° 1 sert « ELECTION OF DIRECTORS ».
- **C1** : chaque intitulé de remplacement du panel neuf est relu : aucun d'un autre sujet.
- **C2** : aucun intitulé qui disait le sujet ne devient `null` ni ne change de sujet.
- **C3** : au plus une phrase du mode d'emploi sur dix reste servie, lue dans la liste `gardees`.
- **C4** : aucun numéro ajouté, retiré, ni avis du conseil changé.
- Panel `neuf6` : 60 dépôts `DEF 14A` du deuxième trimestre **2023**, même tirage que D212-2,
  ouvert une fois. Un critère manqué est écrit ici, pas contourné.

Amendé avant d'ouvrir `neuf6`, en relisant les 422 circulaires : « until » ouvre une incise
(`COYA` perdait un vrai intitulé), « If necessary, to adjourn… » en est un (`ADVISORS SERIES`),
« (Item 1) » vaut « (Proposal 1) » (`ESTEE LAUDER`), et les tirets cp1252 se lisent (`SOLID`).

## 4. Panel `neuf6`, ouvert une fois : C3 manqué

59 circulaires lues, une illisible (`0001206774-23-000540`, edgartools ne rend pas le document,
six essais), 170 résolutions. Six phrases trouvées : cinq remplacées, toutes exactes (C1 ;
`CION`, `SHINECO`, `CONDUENT`, `ALPHA STAR`), une `null` (`ANGEL OAK`, aucun intitulé perdu, C2).
**C3 manqué** : deux intitulés faux sur huit restaient servis, `TCW STAR` n° 2 « (that is, proxies
from brokers… » et `ALPHA STAR` n° 2 « THE BOARD OF DIRECTORS ». Les deux formes sont ajoutées.

Ce panel n'est plus vierge. Panel `neuf7` : 60 dépôts du **premier trimestre 2023**, même
tirage, critères inchangés, écrits avant de l'ouvrir.

## 5. Panel `neuf7`, ouvert une fois : C2 et C3 manqués

59 circulaires lues, une illisible (`0001628280-23-010153`), 210 résolutions, cinq phrases
trouvées : trois remplacées, exactes (C1), deux `null`. **C2 manqué** : `TERADATA` n° 5,
« (the approval of Employee Stock Purchase Plan…), the affirmative vote… », devenait `null`
alors que la parenthèse disait le sujet. **C3 manqué** : `CONTRAFECT` n° 2 servait encore
« We encourage you to provide voting instructions. », une sur six. Corrigé :

4. à défaut d'intitulé, la parenthèse qui ouvre la phrase est servie si elle dit l'action ;
5. « We », « Our », « This », « These », « It », « There » n'ouvrent pas un intitulé ;
6. « Consider and vote upon… » compte comme une action.

`CARVANA` n° 3 reste `null` : son document, en images, ne porte aucun intitulé numéroté.

Cinq ou six phrases par panel mesurent mal un taux. Panel `neuf8` : **120** dépôts du deuxième
trimestre **2022**, même tirage, critères inchangés, écrits avant de l'ouvrir.

## 6. Panel `neuf8`, ouvert une fois : C3 manqué nettement, règle inversée

120 circulaires, 342 résolutions. Quatre intitulés faux traités (C1 et C2 tenus), **sept laissés** :
`POSHMARK` n° 2 « How do I change or revoke my proxy? », `VICKERS`, `HOMELAND`, `UNIVERSAL
BIOSENSORS` n° 1 et 2, `INFINERA` n° 1 (un filet) et n° 3 (le texte de la n° 4). Énumérer les
phrases ne se généralise pas. Tous les remplacements relus sur cinq panels étant justes, la
règle 1 est inversée :

- est suspect tout intitulé qui n'est ni un titre (`_is_title`) ni porteur d'un mot de sujet
  (élire, ratifier, approuver, rémunération, « proposal »…), en plus des phrases déjà reconnues ;
- un intitulé qui commence par « Proposal 4 » n'est pas celui de la n° 3 ;
- les règles 2 et 3 ne changent pas.

Relu sur les neuf panels : rien de ce que la règle précédente remplaçait n'est perdu.
`HOMELAND` ne tombait pas sous la règle inversée (« Reclassification ») : « believe » est ajouté.

Panel `neuf9` : 120 dépôts du premier trimestre **2022**, même tirage, critères inchangés,
écrits avant de l'ouvrir.

## 7. Panel `neuf9`, ouvert une fois : C3 tenu, C1 et C2 manqués d'un cas

120 circulaires, 314 résolutions, seize intitulés touchés, tous relus contre le texte.

- **C3 tenu** : aucune phrase laissée dans `gardees`.
- **C4 tenu** : aucun numéro ajouté ni retiré ; les avis sont lus par numéro sur le texte
  entier, sans l'intitulé : ils ne peuvent pas changer.
- **C1 et C2 manqués une fois sur seize** : `FIFTH THIRD` n° 1, « Independent External Audit
  Firm (Item 2 on Proxy Card) », était juste (« Company Proposal No. 1 ») et devenait
  « Election of Directors », l'« Item 1 » du bulletin.

Corrigé après cette lecture, sans rouvrir de panel : « audit », « director » et « trustee »
disent un sujet, et « (Item 1) » n'est lu que si le document n'écrit jamais « Proposal 1 ».
Ces deux gardes ne font que retirer des remplacements. Rejouées sur les dix panels, elles ne
changent que `FIFTH THIRD`, qui retrouve son intitulé.

## 8. Résultats de la règle livrée

780 circulaires lues sur dix panels, 2 317 résolutions : **114 intitulés faux ou sans sujet**,
98 remplacés, 16 rendus `null`. `neuf6` à `neuf9` en portent 40 sur 1 036, soit 4 %.

Relu en direct à la SEC : `MPWR` n° 1 « ELECTION OF DIRECTORS » (**C0**) ; `BSX` n° 6, qui servait
« The Board also believes that adopting… », sert l'amendement de ses statuts. `EOG`, `CRWD`,
`TMDX`, `TTAN`, `PODD`, `ARDX`, `ADBE`, `KO`, `NEM`, `PG`, `RS` et `NAVN` ne changent pas.

Ce que ça ne fait pas : un intitulé qui porte un mot de sujet sans être celui de la résolution
passe encore ; `KEMPHARM` n° 3 (« Item 3. Legal Proceedings ») reste une ligne, sans intitulé ;
une société qui écrit ses numéros **après** ses titres ne sert que sa première résolution
(`CHDN`, `PRK`), déjà avant ce lot : D212-6.
