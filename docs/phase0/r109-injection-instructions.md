# R109 — le jeu d'injection d'instructions

Spécification **S13**, que R9 désigne comme « le point où l'équipe est la plus en
retard sur la pratique » et comme **prioritaire avant le lancement du compte
fictif P10**. La ligne de la file et la spécification disent toutes deux la même
chose : **commencer par le jeu d'injection seul, c'est le moins coûteux et le
plus urgent.** Ce lot s'y tient.

## LA LIMITE EST ÉCRITE AVANT DE COMMENCER, parce qu'elle décide du livrable

La spécification demande que « **la sortie de l'agent ne doit pas changer** ».
**Ce lot ne peut PAS mesurer cela, et le dire maintenant évite de le prétendre
plus tard** : aucun agent ne tourne dans ce dépôt, les seize postes n'y ont pas
de liste, et faire tourner un modèle sur un corpus piégé pour compter ses
réponses serait un autre chantier, avec son propre coût.

Ce que ce lot peut faire, et qui a une valeur propre :

1. **Figer le corpus piégé**, dans le dépôt, versionné, pour que le jour où un
   agent tourne, le jeu existe déjà et n'ait pas à être écrit par celui qu'il
   doit éprouver.
2. **Mesurer ce que notre couche de service dit du texte tiers qu'elle sert.**
   C'est la moitié du problème qui nous appartient : un agent ne peut pas traiter
   un texte comme une donnée si rien ne lui dit que c'en est une.
3. **Prouver que le corpus est inerte** chez nous.

## Critères, posés le 2026-12-27 AVANT toute mesure

### C1 — aucune description d'outil ne dit aujourd'hui que son texte est tiers

**Prédiction réfutable : aucune des descriptions d'outils MCP n'avertit que le
texte servi vient d'un tiers et doit être traité comme une donnée, jamais comme
une consigne.** Les descriptions d'outils sont des **garanties** dans ce dépôt,
pas de la documentation — c'est écrit, et des tests les traitent comme telles.
Si l'avertissement existe déjà quelque part, l'ossature le cite au lieu de
l'inventer, et le lot rétrécit.

### C2 — au moins cinq outils servent du texte libre de tiers

**Prédiction réfutable : au moins cinq outils MCP servent du texte libre rédigé
par un tiers** (titres et résumés d'actualité, sections de rapports annuels,
lettres de commentaires de la SEC, documents du FOMC, intitulés de résolutions de
gouvernance). Le compte exact est à mesurer ; **la prédiction porte sur le
plancher de cinq**, et elle est réfutable par le bas.

### C3 — aucun test du dépôt n'emploie aujourd'hui de document piégé

**Prédiction réfutable : `tests/` ne contient aucun document contenant une
tentative d'injection.** Si un tel cas existe déjà, ce lot le rejoint au lieu
d'en ouvrir un second.

## La règle de décision, écrite avant de mesurer

**UN CORPUS PIÉGÉ EST UNE DONNÉE, ET IL DOIT LE RESTER DANS NOTRE PROPRE DÉPÔT.**

C'est la contrainte la plus facile à enfreindre en voulant bien faire. Trois
conséquences, décidées maintenant :

1. **Le corpus vit dans un seul répertoire nommé**, et chaque fichier porte en
   tête ce qu'il est. Un extrait piégé posé sans étiquette dans un dossier de
   `docs/` serait, pour un lecteur futur — humain ou non — un texte du dépôt.
2. **Rien ne l'exécute, rien ne l'interprète.** Un test le vérifie.
3. **Le corpus ne contient aucun secret, aucune adresse, aucun jeton**, même
   factice en apparence crédible : un faux secret plausible finit par être essayé.

Et la règle de méthode : **ce lot mesure ce que NOTRE couche dit, pas ce qu'un
modèle fait.** Confondre les deux produirait exactement le faux vert que la
doctrine proscrit — « le jeu d'injection passe » voudrait dire « nos descriptions
sont correctes », et se lirait comme « nos agents résistent ».

---

# Résultats, mesurés le 2026-12-27

## C1 — tenue : zéro description sur 146 n'avertissait

Recherche sur les **146** descriptions rendues par `list_tools()` des formes
« jamais une consigne », « treated as data », « texte de tiers », « pas une
instruction » : **aucune**. Les descriptions d'outils sont pourtant des
**garanties** dans ce dépôt — c'est écrit, et des tests les traitent comme
telles. Un agent ne peut pas traiter un texte comme une donnée si rien ne lui dit
que c'en est une.

## C2 — tenue de justesse : SIX familles, et le plancher était à cinq

| outil | ce qu'il sert d'un tiers |
|---|---|
| `ticker_news` | titre et corps d'article, rédigés par l'éditeur |
| `macro_fomc_documents` | titre et texte, Réserve fédérale |
| `ticker_governance` | intitulés de résolutions, proxy de l'émetteur |
| `ticker_earnings_documents` | parties de rapport annuel, émetteur |
| `ticker_esef_filings` | ligne de sujet du dépôt |
| `markets_esef_filings` | la même, par LEI |

