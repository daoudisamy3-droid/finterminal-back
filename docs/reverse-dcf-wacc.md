# Coût du capital et DCF inversé — `/ticker/{symbol}/cost-of-capital` et `/ticker/{symbol}/dcf`

**Périmètre livré** : le WACC d'un titre avec l'origine de chacun de ses
termes ; le **DCF inversé** (quelle croissance le cours suppose) servi en
premier, avec la comparaison à l'histoire réelle de la société ; le DCF direct
FCFF en second, avec trois scénarios dont les hypothèses sont servies et
modifiables ; la **grille de sensibilité ±1 point** sur les deux. Deux routes,
deux outils MCP, deux modules (`app/services/dcf.py` pur,
`app/services/valuation.py` pour le fetch et le cache), un TTL `valuation` de
15 minutes. **Aucun concept d'`xbrl_facts` n'est ajouté ni modifié**, donc
aucun bump de `fundamentals_long`.
**Branche** : `feat/reverse-dcf-and-wacc`. **Base** : `main` (827c58a).
**Rapport de mesures** : `docs/phase0/reverse-dcf-wacc.md` (2026-09-18).

> `CLAUDE.md` n'est pas versionné : ce fichier est l'exemplaire de référence
> de la décision.

---

## 0. Les trois règles, validées par le propriétaire du produit

Elles ne sont pas un préambule : **elles ont dessiné l'API.** Chacune a une
conséquence structurelle qu'on peut nommer.

### Règle 1 — la prime de risque actions est une HYPOTHÈSE, jamais une mesure

Elle vient d'une source tierce **nommée et datée**, et la réponse sert **sa
valeur, sa date, son auteur et sa méthode**. L'appelant peut la surcharger.
**Ne jamais servir une prime sans sa provenance.**

Conséquence structurelle : un statut de plus, `assumption`, à côté des cinq de
`/quality`. `/quality` n'en avait pas besoin — il ne sert que des scores lus
dans des comptes. Ici, ranger la prime sous `computed` la ferait passer pour
une mesure, et c'est précisément la confusion que la règle interdit. Le
`terminal_growth` porte le même statut, pour la même raison.

### Règle 2 — toute valeur est servie avec sa sensibilité

`sensitivity` est une **grille 3×3** : ±1 point de prime de risque × ±1 point
de croissance perpétuelle, chaque cellule portant le WACC, la croissance
implicite et la valeur par action du scénario central. Le WACC servi seul porte
en plus ses deux bornes de prime.

Conséquence structurelle : le calcul est une **fonction pure sans état**,
appelable neuf fois de suite sans un seul appel réseau. C'est ce qui rend la
règle gratuite — neuf actualisations sur une poignée de flottants.

### Règle 3 — le DCF inversé passe devant

Il n'affirme aucune valeur : il dit quelle croissance le cours actuel suppose.
C'est la **lecture par défaut**.

Conséquence structurelle : `reverse_dcf` est **avant** `dcf_fcff` dans le
payload (un test le verrouille), et il embarque `history_comparison`, sans
laquelle une croissance implicite ne dit rien. Le DCF direct n'est pas une
seconde opinion : c'est le même modèle résolu dans l'autre sens, et un test
vérifie l'aller-retour exact.

---

## 1. Ce qui ne change pas

- **Aucune série n'est recalculée.** Les entrées comptables sont le payload de
  `EDGARService.get_fundamentals_long` : même gate de couverture, même devise
  de présentation, mêmes déduplications, même null honnête.
