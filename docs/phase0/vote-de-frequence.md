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
