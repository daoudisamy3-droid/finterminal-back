# D229 : le « flux libre » de Yahoo n'est pas exploitation moins investissements

Protocole écrit et commité **avant** la lecture de Yahoo (§1 à §4) ; les
résultats sont ajoutés après, sans toucher aux seuils.

    python -m scripts.measure_flux_libre --fetch   # gel Yahoo (réseau, environ une minute)
    python -m scripts.measure_flux_libre           # relit et juge, hors réseau

## 1. Le défaut

`ticker_ratios` relaie `freeCashflow` de Yahoo sous le nom « flux libre ». Audit
du 2026-12-19 (C8) : `KO` 4,3 Md$ contre 14,3 dans les comptes, `GOOGL` −1,2
contre 19,7 ; 17 titres sur 42 à plus de 25 %.

## 2. La règle candidate

    flux libre = flux d'exploitation − investissements, sur douze mois

Les deux postes viennent de `Ticker.ttm_cashflow`, la même source et la même
devise que le reste du bloc, et passent par `yf_ttm.build_ttm`. La valeur n'est
servie que si les DEUX fenêtres sont prouvées (somme des périodes publiées) et
arrêtées au même jour ; sinon `null` et sa raison. Un investissement absent n'est
pas un zéro. La valeur de Yahoo reste servie, sous un nom qui la définit.

La source SEC (`xbrl_ttm`, D228) sert de JUGE et non de source : elle ne couvre
que les déposants us-gaap en dollars, et le bloc sert toutes les cotations.

## 3. Panels

- **US** : les 60 émetteurs qui suivent les panels A et B de D228 dans le même
  ordre (NYSE ou Nasdaq, actif d'au moins 1 Md$, empreinte SHA-256 du symbole).
  Aucun n'a encore été lu.
- **Hors US** : les titres hors des États-Unis nommés dans le script, dont les
  lignes détenues. Rien ne les juge : on y compte seulement la couverture.

## 4. Critères, fixés avant la lecture

| critère | quoi | seuil |
|---|---|---|
| C1 | valeur candidate égale à celle de la SEC (1 % ou 1 M$), même mois d'arrêté | ≥ 95 % |
| C2 | nombre de titres comparables en C1 | ≥ 30 |
| C3 | couverture : candidate servie, parmi les titres US dont Yahoo publie les deux postes | ≥ 80 % |
| C4 | le défaut existe sur ce panel : `freeCashflow` à plus de 25 % de la candidate | ≥ 25 % des titres |

C1, C2 et C4 tiennent : la règle est codée. C3 tombe seul : codée aussi, et la
couverture est écrite. C1 tombe : la candidate n'est pas servie, seul le nom de
la valeur de Yahoo est corrigé. Les désaccords sont nommés un par un.

## 5. Résultats (lus le 2026-12-20, 80 titres)

| critère | mesuré | verdict |
|---|---|---|
| C1 | 25 concordants sur 32, **78,1 %** | **échoue** |
| C2 | 32 titres comparables | passe |
| C3 | 44 servis sur 47 dont Yahoo publie les deux postes, 93,6 % | passe |
| C4 | `freeCashflow` à plus de 25 % chez 20 titres sur 35, 57,1 % | passe |

**La candidate n'est pas servie**, comme écrit d'avance. Cause relue sur les sept
désaccords (`HALO`, `RDW`, `VEL`, `UPST`, `CNDT`, `MNR`, `FRSH`) : le flux
d'exploitation est identique, ce sont les investissements qui diffèrent. Yahoo y
ajoute licences, logiciels et incorporels (`HALO` : 300 M$ pour 12 M$ de
corporel). Hors US : 13 servis sur 20, sans juge.

**Ce que Yahoo sert sous `freeCashflow`** : sa page Statistics le nomme « Levered
Free Cash Flow (ttm) » (lu le 2026-12-20 sur `KO`, 4,35 Md$, et `EOG`, 5,56).

## 6. Décision, prise APRÈS la lecture

Le protocole ne prévoyait que le renommage. La source SEC, jugée à D228 sur ses
propres critères (97,1 % sur un panel neuf) et qui alimente déjà le P/FCF, est
retenue à la place de la candidate : deux écrans ne se contredisent plus.

- `amounts.freeCashflow` = exploitation − investissements corporels, douze mois
  prouvés (`xbrl_ttm`), même âge limite que le P/FCF, avec l'arrêté et la raison
  d'une absence ;
- `amounts.leveredFreeCashflow` = la valeur de Yahoo, sous le nom qu'elle porte.

Sur le panel US : 40 titres servis sur 60 ; 19 refus `no_fiscal_year_value`
(aucun investissement lu sur l'exercice : `AFL`, `PEB`, `GLD`…) et 1 comparatif
retraité (`MPB`). Le flux d'exploitation SEC égale celui de Yahoo chez 51 titres sur 51.
Valeur de Yahoo à plus de 25 % chez 19 titres sur 33.

## 7. Le prix

- Une lecture SEC de plus sur `/ratios`, à froid seulement : 0,27 à 0,8 s mesurés
  sur huit titres, puis 7 jours de cache. Bornée à 8 s : au-delà, les ratios
  partent sans ce chiffre, raison `source_unavailable`.
- Hors comptes us-gaap en dollars (`RIO`, `NVO`, `AIXA.DE`), `freeCashflow` est
  `null` et nommé ; la valeur de Yahoo reste.
- Les logiciels et incorporels présentés à part ne sont pas retranchés.
