# Phase 0 de la dette D163 — notre capitalisation contre celle de la cotation

**Protocole écrit et commité le 2026-12-13, avant toute lecture.** Les critères ne
bougent plus une fois la lecture faite. Déjà connu en l'écrivant : `EG` (28,9 Md$
servis, 14,4 Md$ à la cotation, même clôture) et les mesures de D32
(`base-moyenne-diluee.md` : sur les titres servis à la moyenne diluée, 29,5 %
s'écartent de plus de 10 % de Yahoo, un sur six de plus de 20 %).

    python -m scripts.measure_ecart_capitalisation --fetch --archive mesures/companyfacts.zip
    python -m scripts.measure_ecart_capitalisation

## 1. La question

À partir de quel écart dire « notre valeur en bourse contredit celle de la
cotation » ? Trop bas, l'avertissement est partout et ne se lit plus ; trop haut,
il manque les cas où le P/E servi est faux. Les deux nombres sont des faits : rien
n'est retiré, rien n'est corrigé, et les actions de la cotation ne remplacent
jamais les nôtres.

## 2. Le panel

Une société par ligne (premier symbole du code SEC, `^[A-Z]{1,5}$`, cotée Nasdaq,
NYSE ou CBOE), que l'application sait valoriser, dans l'ordre de
`company_tickers_exchange.json` :

- **A** : les 300 premières (les plus grandes) ;
- **B** : 300 autres, tirées par l'empreinte SHA-256 de leur code SEC ;
- **C** : les titres détenus et suivis couverts (`EOG`, `TMDX`, `TTAN`, `BSX`,
  `ADBE`, `PODD`, `NAVN`, `RS`, `MPWR`) et `EG`.

## 3. Les grandeurs

Au **même cours** (celui de la cotation), par le code de l'application :

- **O** : notre capitalisation, `relative_valuation.capitalisation` ;
- **Q** : `marketCap` de la même réponse Yahoo ;
- **écart** = max(O, Q) / min(O, Q) − 1, symétrique ;
- **G**, le juge : les actions de la page de garde du **dernier** rapport 10-K ou
  10-Q, × divisions survenues depuis, × cours. Lue dans l'archive quand elle y porte
  un seul nombre ; sinon dans le dépôt (`R1.htm`), **somme des classes**. Lue pour
  tout titre dont l'écart atteint 10 %.

Une alerte est **fondée** si G est plus près de Q que de O (en rapport) : c'est
notre nombre qui est loin du dernier compte officiel. Elle est **à tort** sinon
(une cotation qui ne compte qu'une classe, par exemple). Sans G lisible, elle est
« non jugée », comptée à part et nommée.

## 4. Critères

Seuils candidats : 10 %, 20 %, 50 %, 100 %. Le seuil retenu est **le plus petit**
qui tient les deux :

| id | question | condition |
|---|---|---|
| K1 | l'alerte est-elle fondée ? | **≥ 90 %** des alertes jugées, 30 jugées au moins, `EG` et `NAVN` exclus |
| K2 | reste-t-elle rare ? | **≤ 10 %** des titres comparables du panel A + B |

Donné sans seuil : K3, la part des titres dont la page de garde (archive) vaut plus
du double ou moins de la moitié de notre nombre et que l'alerte voit.

- **Un seuil tient** : les deux nombres, l'écart, et l'alerte à ce seuil.
- **Aucun ne tient** : les deux nombres et l'écart sont servis, **sans alerte**, et
  la raison est écrite.

Cotation illisible : l'écart est `null` avec sa raison, jamais « d'accord ». La
sonde sort en 3 sans rien écrire si l'archive manque ou si plus de 10 % des
cotations ne répondent pas.

## 5. Résultats

*(à écrire après la lecture)*
