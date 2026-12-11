# D143-0 — après l'ouverture, la veille servie est-elle divisée, et sait-on le voir ?

Sonde : `scripts/measure_division_veille.py`, critères poussés **avant** toute
lecture (`7cdb3af9`). Gel : `docs/phase0/division-veille.json`.

    python -m scripts.measure_division_veille analyse
    python -m scripts.measure_division_veille rejeu

Cinq passages au moment du verdict : 16:35 et 16:37 UTC le 08/12 (avant les
divisions), puis 23:06 à 23:16 UTC le 10/12. La collecte prévue le 09/12 n'a pas
eu lieu (poste en veille). Huit lignes du 11/12 ajoutées par la règle écrite
d'avance, avant leur ouverture ; elles ne comptent pas dans le verdict ci-dessous.

## Verdict

Couverture atteinte : **7 lignes jugées** (`AFX.VN`, `DPR.VN`, `DUBRF`, `5078.T`,
`BUCIM.IS`, `SPAL.BO`, `SPAL.NS`), dont les deux `.VN` exigées.

| critère | mesuré | état |
|---|---|---|
| V1, étendue | `BUCIM.IS` (Istanbul) et `SPAL.NS` (Inde) servent une veille non divisée ; `BID.VN` le 08/12 | le défaut est réel, hors Vietnam aussi |
| V2, R1 (série quotidienne) | 6 / 6 lectures « non divisée », 0 / 15 « divisée », 0 / 30 témoins | **retenue** (R2 passe aussi ; la règle écrite dit R1) |
| V3, correction | écart 0,21 point sur `BUCIM.IS`, **1,41 point** sur `SPAL.NS` (seuil 0,5) | **refusée** : `null` avec sa raison |
| V4, durée | `BID.VN` : veille changée entre le 08/12 et le 10/12 23:06, instant exact non lu | non mesurée ; sans effet sur R1, qui lit la série et non le jour |
| V6, D140 | `servi_faux` 0 sur toutes les lignes | passe |

`SPAL.BO` (même société, même jour, autre place) est juste : le défaut est par
cotation, pas par société.

À coder : quand R1 reconnaît la cotation (dernier échange postérieur à la
division, veille / dernière clôture quotidienne d'avant ce jour = rapport à 2 %
près), la variation et la veille sortent `null` avec leur raison dans
`ticker_quote` et `markets_movers`. Rien n'est corrigé par calcul. Une vraie
chute reste servie (la série quotidienne la distingue). Test rouge avant le code.

## Une ligne de la sonde corrigée

`measure_division_echelle.rejeu` levait `KeyError` sur une ligne ajoutée au
panel après le premier passage : elle saute désormais les passages qui ne la
portent pas. Les compteurs des autres lignes sont inchangés.
