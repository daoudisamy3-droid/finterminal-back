# Phase 0 du lot 8c — le coût complet d'un ordre, et le barème publié CONTREDIT ce que le compte a payé

`CLAUDE.md` n'est pas versionné : **ce fichier est l'exemplaire de référence des
mesures** du lot 8c. Trace brute et rejouable :
`docs/phase0/cout-complet-ordre-mesure.md`, par
`python -m scripts.measure_cout_complet_ordre` — **ni réseau ni base**, la sonde
lit l'instantané des 19 ordres réels déjà versionné au lot 8a. Mesures du
**2026-11-09 à 22:30 UTC**.

Source des taux : `docs/sources/xtb-table-frais-commissions-2026-05-29.md`, qui
transcrit avec ses pages le PDF déposé dans le même dossier.

## 0. Comment le blocage a été levé — et ce n'était pas le réseau

Le lot était `BLOQUÉ` depuis le 2026-11-09 à 04:10 UTC : `www.xtb.com` sort en
`CONNECT 403` depuis la session cloud, et **aussi depuis le poste**. Le barème
courant a bien été trouvé en ligne, sur le CDN de XTB, mais le lecteur web a
répondu « je ne peux pas lire cette section, le texte est dans des flux
compressés (`FlateDecode`) » et n'a rendu que les métadonnées.

Ce qui a débloqué n'est pas un contournement : **le PDF était déjà téléchargé sur
le disque**, et `pypdf` est installé dans le venv du dépôt. Douze pages lisibles
en une commande. La leçon est étroite mais réutilisable : **un lecteur web qui
refuse un PDF ne dit rien de la lisibilité du FICHIER** — le fichier est là, et
le dépôt a déjà la bibliothèque pour l'ouvrir.

L'option (a) de la file (autoriser `www.xtb.com` dans l'environnement de la
routine) reste donc **inutile**, et l'option (b) est faite : le document est
déposé, daté, avec son empreinte.

## 1. Le palier qui s'applique à ce compte est 0 %, PAS 0,20 %

C'est le premier résultat, et il renverse ce que tout résumé du barème annonce
en premier. Le barème a deux paliers (page 4) : **0 %, minimum 0 EUR** jusqu'à
100 000 EUR de chiffre d'affaires par **mois calendaire**, puis **0,2 %, minimum
10 EUR** au-delà.

| mois | chiffre d'affaires | part du seuil |
|---|---:|---:|
| 2026-03 | 289,51 EUR | 0,289 % |
| 2026-04 | 41,57 EUR | 0,042 % |
| 2026-05 | 25,61 EUR | 0,026 % |
| 2026-06 | 17,36 EUR | 0,017 % |
| 2026-08 | 102,90 EUR | 0,103 % |
| 2026-09 | 91,44 EUR | 0,091 % |

**Zéro mois au-dessus du seuil**, le plus chargé atteignant **0,29 %** de
100 000 EUR. Le palier à 0,20 % est donc hors d'atteinte de ce compte par trois
ordres de grandeur, et **la commission que le barème prévoit sur chaque ordre du
compte est nulle.**

Le seuil se compte **par mois calendaire**, pas sur la vie du compte : un test le
verrouille sur deux ordres de 60 000 EUR, qui franchissent le seuil dans le même
mois et ne le franchissent pas à cheval sur deux mois.

## 2. ET C'EST LÀ QUE ÇA SE CONTREDIT : le barème dit 0 €, le compte a payé 1 €

| | |
|---|---:|
| ordres | **19** |
| d'accord avec le barème (frais nul) | **5** |
| **en désaccord** | **14** |
| total du désaccord | **13,99 EUR** |
| valeurs du désaccord | 0,99, 1,00 et 1,01 EUR |

Le lot 8a avait mesuré « un euro fixe, inexpliqué par la table, et cinq ordres à
frais nul que la table n'explique pas non plus ». Le barème publié tranche la
seconde moitié et **aggrave la première** : les cinq ordres gratuits sont
exactement ce que le barème prévoit, et les quatorze autres n'ont **aucune ligne
dans le document** — il n'existe nulle part, dans ces douze pages, de frais fixe
par ordre sur les actions et ETF des marchés organisés. La seule grille à montant
fixe du barème (page 3) porte sur **ITA40**, un CFD indiciel.

**L'explication facile — « le barème est plus récent que les ordres » — est
fausse, et c'est mesuré.** Le document vaut à compter du **29/05/2026** ; cinq
des quatorze désaccords portent sur des ordres **postérieurs** à cette date
(ordres 16, 21, 22, 30, 31, du 2026-08-05 au 2026-09-09). Un barème périmé
n'explique donc pas le désaccord. C'est le seul contrôle qui distingue « barème
périmé » de « ligne absente du barème », et il est dans la sonde.

