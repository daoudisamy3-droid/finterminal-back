# Lot 17-0 — la VaR 95 % servie, rejouée hors échantillon

Mesuré le 2026-11-30 entre 01:34 et 01:40 UTC, depuis le pilote local.
Rejouer : `python -m scripts.measure_var_backtest` (relit le gel) ;
`python -m scripts.measure_var_backtest --freeze` (refige depuis yfinance et la
BCE, sur le poste). Résultats complets : `var-backtest.json`.

## 1. Ce qui est rejoué

La VaR 95 % de `/portfolio/risk` (lot 5b, `value_at_risk.by_level["95"]`) est
une statistique d'ordre sur les rendements communs aux **poids actuels**. Pour
chaque séance `t` après les 189 premières, la sonde calcule la VaR 95 % sur les
189 séances qui précèdent (`historical_var`, la fonction servie, inchangée) et
la compare à la perte réalisée en `t`. Exception : `−r_t > VaR_t`, au sens
strict (convention d'arch 9).

**Ce n'est pas la VaR annoncée jour après jour** : aucune VaR passée n'a été
gardée. C'est la méthode servie, appliquée à la composition d'aujourd'hui, sur
l'historique de cette composition. Le payload du lot 17-1 devra le dire.

## 2. Le gel est la série servie

`var-backtest-positions.json` recopie du MCP `portfolio_risk` (lu à 01:34:48 UTC,
`as_of` 2026-11-27) les six lignes, leurs quantités et la VaR servie. La sonde
refait la série par le chemin du service (`RiskService._load_inputs`, `_series`,
`weighted_matrix`) et **refuse d'écrire** si elle ne redonne pas la VaR servie
à 1e-4 point près (code 2).

| bloc | rendements | VaR 95 % refaite | VaR 95 % servie | écart |
|---|---|---|---|---|
| `portfolio` (USD) | 480 | 2,710127 % | 2,710127 % | 0 |
| `portfolio_eur` | 480 | 2,515349 % | 2,515349 % | 0 |

Premier essai : 1,06e-6 point d'écart sur `portfolio` (clôtures ajustées de la
source au 7e chiffre), refusé par une tolérance de 1e-9 ; le second appel est
tombé à 0. La tolérance est passée à 1e-4, qui refuse encore une séance décalée
ou un poids faux.

**480 rendements, pas 456** : le chiffre de la Phase 0 du lot 5 (2026-11-09) a
vieilli. Le résumé du lot 17 (« 267 jours testés ») en dérivait : le nombre de
jours testés est `n − 189`, ici **291**, et il croît d'un par séance.

## 3. Le portage d'arch 9 est exact

Les trois tests sont recopiés d'arch **9.0.0** (`arch/univariate/backtest.py`,
licence NCSA, sdist PyPI sha256 `83a02c8d…e3d21`) : le dépôt épingle arch
8.0.0, qui ne les a pas, et le lot dit de ne pas monter arch. Le portage est
jugé sur les trois cas que le test d'arch 9 transcrit de **R 4.6.1 / rugarch
1.5.6** (`var-backtest-references.json`, transcrit par `ast`, rien d'arch 9
exécuté) :

| contrôle | résultat |
|---|---|
| nombre d'exceptions, 3 cas (100, 100, 120 obs.) | identique |
| Kupiec, Christoffersen indépendance et couverture conditionnelle, stat. et p-valeurs | écart max **1,42e-14** |
| feu de Bâle, 250 jours, p = 0,01 : vert 0-4, jaune 5-9, rouge 10+ (Table 2, BCBS 1996) | identique |
| `pbinom(0:15, 250, 0.01)` de R | écart max 6,1e-16 |

## 4. Le résultat sur le portefeuille réel

291 jours testés, du 2025-09-25 au 2026-11-27, 14,55 exceptions attendues.

| bloc | exceptions | Kupiec p | indépendance p | couverture cond. p | deux de suite | Bâle (250 j, p = 0,05) |
|---|---|---|---|---|---|---|
| `portfolio` (USD) | **15** | 0,904 | 0,211 | 0,455 | 2 | **vert** (12, P = 0,52) |
| `portfolio_eur` | **16** | 0,701 | 0,897 | 0,921 | 1 | **vert** (14, P = 0,73) |

VaR glissante entre 2,18 % et 2,84 % (USD), 2,06 % et 2,57 % (EUR). Aucun test
ne rejette au seuil de 5 %.

**Variante : fenêtre croissante** (tout ce qui précède `t`, comme la VaR servie
qui lit tout l'historique commun) : 12 exceptions en USD (Kupiec p = 0,480,
Bâle vert), 15 en EUR (p = 0,904, vert). Même verdict. Le lot dit « fenêtre
glissante 189 » : le 17-1 suit le lot, la variante est notée ici.

## 5. Le piège `traffic_light(p=0.01)`

Le défaut d'arch est celui d'une VaR 99 %. Appliqué à notre VaR 95 % : **rouge**
en USD (12 exceptions sur 250), **rouge** en EUR (14). Un modèle juste passerait
pour faux. Seul `p = 0,05` est une mesure ; le 17-1 le fixe dans le code, sans
défaut.

## 6. La puissance : ce que « ne rejette pas » vaut ici

Calcul exact par la loi binomiale (Kupiec, seuil 5 %, valeur critique 3,841) :

| jours testés | région d'acceptation | taille exacte | puissance si le vrai taux est 7,5 % | si 10 % |
|---|---|---|---|---|
| 100 | 2 à 9 | 6,5 % | 22 % | 55 % |
| 250 | 7 à 19 | 5,9 % | 42 % | 88 % |
| **291** | **8 à 22** | **4,2 %** | **43 %** | **90 %** |
| 500 | 17 à 35 | 5,4 % | 63 % | 99 % |
| 1 000 | 38 à 64 | 5,1 % | 90 % | 100 % |

Lecture : à 291 jours, une VaR qui sous-estimerait le risque au point d'être
dépassée **une fois sur 13** (7,5 %) au lieu d'une fois sur 20 passerait le test
**une fois sur deux**. Une VaR dépassée une fois sur 10 serait vue 9 fois sur
10. Le « vert » d'aujourd'hui exclut une erreur grossière, pas une erreur fine.

## 7. Ce que le lot 17-1 sert (décidé par cette mesure)

- `value_at_risk.backtest` dans **chacun** des deux blocs de `/portfolio/risk`,
  calculé sur la même série `weights @ matrix` que la VaR servie — aucune
  seconde construction. Forme changée : `PORTFOLIO_SHAPE_VERSION` v10 → v11.
- Fenêtre glissante 189, niveau 95 % seulement (le 99 % n'est pas servi sous
  504 obs.). Servi à partir de **250 jours testés** (`n ≥ 439`), sinon `null`
  avec `insufficient_history` : à 100 jours, une VaR dépassée une fois sur 10
  passe le test une fois sur deux.
- Servis : exceptions, attendues, Kupiec / indépendance / couverture
  conditionnelle (stat., p-valeur), feu de Bâle sur les 250 derniers jours
  à `p = 0,05`, la région d'acceptation et la puissance à 7,5 % et 10 %.
- La mention « poids actuels appliqués à l'historique », jamais « VaR annoncée ».
- Tests : les trois cas rugarch, la Table 2 de Bâle, le piège `p = 0,01`, et le
  seuil de 250 jours.
