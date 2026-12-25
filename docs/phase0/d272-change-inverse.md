# D272 — un taux de change saisi à l'envers entrait sans aucun contrôle

Mesuré le 2026-12-25 **sur la production** : `/portfolio/fx/eurusd` et les
46 transactions réelles.

## Le piège est dans l'ORDRE des champs servis

```
GET /portfolio/fx/eurusd
  rate        = 1.0715816              (USD par EUR)  <- servi EN PREMIER
  usd_to_eur  = 0.9332000474812184     (EUR par USD)  <- celui qu'il faut
```

`fx_rate_to_eur` est le nombre d'**euros** que vaut **une** unité de la devise.
Il n'était borné que par `gt=0` (`routes/portfolio.py:314`) et **n'était
comparé à rien**. Coller `rate` au lieu d'`usd_to_eur` multiplie donc tout par
**R², R étant le taux EUR/USD** — c'est une identité, pas une approximation :
on divise par `1/R` au lieu de multiplier par `1/R`.

| EUR/USD | facteur | erreur |
|---:|---:|---:|
| 0,9500 | 0,9025 | −9,75 % |
| 1,0000 | 1,0000 | **0,00 %** |
| 1,0716 | 1,1483 | +14,83 % |
| 1,1700 | 1,3689 | +36,89 % |
| 1,2500 | 1,5625 | +56,25 % |

**Sur la ligne RIO du portefeuille réel**, aux taux enregistrés : l'investi
passe de **43,864743 €** à **59,249499 €**, soit **+35,07 %**. L'erreur se
propage à l'investi, aux dividendes, au P&L, à la DCA et au XIRR — pas aux
routes fiscales, qui relisent la BCE.

## Ce qui AUTORISE le contrôle est une mesure

Les **17 taux distincts** des 46 transactions réelles tiennent dans
**[0,846800 ; 0,875300]** ; leurs inverses tiennent dans
**[1,142465 ; 1,180916]**. Les deux bandes **ne se chevauchent pas**, à
**0,267165** l'une de l'autre. Une inversion est donc une contradiction
**vérifiable entre le taux saisi et le taux de référence du jour** — le seul
type de défaut que la doctrine du dépôt autorise à trancher.

Sans cette mesure, la garde devinerait. C'est elle, et non une intuition, qui
fixe la tolérance : **2 %**, soit plus de **dix fois moins** que l'écart des
deux bandes.

## Trois choses que la garde ne fait PAS

1. **Elle ne juge pas un taux simplement éloigné.** Le taux d'un courtier n'est
   pas le fixing BCE — les 17 taux réels viennent déjà de trois provenances
   (`auto_bce`, `auto_cours`, `auto`). `far_from_reference` est **journalisé,
   jamais refusé**. On ne refuse que l'inversion, parce qu'elle seule se prouve.
2. **Elle ne ferme jamais l'échappatoire de la panne.** `fx_rate_to_eur` est
   accepté en entrée *précisément* pour passer outre une source muette — c'est
   ce que le message du 503 de `_resolve_fx_rate` promet. Une référence
   indisponible **ou une jambe qui lève** laisse donc passer le taux. Une garde
   qui exigerait le fournisseur qu'elle garde serait une régression.
3. **Elle ne juge pas une RESTAURATION.** `TransactionRestoreIn` rejoue
   l'existant, et la règle du tout ou rien ferait échouer un dump entier pour
   une ligne ancienne. Même arbitrage que la 12ᵉ garde : *« la garde vaut pour
   les écritures futures ; elle n'a pas à juger le passé qu'on lui redonne. »*

## Et la limite est NOMMÉE, pas contournée

**À la parité, R vaut 1/R** : les deux sens sont indistinguables. Le contrôle
sort alors `too_close_to_parity_to_judge` **au lieu de deviner** — même forme
que `ratio_too_small_to_judge` de `previous_close_check`. `PARITY_BAND` est
choisie *pour* que ce silence soit structurel : en deçà, un taux et son inverse
sont à moins de deux tolérances l'un de l'autre, donc inséparables par
construction.

Cinq statuts, cinq causes qui ne se corrigent pas de la même façon :
`plausible`, `inverted`, `far_from_reference`, `too_close_to_parity_to_judge`,
`reference_unavailable`.

Le message du refus **donne le bon nombre** : il nomme le sens attendu, sert
`1/taux` à recopier, et rappelle l'enjeu mesuré. Un refus qui dit seulement
« taux invalide » laisse recoller le même nombre.

## Vérifications

- `tests/test_d272_change_inverse.py` — **51 tests**, dont les **17 taux réels
  acceptés un par un** et leurs **17 inverses refusés un par un**, l'identité
  R², la ligne RIO au millionième, et six tests de la **route** (le câblage,
  sans lequel la garde ne protège rien).
- **Cassé exprès, trois fois** : neutraliser la garde dans la route → 1 test
  tombe ; lui faire juger les restaurations → 1 tombe ; retirer le silence à la
  parité → 2 tombent. Remis, les 51 passent.
- `-k "portfolio or transaction or fx or restore or import"` → **892 passed,
  16 skipped**, avant même l'écriture des tests du lot : le harnais existant
  pose déjà un `fx_rate_to_eur` manuel sur chaque ligne, donc la garde tournait
  sur tout le jeu de tests du portefeuille sans rien casser.