**Ce que ça change pour la fiche d'ordre : rien, et c'est le résultat.** Le frais
servi par le lot 8b-1 est la **médiane observée de 0,9971 €**, mesurée sur
l'historique réel — pas un taux de barème. Cette Phase 0 confirme qu'il faut
qu'il en reste ainsi : le barème servirait **0 €** sur un compte qui paie 1 €,
c'est-à-dire exactement le faux vert que le dépôt proscrit. **On sert ce qui a
été payé, et on nomme ce que le barème prévoit à côté.**

**Ce qui reste à Daoudi, et à lui seul** (ticket d'arbitrage) : demander à XTB,
ou lire l'intitulé exact de la ligne sur son relevé, ce qu'est cet euro. Trois
pistes plausibles qu'**aucune donnée en notre possession ne départage** —
une ligne de barème propre à son contrat ou à son pays de résidence, un frais
d'une autre table du courtier (le barème renvoie page 9 à « d'autres tableaux de
conditions »), ou une tarification antérieure maintenue. **La sonde ne tranche
pas et n'écrit aucune des trois dans le code.**

## 3. La jambe de conversion : le taux est publié, mais pas l'occasion de l'appliquer

Le barème donne enfin le chiffre que le lot 8a avait classé **illisible** :
**0,5 %** de majoration sur le taux de change, prélevée **au moment de
l'exécution** (page 4, note 2), et **0,8 %** le week-end et les jours fériés
(page 3, note 5). La page 10 le confirme par un second chemin : la valeur
nominale d'un achat est convertie à `ask + mid × mark-up`, celle d'une vente à
`bid − mid × mark-up`.

**Ce que ça déplace, et c'est considérable** — le montant d'équilibre du blocage
« frais > 1 % » :

| | montant d'équilibre |
|---|---:|
| frais d'ordre seul (lot 8b-1) | **99,71 EUR** |
| frais d'ordre + conversion en semaine | **199,41 EUR** |
| frais d'ordre + conversion de week-end | **498,53 EUR** |

L'arithmétique est le piège, et un test la verrouille : une majoration
**proportionnelle** ne s'ajoute pas au frais, elle **mange la limite**. Il reste
0,5 % pour absorber un euro fixe, pas 1 % — donc le seuil **double**, et il
quintuple le week-end. Écrire `frais / 1 %` servirait un montant d'équilibre deux
fois trop petit, c'est-à-dire un ordre annoncé sous la limite alors qu'il la
franchit. Le plus gros ordre jamais passé sur ce compte vaut **86,79 EUR** : il
est sous l'équilibre dans les trois colonnes.

**Mais la donnée ne dit PAS si un ordre donné a été converti.** Les deux
hypothèses sont calculées, et aucune n'est départageable depuis `transactions` :

- compte en euros, donc les 15 ordres en dollars convertissent → **2,51 EUR** de
  change, coût complet **16,49 EUR** ;
- compte portant déjà la devise de cotation → **0 EUR** de change.

Le lot 8a avait déjà buté là-dessus : les jambes de trésorerie se lisent à −68 %
et −45 %, et trois versements réels sont en dollars — donc le compte a
vraisemblablement porté du dollar à un moment, sans qu'une date soit lisible.
**Conséquence pour le lot : la devise du compte est une donnée DÉCLARÉE,
exactement comme la place l'est devenue au lot 8b-2.** Non déclarée ⇒ la jambe
de change est `null` avec sa raison, jamais zéro et jamais supposée.

**Et les 0,5 % restent une BORNE BASSE.** La majoration s'ajoute à un écart
`bid`/`ask` que le barème ne publie nulle part. Donc la règle du lot 8b-1 ne
bouge pas : **`limit_exceeded` vaut `true` ou `null`, jamais `false`** — on peut
affirmer qu'un ordre dépasse 1 %, on ne peut pas affirmer qu'il ne le dépasse
pas.

## 4. Les taxes locales : deux places muettes, et trois taux qui dépendent d'une LISTE

Page 5, pour les cinq places du périmètre du lot 8b-2 :

| place | taux à l'achat | sur l'ordre médian (21,54 EUR) |
|---|---|---:|
| XETR | **aucune ligne au barème** | — |
| XNYS | 0 % (« Sec Fee », à la vente) | 0,0000 EUR |
| XNAS | 0 % | 0,0000 EUR |
| XLON | **0,50 %** (SDRT ; 1 % si le siège est en Irlande) | 0,1077 EUR |
| XTSE | **aucune ligne au barème** | — |

