# Positions vendeuses déclarées hors États-Unis — mesures

Mesures du 11/12/2026, au matin. Lectures HTTP réelles, `User-Agent`
générique, aucune clé, aucun compte, aucun contournement.

**Pourquoi ce chantier.** Le lot P7, livré la nuit précédente, sert le volume
short **quotidien** de la FINRA — et sa propre description borne sa couverture :
« US sans séparateur uniquement → 404 `out_of_coverage` ». Le portefeuille, lui,
porte RIO à Londres, AIXA.DE et VOXR à Francfort, NVO au Danemark. **Quatre
lignes sur six sont hors du périmètre de P7.** Les registres européens publient
cette donnée gratuitement.

---

## 1. Le piège central : le fichier dont le NOM promet le quotidien est le seul périmé

La page du registre britannique référence **cinq fichiers de données**. Tous
rendent 200. Un seul est périmé, et c'est celui qu'on choisirait d'instinct :

| Fichier | `Last-Modified` | Octets | État |
| --- | --- | ---: | --- |
| **`short-positions-daily-update.xlsx`** | **11 juillet 2026** | 3 136 350 | **cinq mois de retard** |
| `aggregated-current-net-short-positions.csv` | 10 décembre 2026 | 22 235 | à jour |
| `aggregated-historic-net-short-positions.csv` | 10 décembre 2026 | 789 576 | à jour |
| `aggregated-net-short-positions.xlsx` | 10 décembre 2026 | 436 548 | à jour |
| `uk-reportable-shares-list.csv` | 1er décembre 2026 | 76 728 | à jour |

Le classeur périmé n'est pas cassé : il s'ouvre, il porte **108 851 lignes sur
5 colonnes**, sa feuille s'appelle `Historic Disclosures 10.07.2026`, et ses
données remontent à 2013. Il est simplement **arrêté**.

**C'est le lot P14 une seconde fois, et en pire.** Là-bas, trois identifiants
d'URL répondaient 200 sur trois millésimes dont deux périmés, et rien ne les
distinguait. Ici, la page expose cinq fichiers côte à côte, et **le nom du
mauvais est le seul à promettre de la fraîcheur**. La leçon se durcit :

> Un nom de fichier n'est pas une déclaration de fraîcheur. La fraîcheur se lit
> dans l'en-tête `Last-Modified` et dans la dernière période des données, jamais
> dans l'intitulé de l'URL.

Conséquence d'architecture, identique à P14 : **les URL se découvrent sur la
page du régulateur**, et la date de chaque fichier est servie avec sa donnée.

---

## 2. Royaume-Uni (FCA) — agrégé, par ISIN

`aggregated-current-net-short-positions.csv`, lu et analysé :

| | mesure |
| --- | ---: |
| sociétés | **431** |
| ISIN distincts | **431** (aucun doublon : la clé est propre) |
| dates de position | du **2021-04-26** au **2026-12-09** |
| dates distinctes | 76 |
| position agrégée | min 0,20 % · médiane **1,33 %** · max **21,53 %** |
| sociétés sous 0,5 % | **104 sur 431** |

`aggregated-historic-net-short-positions.csv` : **12 877 lignes**, positions du
2021-03-30 au 2026-12-08, soit **68 mois** de profondeur, avec la date à
laquelle chaque position est devenue historique.

### Deux pièges mesurés

**« Courant » ne veut pas dire « récent ».** Les 431 lignes du fichier courant
portent des dates qui remontent à **avril 2021** : une position reste
« courante » tant qu'elle n'a pas changé. Afficher ce fichier comme « les
positions du jour » serait faux pour une bonne partie des lignes. La date de
position doit être servie à côté de chaque chiffre, et c'est elle qui compte.

**L'agrégat n'est PAS la somme des positions publiées.** Le seuil de
publication individuelle est de 0,5 %, et **104 sociétés sur 431 affichent un
agrégat INFÉRIEUR à 0,5 %** : leur total vient de positions dont aucune n'est
publiable seule. Additionner les lignes nominatives pour reconstituer l'agrégat
donnerait un chiffre trop bas. **Troisième occurrence de la non-additivité**
après les thèmes d'incertitude du lot P19 et les notes du Pink Sheet.

### Ligne du portefeuille

