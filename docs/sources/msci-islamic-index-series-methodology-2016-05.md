# MSCI — Islamic Index Series Methodology, MAI 2016

Transcription des écrans dont le **lot 3** (filtre sectoriel charia) a besoin.
**Chaque ligne porte sa page.**

> ## ⚠ CE DOCUMENT A DIX ANS, ET RIEN NE DIT QU'IL EST À JOUR
>
> Il se date lui-même de **mai 2016** (bandeau de chaque page, mention de
> copyright 2015). C'est la version que MSCI sert aujourd'hui à cette URL, ce
> qui n'est **pas** la même chose qu'être la version en vigueur. Avant qu'un
> seuil d'ici n'entre dans du code servi, **il faut confirmer la version
> courante** — un seuil périmé servi sous un nom de méthodologie est exactement
> le genre de chiffre faux que ce dépôt refuse. En l'état, ce document sert de
> **matériau de Phase 0**, pas de source de vérité pour une règle en production.

| | |
|---|---|
| fichier déposé | `docs/sources/msci-islamic-index-series-methodology-2016-05.pdf` (15 pages, 318 423 octets) |
| URL | `https://www.msci.com/eqb/methodology/meth_docs/MSCI_May16_Islamic_Indexes_Methodology.pdf` |
| téléchargé le | 2026-11-09 |
| SHA-256 | `8498ddf40014899711389fdb14505c6d0b7ba38d3916d174afc9c1cea2638b7a` |
| date que le document se donne | **mai 2016** |

**Pourquoi un dépôt** : `msci.com` est joignable depuis le poste, mais le
lecteur web ne décode pas le PDF (flux `FlateDecode`) et il n'est pas joignable
depuis la session cloud de la routine. Texte extrait par `pypdf`, déjà dans le
venv du dépôt — même méthode que pour le barème XTB.

**`spglobal.com` reste en 403**, mesuré une fois de plus ce soir sur
`methodology-sp-shariah-indices-detail.pdf` : la méthodologie S&P / DJIM n'est
donc **toujours pas** dans le dépôt, et c'est la seconde moitié du lot 3. Des
copies de 2014 existent sur des hôtes tiers (`spice-indices.com`,
`sesric.org`) ; elles ne sont **pas** déposées, parce qu'une copie périmée sur
un hôte tiers n'est pas une méthodologie publiée.

## 1. Les deux étages, et l'ordre compte — page 4, §2

« MSCI excludes securities using two types of criteria: business activity and
financial ratios. » Et la règle la plus facile à manquer, même page :
« Securities for which **sufficient financial information is not available** to
determine the business activity information and financial ratios described in
the following sections are **considered non-compliant**. »

**L'absence de donnée vaut donc exclusion, pas abstention** — l'inverse de la
doctrine `null ≠ 0` du dépôt, et il faudra le dire explicitement le jour où ce
filtre est servi : un titre écarté faute d'information n'est pas un titre
mesuré non conforme.

Exception nommée page 4 : les **Islamic Financial Institutions** (définies en
annexe 1) ne passent pas l'écran financier du §2.2, et leurs revenus de services
financiers ne comptent pas comme revenus d'activité prohibée.

## 2. L'écran d'activité — pages 4 et 5, §2.1

Le seuil est **5 % du revenu, CUMULÉ sur toutes les activités prohibées**, et
l'interdiction frappe aussi une société « directly active in » l'activité, quel
que soit le revenu :

> « Sharia investment principles do not allow investment in companies which are
> **directly active in, or derive more than 5% of their revenue (cumulatively)**
> from the following activities ("prohibited activities") »

La formule est en note 2 de la page 4, recopiée telle quelle :

> (Revenue from prohibited activities **including Interest Income**) / (Total
> Income defined as Total Earnings **including Sales and Interest Income**).
> Interest income includes both operating and non-operating income.

**Les DIX catégories** — quatre à la page 4, six à la page 5 — avec le périmètre que le
document leur donne :

