# D217 — des montants de paie et des rendements balisés à la mauvaise échelle

Sonde : `python -m scripts.measure_echelle_balises --fetch` (lit la SEC, fige le
brut), puis sans option (relit le gel avec la règle servie).

## 1. Ce qui est relevé

`ticker_governance("SMR")`, relu au MCP le 2026-12-18 : `peo_actually_paid_comp`
33 105 000 000 pour 2025. La circulaire imprime 33,105 et le balise `scale="6"`.
Rendements : 325 710 000 pour un 325.71 imprimé, sur les quatre exercices.

## 2. Combien de titres

Les cadres XBRL de la SEC portent la taxonomie `ecd` : toute la population se lit
en 36 requêtes, sans tirage. **2 146 sociétés**, exercices 2021 à 2026. Les cadres
n'ont que les faits sans dimension : une paie balisée sous le nom d'un dirigeant
n'y est pas (Worthington n'y sort que par la moyenne de ses autres dirigeants).

Le montant seul ne sépare rien : 11 094 359 597 $ chez Palantir en 2025 et 2,1
milliards chez Coinbase en 2021 sont vrais. Le rapport versé / attribué non plus :
8 106 chez NuScale (faux), 7 658 chez Axon en 2021 (vrai).

## 3. Règles : une contradiction dans la circulaire, jamais une invraisemblance

Écrites après la lecture des cadres et de douze circulaires, AVANT celle des
échelles du panel (§ 4) :

1. **Rendement** (base 100) : refusé au-dessus de 1 000 si la balise porte une
   échelle, et au-dessus de 10 000 dans tous les cas. Le plus haut rendement servi
   sans échelle est 3 839 (Monopar, 2025), hors CBL (§ 5).
2. **Paie × 1 000** : un total balisé vaut, à 1 $ près, mille fois un total du
   tableau de paie de la même circulaire. Chaque exercice dont un total dépasse
   cent fois le plus gros total du tableau sort alors à `null`, versé compris.
   Sous 500 000 $ le tableau pourrait être en milliers : pas de preuve.
3. **Une ligne, deux unités** : le versé est balisé à une échelle plus grande que
   l'attribué du même exercice (NuScale). Le versé seul sort à `null`.

Rien n'est recalculé. `scale_errors`, par exercice, nomme les champs retirés.
`company_selected_measure_value` n'est jamais jugé : son unité est libre.

## 4. Résultat (lecture du 2026-12-18)

Panel : les 102 sociétés dont un rendement dépasse 1 000 ou un montant 300
millions, plus 60 témoins répartis régulièrement. 161 documents lus sur 162
(ProFrac, témoin ou non, en 504 : non jugée).

| | |
|---|---|
| sociétés dont un montant est retiré par les règles 1 et 3 | **32** |
| dont un rendement | 32 |
| dont la paie par la règle 3 | 1 (NuScale) |
| témoins touchés | **0 sur 60** |
| sociétés à plus de 300 M$ de paie, balisées sans échelle, touchées | **0** |

La règle 2 demande le tableau de paie, que les cadres n'ont pas : elle est jugée
sur la lecture servie elle-même, douze circulaires avant et après.

| titre | avant | après |
|---|---|---|
| `LMAT`, `AOUT`, `WOR`, `UHAL`, `OSW`, `STRO` | paie × 1 000 sur tous les exercices | `null`, nommé |
| `SMR` | 33 105 000 000 | `null` ; l'attribué 4 084 073 reste |
| `OGN` | rendement 2 368 (23,68 imprimé) | `null` ; la paie reste |
| `PLTR`, `TSLA`, `AXON`, `SMCI` | montants extrêmes et vrais | inchangés |

**Deux effets sur le pay ratio.** `LMAT` : 3 780 990 $, refusés jusqu'ici parce que
la balise les contredisait, sont servis (43 fois la médiane, le ratio publié).
`OSW` : une première version retirait le témoin faux et servait alors 26 510 $, le
salaire MÉDIAN, comme paie du dirigeant. Le témoin est donc gardé, ramené au
montant imprimé.

## 5. Ce que ça ne fait pas

- `CBL`, pairs 2024 à 9 387 (93,87 probable) : balisé sans échelle, sous 10 000,
  donc servi. Rien dans la balise ne le prouve faux.
- 59 rendements NÉGATIFS dans les cadres, alors qu'une base 100 ne descend pas
  sous 0 : l'émetteur publie sans doute un pourcentage. Versé à D218.
- La règle 3 ne lit pas les exercices à plusieurs dirigeants (`peos`).
- L'exercice à l'envers (une paie mille fois trop basse) n'est pas cherché.
