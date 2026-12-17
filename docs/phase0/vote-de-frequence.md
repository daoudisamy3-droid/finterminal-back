# D212-8 — un « pour » du conseil servi sur un vote de fréquence

Sonde : `python -m scripts.measure_vote_de_frequence` (rejoue la règle sur les textes gardés dans
`mesures/avis-conseil/`, hors dépôt) ; `--fetch neuf13` lit la SEC, une fois.
Sections 1 à 3 écrites le 2026-12-17, **avant** la lecture du panel `neuf13`.

## 1. Ce qui est relevé

Un vote de fréquence demande tous les combien d'années voter sur la paie des dirigeants : un, deux
ou trois ans. Le conseil y choisit une durée ; « pour » ou « contre » n'y répondent pas. La dette
nommait deux cas, Riley Permian (`REPX`) et PBF Energy (`PBF`), en 2025.

Compté sur les 1 144 circulaires des treize panels déjà lus : 118 votes de fréquence servis, dont
**36 avec un « pour » faux** et 82 sans avis. Aucun « contre ». Les 36 phrases ont été relues :
« vote for a three-year interval » (TriSalus), « FOR ANNUAL submission » (NovaGold), « for the
option of… » (Weyerhaeuser), « FOR this resolution » (PBF). Trois « pour » différents, un an, deux
ans et trois ans, sortaient identiques.

## 2. Règle

Les gardes d'avant (D212-2, D212-7) reconnaissaient la **phrase** (« ONE YEAR », « the option of
every… ») ; 36 tournures leur échappent, et « FOR this resolution » n'en est même pas une. La règle
regarde l'**intitulé** : sous une résolution qui porte sur une fréquence de vote,
`board_recommendation` vaut `null`. Une proposition d'actionnaire qui parle de fréquence garde son
avis, qui est un vrai « pour » ou « contre ».

## 3. Critères

- **C0** : les 36 « pour » sortent à `null`, dont `REPX` n° 3 et `PBF` n° 4.
- **C1** : chaque avis retiré sur le panel neuf l'est d'un vrai vote de fréquence, relu, sans
  exception.
- **C2** : aucun autre avis ne change, ni sur le panel neuf, ni sur les treize d'avant.
- **C3** : sur le panel neuf, au plus un « pour » reste servi sur un vote de fréquence que son
  intitulé ne dit pas. Ils se cherchent par la phrase de l'avis (« year », « annual »,
  « frequency ») sous un autre intitulé.
- Panel `neuf13` : 150 circulaires `DEF 14A` réparties sur **2023/QTR2**, moins celles déjà lues,
  ouvert une fois. 2023 est l'année où la plupart des sociétés américaines tiennent ce vote, dû
  tous les six ans. Un critère manqué est écrit ici, pas contourné.

## 4. Résultat

Panel `neuf13`, ouvert une fois : 115 circulaires une fois retirées celles déjà lues, 35 votes de
fréquence servis.

- **C0 tenu** : les 36 « pour » des treize panels sortent à `null`, ni plus ni moins.
- **C1 tenu, 10 sur 10** : Exxon Mobil, Ralph Lauren, Bread Financial, Curis, Signet,
  Freeport-McMoRan, Heritage-Crystal Clean, NexPoint, Steven Madden, et Tetra Technologies, dont
  l'intitulé est mal lu (« Frequency of Director Nominations ») mais dont la n° 3 est bien ce
  vote, relu dans le texte.
- **C2 tenu** : aucun autre avis ne change sur 1 259 circulaires.
- **C3 tenu, aucun cas** : les 39 avis dont la phrase parle de durée vont à une autre résolution
  de la même phrase (« FOR Proposals 2 and 4, and 1 YEAR on Proposal 3 ») ou à un mandat de trois
  ans.

Limites : la durée que le conseil choisit n'est pas servie, l'écran montre donc un avis absent et
non « tous les ans » ; un vote de fréquence dont l'intitulé ne serait pas lu échapperait à la règle.

Laissé à **D212-9** : les avis vides (`PRK`, `CHDN`, `HD` n° 1), Tenon Medical, `CASS` n° 3.