- **Aucun bêta n'est recalculé.** Il vient de `/ticker/{s}/risk-metrics`
  (PR #102), avec son R², son nombre d'observations, son seuil et son indice.
  Deux régressions du même titre divergeraient un jour sans qu'aucun test ne
  casse — c'est la doctrine du module unique de `total_return`, appliquée ici.
- **Aucun concept n'est ajouté à `xbrl_facts`**, donc aucun bump de
  `_FUNDAMENTALS_LONG_CACHE_VERSION`, donc aucun effet sur `/quality`, sur le
  bulk `financial_metrics` ni sur le screener.
- **Aucune conversion de change**, et **aucun verdict**.
- **`app/routing.py`, `app/config_routing.py`, `app/main.py`, `fmp.py` et
  `twelvedata.py` ne sont pas touchés.**

---

## 2. La prime de risque — provenance exacte, et pourquoi une constante

**Valeur servie : 3,79 %, au 2026-11-01** (relue le 2026-11-21, dette D23 ;
4,09 % au 2026-09-01 à la livraison), prime **implicite** du S&P 500
publiée mensuellement et gratuitement par **Aswath Damodaran (NYU Stern)** :
taux d'actualisation qui égalise le niveau de l'indice et la valeur actuelle
des flux attendus (dividendes et rachats), moins le rendement du Trésor US à
10 ans. Fichier officiel :
`https://pages.stern.nyu.edu/~adamodar/pc/implprem/ERPbymonth.xlsx`.

**Le fichier a été mesuré récupérable ET parsable** le 2026-09-18 : HTTP 200,
47 357 octets, feuille `Last 12 months data`, dernière ligne 2026-09-01 à
4,09 %, recoupée avec la feuille `Historical ERP`. `openpyxl` est déjà une
dépendance du dépôt. **Il n'y avait donc aucun obstacle technique à l'appeler
en séance, et il faut le dire plutôt que de laisser croire à un renoncement.**

Le choix de la **figer comme constante datée et sourcée** repose sur quatre
raisons, mesurées au §1.3 de la Phase 0 :

1. la mise en page d'un classeur binaire n'est pas un contrat — une colonne
   déplacée ferait servir un nombre faux **sans rien casser** ;
2. ce serait une quatrième autorité extérieure à joindre en séance, avec le
   limiteur de débit et la politique de panne que le dépôt exige de chacune,
   pour un nombre qui bouge de quelques points de base **par mois** ;
3. une panne de `stern.nyu.edu` exigerait de toute façon une constante de
   repli : autant n'en avoir qu'une, et qu'elle soit lisible ;
4. **le vieillissement est SERVI** (`age_days`, `stale_after_days: 45`,
   `stale`), donc le risque de la constante est visible dans la réponse. Une
   prime périmée se voit ; une prime grattée sur une colonne déplacée ne se
   voit pas.

**Procédure de mise à jour** — une commande, et elle refuse plutôt que de
deviner :

```bash
python -m scripts.measure_equity_risk_premium
```

Elle relit le fichier officiel, recoupe les deux feuilles, refuse si l'une
manque, si elles se contredisent ou si la valeur lue n'est pas une prime
annuelle plausible, et imprime le bloc à recopier dans
`dcf.EQUITY_RISK_PREMIUM`. **Aucun fichier n'est écrit** : recopier à la main
est exactement le geste qui met un humain devant le chiffre avant qu'il ne
parte en production. À faire quand `stale` passe à `true` — le payload le dit
lui-même, personne n'a à s'en souvenir.

**Surcharge** : `?equity_risk_premium=0.045`. La constante reste servie sous
`default_assumption` : une réponse doit rester relisible par quelqu'un qui ne
connaît pas l'appel qui l'a produite.

---

## 3. Le taux sans risque suit la devise des COMPTES

| devise de présentation | série | libellé | fréquence |
|---|---|---|---|
| **USD** | `DGS10` | Trésor US 10 ans, maturité constante | quotidienne |
| **EUR** | `BBSIS/D.I.UMU.RD.EUR.S1311.B.A604.R0910.R.A.A._Z._Z.A` | **Bund** allemand : rendement moyen non pondéré des titres fédéraux cotés à 9-10 ans (Bundesbank) | quotidienne |
| toute autre | — | `null` + `risk_free_rate_unavailable_for_currency` | — |

**Depuis R11-1b (2026-11-16), la série EUR est quotidienne.** Elle était
`IRLTLT01DEM156N` (taux long OCDE, mensuel), servie à 76 jours d'âge le
2026-11-16 ; mesuré, cette série **est** la moyenne mensuelle de la série
quotidienne (441 mois, écart médian 0,00 pb), et son retard coûtait 53 pb au
p95. Lue sur les 7 derniers jours (le plus long trou depuis 2000 : 6 jours, à
Noël) ; fenêtre vide → `null` + `rate_source_unavailable`, jamais la moyenne
mensuelle en repli. Ne dépend pas de la clé FRED. Mesures :
`docs/phase0/taux-sans-risque-euro.md` §5 à §9. Les chiffres « 3,18 % » ci-dessous
datent du 2026-09-18 et de l'ancienne série.

**La devise des flux, pas celle de la place.** Actualiser des euros à un taux
américain ferait porter au modèle un écart de taux d'intérêt qui n'a rien à
voir avec l'entreprise — 5,01 % contre 3,18 % au 2026-09-18, soit **183 points
de base**.

**Le Bund et pas l'agrégat zone euro**, deux raisons dans cet ordre : la zone
euro n'a pas d'émetteur souverain unique, et l'agrégat `IRLTLT01EZM156N` est
une **moyenne d'émetteurs de crédits différents** — il porte le spread italien
et le spread grec, donc ce n'est pas un taux sans risque ; et il s'arrête à
2026-01 quand la série allemande va à 2026-08. La série doctrinalement juste
est aussi la plus fraîche.

**Pas le €STR, et c'est une question de MATURITÉ.**
`/portfolio/performance` s'en sert pour un excès de rendement **quotidien**,
où un taux au jour le jour est le bon instrument. Un DCF actualise dix ans et
une perpétuité. Les deux usages cohabitent dans le dépôt sans se contredire
parce que chacun nomme son horizon.

**Aucun repli inter-devises.** TM publie en yens : son coût des fonds propres
est `null` avec sa raison, et son bêta et son coût de la dette restent servis.

---

## 4. Le coût de la dette — mesuré, recoupé, jamais remplacé

**Retenu : le taux effectif**, `charges d'intérêts / dette moyenne des deux
bilans qui encadrent l'exercice`. Dette moyenne et non dette de clôture : les
intérêts sont un flux de l'exercice, la clôture un instantané de sa fin. Si le
bilan d'ouverture manque, on retombe sur la clôture **seule** et la base le dit
(`average_of_two_year_ends` / `closing_balance_only`).

**Servi à côté** : les rendements **Moody's Baa et Aaa** (`DBAA`, `DAAA`) déjà
au registre macro, avec la position du taux mesuré dans la fourchette, en
vocabulaire descriptif (`below_aaa_reference_yield`,
`between_aaa_and_baa_reference_yields`, `above_baa_reference_yield`).

**Ils ne le remplacent JAMAIS.** Un rendement d'indice est le coût d'une
**signature**, pas celui de **cette dette** — et c'est le coût d'une dette
qu'on émettrait aujourd'hui, pas de celle qu'on porte. Mesuré : les quatre
taux effectifs du panel d'exemples sont sous le rendement Aaa, parce que ces
dettes ont été contractées avant le cycle de hausse. Substituer le rendement de
marché en silence ferait passer une hypothèse pour une mesure.

**Le repli d'exercice, et la mesure qui l'a imposé.** AAPL a **cessé de taguer
sa charge d'intérêts** après FY2023 (3 933 M$), en la fondant dans « Other
income/(expense), net », alors que sa dette long terme dépasse 85 Md$ en
FY2025. Servir `null` dirait « Apple n'a pas de coût de la dette », ce qui est
faux. Le taux est donc pris sur l'exercice le plus récent qui en porte un, et
**son âge est servi** (`fiscal_year_used`, `years_before_reference`).
**Plafond : trois exercices**, parce qu'au-delà le taux a traversé le cycle
2021-2023 (0 → 5 %) et ne décrit plus le même instrument.

**Sans charge d'intérêts dans les trois exercices** : `null` +
`interest_expense_not_reported_within_lookback`, et le WACC avec. C'est le cas
de **RIO** : `xbrl_facts` écarte délibérément l'IFRS `FinanceCosts`, plus large
que la charge d'intérêts (SAP 2025 : 1 377 contre 492 M€), et aucun autre tag
ne la porte. Six émetteurs sur 24 dans ce cas (CVX, CAT, NEE, WMT, BHP, RIO).

**Porte de sortie explicite** : `?cost_of_debt=0.05`. Le taux mesuré — ici
absent, avec sa raison — reste dans la réponse.

---

## 5. Les poids, et les deux gardes héritées de l'Altman Z

`WACC = E/(D+E)·ke + D/(D+E)·kd·(1−t)`, avec **E à la valeur de marché**
(cours × actions **diluées**) et **D à la valeur comptable**. Une valeur de
marché de la dette demanderait un prix d'obligation par ligne, que nous n'avons
pas ; la supposer égale au nominal est exactement ce que fait la valeur
comptable, **en le disant**.

**Le nombre d'actions est ramené dans la base d'aujourd'hui** :
`actions d'aujourd'hui = actions déposées × Π(splits postérieurs au dépôt)`,
et le facteur est servi. C'est le piège des splits, rencontré pour la
**troisième** fois du dépôt après le module portefeuille et l'Altman Z : dès
qu'un nombre d'actions daté rencontre un prix, le produit est faux du ratio.

**Actions DILUÉES d'abord**, actions en circulation en repli, et la base est
servie (`diluted_weighted_average` / `outstanding_end`) : ce ne sont pas le
même nombre. Un DCF se partage entre tous les porteurs qu'il finira par y
avoir.

**Deux gardes, les mêmes que l'Altman Z d'origine et pour les mêmes raisons** :

1. **devise de cotation = devise de présentation** — aucune conversion (SAP,
   ASML, TM) ;
2. **déposant domestique (10-K)** — un 20-F cote en ADR, dont le ratio n'est
   pas dans les companyfacts (RIO, SHEL, BHP).

**Conséquence mesurée et assumée : la valeur par action n'est servie qu'en
dollars.** La branche euro n'est pas morte pour autant : elle sert le coût des
fonds propres de SAP et d'ASML, et surtout elle empêche la faute qui compte.

**La dette exige ses DEUX jambes.** `resolve_current_debt` tranche d'abord
entre les trois concepts de dette courante — **jamais leur somme**, qui dépasse
le total publié chez 22,5 % des émetteurs qui publient les trois — puis le
résultat s'ajoute au long terme. Long terme + courant ne sont pas deux fois le
courant. Si une jambe manque, **la dette totale est `null`** : « absence de tag
≠ dette nulle », et c'est déjà l'arbitrage du ROIC de `/quality`. Les deux
endpoints doivent refuser aux mêmes endroits.

**Le taux d'impôt est celui de `/quality`**, borné à **[0 ; 50 %]**, écrêtage
visible (`tax_rate_effective`, `applied`, `bounded`), et **aucun taux légal en
substitution** quand le résultat avant impôt est négatif. Un test vérifie
l'**égalité** avec le taux appliqué par le ROIC sur le même émetteur, plutôt
qu'un nombre recopié qui se périmerait en silence.

---

## 6. Le DCF inversé — la lecture par défaut

À partir du cours : `EV de marché = capitalisation + dette comptable −
trésorerie`. Puis on résout, **par bissection** (le motif du solveur XIRR du
dépôt : vingt lignes de stdlib, aucune dépendance de plus), la croissance `g`
du FCFF telle que :

```
EV = Σ(t=1..n) FCFF₀·(1+g)^t / (1+WACC)^t
   + FCFF₀·(1+g)^n·(1+g_term) / (WACC − g_term) / (1+WACC)^n
```

**Croissance CONSTANTE sur la période explicite**, puis perpétuité. C'est ce
qui rend le résultat nommable : « le marché suppose X % par an pendant N ans ».
Un profil qui s'estompe donnerait un nombre qu'on ne saurait pas nommer.

**Période explicite : 5 ou 10 ans**, servie dans `params.horizon_years`, défaut
10. Deux valeurs et pas un intervalle : ce sont les deux conventions de la
littérature, et un 7 ans accepté en silence produirait un chiffre qui ne se
compare à rien. Hors liste → **422 avant tout appel**.

**Trois refus explicites, jamais une borne rendue comme résultat** : FCFF de
base négatif (`non_positive_base_free_cash_flow` — faire croître un flux
négatif n'a pas de sens), `g_term ≥ WACC`
(`terminal_growth_at_or_above_wacc` — la perpétuité diverge), racine hors
[−50 % ; +100 %] (`implied_growth_outside_search_bracket`).

**`history_comparison` est la moitié utile du bloc.** Une croissance implicite
de 18,5 % ne dit rien seule ; à côté des 13,3 % de croissance réelle du flux
libre sur cinq ans, elle dit quelque chose. Les CAGR à 3, 5 et 10 ans du
chiffre d'affaires **et** du flux libre sont servis, avec les écarts en points.
Un CAGR dont la base ou l'arrivée est négative est `null` — une croissance
composée n'y est pas définie.

---

## 7. Le DCF direct FCFF — trois scénarios, hypothèses servies et modifiables

`FCFF_t = CA_t × [marge × (1 − t) + D&A/CA − capex/CA]`, `CA_t = CA₀ × (1+g)^t`.

| hypothèse | central | bas | haut | surchargeable |
|---|---|---|---|---|
| croissance du CA | CAGR 5 ans | −3 pt | +3 pt | `revenue_growth` |
| marge opérationnelle | exercice de référence | −2 pt | +2 pt | `operating_margin` |
| capex / CA | moyenne 5 exercices | +1 pt | −1 pt (plancher 0) | `capex_pct_of_revenue` |
| D&A / CA | exercice de référence | = | = | — |
| croissance perpétuelle | paramètre | = | = | `terminal_growth` |

La règle qui fabrique chaque hypothèse est servie dans `assumption_rules` :
**un scénario dont on ne sait pas comment il a été fabriqué n'est pas un
scénario, c'est un chiffre.**

**Aucun écrêtage d'absurdité** — un CAGR de +67 % (NVDA) sort tel quel, comme
les Z″ à −5 000 000 de `/quality`. **Une seule borne, et ce n'est pas une
heuristique** : le capex a un plancher à zéro, parce qu'un capex négatif n'est
pas un capex faible, c'est un encaissement, et la formule le compterait comme
une ressource.

**La croissance perpétuelle est plafonnée par le taux sans risque servi**, et
le plafonnement se voit (`capped_by_risk_free`). Au-delà du souverain long, la
perpétuité fait croître l'entreprise plus vite que l'économie qui la porte,
indéfiniment. Défaut : 2 %, l'inflation de long terme visée par la Fed et la
BCE — une **hypothèse**, servie comme telle.

`margin_of_safety_pct` est l'écart **arithmétique** entre la valeur du modèle
et le cours. Rien d'autre — **mais il n'est servi que si les deux termes sont
dans la MÊME devise**, et c'est une garde explicite depuis le 2026-10-04.

La valeur par action sort de comptes libellés en devise de **PUBLICATION** ; le
cours est en devise de **COTATION**. Les deux diffèrent réellement (RIO.L cote
en pence et publie en dollars). Le payload dit donc maintenant **les deux
unités, là où elles sont divisées** :

| champ | ce qu'il dit |
| --- | --- |
| `value_per_share_currency` | la devise de la valeur du modèle (= celle des comptes) |
| `price_currency` | la devise du cours, par scénario |
| `margin_of_safety_reason` | pourquoi l'écart n'est **pas** servi, quand il ne l'est pas |

**Trois refus, disjoints, et leur précédence est servie et non devinée :**

1. **`price_unavailable`** — ni cours ni devise de cotation. Une donnée manque ;
   ce n'est pas un défaut d'unité. Ce refus passe **avant** les deux autres,
   comme il le fait déjà dans `capital_structure` : deux absences différentes ne
   se confondent pas.
2. **`quote_currency_is_a_minor_unit_of_presentation_currency`** — `GBp`/`GBX`
   vers `GBP`, `ZAc` vers `ZAR`, `ILA` vers `ILS`. Ce qui manque est une
   **division par cent**, facteur constant et connu : **ni taux, ni date**.
3. **`quote_currency_differs_from_presentation_currency`** — tout le reste. Ce
   qui manque est un **taux daté et sourcé**.

**Aucune conversion n'est faite.** Un facteur de sous-unité **n'est pas** un taux
de change, et les confondre est la faute mesurée par `docs/pence-total-return.md`
(+50,8 % de rendement total servi au lieu de +112,2 % sur RIO.L). D'où la
séparation des refus 2 et 3 : un appelant doit pouvoir distinguer « il me manque
un taux » de « il me manque une division par cent ».

La décision sur **quel** taux, le jour où la conversion s'écrira, est déjà prise,
datée et sourcée — comme la prime de risque de la règle 1 : **`docs/devise-dcf.md`**,
mesurée dans `docs/phase0/devise-dcf.md`. En résumé : **taux moyen de l'exercice
pour les flux, taux de clôture pour les positions** (recoupé à 0,21 % et 0,03 %
sur les 54 périodes que Diageo publie dans les deux devises), et les capitaux
propres comptables ne sont **pas** traduisibles (`RetainedEarnings` à +45,86 %
du meilleur candidat).

---

## 8. Le besoin en fonds de roulement est MESURÉ et servi, hors du flux par défaut

> **Cette section disait « le besoin en fonds de roulement n'est pas dans le
> flux », et chacune de ses prémisses est devenue fausse.** Réécrite le
> 2026-10-04. Le chemin précédent est conservé ci-dessous parce qu'il explique
> *pourquoi* le refus avait raison tant qu'il a duré.

`accounts_payable` **est arrivé** avec back #115 (chaîne capex complète +
dettes fournisseurs). Les **trois** jambes du BFR sont donc servies —
`accounts_receivable`, `inventory`, `accounts_payable` — et le poste qui
bloquait tout n'existe plus.

**Le ΔBFR est aujourd'hui mesuré, chiffré et servi, dans les deux modes**, et
`include_working_capital=true` le fait entrer dans le flux. `params.flow_definition`
nomme **toujours** celle des deux définitions qui a servi —
`fcff_excluding_working_capital_change` ou `fcff_including_working_capital_change` :
**ne jamais comparer deux réponses sans lire ce champ.** Le drapeau entre dans la
clé de cache, sans quoi une réponse « ΔBFR inclus » serait resservie pendant
15 minutes à un appelant qui ne l'a pas demandé, sous le même nom de champ.

**Le défaut reste FAUX, et il est mesuré** (`docs/phase0/working-capital-univers.md`,
sonde `scripts/measure_working_capital_universe.py`, bulk `companyfacts` du
2026-10-03) : le ΔBFR n'est calculable que pour **49,8 %** des émetteurs dont le
FCFF l'est (667 sur 1 339), donc en faire le défaut ferait porter au même nom de
champ **deux définitions selon la couverture**. Les cinq dénominateurs sont posés
un par un dans le document de mesure : 5 732 CIK lus → 4 433 à bilan classé →
1 339 à FCFF calculable → 667 avec ΔBFR → 610 à FCFF positif. **49,8 % et les
56,2 % de profondeur à dix exercices n'ont PAS le même dénominateur** (le second
compte sur 667, pas sur 1 339).

