# D269 — une saisie où « 1 » peut vouloir dire 1 % ou 100 %

Mesuré le 2026-12-25. Trois points, et les deux premiers sont **la même faute
dans les deux sens**.

## Deux conventions cohabitent, et c'est ce qui rend l'ambiguïté réelle

| convention | où | la faute |
|---|---|---|
| **FRACTION** (0,02 = 2 %) | `/dcf`, `/cost-of-capital` | « 1 » pour 1 % devient **100 %** |
| **POURCENT** (15 = 15 %) | seuil d'un pari du comité | « 0.15 » pour 15 % devient **0,15 %** |

Les deux fautes sont symétriques et **aucune ne déclenche d'erreur**.

Le point de fond, et il interdit une garde unique : **une même valeur n'est pas
douteuse des deux côtés.** 0,15 est lisible en fraction (15 %) et douteux en
pourcent ; 1,0 est douteux en fraction et lisible en pourcent. Deux seuils
nommés, donc, dans un module unique — `app/services/fraction_inputs.py`.

**Zéro échappe au doute dans les deux conventions, par arithmétique** : 0 % et
0,00 sont le même nombre, donc la faute de convention n'y change rien.

## La mesure, en production, vérifiable dans le payload servi

`ticker_dcf("EOG", revenue_growth=1)` — la saisie de quelqu'un qui voulait 1 % —
rend **HTTP 200** :

```
dcf_fcff.scenarios.central.value_per_share       =  94 424,36 USD
dcf_fcff.scenarios.central.price                 =     147,72 USD
dcf_fcff.scenarios.central.margin_of_safety_pct  =  63 821,17 %
```

Une valeur **639 fois le cours**, servie sans un seul drapeau. Le payload porte
bien `overridden_by_caller: ["revenue_growth"]` — il dit que l'appelant a imposé
la valeur, **pas qu'elle est absurde**. Et les trois scénarios la portent :
70 844 $ (bas), 94 424 $ (central), 123 500 $ (haut).

## Refuser, pas signaler — et pourquoi

Doctrine du dépôt, citée telle quelle : *« On ne sert jamais un chiffre qu'on
sait probablement faux, MÊME FLANQUÉ D'UN AVERTISSEMENT : le lecteur retient le
chiffre, pas l'astérisque. »* Une marge de sécurité de 63 821 % flanquée d'un
drapeau resterait une marge de sécurité de 63 821 %.

**Le refus NOMME les deux lectures et ce qu'il faut retaper pour chacune** — la
forme de `fx_sanity` (D272), appliquée à une autre ambiguïté d'unité. Un refus
qui dirait seulement « hors bornes » ferait retaper la même valeur.

## Ce qui est gardé, ce qui ne l'est pas, et pourquoi

| paramètre | gardé ? | raison |
|---|---|---|
| `revenue_growth`, `operating_margin`, `working_capital_pct_of_revenue` | **oui**, \|v\| ≥ 0,5 | bornés à 1,0 par la route, donc la bande douteuse est [0,5 ; 1,0] |
| `capex_pct_of_revenue` | **oui**, et le coût n'est PAS mesuré | voir ci-dessous |
| `terminal_growth` | **non** | déjà écrêté VISIBLEMENT |
| `equity_risk_premium` | non | borné à [0 ; 0,20], tout entier sous le seuil |
| `cost_of_debt` | non | borné à [0 ; 0,50] — la borne haute est elle-même la limite |

**`terminal_growth` n'est pas gardé, et c'est mesuré.** Une valeur trop haute y
est **plafonnée par le taux sans risque servi**, et le plafonnement est un champ
de la réponse (`capped_by_risk_free`, `risk_free_cap` = 0,0502 sur la mesure).
L'ambiguïté y est donc déjà visible ; une garde de plus refuserait des valeurs
que la route traite correctement.

**Le coût de la garde sur `capex_pct_of_revenue` n'est PAS mesuré, et c'est dit
plutôt que supposé inoffensif.** Un capex supérieur à 50 % du chiffre d'affaires
existe (année de construction, biotechnologie), et la distribution de ce ratio
au-dessus de 0,5 sur l'univers n'a pas été relevée. EOG est à 0,2187 — un point
n'est pas une distribution. Le jour où ça gêne, le levier est la borne.

**Un capex négatif est refusé par sa borne `ge=0.0`, pas par la garde**, et
c'est juste : un capex négatif serait un encaissement. Une garde qui doublerait
une borne existante masquerait laquelle des deux a parlé — un test le fixe.

**L'ORDRE compte** : la garde tombe **avant** `_check_horizon` et **avant**
`_require_us_coverage`. L'ordre inverse dirait « ce titre n'existe pas » à
quelqu'un dont le seul tort est une virgule mal placée — et gaspillerait un
appel SEC au passage.

## `/sizing` — le nom reste, la devise se dit

`amount` est en **USD** (le panier est valorisé aux `close_usd` de l'`as_of` du
bloc risque, la même valorisation que les σ) quand toutes les autres sommes des
routes portefeuille sont en EUR **et le disent** (`amount_eur` de `/dca`,
`break_even_amount_eur` de la fiche d'ordre).

`amount_usd` est ajouté, `amount` **conservé** — aucun appelant ne casse. Et
**deux valeurs différentes sortent en 422** plutôt que d'en élire une : un alias
qui choisit en silence est pire que pas d'alias du tout. La même valeur deux fois
passe, pour qu'un appelant qui migre ne soit pas puni.

## Vérifications

- `tests/test_d269_saisies_ambigues.py` — **72 tests**, écrits sur les trois
  chemins RÉELS dès le départ (route `/dcf`, `validate_claim`, route `/sizing`).
- **Cinq défis, tous mordants** : garde du DCF retirée → **17** ; garde du comité
  retirée → **5** ; `amount_usd` non câblé → **1** ; seuil de fraction désactivé
  → **23** ; deux montants différents acceptés en silence → **1**.
- `-k "d269 or d263 or dcf or valuation or cost_of_capital or sizing or committee
  or portfolio or mcp_ticker or mcp_data"` → **1 314 passed, 3 skipped**.

## Un test de D263 réécrit, et c'est la même leçon que D268

`test_les_parametres_de_taux_du_DCF_sont_dits_EN_FRACTION` lisait **le code
source** de la route et y cherchait une chaîne littérale. Il a cassé ici pour la
seule raison que la phrase avait été réécrite — alors que le contrat qu'il
protège s'était **renforcé**. Il lit désormais la **description servie**, par la
signature de la route : ce que le client reçoit, pas ce que le fichier contient.

C'est la troisième fois en deux jours qu'un test lisant le source se révèle faux
ami (D275, D268, et celui-ci, hérité de D263). **Un test qui lit le source teste
la rédaction ; un test qui lit le payload teste le contrat.**

## Un faux pas évité

J'ai préparé une batterie de défis qui restaurait les fichiers par
`git checkout` — la manœuvre même qui, sur D268 quelques heures plus tôt, avait
effacé tout mon travail sur `app/routes/macro.py`. Le garde-fou de permission l'a
refusée avant exécution. Les cinq défis ont été rejoués depuis des **copies de
sauvegarde de l'état corrigé**, prises avant. C'est la seule forme correcte.
