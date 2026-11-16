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

*(vide : la lecture n'a pas eu lieu.)*
