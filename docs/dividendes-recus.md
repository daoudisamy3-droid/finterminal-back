# Les dividendes reçus — rapprochement et pays d'origine

Fichiers : `app/services/dividend_reconciliation.py`,
`app/services/dividends_by_country.py`.

**Rapprochement** (détaché contre saisi ; mesures dans
`docs/phase0/saisie-fraicheur.md` et `docs/phase0/bloc_c_corrections.md`) :

- `0` seulement quand le calendrier prouve qu'il n'y avait rien ; sinon `null`
  avec un état nommé ;
- la saisie date du paiement, la source du détachement : fenêtre de **60 jours,
  en avant seulement** (±10 jours déclarait à tort des paiements manquants) ;
- la quantité est celle de la **veille du détachement**, ramenée dans la base
  d'aujourd'hui comme le montant (divisions) ;
- le net saisi porte la retenue à la source : un écart au brut n'est **jamais**
  appelé une erreur.

**Par pays, pour la 2047** (`docs/phase0/dividendes-pays.md`) :

- le pays est celui de l'ISIN, sauf un ADR (pays du profil) ;
- aucun impôt calculé ; la retenue étrangère n'est lue que **saisie** (brut −
  net porte aussi des frais, ce serait un crédit fabriqué) ;
- un pays sans taux transcrit de la notice sort **sans taux**, jamais avec celui
  d'un voisin ;
- ce qu'aucune source ne tranche est servi dans la liste « à vérifier ».