| activité | périmètre recopié |
|---|---|
| Alcohol | distillateurs, négociants, producteurs de boissons alcoolisées, bière et malt comprises, **et les exploitants de bars et pubs** |
| Tobacco | fabricants **et détaillants** de cigarettes et autres produits du tabac |
| Pork related products | fabrication **et vente au détail** de produits porcins |
| Conventional Financial Services | banques de détail, prêt aux entreprises, banque d'investissement ; crédit hypothécaire et services liés ; assurance, marchés de capitaux, financement spécialisé ; agences de crédit ; **bourses de valeurs** ; crédit à la consommation, cartes de crédit, crédit-bail, services monétaires liés au voyage, **prêteurs sur gages** ; gestion d'actifs, conservation et services titres à la commission ; fonds communs, fonds fermés, trusts ; courtage et placement de titres ; prêt de titres et conseil ; **courtage d'assurance et de réassurance** |
| Defense / Weapons | matériels, pièces et produits militaires aéronautiques et de défense, **électronique de défense et équipements spatiaux** compris |
| Gambling / Casino | casinos et installations de jeu, **loteries et paris** compris |
| Music | producteurs et distributeurs de musique, **exploitants de radiodiffusion** |
| Hotels | exploitants d'hôtels — **note 3 : hors revenus des hôtels situés en Arabie saoudite** |
| Cinema | production, distribution et projection de films et de séries, **télédiffusion, câble et satellite** compris |
| Adult Entertainment | produits et activités pour adultes |

Deux points que la liste courte « alcool, tabac, porc, jeu, finance » laisse
tomber et qui changent le résultat : **l'hôtellerie et la musique sont dans la
liste**, et les **détaillants** y sont autant que les producteurs.

## 3. L'écran financier — pages 5 et 6, §2.2

**Trois ratios, et DEUX dénominateurs selon la série** (tableau de la page 5) :

| numérateur | dénominateur, *Islamic Index Series* | dénominateur, *Islamic Index M-Series* |
|---|---|---|
| Total Debt | **Total Assets** (note 4 : total du dernier rapport financier public) | **Average Issuer Market Capitalization** |
| somme de la trésorerie et des titres porteurs d'intérêts | Total Assets | Average Issuer Market Capitalization |
| somme des créances clients et de la trésorerie | Total Assets | Average Issuer Market Capitalization |

Note 5, page 5 : la capitalisation moyenne est **la moyenne des capitalisations
de fin de mois des 36 derniers mois** précédant le rééquilibrage, et moins de
36 mois disponibles ⇒ moyenne sur les mois disponibles.

**Et les seuils ne sont pas les mêmes pour entrer que pour rester** — page 6,
c'est l'asymétrie la plus facile à manquer :

| ratio | seuil de MAINTIEN, Series | M-Series | seuil d'ENTRÉE, Series | M-Series |
|---|---:|---:|---:|---:|
| Total Debt | 33,33 % | 33,33 % | **30,00 %** | **30,00 %** |
| trésorerie + titres porteurs d'intérêts | 33,33 % | 33,33 % | **30,00 %** | **30,00 %** |
| créances + trésorerie | 33,33 % | **49,00 %** | **30,00 %** | **46,00 %** |

Le document dit pourquoi : « In order to manage index **turnover** resulting
from financial screening, a lower threshold will be used in determining new
inclusions. » Servir un seul seuil ferait donc **entrer** des titres que MSCI
n'aurait pas fait entrer.

Page 5, dernier paragraphe : la dette et les instruments **conformes à la
charia** sont retirés du total de dette et du numérateur de trésorerie, pour les
pays du CCG hors Arabie saoudite (Bahreïn, Koweït, Oman, Qatar, Émirats),
Bangladesh, Égypte, Indonésie, Malaisie, Pakistan et Turquie — une règle par
PAYS, qui demande une donnée que nous n'avons pas.

## 4. Purification du dividende — pages 6 et 7, §2.3

Facteur d'ajustement, recopié :

> (total earnings − (income from prohibited activities + interest income)) /
> total earnings

« total earnings » = revenus totaux, intérêts compris ; intérêts = opérationnels
**et** non opérationnels. MSCI révise le facteur **une fois par an**, à la revue
semestrielle de mai. Cela concerne un dividende réinvesti, donc
`/portfolio/dividends`, pas le filtre sectoriel.

## 5. Ce que ce document ne donne PAS

- **aucune liste nominative de sociétés** : la méthodologie décrit des écrans,
  et c'est leur application qui produit un indice. Transcrire les écrans ne
  permet donc pas de reproduire l'indice ;
- **aucun code sectoriel** : les périmètres sont en prose (« owners and
  operators of bars and pubs »), pas en GICS ni en SIC. Les traduire en codes
  serait une interprétation, pas une transcription ;
- **rien sur sa propre actualité** : cf. l'avertissement en tête.
