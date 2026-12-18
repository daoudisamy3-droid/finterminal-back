# D219 : des lignes d'ajustement servies comme des patrons (SoundHound)

Protocole, règle et critères écrits le 2026-12-18, **avant** de lire la population.
Sonde : `python -m scripts.measure_ajustements_peo --fetch` (lit la SEC, fige le brut), puis sans option.

## 1. Ce qui est relevé

`ticker_governance("SOUN")`, relu au MCP le 2026-12-18 : de 2022 à 2025, `peo_total_comp: null`, `several_peos`, quatre à
six « dirigeants » par exercice. Un seul existe, Mohajer, balisé sans membre. Les autres sont les lignes du tableau qui
mène de la paie publiée à la paie « versée », balisées `ecd:PeoTotalCompAmt` sur l'axe du dirigeant. Exercice 2025 :

| ligne | montant |
|---|---|
| total publié (sans membre) | 9 326 833 |
| valeur des actions à l'attribution, à déduire | -8 780 500 |
| valeur de fin d'année des actions attribuées | 8 909 657 |
| variation des actions non acquises | -13 758 007 |
| actions attribuées et acquises dans l'année | 1 376 764 |
| actions antérieures acquises dans l'année | -10 624 800 |
| **somme, et versé publié (sans membre)** | **-13 550 053** |

Le gel de développement de D206 (302 dépôts) n'a aucun cas : c'est rare, un panel tiré au sort ne suffit pas.

## 2. Population

Toutes les sociétés des cadres `ecd` de la SEC (exercices 2021 à 2026), leur dépôt le plus récent, l'instance XBRL seule.
Coupée en deux **avant lecture** : CIK pair = développement ; CIK impair = neuf, gelé en même temps, ouvert une seule fois
quand la règle ne bouge plus. `SOUN` (CIK 1840856) est pair.

Est « suspect » un exercice à plusieurs lignes non nulles dont l'une ne remplit qu'une des deux colonnes, porte un total
négatif, ou un nom de membre qui parle d'attribution, de valeur, d'ajustement ; ou un montant balisé sur un autre axe en
plus. Chacun est listé et relu.

## 3. Règle candidate

Par exercice, une ligne est COMPLÈTE quand elle porte le total et le versé. Si, pour une seule ligne complète, la somme de
son total et de toutes les lignes qui n'ont qu'un montant retombe sur son versé, ces lignes sont des ajustements : elles
sortent. Le nom du membre n'est jamais lu pour décider.

## 4. Critères

- **C0** : `SOUN` sert 10 548 042, 1 863 978, 7 716 875 et 9 326 833 de total, 3 652 792, 2 220 167, 54 715 854 et
  -13 550 053 de versé, sans raison d'absence.
- **C1** : aucun montant servi aujourd'hui ne change ; aucun exercice à deux vrais dirigeants n'en perd un.
- **C2** : chaque exercice modifié est relu, sur les deux moitiés.
- **C3** : tout exercice suspect que la règle laisse est listé, avec sa cause.
- **Refus** : une seule personne réelle retirée. Règle retouchée sur le développement seulement, jamais après le neuf.

### Amendement écrit après la moitié de développement, avant d'ouvrir la moitié neuve

1. La règle de la somme ne joue que s'il y a UNE ligne complète, à un dollar près par ligne retirée (arrondis).
2. **Le membre standard `ecd:NonPeoNeoMember`** (« dirigeants autres que le directeur général », taxonomie de la SEC) n'est
   pas un patron : il sort quand il reste quelqu'un d'autre. Seul le versé y est balisé, donc la règle des deux colonnes de
   D206 ne le voyait pas. C'est le seul nom lu, parce qu'il est défini par la SEC et non par l'émetteur.
3. Une ligne prouvée sur un exercice l'est sur toute la circulaire : le tableau 2023 de `SOUN` ne s'additionne pas chez
   l'émetteur (2 301 911 calculé, 2 220 167 publié), avec les mêmes cinq lignes que 2024 et 2025. Une ligne sans membre
   n'est jamais un ajustement.
4. Les autres formes vues (total de deux patrons servi comme un troisième, une personne coupée en deux) ne sont pas
   traitées ici : elles sont listées au résultat.
