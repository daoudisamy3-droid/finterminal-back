# Phase 0 — D165 : un nombre d'actions de clôture qui s'est arrêté, et le repli qui ne se déclenche pas

Rejouable :

    python -m scripts.measure_actions_arretees --archive mesures/companyfacts.zip

Résultats figés : `docs/phase0/actions-cloture-arretees.json`.

## Le défaut

Relevé au MCP le 2026-12-13 : `BSX` (suivie) n'a aucun multiple
(`no_period_end_share_count`). `share_count_concept` garde le nombre de clôture
dès qu'il couvre la moitié des exercices de la moyenne diluée (13 sur 19), même
quand la série s'arrête en 2019. Le multiple courant cherche l'exercice 2025 et
ne trouve rien. Le repli sur la moyenne diluée existe, et sert déjà 869
émetteurs (D32), mais ne regarde le dernier exercice que pour les actions
émises (D160).

Ce que D32 a mesuré sur ce repli : 29,5 % de ses bases à plus de 10 % du nombre
d'actions du jour. Étendre le repli sans témoin étendrait ce défaut.

## Le protocole, fixé AVANT la lecture

**Population.** Le périmètre approché de D31-0 (`read_scope` : symbole principal
de chaque CIK de `company_tickers.json`, présent dans l'archive du 2026-11-23).
`Y` = dernier exercice de `net_income` / `stockholders_equity`, comme
`_current_market_value`. Un émetteur y entre si `share_count_concept` rend
aujourd'hui le nombre de clôture sans raison, que ce nombre manque en `Y`, et
que la moyenne diluée existe en `Y`, positive, d'un rapport domestique. Son
retard = `Y` moins le dernier exercice de la série de clôture ; distribution
donnée.

**Grandeurs.** `D` : moyenne diluée de `Y`. `C` : page de garde du rapport annuel
de `Y` (`dei:EntityCommonStockSharesOutstanding`, datée de 1 à 150 jours après
la clôture, un seul nombre sur les rapports concernés ; deux nombres ou aucun =
pas de témoin). `E` : nombre de clôture, sur les exercices où il existe.

**Le juge `J`** : la page de garde du **premier 10-Q** déposé après le rapport
annuel (et dans les 240 jours), un seul nombre. C'est le compte suivant de la
société, d'un autre dépôt que `C`. Sans `J`, l'émetteur est non jugé, et compté.
Un fractionnement entre les deux dépôts compte comme une erreur : le défaut joue
contre la règle, pas pour elle.

**Les règles à l'épreuve**, de la plus large à la plus étroite :

- **R1** : le repli dès que le nombre de clôture manque en `Y`.
- **R2** : R1, et `C` existe et confirme `D` à **10 %** près.
- **R3** : R2, et l'émetteur a au moins 3 exercices portant `E` et `D`, dont
  au moins 90 % à 10 % près l'un de l'autre.

10 % est la bande de D20-2, D31-0 et D32.

### Critères

- **K0** : au moins **30** émetteurs jugés sous la règle.
- **K1, le multiple courant** : `D` à 10 % près de `J` chez au moins **90 %** des
  émetteurs jugés.
- **K2, l'histoire** : la base se choisit une fois par émetteur, donc le repli
  remplace aussi les années où `E` existait. Sur toutes les paires (`E`, `D`) des
  émetteurs couverts, au moins **90 %** à 10 % près. Pour R3 le critère est
  presque vrai par construction : il n'y prouve rien, K0 et K1 la jugent.
- **K3** : `BSX` est couvert par la règle, et juste.

Pour R2, K1 compare deux pages de garde successives à travers `D` : ce qu'il
éprouve est la stabilité du compte d'un dépôt au suivant, pas la qualité de la
moyenne diluée, que la condition sur `C` a déjà vérifiée titre par titre.

**Témoin, sans effet sur la décision** : la même part juste (`E` contre `J`) chez
les émetteurs dont le nombre de clôture existe en `Y`, donc la base servie
normalement.

**Décision** : la première règle, dans l'ordre R1, R2, R3, qui tient K0 à K3
entre dans `share_count_concept`, avec une raison à elle. Les émetteurs qu'elle
ne couvre pas gardent leur `null`. Aucune ne tient : rien dans `app/`. Jamais la
page de garde servie à la place du nombre d'actions.

## Résultats (lus le 2026-12-13, archive du 2026-11-23)

Protocole et sonde poussés avant la lecture. Périmètre : 6 931 émetteurs, aucun
illisible. **Population : 96**, retard d'un exercice pour 33, de cinq ou plus
pour 31 ; 29 sans juge, 31 sans page de garde. (`OZSC` y entre avec un retard de
−1 : son nombre de clôture porte un exercice de plus que ses comptes.)

| règle | couverts | jugés | K1 : justes | K2 : paires à 10 % | BSX | K0 | K1 | K2 | K3 |
|---|---|---|---|---|---|---|---|---|---|
| R1 toujours | 96 | 67 | 44, **65,7 %** | 617/798 = 77,3 % | juste | oui | non | non | oui |
| R2 page de garde | 50 | 48 | 42, **87,5 %** | 442/515 = 85,8 % | juste | oui | non | non | oui |
| R3 et histoire | 25 | 23 | 20, **87,0 %** | 271/277 = 97,8 % | juste | **non** | non | oui | oui |

**Aucune règle ne tient : rien dans `app/`.** `BSX` garde son `null`, alors que
sa moyenne diluée (1 494,5 M) est à 0,7 % de la page de garde du 10-K (1 483,9 M)
et à 0,5 % de celle du 10-Q suivant (1 486,4 M). Le servir parce qu'il tombe
juste serait une liste d'émetteurs à la main.

Les six erreurs de R2 (`D` rapporté à `J`) : `ITT` 0,894, `QUIK` 0,891, `FXE`
0,900 et `SLM` 1,118 sont au bord de la bande ; chez `CWBC` (0,703) et
`OKUR` (0,335) le compte bondit d'un dépôt au suivant (cause non cherchée).

### Constat hors du critère

Le **témoin** rate aussi la barre : le nombre de clôture que nous servons
normalement n'est à 10 % du compte suivant que chez 2 776 émetteurs sur 3 421,
**81,2 %**. Le seuil de 90 % exige donc du repli plus que de la base ordinaire.
C'est vu après lecture : cela n'autorise pas à baisser le seuil ici. Une règle
jugée contre ce témoin se mesure sur une population non lue (D166).

Les historiques de `BSX` antérieurs à 2020 sont bien servis (dix P/B) : seuls le
multiple courant et les exercices depuis 2020 manquent.