**Ce que le terme déplace, mesuré sur 610 émetteurs** : médiane **−10,5 %**
(Q1 −34,8 %, Q3 +1,9 %), et **67,9 %** sont déplacés de plus de 10 %. Chez
Caterpillar le déplacement est de **−20,88 %**, soit **×5,96** celui d'Apple.

**Le sens du biais est servi comme une MESURE, pas comme une phrase** —
`excluded_flow_overstates_free_cash_flow` / `..._understates_...` — parce qu'un
trou nommé sans son sens laisse croire que l'erreur est symétrique : pour une
société en croissance dont le BFR augmente, exclure le ΔBFR **surestime** le flux
libre, donc **surestime** la valeur du DCF direct et **sous-estime** la croissance
implicite du DCF inversé ; pour une société financée par ses fournisseurs, le
biais est inverse.

**Quand le ΔBFR est demandé et qu'un exercice ne l'a pas, le flux de cet exercice
est `null`** — jamais un retour silencieux à l'autre définition.
`fiscal_years_with_working_capital_change` et son pendant `..._without_...` disent
quels exercices en portent un. **Deux refus, et leur précédence est servie** :
`working_capital_change_unavailable_for_fiscal_year` (la donnée manque) passe
**avant** `working_capital_change_not_in_flow` (le défaut l'a exclu) —
`reason_precedence = "data_absence_outranks_flow_decision"`. Un appelant qui
testerait seulement le second n'obtiendrait rien chez les émetteurs sans ΔBFR.

**Un chiffre refusé, et c'est le plus important de la section** : « une conclusion
bascule sur 24,0 % du panel coté » **a été servi sans aucune mesure, et il est
retiré** (avec les 10,3 % et 13,4 % qui l'accompagnaient). « Bascule » exige un
cours, donc les deux DCF complets, un bêta régressé et un taux sans risque par
émetteur : hors budget, et un panel choisi ne mesure pas un univers. Le seul
critère de bascule sans cours est servi, **nommé pour ce qu'il est** :
`flow_sign_changes`, **9,3 %** des 667 — **à ne pas lire comme « une conclusion
bascule »**.

### Ce que disait cette section, et pourquoi elle avait raison alors

Tant qu'`accounts_payable` manquait, le ΔBFR n'était **ni calculé ni approximé
sur les deux postes disponibles** : un ΔBFR à sens unique ressemble trait pour
trait à un ΔBFR complet, et c'est la famille de faute que ce dépôt refuse
partout. L'ordre de grandeur alors mesuré chez AAPL — variation de
(créances + stocks) de **+4 799 M$** entre FY2024 et FY2025, soit **4,3 %** d'un
FCFF de 111 264 M$ — était le **majorant** du terme manquant, pas le terme : ce
n'était donc pas lui qui décidait, et c'est exactement pourquoi l'exclure en le
disant valait mieux que l'approximer.

---

## 9. Un défaut de tag SERVI, pas corrigé — `capex_coherence`

Mesuré sur EOG : la chaîne `capex` retient
`PaymentsToAcquireOilAndGasProperty` (**269 M$**, acquisitions de gisements) et
rate `PaymentsToAcquireOilAndGasPropertyAndEquipment` (**6 115 M$**,
investissement de développement), absent de la chaîne. Le capex servi vaut
**6 %** des amortissements, et le FCFF sort à 9 190 M$ au lieu de 3 344 M$.

**Rien n'est corrigé.** Une chaîne de concepts est une hiérarchie de sens
mesurée ; la changer déplace `/fundamentals/long`, `/quality` et les 7 007
lignes du bulk et impose un bump de cache. Le faire sur **un** émetteur mesuré
est exactement ce que la doctrine interdit. C'est un point ouvert, avec sa
procédure de fermeture (Phase 0 §7).

**Mais l'écart est servi**, parce qu'un écart silencieux est une omission
silencieuse. `free_cash_flow.capex_coherence` porte le ratio capex /
amortissements et sa position en vocabulaire descriptif, recopiée dans
`dcf_fcff` où la valeur par action se lit. Le critère n'est pas une heuristique
d'absurdité : **une entreprise en activité ne peut pas durablement investir
moins que ses amortissements.** Sur les huit émetteurs à DCF inversé servi, un
seul cas franc — celui dont le tag est en cause.

---

## 10. Banques et assureurs : `not_applicable`, jamais un chiffre

Un émetteur sans aucun point `assets_current` ni `liabilities_current` sort en
`not_applicable` avec **la constante de `/quality`**,
`not_applicable_to_unclassified_balance_sheet`, sur **tout** le payload : ni
WACC, ni FCFF, ni DCF. Une seconde constante, même égale en valeur, divergerait
un jour.

Le critère est **dans la DONNÉE, pas dans un code SIC** : sur le panel, il
attrape JPM, BAC, MS et MET, mais aussi **DE (Deere)**, qui consolide une
captive de financement et présente un bilan non classé comme une banque. Un
classement par secteur aurait nommé « banque » un fabricant de tracteurs, ou
l'aurait raté.

---

## 11. Forme de la réponse, cache, MCP

**Enveloppe `{source, data, symbol, family}`**, `source: "edgar"` — les séries
comptables commandent tout le reste, et **l'origine de chaque terme est dans le
payload**, ce qu'un champ unique ne saurait de toute façon pas porter.

**Ces deux routes ne passent PAS par `try_sources` / `ROUTING_POLICY`**, comme
`/volatility` et `/risk-metrics` avant elles, et pour la même raison : il n'y a
pas de chaîne de sources à essayer. Le payload assemble quatre entrées qui
jouent des rôles différents et ne se remplacent pas. Un plan de routing dirait
« essaie edgar, sinon fmp », ce qui n'a aucun sens ici.

**`status` se lit AVANT `value`** sur chaque terme, et `null` n'est jamais
zéro. Cinq statuts : les quatre de `/quality` que ce module peut produire
(`computed`, `missing_inputs`, `undefined`, `not_applicable` — `partial` est
propre au Piotroski) plus **`assumption`**, réservé aux valeurs POSÉES.

**Cache `valuation`, 15 minutes**, avec **la date de séance ET tous les
paramètres dans la clé** :

- sans la date de séance, une réponse traverserait la nuit ;
- **la date de séance ne suffit pas** : elle ne bouge pas de la journée, et une
  valorisation calculée à l'ouverture serait resservie à la clôture sur le
  cours de l'ouverture — une valeur par action et une marge de sécurité fausses
  de l'amplitude de la séance, sans rien pour le dire ;
- sans les paramètres, un `horizon_years=5` servirait la réponse d'un
  `horizon_years=10` demandé une minute plus tôt. C'est la leçon de
  `benchmark` dans la clé de `risk-metrics`.

La date de séance est celle de **New York**, calculée **sans aucun appel** :
c'est la gate `_require_us_coverage` qui autorise le raccourci, et c'est ce qui
permet au cache de trancher **avant** le premier fetch.

**Deux outils MCP** : `ticker_cost_of_capital` et `ticker_dcf`, descriptions
écrites à la main, qui disent en toutes lettres que ce sont des **modèles sous
hypothèses servies** et **jamais un prix à atteindre**. Toutes deux entrent
dans `US_ONLY_TOOLS`. Compteur au moment d'écrire : 59 → **61** (1 + 31 + 29),
vérifié par `grep -c "@server.tool()"` — **à revérifier dans le code après
merge**, jamais recopié depuis ici.

---

## 12. Tests

`tests/test_dcf.py`, **79 tests, hors réseau**, sur les fixtures réelles
d'AAPL, EOG, RIO, SAP et JPM (`tests/fixtures/dcf/` +
`tests/fixtures/{xbrl,quality}/`), figées par
`python -m scripts.extract_dcf_fixtures`.

Ce qu'ils verrouillent, par famille :

- **l'actualisation**, recalculée par une somme géométrique indépendante
  (435,81208359463767 + 1 010,3998063889699 = 1 446,2118899836075) ;
- **l'aller-retour** actualisation ↔ croissance implicite, à 1e-8, sur quatre
  croissances ;
- **les deux monotonies** du DCF inversé (le cours, le taux) et les quatre de
  la grille de sensibilité ;
- **la cellule centrale de la grille reproduit exactement les valeurs
  servies** — sinon la grille parlerait d'un autre modèle ;
- **les bornes d'impôt**, par **égalité avec le ROIC de `/quality`** sur le
  même émetteur, pas par un nombre recopié ;
- **la dette** : les trois concepts courants jamais sommés, le total publié qui
  gagne, une jambe absente qui n'est pas une jambe nulle ;
- **le repli d'exercice du coût de la dette** sur le cas mesuré (AAPL, FY2023,
  deux ans avant la référence) et son plafond ;
