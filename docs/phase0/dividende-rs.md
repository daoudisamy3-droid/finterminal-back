# Phase 0 de la dette D14 — le dividende de RS après 2014

**Protocole écrit et commité le 2026-11-16, avant toute lecture des companyfacts
de RS.** La sonde est `python -m scripts.measure_dividende_rs` ; ses critères
sont fixés ici et ne bougent plus une fois la lecture faite.

## 1. Le constat

Relu au MCP le 2026-11-16 à 12:25 UTC (`ticker_shareholder_returns("RS", 13)`) :

| exercice | `dividends_paid` servi | rachats bruts servis |
|---|---|---|
| 2013 | 96 900 000 | — |
| 2014 | 108 700 000 | 50 000 000 |
| 2015 à 2025 | **`null` sur les onze** | servis sur dix (pas 2016) |

`cik` servi `0000861884`, `cik_source.origin` `company_tickers_json`, non
substitué, taxonomie `us-gaap`, devise `USD`. Résultat net, fonds propres et
rachats vont jusqu'en 2025 : seul le dividende s'arrête. `payout_ratio`,
`dividend_yield`, `shareholder_yield` et `fcf_dividend_coverage` sortent
`missing_inputs` sur 2015-2025, et la croissance durable de R10 aussi.

Le concept `dividends_paid` de `app/services/xbrl_facts.py` lit, en `us-gaap`,
la chaîne `PaymentsOfDividends` → `PaymentsOfDividendsCommonStock` →
`PaymentsOfOrdinaryDividends`. Hypothèse de la dette, **non vérifiée** :
l'émetteur a changé de tag vers un concept que cette chaîne ne porte pas.

## 2. Pourquoi la mesure ne se fait pas depuis le MCP

`ticker_fundamentals_long` ne sert que les tags retenus par la chaîne : un tag
hors liste y est invisible par construction. Il faut lire les companyfacts
entiers (`https://data.sec.gov/api/xbrl/companyfacts/CIK0000861884.json`), et la
SEC refuse un client sans contact déclaré dans l'en-tête — mesuré le 2026-11-15
au lot 12-0 sur le poste. Le contact vit dans `SEC_EDGAR_USER_AGENT`, que ce
réveil ne lit pas (pas de `.env`). On n'en invente pas un.

## 3. Ce que la sonde lit et fige

1. Les companyfacts du CIK `0000861884`, une lecture.
2. Dans `us-gaap` et `ifrs-full`, **tous les concepts dont le nom contient
   « Dividend »** (casse ignorée), sans liste préalable.
3. Pour chacun : `label`, `description`, et sa série annuelle en `USD` lue par
   **`xbrl_facts.series_for_tag` de l'application** (rapports annuels seuls,
   durée de 350 à 400 jours, dernier dépôt gardé) — la même règle que ce que
   l'API sert, pas une copie.
4. Pour les trois tags de la chaîne actuelle, en plus : le compte des lignes
   **brutes** datées de 2015 ou après, toutes formes et toutes durées
   confondues, et leur répartition par formulaire et par durée.

Le figé (`docs/phase0/dividende-rs-brut.json`) porte ces seules lignes, pas les
companyfacts entiers (plusieurs Mo).

## 4. Les critères, fixés avant la lecture

Fenêtre visée : les **onze exercices 2015 à 2025**.

- **K0 — le défaut est-il dans le filtre ou dans la liste ?** Si l'un des trois
  tags de la chaîne actuelle sert une valeur annuelle sur un exercice de la
  fenêtre, la liste n'est pas en cause : le défaut est ailleurs (déduplication,
  devise), la dette change de nature et rien n'est ajouté. Si la chaîne porte
  des lignes brutes 2015+ qu'aucun filtre annuel ne laisse passer, c'est le
  filtre qu'il faut regarder, pas la liste.
- **K1 — un candidat.** Un tag dont le nom commence par `Payments` (un FLUX de
  trésorerie : le concept est le dividende VERSÉ, pas déclaré) et qui couvre
  **au moins 9 des 11 exercices** de la fenêtre.
- **K2 — il se chaîne.** Sur les exercices où le candidat ET la série servie
  (2008-2014) ont tous deux une valeur, l'écart relatif est **≤ 0,5 %** sur
  chacun. Sans exercice commun, le candidat se recoupe au dividende DÉCLARÉ du
  même exercice (`DividendsCommonStockCash`, sinon `DividendsCommonStock`) :
  écart **≤ 5 %** (un trimestre de décalage entre déclaré et versé) sur
  **au moins 8** exercices de la fenêtre.

Verdicts, exclusifs :

| verdict | condition | suite |
|---|---|---|
| `chain_already_covers` | K0 : la chaîne sert déjà 2015+ | la dette change de nature, rien n'est ajouté |
| `chain_rows_filtered_out` | K0 : lignes brutes 2015+ sur la chaîne, aucune annuelle | lire le filtre, pas la liste |
| `add_tag` | K1 et K2 tiennent | le tag entre en queue de la chaîne `us-gaap` de `dividends_paid`, dans une PR à part, avec un test sur ce figé |
| `candidate_does_not_chain` | K1 tient, K2 tombe | rien n'est ajouté ; les écarts sont publiés |
| `declared_only` | seul un dividende DÉCLARÉ couvre la fenêtre | **jamais substitué** (règle du concept : jamais un chiffre voisin) ; question écrite pour Daoudi |
| `none` | aucun concept « Dividend » ne couvre la fenêtre | hypothèse restante nommée : un fait tagué seulement avec une dimension est absent des companyfacts |

