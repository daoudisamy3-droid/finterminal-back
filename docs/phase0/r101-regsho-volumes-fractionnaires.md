# R101 — pourquoi les volumes Reg SHO sont fractionnaires

`/ticker/{symbol}/short-volume` sert des volumes non entiers — AAPL à
**5 853 520,655614** — et **61,8 %** des lignes du consolidé sont dans ce cas.
Le module le dit déjà, et dit aussi pourquoi il ne les arrondit pas : *« la
cause n'a pas été mesurée, donc elle n'est pas expliquée ici, et surtout elle
n'est pas corrigée »*. Ce lot mesure la cause.

## Ce que la mesure précédente a déjà établi

- la somme de nos trois places de déclaration **égale le fichier consolidé que
  FINRA publie sur son CDN**, à 0,0 près, sur les 12 324 symboles de la séance
  du 2026-12-09 ;
- donc **les décimales ne viennent pas de notre arithmétique**. Ce lot n'a pas à
  re-chercher un `float` fautif chez nous.

## L'hypothèse à éprouver, et ce qui la tuerait

**Hypothèse : ce sont de vraies fractions d'action, réellement négociées.** Le
courtage au montant — « pour 50 € d'une action qui en vaut 500 » — produit des
exécutions en fractions d'action, déclarées aux facilités de FINRA comme le
reste.

Trois prédictions, chacune réfutable, et une seule suffit à tuer l'hypothèse :

- **C1 — l'histoire.** Le courtage fractionné s'est répandu à partir de 2019-2020.
  Si la cause est là, le taux de lignes fractionnaires doit être **proche de zéro
  sur une séance de 2015-2016** et élevé aujourd'hui. **Si une séance de 2015
  porte déjà 60 % de lignes fractionnaires, l'hypothèse est morte.**
- **C2 — le prix.** On achète en fractions ce qui est cher. Le taux de lignes
  fractionnaires doit donc **croître avec le prix de l'action**. **S'il est plat,
  ou s'il décroît, l'hypothèse est morte.**
- **C3 — l'ampleur.** Une somme de miettes sous l'action donne une partie
  décimale **sans structure**, à peu près uniforme sur [0, 1). **Si les décimales
  se massent sur quelques valeurs — des quarts, des millièmes, un diviseur
  régulier — c'est un artefact de calcul et non des miettes**, et l'hypothèse est
  morte.

## La règle de décision, posée AVANT de mesurer

- **On n'arrondit QUE si la cause dit que l'entier est la vérité.** Si les
  fractions sont réelles, les arrondir fabriquerait un chiffre faux pour le
  confort de l'œil — et le dépôt proscrit exactement cela.
- **Si la cause reste indéterminée, on ne touche à rien et on écrit ce qu'on a
  éliminé.** Un arrondi posé faute de mieux serait pire que la question ouverte,
  parce qu'il la refermerait sans réponse.
- Dans les deux cas, **la cause entre dans le payload ou dans la description de
  l'outil**, pas seulement dans un document : c'est le lecteur de l'API qui bute
  sur le chiffre.

## Ce que ce lot ne fera pas

- **Il ne martèlera pas FINRA.** Le CDN sert un fichier par séance ; quelques
  fichiers suffisent à trancher C1, et le besoin de C2 tient dans un seul. « On
  ne mesure pas un fournisseur en le martelant. »
- **Il ne changera pas la forme servie** sans que la cause le commande.
- **Il ne déduira pas la cause de la documentation seule.** Si la documentation
  FINRA affirme quelque chose que les fichiers contredisent, ce sont les
  fichiers qui gagnent — c'est déjà arrivé sur `daysToCoverQuantity`, dont la
  métadonnée annonçait un défaut à 0 quand le plancher mesuré est 1.
