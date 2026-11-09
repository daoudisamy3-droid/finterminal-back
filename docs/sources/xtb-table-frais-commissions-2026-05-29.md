# XTB — Table des frais et commissions, en date du 29/05/2026

Transcription des passages dont le lot 8c (coût complet d'un ordre) a besoin.
**Chaque ligne porte sa page.** Le reste du document n'est pas transcrit.

| | |
|---|---|
| fichier déposé | `docs/sources/xtb-table-frais-commissions-2026-05-29.pdf` (12 pages, 394 978 octets) |
| URL | `https://xas-new-cdn.xtb.com/file/0104/60/2a4931c7-355c-4877-a2c0-f559e3c02472/table-des-frais-et-commissions-052026.pdf` |
| téléchargé le | 2026-11-09 |
| SHA-256 | `4fa748c4f840061791a1b6611713967fabbb08abdfb83b09e7891cf9b4289e4c` |
| date que le document se donne | **29/05/2026** (page 1, « En date du 29/05/2026 ») |
| date du FICHIER | 2026-05-15 (métadonnée `/CreationDate`) |

**Les deux dates diffèrent de quatorze jours, et c'est la première du document
qui fait foi** — le fichier a été produit avant sa date d'entrée en vigueur. Une
relecture future qui daterait le barème par son fichier le vieillirait de deux
semaines.

**Pourquoi un dépôt et pas une lecture en ligne** : `www.xtb.com` sort en
`CONNECT 403` depuis l'environnement de la routine (mesuré le 2026-11-09 à
04:10 UTC) et le lecteur web ne décode pas ce PDF (flux `FlateDecode`). Le texte
a été extrait par `pypdf`, déjà présent dans le venv du dépôt.

## 1. Commission d'ordre sur les instruments des marchés organisés — page 4

Titre de la section : « 2. Instruments des marchés organisés (OMI) » ;
« Commissions pour les transactions sur les instruments des marchés organisés
(Actions, ETF) ».

| palier | commission |
|---|---|
| « Tarif valable jusqu'à atteindre un chiffre d'affaires de 100 000 EUR dans un délai d'un mois calendaire sur tous les comptes enregistrés » | **« 0%, minimum 0 EUR »** |
| « Tarif valable pour toute transaction après dépassement de 100 000 EUR de turnover cumulé pour tous les comptes enregistrés au cours d'un mois calendaire » | **« 0.2%, minimum 10 EUR »** |

Note 5 de la même page : « La commission minimale pour les transactions sur OMI
n'est pas facturée pour le PEA ».

Note 1 : pour un instrument coté hors euro, « la valeur nominale de la
transaction sera convertie en euros au taux de change XTB afin de calculer la
commission en euros ».

Note 3 (exemple du document) : un client dont les quatre premières transactions
du mois cumulent 95 000 EUR et dont la cinquième vaut 7 500 EUR paie « le montant
minimum de 10 EUR ([2 500 EUR x 0,2%] < 10 EUR) » — donc **le palier mord sur la
seule fraction du chiffre d'affaires qui dépasse les 100 000 EUR**, et le
minimum de 10 EUR s'applique à cette fraction.

## 2. Frais de conversion de devises — page 4

Même tableau, colonne de droite : « Frais de conversion de devises » →
**« 0,5% »**.

Note 2, recopiée : « Toutes les conversions de devises liées aux transactions et
aux opérations sur titres sur les OMI sont soumises à une **majoration de 0,5 %
en plus du taux de change** tel que défini dans les conditions générales. Elle
est prélevée sur le compte du client **au moment de l'exécution de la
transaction** ou à la date de règlement de l'opération sur titres. »

Les quatre formules de l'exemple du document, recopiées telles quelles :

| ordre | instrument coté en | compte en | taux appliqué |
|---|---|---|---|
| achat | EUR | USD | `ask EUR/USD + 0.5%*mid` |
| vente | EUR | USD | `bid EUR/USD - 0.5%*mid` |
| achat | USD | EUR | `bid EUR/USD - 0.5%*mid` |
| vente | USD | EUR | `ask EUR/USD + 0.5%*mid` |

**La majoration porte sur le `mid`, et elle s'ajoute à un écart `bid`/`ask` que
le document ne chiffre pas.** Les 0,5 % sont donc une **borne basse** du coût de
change : l'écart de change de XTB s'y ajoute et n'est publié nulle part dans ce
barème.

Page 10 (« 8. Tableau des Taux de change de XTB »), ligne « Valeur nominale
d'achat/vente », colonne « Instruments des marchés organisés » : « Ask rate pour
les ordres d'achat, Bid rate pour les ordres de vente », les notes 6 et 7
renvoyant à « bid − mid × mark-up » et « ask + mid × mark-up », et la note 8
précisant que « le montant de la majoration a été précisé à la section 2 ».
C'est la même majoration de 0,5 %, lue par un second chemin du document.