**RIO (`GB0007188757`) : 0,40 % d'agrégat au 03/12/2026.** Le terminal ne sait
pas le montrer aujourd'hui.

AIXTRON et Novo Nordisk sont **absents** du registre britannique : il ne couvre
que les titres soumis à déclaration au Royaume-Uni. Borne honnête, à servir.

---

## 3. Allemagne (Bundesanzeiger) — nominatif, et ce n'est pas la même donnée

Export CSV, **40 989 octets**, obtenu avec le cookie de session de la page
publique (aucun compte, aucun contournement) :

| | mesure |
| --- | ---: |
| lignes | **470** |
| émetteurs (ISIN distincts) | **275** |
| détenteurs nommés | **141** |
| dates | du **2012-10-26** au **2026-12-09**, 268 distinctes |
| position | min 0,50 % · médiane 0,71 % · max 6,29 % |

**Une hypothèse corrigée en la vérifiant.** La page offre deux liens d'export,
`top~csv` et `bottom~csv`, et j'ai d'abord supposé qu'ils rendaient le courant
et l'historique. **Ils rendent le MÊME fichier** : 470 lignes et 40 989 octets
des deux côtés, à l'octet près. Il n'y a qu'un jeu.

### Le piège allemand : des positions zombies

**Vingt lignes sont antérieures à 2015**, sur des émetteurs qui n'existent plus
sous cette forme : SolarWorld (insolvable depuis 2017-2018), DAISY GROUP PLC,
Liberty Global. Ces positions n'ont jamais été formellement closes et restent
dans l'export « courant ».

C'est le même défaut qu'au Royaume-Uni, en plus marqué : **le registre liste les
positions non retirées, pas les positions vivantes.** Une ligne de 2014 affichée
sans sa date se lirait comme une position d'aujourd'hui.

### Le séparateur décimal

Les valeurs sont écrites **à la virgule** : `"0,50"`. `float("0,50")` **lève**.
Même famille de piège que les neuf unités du Pink Sheet : la forme du nombre
fait partie de la donnée.

### Lignes du portefeuille

**AIXTRON (`DE000A0WMPJ6`) porte QUATRE lignes, et seules trois sont vivantes :**

| Détenteur | Position | Date |
| --- | ---: | --- |
| Wellington Management International | 0,50 % | 2026-12-03 |
| Adage Capital Management, LP | 0,63 % | 2026-12-02 |
| Summit Partners Public Asset Management | 0,57 % | 2026-11-25 |
| ~~Pennant Windward Master Fund, LP~~ | ~~1,55 %~~ | **2012-10-29 — zombie** |

**Et les trois vivantes ne s'additionnent pas en « 1,70 % du capital vendu à
découvert »** : les positions sous 0,5 % ne sont jamais publiées, donc la somme
des lignes nominatives est un plancher, pas un total. Le registre allemand ne
publie aucun agrégat — contrairement au britannique.

VOXR est **absente** du registre, sous son ISIN allemand comme sous son ADR.

---

## 4. Ce qui est servi par qui, et ce qu'il ne faut jamais mélanger

**Trois sources, trois natures.** C'est la doctrine des cinq vocabulaires de
P7, appliquée telle quelle :

| Source | Nature | Granularité | Fréquence |
| --- | --- | --- | --- |
| FINRA Reg SHO (**livré**, P7) | **volume** short échangé dans la séance | par titre et par séance | quotidienne, le jour même |
| FCA | **position** nette agrégée | par émetteur | à chaque changement |
| Bundesanzeiger | **position** nette **nominative** | par couple détenteur-émetteur | à chaque changement |

Un volume n'est pas une position. Un agrégat n'est pas une somme de lignes
nominatives. Et aucune des trois ne dit le sens d'un pari : un teneur de marché
déclare du short en tenant son carnet.

---

## 5. Ce qui n'a pas été mesuré

- **SFC de Hong Kong** : la page répond 200 avec 551 861 octets, le fichier de
  données n'a pas été localisé.
- **JPX** : la page répond 200 avec 28 864 octets, idem.
- **AMF France** : le point d'accès essayé rend **404** ; un autre reste à
  trouver.
- **ESMA** : le registre central répond 200 ; son rapport à ces registres
  nationaux n'a pas été établi.
- **TRACE de la FINRA** (obligations) : la page du catalogue rend **404**.
