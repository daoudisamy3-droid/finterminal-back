# D206 — la moyenne des autres dirigeants comptée comme un second directeur général

Sonde : `python -m scripts.measure_dirigeant_repete --fetch dev|neuf` (lit la
SEC, fige le brut), puis sans option (relit les gels).

## 1. Ce qui est relevé

`ticker_governance("ENTX")`, relu au MCP le 2026-12-15 à 12:40 UTC : en 2024 et
2025, `peo_total_comp: null`, `several_peos`, et trois `peos` pour une seule
directrice générale. Exercice 2025 :

| membre balisé | total | versé |
|---|---|---|
| aucun | 1 482 000 | 1 351 000 |
| `PrincipalExecutiveOfficerMember` | 1 482 000 | 1 351 000 |
| `NonPrincipalExecutiveOfficerAndNonExecutiveOfficerMember` | 518 000 | 437 000 |

La troisième ligne vaut `neo_avg_total_comp` et `neo_avg_actually_paid_comp` du
même exercice : c'est la moyenne des autres dirigeants, balisée avec le concept
du directeur général.

## 2. Panel, fixé avant lecture

Les `DEF 14A` de l'index trimestriel de la SEC, triés par numéro de dépôt, une
société comptée une fois, répartis régulièrement sur tout l'index :

- **dev** : 300 dépôts du deuxième trimestre 2026, plus `ENTX` et `PODD`, témoins ;
- **neuf** : 300 dépôts du troisième trimestre 2026 et du quatrième, jamais lus
  par la règle, ouverts une seule fois, quand elle ne bouge plus.

Seule l'instance XBRL est lue (`*_htm.xml`). Un dépôt sans instance est compté.

## 3. Règle candidate R, écrite avant lecture

Par exercice, parmi les personnes non nulles, et seulement s'il y en a plusieurs :

1. **la répétition** : le fait SANS membre est retiré quand un membre porte les
   mêmes montants au dollar près sur chaque colonne que le fait sans membre
   remplit. Deux membres NOMMÉS aux montants identiques restent deux : des
   codirecteurs payés pareil existent ;
2. **la moyenne** : un membre est retiré quand ses montants valent au dollar près
   la moyenne publiée des autres dirigeants du même exercice, sur les DEUX
   colonnes, et qu'il reste au moins une personne après lui. Une seule colonne
   égale ne suffit pas.

Le reste de D171 est inchangé. Le nom du membre n'est jamais lu pour décider.

## 4. Critères

- **C0** (contrôle) : le code d'aujourd'hui rejoué sur l'instance rend sur `ENTX`
  les trois `peos` ci-dessus, et sur `PODD` 2025 `several_peos` à deux personnes.
- **C1** (gain) : `ENTX` rend 1 149 000 puis 1 482 000, sans raison d'absence.
- **C2** (pas de régression) : aucun exercice où un montant est servi aujourd'hui
  ne change.
- **C3** (justesse) : chaque exercice modifié est relu. Retirer une personne qui
  a réellement dirigé, une seule fois, refuse la règle (ou la partie en cause).
- **C4** : tout exercice encore en `several_peos` dont deux lignes portent les
  mêmes montants, ou une seule colonne égale à la moyenne, est listé et nommé.

### Amendement écrit après le panel dev, avant d'ouvrir le panel neuf

1. **La répétition joue dans les deux sens** : le fait sans membre et un membre
   sont la même personne quand ils sont égaux sur toutes les colonnes qu'ils
   remplissent TOUS LES DEUX (une au moins) ; leurs colonnes se complètent.
   `GME` ne balise sans membre que le total, `Manhattan Bridge` ne balise sous
   `ecd:PeoMember` que le versé.
2. **La moyenne peut être la ligne sans membre** : `ZBRA` balise ainsi celle des
   autres dirigeants, sur cinq exercices. Elle n'est retirée que s'il reste une
   personne qui, elle, ne vaut pas la moyenne.
3. Deux membres balisés restent deux, même quand l'un est le générique
   `ecd:PeoMember` (`ENOV`) : rien dans les montants ne distingue ce cas de deux
   codirecteurs payés pareil (`RILY`, Riley et Kelleher).

C2 et C3 se jugent aussi sur le panel neuf, sans retouche. Si une partie de R n'y
trouve aucun cas, c'est dit : elle n'y est pas prouvée, seulement sans dégât.

## 5. Résultat (lecture du 2026-12-15)

| | dev | neuf |
|---|---|---|
| dépôts lus | 302 | 300 |
| sans instance XBRL / sans ce tableau | 27 / 57 | 126 / 54 |
| avec montants, exercices | 218, 921 | 120, 452 |
| exercices à plusieurs lignes non nulles | 142 | 75 |
| **exercices corrigés (sociétés)** | **25 (10)** | **7 (5, dont `ENTX` déjà vue)** |
| C2, montants déjà servis qui changent | 0 | 0 |

- **C0, C1 tenus** : `ENTX` rend 1 149 000 puis 1 482 000 ; `PODD` 2025 garde
  ses deux dirigeants.
- **C3 tenu** : les 32 exercices (30 distincts, `ENTX` étant dans les deux panels) relus un par un, aucune personne réelle perdue.
  Dev : `ENTX`, HBT, Myriad, OneSpan, `ZBRA`, `GME`, OptimizeRx, NRC Health,
  Manhattan Bridge, ChargePoint. Neuf : `NKE` 2026 (36 340 876 $), `YEXT`,
  `LW`, Beyond Air.
- **C4** : restent deux lignes égales chez `RILY`, `IREN` et `TEAM`, qui ont
  vraiment deux codirecteurs payés au même dollar : la règle 3 est juste. Chez
  Enovis (`ecd:PeoMember` et `Peo2Member`) et Beyond Air 2026 (`PeoS.Lisi` et
  `StevenALisi`), c'est une seule personne balisée deux fois : **non corrigé**,
  les montants seuls ne les distinguent pas des codirecteurs.

**Ce que le panel neuf ne prouve pas** : il ne porte la moyenne (règle 2) que
chez `ENTX`, déjà vue. Elle y est sans dégât, pas confirmée sur une société neuve.

## 6. Troisième forme, ajoutée APRÈS l'ouverture des deux panels

`MA`, vue en relisant le gel de D171 : de 2021 à 2024 le total est balisé sous
Miebach et le versé sans membre. Aucune colonne commune, donc rien à comparer :
deux « dirigeants » à un montant chacun étaient servis. Le fait sans membre
complète la personne quand elle est la SEULE nommée et que ce montant n'est pas
la moyenne des autres. Recoupé au tableau de paie du payload MCP : 25 746 498 $
en 2023 et 30 099 482 $ en 2024, Miebach seul directeur général. Ni dev ni neuf
n'ont ce cas : la règle repose sur **une seule société**, et n'y change rien.
