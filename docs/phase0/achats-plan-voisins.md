# D164 — la note d'un plan ne couvre que la première ligne du dépôt

## 1. Le symptôme

Relevé le 2026-12-13 au MCP, jeu `2026q3` : `SPG` est 3e du classement des achats
groupés avec 11 acheteurs, 17 achats et 77 846 $, et `ticker_insiders("SPG")` sert
`ACCUMULATION`. Les onze dépôts ont tous la même forme : une ligne `P` qui appelle la
note « acquired through the reinvestment of dividends received on restricted stock »,
écartée par D117, et une ou deux lignes `P` du même jour **sans aucune note**, comptées.

Ce qui a été relu avant d'écrire la règle, et ne la jugera donc pas : `2026q2` et
`2026q3`. Les dépôts où une ligne de plan voisine une ligne sans note du même jour y
sont onze, tous chez `SPG`. La ligne notée est au même prix dans les onze (223,14 $) ;
les autres vont de 223,10 à 225,03 $, soit moins de 1 % d'écart, et de 1 à 54 titres.

## 2. Les règles candidates, écrites AVANT toute lecture

Une ligne **voisine** est un achat `P` :

- du même dépôt, du même jour et du même titre (`SECURITY_TITLE`) qu'une ligne que la
  règle de D117 écarte (une **ligne de plan**) ;
- qui n'appelle **aucune** note hors de la détention. Une ligne qui appelle une autre
  note dit autre chose : elle reste comptée.

Deux règles, de la plus large à la plus étroite :

- **A** : toute voisine est un achat du plan.
- **B** : une voisine est un achat du plan si, en plus, elle a la même détention (directe
  ou indirecte, même nature) et un prix à **1 % près** de celui d'une ligne de plan.

**Effet** : celui de D117. La ligne n'est ni un achat ni un acheteur, elle est comptée à
part.

## 3. Critères, poussés AVANT la lecture

**Population** : les jeux trimestriels de la SEC de **`2016q1` à `2026q1`**, 41 jeux, dont
aucune note de plan n'a été lue. Le même achat redéclaré (même émetteur, déclarants, jour,
quantité, prix) compte une fois. Un jeu illisible est nommé ; plus de deux, rien n'est jugé.

**Les témoins**, aucun n'étant dans la règle :

- une voisine est **contredite** si sa quantité est un multiple de 100 (un ordre passé en
  lot rond), ou si un texte du dépôt (note, remarque) dit qu'elle, ou que les lignes sans
  note, sont un achat décidé ou sur le marché ;
- elle est **confirmée** si elle n'est pas contredite et que : sa quantité a une partie
  décimale (un courtier ne fractionne pas un ordre de Bourse, un plan le fait) ; ou un
  texte du dépôt étend le plan à plusieurs lignes ; ou un **autre** dépôt du même émetteur
  appelle la note du plan sur au moins deux lignes `P` du même jour et du même titre ;
- sinon elle est **muette**.

Les textes sont relus un par un et le jugement est écrit dans
`docs/phase0/achats-plan-voisins-lecture.json`, dépôt par dépôt, avec sa raison.

Une règle est acceptée si **tout** tient :

- **K1 — assez de cas** : au moins 30 lignes jugées (confirmées ou contredites) chez au
  moins 10 émetteurs ;
- **K2 — juste** : au moins 95 % des lignes jugées sont confirmées, **et** au moins 95 % des
  émetteurs n'ont aucune ligne contredite ;
- **K3 — pas aveugle** : au plus la moitié des voisines sont muettes ;
- **K4 — le symptôme** : sur `2026q3`, les 17 lignes de `SPG` sont écartées et aucun autre
  émetteur ne change ; sur `2026q2`, rien ne change.

A est jugée d'abord ; B seulement si A échoue. Aucune troisième règle n'est essayée, aucun
seuil ne baisse.

**Si aucune ne tient** : aucune ligne de plus n'est écartée et le verdict ne bouge pas ;
`ticker_insiders` **nomme** alors combien d'achats comptés sont des voisines d'une ligne de
plan, pour que l'écran puisse le dire.

Rejouer : `python -m scripts.measure_achats_plan_voisins --fetch` (télécharge les jeux
manquants dans `mesures/`, `SEC_EDGAR_USER_AGENT` requise et jamais imprimée), puis sans
`--fetch`.

## 4. Mesure (2026-12-13) : A et B sont REFUSÉES

41 jeux lus sur 41. Les critères étaient poussés avant la lecture (six jeux, déjà sur le disque pour d'autres mesures, n'avaient pas été ouverts à leurs notes de plan) ; les textes des
20 dépôts ont été relus (`achats-plan-voisins-lecture.json`) : **aucun ne dit quoi que ce
soit des lignes sans note**, ni pour, ni contre.

| | A | B |
|---|---|---|
| voisines (émetteurs) | 26 (11) | 12 (3) |
| confirmées / contredites / muettes | 16 / 6 / 4 | 8 / 4 / 0 |
| K1 : 30 jugées chez 10 émetteurs | **non**, 22 chez 9 | **non**, 12 chez 3 |
| K2 : 95 % par ligne et par émetteur | **non**, 72,7 % et 66,7 % | **non**, 66,7 % et 66,7 % |
| K3, K4 | tiennent | tiennent |

- **La règle se trompe là où un témoin existe.** `FCT` (03/09/2019) : à côté d'une ligne
  notée « dividend reinvestment », quatre achats de 1 000, 500, 500 et 200 titres à un cent
  les uns des autres. `FPI` : 15 000 titres à côté de 395 réinvestis. `ESXB` : 3 000 à côté
  de 7,86. B, qui exige même détention et même prix, garde le cas `FCT` et tombe aussi.
- **Elle est rare** : 26 lignes en dix ans. Même toutes confirmées, elles n'atteignaient pas
  les 30 de K1 ; aucune relecture des muettes n'aurait changé le verdict.
- **Limite du témoin décimal** : sur `CADE`, 787,52 titres sans note à côté de 6,84 notés
  comptent comme confirmés. La partie décimale prouve un courtier qui fractionne, pas un
  dividende. Ce témoin penche pour la règle, et elle échoue quand même.
- Le cas `SPG` reste probable, pas prouvé : des quantités de 1 à 54 titres, le jour du
  dividende, chez onze dirigeants à la fois.

## 5. Ce qui est servi

La suite écrite en §3 : rien de plus n'est écarté, le verdict ne bouge pas, et l'écart est
**nommé**. Chaque transaction de `ticker_insiders` porte `beside_plan_purchase` (`null` si le
dépôt n'a pas été relu) et le signal `n_purchase_beside_plan` (cache `v10`).

Relu par le vrai chemin le 2026-12-13 : `SPG` **17 achats sur 17**, 11 acheteurs,
`ACCUMULATION` ; `TSM` 0 sur 2 acheteurs, 50 achats du plan écartés ; `EOG` 0.

**Ce que ça ne fait pas** : `screener_insider_cluster_buys` garde `SPG` en 3e position sans
le signaler. Le dire là demanderait une colonne de plus dans une table peuplée, donc un
`ALTER TABLE` à la main, pour un seul émetteur du jeu servi.