**« Aucune ligne » n'est pas « taxe nulle mesurée »**, et les deux sortent
différemment : `null` avec sa raison pour la première, `0` pour la seconde. Les
confondre reviendrait à affirmer qu'il n'y a pas de taxe en Allemagne parce que
le barème de notre courtier n'en mentionne pas.

**Trois des taux publiés sont inapplicables depuis nos données**, et c'est la
limite la plus dure du lot : la TTF française (0,4 %), la TTF espagnole (0,2 %)
et la TTF italienne (0,1 %) ne s'appliquent qu'aux sociétés d'une capitalisation
supérieure à un milliard d'euros — cinq cents millions pour l'Italie — **et le
barème renvoie à une liste nominative publiée par l'administration**
(`bofip.impots.gouv.fr` pour la France). Appliquer le taux depuis notre propre
capitalisation serait remplacer une liste officielle par une estimation, sur un
chiffre qui change le coût d'un ordre de 40 points de base. Donc : `null` avec sa
raison, et la liste reste un chantier de source à part entière.

Second piège de la même page, qui vaut au-delà de ces trois taux : l'assiette est
l'**acquisition NETTE** — le solde des achats et des ventes du jour sur le même
titre, pas l'ordre pris seul. Une fiche d'ordre qui regarde un ordre isolé ne
peut donc pas calculer cette assiette, même en connaissant le taux.

## 5. Ce que le lot 8c peut servir, et son découpage

Servable, depuis des grandeurs publiées et des entrées déclarées :

- **la commission du barème**, par palier, avec le chiffre d'affaires du mois
  calendaire lu dans `transactions` — donc `0 %` pour ce compte, servi **à côté**
  du frais observé et jamais à sa place ;
- **la jambe de conversion**, 0,5 % en semaine et 0,8 % le week-end, sur une
  devise de compte **déclarée** ;
- **le montant d'équilibre corrigé** (199,41 EUR en semaine), qui est le chiffre
  réellement utile à l'appelant ;
- **la taxe locale**, pour une place déclarée dont le barème porte une ligne, et
  `null` nommé partout ailleurs.

Non servable, et les raisons sont nommées plutôt que contournées : l'euro
inexpliqué (§2), l'écart `bid`/`ask` de change (§3), les trois TTF à liste
officielle et l'assiette nette (§4).

- **8c-1** — **LIVRÉ dans la même PR que cette Phase 0.**
  `GET /portfolio/order-ticket` et l'outil `portfolio_order_ticket` servent
  `published_schedule` (`shape_version` 4, 90 outils inchangés) : commission du
  barème par palier de chiffre d'affaires du mois calendaire, conversion au taux
  publié sur deux devises **déclarées**, taxe locale par place **déclarée**, et
  les deux montants d'équilibre côte à côte. `complete_cost_lower_bound_eur`
  comprend désormais le barème, et `limit_exceeded` garde son asymétrie —
  `limit_verdict_reason` devient `complete_cost_is_a_lower_bound`, qui dit la
  vérité là où `complete_cost_unknown` prétendait ne rien savoir. Les taux
  vivent dans `app/services/fee_schedule.py`, **et la sonde les importe** :
  c'est la leçon du lot 9, où deux copies d'une même règle ont divergé sans
  qu'aucun test ne casse.
- **8c-2** — l'euro inexpliqué. **Bloqué sur un arbitrage de Daoudi**, pas sur un
  document : seul son relevé ou XTB peut dire ce qu'est cette ligne.

## 6. Mesuré en passant, et hors du coût d'un ordre

Trois lignes du barème qui ne concernent pas un ordre mais qu'une session future
chercherait, et qui sont donc nommées ici une fois pour toutes :

- **frais de garde** : 0,02 % par an, par mois calendaire, sur la seule fraction
  de la valeur quotidienne moyenne du portefeuille **au-dessus de 250 000 EUR**
  (page 6). Hors de portée de ce portefeuille, et ce n'est pas un coût d'ordre.
- **inactivité** : jusqu'à 10 EUR par mois, aux **deux** conditions cumulatives
  d'aucune ouverture ni clôture de position sur 365 jours **et** aucun dépôt sur
  90 jours, et aucun frais tant qu'une position est ouverte (pages 2 et 3).
- **retenue à la source sur dividendes** : compte omnibus, donc « le taux le plus
  élevé prévu par la réglementation locale », **30 % pour les actions cotées aux
  États-Unis** (page 6). Cela concerne `/portfolio/dividends`, pas la fiche
  d'ordre — et c'est un chiffre à ne pas réinventer le jour où ce chantier
  s'ouvrira.