La sonde sort en **3 sans rien écrire** si `SEC_EDGAR_USER_AGENT` manque ou si
la SEC ne répond pas en 200 : un refus réseau ne doit jamais se lire « aucun
dividende ».

## 5. Lancer

Depuis la racine du dépôt, sur le poste où `.env` porte `SEC_EDGAR_USER_AGENT` :

```
.venv/Scripts/python -m scripts.measure_dividende_rs --fetch
```

puis committer `docs/phase0/dividende-rs-brut.json` et
`docs/phase0/dividende-rs.json`. Le réveil suivant remplit le §6.

## 6. Résultats

Lu le **2026-11-22 à 21:02 UTC** depuis le pilote local
(`--fetch`, figé dans `dividende-rs-brut.json`, mesure dans `dividende-rs.json`).

**Verdict : `chain_rows_filtered_out`.** Six concepts « Dividend » en `us-gaap`,
aucun en `ifrs-full`. Aucun ne sert une valeur annuelle sur 2015-2025 ; la
chaîne (`PaymentsOfDividendsCommonStock`) porte **91 lignes brutes 2015+,
toutes en 10-Q** et toutes hors de la bande annuelle : 55 trimestres (89 à
92 jours), 19 semestres, 17 cumuls de neuf mois. Sa dernière ligne de 10-K
est celle déposée le 2015-02-26 (exercice 2014) ; sa dernière ligne tout court
est un 10-Q du 2024-08-01. Aucun candidat `Payments*` (K1 tombe partout), et le
dividende déclaré (`DividendsCommonStockCash`) s'arrête lui aussi en 2014.

**Le filtre est juste.** `series_for_tag` ne garde que les rapports annuels sur
350 à 400 jours : un trimestre ou un cumul de neuf mois n'est pas un exercice,
et additionner des 10-Q sans le quatrième trimestre fabriquerait un chiffre. Le
défaut n'est donc ni dans la liste ni dans le filtre : il est **en amont des
companyfacts**, ce que le §7 établit.

## 7. Où le chiffre est passé — les instances XBRL des 10-K

Le verdict ci-dessus appelait à « lire le filtre » ; l'ayant lu juste, la suite
est de lire ce que les 10-K déposent vraiment. Les companyfacts ne servent que
les taxonomies standard (`us-gaap`, `ifrs-full`, `dei`) : **un tag propre à
l'émetteur y est absent par construction.** La sonde lit donc l'instance XBRL
de chacun des 11 rapports annuels déposés depuis 2016
(`--fetch-10k`, figé dans `dividende-rs-10k.json`, lu le 2026-11-22 à 21:04 UTC),
avec la même règle que l'application : durée de 350 à 400 jours, **sans
dimension**.

| exercice | `rs:PaymentsOfOrdinaryDividendsCommonStockAndDividendEquivalents` |
|---|---|
| 2013 (comparatif du 10-K 2015) | 96 900 000 — servi aujourd'hui : 96 900 000, écart **0** |
| 2014 (comparatif des 10-K 2015 et 2016) | 108 700 000 — servi : 108 700 000, écart **0** |
| 2015 | 120 100 000 |
| 2016 | 120 400 000 |
| 2017 | 132 000 000 |
| 2018 | 145 300 000 |
| 2019 | 151 300 000 |
| 2020 | 164 100 000 |
| 2021 | 177 000 000 |
| 2022 | 217 100 000 |
| 2023 | 238 100 000 |
| 2024 | 249 700 000 |
| 2025 | 254 700 000 |

**Cause établie :** à partir de son 10-K de l'exercice 2015, Reliance a
remplacé `PaymentsOfDividendsCommonStock` par un tag maison qui ajoute les
« dividend equivalents » (versés sur les actions gratuites non acquises). Il
couvre **11 exercices sur 11** de la fenêtre, et se chaîne **à l'écart nul**
sur les deux exercices servis : il passerait K1 et K2 s'il était visible. Le
dividende déclaré (`us-gaap:DividendsCommonStockCash`) est encore déposé dans
les 10-K 2024 et 2025, mais **seulement avec une dimension** (le membre des
résultats non distribués du tableau des capitaux propres), donc absent des
companyfacts lui aussi — et jamais substituable de toute façon.

**Ce que ça décide.** Aucun tag `us-gaap` ne peut être ajouté à la chaîne : la
règle du §4 (`add_tag`) ne s'applique pas, et `null` reste la valeur servie,
**à juste titre** — la source que l'application lit ne porte pas le chiffre.
Le servir exige une autre lecture que les companyfacts : l'instance XBRL du
10-K, tag maison compris. C'est une conception (quels tags maison accepter,
par quelle règle de chaînage, pour combien de titres), donc une ligne à part,
**D14-b**, dont la Phase 0 mesure d'abord l'étendue : combien de titres servis
voient une chaîne standard s'arrêter après des années servies.

Relancer : `.venv/Scripts/python -m scripts.measure_dividende_rs --fetch` puis
`--fetch-10k` (onze instances, une minute environ ; sortie en **3** sans rien
écrire si le contact SEC manque ou si une lecture ne répond pas en 200).