- **le piège des splits**, dans les deux sens (avant / après le dépôt) ;
- **le WACC d'AAPL recalculé à la main** depuis les montants du 10-K FY2025
  recopiés en clair, plus une valeur figée (9,49 %) pour qu'une dérive se voie ;
- **`accounts_payable` absent de `CONCEPTS`** — le test verrouille la CAUSE, et
  cassera le jour où le concept entrera, forçant à rouvrir le ΔBFR ;
- **aucun mot de recommandation dans le payload**, sur les deux payloads des
  cinq émetteurs, `not_applicable` compris. La recherche est **par frontière de
  mot** et non par sous-chaîne : la méthode de Damodaran parle de « rachats »
  d'actions, et un test par sous-chaîne pousserait à réécrire une description
  exacte pour contenter un test ;
- **les routes** : 404 `out_of_coverage` sur `AIXA.DE` avant tout réseau, 422
  sur `horizon_years=7`, 422 sur une prime écrite en points, surcharge de la
  prime qui traverse la route jusqu'au payload ;
- **la clé de cache** : date de séance et paramètres, et quatre clés distinctes
  pour quatre appels distincts.

Suite complète : **2 020 → 2 099 tests**, 151 skippés, **aucune régression**.

---

## 13. Limites connues

1. **Couverture du WACC : 50 % du panel de 30** (62,5 % des bilans classés), et
   du DCF inversé **27 %**. Les motifs sont tous nommés dans le payload et
   comptés en Phase 0 §3 — ce sont des limites de couverture **amont**
   (`xbrl_facts`), pas des refus de ce module.
2. **La valeur par action n'existe qu'en dollars** (§5).
3. **Le capex d'un producteur d'énergie est sous-tagué** (§9) — servi,
   signalé, non corrigé.
4. **XOM sert un payload `/fundamentals/long` vide**, et la raison servie par ce
   module (`bilan non classé`) est alors inexacte. À diagnostiquer en amont.
5. **Croissance constante sur la période explicite**, pas de profil dégressif
   (§6).
6. **`price_date` vient de `regularMarketTime`** : en séance, le cours servi est
   celui du moment, pas une clôture. Le TTL de 15 minutes borne l'écart, et
   `market_state` est dans le payload.