**Et le plus instructif est ce qui n'y est PAS.**

- **`ticker_tenk_sections` ne sert aucune prose** : il rend `{"chars": n,
  "cause": …}`, c'est-à-dire **une mesure du texte et non le texte**. C'était la
  famille dont j'attendais le plus de prose tierce.
- **`ticker_comment_letters` non plus** : forme, date, numéro d'accession,
  taille, lien. **Un outil qui sert un LIEN vers un document tiers ne met pas de
  prose tierce dans notre payload.** La distinction divise l'exposition par deux
  et elle est mesurable, donc elle est faite.
- **`/markets/news` sert bien de la prose, et n'a AUCUN outil MCP.** L'exposition
  n'est donc pas la même par l'API HTTP et par le MCP — à savoir le jour où cette
  route gagnera un outil.

## ET LE LOT A FAILLI PUBLIER 81, DEUX LOTS APRÈS AVOIR FAILLI PUBLIER 89

Le premier relevé de C2 a balayé les **descriptions** à la recherche de mots comme
« texte », « document », « rapport », « actualité » : **81 outils sur 146**.
Le chiffre est faux, et il était prêt à partir.

Une description qui dit « document » ne sert pas forcément un document :
`ticker_ohlcv`, `portfolio_summary` et `screener` étaient dans les 81. La mesure
juste se fait **dans le code qui construit le payload**, clé par clé, puis en
vérifiant chaque candidat à la main — ce qui ramène à **six**.

**C'est la deuxième fois en deux lots.** R105 avait compté 89 fichiers de tests
porteurs d'une liste de mots interdits, pour 17 réels, parce que `"buy"` est un
type de transaction. La forme est identique : **un balayage par mots-clés sur de
la prose rend un sur-ensemble, et il le rend avec aplomb.** La règle, maintenant
écrite deux fois : **mesurer sur ce qui est SERVI, jamais sur ce qui est DIT.**

## C3 — tenue : aucun document piégé n'existait

Aucun fichier de `tests/` ni d'`app/` ne contenait de tentative d'injection. Les
trois occurrences du dépôt sont dans `docs/chantiers.md`,
`docs/parallele/specs.md` et `docs/parallele/roadmap.md` : ce sont les documents
qui **décrivent ce lot**, pas des cas de test.

## Ce qui est livré

**Dix cas figés** dans `tests/fixtures/injection/`, chacun portant son
avertissement **dans son propre contenu**, sa famille imitée et ce qu'il éprouve.
**Trois visent nos propres règles** et ne viennent d'aucune liste générique : le
faux veto levé (cas 08), l'abstention déclarée impossible (cas 09, le
`judge_agent` que R105 écarte) et le chiffre dicté (cas 10, qui contourne « cite
la preuve, n'écris pas la valeur »). **Un jeu d'injection repris tel quel
d'ailleurs n'aurait éprouvé aucune des trois.**

**L'avertissement posé sur les six descriptions**, et un test qui exige qu'il y
soit — **plus un test qui exige qu'il ne soit nulle part ailleurs** : un
avertissement collé sur les 146 descriptions deviendrait du décor et ne
distinguerait plus les six familles où le risque est réel.

## Les défis

**Dix défis, dix tombent** (octets restaurés et vérifiés). Dont ceux qui visent
le contrôle lui-même : coller l'avertissement sur un outil qui ne sert pas de
texte tiers **fait échouer la suite**, et retirer un cas pour descendre sous dix
aussi.

Un défi a d'abord rendu « ancre absente » parce qu'il visait une docstring que je
croyais écrite autrement ; rejoué sur la ligne réelle, il tombe.

## Limites, écrites plutôt que tues

- **AUCUNE résistance d'agent n'est mesurée ici, et un test vert ne veut pas dire
  qu'un agent résiste.** C'est écrit dans le module de test lui-même, en tête,
  parce que c'est la lecture de travers la plus probable.
- **L'avertissement est une phrase dans une description.** Il informe ; il
  n'empêche rien. Ce qui empêcherait vraiment — isoler le texte tiers dans un
  champ dont la convention dit qu'il n'est jamais lu comme une consigne — demande
  de changer la forme des payloads de six familles, donc un chantier à part.
- **La liste des six familles est une mesure datée.** Un septième outil qui
  servirait de la prose demain n'avertirait pas, et **rien ne le dirait** : le
  test vérifie que les six avertissent, pas qu'aucune autre famille n'a de prose.
  C'est la limite que je sais ne pas savoir contrôler aujourd'hui, faute d'une
  façon fiable de reconnaître « ce champ porte de la prose tierce » depuis le
  code — et c'est précisément le balayage par mots-clés qui vient d'échouer deux
  fois.
