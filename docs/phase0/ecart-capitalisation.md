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

Lu le **2026-12-13 à 09:53 UTC** depuis le pilote local (cours du 11/12, archive de
la SEC du 23/11), après le commit du protocole. Un premier passage s'était arrêté
sans rien écrire ni montrer (division antérieure à 1970, que Windows refuse de
dater) ; seule cette lecture de date a changé. Gel :
`ecart-capitalisation-gel.json` ; jugement : `ecart-capitalisation.json`. 606
titres, **596 comparables**.

Écart médian **2,4 %**, trois quarts des titres sous 7,6 %, un sur dix au-dessus de
35,8 %, un sur vingt au-dessus du double.

| seuil | alertes | jugées | K1 fondées (≥ 90 %) | K2 titres alertés (≤ 10 %) | A / B | tenu |
|---|---|---|---|---|---|---|
| 10 % | 137 | 134 | **85,1 %** | **22,9 %** | 9,8 % / 36,2 % | non |
| 20 % | 92 | 89 | **83,1 %** | **15,2 %** | 5,0 % / 25,6 % | non |
| 50 % | 51 | 48 | **79,2 %** | 8,3 % | 3,7 % / 13,0 % | non |
| 100 % | 30 | **28** | **75,0 %** | 4,8 % | 1,4 % / 8,2 % | non |

K3 : l'écart voit les 19 titres sur 19 dont la page de garde vaut plus du double ou
moins de la moitié de notre nombre, à tous les seuils.

**Verdict : aucun seuil ne tient. Les deux nombres et leur rapport sont servis, sans
alerte** (§4).

## 6. Ce que les alertes « à tort » contiennent

Relu sur le gel, hors critère, sans rien recompter. Les nombres sont mesurés ; les
**causes sont des lectures probables, aucune n'a été vérifiée dans un dépôt** :

- **notre nombre et la page de garde s'accordent contre la cotation**, qui compte
  bien plus d'actions : `IBKR` (444 M contre 1 704 M), `BX` (780 contre 1 234 M),
  sans doute des parts de société de personnes ; `KMB` (332 contre 614 M), `VMRK`,
  `GUER`, `WTG`, sans doute des actions émises depuis l'archive du 23/11 ;
- **la cotation compte sans doute trop** : `FOXA`, 568 M quand la somme des classes
  de la page de garde en donne 420 M environ ;
- **l'unité diffère sans doute** (actions ordinaires contre certificats) : `ONC`,
  `AKTX` ; **ou une division** comptée d'un seul côté : `CENN`, `TGL`.

Certaines de ces alertes auraient donc pu être utiles ; le protocole les compte à
tort et le seuil n'est pas rouvert. Ce qu'elles montrent : le rapport dit que les deux
nombres divergent, **jamais lequel se trompe**. Sur `EG`, c'est le nôtre, trop
grand ; sur `NAVN`, suivi, c'est le nôtre, trop petit (moyenne de l'exercice de
l'introduction en bourse, D32) ; sur `TGL`, aucun des deux n'est sûr.

## 7. Ce qui est servi

`/valuation-bands` : `current.market_cap_check` ; `/relative-valuation` :
`peers.market_cap_checks`, cible et pairs. Relu par les vraies routes le
2026-12-13, sources réelles :

| titre | notre capitalisation | cotation | rapport |
|---|---|---|---|
| `EG` | 28,89 Md$ | 14,38 Md$ | 2,01 |
| `NAVN` | 3,15 Md$ | 8,51 Md$ | 0,37 |
| `EOG` | 76,44 Md$ | 72,59 Md$ | 1,05 |
| `BSX` | aucune (D159) | 63,72 Md$ | `null`, `no_served_market_value` |

**Ce que ça ne fait pas** : aucun multiple ne change ni ne disparaît, le P/E d'`EG`
reste à 18,2 ; les pairs au rapport loin de 1 restent dans les médianes.
`/quality` (Altman Z) et `/shareholder-returns` n'ont pas ce contrôle : leurs
capitalisations sont datées de la clôture d'exercice, sans cotation en face.
