# D275 — deux points sur trois

Mesuré le 2026-12-25. Le troisième point — la quantité d'avant-division croisée
avec un prix de sortie déjà ajusté — **reste ouvert** et appartient au câblage
de **D239** : `fund_snapshot` est une fonction *pure* qui reçoit propositions,
positions et valorisations, et ne voit aucun plan de division. Lui en donner un
est le lot D239, qui exige en outre de compter les lignes réellement touchées.
Un test (`test_le_troisieme_point_reste_OUVERT`) fige ce constat pour qu'on ne
lise pas la livraison des deux autres comme celle de celui-ci.

Point vérifié au passage : **le livre fictif est vide** (`fund_book` sert
`lines: 0`), donc la troisième étape de D239 — décider du sort des
`fund_valuation` déjà écrites — est sans objet. C'est bien le bon moment.

## Point 1 — la commission était comptée DEUX FOIS dans le plancher du coût

```python
floor_eur = (observed or 0.0) + (schedule["total_eur"] or 0.0)
```

`schedule["total_eur"]` vaut `commission + conversion + taxe`, et `observed`
**est** la commission payée sur l'ordre. Les additionner compte le même poste
deux fois. Le compte en trop vaut exactement **`min(payée, barémée)`** :

| CA du mois | ordre | payée | barémée | en trop |
|---:|---:|---:|---:|---:|
| 0 | 1 000 € | 1,00 | 0,00 | **0,00** |
| 99 000 € | 1 000 € | 1,00 | 0,00 | **0,00** |
| 99 000 € | 5 000 € | 1,00 | 10,00 | 1,00 |
| 100 000 € | 10 000 € | 10,00 | 20,00 | **10,00** |
| 150 000 € | 50 000 € | 100,00 | 100,00 | 100,00 |
| 500 000 € | 100 000 € | 200,00 | 200,00 | **200,00** |

**Sous les 100 000 € de chiffre d'affaires mensuel, `COMMISSION_UNDER` vaut 0,
donc la somme était juste PAR ACCIDENT.** Le défaut est latent sur ce compte et
mord quand le portefeuille grossit — c'est pourquoi aucun test ne l'avait vu.

### Il inversait la garantie écrite trois lignes plus haut

> « La **borne basse** du coût complet […] ne peut que monter. Donc `true` se
> conclut, `false` jamais. »

Un plancher **surestimé** rend `limit_exceeded: true` concluable **sous** la
limite. Le cas existe, mesuré : **150 000 € de CA, un ordre de 50 000 €,
200 € observés → 1,1000 % servi contre 0,9000 % réel.** Un dépassement affirmé
alors que le coût est sous la limite de 1 %. La phrase devenait donc fausse dans
les deux sens.

**Le correctif** : `max(observée, barémée) + le reste`. `max` et non une moyenne
ni un choix — les deux chiffres bornent chacun le **même** poste par en dessous
(l'un est ce qui a été payé, l'autre ce que le barème réclame), donc leur
maximum le borne aussi, et le plancher ne peut toujours que monter.
`total_excluding_commission_eur` est **servi** à côté de `total_eur` : le
plancher se vérifie depuis le payload, comme les trois composantes de la
liquidité nette. `ORDER_TICKET_SHAPE_VERSION` passe **5 → 6**.

## Point 2 — le stop-loss est en PRIX NATIF, `realized_return` est en EUROS

`stop_loss_basis` servait déjà `price_excluding_fees` : **les frais étaient
nommés, la devise ne l'était pas.** C'est l'autre moitié de la même phrase. Or
`realized_return` (`fund_scorecard.py`) est en euros, change compris — les deux
« rendements » du livre n'ont donc pas la même base.

Mesuré sur la bande de change **réelle** du portefeuille (17 taux, 3,37 %
d'amplitude) : une ligne américaine qui touche le stop à **−15,00 % en natif**
rend en euros

| change | rendement en euros | écart au stop |
|---|---:|---:|
| dollar en baisse (0,8468 → 0,8753) | **−12,1392 %** | **+2,8608 pt** |
| dollar en hausse (0,8753 → 0,8468) | **−17,7676 %** | −2,7676 pt |
| inchangé | −15,0000 % | 0,0000 |

Donc une ligne peut toucher le stop sans avoir perdu 15 % en euros, et l'inverse.

**Le stop n'est PAS converti**, et c'est délibéré : le poste a été pris sur un
prix, le stop se lit sur ce prix, et un stop en euros se déclencherait sur un
mouvement de change qui ne dit rien de l'entreprise. **On nomme la base, on ne
change pas la règle** — `stop_loss_currency_basis: "native_quote_currency"` et
`stop_loss_comparable_to_realized_return: false`.

## Vérifications

- `tests/test_d275_commission_et_base_du_stop.py` — **26 tests**.
- **Et c'est ici que la leçon est la plus utile.** Le premier défi — reposer le
  double comptage — a fait tomber **ZÉRO test** : mes six premiers tests
  prouvaient l'arithmétique de deux fonctions d'aide écrites *dans le fichier de
  test*, pas le correctif. Six tests verts qui ne verrouillaient rien. Les sept
  tests du **vrai chemin de code** (`compute_order_ticket`) ont été écrits
  après, et le même défi en fait désormais tomber **2**.
  *Un test qui ne tombe pas quand on repose le défaut ne teste pas le
  correctif*, quelle que soit la justesse de ce qu'il affirme.
- Défi sur le point 2 (retirer la base de devise) → **2 tests tombent**.
- `-k "fund or order_ticket or fee_schedule"` → **338 passed, 4 skipped**.
- **Deux gardes de version ont mordu** et avaient raison : `test_fee_schedule.py`
  et `test_order_ticket.py` épinglaient toutes deux la forme à 5.
