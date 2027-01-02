# R155 (P22-5) — la Banque d'Angleterre, « A millennium of macroeconomic data » : Phase 0

Rejouable : `python -m scripts.measure_p22_boe --fetch` (une fois), puis
`python -m scripts.measure_p22_boe --freeze` → `docs/phase0/p22-boe.json`. Les
critères sont dans le docstring du script, poussés dans un commit **avant** d'ouvrir
le classeur (`git log` de la branche). Rien dans `app/`.

## Le classeur, tel que lu (C1)

- Lien relevé **sur la page** de la Banque (`/statistics/research-datasets`), pas d'une
  adresse mémorisée : `…/a-millennium-of-macroeconomic-data-for-the-uk.xlsx`.
- **27 533 690 octets**, 109 feuilles, SHA-256 `4c23dd39…95eb` (téléchargé le 2027-01-02) :
  même taille qu'à R108, donc le fichier n'a pas bougé.
- Date que le classeur se donne lui-même : propriétés « modifié 2024-09-26 », « créé
  2017-03-02 », auteur Ryland Thomas ; la page dit « Version 3.1, mise à jour jusqu'à 2016 ».
  **Les données s'arrêtent à 2016** : aucun badge récent n'y est servi.
- **Licence : « usage interne », pas d'OGL pour ce classeur.** La page `/legal` nomme la
  licence ouverte du gouvernement britannique pour **la Base de données** (l'IADB) seulement ;
  pour les autres contenus, « télécharger, afficher ou imprimer pour un usage personnel ou interne
  à une organisation, **non commercial** », et la Banque « accorde typiquement » la réutilisation non
  commerciale sur demande. Le classeur ne porte aucune phrase de licence dans ses feuilles
  `Disclaimer`, `Front page`, `Corrections` (lues). Et chaque série a sa source tierce
  (Broadberry et al. pour 1270-1870, BP pour le pétrole) dont le droit reste à l'éditeur d'origine.
  **Pour un outil à un seul utilisateur, l'usage est permis ; une republication ne l'est pas.**

## Ce que le classeur sert pour les badges (C2)

Le classeur est macro-économique (PIB, monnaie, commerce, salaires). Sur les 109 feuilles, 26
colonnes portent un mot des badges avec 50 années ou plus ; une lecture de leurs en-têtes en
retient **16 colonnes utiles** ; 10 sont écartées (comptes, valeur ajoutée, balance de paiements,
bilans de la Banque, le salaire des mineurs, deux séries de coton qui sont des exportations en
valeur constante : voir « correction » dans le script, écrite après la première mesure). Un
contrôle du parseur (toute cellule texte des 109 feuilles qui nomme une matière) ne trouve rien
de plus : les tableaux de commerce A37a/A37b/A38 donnent 3 à 4 **instantanés** par matière, pas
une série.

| ce que le badge y trouve | feuille | période | trous | octets compacts |
|---|---|---|---:|---:|
| **Pétrole, prix en $/baril** (A1, A35, A47 : la même série, BP) | A1 c38 | 1861-2016 | 0 | 1 945 |
| Blé, rendement et production (boisseaux) | A3 | 1270-1870 | 57 | 15 849 |
| Orge, rendement et production | A3 | 1270-1870 | 55 | 16 074 |
| Bœuf, porc, laine (millions de livres) | A3 | 1270-1870 | 53 | 24 589 |
| Étain, fer, charbon, laine-textile (production) | A4 | 1270-1870 | 0 à 1 | 29 048 |
| Sacs de laine exportés | A34a | 1280-1543 | 0 | 3 053 |
| Coton brut consommé (balles par semaine, mensuel) | M2 | 1850-1914 | 0 | 973 |

**Le résultat qui compte : un seul badge a un PRIX dans ce classeur, le pétrole.** Aucun prix du
blé, de l'or, de l'argent, du charbon, du cuivre, du sucre : le classeur donne des **quantités**
pour les grains, la viande, la laine et les métaux de 1270 à 1870, et rien après 1870 sur ces
matières. Le graphique 1 du catalogue S20 (« prix de très long terme, nominal et réel ») **n'est
donc pas servi par cette source**, sauf pour le pétrole. Un total de blé en boisseaux n'est ni un
prix ni un rendement en euros : le dire à l'écran.

## Taille (C3)

Les 16 colonnes utiles pèsent **95 421 octets** au format servi (JSON compact, `[année, valeur]`,
arrondi à 4 décimales), toutes feuilles ensemble, soit **47 %** du plafond MCP de 200 Ko ; la plus
lourde feuille (A3) fait 56 512 octets. Rien n'est « trop lourd ».

## Raccord avec la Banque mondiale (C4) — seul le pétrole recoupe

Moyennes annuelles du Brent, du WTI et du Dubai de la Banque mondiale, lues au MCP
(`commodities_pink_sheet_series`, mise à jour 2 décembre 2026) et figées dans
`p22-boe-pinksheet.json` (années à douze mois seulement). Même unité ($/baril) : les niveaux se
comparent.

| période commune | contre | années | écart de niveau médian | maximum | corrélation des variations annuelles |
|---|---|---:|---:|---:|---:|
| 1960-2016 | Brent | 57 | 0,52 % | **50,0 % (1970 : 1,8 contre 1,2)** | 0,9953 |
| **1984-2016** | Brent | 33 | **0,23 %** | **2,5 %** (1986) | **0,9996** |

Avant 1984 la Banque d'Angleterre chaîne le prix affiché de l'Arabian Light (sa note), pas le
Brent : l'écart de 1970 est un écart de **cotation**, pas une erreur. Depuis 1984 les deux séries
concordent à 2,5 % au plus. Mesuré et écrit, jamais lissé ni raccordé par nous. Dans le classeur
lui-même, la même série paraît en triple et **diffère d'un centime en 2014** (98,93 dans A1 et A47,
98,95 dans A35) : une seule feuille à lire (A1).

## Verdict

**« servable en fichier figé », pour Daoudi seul, et il ne remplit presque rien.**

1. **Licence** : usage interne non commercial ; pas d'OGL. Rien à republier.
2. **Valeur pour S20** : le pétrole de 1861 à 1959 (la Banque mondiale commence en 1960) est la
   seule case de prix de très long terme qu'il ajoute ; le reste est de la quantité anglaise
   1270-1870, utile pour un graphique « production et consommation sur des décennies » (graphique 5)
   des grains, de la laine et des métaux, mais avec 10 % d'années manquantes sur les grains.
3. **Coût** : pas de job, pas de surveillant, un fichier de 95 Ko à versionner avec son empreinte et
   la phrase de licence. **Aucune décision de dépense.**

Conséquence pour R157 (catalogue S20) : compter cette source pour **une case de prix (pétrole
1861-1959) et quelques cases de quantité 1270-1870**, pas pour le prix des grains ni des métaux.
Ce qu'il faudrait pour ces prix (Jacks, Grilli-Yang) est déjà écarté par R108 (403, DNS).

## Ce que cette Phase 0 ne fait pas

Elle ne sert rien (pas de route, pas d'outil), ne calcule aucun prix réel, et ne lit pas les
feuilles de taux, de monnaie ou de salaires : elles ne portent aucun badge.