Page 11 : « En dehors des heures de négociation des instruments de change
utilisés pour la conversion des devises, des frais de conversion plus élevés
s'appliquent les week-ends et les jours fériés, comme indiqué dans la section 1.
Générale. » La section 1 (page 3, note 5) donne **0,5 % en semaine et 0,8 % du
montant transféré** « pendant le week-end (du vendredi 22h00 au dimanche 23h00)
et les jours fériés ».

## 3. Frais et taxes imposés par les autorités locales — page 5

| marché | prélèvement | taux recopié |
|---|---|---|
| France | Taxe sur les Transactions Financières | « 0,4% de la valeur des actions acquises » |
| Espagne | TTF espagnole | « 0,2% de la valeur des actions acquises » |
| États-Unis | SEC Fee | « 0% de la valeur des titres vendus » |
| Grande-Bretagne | Stamp Duty Reserve Tax, émetteur ayant son siège en Irlande | « 1% de la valeur de la transaction d'achat » |
| Grande-Bretagne | SDRT, siège hors Irlande | « 0,5% de la valeur de la transaction d'achat » |
| Grande-Bretagne | PTM Levy | « 1.5 GBP par transaction si la contrepartie totale de la transaction concernée est supérieure à 10 000 £ » |
| Italie | TTF italienne | « 0,1% de la valeur des actions acquises » |

**Deux de ces taux sont conditionnés à la taille de l'émetteur, et la condition
n'est pas un nombre que nous ayons** :

- France, note 2 : « La TTF s'applique à l'acquisition nette d'actions de
  sociétés dont la **capitalisation boursière dépasse 1 milliard d'euros**. La
  liste des sociétés cotées concernées peut être consultée ici », vers
  `bofip.impots.gouv.fr`.
- Italie, note 5 : « L'impôt ne s'applique pas à l'acquisition nette d'actions
  de sociétés dont la **capitalisation est inférieure à 500 millions d'euros**. »
- Espagne, note 3 : même seuil d'un milliard, avec une liste publiée par
  l'administration espagnole.

Les trois reposent sur une **liste nominative publiée par l'administration**, pas
sur une capitalisation calculée. Appliquer le taux depuis notre propre
capitalisation serait remplacer une liste officielle par une estimation.

Le mot « **nette** » (« acquisition nette ») est le second piège : l'assiette est
le solde des achats et des ventes du jour sur le même titre, pas l'ordre pris
seul.

## 4. Autres frais — page 6

| ligne | taux recopié |
|---|---|
| Frais de garde | « 0,02% par an, par mois calendaire pour tout excédent de la valeur quotidienne moyenne du portefeuille supérieur à **250 000 EUR** » |
| Transfert OMI sortant | « Titres cotés en Espagne : 0,10 % de la valeur du titre par ISIN (minimum 100 EUR) ; Autres marchés : 25 EUR par ISIN » |
| Sortie OMI d'un PEA | « 15 EUR par ISIN (plafond de 150 EUR de frais au total) » |

Retenue à la source (même page) : les actions sont sur un compte omnibus, le
dépositaire ne connaît pas la résidence fiscale du porteur, donc « le
contribuable est tenu d'appliquer le taux de retenue à la source le plus élevé
prévu par la réglementation locale (par exemple **30 %** pour les actions cotées
aux États-Unis, 35 % pour la République tchèque, 35 % pour le Portugal) ». Cela
concerne les dividendes, pas le coût d'un ordre.

## 5. Tenue de compte et inactivité — pages 2 et 3

« Frais de tenue de compte par mois : **Gratuit ou jusqu'à 10 EUR** », et la
note 1 donne les deux conditions **cumulatives** : « au cours des 365 derniers
jours, il n'y a eu ni ouverture, ni clôture de position sur le compte du
Client **et** aucun dépôt n'a été effectué dans les 90 derniers jours ». Même
note : « Si un client a une position ouverte sur un compte, aucun frais n'est
facturé », et aucun frais de tenue sur un PEA.

## 6. Ce que ce barème ne dit PAS

- **aucun frais fixe par ordre** : il n'existe dans ce document aucune ligne
  « 1 EUR par transaction » pour les actions et ETF des marchés organisés. La
  seule grille à montant fixe est celle de la page 3, et elle porte sur la
  commission de chiffre d'affaires de l'instrument **ITA40**, un CFD indiciel ;
- **aucun écart de change chiffré** : la majoration de 0,5 % s'ajoute à un
  `bid`/`ask` que le barème ne publie pas ;
- **aucune version antérieure** : ce document est daté du 29/05/2026 et ne dit
  rien de ce qui s'appliquait avant. Les ordres du compte réel sont de
  mars 2026, donc **antérieurs à ce barème** — cf.
  `docs/phase0/cout-complet-ordre.md` §2.
