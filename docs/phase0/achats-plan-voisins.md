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
