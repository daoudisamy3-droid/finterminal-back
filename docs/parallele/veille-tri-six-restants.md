# R110 — les six dépôts restants du tri, et pourquoi cinq d'entre eux attendent R111

`CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence de
la décision. Suite de `docs/parallele/gs-quant.md` (2026-12-15), qui a noté
**cinq** des onze candidats du tri.

## Ce qui était déjà fait, et ce qui restait

`gs-quant.md` a passé la grille à `goldmansachs/gs-quant` (Apache-2.0, **14/20**,
retenu pour ses formules et patrons, **pas son paquet**), `microsoft/SkillOpt`,
`google-research/timesfm` (**écarté, porte B** : poids 3.0 non commerciaux, et
il ne produit que des prévisions), `TauricResearch/TradingAgents` et
`public-apis/public-apis`. Restaient **six candidats** : IG-12/IG-22, IG-43,
IG-48, IG-71 et IG-79.

## LE RÉSULTAT : LA FILE A UNE DÉPENDANCE CIRCULAIRE

**Aucun des six restants n'est nommé.** `veille-tri.md` les décrit par leur
contenu — « deux agents débattent haussier contre baissier sur de vrais dépôts
SEC », « trois dépôts libres *ce que font les fonds* », « des dépôts qui
remplacent des logiciels payants » — et `veille.md` ne donne que le **compte
Instagram** et le code du *reel* :

| | compte | ce que la légende annonce |
|---|---|---|
| IG-12 / IG-22 | `corentin_macrotrader`, **`finovaterminal`** | « Finova Terminal », gratuit et sans carte bancaire |
| IG-43 | `atizia.fr` | un dépôt qui remplace un logiciel payant |
| IG-48 | `darshcoded` | le débat haussier/baissier sur dépôts SEC |
| IG-71 | `club.automatise` | un dépôt qui remplace un logiciel payant |
| IG-79 | `nishantaqc` | trois dépôts « ce que font les fonds » |

**Pour les noter, il faut les nommer ; pour les nommer, il faut regarder les
vidéos.** Or regarder les vidéos *est* R111, que la file marque **« PRÊT après
R110 »**. R110 ne peut donc pas se terminer sans R111, et R111 attend R110.

C'est la limite que le tri avait lui-même écrite — *« il juge une légende, pas
une vidéo »* — et elle mord ici sur cinq candidats. **La dépendance doit être
retournée : R111 passe AVANT la fin de R110**, et les six candidats sont notés
avec les noms que les vidéos auront donnés.

## « Finova Terminal » n'a AUCUNE trace publique, et c'est mesuré

Deux recherches, dont une approfondie, ne rendent **aucun produit** de ce nom.
Ce qui remonte est une série d'homonymes sans rapport : une application de
budget personnel sur iOS, deux suites comptables (`finovaerp.com`,
`finovaforge.com`), des outils de notes de frais. **Aucun terminal financier.**

Le nom ne vit donc que sur le compte Instagram `finovaterminal`. Trois lectures
possibles — produit trop neuf, produit distribué hors web public, ou nom
d'affichage sans produit derrière — et **on ne tranche pas sans la vidéo**.

**Ce qu'il ne faut SURTOUT pas faire, et que j'ai failli faire** : la première
recherche a remonté `Fincept-Corporation/FinceptTerminal`, un terminal financier
libre, et il était tentant de le prendre pour le sujet. **Ce n'en est pas un.**
Rien ne relie les deux noms, et conclure aurait fabriqué une identification à
partir d'une ressemblance de syllabes.

## Le dépôt trouvé en chemin, et le SIXIÈME produit payant caché

`Fincept-Corporation/FinceptTerminal` n'est pas le sujet d'IG-22, mais il est
mesuré ici parce qu'il tombe en plein dans le besoin de la ligne — « un
terminal concurrent, une seule lecture, pour ses idées d'écrans » — et parce
que ce qu'il révèle vaut d'être consigné. Relevé à `gh api` le 2026-12-21,
**jamais depuis un résumé de recherche** :

| | |
|---|---|
| licence | **AGPL-3.0** |
| étoiles | **34 910** |
| dernier commit | 2026-12-17 |
| archivé | non |

**La vérification à la source était nécessaire** : le résumé de recherche
annonçait « plus de 10 000 étoiles », soit un tiers du compte réel. Un chiffre
tiré d'un article de blog n'est pas une mesure.

**Deux portes se ferment, et elles se cumulent :**

1. **AGPL-3.0** → par la règle du projet, **idée seulement, jamais de code
   repris**.
2. **Produit payant**, lu dans son propre README : une édition **Enterprise**
   fermée à **15 / 30 / 45 $ par utilisateur et par mois**, plus un compte
   « Pro » à **10 $/mois**. Le README dit lui-même que l'édition Enterprise est
   *« le build privé que l'équipe développe quotidiennement »*, l'édition libre
   sortant **une version par mois**.

**Et la légende d'IG-22 — « gratuit, sans carte bancaire » — serait contredite
si c'était bien ce produit**, car le README écrit noir sur blanc que le coût
réel de l'édition libre est *« vos propres factures de données et de LLM,
facturées au jeton sans plafond »*. C'est le **sixième** produit payant caché
démasqué dans le Parallèle. Mais comme l'identification n'est pas faite, **cette
contradiction est notée comme hypothèse, pas comme constat**.

**Note non calculée** : la grille exige qu'un critère non mesuré s'écrive
« non mesuré » et que le total ne soit pas fait. Ici l'utilité n'a pas été
mesurée — aucun écran n'a été ouvert, aucune fonction lue. Les deux portes
suffisent de toute façon à la décision.

## Post-scriptum du 2026-12-30 : les six sont tranchés

R111 livrée (`#1315`), les six vidéos ont été regardées image par image :
[`docs/phase0/r110-six-restants-videos.md`](../phase0/r110-six-restants-videos.md).
**Aucun candidat retenu.** Finova Terminal est nommé à l'image mais n'est pas un
dépôt (application web, lien envoyé en privé, aucune adresse montrée) : **ce
n'est pas `FinceptTerminal`**, l'hypothèse ci-dessous tombe. IG-43 et IG-71
montrent dix dépôts de logiciel grand public, aucun financier (porte B), dont
un qui n'existe pas (404). IG-79 nomme `TradingAgents` et `OpenBB`, déjà
écartés, et `microsoft/qlib`, écarté à la porte B comme TimesFM : il prévoit des
rendements. IG-48 ne nomme aucun dépôt ; ses deux idées financières sont déjà
servies (comité haussier/baissier, achats groupés de dirigeants).

## Décision (2026-12-21, avant le post-scriptum)

- **Les six candidats restent NON NOTÉS**, et ce n'est pas un abandon : c'est
  une dépendance à retourner. R111 d'abord.
- **`FinceptTerminal` : idée seulement**, par l'AGPL *et* par le produit payant.
  Ses idées d'écrans peuvent être regardées ; **aucune ligne de son code ne peut
  entrer chez nous**.
- **Rien n'a été installé ni exécuté.** Aucun compte créé, aucune carte, aucun
  essai souscrit.
